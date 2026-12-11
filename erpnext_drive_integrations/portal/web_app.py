"""The Web app on thin clients, the Desk's side (P219; owner, 10 December 2026).

A thin client gets a "Web" button on the Desk's bar. It opens a second, sandboxed browser window on the thin client
with tiles of the allowed government sites; the window, its sites and a small helper on the thin client
(`127.0.0.1:8768`) are the thin client's side. The Desk page (`www/place_holder.html`, block "P219") shows the
button only in a browser the thin client marked (`?thinclient=1`), offers "Add a file from Drive", saves every
download from the sites at once into the person's Drive (Personal, folder Downloads) through the hidden Drive page
with the person's own sign-in, and at sign-out offers the downloads not saved yet.

This module holds the operational settings the Desk page reads (Single doctype **Desk Web Settings**, System
Manager): every value has a default and a range, is checked when it is saved, and a stored value out of range falls
back to its default, key by key. Who sees the button is set in **Desk App Access** (application "Web"), as for the
other applications (P189).

`check` and `clean` are plain rules; `settings` and `for_desk` read the site.
"""
import frappe

DOCTYPE = 'Desk Web Settings'
HANDOVER_LIMIT_MB = 100  # the thin client takes at most 100 MB per file handed over (agreed with its side)

# key: (default, lowest, highest, what it is)
SETTINGS = {
    'downloads_check_seconds': (4, 2, 60, 'How often the Desk looks for new downloads from the web browser while it '
                                          'is open, in seconds. The Desk also looks each time it comes to the front.'),
    'handover_max_mb': (100, 1, HANDOVER_LIMIT_MB, 'The largest Drive file a person may add to the web browser, in MB.'),
}


class SettingError(ValueError):
    """A value the settings screen refuses; `code` is the refusal code listed in the guide."""

    def __init__(self, message, code='web_setting_out_of_range'):
        super().__init__(message)
        self.code = code


def _number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().lstrip('-').isdigit():
        return int(value.strip())
    return None


def check(values):
    """Refuse a value that is not a whole number within its range (the save of the settings screen)."""
    for key, (_default, low, high, _what) in SETTINGS.items():
        if key not in values or values[key] in (None, ''):
            continue
        number = _number(values[key])
        if number is None:
            raise SettingError(f'{key} must be a whole number from {low} to {high}.', 'web_setting_not_a_number')
        if not low <= number <= high:
            raise SettingError(f'{key} must be from {low} to {high}; {number} is outside.')


def clean(values):
    """The settings in force: each stored value when it is a whole number in range, otherwise its default."""
    out = {}
    for key, (default, low, high, _what) in SETTINGS.items():
        number = _number((values or {}).get(key))
        out[key] = number if number is not None and low <= number <= high else default
    return out


def settings():
    """The settings in force on this site (defaults when the screen was never saved)."""
    try:
        stored = frappe.db.get_singles_dict(DOCTYPE) or {}
    except Exception:  # the doctype is not installed yet (before migrate): the defaults
        stored = {}
    return clean(stored)


def for_desk(allowed):
    """What the Desk page gets: the settings when this person may use the Web app, otherwise None (no button)."""
    return settings() if allowed else None
