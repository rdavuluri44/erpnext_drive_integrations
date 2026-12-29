"""The version of a file that was sent stays available (P182; owner, 4 and 29 December 2026): `file_links.sent_files` and
`drive_history` on the small Frappe of `test_file_links`. Drive is stood in for at `drive._call`, and answers as the pinned
oCIS did in the trial of 29 December 2026 (see `drive_history`). The run is broken off at every single call to Drive, as a
stopped server would, and goes on with the next one.
"""
import hashlib
import json
import sys
import types
import unittest
import urllib.parse
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_file_links as links  # noqa: E402

from erpnext_drive_integrations.custom_hr import request_log  # noqa: E402
from erpnext_drive_integrations.drive_store import drive  # noqa: E402
from erpnext_drive_integrations.file_links import drive_history, intake, public, rules, sent_files, service, times  # noqa: E402

base, fake = links.base, links.fake
SPACE, OTHER = 'store$space-1', 'store$space-2'
PLACE = 'Site/Plans/plan.pdf'
SENT = b'%PDF the plan as it was sent'
STORE = 'acc-1'
_save = base.Doc.save


def save(self, ignore_permissions=False):
    if self.doctype in (sent_files.SENT, sent_files.RESCUE):
        assert getattr(self.flags, 'file_links_service', False), 'changed around the service'
        self.flags.signup_service = True
    return _save(self, ignore_permissions)


class Stopped(BaseException):
    """The server stops here."""


class Node:
    count = 0

    def __init__(self, content=None):
        Node.count += 1
        self.id, self.content, self.old, self.etag = f'node-{Node.count}', content, [], f'"mark-{Node.count}"'


class Answer:
    def __init__(self, body=b'', headers=None):
        self.content, self.headers, self.status_code = body, headers or {}, 200

    def json(self):
        return json.loads(self.content)

    def iter_content(self, size):
        for start in range(0, len(self.content), 9):
            yield self.content[start:start + 9]

    def close(self):
        pass


class Drive:
    """The part of oCIS that is used."""

    def __init__(self):
        self.spaces, self.bins, self.said, self.changes = {}, {}, {}, {}
        self.calls, self.stop_at, self.after, self.down, self.early = [], None, False, False, 0
        self.viewer = set()

    def space(self, name):
        self.spaces[name], self.bins[name], self.said[name], self.changes[name] = {}, {}, [], 0

    # what a person does
    def put(self, space, path, content):
        folder = path.rpartition('/')[0]
        while folder:
            self.spaces[space].setdefault(folder, Node())
            folder = folder.rpartition('/')[0]
        node = self.spaces[space].get(path)
        if node:
            Node.count += 1
            node.old.insert(0, (f'{node.id}.REV.{Node.count}', node.content))
            node.content, node.etag = content, f'"mark-{Node.count}"'
        else:
            node = self.spaces[space][path] = Node(content)
        self.changes[space] += 1
        return f'{space}!{node.id}'

    def tree(self, space, path):
        return {p[len(path):]: n for p, n in self.spaces[space].items() if p == path or p.startswith(path + '/')}

    def move(self, space, path, to):
        for rest, node in self.tree(space, path).items():
            del self.spaces[space][path + rest]
            self.spaces[space][to + rest] = node
        self.changes[space] += 1

    def delete(self, space, path, who=('ravi-id', 'Ravi')):
        tree = self.tree(space, path)
        for rest in tree:
            del self.spaces[space][path + rest]
        now = times.utc_now()
        self.bins[space][tree[''].id] = {'home': path, 'at': int(now.replace(tzinfo=timezone.utc).timestamp()), 'tree': tree}
        self.said[space].append((path.rpartition('/')[2], who, now))
        self.changes[space] += 1

    def restore(self, space, key, to=None):
        entry = self.bins[space].pop(key)
        for rest, node in entry['tree'].items():
            self.spaces[space][(to or entry['home']) + rest] = node
        self.changes[space] += 1

    # what the server answers
    def call(self, method, url, auth, **more):
        path = urllib.parse.unquote(urllib.parse.urlsplit(url).path)
        if self.down:
            raise drive.DriveError('Drive could not be reached (ConnectionError).')
        self.calls.append((method, path))
        stops = self.stop_at == len(self.calls)
        if stops and not self.after:
            raise Stopped
        answer = self.answer(method, path, urllib.parse.urlsplit(url).query, more)
        if stops:
            raise Stopped
        return answer

    def no(self, status, method, path):
        raise drive.DriveError(f'Drive answered {status} for {method} {path}.')

    def by_id(self, full):
        space, _, key = full.partition('!')
        return next(((p, n) for p, n in self.spaces.get(space, {}).items() if n.id == key), (None, None))

    @staticmethod
    def entry(href, node, file_id, more=''):
        kind = '<d:resourcetype/>' if node.content is not None else '<d:resourcetype><d:collection/></d:resourcetype>'
        size = f'<d:getcontentlength>{len(node.content)}</d:getcontentlength>' if node.content is not None else ''
        return (f'<d:response><d:href>{urllib.parse.quote(href)}</d:href><d:propstat><d:prop>{kind}{size}<d:getetag>'
                f'{node.etag}</d:getetag><oc:fileid>{file_id}</oc:fileid>{more}</d:prop></d:propstat></d:response>')

    @staticmethod
    def listed(entries):
        return Answer(('<d:multistatus xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns">' + ''.join(entries)
                       + '</d:multistatus>').encode())

    def answer(self, method, path, query, more):
        headers = more.get('headers') or {}
        if path == '/graph/v1.0/me/drives':
            return Answer(json.dumps({'value': [{'id': s, 'root': {'eTag': str(n)}} for s, n in self.changes.items()]}).encode())
        if path == '/graph/v1.0/drives':
            self.space(more['json']['name'])
            return Answer(json.dumps({'id': more['json']['name']}).encode())
        if path.endswith('/activities'):
            space = urllib.parse.parse_qs(query)['kql'][0].split(':', 1)[1].split(' ')[0]
            return Answer(json.dumps({'value': [{
                'template': {'message': '{user} deleted {resource} from {folder}',
                             'variables': {'user': {'id': who[0], 'displayName': who[1]}, 'resource': {'id': '', 'name': name}}},
                'times': {'recordedTime': at.strftime('%Y-%m-%dT%H:%M:%S.%f') + '123Z'}} for name, who, at in self.said[space]]}).encode())
        if path.startswith('/dav/meta/'):
            full, _, key = path[len('/dav/meta/'):].partition('/v')
            _, node = self.by_id(full)
            if not node:
                self.no(404, method, path)
            if not key:
                old = [Node(content) for _, content in node.old]
                return self.listed([self.entry(path, Node(), full)] + [self.entry(f'{path}/{k}', o, full)
                                                                       for (k, _), o in zip(node.old, old)])
            return Answer(dict(node.old)[key[1:]])
        if path.startswith('/dav/spaces/trash-bin/'):
            space, _, key = path[len('/dav/spaces/trash-bin/'):].partition('/')
            if method == 'MOVE':
                if key not in self.bins[space]:
                    self.no(404, method, path)
                to = self.target(space, headers)
                if to in self.spaces[space]:
                    self.no(412, method, path)
                self.restore(space, key, to)
                return Answer()
            if method == 'DELETE':
                if not self.bins[space].pop(key, None):
                    self.no(404, method, path)
                return Answer()
            if not key:
                return self.listed([self.entry(path, Node(), '')] + [self.binned(space, k, e, '') for k, e in self.bins[space].items()])
            top, _, under = key.partition('/')
            entry, rest = self.bins[space][top], '/' + under if under else ''
            return self.listed([self.entry(path, Node(), '')] + [
                self.binned(space, top, entry, r) for r in entry['tree'] if r.startswith(rest + '/') and '/' not in r[len(rest) + 1:]])
        space, _, inside = path[len('/dav/spaces/'):].partition('/')
        if method == 'PROPFIND' and not inside and '!' not in space:
            said = '' if space in self.viewer else 'DNVCK'
            return self.listed([self.entry(path, Node(), space, f'<oc:permissions>{said}</oc:permissions>')])
        if '!' in space:
            inside, node = self.by_id(space)
            space = space.partition('!')[0]
        else:
            node = self.spaces[space].get(inside)
        if method == 'PUT':
            if node:
                self.no(412, method, path)
            return Answer(headers={'OC-FileId': self.put(space, inside, more['data'].read())})
        if method == 'MKCOL':
            if node:
                self.no(405, method, path)
            self.spaces[space][inside] = Node()
            return Answer()
        if not node:
            self.no(404, method, path)
        if method == 'PROPFIND':
            return self.listed([self.entry(path, node, f'{space}!{node.id}')])
        if method == 'GET':
            if self.early:
                self.early -= 1
                self.no(425, method, path)
            return Answer(node.content)
        if method == 'MOVE':
            to = self.target(space, headers)
            if to in self.spaces[space]:
                self.no(412, method, path)
            if '/' in to and to.rpartition('/')[0] not in self.spaces[space]:
                self.no(409, method, path)
            self.move(space, inside, to)
            return Answer()
        assert method == 'DELETE', method
        self.delete(space, inside, (STORE, 'The store'))
        return Answer()

    @staticmethod
    def target(space, headers):
        assert headers['Overwrite'] == 'F', 'nothing of a person is ever written over'
        return urllib.parse.unquote(urllib.parse.urlsplit(headers['Destination']).path).partition(f'/dav/spaces/{space}/')[2]

    def binned(self, space, key, entry, rest):
        more = (f"<oc:trashbin-original-location>{entry['home'] + rest}</oc:trashbin-original-location>"
                f"<oc:trashbin-delete-timestamp>{entry['at']}</oc:trashbin-delete-timestamp>")
        return self.entry(f'/dav/spaces/trash-bin/{space}/{key}{rest}', entry['tree'][rest], '', more)


class Site(unittest.TestCase):
    def setUp(self):
        self.fresh()
        self.told = {}

        def tell(key, is_open, title, severity='warning'):
            self.told[key] = bool(is_open)

        self.logged = []
        for patch in (mock.patch.object(drive, '_call', lambda *a, **k: self.drive.call(*a, **k)),
                      mock.patch.object(drive, '_auth', lambda: 'Basic test'),
                      mock.patch.object(base.Doc, 'save', save),
                      mock.patch.object(request_log, 'once', links.once),
                      mock.patch.object(intake, 'tell_admins', tell),
                      mock.patch.object(intake, 'keep_days', lambda: 2557),
                      mock.patch.object(intake, 'log', lambda title, error: self.logged.append(repr(error))),
                      mock.patch.object(base.DB, 'set_single_value', lambda db, doctype, key, value:
                                        base.TABLES[doctype].setdefault(doctype, {}).update({key: value}), create=True),
                      mock.patch.object(public, '_file_response', lambda spool, name, size: spool.read())):
            patch.start()
            self.addCleanup(patch.stop)

    def fresh(self):
        links.setup()
        base.TABLES[sent_files.SENT], base.TABLES[sent_files.RESCUE] = {}, {}
        fake.cache.store.clear()
        base.NOW[0] = datetime(2026, 12, 29, 14, 0)
        self.drive = Drive()
        self.drive.space(SPACE)
        self.drive.space(OTHER)
        # The small Frappe's own project space is not one of this Drive.
        base.TABLES['Drive Project Space'] = {'dps1': {'name': 'dps1', 'project': 'PROJ-1', 'space_id': SPACE}}

    def sent(self, path=PLACE, content=SENT):
        file_id = self.drive.put(SPACE, path, content)
        name = sent_files.went_out(SPACE, file_id, path, path.rpartition('/')[2], hashlib.sha256(content).hexdigest(), len(content))
        return file_id, name

    def row(self, name):
        return base.TABLES[sent_files.SENT][name]

    def rescues(self):
        return list(base.TABLES[sent_files.RESCUE].values())

    def minute(self, minutes=1):
        base.NOW[0] += timedelta(minutes=minutes)
        sent_files.watch()

    def handed(self, file_id, content=SENT):
        import io
        into = io.BytesIO()
        found = sent_files.sent_version(file_id, hashlib.sha256(content).hexdigest(), len(content), 10 ** 6, into)
        return into.getvalue() if found else None

    def paths(self):
        return sorted(p for p, n in self.drive.spaces[SPACE].items() if n.content is not None)


class History(Site):
    def test_the_sent_version_is_found_after_changes_a_new_name_and_another_folder(self):
        file_id, _ = self.sent()
        self.assertEqual(self.handed(file_id), SENT)
        self.drive.put(SPACE, PLACE, SENT[::-1])         # the same length, other content
        self.drive.put(SPACE, PLACE, b'longer than it was before, revision C')
        self.assertEqual(self.handed(file_id), SENT)
        self.drive.move(SPACE, PLACE, 'Site/Plans/old plan.pdf')
        self.assertEqual(self.handed(file_id), SENT)
        self.assertIsNone(self.handed(file_id, b'what was never sent'))

    def test_a_file_in_the_bin_hands_nothing_over_until_it_was_copied(self):
        file_id, _ = self.sent()
        self.drive.delete(SPACE, PLACE)
        self.assertIsNone(self.handed(file_id))
        self.minute()
        self.assertEqual(self.handed(file_id), SENT)

    def test_a_link_hands_over_the_sent_version_and_the_newest_only_when_it_says_so(self):
        file_id = self.drive.put(SPACE, PLACE, SENT)
        base.TABLES['Drive Project Space']['dps1']['space_id'] = SPACE
        with mock.patch.object(service, 'readable_file', lambda user, project, path: dict(
                space_id=SPACE, path=PLACE, file_id=file_id, name='plan.pdf', size=len(SENT), etag='e', checksum='c')):
            old, newest = links.token_of(links.make()), links.token_of(links.make(always_latest=1))
        self.assertEqual(len(base.TABLES[sent_files.SENT]), 1, 'the newest is no sent version')
        self.drive.put(SPACE, PLACE, b'revision B')
        links.visitor()
        self.assertEqual(public.download(old), SENT)
        self.assertEqual(public.download(newest), b'revision B')
        self.drive.delete(SPACE, PLACE)
        self.assertEqual(public.download(old)['code'], 'file_gone')
        self.minute()
        self.assertEqual(self.row(next(iter(base.TABLES[sent_files.SENT])))['state'], 'Kept')
        self.assertEqual(public.download(old)['code'], 'file_gone', 'deleting the file stops the link, until the owner decides')
        links.set_settings(link_after_delete=1)
        self.assertEqual(public.download(old), SENT)
        self.assertEqual(public.download(newest)['code'], 'file_gone')
        self.drive.down = True
        self.assertEqual(public.download(old)['code'], 'drive_unavailable')

    def test_sent_again_it_is_one_record_kept_from_the_later_day(self):
        file_id, name = self.sent()
        first = self.row(name)['keep_until_utc']
        base.NOW[0] += timedelta(days=3)
        again = sent_files.went_out(SPACE, file_id, PLACE, 'plan.pdf', hashlib.sha256(SENT).hexdigest(), len(SENT))
        self.assertEqual((again, self.row(name)['keep_until_utc']), (name, first + timedelta(days=3)))


class Bin(Site):
    def test_a_deleted_file_is_copied_and_lies_in_the_bin_as_before(self):
        file_id, name = self.sent()
        self.drive.put(SPACE, PLACE, b'revision B')
        self.minute()
        self.drive.delete(SPACE, PLACE)
        self.minute()
        row, rescue = self.row(name), self.rescues()[0]
        self.assertEqual((row['state'], row['kept_space']), ('Kept', 'Mail files'))
        self.assertEqual(self.drive.spaces['Mail files'][row['kept_path']].content, SENT, 'the version that was sent, not the last')
        entry = self.drive.bins[SPACE][drive_history.node(file_id)]
        self.assertEqual((entry['home'], self.paths()), (PLACE, []))
        self.assertEqual((rescue['state'], rescue['deleted_by']), ('Done', 'Ravi'), 'Drive names our account now, the record the person')
        self.assertEqual(self.logged, [])
        self.minute()
        self.assertEqual(len(self.rescues()), 1, 'once for each file')

    def test_nothing_is_touched_without_a_sent_file_in_the_bin(self):
        self.sent()
        self.drive.put(SPACE, 'Site/other.pdf', b'other')
        self.drive.put(OTHER, 'x.pdf', b'x')
        self.minute()
        self.drive.delete(SPACE, 'Site/other.pdf')
        self.drive.delete(OTHER, 'x.pdf')
        self.drive.calls.clear()
        self.minute()
        self.assertEqual({method for method, _ in self.drive.calls}, {'GET', 'PROPFIND'})
        self.assertFalse([path for _, path in self.drive.calls if OTHER in path], 'a space without sent files is not looked at')
        self.drive.calls.clear()
        self.minute()
        self.assertEqual(self.drive.calls, [('GET', '/graph/v1.0/me/drives')], 'a minute without a change costs one call')

    def test_a_folder_waits_for_the_night_and_goes_back_whole(self):
        file_id, name = self.sent()
        self.drive.put(SPACE, 'Site/Plans/deeper/other.pdf', b'other')
        self.drive.delete(SPACE, 'Site/Plans')
        self.minute()
        self.assertEqual((self.row(name)['state'], self.rescues()), ('In Drive', []), 'by day no computer loads and removes it')
        base.NOW[0] = datetime(2026, 12, 30, 2, 0)
        self.minute()
        self.assertEqual((self.row(name)['state'], self.handed(file_id)), ('Kept', SENT))
        [entry] = self.drive.bins[SPACE].values()
        self.assertEqual((entry['home'], sorted(entry['tree'])), ('Site/Plans', ['', '/deeper', '/deeper/other.pdf', '/plan.pdf']))
        base.NOW[0] = datetime(2026, 12, 31, 2, 0)
        self.minute()
        self.assertEqual(len(self.rescues()), 1)

    def test_a_folder_without_the_sent_file_is_looked_at_once_and_again_after_a_new_deletion(self):
        self.sent()
        self.drive.put(SPACE, 'Empty/other.pdf', b'other')
        self.drive.delete(SPACE, 'Empty')
        looks = []
        with mock.patch.object(drive_history, 'inside', lambda space, key: looks.append(key) or []):
            for day in (30, 31):
                base.NOW[0] = datetime(2026, 12, day, 2, 0)
                self.minute()
            self.assertEqual(len(looks), 1)
            self.drive.restore(SPACE, looks[0])
            self.drive.delete(SPACE, 'Empty')
            base.NOW[0] = datetime(2027, 1, 1, 2, 0)
            self.minute()
        self.assertEqual(len(looks), 2)

    def test_a_new_file_at_the_old_place_is_left_alone(self):
        file_id, name = self.sent()
        self.drive.delete(SPACE, PLACE)
        self.drive.put(SPACE, PLACE, b'a new plan')
        self.minute()
        self.assertEqual((self.row(name)['state'], self.paths()), ('Kept', [PLACE]))
        self.assertEqual(self.drive.spaces[SPACE][PLACE].content, b'a new plan')
        self.assertIn(drive_history.node(file_id), self.drive.bins[SPACE])

    def test_a_folder_that_is_gone_too(self):
        file_id, name = self.sent()
        self.drive.delete(SPACE, PLACE)
        self.drive.delete(SPACE, 'Site/Plans')
        self.minute()
        self.assertEqual((self.row(name)['state'], self.paths()), ('Kept', []))
        self.assertIn(drive_history.node(file_id), self.drive.bins[SPACE])

    def test_what_a_person_changed_while_it_was_back_is_not_deleted(self):
        _, name = self.sent()
        self.drive.delete(SPACE, PLACE)
        real = drive_history.move

        def move(space_id, path, to):
            done = real(space_id, path, to)
            self.drive.put(SPACE, to, b'Ravi writes on')
            return done

        with mock.patch.object(drive_history, 'move', move):
            self.minute()
        self.assertEqual((self.row(name)['state'], self.rescues()[0]['state'], self.paths()), ('Kept', 'Left', [PLACE]))

    def test_a_drive_that_is_down_is_tried_again_and_told_after_half_an_hour(self):
        _, name = self.sent()
        self.drive.delete(SPACE, PLACE)
        with mock.patch.object(drive_history, 'move', side_effect=drive.DriveError('Drive answered 500 for MOVE /x.')):
            self.minute()
            self.assertFalse(self.told['sent-files-stuck'])
            self.minute(31)
        self.assertTrue(self.told['sent-files-stuck'])
        self.assertEqual(len(self.rescues()), 1, 'the open one goes on; no second is begun')
        self.minute()
        self.assertEqual((self.row(name)['state'], self.paths(), self.told['sent-files-stuck']), ('Kept', [], False))

    def test_a_copy_drive_is_still_taking_in_is_waited_for(self):
        _, name = self.sent()
        self.drive.delete(SPACE, PLACE)
        real, waits = sent_files.drive_files.store, []

        def store(*args):
            self.drive.early = 3
            return real(*args)

        with mock.patch.object(sent_files.drive_files, 'store', store), mock.patch.object(sent_files.time, 'sleep', waits.append):
            self.minute()
        self.assertEqual((self.row(name)['state'], self.paths(), len(waits), self.logged), ('Kept', [], 3, []))

    def test_two_sent_versions_of_one_file_are_both_kept_in_one_go(self):
        file_id, first = self.sent()
        _, second = self.sent(content=b'%PDF revision B, sent too')
        self.drive.delete(SPACE, PLACE)
        self.minute()
        self.assertEqual((self.row(first)['state'], self.row(second)['state'], len(self.rescues())), ('Kept', 'Kept', 1))
        self.assertEqual((self.handed(file_id), self.handed(file_id, b'%PDF revision B, sent too')), (SENT, b'%PDF revision B, sent too'))

    def test_a_bin_that_was_emptied_first_is_told(self):
        _, name = self.sent()
        self.drive.delete(SPACE, PLACE)
        [(key, entry)] = self.drive.bins[SPACE].items()
        self.drive.bins[SPACE].clear()
        base.NOW[0] = datetime(2026, 12, 30, 2, 0)
        self.minute()
        self.assertEqual((self.row(name)['missing'], self.told['sent-files-missing']), (1, True))
        self.drive.bins[SPACE][key] = entry
        self.drive.restore(SPACE, key)
        base.NOW[0] = datetime(2026, 12, 31, 2, 0)
        self.minute()
        self.assertEqual((self.row(name)['missing'], self.told['sent-files-missing']), (0, False))

    def test_a_space_that_is_gone_is_told(self):
        self.sent()
        self.minute()
        self.assertFalse(self.told['sent-files-space'])
        del self.drive.changes[SPACE]
        self.minute()
        self.assertTrue(self.told['sent-files-space'])

    def test_the_spaces_where_our_account_may_not_do_this_are_named(self):
        base.TABLES['Drive Project Space'] = {n: {'name': n, 'project': p, 'space_id': s} for n, p, s in (
            ('a', 'PROJ-1', SPACE), ('b', 'PROJ-2', OTHER), ('c', 'PROJ-3', 'store$not-ours'))}
        self.drive.viewer.add(OTHER)
        self.assertEqual(sent_files.rights(), [('PROJ-2', OTHER, 'no editor'), ('PROJ-3', 'store$not-ours', 'no access'),
                                               ('PROJ-1', SPACE, 'ok')])
        self.assertEqual({method for method, _ in self.drive.calls}, {'GET', 'PROPFIND'}, 'looking changes nothing')

    def test_the_copy_goes_at_the_end_of_the_keeping_time(self):
        file_id, name = self.sent()
        self.drive.delete(SPACE, PLACE)
        self.minute()
        self.sent('Site/another.pdf', b'another')
        base.NOW[0] = datetime(2033, 12, 31, 2, 0)
        base.TABLES[sent_files.SENT][self.sent('Site/third.pdf', b'third')[1]]['state'] = 'In Drive'
        self.minute()
        self.assertEqual(self.row(name)['state'], 'Over')
        self.assertIsNone(self.handed(file_id))


class BrokenOff(Site):
    """The server stops before or after any one call to Drive; the next run ends the work."""

    def saved(self):
        self.snapshot = {t: {n: dict(r) for n, r in rows.items()} for t, rows in base.TABLES.items()}

    def lost(self):
        """What was not committed is gone, as in a database."""
        for table, rows in self.snapshot.items():
            base.TABLES[table] = {n: dict(r) for n, r in rows.items()}

    def runs(self, folder, person):
        after = False
        step = 0
        while True:
            step += 1
            self.fresh()
            file_id, name = self.sent()
            self.drive.put(SPACE, PLACE, b'revision B')
            home = 'Site/Plans' if folder else PLACE
            base.NOW[0] = datetime(2026, 12, 30, 2, 0)
            self.drive.delete(SPACE, home)
            base.NOW[0] += timedelta(seconds=1)
            self.drive.calls.clear()
            self.drive.stop_at, self.drive.after = step, after
            self.saved()
            with mock.patch.object(base.DB, 'commit', lambda db: self.saved()):
                try:
                    sent_files.watch()
                    stopped = False
                except Stopped:
                    stopped = True
                    self.lost()
                self.drive.stop_at = None
                if not stopped:
                    if after:
                        return
                    step, after = 0, True
                    continue
                [key] = list(self.drive.bins[SPACE]) or [None]
                restored = person and key
                if restored:
                    base.NOW[0] += timedelta(seconds=20)
                    self.drive.restore(SPACE, key)
                for _ in range(3):
                    self.minute()
            yield step, after, file_id, name, home, restored

    def test_nobody_touched_it_it_ends_in_the_bin_and_is_kept(self):
        for folder in (False, True):
            count = 0
            for step, after, file_id, name, home, _ in self.runs(folder, person=False):
                with self.subTest(folder=folder, step=step, after=after):
                    count += 1
                    self.assertEqual((self.row(name)['state'], self.handed(file_id)), ('Kept', SENT))
                    self.assertEqual(self.paths(), [], 'nothing stays visible')
                    [entry] = self.drive.bins[SPACE].values()
                    self.assertEqual(entry['home'], home)
                    self.assertNotIn(True, self.told.values())
            self.assertGreater(count, 20)

    def test_what_a_person_put_back_meanwhile_stays(self):
        for folder in (False, True):
            seen = 0
            for step, after, file_id, name, home, restored in self.runs(folder, person=True):
                if not restored:
                    continue
                seen += 1
                with self.subTest(folder=folder, step=step, after=after):
                    self.assertEqual(self.paths(), [PLACE], 'the person\'s file is there')
                    self.assertEqual(self.drive.spaces[SPACE][PLACE].content, b'revision B')
                    self.assertEqual(self.drive.bins[SPACE], {})
                    self.assertEqual(self.handed(file_id), SENT)
            self.assertGreater(seen, 5)


class Wiring(unittest.TestCase):
    def test_the_job_runs_every_minute_one_at_a_time_and_only_with_the_feature(self):
        hooks = (links.APP / 'file_links' / 'hooks.py').read_text(encoding='utf-8')
        self.assertIn('file_links.sent_files.every_minute', hooks)

        class LockTimeoutError(Exception):
            pass

        def busy(name, timeout=0):
            raise LockTimeoutError

        locks, errors = types.ModuleType('frappe.utils.synchronization'), types.ModuleType('frappe.utils.file_lock')
        errors.LockTimeoutError, locks.filelock = LockTimeoutError, lambda name, timeout=0: nullcontext()
        runs = []
        links.setup()
        with mock.patch.dict(sys.modules, {'frappe.utils.synchronization': locks, 'frappe.utils.file_lock': errors}), \
                mock.patch.object(sent_files, 'watch', lambda: runs.append(1)):
            sent_files.every_minute()
            self.assertEqual(runs, [], 'the tables are not there yet')
            base.TABLES[sent_files.RESCUE] = {}
            sent_files.every_minute()
            self.assertEqual(runs, [1])
            locks.filelock = busy
            sent_files.every_minute()
            links.setup(feature=False)
            base.TABLES[sent_files.RESCUE] = {}
            sent_files.every_minute()
        self.assertEqual(runs, [1])

    def test_the_records_are_written_by_the_job_only(self):
        for slug in ('sent_file', 'sent_file_rescue'):
            folder = links.APP / 'file_links' / 'doctype' / slug
            source = (folder / f'{slug}.py').read_text(encoding='utf-8')
            self.assertIn('guards.link_write(self)', source)
            self.assertIn('guards.keep(self)', source)
            form = json.loads((folder / f'{slug}.json').read_text(encoding='utf-8'))
            self.assertEqual([p['role'] for p in form['permissions'] if p.get('read')], ['System Manager'])
            self.assertFalse([p for p in form['permissions'] if p.get('write') or p.get('create') or p.get('delete')])
            names = {field['fieldname'] for field in form['fields']}
            self.assertEqual(sorted(names), sorted(form['field_order']))
        self.assertEqual(rules.SETTING['sent_folder_hour']['default'], 2)


if __name__ == '__main__':
    unittest.main()
