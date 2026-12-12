"""P177, NP-1 and NP-2 (on #225, 10 December 2026): the boundary walk survives a lost answer and a stopped app.
`custom_hr.site_boundary_service` runs for real on a small faked Frappe (sessions and their points in memory).

These checks fail if a batch sent again with its `seq` adds its points twice, if a batch that would leave a hole or
differs from the kept points is taken, if an app without `seq` is turned away, if a refusal does not say how many
points are kept, if `start` refused `session_open` does not name the person's own open session (or names another
person's to someone who may not cancel it), if the invited person cannot get back to their walk, or if anything can
stay stuck: an idle recording that never ends, one the admin or the HR Head cannot cancel, or an invitation used up
by a recording that was refused.
"""
import sys
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

NOW = datetime(2026, 12, 10, 9, 0)
RAVI, ASHA, ADMIN, HEAD = 'ravi@example.com', 'asha@example.com', 'admin@example.com', 'head@example.com'
ROLES = {ADMIN: ['System Manager'], HEAD: ['HR Manager', 'HR User']}


class Bag(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


class Session(Bag):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.flags = Bag()

    def set(self, key, value):
        self[key] = value

    def append(self, table, row):
        self[table].append(Bag(row))

    def save(self, **_):
        self.saves = (self.saves or 0) + 1
        self.modified = NOW
        return self

    def insert(self, **_):
        self.name = f'SBS-{len(Walk.sessions) + 1}'
        self.modified = NOW
        Walk.sessions[self.name] = self
        return self


def fake_frappe():
    f = types.ModuleType('frappe')
    f.whitelist = lambda **_: (lambda fn: fn)
    f.PermissionError = type('PermissionError', (Exception,), {})
    f.session = Bag(user=RAVI)
    f.local = types.SimpleNamespace(response={})
    f.conf = {}
    f.get_roles = lambda user=None: ROLES.get(user or f.session.user, [])

    def throw(message, exc=Exception):
        raise exc(message)
    f.throw = throw

    def matches(row, filters):
        return all(row.get(k) == v for k, v in filters.items())

    def get_value(doctype, filters, fields=None, as_dict=False, for_update=False):
        if doctype == 'Field Site':
            Walk.locked.append((filters, for_update))
            return filters if filters in ('SITE-1', 'SITE-2') else None
        if doctype == 'Field Site Boundary Session' and isinstance(filters, str):
            Walk.locked.append((filters, for_update))
            return Bag(Walk.sessions[filters]) if filters in Walk.sessions else None
        if doctype == 'Field Site Boundary Session':
            Walk.locked.append(('open sessions', for_update))
            rows = [s for s in Walk.sessions.values() if matches(s, filters)]
            return Bag(name=rows[0].name, started_at=rows[0].started_at) if rows else None
        if doctype == 'Field Site Boundary Token':
            return next((t.get(fields) for t in Walk.tokens if t.name == filters), None)
        return None

    def set_value(doctype, name, values):
        Walk.sessions[name].update(values)

    def get_doc(doctype, name=None, for_update=False):
        if isinstance(doctype, dict):
            return Session(doctype, points=[])
        Walk.locked.append((name, for_update))
        return Walk.sessions[name]

    f.QueryTimeoutError = type('QueryTimeoutError', (Exception,), {})
    f.db = types.SimpleNamespace(
        rollback=lambda: Walk.rollbacks.append(1),
        exists=lambda doctype, filters=None: doctype == 'Field Site',
        get_value=get_value, set_value=set_value,
        count=lambda doctype, filters: (len(Walk.sessions[filters['parent']].points) if 'parent' in filters else
                                        sum(1 for x in Walk.sessions.values() if matches(x, filters))))
    f.get_doc = get_doc

    def get_values(doctype, filters=None, fieldname='name', ignore=False, as_dict=False, debug=False,
                   order_by=None, update=None, cache=False, for_update=False, *, run=True, pluck=False,
                   distinct=False, limit=None):
        # The order of frappe.db.get_values in v16: a wrong keyword or position fails here as it would there.
        assert doctype == 'Field Site Boundary Session'
        Walk.locked.append(('sessions', for_update))
        rows = [Bag(s) for s in Walk.sessions.values() if matches(s, filters)]
        names = [fieldname] if isinstance(fieldname, str) else list(fieldname)
        if pluck:
            return [r[names[0]] for r in rows]
        return rows if as_dict else [tuple(r[n] for n in names) for r in rows]
    f.db.get_values = get_values

    def get_all(doctype, filters=None, pluck=None, **_):
        # v16 frappe.get_all has no for_update: passing it must fail, as it does in Frappe.
        assert 'for_update' not in _, 'frappe.get_all takes no for_update in v16'
        if doctype == 'Field Site Boundary Session':
            Walk.locked.append(('sessions', False))
            rows = [Bag(s) for s in Walk.sessions.values() if matches(s, filters)]
            return [r[pluck] for r in rows] if pluck else rows
        if doctype == 'Field Site Boundary Token':
            return [t.name for t in Walk.tokens if matches(t, filters)]
        return []
    f.get_all = get_all
    utils = types.ModuleType('frappe.utils')
    utils.now_datetime = lambda: NOW
    utils.get_datetime = lambda value: value
    utils.add_to_date = lambda when, hours=0: when + timedelta(hours=hours)
    f.utils = utils
    return f, utils


def walk(n, first=0, accuracy=5.0):
    return [dict(latitude=17.4 + (first + i) / 10000, longitude=78.4, accuracy_m=accuracy,
                 device_captured_at=f'2026-12-10T09:{first + i:02d}:00Z') for i in range(n)]


class Walk(unittest.TestCase):
    sessions, tokens, locked, rollbacks = {}, [], [], []

    @classmethod
    def setUpClass(cls):
        cls.saved = {k: sys.modules.get(k) for k in ('frappe', 'frappe.utils')}
        cls.frappe, utils = fake_frappe()
        sys.modules.update({'frappe': cls.frappe, 'frappe.utils': utils})
        sys.modules.pop('erpnext_drive_integrations.custom_hr.site_boundary_service', None)
        from erpnext_drive_integrations.custom_hr import site_boundary_service
        cls.s = site_boundary_service

    @classmethod
    def tearDownClass(cls):
        for key, module in cls.saved.items():
            if module is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = module
        sys.modules.pop('erpnext_drive_integrations.custom_hr.site_boundary_service', None)

    def setUp(self):
        Walk.sessions.clear()
        Walk.locked.clear()
        Walk.rollbacks.clear()
        Walk.tokens[:] = [Session(name='T1', site='SITE-1', issued_to=RAVI, status='Issued',
                                  expires_at=NOW + timedelta(hours=2))]
        self.as_user(RAVI)
        get_doc = self.frappe.get_doc
        def token_or_session(doctype, name=None, for_update=False):
            if doctype != self.s.TOKEN:
                return get_doc(doctype, name, for_update)
            Walk.locked.append((name, for_update))
            return next(t for t in Walk.tokens if t.name == name)
        self.frappe.get_doc = token_or_session
        self.s._tell = lambda token, open_: None
        self.addCleanup(setattr, self.frappe, 'get_doc', get_doc)

    def as_user(self, user):
        self.frappe.session.user = user
        self.frappe.local.response = {}

    def started(self):
        answer = self.s.start('SITE-1')
        self.assertTrue(answer['ok'], answer)
        return answer['session']

    def add(self, session, points, seq=None):
        self.frappe.local.response = {}
        return self.s.add_points(session, points, seq) if seq is not None else self.s.add_points(session, points)

    # ---------- NP-1: adding points is safe to repeat ----------
    def test_a_batch_sent_again_after_a_lost_answer_adds_nothing_twice(self):
        session = self.started()
        self.assertEqual(self.add(session, walk(3), seq=1), {'ok': True, 'count': 3})
        self.assertEqual(self.add(session, walk(3), seq=1), {'ok': True, 'count': 3, 'repeated': True})
        self.assertEqual(self.add(session, walk(2, 3), seq=4), {'ok': True, 'count': 5})
        self.assertEqual([p.device_captured_at[-6:-4] for p in Walk.sessions[session].points],
                         ['00', '01', '02', '03', '04'])
        self.assertIn((session, True), Walk.locked, 'the session is locked, so a resend waits for the first')

    def test_a_partly_kept_batch_adds_only_its_new_points(self):
        session = self.started()
        self.add(session, walk(3), seq=1)
        self.assertEqual(self.add(session, walk(4, 1), seq=2), {'ok': True, 'count': 5})
        self.assertEqual(len(Walk.sessions[session].points), 5)

    def test_a_hole_or_other_points_are_refused_with_the_count_kept(self):
        session = self.started()
        self.add(session, walk(3), seq=1)
        answer = self.add(session, walk(2, 5), seq=6)
        self.assertEqual((answer['ok'], answer['code'], answer['count']), (False, 'seq_gap', 3))
        self.assertEqual(self.frappe.local.response['http_status_code'], 409)
        answer = self.add(session, walk(2, 7), seq=2)
        self.assertEqual((answer['code'], answer['count']), ('seq_mismatch', 3), 'not the points kept as 2 and 3')
        for seq in ('x', 0, -1):
            self.assertEqual(self.add(session, walk(1), seq=seq)['code'], 'seq_invalid', seq)
        self.assertEqual(len(Walk.sessions[session].points), 3, 'nothing taken from a refused batch')

    def test_the_point_limit_counts_only_new_points(self):
        self.frappe.conf['custom_hr_boundary'] = {'max_points': 4}
        self.addCleanup(self.frappe.conf.clear)
        session = self.started()
        self.add(session, walk(3), seq=1)
        self.assertEqual(self.add(session, walk(4), seq=1)['count'], 4, 'three kept, one new: within four')
        self.assertEqual(self.add(session, walk(1, 4), seq=5)['code'], 'too_many_points')

    def test_an_app_without_seq_adds_as_before(self):
        session = self.started()
        self.add(session, walk(2))
        self.assertEqual(self.add(session, walk(2)), {'ok': True, 'count': 4})
        self.assertEqual(self.add(session, walk(1, accuracy=90.0))['code'], 'point_inaccurate')

    # ---------- NP-2: after a stopped app the walk resumes ----------
    def test_start_names_the_own_open_session_so_the_walk_goes_on(self):
        session = self.started()
        self.assertEqual((Walk.tokens[0].status, Walk.sessions[session].token), ('Issued', 'T1'),
                         'the invitation stays open until the recording is accepted')
        self.add(session, walk(3), seq=1)
        answer = self.s.start('SITE-1')
        self.assertEqual({k: answer[k] for k in ('ok', 'code', 'session', 'started_at', 'count', 'yours')},
                         {'ok': False, 'code': 'session_open', 'session': session, 'started_at': str(NOW),
                          'count': 3, 'yours': True}, 'the invited person gets back to their walk')
        self.assertEqual(self.add(session, walk(2, 3), seq=4)['count'], 5)

    def test_another_persons_open_session_is_named_only_to_who_may_cancel_it(self):
        session = self.started()
        Walk.tokens.append(Session(name='T2', site='SITE-1', issued_to=ASHA, status='Issued',
                                   expires_at=NOW + timedelta(hours=2)))
        self.as_user(ASHA)
        answer = self.s.start('SITE-1')
        self.assertEqual((answer['code'], answer['yours'], answer['count']), ('session_open', False, 0))
        self.assertNotIn('session', answer)
        Walk.tokens.pop()
        self.assertEqual(self.s.start('SITE-1')['code'], 'not_allowed', 'someone not allowed learns nothing')
        for user in (ADMIN, HEAD):
            self.as_user(user)
            answer = self.s.start('SITE-1')
            self.assertEqual((answer['code'], answer['session'], answer['may_cancel']), ('session_open', session, True),
                             user)

    def test_the_hr_head_learns_a_stuck_walk_from_the_server_and_cancels_it(self):
        self.started()
        self.as_user(HEAD)
        stuck = self.s.start('SITE-1')['session']
        self.assertEqual(self.s.cancel(stuck), {'ok': True})
        self.assertEqual(Walk.sessions[stuck].cancelled_by, HEAD)
        self.as_user(HEAD)
        self.assertEqual(self.s.start('SITE-1')['code'], 'not_allowed', 'with nothing open: the HR Head does not record')
        self.as_user(RAVI)
        self.assertTrue(self.s.start('SITE-1')['ok'], 'the invited person walks again')

    def test_a_second_start_for_one_invitation_opens_nothing_more(self):
        first = self.started()
        again = self.s.start('SITE-1')
        self.assertEqual((again['code'], again['session']), ('session_open', first))
        self.assertEqual(len(Walk.sessions), 1)
        self.assertIn(('SITE-1', True), Walk.locked, "the site's row is locked first")

    def test_every_read_after_the_site_lock_is_a_locking_read(self):
        # Under REPEATABLE READ a plain read is a snapshot: a second start would not see the first one's session.
        first = self.started()
        self.assertEqual(self.s.start('SITE-1')['session'], first)
        self.as_user(ADMIN)
        self.s.start('SITE-1')
        reads = [lock for what, lock in Walk.locked if what in ('open sessions', 'sessions')]
        self.assertTrue(reads and all(reads), Walk.locked)

    def test_a_busy_row_answers_busy_and_keeps_nothing(self):
        boom = self.frappe.QueryTimeoutError
        get_value = self.frappe.db.get_value

        def locked_site(doctype, *a, **k):
            if doctype == 'Field Site':
                raise boom('Lock wait timeout exceeded')
            return get_value(doctype, *a, **k)
        self.frappe.db.get_value = locked_site
        answer = self.s.start('SITE-1')
        self.frappe.db.get_value = get_value
        self.assertEqual((answer['ok'], answer['code'], self.frappe.local.response['http_status_code']),
                         (False, 'busy', 409))
        self.assertEqual((Walk.sessions, len(Walk.rollbacks)), ({}, 1), 'nothing opened, the call rolled back')
        session = self.started()
        self.add(session, walk(4), seq=1)
        get_doc = self.frappe.get_doc
        self.frappe.get_doc = lambda doctype, name=None, for_update=False: (_ for _ in ()).throw(boom('deadlock'))
        self.assertEqual(self.closing(session)['code'], 'busy')
        self.assertEqual(self.add(session, walk(1, 4), seq=5)['code'], 'busy')
        self.assertEqual(self.s.cancel(session)['code'], 'busy')
        self.frappe.get_doc = get_doc
        self.assertEqual(Walk.sessions[session].status, 'Open')

    def test_one_invitation_starts_at_most_five_recordings(self):
        for _ in range(5):
            self.s.cancel(self.started())
        self.frappe.local.response = {}
        answer = self.s.start('SITE-1')
        self.assertEqual(answer['code'], 'too_many_tries')
        self.assertIn('started 5 recordings', answer['message'])

    def test_tries_per_invitation_is_an_admin_setting(self):
        self.frappe.conf['custom_hr_boundary'] = {'tries_per_invitation': 2}
        self.addCleanup(self.frappe.conf.clear)
        for _ in range(2):
            self.s.cancel(self.started())
        self.frappe.local.response = {}
        answer = self.s.start('SITE-1')
        self.assertEqual(answer['code'], 'too_many_tries')
        self.assertIn('started 2 recordings', answer['message'])

    # ---------- NP-2: nothing stays stuck ----------
    def test_the_admin_and_the_hr_head_cancel_anyones_open_session(self):
        for user in (ADMIN, HEAD):
            Walk.sessions.clear()
            self.as_user(RAVI)
            session = self.started()
            self.as_user(ASHA)
            with self.assertRaises(self.frappe.PermissionError):
                self.s.cancel(session)
            self.as_user(user)
            self.assertEqual(self.s.cancel(session), {'ok': True})
            self.assertEqual((Walk.sessions[session].status, Walk.sessions[session].cancelled_by), ('Cancelled', user))
            self.assertEqual(self.s.cancel(session)['code'], 'session_closed')
            self.as_user(RAVI)
            self.assertNotEqual(self.started(), session, 'the invited person walks again with the same invitation')

    def test_an_idle_open_session_ends_by_itself_at_the_next_start(self):
        session = self.started()
        Walk.sessions[session].modified = NOW - timedelta(hours=23)
        self.as_user(ADMIN)
        self.assertEqual(self.s.start('SITE-1')['code'], 'session_open', 'a point within 24 hours keeps it open')
        Walk.sessions[session].modified = NOW - timedelta(hours=24)
        answer = self.s.start('SITE-1')
        self.assertTrue(answer['ok'], answer)
        self.assertEqual((Walk.sessions[session].status, Walk.sessions[session].refusal_code), ('Cancelled', 'idle'))
        self.assertIsNone(Walk.sessions[session].cancelled_by, 'nobody cancelled it')

    def test_a_walk_that_just_resumed_is_never_ended_as_idle(self):
        session = self.started()
        get_values = self.frappe.db.get_values
        stale = lambda doctype, filters, fieldname='name', **kw: [
            Bag(r, modified=NOW - timedelta(hours=30)) for r in get_values(doctype, filters, fieldname, **kw)]
        self.frappe.db.get_values = stale  # what was read before the walker's batch was saved
        self.addCleanup(setattr, self.frappe.db, 'get_values', get_values)
        self.as_user(ADMIN)
        self.assertEqual(self.s.start('SITE-1')['code'], 'session_open')
        self.assertEqual(Walk.sessions[session].status, 'Open', 'read again under the lock: it is fresh')
        self.assertIn((session, True), Walk.locked)

    def closing(self, session, shape_error=None):
        s = self.s
        self.patch(s, 'phone_key_spki', lambda user: 'key')
        self.patch(s.site_boundary, 'verify_recording', lambda key, signed, signature: {})
        self.patch(s.site_boundary, 'matches_signed', lambda *a: None)

        def validate(raw, limits):
            if shape_error:
                raise s.RuleError('Too small.', shape_error)
            return [(p['latitude'], p['longitude'], p['accuracy_m']) for p in raw], 1234.0
        self.patch(s.site_boundary, 'validate', validate)
        self.patch(s, '_tell_project_managers', lambda site, doc: None)
        self.frappe.local.response = {}
        return s.close(session, 'signed', 'signature')

    def patch(self, module, name, value):
        self.addCleanup(setattr, module, name, getattr(module, name))
        setattr(module, name, value)

    def test_an_invitation_is_used_up_only_by_an_accepted_recording(self):
        session = self.started()
        self.add(session, walk(4), seq=1)
        self.assertEqual(self.closing(session, 'area_too_small')['code'], 'area_too_small')
        self.assertEqual((Walk.sessions[session].status, Walk.tokens[0].status), ('Refused', 'Issued'))
        again = self.started()
        self.add(again, walk(4), seq=1)
        Walk.locked.clear()
        self.assertTrue(self.closing(again)['ok'])
        self.assertEqual((Walk.tokens[0].status, Walk.tokens[0].used_session), ('Used', again))
        self.assertIn(('T1', True), Walk.locked, 'close reads the invitation with its row lock')
        self.assertEqual(self.s.start('SITE-1')['code'], 'not_allowed', 'used up: no third walk')

    def test_an_invitation_used_by_another_recording_closes_nothing(self):
        session = self.started()
        self.add(session, walk(4), seq=1)
        Walk.tokens[0].status = 'Used'
        self.assertEqual(self.closing(session)['code'], 'token_used')
        Walk.tokens[0].status = 'Expired'
        self.assertTrue(self.closing(session)['ok'], 'expired during the walk: it still closes (offline first)')

    def test_a_cancelled_invitation_closes_nothing(self):
        session = self.started()
        self.add(session, walk(4), seq=1)
        Walk.tokens[0].status = 'Cancelled'
        self.assertEqual(self.closing(session)['code'], 'token_cancelled')
        self.assertEqual(Walk.sessions[session].status, 'Open', 'left open: the person cancels it, or it ends idle')


if __name__ == '__main__':
    unittest.main()
