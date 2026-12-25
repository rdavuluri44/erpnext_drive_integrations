"""P198, third build (owner, 25 December 2026): the administrators' page "Commands", the server's side.

| Situation | What happens |
| A System Manager saves Name, Page it opens, Who sees it | kept; the Desk offers it to people with that role |
| A page that is not one of our own applications | "Only pages of our own apps can be opened. Nothing was saved." |
| Somebody without the role, or whose Desk does not have the application | the command is not handed out |

The Desk's own check is in tests/test_desk_keys.py. Written with AI assistance.
"""
import json
import subprocess
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'erpnext_drive_integrations'
DOCTYPES = APP / 'cloud_integrations/doctype'
APPS = [{'id': 'erpnext', 'url': '/desk/setup/home'}, {'id': 'drive', 'url': 'https://drive.example.com/'},
        {'id': 'admin', 'url': '/admin-board'}, {'id': 'chat', 'url': 'https://chat.example.net/'}]

# Frappe is replaced in a process of its own: the module under test keeps its stand-in for good.
PROBE = '''
import json, sys, types
frappe = types.ModuleType("frappe")
class ValidationError(Exception): pass
def throw(text, exc=ValidationError): raise exc(text)
frappe.ValidationError, frappe.throw, frappe._ = ValidationError, throw, lambda t: t
frappe.conf = {"cloud_chat_web_url": "https://chat.example.net"}
frappe.session = types.SimpleNamespace(user="a")
document = types.ModuleType("frappe.model.document")
class Document:
    def __init__(self, rows): self.commands = rows
document.Document = Document
sys.modules.update({"frappe": frappe, "frappe.model": types.ModuleType("frappe.model"), "frappe.model.document": document})
from erpnext_drive_integrations.portal import commands
from erpnext_drive_integrations.cloud_integrations.doctype.commands.commands import Commands
given = json.loads(sys.stdin.read())
row = lambda r: types.SimpleNamespace(command_name=r[0], page=r[1], role=r[2])
out = {"targets": [commands.target(p) for p in given.get("pages", [])], "saved": [], "desk": []}
for rows in given.get("saves", []):
    doc = Commands([row(r) for r in rows])
    try:
        doc.validate(); out["saved"].append([[r.command_name, r.page, r.role] for r in doc.commands])
    except ValidationError as e:
        out["saved"].append([type(e).__name__, str(e)])
for rows, roles, apps in given.get("desks", []):
    frappe.get_all = lambda *a, **k: [row(r) for r in rows]
    frappe.get_roles = lambda user=None: roles
    out["desk"].append(commands.for_desk(apps))
print(json.dumps(out))
'''


def probe(**given):
    done = subprocess.run([sys.executable, '-c', PROBE], input=json.dumps(given), capture_output=True, text=True, encoding='utf-8', cwd=ROOT)
    if done.returncode:
        raise AssertionError(done.stderr[-1500:])
    return json.loads(done.stdout)


class TheAddress(unittest.TestCase):
    def test_pages_of_our_own_applications(self):
        given = {
            '/desk/leave-application?status=Open': ['', '/desk/leave-application?status=Open'],
            ' https://erp.example.com/desk/task/T-1#x ': ['', '/desk/task/T-1#x'],
            'https://ERP.example.com:443/insights/dashboard/a': ['', '/insights/dashboard/a'],
            'https://drive.example.com/files/spaces/a%20b': ['drive', '/files/spaces/a%20b'],
            'https://mail.example.com/calendar': ['mail', '/calendar'],
            'https://dms.example.com/documents/5/details': ['dms', '/documents/5/details'],
            'https://chat.example.net/#/room/x': ['chat', '/#/room/x'],
            '/admin-alerts': ['admin', '/admin-alerts'], 'https://erp.example.com/cameras': ['cameras', '/cameras']}
        out = probe(pages=list(given))['targets']
        self.assertEqual([[t['site'], t['path']] if t else t for t in out], list(given.values()))

    def test_anything_else_is_refused(self):
        pages = ['https://evil.example/desk/task', 'https://erp.example.com.evil.example/desk/x', 'https://erp.example.com@evil.example/desk/x',
                 'https://user:x@erp.example.com/desk/x', 'https://erp.example.com:8443/desk/x', 'http://erp.example.com/desk/x',
                 'javascript:alert(1)', 'data:text/html,x', '//evil.example/desk/x', '/\\evil.example/desk/x', '/api/method/x',
                 '/desk/../api/method/x', '/desk/%2e%2e/api/method/x', '/desk/.%2E/api/x', '/desk', 'desk/task', '/desk/a b', '/desk/a\nb', '/login',
                 '/files/secret.pdf', '/admin-boardx', 'https://sso.example.com/if/admin/', 'https://office.example.com/', 'https://[bad/',
                 'https://erp.example.com:x/desk/a', '', '   ', None, 5, '/desk/' + 'a' * 2000]
        out = probe(pages=pages)['targets']
        self.assertEqual([p for p, t in zip(pages, out) if t], [])


class ThePage(unittest.TestCase):
    def test_saving(self):
        good = [' Leave  calendar ', ' /desk/leave ', 'All']
        out = probe(saves=[[good], [good, ['X', 'https://evil.example/', 'All']], [good, good],
                           [good, ['Leave calendar', '/desk/leave', 'HR User']], [['Leave', None, 'All']]])['saved']
        self.assertEqual(out[0], [['Leave calendar', '/desk/leave', 'All']])
        refused = ['NotOurPage', 'Only pages of our own apps can be opened. Nothing was saved.']
        self.assertEqual((out[1], out[4]), (refused, refused))
        self.assertEqual(out[2][1], 'Leave calendar is listed twice for All')
        self.assertEqual(len(out[3]), 2, 'one line per role')

    def test_only_a_system_manager_and_three_columns(self):
        page = json.loads((DOCTYPES / 'commands/commands.json').read_text(encoding='utf-8'))
        row = json.loads((DOCTYPES / 'desk_command/desk_command.json').read_text(encoding='utf-8'))
        self.assertEqual((page['name'], page['issingle'], page['track_changes']), ('Commands', 1, 1))
        self.assertEqual(page['permissions'], [{'role': 'System Manager', 'read': 1, 'write': 1, 'create': 1}])
        self.assertEqual([(f['label'], f['reqd']) for f in row['fields']], [('Name', 1), ('Page it opens', 1), ('Who sees it', 1)])
        self.assertEqual((row['istable'], row['permissions']), (1, []))


class ForTheDesk(unittest.TestCase):
    def test_by_role_and_application_and_checked_again(self):
        rows = [['Leave', '/desk/leave', 'All'], ['Payroll', '/desk/payroll', 'HR Manager'], ['Leave', '/desk/leave', 'HR User'],
                ['Bad', 'https://evil.example/', 'All'], ['Mail rules', 'https://mail.example.com/settings', 'All'],
                ['Files', 'https://drive.example.com/files', 'All'], ['Reports', '/insights', 'All'], ['Nobody', '/desk/x', None]]
        names = lambda found: [f['name'] for f in found]
        out = probe(desks=[[rows, ['All', 'HR User'], APPS], [rows, ['All', 'HR Manager'], APPS[:1]], [rows, [], APPS], [[], ['All'], APPS],
                           [[['M', 'https://mail.example.com/x', 'All']], ['All'], [{'id': 'mail', 'url': '/no_mailbox', 'no_mailbox': True}]]])['desk']
        self.assertEqual(out[0], [{'name': 'Leave', 'site': '', 'path': '/desk/leave'}, {'name': 'Files', 'site': 'drive', 'path': '/files'}])
        self.assertEqual(names(out[1]), ['Leave', 'Payroll'])
        self.assertEqual(out[2:], [[], [], []])

    def test_the_desk_gets_them_and_opens_without_them(self):
        page = (APP / 'www/place_holder.py').read_text(encoding='utf-8')
        self.assertIn('context.desk_commands = desk_commands.for_desk(context.portal_apps)\n    except Exception:', page)


if __name__ == '__main__':
    unittest.main()
