"""What the server tells the phone app about itself on every start (P158; owner, 1 December 2026).

* **The release** (`release`): `bootstrap`'s `version` names the deployed revision, so a report from a phone says
  which server it spoke to. It is the calls' version (`CALLS_VERSION`) with the commit as build metadata
  (`0.2.0+421473d0c1a2`); without a known commit it stays `0.2.0`, as before. The commit is read from the site
  config `release_commit` (a deployment may set it) or from `release.json` beside this app's code, which
  `tools/render_runtime.py` writes into the build folder from the tested commit (`asset_version`).
* **The clock** (`clock`): the server's time in UTC with its offset, and the site's time zone, so the phone can tell a
  wrong phone clock or time zone from a wrong server one.
* **The restore marker** (`data_epoch`, `raise_data_epoch`): a number that changes whenever the site's data is put
  back from a backup (a restore, a test refresh). A phone that sees a different number knows the server may have
  forgotten saves it made after that backup, and asks `request_status` again for the saves it still holds.
* **The app's version on what it saves** (`app_version`): the `X-App-Version` header the app sends, kept on the
  request log rows and on Field Attendance Entry, so a fault can be traced to the app version that made it.

Nothing here is a setting: the values come from the deployment and the clock.
"""
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import frappe

CALLS_VERSION = '0.2.0'
RELEASE_FILE = Path(__file__).resolve().parents[1] / 'release.json'
COMMIT = re.compile(r'[0-9a-f]{7,64}')
EPOCH_KEY = 'custom_hr_data_epoch'
APP_VERSION_HEADER = 'X-App-Version'
APP_VERSION = re.compile(r'[A-Za-z0-9._+-]{1,40}')


def _commit():
    value = str(frappe.conf.get('release_commit') or '').strip().lower()
    if not COMMIT.fullmatch(value):
        try:
            value = str(json.loads(RELEASE_FILE.read_text(encoding='utf-8')).get('commit') or '').strip().lower()
        except (OSError, ValueError, AttributeError):
            value = ''
    return value if COMMIT.fullmatch(value) else None


def release():
    """`0.2.0+<first 12 characters of the commit>`, or `0.2.0` when the deployment names no commit."""
    commit = _commit()
    return f'{CALLS_VERSION}+{commit[:12]}' if commit else CALLS_VERSION


def time_zone():
    """The site's system time zone (System Settings), as Frappe reads it; the server's own when none is set."""
    try:
        from frappe.utils import get_system_timezone
        return get_system_timezone()
    except Exception:  # an older Frappe or no database: the zone is a hint for the phone, never a reason to fail
        return None


def clock(now=None):
    """`server_now_utc` (ISO 8601 with its offset, `2026-12-01T03:30:00+00:00`) and `time_zone` (for example
    `Asia/Kolkata`)."""
    now = now or datetime.now(timezone.utc)
    return {'server_now_utc': now.astimezone(timezone.utc).isoformat(timespec='seconds'), 'time_zone': time_zone()}


def data_epoch():
    """The restore marker: 0 until the first restore, then the number the last restore set."""
    try:
        return int(frappe.db.get_default(EPOCH_KEY) or 0)
    except (TypeError, ValueError):
        return 0


def next_epoch(current, now_seconds):
    """A new marker that is never one a phone saw before: higher than the restored one and at least the restore's
    time in seconds. (current + 1 alone could repeat: a second restore of the same backup would set the same number
    again, and a phone that saw the first restore would not notice the second.)"""
    return max(int(current or 0) + 1, int(now_seconds))


def raise_data_epoch():
    """Raise the restore marker, as the restore step does (`tools/restore_test_data.py`). By hand, after any other
    restore of the site's database: `bench --site <site> execute
    erpnext_drive_integrations.custom_hr.handshake.raise_data_epoch` (bench commits it). Not a call over HTTP: only
    whoever runs bench on the server raises it. Answers the new marker."""
    value = next_epoch(data_epoch(), time.time())
    frappe.db.set_default(EPOCH_KEY, str(value))
    return {'data_epoch': value}


def app_version():
    """The app version the caller sent in `X-App-Version`, cut to a safe form; None without one (the Desk, a job, an
    older app)."""
    # Looked up when needed, so a test's small fake Frappe without it still works (as request_log._busy).
    header = getattr(frappe, 'get_request_header', None)
    try:
        value = str((header(APP_VERSION_HEADER) if header else None) or '').strip()
    except Exception:  # no request (a background job)
        value = ''
    if not value:  # a background job saving for an app request (face_sync's re-check, P158 6(b))
        # frappe.flags is a frappe._dict (attribute access, None when missing); a test's fake may be a namespace.
        value = str(getattr(getattr(frappe, 'flags', None), 'app_version', None) or '').strip()
    return value if APP_VERSION.fullmatch(value) else None
