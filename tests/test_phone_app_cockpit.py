"""Cockpit cards (owner, 1 December 2026: ERPNext's own Number Cards, read as the person): each role gets its cards,
a card the person may not read is left out, cards the phone cannot read are listed with a reason, and the figure is
always asked from ERPNext's own call. Frappe is faked; the module's own code is imported for real."""
import json
import sys
import types
import unittest

fake = types.ModuleType('frappe')
fake.conf = {}
fake.session = types.SimpleNamespace(user='pm@example.com')
fake.local = types.SimpleNamespace(response={})
fake.whitelist = lambda **_: (lambda f: f)
fake._ = lambda s: s
fake.ValidationError = type('ValidationError', (Exception,), {})
fake.AuthenticationError = type('AuthenticationError', (Exception,), {})
fake.DuplicateEntryError = type('DuplicateEntryError', (Exception,), {})
fake.PermissionError = type('PermissionError', (Exception,), {})
fake.throw = lambda message, exc=None: (_ for _ in ()).throw((exc or fake.ValidationError)(message))
fake.log_error = lambda title=None, **_: LOGGED.append(title)
LOGGED = []
utils = types.ModuleType('frappe.utils')
utils.now_datetime = lambda: None
utils.add_days = lambda value, days: value
utils.add_to_date = lambda value, hours=0: value
fake.utils = utils
model = types.ModuleType('frappe.model')
document = types.ModuleType('frappe.model.document')
document.Document = object
sys.modules.update({'frappe': fake, 'frappe.utils': utils, 'frappe.model': model, 'frappe.model.document': document})

from erpnext_drive_integrations.phone_app import api, cockpit, cockpit_rules as rules  # noqa: E402


def card(name, **extra):
    spec = next((s for s in rules.DEFAULT_CARDS if s['label'] == name), None)
    out = {'name': name, 'label': name, 'type': 'Document Type', 'function': (spec or {}).get('function', 'Count'),
           'document_type': spec['document_type'] if spec else 'ToDo',
           'filters_json': json.dumps(spec['filters'] if spec else []), 'dynamic_filters_json': '[]',
           'aggregate_function_based_on': (spec or {}).get('aggregate_function_based_on'),
           'currency': 'INR' if (spec or {}).get('money') else None}
    out.update(extra)
    return out


class Site:
    def __init__(self, roles, readable, cards=None, own=0, table=(), methods='', made_before=None, failing=()):
        self.roles, self.readable, self.own, self.table = roles, readable, own, list(table)
        self.cards = cards if cards is not None else {s['label']: card(s['label']) for s in rules.DEFAULT_CARDS}
        self.single = {'use_own_cards': own, 'allowed_custom_methods': methods,
                       'defaults_made': json.dumps(made_before) if made_before is not None else None}
        self.made, self.failing, self.doctypes_gone = [], set(failing), set()

    def install(self):
        fake.get_roles = lambda user=None: list(self.roles)
        fake.has_permission = lambda doctype, ptype='read', user=None: doctype in self.readable
        fake.get_all = lambda doctype, filters=None, fields=None, order_by=None, pluck=None: [
            types.SimpleNamespace(role=r, number_card=c, sequence=s, idx=i) for i, (r, c, s) in enumerate(self.table)]
        fake.db = types.SimpleNamespace(
            exists=self.exists, get_single_value=lambda doctype, field: self.single.get(field),
            set_single_value=lambda doctype, field, value: self.single.__setitem__(field, value),
            get_value=lambda doctype, name, fields, as_dict=False: self.cards.get(name),
            get_default=lambda key: 'INR')
        fake.get_doc = self.get_doc
        fake.session.user = 'pm@example.com'
        fake.conf = {}

    def get_doc(self, values):
        def insert(ignore_permissions=False):
            if values['label'] in self.failing:
                raise fake.ValidationError('Aggregate Field is required')
            self.made.append(values)
        return types.SimpleNamespace(insert=insert)

    def exists(self, doctype, name=None):
        if doctype == 'DocType':
            return name != 'Leave Application' and name not in self.doctypes_gone  # a site without HRMS
        return name in self.cards


class RulesTests(unittest.TestCase):
    def test_every_default_role_card_is_a_default_card(self):
        labels = {s['label'] for s in rules.DEFAULT_CARDS}
        for role, cards in rules.DEFAULT_ROLE_CARDS:
            self.assertTrue(set(cards) <= labels, role)

    def test_defaults_use_only_static_filters_and_known_functions(self):
        for spec in rules.DEFAULT_CARDS:
            self.assertIn(spec['function'], ('Count', 'Sum'))
            if spec['function'] != 'Count':
                self.assertTrue(spec.get('aggregate_function_based_on'))
            for row in spec['filters']:
                self.assertEqual(row[0], spec['document_type'])

    def test_money_only_on_the_paid_card(self):
        self.assertEqual([s['label'] for s in rules.DEFAULT_CARDS if s.get('money')], [rules.PAID_THIS_MONTH])

    def test_cards_for_several_roles_are_listed_once_in_order(self):
        rows = rules.default_rows()
        shown = rules.cards_for([rules.SUPERVISOR, rules.PROJECT_MANAGER], rows)
        self.assertEqual(shown, [rules.WAITING_APPROVAL, rules.WAITING_ENGINEER, rules.FACES_WAITING])
        self.assertEqual(len(shown), len(set(shown)))
        self.assertEqual(rules.cards_for(['Employee'], rows), [])

    def test_hr_confirmations_are_the_hr_head_s(self):
        self.assertNotIn(rules.HR_CHECKS, dict(rules.DEFAULT_ROLE_CARDS)[rules.HR_USER])
        self.assertIn(rules.HR_CHECKS, dict(rules.DEFAULT_ROLE_CARDS)[rules.HR_MANAGER])

    def test_an_allowed_method_must_be_a_whitelisted_get_method(self):
        def card_figure():
            return 1

        def post_only():
            return 1

        def plain():
            return 1
        whitelisted = {card_figure, post_only}
        methods = {card_figure: ['GET', 'POST'], post_only: ['POST']}
        self.assertIsNone(rules.method_refusal('erpnext.x.card_figure', card_figure, whitelisted, methods))
        self.assertIn('frappe.client', rules.method_refusal('frappe.client.get_list', card_figure, whitelisted, methods))
        self.assertIn('no such method', rules.method_refusal('erpnext.x.gone', None, whitelisted, methods))
        self.assertIn('not whitelisted', rules.method_refusal('erpnext.x.plain', plain, whitelisted, methods))
        self.assertIn('GET', rules.method_refusal('erpnext.x.post_only', post_only, whitelisted, methods))

    def test_allowed_methods_are_checked(self):
        self.assertEqual(rules.parse_methods('erpnext.a.b\nerpnext.a.b, hrms.c.d'), ('erpnext.a.b', 'hrms.c.d'))
        for wrong in ('os.system("x")', 'one', '\n'.join(f'a.b.c{n}' for n in range(21))):
            with self.assertRaises(ValueError):
                rules.parse_methods(wrong)

    def test_the_table_is_checked(self):
        with self.assertRaises(ValueError):
            rules.check_rows([('Guest', 'X', 1)])
        with self.assertRaises(ValueError):
            rules.check_rows([('R', 'X', 1), ('R', 'X', 2)])
        with self.assertRaises(ValueError):
            rules.check_rows([('R', 'X', 1)], existing_roles={'S'}, existing_cards={'X'})
        with self.assertRaises(ValueError):
            rules.check_rows([('R', 'Y', 1)], existing_roles={'R'}, existing_cards={'X'})
        self.assertEqual(rules.check_rows([('R', 'X', 1)], {'R'}, {'X'}), [('R', 'X', 1)])

    def test_report_and_dynamic_cards_are_not_for_the_phone(self):
        self.assertEqual(rules.describe(card('a', type='Report'))[1], 'report_card')
        self.assertEqual(rules.describe(card('a', dynamic_filters_json='[["ToDo","owner","=","frappe.session.user"]]'))[1],
                         'dynamic_filters')
        self.assertEqual(rules.describe(card('a', filters_json='not json'))[1], 'filters_invalid')

    def test_the_figure_is_asked_from_erpnext_s_own_call(self):
        described, reason = rules.describe(card(rules.PAID_THIS_MONTH))
        self.assertIsNone(reason)
        self.assertEqual(described['call'], 'frappe.desk.doctype.number_card.number_card.get_result')
        self.assertEqual(described['args']['doc']['function'], 'Sum')
        self.assertEqual(described['args']['doc']['aggregate_function_based_on'], 'base_paid_amount')
        self.assertTrue(described['money'])
        self.assertEqual(rules.describe(card('c', type='Custom', method='erpnext.some.method'))[1], 'custom_card')
        custom, _ = rules.describe(card('c', type='Custom', method='erpnext.some.method'), ('erpnext.some.method',))
        self.assertEqual(custom['call'], 'erpnext.some.method')
        self.assertEqual(rules.describe(card('c', type='Custom', method=''))[1], 'no_method')


class CallTests(unittest.TestCase):
    def test_a_project_manager_sees_their_default_cards(self):
        Site([rules.PROJECT_MANAGER], {'Field Attendance Entry', 'Field Face Capture'}).install()
        answer = api.cockpit_cards()
        self.assertEqual([c['name'] for c in answer['cards']], [rules.WAITING_APPROVAL, rules.FACES_WAITING])
        self.assertEqual(answer['skipped'], [])

    def test_a_card_the_person_may_not_read_is_left_out(self):
        Site([rules.ADMIN], {'System Alert', 'App Crash Report', 'Field Attendance Exception'}).install()
        names = [c['name'] for c in api.cockpit_cards()['cards']]
        self.assertNotIn(rules.PAID_THIS_MONTH, names)  # no read on Payment Entry
        self.assertIn(rules.ALERTS_OPEN, names)

    def test_the_admin_s_own_table(self):
        site = Site([rules.SUPERVISOR], {'ToDo', 'Field Attendance Entry'}, own=1,
                    table=[(rules.SUPERVISOR, 'Mine', 2), (rules.SUPERVISOR, rules.WAITING_APPROVAL, 1),
                           (rules.SUPERVISOR, 'Gone', 3), ('Accounts Manager', rules.PAID_THIS_MONTH, 1)])
        site.cards['Mine'] = card('Mine')
        site.cards['Dynamic'] = card('Dynamic')
        site.install()
        answer = api.cockpit_cards()
        self.assertEqual([c['name'] for c in answer['cards']], [rules.WAITING_APPROVAL, 'Mine'])
        self.assertEqual(answer['skipped'], [{'name': 'Gone', 'reason': 'no_card'}])

    def test_unreadable_cards_never_take_one_of_the_twelve_places(self):
        cards = {f'hidden {n}': card(f'hidden {n}', document_type='Secret') for n in range(15)}
        cards.update({f'open {n}': card(f'open {n}', document_type='ToDo') for n in range(15)})
        table = [('R', f'hidden {n}', n) for n in range(15)] + [('R', f'open {n}', 100 + n) for n in range(15)]
        Site(['R'], {'ToDo'}, cards=cards, own=1, table=table).install()
        shown = [c['name'] for c in api.cockpit_cards()['cards']]
        self.assertEqual(shown, [f'open {n}' for n in range(rules.MAX_CARDS)])

    def test_a_custom_card_is_shown_only_with_an_allowed_method(self):
        cards = {'Mine': card('Mine', type='Custom', method='erpnext.x.y.z', document_type='ToDo')}
        Site(['R'], {'ToDo'}, cards=cards, own=1, table=[('R', 'Mine', 1)]).install()
        self.assertEqual(api.cockpit_cards()['skipped'], [{'name': 'Mine', 'reason': 'custom_card'}])
        def figure():
            return 1
        fake.get_attr = lambda path: figure if path == 'erpnext.x.y.z' else None
        fake.whitelisted, fake.allowed_http_methods_for_whitelisted_func = {figure}, {figure: ['GET']}
        Site(['R'], {'ToDo'}, cards=cards, own=1, table=[('R', 'Mine', 1)], methods='erpnext.x.y.z').install()
        self.assertEqual(api.cockpit_cards()['cards'][0]['call'], 'erpnext.x.y.z')
        fake.allowed_http_methods_for_whitelisted_func = {figure: ['POST']}  # changed in the code since it was saved
        self.assertEqual(api.cockpit_cards()['skipped'], [{'name': 'Mine', 'reason': 'custom_card'}])

    def test_a_card_whose_document_type_is_gone(self):
        site = Site([rules.PROJECT_MANAGER], {'Field Attendance Entry', 'Field Face Capture'})
        site.doctypes_gone = {'Field Face Capture'}
        site.install()
        self.assertEqual(api.cockpit_cards()['skipped'], [{'name': rules.FACES_WAITING, 'reason': 'no_doctype'}])

    def test_switched_off(self):
        Site([rules.PROJECT_MANAGER], set()).install()
        fake.conf = {'cloud_features': {'phone_app': False}}
        with self.assertRaises(fake.PermissionError):
            api.cockpit_cards()

    def test_signed_in_only(self):
        Site([], set()).install()
        fake.session.user = 'Guest'
        with self.assertRaises(fake.AuthenticationError):
            api.cockpit_cards()

    def test_migrate_makes_missing_default_cards_and_changes_none(self):
        site = Site([], set(), cards={rules.WAITING_APPROVAL: card(rules.WAITING_APPROVAL)})
        site.install()
        made = cockpit.ensure_default_cards()
        self.assertNotIn(rules.WAITING_APPROVAL, made)  # it exists: left as the admin keeps it
        self.assertNotIn(rules.LEAVE_OPEN, made)  # no Leave Application on this site
        self.assertIn(rules.PAID_THIS_MONTH, made)
        paid = next(v for v in site.made if v['label'] == rules.PAID_THIS_MONTH)
        self.assertEqual(paid['currency'], 'INR')
        self.assertEqual(paid['dynamic_filters_json'], '[]')
        alerts = next(v for v in site.made if v['label'] == rules.ALERTS_OPEN)
        self.assertIsNone(alerts['currency'])
        self.assertIn(rules.WAITING_APPROVAL, json.loads(site.single['defaults_made']))  # existing: remembered

    def test_a_deleted_default_stays_deleted_and_a_failure_never_stops_the_migrate(self):
        del LOGGED[:]
        site = Site([], set(), cards={}, made_before=[rules.PAID_THIS_MONTH], failing=[rules.ALERTS_OPEN])
        site.install()
        made = cockpit.ensure_default_cards()
        self.assertNotIn(rules.PAID_THIS_MONTH, made)  # made once before, deleted by the admin since
        self.assertNotIn(rules.ALERTS_OPEN, made)
        self.assertIn(rules.CRASHES_WEEK, made)
        self.assertEqual(LOGGED, [f'Cockpit default card not made: {rules.ALERTS_OPEN}'])
        self.assertNotIn(rules.ALERTS_OPEN, json.loads(site.single['defaults_made']))  # tried again next migrate


class RecordTests(unittest.TestCase):
    def test_settings_record(self):
        import pathlib
        base = pathlib.Path(rules.__file__).parent / 'doctype'
        settings = json.loads((base / 'cockpit_settings' / 'cockpit_settings.json').read_text(encoding='utf-8'))
        self.assertEqual(settings['issingle'], 1)
        self.assertEqual(settings['track_changes'], 1)
        self.assertEqual([p['role'] for p in settings['permissions']], ['System Manager'])
        fields = {f['fieldname']: f for f in settings['fields']}
        self.assertEqual(fields['use_own_cards']['default'], '0')
        self.assertEqual(fields['cards']['options'], rules.ROW_DOCTYPE)
        self.assertEqual(fields['defaults_made']['hidden'], 1)
        self.assertIn('allowed_custom_methods', fields)


if __name__ == '__main__':
    unittest.main()
