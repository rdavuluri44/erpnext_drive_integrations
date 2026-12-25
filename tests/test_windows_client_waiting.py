"""P198: an administrator approves and sees Windows clients in the ERP, in the thin clients' own list.

The real `private_network` modules on the fakes of `test_thinclient_approval` and `test_private_network`; the approval
service's own half is `test_desktopclient_approval`. These checks fail if a Windows client could be approved as a thin
client or the other way round, if its row lacked its kind, if the PC's name were more than a hint, or if a thin client's
row changed. Written with AI assistance.
"""
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from tests import test_private_network as devices
from tests import test_thinclient_approval as thin

rules = thin.rules
ROOT = Path(__file__).resolve().parents[1]
NAME = 'wc-0a1b2c3d'
CONFIG = {'url': 'http://100.64.0.5:8087', 'token': thin.SECRET}


class Rules(unittest.TestCase):
    def test_its_message(self):
        got = rules.announced(thin.CODE, thin.MKEY, NAME, None, 'FRONT\u202e-DESK\n ')
        self.assertEqual((got['name'], got['device']), (NAME, 'FRONT-DESK'))
        self.assertNotIn('device', rules.announced(thin.CODE, thin.MKEY, NAME))
        self.assertNotIn('device', rules.announced(thin.CODE, thin.MKEY, 'tc-a1b2c3', None, 'x'), 'a Windows client\'s only')
        for name, tpm, device in (('wc-0a1b2c3', None, None), ('wc-0A1B2C3D', None, None), (NAME + '-weak', None, None),
                                  (NAME, 'ABCDEF', None), (NAME, None, 'x' * 65), (NAME, None, 7)):
            with self.assertRaises(rules.RuleError):
                rules.announced(thin.CODE, thin.MKEY, name, tpm, device)

    def test_the_same_name_and_tag_as_the_approval_service(self):
        service = thin.svc.desktopclient_approval
        self.assertEqual((rules.DESKTOP_NAME.pattern, rules.DESKTOP_TAG, rules.DESKTOP_WORD),
                         (service.NAME.pattern, service.TAG, service.WHAT))
        self.assertIn(service.REFUSAL, rules.SERVICE_REFUSALS)
        self.assertIsNone(rules.NAME.fullmatch(NAME), 'never a thin client\'s name')

    def test_the_kind_of_an_approved_one_is_its_tag_on_the_control_server(self):
        rows = rules.thin_client_rows([], [
            {'name': 'tc-b2', 'tags': ['tag:desktopclient'], 'online': True},   # whatever it is called
            {'name': NAME, 'tags': ['tag:thinclient'], 'online': True}, {'name': 'x', 'tags': ['tag:phone']}])
        self.assertEqual([(r['name'], r.get('kind')) for r in rows], [('tc-b2', 'Windows client'), (NAME, None)])

    def test_each_kind_goes_to_its_own_path(self):
        for name, path in ((NAME, '/approve-desktopclient'), ('tc-a1b2c3', '/approve')):
            asked = []

            def opener(request, timeout=None):
                asked.append((request.full_url, json.loads(request.data)))
                return io.BytesIO(b'{"ok": true, "node_id": "23", "until": "2027-01-12"}')
            rules.Service(CONFIG, opener).approve(thin.entry(name=name))
            self.assertEqual(asked, [(CONFIG['url'] + path, {'code': thin.CODE, 'machine_key': thin.MKEY, 'name': name})])

    def test_a_thin_client_brings_an_ed25519_key_only(self):
        chip = 'p256:04' + 'ab' * 64
        self.assertEqual(rules.announced(thin.CODE, thin.MKEY, NAME, renew_key=chip)['renew_key'], chip)
        for name in ('thinclient-a1b2c3', 'thinclient-a1b2c3-d2'):
            self.assertEqual(rules.announced(thin.CODE, thin.MKEY, name, renew_key='ab' * 32)['renew_key'], 'ab' * 32)
            with self.assertRaises(rules.RuleError):
                rules.announced(thin.CODE, thin.MKEY, name, renew_key=chip)

    def test_its_key_goes_to_the_service_and_only_its_kind_to_the_page(self):
        service = thin.svc.desktopclient_approval
        self.assertEqual(rules.RENEW_KEY.pattern, service.RENEW_KEY.pattern)
        self.assertIn('key_changed', rules.SERVICE_REFUSALS)
        for key, kind in (('ab' * 32, 'Key in Windows'), ('p256:04' + 'cd' * 64, 'Key in the security chip'), (None, '')):
            asked, entry = [], dict(thin.entry(name=NAME), renew_key=key)
            self.assertEqual(rules.announced(thin.CODE, thin.MKEY, NAME, renew_key=key).get('renew_key'), key)

            def opener(request, timeout=None):
                asked.append(json.loads(request.data).get('renew_key'))
                return io.BytesIO(b'{"ok": true, "node_id": "23", "until": "2027-01-12"}')
            rules.Service(CONFIG, opener).approve(entry)
            self.assertEqual(asked, [key])
            shown = rules.row(entry, entry['first_seen'], 10)
            self.assertEqual(shown['key'], kind)
            self.assertNotIn(key or thin.MKEY, json.dumps(shown))
        rows = rules.thin_client_rows([], [{'id': i, 'name': i, 'tags': ['tag:desktopclient']} for i in ('31', '32')], {'31': 'k'})
        self.assertEqual([r['key'] for r in rows], ['k', ''])

    def test_the_services_refusal_is_named(self):
        def opener(request, timeout=None):
            raise urllib.error.HTTPError(request.full_url, 409, 'x', {}, io.BytesIO(b'{"code": "not_a_desktop_client"}'))
        with self.assertRaises(rules.RuleError) as refused:
            rules.Service(CONFIG, opener).approve(thin.entry(name=NAME))
        self.assertEqual(refused.exception.code, 'not_a_desktop_client')

    def test_the_words(self):
        self.assertEqual(rules.worded('This thin client is no longer waiting.', NAME), 'This Windows client is no longer waiting.')
        self.assertEqual(rules.worded('This thin client.', 'tc-a1b2c3'), 'This thin client.')
        for text in rules.SERVICE_REFUSALS.values():
            self.assertNotRegex(rules.worded(text, NAME), 'typed-code|[Tt]hin client')


class ErpCalls(unittest.TestCase):
    load, listed = thin.ErpCalls.load, thin.ErpCalls.listed

    def announce(self, module, name=NAME, device='FRONT-DESK', **more):
        self.frappe.session.user = 'Guest'
        try:
            return module.announce(thin.CODE, thin.MKEY, name, device=device, **more)
        finally:
            self.frappe.session.user = 'admin@example.com'

    def test_listed_with_its_kind_and_the_pcs_name(self):
        module = self.load()
        self.assertEqual(self.announce(module), {'ok': True})
        row = self.listed(module)[0]
        self.assertEqual((row['name'], row['kind'], row['device']), (NAME, 'Windows client', 'FRONT-DESK'))
        self.assertNotIn(thin.MKEY, json.dumps(row))
        self.assertEqual(module.waiting_count(), 1)
        module = self.load()
        self.announce(module, name='tc-a1b2c3')
        self.assertEqual(set(self.listed(module)[0]), {'id', 'name', 'code', 'asked', 'address', 'minutes_left'})

    def test_the_same_limit_for_both_kinds(self):
        module = self.load()
        for n in range(rules.MAX_WAITING):
            self.announce(module, name='wc-%08x' % n)
        with self.assertRaises(thin.Refused):
            self.announce(module, name='wc-ffffffff')
        self.assertEqual(self.frappe.local.response.get('code'), 'too_many_waiting')

    def test_approved_and_logged(self):
        module = self.load()
        self.announce(module)
        found = self.listed(module)[0]
        self.service_answer = {'node_id': '31', 'name': NAME, 'until': '2027-01-12'}
        self.refused_as(module, found, 'xxxxxx', 'code_mismatch')
        self.assertTrue(module.approve(found['id'], thin.CODE[-6:])['ok'])
        self.assertEqual(self.guard_calls, ['approve', 'approve'])
        row = self.frappe.logs[-1]
        self.assertEqual(row['subject'], f'Windows client approval: approved: {NAME}')
        self.assertEqual(json.loads(row['content'])['device'], 'FRONT-DESK')
        self.assertEqual(self.listed(module), [])

    def test_the_lock_covers_the_whole_approval(self):
        module = self.load()
        db, steps = self.frappe.db, []
        sql, commit = db.sql, db.commit
        db.sql = lambda query, values=None: (steps.append(query.split('(')[0].split()[-1]), sql(query, values))[1]
        db.commit = lambda: (steps.append('commit'), commit())[1]
        from erpnext_drive_integrations.private_network import client_renewal
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(client_renewal, 'remember', lambda *_: steps.append('kept')).start()
        self.service_answer = {'node_id': '31', 'name': NAME, 'until': '2027-01-12'}
        self.announce(module)
        found = self.listed(module)[0]
        steps.clear()
        module.approve(found['id'], thin.CODE[-6:])
        self.assertEqual(steps[:5], ['GET_LOCK', 'commit', 'kept', 'commit', 'RELEASE_LOCK'])

    def test_its_signing_key_is_kept_with_the_approval_only(self):
        from erpnext_drive_integrations.private_network import thinclient_approval as fresh
        self.assertTrue(fresh.is_desktop(NAME))
        for keys, kept in ((('ab' * 32,) * 2, 'ab' * 32), ((None, 'ab' * 32), None), (('ab' * 32, 'cd' * 32), None)):
            module = self.load()
            from erpnext_drive_integrations.private_network import client_renewal
            seen = []
            mock.patch.object(client_renewal, 'remember', lambda entry, result: seen.append((entry, result))).start()
            for key in keys:
                self.announce(module, renew_key=key)
            found = self.listed(module)[0]
            self.assertNotIn('ab' * 32, json.dumps(found), 'not shown')
            self.assertEqual(seen, [], 'nothing before the administrator')
            self.service_answer = {'node_id': '31', 'name': NAME, 'until': '2027-01-12'}
            self.assertTrue(module.approve(found['id'], thin.CODE[-6:])['ok'])
            self.assertEqual((seen[0][0].get('renew_key'), seen[0][1]['node_id']), (kept, '31'))
            mock.patch.stopall()
        module = self.load()
        from erpnext_drive_integrations.private_network import client_renewal
        mock.patch.object(client_renewal, 'remember', lambda *_: self.fail('a thin client')).start()
        self.announce(module, name='tc-a1b2c3')
        self.assertTrue(module.approve(self.listed(module)[0]['id'], thin.CODE[-6:])['ok'])

    def refused_as(self, module, found, typed, code):
        with self.assertRaises(thin.Refused) as refused:
            module.approve(found['id'], typed)
        self.assertEqual(self.frappe.local.response.get('code'), code)
        self.frappe.local.response = {}
        return str(refused.exception)

    def test_the_wrong_kind_leaves_the_list_with_nothing_approved(self):
        module = self.load()
        self.announce(module)
        found = self.listed(module)[0]
        self.service_answer = rules.RuleError(rules.SERVICE_REFUSALS['not_a_desktop_client'], 'not_a_desktop_client')
        text = self.refused_as(module, found, thin.CODE[-6:], 'not_a_desktop_client')
        self.assertIn('not one of our Windows clients', text)
        self.assertEqual(self.listed(module), [])
        self.assertEqual(self.frappe.logs[-1]['status'], 'Failed')

    def test_refused_like_a_thin_client(self):
        module = self.load()
        self.announce(module)
        self.assertTrue(module.refuse(self.listed(module)[0]['id'])['ok'])
        self.assertEqual(self.service_calls[0][0], 'reject')
        self.assertEqual(self.frappe.logs[-1]['subject'], f'Windows client approval: refused: {NAME}')


class DevicesPage(unittest.TestCase):
    """The Devices page's typed code and the command on the control server make thin clients only."""

    def test_a_windows_clients_typed_code_is_refused_and_undone(self):
        owner = next(c for c in vars(devices).values() if isinstance(c, type) and hasattr(c, 'load')
                     and hasattr(c, 'test_approve_needs_the_code_twice_and_gives_the_thin_client_tag_and_the_expiry'))
        page = owner('test_approve_needs_the_code_twice_and_gives_the_thin_client_tag_and_the_expiry')
        page.setUp()
        self.addCleanup(page.doCleanups)
        self.addCleanup(page.tearDown)
        api = page.load(conf=dict(devices.RAW, thinclient_expiry_days=30))
        for tags, undone in (((), 'DELETE'), (('tag:desktopclient',), 'POST')):
            server, calls = page.server, []
            real = type(server).__call__

            def answer(inner, request, timeout=None):
                if request.full_url.endswith('auth/register'):
                    inner.nodes['9'] = devices.node(9, NAME, tags=tags)
                    return devices.FakeAnswer({'node': inner.nodes['9']})
                calls.append((request.get_method(), request.full_url.split('/api/v1/')[1]))
                return real(inner, request, timeout)
            with mock.patch.object(type(server), '__call__', answer), self.assertRaises(devices.Refused) as refused:
                api.approve('ABCD EFGH IJKL', 'ABCDEFGHIJKL')
            self.assertIn('Nothing was approved', str(refused.exception))
            self.assertEqual([c[0] for c in calls], [undone])
            self.assertFalse([c for c in calls if c[1].endswith('/tags')])

    @unittest.skipUnless(shutil.which('sh') and shutil.which('python3'), 'needs a POSIX shell and python3')
    def test_the_command_on_the_control_server(self):
        for node, undo in (({'id': '31', 'name': NAME}, 'nodes delete -i 31 --force'),
                           ({'id': '31', 'name': NAME, 'tags': ['tag:desktopclient']}, 'nodes expire -i 31'),
                           ({'id': '31', 'name': 'tc-a1b2c3'}, None)):
            folder = Path(tempfile.mkdtemp())
            self.addCleanup(shutil.rmtree, folder, True)
            calls = folder / 'calls'
            fake = folder / 'docker'
            fake.write_text(f'#!/bin/sh\necho "$*" >> "{calls.as_posix()}"\n'
                            f'case "$*" in *"auth register"*) echo \'{json.dumps({"node": node})}\' ;; esac\n', encoding='utf-8')
            fake.chmod(0o755)
            env = dict(os.environ, PATH=f'{folder.as_posix()}{os.pathsep}{os.environ.get("PATH", "")}')
            done = subprocess.run(['sh', thin.SCRIPT.as_posix(), 'LAzp nEyH xUd6 DONg'], capture_output=True, text=True, env=env,
                                  timeout=60)
            said = calls.read_text(encoding='utf-8')
            self.assertEqual(done.returncode, 1 if undo else 0, done.stderr)
            self.assertEqual('tag:thinclient' in said, not undo)
            if undo:
                self.assertIn(undo, said)


@unittest.skipUnless(shutil.which('node'), 'needs node')
class Screens(unittest.TestCase):
    def test_the_kind_beside_the_name_and_the_pcs_name_beside_the_code(self):
        for path in ('thin_client_sessions/thin-clients.js', 'private_network/waiting.js'):
            text = (ROOT / 'erpnext_drive_integrations/public' / path).read_text(encoding='utf-8')
            self.assertIn("withKind(withKind(cell(tr, entry.name, 'pn-mono'), entry.kind), entry.key);", text)
            self.assertIn("withKind(cell(tr, entry.code, 'pn-mono'), entry.device);", text)
            start = text.index('const withKind')
            code = text[start:text.index('\n  };\n', start) + 6]
            with tempfile.TemporaryDirectory() as folder:
                (Path(folder) / 'all.js').write_text(text, encoding='utf-8')
                (Path(folder) / 'probe.js').write_text(
                    'const document={createElement:()=>({})};' + code + 'const c={k:[],appendChild(x){this.k.push(x)}};'
                    'withKind(c,undefined);withKind(c,"");withKind(c,"<b>PC</b>");console.log(JSON.stringify(c.k));', encoding='utf-8')
                self.assertEqual(subprocess.run(['node', '--check', str(Path(folder) / 'all.js')]).returncode, 0)
                out = subprocess.run(['node', str(Path(folder) / 'probe.js')], capture_output=True, text=True, encoding='utf-8')
            self.assertEqual(json.loads(out.stdout), [{'className': 'pn-hint', 'textContent': '<b>PC</b>'}], 'as text, once')


if __name__ == '__main__':
    unittest.main()
