"""The phone app's operational settings (P141; owner, 1 December 2026): one list from the server, set on an admin page,
checked on save.

The app reads every operational number and choice from `bootstrap`'s `settings` (one flat object) and keeps a
default of its own only for a key the server leaves out. The keys and ranges are the developer's table on #212 (A3),
minus the keys that only existed for two apps (`field_app_roles`): the app is one app (owner, 1 December 2026). The
face numbers of **Field Face Settings** come in the same object under their own names (`match_line`, ...), so the
phone has one list, not two; they are still set on their own page.

Where the settings live:
* **Phone App Settings** (Single doctype, Desk `/app/phone-app-settings`), written by the admin (System Manager).
  Every value is checked here when it is saved, whatever screen or route saves it. The security settings
  (`owner_only`: the lock numbers, the photo size, the key's unused days and the release checksum) can be changed only
  by the owner: a user listed in the server's private site config `custom_hr_owners` (`access.is_owner`), as on Field
  Face Settings. Frappe's version history records who changed what and when.
* **Phone App Settings Version**: every save of either settings page that changes a value writes the whole list as
  it now applies, with a number (`settings_version`) and the time; only the server writes one. `bootstrap` and the
  phone's state answer that number. A capture is judged by the settings in force at the time it was taken
  (`in_force`), never by an older number a phone sends (G7 on #225; so a phone cannot choose a laxer rule); for the
  two rules the server applies itself, the stricter of then and now.
* **A write that went around the page** (a script, a direct database write) cannot change a security setting: a
  stored owner-only value that differs from the newest version is not used (the version's value is), and a save of
  the page compares the security settings with that version too, so a non-owner's save cannot make the written
  value official. A stored value that is out of range falls back to its default, key by key. An hourly check
  (`check_settings`) tells the admin about both, once, and closes the alert when all is well again; reading the
  settings never raises an alert (a read may be rolled back, and it happens at every capture).

Three of the numbers are also the server's own rules, so phone and server never disagree:
`auto_check_out_hours` (the automatic check-out, fixed at check-in), `location_max_age_minutes` (how old a GPS fix
may be at capture time) and `late_save_max_days` (late_save: how old a write kept on the phone without signal may be
when it arrives). `trace_visible_to` is applied by the server too (team_tasks: who sees a task's trail).
Others are the app's own display choices, which no server of ours can enforce (`chat_one_to_one`,
`mail_save_attachments`); `key_unused_days` is applied by the app until the server's device keys (P82) are built.

Who downloads the face files is **not** a setting: since G1 (owner, 1 December 2026) a project manager never gets them,
and a setting could hand them back (`face_phone.needs_face_part` decides).

This module's rules need no Frappe; the functions after "on a site" read and write a site.
"""
import json
import math
import re

DOCTYPE = 'Phone App Settings'
VERSION_DOCTYPE = 'Phone App Settings Version'
MODULE_RULES = 'module_rules'  # the child table: which modules a role sees

MODULES = ('cockpit', 'tasks', 'inbox', 'chat', 'mail', 'hr', 'drive')
TASK_COUNTS = ('overdue', 'today', 'to_confirm')
LATE_SIGNATURE_KINDS = ('correction', 'check_out', 'tasks')  # P217 (S10): send_token.late_kind
DATE_FORMATS = ('dd-MMM-yy', 'd MMM yyyy', 'dd-MM-yyyy', 'dd/MM/yyyy', 'yyyy-MM-dd')  # 22-Dec-26 (P363), 22 Dec 2026, ...
VERSION_TEXT = re.compile(r'[0-9A-Za-z][0-9A-Za-z.+-]{0,39}')
SHA256 = re.compile(r'[0-9a-f]{64}')
SHOWN_NAME = re.compile(r'[^\x00-\x1f\x7f<>]{1,60}')
DATETIME = re.compile(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(\.\d{1,6})?')
DOMAIN = re.compile(r'(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}')
ROOM = re.compile(r'[#!][^\s:]{1,120}(:[A-Za-z0-9.-]{1,200})?')
LIST_MAX = 30
FACE_REPORT_ROLES = ('HR Manager',)  # P355; since 27 December 2026 no administrator (the owner's account keeps it)
# P311 (owner and MD, 20 December 2026: owner-only, within limits fixed in code, because these guard money): the kinds
# of presence_rules.DECISION_KINDS, their default hours, the most hours the owner may set, and their words. Every kind
# at most a day, payments at most 4 hours (owner, 21 December 2026); 0 is "only with signal".
DECISION_WINDOWS = (('attendance', 24, 24, 'attendance'), ('team_marks', 24, 24, 'team marks'),
                    ('leave', 24, 24, 'leave'), ('tasks', 24, 24, 'tasks'),
                    ('machinery_hours', 24, 24, 'machinery hours'), ('petty_cash', 4, 24, 'petty cash'),
                    ('purchases', 4, 24, 'purchases'), ('expenses', 4, 24, 'expenses'),
                    ('store_issues', 4, 24, 'store issues'),
                    ('payments', 0, 4, 'payments (bank transfers and payouts)'))


class SettingError(ValueError):
    def __init__(self, message, code='setting_invalid'):
        super().__init__(message)
        self.code = code


class Setting:
    """kind: number (low..high), yes_no, choice (one of choices), choices (an ordered subset), roles, users, domains, rooms,
    text (matching `pattern`). `phone`: sent in bootstrap's settings (False: the server's own)."""
    __slots__ = ('key', 'default', 'kind', 'low', 'high', 'choices', 'pattern', 'owner_only', 'label', 'why', 'phone')

    def __init__(self, key, default, kind, label, why, low=None, high=None, choices=None, pattern=None,
                 owner_only=False, phone=True):
        self.key, self.default, self.kind, self.label, self.why = key, default, kind, label, why
        self.low, self.high, self.choices, self.pattern = low, high, choices, pattern
        self.owner_only, self.phone = owner_only, phone

    def range_text(self):
        if self.kind == 'number':
            return f'{self.low} to {self.high}'
        if self.kind == 'yes_no':
            return 'yes or no'
        if self.kind in ('choice', 'choices'):
            return ', '.join(self.choices)
        if self.kind == 'text':
            if self.pattern is DATETIME:
                return 'a date and time, YYYY-MM-DD HH:MM:SS'
            if self.pattern is SHOWN_NAME:
                return 'up to 60 characters'
            return '64 hexadecimal characters' if self.pattern is SHA256 else 'up to 40 letters, digits, . + -'
        return {'roles': 'roles that exist', 'domains': 'domain names', 'rooms': 'room addresses',
                'users': 'user accounts'}[self.kind]

    def fallback(self):
        return list(self.default) if isinstance(self.default, list) else self.default


APP_ONLY = 'a display choice the app applies; no server of ours enforces it'
SETTINGS = (
    Setting('modules', list(MODULES[:6]), 'choices', 'Modules shown in the app',
            'for everyone; a role in the table below may get its own list', choices=MODULES),
    Setting('lock_away_minutes', 3, 'number', 'Minutes away before the app locks', 'the app asks for the screen lock '
            'again', 1, 30, owner_only=True),
    Setting('lock_misses', 5, 'number', 'Wrong unlocks before the app signs out', 'on the phone', 3, 10,
            owner_only=True),
    Setting('offline_lock_hours', 12, 'number', 'Hours offline before the app locks', 'until the phone reaches the '
            'server again', 1, 24, owner_only=True),
    Setting('remind_hours', 2, 'number', 'Hours between reminders of waiting items', 'in the app', 1, 24),
    Setting('language', 'en', 'choice', 'Language', 'more later', choices=('en',)),
    Setting('attendance_unapproved_shown_as', 'waiting', 'choice', 'An unapproved attendance is shown as',
            'to the person', choices=('waiting', 'present')),
    Setting('own_request_fingerprint', 'no', 'yes_no', 'Fingerprint before sending one\'s own requests', ''),
    Setting('leave_apply', 'yes', 'yes_no', 'Leave applications in the app', ''),
    Setting('payslips', 'yes', 'yes_no', 'Payslips in the app', ''),
    Setting('tasks_small_step_fingerprint', 'no', 'yes_no', 'Fingerprint for a small task step', ''),
    Setting('tasks_count', list(TASK_COUNTS), 'choices', 'What the Tasks number counts', '', choices=TASK_COUNTS),
    # P310 (proposal 9, phase 1): one number for the server's task groups and the app's, held twice before.
    Setting('tasks_soon_days', 7, 'number', 'Days that count as "due soon" and "this week" for tasks',
            'the server\'s task numbers and groups and the app\'s lists; also the due date the app suggests for a new '
            'task', 1, 30),
    Setting('chat_one_to_one', 'no', 'yes_no', 'One-to-one chats', APP_ONLY),
    Setting('chat_announcement_posters', ['HR User'], 'roles', 'Roles that post announcements',
            'a role that does not exist on the site is left out'),
    Setting('chat_pin_announcements', 'yes', 'yes_no', 'Pin announcements', ''),
    Setting('chat_pinned_rooms', [], 'rooms', 'Pinned rooms', 'room addresses, one per line'),
    Setting('chat_own_site_first', 'yes', 'yes_no', 'The person\'s own site\'s room first', ''),
    Setting('chat_archive_hours', 72, 'number', 'Hours before a quiet room is archived in the app', '', 1, 720),
    Setting('chat_keep_days', 7, 'number', 'Days of chat kept on the phone', '', 1, 30),
    Setting('chat_make_task', 'managers', 'choice', 'Who may make a task from a message', '',
            choices=('nobody', 'managers')),
    # P140 (owner, 25 December 2026): the choice only. The ERP cannot change the chat server: the operator deploys it there
    # (docs/sop/chat-calls.md), and `integrations/chat/check_calls.py` shows what the server really does.
    Setting('chat_calls_outside', 'no', 'yes_no', 'Calls with people on other Matrix servers',
            'Yes opens the call server to the internet.', phone=False),
    Setting('mail_save_attachments', 'no', 'yes_no', 'Attachments may be saved to the phone', APP_ONLY),
    Setting('mail_company_domains', [], 'domains', 'The company\'s mail domains', 'one per line; left out when empty, '
            'so the app uses its own default'),
    Setting('auto_check_out_hours', 12, 'number', 'Hours after a check-in before the automatic check-out',
            'the server checks out at this time; fixed for each entry at its check-in', 1, 24),
    Setting('location_max_age_minutes', 5, 'number', 'Minutes a location may be old at a capture',
            'the server refuses an older one', 1, 30),
    # Late saves (owner, 6 December 2026, OUT-1 item 3; late_save.py): a write kept on the phone without signal.
    # One limit for everything that comes later (owner, 30 December 2026), papers typed in at a computer too (P417: day_closing).
    Setting('late_save_max_days', 5, 'number', 'Days a late paper may still be entered or sent from the phone',
            'also tasks and site times; an older one is refused; decisions have their own, shorter limits; leave, journal entries, till bills, '
            'subcontracting receipts and stock reconciliations have no limit', 1, 30),
    # P416 (owner, 29 December 2026): the daily attendance closing (attendance_closing.py). Whether HR enters a day on the
    # phone is the owner's (HR records a day in the Attendance screen: 1 and 14 December 2026).
    Setting('attendance_closing', 'yes', 'yes_no', 'List the people without attendance every day',
            'the next morning; no: nothing new is listed and nobody is told, the lists there stay', phone=False),
    Setting('attendance_closing_hours', 2, 'number', "Hours after a site's last shift ends until its list is made",
            'the list never comes before the morning hour below', 0, 12, phone=False),
    # Owner, 30 December 2026: the list in the morning, the day closed by noon. The morning ends at 11 and the HR Head's hour
    # begins at 12, so the two can never stand the wrong way round (tests/test_attendance_closing.py).
    Setting('attendance_closing_from_hour', 9, 'number', 'Hour of the next morning from which the list is made',
            '9: at 9:00; later where the last shift ended too late for that', 5, 11, phone=False),
    Setting('attendance_closing_head_hour', 12, 'number', 'Hour of the next day at which the HR Head is told what is still open',
            '12: at noon; also for a mark that arrived after HR entered the day', 12, 23, phone=False),
    Setting('attendance_closing_on_phone', 'no', 'yes_no', 'HR may enter a missing day on the key phone',
            'while no, HR enters it on the computer and the phone shows the list only', phone=False, owner_only=True),
    # P417 (owner, 30 December 2026: a day closing for every department): day_closing/service.py. What the owner has not decided is a
    # choice here with the proposal as its default: how long HR enters a day, and who closes Saturday (docs/guides/day-closing.md).
    Setting('attendance_closing_hr_until', 'payroll', 'choice', 'HR may enter a missing day',
            'payroll: until payroll is done; limit: only within the days for a late paper', choices=('payroll', 'limit'), phone=False),
    Setting('day_closing', 'yes', 'yes_no', 'List the unfinished papers every morning',
            'at the morning hour above; who sees them is chosen in Unfinished Paper Type, and until then nobody does', phone=False),
    Setting('closing_next_working_day', 'no', 'yes_no', 'The noon of the next day waits for a working day',
            'no: always the very next day; yes: by the company\'s holiday list, for attendance and papers', phone=False),
    # MDD-3, MDD-3b (10 December 2026): while this is no, a face capture can only be rejected (approve_off).
    Setting('face_approve_on_phone', 'no', 'yes_no', 'The project manager may approve a face capture on the key phone',
            'while no, a face capture can only be rejected (approvals happen only on the key phone): the server '
            'refuses every approval from any device, a computer included; a rejection always works'),
    # P243 (R18): HR records an exception's worked day from the key phone (attendance_exception.record_day).
    # OWNER-AGENT: off by default and the owner's (owner, 1 December 2026: HR records attendance in its own Attendance
    # screen; turning this on reverses that rule).
    Setting('exception_record_day_on_phone', 'no', 'yes_no', 'HR may record an exception\'s worked day on the key phone',
            'while no, the server refuses this and HR records the day in its Attendance screen; the project manager links it in the review as before', owner_only=True),
    # Q4 (owner's answer on #383, 15 December 2026): HR marks and corrects an office employee's day from the key phone
    # (hr_writes.attendance_mark, attendance_correct). Off by default and the owner's, like the one above.
    # Q5 (the owner's agent on #383, 15 December 2026): a phone leave allocation above this many days waits for a
    # second, different HR Manager (hr_writes.allocation_approve); 0: off, submitted at once as before.
    Setting('leave_allocation_second_approver_days', 0, 'number', 'Leave days above which a second HR manager approves '
            'an allocation', '0 is off; above it, a leave allocation made on the phone stays a draft until another HR '
            'Manager approves it with their own signed decision; its maker never approves it', 0, 366, owner_only=True,
            phone=False),
    # #391 (owner, 17 December 2026, option (b); owner's agent's review of 0b557e1a, 2): an Employee's user link counts
    # for HR's requests only when the server stamped it for the Administrator or one of these named, enabled accounts
    # (hr_writes.trusted_linker); named accounts, never roles. Every change is a settings version.
    Setting('hr_link_trusted_users', [], 'users', 'Accounts whose link of an Employee record to a user counts',
            'empty by default: only the Administrator; name the HR Head\'s account; a link set by anyone else, or by '
            'the person themselves, does not count for HR\'s requests until such an account sets it '
            'again; a disabled account never counts', owner_only=True, phone=False),
    # The cut-off of the stamp (#391): records made before it keep their history reading until linked again. Set once
    # by the migrate that installs the stamp (hr_writes.install), owner only after that.
    Setting('hr_link_stamp_since', '', 'text', 'Staff records made before this time keep their old link reading',
            'set once when the link stamp was installed; records made before it are listed in the release report and '
            'linked again', pattern=DATETIME, owner_only=True, phone=False),
    Setting('hr_attendance_on_phone', 'no', 'yes_no', 'HR may mark and correct an employee\'s day on the key phone',
            'while no, the server refuses both and the app offers neither; HR marks days in its Attendance screen', owner_only=True),
    # P288 (owner, 17 December 2026): site fence entry and exit times as evidence for a missed check-in (fence_times.py).
    # The switch is the owner's: on only once the agreement's version 6 (with the entry and exit line) is set.
    Setting('fence_times', 'no', 'yes_no', 'Record site entry and exit times for a missed check-in',
            'yes only after the face and attendance agreement with the entry and exit line (version 6) is set: the key '
            'phones of people who check themselves in then record only when they enter or leave their own site\'s '
            'fence, in their shift; no: nothing is recorded or taken', owner_only=True),
    Setting('fence_shift_margin_minutes', 30, 'number', 'Minutes before and after a shift in which site entry and exit '
            'times are recorded', 'outside the shift and this margin the phone records nothing and the server takes '
            'nothing', 0, 180),
    Setting('fence_keep_days', 45, 'number', 'Days site entry and exit times are kept', 'then deleted by the daily '
            'job; a missed check-in can be claimed only within these days', 1, 90),
    # P349 (the owner and the MD, 19 and 21 December 2026): the person's own face on their phone for the "Looks like
    # you" hint at their own check-in (own_face.py). The owner's switch; the phone learns it from bootstrap's `own_face`.
    Setting('own_face_hint', 'no', 'yes_no', 'Offer the "Looks like you" hint at one\'s own check-in',
            'yes: a person who agrees on their phone keeps a sealed copy of their own registered face there (never in '
            'backups) and downloads the face model once; the server\'s check stays final', owner_only=True, phone=False),
    # BG-S9 (owner review, 11 December 2026): the wake-up to send (send_token.wake_job, every 15 minutes).
    Setting('send_wake_after_minutes', 30, 'number', 'Minutes a key phone may be silent before it is woken to send',
            'with a live send-only token; once per silence', 15, 240, phone=False),
    Setting('photo_max_side_px', 1280, 'number', 'Longest side of a photo, in pixels', 'sent from the phone', 640, 1920,
            owner_only=True),
    Setting('key_unused_days', 7, 'number', 'Days a phone key may stay unused', 'then the phone signs in again; the '
            'app applies it, and the server too when its own device keys are built', 1, 90, owner_only=True),
    Setting('trace_visible_to', 'admin', 'choice', 'Who sees an item\'s trail in the app', 'the server answers a '
            'task\'s trail only to these people', choices=('admin', 'all')),
    Setting('date_format', 'dd-MMM-yy', 'choice', 'How the app writes dates', '"22-Dec-26" by default',
            choices=DATE_FORMATS),
    Setting('time_format', '24h', 'choice', 'How the app writes times', '24h: 18:04; 12h: 6:04 pm',
            choices=('24h', '12h')),
    Setting('latest_app_version', '', 'text', 'The current app release', 'shown on the download page, and to the app '
            'only while its file is there and matches; empty: no release offered yet',
            pattern=VERSION_TEXT, phone=False),
    Setting('latest_app_sha256', '', 'text', 'SHA-256 of the current release file', 'the download page serves the '
            'file only when it matches; empty: no release offered', pattern=SHA256, owner_only=True, phone=False),
    Setting('app_download_per_hour', 300, 'number', 'Downloads of the release an hour from one address',
            'a whole site behind one connection downloads at once on its first day', 30, 3000, phone=False),
    # Device and presence security (P172; owner, 2 December 2026; docs/guides/device-and-presence.md).
    Setting('check_in_grace_minutes', 60, 'number', 'Minutes after the shift start before work needs a check-in',
            'after it, a person without a check-in today cannot submit, verify, approve or pay', 15, 240),
    Setting('presence_day_start_hour', 9, 'number', 'Hour the day starts for a person without a shift',
            'the grace window counts from it when no shift is assigned', 0, 23, phone=False),
    Setting('check_in_cue_seconds', 30, 'number', 'Seconds a check-in step stays valid',
            'the server gives the step (blink or turn); the person does it in about a second', 10, 120,
            owner_only=True),
    Setting('check_in_offline_allowed', 'yes', 'yes_no', 'Check-in without signal',
            "signed by the phone's key, with the app's own step; always reviewed by an approver", owner_only=True),
    Setting('same_network_rule', 'no', 'yes_no', "A second device works only on the phone's network",
            'a phone hotspot counts; outside it the second device is signed out'),
    Setting('same_network_check_minutes', 15, 'number', "Minutes between the phone's network checks",
            'for the network rule', 15, 30),
    Setting('second_device_idle_minutes', 30, 'number', 'Minutes without use before a second device is signed out',
            'laptops, desktops, thin clients and tablets', 15, 60, owner_only=True, phone=False),
    Setting('second_device_max_hours', 4, 'number', 'Hours before a second device is signed out in any case',
            'the hard cap, from its sign-in', 1, 4, owner_only=True, phone=False),
    Setting('phone_request_keep_hours', 24, 'number', 'Hours an approval started on a computer waits on the phone',
            'after it the request is closed; the item still waits in the Inbox', 1, 72, phone=False),
    Setting('apple_pay_limit', 25000, 'number', 'Largest payment an Apple sign-in may approve (rupees)',
            'above it, or when the amount is not one number, the key phone is needed', 0, 1000000, phone=False),
    Setting('apple_signin_approvals', 'yes', 'yes_no', 'Apple sign-in approvals (until the iPhone app)',
            'members of the Apple exception group verify, approve and pay from their Apple sign-in; turn it off the '
            'day the iPhone app ships', owner_only=True, phone=False),
    # Signed decisions (P217, S10; MDD-2): every verify, approve and pay from the key phone's app is signed by the
    # phone key. O1 (owner's agent, 10 December 2026) allowed `no` only on a test site; replaced by the owner's
    # exception (owner, 14 December 2026: "ok"): the owner may switch it off on any site until the app that signs
    # ships, and while it is off the admin alert inbox shows a standing notice (`signature_notice`). Only the owner
    # changes it (owner_only), every change is a settings version, and a `no` written around the page is not obeyed
    # (held at the newest version). O2 (owner): an Apple sign-in follows `apple_signin_approvals`; O3 (owner): a web
    # page on the phone stays refused while signatures are on.
    Setting('decision_signature', 'yes', 'yes_no', 'Approvals signed by the phone key',
            "every verify, approve and pay from the app carries the phone key's signature over that request; no "
            "(the owner's exception, until the app that signs ships) accepts them without it, and the admin alert "
            'inbox shows a standing notice while it is no', owner_only=True, phone=False),
    Setting('decision_signature_seconds', 120, 'number', 'Seconds a decision\'s signature stays valid',
            'from the fingerprint to its arrival, after the phone\'s clock difference', 30, 600, owner_only=True),
    # MD, 11 December 2026: a decision approved with the fingerprint is sent again by the app after a lost answer or
    # no signal, with no second fingerprint: its signature still counts this long after it was made, for that one
    # request ID only (a carried-out one gets its first answer).
    Setting('decision_resend_hours', 24, 'number', 'Hours the app may resend a signed decision',
            'after a lost answer or no signal, the same request with the same signature, if it was not carried out',
            1, 72, owner_only=True),  # b95: sent to the phone, so the app's resend window is never hard-coded
    # P311 (owner and MD, 20 December 2026; owner only): how late a signed decision may still arrive, per kind of
    # decision (presence_rules.decision_kind); 0: only with signal (within `decision_signature_seconds`, never resent
    # late). A call of no kind keeps `decision_resend_hours` above; a document of no kind takes the fewest hours.
    *(Setting('decision_resend_hours_' + kind, hours, 'number', f'Hours a signed decision on {words} may arrive late',
              'after a lost answer or no signal the app resends it with the same signature; 0: only with signal, '
              'within the seconds a signature stays valid', 0, most, owner_only=True)
      for kind, hours, most, words in DECISION_WINDOWS),
    # Third review (3): a pay whose outside payout may have gone out before a rollback is resent only when the owner
    # says so (the app does not pay yet; the payment apps are not cleared, PAYMENT-2), and only while the vendor still
    # keys a payout by the Payment Entry's name (PAYMENT-3).
    Setting('pay_resend_after_rollback', 'no', 'yes_no', 'Resend a payout after a server failure',
            'yes: a pay whose RazorpayX payout may have gone out before the server failed may be sent again by the '
            'app (the provider answers it with the first payout); no: the person pays again by hand',
            owner_only=True, phone=False),
    Setting('decision_web_view_unsigned', 'no', 'yes_no', 'Approvals from a web page on the phone without a '
            'signature (O3)', "a web page cannot sign; no (the owner, 11 December 2026): only the app's own screens "
            "verify, approve and pay; signed approvals are on in production only once every decision screen is native", owner_only=True, phone=False),
    # P311 (owner and MD, 20 December 2026; owner only): the send-only token works only while the person opened the app with the
    # fingerprint (a normal signed-in session of the key phone) within this many days; at the next opening it works again.
    Setting('send_key_idle_days', 3, 'number', 'Days the phone may send while locked without the app being opened',
            'the send-only token stops after this many days without opening the app with the fingerprint, and works '
            'again at the next opening', 1, 30, owner_only=True),
    Setting('late_signature_kinds', list(LATE_SIGNATURE_KINDS), 'choices', 'Saves kept on the phone that may go out '
            'on their late signature alone', 'each is sent while the phone is locked, or '
            'as a correction without a second fingerprint, on the signature the phone key made when it was saved; '
            'one left out waits for the open app', choices=LATE_SIGNATURE_KINDS, owner_only=True),
    # P234 (owner, 13 December 2026): thin clients waiting for the admin's approval (private_network/waiting.py).
    Setting('thinclient_waiting_minutes', 30, 'number', 'Minutes a waiting thin client stays on the admin\'s page',
            'from its first message; after it the entry has expired and the person restarts the thin '
            'client for a new code', 5, 120, phone=False),
    # P366 (owner, 23 December 2026: "steps 3 and 4 on from day 1 / we do this way"): a thin client proves itself with
    # its PC's TPM (private_network/tpm.py). Both on by default; a failed proof is always today's approval page.
    Setting('thinclient_tpm_self_approve', 'yes', 'yes_no', 'Thin clients whose TPM the admin approved approve '
            'themselves', 'after an update, a reinstall, an expired or moved stick or a Secure Boot update, when the '
            'TPM proof and the start log pass; no: every one waits for the admin, with the TPM\'s code',
            owner_only=True, phone=False),
    Setting('thinclient_tpm_renew', 'yes', 'yes_no', 'Proven thin clients renew their private-network key at start',
            'so the person always meets the sign-in screen; no: the key runs out after its days and the admin '
            'approves again (or the TPM does, above)', owner_only=True, phone=False),
    # P394: thinclient_sessions/ticket_proof.py; on only once every thin client runs an image that can prove itself.
    Setting('thinclient_ticket_proof', 'off', 'choice', 'A thin client proves itself before a session starts on it',
            'off: not asked; watch: the session list says which could not, nobody is refused; on: refused',
            choices=('off', 'watch', 'on'), owner_only=True, phone=False),
    Setting('thinclient_key_days', 7, 'number', 'Days a thin client\'s proof by its TPM lasts',
            'each start of the thin client proves it anew; one that runs longer without a start must prove itself again',
            1, 30, owner_only=True, phone=False),
    # P198 (owner, 27 December 2026: for everybody): portal/browser_block.py; on only after our Windows client is in production.
    Setting('browser_signin_block', 'no', 'yes_no', 'Everyone signs in on a computer only in ERP Desktop',
            'or on a thin client, and on a phone only with our phone app; no: everyone may use any browser',
            owner_only=True, phone=False),
    # The Apple group's exception (owner, 27 December 2026): each ends when ours is out for that device.
    Setting('browser_apple_phone', 'yes', 'yes_no', 'Apple group: browser on an iPhone or iPad', 'until the iPhone app is out; '
            'with their Apple passkey; no: it ends at once', owner_only=True, phone=False),
    Setting('browser_apple_mac', 'yes', 'yes_no', 'Apple group: browser on a Mac', 'until the Apple client is out; '
            'with their Apple passkey; no: it ends at once', owner_only=True, phone=False),
    # P422 (owner, 1 January 2027): private_network/phone_signin.py.
    Setting('computer_sign_in', 'no', 'yes_no', 'Sign in on a computer with two characters from the phone app',
            'the sign-in service must confirm its rules for it first; no: the QR code as before', owner_only=True),
    Setting('computer_unlock', 'no', 'yes_no', 'The same way unlocks a thin client',
            "only while the sign-in with two characters is on; Windows PCs keep Windows' own lock", owner_only=True, phone=False),
    Setting('computer_sign_in_wait_seconds', 30, 'number', 'Seconds the phone waits for a computer',
            'from the fingerprint until a computer hears the phone', 10, 45, owner_only=True, phone=False),
    Setting('computer_sign_in_finish_seconds', 30, 'number', 'Seconds from the typed code to the end of the sign-in',
            'afterwards it counts as not signed in', 10, 60, owner_only=True, phone=False),
    Setting('computer_sign_in_starts', 5, 'number', 'Starts of a person in 10 minutes',
            'one more is refused until the time is over', 2, 20, owner_only=True, phone=False),
    Setting('computer_sign_in_forgive_minutes', 2, 'number', 'Minutes in which a sign-in forgives a wrong code',
            'by the same person on the same computer', 1, 5, owner_only=True, phone=False),
    Setting('computer_sign_in_wrong_pc', 4, 'number', 'Wrong codes on a computer in 30 days until the phone is asked first',
            "forgiven ones don't count; nobody is stopped", 2, 20, owner_only=True, phone=False),
    Setting('computer_sign_in_wrong_person', 2, 'number', 'Wrong codes for a person in 30 days until the phone is asked first',
            "forgiven ones don't count; nobody is stopped", 1, 10, owner_only=True, phone=False),
    Setting('computer_sign_in_answer_seconds', 20, 'number', 'Seconds to answer that question on the phone',
            'no answer: not signed in', 10, 30, owner_only=True, phone=False),
    Setting('computer_sign_in_silent_seconds', 5, 'number', 'Seconds without a sign of the phone until a code opens nothing',
            "the app's page was left, or it has no network", 3, 10, owner_only=True, phone=False),
    Setting('computer_sign_in_signal', -75, 'number', 'Weakest Bluetooth signal a computer takes, in dBm',
            'closer to zero: the phone must be nearer', -90, -50, owner_only=True, phone=False),
    Setting('computer_sign_in_keep_days', 90, 'number', 'Days the list of these sign-ins is kept',
            'who, which computer, when, wrong codes, how it ended', 30, 365, owner_only=True, phone=False),
    # P414 (owner, 28 December 2026): outside_access/; people from outside who may only read, for a time.
    Setting('outside_days', 30, 'number', 'Days an outside reader may read, when nothing else is chosen', 'an auditor or inspector who reads chosen projects; longer than the most needs a new request',
            1, 90, owner_only=True, phone=False),
    Setting('outside_days_most', 90, 'number', 'Most days one access for outside readers may last', 'a request for more is refused; a longer time needs a new yes',
            1, 90, owner_only=True, phone=False),
    Setting('outside_session_hours', 8, 'number', 'Hours until an outside reader must sign in again', 'counted from the sign-in, also while they work',
            1, 8, owner_only=True, phone=False),
    Setting('outside_idle_minutes', 15, 'number', 'Minutes without use until an outside reader on our computer must sign in again', 'only on a thin client or in ERP Desktop; on the own laptop only the hours count',
            5, 60, owner_only=True, phone=False),
    Setting('outside_report_rows', 1000, 'number', 'Most rows an outside reader sees in one report', 'a longer report is refused as a whole, never cut off',
            50, 5000, owner_only=True, phone=False),
    # Owner, 27 December 2026: thinclient_sessions/desktop_client_api.py; the program itself blocks until it hears "no".
    Setting('screen_copies_blocked', 'yes', 'yes_no', 'Block copies of the screen in ERP Desktop',
            'a screenshot or a recording by another program does not show its window; it pauses only while the person '
            'shares the whole screen or a helper looks. A program that is open follows within 10 minutes',
            owner_only=True, phone=False),
    Setting('phone_key_only', 'no', 'yes_no', 'Only the phone app\'s own key proves a phone', 'yes: a sign-in of the phone app '
            'without its key counts as a computer; look first at how many have none',
            owner_only=True, phone=False),
    Setting('signin_person_check', 'on', 'choice', 'Compare each session with the person at the sign-in service',
            'on: a session of somebody else ends and the person signs in again; watch: only reported to the administrators, for a '
            'test site until its first clean run',
            choices=('off', 'watch', 'on'), owner_only=True, phone=False),
    # Owner, 27 December 2026: team_tasks/areas.py. What counts is that module's sealed record; this is how the owner changes it.
    Setting('areas_by_top_person', 'no', 'yes_no', 'Only the top person of a department or project lets people in',
            'yes: the level "Top management" opens nothing; the head, the project manager and the HR Head let people in on the phone; no: as before',
            owner_only=True, phone=False),
    Setting('mailbox_approval', 'watch', 'choice', 'A mailbox opens only when the HR Head approved it for that person',
            'on: a mailbox typed in the sign-in service or on the mail server stays closed until then; watch: it opens and the HR Head is told; '
            'off: nobody is told',
            choices=('off', 'watch', 'on'), owner_only=True, phone=False),
    Setting('mailbox_emergency_hours', 24, 'number', 'Hours an emergency opens a personal mailbox', 'then it closes by itself; a longer time needs a new decision with a reason',
            1, 72, owner_only=True, phone=False),
    Setting('mailbox_left_days', 90, 'number', 'Days the mailbox of somebody who has left stays open for a reader',
            'then it closes by itself; the HR Head is reminded a week before and may extend it, with a reason. It counts for what is opened or extended after the change',
            14, 365, owner_only=True, phone=False),
    Setting('mailbox_opened_message', 'at_once', 'choice', 'When a person hears that their mailbox was opened in an emergency',
            'at_once: when it opens, and again only if it ended earlier than said; over: when it is over. It counts for openings that start after the change',
            choices=('at_once', 'over'), phone=False),
    Setting('mailbox_hold_days', 14, 'number', 'Days the message about an opened mailbox may be held back', 'only the owner holds it back; then the owner is asked again',
            1, 90, owner_only=True, phone=False),
    Setting('api_key_accounts', [], 'users', 'Programs\' accounts that may have an API key',
            'user accounts, one a line; empty: no account may have one. Never a person\'s', owner_only=True, phone=False),
    # P302 (owner and MD, 19 December 2026, #225): a site's edge recorded by tapping its corners, with a typed distance
    # and direction for a corner nobody can reach (site_boundary_service `start` with `way=corners`).
    Setting('boundary_corner_points', 'yes', 'yes_no', 'Site edges may be recorded by tapping the corners',
            'no: the app offers only the walk along the edge, and the server refuses the corner '
            'way'),
    Setting('boundary_corner_offset_max_m', 50, 'number', 'Longest typed distance from where one stands to a corner '
            '(m)', 'for a corner nobody can reach; a longer one is refused; the compass error grows '
            'with the distance', 5, 100),
    Setting('boundary_corner_offset_manual_max_m', 15, 'number', 'Longest typed distance to a corner without the '
            'compass (m)', 'with a direction picked by hand (eight directions, about 22 degrees either way); a longer '
            'one needs the compass', 5, 30),
    # P302 (owner's agent and us, #430, 20 December 2026): typed corners always hang on corners someone stood on.
    Setting('boundary_corner_min_stood', 3, 'number', 'Fewest corners stood on in a corner walk',
            'corners tapped while standing on them; typed corners do not count; fewer are refused at the '
            'end', 3, 20),
    # P298 (owner and MD, 22 December 2026): a line drawn on the 10 m picture can be 20-40 m off, so a drawn zone has its
    # own largest area; the phone gets it in `drawn_zones` (site_zones.drawn_values).
    Setting('drawn_max_area_m2', 200_000, 'number', 'Largest zone drawn on the map (m²)',
            '200,000 m² is 20 hectares; a larger drawing is refused; never above the server\'s own limit, which '
            'walked zones and circles keep', 10_000, 500_000_000, phone=False),
    # Needs 8 on #225 (MD, 8 December 2026): the roles the admin may give or take from the key phone
    # (admin_phone.set_role). Never System Manager by default; Frappe's own roles are never changed there. P242 (owner,
    # 14 December 2026): HR Manager is not in the default either; the owner adds it here if wanted.
    Setting('phone_admin_roles', ['Employee', 'Field Supervisor', 'Field Attendance Approver',
                                  'Field Attendance Verifier', 'HR User'], 'roles',
            'Roles the admin may give or take on the key phone', 'one per line; System Manager never: only the owner '
            'gives it; Administrator, Guest, All and Desk User never', owner_only=True, phone=False),
    # P355 (owner, 21 December 2026, #225): who may open the face check report on the computer: the HR Head
    # (27 December 2026: no administrator); no other role can be named.
    Setting('face_report_roles', list(FACE_REPORT_ROLES), 'choices', 'Roles that may open the face check report',
            'one per line; the server refuses everyone else; every view is written in the Access Log',
            choices=FACE_REPORT_ROLES, owner_only=True, phone=False),
    Setting('signout_on_unauthorized_client', 'no', 'yes_no',
            'Sign out when the sign-in service no longer knows the app',
            'yes: when the sign-in service answers that it does not know the app, the sign-in on the phone ends, as an '
            'expired one does; the app applies it'),
    # P241 (#225 B71, 3c): phones join the private network (private_network/phone.py, `pn_join`). Built ahead of the
    # owner's answers, so off. The control server's address and this server's private address are server details,
    # in the site config (`cloud_private_network.phones`), not here.
    # OWNER-AGENT: B71 - confirm the switch is the owner's only (owner_only=True here) and the moment it goes on.
    Setting('private_network', 'no', 'yes_no', 'Phones connect through the company\'s private network',
            'yes: the app on the key phone asks for a join key and sends its own requests through the private '
            'network; also needs the phones\' values in the site config; no: exactly as before', owner_only=True),
    # OWNER-AGENT: 3c - who may use the private network. Default: every person with the key phone's app.
    Setting('private_network_roles', [], 'roles', 'Roles whose key phones may join the private network',
            'empty: every person with the app on their key phone', phone=False),
    # OWNER-AGENT: 3c - the join key's lifetime (our proposal: 10 minutes, single use; the app accepts up to 60).
    Setting('private_network_key_minutes', 10, 'number', 'Minutes a phone\'s join key stays valid',
            'single use; the phone joins at once', 1, 60, owner_only=True, phone=False),
    Setting('private_network_joins_per_day', 6, 'number', 'Join keys a person may get in a day',
            'a phone asks again only when the control server removed its node; more is refused',
            1, 48, phone=False),
    # P331 (owner and the MD, 21 December 2026): reports from phones (phone_app/test_reports.py), on production too.
    # The ceilings in phone_app/test_report_rules.py hold whatever these say; 14 days' keeping is fixed there.
    Setting('test_reports_per_hour', 6, 'number', 'Reports one phone may send in an hour',
            'refused ones counted too; more wait on the phone, so a crash loop cannot fill the '
            'disk', 1, 60, phone=False),
    Setting('test_reports_per_day', 20, 'number', 'Reports one phone may send in a day',
            'more wait on the phone', 1, 100, phone=False),
    Setting('test_reports_kept_per_phone', 5, 'number', 'Reports kept per phone',
            'the newest; an older one is deleted when a new one arrives', 1, 10, phone=False),
    Setting('test_report_store_mb', 1024, 'number', 'Largest store of reports on this site (MB)',
            'a report that would pass it waits on the phone', 100, 4096, phone=False),
    # The owner's agent (21 December 2026): the screen part is the owner's switch; an admin cannot turn it back on, and
    # every change is in the version history (who, when, old and new value) and a numbered settings version.
    Setting('phone_report_screens', 'yes', 'yes_no', 'Reports from phones carry a screen picture',
            'no: only the log is taken, stored screens are deleted and none is served; the log part is untouched',
            owner_only=True, phone=False),
    # P336, step 1 (owner and the MD, 22 December 2026): how fast the app worked, once a day through the reports' upload.
    # The list never goes to a phone: each phone is told only yes or no for its own person (`speed_record_for`).
    Setting('speed_record', 'yes', 'yes_no', 'Phones record how fast the app works',
            'times, sizes and counts of the app\'s own calls, sent once a day; no: nothing is recorded or taken, and what a '
            'phone has kept is deleted at its next start', owner_only=True),
    Setting('speed_record_people_off', [], 'users', 'People whose phones record no speed',
            'user accounts, one a line; empty: nobody is left out', owner_only=True, phone=False),
    # P198, P347 (owner, 26 December 2026): support_help/. The owner's: they say how long somebody may look at another
    # person's screen. Who may look is no setting (support_help/people.py).
    Setting('support_help_minutes', 60, 'number', 'Minutes a helper may see a screen',
            'then the view ends and the person may ask again', 5, 60, owner_only=True, phone=False),
    Setting('support_help_answer_seconds', 30, 'number', 'Seconds a person has to allow or decline a view',
            'no answer: nothing is shown', 10, 120, owner_only=True, phone=False),
    Setting('support_help_wait_minutes', 10, 'number', 'Minutes before a person hears that nobody answered their request for help',
            'they may keep waiting or cancel', 1, 60, owner_only=True, phone=False),
    Setting('support_help_admin_minutes', 10, 'number', 'Minutes before a request for help with work also goes to the administrators',
            'when nobody of the department took it', 1, 60, owner_only=True, phone=False),
    Setting('support_help_keep_days', 365, 'number', 'Days a request for help is kept',
            'who asked, who helped, the answers and times; never a picture or a page', 30, 3650, owner_only=True, phone=False),
    # P364 (the owner's agent, #225, 22 December 2026: "our rule that times are settings"): custom_hr/computer_changes.py.
    Setting('computer_change_minutes', 5, 'number', 'Minutes a change started on a computer waits for the key phone',
            'after it the code on the computer no longer works and the admin starts again', 2, 10, owner_only=True,
            phone=False),
    Setting('computer_change_keep_days', 30, 'number', 'Days a change from a computer that nobody confirmed is kept',
            'then deleted; saved ones and those stopped with "Not me" stay as the record', 7, 90, phone=False),
    # Owner, 27 December 2026: custom_hr/personal_window.py. The limits are the owner's (one hour; 7 days, 14 at most).
    Setting('personal_case_minutes', 60, 'number', 'Minutes one personal record stays open for an administrator',
            'after the HR Head approved it; then it closes by itself', 5, 60, owner_only=True, phone=False),
    Setting('personal_window_days', 7, 'number', 'Days a window for setting up or migration lasts',
            'unless the owner chooses another number when opening it', 1, 14, owner_only=True, phone=False),
    Setting('personal_window_most_days', 14, 'number', 'Most days a window for setting up or migration may last',
            'it is never made longer; the owner opens a new one', 1, 14, owner_only=True, phone=False),
    # Owner, 27 December 2026 ("can we keep it 30min?"): custom_hr/full_rights.py. The sign-in service refuses less than 10 and more than 60.
    Setting('full_rights_minutes', 30, 'number', 'Minutes of full rights in the sign-in service after the owner approved them',
            'they end by themselves; the administrator asks again', 10, 60, owner_only=True, phone=False),
    # P198 (owner, 24 December 2026: 7 days, the administrators' setting): desktop_updates/pcs.py.
    Setting('windows_update_alert_days', 7, 'number', 'Days a Windows PC in use may go without an update check',
            'after them the administrators get an alert', 3, 30, phone=False),
    # P198 (owner, 26 December 2026: the page /admin-updates): desktop_updates/service.py.
    Setting('update_approval_remind_days', 15, 'number', 'Days before the end of an update\'s approval the page asks for it again',
            'an approval counts for 60 days', 7, 30, phone=False),
    # Owner, 27 December 2026: a numbered problem nobody took within an hour is told again, once (admin_alerts/problems.py).
    Setting('problem_remind_minutes', 60, 'number', 'Minutes before a problem nobody took is told to the administrators again',
            'once; a problem is a fault with a number of its own, such as HELP-4', 10, 1440, phone=False),
    # P198 (owner, 28 December 2026: "send logs automatically when something unusual happens"): fault_logs/service.py.
    Setting('fault_keep_days', 30, 'number', "Days the log of a PC's fault is kept",
            'its problem stays in the alerts', 7, 90, phone=False),
    Setting('fault_serious_pcs', 3, 'number', 'PCs with the same fault that make it serious',
            'within an hour, for a failed update within a day; the administrators get a mail at once', 2, 50, phone=False),
    Setting('fault_serious_times', 3, 'number', "Times one PC's screen may freeze in a day before it is serious",
            'the administrators get a mail at once', 2, 50, phone=False),
    # Owner, 31 December 2026 (the private copy of unsaved forms): form_copy/service.py.
    Setting('unsaved_form_days', 7, 'number', 'Days the copy of an unsaved form is kept',
            'for a person whose sign-in ended before they saved; only they can open it', 1, 30, phone=False),
    Setting('unsaved_form_person_mb', 10, 'number', 'MB of copies of unsaved forms kept for one person',
            'the oldest go first, never the newest', 1, 100, phone=False),
    # P107 (owner, 1 January 2027): error_reports/service.py. The numbers are the developer's, as the phone's own reports have them.
    Setting('error_reports_per_hour', 6, 'number', '"Report error": reports a person may send in an hour',
            'one more is refused and waits on the device', 1, 60, phone=False),
    Setting('error_reports_per_day', 20, 'number', '"Report error": reports a person may send in a day',
            'one more is refused and waits on the device', 1, 200, phone=False),
    Setting('error_report_parts_days', 14, 'number', '"Report error": days the picture and the log are kept',
            'the case itself stays longer', 1, 30, phone=False),
    Setting('error_report_store_mb', 1024, 'number', '"Report error": MB of all pictures and logs together',
            'when it is full, a case comes without them', 128, 10240, phone=False),
    Setting('windows_client_name', 'ERP Desktop', 'text', 'Name of the Windows client',
            'as `name` in its config.json; shown on the page for its updates', pattern=SHOWN_NAME, phone=False),
)
BY_KEY = {s.key: s for s in SETTINGS}
DEFAULTS = {s.key: s.default for s in SETTINGS}
OWNER_ONLY = tuple(s.key for s in SETTINGS if s.owner_only)
LIST_KINDS = ('choices', 'roles', 'domains', 'rooms')


def _lines(raw):
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        parts = [str(p) for p in raw]
    else:
        parts = str(raw).replace(',', '\n').splitlines()
    return list(dict.fromkeys(p.strip() for p in parts if p and p.strip()))


def empty(raw):
    return raw is None or (isinstance(raw, str) and not raw.strip()) or (isinstance(raw, (list, tuple)) and not raw)


def check(setting, raw, existing_roles=None):
    """The stored value as the setting's type, checked; None when empty (the default applies)."""
    label = setting.label
    if setting.kind == 'number':
        if empty(raw):
            return None
        if isinstance(raw, bool):
            raise SettingError(f'{label}: a whole number is needed.', 'setting_not_a_number')
        try:
            number = float(raw)
        except (TypeError, ValueError, OverflowError):
            raise SettingError(f'{label}: a whole number is needed.', 'setting_not_a_number')
        if not math.isfinite(number) or number != int(number):
            raise SettingError(f'{label}: a whole number is needed.', 'setting_not_a_number')
        if not setting.low <= number <= setting.high:
            raise SettingError(f'{label} must lie between {setting.low} and {setting.high}.', 'setting_out_of_range')
        return int(number)
    if setting.kind == 'yes_no':
        if empty(raw):
            return None
        if raw in (1, '1', True, 'yes', 'Yes'):
            return 'yes'
        if raw in (0, '0', False, 'no', 'No'):
            return 'no'
        raise SettingError(f'{label}: yes or no.', 'setting_out_of_range')
    if setting.kind == 'choice':
        if empty(raw):
            return None
        value = str(raw).strip()
        if value not in setting.choices:
            raise SettingError(f'{label}: choose one of {", ".join(setting.choices)}.', 'setting_out_of_range')
        return value
    if setting.kind == 'text':
        if empty(raw):
            return None
        value = str(raw).strip()
        if setting.pattern is SHA256:
            value = value.lower()
        if not setting.pattern.fullmatch(value) or (setting.pattern is DATETIME and not _real_time(value)):
            raise SettingError(f'{label}: not a valid value.', 'setting_out_of_range')
        return value
    values = _lines(raw)
    if not values:
        return None
    if len(values) > LIST_MAX:
        raise SettingError(f'{label}: at most {LIST_MAX} lines.', 'setting_out_of_range')
    for value in values:
        if setting.kind == 'choices' and value not in setting.choices:
            raise SettingError(f'{label}: {value} is not one of {", ".join(setting.choices)}.', 'setting_out_of_range')
        if setting.kind == 'domains' and not DOMAIN.fullmatch(value.lower()):
            raise SettingError(f'{label}: {value} is not a domain name.', 'setting_out_of_range')
        if setting.kind == 'rooms' and not ROOM.fullmatch(value):
            raise SettingError(f'{label}: {value} is not a room address (#room:server).', 'setting_out_of_range')
        # Only a role someone chose is checked: the defaults may name a role a site has not made yet (it is then
        # left out of the phone's answer, `phone_values`).
        if setting.kind == 'users' and (len(value) > 140 or any(ch.isspace() for ch in value)):
            raise SettingError(f'{label}: {value} is not a user account.', 'setting_out_of_range')
        if (setting.kind == 'roles' and existing_roles is not None and value not in existing_roles
                and value not in (setting.default or ())):
            raise SettingError(f'{label}: there is no role called {value}.', 'role_unknown')
    return [v.lower() for v in values] if setting.kind == 'domains' else values


def effective(setting, raw):
    """The value a stored entry stands for: its checked value, or the default when empty."""
    value = check(setting, raw)
    return setting.fallback() if value is None else value


def module_rule(role, modules, existing_roles=None):
    """One row of the modules table: a role and its modules (at least one)."""
    if not role or (existing_roles is not None and role not in existing_roles):
        raise SettingError(f'Modules by role: there is no role called {role or "(empty)"}.', 'role_unknown')
    chosen = check(BY_KEY['modules'], modules)
    if not chosen:
        raise SettingError(f'Modules by role: choose at least one module for {role}.', 'setting_out_of_range')
    return role, chosen


def between(values):
    """The rules between settings."""
    if bool(values['latest_app_version']) != bool(values['latest_app_sha256']):
        raise SettingError('The current release needs both its version and its SHA-256, or neither.',
                           'release_incomplete')


def resolve(stored=None, existing_roles=None):
    """Every setting as it applies, strictly (for a save): the stored value (checked) or the default; then the rules
    between settings."""
    stored = stored or {}
    values = {}
    for setting in SETTINGS:
        value = check(setting, stored.get(setting.key), existing_roles)
        values[setting.key] = setting.fallback() if value is None else value
    between(values)
    return values


def resolve_leniently(stored=None):
    """Every setting as it applies when reading (never failing): a stored value that is out of range falls back to
    its default, key by key, and is named in the second answer; an incomplete release offers none."""
    stored = stored or {}
    values, bad = {}, []
    for setting in SETTINGS:
        try:
            value = check(setting, stored.get(setting.key))
        except SettingError:
            value = None
            bad.append(setting.key)
        values[setting.key] = setting.fallback() if value is None else value
    try:
        between(values)
    except SettingError:
        values['latest_app_version'], values['latest_app_sha256'] = '', ''
        bad.append('latest_app_version')
    return values, bad


def never_looser(values):
    """P311 (patch `decision_windows_never_looser`): the kinds whose hours must come down to the site's
    `decision_resend_hours` (the one window of every signed decision before P311), as {key: hours}. `values` are the
    settings as the site enforces them (`values()`: out of range = the default, held = the version's value), so a bad
    stored value never reaches a kind, and a fresh site (24 hours) changes nothing. Only ever lowers."""
    live = values['decision_resend_hours']
    keys = ['decision_resend_hours_' + kind for kind, _, _, _ in DECISION_WINDOWS]
    return {key: live for key in keys if values[key] > live}


def held_back(values, newest, bad=None):
    """Owner-only values that differ from the newest settings version (a write that went around the page): those
    keys, with the version's values put back in `values`. A version's value outside today's limits (saved under older
    ones, such as P311's 0-72 before the owner's 0-24 of 21 December 2026) is never put back: the key keeps what
    `values` has and is added to `bad`."""
    if not newest:
        return []
    changed = []
    for key in OWNER_ONLY:
        if key not in newest:
            continue
        try:
            value = check(BY_KEY[key], newest[key])
        except SettingError:
            if bad is not None and key not in bad:
                bad.append(key)
            continue
        value = BY_KEY[key].fallback() if value is None else value
        if values.get(key) != value:
            values[key] = value
            changed.append(key)
    return changed


def _real_time(value):
    """A DATETIME text that is a real moment (owner's agent's review of b615fc88: no 2026-13-45 99:99:99)."""
    from datetime import datetime
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


HELD_MESSAGE = '{label}: a security setting was changed outside this page; only the owner can confirm or restore it.'


def trusted_users_problem(users, before, enabled, key='hr_link_trusted_users'):
    """#391: an account newly put on `hr_link_trusted_users` (or on another `users` setting, `key`) must exist and be
    enabled ([enabled]: those of [users] that are); one already on it may stay (a departed HR Head's account never counts
    anyway)."""
    label = BY_KEY[key].label
    for user in users or ():
        if user not in (before or ()) and user not in enabled:
            raise SettingError(f'{label}: {user} is not an enabled user account.', 'user_unknown')


def validate(stored, previous=None, owner=False, existing_roles=None, held=()):
    """For the doctype's validate(): every value in range, and the security settings changed only by the owner.
    `previous`: what applies now (the newest version's security values; an empty entry stands for the default).
    `held`: the security keys the database holds differently from that version (written around the page), refused
    with a message that says so. Returns the resolved values."""
    previous = previous or {}
    if not owner:
        for key in OWNER_ONLY:
            setting = BY_KEY[key]
            if effective(setting, stored.get(key)) != effective(setting, previous.get(key)):
                if key in held:
                    raise SettingError(HELD_MESSAGE.format(label=setting.label), 'owner_only_held')
                raise SettingError(f'{setting.label} is a security setting: only the owner can change it.',
                                   'owner_only')
    return resolve(stored, existing_roles)


def modules_for(user_roles, default_modules, rules):
    """The modules a person sees: the union of the lists of the roles they hold that have a row, in the app's order;
    the company-wide list when none of their roles has one."""
    held = set(user_roles or ())
    chosen = set()
    matched = False
    for role, modules in rules or ():
        if role in held:
            matched = True
            chosen.update(modules)
    if not matched:
        return list(default_modules)
    return [m for m in MODULES if m in chosen]


def phone_values(values, face_values, user_roles=(), rules=(), roles_that_exist=None):
    """bootstrap's `settings`: the phone's keys, then the face numbers under their own names. A key without a value
    (an empty list of domains, no release) is left out, so the app uses its own default."""
    out = {}
    for setting in SETTINGS:
        if not setting.phone:
            continue
        value = values.get(setting.key)
        if setting.key == 'modules':
            value = modules_for(user_roles, value, rules)
        if setting.kind == 'roles' and roles_that_exist is not None:
            value = [r for r in value if r in roles_that_exist]
        if setting.kind == 'domains' and not value:
            continue
        if setting.kind == 'text' and not value:
            continue
        out[setting.key] = value
    from erpnext_drive_integrations.custom_hr import face_settings
    for key, value in (face_values or {}).items():
        if key not in face_settings.SERVER_ONLY:
            out.setdefault(key, value)
    return out


def snapshot_text(values, face_values):
    """What one settings version records: the whole list, sorted, as it applied."""
    return json.dumps({'app': values, 'face': face_values}, sort_keys=True, separators=(',', ':'))


def merged(text, current):
    """A version's settings over the current ones: a key the version does not hold (added later) has its current
    value."""
    data = json.loads(text) if text else {}
    app = dict(current['app'])
    app.update({k: v for k, v in (data.get('app') or {}).items() if k in BY_KEY})
    face = dict(current['face'])
    face.update(data.get('face') or {})
    return {'app': app, 'face': face}


def in_force_values(versions, at, current):
    """The settings in force at `at`: the newest version saved no later than `at`; before the first version (the
    one written at install or the first migrate), the current ones. `versions` are (changed_at, text) pairs, oldest
    first. (The site reads only the one row it needs: `in_force`.)"""
    chosen = None
    for changed_at, text in versions or ():
        if at is not None and changed_at is not None and changed_at <= at:
            chosen = text
    return current if chosen is None else merged(chosen, current)


def stricter(then, now):
    """Of two limits, the stricter (the smaller number of minutes or hours)."""
    return min(int(then), int(now))


# ---------- on a site ----------

def alert(key, title, detail, state='open', severity='warning'):
    """An entry in the admin alert inbox (no values, no names), one per key; `state` 'resolved' closes it. Logged when
    the inbox is not there (an open one only)."""
    import frappe
    try:
        from erpnext_drive_integrations.admin_alerts import api as alerts
        if alerts.enabled():
            alerts.upsert('custom_hr', alerts.validate({'key': key, 'severity': severity, 'title': title,
                                                         'detail': detail, 'state': state}))
            return
    except Exception:  # noqa: BLE001 - an alert never breaks a settings check
        pass
    if state == 'open':
        frappe.log_error(title=title, message=detail)


def test_tier():
    """A marked test copy: the deployment tier `test` and site config `cloud_test_copy` (as P38's restore checks)."""
    import os

    import frappe
    return os.environ.get('CLOUD_DEPLOYMENT_TIER') == 'test' and frappe.conf.get('cloud_test_copy') is True


def require_test_tier():
    """For the live checks run through Bench (`*_integration_tests`): refused anywhere but on a marked test copy."""
    if not test_tier():
        import frappe
        frappe.throw('Only on a marked test site.')


def _existing_roles():
    import frappe
    return set(frappe.get_all('Role', pluck='name'))


def _stored():
    import frappe
    try:
        stored = frappe.db.get_singles_dict(DOCTYPE, cast=False) or {}
    except Exception:  # before the migrate that creates the doctype: the defaults
        return {}, []
    try:
        rows = frappe.get_all('Phone App Module Rule', filters={'parent': DOCTYPE, 'parenttype': DOCTYPE},
                              fields=['role', 'modules'], order_by='idx asc')
    except Exception:
        rows = []
    return stored, [(r.role, _lines(r.modules)) for r in rows if r.role and _lines(r.modules)]


def newest_record():
    """The newest settings version's values, {'app': ..., 'face': ...}, or None before the first one; read once per
    request."""
    import frappe
    local = getattr(frappe, 'local', None)
    memo = getattr(local, 'custom_hr_newest_settings', None) if local is not None else None
    if memo is not None:
        return memo or None
    try:
        rows = frappe.get_all(VERSION_DOCTYPE, fields=['settings'], order_by='version desc', limit=1)
        found = json.loads(rows[0].settings) if rows and rows[0].settings else None
    except Exception:
        found = None
    if local is not None:
        try:
            local.custom_hr_newest_settings = found or {}
        except AttributeError:
            pass
    return found


def forget_newest():
    import frappe
    local = getattr(frappe, 'local', None)
    if local is not None and hasattr(local, 'custom_hr_newest_settings'):
        try:
            del local.custom_hr_newest_settings
        except AttributeError:
            pass


def values(trust_stored=False, report=None):
    """The settings of this site. A stored value that is somehow out of range (written around the form) falls back
    to its default, key by key; a security setting that differs from the newest version is held at the version's
    value (unless `trust_stored`: right after the page's own checked save). Nothing is alerted here (`check_settings`
    does, hourly); `report`, a dict, receives the keys under `bad` and `held`."""
    stored, _ = _stored()
    found, bad = resolve_leniently(stored)
    held = [] if trust_stored else held_back(found, (newest_record() or {}).get('app'), bad)
    if report is not None:
        report.update(bad=bad, held=held)
    return found


HELD_SEEN = 'custom_hr_settings_held'  # the held keys the owner was last told about


def tell_owners(title, detail):
    """A notice to the owner (P398, ownership.py; else every owner of `custom_hr_owners`): in their ERP
    notifications and by mail, so an admin who changed a security setting around the page cannot be the only one who hears of it. Answers how many
    owners were told (0: none is named, none is enabled, or every notice failed)."""
    import html

    import frappe
    from erpnext_drive_integrations.custom_hr import owner_rules, ownership
    told, words = 0, html.escape(detail)   # names and typed words among them, in a mail that is HTML
    for user in ownership.users():
        if not frappe.db.get_value('User', user, 'enabled'):
            continue
        try:
            frappe.get_doc({'doctype': 'Notification Log', 'subject': owner_rules.bell(title), 'email_content': words,
                            'for_user': user, 'type': 'Alert'}).insert(ignore_permissions=True)
            frappe.sendmail(recipients=[user], subject=title, message=words, delayed=True)
            told += 1
        except Exception:  # noqa: BLE001 - the admin alert stands even when a notice fails
            frappe.log_error(title='The owner could not be told about a security setting')
    return told


SIGNATURE_OFF = 'decision-signature-off'
SIGNATURE_OFF_TITLE = 'Phone-key signatures are switched off'
SIGNATURE_OFF_DETAIL = ("Approvals signed by the phone key (decision_signature) is no, under the owner's exception: "
                        'verify, approve and pay from the app are accepted without the phone key\'s signature, as '
                        'before signed approvals. This stays until the app that signs ships; only the owner can switch '
                        'it back on, in Phone App Settings.')


def signature_notice(current_values=None):
    """P217 (S10), the owner's exception (14 December 2026): while `decision_signature` is no, a standing notice in
    the admin alert inbox (one entry, kept open; closed when it is yes again). Hourly from `check_settings`, and at
    once from the page's save when the switch changes. True while it is off."""
    off = (current_values if current_values is not None else values()).get('decision_signature') == 'no'
    alert(SIGNATURE_OFF, SIGNATURE_OFF_TITLE, SIGNATURE_OFF_DETAIL if off else 'Back to normal: signed again.',
          'open' if off else 'resolved', 'warning')
    return off


def check_settings():
    """Hourly: tell the admin, once, about a setting written around its page (a security value held at the newest
    version, or a value out of range), and close the alert when all is well again. The face numbers too. A held
    security value is critical, and the owners are told as well (once per change of what is held). Also: server
    scripts switched on (they can write a page around its checks), and the standing notice while phone-key
    signatures are switched off (`signature_notice`)."""
    import frappe
    from erpnext_drive_integrations.custom_hr import face_settings
    forget_newest()
    app, face = {}, {}
    signature_off = signature_notice(values(report=app))
    face_settings.values(report=face)
    held = app['held'] + face['held']
    scripts = bool(frappe.conf.get('server_script_enabled'))
    checks = (
        ('phone-app-settings-held', 'A security setting was changed outside its page', held,
         'Not used, because it differs from the newest settings version: {}. Check who changed it; only the owner '
         'can confirm or restore it, on the page.', 'critical'),
        ('phone-app-settings-invalid', 'A phone app setting is out of range', app['bad'],
         'Stored outside its range, so its default applies: {}. Save Phone App Settings again to correct it.',
         'warning'),
        ('server-scripts-on', 'Server scripts are switched on', ['server_script_enabled'] if scripts else [],
         'Server scripts can change records around their pages, including the settings ({}). Switch them off unless '
         'the owner decided otherwise.', 'warning'),
    )
    for key, title, keys, text, severity in checks:
        alert(key, title, text.format(', '.join(keys)) if keys else 'Back to normal.', 'open' if keys else 'resolved',
              severity)
    seen = frappe.db.get_default(HELD_SEEN) or ''
    now = ','.join(sorted(held))
    if now != seen:
        if held:
            tell_owners('A security setting was changed outside its page',
                        'These security settings differ from the newest settings version and are not used: ' + now
                        + '. Only you can confirm or restore them, on their settings page.')
        frappe.db.set_default(HELD_SEEN, now)
    return {'held': held, 'bad': app['bad'], 'server_scripts': scripts, 'signature_off': signature_off}


def version_values(part):
    """The newest version's security values of one page (`app` or `face`), for that page's save: a security value
    written around the page cannot become official through someone else's save."""
    record = (newest_record() or {}).get(part) or {}
    from erpnext_drive_integrations.custom_hr import face_settings
    keys = OWNER_ONLY if part == 'app' else face_settings.OWNER_ONLY
    return {k: record[k] for k in keys if k in record}


def written_around(part, stored):
    """The security keys of one page (`app` or `face`) whose `stored` value (a function of the key; empty: the
    default) is not the newest version's. A value that cannot be read or is out of range is not the version's either:
    it must be named here, never stop the save that puts it right."""
    from erpnext_drive_integrations.custom_hr import face_settings

    def now(key):
        if part == 'app':
            return effective(BY_KEY[key], stored(key))
        number = face_settings.cast(face_settings.BY_KEY[key], stored(key))
        return face_settings.DEFAULTS[key] if number is None else number
    found = []
    for key, official in version_values(part).items():
        try:
            same = now(key) == official
        except ValueError:
            same = False
        if not same:
            found.append(key)
    return found


def value(key):
    if key not in BY_KEY:
        raise KeyError(key)
    return values()[key]


def current(trust=()):
    """Both pages' settings as they apply; `trust` names the pages ('app', 'face') whose stored values are taken as
    they are (right after that page's own checked save); every other page keeps its held values held."""
    from erpnext_drive_integrations.custom_hr import face_settings
    return {'app': values('app' in trust), 'face': face_settings.values('face' in trust)}


def settings_version():
    """The number of the settings now in force: 0 until the first change is saved."""
    import frappe
    try:
        found = frappe.get_all(VERSION_DOCTYPE, fields=['version'], order_by='version desc', limit=1)
    except Exception:
        return 0
    return int(found[0].version) if found else 0


def record_version(source, trust=(), official=None):
    """Write the whole list as it now applies, when it differs from the newest version. A settings page's own checked
    save trusts only its own page (`trust=('app',)` or `('face',)`); the other page, and every other caller (install
    or migrate, a patch), records with held values held back, so a value written around a page never becomes
    official (P311 reviews, 20 December 2026: before, an install or migrate, or a save of either page, recorded the
    raw stored values of both). `official`: values of the app page that the server's own install step set just now
    (`hr_writes.install`), by key; nothing else of the page is trusted with them. Two saves at once: the newest row is
    locked, and a number taken meanwhile is retried. Answers the version in force."""
    import frappe
    from frappe.utils import now_datetime
    forget_newest()
    now = current(trust)
    now['app'].update(official or {})
    text = snapshot_text(now['app'], now['face'])
    for attempt in range(3):
        newest = frappe.db.sql(f'SELECT version, settings FROM `tab{VERSION_DOCTYPE}` ORDER BY version DESC LIMIT 1 '
                               'FOR UPDATE', as_dict=True)
        if newest and newest[0].settings == text:
            return int(newest[0].version)
        number = (int(newest[0].version) if newest else 0) + 1
        doc = frappe.get_doc({'doctype': VERSION_DOCTYPE, 'version': number, 'settings': text, 'source': source,
                              'changed_at': now_datetime(), 'changed_by': frappe.session.user})
        doc.flags.server_record = True
        try:
            doc.insert(ignore_permissions=True)
        except frappe.DuplicateEntryError:
            if attempt == 2:
                raise
            continue
        forget_newest()
        return number


def in_force(at):
    """The settings in force at a moment on the server's clock (a capture's time): {'app': ..., 'face': ...}."""
    import frappe
    now = current()
    try:
        rows = frappe.get_all(VERSION_DOCTYPE, filters={'changed_at': ['<=', at]}, fields=['settings'],
                              order_by='version desc', limit=1)
    except Exception:
        return now
    return merged(rows[0].settings, now) if rows else now


def location_max_age(at=None):
    """How old a location may be at a capture taken at `at`, as a timedelta: the stricter of the setting in force then
    and the one in force now, so neither an older nor a newer setting can let a capture through that the other
    refuses."""
    from datetime import timedelta
    now = current()['app']['location_max_age_minutes']
    then = in_force(at)['app']['location_max_age_minutes'] if at is not None else now
    return timedelta(minutes=stricter(then, now))


def auto_check_out_hours(at=None):
    """The hours from a check-in taken at `at` to its automatic check-out: the stricter of the setting in force then
    and now."""
    now = current()['app']['auto_check_out_hours']
    then = in_force(at)['app']['auto_check_out_hours'] if at is not None else now
    return stricter(then, now)


def speed_record_for(found, user):
    """P336: `speed_record` as it applies to this person: no while it is off, or for someone on the off list."""
    off = {str(name).lower() for name in found['speed_record_people_off']}
    return 'yes' if found['speed_record'] == 'yes' and str(user).lower() not in off else 'no'


def for_phone(user):
    """bootstrap's `settings`, `settings_version` and `decision_windows` (P311: how late each kind of signed decision
    may arrive, and the kind of every call) for this person."""
    import frappe
    _, rules = _stored()
    from erpnext_drive_integrations.custom_hr import face_settings
    found = values()
    settings = phone_values(found, face_settings.values(), frappe.get_roles(user), rules, _existing_roles())
    if settings.get('private_network') == 'yes':
        # P241: yes only where phones can join (the phones' values set and valid), so a phone never asks in vain.
        from erpnext_drive_integrations.private_network import phone
        if not phone.ready():
            settings['private_network'] = 'no'
    from erpnext_drive_integrations.private_network import phone_signin
    settings['computer_sign_in'] = phone_signin.for_phone(user)
    settings['speed_record'] = speed_record_for(found, user)
    from erpnext_drive_integrations.custom_hr import presence_rules
    return {'settings': settings, 'settings_version': settings_version(),
            'decision_windows': presence_rules.decision_windows(found)}
