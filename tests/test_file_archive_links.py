"""The archive for old files (P397) with the real side of the file requests, `file_links/old_files.py`, in place of the
stand-in of test_file_archive.py: the same small Frappe, stores and engine, and real files in the site's private folder.

These checks fail if the two sides do not fit: a file must go and come back whole; one that is damaged or has disappeared
must be made whole from the copies; copies must find their files after the database was put back; and a step that is cut
off at any point, on either way, must end well at the next try.
"""
import sys
import unittest
from collections.abc import MutableMapping
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_file_archive as t  # noqa: E402

frappe = t.frappe
frappe.utils = t.utils
t.utils.get_url = lambda: 'https://erp.example.com'
KEPT = 'Kept Mail File'


class Stored(t.Row):
    """A record as frappe.get_doc(doctype, name) gives it."""
    def __init__(self, values):
        super().__init__(values)
        object.__setattr__(self, 'flags', t.types.SimpleNamespace())

    def __setattr__(self, key, value):
        self[key] = value

    def save(self, ignore_permissions=False):
        frappe.db.table(KEPT)[self['name']].update(self)


def get_doc(first, name=None, for_update=False):
    return Stored(dict(frappe.db.table(first)[name])) if name else t.Doc(first)


frappe.get_doc = get_doc
real_all = t.get_all
frappe.get_all = lambda doctype, limit=None, **k: real_all(doctype, **{**k, **({'limit_page_length': limit} if limit else {})})
from erpnext_drive_integrations.file_links import kept_files, old_files, who_opens  # noqa: E402
import erpnext_drive_integrations.file_links as package  # noqa: E402

# `kept_files` needs the site's key, for an address of one person.
package.service = sys.modules['erpnext_drive_integrations.file_links.service'] = t.types.SimpleNamespace(
    secret=lambda: 'the site key')


class Bytes(MutableMapping):
    """The files in the site's private folder."""
    def path(self, item):
        return Path(kept_files.place(item, '.file', make=True))

    def __getitem__(self, item):
        try:
            return self.path(item).read_bytes()
        except FileNotFoundError:
            raise KeyError(item) from None

    def __setitem__(self, item, value):
        self.path(item).write_bytes(value)

    def __delitem__(self, item):
        self.path(item).unlink()

    def __iter__(self):
        folder = Path(frappe.get_site_path('private', 'file_requests'))
        return iter(sorted(p.name[:-5] for p in folder.glob('*.file')) if folder.is_dir() else [])

    def __len__(self):
        return len(list(iter(self)))


def cut_plain(real):
    def run(*args):
        t.point('before remove')
        real(*args)
        t.point('after remove')
    return run


class RealFileRequests(t.Case):
    TEXT = t.content('back', 2500)

    def setUp(self):
        super().setUp()
        self.files = old_files      # the real module
        self.bytes = Bytes()
        self.patch(kept_files, 'colleague', lambda user: True)
        # Who has the file's mailbox is tried in test_mail_files_boxes; here everybody has it.
        self.patch(who_opens, 'may_open', lambda *args: None)
        self.add('file-1', self.TEXT)
        self.start()

    def add(self, item, content):
        frappe.db.table(KEPT)[item] = t.Row(name=item, file_name='Plan.pdf', sha256=t.hashlib.sha256(content).hexdigest(),
                                            size=len(content), received_at=t.NOW[0] - timedelta(days=1200), in_archive=0,
                                            request='request-1')
        # Who asks has opened it before: the archive speaks to nobody else.
        frappe.db.table('File Request Event')[item] = t.Row(
            name=item, request='request-1', kind='Opened', by='ravi@example.com', sha256=frappe.db.table(KEPT)[item]['sha256'])
        self.bytes[item] = content
        frappe.db.commit()

    def mark(self):
        return frappe.db.table(KEPT)['file-1']['in_archive']

    def test_there_and_back_damaged_and_disappeared(self):
        self.assertEqual(t.service.work().moved, 1)
        self.assertEqual((list(self.bytes), self.mark()), ([], 1))
        self.assertEqual(old_files.look('file-1'), {'here': False, 'name': 'Plan.pdf', 'sha256': t.hashlib.sha256(self.TEXT).hexdigest()})
        self.assertEqual(self.bring('file-1', user='admin@example.com')['code'], 'not_found', 'only knows the name')
        self.bring('file-1')
        self.assertEqual(t.service.work().returned, 1)
        self.assertEqual((self.bytes['file-1'], self.mark()), (self.TEXT, 0))
        arrived = t.api.news()['news'][0]['open']
        self.assertRegex(arrived, r'^/received-file\?id=file-1_[0-9a-f]{64}$')
        self.assertEqual(kept_files.find(arrived.partition('=')[2], 'ravi@example.com')[0]['name'], 'file-1')
        self.assertEqual(kept_files.find(arrived.partition('=')[2], 'admin@example.com'), (None, 'file_not_found'))
        # damaged while it was here
        self.bytes['file-1'] = b'X' + self.TEXT[1:]
        t.NOW[0] += timedelta(days=31)
        report = t.service.work()
        self.assertEqual(([c for _, c in report.damaged], self.bytes['file-1'], len(self.copies('a'))), (['damaged_here'], self.TEXT, 1))
        t.NOW[0] += timedelta(days=1)
        self.assertEqual(t.service.work().moved, 1)
        # back, and it disappears
        self.bring('file-1'), t.service.work()
        del self.bytes['file-1']
        self.assertEqual(self.bring('file-1')['state'], 'asked')
        self.assertEqual(t.service.work().returned, 1)
        self.assertEqual(self.bytes['file-1'], self.TEXT)

    def test_damaged_before_its_first_move(self):
        self.bytes['file-1'] = b'X' + self.TEXT[1:]
        self.assertEqual([c for _, c in t.service.work().damaged], ['damaged_here'])
        self.assertEqual((list(self.bytes), self.mark()), (['file-1'], 0))

    def test_after_the_database_was_put_back(self):
        t.service.work()
        frappe.db.table(t.rules.ENTRY).clear()
        frappe.db.table(KEPT)['file-1']['in_archive'] = 0
        t.service.work()
        self.assertEqual(t.found.copies(adopt=True)['adopted'], 1)
        self.assertEqual(self.mark(), 1)
        self.bring('file-1'), t.service.work()
        self.assertEqual((self.bytes['file-1'], self.mark()), (self.TEXT, 0))

    def test_cut_off_at_every_step(self):
        for back in (False, True):
            number, done = 1, False
            while not done:
                self.setUp()
                if back:
                    t.service.work(), self.bring('file-1')
                t.POINTS.update(at=number, count=0, names=[])
                with t.mock.patch.multiple(t.stores.FolderStore, put=t.cut_method(t.stores.FolderStore.put)), \
                        t.mock.patch.object(kept_files, 'remove', cut_plain(kept_files.remove)):
                    try:
                        t.service.work()
                        done = True
                    except t.Cut:
                        pass
                t.POINTS['at'] = None
                frappe.db.rollback()
                with self.subTest(cut=number, back=back):
                    t.NOW[0] += timedelta(days=1)
                    t.service.work(), t.service.work()
                    if back:
                        self.assertEqual((dict(self.bytes), self.mark()), ({'file-1': self.TEXT}, 0))
                    else:
                        self.assertEqual((list(self.bytes), self.mark(), len(self.copies('a')), len(self.copies('b'))), ([], 1, 1, 1))
                number += 1
            self.assertGreater(number, 10)      # it was really cut off at every step


if __name__ == '__main__':
    unittest.main()
