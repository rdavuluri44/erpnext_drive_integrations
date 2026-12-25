"""The admin settings of face attendance (P135; owner, 30 November 2026): one place for every default and range.

Every limit in the face SOP is an operational choice, set per deployment in the Single doctype **Field Face
Settings** (Desk: /app/field-face-settings). Each setting ships with the default below and an allowed range that
`validate` enforces when the settings are saved, so a setting can never break the system or weaken security below a
floor. The security numbers (`owner_only`) can be changed only by the owner (a user listed in the server's private
site config `custom_hr_owners`, `access.is_owner`); HR managers and the admin can change the others. Changes are
logged by Frappe's version history (track changes), and every change is a numbered settings version (P141,
app_settings); a security number written around the page (differing from the newest version) is not used.

An empty field means "the default". For the two numbers that site config `custom_hr_face` -> `thresholds` already
held (`match`, `margin`), that older value is read when the field is empty, so existing sites keep their line until
an admin sets one here; the doctype wins whenever it holds a value.

This module needs no Frappe for its rules; `value` and `values` read the stored settings on a site.
"""
import math

DOCTYPE = 'Field Face Settings'


class Setting:
    __slots__ = ('key', 'default', 'low', 'high', 'kind', 'owner_only', 'label', 'legacy', 'why', 'phone')

    def __init__(self, key, default, low, high, label, why, owner_only=False, legacy=None, phone=True):
        self.key, self.default, self.low, self.high = key, default, low, high
        self.kind = float if isinstance(default, float) else int
        self.owner_only, self.label, self.legacy, self.why = owner_only, label, legacy, why
        self.phone = phone  # False: the server's own, never in bootstrap's `settings` (app_settings.phone_values)


# The match line: 0.45 for phone and server, the owner's decision of 1 December 2026 ("use 0.45 for both"): the
# phone trial's line, where different people reached at most 0.44; the phone searches every registered worker. Its
# known cost: on the server's trial re-scoring it would have dropped about a quarter of one tester's recognitions.
SETTINGS = (
    Setting('match_line', 0.45, 0.38, 0.70, 'Match line (phone and server)', 'the score a face needs to be '
            'recognised, on the phone and on the server', owner_only=True, legacy='match'),
    Setting('match_margin', 0.05, 0.02, 0.20, 'Margin over the next worker', 'how far the best worker must lead the '
            'next one; two look-alikes are never decided alone', owner_only=True, legacy='margin'),
    Setting('resembles_floor', 0.30, 0.20, 0.40, '"Resembles" floor for a picked name', 'a picked name whose photo '
            'scores from here up to the match line is accepted and counted as a failed attempt; below it the entry '
            'goes to the project manager', owner_only=True),
    Setting('reregistration_attempts', 3, 2, 10, 'Failed attempts that open re-registration', 'failed attendance '
            'attempts within the days below'),
    Setting('reregistration_days', 7, 1, 30, 'Days the failed attempts are counted over', 'the window for the '
            'attempts above'),
    Setting('reregistration_min_hours', 1, 0, 48, 'Hours between the first and the last attempt', 'so one bad '
            'morning does not open re-registration'),
    Setting('attempt_window_minutes', 10, 1, 120, 'Minutes in which tries count as one attempt', 'tries soon after '
            'each other are one attempt'),
    Setting('picks_before_block', 5, 1, 20, 'Picked names before picking that worker is blocked', 'until the worker '
            'is registered again; then only marking by hand, to the project manager'),
    # P155 (owner, 1 December 2026): marking by hand (or by a picked name) is a small
    # allowance, opened only by failed face checks in a row of its capture session.
    Setting('failed_checks_mark_by_hand', 5, 1, 5, 'Failed checks in a row before "mark by hand"', 'failed face checks '
            'in a row of one capture session (one supervisor capturing one person, within the minutes above); a '
            'picked name needs them too'),
    Setting('hand_marks_before_reregistration', 3, 3, 5, 'Hand marks that open re-registration', 'marks by hand (or '
            'by a picked name) of one worker within the counting days below'),
    # P310 (proposal 9, phase 1): the rolling "week" of the P155 rules, held twice before (server and phone, 7 each).
    Setting('face_count_window_days', 7, 7, 30, 'Days hand marks are counted over', 'a rolling window, never a '
            'calendar week: the hand marks that open re-registration (on the phone too) and the supervisor review '
            'below', owner_only=True),
    # The older picks watch (`supervisor_watch_percent`) is replaced by this review (owner, 1 December 2026: one
    # supervisor review, not two); a value a site stored for it is no field any more and is never read.
    Setting('hand_mark_review_percent', 10, 5, 15, 'Supervisor review: hand marks, % of the team marks in the counting days',
            'from here HR, the project manager and the admin are alerted, at most once in 7 days per supervisor'),
    Setting('days_without_sync_stop', 2, 1, 3, 'Days without a sync before the phone marks nobody', 'by face or by '
            'hand, until it syncs again; the server refuses what it marked later', owner_only=True),
    # The key keeps its old name so phones already in use read it; its meaning is "lock", not "wipe" (owner,
    # 6 December 2026, after the MD's N31(b)).
    Setting('days_without_contact_wipe', 7, 1, 30, 'Days without server contact before the phone locks face data',
            'the phone hides and locks the face numbers and waiting photos until it is in contact again (no wipe)',
            owner_only=True),
    Setting('attestation_list_max_days', 3, 1, 14, 'Days the revocation list may be old', 'Google\'s list of revoked '
            'phone keys, fetched daily; older than this (or none), no phone is registered and the admin is alerted',
            owner_only=True),
    Setting('adaptive_templates', 3, 0, 10, 'Self-update templates per worker', 'strong, live matches the server '
            'confirmed, added to the worker\'s face; 0 switches the self-update off', owner_only=True),
    Setting('identify_per_hour', 120, 10, 600, 'Face checks an hour per person', 'the face checks one person asks the server for; a '
            'picked name counts too'),
    Setting('capture_per_hour', 120, 10, 600, 'Offline captures an hour per person', 'the captures one person sends to '
            'the server, at once or later, and how often their phone sends them'),
    Setting('enrol_per_hour', 40, 5, 200, 'Registrations an hour per person', 'the faces one person registers'),
    Setting('queue_photo_per_hour', 120, 10, 600, 'Capture photos opened an hour per person', 'a waiting '
            'capture\'s photo opened by the project manager, or a refused capture\'s photo in an attendance problem'),
    # P157 (owner, 1 December 2026; the developer's S-I2): how long a request ID and its first answer are kept. Never
    # under 90 days, so a phone that was offline for a long time still gets the first answer to a resend.
    Setting('request_keep_days', 90, 90, 365, 'Days a request ID is kept', 'a save sent again with the same ID within '
            'these days answers the first answer and does nothing twice'),
    # P158 6(b): the server's re-check of synced captures runs in the background.
    Setting('recheck_tries', 3, 1, 5, 'Tries of the server\'s re-check of a synced capture', 'after this many failed '
            'tries the capture waits for the project manager (nothing to approve, only to reject) and the admin is '
            'alerted'),
    Setting('recheck_stale_minutes', 5, 2, 30, 'Minutes before a waiting re-check is queued again', 'also the wait '
            'after each failed try (times the tries so far)'),
    # P355 (owner, 21 December 2026, #225): the face check report's "Close", a failed check whose best score lies
    # within this much under the match line. The report's alone: never sent to the phone.
    Setting('report_close_margin', 0.05, 0.01, 0.20, 'Face check report: "Close" within this much under the match '
            'line', 'a failed check scoring from the match line minus this up is shown as "Close", below as "Far"; '
            'the score itself is never shown', owner_only=True, phone=False),
)
BY_KEY = {s.key: s for s in SETTINGS}
OLD_DEFAULTS = {'match_line': 0.40}  # the site config defaults before P135 that give way to the new default
DEFAULTS = {s.key: s.default for s in SETTINGS}
OWNER_ONLY = tuple(s.key for s in SETTINGS if s.owner_only)
SERVER_ONLY = tuple(s.key for s in SETTINGS if not s.phone)


class SettingError(ValueError):
    pass


def cast(setting, raw):
    """The stored text or number as the setting's type; None when empty. Refuses anything else."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    if isinstance(raw, bool):
        raise SettingError(f'{setting.label}: a number is needed.')
    try:
        number = float(raw)
    except (TypeError, ValueError, OverflowError):
        raise SettingError(f'{setting.label}: a number is needed.')
    if not math.isfinite(number):
        raise SettingError(f'{setting.label}: a number is needed.')
    if setting.kind is int:
        if number != int(number):
            raise SettingError(f'{setting.label}: a whole number is needed.')
        return int(number)
    return number


def check(setting, number):
    if not (setting.low <= number <= setting.high):
        raise SettingError(f'{setting.label} must lie between {setting.low} and {setting.high}.')
    return number


def resolve(stored=None, legacy=None):
    """Every setting's value: the stored one (checked), else the older site config value where there is one
    (checked; ignored when out of range), else the default. Then the rules between settings."""
    stored, legacy = stored or {}, legacy if isinstance(legacy, dict) else {}
    values = {}
    for setting in SETTINGS:
        number = cast(setting, stored.get(setting.key))
        if number is not None:
            values[setting.key] = check(setting, number)
            continue
        if setting.legacy and setting.legacy in legacy:
            if setting.key in OLD_DEFAULTS and cast(setting, legacy[setting.legacy]) == OLD_DEFAULTS[setting.key]:
                # The old default of the server alone (0.40): the new line applies, because the phone now searches
                # every registered worker (review of #218). Any other value a site chose is kept.
                values[setting.key] = setting.default
                continue
            try:
                values[setting.key] = check(setting, cast(setting, legacy[setting.legacy]) if
                                            legacy[setting.legacy] is not None else setting.default)
                continue
            except SettingError:
                pass
        values[setting.key] = setting.default
    between(values)
    return values


def between(values):
    """The rules between settings."""
    if values['resembles_floor'] >= values['match_line']:
        raise SettingError('The "resembles" floor must be below the match line.')
    if values['days_without_contact_wipe'] < values['days_without_sync_stop']:
        raise SettingError('The phone must stop face marking before it wipes its face data: the days before the '
                           'wipe must not be fewer than the days before marking stops.')


def validate(stored, previous=None, owner=False, held=()):
    """For the doctype's validate(): every value in range, the rules between them, and the security numbers changed
    only by the owner. `held`: the security keys the database holds differently from the newest settings version
    (written around the page), refused with a message that says so. Returns the resolved values."""
    previous = previous or {}
    if not owner:
        for key in OWNER_ONLY:
            setting = BY_KEY[key]
            before, after = cast(setting, previous.get(key)), cast(setting, stored.get(key))
            # An empty entry stands for the default, so emptying a field is no way around the owner.
            before = setting.default if before is None else before
            after = setting.default if after is None else after
            if after != before:
                if key in held:
                    raise SettingError(f'{setting.label}: a security setting was changed outside this page; only the '
                                       'owner can confirm or restore it.')
                raise SettingError(f'{setting.label} is a security number: only the owner can change it.')
    return resolve(stored)


# ---------- on a site ----------

def _stored():
    import frappe
    try:
        return frappe.db.get_singles_dict(DOCTYPE, cast=False) or {}
    except Exception:  # before the migrate that creates the doctype: the defaults
        return {}


def _legacy():
    import frappe
    return (frappe.conf.get('custom_hr_face') or {}).get('thresholds') or {}


def values(trust_stored=False, report=None):
    """All settings of this site. A stored value that is somehow out of range (written around the form) falls back
    to the default rather than breaking face attendance. A security number that differs from the newest settings
    version (written around the page) is held at the version's value (P141), unless `trust_stored` (right after the
    page's own checked save); the hourly app_settings.check_settings tells the admin. `report`, a dict, receives the
    held keys under `held`."""
    stored, legacy = _stored(), _legacy()
    try:
        found = resolve(stored, legacy)
    except SettingError:
        found = resolve({}, legacy)
    held = []
    if not trust_stored:
        from erpnext_drive_integrations.custom_hr import app_settings
        record = (app_settings.newest_record() or {}).get('face') or {}
        held = [key for key in OWNER_ONLY if key in record and found.get(key) != record[key]]
        for key in held:
            found[key] = record[key]
    if report is not None:
        report.update(held=held)
    return found


def value(key):
    """One setting of this site, or its default when unset."""
    if key not in BY_KEY:
        raise KeyError(key)
    return values()[key]


def limit(key):
    """A callable for frappe's rate_limit(limit=...), read at each call; a fixed number for a whole number (P349)."""
    return (lambda: key) if isinstance(key, int) else (lambda: value(key))


def limited(key, method=None, id_of=None, header=True, methods=('POST',)):
    """Frappe's rate limit per person and hour (POST), with the setting's number read at every call, and the code
    `limit_reached` beside the refusal, as on every face refusal (P125, P135). With `method` and `id_of` (P157), a
    resend that will only get its kept first answer (request_log.is_repeat) is not counted. `methods`: the HTTP methods
    counted (`GET` for a read such as face_queue_photo)."""
    def decorate(fn):
        import functools

        import frappe
        from frappe.rate_limiter import rate_limit
        inner = rate_limit(limit=limit(key), seconds=60 * 60, methods=list(methods), ip_based=False,
                           user_based=True)(fn)

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            if method:
                from erpnext_drive_integrations.custom_hr import request_log
                if request_log.is_repeat(method, id_of(kwargs), header):
                    return fn(*args, **kwargs)
            try:
                return inner(*args, **kwargs)
            except frappe.RateLimitExceededError:
                frappe.local.response['code'] = 'limit_reached'
                raise
        return wrapper
    return decorate


def materialise():
    """On install and every migrate: write the value in force for every setting that has none yet, so the settings
    screen shows what applies (the older site config value where there was one) and the doctype wins from then on."""
    import frappe
    if not frappe.db.exists('DocType', DOCTYPE):
        return
    stored, resolved = _stored(), values()
    missing = {key: resolved[key] for key in BY_KEY if stored.get(key) in (None, '')}
    if missing:
        frappe.db.set_single_value(DOCTYPE, missing)
