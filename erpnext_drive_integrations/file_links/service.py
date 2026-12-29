"""Our own link page on the site (P182; owner, 4 December 2026). The rules are in `rules.py`; the signed-in calls
are in `api.py`, the link page's open calls in `public.py`, and the Drive side in `drive_files.py` (P181).

The flow:
1. A signed-in person who holds one of the maker roles (`make`) names a file in a project's Drive space that they
   may read (the photo store's rule: the folders of their own sites in that project). The server reads the file
   through once for its SHA-256 and size, and writes the link: the file's place and Drive id, who made it, for whom,
   when it ends, how many downloads it allows, whether it asks for a one-time code, and the proof. The answer never
   holds the address (`with_address` adds it for the maker while the link is open), so no kept answer holds it.
2. The recipient opens `/file-link#<secret>`. The page reads the secret from the fragment and asks `look`: the
   file's name and size, the end date, whether a code is needed, and the notice that openings are recorded.
3. For a link that asks for a code, `send_code` mails a 6-digit code to the recipient's address on the link. An ordinary
   file made for one mail address asks for none of the first browser that downloads it, and for one of every other
   (`rules.asks_code`; owner, 29 December 2026); that code may go to a colleague at the recipient's mail domain.
   One of our own people who is signed in and may open the file (`who_opens`) gets an ordinary one through `open_sent`, without a code: it neither takes the
   recipient's first browser nor one of their downloads.
4. `download` checks the link, the code, and then the file itself: it is read from Drive with the store's account
   into a temporary spool (memory first, then a temporary file that is deleted when the answer is sent), its
   SHA-256 and size are compared with the proof, and only then is it handed over. A file changed since the link
   was made is refused, unless the link says "always the latest".
5. Every look, code and download writes one row of the download record (File Link Event), which nothing changes.

The open calls never raise for a refusal: they answer `{ok: false, code, message}`, so the record's row and the
count of wrong codes are kept with the answer.

**Site config:** `cloud_features.file_links` (true switches the feature on; off otherwise) and the photo store's
`drive_store` (the Drive account the files are read with). No key of its own: the keyed hashes use the site's
encryption key.

**Refusal codes** of the signed-in calls: `not_available`, `not_signed_in`, `not_allowed`, `rate_limited`,
`no_access`, `path_invalid`, `file_not_found`, `file_too_large`, `drive_unavailable`, `for_whom_needed`,
`email_invalid`, `email_needed`, `contact_not_found`, `days_out_of_range`, `downloads_out_of_range`, `not_found`,
`not_open`, and the request log's. Of the open calls: `not_available`, `rate_limited`, `link_not_found`,
`link_ended`, `link_revoked`, `link_locked`, `download_limit`, `open_again`, `code_needed`, `code_expired`, `wrong_code`,
`code_not_needed`, `address_not_allowed`, `mail_failed`, `file_changed`, `file_gone`, `file_too_large`, `drive_unavailable`.

A file sent in chat, and a project's Drive space in the app, are in `inside.py` (signed-in people only).
"""
import json
import secrets
import tempfile
from datetime import timedelta

import frappe
from frappe.utils import get_datetime, get_url, now_datetime

from erpnext_drive_integrations.file_links import quiet
from erpnext_drive_integrations.drive_store import drive
from erpnext_drive_integrations.file_links import drive_files, rules, times
from erpnext_drive_integrations.phone_app import crash, signup

DOCTYPE, EVENT = rules.DOCTYPE, rules.EVENT
HOUR, DAY = 3600, 86400
MB = 1024 * 1024
SPOOL_MEMORY = 8 * MB     # a file up to this size never touches the disk on its way through
THROUGH = ('Desk', 'Phone app', 'Mail', 'ERP mail', 'Chat', 'Telegram', 'Other')
LINK_FIELDS = ['name', 'state', 'made_by', 'for_whom', 'contact', 'recipient_email', 'recipients', 'reference_doctype',
               'reference_name', 'sent_through', 'project',
               'path', 'file_name', 'size', 'sha256', 'made_at', 'expires_at', 'ends_utc', 'days', 'downloads_allowed',
               'downloads_used', 'needs_code', 'always_latest', 'last_download_at', 'revoked_by', 'revoked_at',
               'inside_only', 'chat_room', 'chat_room_name', 'chat_private']


def feature_on():
    """The feature switch `file_links` in cloud_features: off unless it is set to true."""
    return (frappe.conf.get('cloud_features') or {}).get('file_links') is True


def require_feature():
    if not feature_on():
        refuse(rules.MESSAGES['not_available'], 'not_available', frappe.PermissionError)


def refuse(message, code, exc=None):
    crash.refuse(message, code, exc)


def again(call, times=2):
    """Runs a call that may be repeated. Another call changed a row after this one began to read: the database refuses this one and
    nothing of it stands, so it runs again on what is there now. Refused every time, the caller is told to repeat (`in_progress`)."""
    from erpnext_drive_integrations.custom_hr import request_log
    for left in reversed(range(times)):
        try:
            return call()
        except request_log._busy():
            frappe.db.rollback()
            if not left:
                request_log.in_progress()


def refuse_error(error, exc=None):
    refuse(str(error), error.code, exc)


def settings():
    values = {}
    if frappe.db.exists('DocType', rules.SETTINGS_DOCTYPE):
        for spec in rules.SETTINGS + rules.TEXT_SETTINGS:
            values[spec['key']] = frappe.db.get_single_value(rules.SETTINGS_DOCTYPE, spec['key'])
            # Frappe reads a box that was never filled (a setting that came with an update) as 0. Where 0 is a choice
            # of the admin's, only a stored 0 is that choice; else the update would switch the thing off unseen.
            if spec.get('empty_is_default') and not values[spec['key']]:
                stored = (frappe.db.get_singles_dict(rules.SETTINGS_DOCTYPE, cast=False) or {}).get(spec['key'])
                values[spec['key']] = None if stored in (None, '') else values[spec['key']]
    return rules.settings_from(values)


def secret():
    return signup.secret()


def _insert(doc):
    doc.flags.file_links_service = True
    return doc.insert(ignore_permissions=True)


def _save(doc):
    doc.flags.file_links_service = True
    doc.save(ignore_permissions=True)


def _lock(name):
    return frappe.get_doc(DOCTYPE, name, for_update=True)


def _is_admin(user):
    return signup.holds_role(user, signup.ADMIN_ROLE)


# ---------- the signed-in calls ----------

def require_maker(user, values):
    """Who may make links is a setting: the person holds one of its roles."""
    if not rules.may_make(frappe.get_roles(user), rules.lines(values['maker_roles'])):
        refuse('Your role does not make links. Ask the admin.', 'not_allowed', frappe.PermissionError)


def readable_file(user, project, path):
    """The file a person names, when they may read it: a path inside one of their own site folders of the
    project's Drive space (the photo store's rule). Answers what Drive says about it (`drive_files.resolve`)."""
    from erpnext_drive_integrations.drive_store import api as store
    try:
        path = drive.clean_path(path)
    except ValueError:
        path = ''
    if not project or not path:
        refuse('This file path is not valid.', 'path_invalid')
    try:
        store.require_folder(path, store.project_folders(project, user))
    except frappe.PermissionError:
        refuse('You do not have access to this file.', 'no_access', frappe.PermissionError)
    space_id = frappe.db.get_value('Drive Project Space', {'project': project}, 'space_id')
    if not space_id:
        refuse('This file was not found in Drive.', 'file_not_found', frappe.DoesNotExistError)
    try:
        return drive_files.resolve(space_id, path)
    except drive_files.FileGone:
        refuse('This file was not found in Drive.', 'file_not_found', frappe.DoesNotExistError)
    except (drive.DriveError, ValueError) as error:
        quiet.log('File links: Drive could not be asked about a file', error)
        refuse(rules.MESSAGES['drive_unavailable'], 'drive_unavailable')


def proof(found, values, into=None):
    """The file's SHA-256 and size, read through once (the proof a link keeps), or a refusal: larger than
    `max_file_mb`, gone, or Drive cannot be asked. `into` receives the bytes that were fingerprinted."""
    limit = values['max_file_mb'] * MB
    if found['size'] > limit:
        refuse(f"This file is larger than {values['max_file_mb']} MB, the most a link hands over.", 'file_too_large')
    from erpnext_drive_integrations.file_links import kinds
    head = kinds.Head(into)
    try:
        sha256, size = drive_files.fingerprint(found['space_id'], found['path'], limit, into=head)
        kinds.remember(sha256, head.bytes)
        return sha256, size
    except drive_files.TooLarge:
        refuse(f"This file is larger than {values['max_file_mb']} MB, the most a link hands over.", 'file_too_large')
    except drive_files.FileGone:
        refuse('This file was not found in Drive.', 'file_not_found', frappe.DoesNotExistError)
    except drive.DriveError as error:
        quiet.log('File links: Drive could not hand a file over for its fingerprint', error)
        refuse(rules.MESSAGES['drive_unavailable'], 'drive_unavailable')


def make(project=None, path=None, for_whom=None, recipient_email=None, contact=None, days=None, downloads=None,
         needs_code=None, always_latest=None, through=None, request_id=None, file=None, any_role=False,
         recipients=None, reference=None, mail=None, erp=None):
    """A new link for one recipient to one file. The answer names the link and what it promises; the address is
    added by `with_address`.

    For mail and ERP attachments (P17, P20; `mail_links.py`, never a caller from outside): `file` is a file the
    caller has already checked the person may read (as `drive_files.resolve` answers it, with its `sha256` when
    the caller holds the proof), `any_role` leaves the maker roles out (a document mailed from the ERP: the ERP's
    own permission to mail that record decides), `recipients` are the mail's recipients this link is for and
    `reference` the ERP record it was sent with.

    `mail` (`mail_sending.py`): (sending, hand-over, inside, the seconds until it leaves). The mail was counted, so its links are not. Inside: for all our
    own people, opened after sign-in at `/received-file` and never by the link page; it needs no code, counts no downloads
    and lives as long as mail is kept.

    `erp` (`erp_queue.py`): {mail, user, person, person_only} of a mail of the ERP. It leaves by a job, so who wrote it is named;
    `person` is the colleague it was sent to, and `person_only` (a payslip) lets nobody else open it, not even its sender."""
    require_feature()
    user = erp['user'] if erp else crash.require_user()
    values = settings()
    sending, hand_over, inside, wait = mail or (None, None, False, 0)
    if mail:
        pass
    elif any_role and not erp:      # a mail of the ERP was counted where a person wrote it (`erp_mail.check`)
        signup.limited('file-link-erp-mail', user, DAY, values['erp_mail_links_per_person_day'])
    else:
        require_maker(user, values)
        signup.limited('file-link-make', user, DAY, values['links_per_person_day'])
    try:
        whom = rules.for_whom(for_whom)
        address = rules.email(recipient_email, rules.ERP_EMAIL if erp else rules.EMAIL)
        life = rules.link_days(days, values)
        if inside:
            from erpnext_drive_integrations.file_links import intake
            life = intake.keep_days()
        allowed = rules.downloads(downloads, values)
    except rules.LinkError as error:
        refuse_error(error)
    if contact:
        row = frappe.db.get_value('Contact', contact, ['name', 'email_id'], as_dict=True)
        if not row:
            refuse('This contact was not found.', 'contact_not_found', frappe.DoesNotExistError)
        contact = row.get('name')
        if not address and row.get('email_id'):
            address = str(row.get('email_id')).strip().lower()
    found = file or readable_file(user, project, path)
    try:
        code = not inside and rules.needs_code(rules.flag(needs_code), rules.sensitive(
            found['path'], rules.lines(values['sensitive_words'])), address)
    except rules.LinkError as error:
        refuse_error(error)
    if found['size'] > values['max_file_mb'] * MB:
        refuse(f"This file is larger than {values['max_file_mb']} MB, the most a link hands over.", 'file_too_large')
    sha256, size = (found['sha256'], found['size']) if found.get('sha256') else proof(found, values)
    now = now_datetime()
    ends = now + timedelta(days=life, seconds=wait)       # a mail that is sent later: its days begin when it leaves
    seed = secrets.token_urlsafe(32)
    from erpnext_drive_integrations.file_links import kept_files, who_opens
    doc = _insert(frappe.get_doc({
        'doctype': DOCTYPE, 'state': rules.OPEN, 'made_by': user, 'made_at': now, 'for_whom': whom,
        'contact': contact or None, 'recipient_email': address, 'sent_through': through if through in THROUGH else 'Desk',
        'recipients': '\n'.join(recipients or ()) or None,
        'reference_doctype': reference[0] if reference else None,
        'reference_name': reference[1] if reference else None, 'project': project or None, 'space_id': found['space_id'], 'path': found['path'], 'file_id': found['file_id'],
        'file_name': rules.file_name(found.get('name') or found['path']), 'size': size, 'sha256': sha256, 'drive_etag': found['etag'],
        'drive_checksum': found['checksum'], 'days': life, 'expires_at': ends, 'ends_utc': times.real(ends),
        'downloads_allowed': allowed, 'downloads_used': 0, 'needs_code': 1 if code else 0,
        'always_latest': 1 if rules.flag(always_latest) else 0, 'code_tries_used': 0, 'request_id': request_id,
        'inside_only': 1 if inside else 0, 'first_browser': 1 if values['first_browser'] and address and not code else 0,
        **({'mail_sending': sending, 'mail_hand_over': hand_over} if mail else {}),
        **({'erp_mail': erp['mail'], 'person': erp['person'], 'person_only': int(erp['person_only'])} if erp else {}),
        # The mail server's filter names a link that is sent on by this plain hash (`who_opens.sent_on`).
        'link_digest': kept_files.digest(rules.token(secret(), seed)), **who_opens.begin([*(recipients or ()), address], bool(mail)),
        'token_seed': seed, 'token_digest': rules.token_digest(secret(), rules.token(secret(), seed))}))
    if not doc.always_latest:
        from erpnext_drive_integrations.file_links import sent_files
        sent_files.went_out(doc.space_id, doc.file_id, doc.path, doc.file_name, doc.sha256, doc.size)
    return _shown(dict({key: doc.get(key) for key in LINK_FIELDS}, name=doc.name), times.utc_now())


def _shown(row, now):
    """A link as its maker (or the admin) is shown it: no seed, no hash, nothing of Drive but the file's place."""
    state, end = life(row)
    ends = times.site(end) if end else None
    return {'link': row.get('name'), 'state': rules.shown_state(state, end, now),
            'for_whom': row.get('for_whom'), 'contact': row.get('contact'),
            'recipient_email': row.get('recipient_email'), 'recipients': rules.lines(row.get('recipients')),
            'reference_doctype': row.get('reference_doctype'), 'reference_name': row.get('reference_name'),
            'through': row.get('sent_through'),
            'project': row.get('project'),
            # A file of an ERP record has no place its maker named: its place in Drive is not answered.
            'path': row.get('path') if row.get('project') else '', 'file_name': row.get('file_name'),
            'size': int(row.get('size') or 0), 'sha256': row.get('sha256'), 'made_by': row.get('made_by'),
            'made_at': str(row.get('made_at') or ''), 'valid_until': str(ends or ''),
            'valid_text': rules.valid_text(int(row.get('days') or 0), ends) if ends else '',
            'downloads_allowed': int(row.get('downloads_allowed') or 0),
            'downloads_used': int(row.get('downloads_used') or 0), 'needs_code': bool(row.get('needs_code')),
            'always_latest': bool(row.get('always_latest')), 'inside': bool(row.get('inside_only')),
            'room': row.get('chat_room') or None, 'room_name': row.get('chat_room_name') or None}


def in_chat(row):
    return bool(row.get('inside_only')) and row.get('sent_through') == 'Chat'


def life(row):
    """A link's state and end now, `(state, ends in UTC or None)`. A file sent in chat has no end while the setting `chat_link_days`
    is 0, whenever it was sent: what its row says of an end counts again when a number is set. A withdrawn link stays withdrawn.
    A mail's link for our own people is `inside_only` too, but keeps its own end."""
    state, ends = row.get('state'), times.ends(row)
    if in_chat(row) and state in (rules.OPEN, rules.ENDED) and settings()['chat_link_days'] == 0:
        return rules.OPEN, None
    return state, ends


def _full(row, user):
    """A file of a chat between people has its name, size and fingerprint only for the person who sent it; the lists keep them out."""
    kept = row.get('chat_private') if row.get('made_by') == user else None
    if not kept:
        return row
    kept = json.loads(kept)
    return {**{k: row.get(k) for k in LINK_FIELDS}, 'file_name': kept['name'], 'size': kept['size'], 'sha256': kept['sha256']}


def _mail_fields():
    """New code may run for some minutes before `bench migrate`."""
    return [name for name in ('mail_sending', 'erp_mail') if frappe.db.has_column(DOCTYPE, name)]


def with_address(answer):
    """A link's answer with its address, for the person who made it and only while it is open (so a kept answer
    or a list read by someone else never holds the secret). An inside link (a file sent in chat, `inside.py`) has
    no secret and no page: its address is the signed-in call that opens it for the people in the room. The address of a link
    that went out with a mail is shown to nobody: only the mail server's filter gets it (`mail_server.py`); that of a file sent
    through the bot goes to its person in Telegram only (`telegram_links.py`)."""
    out = dict(answer or {})
    row = out.get('link') and frappe.db.get_value(DOCTYPE, {'name': out['link'], 'made_by': frappe.session.user},
                                                  times.fields(DOCTYPE, ['state', 'expires_at', 'ends_utc', 'token_seed',
                                                                         'inside_only', 'sent_through', 'outside_contact', *_mail_fields()]), as_dict=True)
    if row and not row.get('mail_sending') and not row.get('outside_contact') and not row.get('erp_mail') and rules.shown_state(*life(row), times.utc_now()) == rules.SHOWN[rules.OPEN]:
        if row.get('inside_only'):
            from erpnext_drive_integrations.file_links import inside_rules
            out['address'] = inside_rules.inside_address(get_url(), out['link'])
        else:
            out['address'] = rules.address_of(get_url(), rules.token(secret(), row.get('token_seed')))
    return out


def mine(start=0):
    """The signed-in person's own links, newest first, 30 at a time, each with its address while it is open."""
    require_feature()
    user = crash.require_user()
    now = times.utc_now()
    rows = frappe.get_all(DOCTYPE, filters={'made_by': user}, fields=times.fields(DOCTYPE, LINK_FIELDS))
    rows = sorted(rows, key=lambda row: (get_datetime(row['made_at']), row['name']), reverse=True)
    start = max(int(start or 0), 0) if str(start or '0').isdigit() else 0
    return {'links': [with_address(_shown(_full(row, user), now)) for row in rows[start:start + rules.PAGE]],
            'more': len(rows) > start + rules.PAGE}


def _own_link(link, user):
    """A link its maker or the admin may see; anything else reads as not found."""
    row = link and frappe.db.get_value(DOCTYPE, link, times.fields(DOCTYPE, LINK_FIELDS), as_dict=True)
    if not row or (row.get('made_by') != user and not _is_admin(user)):
        refuse('This link was not found.', 'not_found', frappe.DoesNotExistError)
    return row


def revoke(link=None):
    """Its maker (or the admin) withdraws a link: nothing is handed over from now on. The record stays."""
    require_feature()
    user = crash.require_user()
    _own_link(link, user)
    doc = _lock(link)
    now = now_datetime()
    if doc.state == rules.REVOKED or rules.shown_state(*life(doc), times.utc_now()) == rules.SHOWN[rules.ENDED]:
        refuse('This link is no longer open.', 'not_open')
    doc.state, doc.revoked_by, doc.revoked_at = rules.REVOKED, user, now
    doc.code_digest = doc.code_expires_at = doc.code_ends_utc = None
    _save(doc)
    if doc.get('outside_contact'):
        from erpnext_drive_integrations.file_links import telegram_links
        telegram_links.bot('withdrawn', doc.name, user)
    return {'code': 'done', 'link': doc.name, 'state': rules.SHOWN[rules.REVOKED]}


def record(link=None, start=0):
    """The download record of a link, for its maker or the admin: every look, code and download, oldest first."""
    require_feature()
    user = crash.require_user()
    row = _own_link(link, user)
    mine = row.get('made_by') == user
    events = frappe.get_all(EVENT, filters={'link': link},
                            fields=times.fields(EVENT, ['name', 'kind', 'at', 'address', 'user_agent', 'code', 'outcome', 'sha256',
                                                        'size', 'opened_by', 'opened_private', 'code_to']))
    events = sorted(events, key=lambda e: (get_datetime(e['at']), e['name']))
    start = max(int(start or 0), 0) if str(start or '0').isdigit() else 0
    return {'link': _shown({k: _full(row, user).get(k) for k in LINK_FIELDS}, times.utc_now()),
            'events': [{'kind': e['kind'], 'at': str(e['at']), 'address': e.get('address') or '',
                        'user_agent': e.get('user_agent') or '', 'code': e.get('code') or rules.CODE_NONE,
                        'outcome': e.get('outcome') or 'ok', 'sha256': e.get('sha256') or '',
                        'size': int(e.get('size') or 0), 'by': e.get('opened_by') or (mine and e.get('opened_private')) or None,
                        'code_to': e.get('code_to') or None}
                       for e in events[start:start + 200]],
            'more': len(events) > start + 200}


# ---------- the link page's open calls ----------

def _no(code, **more):
    return dict({'ok': False, 'code': code, 'message': rules.MESSAGES[code]}, **more)


def _visitor():
    """The visitor's address as the proxy gives it (Frappe's `request_ip`) and their browser's user agent."""
    header = getattr(frappe, 'get_request_header', None)
    return (rules.address(getattr(frappe.local, 'request_ip', None)),
            rules.user_agent(header('User-Agent') if header else ''))


def _event(link, kind, outcome='ok', code=rules.CODE_NONE, sha256=None, size=None, opened_by=None, private=False, code_to=None):
    """One row of the download record. Nothing changes it afterwards. `opened_by` is the signed-in person, for an
    inside link (a visitor of the link page has no name). `private`: a chat between people; who opened it is then shown to the
    sender only, and the row says nothing else that tells it. `code_to`: the address the code went to."""
    address, agent = ('', '') if private else _visitor()
    _insert(frappe.get_doc({'doctype': EVENT, 'link': link, 'kind': kind, 'at': now_datetime(), 'address': address,
                            'user_agent': agent, 'code': code, 'outcome': outcome, 'sha256': None if private else sha256, 'size': None if private else size,
                            'opened_by': None if private else opened_by, 'opened_private': opened_by if private else None, 'code_to': code_to}))


def _find(token):
    """The link a visitor's secret opens, by its keyed hash; None for anything else."""
    token = rules.read_token(token)
    row = token and frappe.db.get_value(DOCTYPE, {'token_digest': rules.token_digest(secret(), token)},
                                        ['name', 'inside_only'], as_dict=True)
    # An inside link (a file sent in chat) has no secret; should one ever match, the page still opens nothing.
    return row.get('name') if row and not row.get('inside_only') else None


def _enter(token, what, values):
    """The start of every open call: the switch, the limit by address, the link, the limit by link. Answers
    (link name, None) or (None, refusal)."""
    if not feature_on():
        return None, _no('not_available')
    address, _ = _visitor()
    if not signup.count(f'file-link-{what}-address', address, HOUR, values[f'{what}s_per_address_hour']):
        return None, _no('rate_limited')
    name = _find(token)
    if not name:
        return None, _no('link_not_found')
    if not signup.count(f'file-link-{what}-link', name, HOUR, values[f'{what}s_per_link_hour']):
        return None, _no('rate_limited')
    return name, None


def _refusal(doc):
    return rules.refusal(doc.state, times.ends(doc), times.utc_now(), doc.downloads_used, doc.downloads_allowed)


def _closed(doc, browser):
    """Why this browser gets nothing, as a refusal code, or None."""
    from erpnext_drive_integrations.file_links import telegram_links
    return _refusal(doc) or telegram_links.problem(doc, browser)


def _asks_code(doc, browser):
    """Whether this browser needs the code (`rules.asks_code`)."""
    given = rules.read_browser(browser)
    return rules.asks_code(doc.needs_code, doc.get('first_browser'), doc.get('browser_digest'),
                           given and rules.browser_digest(secret(), doc.name, given))


def _code_way_closed(doc, values):
    """Too many wrong codes. Where the first browser needs none, it goes on; only the code opens nothing any more."""
    return bool(doc.get('first_browser')) and not rules.tries_left(doc.code_tries_used, values['code_tries'])


def look(token=None, browser=None):
    """What the link page shows before the download: the file's name and size, until when the link is valid,
    whether this browser needs a code (the masked address it goes to, and whether a colleague may get it), and the
    recording notice."""
    values = settings()
    name, no = _enter(token, 'look', values)
    if no:
        return no
    doc = frappe.get_doc(DOCTYPE, name)
    asks = _asks_code(doc, browser)
    code = _closed(doc, browser) or ('link_locked' if asks and _code_way_closed(doc, values) else None)
    _event(name, rules.LOOK, code or 'ok')
    if code:
        return _no(code)
    return {'ok': True, 'name': doc.file_name, 'size': int(doc.size or 0), 'valid_until': str(times.shown(doc)),
            'needs_code': asks, 'sent_to': rules.mask_email(doc.recipient_email) if asks else '',
            'colleagues': asks and rules.colleagues(doc.recipient_email, doc.needs_code, values['public_mail_domains']),
            'downloads_left': int(doc.downloads_allowed or 0) - int(doc.downloads_used or 0),
            'always_latest': bool(doc.always_latest), 'notice': values['notice'],
            **({'telegram': True} if doc.get('outside_contact') else {})}


def _mail_code(to, value, minutes):
    """The one-time code's mail. A test copy mutes all mail; there this one mail goes out through the dedicated
    test account (`cloud_test_form_smtp`, as the onboarding forms do), marked TEST, and only to an address on the
    site's short list `cloud_test_mail_to` (owner, 6 December 2026). Any other address fails as `mail_failed`."""
    subject = 'Your one-time code for a file sent to you'
    message = (f'<p>Your code is <b>{value}</b>. It is valid for {minutes} minutes and works once.</p>'
               '<p>If you did not ask for it, ignore this mail: without the link nobody can use it.</p>')
    if frappe.conf.get('cloud_test_copy') or frappe.conf.get('onboarding_test_copy'):
        smtp = frappe.conf.get('cloud_test_form_smtp')
        allowed = {str(address).strip().lower() for address in frappe.conf.get('cloud_test_mail_to') or []}
        if not smtp or str(to).strip().lower() not in allowed:
            raise frappe.ValidationError('A test copy mails a code only to an address on its short list.')
        from erpnext_drive_integrations.onboarding import respond
        respond.send_test_form_email(smtp, to, '[TEST] ' + subject,
                                     '<p style="color:#b00020"><b>TEST SYSTEM</b>: this message comes from a test '
                                     'copy.</p>' + message)
        return
    frappe.sendmail(recipients=[to], subject=subject, message=message, delayed=False)


def send_code(token=None, browser=None, address=None):
    """Mail a new one-time code to the recipient's address on the link, or to `address` when that is a colleague's
    (`rules.code_address`). Only its keyed hash is kept; an earlier code stops working."""
    values = settings()
    name, no = _enter(token, 'look', values)
    if no:
        return no
    doc = _lock(name)
    ours = doc.get('outside_contact')       # a file sent through the bot: the code goes into that person's chat
    code = (_closed(doc, browser) or (None if (doc.recipient_email or ours) and _asks_code(doc, browser) else 'code_not_needed')
            or ('link_locked' if _code_way_closed(doc, values) else None))
    to = None
    if not code and not ours:
        try:
            to = rules.code_address(doc.recipient_email, address, doc.needs_code, values['public_mail_domains'])
        except rules.LinkError:
            code = 'address_not_allowed'
    if not code and not signup.count('file-link-code', name, HOUR, values['codes_per_link_hour']):
        code = 'rate_limited'
    if code:
        if code != 'rate_limited':
            _event(name, rules.REFUSED, code)
        return _no(code)
    minutes = values['code_minutes']
    if ours:
        from erpnext_drive_integrations.file_links import telegram_links
        return telegram_links.send_code(doc, minutes)
    value = rules.new_code(secrets.randbelow(1000000))
    ends = times.utc_now() + timedelta(minutes=minutes)
    # Kept before it is mailed: sending commits, which frees the lock, and from then on another call must find the truth.
    ours = rules.code_digest(secret(), name, value)
    doc.code_digest, doc.code_expires_at, doc.code_ends_utc, doc.code_to = ours, times.site(ends), ends, to
    _save(doc)
    try:
        _mail_code(to, value, minutes)
    except Exception as error:  # noqa: BLE001 - whatever the mail server said, the visitor is told to try again
        quiet.log('File links: the one-time code could not be mailed', error)
        doc = _lock(name)
        if doc.code_digest == ours:
            doc.code_digest = doc.code_expires_at = doc.code_ends_utc = None
            _save(doc)
        _event(name, rules.REFUSED, 'mail_failed', code_to=to)
        return _no('mail_failed')
    _event(name, rules.CODE_SENT, code_to=to)
    return {'ok': True, 'sent_to': rules.mask_email(to), 'minutes': minutes}


def _fetch(doc, values):
    """The file behind a link, read into a spool and compared with the link's proof. Answers (spool, sha256, size,
    None), or (None, None, None, refusal code)."""
    spool = tempfile.SpooledTemporaryFile(max_size=SPOOL_MEMORY)
    sha256 = size = None
    try:
        sha256, size = drive_files.fingerprint(doc.space_id, doc.path, values['max_file_mb'] * MB, into=spool)
        problem = None
    except drive_files.TooLarge:
        problem = 'file_too_large'
    except drive_files.FileGone:
        problem = 'file_gone'
    except (drive.DriveError, ValueError) as error:
        quiet.log('File links: Drive could not hand a file over', error)
        problem = 'drive_unavailable'
    if not problem and not doc.always_latest and rules.changed(doc.sha256, doc.size, sha256, size):
        problem = 'file_changed'
    if problem in ('file_changed', 'file_gone') and not doc.always_latest and not doc.get('chat_room'):
        # Changed, moved or deleted since: the version that was sent is handed over (sent_files.py; 29 December 2026).
        from erpnext_drive_integrations.file_links import sent_files
        try:
            if sent_files.sent_version(doc.file_id, doc.sha256, doc.size, values['max_file_mb'] * MB, spool,
                                       deleted=bool(values['link_after_delete'])):
                sha256, size, problem = doc.sha256, int(doc.size or 0), None
        except drive.DriveError as error:
            quiet.log('File links: Drive could not hand a file over', error)
            problem = 'drive_unavailable'
    if problem:
        spool.close()
        return None, None, None, problem
    return spool, sha256, size, None


def company_link(token):
    """The name of the link for our own people in a mail that this secret opens (`mail_sending.py`), or None. The link page
    never opens one (`_find`), and this never opens another."""
    token = rules.read_token(token)
    row = token and _mail_fields() and frappe.db.get_value(
        DOCTYPE, {'token_digest': rules.token_digest(secret(), token)}, ['name', 'inside_only', *_mail_fields()], as_dict=True)
    return row.get('name') if row and row.get('inside_only') and (row.get('mail_sending') or row.get('erp_mail')) else None


def open_company(token=None, user=None):
    """The file behind the link for our own people in a mail, for who sent it and who has a mailbox it was sent to (`who_opens`);
    recorded with the name. Answers as `download`, also with `no_access` and `mailbox_unknown`."""
    return _open_signed_in(token, company_link, user)


def open_sent(token=None):
    """An ordinary file behind an outside recipient's link, for one of our own people who is signed in and may open it (`who_opens`:
    who sent it, who has a mailbox it was sent to, or was sent it on): no code, and neither the recipient's first browser nor one of
    their downloads is used up. A file that always asks for the code asks here too (`code_needed`). Answers as `open_company`."""
    return _open_signed_in(token, _find)


def _open_signed_in(token, find, user=None):
    from erpnext_drive_integrations.file_links import kept_files, who_opens
    require_feature()
    user = user or crash.require_user()
    if not kept_files.colleague(user):
        refuse('You do not have access to this file.', 'no_access', frappe.PermissionError)
    values = settings()
    signup.limited('file-fetch', user, HOUR, values['fetches_per_person_hour'])
    name = find(token)
    if not name:
        return _no('link_not_found')
    doc = frappe.get_doc(DOCTYPE, name)
    problem = who_opens.may_open(who_opens.SENT, name, user) or rules.refusal(doc.state, times.ends(doc), times.utc_now(), 0, 1) or ('code_needed' if doc.needs_code else None)
    if not problem:
        spool, sha256, size, problem = _fetch(doc, values)
    if problem:
        _event(name, rules.REFUSED, problem, opened_by=user)
        return _no(problem)
    _event(name, rules.DOWNLOAD, 'ok', rules.CODE_NONE, sha256, size, opened_by=user)
    spool.seek(0)
    return {'ok': True, 'file': spool, 'name': doc.file_name, 'size': size, 'sha256': sha256}


def download(token=None, code=None, browser=None):
    """Hand the file over, or say why not. Answers `{ok: false, code, message}` or `{ok: true, file, name, size,
    sha256}`, where `file` is an open temporary spool holding exactly the bytes that were fingerprinted; the
    caller sends it and closes it."""
    values = settings()
    name, no = _enter(token, 'download', values)
    if no:
        return no
    doc = _lock(name)   # one download of a link at a time, so its downloads are counted exactly
    now = now_datetime()
    problem = _closed(doc, browser)
    if problem:
        _event(name, rules.REFUSED, problem)
        return _no(problem)
    said, code_to = rules.CODE_NONE, None
    if _asks_code(doc, browser):
        if _code_way_closed(doc, values):
            _event(name, rules.REFUSED, 'link_locked')
            return _no('link_locked')
        problem = rules.code_outcome(code, doc.code_digest, times.code_ends(doc), times.utc_now(), secret(), name)
        if problem == 'wrong_code':
            doc.code_tries_used = int(doc.code_tries_used or 0) + 1
            left = rules.tries_left(doc.code_tries_used, values['code_tries'])
            if not left:
                if not doc.get('first_browser'):
                    doc.state, doc.locked_at = rules.LOCKED, now
                doc.code_digest = doc.code_expires_at = doc.code_ends_utc = None
                problem = 'link_locked'
            _save(doc)
            _event(name, rules.WRONG_CODE, problem, rules.CODE_WRONG, code_to=doc.get('code_to'))
            return _no(problem, tries_left=left)
        if problem:
            _event(name, rules.REFUSED, problem)
            return _no(problem, **({'message': rules.TELEGRAM_CODE} if problem == 'code_needed' and doc.get('outside_contact') else {}))
        said, code_to = rules.CODE_RIGHT, doc.get('code_to')
    spool, sha256, size, problem = _fetch(doc, values)
    if problem:
        _event(name, rules.REFUSED, problem, said, code_to=code_to)
        return _no(problem)
    if (doc.get('first_browser') or doc.get('outside_contact')) and not doc.get('browser_digest'):
        # A caller that brings no secret is remembered as nobody: then every later download needs the code.
        doc.browser_digest = rules.browser_digest(secret(), name, rules.read_browser(browser) or secrets.token_urlsafe(32))
    doc.downloads_used = int(doc.downloads_used or 0) + 1
    doc.last_download_at = now
    if said == rules.CODE_RIGHT:        # the first browser, which needs none, gives the others no new tries
        doc.code_tries_used = 0
        doc.code_digest = doc.code_expires_at = doc.code_ends_utc = None   # a code works once
    _save(doc)
    _event(name, rules.DOWNLOAD, 'ok', said, sha256, size, code_to=code_to)
    if doc.get('outside_contact') and doc.downloads_used == 1:
        from erpnext_drive_integrations.file_links import telegram_links
        telegram_links.bot('downloaded', name)
    spool.seek(0)
    return {'ok': True, 'file': spool, 'name': doc.file_name, 'size': size, 'sha256': sha256}


# ---------- the hourly job ----------

def sweep():
    """Hourly: a link still `Open` after its time becomes `Ended`, so the Desk shows what the page already answers. One that
    goes on shows its end in the site's time, also after the time zone was changed. Nothing is deleted."""
    if not feature_on():
        return 0
    now, done, migrated = times.utc_now(), 0, times.migrated(DOCTYPE)
    no_end = settings()['chat_link_days'] == 0
    for row in frappe.get_all(DOCTYPE, filters={'state': rules.OPEN}, fields=times.fields(DOCTYPE, ['name', 'expires_at', 'ends_utc', 'days', 'inside_only', 'sent_through'])):
        ends = times.ends(row)
        if in_chat(row) and (no_end or not ends and row.get('days') == 0):
            continue        # a file in chat without an end
        if ends and ends >= now:
            if migrated and (not row.get('ends_utc') or get_datetime(row['expires_at']) != times.site(ends)):
                frappe.db.set_value(DOCTYPE, row['name'], {'ends_utc': ends, 'expires_at': times.site(ends)}, update_modified=False)
            continue
        doc = _lock(row['name'])
        if doc.state == rules.OPEN:
            doc.state = rules.ENDED
            doc.code_digest = doc.code_expires_at = doc.code_ends_utc = None
            _save(doc)
            done += 1
    return done
