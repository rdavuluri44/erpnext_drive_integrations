"""P198 (owner, 24 December 2026): the approval service gives a Windows client its own tag, never the thin client's; the
path the ERP calls decides which, never what the device says of itself. The real service module, Headscale faked
(the thin clients' own tests, whose fakes are used here, stay as they are). Written with AI assistance (Claude)."""
import json
import unittest
from unittest import mock

from tests import test_headscale_expiry as expiry
from tests import test_thinclient_approval as thin

svc = thin.svc
NAME = 'wc-0a1b2c3d'
NODE = {'id': '31', 'machineKey': thin.FULL_MKEY, 'name': NAME, 'givenName': NAME, 'tags': []}


class DesktopApproval(unittest.TestCase):
    def setUp(self):
        self.config, _ = thin.service_config(HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS='10')
        mock.patch.object(svc, 'log').start()
        self.addCleanup(mock.patch.stopall)

    def approve(self, hs, name=NAME, kind=None, counter=None):
        return svc.approve(self.config, hs, counter or thin.Counter(), thin.CODE, thin.MKEY, name, thin.NOW,
                           kind=kind or svc.DESKTOP_CLIENT)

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


class OverHttp(unittest.TestCase):
    """The path decides the kind."""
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
