"""The Desk's file tabs: how many files can be open at once (P277; owner, 16 December 2026).

Every open file keeps its own Drive page and editor alive (`www/place_holder.html`, block "P277"), and each holds
memory in the person's browser, which is tight on a 4 GB thin client. So the Desk opens at most this many files at
once; one more is refused with the owner-agreed text "Close a file first: up to <n> files can be open at once." (the
tab row shows it, the file does not open; the person closes a tab and opens the file again).

This module holds that operational setting (Single doctype **Desk File Tab Settings**, System Manager, changes
logged): it has a default and a range, is checked when it is saved, and a stored value out of range falls back to the
default. `check` and `clean` are plain rules; `settings` reads the site.
"""
import frappe

DOCTYPE = 'Desk File Tab Settings'

# key: (default, lowest, highest, what it is)
SETTINGS = {
    'files_open_max': (4, 2, 12, 'How many files a person can have open at once in the Desk. One more is refused '
                                 'with "Close a file first: up to <n> files can be open at once."'),
}


class SettingError(ValueError):
    """A value the settings screen refuses; `code` is the refusal code listed in the guide."""

    def __init__(self, message, code='file_tabs_setting_out_of_range'):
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
            raise SettingError(f'{key} must be a whole number from {low} to {high}.', 'file_tabs_setting_not_a_number')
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
