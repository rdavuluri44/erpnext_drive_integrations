"""P409, on the real Frappe with all our apps: an outside reader opens no kind of record, also none that is shared with everybody, and the
check for the test site (outside_access/check.py) says so when it is not true. Called by trial.py. Made-up records only.
"""

START = '''
import json, frappe
frappe.init(site="new.localhost"); frappe.connect()
from erpnext_drive_integrations.outside_access import check, door
'''
# With chat set up (nothing answers there), so that a saved account is written into the sign-in registry: "seen" shows that it would be.
WELL = START + '''
import tempfile
from pathlib import Path
from erpnext_drive_integrations.chat_rooms import sync
from erpnext_drive_integrations.portal import sso
sso.STATE_PATH = str(Path(tempfile.mkdtemp()) / "sessions.sqlite3")
frappe.conf.chat_rooms = {"url": "http://127.0.0.1:9", "server_name": "chat.example", "token": "made-up"}
frappe.get_doc({"doctype": "User", "email": "seen@example.com", "first_name": "Seen", "send_welcome_email": 0}).insert(ignore_permissions=True)
frappe.db.rollback()
said = check.every_kind()
said["waiting"] = [row["user"] for row in sync._waiting("SELECT user FROM chat_follow")]
print("LOOK" + json.dumps({**said, "left": frappe.db.exists("User", check.WHO), "shares": frappe.db.count("DocShare", {"everyone": 1})}, default=str))
'''
# The same with the part taken out that closes shares: the check has to name what is open then.
WITHOUT = START + '''
door.no_shares = lambda: None
print("LOOK" + json.dumps(check.every_kind(), default=str))
'''
# As a request does it: a workbook that everybody may read, asked for by somebody of the company and by an outside reader.
STAFF = START + '''
from erpnext_drive_integrations.outside_access import readers
frappe.db.commit = lambda *a, **k: None
book = frappe.get_doc({"doctype": "Insights Workbook", "title": "Made up"}).insert(ignore_permissions=True)
share = frappe.get_doc({"doctype": "DocShare", "share_doctype": "Insights Workbook", "share_name": book.name, "everyone": 1, "read": 1})
share.name = "made-up-share"
share.db_insert()
now = readers.clock()
readers.everybody = lambda: {"reader@example.com": [{"case": "x", "starts": now - 60, "ends": now + 60, "on": True}]}
answers = {}
for who in ("staff@example.com", "reader@example.com"):
    door.no_shares()
    door.no_shares()
    try:
        listed = frappe.get_list("Insights Workbook", pluck="name", user=who)
    except frappe.PermissionError:
        listed = []
    answers[who] = [bool(frappe.has_permission("Insights Workbook", "read", doc=book.name, user=who)), str(book.name) in map(str, listed)]
frappe.db.rollback()
print("LOOK" + json.dumps(answers))
'''


def tried(check, in_the_site):
    said = in_the_site(WELL)
    print('   ', {key: len(value) if isinstance(value, list) else value for key, value in said.items()})
    print('    not tried:', said['not_tried'])
    check('an outside reader opens no kind of record', said['open'] == [], said['open'][:60])
    check('nor one of the account itself', said['own'] == [], said['own'])
    check('hundreds of kinds were asked', said['kinds'] > 500, said['kinds'])
    # On a new site the rows of DefaultValue belong to no record, only to Frappe's own word for the site's defaults.
    left = [each for each in said['not_tried'] if each[1] != 'virtual' and each != ['DefaultValue', 'no record above']]
    check('every kind that is a table was tried', not left, left)
    check('the check leaves nothing behind', not said['left'], said['left'])
    check('nor in the sign-in registry, where any other new account waits for chat', said['waiting'] == ['seen@example.com'], said['waiting'])
    without = in_the_site(WITHOUT)
    named = {kind for what, kind, _ in without['open'] if what in ('read when shared', 'list when shared')}
    check('without the part that closes shares the check names the kinds that open', len(named) > 100, without['open'][:20])
    check('and counts the own account apart', any(kind == 'User' for _, kind, _ in without['own']), without['own'])
    answers = in_the_site(STAFF)
    check('a workbook shared with everybody: the company reads it, an outside reader does not',
          answers == {'staff@example.com': [True, True], 'reader@example.com': [False, False]}, answers)
