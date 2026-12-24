"""The site's locale: one setting, default India (owner, 22 December 2026).

The owner: "build 'locale' as configurable item with default set to india / force date format in dd-mmm-yy format as
far as possible / give thousand separator in indian style (lakhs and crores, not in millions) xx,xx,xx,xxx / add few
more locale parameters specific to india / let all this captured and configured in onlyoffice / as default".

One field, `locale`, on the Single doctype **Desk Web Settings** (System Manager), default `India`, one of `LOCALES`.
It drives:

- **The ERP's own formats** (System Settings): the date format, the number format and the first day of the week. The
  pinned Frappe (v16) offers no dd-MMM-yy date format, so its Desk shows dd-mm-yyyy, the nearest it offers. Indian
  digit grouping `#,##,###.##` is offered, and Frappe then also writes amounts in words in lakhs and crores. A value
  is changed only while it is still untouched: empty, Frappe's own fallback, or the previous locale's value; a choice
  an admin made is kept (`changes`). Country, currency and time zone are only filled when empty, never changed on a
  live site (a new time zone would shift how stored times read).
- **Our own pages and mails:** dates as dd-MMM-yy (22-Dec-26) for every locale, with English month names
  (`display_date`, `display_datetime`).
- **The office editor (ONLYOFFICE):** the region its new and "General" cells follow (en-IN: lakh grouping, Indian
  dates and the rupee). The Desk tells Drive with its look message, Drive keeps it in the browser and hands it to the
  editor's start page when the editor asks for the mode (`for_desk`); the start page falls back to en-IN.

Applied once at install (`install_defaults`, after_install) and once at the update that brings it (patch
`portal.patches.locale_defaults`), and whenever an admin changes the setting (Desk Web Settings, on_update).

`check`, `clean`, `changes`, `display_date` and `display_datetime` are plain rules; `settings`, `apply` and
`install_defaults` read and write the site.
"""
import datetime

DOCTYPE = 'Desk Web Settings'
FIELD = 'locale'
DEFAULT = 'India'

# System Settings keys that follow the locale while untouched, with the value Frappe itself uses when none is set
# (frappe/locale.py of the pinned Frappe).
FOLLOWS = {'date_format': 'yyyy-mm-dd', 'number_format': '#,###.##', 'first_day_of_the_week': 'Sunday'}
# System Settings keys that are only filled when empty.
FILLS = ('country', 'currency', 'time_zone')

LOCALES = {
    'India': {
        'region': 'en-IN',                      # ONLYOFFICE editorConfig.region
        'date_format': 'dd-mm-yyyy',            # Frappe offers no dd-MMM-yy; the nearest it offers
        'number_format': '#,##,###.##',         # lakhs and crores: 12,34,56,789.00
        'first_day_of_the_week': 'Monday',
        'country': 'India',
        'currency': 'INR',
        'time_zone': 'Asia/Kolkata',
    },
    'United Kingdom': {
        'region': 'en-GB',
        'date_format': 'dd-mm-yyyy',
        'number_format': '#,###.##',
        'first_day_of_the_week': 'Monday',
        'country': 'United Kingdom',
        'currency': 'GBP',
        'time_zone': 'Europe/London',
    },
}
MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


class SettingError(ValueError):
    """A value the settings screen refuses; `code` is the refusal code listed in the guide."""

    def __init__(self, message, code='locale_not_offered'):
        super().__init__(message)
        self.code = code


def check(value):
    """Refuse a locale that is not offered (the save of the settings screen). Empty means the default."""
    if value in (None, ''):
        return
    if value not in LOCALES:
        raise SettingError(f'locale must be one of {", ".join(LOCALES)}; {value!r} is not offered.')


def clean(value):
    """The locale in force: the stored one when offered, otherwise the default."""
    return value if value in LOCALES else DEFAULT


def profile(name):
    return dict(LOCALES[clean(name)], name=clean(name))


def changes(current, name, previous=None):
    """The System Settings values to write for locale `name`, given the stored ones (`current`): a format key while it
    is untouched (empty, Frappe's fallback or the previous locale's value), a fill key only while it is empty."""
    want, before = LOCALES[clean(name)], LOCALES.get(previous) or {}
    out = {}
    for key, fallback in FOLLOWS.items():
        have = (current or {}).get(key)
        if have in (None, '', fallback, before.get(key)) and have != want[key]:
            out[key] = want[key]
    for key in FILLS:
        if (current or {}).get(key) in (None, ''):
            out[key] = want[key]
    return out


def _as_datetime(value):
    if isinstance(value, datetime.datetime):
        return value
    if isinstance(value, datetime.date):
        return datetime.datetime(value.year, value.month, value.day)
    if isinstance(value, str) and value.strip():
        text = value.strip().replace('T', ' ')
        for size, pattern in ((19, '%Y-%m-%d %H:%M:%S'), (16, '%Y-%m-%d %H:%M'), (10, '%Y-%m-%d')):
            try:
                return datetime.datetime.strptime(text[:size], pattern)
            except ValueError:
                continue
    return None


def display_date(value):
    """dd-MMM-yy with English month names (22-Dec-26), or '' when there is no date."""
    moment = _as_datetime(value)
    return f'{moment.day:02d}-{MONTHS[moment.month - 1]}-{moment.year % 100:02d}' if moment else ''


def display_datetime(value):
    """dd-MMM-yy, HH:mm (22-Dec-26, 14:05), or '' when there is no date."""
    moment = _as_datetime(value)
    return f'{display_date(moment)}, {moment:%H:%M}' if moment else ''


def settings():
    """The locale in force on this site (the default when the screen was never saved)."""
    import frappe
    try:
        stored = (frappe.db.get_singles_dict(DOCTYPE) or {}).get(FIELD)
    except Exception:  # the doctype is not installed yet (before migrate): the default
        stored = None
    return profile(stored)


def for_desk():
    """What the Desk page tells Drive and the office editor."""
    locale = settings()
    return {'locale': locale['name'], 'region': locale['region']}


def apply(previous=None, name=None):
    """Write the locale's System Settings values that are still untouched; returns what was written."""
    import frappe
    name = clean(name if name is not None else settings()['name'])
    doc = frappe.get_single('System Settings')
    out = changes({key: doc.get(key) for key in (*FOLLOWS, *FILLS)}, name, previous)
    if out:
        doc.update(out)
        doc.save(ignore_permissions=True)  # System Settings' own save also refreshes the site defaults Frappe reads
    return out


def install_defaults():
    """Once per site (after_install and the patch): store the default locale when none is stored, then apply it."""
    import frappe
    stored = frappe.db.sql('SELECT value FROM `tabSingles` WHERE doctype=%s AND field=%s', (DOCTYPE, FIELD))
    if not stored or stored[0][0] in (None, ''):
        frappe.db.set_single_value(DOCTYPE, FIELD, DEFAULT)
    try:
        apply()
    except Exception:  # a System Settings value that no longer validates must not stop the install or the update
        frappe.log_error(title='Locale: System Settings not changed')
