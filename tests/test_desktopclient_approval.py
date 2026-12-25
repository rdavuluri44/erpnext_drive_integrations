"""P198 (owner, 24 December 2026): the approval service gives a Windows client its own tag, never the thin client's; the
path the ERP calls decides which, never what the device says of itself. The real service module, Headscale faked
(the thin clients' own tests, whose fakes are used here, stay as they are). Written with AI assistance (Claude)."""
import datetime
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import test_headscale_expiry as expiry
from tests import test_thinclient_approval as thin

svc = thin.svc
NAME = 'wc-0a1b2c3d'
WINDOWS_KEY, CHIP_KEY = 'ab' * 32, 'p256:04' + 'cd' * 64
NODE = {'id': '31', 'machineKey': thin.FULL_MKEY, 'name': NAME, 'givenName': NAME, 'tags': []}


class DesktopApproval(unittest.TestCase):
    def setUp(self):
        self.config, _ = thin.service_config(HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS='10')
        mock.patch.object(svc, 'log').start()
        self.addCleanup(mock.patch.stopall)

    def approve(self, hs, name=NAME, kind=None, counter=None, keep=None):
        return svc.approve(self.config, hs, counter or thin.Counter(), thin.CODE, thin.MKEY, name, thin.NOW,
                           kind=kind or svc.DESKTOP_CLIENT, keep=keep)

    def test_its_key_is_kept_before_it_gets_its_tag_and_never_for_a_refused_one(self):
        hs, kept = thin.FakeHeadscale(node=NODE), []
        self.approve(hs, keep=lambda node_id: kept.append((node_id, any(c[1].endswith('/tags') for c in hs.calls))))
        self.assertEqual(kept, [('31', False)])
        self.refused(thin.FakeHeadscale(node=dict(NODE, name='wc-ffffffff')), keep=lambda node_id: self.fail('kept'))

    def refused(self, *args, **kwargs):
        with self.assertRaises(svc.Refused) as refused:
            self.approve(*args, **kwargs)
        return refused.exception.code

    def test_its_own_tag_and_expiry(self):
        hs = thin.FakeHeadscale(node=NODE)
        out = self.approve(hs)
        self.assertEqual((out['node_id'], out['name'], out['until']), ('31', NAME, '2026-12-23'))
        self.assertEqual([c[2]['tags'] for c in hs.calls if c[1].endswith('/tags')], [['tag:desktopclient']])

    def test_approved_again_after_its_time_ran_out(self):
        hs = thin.FakeHeadscale(node=dict(NODE, tags=['tag:desktopclient']))
        self.assertTrue(self.approve(hs)['ok'])

    def test_one_kind_is_never_approved_as_the_other(self):
        # by name, before anything is registered
        for name, kind, code in ((NAME, svc.THIN_CLIENT, 'not_a_thin_client'),
                                 ('tc-a1b2c3', svc.DESKTOP_CLIENT, 'not_a_desktop_client')):
            hs = thin.FakeHeadscale(node=NODE)
            self.assertEqual((self.refused(hs, name, kind), hs.calls), (code, []))
        # by the tag the device already has: it loses its session and gets no tag
        for tag, name, kind in (('tag:thinclient', NAME, svc.DESKTOP_CLIENT),
                                ('tag:desktopclient', 'tc-a1b2c3', svc.THIN_CLIENT)):
            hs = thin.FakeHeadscale(node=dict(NODE, name=name, givenName=name, tags=[tag]))
            self.assertEqual(self.refused(hs, name, kind), kind.refusal)
            self.assertEqual(hs.calls[-1][:2], ('POST', 'node/31/expire'))
            self.assertFalse([c for c in hs.calls if c[1].endswith('/tags')])

    def test_another_device_or_name_behind_the_code_is_removed(self):
        for change, code in (({'machineKey': 'mkey:' + 'f' * 64}, 'key_mismatch'),
                             ({'name': 'wc-ffffffff'}, 'not_a_desktop_client')):
            hs = thin.FakeHeadscale(node=dict(NODE, **change))
            self.assertEqual(self.refused(hs), code)
            self.assertEqual(hs.calls[-1][:2], ('DELETE', 'node/31'))

    def test_one_daily_limit_for_both(self):
        self.assertEqual(self.refused(thin.FakeHeadscale(node=NODE), counter=thin.Counter(100)), 'daily_limit')

    def test_the_expiry_setting(self):
        self.assertEqual(thin.service_config()[0]['desktop_expiry_days'], 30)
        with self.assertRaises(svc.SettingsError):
            thin.service_config(HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS='366')


def at(**delta):
    return (thin.NOW + datetime.timedelta(**delta)).strftime('%Y-%m-%dT%H:%M:%S.123456789Z')


class Renewal(unittest.TestCase):
    """P198 (owner, 25 December 2026): one full period more for a Windows client that is approved now, nothing else."""

    def setUp(self):
        self.config, _ = thin.service_config(HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS='10', RENEWALS_PER_DAY_MAX='2')
        mock.patch.object(svc, 'log').start()
        self.addCleanup(mock.patch.stopall)

    def renew(self, change=None, others=(), counter=None, node_id='31', key=thin.MKEY, name=NAME, **more):
        node = dict(NODE, tags=['tag:desktopclient'], expiry=at(days=3))
        node.update(change or {})
        self.hs = mock.Mock()
        self.hs.call.side_effect = lambda method, path, body=None, query=None: \
            {'nodes': [node, *others]} if (method, path) == ('GET', 'node') else {}
        return svc.renew_desktop_client(self.config, self.hs, counter or thin.Counter(), node_id, key, name, thin.NOW, **more)

    def changes(self):
        return [c for c in self.hs.call.call_args_list if c.args[0] != 'GET']

    def refused(self, *args, **kwargs):
        with self.assertRaises(svc.Refused) as refused:
            self.renew(*args, **kwargs)
        self.assertEqual(self.changes(), [])
        return refused.exception.status, refused.exception.code

    def test_one_period_from_now_and_nothing_else(self):
        counter = thin.Counter()
        other = dict(NODE, id='32', name='wc-ffffffff', tags=['tag:desktopclient'])
        self.assertEqual(self.renew(others=[other], counter=counter),
                         {'ok': True, 'node_id': '31', 'name': NAME, 'until': '2026-12-23'})
        self.assertEqual(self.changes(), [mock.call('POST', 'node/31/expire', query={'expiry': '2026-12-23T06:00:00Z'})])
        self.assertEqual(counter.count, 1)
        for none in (None, '', '0001-01-01T00:00:00Z'):       # no end at all: it gets one
            self.assertEqual(self.renew({'expiry': none})['until'], '2026-12-23')

    def test_only_the_very_node_that_was_approved(self):
        for kwargs in ({'node_id': '32'}, {'node_id': '3'}, {'key': 'f' * 32}, {'name': 'wc-ffffffff'},
                       {'change': {'machineKey': 'mkey:' + 'f' * 64}}, {'change': {'id': '33'}}):
            self.assertEqual(self.refused(**kwargs), (404, 'unknown_node'), kwargs)

    def test_only_a_windows_client(self):
        for tags in ([], ['tag:thinclient'], ['tag:desktopclient', 'tag:admin'], ['tag:desktopclient', 'tag:thinclient'], None):
            self.assertEqual(self.refused({'tags': tags}), (409, 'not_a_desktop_client'), tags)
        self.assertEqual(self.refused({'name': 'tc-a1b2c3'}, name='tc-a1b2c3'), (409, 'not_a_desktop_client'))

    def test_a_node_that_ran_out_or_was_ended_stays_out(self):
        # Headscale would bring it back: a later expiry revives an expired node.
        for ends in (at(seconds=0), at(seconds=-1), at(days=-40)):
            self.assertEqual(self.refused({'expiry': ends}), (409, 'node_expired'))
        self.assertEqual(self.refused({'expiry': 'tomorrow'}), (502, 'headscale_unreachable'))

    def test_never_longer_never_shorter_and_not_twice(self):
        for ends in (at(days=10), at(days=9, hours=5), at(days=300)):
            self.assertEqual(self.refused({'expiry': ends}), (409, 'renewed_recently'))
        self.assertTrue(self.renew({'expiry': at(days=9, hours=3)})['ok'])

    def test_a_key_is_never_swapped(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'keys.json'
            keys = svc.desktopclient_approval.Keys(str(path))
            for mine, others in ((WINDOWS_KEY, (CHIP_KEY, 'ac' * 32, '')), (CHIP_KEY, (WINDOWS_KEY, 'p256:04' + 'ce' * 64, '')),
                                 ('', (WINDOWS_KEY, CHIP_KEY))):
                keys.keep('31', mine)
                self.assertTrue(self.renew(renew_key=mine, keys=keys)['ok'])
                for other in others:
                    self.assertEqual(self.refused(renew_key=other, keys=keys), (409, 'key_changed'), (mine, other))
            # one approved before keys were recorded: its first renewal's key stays; nodes that are gone are forgotten
            path.write_text(json.dumps({'99': {'kind': 'tpm', 'sha256': 'x'}}), encoding='utf-8')
            self.assertTrue(self.renew(keys=keys)['ok'])                                  # an ERP that names none yet
            self.assertTrue(self.renew(renew_key=WINDOWS_KEY, keys=keys)['ok'])
            self.assertEqual(self.refused(renew_key=CHIP_KEY, keys=keys), (409, 'key_changed'))
            text = path.read_text(encoding='utf-8')
            self.assertEqual({k: v['kind'] for k, v in json.loads(text).items()}, {'31': 'windows'})
            self.assertNotIn(WINDOWS_KEY, text)

    def test_its_own_daily_limit(self):
        self.assertEqual(self.refused(counter=thin.Counter(2)), (429, 'daily_limit'))


class OverHttp(unittest.TestCase):
    """The path decides the kind."""

    def test_the_key_goes_with_the_approval_and_a_damaged_file_stops_windows_clients_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'keys.json'
            keys, made = svc.desktopclient_approval.Keys(str(path)), svc.handler
            with mock.patch.object(svc, 'handler', lambda *args: made(*args, keys=keys)):
                self.start('127.0.0.1')
            self.hs.node = NODE
            body = {'code': thin.CODE, 'machine_key': thin.MKEY, 'name': NAME}
            to, again = '/approve-desktopclient', {'node_id': '31', 'machine_key': thin.MKEY, 'name': NAME}
            for bad in ('', 'AB' * 32, 'ab' * 31, 'p256:' + 'cd' * 64, 'p256:03' + 'cd' * 64, CHIP_KEY + '\n', 7, None):
                self.assertEqual(self.post(dict(body, renew_key=bad), path=to)[1]['code'], 'bad_request', bad)
                self.assertEqual(self.post(dict(again, renew_key=bad), path='/renew-desktopclient')[1]['code'], 'bad_request', bad)
            self.assertEqual((self.hs.calls, path.exists()), ([], False))
            self.assertEqual(self.post(dict(body, renew_key=CHIP_KEY))[1]['code'], 'bad_request')      # a thin client has none
            self.assertEqual(self.post(dict(body, renew_key=CHIP_KEY), path=to)[0], 200)
            self.assertEqual((keys.same('31', CHIP_KEY), keys.same('31', WINDOWS_KEY), keys.same('32', CHIP_KEY)), (True, False, None))
            self.assertEqual(self.post(body, path=to)[0], 200)
            self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['31']['kind'], 'none')
            path.write_text('{"31": 1}', encoding='utf-8')
            self.hs.calls.clear()
            self.assertEqual(self.post(body, path=to), (503, {'ok': False, 'code': 'keys_unreadable'}))
            self.assertEqual(self.post(again, path='/renew-desktopclient')[1]['code'], 'keys_unreadable')
            self.assertEqual(self.hs.calls, [])
            self.assertEqual(self.post({'machine_key': thin.MKEY, 'name': NAME}, path='/renew')[1]['code'], 'not_a_thin_client')

    start, post = thin.ServiceOverHttp.start, thin.ServiceOverHttp.post

    def test_the_path_decides(self):
        self.start('127.0.0.1')
        self.hs.node = NODE
        path = '/approve-desktopclient'
        body = {'code': thin.CODE, 'machine_key': thin.MKEY, 'name': NAME}
        self.assertEqual(self.post(body)[1]['code'], 'not_a_thin_client')
        self.assertEqual(self.post(body, path=path, secret='wrong-' + 'x' * 30)[0], 401)
        self.assertEqual(self.post(dict(body, tag='tag:admin'), path=path)[1]['code'], 'bad_request')
        self.assertEqual(self.hs.calls, [])
        status, answer = self.post(body, path=path)
        self.assertEqual((status, answer['name']), (200, NAME))
        self.assertEqual([c[2]['tags'] for c in self.hs.calls if c[1].endswith('/tags')], [['tag:desktopclient']])

    def test_a_renewal_takes_its_three_fields_from_the_erp_only(self):
        self.start('127.0.0.1')
        path, body = '/renew-desktopclient', {'node_id': '31', 'machine_key': thin.MKEY, 'name': NAME}
        self.assertEqual(self.post(body, path=path, secret='wrong-' + 'x' * 30)[0], 401)
        for bad in ({k: v for k, v in body.items() if k != 'node_id'}, dict(body, days=365), dict(body, node_id=31),
                    dict(body, node_id='31/expire'), dict(body, machine_key='AB' * 16), dict(body, name='WC')):
            self.assertEqual(self.post(bad, path=path), (400, {'ok': False, 'code': 'bad_request'}), bad)
        self.assertEqual(self.hs.calls, [])
        self.assertEqual(self.post(body, path=path)[1]['code'], 'unknown_node')   # the fake lists no node
        self.assertEqual(self.post({'machine_key': thin.MKEY, 'name': NAME}, path='/renew')[1]['code'], 'not_a_thin_client')


class Expiry(unittest.TestCase):
    """A Windows client without an expiry (the call after the tag failed) gets one from the hourly job."""

    def test_the_job_has_a_setting_of_its_own_for_them(self):
        nodes = [{'id': 7, 'tags': ['tag:desktopclient']}, {'id': 8, 'tags': ['tag:thinclient']}]
        listed = mock.Mock(returncode=0, stdout=json.dumps(nodes))
        done = mock.Mock(returncode=0, stdout='')
        setting = {'HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS': '5', 'HEADSCALE_THINCLIENT_EXPIRY_DAYS': '400'}
        with mock.patch.dict(expiry.expire.os.environ, setting), mock.patch('builtins.print') as said, \
                mock.patch.object(expiry.expire.subprocess, 'run', side_effect=[listed, done]) as run:
            self.assertEqual(expiry.expire.main(['--tag', 'tag:desktopclient']), 0)
        self.assertIn('7', run.call_args_list[1].args[0])
        self.assertIn('(5 days)', said.call_args.args[0])
        unit = (expiry.MODULE / 'systemd' / 'headscale-thinclient-expiry.service').read_text(encoding='utf-8')
        self.assertIn('expire_thinclients.py --tag tag:desktopclient', unit)


if __name__ == '__main__':
    unittest.main()
