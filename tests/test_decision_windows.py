"""How late a signed decision may still arrive, by kind (P311; owner and MD, 20 December 2026: owner-only settings with
sensible defaults, within limits fixed in code, because these guard money). The rules without Frappe (custom_hr/presence_rules.py, custom_hr/app_settings.py); the
server's own check on a request is in tests/test_presence_gates.py (SignedDecisions), the send-only token's rest in
tests/test_send_token.py.

These checks fail if a call that takes a signed decision has no kind in the one table (or the table names a call
that no longer signs); if a pay can be anything but a payment; if a document of no kind gets more than the fewest
hours; if a kind's default, code limit or owner level differs from the decision; if an admin who is not the owner can
change one; if a window is not read from its setting; or if the start answer does not carry the windows.
"""
import ast
import datetime
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
APP = ROOT / 'erpnext_drive_integrations'

from erpnext_drive_integrations.custom_hr import app_settings as a  # noqa: E402
from erpnext_drive_integrations.custom_hr import presence_rules as r  # noqa: E402

SIGNING = {'verify', 'approve', 'pay', 'VERIFY', 'APPROVE', 'PAY'}


def _dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        head = _dotted(node.value)
        return head and head + '.' + node.attr
    return None


def _signing():
    """The app's functions, what each refers to, those that ask for a signed decision themselves (whether they name a
    document: `presence.decides`, or a guard given more than the action), and all that reach one."""
    functions, imports = {}, {}
    for path in APP.rglob('*.py'):
        if re.search(r'(^test_|_tests?$)', path.stem):  # the app's own test modules
            continue
        parts = path.relative_to(ROOT).with_suffix('').parts
        module = '.'.join(parts[:-1] if parts[-1] == '__init__' else parts)
        package = '.'.join(parts[:-1])
        tree = ast.parse(path.read_text(encoding='utf-8'))
        names = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                base = node.module or ''
                if node.level:
                    up = package.split('.')[:len(package.split('.')) - node.level + 1]
                    base = '.'.join(up + ([base] if base else []))
                for alias in node.names:
                    names[alias.asname or alias.name] = base + '.' + alias.name
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    names[alias.asname or alias.name.split('.')[0]] = alias.name if alias.asname else \
                        alias.name.split('.')[0]
        imports[module] = names
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                functions[module + '.' + node.name] = (module, node)

    def resolve(module, name):
        head, _, rest = name.partition('.')
        known = imports[module]
        full = (known[head] + ('.' + rest if rest else '')) if head in known else module + '.' + name
        return full if full in functions else None

    signing, edges, asks = set(), {}, {}
    for full, (module, node) in functions.items():
        out, named = set(), False
        for inner in ast.walk(node):
            if isinstance(inner, ast.Call):
                called = (_dotted(inner.func) or '').rsplit('.', 1)[-1]
                given = len(inner.args) + sum(k.arg not in ('check_in', 'by_statement') for k in inner.keywords)
                named = named or called == 'decides' or (called == 'guard' and given > 1)
                if called == 'guard' and inner.args:
                    words = {getattr(x, 'value', None) for x in ast.walk(inner.args[0]) if isinstance(x, ast.Constant)}
                    words |= {x.attr for x in ast.walk(inner.args[0]) if isinstance(x, ast.Attribute)}
                    if words & SIGNING:
                        signing.add(full)
                if called == 'require_signed_decision' and not full.endswith('.guard'):
                    signing.add(full)
            if isinstance(inner, (ast.Name, ast.Attribute)):
                target = resolve(module, _dotted(inner) or '') if _dotted(inner) else None
                if target and target != full:
                    out.add(target)
        edges[full] = out
        if full in signing:
            asks[full] = named
    grown = True
    while grown:
        grown = False
        for full, out in edges.items():
            if full not in signing and out & signing:
                signing.add(full)
                grown = True
    return functions, edges, asks, signing


def signed_methods():
    """Every whitelisted function of the app that reaches a verify, approve or pay guard (or the signed-decision check
    itself), followed through the calls and references between the app's own modules. Over-counting is safe: a call
    found here needs a kind in the table."""
    functions, _edges, _asks, signing = _signing()
    whitelisted = {full for full in signing
                   if any('whitelist' in ast.unparse(d) for d in functions[full][1].decorator_list)}
    return {full[len(r.PACKAGE):] for full in whitelisted}


def refused_late():
    """The signed calls the server refuses `decision_too_old` once `decision_signature_seconds` passed: the first guard
    on their way names no document (`presence.stale_check`)."""
    _functions, edges, asks, _all = _signing()
    found = set()
    for method in signed_methods():
        level, seen = {r.PACKAGE + method}, set()
        while level and not level & set(asks):
            seen |= level
            level = set().union(*(edges[each] for each in level)) - seen
        if not any(asks[each] for each in level & set(asks)):
            found.add(method)
    return found


def listed_late():
    """API.md's "No late resend" list."""
    api = (APP / 'custom_hr/API.md').read_text(encoding='utf-8')
    return set(re.findall(r'`([a-z_]+(?:\.[a-z_]+)+)`', api.split('\nNo late resend', 1)[1].split('; and bulk pay', 1)[0]))


class RefusedLate(unittest.TestCase):
    def test_api_md_lists_every_call_that_is_refused_late(self):
        # The site walk's close and a drawn zone carry their own signature, never a signed decision's header (API.md).
        own = {'custom_hr.site_boundary_service.close', 'custom_hr.site_zones.propose_drawn'}
        methods = phone_calls('val METHODS: Set<String> = ')
        self.assertFalse(methods & {r.PACKAGE + each for each in own}, 'the phone signs no decision for these')
        found = refused_late() - own
        self.assertGreater(len(found), 20, 'the search finds the calls')
        self.assertEqual(sorted(found), sorted(listed_late()))

    def test_the_phone_has_the_same_list(self):
        """The phone promises "it will send by itself" only for a call the server takes late (core SignedDecision SD20)."""
        server = {r.PACKAGE + method for method in listed_late()}
        no_late = phone_calls('val NO_LATE: Set<String> = ')
        self.assertGreater(len(no_late), 10)
        # Every name must resolve to a call (`phone_calls`), so none can drop out of this comparison unseen.
        self.assertEqual(sorted(no_late | (phone_calls('private val NOT_RESENT = ') & server)),
                         sorted(server & phone_calls('val METHODS: Set<String> = ')))


class EveryCallHasAKind(unittest.TestCase):
    def test_every_signed_call_is_in_the_table_and_only_those(self):
        found = signed_methods()
        self.assertGreater(len(found), 40, 'the search finds the signed calls')
        self.assertEqual(sorted(found - set(r.METHOD_KINDS)), [], 'a signed call without a kind: add it to METHOD_KINDS')
        self.assertEqual(sorted(set(r.METHOD_KINDS) - found), [], 'METHOD_KINDS names a call that no longer signs')

    def test_every_kind_in_the_tables_is_a_kind(self):
        allowed = set(r.DECISION_KINDS) | {r.OTHER, r.BY_DOCUMENT, r.SIGNAL_ONLY}
        self.assertNotIn(r.UNKNOWN, set(r.METHOD_KINDS.values()) | set(r.DOCUMENT_KINDS.values()))
        self.assertLessEqual(set(r.METHOD_KINDS.values()), allowed)
        self.assertLessEqual(set(r.DOCUMENT_KINDS.values()), set(r.DECISION_KINDS))
        for doctype in r.PAY_DOCTYPES:
            self.assertEqual(r.DOCUMENT_KINDS[doctype], r.PAYMENTS, doctype)


class WhichKind(unittest.TestCase):
    def test_a_pay_is_always_a_payment(self):
        for method in ('erpnext_drive_integrations.custom_hr.api.verify', 'frappe.client.submit', '', None):
            self.assertEqual(r.decision_kind(method, r.PAY, 'Purchase Order'), r.PAYMENTS)

    def test_a_call_of_the_table_has_its_kind(self):
        self.assertEqual(r.decision_kind(r.PACKAGE + 'custom_hr.api.review', r.APPROVE), 'attendance')
        self.assertEqual(r.decision_kind(r.PACKAGE + 'custom_hr.api.hr_leave_apply', r.APPROVE, 'Employee'), 'leave')
        self.assertEqual(r.decision_kind(r.PACKAGE + 'custom_hr.api.person_block', r.APPROVE), r.OTHER)

    def test_the_calls_of_hr_requests_and_the_relink_P311_after_391(self):
        most = a.resolve({**{'decision_resend_hours_' + k: m for k, _, m, _ in a.DECISION_WINDOWS},
                          'decision_resend_hours': 72}).get  # every setting at its most: the relink stays 0
        relink = r.PACKAGE + 'custom_hr.api.hr_employee_relink'
        self.assertEqual(r.decision_kind(relink, r.APPROVE), r.SIGNAL_ONLY)
        self.assertEqual(r.decision_hours(relink, r.APPROVE, None, most), 0)
        self.assertEqual(r.decision_hours(relink, r.APPROVE, 'Employee', most), 0)
        read = a.resolve({'decision_resend_hours_attendance': 24, 'decision_resend_hours_leave': 6}).get
        for call in ('make', 'decide', 'cancel'):
            method = r.PACKAGE + 'custom_hr.api.hr_request_' + call
            self.assertEqual(r.decision_kind(method, r.APPROVE), 'attendance')
            self.assertEqual(r.decision_hours(method, r.APPROVE, 'Attendance Request', read), 24)
            self.assertEqual(r.decision_hours(method, r.APPROVE, 'Shift Assignment', read), 24)
            self.assertEqual(r.decision_hours(method, r.APPROVE, 'Compensatory Leave Request', read), 6, 'leave, fewer')

    def test_a_call_that_decides_any_document_takes_the_documents_kind(self):
        decide = r.PACKAGE + 'notifications.api.approval_decide'
        for doctype, kind in (('Purchase Order', 'purchases'), ('Material Request', 'purchases'),
                              ('Expense Claim', 'expenses'), ('Employee Advance', 'petty_cash'),
                              ('Stock Entry', 'store_issues'), ('Leave Application', 'leave'), ('Team Task', 'tasks'),
                              ('Payment Entry', r.PAYMENTS), ('Journal Entry', r.PAYMENTS),
                              ('Sales Order', r.UNKNOWN), (None, r.UNKNOWN)):
            self.assertEqual(r.decision_kind(decide, r.APPROVE, doctype), kind, doctype)
        # Frappe's own routes and the REST document routes are not in the table: the document decides.
        self.assertEqual(r.decision_kind('frappe.model.workflow.apply_workflow', r.APPROVE, 'Stock Entry'),
                         'store_issues')
        self.assertEqual(r.decision_kind('/api/resource/Expense Claim/EC-1', r.APPROVE, 'Expense Claim'), 'expenses')


class TheSettings(unittest.TestCase):
    # Owner, 21 December 2026 (#459): every kind 0 to 24 hours, payments (and bank details) 0 to 4.
    DECIDED = {'attendance': (24, 24), 'team_marks': (24, 24), 'leave': (24, 24), 'tasks': (24, 24),
               'machinery_hours': (24, 24), 'petty_cash': (4, 24), 'purchases': (4, 24), 'expenses': (4, 24),
               'store_issues': (4, 24), 'payments': (0, 4)}

    def test_each_kind_is_an_owner_setting_with_its_default_and_a_limit_fixed_in_code(self):
        self.assertEqual(set(self.DECIDED), set(r.DECISION_KINDS))
        for kind, (hours, most) in self.DECIDED.items():
            setting = a.BY_KEY[r.window_setting(kind)]
            self.assertEqual((setting.default, setting.low, setting.high, setting.owner_only, setting.phone),
                             (hours, 0, most, True, True), kind)
            self.assertEqual(a.check(setting, 0), 0)
            self.assertEqual(a.check(setting, most), most)
            for bad in (-1, most + 1, 1.5):
                with self.subTest(kind=kind, bad=bad), self.assertRaises(a.SettingError):
                    a.check(setting, bad)
        self.assertEqual(r.window_setting(r.OTHER), 'decision_resend_hours')

    def test_an_admin_who_is_not_the_owner_cannot_change_them_and_the_owner_only_within_the_limits(self):
        keys = [r.window_setting(kind) for kind in r.DECISION_KINDS] + ['send_key_idle_days']
        for key in keys:
            self.assertIn(key, a.OWNER_ONLY)
            setting = a.BY_KEY[key]
            changed = 1 if setting.default != 1 else 2
            with self.subTest(key=key), self.assertRaises(a.SettingError) as caught:
                a.validate({key: changed}, {}, owner=False)
            self.assertEqual(caught.exception.code, 'owner_only', key)
            self.assertEqual(a.validate({key: changed}, {}, owner=True)[key], changed, key)
            self.assertEqual(a.validate({key: setting.default}, {}, owner=False)[key], setting.default, key)
        # Past the code's limits even the owner's save is refused, and a value written around the page is not used.
        for key, value in (('decision_resend_hours_payments', 5), ('decision_resend_hours_purchases', 25)):
            with self.subTest(key=key), self.assertRaises(a.SettingError):
                a.validate({key: value}, {}, owner=True)
            self.assertEqual(a.resolve_leniently({key: value})[0][key], a.BY_KEY[key].default)

    def test_a_document_of_no_kind_takes_the_fewest_hours(self):
        values = a.resolve({})
        self.assertEqual(r.window_hours(r.UNKNOWN, values.get), 0)
        values = a.resolve({'decision_resend_hours_payments': 3})
        self.assertEqual(r.window_hours(r.UNKNOWN, values.get), 3)
        self.assertEqual(r.window_seconds(0, a.resolve({}).get), 120, 'never less than a fresh signature')
        self.assertEqual(r.window_seconds(24, a.resolve({}).get), 24 * 3600)

    def test_a_call_of_a_fixed_kind_takes_the_fewer_hours_of_a_known_document_it_decides(self):
        read = a.resolve({}).get
        decide = r.PACKAGE + 'custom_hr.api.team_request_decide'  # a call of no kind (24 hours)
        self.assertEqual(r.decision_hours(decide, r.APPROVE, 'Payment Entry', read), 0)
        self.assertEqual(r.decision_hours(decide, r.APPROVE, 'Purchase Order', read), 4)
        self.assertEqual(r.decision_hours(decide, r.APPROVE, 'Field Team Request', read), 24, 'a type of no kind: the call')
        self.assertEqual(r.decision_hours(decide, r.APPROVE, None, read), 24)

    def test_bank_details_decide_where_money_goes_so_they_are_payments(self):
        # P311 (MD's standing rule: stricter only): a person's or a vendor's bank details.
        # Every employee document review too (the owner's agent, 21 December 2026, #459, within the owner's
        # words "bank details counted as payments").
        for method in ('custom_hr.pay_privacy.review_request', 'custom_hr.pay_privacy.review_document',
                       'onboarding.vendor.approve', 'onboarding.amendment.approve'):
            self.assertEqual(r.decision_kind(r.PACKAGE + method, r.APPROVE), r.PAYMENTS, method)
            self.assertEqual(r.decision_hours(r.PACKAGE + method, r.APPROVE, None, a.resolve({}).get), 0, method)
        # The one-use mark lasts MOST_HOURS: it must outlive every window, of every kind and of a call of no kind.
        self.assertEqual(r.MOST_HOURS, max([most for _, _, most, _ in a.DECISION_WINDOWS]
                                           + [a.BY_KEY['decision_resend_hours'].high]))

    def test_an_upgrade_never_loosens_the_window_a_site_had_P311_patch(self):
        five = ['decision_resend_hours_' + k for k in ('attendance', 'team_marks', 'leave', 'tasks', 'machinery_hours')]

        def looser(stored):  # as the patch reads them: the values the site enforces
            return a.never_looser(a.resolve_leniently(stored)[0])
        self.assertEqual(looser({'decision_resend_hours': 6}), {k: 6 for k in five})
        self.assertEqual(looser({'decision_resend_hours': '6'}), {k: 6 for k in five}, 'stored as text')
        self.assertEqual(looser({'decision_resend_hours': 48}), {})
        self.assertEqual(looser({'decision_resend_hours': 24}), {})
        self.assertEqual(looser({}), {}, 'a fresh site: nothing')
        self.assertEqual(looser({'decision_resend_hours': ''}), {})
        # Out of range (1-72): the site ran on 24, so nothing; never 0 or -3 into the kinds.
        self.assertEqual(looser({'decision_resend_hours': 0}), {})
        self.assertEqual(looser({'decision_resend_hours': -3}), {})
        # Idempotent: after the patch wrote them, nothing more.
        self.assertEqual(looser({'decision_resend_hours': 6, **{k: 6 for k in five}}), {})
        # Only ever lowers: a kind the owner set lower already stays; money kinds come down too below their 4 hours.
        self.assertNotIn(five[0], looser({'decision_resend_hours': 6, five[0]: 2}))
        low = looser({'decision_resend_hours': 2})
        self.assertEqual(low['decision_resend_hours_purchases'], 2)
        self.assertNotIn('decision_resend_hours_payments', low)
        self.assertTrue(all(v <= 2 for v in low.values()))
        patches = (APP / 'patches.txt').read_text(encoding='utf-8')
        post = patches[patches.index('[post_model_sync]'):]
        self.assertIn('erpnext_drive_integrations.custom_hr.patches.decision_windows_never_looser', post)

    def _run_patch(self, stored, newest=None):
        """The patch's own execute(), with the stored settings and the newest version given; answers (writes, the
        version sources recorded, the error-log titles)."""
        import importlib
        import types
        from unittest import mock
        writes, logs = {}, []
        frappe = types.ModuleType('frappe')
        frappe.db = types.SimpleNamespace(set_single_value=lambda doctype, key, v: writes.__setitem__(key, v))
        frappe.log_error = lambda title=None, message=None: logs.append((title, message))
        record = mock.Mock(return_value=1)
        name = 'erpnext_drive_integrations.custom_hr.patches.decision_windows_never_looser'
        with mock.patch.dict(sys.modules, {'frappe': frappe}), \
                mock.patch.object(a, '_stored', return_value=(dict(stored), [])), \
                mock.patch.object(a, 'newest_record', return_value=newest), \
                mock.patch.object(a, 'record_version', record):
            sys.modules.pop(name, None)
            importlib.import_module(name).execute()
            sys.modules.pop(name, None)
        return writes, [c.args[0] for c in record.call_args_list], logs

    def test_the_never_looser_patch_itself_P311(self):
        five = ['decision_resend_hours_' + k for k in ('attendance', 'team_marks', 'leave', 'tasks', 'machinery_hours')]
        writes, versions, logs = self._run_patch({'decision_resend_hours': 6})
        self.assertEqual(writes, {k: 6 for k in five})
        self.assertEqual(len(versions), 1)
        self.assertEqual(logs, [])
        for bad in (0, -3, 'x'):  # out of range: the site enforced 24, so no change at all
            self.assertEqual(self._run_patch({'decision_resend_hours': bad}), ({}, [], []), bad)
        self.assertEqual(self._run_patch({}), ({}, [], []), 'a fresh site')
        # A held value (the database says 72, the newest version 6): the version's 6 is what the site enforces.
        held = {'app': {'decision_resend_hours': 6}}
        writes, versions, logs = self._run_patch({'decision_resend_hours': 72}, held)
        self.assertEqual(writes, {k: 6 for k in five}, 'lowered to the enforced value, never left at 24')
        self.assertEqual(versions, [], 'held owner-only values are never saved as a new version')
        self.assertEqual(len(logs), 1)
        self.assertIn('decision_resend_hours', logs[0][1])

    def test_the_window_is_read_from_the_setting(self):
        now = datetime.datetime(2026, 12, 2, 15, 1)  # 4 hours and a minute after the fingerprint
        document = dict(user='u', method='m', request_id='r', body_sha256='b', signed_at='2026-12-02T11:00:00',
                        clock_offset_s=0)
        sent = {k: document[k] for k in r.DECISION_SIGNED}
        values = a.resolve({})
        for kind, refused in (('purchases', ('signature_expired', 'signed_at')), ('attendance', None),
                              ('payments', ('signature_expired', 'signed_at'))):
            resend = values[r.window_setting(kind)] * 3600
            self.assertEqual(r.decision_problem(document, sent, now, 120, resend_seconds=resend), refused, kind)
        values = a.resolve({'decision_resend_hours_purchases': 5})
        self.assertIsNone(r.decision_problem(document, sent, now, 120,
                                             resend_seconds=values['decision_resend_hours_purchases'] * 3600))


NATIVE = ROOT / 'mobile-native'


def kotlin_strings():
    """Every `const val` and `val ... = setOf(...)` of the app's Kotlin, resolved to its text (or set of texts), by
    `Object.NAME`: string literals joined with `+`, names of the same object, of the same file or `Object.NAME`."""
    raw, by_name = {}, {}
    for path in NATIVE.rglob('src/main/kotlin/**/*.kt'):
        scope = None
        for line in path.read_text(encoding='utf-8').splitlines():
            head = re.match(r'(?:internal |private )?(?:data )?(?:object|class) (\w+)', line)
            if head:
                scope = head.group(1)
            found = re.match(r'\s+(?:private |internal )?(?:const )?val (\w+)(?:: [\w<>]+)? = (.+)$', line)
            if found and scope:
                key = scope + '.' + found.group(1)
                raw[key] = (scope, path, found.group(2).strip())
                by_name.setdefault((path, found.group(1)), key)
    cache = {}

    def resolve(key):
        if key in cache:
            return cache[key]
        scope, path, expr = raw[key]

        def name(token):
            token = token.strip()
            if token.startswith('"'):
                return token.strip('"')
            full = token if '.' in token else scope + '.' + token
            if full not in raw:
                full = by_name.get((path, token), full)
            return resolve(full)
        if expr.startswith('setOf('):
            body = expr[len('setOf('):expr.rindex(')')]
            values = set()
            for item in [x for x in body.split(',') if x.strip()]:
                got = name(item)
                values |= got if isinstance(got, set) else {got}
            cache[key] = values
        else:
            parts = [name(x) for x in expr.split(' + ')]
            if all(isinstance(x, set) for x in parts):
                cache[key] = set().union(*parts)
            else:
                cache[key] = ''.join(parts)
        return cache[key]
    return raw, resolve


def phone_calls(head):
    """The full names of the calls in core SignedDecision's set that starts with `head`. A name that does not resolve to
    one of the server's calls is an error here, never left out."""
    source = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/SignedDecision.kt').read_text(encoding='utf-8')
    body = source[source.index(head + 'setOf(') + len(head + 'setOf('):]
    body = body[:body.index('\n\n')]
    listed, extra = body.split(') + ', 1) if ') + ' in body else (body[:body.rindex(')')], '')
    _raw, resolve = kotlin_strings()
    items = [x.strip() for x in re.sub(r'//[^\n]*', '', listed).replace('\n', ' ').split(',') if x.strip()]
    items += [x.strip() for x in extra.split('+') if x.strip()]
    calls = set()
    for item in items:
        if item.startswith('HR + '):
            got = 'erpnext_drive_integrations.custom_hr.api.' + item.split('"')[1]
        else:
            got = resolve(item if '.' in item else 'SignedDecision.' + item)
        got = got if isinstance(got, set) else {got}
        unknown = sorted(each for each in got if each.removeprefix(r.PACKAGE) not in r.METHOD_KINDS)
        if unknown:
            raise AssertionError(f'{item} is not a signed call of the server: {unknown}')
        calls |= got
    return calls


class ThePhoneKnowsTheSameCalls(unittest.TestCase):
    def test_every_call_the_phone_signs_has_a_kind_on_the_server(self):
        # P311: a renamed call would fall to the fewest hours on the phone without anyone noticing; fail here instead.
        self.assertGreater(len(phone_calls('val METHODS: Set<String> = ')), 40)

    def test_a_name_that_does_not_resolve_is_an_error(self):
        source = (NATIVE / 'core/src/main/kotlin/com/example/erp/core/SignedDecision.kt')
        text = source.read_text(encoding='utf-8')
        for wrong in ('AdminLists.NO_SUCH_CALL', 'AdminLists.BLOCK_WARNING'):  # unknown; a text that is no call
            changed = text.replace('AdminLists.LIFT, AdminLists.BLOCK,', f'AdminLists.LIFT, {wrong},', 1)
            self.assertNotEqual(changed, text)
            read = Path.read_text
            with self.subTest(wrong), self.assertRaises((KeyError, AssertionError)), mock.patch.object(
                    Path, 'read_text', lambda path, *a, **k: changed if path == source else read(path, *a, **k)):
                phone_calls('val METHODS: Set<String> = ')


class TheStartAnswer(unittest.TestCase):
    def test_the_phone_gets_every_window_and_the_kind_of_every_call(self):
        values = a.resolve({'decision_resend_hours_payments': 2})
        out = r.decision_windows(values)
        self.assertEqual(out['hours']['payments'], 2)
        self.assertEqual(out['hours']['purchases'], 4)
        self.assertEqual(out['hours'][r.OTHER], 24)
        self.assertEqual(set(out['hours']), set(r.DECISION_KINDS) | {r.OTHER, r.SIGNAL_ONLY})
        self.assertEqual(out['hours'][r.SIGNAL_ONLY], 0)
        self.assertEqual(out['signal_seconds'], 120)
        self.assertEqual(out['pay_kind'], 'payments')
        self.assertEqual(out['methods'][r.PACKAGE + 'custom_hr.api.verify'], 'team_marks')
        self.assertEqual(out['documents']['Payment Entry'], 'payments')
        self.assertEqual((out['other'], out['by_document'], out['unknown']), (r.OTHER, r.BY_DOCUMENT, r.UNKNOWN))
        self.assertTrue(all(type(v) is int for v in out['hours'].values()))
        # The flat settings carry the same numbers, as every other setting.
        flat = a.phone_values(values, {})
        self.assertEqual((flat['decision_resend_hours_payments'], flat['send_key_idle_days']), (2, 3))


if __name__ == '__main__':
    unittest.main()
