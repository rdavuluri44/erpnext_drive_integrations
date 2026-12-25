"""The version handshake between the server and the mobile apps (P104; owner, 27 November 2026).

An app that is older than the server's functions should say "update needed" instead of showing strange errors.
`bootstrap` therefore tells the app three things: the server's `version`, the `contract` below, and the oldest app
version this site still accepts (`minimum_app_version`).

The contract is a short fingerprint of what the apps depend on: every function they may call in the modules listed
below (its name, what it takes and what it does in the function itself), the functions that shape what a phone
alert carries (`SHAPES`, P158) and the fields of the records they read.
It is written down here as `FINGERPRINT`, and `tests/test_mobile_contract.py` computes it again from the code: a
change to a mobile-facing function or field fails that test until the fingerprint here is renewed. Whoever renews
it decides, in the same change, whether older apps still work; if they do not, the site's
`mobile_minimum_app_version` is raised when the change is released.

This module needs no Frappe for the fingerprint, so the test and any tool can compute it from a checkout.
"""
import ast
import hashlib
import json
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
# The modules whose whitelisted functions the mobile apps call, and the records whose fields they read.
# P158: also the team tasks, the Inbox, the notification service's and the phone alerts' calls.
# P150: also the crash reports and Cockpit's card list (phone_app/api.py). P82: the phone sign-up calls.
MODULES = ('custom_hr/api.py', 'custom_hr/face_api.py', 'drive_store/api.py', 'team_tasks/api.py', 'team_tasks/inbox.py',
           'notifications/api.py', 'mobile_push/api.py', 'phone_app/api.py', 'phone_app/mobile_signup.py',
           # NP-1 (10 December 2026): the boundary walk's calls, so the app can tell a server that takes `seq`.
           'custom_hr/site_boundary_service.py',
           # P215 (10 December 2026): the zones of a site, the walk invitations list and the people search.
           'custom_hr/site_zones.py',
           # P298 (19 December 2026): each site's map file for drawing a zone on the map.
           'custom_hr/site_map.py',
           # P398 (25 December 2026): the owner and the administrators.
           'custom_hr/owner_api.py')
# P331: the reader calls in `phone_app/test_reports.py` are left out on purpose: only the agents' reader account calls them.
# P158: functions that are no calls but whose output the app reads, by name: what a phone alert carries.
SHAPES = (('mobile_push/rules.py', ('message', 'priority')),)
RECORDS = ('custom_hr/doctype/field_attendance_entry/field_attendance_entry.json',
           'custom_hr/doctype/field_face_capture/field_face_capture.json',
           'drive_store/doctype/drive_photo/drive_photo.json')
FINGERPRINT = 'df1c4ee31634'  # renewed 25 December 2026: the new calls of `custom_hr/owner_api.py` (P398), additive, no minimum raised; before it, on '0bdd580b3682': renewed 25 December 2026: `team_tasks.inbox.home` takes an optional `offline`, sent only by the Desk in the Windows client (P198); no phone app calls it; before it, on '2e05b45a4edb': P24 ('5d0e217dae26': `attendance_day_cancel`, `attendance_days_approved`, `attendance_day_cancelled` with `shift`; entry state Cancelled and exception kind Approved day cancelled, sent only to an app that asks (`cancelled_days`); `half_day` in `my_attendance`, `team` and `entry`) merged with one fingerprint for a new zone and its approval ('dae1d1feaab7', #225: `approve_signed` in `zones`, `may_decide` in `propose_drawn` and `close`), both on 'f23f9c9640d5' (#457); both sides kept, additive, no minimum raised.
VERSION = re.compile(r'\d{1,4}\.\d{1,4}\.\d{1,4}')
NO_MINIMUM = '0.0.0'


def _whitelisted(node):
    return isinstance(node, ast.FunctionDef) and any('whitelist' in ast.unparse(d) for d in node.decorator_list)


def _function_text(lines, node):
    """The function as written, from its first decorator to its last line, without comment-only lines, blank lines
    and trailing spaces: so a comment or an empty line does not change the fingerprint, and code does."""
    start = min([node.lineno] + [d.lineno for d in node.decorator_list])
    kept = [line.rstrip() for line in lines[start - 1:node.end_lineno]]
    return '\n'.join(line for line in kept if line.strip() and not line.strip().startswith('#'))


def parts(app=APP):
    """What the fingerprint is made of, in a fixed order: (what, text) pairs."""
    found = []
    for module in MODULES:
        source = (Path(app) / module).read_text(encoding='utf-8')
        lines = source.splitlines()
        for node in sorted((n for n in ast.parse(source).body if _whitelisted(n)), key=lambda n: n.name):
            found.append((f'{module}:{node.name}', _function_text(lines, node)))
    for module, names in SHAPES:
        source = (Path(app) / module).read_text(encoding='utf-8')
        lines = source.splitlines()
        nodes = {n.name: n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)}
        for name in names:
            found.append((f'{module}:{name}', _function_text(lines, nodes[name])))
    for record in RECORDS:
        fields = json.loads((Path(app) / record).read_text(encoding='utf-8'))['fields']
        text = '\n'.join(sorted(f"{f['fieldname']}:{f['fieldtype']}" for f in fields if f.get('fieldname')))
        found.append((record, text))
    return found


def compute(app=APP):
    digest = hashlib.sha256()
    for what, text in parts(app):
        digest.update(what.encode() + b'\0' + text.encode() + b'\0')
    return digest.hexdigest()[:12]


def minimum(value):
    """The oldest app version a site accepts, from its setting. Anything that is not `number.number.number` counts
    as no minimum, so a mistyped setting can never lock every phone out."""
    value = str(value or '').strip()
    return value if VERSION.fullmatch(value) else NO_MINIMUM

