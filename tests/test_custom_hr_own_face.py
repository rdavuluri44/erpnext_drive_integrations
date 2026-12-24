"""custom-hr: the person's own face for the phone's "Looks like you" hint (P349; the owner and the MD, 19 and 21 December
2026).

Over a small fake Frappe: `own_face` answers only the phone app's own sign-in (a browser or Desk session, a tablet, a
send-only token are refused), only about the caller (it takes no employee; another person's face never comes back),
only a confirmed, unblocked registration, only while the owner's switch is on and for the consent sentence asked; it
answers `unchanged` for the version held, a new version after a re-registration, no-store headers, and one log line
without numbers. Then bootstrap's offer and the face files for the hint.
"""
import base64
import importlib
import inspect
import struct
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class Denied(Exception):
    pass


class Refused(Exception):
    pass


def unit(seed):
    return [float(seed)] + [0.0] * 511


class OwnFace(unittest.TestCase):
    def setUp(self):
        frappe = types.ModuleType('frappe')
        frappe.PermissionError, frappe.ValidationError = Denied, Refused
        frappe.local = types.SimpleNamespace(response={}, response_headers={})
        frappe.session = types.SimpleNamespace(user='a@x')
        frappe.whitelist = lambda **kw: (lambda fn: fn)

        def throw(message, exc=None):
            raise (exc or Refused)(message)

        frappe.throw = throw
        self.logged = []
        frappe.logger = lambda name=None: types.SimpleNamespace(info=self.logged.append)
        self.employees = {'a@x': 'EMP-A', 'b@x': 'EMP-B'}
        self.faces = {'EMP-A': {'registration': [unit(1), unit(2)], 'adaptive': [unit(3)]},
                      'EMP-B': {'registration': [unit(9)], 'adaptive': []}}
        self.blocked = set()
        self.untrusted = set()  # records whose user link does not count (#391's stamp)

        def get_value(doctype, filters, field=None):
            if doctype == 'Employee':
                return self.employees.get(filters['user_id'])
            return None

        def exists(doctype, filters):
            return doctype == 'Blocked Face' and filters['employee'] in self.blocked

        frappe.db = types.SimpleNamespace(get_value=get_value, exists=exists)
        self.frappe = frappe
        self.switch = 'yes'
        self.line = 0.45
        self.binding = {'device': 'phone'}
        self.send_only = False
        hr = 'erpnext_drive_integrations.custom_hr'

        def refuse(message, code, exc=None):
            frappe.local.response['code'] = code
            throw(message, exc)

        stubs = {
            hr + '.face_service': types.SimpleNamespace(
                refuse=refuse, BLOCKED='Blocked Face', registered=lambda e: e in self.faces,
                engine=lambda: types.SimpleNamespace(model_id='aura-1'),
                active_templates=lambda model, employees: {e: self.faces[e] for e in employees if e in self.faces}),
            hr + '.app_settings': types.SimpleNamespace(value=lambda key: self.switch),
            hr + '.face_settings': types.SimpleNamespace(
                values=lambda: {'match_line': self.line, 'days_without_contact_wipe': 7}),
            hr + '.handshake': types.SimpleNamespace(clock=lambda: {'server_now_utc': '2026-12-21T10:00:00+00:00'}),
            hr + '.send_token': types.SimpleNamespace(in_use=lambda: self.send_only),
            hr + '.access': types.SimpleNamespace(require_user=lambda: frappe.session.user),
            hr + '.hr_writes': types.SimpleNamespace(link_counts=lambda employee, user: employee not in self.untrusted),
            'erpnext_drive_integrations.portal.mobile': types.SimpleNamespace(
                token_binding_now=lambda: self.binding,
                binding_device=lambda b: b.get('device') if b is not None else None),
        }
        saved = {name: sys.modules.get(name) for name in ['frappe', *stubs]}
        sys.modules['frappe'] = frappe
        import erpnext_drive_integrations.custom_hr as package
        import erpnext_drive_integrations.portal as portal
        attrs = {}
        for name, module in stubs.items():
            sys.modules[name] = module
            parent, leaf = (portal, 'mobile') if name.endswith('.mobile') else (package, name.rsplit('.', 1)[1])
            attrs[(parent, leaf)] = getattr(parent, leaf, None)
            setattr(parent, leaf, module)
        sys.modules.pop(hr + '.own_face', None)
        self.own = importlib.import_module(hr + '.own_face')

        def restore():
            for name, module in saved.items():
                if module is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = module
            for (parent, leaf), value in attrs.items():
                if value is None:
                    delattr(parent, leaf)
                else:
                    setattr(parent, leaf, value)
            sys.modules.pop(hr + '.own_face', None)
        self.addCleanup(restore)

    def call(self, version=None, consent='1'):
        return self.own.own_face(version, consent)

    def refused(self, code, exc=Denied, **kw):
        with self.assertRaises(exc):
            self.call(**kw)
        self.assertEqual(self.frappe.local.response['code'], code)

    def test_a_browser_or_desk_session_is_refused(self):
        self.binding = None  # a cookie session: no native token, whatever device its sign-in had
        self.refused('phone_app_only')
        self.assertEqual(self.logged, [])

    def test_a_tablet_a_qr_or_an_unknown_device_and_a_send_only_token_are_refused(self):
        for device in ('tablet', 'qr', 'apple', None):
            self.binding = {'device': device}
            self.refused('phone_app_only')
        self.binding, self.send_only = {'device': 'phone'}, True
        self.refused('phone_app_only')

    def test_the_switch_off_and_another_consent_sentence_are_refused(self):
        self.switch = 'no'
        self.refused('own_face_off')
        self.switch = 'yes'
        self.refused('consent_changed', Refused, consent='0')
        self.refused('consent_changed', Refused, consent=None)

    def test_only_the_callers_own_face_and_no_way_to_name_another(self):
        api = (ROOT / 'erpnext_drive_integrations/custom_hr/face_api.py').read_text(encoding='utf-8')
        self.assertIn("def own_face(version=None, consent_version=None):", api)
        self.assertEqual(list(inspect.signature(self.own.own_face).parameters), ['version', 'consent_version'])
        answer = self.call()
        self.assertEqual((answer['user'], answer['employee'], answer['registered']), ('a@x', 'EMP-A', True))
        got = [struct.unpack('<512f', base64.b64decode(t))[0] for t in answer['templates']]
        self.assertEqual(got, [1.0, 2.0, 3.0])  # registration first, then the self-update ones; never EMP-B's 9
        self.frappe.session.user = 'b@x'
        answer = self.call()
        self.assertEqual((answer['user'], answer['employee']), ('b@x', 'EMP-B'))
        self.assertEqual(len(answer['templates']), 1)

    def test_no_employee_a_waiting_registration_and_a_blocked_face_answer_not_registered(self):
        self.frappe.session.user = 'nobody@x'
        self.assertEqual(self.call()['registered'], False)
        self.frappe.session.user = 'a@x'
        self.blocked.add('EMP-A')
        answer = self.call()
        self.assertEqual(answer, {'user': 'a@x', 'wipe_after_days': 7, 'server_now_utc': '2026-12-21T10:00:00+00:00',
                                  'registered': False})
        self.blocked.clear()
        del self.faces['EMP-A']  # a first registration still waiting has no templates in use
        self.assertEqual(self.call()['registered'], False)

    def test_a_link_that_does_not_count_gets_no_face_no_offer_and_no_files(self):
        # An HR user sets Employee B's user_id to their own account (a = 'a@x' now points at EMP-B): the stamp does not
        # count, so neither B's face nor the offer nor the model files come.
        self.employees['a@x'] = 'EMP-B'
        self.untrusted.add('EMP-B')
        answer = self.call()
        self.assertEqual(answer['registered'], False)
        self.assertNotIn('templates', answer)
        self.assertIsNone(self.own.offer('a@x'))
        self.assertFalse(self.own.wants_files('a@x'))
        self.untrusted.clear()
        self.assertEqual(self.call()['employee'], 'EMP-B')

    def test_a_raised_match_line_gives_a_new_version(self):
        first = self.call()
        self.line = 0.5
        again = self.call(version=first['version'])
        self.assertNotIn('unchanged', again)
        self.assertEqual(again['match_line'], 0.5)

    def test_unchanged_for_the_version_held_and_a_new_version_after_re_registration(self):
        first = self.call()
        self.assertEqual((first['match_line'], first['wipe_after_days'], first['model_id']), (0.45, 7, 'aura-1'))
        same = self.call(version=first['version'])
        self.assertEqual((same['unchanged'], same['version']), (True, first['version']))
        self.assertNotIn('templates', same)
        self.faces['EMP-A'] = {'registration': [unit(5)], 'adaptive': []}
        again = self.call(version=first['version'])
        self.assertNotEqual(again['version'], first['version'])
        self.assertEqual(len(again['templates']), 1)

    def test_at_most_twenty_templates(self):
        self.faces['EMP-A'] = {'registration': [unit(i + 1) for i in range(15)], 'adaptive': [unit(99)] * 10}
        self.assertEqual(len(self.call()['templates']), 20)

    def test_no_store_headers_and_a_log_line_without_numbers(self):
        answer = self.call()
        self.assertEqual(self.frappe.local.response_headers,
                         {'Cache-Control': 'no-store, private', 'X-Content-Type-Options': 'nosniff'})
        self.assertEqual(self.logged, [{'user': 'a@x', 'version': answer['version']}])
        self.call(version=answer['version'])
        self.assertEqual(len(self.logged), 1)  # an unchanged answer carries no face

    def test_bootstrap_offers_it_only_with_the_switch_and_an_employee(self):
        self.assertEqual(self.own.offer('a@x'), {'consent_text': self.own.CONSENT_TEXT, 'consent_version': '1'})
        self.assertIsNone(self.own.offer('nobody@x'))
        self.switch = 'no'
        self.assertIsNone(self.own.offer('a@x'))

    def test_the_face_files_for_the_hint(self):
        self.assertTrue(self.own.wants_files('a@x'))
        self.assertFalse(self.own.wants_files('nobody@x'))
        self.switch = 'no'
        self.assertFalse(self.own.wants_files('a@x'))


class Shape(unittest.TestCase):
    def test_the_call_is_a_limited_get_and_bootstrap_offers_it(self):
        api = (ROOT / 'erpnext_drive_integrations/custom_hr/face_api.py').read_text(encoding='utf-8')
        self.assertIn("@frappe.whitelist(methods=['GET'])\n@face_settings.limited(30, methods=('GET',))", api)
        self.assertNotIn('allow_guest', api.split('def own_face(')[0].rsplit('@frappe.whitelist', 1)[1])
        boot = (ROOT / 'erpnext_drive_integrations/custom_hr/api.py').read_text(encoding='utf-8')
        self.assertIn('own_face=own_face.offer(user)', boot)

    def test_a_fixed_hourly_number_for_the_limit(self):
        from erpnext_drive_integrations.custom_hr import face_settings
        self.assertEqual(face_settings.limit(30)(), 30)
        self.assertTrue(callable(face_settings.limit('capture_per_hour')))


if __name__ == '__main__':
    unittest.main()
