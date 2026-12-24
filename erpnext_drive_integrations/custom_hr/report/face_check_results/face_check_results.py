"""Face Check Results (P355; owner, 21 December 2026, #225): the Desk report of the online face checks (P354's rows of
Field Face Attempt), for the admin and the HR Head. Read only.

* **Counts:** one row per day and site: all checks, matched, and each of the five reasons a check failed.
* **Failed checks:** one row each: time, site, the worker only when the row already names one, the reason, and how
  close it came in words ("Close", "Far", "No face came close"; empty for a photo of a photo, where nobody was
  compared). In this report the score itself is never shown, exported, answered or logged.

Never a prepared report (a background run with stored results would skip the role check and the log):
`prepared_report` stays 0 and `disable_prepared_report_automation` is 1 (Frappe v16 would otherwise switch it to
prepared after one run over 15 seconds), a run as a background job is refused, and a period is at most MAX_DAYS, a
fixed safety limit, so a run stays short.

Who may open it is the owner's setting `face_report_roles` (System Manager, HR Manager); the server refuses anyone
else (`not_allowed`). Every view is written in Frappe's Access Log (who, this report and its filters, when). There is
no export, whoever asks: inside a web request the report runs only through Frappe's on-screen `run`; every other path
(Export, which Frappe allows any System Manager; the server-side report PDF; Auto Email Report's "Download" and
"Send Now"; a background job) is refused with "This report opens on screen only.". It does not rely on export rights.
Print opens on screen and its PDF button is refused too; only the browser's own print (or save as PDF) of the
screen cannot be stopped. No photo, no face numbers, nothing stored about a face, nothing sent to a phone.
"""
import json

import frappe
from frappe.utils import getdate

LOG = 'Field Face Attempt'
REPORT = 'Face Check Results'
COUNTS, FAILED = 'Counts', 'Failed checks'
MATCH, FAILED_CHECK = 'match', 'failed_check'
# P354's five reasons, in the agreed order, with the words shown.
REASONS = (('none', 'No one close enough'), ('uncertain', 'Not sure who it is'), ('not_live', 'Not a live face'),
           ('photo_of_photo', 'Photo of a photo'), ('other_team', 'Looks like a worker from another team'))
WORDS = dict(REASONS)
CLOSE, FAR, NO_SCORE, NOT_KNOWN = 'Close', 'Far', 'No face came close', 'Not known'
REFUSED = 'You are not allowed to see this report.'  # role-neutral: true however the owner sets face_report_roles
ON_SCREEN_ONLY = 'This report opens on screen only.'  # any path but the on-screen run: export, PDF, email, a job
PHOTO_OF_PHOTO = 'photo_of_photo'
MAX_DAYS = 92  # a fixed safety limit (about a quarter), not a setting: it keeps a run short

COUNT_COLUMNS = [
    {'fieldname': 'day', 'label': 'Day', 'fieldtype': 'Date', 'width': 110},
    {'fieldname': 'site', 'label': 'Site', 'fieldtype': 'Link', 'options': 'Field Site', 'width': 180},
    {'fieldname': 'checks', 'label': 'Face checks', 'fieldtype': 'Int', 'width': 110},
    {'fieldname': 'matched', 'label': 'Matched', 'fieldtype': 'Int', 'width': 100},
] + [{'fieldname': key, 'label': words, 'fieldtype': 'Int', 'width': 150} for key, words in REASONS]
FAILED_COLUMNS = [
    {'fieldname': 'at', 'label': 'Time', 'fieldtype': 'Datetime', 'width': 170},
    {'fieldname': 'site', 'label': 'Site', 'fieldtype': 'Link', 'options': 'Field Site', 'width': 180},
    {'fieldname': 'worker', 'label': 'Worker', 'fieldtype': 'Data', 'width': 220},
    {'fieldname': 'reason', 'label': 'Reason', 'fieldtype': 'Data', 'width': 260},
    {'fieldname': 'how_close', 'label': 'How close', 'fieldtype': 'Data', 'width': 170},
]


def allowed(user):
    """The roles of the owner's setting `face_report_roles`; nobody else, whatever the Desk shows."""
    from erpnext_drive_integrations.custom_hr import app_settings
    return bool(set(app_settings.values()['face_report_roles']) & set(frappe.get_roles(user)))


def face_checks(rows):
    """The online face checks among the rows: a server match, or a failed check with one of P354's reasons. A picked
    name's failed check (its outcome is a pick's) and a phone's own check are no face check of the server."""
    return [r for r in rows if r.get('kind') == MATCH or (r.get('kind') == FAILED_CHECK and r.get('outcome') in WORDS)]


def counts(rows):
    """One row per day and site, newest day first."""
    found = {}
    for r in face_checks(rows):
        key = (getdate(r['at']), r.get('site'))
        row = found.setdefault(key, dict(day=key[0], site=key[1], checks=0, matched=0, **{k: 0 for k, _ in REASONS}))
        row['checks'] += 1
        row['matched' if r['kind'] == MATCH else r['outcome']] += 1
    return [found[k] for k in sorted(found, key=lambda k: (k[0], k[1] or ''), reverse=True)]


def how_close(score, line, margin, reason=None):
    """Words, never the number; empty for a photo of a photo (nobody was compared). A Float column is stored as 0 when
    P354 kept none, and a real best score is never 0 (the engine keeps candidates above its floor)."""
    if reason == PHOTO_OF_PHOTO:
        return ''
    if not score:
        return NO_SCORE
    return CLOSE if score >= line - margin else FAR


def failed(rows, line, margin, names):
    """One row per failed check, newest first. The worker only when the row already names one."""
    out = [dict(at=r['at'], site=r.get('site'), reason=WORDS[r['outcome']], how_close=how_close(r.get('score'), line, margin, r['outcome']),
                worker=names.get(r['employee'], r['employee']) if r.get('employee') else NOT_KNOWN)
           for r in face_checks(rows) if r['kind'] == FAILED_CHECK]
    return sorted(out, key=lambda r: str(r['at']), reverse=True)


RUN = 'frappe.desk.query_report.run'  # the one call that shows the rows on screen (Desk, dashboard chart, number card)


def on_screen(request, form):
    """An allow-list, not a block-list: inside a web request only Frappe's `run` may run this report, named by the
    last part of the path, with no other command in the form. Everything else that reaches `execute` in a request is
    refused: `export_query`, the server-side report PDF, Auto Email Report's "Download" and "Send Now", any other
    caller. No request (a console, a test) runs as before."""
    if request is None:
        return True
    path = str(getattr(request, 'path', '') or '').rstrip('/').rsplit('/', 1)[-1]
    return path == RUN and str(form.get('cmd') or RUN) == RUN


def execute(filters=None):
    filters = frappe._dict(filters or {})
    user = frappe.session.user
    if not allowed(user):
        frappe.local.response['code'] = 'not_allowed'
        raise frappe.PermissionError(REFUSED)
    if getattr(frappe.local, 'job', None):
        # Frappe's prepared report runs this in a background job and stores the result: never for this report.
        frappe.local.response['code'] = 'not_allowed'
        raise frappe.PermissionError(ON_SCREEN_ONLY)
    if not on_screen(getattr(frappe.local, 'request', None), getattr(frappe.local, 'form_dict', None) or {}):
        # Frappe lets a System Manager export any report, and other calls (email, server PDF) run it too.
        frappe.local.response['code'] = 'not_allowed'
        raise frappe.PermissionError(ON_SCREEN_ONLY)
    start, end = getdate(filters.get('from_date')), getdate(filters.get('to_date'))
    if start > end:
        frappe.throw('"From" must not be after "To".')
    if (end - start).days + 1 > MAX_DAYS:
        frappe.throw(f'Choose at most {MAX_DAYS} days at a time.')
    view = FAILED if filters.get('view') == FAILED else COUNTS
    # Every view is logged before anything is read (who, this report, its filters, when). make_access_log queues the
    # row (a deferred insert) in a GET: a view is refused only when the queueing itself fails.
    from frappe.core.doctype.access_log.access_log import make_access_log
    make_access_log(doctype=LOG, report_name=REPORT, method=view,
                    filters=json.dumps({'view': view, 'from_date': str(start), 'to_date': str(end),
                                        'site': filters.get('site') or None}, sort_keys=True))
    where = {'source': 'Online', 'kind': ['in', [MATCH, FAILED_CHECK]], 'at': ['between', [str(start), str(end)]]}
    if filters.get('site'):
        where['site'] = filters.get('site')
    # ponytail: every row of the period (at most MAX_DAYS) in memory, and `site` has no index; a database count per
    # day and site, and an index, if the rows grow large.
    rows = frappe.get_all(LOG, filters=where, fields=['at', 'site', 'kind', 'outcome', 'score', 'employee'],
                          order_by='at desc')
    if view == COUNTS:
        return COUNT_COLUMNS, counts(rows)
    from erpnext_drive_integrations.custom_hr import face_service, face_settings
    line, margin = face_service.rules()['match'], face_settings.value('report_close_margin')
    named = sorted({r['employee'] for r in rows if r.get('employee')})
    names = dict(frappe.get_all('Employee', filters={'name': ['in', named]}, fields=['name', 'employee_name'],
                                as_list=True)) if named else {}
    return FAILED_COLUMNS, failed(rows, line, margin, names)
