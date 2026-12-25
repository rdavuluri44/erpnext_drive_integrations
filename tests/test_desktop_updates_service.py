"""The approval of a Windows update from the administrator's computer to the file the PCs read (P198), with the real calls of
P364, the real guard and signature check, on the fake site of `test_computer_changes`; and which PCs get no updates.

These checks fail if a list comes out that no phone that counts approved; if the ERP publishes what the PCs would refuse;
if a new phone lets itself in; if two approvals follow the same list; or if a pause is lost in the next version."""
import base64
import datetime
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_computer_changes as changes  # noqa: E402

gates, fake, api, presence = changes.gates, changes.fake, changes.api, changes.presence
from erpnext_drive_integrations.custom_hr import app_settings  # noqa: E402
from erpnext_drive_integrations.desktop_updates import api as updates, pcs, rules, service  # noqa: E402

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
        ini = mock.patch.dict(gates.SETTINGS, {'windows_update_alert_days': 7})
        for patch in (utc, cint, ini):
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
            doc.name = values.get('version') or f'LIST-{self.number}'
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
        made = self.request(updates.first_phones, 'stand-in')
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
        self.request(updates.add_release, build(version, phones))
        self.later(minutes=1)
        return self.approve(self.request(updates.start_release, version, WHY, **more))

    def out(self):
        """What a PC reads: (list, the phones after the chain), each approval checked as the PC does."""
        head, line, data = service.published().split(b'\n')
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
        self.assertIsNone(service.published())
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
        seen = self.request(updates.overview)
        self.assertEqual((seen['out']['version'], seen['out']['phone_removed'], len(seen['releases'])), ('1.1.0', False, 2))

    def test_nothing_without_the_phone(self):
        self.request(updates.add_release, build('1.0.0', self.config))
        started = self.request(updates.start_release, '1.0.0', WHY)
        self.assertIsNone(service.published())
        body = dict(page=rules.PAGE, key=rules.RELEASE, value=started['value'], reason=WHY, before='',
                    computer_request=started['change'], request_id=RID(90))
        self.sign(body, RID(90), signer=changes.KEYS[ADMIN])
        self.turned_away('phone_only', api.admin_setting_set, **body)      # the computer itself
        self.phone()
        body['request_id'] = RID(91)
        self.sign(body, RID(91), signer=changes.KEYS[ADMIN2])
        self.turned_away('signature_invalid', api.admin_setting_set, **body)
        self.assertIsNone(service.published())

    def test_not_what_was_shown(self):
        self.request(updates.add_release, build('1.0.0', self.config))
        started = self.request(updates.start_release, '1.0.0', WHY)
        with self.assertRaises(Exception):
            self.approve(started, value=started['value'].replace('1.0.0', '1.0.1'))
        self.assertEqual(fake.local.response.get('code'), 'change_mismatch')
        # Someone changed what waits: the phone's text and the list no longer agree, and nothing goes out.
        row, = self.rows(service.LISTS, {'state': 'Waiting'})
        self.tables[service.LISTS][row.name]['list_text'] = row.list_text.replace('1.0.0', '6.6.6')
        with self.assertRaises(Exception):
            self.approve(started)
        self.assertEqual(fake.local.response.get('code'), 'approval_other')
        self.assertIsNone(service.published())

    def test_the_first_phones_made_again(self):
        self.later(minutes=1)
        again = self.begin()
        self.turned_away('release_phones', updates.add_release, build('1.0.0', self.config))
        self.config = again
        self.release('1.0.0', again)
        self.assertEqual(self.out()[0]['version'], '1.0.0')

    def test_the_computer_is_refused(self):
        for text, code in (('x', 'release_invalid'), (build('1.0.0', self.config, channel='trial'), 'release_trial'),
                           (build('1.0.0', self.config, product='other'), 'product_invalid'),
                           (build('1.0.0', dict(self.config, serial=5)), 'release_phones')):
            self.turned_away(code, updates.add_release, text)
        self.turned_away('release_unknown', updates.start_release, '1.0.0', WHY)
        self.release('1.1.0', self.config)
        other = json.loads(build('1.1.0', self.config))
        other['package']['sha256'] = '0' * 64
        self.turned_away('release_exists', updates.add_release, json.dumps(other))
        self.request(updates.add_release, build('1.0.0', self.config))
        self.turned_away('release_older', updates.start_release, '1.0.0', WHY)
        self.turned_away('day_invalid', updates.start_release, '1.1.0', WHY, too_old_after='soon')
        self.turned_away('reason_needed', updates.start_release, '1.1.0', '')
        self.turned_away('phones_exist', self.begin)
        self.owner = False
        self.turned_away('owner_only', updates.first_phones, 'stand-in')
        self.computer(PERSON)
        for call in (updates.overview, lambda: updates.add_release('x'), lambda: updates.start_release('1.1.0', WHY),
                     lambda: updates.start_phones(WHY)):
            self.turned_away('not_allowed', call)
        self.computer(ADMIN2)
        self.turned_away('phone_not_trusted', updates.start_release, '1.1.0', WHY)
        self.turned_away('phone_not_trusted', updates.start_phones, WHY, add=ADMIN2)   # nobody lets themselves in

    def test_a_pause_and_its_end(self):
        self.release('1.0.0', self.config)
        shown, _answer = self.release('1.0.0', self.config, paused=1)
        self.assertIn('Pause: every version', shown['value'].split('\n'))
        self.assertTrue(self.out()[0]['paused'])
        self.turned_away('pause_invalid', updates.start_release, '1.0.0', WHY)
        shown, _answer = self.release('1.1.0', self.config)
        self.assertIn('Pause: every version older than 1.1.0', shown['value'].split('\n'))
        self.assertEqual((self.out()[0].get('paused'), self.out()[0]['paused_below']), (None, '1.1.0'))
        self.release('1.2.0', self.config)
        self.assertEqual(self.out()[0]['paused_below'], '1.1.0')
        self.later(days=50)
        self.computer(ADMIN)
        shown, _answer = self.release('1.2.0', self.config)     # again before its 60 days end: the same code
        self.assertIn('Code ' + rules.code(rules.digest(b'1.2.0')), shown['value'])

    def test_two_at_the_same_moment(self):
        self.request(updates.start_phones, WHY, add=ADMIN2)
        started = self.request(updates.start_phones, WHY, add=ADMIN2)
        self.approve(started)
        self.request(updates.add_release, build('1.0.0', self.config))
        first = self.request(updates.start_release, '1.0.0', WHY)
        self.computer(ADMIN2)
        second = self.request(updates.start_release, '1.0.0', 'the same, by another')
        self.approve(second, ADMIN2)
        self.back_to(ADMIN)
        with self.assertRaises(Exception):
            self.approve(first)
        self.assertEqual(fake.local.response.get('code'), 'stale_decision')

    def test_phones_come_and_go(self):
        self.release('1.0.0', self.config)
        self.turned_away('person_invalid', updates.start_phones, WHY, add=PERSON)
        self.turned_away('nothing_to_change', updates.start_phones, WHY, add=ADMIN)
        own, theirs = (rules.phone_code(rules.plain_key(changes.KEYS[who][1])) for who in (ADMIN, ADMIN2))
        self.turned_away('phones_invalid', updates.start_phones, WHY, remove=own)     # the last one stays
        self.later(minutes=1)
        shown, _answer = self.approve(self.request(updates.start_phones, WHY, add=ADMIN2))
        self.assertIn(f'Phone {theirs}', shown['value'].split('\n'))
        self.assertNotIn(f'Phone {theirs}', shown['before'])
        self.assertEqual(len(self.out()[1]), 2)
        self.later(minutes=1)
        self.computer(ADMIN2)
        self.approve(self.request(updates.start_phones, WHY, remove=own), ADMIN2)
        with self.assertRaises(rules.RuleError):     # 1.0.0 was approved on the phone that is gone
            self.out()
        self.assertTrue(self.request(updates.overview)['out']['phone_removed'])
        self.approve(self.request(updates.start_release, '1.0.0', WHY), ADMIN2)
        self.assertEqual(len(self.out()[1]), 1)
        self.computer(ADMIN)
        self.turned_away('phone_not_trusted', updates.start_release, '1.0.0', WHY)

    def test_what_nobody_approved_goes(self):
        self.request(updates.add_release, build('1.0.0', self.config))
        self.request(updates.start_release, '1.0.0', WHY)
        self.later(hours=25)
        service.purge()
        self.assertEqual([r.state for r in self.tables[service.LISTS].values()], ['Approved'])


class ThePCs(Site):
    def setUp(self):
        super().setUp()
        self.config = None
        self.tables[pcs.CLIENT][PC] = gates.Bag(dict.fromkeys(['update_told_on', 'update_days', 'update_checked_on']), name=PC,
                                                node_name='PC-12', person=PERSON)
        self.keep()

    def tells(self, good, key=PC, **more):
        self.back_to(PERSON)
        text = good.strftime('%Y-%m-%dT%H:%M:%SZ') if good else ''
        return self.request(updates.pc_told, key, more.get('version', '1.0.0'), text, 'ok')

    def night(self):
        self.alerts.clear()
        with mock.patch.object(service, 'purge'), mock.patch.object(fake.db, 'get_value', side_effect=lambda doctype, *a, **k: (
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
