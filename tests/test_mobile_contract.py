"""The version handshake between the server and the mobile apps (P104; owner, 27 November 2026).

These checks fail when a function the mobile apps call, or a field of a record they read, changes without the
recorded fingerprint being renewed; when `bootstrap` stops telling the apps the version, the fingerprint and the
oldest accepted app version; or when a mistyped setting could turn every phone away. No live site.
"""
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
APP = ROOT / 'erpnext_drive_integrations'

from erpnext_drive_integrations.custom_hr import contract  # noqa: E402


class Fingerprint(unittest.TestCase):
    def test_the_recorded_fingerprint_is_the_one_the_code_gives(self):
        self.assertEqual(contract.FINGERPRINT, contract.compute(), (
            'A function the mobile apps call, or a field of a record they read, has changed. Decide whether older '
            'apps still work (if not, the release raises mobile_minimum_app_version), then set FINGERPRINT in '
            'custom_hr/contract.py to the value on the right.'))
        self.assertRegex(contract.FINGERPRINT, r'^[0-9a-f]{12}$')

    def test_it_covers_every_function_the_apps_call_and_the_records_they_read(self):
        names = [what for what, _ in contract.parts()]
        for expected in ('custom_hr/api.py:bootstrap', 'custom_hr/api.py:self_check_in', 'custom_hr/api.py:team',
                         'custom_hr/api.py:review_many', 'custom_hr/api.py:verify', 'custom_hr/api.py:entry_photo',
                         'custom_hr/api.py:face_enrol', 'custom_hr/api.py:face_queue_resolve',
                         'drive_store/api.py:upload_photo', 'drive_store/api.py:photos'):
            self.assertIn(expected, names)
        # P158: the app's other calls are in it too (team tasks, the Inbox, notifications, phone alerts).
        for module in ('team_tasks/api.py', 'team_tasks/inbox.py', 'notifications/api.py', 'mobile_push/api.py'):
            self.assertTrue(any(name.startswith(module + ':') for name in names), module)
        self.assertIn('mobile_push/api.py:register_device', names)
        self.assertEqual(names[-len(contract.RECORDS):], list(contract.RECORDS))
        self.assertEqual(len(names), len(set(names)))

    def test_a_changed_phone_alert_changes_it(self):
        # P158: what a phone alert carries is no call, but the app reads it: rules.message and rules.priority count.
        folder = self.copy()
        before = contract.compute(folder)
        self.change(folder, 'mobile_push/rules.py', "return 'NORMAL' if kind in QUIET_KINDS else 'HIGH'",
                    "return 'HIGH'")
        self.assertNotEqual(contract.compute(folder), before)
        self.assertIn('mobile_push/rules.py:message', [what for what, _ in contract.parts()])

    def copy(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        for path in contract.MODULES + contract.RECORDS + tuple(module for module, _ in contract.SHAPES):
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(APP / path, folder / path)
        return folder

    def change(self, folder, path, old, new):
        text = (folder / path).read_text(encoding='utf-8')
        self.assertIn(old, text)
        (folder / path).write_text(text.replace(old, new, 1), encoding='utf-8')

    def test_a_changed_function_or_field_changes_it_and_a_comment_does_not(self):
        folder = self.copy()
        before = contract.compute(folder)
        self.assertEqual(before, contract.compute(), 'the copy is the code')
        self.change(folder, 'custom_hr/api.py', 'def my_records():',
                    '# a comment for the next reader\n\ndef my_records():')
        self.assertEqual(contract.compute(folder), before, 'a comment or an empty line is not a change')
        self.change(folder, 'custom_hr/api.py', 'def my_records():',
                    'def my_records(limit=None):')
        argument = contract.compute(folder)
        self.assertNotEqual(argument, before, 'a new argument')
        self.change(folder, 'custom_hr/api.py', 'data_epoch=handshake.data_epoch()', 'data_epoch=0')
        answer = contract.compute(folder)
        self.assertNotEqual(answer, argument, 'a changed answer')
        self.change(folder, contract.RECORDS[0], '"fieldname": "revision"', '"fieldname": "revision_number"')
        self.assertNotEqual(contract.compute(folder), answer, 'a renamed field')

    def test_a_function_that_is_not_for_the_apps_is_not_part_of_it(self):
        folder = self.copy()
        before = contract.compute(folder)
        self.change(folder, 'custom_hr/api.py', 'def data(value):', 'def data(value, strict=False):')
        self.assertEqual(contract.compute(folder), before, 'only whitelisted functions count')


class Minimum(unittest.TestCase):
    def test_a_mistyped_setting_is_no_minimum(self):
        for value in (None, '', 'latest', '1.2', '1.2.3.4', 'v1.2.3', '1.2.x', ' ', 12, '99999.1.1'):
            self.assertEqual(contract.minimum(value), '0.0.0', repr(value))
        self.assertEqual(contract.minimum(' 1.4.0 '), '1.4.0')


class Bootstrap(unittest.TestCase):
    SOURCE = (APP / 'custom_hr/api.py').read_text(encoding='utf-8')

    def test_bootstrap_tells_the_version_the_contract_and_the_minimum(self):
        body = self.SOURCE.split('def bootstrap():')[1].split('\n@frappe.whitelist')[0]
        self.assertIn('version=handshake.release()', body)
        self.assertIn('**handshake.clock()', body)
        self.assertIn('data_epoch=handshake.data_epoch()', body)
        self.assertIn('contract=contract.FINGERPRINT', body)
        self.assertIn("minimum_app_version=contract.minimum(frappe.conf.get('mobile_minimum_app_version'))", body)
        # P298: the phone offers drawing a zone on the map only when this is there.
        self.assertIn('drawn_zones=site_zones.drawn_capability()', body)

    def test_the_handshake_is_documented_for_the_apps(self):
        readme = (APP / 'custom_hr/README.md').read_text(encoding='utf-8')
        for word in ('`contract`', '`minimum_app_version`', '`mobile_minimum_app_version`'):
            self.assertIn(word, readme)


class App(unittest.TestCase):
    """P390: the app holds lists of the contracts it knows (`*CONTRACTS` in core): one of all, and one per feature with
    the servers that have its calls. A contract in the first list only switches those features off without a word."""

    def lists(self):
        found, elsewhere = {}, []
        for path in sorted((ROOT / 'mobile-native').glob('*/src/main/**/*.kt')):
            code = re.sub(r'/\*.*?\*/|//[^\n]*', '', path.read_text(encoding='utf-8'), flags=re.S)
            sets = re.compile(r'\bval (\w*CONTRACTS) = setOf\((.*?)\)', re.S)
            found.update({f'{path.stem}.{name}': set(re.findall(r'"([0-9a-f]{12})"', values)) for name, values in sets.findall(code)})
            elsewhere += [f'{path.name}: {value}' for value in re.findall(r'"[0-9a-f]{12}"', sets.sub('', code))]
        return found, elsewhere

    def test_the_app_knows_this_servers_contract_in_every_list(self):
        found, elsewhere = self.lists()
        self.assertGreater(len(found), 10, 'the lists were read')
        self.assertEqual([name for name, values in found.items() if contract.FINGERPRINT not in values], [], (
            'Add the renewed fingerprint to these lists of the app, or leave a list out here with the reason its calls are gone.'))
        self.assertEqual({name: sorted(values - found['SignIn.KNOWN_CONTRACTS']) for name, values in found.items()
                          if values - found['SignIn.KNOWN_CONTRACTS']}, {}, 'a feature names a contract the app does not know')
        self.assertEqual(elsewhere, [], 'a contract is named only in these lists')


if __name__ == '__main__':
    unittest.main()
