"""The archive for old files (P397): its settings, states and times. Without Frappe.

Written with AI assistance (Claude Code).
"""
import re
from datetime import timedelta

ENTRY, REQUEST, SETTINGS_DOCTYPE = 'Archived File', 'Archive Request', 'File Archive Settings'

# An entry's states. The original exists in COPYING and HERE; it may exist in LEAVING and RETURNING (the step may have
# been cut off on either side of the move); it is gone in AWAY.
COPYING, LEAVING, AWAY, RETURNING, HERE, DELETING, DELETED = (
    'Copying', 'Leaving', 'In the archive', 'Returning', 'Brought back', 'Deleting', 'Deleted')
STATES = (COPYING, LEAVING, AWAY, RETURNING, HERE, DELETING, DELETED)
OUT = (LEAVING, AWAY, RETURNING)        # the person sees "In the archive"
HELD = (COPYING, *OUT, HERE)            # there may be copies: a file that is not here can be asked for

# A request's states.
OPEN, SERVED, FAILED, DONE = 'Open', 'Served', 'Failed', 'Done'
REQUEST_STATES = (OPEN, SERVED, FAILED, DONE)

KINDS = ('links', 'mail', 'drive')
DUE_HOURS = 24              # promised to the person, so no setting
URGENT_HOURS = 20           # from here on a request is served outside the quiet hours too
MAX_FILE_BYTES = 5 * 1000 ** 3      # one upload to an S3 store takes 5 GiB at most; a larger file stays where it is
IDS_MAX = 100               # files one call may ask the state of
ID_MAX = 140

SETTINGS = (
    {'key': 'archive_after_days', 'label': 'Days after which a file goes to the archive', 'default': 1095, 'low': 365,
     'high': 3650},
    {'key': 'archive_back_days', 'label': 'Days a file stays here after it was brought back', 'default': 30, 'low': 1,
     'high': 365},
    {'key': 'archive_night_gb', 'label': 'Most GB moved in one night', 'default': 20, 'low': 1, 'high': 500},
    {'key': 'archive_speed_mb', 'label': 'Most MB read or written in a second', 'default': 20, 'low': 1, 'high': 200},
    {'key': 'archive_asks_per_day', 'label': 'Files one person may ask for in a day', 'default': 50, 'low': 1,
     'high': 500},
    {'key': 'archive_check_days', 'label': 'Days after which both copies of a file are read and compared again',
     'default': 180, 'low': 30, 'high': 730},
)
TIMES = ({'key': 'archive_quiet_from', 'label': 'Quiet hours from', 'default': '22:00'},
         {'key': 'archive_quiet_to', 'label': 'Quiet hours to', 'default': '06:00'})
SWITCHES = tuple({'key': f'archive_{kind}', 'kind': kind, 'default': 0} for kind in KINDS)
QUIET_MINUTES_MIN = 60      # shorter, and the night job would never get through

REFUSALS = {
    'not_available': 'this kind of file has no archive',
    'not_found': 'no such file, or this person may not open it',
    'too_many': 'the person asked for too many files today, or for too many at once',
    'not_allowed': 'only an administrator',
}


def number(value):
    """A whole number as a form or a database gives it, or None."""
    if isinstance(value, bool):
        return None
    text = str(value if value is not None else '').strip()
    return int(text) if re.fullmatch(r'-?\d{1,9}', text) else None


def minutes(text):
    """Minutes since midnight of `HH:MM` (a stored time may carry seconds), or None."""
    found = re.fullmatch(r'([01]?\d|2[0-3]):([0-5]\d)(:[0-5]\d(\.\d+)?)?', str(text or '').strip())
    return int(found[1]) * 60 + int(found[2]) if found else None


def checked(values):
    """The settings as saved, checked. ValueError names the box that is wrong."""
    out = {}
    for spec in SETTINGS:
        value = number(values.get(spec['key']))
        if value is None or not spec['low'] <= value <= spec['high']:
            raise ValueError(f"{spec['label']}: {spec['low']} to {spec['high']}.")
        out[spec['key']] = value
    for spec in TIMES:
        value = minutes(values.get(spec['key']) or spec['default'])     # an empty box takes its default
        if value is None:
            raise ValueError(f"{spec['label']}: a time such as {spec['default']}.")
        out[spec['key']] = f'{value // 60:02d}:{value % 60:02d}'
    if quiet_minutes(out) < QUIET_MINUTES_MIN:
        raise ValueError('The quiet hours last at least one hour.')
    for spec in SWITCHES:
        out[spec['key']] = 1 if number(values.get(spec['key'])) == 1 else 0
    return out


def in_force(stored):
    """What applies now: a value that is missing or outside its range counts as the default; a switch that is not
    clearly on is off."""
    out = {}
    for spec in SETTINGS:
        value = number(stored.get(spec['key']))
        out[spec['key']] = value if value is not None and spec['low'] <= value <= spec['high'] else spec['default']
    for spec in TIMES:
        value = minutes(stored.get(spec['key']))
        out[spec['key']] = spec['default'] if value is None else f'{value // 60:02d}:{value % 60:02d}'
    if quiet_minutes(out) < QUIET_MINUTES_MIN:
        out.update({spec['key']: spec['default'] for spec in TIMES})
    for spec in SWITCHES:
        out[spec['key']] = 1 if number(stored.get(spec['key'])) == 1 else 0
    return out


def quiet_minutes(settings):
    """How long the quiet hours last; from and to alike is none at all."""
    return (minutes(settings['archive_quiet_to']) - minutes(settings['archive_quiet_from'])) % 1440


def quiet(now, settings):
    """Whether `now` lies in the quiet hours, which may pass midnight."""
    at = now.hour * 60 + now.minute
    return (at - minutes(settings['archive_quiet_from'])) % 1440 < quiet_minutes(settings)


def night(now, settings):
    """The day a quiet time began on: the night's GB are counted under it."""
    return (now - timedelta(minutes=minutes(settings['archive_quiet_from']))).date().isoformat()


def late(asked_at, now):
    return now - asked_at >= timedelta(hours=DUE_HOURS)


def urgent(asked_at, now):
    return now - asked_at >= timedelta(hours=URGENT_HOURS)


def clean_id(value):
    """A file's id as a page sends it, or None. It is only ever looked up, never used as a path."""
    return value if isinstance(value, str) and 0 < len(value) <= ID_MAX and value.isprintable() else None
