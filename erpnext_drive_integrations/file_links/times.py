"""When a link to one of our files and its one-time code end, in real time (P198; owner, 27 December 2026). An
administrator can change the site's time zone, and Frappe keeps a time as the site's clock showed it: read in another zone
it is another moment. So the ends are kept and compared in UTC (`ends_utc`, `code_ends_utc`). `expires_at` and
`code_expires_at` are the same moments as people read them, and what a version from before this reads after a rollback.

A row without the UTC time (made by such a version, or before the migrate) is read in the site's zone of now, as it always
was; the patch `link_times` and the hourly job write what is missing.
"""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import frappe
from frappe.utils import get_datetime

REAL = ('ends_utc', 'code_ends_utc')
LATER = (*REAL, 'chat_private', 'opened_private', 'code_to', 'outside_contact', 'opens_utc')      # columns that came after the first version


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _zone():
    try:
        return ZoneInfo(str(frappe.utils.get_system_timezone()))
    except Exception:  # noqa: BLE001 - a zone nobody knows: Frappe's own clock shows UTC then
        return timezone.utc


def real(site_time):
    """A time as the site's clock shows it, in UTC."""
    return get_datetime(site_time).replace(tzinfo=_zone()).astimezone(timezone.utc).replace(tzinfo=None)


def site(utc_time):
    """A UTC time as the site's clock shows it, in the zone of now: what people read."""
    return get_datetime(utc_time).replace(tzinfo=timezone.utc).astimezone(_zone()).replace(tzinfo=None)


def _end(row, in_utc, as_read):
    if row.get(in_utc):
        return get_datetime(row.get(in_utc))
    return real(row.get(as_read)) if row.get(as_read) else None


def ends(row):
    """The link's end in UTC, or None."""
    return _end(row, 'ends_utc', 'expires_at')


def code_ends(row):
    return _end(row, 'code_ends_utc', 'code_expires_at')


def shown(row):
    """The link's end as people read it, or None."""
    end = ends(row)
    return site(end) if end else None


def migrated(doctype):
    """Whether the columns are there: new code may run for some minutes before `bench migrate`."""
    return bool(frappe.db.has_column(doctype, 'ends_utc'))


def fields(doctype, names):
    """What may be read of a row now."""
    return [name for name in names if name not in LATER or frappe.db.has_column(doctype, name)]
