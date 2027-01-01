"""P36: the repository is a set of self-contained, reusable modules.

modules.json assigns every tracked file to exactly one module (repository-level
files and docs/ excepted). Each module has a README with the sections needed
to reuse it on its own, its own tests, declared dependencies and the upstream
projects it adapts, with their licenses (owner principles 2, 4 and 6).
"""
import ast
import json
from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((ROOT / 'modules.json').read_text())
SECTIONS = ['## Purpose', '## Contents', '## Requirements', '## Reuse', '## Configuration', '## Tests', '## Licenses']


def pattern(glob):
    out = ''
    i = 0
    while i < len(glob):
        if glob.startswith('**', i):
            out += '.*'
            i += 2
        elif glob[i] == '*':
            out += '[^/]*'
            i += 1
        else:
            out += re.escape(glob[i])
            i += 1
    return re.compile(out + r'\Z')


def matches(path, globs):
    return any(pattern(g).match(path) for g in globs)


def tracked_files():
    try:
        out = subprocess.run(['git', 'ls-files'], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        files = [line for line in out.splitlines() if (ROOT / line).is_file()]  # not one deleted and not staged yet
        if files:
            return files
    except (OSError, subprocess.CalledProcessError):
        pass
    skip = {'.git', '__pycache__', 'node_modules'}
    return [p.relative_to(ROOT).as_posix() for p in ROOT.rglob('*')
            if p.is_file() and not skip & set(p.relative_to(ROOT).parts)]


def owners(path):
    return [m['id'] for m in MANIFEST['modules']
            if matches(path, m['paths']) and not matches(path, m.get('exclude', []))]


APP = 'erpnext_drive_integrations'
PAGE = ['What it does for a person', 'Entry files', 'Server functions', 'Records', 'Kept on the phone', 'Roles',
        'Rules that must not be broken', 'What breaks if you change it']
SHELL = 'the shell puts the modules together: it names their hooks and start functions'
DECIDED = 'values the owner decided for the sites are set once, on the settings pages of these modules'
THIN_PAGE = 'the page Thin clients is a tab of Admin and shows sections with the access rules of each'
DESK_PAGE = 'the Desk page asks each application whether this person sees its entry'
ALERT = "a problem is told to the admins in their alert inbox"
FILL = "after an update the shell asks each module's own settings reader what applies now, and writes it into the empty boxes"
# P390: the borders between modules that are crossed without a declared dependency: (from, to): (why, the files, relative
# to the app's folder). Not a pattern to follow: a new file here needs a reason, and an entry that is no longer true fails.
CROSSED = {
    ('admin-alerts', 'custom-hr'): ("after how long a numbered problem is told again is a phone app setting", 'admin_alerts/problems.py'),
    ('support-help', 'admin-alerts'): (ALERT, 'support_help/api.py'),
    ('team-tasks', 'admin-record'): ("an administrator who tries to let somebody into an area is a line in the record of administrators", 'team_tasks/areas.py'),
    ('team-tasks', 'chat-rooms'): ("the groups that only the HR Head opens are rooms of the chat, and its rooms follow at once when somebody is let in", 'team_tasks/areas.py'),
    ('team-tasks', 'portal-sso'): ("who was let into an area stands sealed in the sign-in registry, out of the database's reach", 'team_tasks/areas.py'),
    ('chat-rooms', 'portal-sso'): ("whose rooms still have to follow stands in the sign-in registry until it is done", 'chat_rooms/sync.py'),
    ('team-tasks', 'admin-alerts'): ("the Inbox says who has a numbered problem in the words of the alert inbox", 'team_tasks/inbox.py'),
    ('chat-rooms', 'team-tasks'): ("the levels and projects that decide who is in which room are the team tasks' records", 'chat_rooms/sync.py'),
    ('custom-hr', 'admin-board'): (
        "the computer's list of settings shows the accounts in a security setting by name, never by address, with the admin "
        "console's own reader; the console builds on custom-hr, so declaring it here would make a circle",
        'custom_hr/computer_changes.py'),
    ('custom-hr', 'admin-alerts'): (ALERT, 'custom_hr/app_passwords.py custom_hr/app_settings.py custom_hr/attendance_exception.py custom_hr/face_phone.py custom_hr/teams.py'),
    ('custom-hr', 'admin-record'): (
         "a read of one approved personal record, a try with the built-in account, a question for full rights, a new API key and a refused try are lines in the record of administrators; "
         "the record builds on custom-hr, so declaring it here would make a circle",
         'custom_hr/administrators.py custom_hr/api_keys.py custom_hr/full_rights.py custom_hr/mailbox_access.py custom_hr/personal_told.py custom_hr/personal_window.py'),
    ('custom-hr', 'file-links'): (
        "the phone app hears the limits of files in a mail with its start answer; the guard of the logs asks file-links what may not stand in them, before a request about "
        "files begins and when one fails; file-links builds on custom-hr, so declaring it here would make a circle", 'custom_hr/app_start.py custom_hr/ownership.py'),
    ('custom-hr', 'desktop-updates'): (
        "an update is approved like a setting changed on a computer, and its signature may carry the mark of the phone's key; the updates build on custom-hr, so declaring it here would make a circle",
        'custom_hr/computer_changes.py custom_hr/presence.py'),
    ('custom-hr', 'thinclient-sessions'): ("the company's days off are read where the free time of the personal profile reads them, so the noon after a day off is the same in both",
                                           'custom_hr/attendance_closing.py'),
    ('custom-hr', 'team-tasks'): ("who heads a department before the owner installs the heads is read once with the levels of the team tasks, which build on custom-hr; the owner's setting switches the rule of areas.py", 'custom_hr/doctype/phone_app_settings/phone_app_settings.py custom_hr/installed.py'),
    ('custom-hr', 'mobile-push'): ("a blocked person's phones get no more alerts; the wake message of the send-only token is a phone alert; a head who was chosen or taken off hears of it through the "
                                    "alert that their access changed", 'custom_hr/admin_tools.py custom_hr/installed.py custom_hr/send_token.py'),
    ('custom-hr', 'notifications'): (
        "a decision about attendance, a site, a phone or one personal record is told to the people it concerns; the word the phone app knows the "
        "notice of a cancelled day by stands with the notices' rules",
        'custom_hr/admin_phone.py custom_hr/admin_tools.py custom_hr/approval_routes.py custom_hr/attendance_closing.py custom_hr/attendance_exception.py '
        'custom_hr/exception_rules.py '
        'custom_hr/face_service.py custom_hr/hr_writes.py custom_hr/mail_reach.py custom_hr/patches/hr_confirm_waiting.py custom_hr/personal_window.py custom_hr/phone_requests.py '
        'custom_hr/presence.py custom_hr/real_database_integration_tests.py custom_hr/send_token.py custom_hr/site_boundary_service.py '
        'custom_hr/site_zones.py custom_hr/teams.py'),
    ('custom-hr', 'outside-access'): (
        "the last check of who is calling starts with the door for people from outside; their team is confirmed with the code on the computer; outside-access "
        "builds on custom-hr, so declaring it here would make a circle", 'custom_hr/administrators.py custom_hr/computer_changes.py'),
    ('custom-hr', 'phone-app-server'): (
        "the client of the sign-in service is kept there; the admin's settings pages take their limits from its rules",
        'custom_hr/admin_phone.py custom_hr/app_passwords.py custom_hr/content_guard.py custom_hr/full_rights.py custom_hr/owner_recovery.py custom_hr/signin_service.py'),
    ('custom-hr', 'portal-sso'): (
        "who is signed in, on which device and by which session is the portal's knowledge",
        'custom_hr/access.py custom_hr/admin_tools.py custom_hr/api.py custom_hr/api_keys.py custom_hr/computer_changes.py custom_hr/content_guard.py custom_hr/full_rights.py '
        'custom_hr/installed.py custom_hr/kill_switch.py custom_hr/mail_reach.py custom_hr/mailbox_access.py custom_hr/own_face.py custom_hr/ownership.py custom_hr/presence.py custom_hr/real_database_integration_tests.py '
        'custom_hr/send_token.py custom_hr/doctype/phone_app_settings/phone_app_settings.py'),
    ('custom-hr', 'private-network-devices'): (
        "the phone's call to join is offered here; a phone that is signed out leaves the private network too",
        'custom_hr/api.py custom_hr/app_settings.py custom_hr/send_token.py custom_hr/doctype/phone_app_settings/phone_app_settings.py'),
    ('test-refresh', 'file-links'): ("the endings refused in chat are carried once into the table of files nobody can send, whose page and limits are file-links' own", 'operations/patches/file_rule.py'),
    ('erp-addon-shell', 'custom-hr'): (f'{SHELL}; {FILL}', 'bootstrap.py hooks.py settings_fill.py'),
    ('erp-addon-shell', 'admin-record'): (SHELL, 'hooks.py'),
    ('erp-addon-shell', 'desktop-updates'): (SHELL, 'hooks.py'),
    ('erp-addon-shell', 'error-reports'): (SHELL, 'hooks.py'),
    ('erp-addon-shell', 'fault-logs'): (SHELL, 'hooks.py'),
    ('erp-addon-shell', 'form-copy'): (SHELL, 'hooks.py'),
    ('erp-addon-shell', 'file-archive'): (FILL, 'settings_fill.py'),
    ('erp-addon-shell', 'file-links'): (FILL, 'settings_fill.py'),
    ('erp-addon-shell', 'notifications'): (FILL, 'settings_fill.py'),
    ('erp-addon-shell', 'onboarding'): (f'{SHELL}; {FILL}', 'bootstrap.py settings_fill.py'),
    ('erp-addon-shell', 'outside-chat'): (FILL, 'settings_fill.py'),
    ('erp-addon-shell', 'phone-app-server'): (f'{SHELL}; {FILL}', 'hooks.py settings_fill.py'),
    ('erp-addon-shell', 'portal-sso'): (f'{SHELL}; {FILL}', 'hooks.py settings_fill.py'),
    ('erp-addon-shell', 'purchase-dates'): (FILL, 'settings_fill.py'),
    ('erp-addon-shell', 'thinclient-sessions'): (FILL, 'settings_fill.py'),
    ('file-links', 'onboarding'): ("a test copy mails a code with the sender of the onboarding forms",
                                   'file_links/service.py file_links/request_mail.py'),
    ('file-links', 'file-archive'): (
        "a file that is deleted by its own rule is forgotten by the archive too, and the archive's word for a changed file is used; "
        "the archive builds on file-links, so declaring it here would make a circle",
        'file_links/kept_files.py file_links/old_files.py'),
    ('mail', 'custom-hr'): (
        "only the owner changes how the name stands on the screen; who the owner is, is the phone app settings' knowledge",
        'cloud_integrations/doctype/desk_web_settings/desk_web_settings.py'),
    ('mail', 'portal-sso'): (
        "the settings records of the Desk stand in the folder of the mail settings, their rules in the portal",
        'cloud_integrations/doctype/pc_browser_block/pc_browser_block.py '
        'cloud_integrations/doctype/desk_file_tab_settings/desk_file_tab_settings.py '
        'cloud_integrations/doctype/desk_web_settings/desk_web_settings.py'),
    ('mail', 'thinclient-sessions'): (
        "the records of the thin clients (settings, websites, requests, log) stand in the folder of the mail settings",
        'cloud_integrations/doctype/thin_client_profile_settings/thin_client_profile_settings.py '
        'cloud_integrations/doctype/thin_client_web_log/thin_client_web_log.py '
        'cloud_integrations/doctype/thin_client_web_request/thin_client_web_request.py '
        'cloud_integrations/doctype/thin_client_web_sites/thin_client_web_sites.py'),
    ('mobile-push', 'admin-alerts'): (ALERT, 'mobile_push/alert_watch.py mobile_push/sender.py'),
    ('mobile-push', 'custom-hr'): ("the request log answers a repeated save once; no alert of a changed role while the site is being set up",
                                    'mobile_push/api.py mobile_push/events.py'),
    ('mobile-push', 'notifications'): ("the sender tells the notice it belongs to that no phone was reached", 'mobile_push/sender.py'),
    ('notifications', 'admin-alerts'): (ALERT, 'notifications/mail.py'),
    ('notifications', 'phone-app-server'): ("the app's home counts what waits, so its kept answer is dropped", 'notifications/service.py'),
    ('onboarding', 'admin-alerts'): (ALERT, 'onboarding/monitor.py'),
    ('onboarding', 'custom-hr'): ("an approval needs the key phone and the day's check-in", 'onboarding/amendment.py onboarding/vendor.py'),
    ('onboarding', 'phone-app-server'): ("a vendor's number is checked there", 'onboarding/mobile_check.py'),
    ('onboarding', 'portal-sso'): ("dates in the form the site's locale says", 'onboarding/respond.py'),
    ('portal-sso', 'support-help'): (
        'P347: a Windows client that proved itself at the sign-in is remembered for a request for help; a failure stops nothing.',
        'portal/browser_block.py'),
    ('portal-sso', 'admin-record'): (
        "Monday's message in the Desk has the report's own words; the report builds on portal-sso, so declaring it here would make a circle",
        'portal/report_notice.py'),
    ('portal-sso', 'admin-board'): (DESK_PAGE, 'www/place_holder.py'),
    ('portal-sso', 'cameras'): (DESK_PAGE, 'www/place_holder.py'),
    ('portal-sso', 'custom-hr'): (
        "the trace of a request names its ID, device and role; the Desk page asks whether the person has a mailbox; a phone's "
        "sign-out ends the person's computer sessions; the browser block, the phone's own key and the second person check are phone app settings, and the owner is told of a refused sign-in",
        'portal/browser_block.py portal/outside_signin.py portal/phone_signout.py portal/report_notice.py portal/same_person.py portal/sso.py portal/trace.py www/place_holder.py'),
    ('portal-sso', 'outside-access'): (
        "who is an outside reader, until when and with which browser is that module's record; it builds on portal-sso, so declaring it here would make a circle",
        'portal/outside_signin.py portal/sso.py'),
    ('portal-sso', 'phone-app-server'): ("the calls about outside readers go to the sign-in service through the sign-up's client", 'portal/outside_signin.py'),
    ('portal-sso', 'private-network-devices'): (
        "the browser block lets in a computer that is approved for the private network; a sign-in with the phone's code that the person ended on the phone is refused",
        'portal/browser_block.py portal/sso.py'),
    ('portal-sso', 'team-tasks'): ("the numbers on the Desk's top bar are the Inbox's and the tasks'", 'portal/desk.py'),
    ('portal-sso', 'test-refresh'): ("the Desk page shows the refresh button of the test site", 'www/place_holder.py'),
    ('portal-sso', 'thinclient-sessions'): (DESK_PAGE, 'www/place_holder.py'),
    ('private-network-devices', 'admin-alerts'): (ALERT, 'private_network/api.py private_network/tpm.py private_network/waiting.py'),
    ('private-network-devices', 'custom-hr'): (
        "a change needs the key phone and the day's check-in; its limits are phone app settings",
        'private_network/api.py private_network/phone.py private_network/phone_signin.py '
        'private_network/thinclient_keys.py private_network/tpm.py private_network/waiting.py www/thinclient_approvals.py'),
    ('private-network-devices', 'outside-access'): (
        "a person from outside does not sign in with the phone's code", 'private_network/phone_signin.py'),
    ('private-network-devices', 'support-help'): ("the signature of an approved computer is checked with the key that module reads", 'private_network/phone_signin.py'),
    ('team-tasks', 'notifications'): (
        "the notice of a cancelled day is known by its word and its record in the notices' rules: the worker may not open "
        "that record, so this one notice is kept for them",
        'team_tasks/inbox.py team_tasks/offline_copy.py'),
    ('team-tasks', 'phone-app-server'): ("the app's home counts the unread notices, so its kept answer is dropped", 'team_tasks/inbox.py'),
    ('test-refresh', 'notifications'): (DECIDED, 'operations/patches/decided_settings_values.py'),
    ('test-refresh', 'outside-chat'): (DECIDED, 'operations/patches/decided_settings_values.py'),
    ('test-refresh', 'phone-app-server'): (DECIDED, 'operations/patches/decided_settings_values.py'),
    ('test-refresh', 'onboarding'): (
        "the check after a release asks the outgoing mail server through the onboarding monitor",
        'operations/release_checks.py'),
    ('test-refresh', 'custom-hr'): ("a refreshed test site does not keep production's owner, pauses and master password", 'operations/quarantine.py'),
    ('test-refresh', 'portal-sso'): ("a refreshed test site gets the portal's sign-in and first page again", 'operations/bootstrap.py'),
    ('thinclient-sessions', 'admin-alerts'): (ALERT, 'thinclient_sessions/web_sites_api.py'),
    ('thinclient-sessions', 'admin-board'): (THIN_PAGE, 'www/thin_clients.py'),
    ('thinclient-sessions', 'custom-hr'): (f'{THIN_PAGE}; the proof of a session and the copies of the screen are phone app settings; '
                                           'who has left, and the key that locks what Guest keeps',
                                           'thinclient_sessions/desktop_client_api.py thinclient_sessions/guest_box.py thinclient_sessions/ticket_proof.py www/thin_clients.py'),
    ('thinclient-sessions', 'private-network-devices'): (
        "a thin client is a device of the private network: its page and its rows show what that module knows of it",
        'thinclient_sessions/guest_box.py thinclient_sessions/hooks.py thinclient_sessions/ticket_proof.py www/thin_clients.py'),
}


def named_modules(source, path):
    """The dotted names of our own app one Python file imports, or names in a string of its own (a hook, a job, get_attr).

    ponytail: a name put together at run time is seen only by its start (`'<app>.team_tasks.' + name`, also as an f-string);
    not seen are a module put in at run time and a table of names without the app's name (hooks.py, custom_hr/send_token.py).
    """
    package = path.split('/')[:-1]
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = package[:len(package) - node.level + 1] if node.level else []
            base += [node.module] if node.module else []
            names = ['.'.join(base + [alias.name]) for alias in node.names]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            names = [node.value.rstrip('.')] if re.fullmatch(APP + r'(\.\w+)+\.?', node.value) else []
        else:
            continue
        yield from (name for name in names if name.split('.')[0] == APP)


def file_of(name, files):
    """The file a dotted name lives in: the longest part of it that is a file or a package."""
    parts = name.split('.')
    while parts:
        for path in ('/'.join(parts) + '.py', '/'.join(parts) + '/__init__.py'):
            if path in files:
                return path
        parts.pop()
    return None


def reach(module, depends):
    """What a module may use: what it declares, and what those declare in turn. Whoever takes a module over takes all of
    these with it, so they are always there."""
    found, todo = set(), list(depends[module])
    while todo:
        module = todo.pop()
        if module not in found:
            found.add(module)
            todo += depends[module]
    return found


def crossings(sources):
    """{(from, to): files} for every use of another module that no declared dependency covers; sources: {path: text}."""
    owner = {path: owners(path)[0] for path in sources}
    depends = {m['id']: m['depends_on'] for m in MANIFEST['modules']}
    allowed = {module: reach(module, depends) | {module} for module in set(owner.values())}
    found = {}
    for path, source in sources.items():
        for name in named_modules(source, path):
            other = owner.get(file_of(name, sources))
            if other and other not in allowed[owner[path]]:
                found.setdefault((owner[path], other), set()).add(path.removeprefix(APP + '/'))
    return found


class ModuleManifestTests(unittest.TestCase):
    def test_every_file_belongs_to_exactly_one_module(self):
        unowned, shared = [], []
        for path in tracked_files():
            if matches(path, MANIFEST['repository_files']):
                continue
            found = owners(path)
            if not found:
                unowned.append(path)
            elif len(found) > 1:
                shared.append((path, found))
        self.assertEqual(unowned, [], 'files without a module')
        self.assertEqual(shared, [], 'files owned by more than one module')

    def test_module_readmes_have_reuse_sections(self):
        for module in MANIFEST['modules']:
            readme = ROOT / module['readme']
            self.assertTrue(readme.is_file(), module['readme'])
            text = readme.read_text()
            for section in SECTIONS:
                self.assertIn(section, text, f"{module['readme']} lacks {section}")
            self.assertIn('AI', text, f"{module['readme']} lacks the AI-assistance note")

    def test_tests_dependencies_and_upstream_are_declared(self):
        ids = [m['id'] for m in MANIFEST['modules']]
        self.assertEqual(len(ids), len(set(ids)))
        for module in MANIFEST['modules']:
            self.assertTrue(module['tests'], module['id'])
            for test in module['tests']:
                self.assertTrue((ROOT / test).is_file(), test)
            for dep in module['depends_on']:
                self.assertIn(dep, ids, f"{module['id']} depends on unknown {dep}")
            for upstream in module['upstream']:
                self.assertTrue(upstream.get('name') and upstream.get('license') and upstream.get('url'), upstream)

    def test_dependencies_have_no_cycles(self):
        graph = {m['id']: m['depends_on'] for m in MANIFEST['modules']}
        state = {}

        def visit(node, trail):
            if state.get(node) == 'done':
                return
            self.assertNotEqual(state.get(node), 'active', 'cycle: ' + ' -> '.join(trail + [node]))
            state[node] = 'active'
            for dep in graph[node]:
                visit(dep, trail + [node])
            state[node] = 'done'

        for node in graph:
            visit(node, [])

    def test_a_module_uses_only_the_modules_it_declares(self):
        found = crossings({path: (ROOT / path).read_text(encoding='utf-8') for path in tracked_files()
                           if path.startswith(APP + '/') and path.endswith('.py')})
        known = {pair: set(files.split()) for pair, (_, files) in CROSSED.items()}
        new = [f'{path} ({pair[0]}) uses {pair[1]}' for pair in found for path in sorted(found[pair] - known.get(pair, set()))]
        gone = [f'{path}: {pair[0]} -> {pair[1]}' for pair in known for path in sorted(known[pair] - found.get(pair, set()))]
        self.assertEqual(new, [], 'uses a module that depends_on in modules.json does not name (nor what it names)')
        self.assertEqual(gone, [], 'no longer crosses this border: remove it from CROSSED')

    def test_the_border_check_sees_every_way_to_name_a_module(self):
        cameras, rules, desk = f'{APP}/cameras/api.py', f'{APP}/team_tasks/rules.py', f'{APP}/portal/desk.py'
        for line in ('from erpnext_drive_integrations.team_tasks import rules', 'from erpnext_drive_integrations.team_tasks.rules import ROLES',
                     'import erpnext_drive_integrations.team_tasks.rules', 'from ..team_tasks import rules', 'from ..team_tasks.rules import ROLES',
                     'def later():\n    from erpnext_drive_integrations.team_tasks import rules',
                     'JOB = "erpnext_drive_integrations.team_tasks.rules.sweep"', 'JOB = "erpnext_drive_integrations.team_tasks.rules."'):
            self.assertEqual(crossings({cameras: line, rules: ''}), {('cameras', 'team-tasks'): {'cameras/api.py'}}, line)
        self.assertEqual(crossings({cameras: 'from erpnext_drive_integrations.portal import desk', desk: ''}), {}, 'a declared one')

    def test_the_architecture_pages_name_only_what_is_there(self):
        """docs/architecture (P390): links, files, functions and records on the pages exist; the module pages have the same headings."""
        files = tracked_files()
        records = {json.loads((ROOT / f).read_text(encoding='utf-8')).get('name') for f in files
                   if re.fullmatch(rf'{APP}/\w+/doctype/(\w+)/\1\.json', f)}
        index = (ROOT / 'docs/architecture/INDEX.md').read_text(encoding='utf-8')
        wrong = [f"INDEX.md: no line for {m['id']}" for m in MANIFEST['modules'] if f"`{m['id']}`" not in index]
        for page in sorted((ROOT / 'docs/architecture').rglob('*.md')):
            text = page.read_text(encoding='utf-8')
            wrong += [f'{page.name}: link {link}' for link in re.findall(r'\]\(([^)#]+)', text) if not (page.parent / link).exists()]
            for name in re.findall(r'`([^`\n]+)`', text):
                if re.fullmatch(r'[\w./-]+\.(py|kt|kts|json|yaml|md|html|js|txt)', name) and not any(f'/{f}'.endswith(f'/{name}') for f in files):
                    wrong.append(f'{page.name}: file {name}')
                call = re.fullmatch(r'(\w+)\.(\w+)\.(\w+)', name)
                if call:
                    source = ROOT / APP / call[1] / f'{call[2]}.py'
                    if not source.is_file() or not re.search(rf'^def {call[3]}\(', source.read_text(encoding='utf-8'), re.M):
                        wrong.append(f'{page.name}: function {name}')
            if page.stem.isupper():
                continue
            parts = re.split(r'^## (.+)$', text, flags=re.M)
            if [h for h in parts[1::2] if h != 'Tests'] != PAGE:
                wrong.append(f'{page.name}: headings {parts[1::2]}')
            kept = dict(zip(parts[1::2], parts[2::2])).get('Records', '')
            wrong += [f'{page.name}: record {name}' for name in re.findall(r'`([^`]+)`', kept) if name not in records]
        self.assertEqual(wrong, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
