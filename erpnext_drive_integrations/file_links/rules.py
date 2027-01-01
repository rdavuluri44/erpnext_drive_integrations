"""Our own link page (P182; owner, 4 December 2026): the rules, without Frappe. `service.py` applies them on a site.

A link points at one file in Drive and is made for one recipient. It ends on a date, allows a number of downloads,
may ask for a one-time code sent to the recipient's mail address, and keeps proof of what it pointed at (the file's
SHA-256 and size when the link was made).

* **The link's secret** is 43 characters (256 bits), in the fragment of the address, so the browser never sends it in
  a request line and no proxy log holds it. It is derived from a random seed with the site's key; the record keeps
  the seed and a keyed hash of the secret, never the secret. The server can give the maker the same address again
  while the link is open; a reader of the record cannot make it.
* **The one-time code** is 6 digits, random, sent by mail. The record keeps only a keyed hash of it, bound to the
  link, and the time it ends.
* **The first browser** (owner, 29 December 2026): an ordinary file made for one mail address is handed over without a
  code to the first browser that downloads it. Any other browser needs a code, sent to the recipient or to a colleague
  of theirs at the same mail domain (never at a public mail provider). The browser holds a random secret of its own; the
  record keeps a keyed hash of it, bound to the link. A sensitive file always asks, and only at the recipient's address.
* **States:** `Open`, `Ended` (its time passed), `Revoked` (by its maker or the admin) and `Locked` (too many wrong
  codes). Only an open link, within its time and its downloads, hands the file over.
* **Settings** (defaults and ranges) are `SETTINGS` and `TEXT_SETTINGS` below; the record File Link Settings only
  refuses a value outside them.
"""
import hashlib
import hmac
import re

DOCTYPE = 'File Link'
EVENT = 'File Link Event'
SETTINGS_DOCTYPE = 'File Link Settings'
PAGE_PATH = '/file-link'
OPEN, ENDED, REVOKED, LOCKED = 'Open', 'Ended', 'Revoked', 'Locked'
STATES = (OPEN, ENDED, REVOKED, LOCKED)
SHOWN = {OPEN: 'open', ENDED: 'ended', REVOKED: 'revoked', LOCKED: 'locked'}
# What the download record says happened (one row per look, code and download).
LOOK, CODE_SENT, WRONG_CODE, DOWNLOAD, REFUSED = 'Look', 'Code sent', 'Wrong code', 'Download', 'Refused'
KINDS = (LOOK, CODE_SENT, WRONG_CODE, DOWNLOAD, REFUSED)
CODE_RIGHT, CODE_WRONG, CODE_NONE = 'Right', 'Wrong', 'Not asked'

TOKEN_LENGTH = 43
TOKEN = re.compile(r'[A-Za-z0-9_-]{43}')
CODE = re.compile(r'\d{6}')
EMAIL = re.compile(r'[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})+')
ERP_EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})+")     # what Frappe itself sends to: also d'souza@
USER_AGENT_MAX = 200
ADDRESS_MAX = 45          # the longest text form of an IPv6 address
FOR_WHOM_MIN, FOR_WHOM_MAX = 2, 140
TELEGRAM_CODE = 'Enter the code we sent to you in Telegram.'
PAGE = 30                 # links or record rows answered at a time

# Every number is an admin setting with a default and a range checked when it is saved.
# link_days / link_days_max: no link lasts for ever (owner); 30 days by default, a person may ask for less or more up
#   to the longest life.
# downloads / downloads_max: how often one link hands the file over; a recipient usually needs one or two.
# code_minutes, code_tries: the one-time code (10 minutes, 5 tries: the plan of 4 December); security numbers,
#   changed only by the owner.
# codes_per_link_hour: how many codes one link sends in an hour (each is a mail to the recipient).
# looks_* / downloads_*: rate limits by visitor address and by link.
# links_per_person_day: links one person makes in a day.
# max_file_mb: the largest file a link hands over; the file passes through the business system's server.
# fetches_per_person_hour: files a signed-in person opens through the business system (a project's Drive space in
#   the app, whole or in parts, a file sent in chat); 120 lets a person page through a folder of photos, and stops a scraper.
# previews_per_person_hour: small pictures of files sent in chat; counted apart from the files a person opens, because a
#   room full of photos asks for one each while the person only reads.
# chat_link_days: how long a file sent in chat opens there: 30 days, as every link (4 December 2026). 0: no end, also for the
#   files sent before, for as long as it is 0 (`service.life`).
# chat_files_per_person_day: files one person sends into chat rooms in a day (chosen from Drive or uploaded).
# chat_upload_mb: the largest file uploaded into chat through the business system. 25 MB is what Frappe accepts in
#   one request unless the site's own `max_file_size` is raised, and holds a 60-second 720p clip (P106).
# part_file_mb / part_mb / parts_per_person_hour (P244, #225 need 11, 13 December 2026): a large file of a project's
#   Drive space reaches the phone in parts over a weak signal (`fetch` with `start`). Only one part passes through
#   this server at a time, so the cap is above `max_file_mb`; 4 MB comes through in about a minute at 0.5 Mbit/s;
#   600 parts an hour is 2.4 GB for one person and stops a scraper. Opening a file in parts (its first part, or the
#   first part of a version this hour) also counts against fetches_per_person_hour; a resumed download does not.
SETTINGS = (
    {'key': 'link_days', 'label': 'Days a new link is valid', 'default': 30, 'low': 1, 'high': 365},
    {'key': 'link_days_max', 'label': 'Longest life a person may give a link, in days', 'default': 90, 'low': 1,
     'high': 365},
    {'key': 'downloads', 'label': 'Downloads a new link allows', 'default': 5, 'low': 1, 'high': 100},
    {'key': 'downloads_max', 'label': 'Most downloads a person may give a link', 'default': 20, 'low': 1,
     'high': 1000},
    {'key': 'code_minutes', 'label': 'Minutes a one-time code is valid', 'default': 10, 'low': 5, 'high': 60,
     'owner_only': True},
    {'key': 'code_tries', 'label': 'Wrong one-time codes before the link locks', 'default': 5, 'low': 3, 'high': 10,
     'owner_only': True},
    {'key': 'codes_per_link_hour', 'label': 'One-time codes one link sends in an hour', 'default': 5, 'low': 1,
     'high': 20},
    {'key': 'looks_per_address_hour', 'label': 'Openings of the link page from one network address in an hour',
     'default': 60, 'low': 10, 'high': 600},
    {'key': 'looks_per_link_hour', 'label': 'Openings of one link in an hour', 'default': 60, 'low': 10,
     'high': 600},
    {'key': 'downloads_per_address_hour', 'label': 'Download tries from one network address in an hour',
     'default': 20, 'low': 5, 'high': 200},
    {'key': 'downloads_per_link_hour', 'label': 'Download tries on one link in an hour', 'default': 20, 'low': 5,
     'high': 200},
    {'key': 'links_per_person_day', 'label': 'Links one person makes in a day', 'default': 50, 'low': 1,
     'high': 1000},
    {'key': 'max_file_mb', 'label': 'Largest file a link hands over, in MB', 'default': 100, 'low': 1,
     'high': 2000},
    {'key': 'fetches_per_person_hour', 'label': 'Files one signed-in person opens through the business system in '
                                                'an hour', 'default': 120, 'low': 10, 'high': 2000},
    {'key': 'previews_per_person_hour', 'label': 'Small pictures of chat files one person is shown in an hour',
     'default': 600, 'low': 10, 'high': 10000},
    {'key': 'chat_link_days', 'label': 'Days a file sent in chat opens there (0: no end)', 'default': 30, 'low': 0,
     'high': 3650, 'empty_is_default': True},
    {'key': 'chat_files_per_person_day', 'label': 'Files one person sends into chat in a day', 'default': 200,
     'low': 1, 'high': 5000},
    {'key': 'chat_upload_mb', 'label': 'Largest file uploaded into chat through the business system, in MB',
     'default': 25, 'low': 1, 'high': 500},
    {'key': 'part_file_mb', 'label': 'Largest file the phone app fetches in parts, in MB', 'default': 1000,
     'low': 1, 'high': 10000},
    {'key': 'part_mb', 'label': 'Size of one part the phone app fetches, in MB', 'default': 4, 'low': 1, 'high': 32},
    {'key': 'parts_per_person_hour', 'label': 'Parts of files one signed-in person fetches in an hour',
     'default': 600, 'low': 10, 'high': 10000},
    # Mail and ERP attachments (P17, P20; 5 December 2026). mail_recipients_max / mail_files_max: one mail's links.
    # erp_attachment_max_mb: an attached file passes through this server's memory on its way to Drive (25 MB is
    #   Frappe's own default for an upload). erp_attachments_per_person_day: files one person stores in a day.
    # erp_mail_links_per_person_day: links made for documents mailed from the ERP count on their own, not against
    #   links_per_person_day: a person may mail many documents in a day.
    # erp_report_in_text: 0 = the mail says the report is ready and holds the link (owner, 31 December 2026); 1 = its table too, as Frappe does it.
    # erp_mail_waiting_alert_minutes: a mail waits while Drive is down or its PDF cannot be made; most of that is over in an hour.
    # erp_mail_give_up_days: longer than a weekend; after it the sender is told. erp_mail_refused_days: time to look at why it was refused.
    {'key': 'mail_recipients_max', 'label': 'Recipients one mail may send file links to', 'default': 20, 'low': 1,
     'high': 100},
    {'key': 'mail_files_max', 'label': 'Files one mail may carry as links', 'default': 10, 'low': 1, 'high': 50},
    # first_browser: 1 = a link to an outside person opens freely in the first browser, and any other browser needs the code;
    #   0 = as before 29 December 2026. Counts for links made from then on.
    {'key': 'first_browser', 'label': 'Only the first browser opens a link without a code (1), or every browser does (0)', 'default': 1,
     'low': 0, 'high': 1, 'empty_is_default': True},
    # Files in a mail (`mail_sending.py`; docs/guides/files-and-links.md, section 7).
    # mail_hold_seconds: the mail server holds each hand-over this long, so a refused one still stops the others.
    # mail_send_later_days: the furthest a mail with files may be sent later.
    # mail_file_send_hours: how long the reference of one mail may be used; a phone may lose its signal in the middle.
    # mail_unfinished_minutes: this long after the hold, a mail that only some have is told to its sender, once.
    # mail_file_unsent_days: a file that was attached and never sent goes after this.
    # mail_files_per_person_day / mails_with_files_per_person_day: against a program that runs wild.
    # mail_files_for_everybody: 1 = every one of our own people may send files in a mail; 0 = the maker roles only.
    {'key': 'mail_files_for_everybody', 'label': 'Everybody may send files in a mail (1) or the maker roles only (0)', 'default': 1,
     'low': 0, 'high': 1, 'empty_is_default': True},
    # Files through the company's Telegram bot (`telegram_links.py`, `outside_chat/files.py`; owner, 29 December 2026).
    # telegram_files_for_everybody: 1 = who is on the outside room's list may send files to its outsiders; 0 = of those only the
    #   maker roles.
    # telegram_link_minutes: so long an address opens after the press on the button; the browser that downloads in that time keeps it.
    # telegram_opens_per_hour: presses on the button of one file in an hour.
    {'key': 'telegram_files_for_everybody', 'label': "An outside room's members may send files to its outsiders (1) or the maker roles only (0)",
     'default': 1, 'low': 0, 'high': 1, 'empty_is_default': True},
    {'key': 'telegram_link_minutes', 'label': 'Minutes a link opens after "Open the file" was pressed in Telegram', 'default': 10, 'low': 5,
     'high': 60, 'owner_only': True},
    {'key': 'telegram_opens_per_hour', 'label': 'How often "Open the file" may be pressed for one file in an hour', 'default': 10, 'low': 1,
     'high': 60},
    {'key': 'mail_hold_seconds', 'label': 'Seconds a mail with files is held before it leaves', 'default': 30, 'low': 10,
     'high': 120},
    {'key': 'mail_send_later_days', 'label': 'Days ahead a mail with files may be sent later', 'default': 30, 'low': 1, 'high': 90},
    {'key': 'mail_file_send_hours', 'label': 'Hours a mail with files may take to be sent', 'default': 72, 'low': 1, 'high': 168},
    {'key': 'mail_unfinished_minutes', 'label': 'Minutes before a person hears that a mail reached only some', 'default': 5,
     'low': 1, 'high': 60},
    {'key': 'mail_file_unsent_days', 'label': 'Days a file that was never sent is kept', 'default': 90, 'low': 7, 'high': 365},
    {'key': 'mail_files_per_person_day', 'label': 'Files one person puts into mails in a day', 'default': 200, 'low': 1,
     'high': 5000},
    {'key': 'mails_with_files_per_person_day', 'label': 'Mails with files one person sends in a day', 'default': 200, 'low': 1,
     'high': 5000},
    # sent_folder_hour: a deleted folder with a sent file goes back for some seconds to be copied; at night no computer
    #   that syncs is likely to notice (file_links/sent_files.py).
    {'key': 'sent_folder_hour', 'label': 'Hour of the day when sent files are copied out of deleted folders', 'default': 2,
     'low': 0, 'high': 23, 'empty_is_default': True},
    # link_after_delete: 1 = a link goes on when its file is deleted in Drive (from our kept copy); 0 = it stops, as before.
    #   The copy is kept either way.
    {'key': 'link_after_delete', 'label': 'A link goes on after its file is deleted in Drive (1) or stops (0)', 'default': 0,
     'low': 0, 'high': 1},
    # File cards (`cards.py`): a sensitive file has an icon only, until the owner says otherwise.
    {'key': 'card_picture_sensitive', 'label': 'Sensitive files show a small picture on their card (1) or an icon only (0)', 'default': 0,
     'low': 0, 'high': 1, 'empty_is_default': True},
    {'key': 'card_picture_source_mb', 'label': 'Largest file a small picture is made of, in MB', 'default': 25, 'low': 1, 'high': 100},
    {'key': 'card_picture_days', 'label': 'Days a small picture is kept that nobody looked at', 'default': 30, 'low': 1, 'high': 365},
    {'key': 'cards_per_person_hour', 'label': 'How often one person may ask for file cards in an hour', 'default': 600, 'low': 60,
     'high': 6000},
    {'key': 'card_ids_per_person_hour', 'label': 'Files one person may ask cards for in an hour', 'default': 6000, 'low': 500,
     'high': 60000},
    {'key': 'erp_mail_links_per_person_day', 'label': 'Links one person sends with ERP mails in a day',
     'default': 500, 'low': 1, 'high': 10000},
    {'key': 'erp_attachment_max_mb', 'label': 'Largest file attached to an ERP record, in MB', 'default': 25,
     'low': 1, 'high': 2000},
    {'key': 'erp_attachments_per_person_day', 'label': 'Files one person stores from ERP records in a day',
     'default': 200, 'low': 1, 'high': 5000},
    # File requests (P397; owner, 26 December 2026): a sender of a file link uploads the file to us instead.
    #   file_request_max_mb above the scanner's own limit (CI_SCANNER_CLAMAV_MAX_SCAN_MB) means files that cannot be
    #   scanned, so they are not kept: raise that one first.
    {'key': 'file_request_auto_per_day', 'label': 'Automatic file requests to one sender in a day (0 = only by click)',
     'default': 3, 'low': 0, 'high': 20, 'empty_is_default': True},
    {'key': 'file_request_max_mb', 'label': 'Largest file a sender may upload, in MB', 'default': 100, 'low': 1,
     'high': 500},
    {'key': 'file_request_days', 'label': 'Days a file request stays open', 'default': 7, 'low': 1, 'high': 30},
    # Reminders (owner, 27 December 2026): one reply and up to two reminders, 24 hours apart.
    {'key': 'file_request_reminders', 'label': 'Reminders of a file request (0 = none)', 'default': 2, 'low': 0,
     'high': 2, 'empty_is_default': True},
    {'key': 'file_request_reminder_hours', 'label': 'Hours before each reminder', 'default': 24, 'low': 12, 'high': 168},
    {'key': 'file_request_waiting_max_mb', 'label': 'Space for files waiting for the virus scanner, in MB',
     'default': 5000, 'low': 500, 'high': 100000},
    {'key': 'erp_report_in_text', 'label': "A scheduled report's table stands in its mail (1) or only in its file (0)", 'default': 0,
     'low': 0, 'high': 1, 'empty_is_default': True},
    {'key': 'erp_mail_waiting_alert_minutes', 'label': 'Minutes a mail of the ERP may wait for its files before it is told', 'default': 60,
     'low': 10, 'high': 1440},
    {'key': 'erp_mail_give_up_days', 'label': 'Days a mail of the ERP waits for its files before it is given up', 'default': 7, 'low': 1, 'high': 30},
    {'key': 'erp_mail_refused_days', 'label': 'Days the files beside a refused mail of the ERP are kept', 'default': 30, 'low': 1, 'high': 365},
    # Files in mails, done by the mail server's own filter (P17; owner, 29 December 2026). Each switch on its own, all
    # off until every app and sender works with links.
    {'key': 'mail_take_files', 'label': 'Files of arriving mails are kept here and the mail has links (1) or stay in the mail (0)',
     'default': 0, 'low': 0, 'high': 1, 'empty_is_default': True},
    {'key': 'mail_put_links', 'label': 'The mail server puts the links of sent files into mails (1) or not (0)',
     'default': 0, 'low': 0, 'high': 1, 'empty_is_default': True},
    {'key': 'mail_refuse_files', 'label': 'The mail server refuses mails to outsiders with attached files (1) or not (0)',
     'default': 0, 'low': 0, 'high': 1, 'empty_is_default': True},
    {'key': 'mail_refuse_files_inside', 'label': 'The mail server refuses mails to colleagues with attached files (1) or not (0)',
     'default': 0, 'low': 0, 'high': 1, 'empty_is_default': True},
    {'key': 'mail_check_inside_links', 'label': 'The mail server refuses a link that opens only for our people in a mail to outsiders (1) or not (0)',
     'default': 0, 'low': 0, 'high': 1, 'empty_is_default': True},
    {'key': 'mail_refuse_programs', 'label': 'An arriving mail with a program attached is refused (1) or arrives with it (0)',
     'default': 1, 'low': 0, 'high': 1, 'empty_is_default': True},
    # Mail between colleagues (owner, 29 December 2026): off until everybody has Chat; then the choice in `inside_mail` counts.
    {'key': 'inside_mail_on', 'label': 'Mail between colleagues follows the choice below (1) or goes as before (0)',
     'default': 0, 'low': 0, 'high': 1, 'empty_is_default': True},
    {'key': 'mail_files_gb_hour', 'label': 'Most that the mail server may hand over in one hour, in GB',
     'default': 20, 'low': 1, 'high': 500},
    {'key': 'mail_picture_max_kb', 'label': 'Largest picture inside the text of a mail that may stay, in KB',
     'default': 300, 'low': 20, 'high': 2000},
)
SETTING = {s['key']: s for s in SETTINGS}
DEFAULTS = {s['key']: s['default'] for s in SETTINGS}
OWNER_ONLY = tuple(s['key'] for s in SETTINGS if s.get('owner_only'))

# The settings that are lists or a text. maker_roles: who may make links, one role a line. sensitive_words: a file
# whose name or folder carries one of these words always asks for the one-time code (ID proofs, salary, bank
# documents: owner, 4 December 2026). notice: the line above the Download button (the lawyer confirms the wording).
MAKER_ROLES = ('System Manager', 'HR Manager', 'Accounts Manager')
SENSITIVE_WORDS = ('aadhaar', 'aadhar', 'pan card', 'passport', 'voter', 'driving licence', 'driving license',
                   'salary', 'payslip', 'pay slip', 'form 16', 'bank', 'cheque', 'statement')
NOTICE = ('We record the date, time, network (IP) address and browser of every opening and every download of this '
          'link.')
PUBLIC_MAIL = ('gmail.com', 'googlemail.com', 'outlook.com', 'hotmail.com', 'live.com', 'msn.com', 'yahoo.com', 'yahoo.co.in',
               'yahoo.in', 'ymail.com', 'rocketmail.com', 'rediffmail.com', 'icloud.com', 'me.com', 'mac.com', 'aol.com',
               'proton.me', 'protonmail.com', 'pm.me', 'zohomail.com', 'zohomail.in', 'gmx.com', 'gmx.net', 'mail.com',
               'yandex.com', 'fastmail.com', 'tutanota.com', 'tuta.com', 'hey.com', 'outlook.in', 'live.in', 'hotmail.co.uk',
               'live.co.uk', 'yahoo.co.uk', 'rediff.com', 'bsnl.in', 'bsnl.co.in', 'airtelmail.in', 'airtelmail.com', 'sify.com',
               'vsnl.com', 'vsnl.net', 'indiatimes.com', 'in.com', 'mail.ru', 'web.de', 'gmx.de', 'zoho.com', 'zoho.in',
               'duck.com', 'hushmail.com', 'inbox.com', 'qq.com', '163.com')
REFUSED_TYPES = ('apk', 'bat', 'cmd', 'com', 'dll', 'exe', 'hta', 'jar', 'js', 'lnk', 'msi', 'ps1', 'scr', 'sh', 'vbs')
INSIDE_ALLOW, INSIDE_WARN, INSIDE_RESTRICT, INSIDE_SOME = INSIDE_CHOICES = (
    'Allow', 'Allow with a warning', 'Restrict', 'Restrict, except some people')
TEXT_SETTINGS = (
    {'key': 'maker_roles', 'label': 'Roles that may make links (one a line)', 'default': '\n'.join(MAKER_ROLES),
     'lines': (1, 20), 'line_max': 140},
    {'key': 'sensitive_words', 'label': 'Words that mark a sensitive file (one a line)',
     'default': '\n'.join(SENSITIVE_WORDS), 'lines': (0, 100), 'line_max': 60},
    {'key': 'notice', 'label': 'The notice above the Download button', 'default': NOTICE, 'lines': (1, 1),
     'line_max': 500},
    # chat_refused_types: file endings that are not taken into chat (programs and scripts), one a line, no dot.
    {'key': 'chat_refused_types', 'label': 'File endings not accepted in chat (one a line, without the dot)',
     'default': '\n'.join(REFUSED_TYPES), 'lines': (0, 100), 'line_max': 12},
    # P20: the record types whose attachments are kept in Drive (empty: none). P17: the mail domains that are the
    # company's own (anyone else is an outside recipient) and the legal reasons for a full copy (the lawyer
    # confirms them); while either is empty no full copy is allowed.
    {'key': 'erp_record_types', 'label': 'ERP record types whose attachments are kept in Drive (one a line)',
     'default': '', 'lines': (0, 200), 'line_max': 140},
    {'key': 'company_mail_domains', 'label': 'Our own mail domains (one a line)', 'default': '', 'lines': (0, 20),
     'line_max': 100},
    # public_mail_domains: mail providers anybody can have an address at, so an address there makes nobody a colleague.
    {'key': 'public_mail_domains', 'label': 'Public mail providers (one a line)', 'default': '\n'.join(PUBLIC_MAIL),
     'lines': (0, 300), 'line_max': 100},
    {'key': 'legal_reasons', 'label': 'Legal reasons for sending a full copy by mail (one a line)', 'default': '',
     'lines': (0, 30), 'line_max': 140},
    {'key': 'mail_may_attach', 'label': 'Mail logins of services that may attach files for colleagues (one a line)', 'default': '',
     'lines': (0, 50), 'line_max': 140},
    {'key': 'inside_mail', 'label': 'Mail between colleagues', 'default': INSIDE_RESTRICT, 'lines': (1, 1), 'line_max': 40,
     'choices': INSIDE_CHOICES},
    {'key': 'inside_mail_designations', 'label': 'Designations that may write (one a line)', 'default': '',
     'lines': (0, 100), 'line_max': 140},
)
TEXT_SETTING = {s['key']: s for s in TEXT_SETTINGS}

# The sentences the link page and the calls answer, by refusal code.
MESSAGES = {
    'not_available': 'This is switched off on this site.',
    'rate_limited': 'Too many requests. Try again later.',
    'link_not_found': 'This link does not work. Check that you copied the whole address, or ask the sender for a '
                      'new link.',
    'link_ended': 'This link has ended. Ask the sender for a new one.',
    'link_revoked': 'The sender has withdrawn this link.',
    'open_again': 'This link has ended. Go back to Telegram and press "Open the file" again.',
    'link_locked': 'This link is locked after too many wrong codes. Ask the sender for a new one.',
    'download_limit': 'This link has been used as often as it allows. Ask the sender for a new one.',
    'code_needed': 'Enter the code we sent to your mail address.',
    'code_expired': 'This code has ended. Ask for a new code.',
    'wrong_code': 'The code is not right.',
    'code_not_needed': 'This link needs no code.',
    'address_not_allowed': 'Use an address at the same company.',
    'mail_failed': 'We could not send the code now. Try again in a few minutes.',
    'file_changed': 'The file was changed after this link was made, so it is not handed over. Ask the sender for a '
                    'new link.',
    'file_gone': 'The file is no longer where this link points. Ask the sender for a new link.',
    'file_too_large': 'This file is too large for a link.',
    'no_access': 'You do not have access to this file.',
    'mailbox_unknown': "We can't check your mailbox right now. Try again in a few minutes.",
    'drive_unavailable': 'The file cannot be fetched now. Try again in a few minutes.',
}


class LinkError(Exception):
    """A refusal with a code the app tells apart without reading the sentence."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


# ---------- settings ----------

def checked_setting(key, value):
    """A whole number within the setting's range; empty means the default. Anything else is refused (ValueError)."""
    spec = SETTING[key]
    if value is None or (isinstance(value, str) and not value.strip()):
        return spec['default']
    wrong = ValueError(f"{spec['label']}: a whole number from {spec['low']} to {spec['high']}.")
    if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        raise wrong
    if isinstance(value, (int, float)):
        number = int(value)
    elif isinstance(value, str) and re.fullmatch(r'\d{1,6}', value.strip()):
        number = int(value.strip())
    else:
        raise wrong
    if not spec['low'] <= number <= spec['high']:
        raise wrong
    return number


def lines(value):
    """A list setting as its lines: trimmed, empty lines and repeats dropped, order kept."""
    out = []
    for line in str(value or '').replace('\r', '\n').split('\n'):
        line = ' '.join(line.split())
        if line and line not in out:
            out.append(line)
    return out


def checked_text(key, value):
    """A list or text setting within its limits, as text with one entry a line; empty means the default. Control
    characters and angle brackets are refused (the notice is shown on a public page)."""
    spec = TEXT_SETTING[key]
    if value is None or not str(value).strip():
        return spec['default']
    entries = lines(value)
    low, high = spec['lines']
    wrong = ValueError(f"{spec['label']}: {low} to {high} lines of at most {spec['line_max']} characters, "
                       'without < or >.')
    if not low <= len(entries) <= high or any(len(e) > spec['line_max'] or re.search(r'[<>\x00-\x1f\x7f]', e)
                                               for e in entries):
        raise wrong
    if spec.get('choices') and entries[0] not in spec['choices']:
        raise ValueError(f"{spec['label']}: one of {', '.join(spec['choices'])}.")
    return '\n'.join(entries)


def owner_only_changed(stored, previous):
    """The security numbers a save would change (an empty field stands for the default)."""
    changed = []
    for key in OWNER_ONLY:
        try:
            before = checked_setting(key, (previous or {}).get(key))
        except ValueError:
            before = SETTING[key]['default']
        if checked_setting(key, (stored or {}).get(key)) != before:
            changed.append(key)
    return changed


def settings_from(values):
    """Every setting from a stored record (a dict or None), each within its limits; a stored value outside them
    (written around the form) falls back to the default instead of breaking the link page. The longest life and the
    most downloads are never under the defaults a new link gets."""
    out = {}
    for key, spec in SETTING.items():
        try:
            out[key] = checked_setting(key, (values or {}).get(key))
        except ValueError:
            out[key] = spec['default']
    for key, spec in TEXT_SETTING.items():
        try:
            out[key] = checked_text(key, (values or {}).get(key))
        except ValueError:
            out[key] = spec['default']
    out['link_days_max'] = max(out['link_days_max'], out['link_days'])
    out['downloads_max'] = max(out['downloads_max'], out['downloads'])
    return out


def pairs_problem(values):
    """Why a set of settings cannot be saved together, or None: a new link's life and downloads fit under the
    longest life and the most downloads."""
    if values['link_days'] > values['link_days_max']:
        return 'The days a new link is valid cannot be more than the longest life.'
    if values['downloads'] > values['downloads_max']:
        return 'The downloads a new link allows cannot be more than the most downloads.'
    return None


# ---------- the secret and the code ----------

def _key(secret, purpose):
    return hmac.new(str(secret or '').encode(), purpose.encode(), hashlib.sha256).digest()


def _b64(raw):
    import base64
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def token(secret, seed):
    """The link's secret, from its random seed and the site's key: 256 bits as 43 characters."""
    if not secret or not seed:
        raise LinkError('A link needs the site\'s key and a seed.', 'link_error')
    return _b64(hmac.new(_key(secret, 'file-link-token'), str(seed).encode(), hashlib.sha256).digest())


def token_digest(secret, value):
    """What the record keeps of the secret: a keyed hash, which is also what a visitor's secret is looked up by."""
    return hmac.new(_key(secret, 'file-link-kept'), str(value).encode(), hashlib.sha256).hexdigest()


def read_token(value):
    """The secret as a visitor sent it, or None when it cannot be one (nothing is looked up then)."""
    value = value.strip() if isinstance(value, str) else ''
    return value if TOKEN.fullmatch(value) else None


def new_code(number):
    """A 6-digit code from a random number."""
    return f'{int(number) % 1000000:06d}'


def code_digest(secret, link, value):
    """What the record keeps of a one-time code: a keyed hash bound to its link."""
    return hmac.new(_key(secret, 'file-link-code'), f'{link}\0{value}'.encode(), hashlib.sha256).hexdigest()


def read_code(value):
    """The code as typed (spaces dropped), or None when it is not six digits."""
    value = re.sub(r'\s', '', value) if isinstance(value, str) else ''
    return value if CODE.fullmatch(value) else None


def read_browser(value):
    """The browser's own secret as the page sends it, or None when it is not one."""
    return read_token(value)


def browser_digest(secret, link, value):
    """What the record keeps of the first browser: a keyed hash bound to its link."""
    return hmac.new(_key(secret, 'file-link-browser'), f'{link}\0{value}'.encode(), hashlib.sha256).hexdigest()


def asks_code(needs_code, first_browser, kept_digest, given_digest):
    """Whether this download needs the code: always for a link that asks for one; for a link with the first browser's
    rule once another browser than this one has downloaded."""
    return bool(needs_code) or bool(first_browser and kept_digest and not same(kept_digest, given_digest))


def domain_of(address):
    return str(address or '').rpartition('@')[2].strip().lower()


def colleagues(recipient, needs_code, public_domains):
    """Whether a colleague of the recipient may get the code: not for a file that always asks, and not when the
    recipient's address is at a public mail provider."""
    domain = domain_of(recipient)
    listed = {line.lower().lstrip('@') for line in lines(public_domains)}
    return bool(domain) and not needs_code and not any(domain == one or domain.endswith('.' + one) for one in listed)


def code_address(recipient, asked, needs_code, public_domains):
    """Where the code goes: the recipient's address, or a colleague's at exactly the same domain."""
    to = email(asked) or recipient
    if to == str(recipient or '').lower():
        return recipient
    if not colleagues(recipient, needs_code, public_domains) or domain_of(to) != domain_of(recipient):
        raise LinkError(MESSAGES['address_not_allowed'], 'address_not_allowed')
    return to


def same(a, b):
    return bool(a) and bool(b) and hmac.compare_digest(str(a), str(b))


def code_outcome(sent, kept_digest, code_expires_at, now, secret, link):
    """What a typed code is: `code_needed` (none typed, or none was asked for yet), `code_expired`, `wrong_code`,
    or None when it is right."""
    typed = read_code(sent)
    if not kept_digest or code_expires_at is None:
        return 'code_needed'
    if now > code_expires_at:
        return 'code_expired'
    if not typed:
        return 'code_needed' if not str(sent or '').strip() else 'wrong_code'
    return None if same(code_digest(secret, link, typed), kept_digest) else 'wrong_code'


def tries_left(used, limit):
    return max(int(limit) - int(used or 0), 0)


# ---------- what the maker asks ----------

def link_days(value, values):
    """The life of one link in days: the default when not asked, else a whole number from 1 to the longest life."""
    if value in (None, ''):
        return values['link_days']
    return _within(value, 1, values['link_days_max'], 'days_out_of_range',
                   f"A link is valid from 1 to {values['link_days_max']} days.")


def downloads(value, values):
    """The downloads one link allows: the default when not asked, else from 1 to the most downloads."""
    if value in (None, ''):
        return values['downloads']
    return _within(value, 1, values['downloads_max'], 'downloads_out_of_range',
                   f"A link allows from 1 to {values['downloads_max']} downloads.")


def _within(value, low, high, code, sentence):
    if isinstance(value, bool) or not re.fullmatch(r'\d{1,6}', str(value).strip()):
        raise LinkError(sentence, code)
    number = int(str(value).strip())
    if not low <= number <= high:
        raise LinkError(sentence, code)
    return number


def for_whom(value):
    """Who the link is for, as the maker wrote it: one line of 2 to 140 characters."""
    text = ' '.join(str(value or '').split())
    if not FOR_WHOM_MIN <= len(text) <= FOR_WHOM_MAX or re.search(r'[<>\x00-\x1f\x7f]', text):
        raise LinkError(f'Say who this link is for, in {FOR_WHOM_MIN} to {FOR_WHOM_MAX} characters.',
                        'for_whom_needed')
    return text


def email(value, pattern=EMAIL):
    """The recipient's mail address in lower case, or None when none was given; refused when it is not one."""
    text = str(value or '').strip().lower()
    if not text:
        return None
    if not pattern.fullmatch(text):
        raise LinkError('Enter the recipient\'s mail address.', 'email_invalid')
    return text


def flag(value):
    """True, False or None (not said) from what a caller sends."""
    if value in (True, 1, '1', 'true', 'True'):
        return True
    if value in (False, 0, '0', 'false', 'False'):
        return False
    return None


def sensitive(path, words):
    """Whether a file is a sensitive one: its name or one of its folders carries one of the admin's words (any
    case)."""
    text = str(path or '').lower().replace('_', ' ').replace('-', ' ')
    return any(word.lower().replace('_', ' ').replace('-', ' ') in text for word in words if word.strip())


def needs_code(asked, is_sensitive, recipient_email):
    """Whether the link asks for the one-time code: always for a sensitive file, else when its maker asked. A code
    needs the recipient's mail address."""
    needed = bool(is_sensitive) or bool(asked)
    if needed and not recipient_email:
        raise LinkError('This link asks for a one-time code, so it needs the recipient\'s mail address.',
                        'email_needed')
    return needed


def may_make(roles, maker_roles):
    """Whether a person may make links: they hold one of the roles in the setting."""
    return bool(set(roles or ()) & set(maker_roles or ()))


# ---------- what a visitor meets ----------

def refusal(state, expires_at, now, downloads_used, downloads_allowed):
    """Why a link hands nothing over, as a refusal code, or None while it is open, in time and within its
    downloads."""
    if state == REVOKED:
        return 'link_revoked'
    if state == LOCKED:
        return 'link_locked'
    if state != OPEN or expires_at is None or now > expires_at:
        return 'link_ended'
    if int(downloads_used or 0) >= int(downloads_allowed or 0):
        return 'download_limit'
    return None


def shown_state(state, expires_at, now):
    """The state its maker is shown: a link still `Open` after its time reads as ended."""
    if state == OPEN and expires_at is not None and now > expires_at:
        return SHOWN[ENDED]
    return SHOWN.get(state, SHOWN[ENDED])


def changed(sha256_then, size_then, sha256_now, size_now):
    """Whether the file is no longer the one the link was made for."""
    return int(size_then or 0) != int(size_now or 0) or not same(sha256_then, sha256_now)


def user_agent(value):
    """The browser's user agent as the record keeps it: printable characters only, cut to a safe length."""
    text = re.sub(r'[^\x20-\x7e]', '', str(value or ''))
    return text[:USER_AGENT_MAX]


def address(value):
    """The visitor's network address as the record keeps it: an IPv4 or IPv6 address as text, else empty."""
    text = str(value or '').strip()
    return text if len(text) <= ADDRESS_MAX and re.fullmatch(r'[0-9A-Fa-f:.]{2,45}', text) else ''


def mask_email(value):
    """A mail address as the link page shows it: its first character and its domain."""
    name, _, domain = str(value or '').partition('@')
    return f'{name[:1]}***@{domain}' if name and domain else ''


def file_name(path):
    """The file's name as the page shows it and the browser saves it: the last part of its path, without control
    characters, quotes or slashes; never empty."""
    name = str(path or '').replace('\\', '/').rsplit('/', 1)[-1]
    name = re.sub(r'[\x00-\x1f\x7f"<>|:*?]', '', name).strip(' .')
    return name[:200] or 'file'


def valid_text(days, expires_at):
    """The line that goes under a link in mail and chat (owner, 4 December 2026): how long, and the end date."""
    day = f'{expires_at.day} {expires_at:%B %Y}'
    return f"This link is valid for {days} day{'s' if days != 1 else ''}, until {day}."


def address_of(base_url, secret_token):
    """The address a recipient opens: our page, the secret in the fragment (never sent in a request line)."""
    return f"{str(base_url).rstrip('/')}{PAGE_PATH}#{secret_token}"
