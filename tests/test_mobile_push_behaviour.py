"""mobile-push behaviour on a fake site (P123, the review of #82): the calls and the sender as they run, not their text.

Google is faked: no network is used. These fail if a failure at Google stops the caller, if a bare 404 switches a
phone off, if a removed phone's address is kept in Deleted Document, or if one person can remove another's phone.
"""
import sys
import types
import unittest
from unittest import mock

fake = types.ModuleType('frappe')
fake.conf = {}
fake.session = types.SimpleNamespace(user='asha@example.com')
fake.whitelist = lambda **_: (lambda f: f)
fake._ = lambda s: s
fake.AuthenticationError = type('AuthenticationError', (Exception,), {})
fake.ValidationError = type('ValidationError', (Exception,), {})


def throw(message, exc=None):
    raise (exc or fake.ValidationError)(message)


fake.throw = throw
limiter = types.ModuleType('frappe.rate_limiter')
limiter.rate_limit = lambda **_: (lambda f: f)
utils = types.ModuleType('frappe.utils')
utils.now_datetime = lambda: '2026-11-29 12:00:00'
fake.rate_limiter, fake.utils = limiter, utils
sys.modules.update({'frappe': fake, 'frappe.rate_limiter': limiter, 'frappe.utils': utils})


class Site:
    """Mobile Device rows, deletes, the error log and the cache."""

    def __init__(self):
        self.rows, self.deleted, self.logged, self.cache = {}, [], [], {}

    def get_all(self, doctype, filters=None, fields=None, pluck=None):
        out = []
        for name, row in self.rows.items():
            ok = True
            for key, want in (filters or {}).items():
                if isinstance(want, list) and want and want[0] == 'in':
                    ok = ok and row.get(key) in want[1]
                else:
                    ok = ok and row.get(key) == want
            if ok:
                out.append(name if pluck else types.SimpleNamespace(name=name, **row))
        return out

    def delete_doc(self, doctype, name, ignore_permissions=False, force=False, delete_permanently=False):
        self.deleted.append((name, delete_permanently))
        self.rows.pop(name, None)

    def get_doc(self, values):
        site = self

        class Doc:
            def insert(self, ignore_permissions=False):
                name = 'MD-%d' % (len(site.rows) + len(site.deleted) + 1)
                site.rows[name] = {k: v for k, v in values.items() if k != 'doctype'}
                return self
        return Doc()

    def set_value(self, doctype, name, field, value, update_modified=True):
        self.rows[name][field] = value

    def log_error(self, title, message):
        self.logged.append((title, message))


site = Site()
fake.get_all, fake.delete_doc, fake.get_doc, fake.log_error = site.get_all, site.delete_doc, site.get_doc, site.log_error
fake.db = types.SimpleNamespace(set_value=site.set_value)
fake.cache = types.SimpleNamespace(get_value=lambda k: site.cache.get(k),
                                   set_value=lambda k, v, expires_in_sec=None: site.cache.__setitem__(k, v))
fake.enqueue = lambda *a, **k: None

from erpnext_drive_integrations.mobile_push import api, events, rules, sender  # noqa: E402

TOKEN = 'f' * 30 + ':APA91b' + 'x' * 120
OTHER = 'g' * 30 + ':APA91b' + 'y' * 120
KEY = {'project_id': 'demo', 'client_email': 'push@example.iam.gserviceaccount.com', 'private_key': 'not used'}


class Answer:
    def __init__(self, status, body=None):
        self.status_code, self._body, self.ok = status, body, 200 <= status < 300

    def json(self):
        if self._body is None:
            raise ValueError('no body')
        return self._body


def reset(user='asha@example.com'):
    site.__init__()
    fake.session.user = user
    fake.conf = {'mobile_push_fcm_key_file': '/run/secrets/fcm.json'}


class Calls(unittest.TestCase):
    def setUp(self):
        reset()

    def test_registering_replaces_my_older_phone_and_keeps_no_copy(self):
        api.register_device(TOKEN)
        api.register_device(OTHER)
        self.assertEqual([r['token'] for r in site.rows.values()], [OTHER])
        self.assertEqual(site.deleted, [('MD-1', True)], 'deleted for good: no copy in Deleted Document')

    def test_signing_out_removes_only_my_own_phone(self):
        api.register_device(TOKEN)
        fake.session.user = 'ravi@example.com'
        api.unregister_device(TOKEN)
        self.assertEqual(len(site.rows), 1, "another person's sign-out does not remove Asha's phone")
        fake.session.user = 'asha@example.com'
        api.unregister_device(TOKEN)
        self.assertEqual((site.rows, site.deleted[-1]), ({}, ('MD-1', True)))

    def test_guest_registers_nothing_and_a_bad_address_is_refused(self):
        fake.session.user = 'Guest'
        with self.assertRaises(fake.AuthenticationError):
            api.register_device(TOKEN)
        fake.session.user = 'asha@example.com'
        with self.assertRaises(fake.ValidationError):
            api.register_device('short')
        self.assertEqual(site.rows, {})

    def test_a_disabled_persons_phones_go_for_good(self):
        api.register_device(TOKEN)
        events.on_user_update(types.SimpleNamespace(name='asha@example.com', enabled=0))
        self.assertEqual((site.rows, site.deleted), ({}, [('MD-1', True)]))


class Sending(unittest.TestCase):
    def setUp(self):
        reset()
        api.register_device(TOKEN)
        site.cache[sender.CACHE_KEY] = ['access', 10 ** 12]

    def deliver(self, answer=None, error=None):
        post = mock.Mock(side_effect=error) if error else mock.Mock(return_value=answer)
        with mock.patch.object(sender, '_key', return_value=KEY), mock.patch.object(sender.requests, 'post', post):
            return sender.deliver(['asha@example.com'], 'approval', 'payment', {'asha@example.com': 'm' * 32})

    def test_an_accepted_message_counts(self):
        self.assertEqual(self.deliver(Answer(200, {})), 1)

    def test_each_phone_gets_its_persons_sequence(self):
        # S5 on #225: the person's `seq` goes into their message beside their mark; a job queued before it had none.
        post = mock.Mock(return_value=Answer(200, {}))
        with mock.patch.object(sender, '_key', return_value=KEY), mock.patch.object(sender.requests, 'post', post):
            sender.deliver(['asha@example.com'], 'remove', marks={'asha@example.com': 'm' * 32},
                           seqs={'asha@example.com': 42})
            sender.deliver(['asha@example.com'], 'remove', marks={'asha@example.com': 'm' * 32})
        sent = [call.kwargs['json']['message']['data'] for call in post.call_args_list]
        self.assertEqual([d.get('seq') for d in sent], ['42', None])

    def test_googles_trouble_never_stops_the_caller(self):
        self.assertEqual(self.deliver(error=sender.requests.ConnectionError('down')), 0)
        self.assertEqual(site.logged[-1][0], 'Mobile push not delivered')
        self.assertNotIn(TOKEN, str(site.logged), 'the address is never logged')

    def test_no_key_file_or_no_google_sign_in_sends_nothing_and_raises_nothing(self):
        with mock.patch.object(sender, '_key', side_effect=FileNotFoundError('gone')):
            self.assertEqual(sender.deliver(['asha@example.com'], 'approval'), 0)
        site.cache.clear()
        with mock.patch.object(sender, '_key', return_value=KEY), \
                mock.patch.object(sender.jwt, 'encode', return_value='signed'), \
                mock.patch.object(sender.requests, 'post', return_value=mock.Mock(
                    raise_for_status=mock.Mock(side_effect=sender.requests.HTTPError('401')))):
            self.assertEqual(sender.deliver(['asha@example.com'], 'approval'), 0)
        self.assertEqual([t for t, _ in site.logged], ['Mobile push not sent', 'Mobile push not sent'])

    def test_a_bare_404_keeps_the_phone_and_unregistered_deletes_it(self):
        self.assertEqual(self.deliver(Answer(404)), 0)
        self.assertEqual(site.rows['MD-1']['enabled'], 1, 'a wrong project answers 404 for every phone')
        self.deliver(Answer(404, {'error': {'code': 404, 'status': 'NOT_FOUND', 'message': 'Requested entity was not found.'}}))
        self.assertEqual((site.rows['MD-1']['enabled'], site.deleted), (1, []),
                         'NOT_FOUND without the UNREGISTERED code keeps the phone too')
        # What Google sends for an address that is gone (FCM HTTP v1): NOT_FOUND with errorCode UNREGISTERED.
        self.deliver(Answer(404, {'error': {'code': 404, 'status': 'NOT_FOUND', 'details': [
            {'@type': 'type.googleapis.com/google.firebase.fcm.v1.FcmError', 'errorCode': 'UNREGISTERED'}]}}))
        self.assertNotIn('MD-1', site.rows, 'P158: the dead address is deleted, not only switched off')
        self.assertEqual(site.deleted, [('MD-1', True)], 'deleted for good: no copy in Deleted Document')

    def test_a_bad_message_switches_nothing_off(self):
        self.deliver(Answer(400, {'error': {'status': 'INVALID_ARGUMENT'}}))
        self.assertEqual(site.rows['MD-1']['enabled'], 1)

    def test_the_rules_agree(self):
        self.assertFalse(rules.dead_token(404, None))


if __name__ == '__main__':
    unittest.main()
