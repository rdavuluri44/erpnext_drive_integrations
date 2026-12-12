"""The photo of a waiting face capture for its project manager (P217, S10; owner's answers O10 and O11 on #225): the
real `custom_hr.face_queue.photo` and `resolve`, a small fake frappe and stand-ins for the modules around them.

These checks fail if the photo reaches anyone but the site's project manager on the key phone while the capture waits
and approving on the phone is on, if it is sent with a file address or allowed to be cached, if a view is not marked
and written down, or if a project manager can approve a capture whose photo they have not opened."""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class Bag(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


fake = types.ModuleType('frappe')
for _name in ('ValidationError', 'PermissionError', 'DoesNotExistError'):
    setattr(fake, _name, type(_name, (Exception,), {}))
fake._ = lambda text: text
fake.local = types.SimpleNamespace(response={})
fake.session = Bag(user='pm@x')
fake.flags = Bag()


def throw(message, exc=None):
    raise (exc or fake.ValidationError)(message)


fake.throw = throw
utils = types.ModuleType('frappe.utils')
utils.add_days = lambda date, days: date
utils.cint = int
utils.now_datetime = lambda: 'now'

PKG = 'erpnext_drive_integrations.custom_hr.'
# admin_tools (the key phone's rule) is the real one, over the presence stand-in's `request_device`.
stubs = {name: types.ModuleType(PKG + name) for name in ('domain', 'service', 'access', 'teams', 'presence')}
stubs['access'].refuse_project_manager = stubs['access'].require_site = stubs['access'].site_access = None
stubs['access'].supervised_users = None
stubs['access'].require_user = lambda: fake.session.user
# The answer object, as werkzeug's (not installed where these tests run): the body, its type and its headers.
wrappers = types.ModuleType('werkzeug.wrappers')


class Response:
    def __init__(self, body, status=200, mimetype=None):
        self.body, self.status, self.mimetype, self.headers = body, status, mimetype, {}

    def get_data(self):
        return self.body


wrappers.Response = Response
sys.modules.update({'frappe': fake, 'frappe.utils': utils, 'werkzeug': types.ModuleType('werkzeug'),
                    'werkzeug.wrappers': wrappers, **{PKG + k: v for k, v in stubs.items()}})
# face_service is heavy (the face engine); only its refuse is used here, kept exactly as it is.
face_service = types.ModuleType(PKG + 'face_service')


def refuse(message, code, exc=None):
    fake.local.response['code'] = code
    throw(message, exc)


face_service.refuse = refuse
sys.modules[PKG + 'face_service'] = face_service

stubs['presence'].refuse = lambda message, code, exc=None: refuse(message, code, exc or fake.PermissionError)
fake.clear_messages = lambda: None
from erpnext_drive_integrations.custom_hr import admin_tools, app_settings, face_queue  # noqa: E402

JPEG = b'\xff\xd8\xff\xe0' + b'jpeg'


class Refused(Exception):
    pass


class Site:
    """The capture, its file, the comments, the cache and the queued jobs."""

    def __init__(self):
        self.capture = Bag(name='FFC-1', site='S1', state='Needs review', captured_by='sup@x', photo='/private/f.jpg',
                           candidates='[]', suggested_employee='EMP-9')
        self.content = JPEG
        self.file = Bag(is_private=1, get_content=lambda: self.content)
        self.comments, self.jobs, self.cache = [], [], {}
        self.device, self.approve, self.pms = 'phone', 'yes', {'pm@x'}


class PhotoForTheProjectManager(unittest.TestCase):
    def setUp(self):
        site = self.site = Site()
        fake.local.response = {}
        fake.session.user = 'pm@x'
        cache = types.SimpleNamespace(get_value=site.cache.get,
                                      set_value=lambda key, value, expires_in_sec=None: site.cache.__setitem__(key,
                                                                                                                value))
        fake.cache = lambda: cache
        fake.enqueue = lambda method, **kwargs: site.jobs.append((method, kwargs))
        fake.get_doc = lambda doctype, name=None: site.capture
        fake.db = types.SimpleNamespace(
            exists=lambda doctype, what: (what == 'FFC-1' if doctype == face_queue.QUEUE else
                                          any(all(c.get(k) == v for k, v in what.items()) for c in site.comments)),
            get_value=lambda *a, **k: None)

        stubs['presence'].request_device = lambda: site.device
        stubs['teams'].is_project_manager = lambda s, user: s == 'S1' and user in site.pms
        stubs['presence'].setting = lambda key: site.approve
        stubs['presence'].applies = lambda: True
        stubs['presence'].guard = lambda action: None
        stubs['presence'].decides = lambda doctype, name: None
        for patch in (mock.patch.object(face_queue, 'photo_content',
                                        lambda doc: site.file.get_content() if doc.photo else None),
                      mock.patch.dict(app_settings.BY_KEY, {'face_approve_on_phone': object()})):
            patch.start()
            self.addCleanup(patch.stop)

    def refused(self, fn, *args):
        fake.local.response = {}
        with self.assertRaises(Exception):
            fn(*args)
        return fake.local.response.get('code')

    def test_the_project_manager_gets_the_photo_streamed_and_never_cached(self):
        answer = face_queue.photo('FFC-1')
        self.assertEqual(answer.get_data(), JPEG)
        self.assertEqual(answer.mimetype, 'image/jpeg')
        self.assertEqual(answer.headers['Cache-Control'], 'no-store, private')
        self.assertEqual(answer.headers['X-Content-Type-Options'], 'nosniff')
        self.assertTrue(answer.headers['Content-Disposition'].startswith('inline'))
        (method, kwargs), = self.site.jobs
        self.assertTrue(method.endswith('face_queue.record_photo_view'))
        self.assertEqual((kwargs['name'], kwargs['viewer'], kwargs['enqueue_after_commit']), ('FFC-1', 'pm@x', False))
        self.assertTrue(face_queue.photo_seen('FFC-1', 'pm@x'))
        self.assertFalse(face_queue.photo_seen('FFC-1', 'other@x'), 'the mark is per person')

    def test_everyone_else_is_refused(self):
        for device in ('tablet', 'qr', 'apple', None):  # the real key-phone rule (admin_tools.require_phone)
            self.site.device = device
            self.assertEqual(self.refused(face_queue.photo, 'FFC-1'), 'phone_only', device)
        self.site.device = 'phone'
        self.site.approve = 'no'
        self.assertEqual(self.refused(face_queue.photo, 'FFC-1'), 'approve_off')
        self.site.approve = 'yes'
        self.assertEqual(self.refused(face_queue.photo, 'FFC-404'), 'not_allowed')
        self.assertEqual(self.refused(face_queue.photo, None), 'not_allowed')
        fake.session.user = 'hr@x'  # not the site's project manager
        self.assertEqual(self.refused(face_queue.photo, 'FFC-1'), 'not_allowed')
        fake.session.user = 'sup@x'
        self.site.pms.add('sup@x')  # a project manager who took the capture
        self.assertEqual(self.refused(face_queue.photo, 'FFC-1'), 'not_allowed')
        fake.session.user = 'pm@x'
        for state in ('Resolved', 'Rejected', 'Matched'):
            self.site.capture.state = state
            self.assertEqual(self.refused(face_queue.photo, 'FFC-1'), 'not_allowed', state)
        self.site.capture.state = 'Needs review'
        self.site.capture.photo = None
        self.assertEqual(self.refused(face_queue.photo, 'FFC-1'), 'no_photo')
        self.assertEqual((self.site.jobs, self.site.cache), ([], {}), 'nothing marked for a refused view')

    def test_without_the_approve_on_phone_setting_approving_stays_off(self):
        # Before S1 (`face_approve_on_phone`) is on the site, the stricter choice.
        with mock.patch.dict(app_settings.BY_KEY):
            app_settings.BY_KEY.pop('face_approve_on_phone', None)
            self.assertEqual(self.refused(face_queue.photo, 'FFC-1'), 'approve_off')

    def test_a_view_is_written_as_a_comment_that_also_counts_as_seen(self):
        inserted = []
        fake.get_doc = lambda value, name=None: types.SimpleNamespace(
            insert=lambda ignore_permissions=False: inserted.append(value) or self.site.comments.append(value))
        access_log = types.ModuleType('frappe.core.doctype.access_log.access_log')
        logged = []
        access_log.make_access_log = lambda **kwargs: logged.append(kwargs)
        with mock.patch.dict(sys.modules, {'frappe.core': types.ModuleType('frappe.core'),
                                           'frappe.core.doctype': types.ModuleType('frappe.core.doctype'),
                                           'frappe.core.doctype.access_log': types.ModuleType('x'),
                                           'frappe.core.doctype.access_log.access_log': access_log}):
            face_queue.record_photo_view('FFC-1', 'pm@x')
        (comment,) = inserted
        self.assertEqual((comment['reference_name'], comment['comment_email']), ('FFC-1', 'pm@x'))
        self.assertEqual(logged[0]['document'], 'FFC-1')
        self.assertTrue(face_queue.photo_seen('FFC-1', 'pm@x'), 'the comment counts after the cache was emptied')
        self.assertFalse(face_queue.photo_seen('FFC-1', 'other@x'))

    def test_approving_needs_the_photo_opened_first_O10(self):
        decided = []
        with mock.patch.object(face_queue, '_decide', lambda name, user: self.site.capture), \
                mock.patch.object(face_queue, '_record', lambda *a, **k: decided.append(a) or 'FAE-1'), \
                mock.patch.object(face_queue, '_drop_photo', lambda doc: None), \
                mock.patch.object(face_queue, '_save', lambda doc: doc):
            self.assertEqual(self.refused(face_queue.resolve, 'FFC-1'), 'photo_not_seen')
            self.assertEqual(decided, [])
            face_queue.photo('FFC-1')
            out = face_queue.resolve('FFC-1')
        self.assertEqual((out['state'], out['employee']), ('Resolved', 'EMP-9'))
        self.assertEqual(len(decided), 1)

    def test_the_photo_is_sent_as_what_it_is_S9(self):
        for content, kind in ((b'\x89PNG\r\n\x1a\n' + b'x' * 8, 'image/png'),
                              (b'RIFF\x10\x00\x00\x00WEBPVP8 ', 'image/webp'), (JPEG, 'image/jpeg')):
            self.site.content = content
            answer = face_queue.photo('FFC-1')
            self.assertEqual(answer.mimetype, kind)
            self.assertEqual(answer.headers['X-Content-Type-Options'], 'nosniff')
        for content in (b'<html><script>', b'GIF89a......', b''):
            self.site.content = content
            self.assertEqual(self.refused(face_queue.photo, 'FFC-1'), 'no_photo', content)

    def test_while_approving_on_the_phone_is_off_approving_does_not_ask_for_the_photo_M3(self):
        # Merged before S1 (no `face_approve_on_phone` on the site), approvals work as before.
        with mock.patch.object(face_queue, '_decide', lambda name, user: self.site.capture), \
                mock.patch.object(face_queue, '_record', lambda *a, **k: 'FAE-1'), \
                mock.patch.object(face_queue, '_drop_photo', lambda doc: None), \
                mock.patch.object(face_queue, '_save', lambda doc: doc), mock.patch.dict(app_settings.BY_KEY):
            app_settings.BY_KEY.pop('face_approve_on_phone', None)
            self.assertEqual(face_queue.resolve('FFC-1')['state'], 'Resolved')

    def test_the_photo_is_never_a_file_anyone_opens_B2(self):
        for user in ('pm@x', 'admin@x', 'hr@x'):
            for kind in ('read', 'write', None):
                self.assertIs(face_queue.file_permission(Bag(attached_to_doctype='Field Face Capture'), kind, user),
                              False)
        # Any other file is not refused here: Frappe 16 takes None from a has_permission hook as a refusal.
        self.assertIs(face_queue.file_permission(Bag(attached_to_doctype='Field Attendance Entry'), 'read', 'x'), True)
        self.assertIs(face_queue.file_permission({'attached_to_doctype': None}, 'read', 'x'), True)
        # Registered beside the sign-up photo's rule, both kept (Frappe asks each File rule in turn).
        source = (ROOT / 'erpnext_drive_integrations/hooks.py').read_text(encoding='utf-8')
        rule = source[source.index('has_permission["File"] ='):].split('\n\n', 1)[0]
        for name in ('phone_app.signup.file_permission', 'custom_hr.face_queue.file_permission'):
            self.assertIn(name, rule)
        self.assertNotIn('has_permission.setdefault("File"', source)
        # Over REST and the Desk the address is not read: its field is at a level no role reads.
        import json
        definition = json.loads((ROOT / 'erpnext_drive_integrations/custom_hr/doctype/field_face_capture/'
                                         'field_face_capture.json').read_text(encoding='utf-8'))
        photo = next(f for f in definition['fields'] if f['fieldname'] == 'photo')
        self.assertEqual(photo.get('permlevel'), 1)
        self.assertFalse([p for p in definition['permissions'] if p.get('permlevel', 0) >= 1])

    def test_the_photograph_is_kept_outside_frappes_files_under_a_random_name_B2(self):
        import os
        import tempfile
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        fake.get_site_path = lambda *parts: os.path.join(folder.name, *parts)

        class Callbacks(list):
            add = list.append

            def run(self):
                while self:
                    self.pop(0)()
        fake.db.after_rollback, fake.db.after_commit = Callbacks(), Callbacks()
        mock.patch.stopall()  # the real store, not the stand-in of setUp
        mock.patch.dict(app_settings.BY_KEY, {'face_approve_on_phone': object()}).start()
        self.addCleanup(mock.patch.stopall)
        one, two = face_queue.store_photo(JPEG), face_queue.store_photo(b'\x89PNG\r\n\x1a\n' + b'p' * 8)
        self.assertRegex(one, r'^fq-[0-9a-f]{32}\.jpg$')
        self.assertRegex(two, r'^fq-[0-9a-f]{32}\.png$')
        self.assertNotEqual(one[:-4], two[:-4])
        path = face_queue.photo_path(one)
        self.assertEqual(os.path.dirname(path), os.path.join(folder.name, 'private', 'face-queue'),
                         'not under private/files, which Frappe serves')
        self.assertNotIn(os.path.join('private', 'files'), path)
        if os.name == 'posix':
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        for bad in ('../../site_config.json', '/private/files/face-FFC-1.jpg', 'fq-1234.jpg', None, 'fq-' + 'a' * 32):
            self.assertIsNone(face_queue.photo_path(bad), bad)
        self.assertEqual(face_queue.photo_content(Bag(photo=one)), JPEG)
        self.assertIsNone(face_queue.photo_content(Bag(photo='/private/files/face-FFC-1.jpg')))
        # A rolled-back transaction leaves no photograph behind.
        fake.db.after_rollback.run()
        self.assertFalse(os.path.exists(path))
        # Dropped: the file goes once the removal is committed, and only when no capture still names it.
        key = face_queue.store_photo(JPEG)
        fake.get_all = lambda *a, **k: []
        names = {'FFC-2': key}
        fake.db.exists = lambda doctype, what: doctype == face_queue.QUEUE and what.get('photo') in names.values()
        doc = Bag(name='FFC-2', photo=key)
        face_queue._drop_photo(doc)
        self.assertIsNone(doc.photo)
        self.assertTrue(os.path.exists(face_queue.photo_path(key)), 'not before the commit')
        fake.db.after_commit.run()
        self.assertTrue(os.path.exists(face_queue.photo_path(key)), 'a capture still names it (a rolled-back drop)')
        names.clear()
        face_queue._drop_photo(Bag(name='FFC-2', photo=key))
        fake.db.after_commit.run()
        self.assertFalse(os.path.exists(face_queue.photo_path(key)))
        # A worker stopped between the write and its commit (no rollback ran): the daily purge removes the orphan once
        # it is a day old, never a newer one or one a capture names.
        import datetime
        orphan, fresh, named = face_queue.store_photo(JPEG), face_queue.store_photo(JPEG), face_queue.store_photo(JPEG)
        names['FFC-3'] = named
        day_ago = datetime.datetime.now().timestamp() - 25 * 3600
        for stored in (orphan, named):
            os.utime(face_queue.photo_path(stored), (day_ago, day_ago))
        open(os.path.join(os.path.dirname(face_queue.photo_path(orphan)), 'notes.txt'), 'w').close()
        with mock.patch.object(face_queue, 'now_datetime', datetime.datetime.now):
            self.assertEqual(face_queue.remove_orphans(), 1)
        self.assertEqual([os.path.exists(face_queue.photo_path(k)) for k in (orphan, fresh, named)], [False, True, True])

    def test_the_patch_moves_older_photographs_out_of_frappes_files(self):
        # Third review, 6: the real loop. Every copy is stored and committed before any File is deleted (Frappe deletes
        # a File's data at once), so a stop between the two steps loses no photograph.
        from erpnext_drive_integrations.custom_hr.patches import face_queue_photos_private as patch
        events, stored = [], {}
        rows = [('FFC-1', '/private/files/face-FFC-1.jpg'), ('FFC-2', 'fq-' + 'a' * 32 + '.jpg'),
                ('FFC-3', '/private/files/face-FFC-3.jpg')]
        files = {'FILE-1': 'FFC-1', 'FILE-3': 'FFC-3'}

        class File(Bag):
            def delete(self, ignore_permissions=False):
                events.append(('delete', self.name))
                if self.name == 'FILE-3' and self.stop:
                    raise RuntimeError('the worker stopped')
                files.pop(self.name)

        state = Bag(stop=True)

        def get_doc(doctype, name):
            if doctype == 'File':
                return File(name=name, stop=state.stop, get_content=lambda: JPEG, flags=Bag())
            return Bag(name=name)

        def get_all(doctype, filters=None, pluck=None, **_):
            wanted = filters.get('attached_to_name')
            return sorted(n for n, owner in files.items() if wanted in (None, owner))

        db = types.SimpleNamespace(
            sql=lambda query: [(n, stored.get(n, p)) for n, p in rows],
            set_value=lambda doctype, name, field, value, update_modified=True: stored.__setitem__(name, value) or
            events.append(('set', name)),
            commit=lambda: events.append(('commit',)),
            delete=lambda doctype, filters: events.append(('delete', doctype)))
        with mock.patch.object(face_queue, 'store_photo', side_effect=lambda content: events.append(('store',)) or
                               'fq-' + str(len(events)).rjust(32, '0') + '.jpg'), \
                mock.patch.object(patch, 'frappe', types.SimpleNamespace(get_doc=get_doc, get_all=get_all, db=db,
                                                                       log_error=lambda **k: None)), \
                mock.patch.object(face_queue, 'frappe', types.SimpleNamespace(get_all=get_all,
                                                                            get_site_path=lambda *p: '/'.join(p))):
            with self.assertRaises(RuntimeError):
                patch.execute()
            first_delete = events.index(('delete', 'FILE-1'))
            self.assertIn(('commit',), events[:first_delete], 'the copies are committed before a File goes')
            self.assertEqual(sorted(stored), ['FFC-1', 'FFC-3'], 'the moved capture is skipped')
            self.assertTrue(all(face_queue.photo_path(k) for k in stored.values()))
            events.clear()
            state.stop = False
            patch.execute()  # the next run: nothing to copy again, the rest is deleted
            self.assertNotIn(('store',), events)
            self.assertEqual((files, events[-2:]), ({}, [('delete', 'Comment'), ('commit',)]))
        patches = (ROOT / 'erpnext_drive_integrations/patches.txt').read_text(encoding='utf-8')
        self.assertIn('erpnext_drive_integrations.custom_hr.patches.face_queue_photos_private', patches)
        import json
        definition = json.loads((ROOT / 'erpnext_drive_integrations/custom_hr/doctype/field_face_capture/'
                                         'field_face_capture.json').read_text(encoding='utf-8'))
        photo = next(f for f in definition['fields'] if f['fieldname'] == 'photo')
        self.assertEqual(photo['fieldtype'], 'Data', 'an Attach field would make Frappe attach a File again')

    def test_the_queue_rows_carry_no_file_address(self):
        rows = [Bag(name='FFC-1', state='Needs review', photo='/private/f.jpg', candidates='[]',
                    suggested_employee=None, modified='2026-12-02 10:00:00.120000')]
        fake.get_all = lambda *a, **k: rows
        stubs['service'].with_names = lambda r: r
        out = face_queue._rows({}, 10)
        self.assertNotIn('photo', out[0])
        self.assertTrue(out[0]['has_photo'])
        # Fifth review, 4: the revision a late resend of resolve or reject sends back.
        self.assertEqual((out[0]['version'], 'modified' in out[0]), ('2026-12-02 10:00:00.120000', False))


if __name__ == '__main__':
    unittest.main()
