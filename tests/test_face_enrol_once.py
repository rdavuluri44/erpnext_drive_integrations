"""A face registration sent twice is registered once (P157, owner 1 December 2026: "like how Razorpay works").

The phone resends on a weak signal. `api.face_enrol` takes an optional `request_id`; a resend with it after a lost
answer gets the first answer and registers nothing again, nor replaces the consent just recorded. The endpoint, the
request log and the registration (`face_service.enrol`) run for real here against a small fake Frappe; only the
face model and the people's records around it are faked. The live part runs on the test site.
"""
import json
import sys
import types
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
NOW = datetime(2026, 12, 1, 9)
RID = 'enrol-request-0001'
CONSENT = {'accepted': True, 'agreement_version': '2026-12-5', 'language': 'English', 'identity_checked': True}


class Refused(Exception):
    pass


class Duplicate(Exception):
    pass


class InProgress(Exception):
    http_status_code = 409


class Row(dict):
    __getattr__ = dict.get


class Doc(dict):
    """A record: its fields are its keys, as Frappe's Document lets them be read and set."""

    def __init__(self, world, values, new=True):
        super().__init__(values)
        dict.__setattr__(self, 'world', world)
        dict.__setattr__(self, 'new', new)
        dict.__setattr__(self, 'flags', types.SimpleNamespace())

    def __getattr__(self, key):
        return self.get(key)

    def __setattr__(self, key, value):
        self[key] = value

    def is_new(self):
        return self.new

    def insert(self, ignore_permissions=False):
        assert getattr(self.flags, 'field_service', False), 'only the service writes these'
        self.world.insert(self)
        dict.__setattr__(self, 'new', False)
        return self

    def save(self):
        assert getattr(self.flags, 'field_service', False)
        self.world.saved.append(dict(self))
        return self


def fake_frappe():
    frappe = types.ModuleType('frappe')
    frappe.conf, frappe._ = {}, (lambda text: text)
    frappe.local = types.SimpleNamespace(response={})
    frappe.session = types.SimpleNamespace(user='sup@x')
    frappe.PermissionError, frappe.ValidationError, frappe.DoesNotExistError = PermissionError, Refused, LookupError
    frappe.TimestampMismatchError = Refused
    frappe.RateLimitExceededError = type('RateLimitExceededError', (Exception,), {})
    frappe.UniqueValidationError, frappe.DuplicateEntryError = Duplicate, InProgress
    frappe.whitelist = lambda **kw: (lambda fn: fn)
    frappe.parse_json = json.loads
    frappe._dict = Row

    def throw(message, exc=None):
        raise (exc or Refused)(message)

    frappe.throw = throw
    frappe.clear_messages = lambda: None
    utils = types.ModuleType('frappe.utils')
    utils.now_datetime = lambda: NOW
    utils.nowdate = lambda: str(NOW.date())
    utils.get_datetime = lambda v=None: v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
    utils.getdate = lambda v=None: NOW.date()
    utils.cint = lambda v: int(v or 0)
    password = types.ModuleType('frappe.utils.password')
    password.encrypt = password.decrypt = lambda value: value
    limiter = types.ModuleType('frappe.rate_limiter')
    limiter.rate_limit = lambda **kw: (lambda fn: fn)
    frappe.utils, frappe.rate_limiter = utils, limiter
    sys.modules.update({'frappe': frappe, 'frappe.utils': utils, 'frappe.utils.password': password,
                        'frappe.rate_limiter': limiter})
    return frappe


frappe = fake_frappe()
from erpnext_drive_integrations.custom_hr import api, face, face_service, request_log  # noqa: E402


class World:
    """The records one registration touches: the request log, the worker, their consent and their enrolment."""

    def __init__(self):
        self.log, self.consents, self.enrolments, self.saved, self.reads = {}, {}, {}, [], 0
        frappe.local.response = {}
        frappe.db = types.SimpleNamespace(get_value=self.get_value, exists=self.exists, set_value=self.set_value,
                                          sql=self.sql)
        frappe.get_doc = self.get_doc
        frappe.new_doc = lambda doctype: Doc(self, {'doctype': doctype})
        frappe.get_all = self.get_all

    def insert(self, doc):
        if doc['doctype'] == request_log.LOG:
            if any(r['request_id'] == doc['request_id'] for r in self.log.values()):
                raise Duplicate()
            doc['name'] = f'REQ-{len(self.log) + 1}'
            self.log[doc['name']] = doc
        elif doc['doctype'] == face_service.CONSENT:
            doc['name'] = f'CONSENT-{len(self.consents) + 1}'
            self.consents[doc['name']] = doc
        elif doc['doctype'] == face_service.ENROLMENT:
            doc['name'] = doc['employee']
            self.enrolments[doc['name']] = doc

    def get_doc(self, doctype, name=None):
        if isinstance(doctype, dict):
            return Doc(self, doctype)
        return {face_service.CONSENT: self.consents, face_service.ENROLMENT: self.enrolments}[doctype][name]

    def get_value(self, doctype, filters=None, fields=None, as_dict=False, **kw):
        if doctype == request_log.LOG:
            rows = [r for r in self.log.values() if all(r.get(k) == v for k, v in filters.items())]
            return Row(rows[0]) if rows else None
        if fields == 'date_of_birth':
            return '1990-01-02'
        if doctype == 'Employee':
            return Row(name='EMP-1', employee_name='Worker One', status='Active')
        if doctype == face_service.ENROLMENT and filters in self.enrolments:
            return Row({f: self.enrolments[filters].get(f) for f in fields})
        return None

    def sql(self, query, values=(), as_dict=False):
        self.reads += 1
        return [Row(r) for r in self.log.values() if r['request_id'] == values[0]]

    def exists(self, doctype, name=None):
        if isinstance(name, dict):  # P156's has_confirmed_face: {'employee': ..., 'templates': ['is', 'set']}
            row = self.enrolments.get(name.get('employee')) or {}
            return doctype == face_service.ENROLMENT and bool(row.get('templates'))
        return doctype == face_service.ENROLMENT and name in self.enrolments

    def set_value(self, doctype, name, values, update_modified=True):
        if doctype == request_log.LOG:
            self.log[name].update(values)

    def get_all(self, doctype, filters=None, pluck=None, **kw):
        if doctype == face_service.CONSENT:
            return [n for n, c in self.consents.items()
                    if all(c.get(k) == v for k, v in (filters or {}).items())]
        return []


class FaceEnrolOnce(unittest.TestCase):
    def setUp(self):
        self.world = World()
        self.registered = []
        self.saved = {n: getattr(face_service, n) for n in (
            'require_user', 'require_registrar', 'live_step_passed', 'engine', 'rules', 'read',
            'blocked_faces', 'enrolled_templates', 'deleted_before', 'changed', 'worker_site')}
        face_service.require_user = lambda: frappe.session.user
        face_service.require_registrar = lambda employee, user: None
        face_service.live_step_passed = lambda site, step: 1
        face_service.engine = lambda: types.SimpleNamespace(model_id='model-1')
        face_service.rules = lambda: face.settings({'minimum_angles': 1})
        face_service.read = lambda model, photo: ([1.0, 0.0], 0.99)
        face_service.blocked_faces = lambda model_id: {}
        face_service.enrolled_templates = lambda model_id, exclude=None: {}
        face_service.deleted_before = lambda employee: None
        face_service.changed = lambda employee, action='Changed': self.registered.append(employee)
        face_service.worker_site = lambda employee: 'site-1'

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(face_service, name, value)

    def enrol(self, request_id=None):
        return api.face_enrol('EMP-1', json.dumps(['photo']), json.dumps(CONSENT), request_id=request_id)

    def test_a_resend_gets_the_first_answer_and_registers_nothing_again(self):
        first = self.enrol(RID)
        self.assertEqual((first['employee'], first['kind'], first['consent'], first['request_id']),
                         ('EMP-1', 'first', 'CONSENT-1', RID))
        self.assertNotIn('repeated', first)
        again = self.enrol(RID)
        self.assertEqual(again, dict(first, repeated=True), 'the first answer, word for word')
        self.assertEqual(list(self.world.enrolments), ['EMP-1'], 'one registration')
        # Since P156 (owner, 1 December 2026) a first registration waits for the project manager, so the phones get
        # no new face yet; a resend changes nothing either.
        self.assertTrue(self.world.enrolments['EMP-1'].get('awaiting_confirmation'))
        self.assertEqual(self.registered, [], 'nothing reaches the phones before the project manager confirms')
        self.assertEqual(list(self.world.consents), ['CONSENT-1'], 'no second consent record')
        self.assertEqual(self.world.consents['CONSENT-1']['status'], 'Active', 'the consent is not replaced')
        self.assertEqual(self.world.saved, [], 'nothing saved again')
        self.assertEqual(len(self.world.log), 1)
        self.assertEqual(self.world.log['REQ-1']['method'], 'face_enrol')
        # P290: a first registration is listed for HR, waiting, with its site; no other face to compare with here.
        consent = self.world.consents['CONSENT-1']
        self.assertEqual((consent['registration_kind'], consent['registration_site'], consent['registration_state'],
                          consent['closest_other_score']), ('first', 'site-1', 'Waiting', None))

    def test_p290_the_closest_score_against_another_face_is_kept_not_whose(self):
        face_service.enrolled_templates = lambda model_id, exclude=None: {'EMP-2': [[0.3, 0.9539]], 'EMP-3': [[0.0, 1.0]]}
        self.enrol()
        consent = self.world.consents['CONSENT-1']
        self.assertEqual(consent['closest_other_score'], 0.3)
        self.assertNotIn('EMP-2', json.dumps(consent, default=str))

    def test_a_resend_that_waited_for_the_first_gets_its_answer(self):
        # The first call finished while the resend waited at the unique index: its plain read could not see it.
        first = self.enrol(RID)
        hidden, self.world.get_value = self.world.get_value, (
            lambda doctype, *a, **k: None if doctype == request_log.LOG else hidden(doctype, *a, **k))
        frappe.db.get_value = self.world.get_value
        self.assertEqual(self.enrol(RID), dict(first, repeated=True))
        self.assertEqual(self.world.reads, 1, 'read with a lock')
        self.assertEqual(list(self.world.consents), ['CONSENT-1'])

    def test_someone_else_with_the_same_id_registers_nothing(self):
        self.enrol(RID)
        frappe.session.user = 'other@x'
        try:
            with self.assertRaises(Refused) as refused:
                self.enrol(RID)
        finally:
            frappe.session.user = 'sup@x'
        self.assertEqual(str(refused.exception), request_log.USED)
        self.assertEqual(frappe.local.response.get('code'), 'request_id_used')
        self.assertEqual(list(self.world.consents), ['CONSENT-1'])

    def test_without_a_request_id_the_answer_is_as_before(self):
        answer = self.enrol()
        self.assertNotIn('request_id', answer)
        self.assertEqual(answer['consent'], 'CONSENT-1')
        self.assertEqual(self.world.log, {})


if __name__ == '__main__':
    unittest.main()
