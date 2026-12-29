"""After an update no settings page has an empty box whose setting has a default (settings_fill).

The real step and the real readers of every page run here, on a small fake Frappe that reads and writes a Single as
Frappe 16 does: a missing row is 0 for a number read with get_single_value, a page without any row loads the defaults
of its record type, and a page with one row no longer does. Nothing here needs a live site.
"""
import importlib
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
APP = 'erpnext_drive_integrations'
PHONE = 'Phone App Settings'
OUTSIDE = 'Outside Chat Settings'
# These two have a step of their own (custom_hr.face_settings.materialise, thinclient_sessions.setup.store_defaults).
OWN_STEP = {'Field Face Settings', 'Thin Client Profile Settings'}
# Nothing to fill: no default at all, or only a tick box whose default is off (empty is off already, and saves).
NOTHING_TO_FILL = {'Commands', 'Desk App Access', 'Mailbox Administration', 'Cockpit Settings'}


class Row(dict):
    __getattr__ = dict.get


def record_types():
    """Every settings page (Single) of the app: {name: its record type}."""
    found = {}
    for path in (ROOT / APP).glob('**/doctype/*/*.json'):
        data = json.loads(path.read_text(encoding='utf-8'))
        if data.get('issingle'):
            found[data['name']] = data
    return found


TYPES = record_types()
PAGES = {name: [Row(f) for f in data['fields']] for name, data in TYPES.items()}  # {name: its fields}


def number(value):
    return int(float(value or 0))


class Fill(unittest.TestCase):
    def setUp(self):
        self.singles, self.writes, self.logged, self.versions = {}, [], [], []
        self.missing_types, self.locked, self.rows = set(), [], []
        frappe = mock.MagicMock(name='frappe')
        frappe.whitelist = lambda *a, **k: (lambda fn: fn)
        frappe.conf = {}
        for error in ('ValidationError', 'PermissionError', 'AuthenticationError', 'DuplicateEntryError',
                      'DoesNotExistError', 'QueryDeadlockError', 'QueryTimeoutError'):
            setattr(frappe, error, type(error, (Exception,), {}))
        frappe.local = type('Local', (), {})()
        frappe.log_error = lambda message=None, title=None, **k: self.logged.append(title or message)
        frappe.get_meta = lambda doctype: Row(fields=PAGES[doctype])
        frappe.get_cached_doc = self.document
        frappe.get_all = self.get_all
        frappe.get_doc = lambda values: mock.Mock(insert=lambda **k: self.insert(values))
        frappe.db.exists = lambda doctype, name=None: name in PAGES and name not in self.missing_types
        frappe.db.get_singles_dict = self.singles_dict
        frappe.db.savepoint = self.savepoint
        frappe.db.rollback = self.rollback
        frappe.db.get_single_value = self.single_value
        frappe.db.set_single_value = self.write
        self.frappe = frappe
        names = ('frappe', 'frappe.utils', 'frappe.model', 'frappe.model.document', 'frappe.rate_limiter',
                 'frappe.utils.password')
        fakes = {name: mock.MagicMock(name=name) for name in names[1:]}
        kept = {name: module for name, module in sys.modules.items() if name == APP or name.startswith(APP + '.')}
        for name in kept:
            del sys.modules[name]

        def restore():
            for name in [n for n in sys.modules if n == APP or n.startswith(APP + '.')]:
                del sys.modules[name]
            sys.modules.update(kept)
        self.addCleanup(restore)
        patch = mock.patch.dict(sys.modules, {'frappe': frappe, **fakes, APP + '.portal.sso': mock.MagicMock()})
        patch.start()
        self.addCleanup(patch.stop)
        self.fill = importlib.import_module(APP + '.settings_fill')

    # ---------- Frappe 16's reads and writes of a Single ----------

    def singles_dict(self, doctype, debug=False, *, for_update=False, cast=False):
        if for_update:
            self.locked.append(doctype)
        return Row(self.singles.get(doctype, {}))

    def insert(self, values):
        self.rows.append(values)

    def savepoint(self, name):
        self.saved = (name, {doctype: dict(rows) for doctype, rows in self.singles.items()}, list(self.rows))

    def rollback(self, *, save_point):
        self.assertEqual(save_point, self.saved[0])
        _, self.singles, self.rows = self.saved

    def single_value(self, doctype, field, **k):
        [kind] = [f.fieldtype for f in PAGES[doctype] if f.fieldname == field]
        value = self.singles.get(doctype, {}).get(field)
        return number(value) if kind in ('Int', 'Check') else value

    def document(self, doctype, *a):
        stored = self.singles.get(doctype)
        doc = Row(stored or {f.fieldname: f.default for f in PAGES[doctype]})
        for f in PAGES[doctype]:
            if f.fieldtype == 'Check' or (f.fieldtype == 'Int' and doc.get(f.fieldname) is not None):
                doc[f.fieldname] = number(doc.get(f.fieldname))
        return doc

    def write(self, doctype, values, value=None):
        values = values if isinstance(values, dict) else {values: value}
        for value in values.values():
            self.assertIsInstance(value, (str, int), 'what a Single can hold')
            self.assertNotIsInstance(value, bool)
        self.writes.append((doctype, dict(values)))
        self.singles.setdefault(doctype, {}).update({k: str(v) for k, v in values.items()})
        values.update(modified='2026-12-28 09:00:00', modified_by='Administrator')   # Frappe 16 does this to the caller's own dictionary

    def get_all(self, doctype, **k):
        if doctype == PHONE + ' Version':
            return [Row(version=n, settings=text) for n, text in self.versions[-1:]]
        return []

    def trace(self, doctype):
        """The data of the page's one row in Frappe's version history."""
        [row] = [row for row in self.rows if row['ref_doctype'] == doctype]
        self.assertEqual((row['doctype'], row['docname']), ('Version', doctype))
        return json.loads(row['data'])

    def in_force(self):
        return {doctype: reader() for doctype, reader in self.fill.PAGES.items()}

    def empty(self, doctype):
        return [f.fieldname for f in PAGES[doctype] if f.default not in (None, '')
                and self.singles.get(doctype, {}).get(f.fieldname) in (None, '')]

    # ---------- the rules ----------

    def test_every_settings_page_with_a_default_is_filled_here_or_by_its_own_step(self):
        """A later page, or a later setting its page's reader does not know, fails here and not on a site."""
        self.assertEqual(sorted(PAGES), sorted([*self.fill.PAGES, *OWN_STEP, *NOTHING_TO_FILL]), 'each page once')
        for doctype in OWN_STEP | NOTHING_TO_FILL:
            self.assertIn(doctype, ' '.join(self.fill.__doc__.split()), 'the reason is in the module text')
        for doctype in set(PAGES) - OWN_STEP:
            wanted = {f.fieldname for f in PAGES[doctype] if f.default not in (None, '')
                      and (f.fieldtype, f.default) != ('Check', '0')}
            known = set() if doctype in NOTHING_TO_FILL else set(self.fill.PAGES[doctype]())
            self.assertEqual(wanted - known, set(), doctype)

    def test_no_box_is_empty_after_an_update_and_nothing_that_applies_changes(self):
        for name in self.fill.PAGES:
            self.singles[name] = {'modified': '2026-12-01 09:00:00'}  # a page made before any of today's settings
        before = self.in_force()
        self.fill.fill()
        self.assertEqual(self.logged, [], 'nothing in the Error Log when nothing is wrong')
        for name in self.fill.PAGES:
            self.assertEqual(self.empty(name), [], name)
        self.assertEqual(self.in_force(), before)
        done = len(self.writes), len(self.rows)
        self.fill.fill()  # the next update: nothing to do, the page's "modified" stays
        self.assertEqual((len(self.writes), len(self.rows)), done)

    def test_the_box_that_stopped_the_phone_app_page(self):
        self.singles[PHONE] = {'remind_hours': '4', 'hr_link_stamp_since': '2026-12-18 09:00:00', 'lock_misses': ''}
        self.fill.fill()
        stored = self.singles[PHONE]
        self.assertEqual((stored['drawn_max_area_m2'], stored['lock_misses']), ('200000', '5'))
        self.assertEqual((stored['remind_hours'], stored['hr_link_stamp_since']), ('4', '2026-12-18 09:00:00'))
        self.assertEqual(stored['tasks_count'], 'overdue\ntoday\nto_confirm', 'a list one a line, as the page saves it')
        for key in ('latest_app_version', 'mail_company_domains', 'hr_link_trusted_users'):
            self.assertNotIn(key, stored, 'no default: stays empty')
        # Each value is one the page itself accepts, also from someone who is not the owner.
        a = importlib.import_module(APP + '.custom_hr.app_settings')
        a.validate(stored, {'hr_link_stamp_since': stored['hr_link_stamp_since']}, owner=False)

    def test_a_persons_value_stays_even_one_out_of_range(self):
        self.singles[PHONE] = {'drawn_max_area_m2': '0', 'date_format': 'dd/MM/yyyy', 'payslips': 'no'}
        self.singles['Notification Service Settings'] = {'mail_alerts': '0', 'reminder_hours': '6'}
        self.fill.fill()
        for key, value in {'drawn_max_area_m2': '0', 'date_format': 'dd/MM/yyyy', 'payslips': 'no'}.items():
            self.assertEqual(self.singles[PHONE][key], value)
        notices = self.singles['Notification Service Settings']
        self.assertEqual((notices['mail_alerts'], notices['reminder_hours'], notices['keep_days']), ('0', '6', '90'))
        self.assertEqual(notices['day_start'], '07:00:00')

    def test_a_zero_that_applies_is_not_switched_on_by_a_default(self):
        """An empty number is 0 where the page reads it with get_single_value. Where 0 is allowed it is in force: the
        default here would switch the automatic accept of a new phone on."""
        self.singles['Phone Sign-up Settings'] = {'rekey_match_percent': '70'}
        self.fill.fill()
        stored = self.singles['Phone Sign-up Settings']
        self.assertEqual(stored['rekey_auto'], '0')
        self.assertEqual(stored['rekey_auto_match_percent'], '70', 'never below the re-key line, or the page refuses')

    def test_two_outside_chat_numbers_get_their_default(self):
        """Owner, 24 December 2026 (#225): 9 and 10, stored as they apply while the box is empty."""
        def filled(**stored):
            self.singles, self.rows = {OUTSIDE: {'front_desk_wait_minutes': '30', **stored}}, []
            before = self.in_force()[OUTSIDE]
            self.fill.fill()
            page = self.singles[OUTSIDE]
            # What stands there is what applies, so the page itself accepts it (working hours end after they start).
            applies = self.in_force()[OUTSIDE]
            self.assertEqual(applies, before)
            for key in ('working_start_hour', 'working_end_hour', 'move_messages_max'):
                self.assertEqual(str(applies[key]), page[key], key)
            return page['working_start_hour'], page['move_messages_max'], self.trace(OUTSIDE)['updater_reference']['label']
        self.assertEqual(filled(), ('9', '10', 'by an update'))
        self.assertEqual(filled(working_start_hour='', move_messages_max=''), ('9', '10', 'by an update'))
        self.assertEqual(filled(working_end_hour='10'), ('9', '10', 'by an update'))
        # A 0 that is stored may be somebody's choice: it stays.
        self.assertEqual(filled(working_start_hour='0', move_messages_max='0'), ('0', '0', 'by an update'))
        self.assertEqual(filled(working_start_hour='0'), ('0', '10', 'by an update'))
        # Saved hours that end at 9 or before: with 9 the page would refuse every save and 9 to 18 would apply.
        for end in ('8', '9'):
            self.assertEqual(filled(working_end_hour=end), (
                '0', '10', 'by an update (not the default, because something else applied: '
                'Working hours start (hour of the day))'))

    def test_the_switches_stay_off(self):
        """Owner, 24 December 2026 (#225): kept off, although their default is on."""
        switches = {'Phone Sign-up Settings': 'rekey_auto',
                    'Notification Service Settings': 'notice_mail'}
        self.singles = {name: {'modified': '2026-12-01 09:00:00'} for name in switches}
        self.fill.fill()
        self.assertEqual({name: self.singles[name][key] for name, key in switches.items()}, dict.fromkeys(switches, '0'))

    def test_a_page_never_made_is_left_to_frappe(self):
        """Such a page loads every default by itself. One written row would end that, and untick its tick boxes."""
        self.fill.fill()
        self.assertEqual((self.writes, self.logged), ([], []))
        self.missing_types = set(PAGES)  # before the record types exist
        self.fill.fill()
        self.assertEqual((self.writes, self.logged), ([], []))

    def test_a_failure_is_logged_and_neither_stops_the_migrate_nor_the_other_pages(self):
        self.singles = {PHONE: {'remind_hours': '4'}, 'Mail Check Settings': {'bell_repeat_hours': '3'}}
        read = self.singles_dict

        def broken(doctype, **k):
            if doctype == PHONE:
                raise RuntimeError('lost connection')
            return read(doctype, **k)
        self.frappe.db.get_singles_dict = broken
        self.fill.fill()
        self.assertEqual(self.logged, [f'{PHONE}: empty boxes not filled'])
        self.assertEqual(self.singles[PHONE], {'remind_hours': '4'}, 'a page that cannot be read is not written')
        self.assertEqual(self.singles['Mail Check Settings'], {'bell_repeat_hours': '3', 'stuck_after_minutes': '60'})

    def test_half_a_page_is_undone_when_its_write_fails(self):
        self.singles = {PHONE: {'remind_hours': '4'}, 'Mail Check Settings': {'bell_repeat_hours': '3'}}

        def write(doctype, values):
            if doctype == PHONE:  # set_single_value deletes the rows, then writes them
                self.singles[PHONE]['lock_misses'] = '5'
                raise self.frappe.QueryTimeoutError('lock wait')
            return self.write(doctype, values)
        self.frappe.db.set_single_value = write
        self.fill.fill()
        self.assertEqual(self.logged, [f'{PHONE}: empty boxes not filled'])
        self.assertEqual(self.singles[PHONE], {'remind_hours': '4'})
        self.assertEqual(self.singles['Mail Check Settings']['stuck_after_minutes'], '60')

    def test_a_deadlock_is_never_swallowed(self):
        """The database has undone the whole transaction then, the work of the migrate's other steps too."""
        self.singles = {PHONE: {'remind_hours': '4'}}
        self.frappe.db.set_single_value = mock.Mock(side_effect=self.frappe.QueryDeadlockError('deadlock'))
        self.frappe.db.rollback = mock.Mock(side_effect=AssertionError('no savepoint is left'))
        with self.assertRaises(self.frappe.QueryDeadlockError):
            self.fill.fill()
        self.assertEqual(self.logged, [])

    def test_a_lock_is_asked_for_only_to_fill_a_box(self):
        """MariaDB refuses a locking read of a row changed since the transaction's first read, and the migrate stops
        (custom_hr.request_log says why). So the usual migrate, with no empty box, takes no lock at all."""
        self.singles = {PHONE: {'remind_hours': '4'}, 'Mail Check Settings': {'bell_repeat_hours': '3',
                                                                              'stuck_after_minutes': '60'}}
        self.fill.fill()
        self.assertEqual(self.locked, [PHONE], 'not the full page, and not the pages never made')
        self.fill.fill()
        self.assertEqual(self.locked, [PHONE], 'the next update: nothing is empty')

    def test_what_is_empty_is_decided_under_the_lock(self):
        """Somebody saves the page between the plain read and the lock: what they set stays."""
        self.singles = {'Mail Check Settings': {'modified': '2026-12-01 09:00:00'}}
        read = self.singles_dict

        def saved_meanwhile(doctype, *a, for_update=False, **k):
            if for_update:
                self.singles[doctype].update(self.meanwhile)
            return read(doctype, *a, for_update=for_update, **k)
        self.frappe.db.get_singles_dict = saved_meanwhile
        self.meanwhile = {'stuck_after_minutes': '90'}
        self.fill.fill()
        self.assertEqual(self.singles['Mail Check Settings'],
                         {'modified': '2026-12-01 09:00:00', 'stuck_after_minutes': '90', 'bell_repeat_hours': '6'})
        self.assertEqual(self.trace('Mail Check Settings')['changed'], [['bell_repeat_hours', '', '6']])
        # All of it filled meanwhile: nothing is written, and no row says so.
        self.singles, self.rows, self.writes = {'Mail Check Settings': {'modified': 'x'}}, [], []
        self.meanwhile = {'stuck_after_minutes': '90', 'bell_repeat_hours': '3'}
        self.fill.fill()
        self.assertEqual((self.writes, self.rows, self.logged), ([], [], []))

    def test_the_pages_version_history_says_what_was_filled(self):
        """In Frappe's own form (get_diff in its Version): the Desk shows the labels and "by an update" by itself."""
        for name in self.fill.PAGES:
            self.singles[name] = {'modified': '2026-12-01 09:00:00'}
        wanted = {name: self.empty(name) for name in self.fill.PAGES}
        self.fill.fill()
        self.assertEqual(len(self.rows), len(self.fill.PAGES), 'one row a page')
        said = {}
        for name in self.fill.PAGES:
            data = self.trace(name)
            self.assertEqual(set(data), {'changed', 'updater_reference'})
            self.assertEqual(data['changed'], [[key, '', self.singles[name][key]] for key in wanted[name]], name)
            said[name] = data['updater_reference']['label']
        # Empty, these are 0 or off in force, whatever their default: nobody may ever have chosen that. By label.
        fields = {name: {f.fieldname: f.label for f in PAGES[name]} for name in PAGES}
        other = {
            'Phone Sign-up Settings': ['rekey_auto'],
            'Notification Service Settings': ['notice_mail', 'mail_alerts', 'mail_quiet_at_night']}
        for name, label in said.items():
            self.assertEqual(label, 'by an update' + (
                f" (not the default, because something else applied: {', '.join(fields[name][k] for k in other[name])})"
                if name in other else ''), name)

    def test_the_desk_shows_that_history(self):
        """Frappe shows a page's versions only when its record type tracks changes, and a field by its label."""
        for name in self.fill.PAGES:
            self.assertEqual(TYPES[name].get('track_changes'), 1, name)
            self.assertEqual([f.fieldname for f in PAGES[name] if f.default and (not f.label or f.hidden)], [], name)

    def test_without_its_trace_a_page_is_not_filled(self):
        self.singles = {PHONE: {'remind_hours': '4'}, 'Mail Check Settings': {'bell_repeat_hours': '3'}}

        def insert(values):
            if values['ref_doctype'] == PHONE:
                raise self.frappe.ValidationError('refused')
            self.rows.append(values)
        self.insert = insert
        self.fill.fill()
        self.assertEqual(self.logged, [f'{PHONE}: empty boxes not filled'])
        self.assertEqual(self.singles[PHONE], {'remind_hours': '4'})
        self.assertEqual([row['ref_doctype'] for row in self.rows], ['Mail Check Settings'])

    def test_an_empty_text_that_set_a_whole_page_aside_no_longer_does(self):
        """The rare case where something that applies changes. A number of Notification Service Settings stored as empty
        text is read as 0, which is out of range, and then the page's defaults apply instead of all its saved values.
        Filled, the saved values apply again."""
        page = 'Notification Service Settings'
        self.singles[page] = {'reminder_hours': '6', 'keep_days': '', 'notice_mail': '0'}
        before = self.fill.PAGES[page]()
        self.assertEqual((before['reminder_hours'], before['notice_mail']), (4, True))
        self.fill.fill()
        after = self.fill.PAGES[page]()
        self.assertEqual((after['reminder_hours'], after['notice_mail'], after['keep_days']), (6, False, 90))

    def test_an_empty_text_changes_nothing_on_the_other_pages(self):
        for name in self.fill.PAGES:
            self.singles[name] = {f.fieldname: '' for f in PAGES[name] if f.default not in (None, '')}
        before = self.in_force()
        self.fill.fill()
        self.assertEqual([title for title in self.logged if 'not filled' in title], [])
        for name in self.fill.PAGES:
            self.assertEqual(self.empty(name), [], name)
        self.assertEqual(self.in_force(), before)

    def test_it_runs_last_at_every_migrate_and_at_install(self):
        """Last: a step before it may write the first row of a page, or a setting (the stamp of #391, the locale)."""
        hooks = importlib.import_module(APP + '.hooks')
        for steps in (hooks.after_install, hooks.after_migrate):
            self.assertGreater(len(steps), 3)
            self.assertEqual(steps[-1], APP + '.settings_fill.fill')
            self.assertEqual(steps.count(APP + '.settings_fill.fill'), 1)

    # ---------- the settings versions and the held security values ----------

    def test_versions_and_held_values_are_as_before(self):
        a = importlib.import_module(APP + '.custom_hr.app_settings')
        self.singles[PHONE] = {'remind_hours': '4', 'lock_misses': '9', 'offline_lock_hours': ''}
        # The owner's numbers in the newest version: 5 misses (a script wrote 9), 6 hours (a script emptied the box).
        app = a.resolve({'remind_hours': 4, 'lock_misses': 5, 'offline_lock_hours': 6})
        self.versions = [(1, a.snapshot_text(app, a.current()["face"]))]

        def seen():
            a.forget_newest()
            report = {}
            values = a.values(report=report)
            return values, report, a.snapshot_text(a.current()['app'], a.current()['face'])
        before = seen()
        self.assertEqual(before[1]['held'], ['lock_misses', 'offline_lock_hours'])
        self.assertEqual(before[2], self.versions[0][1], 'a version written now would be the same: none is')
        self.fill.fill()
        self.assertEqual(seen(), before)
        self.assertEqual([row['doctype'] for row in self.rows], ['Version'], 'no numbered settings version')
        self.assertEqual(self.singles[PHONE]['lock_misses'], '9', 'what was written around the page is not touched')
        self.assertEqual(self.singles[PHONE]['offline_lock_hours'], '12', 'its default, still held at 6 and reported')
        # A site without any version yet, and a setting the newest version does not know: no alarm either.
        for versions in ([], [(1, json.dumps({'app': {'remind_hours': 4}, 'face': {}}))]):
            self.versions, self.singles[PHONE] = versions, {'remind_hours': '4'}
            before = seen()
            self.fill.fill()
            self.assertEqual(seen(), before)
            self.assertEqual((before[1]['held'], before[1]['bad']), ([], []))


if __name__ == '__main__':
    unittest.main()
