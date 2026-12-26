"""A small site for the owner and administrator tests (P398): the real sign-in registry and device rules of
`test_presence_gates`, and a stand-in database with what those rules need of InnoDB: every thread its own transaction
(a snapshot at its first read), a row lock taken by `FOR UPDATE` and held until the transaction ends, and the newest
committed row for a locking read. Accounts are saved through the hooks as `custom_hr/owner_hooks.py` registers them.
"""
import contextlib
import copy
import importlib
import sys
import threading
import types
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402

face_phone = types.ModuleType('erpnext_drive_integrations.custom_hr.face_phone')
face_phone.revoke = lambda name, reason: None
sys.modules['erpnext_drive_integrations.custom_hr.face_phone'] = face_phone
import erpnext_drive_integrations.custom_hr as custom_hr  # noqa: E402

custom_hr.face_phone = face_phone
from erpnext_drive_integrations.custom_hr import (access, admin_tools, administrators, app_settings, owner_hooks,  # noqa: E402
                                                       owner_recovery, owner_rules, ownership, presence, send_token,
                                                       signin_service)
from erpnext_drive_integrations.portal import mobile, phone_signout  # noqa: E402

fake, Bag = gates.fake, gates.Bag
password = types.ModuleType('frappe.utils.password')
password.get_encryption_key = lambda: 'the-site-secret'
password.decrypt = lambda text, key=None: text[len('locked:'):]
A, B, C, OWNER, PERSON = 'anna@x', 'bina@x', 'carl@x', 'owner@x', 'pm@x'
PASSWORD = 'Quartz!Lemon7&Otter'
TEXT_FIELDS = ('enabled', 'user_type', 'email', 'username', 'api_key', 'api_secret', 'new_password', 'full_name')


# The record's own clock (UTC) shows the time of the fake site, which lies in UTC here.
ownership._clock = lambda: gates.NOW[0].replace(tzinfo=__import__('datetime').timezone.utc)
ownership.zone = lambda: __import__('datetime').timezone.utc


class Row(Bag):
    pass


class Account:
    """A User document over the stored row, saved through the registered hooks."""
    doctype = 'User'

    def __init__(self, world, name, row=None):
        self.world, self.name, self.flags = world, name, Bag()
        stored = row if row is not None else world.rows('User')[name]
        self.data = {k: v for k, v in stored.items() if k not in ('roles', 'role_profiles')}
        self.data['roles'] = [Row(role=r) for r in stored.get('roles', ())]
        self.data['role_profiles'] = [Row(role_profile=p) for p in stored.get('role_profiles', ())]

    def get(self, field, default=None):
        return self.data.get(field, default)

    def set(self, field, value):
        self.data[field] = value

    def append(self, field, row):
        self.data.setdefault(field, []).append(Row(row))

    def is_new(self):
        return self.name not in self.world.rows('User')

    def get_doc_before_save(self):
        return None if self.is_new() else Account(self.world, self.name)

    def __getattr__(self, field):
        if field in TEXT_FIELDS:
            return self.data.get(field)
        raise AttributeError(field)

    def __setattr__(self, field, value):
        if field in TEXT_FIELDS:
            self.data[field] = value
        else:
            object.__setattr__(self, field, value)

    def save(self, **_):
        for profile in self.data['role_profiles']:   # as Frappe: a profile sets the account's roles at every save
            self.data['roles'] = [Row(role=r) for r in self.world.profiles[profile.role_profile]]
        self.world.event('User', 'validate', self)
        self.world.write('User', self.name, dict({k: v for k, v in self.data.items() if k not in ('roles', 'role_profiles')},
                                                 roles=[r.role for r in self.data['roles']],
                                                 role_profiles=[r.role_profile for r in self.data['role_profiles']]))
        self.world.event('User', 'on_update', self)

    def delete(self):
        self.world.event('User', 'on_trash', self)
        self.world.write('User', self.name, None)
        self.world.event('User', 'after_delete', self)


class World:
    """The stored rows and the transactions."""

    def __init__(self):
        self.committed = {'User': {}, 'Owner Record': {}, 'Employee': {}, 'Field Face Enrolment': {},
                          'Email Domain': {}, 'Email Account': {}}
        self.lock, self.local, self.guard = threading.Lock(), threading.local(), threading.RLock()
        self.profiles, self.notices, self.logs, self.alerts, self.mails = {}, [], [], [], []
        self.locked = 0
        self.at_lock = lambda: None

    # ---------- a transaction ----------
    def tx(self):
        if not hasattr(self.local, 'snapshot'):
            with self.guard:
                self.local.snapshot = copy.deepcopy(self.committed)
            self.local.writes, self.local.holds, self.local.after = {}, False, []
        return self.local

    def rows(self, doctype):
        tx = self.tx()
        rows = dict(tx.snapshot.get(doctype, {}))
        rows.update({n: r for (d, n), r in tx.writes.items() if d == doctype})
        return {n: r for n, r in rows.items() if r is not None}

    def write(self, doctype, name, row):
        self.tx().writes[(doctype, name)] = copy.deepcopy(row)

    def _end(self):
        tx = self.tx()
        after, holds = tx.after, tx.holds
        for name in ('snapshot', 'writes', 'holds', 'after'):
            delattr(self.local, name)
        if holds:
            self.lock.release()
        ownership.forget()
        return after

    def commit(self):
        with self.guard:
            for (doctype, name), row in self.tx().writes.items():
                if row is None:
                    self.committed[doctype].pop(name, None)
                else:
                    self.committed.setdefault(doctype, {})[name] = row
        for call in self._end():
            call()

    def rollback(self, save_point=None):
        self._end()

    def newest(self, doctype, name):
        """What a locking read sees: the newest committed row, or this transaction's own write."""
        own = self.tx().writes.get((doctype, name))
        with self.guard:
            return copy.deepcopy(own or self.committed.get(doctype, {}).get(name))

    # ---------- Frappe's calls ----------
    def sql(self, query, values=None, **_):
        assert 'tabOwner Record' in query, query
        if 'FOR UPDATE' in query and not self.tx().holds:
            self.at_lock()
            self.lock.acquire()
            self.tx().holds = True
            self.locked += 1
        row = self.newest('Owner Record', values[0])
        return [[row['sealed']]] if row else []

    def get_value(self, doctype, filters, field='name', as_dict=False, for_update=False, **_):
        if doctype == 'User' and isinstance(filters, dict) and set(filters) == {'name'}:
            return next((u for u in self.rows('User') if u.casefold() == str(filters['name']).casefold()), None)
        rows = self.rows(doctype)
        if isinstance(filters, dict):
            found = [dict(r, name=n) for n, r in rows.items() if all(r.get(k) == v for k, v in filters.items())]
            row = found[0] if found else None
        else:
            row = self.newest(doctype, filters) if for_update else rows.get(filters)
        if row is None:
            return None
        if isinstance(field, (list, tuple)):
            return Row({f: row.get(f) for f in field})
        return row.get(field)

    def set_value(self, doctype, name, field, value, **_):
        self.write(doctype, name, dict(self.rows(doctype).get(name) or {}, **{field: value}))

    def get_all(self, doctype, filters=None, fields=None, pluck=None, **_):
        filters = filters or {}
        if doctype == 'Has Role':
            pairs = [(u, 'User', r) for u, d in self.rows('User').items() for r in d['roles']] + [
                (p, 'Role Profile', r) for p, roles in self.profiles.items() for r in roles]
            rows = [Row(parent=p, parenttype=t, role=r) for p, t, r in pairs]
        elif doctype == 'User Role Profile':
            rows = [Row(parent=u, parenttype='User', role_profile=p) for u, d in self.rows('User').items()
                    for p in d.get('role_profiles', ())]
        elif doctype in ('DocPerm', 'Custom DocPerm'):
            rows = [Row(role=r, write=1, create=1, parent='User', if_owner=0) for r in ('System Manager', 'User Maker')] \
                if doctype == 'DocPerm' else []
            return rows
        else:
            rows = [Row(r, name=n) for n, r in self.rows(doctype).items()]
        rows = [r for r in rows if all(isinstance(v, list) or r.get(k) == v for k, v in filters.items())]
        return [r.get(pluck) for r in rows] if pluck else rows

    def get_doc(self, *args, **_):
        if isinstance(args[0], dict):
            row = args[0]
            keep = {'Notification Log': lambda: self.notices.append((row['for_user'], row['subject'])),
                    'Activity Log': lambda: self.logs.append(row)}.get(row['doctype'], lambda: self.write(
                        row['doctype'], row['name'], {k: v for k, v in row.items() if k not in ('doctype', '__newname')}))
            return types.SimpleNamespace(insert=lambda **_: keep(), flags=Bag())
        assert args[0] == 'User', args
        return Account(self, args[1])

    def event(self, doctype, event, doc, **more):
        """The registered hooks of one event, as Frappe calls them: `handler(doc, method, ...)`."""
        handler = owner_hooks.doc_events.get(doctype, {}).get(event)
        if handler:
            module, name = handler.rsplit('.', 1)
            getattr(importlib.import_module(module), name)(doc, event, **more)

    def exists(self, doctype, filters=None):
        if doctype == 'DocType':
            return True
        return filters in self.rows(doctype) if isinstance(filters, str) else False


class Each:
    """An object whose attributes belong to the thread that set them, as Frappe's `local`, `session` and `flags`."""

    def __init__(self, **values):
        object.__setattr__(self, '_kept', threading.local())
        object.__setattr__(self, '_first', values)

    def _values(self):
        if not hasattr(self._kept, 'values'):
            self._kept.values = dict(self._first)
        return self._kept.values

    def __getattr__(self, name):
        if name in ('get', '__iter__'):
            return self._values().get
        values = self._values()
        if name in values:
            return values[name]
        raise AttributeError(name)

    def __setattr__(self, name, value):
        self._values()[name] = value

    def __delattr__(self, name):
        del self._values()[name]


class OwnerSite(gates.Site):
    def setUp(self):
        super().setUp()
        self.world = w = World()
        for user, roles in ((A, ['System Manager']), (B, ['System Manager']), (C, ['System Manager']), (OWNER, ['Employee']),
                            (PERSON, ['Employee'])):
            w.committed['User'][user] = {'enabled': 1, 'user_type': 'System User', 'email': user, 'roles': roles,
                                         'role_profiles': [], 'full_name': user.split('@')[0].title()}
            w.committed['Employee'][f'EMP-{user}'] = {'user_id': user, 'status': 'Active', 'employee_name': 'x'}
        self.enrolled = {A, B, C, OWNER, PERSON}
        self.signatures, self.mails = [], w.mails
        db = types.SimpleNamespace(
            sql=w.sql, get_value=w.get_value, set_value=w.set_value, exists=w.exists, commit=w.commit, rollback=w.rollback,
            after_commit=types.SimpleNamespace(add=lambda call: w.tx().after.append(call)), is_table_missing=lambda e: False)
        fake.local = Each(site='site1', response={}, request=None, request_ip='203.0.113.7', headers={})
        fake.flags = Bag()
        for patch in (
                mock.patch.object(fake, 'db', db),
                mock.patch.object(fake, 'get_doc', w.get_doc),
                mock.patch.object(fake, 'get_all', w.get_all),
                mock.patch.object(fake, 'get_roles', create=True, side_effect=lambda user=None: list(
                    (w.rows('User').get(user or fake.session.user) or {}).get('roles', ()))),
                mock.patch.object(fake, 'sendmail', create=True, side_effect=lambda recipients, **_: None),
                mock.patch.dict(sys.modules, {'frappe.utils.password': password}),
                mock.patch.object(app_settings, 'alert', side_effect=lambda key, title, detail, state='open', severity='warning':
                                  state == 'open' and w.alerts.append((key, severity, title, detail))),
                mock.patch.object(presence, 'employee_of', side_effect=lambda user: f'EMP-{user}'),
                mock.patch.object(presence, 'require_signed_decision', side_effect=lambda *a: self.signatures.append(
                    fake.session.user)),
                mock.patch.object(mobile, 'token_binding_now', side_effect=lambda: getattr(fake.local, 'app', None)),
                mock.patch.object(signin_service, 'phone_public_key', side_effect=self.key),
                mock.patch.object(signin_service, 'end_other_sessions', side_effect=lambda u, r: self.calls.append(('end_other', u))),
                mock.patch.object(phone_signout, 'end_everything', return_value=True),
                mock.patch.object(admin_tools, '_send_token_left', return_value=False),
                mock.patch.object(owner_rules, 'is_common', side_effect=lambda text, names=(): 'password' in text.lower()),
                mock.patch.object(owner_rules, 'SCRYPT', {'n': 2 ** 4, 'r': 8, 'p': 1}),
                mock.patch.object(owner_recovery, '_send', side_effect=lambda *mail: self.mails.append(mail) or True)):
            patch.start()
            self.addCleanup(patch.stop)
        # is_common is a default argument of password_problem, bound when the module was read
        patch = mock.patch.object(owner_rules.password_problem, '__defaults__', ((), owner_rules.is_common))
        patch.start()
        self.addCleanup(patch.stop)
        with self.on_server():
            ownership.setup()
            w.commit()

    def key(self, user):
        if user not in self.enrolled:
            raise signin_service.Unavailable('The sign-in service gives no single phone key for this person.')
        return {'spki': 'x'}

    @contextlib.contextmanager
    def on_server(self):
        before = getattr(fake.local, 'request', None)
        fake.local.request = None
        try:
            yield
        finally:
            fake.local.request = before

    def act(self, user, claim='phone', app=True):
        """This person's next request: a new transaction, signed in as they are."""
        self.world.rollback()
        for name in ('p398_authority', 'p398_power_roles', 'p398_wizard'):
            if hasattr(fake.local, name):
                delattr(fake.local, name)
        self.sign_in(claim, user=user, sid=f'{claim}-{user}')
        fake.local.app = gates._Row(device=claim) if app else None
        fake.local.response = {}

    def done(self, user, call, *args, **kwargs):
        """The call as this person, committed."""
        self.act(user)
        answer = call(*args, **kwargs)
        self.world.commit()
        return answer

    def code(self, call, *args, **kwargs):
        """The refusal code of a call that must be refused; what it wrote is undone."""
        fake.local.response = {}
        with self.assertRaises(Exception) as caught:
            call(*args, **kwargs)
        self.world.rollback()
        return fake.local.response.get('code') or repr(caught.exception)

    def state(self):
        self.world.rollback()
        return ownership.read()

    def make_owner(self, user=OWNER, by=A):
        self.done(by, ownership.name_owner, user)
        self.done(user, ownership.confirm, PASSWORD)

    def roles(self, user):
        self.world.rollback()
        return self.world.rows('User')[user]['roles']


__all__ = ['A', 'B', 'C', 'OWNER', 'PERSON', 'PASSWORD', 'Account', 'OwnerSite', 'Row', 'World', 'Each', 'access',
           'administrators', 'admin_tools', 'fake', 'gates', 'owner_hooks', 'owner_recovery', 'owner_rules', 'ownership',
           'presence', 'send_token', 'signin_service']
