"""Our own link page (P182) and the Drive file functions under it (P181): the rules, and the real
`file_links.service`, `api`, `public` and `drive_files` on the small Frappe of `test_phone_signup` (an in-memory
table store). Drive is stood in for at the two client functions (`drive_files._propfind`, `_open`), or one step
lower at `requests`; the request log is stood in for as in `test_number_check`.

These checks fail if a wrong, ended, revoked, locked or used-up link hands anything over; if a link allows more
downloads than it says; if a wrong one-time code is not counted, the link does not lock, or a code works twice or
after its time; if a file changed after the link was made is handed over (unless the link says "always the latest");
if the link's secret or a code is kept anywhere in clear (a record, a kept answer, the cache, a log); if Drive's
address, its token or the file's place reaches a visitor, the page or a log; if someone makes a link for a file they
may not read, or without a maker role; if the download record can be changed or deleted; if a rate limit does not
hold; if a setting leaves its range; or if the feature answers anything while its switch is off.
"""
import ast
import hashlib
import json
import sys
import types
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_phone_signup as base  # noqa: E402  (the small Frappe; imported as a module, so its tests run once, there)

from erpnext_drive_integrations.custom_hr import request_log  # noqa: E402
from erpnext_drive_integrations.drive_store import drive  # noqa: E402
from erpnext_drive_integrations.file_links import api, drive_files, guards, inside, public, rules, sent_files, service, times  # noqa: E402

fake = base.fake
# What the photo store's calls (whose access rule a link uses) import from Frappe besides the small Frappe's own.
base.utils.getdate = lambda value=None: (value or base.NOW[0]).date() if not isinstance(value, str) else value
base.utils.nowdate = lambda: str(base.NOW[0].date())
# The real time: `base.NOW` is what the site's clock shows in India, the zone of the small Frappe.
times.utc_now = lambda: base.NOW[0] - timedelta(hours=5, minutes=30)
base.DB.has_column = lambda self, doctype, column: True
APP = ROOT / 'erpnext_drive_integrations'
HR, SUP, OTHER_SUP, ACCOUNTS, ADMIN, RAVI = ('hrhead@example.com', 'sup@example.com', 'sup2@example.com',
                                             'accounts@example.com', 'admin@example.com', 'ravi@example.com')
DRIVE_URL, DRIVE_TOKEN = 'https://drive.internal.example.com', 'drive-app-token-0123456789'
SPACE = 'space-1$abc'
PLAN = 'North Yard/2026-12-01/plan.pdf'
PAYSLIP = 'North Yard/hr/payslip-november.pdf'
RECIPIENT = 'vendor@example.com'
FILES, DRIVE_DOWN, CALLS, KEPT, MAILS, MAIL_FAILS = {}, [False], [], [], [], [False]

# A record of this module is saved by its own service only (the small Frappe's own check is for sign-up).
_save, _insert = base.Doc.save, base.Doc.insert


def _checked(original):
    def run(self, ignore_permissions=False):
        if self.doctype in (rules.DOCTYPE, rules.EVENT):
            assert getattr(self.flags, 'file_links_service', False), 'changed around the service'
            self.flags.signup_service = True
        return original(self, ignore_permissions)
    return run


base.Doc.save, base.Doc.insert = _checked(_save), _checked(_insert)


def sql(query, params=(), pluck=False, **_):
    """custom_hr's two membership queries (the sites where a person is an enabled member, in some roles)."""
    assert 'tabField Site Member' in query
    user, roles = params[0], (params[1] if len(params) > 1 else None)
    sites = base.TABLES['Field Site']
    return sorted({m['parent'] for m in base.TABLES['Field Site Member'].values()
                   if m['user'] == user and m['enabled'] and (roles is None or m['team_role'] in roles)
                   and sites.get(m['parent'], {}).get('enabled')})


def sendmail(recipients=None, subject=None, message=None, **more):
    if MAIL_FAILS[0]:
        raise RuntimeError('the mail server said no')
    MAILS.append({'to': tuple(recipients), 'subject': subject, 'message': message, 'more': more})


def once(method, request_id, action, content=None, **_):
    """The request log, stood in for: the first answer is kept as JSON (as the real one keeps it) and given again."""
    for kept_id, kept in KEPT:
        if kept_id == (method, request_id):
            return dict(json.loads(kept), request_id=request_id, repeated=True)
    result = action()
    KEPT.append(((method, request_id), json.dumps(result, default=str)))
    return dict(result, request_id=request_id)


def propfind(space_id, path, seconds=None):
    """Drive's answer to a PROPFIND of one file, as oCIS writes it."""
    CALLS.append(('PROPFIND', space_id, path))
    if DRIVE_DOWN[0]:
        raise drive.DriveError('Drive could not be reached (ConnectionError).')
    if (space_id, path) not in FILES:
        raise drive.DriveError(f'Drive answered 404 for PROPFIND /dav/spaces/{space_id}/{path}.')
    content = FILES[(space_id, path)]
    return (f'<?xml version="1.0"?><d:multistatus xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns"><d:response>'
            f'<d:href>/dav/spaces/{space_id}/{path}</d:href><d:propstat><d:prop><d:resourcetype/>'
            f'<d:getcontentlength>{len(content)}</d:getcontentlength><d:getetag>"etag-{len(content)}"</d:getetag>'
            f'<oc:fileid>{space_id}!file-1</oc:fileid><oc:checksums><oc:checksum>SHA1:'
            f'{hashlib.sha1(content).hexdigest()} MD5:{hashlib.md5(content).hexdigest()} ADLER32:0</oc:checksum>'
            f'</oc:checksums><d:getcontenttype>application/pdf</d:getcontenttype></d:prop>'
            f'<d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>').encode()


def open_file(space_id, path):
    CALLS.append(('GET', space_id, path))
    if DRIVE_DOWN[0]:
        raise drive.DriveError('Drive could not be reached (ConnectionError).')
    if (space_id, path) not in FILES:
        raise drive.DriveError(f'Drive answered 404 for GET /dav/spaces/{space_id}/{path}.')
    content = FILES[(space_id, path)]
    for start in range(0, len(content), 7):
        yield content[start:start + 7]


def sha(content):
    return hashlib.sha256(content).hexdigest()


def setup(feature=True):
    base.reset()
    FILES.clear(), CALLS.clear(), KEPT.clear(), MAILS.clear()
    DRIVE_DOWN[0] = MAIL_FAILS[0] = False
    fake.db.sql = sql
    fake.sendmail = sendmail
    fake.conf['cloud_features'] = {'file_links': True} if feature else {}
    fake.conf['drive_store'] = {'url': DRIVE_URL, 'account': 'store@example.com', 'account_id': 'acc-1',
                                'token': DRIVE_TOKEN}
    base.HEADERS['User-Agent'] = 'Mozilla/5.0 (X11; Linux x86_64) Test/1.0'
    tables = base.TABLES
    tables[rules.DOCTYPE], tables[rules.EVENT] = {}, {}
    tables[rules.SETTINGS_DOCTYPE] = {rules.SETTINGS_DOCTYPE: {}}
    tables['Contact'] = {'CONT-1': {'name': 'CONT-1', 'email_id': 'Contact@Example.com'}}
    tables['Field Site'] = {'SITE-1': {'name': 'SITE-1', 'enabled': 1, 'project': 'PROJ-1', 'site_name': 'North Yard'},
                            'SITE-2': {'name': 'SITE-2', 'enabled': 1, 'project': 'PROJ-1', 'site_name': 'South Gate'}}
    tables['Field Site Member']['m3'] = {'name': 'm3', 'parent': 'SITE-2', 'parenttype': 'Field Site',
                                         'user': OTHER_SUP, 'team_role': 'Supervisor', 'enabled': 1}
    tables['Drive Project Space'] = {'dps1': {'name': 'dps1', 'project': 'PROJ-1', 'space_id': SPACE}}
    for name, roles in ((OTHER_SUP, ['Field Supervisor']), (ACCOUNTS, ['Accounts Manager'])):
        tables['User'][name] = {'name': name, 'email': name, 'enabled': 1, 'user_type': 'System User'}
        base.ROLES[name] = roles
    set_settings(maker_roles='System Manager\nHR Manager\nAccounts Manager\nField Supervisor')
    FILES[(SPACE, PLAN)] = b'%PDF plan of the north yard, revision A'
    FILES[(SPACE, PAYSLIP)] = b'%PDF payslip'
    FILES[(SPACE, 'South Gate/gate.pdf')] = b'%PDF gate'


def set_settings(**values):
    base.TABLES[rules.SETTINGS_DOCTYPE][rules.SETTINGS_DOCTYPE].update(values)


def make(user=SUP, path=PLAN, request_id=None, **more):
    base.as_user(user)
    args = dict(project='PROJ-1', path=path, for_whom='The vendor\'s site engineer',
                request_id=request_id or f'req-{len(KEPT):04d}-' + 'x' * 16)
    args.update(more)
    return api.make(**args)


def token_of(answer):
    return answer['address'].split('#', 1)[1]


def visitor(address='203.0.113.9'):
    base.as_user('Guest')
    fake.local.request_ip = address


def events(link):
    rows = [e for e in base.TABLES[rules.EVENT].values() if e['link'] == link]
    return [(e['kind'], e['outcome'], e['code']) for e in sorted(rows, key=lambda e: e['modified'])]


def code_from_mail():
    return rules.CODE.search(MAILS[-1]['message']).group(0)


def everything_kept():
    """Every place this server keeps something: the tables, the cache, the kept answers and the logs."""
    return json.dumps([base.TABLES, base.fake.cache.store, KEPT, [str(entry) for entry in base.LOGGED]], default=str)


class Site(unittest.TestCase):
    def setUp(self):
        setup()
        self.sent = []

        def response(spool, name, size):
            content = spool.read()
            spool.close()
            self.sent.append((name, size, content))
            return ('file', name, size, content)

        for patch in (mock.patch.object(request_log, 'once', once),
                      mock.patch.object(drive_files, '_propfind', propfind),
                      mock.patch.object(drive_files, '_open', open_file),
                      # What Drive's history gives is tested in test_sent_files.py; here it has nothing.
                      mock.patch.object(sent_files, 'sent_version', lambda *a, **k: False),
                      mock.patch.object(public, '_file_response', response),
                      # Any Drive call that is not one of the two client functions would need the token: none is made.
                      mock.patch.object(drive, '_call', side_effect=AssertionError('Drive called around the client'))):
            patch.start()
            self.addCleanup(patch.stop)


class TimeZone(Site):
    """The owner, 27 December 2026: another time zone of the site moves the end of no link and no code. System Settings
    get another zone: the site's clock jumps, the real time does not."""
    WEST, EAST = 'Pacific/Pago_Pago', 'Pacific/Kiritimati'      # 16.5 hours back, 8.5 hours forward

    def zone(self, name):
        for patch in (mock.patch.object(base.utils, 'get_system_timezone', lambda: name),
                      *(mock.patch.object(module, 'now_datetime', lambda: times.site(times.utc_now()))
                        for module in (service, inside))):
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_link_ends_when_it_was_to_end(self):
        for zone in (self.WEST, self.EAST):
            with self.subTest(zone=zone):
                self.doCleanups(), self.setUp()
                answer = make()
                token = token_of(answer)
                self.zone(zone)
                visitor()
                base.NOW[0] += timedelta(days=30) - timedelta(minutes=1)
                self.assertTrue(public.look(token)['ok'])
                self.assertEqual(service.sweep(), 0)
                self.assertEqual(public.download(token)[0], 'file')
                base.as_user(SUP)
                self.assertIn('address', api.mine()['links'][0])
                visitor()
                base.NOW[0] += timedelta(minutes=2)
                self.assertEqual(public.look(token)['code'], 'link_ended')
                self.assertEqual(public.download(token)['code'], 'link_ended')
                base.as_user(SUP)
                self.assertNotIn('address', api.mine()['links'][0])
                self.assertEqual(service.sweep(), 1)

    def test_a_code_lives_its_minutes(self):
        for zone in (self.WEST, self.EAST):
            for minutes, said in ((9, None), (11, 'code_expired')):
                with self.subTest(zone=zone, minutes=minutes):
                    self.doCleanups(), self.setUp()
                    token = token_of(make(path=PAYSLIP, recipient_email=RECIPIENT))
                    visitor()
                    public.send_code(token)
                    self.zone(zone)
                    base.NOW[0] += timedelta(minutes=minutes)
                    answer = public.download(token, code_from_mail())
                    self.assertEqual(answer['code'] if isinstance(answer, dict) else None, said)

    def test_people_read_the_site_s_time(self):
        answer = make(days=30)
        was = base.TABLES[rules.DOCTYPE][answer['link']]
        self.assertEqual((answer['valid_until'], was['expires_at']), ('2027-01-01 10:00:00', base.NOW[0] + timedelta(days=30)))
        self.zone(self.WEST)
        for _ in range(2):
            seen = api.mine()['links'][0]
            self.assertEqual((seen['valid_until'], seen['valid_text']),
                             ('2026-12-31 17:30:00', 'This link is valid for 30 days, until 31 December 2026.'))
            service.sweep()     # the Desk's list, and a version from before this, read the stored time
            self.assertEqual(str(was['expires_at']), '2026-12-31 17:30:00')
        self.assertNotIn('ends_utc', seen)

    def before_this(self, link):
        row = base.TABLES[rules.DOCTYPE][link]
        self.assertTrue(row.pop('ends_utc')), row.pop('code_ends_utc', None)
        return row

    def test_links_sent_before_the_update_keep_their_end(self):
        from erpnext_drive_integrations.file_links.patches import link_times
        token = token_of(make(path=PAYSLIP, recipient_email=RECIPIENT))
        visitor()
        public.send_code(token)
        row = next(iter(base.TABLES[rules.DOCTYPE].values()))
        good = (row['ends_utc'], row['code_ends_utc'])
        self.before_this(row['name'])
        over = make(days=1)['link']
        base.TABLES[rules.DOCTYPE][over]['state'] = 'Ended'
        self.before_this(over)
        link_times.execute()
        self.assertEqual((row['ends_utc'], row['code_ends_utc']), good)
        self.zone(self.WEST)
        link_times.execute()        # twice, and in another zone: nothing moves
        self.assertEqual((row['ends_utc'], row['code_ends_utc']), good)
        self.assertEqual(base.TABLES[rules.DOCTYPE][over]['state'], 'Ended')
        visitor()
        base.NOW[0] += timedelta(minutes=9)
        self.assertEqual(public.download(token, code_from_mail())[0], 'file')

    def test_summer_time_between_now_and_the_end(self):
        self.zone('Europe/Berlin')
        self.assertEqual(str(times.real('2027-07-01 12:00:00')), '2027-07-01 10:00:00')
        self.assertEqual(str(times.real('2027-01-01 12:00:00')), '2027-01-01 11:00:00')
        self.assertEqual(str(times.site('2027-07-01 10:00:00')), '2027-07-01 12:00:00')

    def test_between_the_deploy_and_the_migrate_links_work_as_before(self):
        asked = []
        real_all, real_value = fake.get_all, fake.db.get_value

        def value(doctype, filters, fields='name', **more):
            asked.extend(fields if isinstance(fields, (list, tuple)) else [fields])
            return real_value(doctype, filters, fields, **more)

        def every(doctype, **more):
            asked.extend(more.get('fields') or [])
            return real_all(doctype, **more)
        with mock.patch.object(base.DB, 'has_column', lambda *a: False), mock.patch.object(fake.db, 'get_value', value), \
                mock.patch.object(fake, 'get_all', every):
            answer = make()
            row = self.before_this(answer['link'])      # Frappe leaves out what the table has no column for
            visitor()
            self.assertTrue(public.look(token_of(answer))['ok'])
            base.as_user(SUP)
            self.assertIn('address', api.mine()['links'][0])
            api.record(answer['link'])
            service.sweep()
            self.assertNotIn('ends_utc', row)
            base.NOW[0] += timedelta(days=31)
            visitor()
            self.assertEqual(public.look(token_of(answer))['code'], 'link_ended')
        self.assertNotIn('ends_utc', asked)

    def test_a_link_made_by_the_older_version_after_the_migrate_is_put_right_within_the_hour(self):
        row = self.before_this(make()['link'])
        service.sweep()
        self.assertEqual(row['ends_utc'], times.utc_now() + timedelta(days=30))


class Rules(unittest.TestCase):
    def test_every_number_has_a_default_inside_its_range_and_a_value_outside_is_refused(self):
        for spec in rules.SETTINGS:
            self.assertTrue(spec['low'] <= spec['default'] <= spec['high'], spec['key'])
            self.assertEqual(rules.checked_setting(spec['key'], ''), spec['default'])
            for wrong in (spec['low'] - 1, spec['high'] + 1, 'many', 1.5, True):
                with self.assertRaises(ValueError, msg=(spec['key'], wrong)):
                    rules.checked_setting(spec['key'], wrong)
        # Written around the form: the default counts, the page does not break.
        values = rules.settings_from({'link_days': 100000, 'code_tries': 0, 'notice': '<script>x</script>'})
        self.assertEqual((values['link_days'], values['code_tries'], values['notice']), (30, 5, rules.NOTICE))
        # No link lasts for ever, and no setting says otherwise.
        self.assertLessEqual(rules.SETTING['link_days_max']['high'], 365)
        self.assertEqual(rules.OWNER_ONLY, ('code_minutes', 'code_tries', 'telegram_link_minutes'), 'the security numbers are the owner\'s')
        self.assertEqual(rules.owner_only_changed({'code_tries': 3}, {'code_tries': '5'}), ['code_tries'])
        self.assertEqual(rules.owner_only_changed({'code_tries': ''}, {}), [])

    def test_the_list_settings_have_limits_too(self):
        self.assertEqual(rules.checked_text('maker_roles', ' HR Manager \n\nHR Manager\nSystem Manager'),
                         'HR Manager\nSystem Manager')
        self.assertEqual(rules.checked_text('maker_roles', ''), '\n'.join(rules.MAKER_ROLES))
        with self.assertRaises(ValueError):
            rules.checked_text('maker_roles', '\n'.join(f'Role {i}' for i in range(21)))
        with self.assertRaises(ValueError):
            rules.checked_text('notice', 'two\nlines')
        with self.assertRaises(ValueError):
            rules.checked_text('notice', 'x' * 501)
        self.assertEqual(rules.pairs_problem(dict(rules.DEFAULTS)), None)
        self.assertTrue(rules.pairs_problem(dict(rules.DEFAULTS, link_days=91)))
        self.assertTrue(rules.pairs_problem(dict(rules.DEFAULTS, downloads=21)))

    def test_the_secret_and_the_code_are_kept_as_keyed_hashes_only(self):
        token = rules.token('key', 'seed')
        self.assertRegex(token, r'^[A-Za-z0-9_-]{43}$')
        self.assertEqual(token, rules.token('key', 'seed'))
        self.assertNotEqual(token, rules.token('another key', 'seed'), 'useless without the site\'s key')
        self.assertNotEqual(rules.token_digest('key', token), rules.token_digest('another key', token))
        self.assertNotIn(token, rules.token_digest('key', token))
        self.assertIsNone(rules.read_token(token + 'x'))
        self.assertIsNone(rules.read_token(None))
        self.assertNotEqual(rules.code_digest('key', 'link-a', '123456'), rules.code_digest('key', 'link-b', '123456'),
                            'a code is bound to its link')
        self.assertEqual(rules.new_code(7), '000007')
        self.assertEqual(rules.read_code(' 123 456 '), '123456')
        self.assertIsNone(rules.read_code('12345a'))

    def test_what_a_typed_code_is(self):
        now = base.NOW[0]
        kept = rules.code_digest('key', 'L', '123456')
        outcome = lambda sent, digest=kept, ends=now + timedelta(minutes=5): rules.code_outcome(  # noqa: E731
            sent, digest, ends, now, 'key', 'L')
        self.assertIsNone(outcome('123456'))
        self.assertEqual(outcome('123457'), 'wrong_code')
        self.assertEqual(outcome('abc'), 'wrong_code')
        self.assertEqual(outcome(''), 'code_needed')
        self.assertEqual(outcome('123456', digest=None), 'code_needed', 'no code was asked for yet')
        self.assertEqual(outcome('123456', ends=now - timedelta(seconds=1)), 'code_expired')

    def test_why_a_link_hands_nothing_over(self):
        now = base.NOW[0]
        later, earlier = now + timedelta(days=1), now - timedelta(seconds=1)
        self.assertIsNone(rules.refusal(rules.OPEN, later, now, 0, 1))
        self.assertEqual(rules.refusal(rules.OPEN, earlier, now, 0, 1), 'link_ended')
        self.assertEqual(rules.refusal(rules.ENDED, later, now, 0, 1), 'link_ended')
        self.assertEqual(rules.refusal(rules.REVOKED, later, now, 0, 1), 'link_revoked')
        self.assertEqual(rules.refusal(rules.LOCKED, later, now, 0, 1), 'link_locked')
        self.assertEqual(rules.refusal(rules.OPEN, later, now, 1, 1), 'download_limit')
        self.assertEqual(rules.refusal('Something else', later, now, 0, 1), 'link_ended')
        self.assertEqual(rules.refusal(rules.OPEN, None, now, 0, 1), 'link_ended', 'a link without an end is no link')
        self.assertEqual(rules.shown_state(rules.OPEN, earlier, now), 'ended')

    def test_what_the_maker_asks_stays_inside_the_settings(self):
        values = rules.settings_from({})
        self.assertEqual((rules.link_days(None, values), rules.link_days('7', values)), (30, 7))
        self.assertEqual(rules.downloads('', values), 5)
        for wrong in (0, 91, '-1', 'ever', True, 1.5):
            with self.assertRaises(rules.LinkError, msg=wrong) as caught:
                rules.link_days(wrong, values)
            self.assertEqual(caught.exception.code, 'days_out_of_range')
        with self.assertRaises(rules.LinkError):
            rules.downloads(21, values)
        with self.assertRaises(rules.LinkError):
            rules.for_whom(' ')
        with self.assertRaises(rules.LinkError):
            rules.email('not an address')
        self.assertEqual(rules.email(' Vendor@Example.com '), RECIPIENT)

    def test_a_sensitive_file_always_asks_for_the_code_and_a_code_needs_an_address(self):
        words = rules.lines(rules.settings_from({})['sensitive_words'])
        for path in ('hr/Payslip-November.pdf', 'Bank/letter.pdf', 'ids/AADHAAR_front.jpg', 'x/pan-card.png'):
            self.assertTrue(rules.sensitive(path, words), path)
        self.assertFalse(rules.sensitive('North Yard/2026-12-01/plan.pdf', words))
        self.assertTrue(rules.needs_code(False, True, RECIPIENT), 'the maker cannot switch it off')
        self.assertTrue(rules.needs_code(True, False, RECIPIENT))
        self.assertFalse(rules.needs_code(None, False, None))
        with self.assertRaises(rules.LinkError) as caught:
            rules.needs_code(False, True, None)
        self.assertEqual(caught.exception.code, 'email_needed')

    def test_what_the_record_keeps_of_a_visitor_is_cut_to_a_safe_shape(self):
        self.assertEqual(len(rules.user_agent('M' * 5000)), rules.USER_AGENT_MAX)
        self.assertEqual(rules.user_agent('Moz\r\nilla\x00 <b>'), 'Mozilla <b>')
        self.assertEqual(rules.address('203.0.113.9'), '203.0.113.9')
        self.assertEqual(rules.address('2001:db8::1'), '2001:db8::1')
        self.assertEqual(rules.address('203.0.113.9, <script>'), '')
        self.assertEqual(rules.mask_email(RECIPIENT), 'v***@example.com')
        self.assertEqual(rules.file_name('a/b/..\\"plan".pdf'), 'plan.pdf')
        self.assertEqual(rules.file_name('a/'), 'file')
        self.assertEqual(rules.valid_text(30, base.NOW[0].replace(year=2027, month=1, day=4)),
                         'This link is valid for 30 days, until 4 January 2027.')
        self.assertEqual(rules.address_of('https://erp.example.com/', 'T'), 'https://erp.example.com/file-link#T')

    def test_who_may_make_links_is_a_list_of_roles(self):
        self.assertTrue(rules.may_make(['HR Manager', 'Employee'], ['HR Manager']))
        self.assertFalse(rules.may_make(['Employee'], ['HR Manager']))
        self.assertFalse(rules.may_make([], []))


class DriveFiles(unittest.TestCase):
    """P181's two functions against a stand-in for `requests` (one step below the client functions)."""

    def setUp(self):
        setup()
        self.requests = []
        self.status, self.body = 207, propfind(SPACE, PLAN)
        outer = self

        class Response:
            status_code = property(lambda self: outer.status)
            content = property(lambda self: outer.body)
            headers = {}

            def iter_content(self, size):
                yield b'abc'
                yield b''
                yield b'def'

            def close(self):
                outer.requests.append('closed')

        def request(method, url, headers=None, timeout=None, **more):
            self.requests.append((method, url, headers, more))
            return Response()

        for patch in (mock.patch.object(drive.requests, 'request', request),
                      mock.patch.object(drive, 'token', lambda: DRIVE_TOKEN)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_resolve_answers_the_file_as_the_business_system_refers_to_it(self):
        found = drive_files.resolve(SPACE, '/' + PLAN)
        content = FILES[(SPACE, PLAN)]
        self.assertEqual(found, {'space_id': SPACE, 'path': PLAN, 'name': 'plan.pdf', 'file_id': SPACE + '!file-1',
                                 'size': len(content), 'etag': f'etag-{len(content)}', 'modified': '',
                                 'type': 'application/pdf', 'checksum': f'SHA1:{hashlib.sha1(content).hexdigest()} '
                                 f'MD5:{hashlib.md5(content).hexdigest()} ADLER32:0'})
        method, url, headers, more = self.requests[0]
        self.assertEqual((method, headers['Depth']), ('PROPFIND', '0'), 'one file, never a listing')
        self.assertTrue(url.startswith(DRIVE_URL + '/dav/spaces/'))
        self.assertIn(b'oc:checksums', more['data'])

    def test_a_folder_a_missing_file_and_a_path_that_leaves_the_space_are_not_files(self):
        self.body = self.body.replace(b'<d:resourcetype/>', b'<d:resourcetype><d:collection/></d:resourcetype>')
        with self.assertRaises(drive_files.FileGone):
            drive_files.resolve(SPACE, PLAN)
        self.status = 404
        with self.assertRaises(drive_files.FileGone):
            drive_files.resolve(SPACE, PLAN)
        with self.assertRaises(ValueError):
            drive_files.resolve(SPACE, '../other-space/secret.pdf')
        with self.assertRaises(ValueError):
            drive_files.resolve(SPACE, '')
        self.status, self.body = 207, b'not xml'
        with self.assertRaises(drive.DriveError):
            drive_files.resolve(SPACE, PLAN)

    def test_the_stream_is_read_in_pieces_and_stops_at_the_limit(self):
        self.status = 200
        self.assertEqual(b''.join(drive_files.stream(SPACE, PLAN)), b'abcdef')
        self.assertIs(self.requests[0][3]['stream'], True, 'never the whole file in memory')
        self.assertEqual(self.requests[-1], 'closed')
        self.assertEqual(drive_files.fingerprint(SPACE, PLAN), (sha(b'abcdef'), 6))
        with self.assertRaises(drive_files.TooLarge):
            list(drive_files.stream(SPACE, PLAN, limit_bytes=5))
        self.status = 404
        with self.assertRaises(drive_files.FileGone):
            list(drive_files.stream(SPACE, PLAN))

    def test_an_error_from_drive_names_neither_its_address_nor_its_token(self):
        self.status = 500
        for call in (lambda: drive_files.resolve(SPACE, PLAN), lambda: list(drive_files.stream(SPACE, PLAN))):
            with self.assertRaises(drive.DriveError) as caught:
                call()
            self.assertNotIn('drive.internal', str(caught.exception))
            self.assertNotIn(DRIVE_TOKEN, str(caught.exception))
            self.assertNotIn('Basic', str(caught.exception))


class Making(Site):
    def test_a_link_is_made_with_its_proof_and_its_secret_is_kept_nowhere(self):
        answer = make(recipient_email=RECIPIENT)
        content = FILES[(SPACE, PLAN)]
        self.assertEqual((answer['state'], answer['file_name'], answer['size'], answer['sha256']),
                         ('open', 'plan.pdf', len(content), sha(content)))
        self.assertEqual((answer['downloads_allowed'], answer['needs_code'], answer['always_latest']), (5, False, False),
                         'the defaults: five downloads, no code for an ordinary file, the exact version only')
        self.assertEqual(answer['valid_text'], 'This link is valid for 30 days, until 1 January 2027.')
        self.assertRegex(answer['address'], r'^https://erp\.example\.com/file-link#[A-Za-z0-9_-]{43}$')
        token = token_of(answer)
        row = base.TABLES[rules.DOCTYPE][answer['link']]
        self.assertEqual(row['token_digest'], rules.token_digest(service.secret(), token))
        self.assertEqual((row['made_by'], row['space_id'], row['path'], row['file_id']),
                         (SUP, SPACE, PLAN, SPACE + '!file-1'))
        self.assertNotIn(token, everything_kept(), 'not in the record, the kept answer, the cache or a log')
        self.assertNotIn(content.decode(), everything_kept(), 'the file\'s content is never kept')

    def test_a_repeat_of_the_request_makes_no_second_link_and_gives_the_same_address(self):
        first = make(request_id='req-same-' + 'a' * 16)
        again = make(request_id='req-same-' + 'a' * 16)
        self.assertEqual(len(base.TABLES[rules.DOCTYPE]), 1)
        self.assertEqual(again['address'], first['address'])
        self.assertTrue(again['repeated'])

    def test_nobody_makes_a_link_for_a_file_they_may_not_read(self):
        cases = [
            (ACCOUNTS, PLAN, 'no_access'),                    # holds a maker role, is in no site of the project
            (OTHER_SUP, PLAN, 'no_access'),                   # a member of another site of the same project
            (SUP, 'South Gate/gate.pdf', 'no_access'),        # the other site's folder
            (SUP, 'North Yard/../South Gate/gate.pdf', 'path_invalid'),
            (SUP, '', 'path_invalid'),
            (SUP, 'North Yard/missing.pdf', 'file_not_found'),
            (SUP, 'North Yard', 'file_not_found'),            # the site's folder itself is listed as missing
        ]
        for user, path, code in cases:
            self.assertEqual(base.code_of(lambda: make(user, path))[0], code, (user, path))
        self.assertEqual(base.code_of(lambda: make(SUP, PLAN, project='PROJ-2'))[0], 'no_access')
        self.assertEqual(base.TABLES[rules.DOCTYPE], {})
        self.assertEqual([c for c in CALLS if c[0] == 'GET'], [], 'not one byte was read for a refused link')

    def test_only_the_roles_in_the_setting_make_links_and_a_guest_never(self):
        set_settings(maker_roles='HR Manager')
        self.assertEqual(base.code_of(lambda: make(SUP))[0], 'not_allowed')
        self.assertEqual(make(HR)['state'], 'open')
        self.assertEqual(base.code_of(lambda: make('Guest')), ('not_signed_in', 'AuthenticationError'))
        self.assertEqual(base.code_of(lambda: make(RAVI))[0], 'not_allowed')

    def test_a_sensitive_file_asks_for_the_code_whatever_the_maker_says(self):
        self.assertEqual(base.code_of(lambda: make(path=PAYSLIP, needs_code=0))[0], 'email_needed')
        answer = make(path=PAYSLIP, needs_code=0, recipient_email=RECIPIENT)
        self.assertTrue(answer['needs_code'])
        # A contact's address counts when no address is typed.
        answer = make(path=PAYSLIP, contact='CONT-1')
        self.assertEqual(answer['recipient_email'], 'contact@example.com')
        self.assertEqual(base.code_of(lambda: make(contact='CONT-9'))[0], 'contact_not_found')

    def test_what_the_maker_asks_stays_inside_the_settings(self):
        self.assertEqual(base.code_of(lambda: make(days=91))[0], 'days_out_of_range')
        self.assertEqual(base.code_of(lambda: make(downloads=21))[0], 'downloads_out_of_range')
        self.assertEqual(base.code_of(lambda: make(for_whom=''))[0], 'for_whom_needed')
        self.assertEqual(base.code_of(lambda: make(recipient_email='nobody'))[0], 'email_invalid')
        answer = make(days=7, downloads=1)
        self.assertEqual((answer['downloads_allowed'], answer['valid_until']), (1, str(base.NOW[0] + timedelta(days=7))))
        set_settings(max_file_mb=1)
        FILES[(SPACE, 'North Yard/big.bin')] = b'x' * (1024 * 1024 + 1)
        self.assertEqual(base.code_of(lambda: make(path='North Yard/big.bin'))[0], 'file_too_large')

    def test_a_person_makes_only_so_many_links_a_day(self):
        set_settings(links_per_person_day=2)
        make(), make()
        self.assertEqual(base.code_of(lambda: make())[0], 'rate_limited')
        self.assertEqual(make(HR)['state'], 'open', 'counted per person')

    def test_drive_being_down_is_said_plainly_and_logged_without_its_address(self):
        DRIVE_DOWN[0] = True
        self.assertEqual(base.code_of(lambda: make())[0], 'drive_unavailable')
        self.assertNotIn('drive.internal', everything_kept())


class Visiting(Site):
    def link(self, **more):
        answer = make(**more)
        visitor()
        return answer, token_of(answer)

    def test_the_page_is_told_the_name_and_size_and_nothing_of_drive(self):
        answer, token = self.link()
        seen = public.look(token)
        self.assertEqual(seen, {'ok': True, 'name': 'plan.pdf', 'size': len(FILES[(SPACE, PLAN)]),
                                'valid_until': str(base.NOW[0] + timedelta(days=30)), 'needs_code': False,
                                'sent_to': '', 'colleagues': False, 'downloads_left': 5, 'always_latest': False, 'notice': rules.NOTICE})
        self.assertEqual(events(answer['link']), [('Look', 'ok', 'Not asked')])
        event = next(iter(base.TABLES[rules.EVENT].values()))
        self.assertEqual((event['address'], event['user_agent'], event['at']),
                         ('203.0.113.9', 'Mozilla/5.0 (X11; Linux x86_64) Test/1.0', base.NOW[0]))

    def test_a_wrong_secret_opens_nothing_and_says_the_same_for_every_wrong_one(self):
        answer, token = self.link()
        wrong = token[:-1] + ('A' if token[-1] != 'A' else 'B')
        for sent in (wrong, '', None, 'x' * 43, token + 'x', {'a': 1}, answer['link']):
            for call in (public.look, public.send_code, public.download):
                self.assertEqual(call(sent), {'ok': False, 'code': 'link_not_found',
                                              'message': rules.MESSAGES['link_not_found']}, sent)
        self.assertEqual(events(answer['link']), [])
        self.assertEqual(self.sent, [])

    def test_the_file_is_handed_over_through_the_business_system_and_counted(self):
        answer, token = self.link(downloads=2)
        self.assertEqual(public.download(token), ('file', 'plan.pdf', len(FILES[(SPACE, PLAN)]), FILES[(SPACE, PLAN)]))
        row = base.TABLES[rules.DOCTYPE][answer['link']]
        self.assertEqual((row['downloads_used'], row['last_download_at']), (1, base.NOW[0]))
        event = [e for e in base.TABLES[rules.EVENT].values() if e['kind'] == 'Download'][0]
        self.assertEqual((event['sha256'], event['size'], event['outcome']),
                         (sha(FILES[(SPACE, PLAN)]), len(FILES[(SPACE, PLAN)]), 'ok'))
        public.download(token)
        refused = public.download(token)
        self.assertEqual(refused['code'], 'download_limit')
        self.assertEqual(public.look(token)['code'], 'download_limit')
        self.assertEqual(len(self.sent), 2, 'two downloads were allowed and two were given')
        self.assertEqual(events(answer['link'])[-2:], [('Refused', 'download_limit', 'Not asked'),
                                                      ('Look', 'download_limit', 'Not asked')])

    def test_an_ended_link_is_refused_from_the_minute_it_ends(self):
        answer, token = self.link(days=1)
        base.NOW[0] += timedelta(days=1)
        self.assertTrue(public.look(token)['ok'], 'valid until the end of its last minute')
        base.NOW[0] += timedelta(seconds=1)
        for call in (public.look, public.send_code, public.download):
            self.assertEqual(call(token)['code'], 'link_ended')
        self.assertEqual(self.sent, [])
        # The hourly job marks it, so the Desk says what the page already answers.
        self.assertEqual(base.TABLES[rules.DOCTYPE][answer['link']]['state'], 'Open')
        self.assertEqual(service.sweep(), 1)
        self.assertEqual(base.TABLES[rules.DOCTYPE][answer['link']]['state'], 'Ended')
        self.assertEqual(service.sweep(), 0)
        base.as_user(SUP)
        self.assertNotIn('address', api.mine()['links'][0], 'an ended link\'s address is not given again')

    def test_a_revoked_link_hands_nothing_over(self):
        answer, token = self.link()
        base.as_user(OTHER_SUP)
        self.assertEqual(base.code_of(lambda: api.revoke(answer['link'], 'req-revoke-other-' + 'x' * 8))[0], 'not_found',
                         'somebody else\'s link reads as not found')
        base.as_user(SUP)
        self.assertEqual(api.revoke(answer['link'], 'req-revoke-mine-' + 'x' * 8)['state'], 'revoked')
        row = base.TABLES[rules.DOCTYPE][answer['link']]
        self.assertEqual((row['state'], row['revoked_by'], row['revoked_at']), ('Revoked', SUP, base.NOW[0]))
        self.assertEqual(base.code_of(lambda: api.revoke(answer['link'], 'req-revoke-again-' + 'x' * 8))[0], 'not_open')
        visitor()
        for call in (public.look, public.send_code, public.download):
            self.assertEqual(call(token)['code'], 'link_revoked')
        self.assertEqual(self.sent, [])

    def test_the_admin_revokes_any_link(self):
        answer, token = self.link()
        base.as_user(ADMIN)
        self.assertEqual(api.revoke(answer['link'], 'req-revoke-admin-' + 'x' * 8)['state'], 'revoked')

    def test_a_file_changed_after_the_link_was_made_is_refused(self):
        answer, token = self.link()
        FILES[(SPACE, PLAN)] = b'%PDF plan of the north yard, revision B'   # the same length, other content
        refused = public.download(token)
        self.assertEqual((refused['ok'], refused['code']), (False, 'file_changed'))
        self.assertEqual(self.sent, [])
        self.assertEqual(base.TABLES[rules.DOCTYPE][answer['link']]['downloads_used'], 0, 'a refusal uses no download')
        self.assertEqual(events(answer['link']), [('Refused', 'file_changed', 'Not asked')])
        FILES[(SPACE, PLAN)] += b' and more'
        self.assertEqual(public.download(token)['code'], 'file_changed')

    def test_a_link_that_says_always_the_latest_hands_over_the_new_version_and_records_its_fingerprint(self):
        answer, token = self.link(always_latest=1)
        FILES[(SPACE, PLAN)] = b'%PDF revision B'
        self.assertEqual(public.download(token)[3], b'%PDF revision B')
        event = [e for e in base.TABLES[rules.EVENT].values() if e['kind'] == 'Download'][0]
        self.assertEqual(event['sha256'], sha(b'%PDF revision B'), 'the record says what was really handed over')
        self.assertNotEqual(event['sha256'], answer['sha256'])

    def test_a_file_that_is_gone_or_a_drive_that_is_down_is_said_and_recorded(self):
        answer, token = self.link()
        DRIVE_DOWN[0] = True
        self.assertEqual(public.download(token)['code'], 'drive_unavailable')
        DRIVE_DOWN[0] = False
        del FILES[(SPACE, PLAN)]
        self.assertEqual(public.download(token)['code'], 'file_gone')
        self.assertEqual([e[1] for e in events(answer['link'])], ['drive_unavailable', 'file_gone'])

    def test_drives_address_token_and_the_files_place_reach_no_visitor_page_or_log(self):
        answer, token = self.link(path=PAYSLIP, recipient_email=RECIPIENT)
        said = [public.look(token), public.send_code(token), public.download(token, '000000'),
                public.download(token, code_from_mail())]
        DRIVE_DOWN[0] = True
        public.send_code(token)
        said += [public.download(token, code_from_mail()), public.look('x' * 43)]
        text = json.dumps(said, default=str) + json.dumps(MAILS, default=str) + str(base.LOGGED)
        page = (APP / 'www' / 'file_link.html').read_text(encoding='utf-8') + \
               (APP / 'www' / 'file_link.py').read_text(encoding='utf-8')
        for secret_thing in ('drive.internal', DRIVE_TOKEN, SPACE, 'North Yard', 'dav/spaces', 'store@example.com'):
            self.assertNotIn(secret_thing, text, secret_thing)
            self.assertNotIn(secret_thing, page, secret_thing)
        self.assertNotIn(DRIVE_TOKEN, everything_kept())
        self.assertNotIn('drive.internal', everything_kept().replace(json.dumps(fake.conf, default=str), ''))


class Codes(Site):
    def link(self, **more):
        answer = make(path=PAYSLIP, recipient_email=RECIPIENT, **more)
        visitor()
        return answer, token_of(answer)

    def test_the_code_goes_to_the_address_on_the_link_and_is_kept_nowhere(self):
        answer, token = self.link()
        seen = public.look(token)
        self.assertEqual((seen['needs_code'], seen['sent_to']), (True, 'v***@example.com'))
        self.assertEqual(public.download(token)['code'], 'code_needed', 'no file without the code')
        sent = public.send_code(token)
        self.assertEqual(sent, {'ok': True, 'sent_to': 'v***@example.com', 'minutes': 10})
        self.assertEqual(MAILS[-1]['to'], (RECIPIENT,))
        self.assertIs(MAILS[-1]['more']['delayed'], False)
        code = code_from_mail()
        self.assertNotIn(code, json.dumps(sent))
        self.assertNotIn(code, everything_kept(), 'only its keyed hash is kept')
        self.assertNotIn(RECIPIENT, json.dumps([seen, sent]), 'the page shows the address masked')
        self.assertEqual(public.download(token, code)[3], FILES[(SPACE, PAYSLIP)])
        self.assertEqual(events(answer['link']), [('Look', 'ok', 'Not asked'), ('Refused', 'code_needed', 'Not asked'),
                                                  ('Code sent', 'ok', 'Not asked'), ('Download', 'ok', 'Right')])

    def test_a_code_works_once_and_only_in_its_time(self):
        answer, token = self.link()
        public.send_code(token)
        code = code_from_mail()
        public.download(token, code)
        self.assertEqual(public.download(token, code)['code'], 'code_needed', 'used: a new one is asked for')
        public.send_code(token)
        base.NOW[0] += timedelta(minutes=10, seconds=1)
        self.assertEqual(public.download(token, code_from_mail())['code'], 'code_expired')
        self.assertEqual(len(self.sent), 1)
        # A new code ends the one before it.
        public.send_code(token)
        first = code_from_mail()
        public.send_code(token)
        second = code_from_mail()
        if first != second:
            self.assertEqual(public.download(token, first)['code'], 'wrong_code')
        self.assertEqual(public.download(token, second)[0], 'file')

    def test_wrong_codes_are_counted_and_the_link_locks(self):
        answer, token = self.link()
        public.send_code(token)
        right = code_from_mail()
        wrong = '000000' if right != '000000' else '111111'
        for left in (4, 3, 2, 1):
            refused = public.download(token, wrong)
            self.assertEqual((refused['code'], refused['tries_left']), ('wrong_code', left))
        refused = public.download(token, wrong)
        self.assertEqual((refused['code'], refused['tries_left']), ('link_locked', 0))
        row = base.TABLES[rules.DOCTYPE][answer['link']]
        self.assertEqual((row['state'], row['locked_at'], row['code_digest']), ('Locked', base.NOW[0], None))
        for call in (lambda: public.download(token, right), lambda: public.send_code(token), lambda: public.look(token)):
            self.assertEqual(call()['code'], 'link_locked', 'the right code comes too late')
        self.assertEqual(self.sent, [])
        self.assertEqual(events(answer['link'])[1:6], [('Wrong code', 'wrong_code', 'Wrong')] * 4
                         + [('Wrong code', 'link_locked', 'Wrong')])
        base.as_user(SUP)
        self.assertEqual(api.mine()['links'][0]['state'], 'locked')

    def test_a_right_code_starts_the_count_again_and_no_typed_code_is_not_a_try(self):
        set_settings(downloads=5)
        answer, token = self.link()
        public.send_code(token)
        right = code_from_mail()
        wrong = '000000' if right != '000000' else '111111'
        for _ in range(4):
            public.download(token, wrong)
        self.assertEqual(public.download(token, '')['code'], 'code_needed')
        self.assertEqual(public.download(token, right)[0], 'file')
        public.send_code(token)
        refused = public.download(token, wrong if code_from_mail() != wrong else '222222')
        self.assertEqual((refused['code'], refused['tries_left']), ('wrong_code', 4))

    def test_a_link_without_a_code_sends_none_and_a_failed_mail_is_said(self):
        plain = make()
        visitor()
        self.assertEqual(public.send_code(token_of(plain))['code'], 'code_not_needed')
        answer, token = self.link()
        MAIL_FAILS[0] = True
        self.assertEqual(public.send_code(token)['code'], 'mail_failed')
        self.assertIsNone(base.TABLES[rules.DOCTYPE][answer['link']].get('code_digest'))
        self.assertEqual(MAILS, [])

    def test_a_test_copy_mails_the_code_only_to_its_short_list_through_the_test_account(self):
        import sys
        import types
        sent = []
        respond = types.ModuleType('erpnext_drive_integrations.onboarding.respond')
        respond.send_test_form_email = lambda smtp, to, subject, html: sent.append((smtp['host'], to, subject, html))
        before = sys.modules.get(respond.__name__)
        sys.modules[respond.__name__] = respond
        fake.conf['cloud_test_copy'] = 1
        try:
            answer, token = self.link()
            self.assertEqual(public.send_code(token)['code'], 'mail_failed', 'no test account: nothing goes out')
            fake.conf['cloud_test_form_smtp'] = {'host': 'smtp.example.com'}
            self.assertEqual(public.send_code(token)['code'], 'mail_failed', 'not on the short list')
            fake.conf['cloud_test_mail_to'] = [' ' + RECIPIENT.upper() + ' ']
            self.assertIs(public.send_code(token)['ok'], True)
            self.assertEqual((len(sent), sent[0][0], sent[0][1]), (1, 'smtp.example.com', RECIPIENT))
            self.assertTrue(sent[0][2].startswith('[TEST] ') and 'TEST SYSTEM' in sent[0][3])
            self.assertTrue(rules.CODE.search(sent[0][3]))
            self.assertEqual(MAILS, [], 'never through the muted queue')
        finally:
            for key in ('cloud_test_copy', 'cloud_test_form_smtp', 'cloud_test_mail_to'):
                fake.conf.pop(key, None)
            if before is None:
                sys.modules.pop(respond.__name__, None)
            else:
                sys.modules[respond.__name__] = before

    def test_the_tries_setting_is_the_one_that_counts(self):
        set_settings(code_tries=3)
        answer, token = self.link()
        public.send_code(token)
        wrong = '000000' if code_from_mail() != '000000' else '111111'
        self.assertEqual([public.download(token, wrong)['code'] for _ in range(3)],
                         ['wrong_code', 'wrong_code', 'link_locked'])


class Limits(Site):
    def link(self, **more):
        answer = make(**more)
        visitor()
        return answer, token_of(answer)

    def test_looks_are_limited_by_address_and_by_link(self):
        set_settings(looks_per_address_hour=10, looks_per_link_hour=12)
        answer, token = self.link()
        for _ in range(10):
            self.assertTrue(public.look(token)['ok'])
        self.assertEqual(public.look(token)['code'], 'rate_limited')
        self.assertEqual(public.look('x' * 43)['code'], 'rate_limited', 'guessing secrets is limited as well')
        visitor('203.0.113.10')
        self.assertTrue(public.look(token)['ok'])
        self.assertTrue(public.look(token)['ok'])
        self.assertEqual(public.look(token)['code'], 'rate_limited', 'twelve looks at one link, from anywhere')
        self.assertEqual(len(events(answer['link'])), 12, 'a refused flood writes no record rows')

    def test_download_tries_are_limited_by_address_and_by_link(self):
        set_settings(downloads_per_address_hour=5, downloads_per_link_hour=6, downloads=20)
        answer, token = self.link()
        for _ in range(5):
            self.assertEqual(public.download(token)[0], 'file')
        self.assertEqual(public.download(token)['code'], 'rate_limited')
        visitor('203.0.113.10')
        self.assertEqual(public.download(token)[0], 'file')
        self.assertEqual(public.download(token)['code'], 'rate_limited')
        self.assertEqual(len(self.sent), 6)

    def test_one_link_mails_only_so_many_codes_an_hour(self):
        set_settings(codes_per_link_hour=2)
        answer = make(path=PAYSLIP, recipient_email=RECIPIENT)
        visitor()
        token = token_of(answer)
        self.assertTrue(public.send_code(token)['ok'])
        self.assertTrue(public.send_code(token)['ok'])
        self.assertEqual(public.send_code(token)['code'], 'rate_limited')
        self.assertEqual(len(MAILS), 2)


class Record(Site):
    def test_the_maker_and_the_admin_read_the_record_and_nobody_else(self):
        answer = make()
        visitor()
        public.look(token_of(answer))
        public.download(token_of(answer))
        base.as_user(SUP)
        seen = api.record(answer['link'])
        self.assertEqual([(e['kind'], e['outcome'], e['address']) for e in seen['events']],
                         [('Look', 'ok', '203.0.113.9'), ('Download', 'ok', '203.0.113.9')])
        self.assertEqual(seen['events'][1]['sha256'], answer['sha256'])
        self.assertNotIn('address', seen['link'])
        text = json.dumps(seen, default=str)
        self.assertNotIn(token_of(answer), text)
        self.assertNotIn('token_seed', text)
        base.as_user(ADMIN)
        self.assertEqual(len(api.record(answer['link'])['events']), 2)
        for user in (OTHER_SUP, HR):
            base.as_user(user)
            self.assertEqual(base.code_of(lambda: api.record(answer['link']))[0], 'not_found', user)
        self.assertEqual(base.code_of(lambda: api.record('no-such-link'))[0], 'not_found')

    def test_my_links_are_mine_only_and_carry_the_address_while_open(self):
        mine = make()
        make(HR, for_whom='The auditor')
        base.as_user(SUP)
        listed = api.mine()
        self.assertEqual([(l['link'], l['address']) for l in listed['links']], [(mine['link'], mine['address'])])
        self.assertFalse(listed['more'])
        # The admin reading somebody's link through the record gets no address either.
        base.as_user(ADMIN)
        self.assertEqual(api.mine()['links'], [])

    def test_the_download_record_cannot_be_changed_or_deleted_and_a_link_only_by_its_service(self):
        def doc(new, service_flag):
            flags = {'file_links_service': service_flag}
            return types.SimpleNamespace(flags=types.SimpleNamespace(get=flags.get), is_new=lambda: new)

        guards.event_write(doc(new=True, service_flag=True))            # written once, by the service
        for new, flag in ((False, True), (True, False), (False, False)):
            with self.assertRaises(fake.PermissionError, msg=(new, flag)):
                guards.event_write(doc(new, flag))
        guards.link_write(doc(new=False, service_flag=True))
        with self.assertRaises(fake.PermissionError):
            guards.link_write(doc(new=False, service_flag=False))
        with self.assertRaises(fake.PermissionError):
            guards.keep(doc(False, True))
        # The record classes call exactly these.
        for folder, calls in (('file_link', ('guards.link_write(self)', 'guards.keep(self)')),
                              ('file_link_event', ('guards.event_write(self)', 'guards.keep(self)'))):
            source = (APP / 'file_links' / 'doctype' / folder / f'{folder}.py').read_text(encoding='utf-8')
            for call in calls:
                self.assertIn(call, source, folder)
            record = json.loads((APP / 'file_links' / 'doctype' / folder / f'{folder}.json').read_text(encoding='utf-8'))
            self.assertEqual(record['permissions'], [{'role': 'System Manager', 'read': 1, 'report': 1}],
                             'nobody writes or deletes it in the Desk')
            for field in record['fields']:
                if field['fieldtype'] not in ('Section Break', 'Column Break'):
                    self.assertEqual(field.get('read_only'), 1, field['fieldname'])
        # The service itself never saves a row of the record a second time.
        source = (APP / 'file_links' / 'service.py').read_text(encoding='utf-8')
        self.assertEqual(source.count('EVENT'), source.count('EVENT,') + source.count("'doctype': EVENT")
                         + source.count('(EVENT, filters'), 'the record is only inserted and listed')

    def test_the_link_record_has_no_field_for_the_secret_or_the_code_in_clear(self):
        record = json.loads((APP / 'file_links/doctype/file_link/file_link.json').read_text(encoding='utf-8'))
        names = [f['fieldname'] for f in record['fields']]
        for name in ('token', 'secret', 'code', 'content', 'address', 'url'):
            self.assertNotIn(name, names)
        for name in ('token_digest', 'code_digest', 'sha256', 'size', 'space_id', 'path', 'file_id'):
            self.assertIn(name, names)
        by_name = {f['fieldname']: f for f in record['fields']}
        self.assertEqual(by_name['token_digest'].get('unique'), 1)
        for name in ('token_seed', 'token_digest', 'code_digest'):
            self.assertEqual(by_name[name].get('hidden'), 1)


class SwitchedOff(Site):
    def test_nothing_answers_while_the_switch_is_off_and_it_is_off_unless_switched_on(self):
        answer = make()
        token = token_of(answer)
        for features in ({}, {'file_links': False}, {'file_links': 'yes'}, {'drive_store': True}):
            fake.conf['cloud_features'] = features
            visitor()
            for call in (public.look, public.send_code, public.download):
                self.assertEqual(call(token), {'ok': False, 'code': 'not_available',
                                               'message': rules.MESSAGES['not_available']}, features)
            base.as_user(SUP)
            for call in (lambda: make(), api.mine, lambda: api.revoke(answer['link'], 'req-off-' + 'x' * 16),
                         lambda: api.record(answer['link'])):
                self.assertEqual(base.code_of(call), ('not_available', 'PermissionError'), features)
            self.assertEqual(service.sweep(), 0)
        self.assertEqual(self.sent, [])
        self.assertEqual(events(answer['link']), [])

    def test_the_app_loads_the_feature_only_when_its_switch_is_true(self):
        source = (APP / 'hooks.py').read_text(encoding='utf-8')
        tree = ast.parse(source)
        scope = {}
        for node in tree.body:
            if (isinstance(node, ast.FunctionDef) and node.name == '_feature_enabled') or (
                    isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') == '_OFF_UNLESS_ON'):
                exec(compile(ast.Module([node], []), 'hooks', 'exec'), scope)
        enabled = scope['_feature_enabled']
        self.assertFalse(enabled('file_links', {}))
        self.assertFalse(enabled('file_links', {'file_links': False}))
        self.assertFalse(enabled('file_links', {'file_links': 1}))
        self.assertTrue(enabled('file_links', {'file_links': True}))
        self.assertTrue(enabled('drive_store', {}), 'the other features keep their default')
        self.assertIn('"phone_app", "file_links", ', source, 'it is in the feature loop')
        self.assertIn('File Links', (APP / 'modules.txt').read_text(encoding='utf-8').splitlines())


class SettingsRecord(unittest.TestCase):
    def setUp(self):
        setup()
        from erpnext_drive_integrations.custom_hr import access
        from erpnext_drive_integrations.file_links.doctype.file_link_settings.file_link_settings import (
            FileLinkSettings)
        self.owner = [False]
        patch = mock.patch.object(access, 'is_owner', lambda: self.owner[0])
        patch.start()
        self.addCleanup(patch.stop)
        base.TABLES['Role'] = {r: {'name': r} for r in ('System Manager', 'HR Manager', 'Accounts Manager')}

        class Form(FileLinkSettings):
            def __init__(self, **values):
                self.values = values

            def get(self, key, default=None):
                return self.values.get(key, default)

            def set(self, key, value):
                self.values[key] = value
        self.Form = Form

    def test_a_save_fills_the_defaults_and_refuses_what_is_outside_the_limits(self):
        form = self.Form()
        form.validate()
        self.assertEqual({k: form.values[k] for k in rules.DEFAULTS}, rules.DEFAULTS)
        self.assertEqual(form.values['notice'], rules.NOTICE)
        for wrong in ({'link_days': 366}, {'link_days': 60, 'link_days_max': 30}, {'downloads': 0},
                      {'max_file_mb': 2001}, {'notice': 'x' * 501}, {'maker_roles': 'No Such Role'}):
            with self.assertRaises(fake.ValidationError, msg=wrong):
                self.Form(**wrong).validate()

    def test_only_the_owner_changes_the_codes_minutes_and_tries(self):
        with self.assertRaises(fake.PermissionError):
            self.Form(code_tries=3).validate()
        with self.assertRaises(fake.PermissionError):
            self.Form(code_minutes=60).validate()
        self.Form(link_days=10).validate()
        self.owner[0] = True
        self.Form(code_tries=3, code_minutes=60).validate()


class Wiring(unittest.TestCase):
    def test_only_the_page_and_its_three_calls_pass_the_sign_in_gateway(self):
        import yaml
        http = yaml.safe_load((ROOT / 'deployment/config/proxy/cloud-native-clients.yaml').read_text())['http']
        mine = {n: r for n, r in http['routers'].items() if 'file-link' in n or
                ('file_link' in r['rule'] and 'file-request' not in n)}   # those: tests/test_file_requests.py
        call = '/api/method/erpnext_drive_integrations.file_links.public.'
        expect = {'cloud-native-file-link-page': (rules.PAGE_PATH, 'GET'),
                  'cloud-native-file-link-look': (call + 'look', 'POST'),
                  'cloud-native-file-link-code': (call + 'send_code', 'POST'),
                  'cloud-native-file-link-download': (call + 'download', 'POST')}
        self.assertEqual(sorted(mine), sorted(expect))
        for name, (path, method) in expect.items():
            rule = ' '.join(mine[name]['rule'].split())
            self.assertIn(f'Path(`{path}`)', rule)
            self.assertIn(f'Method(`{method}`)', rule)
            self.assertNotIn('PathPrefix', rule)
            self.assertEqual(mine[name]['middlewares'], ['cloud-native-clean-headers'])
        source = (APP / 'file_links' / 'public.py').read_text(encoding='utf-8')
        self.assertEqual(source.count("allow_guest=True, methods=['POST']"), 3, 'every open call has its route')
        self.assertNotIn('allow_guest', (APP / 'file_links' / 'api.py').read_text(encoding='utf-8'),
                         'the Desk and app calls need a sign-in')
        hooks = (APP / 'file_links' / 'hooks.py').read_text(encoding='utf-8')
        self.assertIn("{'from_route': '/file-link', 'to_route': 'file_link'}", hooks)
        self.assertIn('file_links.service.sweep', hooks)

    def test_the_page_carries_no_data_and_sends_the_secret_only_in_a_request_body(self):
        page = (APP / 'www' / 'file_link.html').read_text(encoding='utf-8')
        self.assertIn('location.hash', page, 'the secret is in the fragment, which is never sent in a request line')
        self.assertNotIn('location.search', page)
        self.assertIn('credentials: "omit"', page, 'the same for a visitor and for someone signed in')
        self.assertIn('noindex', page)
        self.assertIn('no-referrer', page)
        self.assertNotIn('{{', page, 'nothing is filled in by the server')
        self.assertNotIn('{%', page)
        self.assertNotIn('innerHTML', page, 'what the server says is shown as text')
        self.assertNotIn('/assets/', page, 'the page needs no other address of the site')
        for call in ('look', 'send_code', 'download'):
            self.assertIn(f'"{call}"', page)

    def test_a_file_is_always_sent_as_a_download_and_no_call_commits_or_sleeps(self):
        source = (APP / 'file_links' / 'public.py').read_text(encoding='utf-8')
        self.assertIn("mimetype='application/octet-stream'", source)
        self.assertIn('attachment; filename*=UTF-8', source)
        self.assertIn("'nosniff'", source)
        for name in ('service.py', 'api.py', 'public.py', 'drive_files.py', 'guards.py', 'rules.py'):
            text = (APP / 'file_links' / name).read_text(encoding='utf-8')
            self.assertNotIn('frappe.db.commit(', text, name)
            self.assertNotIn('sleep(', text, name)
        self.assertNotIn('import frappe', (APP / 'file_links' / 'rules.py').read_text(encoding='utf-8'),
                         'the rules run without Frappe')

    def test_the_readme_and_the_guide_list_every_setting_and_refusal_code(self):
        readme = (APP / 'file_links' / 'README.md').read_text(encoding='utf-8')
        guide = (ROOT / 'docs/guides/files-and-links.md').read_text(encoding='utf-8')
        for spec in rules.SETTINGS:
            self.assertIn(f"| `{spec['key']}` | {spec['default']} | {spec['low']} to {spec['high']} |", readme,
                          spec['key'])
            self.assertIn(f"`{spec['key']}`", guide, spec['key'])
        for spec in rules.TEXT_SETTINGS:
            self.assertIn(f"| `{spec['key']}` |", readme, spec['key'])
            self.assertIn(f"`{spec['key']}`", guide, spec['key'])
        codes = set(rules.MESSAGES) | {'not_signed_in', 'not_allowed', 'no_access', 'path_invalid', 'file_not_found',
                                       'for_whom_needed', 'email_invalid', 'email_needed', 'contact_not_found',
                                       'days_out_of_range', 'downloads_out_of_range', 'not_found', 'not_open'}
        service_source = (APP / 'file_links' / 'service.py').read_text(encoding='utf-8')
        for code in sorted(codes):
            self.assertIn(f'`{code}`', readme, code)
            self.assertIn(f'`{code}`', guide, code)
            self.assertIn(f'`{code}`', service_source, code)


if __name__ == '__main__':
    unittest.main()
