"""Chat files and a project's Drive space in the app (P181, P73, P74, P86, P106): the rules, and the real
`file_links.inside`, `inside_rules`, `api`, `drive_files` and `chat_rooms.matrix` on the small Frappe of
`test_phone_signup`, with the stand-ins of `test_file_links`. Drive is stood in for at the client functions of
`drive_files` (`_propfind`, `_open`, `_put`, `_folders`) and at two photo-store calls (`create_space`,
`read_file`), or one step lower at `requests`; the chat server at the bot's `send`.

These checks fail if a person reads, fetches or sends a file outside the folders of their own sites; if someone
sends a file into a room they are not in, or opens a file sent in a room they are not in (or no longer in); if a
file sent in chat can be reached by browsing a project's space or through the public link page; if an uploaded
file is kept anywhere but the room's folder, or written over an existing file; if Drive's address, its token, a
space's id or the bot's token reaches an answer, a kept answer or a log; if a size limit, a rate limit or the type
list does not hold; if anything answers while the switch is off; or if the link does not say which room it was
sent to and who opened it.
"""
import io
import json
import sys
import time
import traceback
import types
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_file_links as links  # noqa: E402  (its stand-ins; imported as a module, so its tests run once, there)

from erpnext_drive_integrations.chat_rooms import matrix, sync  # noqa: E402
from erpnext_drive_integrations.chat_rooms import rules as chat_rules  # noqa: E402
from erpnext_drive_integrations.drive_store import drive  # noqa: E402
from erpnext_drive_integrations.file_links import api, drive_files, incoming, inside, inside_rules, public, rules, service  # noqa: E402

base, fake = links.base, links.fake
APP = ROOT / 'erpnext_drive_integrations'
SUP, OTHER_SUP, ACCOUNTS, PM, RAVI = links.SUP, links.OTHER_SUP, links.ACCOUNTS, 'pm@example.com', links.RAVI
SPACE, PLAN, FILES = links.SPACE, links.PLAN, links.FILES
SERVER, BOT_TOKEN = 'chat.example.com', 'bot-token-abcdefghijklmnop'
CHAT_URL = 'http://synapse.internal.example.com:8008'
ROOM_SITE, ROOM_OFFICE, ROOM_ELSE = f'!site1:{SERVER}', f'!office:{SERVER}', f'!else:{SERVER}'
CHAT_NAMES = {SUP: 'sup.a', OTHER_SUP: 'other.s', ACCOUNTS: 'accounts.a', PM: 'pm.x'}
COMPANY_SPACE = 'space-chat$xyz'
ROOMS, CHAT_DOWN, CHAT_CALLS, PUTS, SPACES_MADE, WAITS = {}, [False], [], [], [], []
PHOTO = b'\xff\xd8 a photo of the north yard ' + b'x' * 300


def chat_send(method, url, headers, body, timeout):
    """The chat server, as the bot's client interface sees it: a room's member entries, its address and its name.
    A room the bot is not in is refused (403), as Synapse does."""
    CHAT_CALLS.append((method, url, headers.get('Authorization')))
    WAITS.append(timeout)
    if CHAT_DOWN[0]:
        raise matrix.ChatError('The chat server could not be reached.')
    assert method == 'GET', 'the business system only reads here'
    import urllib.parse
    path = urllib.parse.unquote(url[len(CHAT_URL):])
    if path.startswith('/_matrix/client/v3/profile/'):
        return 200, b'{}'
    prefix = '/_matrix/client/v3/rooms/'
    assert path.startswith(prefix), path
    room, _, rest = path[len(prefix):].partition('/state/')
    if room not in ROOMS:
        return 403, json.dumps({'errcode': 'M_FORBIDDEN'}).encode()
    if rest.startswith('m.room.member/'):
        state = ROOMS[room]['members'].get(rest.split('/', 1)[1])
        return (200, json.dumps({'membership': state}).encode()) if state else (404, b'{"errcode": "M_NOT_FOUND"}')
    if rest == 'm.room.canonical_alias':
        return 200, json.dumps({'alias': ROOMS[room]['alias']}).encode()
    if rest == 'm.room.name':
        return 200, json.dumps({'name': ROOMS[room]['name']}).encode()
    raise AssertionError(path)


def bot():
    return matrix.Bot(CHAT_URL, SERVER, BOT_TOKEN, send=chat_send)


def put(space_id, path, source, content_type):
    """Drive's PUT of a new file: refused when a file is there (`If-None-Match: *`)."""
    links.CALLS.append(('PUT', space_id, path))
    if links.DRIVE_DOWN[0]:
        raise drive.DriveError('Drive could not be reached (ConnectionError).')
    if (space_id, path) in FILES:
        raise drive.DriveError(f'Drive answered 412 for PUT /dav/spaces/{space_id}/{path}.')
    FILES[(space_id, path)] = source.read()
    PUTS.append((space_id, path, content_type))
    return f'{space_id}!new-{len(PUTS)}'


def folders(space_id, folder):
    links.CALLS.append(('MKCOL', space_id, folder))


def create_space(name, description):
    SPACES_MADE.append(name)
    return COMPANY_SPACE


def read_file(space_id, path, preview=None):
    assert preview == inside_rules.PREVIEW_PX
    if (space_id, path) not in FILES:
        raise drive.DriveError(f'Drive answered 404 for GET /dav/spaces/{space_id}/{path}.')
    return b'small:' + FILES[(space_id, path)][:8]


def open_part(space_id, path, start, end, etag):
    """Drive's ranged GET with `If-Match`, as `drive_files._open_part` reads it: 404 without the file, 412 for
    another version, else exactly bytes `start` to `end`."""
    links.CALLS.append(('GET-PART', space_id, path, start, end))
    if links.DRIVE_DOWN[0]:
        raise drive.DriveError('Drive could not be reached (ConnectionError).')
    if (space_id, path) not in FILES:
        raise drive.DriveError(f'Drive answered 404 for GET /dav/spaces/{space_id}/{path}.')
    content = FILES[(space_id, path)]
    if etag != f'etag-{len(content)}':
        raise drive.DriveError(f'Drive answered 412 for GET /dav/spaces/{space_id}/{path}.')
    for at in range(start, end + 1, 65536):
        yield content[at:min(at + 65536, end + 1)]


class Upload:
    """The uploaded part of a multipart request, as werkzeug hands it over."""

    def __init__(self, content, filename='photo.jpg'):
        self.stream, self.filename = io.BytesIO(content), filename


def member(user):
    return f'@{CHAT_NAMES[user]}:{SERVER}'


def setup(feature=True):
    links.setup(feature)
    ROOMS.clear(), CHAT_CALLS.clear(), PUTS.clear(), SPACES_MADE.clear()
    CHAT_DOWN[0] = False
    fake.conf['chat_rooms'] = {'url': CHAT_URL, 'server_name': SERVER, 'token': BOT_TOKEN}
    fake.conf['chat_spaces'] = [{'space': 'Head Office', 'head_office': True, 'rooms': ['Accounts']}]
    fake.db.set_single_value = lambda doctype, key, value: base.TABLES[doctype][doctype].update({key: value})
    fake.request = types.SimpleNamespace(files={})
    for user, name in CHAT_NAMES.items():
        base.TABLES['User'][user][sync.CHAT_NAME_FIELD] = name
    # The maker roles of the link page are not what lets a person send a file in chat.
    links.set_settings(maker_roles='System Manager')
    ROOMS[ROOM_SITE] = {'alias': f'#site-site-1:{SERVER}', 'name': 'North Yard',
                        'members': {member(SUP): 'join', member(PM): 'join', member(OTHER_SUP): 'invite'}}
    ROOMS[ROOM_OFFICE] = {'alias': f'#room-head-office-accounts:{SERVER}', 'name': 'Accounts',
                          'members': {member(SUP): 'join', member(ACCOUNTS): 'join'}}
    FILES[(SPACE, 'North Yard/2026-12-01/yard.jpg')] = PHOTO


def request_id(tag):
    return f'req-{tag}-' + 'x' * 16


def no_end():
    """The admin's own 0, as Frappe stores it: a box never filled is no choice."""
    links.set_settings(chat_link_days=0)
    base.SINGLES['chat_link_days'] = '0'


def send_link(user=SUP, room=ROOM_SITE, path=PLAN, tag=None, **more):
    base.as_user(user)
    return api.chat_link(room=room, project='PROJ-1', path=path,
                         request_id=request_id(tag or f'l{len(links.KEPT)}'), **more)


def send_upload(user=SUP, room=ROOM_SITE, name='photo.jpg', content=PHOTO, tag=None, **more):
    base.as_user(user)
    fake.request.files = {'file': Upload(content, name)} if content is not None else {}
    return api.chat_upload(room=room, name=name, request_id=request_id(tag or f'u{len(links.KEPT)}'), **more)


def open_link(user, link, **more):
    base.as_user(user)
    return api.chat_file(link=link, **more)


def events(link):
    rows = [e for e in base.TABLES[rules.EVENT].values() if e['link'] == link]
    return [(e['kind'], e['outcome'], e.get('opened_by')) for e in sorted(rows, key=lambda e: e['modified'])]


def link_rows():
    return list(base.TABLES[rules.DOCTYPE].values())


class Site(unittest.TestCase):
    def scan(self, stream):
        self.scanned.append(stream.read())
        return self.found

    def setUp(self):
        setup()
        self.sent, self.scanned, self.found = [], [], (incoming.CLEAN, '')

        def response(spool, name, size):
            content = spool.read()
            spool.close()
            self.sent.append((name, size, content))
            return types.SimpleNamespace(headers={}, name=name, size=size, content=content)

        for patch in (mock.patch.object(links.request_log, 'once', links.once),
                      mock.patch.object(drive_files, '_propfind', links.propfind),
                      mock.patch.object(drive_files, '_open', links.open_file),
                      mock.patch.object(drive_files, '_open_part', open_part),
                      mock.patch.object(drive_files, '_put', put),
                      mock.patch.object(drive_files, '_folders', folders),
                      mock.patch.object(drive, 'create_space', create_space),
                      mock.patch.object(drive, 'read_file', read_file),
                      mock.patch.object(public, '_file_response', response),
                      mock.patch.object(sync, 'bot', bot),
                      mock.patch.object(incoming, 'scan_stream', self.scan),
                      # Any other Drive call would need the token: none is made.
                      mock.patch.object(drive, '_call', side_effect=AssertionError('Drive called around the client'))):
            patch.start()
            self.addCleanup(patch.stop)


class Rules(unittest.TestCase):
    SITES = [{'name': 'SITE-1', 'project': 'PROJ-1'}, {'name': 'SITE-1-B', 'project': 'PROJ-2'},
             {'name': 'Depot', 'project': None}]
    SPACES = chat_rules.wanted_spaces([{'space': 'Head Office', 'head_office': True, 'rooms': ['Accounts', 'HR']}])

    def home(self, alias, room='!r:chat.example.com'):
        return inside_rules.chat_home(alias, room, self.SITES, self.SPACES)

    def test_a_site_rooms_files_go_to_its_projects_space_in_the_chat_folder(self):
        for alias in ('site-site-1', 'team-site-1-sup.a', 'dept-site-1-stores'):
            self.assertEqual(self.home(alias), {'project': 'PROJ-1', 'folder': f'Chat (rooms)/{alias}'}, alias)
        # A team room names its site exactly; a department room takes the longest site name that fits.
        self.assertEqual(self.home('team-site-1-b-sup.a')['project'], 'PROJ-2')
        self.assertEqual(self.home('dept-site-1-b-stores')['project'], 'PROJ-2')
        self.assertEqual(self.home('site-site-1-b')['project'], 'PROJ-2')

    def test_a_room_without_a_project_goes_to_the_company_chat_space_by_space_and_room(self):
        self.assertEqual(self.home('room-head-office-accounts'), {'project': None, 'folder': 'Head Office/Accounts'})
        self.assertEqual(self.home('space-head-office'), {'project': None, 'folder': 'Head Office'})
        self.assertEqual(self.home('site-depot'), {'project': None, 'folder': 'Other rooms/site-depot'},
                         'a site without a project has no project space')
        self.assertEqual(self.home(None, '!AbC:chat.example.com'),
                         {'project': None, 'folder': 'Other rooms/AbC-chat.example.com'})
        self.assertEqual(self.home('../../etc')['folder'], 'Other rooms/etc', 'a room address cannot leave its folder')

    def test_no_site_folder_can_ever_be_the_chat_folder(self):
        # The photo store lets a person into the folders `drive.safe_part` makes of their sites' names.
        for name in (inside_rules.CHAT_FOLDER, 'Chat (rooms)', 'chat (rooms)', 'Chat  (rooms) '):
            self.assertNotEqual(drive.safe_part(name), inside_rules.CHAT_FOLDER, name)
        self.assertRegex(inside_rules.CHAT_FOLDER, r'[^A-Za-z0-9 _.-]')

    def test_an_uploaded_file_gets_a_place_of_its_own_and_a_clean_name(self):
        now = base.NOW[0]
        self.assertEqual(inside_rules.chat_path('Chat (rooms)/site-a', now, 'req-abcd1234-zz', 'p.jpg'),
                         'Chat (rooms)/site-a/2026-12/02-100000-reqabcd1-p.jpg')
        self.assertEqual(inside_rules.chat_path('F', now, '', 'p.jpg'), 'F/2026-12/02-100000-file-p.jpg')
        refused = rules.lines(rules.settings_from({})['chat_refused_types'])
        self.assertEqual(inside_rules.upload_name('C:\\Users\\me\\..\\My "plan".PDF', refused), 'My plan.PDF')
        self.assertEqual(inside_rules.upload_name('a/b/../../etc/passwd', refused), 'passwd')
        long = inside_rules.upload_name('n' * 300 + '.jpg', refused)
        self.assertEqual((len(long), long[-4:]), (inside_rules.NAME_MAX, '.jpg'))
        for name, code in (('', 'name_invalid'), ('   ', 'name_invalid'), ('setup.EXE', 'type_refused'),
                           ('run.sh', 'type_refused'), ('photo.jpg.apk', 'type_refused')):
            with self.assertRaises(rules.LinkError, msg=name) as caught:
                inside_rules.upload_name(name, refused)
            self.assertEqual(caught.exception.code, code, name)
        self.assertEqual(inside_rules.upload_name('setup.exe', []), 'setup.exe', 'the list is the admin\'s')

    def test_a_room_is_named_by_its_id_and_an_address_of_another_server_is_none(self):
        self.assertEqual(inside_rules.room_id(f' {ROOM_SITE} '), ROOM_SITE)
        twelve = '!Ab_-' + 'x' * 39      # room version 12: a hash, without a server's name
        self.assertEqual(inside_rules.room_id(twelve), twelve)
        for wrong in (None, '', '#site-1:chat.example.com', '!room', twelve[:-1], twelve + 'x', twelve[:-1] + '/', '!..' + 'x' * 41, '!a b:chat.example.com', '!a:chat/x', 7):
            with self.assertRaises(rules.LinkError, msg=wrong) as caught:
                inside_rules.room_id(wrong)
            self.assertEqual(caught.exception.code, 'room_invalid')
        self.assertEqual(inside_rules.local_alias(f'#site-1:{SERVER}', SERVER), 'site-1')
        self.assertIsNone(inside_rules.local_alias('#site-1:other.example.com', SERVER))
        self.assertIsNone(inside_rules.local_alias(None, SERVER))
        self.assertIsNone(inside_rules.link_name('../x'))
        self.assertIsNone(inside_rules.link_name(None))

    def test_an_inside_link_ends_and_is_revoked_like_any_link_but_counts_no_downloads(self):
        now = base.NOW[0]
        later, earlier = now + timedelta(days=1), now - timedelta(seconds=1)
        self.assertIsNone(inside_rules.inside_refusal(rules.OPEN, later, now))
        self.assertEqual(inside_rules.inside_refusal(rules.OPEN, earlier, now), 'link_ended')
        self.assertEqual(inside_rules.inside_refusal(rules.OPEN, None, now), 'link_ended')
        self.assertIsNone(inside_rules.inside_refusal(rules.OPEN, None, now, 0), 'made without an end')
        self.assertEqual(inside_rules.inside_refusal(rules.REVOKED, None, now, 0), 'link_revoked')
        self.assertEqual(inside_rules.inside_refusal(rules.ENDED, later, now), 'link_ended')
        self.assertEqual(inside_rules.inside_refusal(rules.REVOKED, later, now), 'link_revoked')
        self.assertEqual(inside_rules.inside_refusal(rules.LOCKED, later, now), 'link_ended')

    def test_the_chat_message_carries_the_link_and_never_the_file(self):
        message = inside_rules.message('L1', 'plan.pdf', 2 * 1024 * 1024, 'application/pdf', '2027-01-01 10:00:00',
                                       'This link is valid for 30 days, until 1 January 2027.',
                                       inside_rules.inside_address('https://erp.example.com/', 'L1'))
        self.assertEqual(message['msgtype'], 'm.text', 'every client shows it; none is asked to fetch a file')
        self.assertEqual(message['body'].split('\n'), [
            'plan.pdf (2.0 MB)',
            'https://erp.example.com/api/method/erpnext_drive_integrations.file_links.api.chat_file?link=L1',
            'This link is valid for 30 days, until 1 January 2027.'])
        self.assertEqual(message[inside_rules.MESSAGE_KEY], {'link': 'L1', 'name': 'plan.pdf', 'size': 2097152,
                                                             'type': 'application/pdf',
                                                             'valid_until': '2027-01-01 10:00:00'})
        self.assertNotIn('url', message, 'no file of the chat server')
        self.assertEqual([inside_rules.size_text(n) for n in (0, 900, 4096, 1536 * 1024)],
                         ['0 B', '900 B', '4 KB', '1.5 MB'])


class ProjectSpace(Site):
    """A project's Drive space in the app: only the folders of the person's own sites."""

    def test_a_person_is_shown_their_projects_with_the_folders_of_their_own_sites(self):
        base.as_user(SUP)
        self.assertEqual(api.places(), {'projects': [{'project': 'PROJ-1', 'label': 'PROJ-1', 'has_files': True,
                                                      'folders': ['North Yard']}]})
        base.as_user(OTHER_SUP)
        self.assertEqual(api.places()['projects'][0]['folders'], ['South Gate'])
        base.as_user(ACCOUNTS)
        self.assertEqual(api.places(), {'projects': []}, 'someone on no site sees no project space')
        self.assertNotIn(SPACE, json.dumps(api.places()))

    def test_a_files_details_say_what_drive_says_and_nothing_of_where_drive_is(self):
        base.as_user(SUP)
        answer = api.details(project='PROJ-1', path=PLAN)
        content = FILES[(SPACE, PLAN)]
        self.assertEqual(answer, {'project': 'PROJ-1', 'path': PLAN, 'name': 'plan.pdf', 'size': len(content),
                                  'modified': '', 'type': 'application/pdf', 'version': f'etag-{len(content)}',
                                  'image': False, 'sensitive': False, 'too_large': False,
                                  'part_bytes': 4 * 1024 * 1024, 'too_large_for_parts': False})
        self.assertTrue(api.details(project='PROJ-1', path=links.PAYSLIP)['sensitive'])
        self.assertTrue(api.details(project='PROJ-1', path='North Yard/2026-12-01/yard.jpg')['image'])

    def test_a_file_outside_the_persons_own_folders_is_neither_described_nor_fetched(self):
        cases = ((OTHER_SUP, PLAN, 'no_access'),                      # another site of the same project
                 (SUP, 'South Gate/gate.pdf', 'no_access'),
                 (SUP, 'North Yard/../South Gate/gate.pdf', 'path_invalid'),
                 (SUP, '', 'path_invalid'),
                 (ACCOUNTS, PLAN, 'no_access'),                       # on no site at all
                 (SUP, 'North Yard/2026-12-01/none.pdf', 'file_not_found'))
        for user, path, code in cases:
            base.as_user(user)
            for call in (api.details, api.fetch):
                self.assertEqual(base.code_of(lambda: call(project='PROJ-1', path=path))[0], code, (user, path))
        base.as_user(SUP)
        self.assertEqual(base.code_of(lambda: api.fetch(project='PROJ-2', path=PLAN))[0], 'no_access')
        self.assertEqual(self.sent, [], 'nothing was handed over')
        self.assertNotIn(('GET', SPACE, 'South Gate/gate.pdf'), links.CALLS, 'Drive was not even asked for it')

    def test_a_file_is_fetched_as_a_download_with_its_fingerprint(self):
        base.as_user(SUP)
        response = api.fetch(project='PROJ-1', path=PLAN)
        content = FILES[(SPACE, PLAN)]
        self.assertEqual((response.name, response.size, response.content), ('plan.pdf', len(content), content))
        self.assertEqual(response.headers['X-File-SHA256'], links.sha(content))

    def test_a_file_larger_than_the_limit_is_not_fetched(self):
        FILES[(SPACE, 'North Yard/big.bin')] = b'b' * (1024 * 1024 + 1)
        links.set_settings(max_file_mb=1)
        base.as_user(SUP)
        self.assertTrue(api.details(project='PROJ-1', path='North Yard/big.bin')['too_large'])
        self.assertEqual(base.code_of(lambda: api.fetch(project='PROJ-1', path='North Yard/big.bin'))[0],
                         'file_too_large')
        self.assertNotIn(('GET', SPACE, 'North Yard/big.bin'), links.CALLS, 'refused by its size, before any read')
        self.assertEqual(self.sent, [])

    def test_fetches_are_limited_by_person_and_hour(self):
        links.set_settings(fetches_per_person_hour=10)
        base.as_user(SUP)
        for _ in range(10):
            api.fetch(project='PROJ-1', path=PLAN)
        self.assertEqual(base.code_of(lambda: api.fetch(project='PROJ-1', path=PLAN))[0], 'rate_limited')
        self.assertEqual(len(self.sent), 10)
        base.as_user(PM)
        api.fetch(project='PROJ-1', path=PLAN)     # another person has their own count
        self.assertEqual(len(self.sent), 11)


class InParts(Site):
    """A large file of a project's Drive space, fetched in parts (P244, #225 need 11): every part checks the person's
    folders and the version, and the parts add up to the file."""

    BIG = 'North Yard/survey.mp4'
    MB = 1024 * 1024

    def setUp(self):
        super().setUp()
        self.content = bytes(range(256)) * (10 * 1024 + 7)          # 2.5 MB and a bit
        FILES[(SPACE, self.BIG)] = self.content
        links.set_settings(max_file_mb=1, part_mb=1)
        base.as_user(SUP)

    def part(self, start, version=None, user=SUP, path=None):
        base.as_user(user)
        return api.fetch(project='PROJ-1', path=path or self.BIG, start=start,
                         version=version or f'etag-{len(self.content)}')

    def test_a_file_too_large_to_fetch_whole_comes_in_parts_that_add_up_to_it(self):
        info = api.details(project='PROJ-1', path=self.BIG)
        self.assertEqual((info['too_large'], info['too_large_for_parts'], info['part_bytes']), (True, False, self.MB))
        got, start, parts = b'', 0, 0
        while start < info['size']:
            response = self.part(str(start), info['version'])
            self.assertEqual(response.headers['X-Part-SHA256'], links.sha(response.content))
            self.assertEqual((response.headers['X-Part-Start'], response.headers['X-File-Size'],
                              response.headers['X-File-Version']), (str(start), str(len(self.content)),
                                                                    info['version']))
            self.assertNotIn('X-File-SHA256', response.headers, 'a part never claims to be the whole file')
            got += response.content
            start += response.size
            parts += 1
        self.assertEqual((got, parts), (self.content, 3))
        import hashlib
        self.assertIn('SHA1:' + hashlib.sha1(self.content).hexdigest(), response.headers['X-File-Checksum'],
                      'Drive\'s own checksum of the whole file, to check the parts put together')
        self.assertEqual(len(self.sent[-1][2]), len(self.content) - 2 * self.MB, 'the last part is shorter')
        resumed = self.part(self.MB)                                    # after a lost signal: from where it stopped
        self.assertEqual(resumed.content, self.content[self.MB:2 * self.MB])

    def test_every_part_checks_the_persons_folders_and_a_bad_part_is_refused(self):
        cases = ((OTHER_SUP, self.BIG, 0, None, 'no_access'),
                 (ACCOUNTS, self.BIG, 0, None, 'no_access'),
                 (SUP, 'North Yard/../South Gate/gate.pdf', 0, None, 'path_invalid'),
                 (SUP, 'North Yard/none.mp4', 0, 'etag-1', 'file_not_found'),
                 (SUP, self.BIG, '-1', None, 'part_invalid'),
                 (SUP, self.BIG, '1e3', None, 'part_invalid'),
                 (SUP, self.BIG, True, None, 'part_invalid'),
                 (SUP, self.BIG, len(self.content), None, 'part_invalid'),     # past the end
                 (SUP, self.BIG, 0, 'etag "x"', 'part_invalid'),
                 (SUP, self.BIG, 0, 'etag-1', 'file_changed'))
        for user, path, start, version, code in cases:
            self.assertEqual(base.code_of(lambda: self.part(start, version, user, path))[0], code,
                             (user, path, start, version))
        base.as_user(SUP)
        self.assertEqual(base.code_of(lambda: api.fetch(project='PROJ-1', path=self.BIG, start=0))[0],
                         'part_invalid', 'no version, no part')
        self.assertEqual(self.sent, [], 'nothing was handed over')
        self.assertEqual([c for c in links.CALLS if c[0] == 'GET-PART'], [], 'Drive was not asked for a byte')

    def test_a_file_changed_between_two_parts_is_refused_and_starts_again(self):
        first = self.part(0)
        FILES[(SPACE, self.BIG)] = self.content + b'more'
        self.assertEqual(base.code_of(lambda: self.part(first.size))[0], 'file_changed')
        with mock.patch.object(drive_files, '_propfind', lambda space_id, path: links.propfind(space_id, path)
                               .replace(f'etag-{len(self.content) + 4}'.encode(), f'etag-{len(self.content)}'.encode())):
            self.assertEqual(base.code_of(lambda: self.part(first.size))[0], 'file_changed',
                             'changed between the look and the read: Drive\'s If-Match refuses it')
        self.assertEqual(len(self.sent), 1)

    def test_a_file_above_the_parts_limit_is_not_fetched_and_drive_down_is_said(self):
        links.set_settings(part_file_mb=2)
        self.assertTrue(api.details(project='PROJ-1', path=self.BIG)['too_large_for_parts'])
        self.assertEqual(base.code_of(lambda: self.part(0))[0], 'file_too_large')
        links.set_settings(part_file_mb=1000)
        with mock.patch.object(drive_files, '_open_part', side_effect=drive.DriveError('Drive answered 500 for GET.')):
            self.assertEqual(base.code_of(lambda: self.part(0))[0], 'drive_unavailable')
        self.assertEqual(self.sent, [])

    def test_parts_are_limited_by_person_and_hour_apart_from_whole_files(self):
        links.set_settings(parts_per_person_hour=10)
        for _ in range(10):
            self.part(0)
        self.assertEqual(base.code_of(lambda: self.part(0))[0], 'rate_limited')
        api.fetch(project='PROJ-1', path=PLAN)                     # a whole small file still opens
        self.part(0, user=PM)                                       # another person has their own count
        self.assertEqual(len(self.sent), 12)

    def test_opening_a_file_in_parts_counts_against_the_files_an_hour_and_a_resumed_part_does_not(self):
        links.set_settings(fetches_per_person_hour=10)       # the lowest the setting allows
        for _ in range(10):
            self.part(0)                                    # each first part is an opening
        self.assertEqual(base.code_of(lambda: self.part(0))[0], 'rate_limited', 'a small file in one part too')
        self.assertEqual(base.code_of(lambda: api.fetch(project='PROJ-1', path=PLAN))[0], 'rate_limited',
                         'whole files and openings in parts share the one limit')
        self.part(self.MB)                                  # resuming the version opened this hour still goes on
        self.part(2 * self.MB)
        self.assertEqual(len(self.sent), 12)
        self.part(self.MB, user=PM)                         # a first part from the middle is an opening too
        for _ in range(9):
            self.part(0, user=PM)
        self.assertEqual(base.code_of(lambda: self.part(0, user=PM))[0], 'rate_limited')
        self.assertEqual(len(self.sent), 22)

    def test_a_log_that_cannot_be_written_fails_the_fetch_and_the_next_try_writes_it(self):
        log = sys.modules['frappe.core.doctype.access_log.access_log']
        with mock.patch.object(log, 'make_access_log', side_effect=RuntimeError('the log is down')):
            for call in (lambda: self.part(0), lambda: api.fetch(project='PROJ-1', path=PLAN)):
                self.assertEqual(base.code_of(call)[0], 'log_unavailable', 'a code the app retries on')
        self.assertEqual((self.sent, base.ACCESS), ([], []), 'nothing handed over without its log')
        self.part(0)
        api.fetch(project='PROJ-1', path=PLAN)
        self.assertEqual([row['page'] for row in base.ACCESS], [self.BIG, PLAN], 'the retry writes the row')

    def test_the_access_log_has_one_row_per_person_and_file_version_an_hour(self):
        for start in (0, self.MB, 2 * self.MB, 0):
            self.part(start)
        api.fetch(project='PROJ-1', path=PLAN)
        api.fetch(project='PROJ-1', path=PLAN)
        self.part(0, user=PM)
        self.assertEqual(base.ACCESS, [
            {'doctype': 'Project', 'document': 'PROJ-1', 'method': 'file_links.fetch', 'file_type': 'mp4',
             'page': self.BIG},
            {'doctype': 'Project', 'document': 'PROJ-1', 'method': 'file_links.fetch', 'file_type': 'pdf',
             'page': PLAN},
            {'doctype': 'Project', 'document': 'PROJ-1', 'method': 'file_links.fetch', 'file_type': 'mp4',
             'page': self.BIG}])
        refused = len(base.ACCESS)
        base.code_of(lambda: self.part(0, user=OTHER_SUP))
        self.assertEqual(len(base.ACCESS), refused, 'a refused part is no opening')


class SendingALink(Site):
    """A file that is already in Drive, sent in a room."""

    def test_the_link_says_which_room_it_was_sent_to_and_has_no_secret(self):
        answer = send_link()
        content = FILES[(SPACE, PLAN)]
        row = base.TABLES[rules.DOCTYPE][answer['link']]
        self.assertEqual((row['sent_through'], row['chat_room'], row['chat_room_name'], row['made_by'], row['inside_only']),
                         ('Chat', ROOM_SITE, 'North Yard', SUP, 1), 'the record of where it was sent')
        self.assertEqual(row['for_whom'], 'Chat room: North Yard')
        self.assertEqual((row['space_id'], row['path'], row['sha256'], row['size']),
                         (SPACE, PLAN, links.sha(content), len(content)), 'the file itself is not copied')
        self.assertIsNone(row['token_seed'], 'no secret was ever made for it')
        self.assertTrue(row['token_digest'].startswith('inside-'))
        self.assertEqual((answer['state'], answer['inside'], answer['room'], answer['room_name'], answer['file_name']),
                         ('open', True, ROOM_SITE, 'North Yard', 'plan.pdf'))
        self.assertEqual(answer['valid_text'], 'This link is valid for 30 days, until 1 January 2027.',
                         'a link ends inside the company too')
        address = f'https://erp.example.com{inside_rules.CALL}?link={answer["link"]}'
        self.assertEqual(answer['address'], address)
        self.assertNotIn('#', answer['address'])
        self.assertEqual(answer['message']['body'].split('\n')[1:], [address, answer['valid_text']])
        self.assertEqual(answer['message'][inside_rules.MESSAGE_KEY]['link'], answer['link'])
        self.assertEqual(PUTS, [], 'nothing was written to Drive')

    def test_a_person_who_is_not_in_the_room_sends_nothing_into_it(self):
        for user, room, code in ((OTHER_SUP, ROOM_SITE, 'not_a_member'),     # only invited, never joined
                                 (ACCOUNTS, ROOM_SITE, 'not_a_member'),     # never in it
                                 (SUP, ROOM_ELSE, 'room_unknown'),          # a room the bot is not in
                                 (RAVI, ROOM_SITE, 'no_chat_name'),         # no chat account
                                 (SUP, '#site-site-1:chat.example.com', 'room_invalid'),
                                 (SUP, None, 'room_invalid')):
            self.assertEqual(base.code_of(lambda: send_link(user, room))[0], code, (user, room))
        ROOMS[ROOM_SITE]['members'][member(SUP)] = 'leave'
        self.assertEqual(base.code_of(send_link)[0], 'not_a_member', 'someone who left')
        self.assertEqual(link_rows(), [])
        self.assertNotIn('GET', [c[0] for c in links.CALLS], 'no file was read for them')

    def test_a_file_the_sender_may_not_read_is_not_sent(self):
        self.assertEqual(base.code_of(lambda: send_link(path='South Gate/gate.pdf'))[0], 'no_access')
        # A file sent in another room cannot be picked from the project's space and sent on.
        upload = send_upload()
        path = base.TABLES[rules.DOCTYPE][upload['link']]['path']
        self.assertTrue(path.startswith('Chat (rooms)/'))
        self.assertEqual(base.code_of(lambda: send_link(room=ROOM_OFFICE, path=path))[0], 'no_access')
        self.assertEqual(len(link_rows()), 1)

    def test_sending_in_chat_needs_no_maker_role_but_a_place_in_the_room(self):
        self.assertNotIn('Field Attendance Approver', rules.lines(service.settings()['maker_roles']))
        answer = send_link(PM)
        self.assertEqual(base.TABLES[rules.DOCTYPE][answer['link']]['made_by'], PM)
        # The link page's own links still need the role.
        self.assertEqual(base.code_of(lambda: links.make(PM))[0], 'not_allowed')

    def test_a_request_sent_twice_makes_one_link(self):
        first = send_link(tag='same')
        again = send_link(tag='same')
        self.assertEqual(again['link'], first['link'])
        self.assertTrue(again['repeated'])
        self.assertEqual(len(link_rows()), 1)

    def test_the_chat_server_being_down_is_said_and_sends_nothing(self):
        CHAT_DOWN[0] = True
        self.assertEqual(base.code_of(send_link)[0], 'chat_unavailable')
        self.assertEqual(base.code_of(lambda: send_upload())[0], 'chat_unavailable')
        fake.conf.pop('chat_rooms')
        CHAT_DOWN[0] = False
        with mock.patch.object(sync, 'bot', lambda: None):       # the chat connection is not set up on this site
            self.assertEqual(base.code_of(send_link)[0], 'chat_unavailable')
        self.assertEqual((link_rows(), PUTS), ([], []))

    def test_only_so_many_files_a_person_a_day(self):
        links.set_settings(chat_files_per_person_day=2)
        send_link()
        send_upload()
        self.assertEqual(base.code_of(send_link)[0], 'rate_limited')
        self.assertEqual(base.code_of(lambda: send_upload())[0], 'rate_limited')
        self.assertEqual((len(link_rows()), len(PUTS)), (2, 1))
        send_link(PM)                                            # another person has their own count


class Uploading(Site):
    """A file from the phone, sent in a room: kept once, in Drive, in the room's folder."""

    def test_the_file_is_kept_in_the_rooms_folder_of_its_projects_space(self):
        answer = send_upload(tag='abcd1234')
        row = base.TABLES[rules.DOCTYPE][answer['link']]
        path = 'Chat (rooms)/site-site-1/2026-12/02-100000-reqabcd1-photo.jpg'
        self.assertEqual((row['space_id'], row['path'], row['project']), (SPACE, path, 'PROJ-1'))
        self.assertEqual(PUTS, [(SPACE, path, 'image/jpeg')])
        self.assertEqual(FILES[(SPACE, path)], PHOTO, 'exactly what was uploaded')
        self.assertEqual((row['sha256'], row['size']), (links.sha(PHOTO), len(PHOTO)), 'fingerprinted on its way in')
        self.assertEqual((row['sent_through'], row['chat_room'], row['inside_only'], row['made_by']),
                         ('Chat', ROOM_SITE, 1, SUP))
        self.assertEqual((answer['file_name'], answer['image'], answer['type']), ('photo.jpg', True, 'image/jpeg'))
        self.assertIn(('MKCOL', SPACE, 'Chat (rooms)/site-site-1/2026-12'), links.CALLS)
        self.assertEqual(SPACES_MADE, [], 'a project room needs no other space')

    def test_a_room_without_a_project_uses_the_company_chat_space_made_once(self):
        first = send_upload(room=ROOM_OFFICE, name='bill.pdf', content=b'%PDF bill')
        send_upload(room=ROOM_OFFICE, name='bill-2.pdf', content=b'%PDF bill 2')
        self.assertEqual(SPACES_MADE, [inside_rules.COMPANY_SPACE], 'made at the first use, once')
        row = base.TABLES[rules.DOCTYPE][first['link']]
        self.assertEqual((row['space_id'], row['project']), (COMPANY_SPACE, None))
        self.assertRegex(row['path'], r'^Head Office/Accounts/2026-12/02-100000-[A-Za-z0-9]{1,8}-bill\.pdf$')
        self.assertEqual(base.TABLES[rules.SETTINGS_DOCTYPE][rules.SETTINGS_DOCTYPE][inside.SPACE_FIELD], COMPANY_SPACE)

    def test_a_person_who_is_not_in_the_room_uploads_nothing(self):
        for user, room, code in ((OTHER_SUP, ROOM_SITE, 'not_a_member'), (ACCOUNTS, ROOM_SITE, 'not_a_member'),
                                 (SUP, ROOM_ELSE, 'room_unknown'), (RAVI, ROOM_SITE, 'no_chat_name')):
            self.assertEqual(base.code_of(lambda: send_upload(user, room))[0], code, (user, room))
        self.assertEqual((PUTS, link_rows(), SPACES_MADE), ([], [], []), 'nothing reached Drive')

    def test_the_size_limit_the_type_list_and_an_empty_or_missing_file(self):
        links.set_settings(chat_upload_mb=1)
        for name, content, code in (('clip.mp4', b'v' * (1024 * 1024 + 1), 'file_too_large'),
                                    ('photo.jpg', b'', 'file_empty'), ('photo.jpg', None, 'file_needed'),
                                    ('tool.exe', PHOTO, 'type_refused'), ('', PHOTO, 'name_invalid')):
            self.assertEqual(base.code_of(lambda: send_upload(name=name, content=content))[0], code, name)
        self.assertEqual((PUTS, link_rows()), ([], []))
        send_upload(name='clip.mp4', content=b'v' * (1024 * 1024))       # exactly at the limit
        self.assertEqual(PUTS[0][2], 'video/mp4')
        for spec in (rules.SETTING['chat_upload_mb'], rules.SETTING['chat_files_per_person_day'],
                     rules.SETTING['fetches_per_person_hour']):
            self.assertTrue(spec['low'] <= spec['default'] <= spec['high'])

    def test_drive_never_writes_over_a_file_and_a_drive_that_is_down_is_said(self):
        taken = 'Chat (rooms)/site-site-1/2026-12/02-100000-reqsamep-photo.jpg'
        FILES[(SPACE, taken)] = b'the file that was there'
        self.assertEqual(base.code_of(lambda: send_upload(tag='samep'))[0], 'drive_unavailable')
        self.assertEqual(FILES[(SPACE, taken)], b'the file that was there')
        links.DRIVE_DOWN[0] = True
        self.assertEqual(base.code_of(lambda: send_upload(tag='other'))[0], 'drive_unavailable')
        self.assertEqual(link_rows(), [], 'no link without its file')

    def test_a_repeat_of_the_same_request_keeps_one_file_and_one_link(self):
        first = send_upload(tag='same')
        again = send_upload(tag='same')
        self.assertEqual((again['link'], again['repeated']), (first['link'], True))
        self.assertEqual((len(PUTS), len(link_rows())), (1, 1))

    def test_the_upload_is_fingerprinted_for_the_request_log_before_anything_is_kept(self):
        seen = []

        def once(method, request_id, action, content=None, **_):
            seen.append((method, content))
            return action()

        with mock.patch.object(links.request_log, 'once', once):
            send_upload()
        self.assertEqual(seen[0][0], 'file_link_chat_upload')
        self.assertEqual((seen[0][1]['sha256'], seen[0][1]['size'], seen[0][1]['room']),
                         (links.sha(PHOTO), str(len(PHOTO)), ROOM_SITE), 'the same ID with another file is another request')


class Scanned(Site):
    """P273: a file sent in chat is scanned before it is kept."""

    def test_the_whole_file_is_scanned_before_drive_hears_of_it(self):
        with mock.patch.object(drive_files, '_put', side_effect=lambda *a: self.assertEqual(self.scanned, [PHOTO]) or put(*a)):
            send_upload()
        self.assertEqual(list(FILES.values()).count(PHOTO), 2, 'kept whole after the scan (one was there before)')

    def test_a_virus_and_an_unread_file_are_refused_and_nothing_is_kept(self):
        for found, code in ((incoming.INFECTED, 'infected'), (incoming.NOT_SCANNED, 'not_scanned'), ('locked_archive', 'not_scanned')):
            self.found = (found, 'x')
            self.assertEqual(base.code_of(lambda: send_upload())[0], code, found)
        self.assertEqual((PUTS, link_rows()), ([], []))

    def test_a_virus_is_a_row_in_the_error_log_with_the_senders_account_and_alerts_nobody(self):
        for said, shown in (('Win.Test.EICAR_HDB-1', 'Win.Test.EICAR_HDB-1'), ('/tmp/photo.jpg: x', '(no name)'), ('', '(no name)')):
            self.found, rows = (incoming.INFECTED, said), []
            with mock.patch.object(fake, 'log_error', lambda **row: rows.append(row)):
                base.code_of(lambda: send_upload())
            self.assertEqual(rows, [{'title': 'File links: a file sent in chat had a virus; it was refused', 'message': 'The scanner calls it: ' + shown,
                                     'reference_doctype': 'User', 'reference_name': SUP}])

    def test_with_a_scanner_that_hangs_only_two_wait_for_it(self):
        with mock.patch.object(incoming, 'SCAN_WAIT', 0.01), incoming.SCANNING, incoming.SCANNING:
            self.assertEqual(base.code_of(lambda: send_upload())[0], 'not_scanned')
        self.assertEqual((self.scanned, PUTS), ([], []))
        send_upload(tag='later')


class BetweenPeople(Site):
    """A chat the business system is not in: the sender names the people, and only they open the file."""

    def setUp(self):
        super().setUp()
        for user in CHAT_NAMES:
            base.TABLES['User'][user]['enabled'] = 1

    def send(self, people=('pm.x',), user=SUP, **more):
        return send_upload(user, ROOM_ELSE, people=json.dumps(list(people)), **more)

    def private(self, answer):
        return json.loads(base.TABLES[rules.DOCTYPE][answer['link']]['chat_private'])

    def test_only_the_sender_and_the_people_named_open_it(self):
        answer = self.send()
        self.assertEqual((answer['file_name'], answer['room'], 'private' in answer), ('photo.jpg', ROOM_ELSE, False))
        self.assertIn('photo.jpg', answer['message']['body'])
        kept = self.private(answer)
        self.assertEqual((kept['people'], kept['name'], kept['room']), (sorted([SUP, PM]), 'photo.jpg', ROOM_ELSE))
        self.assertRegex(kept['path'], r'^Between people/2026-12/')
        self.assertEqual(PUTS[0][:2], (COMPANY_SPACE, kept['path']))
        for user in (SUP, PM):
            response = open_link(user, answer['link'])
            self.assertEqual((response.name, response.content), ('photo.jpg', PHOTO))
        open_link(PM, answer['link'], preview=1)
        for user in (ACCOUNTS, OTHER_SUP, RAVI):
            for more in ({}, {'preview': 1}):
                self.assertEqual(base.code_of(lambda: open_link(user, answer['link'], **more))[0], 'not_found', user)

    def test_the_lists_say_neither_what_the_file_is_nor_who_may_open_it(self):
        answer = self.send(tag='same')
        open_link(PM, answer['link'])
        row = {k: v for k, v in base.TABLES[rules.DOCTYPE][answer['link']].items() if k != 'chat_private'}
        event = {k: v for k, v in next(iter(base.TABLES[rules.EVENT].values())).items() if k != 'opened_private'}
        told = json.dumps([row, event, links.KEPT], default=str)
        for secret in ('photo', PM, 'pm.x', ROOM_ELSE, 'Between people', links.sha(PHOTO), 'SHA1:'):
            self.assertNotIn(secret, told, secret)
        self.assertEqual((row['size'], row['file_id'], event['size'], event['sha256']), (None, None, None, None))
        self.assertEqual((event['address'], event['user_agent']), ('', ''))
        base.as_user(links.ADMIN)
        shown = api.record(link=answer['link'])
        self.assertEqual((shown['link']['file_name'], [e['by'] for e in shown['events']]), ('File in a private chat', [None]))
        self.assertEqual((shown['link']['size'], shown['link']['sha256']), (0, None))
        base.as_user(SUP)
        shown = api.record(link=answer['link'])
        self.assertEqual((shown['link']['file_name'], [e['by'] for e in shown['events']]), ('photo.jpg', [PM]), 'its sender sees both')
        self.assertEqual((shown['link']['size'], shown['link']['sha256']), (len(PHOTO), links.sha(PHOTO)))
        self.assertEqual(api.mine()['links'][0]['file_name'], 'photo.jpg')
        again = self.send(tag='same')
        self.assertEqual((again['link'], again['file_name'], again['repeated']), (answer['link'], 'photo.jpg', True))
        self.assertEqual(len(PUTS), 1)

    def test_the_error_log_says_neither_the_file_nor_the_chat_nor_its_people(self):
        def failing(*args):
            raise drive.DriveError('Drive answered 507 for PUT /dav/spaces/s/' + str(args[1]) + '.')
        written = []

        def log(title=None, message=None, **_):
            # Frappe's own row: the request's values as they are now, and the trace of the error where no message is given.
            written.append(json.dumps([title, message or ''.join(traceback.format_exc()), fake.local.form_dict], default=str))

        def asked(**form):
            fake.local.form_dict = dict(form, cmd='erpnext_drive_integrations.file_links.api')
        people = json.dumps(['pm.x'])
        with mock.patch.object(fake, 'log_error', log):
            for found in (incoming.INFECTED, incoming.NOT_SCANNED):
                self.found = (found, 'Eicar')
                asked(room=ROOM_ELSE, name='photo.jpg', people=people)
                base.code_of(self.send)
            self.found = (incoming.CLEAN, '')
            with mock.patch.object(drive_files, '_put', failing):
                asked(room=ROOM_ELSE, name='photo.jpg', people=people)
                self.assertEqual(base.code_of(self.send)[0], 'drive_unavailable')
            answer = self.send(tag='kept')
            with mock.patch.object(drive, 'read_file', failing):
                self.assertEqual(base.code_of(lambda: open_link(PM, answer['link'], preview=1))[0], 'drive_unavailable')
            for step in ('resolve', 'fingerprint'):
                with mock.patch.object(drive_files, step, side_effect=lambda *a, **k: failing(*a)):
                    asked(room=ROOM_ELSE, project='PROJ-1', path=PLAN, people=people)
                    self.assertEqual(base.code_of(lambda: send_link(SUP, ROOM_ELSE, people=['pm.x']))[0], 'drive_unavailable')
        self.assertEqual(len(written), 6, 'one row for each fault, and none for the refusal it ended in')
        self.assertIn('had a virus', written[0])
        self.assertIn('Eicar', written[0])
        self.assertIn('DriveError 507', written[2])
        for refused in (lambda: open_link(ACCOUNTS, answer['link']), lambda: open_link(PM, 'zzzzzzzzzz'), lambda: self.send(name='a.exe')):
            with mock.patch.object(fake, 'log_error', log):
                base.code_of(refused)
        self.assertEqual(len(written), 6, 'a refusal is no fault')
        for text in written:
            for secret in ('photo', 'pm.x', ROOM_ELSE, 'Between people', PLAN, PLAN.rsplit('/', 1)[-1], 'PROJ-1', '/dav/'):
                self.assertNotIn(secret, text, secret)

    def test_a_few_people_and_a_file_that_is_already_in_drive(self):
        answer = send_link(SUP, ROOM_ELSE, people=['pm.x', 'accounts.a', 'pm.x', 'sup.a'])
        self.assertEqual(self.private(answer)['people'], sorted([SUP, PM, ACCOUNTS]))
        self.assertEqual(open_link(ACCOUNTS, answer['link']).content, FILES[(SPACE, PLAN)])

    def test_somebody_without_an_active_account_is_left_out_and_the_others_get_it(self):
        base.TABLES['User'][ACCOUNTS]['enabled'] = 0
        answer = self.send(('pm.x', 'accounts.a', 'nobody.z', '../x', ''))
        self.assertEqual(self.private(answer)['people'], sorted([SUP, PM]))
        self.assertEqual(base.code_of(lambda: open_link(ACCOUNTS, answer['link']))[0], 'not_found')

    def test_alone_in_the_chat_or_nobody_left_only_the_sender_opens_it(self):
        for people in ((), ('nobody.z',), ('sup.a',)):
            answer = self.send(people)
            self.assertEqual(self.private(answer)['people'], [SUP], people)
            self.assertEqual(open_link(SUP, answer['link']).content, PHOTO)
            self.assertEqual(base.code_of(lambda: open_link(PM, answer['link']))[0], 'not_found')

    def test_an_app_that_names_nobody_at_all_is_refused_as_before(self):
        for people in (None, '', '{}', 'pm.x', '[1]', json.dumps([f'a{n}.b' for n in range(501)])):
            self.assertEqual(base.code_of(lambda: send_upload(room=ROOM_ELSE, people=people))[0], 'room_unknown', people)

    def test_names_count_for_nothing_in_a_room_the_business_system_is_in(self):
        self.assertEqual(base.code_of(lambda: send_upload(ACCOUNTS, ROOM_SITE, people='["sup.a"]'))[0], 'not_a_member')
        answer = send_upload(people='["accounts.a"]')
        self.assertIsNone(base.TABLES[rules.DOCTYPE][answer['link']]['chat_private'])
        self.assertEqual(base.code_of(lambda: open_link(ACCOUNTS, answer['link']))[0], 'not_a_member')

    def test_a_room_the_business_system_left_opens_nothing_until_it_is_back(self):
        answer, room = send_upload(), ROOMS.pop(ROOM_SITE)
        self.assertEqual(base.code_of(lambda: open_link(PM, answer['link']))[0], 'room_unknown')
        ROOMS[ROOM_SITE] = room
        self.assertEqual(open_link(PM, answer['link']).content, PHOTO)


class Opening(Site):
    """A file sent in chat is opened by the people in its room, and by nobody else."""

    def test_someone_in_the_room_opens_it_and_the_record_says_who(self):
        answer = send_upload()
        response = open_link(PM, answer['link'])
        self.assertEqual((response.name, response.content), ('photo.jpg', PHOTO))
        self.assertEqual(response.headers['X-File-SHA256'], links.sha(PHOTO))
        self.assertEqual(events(answer['link']), [('Download', 'ok', PM)])
        base.as_user(SUP)
        record = api.record(link=answer['link'])
        self.assertEqual([(e['kind'], e['by']) for e in record['events']], [('Download', PM)])
        self.assertEqual((record['link']['inside'], record['link']['room'], record['link']['through']),
                         (True, ROOM_SITE, 'Chat'))
        self.assertEqual(base.TABLES[rules.DOCTYPE][answer['link']]['downloads_used'], 0,
                         'a room opens it as often as it needs; the record counts')

    def test_someone_in_the_room_opens_a_file_of_a_folder_they_could_not_browse(self):
        # Sent by a person who may read it, into the office room; the accountant is on no site.
        answer = send_link(room=ROOM_OFFICE)
        base.as_user(ACCOUNTS)
        self.assertEqual(base.code_of(lambda: api.fetch(project='PROJ-1', path=PLAN))[0], 'no_access')
        self.assertEqual(open_link(ACCOUNTS, answer['link']).content, FILES[(SPACE, PLAN)])

    def test_nobody_outside_the_room_opens_it_also_with_its_address(self):
        answer = send_upload()
        path = base.TABLES[rules.DOCTYPE][answer['link']]['path']
        for user, code in ((OTHER_SUP, 'not_a_member'),      # same project, another site, only invited
                           (ACCOUNTS, 'not_a_member'), (RAVI, 'no_chat_name')):
            self.assertEqual(base.code_of(lambda: open_link(user, answer['link']))[0], code, user)
            self.assertEqual(base.code_of(lambda: open_link(user, answer['link'], preview=1))[0], code, user)
            # ... and not by browsing the project's space either.
            for call in (api.details, api.fetch):
                self.assertEqual(base.code_of(lambda: call(project='PROJ-1', path=path))[0], 'no_access', user)
        base.as_user(SUP)
        self.assertEqual(base.code_of(lambda: api.fetch(project='PROJ-1', path=path))[0], 'no_access',
                         'even its sender reaches it only through the room')
        base.as_user('Guest')
        self.assertEqual(base.code_of(lambda: api.chat_file(link=answer['link']))[0], 'not_signed_in')
        self.assertEqual((self.sent, events(answer['link'])), ([], []))

    def test_someone_who_left_the_room_no_longer_opens_it(self):
        answer = send_upload()
        open_link(PM, answer['link'])
        ROOMS[ROOM_SITE]['members'][member(PM)] = 'leave'
        self.assertEqual(base.code_of(lambda: open_link(PM, answer['link']))[0], 'not_a_member')
        self.assertEqual(len(self.sent), 1)

    def test_the_public_link_page_never_opens_a_file_sent_in_chat(self):
        answer = send_upload()
        row = base.TABLES[rules.DOCTYPE][answer['link']]
        links.visitor()
        for token in (answer['link'], row['token_digest'], 'x' * 43):
            for call in (public.look, public.send_code, public.download):
                self.assertEqual(call(token)['code'], 'link_not_found', token)
        # Even a secret that matched its record would open nothing on the page.
        token = rules.token(service.secret(), 'seed')
        row['token_digest'] = rules.token_digest(service.secret(), token)
        self.assertEqual(public.download(token)['code'], 'link_not_found')
        self.assertEqual(self.sent, [])

    def test_an_ended_or_revoked_link_opens_nothing_and_that_is_on_record(self):
        answer = send_upload()
        other = send_upload(tag='second')
        base.NOW[0] += timedelta(days=30, seconds=1)
        self.assertEqual(open_link(PM, answer['link']), {'ok': False, 'code': 'link_ended',
                                                         'message': rules.MESSAGES['link_ended']})
        self.assertEqual(fake.local.response.get('code'), 'link_ended')
        base.NOW[0] -= timedelta(days=30, seconds=1)
        base.as_user(SUP)
        api.revoke(link=other['link'], request_id=request_id('revoke'))
        self.assertEqual(open_link(PM, other['link'])['code'], 'link_revoked')
        self.assertEqual(open_link(PM, other['link'], preview=1)['code'], 'link_revoked')
        self.assertEqual(events(answer['link']), [('Refused', 'link_ended', PM)])
        self.assertEqual(self.sent, [])
        # Deleting the chat message is not what ends it, and the file stays in Drive either way.
        self.assertIn((SPACE, base.TABLES[rules.DOCTYPE][other['link']]['path']), FILES)

    def test_a_file_changed_after_it_was_sent_is_refused_unless_the_sender_said_always_the_latest(self):
        exact, latest = send_link(), send_link(always_latest=1)
        FILES[(SPACE, PLAN)] = b'%PDF plan of the north yard, revision B'
        self.assertEqual(open_link(PM, exact['link'])['code'], 'file_changed')
        self.assertEqual(open_link(PM, latest['link']).content, FILES[(SPACE, PLAN)])
        del FILES[(SPACE, PLAN)]
        self.assertEqual(open_link(PM, latest['link'])['code'], 'file_gone')
        links.DRIVE_DOWN[0] = True
        self.assertEqual(open_link(PM, latest['link'])['code'], 'drive_unavailable')
        self.assertEqual([e[1] for e in events(latest['link'])], ['ok', 'file_gone', 'drive_unavailable'])

    def test_a_picture_has_a_small_preview_and_other_files_have_none(self):
        picture, plan = send_upload(), send_link()
        open_link(PM, picture['link'], preview='1')
        self.assertEqual(fake.local.response['filecontent'], b'small:' + PHOTO[:8])
        self.assertEqual((fake.local.response['type'], fake.local.response['filename']), ('binary', 'photo.jpg'))
        self.assertEqual(base.code_of(lambda: open_link(PM, plan['link'], preview=1))[0], 'not_an_image')
        self.assertEqual(self.sent, [])

    def test_a_sensitive_picture_has_no_preview_unless_the_setting_says_so(self):
        links.set_settings(sensitive_words='payslip')
        room, plain = send_upload(name='Payslip March.jpg'), send_upload()
        between = send_upload(SUP, ROOM_ELSE, name='payslip.jpg', people=json.dumps(['pm.x']))
        for answer in (room, between):
            self.assertEqual(base.code_of(lambda: open_link(PM, answer['link'], preview=1))[0], 'no_picture')
            self.assertEqual(open_link(PM, answer['link']).content, PHOTO, 'the file itself opens')
        self.assertNotEqual(base.code_of(lambda: open_link(ACCOUNTS, room['link'], preview=1))[0], 'no_picture', 'who has no right learns nothing')
        open_link(PM, plain['link'], preview=1)
        links.set_settings(card_picture_sensitive=1)
        open_link(PM, room['link'], preview=1)
        self.assertEqual(fake.local.response['filecontent'], b'small:' + PHOTO[:8])

    def test_opening_is_limited_and_a_made_up_link_is_not_found(self):
        answer = send_upload()
        for wrong in ('nothing-here', '', None, '../' + answer['link'], links.make(links.ADMIN)['link']):
            self.assertEqual(base.code_of(lambda: open_link(PM, wrong))[0], 'not_found', wrong)
        links.set_settings(fetches_per_person_hour=10)
        fake.cache.store.clear()
        for _ in range(10):
            open_link(PM, answer['link'])
        self.assertEqual(base.code_of(lambda: open_link(PM, answer['link']))[0], 'rate_limited')

    def test_small_pictures_have_a_limit_of_their_own(self):
        links.set_settings(fetches_per_person_hour=10, previews_per_person_hour=12)
        answer = send_upload()
        fake.cache.store.clear()
        for _ in range(12):
            open_link(PM, answer['link'], preview=1)
        self.assertEqual(base.code_of(lambda: open_link(PM, answer['link'], preview=1))[0], 'rate_limited')
        self.assertEqual(open_link(PM, answer['link']).content, PHOTO, 'a room full of pictures does not use up the openings')

    def test_a_small_picture_is_shown_only_of_the_file_that_was_sent(self):
        answer = send_upload()
        path = base.TABLES[rules.DOCTYPE][answer['link']]['path']
        FILES[(SPACE, path)] = PHOTO[:-1] + b'y'                  # as long as before
        self.assertEqual(open_link(PM, answer['link'], preview=1)['code'], 'file_changed')
        del FILES[(SPACE, path)]
        self.assertEqual(open_link(PM, answer['link'], preview=1)['code'], 'file_gone')

    def test_no_end_covers_the_files_sent_before_too(self):
        self.assertEqual(rules.SETTING['chat_link_days']['default'], 30)
        with mock.patch.object(fake.db, 'get_single_value', return_value=0), mock.patch.object(fake.db, 'get_singles_dict', return_value={}, create=True):
            self.assertEqual(service.settings()['chat_link_days'], 30, 'a box that was never filled is not a choice')
        first, ended, withdrawn = send_upload(), send_upload(tag='ended'), send_upload(tag='withdrawn')
        base.as_user(SUP)
        api.revoke(link=withdrawn['link'], request_id=request_id('revoke'))
        base.NOW[0] += timedelta(days=31)
        service.sweep()
        self.assertEqual(open_link(PM, ended['link'])['code'], 'link_ended')
        self.assertEqual(base.TABLES[rules.DOCTYPE][ended['link']]['state'], rules.ENDED)
        no_end()
        service.sweep()
        for answer in (first, ended):
            self.assertEqual(open_link(PM, answer['link']).content, PHOTO)
        self.assertEqual(open_link(PM, withdrawn['link'])['code'], 'link_revoked')
        base.as_user(SUP)
        mine = {l['link']: l for l in api.mine()['links']}
        self.assertEqual([(mine[a['link']]['state'], mine[a['link']]['valid_until']) for a in (first, ended)], [('open', '')] * 2)
        self.assertEqual(mine[withdrawn['link']]['state'], 'revoked')
        links.set_settings(chat_link_days=30)
        self.assertEqual(open_link(PM, first['link'])['code'], 'link_ended', 'its own date counts again')
        no_end()
        base.as_user(SUP)
        api.revoke(link=ended['link'], request_id=request_id('revoke2'))
        self.assertEqual(open_link(PM, ended['link'])['code'], 'link_revoked')

    def test_a_file_sent_without_an_end_has_none(self):
        no_end()
        answer = send_upload()
        self.assertEqual((answer['valid_until'], answer['valid_text'], len(answer['message']['body'].split('\n'))), ('', '', 2))
        base.NOW[0] += timedelta(days=4000)
        service.sweep()
        self.assertEqual(open_link(PM, answer['link']).content, PHOTO)
        base.as_user(SUP)
        self.assertEqual(api.mine()['links'][0]['state'], 'open')
        api.revoke(link=answer['link'], request_id=request_id('revoke'))
        self.assertEqual(open_link(PM, answer['link'])['code'], 'link_revoked')

    def test_a_file_in_chat_opens_for_its_own_number_of_days(self):
        links.set_settings(chat_link_days=400, link_days=5)
        answer = send_upload()
        self.assertEqual(base.TABLES[rules.DOCTYPE][answer['link']]['days'], 400)

    def test_my_links_show_a_chat_link_with_its_room_and_its_inside_address(self):
        answer = send_link()
        base.as_user(SUP)
        mine = api.mine()['links']
        self.assertEqual([(l['link'], l['inside'], l['room'], l['room_name'], l['address']) for l in mine],
                         [(answer['link'], True, ROOM_SITE, 'North Yard', answer['address'])])


class Cards(Site):
    """What the file cards (`cards.py`) learn of a file sent in chat: the right of now, from the file's own room."""

    def setUp(self):
        super().setUp()
        for user in CHAT_NAMES:
            base.TABLES['User'][user]['enabled'] = 1

    def ask(self, user, *asked):
        base.as_user(user)
        CHAT_CALLS.clear()
        found = inside.for_cards(list(asked), user)
        self.assertEqual(sorted(found), sorted(asked), 'one answer for each')
        return found

    def test_only_who_is_in_the_file_s_own_room_now_sees_it(self):
        site, office = send_link()['link'], send_link(room=ROOM_OFFICE)['link']
        found = self.ask(SUP, site, office)
        self.assertEqual([found[one][0]['file_name'] for one in (site, office)], [PLAN.rsplit('/', 1)[-1]] * 2)
        found = self.ask(PM, site, office)
        self.assertNotIsInstance(found[site], str)
        self.assertEqual(found[office], 'no_access')
        self.assertEqual(self.ask(OTHER_SUP, site)[site], 'no_access', 'invited is not in it')
        del ROOMS[ROOM_SITE]['members'][member(PM)]
        self.assertEqual(self.ask(PM, site)[site], 'no_access', 'left since')

    def test_an_unknown_file_and_a_forbidden_one_look_the_same(self):
        office = send_link(room=ROOM_OFFICE)['link']
        between = send_upload(SUP, ROOM_ELSE, people=json.dumps(['accounts.a']))['link']
        site, unknown, wrong = send_link()['link'], 'zzzzzzzzzz', 'x' * 100
        del ROOMS[ROOM_SITE]
        for down, code in ((False, 'no_access'), (True, 'chat_unavailable')):
            CHAT_DOWN[0] = down
            for one in (office, between, site, unknown, wrong):
                self.assertEqual(self.ask(PM, one), {one: code}, (down, 'alone'))
                self.assertEqual(len(CHAT_CALLS), 1, 'and as many questions to the chat server')
            self.assertEqual(set(self.ask(PM, office, between, site, unknown, wrong).values()), {code})
        self.assertLessEqual(len(CHAT_CALLS), 1, 'a chat server that is away is asked once, not for each file')

    def test_a_chat_between_people_is_private_and_needs_no_chat_server(self):
        between = send_upload(SUP, ROOM_ELSE, people=json.dumps(['pm.x']))['link']
        CHAT_DOWN[0] = True
        row, read, latest, private = self.ask(PM, between)[between]
        self.assertEqual((row['file_name'], latest, private, CHAT_CALLS), ('photo.jpg', None, True, []))
        stream, problem = read()
        self.assertEqual((stream.read(), problem), (PHOTO, None))
        self.assertIs(self.ask(SUP, between)[between][3], True)

    def test_a_withdrawn_one_says_so_only_to_who_may_see_it(self):
        link = send_link()['link']
        base.TABLES[rules.DOCTYPE][link]['state'] = 'Revoked'
        self.assertEqual(self.ask(PM, link)[link], 'link_revoked')
        self.assertEqual(self.ask(ACCOUNTS, link)[link], 'no_access')

    def test_the_picture_is_made_from_the_file_that_was_sent(self):
        link, always = send_link()['link'], send_link(always_latest=1)['link']
        before = self.ask(PM, link, always)
        self.assertIsNone(before[link][2])
        self.assertIsNone(before[always][0]['sha256'], 'what is known of the first version says nothing of this one')
        FILES[(SPACE, PLAN)] = b'%PDF another and longer plan'
        after = self.ask(PM, link, always)
        self.assertEqual(after[link][1](), (None, 'no_picture'))
        self.assertNotEqual(after[always][2], before[always][2])
        self.assertEqual((after[always][0]['size'], after[always][1]()[0].read()), (28, b'%PDF another and longer plan'))
        del FILES[(SPACE, PLAN)]
        gone = self.ask(PM, link, always)
        self.assertEqual((gone[link][1](), gone[always]), ((None, 'file_gone'), 'file_gone'))

    def test_a_slow_server_has_only_what_is_left_of_the_time(self):
        clock, asked = [100.0], []
        links_there = [send_link(always_latest=1)['link'], send_link(room=ROOM_OFFICE, always_latest=1)['link']]
        send, look = chat_send, links.propfind

        def slow(*more):
            clock[0] += 5
            return send(*more)

        def propfind(space_id, path, seconds=None):
            asked.append(seconds)
            clock[0] += 5
            return look(space_id, path)
        there = matrix.Bot(CHAT_URL, SERVER, BOT_TOKEN, send=slow)
        WAITS.clear()
        with mock.patch.object(inside, '_bot', lambda: there), mock.patch.object(drive_files, '_propfind', propfind), \
                mock.patch.object(inside, 'time', types.SimpleNamespace(monotonic=lambda: clock[0], time=time.time)):
            found = self.ask(SUP, *links_there)
        self.assertEqual((WAITS, asked), ([8, 3], []), 'the second question gets the rest, and Drive none after that')
        self.assertEqual(set(found.values()), {'drive_unavailable'})
        with mock.patch.object(inside, 'time', types.SimpleNamespace(monotonic=lambda: clock[0], time=time.time)), \
                mock.patch.object(drive_files, '_propfind', propfind):
            found = self.ask(SUP, *links_there)
        self.assertEqual(asked, [8, 3])
        self.assertFalse([one for one in found.values() if isinstance(one, str)])

    def test_looking_writes_nothing(self):
        link = send_link()['link']
        rows = len(base.TABLES[rules.EVENT])
        self.ask(PM, link)[link][1]()
        self.ask(ACCOUNTS, link)
        self.assertEqual(len(base.TABLES[rules.EVENT]), rows)


class NothingOfDriveOrTheBot(Site):
    def test_no_answer_kept_answer_or_log_names_drive_its_token_a_space_or_the_bots_token(self):
        answers = []
        base.as_user(SUP)
        answers += [api.places(), api.details(project='PROJ-1', path=PLAN)]
        answers += [send_link(), send_upload(), send_upload(room=ROOM_OFFICE, name='bill.pdf', content=b'%PDF bill')]
        answers.append(vars(open_link(PM, answers[-2]['link'])))
        base.as_user(SUP)
        answers.append(api.mine())
        answers.append(api.record(link=answers[2]['link']))
        # Refusals and failures, which write logs.
        links.DRIVE_DOWN[0] = True
        for call in (lambda: api.details(project='PROJ-1', path=PLAN), lambda: send_link(), lambda: send_upload(),
                     lambda: api.fetch(project='PROJ-1', path=PLAN)):
            base.code_of(call)
        answers.append(open_link(PM, answers[2]['link']))
        CHAT_DOWN[0] = True
        base.code_of(send_link)
        told = json.dumps([answers, links.KEPT, [str(entry) for entry in base.LOGGED], fake.local.response],
                          default=str)
        for secret in (links.DRIVE_URL, 'drive.internal', links.DRIVE_TOKEN, SPACE, COMPANY_SPACE, BOT_TOKEN,
                       CHAT_URL, 'synapse.internal', '/dav/'):
            self.assertNotIn(secret, told, secret)
        self.assertTrue(base.LOGGED, 'the failures were logged')
        # The bot's token goes to the chat server only, in the header.
        self.assertTrue(all(call[2] == 'Bearer ' + BOT_TOKEN and call[1].startswith(CHAT_URL) for call in CHAT_CALLS))


class DriveAndChatAtTheWire(unittest.TestCase):
    """One step lower: what `drive_files.store` asks of Drive, and what the bot asks of the chat server."""

    def setUp(self):
        setup()
        self.requests, self.status = [], 201
        outer = self

        class Response:
            content = b''
            headers = {'OC-FileId': SPACE + '!new'}

            def __init__(self, method):
                self.status_code = outer.status if method == 'PUT' else 201

        def request(method, url, headers=None, timeout=None, **more):
            self.requests.append((method, url, headers, more))
            return Response(method)

        for patch in (mock.patch.object(drive.requests, 'request', request),
                      mock.patch.object(drive, 'token', lambda: links.DRIVE_TOKEN)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_new_file_is_written_as_a_stream_and_never_over_an_existing_one(self):
        source = io.BytesIO(PHOTO)
        self.assertEqual(drive_files.store(SPACE, 'Chat (rooms)/site-a/2026-12/p.jpg', source, 'image/jpeg'),
                         SPACE + '!new')
        made = [url.rsplit('/dav/spaces/', 1)[1] for method, url, _, _ in self.requests if method == 'MKCOL']
        self.assertEqual(len(made), 3, 'each level of the folder')
        method, url, headers, more = self.requests[-1]
        self.assertEqual((method, headers['If-None-Match'], headers['Content-Type']), ('PUT', '*', 'image/jpeg'))
        self.assertIs(more['data'], source, 'the open file is handed on, not read into memory')
        self.assertTrue(url.endswith('/Chat%20%28rooms%29/site-a/2026-12/p.jpg'))
        self.status = 412
        with self.assertRaises(drive_files.FileThere):
            drive_files.store(SPACE, 'a/p.jpg', io.BytesIO(PHOTO))
        for wrong in ('../p.jpg', 'p.jpg', ''):
            with self.assertRaises(ValueError, msg=wrong):
                drive_files.store(SPACE, wrong, io.BytesIO(PHOTO))
        self.status = 500
        with self.assertRaises(drive.DriveError) as caught:
            drive_files.store(SPACE, 'a/b/p.jpg', io.BytesIO(PHOTO))
        self.assertNotIn('drive.internal', str(caught.exception))
        self.assertNotIn(links.DRIVE_TOKEN, str(caught.exception))

    def test_a_part_is_asked_of_drive_by_range_and_version_and_only_that_part_is_passed_on(self):
        outer = self

        class Ranged:
            def __init__(self, status, content_range, body):
                self.status_code, self.headers, self.body = status, {'Content-Range': content_range}, body

            def iter_content(self, size):
                yield self.body

            def close(self):
                outer.closed = True

        answers = [Ranged(206, 'bytes 10-19/100', b'x' * 10), Ranged(200, '', b'x' * 100),
                   Ranged(206, 'bytes 0-99/100', b'x' * 100), Ranged(206, 'bytes 10-19/100', b'x' * 9)]
        with mock.patch.object(drive, '_call', lambda method, url, auth, **more: (
                self.requests.append((method, url, more['headers'])), answers.pop(0))[1]), \
                mock.patch.object(drive, '_auth', lambda: 'Bearer x'):
            self.assertEqual(b''.join(drive_files.part(SPACE, 'a/b.mp4', 10, 19, 'etag-7')), b'x' * 10)
            self.assertEqual(self.requests[-1][2], {'Range': 'bytes=10-19', 'If-Match': '"etag-7"'})
            for _ in range(3):        # a whole file, another range, a short part: never passed on as the part
                with self.assertRaises(drive.DriveError):
                    b''.join(drive_files.part(SPACE, 'a/b.mp4', 10, 19, 'etag-7'))
        self.assertTrue(self.closed)

    def test_drives_412_and_404_for_a_part_become_a_changed_and_a_missing_file(self):
        for status, error in ((412, drive_files.FileChanged), (404, drive_files.FileGone)):
            answer = types.SimpleNamespace(status_code=status, headers={}, content=b'', close=lambda: None)
            with mock.patch.object(drive.requests, 'request', lambda *args, **more: answer), \
                    mock.patch.object(drive, '_auth', lambda: 'Bearer x'):
                with self.assertRaises(error, msg=status):
                    b''.join(drive_files.part(SPACE, 'a/b.mp4', 0, 9, 'etag-7'))

    def test_the_bot_reads_one_persons_place_and_the_rooms_address(self):
        chat = bot()
        self.assertEqual(chat.membership(ROOM_SITE, member(SUP)), 'join')
        self.assertEqual(chat.membership(ROOM_SITE, member(OTHER_SUP)), 'invite')
        self.assertIsNone(chat.membership(ROOM_SITE, member(ACCOUNTS)), 'never in it')
        self.assertEqual(chat.alias(ROOM_SITE), f'#site-site-1:{SERVER}')
        with self.assertRaises(matrix.ChatError) as caught:
            chat.membership(ROOM_ELSE, member(SUP))
        self.assertEqual(caught.exception.status, 403)
        self.assertNotIn(BOT_TOKEN, str(caught.exception))
        self.assertIn('/state/m.room.member/%40sup.a%3Achat.example.com', CHAT_CALLS[0][1])


class SwitchedOff(Site):
    def test_nothing_answers_while_the_switch_is_off(self):
        answer = send_upload()
        for features in ({}, {'file_links': False}, {'file_links': 'yes'}, {'drive_store': True, 'chat_rooms': True}):
            fake.conf['cloud_features'] = features
            base.as_user(SUP)
            for call in (api.places, lambda: api.details(project='PROJ-1', path=PLAN),
                         lambda: api.fetch(project='PROJ-1', path=PLAN),
                         lambda: api.fetch(project='PROJ-1', path=PLAN, start=0, version='etag-1'),
                         send_link, lambda: send_upload(),
                         lambda: api.chat_file(link=answer['link']),
                         lambda: api.chat_file(link=answer['link'], preview=1)):
                self.assertEqual(base.code_of(call), ('not_available', 'PermissionError'), features)
        self.assertEqual((self.sent, len(PUTS), len(link_rows())), ([], 1, 1))


class Wiring(unittest.TestCase):
    def test_every_call_needs_a_sign_in_and_none_commits_or_sleeps(self):
        source = (APP / 'file_links' / 'api.py').read_text(encoding='utf-8')
        self.assertNotIn('allow_guest', source)
        for call in ('places', 'details', 'fetch', 'chat_link', 'chat_upload', 'chat_file'):
            self.assertIn(f'\ndef {call}(', source)
        for name in ('inside.py', 'inside_rules.py', 'api.py', 'drive_files.py'):
            text = (APP / 'file_links' / name).read_text(encoding='utf-8')
            self.assertNotIn('frappe.db.commit(', text, name)
            self.assertNotIn('sleep(', text, name)
            self.assertNotIn('enqueue', text, name)
        self.assertNotIn('import frappe', (APP / 'file_links' / 'inside_rules.py').read_text(encoding='utf-8'),
                         'the rules run without Frappe')
        base.as_user('Guest')
        setup()
        for call in (api.places, api.details, api.fetch, api.chat_link, api.chat_upload, api.chat_file):
            self.assertEqual(base.code_of(call)[0], 'not_signed_in', call.__name__)

    def test_no_new_address_passes_the_sign_in_gateway(self):
        routes = (ROOT / 'deployment/config/proxy/cloud-native-clients.yaml').read_text(encoding='utf-8')
        for call in ('places', 'details', 'fetch', 'chat_link', 'chat_upload', 'chat_file'):
            self.assertNotIn(f'file_links.api.{call}', routes)

    def test_the_records_carry_the_room_the_person_and_the_new_settings(self):
        def fields(name):
            record = json.loads((APP / 'file_links/doctype' / name / f'{name}.json').read_text(encoding='utf-8'))
            self.assertEqual(sorted(record['field_order']), sorted(f['fieldname'] for f in record['fields']), name)
            return {f['fieldname']: f for f in record['fields']}

        link, event, settings = fields('file_link'), fields('file_link_event'), fields('file_link_settings')
        for name in ('inside_only', 'chat_room', 'chat_room_name'):
            self.assertEqual(link[name].get('read_only'), 1, name)
        for field in (link['chat_private'], event['opened_private']):
            self.assertEqual((field.get('permlevel'), field.get('hidden'), field.get('read_only')), (1, 1, 1), 'no role reads it')
        for name in ('file_link', 'file_link_event'):
            record = json.loads((APP / 'file_links/doctype' / name / f'{name}.json').read_text(encoding='utf-8'))
            self.assertFalse([p for p in record['permissions'] if p.get('permlevel')], name)
        self.assertIn('Chat', link['sent_through']['options'].split('\n'))
        self.assertEqual((event['opened_by']['options'], event['opened_by'].get('read_only')), ('User', 1))
        for spec in rules.SETTINGS:
            self.assertEqual(settings[spec['key']]['default'], str(spec['default']), spec['key'])
        for spec in rules.TEXT_SETTINGS:
            self.assertEqual(settings[spec['key']]['default'], spec['default'], spec['key'])
        self.assertEqual((settings[inside.SPACE_FIELD].get('hidden'), settings[inside.SPACE_FIELD].get('read_only')),
                         (1, 1), 'the company chat space is written by the code, not typed')

    def test_the_readme_and_the_guide_list_every_call_setting_and_refusal_code(self):
        readme = (APP / 'file_links' / 'README.md').read_text(encoding='utf-8')
        guide = (ROOT / 'docs/guides/files-and-links.md').read_text(encoding='utf-8')
        api_source = (APP / 'file_links' / 'api.py').read_text(encoding='utf-8')
        for call in ('places', 'details', 'fetch', 'chat_link', 'chat_upload', 'chat_file'):
            self.assertIn(f'| `{call}` (', readme, call)
            self.assertIn(f'`{call}`', guide, call)
        for code in sorted(inside_rules.MESSAGES):
            self.assertIn(f'`{code}`', readme, code)
            self.assertIn(f'`{code}`', guide, code)
            self.assertIn(code, api_source, code)
        for key in ('fetches_per_person_hour', 'previews_per_person_hour', 'chat_link_days', 'chat_files_per_person_day', 'chat_upload_mb', 'chat_refused_types',
                    'part_file_mb', 'part_mb', 'parts_per_person_hour'):
            self.assertIn(f'| `{key}` |', readme, key)
            self.assertIn(f'| `{key}` |', guide, key)
        self.assertIn(inside_rules.MESSAGE_KEY, readme)
        self.assertIn(inside_rules.CHAT_FOLDER, readme)


if __name__ == '__main__':
    unittest.main()
