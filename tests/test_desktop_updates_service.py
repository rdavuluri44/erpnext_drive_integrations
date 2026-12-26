"""The approval of a Windows update from the administrator's computer to the file the PCs read (P198), with the real calls of
P364, the real guard and signature check, on the fake site of `test_computer_changes`; and which PCs get no updates.

These checks fail if a list comes out that no phone that counts approved; if the ERP publishes what the PCs would refuse;
if a new phone lets itself in; if two approvals follow the same list; or if a pause is lost in the next version."""
import base64
import dataclasses
import datetime
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_computer_changes as changes  # noqa: E402

gates, fake, api, presence = changes.gates, changes.fake, changes.api, changes.presence
from erpnext_drive_integrations.custom_hr import app_settings, ownership  # noqa: E402
from erpnext_drive_integrations.desktop_updates import api as updates, pcs, products, rules, service  # noqa: E402

ADMIN, ADMIN2, PERSON = changes.ADMIN, changes.ADMIN2, changes.PERSON
RID = 'p198-request-{:08d}'.format
WHY = 'the build of this week'
PC = 'ab' * 16


def build(version, phones, **more):
    return json.dumps(dict({'v': 1, 'product': 'stand-in', 'channel': 'stable', 'version': version, 'engine': '156.0.8078.159',
                            'phones': rules.digest(rules.written(phones)),
                            'package': {'name': f'wc-{version}.zip', 'size': 1000, 'sha256': rules.digest(version.encode())}}, **more))


class Site(changes.Computer):
    def setUp(self):
        super().setUp()
        self.tables.update({service.RELEASES: {}, service.LISTS: {}, pcs.CLIENT: {}, 'System Alert': {}})
        self.requests = 0
        utc = mock.patch.object(service, '_utc', side_effect=lambda: gates.NOW[0].replace(
            microsecond=0, tzinfo=datetime.timezone.utc))
        cint = mock.patch.object(gates.utils, 'cint', lambda v: int(v or 0), create=True)
        ini = mock.patch.dict(gates.SETTINGS, {'windows_update_alert_days': 7, 'update_approval_remind_days': 15,
                                               'windows_client_name': 'Example Desktop', 'chat_calls_outside': 'no'})
        self.defaults = {}
        kept = mock.patch.object(fake.db, 'get_default', side_effect=self.defaults.get, create=True)
        keeps = mock.patch.object(fake.db, 'set_default', side_effect=self.defaults.__setitem__, create=True)
        for patch in (utc, cint, ini, kept, keeps):
            patch.start()
            self.addCleanup(patch.stop)
        self.keep()

    def new_row(self, values):
        if values['doctype'] not in (service.RELEASES, service.LISTS):
            return super().new_row(values)
        table, doc = self.tables[values['doctype']], types.SimpleNamespace(flags=types.SimpleNamespace(), name=None)

        def insert(ignore_permissions=False):
            assert doc.flags.field_service is True
            self.number += 1
            doc.name = f"{values['product']}-{values['version']}" if 'version' in values else f'LIST-{self.number}'
            table[doc.name] = gates.Bag(dict.fromkeys(service.ROW), **{**values, 'name': doc.name, 'creation': gates.NOW[0]})
            return doc
        doc.insert = insert
        return doc

    def get_value(self, doctype, filters, field=None, as_dict=False, for_update=False, order_by=None, **_):
        if doctype not in self.tables or doctype in (changes.CHANGE, changes.LOG):
            return super().get_value(doctype, filters, field, as_dict, for_update)
        found = self.rows(doctype, filters)
        if order_by:
            found.sort(key=lambda row: row[order_by.split()[0]], reverse=order_by.endswith('desc'))
        if not found:
            return None
        return found[0].copy() and gates.Bag(found[0]) if isinstance(field, (list, tuple)) else found[0].get(field)

    def rows(self, doctype, filters):
        if doctype not in (pcs.CLIENT, 'System Alert'):
            return super().rows(doctype, filters)
        test = {'is': lambda a, b: bool(a), '<': lambda a, b: a is not None and a < b, '>=': lambda a, b: (a or 0) >= b,
                'like': lambda a, b: a.startswith(b.rstrip('%')), '!=': lambda a, b: a != b}
        filters = {'name': filters} if isinstance(filters, str) else filters
        return [row for row in self.tables[doctype].values() if all(
            test[want[0]](row.get(k), want[1]) if isinstance(want, list) else row.get(k) == want for k, want in filters.items())]

    def get_all(self, doctype, filters=None, fields=None, pluck=None, order_by=None, limit=None, **more):
        if doctype not in self.tables or doctype in (changes.CHANGE, changes.LOG):
            return super().get_all(doctype, filters, fields, pluck, **more)
        found = self.rows(doctype, filters or {})
        if order_by:
            found.sort(key=lambda row: row[order_by.split()[0]], reverse=order_by.endswith('desc'))
        return [row[pluck] for row in found] if pluck else [gates.Bag({f: row.get(f) for f in fields}) for row in found]

    def sign(self, body, request_id, **more):
        """As the app: the time with its zone, which the PCs need."""
        real = gates.signed
        with mock.patch.object(gates, 'signed', lambda key, kind, document: real(
                key, kind, dict(document, signed_at=document['signed_at'] + '+00:00'))):
            return super().sign(body, request_id, **more)

    # ---------- the steps ----------
    def begin(self):
        self.owner = True
        made = self.request(updates.first_phones, 'windows', 'stand-in')
        self.owner = False
        return made['trusted_phones']

    def approve(self, started, user=ADMIN, **other):
        """The phone: scans, reads, signs exactly what it was shown."""
        self.phone(user)
        shown = self.request(api.computer_change, started['change'])
        self.requests += 1
        body = dict(page=shown['page'], key=shown['key'], value=shown['value'], reason=shown['reason'], before=shown['before'],
                    computer_request=started['change'], request_id=RID(self.requests))
        body.update(other)
        self.sign(body, RID(self.requests))
        try:
            return shown, self.request(api.admin_setting_set, **body)
        finally:
            self.back_to(user)

    def release(self, version, phones, **more):
        self.request(updates.add_release, 'windows', build(version, phones))
        self.later(minutes=1)
        return self.approve(self.request(updates.start_release, 'windows', version, WHY, **more))

    def out(self):
        """What a PC reads: (list, the phones after the chain), each approval checked as the PC does."""
        head, line, data = service.published('windows').split(b'\n')
        self.assertEqual(head.decode(), rules.HEAD)
        envelope, phones = json.loads(line), self.config['phones']
        for link in envelope['chain']:
            listed = json.loads(base64.b64decode(link['list']))
            self.check(link['approval'], phones, rules.PHONES, rules.shown_phones(listed))
            phones = listed['phones']
        found = json.loads(data)
        self.check(envelope['approval'], phones, rules.RELEASE, rules.shown_release(found))
        return found, phones

    def check(self, said, phones, key, shown):
        self.assertIn(rules.check(said['signed'], said['signature'], base64.b64decode(said['body']), phones, key, shown), phones)


for _name in [n for n in dir(changes.Computer) if n.startswith('test')]:
    setattr(Site, _name, None)


class AnUpdate(Site):
    def setUp(self):
        super().setUp()
        self.config = self.begin()

    def test_the_whole_way(self):
        self.assertIsNone(service.published('windows'))
        shown, answer = self.release('1.0.0', self.config)
        code = rules.code(rules.digest(b'1.0.0'))
        self.assertEqual(shown['value'].split('\n')[:4], ['stand-in 1.0.0', f'Code {code}', 'Channel stable', 'Pause: none'])
        self.assertEqual((shown['before'], shown['default'], answer['code']), ('', '', 'done'))
        self.assertIsNotNone(shown['label'])
        found, _phones = self.out()
        self.assertEqual((found['version'], found['serial']), ('1.0.0', int(gates.NOW[0].replace(
            tzinfo=datetime.timezone.utc).timestamp())))
        shown, _answer = self.release('1.1.0', self.config)
        self.assertEqual(shown['before'].split('\n')[0], 'stand-in 1.0.0')
        self.assertEqual(self.out()[0]['version'], '1.1.0')
        log = [r['subject'] for r in self.records if r['doctype'] == 'Activity Log']
        self.assertTrue(any('approved for the Windows client: stand-in 1.1.0' in line for line in log), log)
        self.assertEqual((self.values[changes.KEY], self.saves), ('3', 0), 'no setting is touched')
        seen = self.request(updates.overview, 'windows')
        self.assertEqual((seen['out']['version'], seen['out']['phone_removed'], len(seen['releases'])), ('1.1.0', False, 2))

    def test_what_was_typed_stays_in_the_erp(self):
        """The list lies on a public server: what an administrator typed is not in it, for a release or a change of phones."""
        typed = ['Our bank asked for it', 'Meera is on leave']
        self.later(minutes=1)
        self.approve(self.request(updates.start_phones, 'windows', typed[0], add=ADMIN2))
        self.request(updates.add_release, 'windows', build('1.0.0', self.config))
        self.later(minutes=1)
        shown, _answer = self.approve(self.request(updates.start_release, 'windows', '1.0.0', typed[1]))
        self.assertEqual(shown['reason'], service.REASON)
        envelope = json.loads(service.published('windows').split(b'\n')[1])
        said = [envelope['approval'], *(link['approval'] for link in envelope['chain'])]
        self.assertEqual(len(said), 2)
        for approval in said:
            body = json.loads(base64.b64decode(approval['body']))
            self.assertEqual(body['reason'], service.REASON)
            for text in typed:
                self.assertNotIn(text, json.dumps(body))
        self.assertEqual([row.reason for row in self.tables[service.LISTS].values() if row.approval], typed)
        log = [r['subject'] + str(r.get('content')) for r in self.records if r['doctype'] == 'Activity Log']
        for text in typed:
            self.assertTrue(any(text in line for line in log), log)

    def test_the_list_is_no_call_for_a_guest(self):
        self.release('1.0.0', self.config)
        wrappers = types.SimpleNamespace(Response=lambda data, **more: types.SimpleNamespace(data=data, headers={}, **more))
        with mock.patch.dict(sys.modules, {'werkzeug': types.ModuleType('werkzeug'), 'werkzeug.wrappers': wrappers}):
            answer = self.request(updates.published, 'windows')
        self.assertEqual((answer.data, answer.status), (service.published('windows'), 200))
        self.computer(PERSON)
        self.turned_away('not_allowed', updates.published, 'windows')
        self.assertNotIn('allow_guest', Path(updates.__file__).read_text('utf-8'))

    def test_the_copy_for_the_update_server(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(fake.conf):
            self.assertEqual(service.write_published(), {'state': 'off'})
            fake.conf[service.FOLDER] = 'relative'
            with self.assertRaises(ValueError):
                service.write_published()
            fake.conf[service.FOLDER] = os.path.join(folder, 'missing')     # a mount that is not there: never made here
            with self.assertRaises(FileNotFoundError):
                service.write_published()
            fake.conf[service.FOLDER] = folder
            self.assertEqual(service.write_published(), {'state': 'on', 'windows': 'nothing approved'})
            self.assertEqual(os.listdir(folder), [])
            self.release('1.0.0', self.config)
            place = Path(folder, 'windows', 'updates.list')
            self.assertEqual(service.write_published()['windows'], 'written')
            self.assertEqual(place.read_bytes(), service.published('windows'))
            self.assertEqual(service.write_published()['windows'], 'the same')
            before = place.read_bytes()
            self.release('1.1.0', self.config)
            with mock.patch.object(service.os, 'replace', side_effect=OSError('the power went')), self.assertRaises(OSError):
                service.write_published()
            self.assertEqual((place.read_bytes(), os.listdir(place.parent)), (before, ['updates.list']), 'whole, and nothing left over')
            self.assertEqual(service.write_published()['windows'], 'written')
            self.assertEqual(place.read_bytes(), service.published('windows'))

    def test_nothing_without_the_phone(self):
        self.request(updates.add_release, 'windows', build('1.0.0', self.config))
        started = self.request(updates.start_release, 'windows', '1.0.0', WHY)
        self.assertIsNone(service.published('windows'))
        body = dict(page=rules.PAGE, key=rules.RELEASE, value=started['value'], reason=started['reason'], before='',
                    computer_request=started['change'], request_id=RID(90))
        self.sign(body, RID(90), signer=changes.KEYS[ADMIN])
        self.turned_away('phone_only', api.admin_setting_set, **body)      # the computer itself
        self.phone()
        body['request_id'] = RID(91)
        self.sign(body, RID(91), signer=changes.KEYS[ADMIN2])
        self.turned_away('signature_invalid', api.admin_setting_set, **body)
        self.assertIsNone(service.published('windows'))

    def test_not_what_was_shown(self):
        self.request(updates.add_release, 'windows', build('1.0.0', self.config))
        started = self.request(updates.start_release, 'windows', '1.0.0', WHY)
        with self.assertRaises(Exception):
            self.approve(started, value=started['value'].replace('1.0.0', '1.0.1'))
        self.assertEqual(fake.local.response.get('code'), 'change_mismatch')
        # Someone changed what waits: the phone's text and the list no longer agree, and nothing goes out.
        row, = self.rows(service.LISTS, {'state': 'Waiting'})
        self.tables[service.LISTS][row.name]['list_text'] = row.list_text.replace('1.0.0', '6.6.6')
        with self.assertRaises(Exception):
            self.approve(started)
        self.assertEqual(fake.local.response.get('code'), 'approval_other')
        self.assertIsNone(service.published('windows'))

    def test_the_first_phones_made_again(self):
        self.later(minutes=1)
        again = self.begin()
        self.turned_away('release_phones', updates.add_release, 'windows', build('1.0.0', self.config))
        self.config = again
        self.release('1.0.0', again)
        self.assertEqual(self.out()[0]['version'], '1.0.0')

    def test_the_computer_is_refused(self):
        for text, code in (('x', 'release_invalid'), (build('1.0.0', self.config, channel='trial'), 'release_trial'),
                           (build('1.0.0', self.config, product='other'), 'product_invalid'),
                           (build('1.0.0', dict(self.config, serial=5)), 'release_phones')):
            self.turned_away(code, updates.add_release, 'windows', text)
        self.turned_away('release_unknown', updates.start_release, 'windows', '1.0.0', WHY)
        self.release('1.1.0', self.config)
        other = json.loads(build('1.1.0', self.config))
        other['package']['sha256'] = '0' * 64
        self.turned_away('release_exists', updates.add_release, 'windows', json.dumps(other))
        self.request(updates.add_release, 'windows', build('1.0.0', self.config))
        self.turned_away('release_older', updates.start_release, 'windows', '1.0.0', WHY)
        self.turned_away('day_invalid', updates.start_release, 'windows', '1.1.0', WHY, too_old_after='soon')
        self.turned_away('reason_needed', updates.start_release, 'windows', '1.1.0', '')
        self.turned_away('phones_exist', self.begin)
        self.owner = False
        self.turned_away('owner_only', updates.first_phones, 'windows', 'stand-in')
        self.computer(PERSON)
        for call in (lambda: updates.overview('windows'), lambda: updates.add_release('windows', 'x'), lambda: updates.start_release('windows', '1.1.0', WHY),
                     lambda: updates.start_phones('windows', WHY)):
            self.turned_away('not_allowed', call)
        self.computer(ADMIN2)
        self.turned_away('phone_not_trusted', updates.start_release, 'windows', '1.1.0', WHY)
        self.turned_away('phone_not_trusted', updates.start_phones, 'windows', WHY, add=ADMIN2)   # nobody lets themselves in

    def test_a_pause_and_its_end(self):
        self.release('1.0.0', self.config)
        shown, _answer = self.release('1.0.0', self.config, paused=1)
        self.assertIn('Pause: every version', shown['value'].split('\n'))
        self.assertTrue(self.out()[0]['paused'])
        self.turned_away('pause_invalid', updates.start_release, 'windows', '1.0.0', WHY)
        shown, _answer = self.release('1.1.0', self.config)
        self.assertIn('Pause: every version older than 1.1.0', shown['value'].split('\n'))
        self.assertEqual((self.out()[0].get('paused'), self.out()[0]['paused_below']), (None, '1.1.0'))
        self.release('1.2.0', self.config)
        self.assertEqual(self.out()[0]['paused_below'], '1.1.0')
        self.later(days=50)
        self.computer(ADMIN)
        shown, _answer = self.release('1.2.0', self.config)     # again before its 60 days end: the same code
        self.assertIn('Code ' + rules.code(rules.digest(b'1.2.0')), shown['value'])

    def test_a_false_alarm(self):
        """It frees the paused version and nothing older: what was paused before for a flaw stays named in this list and in every later one."""
        self.release('1.0.0', self.config)
        self.release('1.0.0', self.config, paused=1)
        self.release('1.1.0', self.config)      # the fix: everything older is bad for good
        old = service.published('windows')
        self.release('1.1.0', self.config, paused=1, too_old_after='2030-01-31')
        self.request(updates.add_release, 'windows', build('1.2.0', self.config))
        for more in (dict(paused_below='none'), dict(paused_below='1.0.0'), dict(paused=1)):
            self.turned_away('pause_invalid', updates.start_release, 'windows', '1.1.0', WHY, false_alarm=1, **more)
        self.turned_away('pause_invalid', updates.start_release, 'windows', '1.2.0', WHY, false_alarm=1)
        shown, _answer = self.release('1.1.0', self.config, false_alarm=1, too_old_after='2030-01-31')
        self.assertIn('Pause: every version older than 1.1.0', shown['value'].split('\n'))
        self.assertIn('Pause: every version, and later still every version older than 1.1.0', shown['before'].split('\n'))
        found = self.out()[0]
        self.assertEqual((found.get('paused'), found['paused_below'], found['too_old_after']), (None, '1.1.0', '2030-01-31'))
        self.assertGreater(found['serial'], json.loads(old.split(b'\n')[2])['serial'], 'a PC takes no older list after it')
        self.turned_away('pause_invalid', updates.start_release, 'windows', '1.1.0', WHY, false_alarm=1)    # nothing is paused now
        self.release('1.2.0', self.config)
        self.assertEqual(self.out()[0]['paused_below'], '1.1.0')
        # a pause of a version before any flaw was known leaves nothing behind when it was a false alarm
        self.assertIsNone(rules.lowest_good({'version': '1.0', 'paused': True}, '1.0', False, True))

    def test_a_pause_while_a_new_version_waits(self):
        self.release('1.0.0', self.config)
        self.request(updates.add_release, 'windows', build('1.1.0', self.config))
        self.release('1.0.0', self.config, paused=1)
        self.assertTrue(self.out()[0]['paused'])
        self.release('1.1.0', self.config)
        self.assertEqual((self.out()[0].get('paused'), self.out()[0]['paused_below']), (None, '1.1.0'))

    def test_what_is_shown_is_what_is_signed(self):
        self.request(updates.add_release, 'windows', build('1.0.0', self.config))
        self.tables[service.RELEASES]['windows-1.0.0'].update(code='AAAA-AAAA-AAAA-AAAA', version='9.9.9')    # changed in the records
        seen, = self.request(updates.overview, 'windows')['releases']
        self.assertEqual((seen['version'], seen['code']), ('1.0.0', rules.code(rules.digest(b'1.0.0'))))
        self.tables[service.RELEASES]['windows-1.0.0'].update(version='1.0.0')
        started = self.request(updates.start_release, 'windows', '1.0.0', WHY)
        self.assertIn('Code ' + seen['code'], started['value'].split('\n'))

    def test_the_first_phone_without_a_product_name(self):
        def first():
            self.owner = True
            try:
                return self.request(updates.first_phones, 'windows')['trusted_phones']['product']
            finally:
                self.owner = False
        self.assertEqual(first(), 'stand-in', 'made again it keeps its name')
        self.tables[service.LISTS].clear()
        self.assertEqual(first(), 'ExampleDesktop')
        self.tables[service.LISTS].clear()
        with mock.patch.dict(fake.conf, {service.NAME: 'wc-prod'}):
            self.assertEqual(first(), 'wc-prod')
        self.tables[service.LISTS].clear()
        for shown in ('\u0928\u092e', 'Thin Client', 'x'):
            with mock.patch.dict(gates.SETTINGS, windows_client_name=shown):
                self.owner = True
                self.turned_away('product_invalid', updates.first_phones, 'windows')
                self.owner = False

    def test_the_reminder_goes_to_the_administrators(self):
        def night():
            self.alerts.clear()
            pcs.approvals_daily()
            return [(a, k.get('state', 'open')) for a, k in self.alerts]
        self.assertEqual(night(), [])
        self.release('1.0.0', self.config)
        end = gates.NOW[0] + datetime.timedelta(days=60)
        self.later(days=44)
        self.assertEqual(night(), [])
        self.later(days=1)
        text = f'Approve version 1.0.0 again before {end.day} {pcs.MONTHS[end.month - 1]}. After that, PCs stop getting updates.'
        self.assertEqual(night(), [(('update-approval-windows', 'Updates of the Windows client', text), 'open')])
        self.tables['System Alert']['A'] = gates.Bag(name='A', alert_key='custom_hr:update-approval-windows', status='Open')
        self.later(days=20)
        self.assertEqual([state for _a, state in night()], ['open'], 'it does not close itself because the day has passed')
        self.computer(ADMIN)
        self.release('1.0.0', self.config)
        self.assertEqual([state for _a, state in night()], ['resolved'])

    def test_calls_with_other_servers_changed(self):
        def told():
            self.alerts.clear()
            pcs.calls_changed()
            return [a[1:] for a, _k in self.alerts]
        self.assertEqual(told(), [])
        said = 'Calls with people on other Matrix servers was changed. It takes effect after the server has been updated.'
        for value, wanted in (('yes', [(said, '')]), ('yes', []), ('no', [(said, '')]), ('no', [])):
            with mock.patch.dict(gates.SETTINGS, chat_calls_outside=value):
                self.assertEqual(told(), wanted)
        self.assertLessEqual(len(said), 140, 'an alert takes no longer title')

    def test_what_the_page_is_told(self):
        seen = lambda: self.request(updates.overview, 'windows')
        self.assertEqual((seen()['name'], seen()['out'], seen()['releases']), ('Example Desktop', None, []))
        self.assertEqual([(each['user'], each['code']) for each in seen()['others']],
                         [(ADMIN2, rules.phone_code(rules.plain_key(changes.KEYS[ADMIN2][1])))], 'not the person who asks')
        self.release('1.0.0', self.config)
        self.assertEqual([(r['version'], r['known'], 'release_text' in r) for r in seen()['releases']], [('1.0.0', True, False)])
        told = lambda: (seen()['out']['ending'], seen()['out']['over'])
        self.assertEqual(told(), (False, False))
        for days, wanted in ((44, (False, False)), (1, (True, False)), (14, (True, False)), (1, (False, True))):
            self.later(days=days)
            self.computer(ADMIN)
            self.assertEqual(told(), wanted, days)
        with mock.patch.dict(self.tables[service.RELEASES]['windows-1.0.0'], release_text=build('1.0.0', dict(self.config, serial=5))):
            self.assertFalse(seen()['releases'][0]['known'])

    def test_the_settings_of_the_page(self):
        days, name = (app_settings.BY_KEY[key] for key in ('update_approval_remind_days', 'windows_client_name'))
        self.assertEqual((days.default, days.low, days.high, days.owner_only, days.phone), (15, 7, 30, False, False))
        self.assertEqual((name.default, name.owner_only, name.phone, name.range_text()), ('ERP Desktop', False, False, 'up to 60 characters'))
        for bad in ('x' * 61, 'a<b', 'a' + chr(10) + 'b'):
            with self.assertRaises(app_settings.SettingError):
                app_settings.check(name, bad)

    def test_two_at_the_same_moment(self):
        self.request(updates.start_phones, 'windows', WHY, add=ADMIN2)
        started = self.request(updates.start_phones, 'windows', WHY, add=ADMIN2)
        self.approve(started)
        self.request(updates.add_release, 'windows', build('1.0.0', self.config))
        first = self.request(updates.start_release, 'windows', '1.0.0', WHY)
        self.computer(ADMIN2)
        second = self.request(updates.start_release, 'windows', '1.0.0', 'the same, by another')
        self.approve(second, ADMIN2)
        self.back_to(ADMIN)
        with self.assertRaises(Exception):
            self.approve(first)
        self.assertEqual(fake.local.response.get('code'), 'stale_decision')

    def test_phones_come_and_go(self):
        self.release('1.0.0', self.config)
        self.turned_away('person_invalid', updates.start_phones, 'windows', WHY, add=PERSON)
        self.turned_away('nothing_to_change', updates.start_phones, 'windows', WHY, add=ADMIN)
        own, theirs = (rules.phone_code(rules.plain_key(changes.KEYS[who][1])) for who in (ADMIN, ADMIN2))
        self.turned_away('phones_invalid', updates.start_phones, 'windows', WHY, remove=own)     # the last one stays
        self.later(minutes=1)
        shown, _answer = self.approve(self.request(updates.start_phones, 'windows', WHY, add=ADMIN2))
        self.assertIn(f'Phone {theirs}', shown['value'].split('\n'))
        self.assertNotIn(f'Phone {theirs}', shown['before'])
        self.assertEqual(len(self.out()[1]), 2)
        self.later(minutes=1)
        self.computer(ADMIN2)
        self.approve(self.request(updates.start_phones, 'windows', WHY, remove=own), ADMIN2)
        with self.assertRaises(rules.RuleError):     # 1.0.0 was approved on the phone that is gone
            self.out()
        self.assertTrue(self.request(updates.overview, 'windows')['out']['phone_removed'])
        self.approve(self.request(updates.start_release, 'windows', '1.0.0', WHY), ADMIN2)
        self.assertEqual(len(self.out()[1]), 1)
        self.computer(ADMIN)
        self.turned_away('phone_not_trusted', updates.start_release, 'windows', '1.0.0', WHY)

    def test_what_nobody_approved_goes(self):
        self.request(updates.add_release, 'windows', build('1.0.0', self.config))
        self.request(updates.start_release, 'windows', '1.0.0', WHY)
        self.later(hours=25)
        service.purge()
        self.assertEqual([r.state for r in self.tables[service.LISTS].values()], ['Approved'])


class WhoCounts(Site):
    """A phone in the list, and the person it belongs to."""

    def setUp(self):
        super().setUp()
        self.config = self.begin()
        self.release('1.0.0', self.config)
        self.later(minutes=1)
        self.approve(self.request(updates.start_phones, 'windows', WHY, add=ADMIN2))
        self.later(minutes=1)
        self.request(updates.add_release, 'windows', build('1.1.0', self.config))

    def pause(self, *who):
        patch = mock.patch.object(ownership, 'current', return_value={
            'owner': None, 'admins': [ADMIN, ADMIN2], 'paused': {user: {} for user in who}})
        patch.start()
        self.addCleanup(patch.stop)

    def new_phone(self, user):
        """The old phone is lost: the sign-in service knows another one for this person now."""
        patch = mock.patch.dict(changes.KEYS, {user: gates.key_pair()})
        patch.start()
        self.addCleanup(patch.stop)

    def role_gone(self, user=ADMIN2):
        self.users[user].roles = []

    def disabled(self, user=ADMIN2):
        self.users[user].enabled = 0

    def test_who_may_no_longer_neither_starts_nor_approves(self):
        for name, stop, code in (('role gone', self.role_gone, 'not_allowed'), ('disabled', self.disabled, 'account_disabled'),
                                 ('paused', lambda: self.pause(ADMIN2), 'admin_paused')):
            with self.subTest(name):
                self.computer(ADMIN2)
                before = service.published('windows')
                started = self.request(updates.start_release, 'windows', '1.1.0', WHY)     # still an administrator
                roles, enabled = self.users[ADMIN2].roles, self.users[ADMIN2].enabled
                stop()
                self.back_to(ADMIN2)
                self.assertEqual(len(self.rows(service.LISTS, {'state': 'Approved'})), 3, 'the key is still in the list')
                self.turned_away(code, updates.start_release, 'windows', '1.1.0', WHY)
                self.turned_away(code, updates.start_phones, 'windows', WHY, remove='x')
                self.phone(ADMIN2)
                body = dict(page=rules.PAGE, key=rules.RELEASE, value=started['value'], reason=started['reason'],
                            before=started['before'], computer_request=started['change'], request_id=RID(70))
                self.sign(body, RID(70))
                self.turned_away(code, api.admin_setting_set, **body)
                self.assertEqual(service.published('windows'), before)
                self.users[ADMIN2].roles, self.users[ADMIN2].enabled = roles, enabled
                self.later(minutes=1)

    def test_nobody_paused_is_added(self):
        own = rules.phone_code(rules.plain_key(changes.KEYS[ADMIN2][1]))
        self.approve(self.request(updates.start_phones, 'windows', WHY, remove=own))
        self.pause(ADMIN2)
        self.turned_away('person_invalid', updates.start_phones, 'windows', WHY, add=ADMIN2)

    def test_a_phone_without_an_administrator_is_marked_and_told(self):
        def seen():
            return {row['user']: row['administrator'] for row in self.request(updates.overview, 'windows')['phones']}

        def names():
            return sorted(row['name'] for row in self.request(updates.overview, 'windows')['phones'])

        def night():
            self.alerts.clear()
            pcs.phones_daily()
            return [(a, k.get('state', 'open')) for a, k in self.alerts]
        code = rules.phone_code(rules.plain_key(changes.KEYS[ADMIN2][1]))
        self.assertEqual(seen(), {ADMIN: True, ADMIN2: True})
        self.assertEqual(night(), [])
        self.role_gone()
        self.assertEqual(seen(), {ADMIN: True, None: False})
        (args, state), = night()
        who = ownership.full_name(ADMIN2)
        self.assertEqual((args[1:], state), (('Updates of the Windows client', f"{who}'s phone still approves updates, but {who} is no longer an "
                                              'administrator. Take the phone off the list.'), 'open'))
        self.assertEqual(names(), sorted([ownership.full_name(ADMIN), who]), 'the page can still say whose it is')
        self.tables['System Alert']['A'] = gates.Bag(name='A', alert_key='custom_hr:' + args[0], status='Open')
        # the sign-in service does not answer: neither a new alert nor an end of this one
        with mock.patch.object(service, '_phones_of_administrators', side_effect=fake.ValidationError('down')):
            self.assertEqual(night(), [])
            self.assertEqual({row['administrator'] for row in self.request(updates.overview, 'windows')['phones']}, {None})
        self.approve(self.request(updates.start_phones, 'windows', WHY, remove=code))
        self.assertEqual([state for _a, state in night()], ['resolved'])

    def test_a_phone_is_not_said_to_be_of_no_administrator_when_that_is_not_so(self):
        def night():
            self.alerts.clear()
            pcs.phones_daily()
            return [a[2] for a, _k in self.alerts]
        self.pause(ADMIN2)
        self.assertEqual(night(), [f'{ownership.full_name(ADMIN2)}: phone_paused'])

    def test_an_administrator_with_a_new_phone(self):
        who, code = ownership.full_name(ADMIN2), rules.phone_code(rules.plain_key(changes.KEYS[ADMIN2][1]))
        self.new_phone(ADMIN2)
        pcs.phones_daily()
        self.assertEqual([a[2] for a, _k in self.alerts], [f'{who}: phone_replaced'])
        self.alerts.clear()
        for row in self.tables[service.LISTS].values():
            row.pop('people', None)     # a list from before the names were kept
        pcs.phones_daily()
        self.assertEqual([a[2] for a, _k in self.alerts], [f'{code}: phone_unknown'])

    def test_whose_phone_it_is_stays_with_the_server(self):
        self.assertEqual(self.defaults, {}, "Frappe gives its defaults to everybody who opens the Desk")
        code = lambda user: rules.phone_code(rules.plain_key(changes.KEYS[user][1]))
        newest = max((row for row in self.tables[service.LISTS].values() if row.kind == 'Phones'), key=lambda row: row.serial)
        self.assertEqual(json.loads(newest.people), {code(ADMIN): ADMIN, code(ADMIN2): ADMIN2})
        self.assertNotIn(ADMIN2.encode(), service.published('windows').split(b'\n')[2])
        self.assertNotIn(ADMIN2, newest.list_text)
        doctype = json.loads((Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations/cloud_integrations/doctype/desktop_update_list/desktop_update_list.json').read_text('utf-8'))
        field, = [f for f in doctype['fields'] if f['fieldname'] == 'people']
        self.assertEqual((field['permlevel'], field['hidden']), (1, 1))
        self.approve(self.request(updates.start_phones, 'windows', WHY, remove=code(ADMIN2)))
        newest = max((row for row in self.tables[service.LISTS].values() if row.kind == 'Phones'), key=lambda row: row.serial)
        self.assertEqual(json.loads(newest.people), {code(ADMIN): ADMIN})

    def test_a_lost_phone_goes_while_nobody_can_say_whose_phones_there_are(self):
        code = rules.phone_code(rules.plain_key(changes.KEYS[ADMIN2][1]))
        started = self.request(updates.start_phones, 'windows', WHY, remove=code)
        with mock.patch.object(service, '_phones_of_administrators', side_effect=fake.ValidationError('down')):
            self.assertEqual(self.approve(started)[1]['code'], 'done')
            self.assertEqual([row['name'] for row in self.request(updates.overview, 'windows')['phones']], [ownership.full_name(ADMIN)])

    def test_the_page_knows_when_every_phone_is_lost(self):
        seen = lambda: self.request(updates.overview, 'windows')
        self.assertEqual((seen()['lost'], seen()['you']), (False, {'owner': False, 'phone': rules.phone_code(rules.plain_key(changes.KEYS[ADMIN][1]))}))
        self.disabled()
        self.assertFalse(seen()['lost'])
        self.new_phone(ADMIN)
        self.owner = True
        self.assertEqual((seen()['lost'], seen()['you']['owner']), (True, True))
        with mock.patch.object(service, '_phones_of_administrators', side_effect=fake.ValidationError('down')):
            self.assertFalse(seen()['lost'], 'not known is not lost')

    def restart(self):
        return updates.restart_phones('windows', 'all phones are lost')

    def test_a_new_beginning_only_when_no_phone_is_left(self):
        self.turned_away('owner_only', self.restart)
        self.owner = True
        self.turned_away('phones_exist', self.restart)
        self.new_phone(ADMIN)
        self.turned_away('phones_exist', self.restart)      # the other administrator still has theirs
        self.disabled()
        old, old_list = service.published('windows'), len(self.tables[service.LISTS])
        started = self.request(self.restart)
        self.assertEqual(service.published('windows'), old, 'nothing changes before the fingerprint')
        fresh = started['trusted_phones']
        self.assertNotIn('prev', fresh)
        self.assertEqual(fresh['phones'], [rules.plain_key(changes.KEYS[ADMIN][1])])
        self.assertGreater(fresh['serial'], max(row.serial for row in self.rows(service.LISTS, {'state': 'Approved'})))
        # somebody is back before the owner's fingerprint
        self.users[ADMIN2].enabled = 1
        with self.assertRaises(Exception):
            self.approve(started)
        self.assertEqual(fake.local.response.get('code'), 'phones_exist')
        self.disabled()
        self.owner = False
        with self.assertRaises(Exception):
            self.approve(started)
        self.assertEqual(fake.local.response.get('code'), 'owner_only')
        self.owner = True
        shown, _answer = self.approve(started)
        self.owner = False
        self.assertIn(f"Phone {rules.phone_code(fresh['phones'][0])}", shown['value'].split('\n'))
        seen = self.request(updates.overview, 'windows')
        self.assertEqual((seen['config'], seen['out']), (fresh, None))
        self.assertIsNone(service.published('windows'), 'the list for the old phones is no longer ours to give')
        self.assertEqual(len(self.tables[service.LISTS]), old_list + 1, 'the old lists stay')
        self.owner = True
        self.turned_away('phones_exist', self.restart)      # the owner's phone counts again
        self.owner = False
        # a build for the old phones is no way round it, and the version goes on from where it was
        self.turned_away('release_phones', updates.start_release, 'windows', '1.1.0', WHY)
        self.turned_away('release_phones', updates.add_release, 'windows', build('1.2.0', self.config))
        self.release('1.2.0', fresh)
        self.config = fresh
        found, phones = self.out()
        self.assertEqual((found['version'], phones), ('1.2.0', fresh['phones']))
        self.assertGreater(found['serial'], fresh['serial'])
        self.assertEqual(json.loads(service.published('windows').split(b'\n')[1])['chain'], [])

    def test_what_waited_before_the_new_beginning_is_over(self):
        started = self.request(updates.start_release, 'windows', '1.1.0', WHY)
        row, = [row for row in self.tables[service.LISTS].values() if row.state == 'Waiting']
        self.later(minutes=1)
        self.new_phone(ADMIN)
        self.disabled()
        self.owner = True
        self.approve(self.request(self.restart))
        self.owner = False
        self.assertEqual(self.tables[service.LISTS][row.name].state, 'Waiting')
        with self.assertRaises(Exception):
            self.approve(started)
        self.assertIsNone(service.published('windows'))

    def test_a_pause_lives_on_after_a_new_beginning(self):
        self.approve(self.request(updates.start_release, 'windows', '1.1.0', WHY, paused_below='1.1.0'))
        self.later(minutes=1)
        self.new_phone(ADMIN)
        self.disabled()
        self.owner = True
        fresh = self.request(self.restart)
        self.approve(fresh)
        self.owner = False
        self.release('1.2.0', fresh['trusted_phones'])
        self.config = fresh['trusted_phones']
        self.assertEqual(self.out()[0]['paused_below'], '1.1.0')


class TwoProducts(Site):
    """The thin client, switched on for the test only."""

    def setUp(self):
        super().setUp()
        self.config = self.begin()
        self.thin = dataclasses.replace(products.THIN_CLIENT, on=True)

    def switched_on(self):
        patch = mock.patch.dict(products.ALL, thinclient=self.thin)
        patch.start()
        self.addCleanup(patch.stop)

    def thin_build(self, version, phones, **more):
        return build(version, phones, **{'product': 'thinclient', 'package': {
            'name': 'latest.json', 'size': 400, 'sha256': rules.digest(b'thin' + version.encode())}, **more})

    def test_off_until_the_owner_decides(self):
        for call in (lambda: updates.first_phones('thinclient'), lambda: updates.add_release('thinclient', 'x'),
                     lambda: updates.start_release('thinclient', '1.0.0', WHY), lambda: updates.start_phones('thinclient', WHY),
                     lambda: updates.overview('thinclient')):
            self.turned_away('product_off', call)
        for unknown in (None, 'Windows', 'stand-in', ['windows']):
            self.turned_away('product_unknown', updates.overview, unknown)
            self.assertIsNone(service.published(unknown))
        self.assertIsNone(service.published('thinclient'))

    def test_nothing_of_one_serves_the_other(self):
        self.switched_on()
        self.release('1.0.0', self.config)
        windows = service.published('windows')
        self.turned_away('phones_missing', updates.start_release, 'thinclient', '1.0.0', WHY)
        self.owner = True
        self.turned_away('product_invalid', updates.first_phones, 'thinclient', 'stand-in')
        self.later(minutes=1)
        phones = self.request(updates.first_phones, 'thinclient')['trusted_phones']
        self.owner = False
        self.assertEqual((phones['product'], phones['phones']), ('thinclient', self.config['phones']))
        self.assertIsNone(service.published('thinclient'))
        # each product's build under the other's name, and with the other's phones
        self.turned_away('release_invalid', updates.add_release, 'thinclient', build('1.0.0', self.config))
        self.turned_away('release_invalid', updates.add_release, 'windows', self.thin_build('1.0.0', phones))
        self.turned_away('product_invalid', updates.add_release, 'thinclient', self.thin_build('1.0.0', phones, product='stand-in'))
        self.turned_away('product_invalid', updates.add_release, 'windows', build('1.0.0', phones, product='ThinClient'))
        self.turned_away('release_phones', updates.add_release, 'thinclient', self.thin_build('1.0.0', self.config))
        self.turned_away('release_unknown', updates.start_release, 'thinclient', '1.0.0', WHY)
        # the same version of both: two records, two codes, two approvals
        self.request(updates.add_release, 'thinclient', self.thin_build('1.0.0', phones))
        self.assertEqual(len(self.tables[service.RELEASES]), 2)
        for more in (dict(paused=1), dict(paused_below='1.0.0'), dict(too_old_after='2027-01-31')):
            self.turned_away('field_not_possible', updates.start_release, 'thinclient', '1.0.0', WHY, **more)
        shown, _answer = self.approve(self.request(updates.start_release, 'thinclient', '1.0.0', WHY))
        self.assertEqual((shown['label'], shown['value'].split('\n')[0]), ('Updates of the thin client', 'thinclient 1.0.0'))
        self.assertEqual(shown['before'], '', 'the Windows client\'s list is not what holds now')
        self.assertEqual(service.published('windows'), windows)
        self.assertEqual(json.loads(service.published('thinclient').split(b'\n')[2])['product'], 'thinclient')
        # a phone added to one does not count for the other
        self.later(minutes=1)
        self.approve(self.request(updates.start_phones, 'thinclient', WHY, add=ADMIN2))
        self.assertEqual([len(self.request(updates.overview, key)['phones']) for key in products.ALL], [1, 2])
        self.assertEqual(json.loads(service.published('windows').split(b'\n')[1])['chain'], [])
        self.computer(ADMIN2)
        self.turned_away('phone_not_trusted', updates.start_release, 'windows', '1.0.0', WHY)

    def test_a_waiting_list_moved_to_the_other_product(self):
        self.switched_on()
        self.request(updates.add_release, 'windows', build('1.0.0', self.config))
        started = self.request(updates.start_release, 'windows', '1.0.0', WHY)
        self.owner = True
        self.request(updates.first_phones, 'thinclient')
        self.owner = False
        row, = self.rows(service.LISTS, {'state': 'Waiting'})
        self.tables[service.LISTS][row.name]['product'] = 'thinclient'
        with self.assertRaises(Exception):
            self.approve(started)
        self.assertEqual(fake.local.response.get('code'), 'stale_decision')
        self.assertIsNone(service.published('thinclient'))


class ThePCs(Site):
    def setUp(self):
        super().setUp()
        self.config = None
        self.tables[pcs.CLIENT][PC] = gates.Bag(dict.fromkeys(['update_told_on', 'update_days', 'update_checked_on', 'approved_on']), name=PC,
                                                node_name='PC-12', person=PERSON)
        self.keep()

    def tells(self, good, key=PC, **more):
        self.back_to(PERSON)
        text = good.strftime('%Y-%m-%dT%H:%M:%SZ') if good else ''
        return self.request(updates.pc_told, key, more.get('version', '1.0.0'), text, 'ok')

    def night(self):
        self.alerts.clear()
        with mock.patch.object(service, 'purge'), mock.patch.object(pcs, 'phones_daily', create=True), mock.patch.object(pcs, 'approvals_daily'), mock.patch.object(fake.db, 'get_value', side_effect=lambda doctype, *a, **k: (
                'Ravi' if doctype == 'User' else self.get_value(doctype, *a, **k))):
            pcs.daily()
        return [(a[1], a[2], k.get('state', 'open')) for a, k in self.alerts]

    def test_a_pc_that_no_longer_looks(self):
        good = gates.NOW[0]
        self.tells(good)
        for _day in range(6):
            self.later(days=1)
            self.tells(good)
        self.assertEqual(self.night(), [])
        self.later(days=1, minutes=1)
        self.tells(good)
        text = f'PC-12, used by Ravi, last checked for updates on {good.day} {pcs.MONTHS[good.month - 1]}. Check that ERP Desktop is running and connected on it.'
        self.assertEqual(self.night(), [('A Windows PC gets no updates.', text, 'open')])
        key = 'custom_hr:' + self.alerts[0][0][0]
        self.tables['System Alert']['A'] = gates.Bag(name='A', alert_key=key, status='Open')
        self.tells(gates.NOW[0])
        self.assertEqual([state for _t, _d, state in self.night()], ['resolved'])

    def test_a_pc_that_never_had_a_good_check(self):
        self.tables[pcs.CLIENT][PC]['approved_on'] = gates.NOW[0]
        self.tells(None)
        self.later(days=6)
        self.tells(None)
        self.assertEqual(self.night(), [], 'two days of use, but not yet 7 days')
        self.later(days=1, minutes=1)
        self.assertEqual(self.night(), [('A Windows PC gets no updates.', 'PC-12 has never looked for updates.', 'open')])
        self.tables['System Alert']['A'] = gates.Bag(name='A', alert_key='custom_hr:' + self.alerts[0][0][0], status='Open')
        self.tells(gates.NOW[0])
        self.assertEqual([state for _t, _d, state in self.night()], ['resolved'])

    def test_approved_and_then_not_used(self):
        self.tables[pcs.CLIENT][PC]['approved_on'] = gates.NOW[0]
        self.tells(None)
        self.later(days=30)
        self.assertEqual(self.night(), [], 'one day of use')
        self.tells(None)
        self.assertEqual(len(self.night()), 1)

    def test_back_from_a_holiday(self):
        good = gates.NOW[0]
        self.tells(good)
        self.later(days=14)
        self.tells(good)            # its Desk opens before its updater has looked
        self.assertEqual(self.night(), [])
        self.tells(gates.NOW[0])
        self.later(days=1)
        self.assertEqual(self.night(), [])

    def test_what_a_pc_says_is_only_read(self):
        ahead = gates.NOW[0] + datetime.timedelta(days=900)
        self.tells(ahead)
        self.assertLessEqual(self.tables[pcs.CLIENT][PC].update_checked_on, gates.NOW[0])
        for bad in (None, 5, 'x' * 32, PC + 'a', 'cd' * 16):
            self.assertEqual(self.tells(gates.NOW[0], key=bad)['ok'], True)
        self.assertEqual(len(self.tables[pcs.CLIENT]), 1)
        self.back_to(PERSON)
        self.request(updates.pc_told, PC, '<b>', 'yesterday', 'x y')
        row = self.tables[pcs.CLIENT][PC]
        self.assertEqual((row.update_version, row.update_reason), (None, None))

    def test_the_setting(self):
        setting = app_settings.BY_KEY['windows_update_alert_days']
        self.assertEqual((setting.default, setting.low, setting.high, setting.owner_only), (7, 3, 30, False))


if __name__ == '__main__':
    unittest.main()
