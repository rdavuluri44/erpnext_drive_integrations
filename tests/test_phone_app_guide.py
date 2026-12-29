"""Every setting and every refusal code of the phone app and of its server part stands in a guide (P376).

The owner, 24 December 2026: "make sure you dont forget this." A person who sets the app up reads the guide, not the code, so
a new setting without its default and range there, or a refusal code nobody explains, stops the pull request.

* Settings: every settings page of the app and its server part, compared word for word with the table in
  docs/guides/phone-app.md (the default and range the code itself applies); a field without a range is looked for by name.
* Refusal codes: the ones raised in the modules the app calls (custom_hr/contract.py), and the ones the app itself asks for
  that the server raises anywhere. Each stands in backticks in one of the guides.

No live site. Written with AI assistance (Claude Code).
"""
import ast
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from erpnext_drive_integrations.custom_hr import app_settings, contract, face_settings  # noqa: E402
from erpnext_drive_integrations.notifications import mail_rules, rules as notice_rules  # noqa: E402
from erpnext_drive_integrations.phone_app import crash_rules, signup_rules  # noqa: E402

SERVER = ROOT / 'erpnext_drive_integrations'
GUIDES = ROOT / 'docs/guides'
CODE = r'[a-z][a-z0-9]*(?:_[a-z0-9]+)*'
# Functions and errors that carry a refusal code as a plain text argument.
REFUSES = re.compile(r'refus|^_?(?:stop|deny|fail|no)$|(?:Error|Stop|Denied)$', re.I)
# The app's settings pages: every field of them stands in a guide by name, whatever its kind.
PAGES = ('custom_hr/doctype/field_face_settings', 'custom_hr/doctype/phone_app_settings', 'mobile_push/doctype/native_sign_in_settings', 'notifications/doctype/notification_service_settings',
         'phone_app/doctype/app_crash_settings', 'phone_app/doctype/cockpit_settings', 'phone_app/doctype/phone_sign_up_settings')
LAYOUT = {'Section Break', 'Column Break', 'Tab Break', 'HTML', 'Heading', 'Button', 'Fold'}


def shown(value):
    """A default as the guide writes it."""
    if isinstance(value, (list, tuple)):
        return ', '.join(str(v) for v in value) or 'none'
    return 'none' if value in (None, '') else str(value)


def numbers(path, *names):
    """Whole numbers a module that needs Frappe sets at its top, read without importing it: `A, B = 1, 2`."""
    found = {}
    for node in ast.parse((SERVER / path).read_text(encoding='utf-8')).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Tuple) and isinstance(node.value, ast.Tuple):
            found.update(zip((t.id for t in node.targets[0].elts), (getattr(v, 'value', None) for v in node.value.elts)))
    return tuple(found[name] for name in names)


def rows():
    """{key: (page, default, range)} of every setting with a rule in the code, as the guide's table has them."""
    out = {}

    def add(key, page, default, limits, owner_only=False):
        assert key not in out, key
        out[key] = (page + (' (owner)' if owner_only else ''), shown(default), limits)

    for s in face_settings.SETTINGS:
        add(s.key, 'Field Face Settings', s.default, f'{s.low} to {s.high}', s.owner_only)
    for s in app_settings.SETTINGS:
        add(s.key, 'Phone App Settings', s.default, s.range_text(), s.owner_only)
    for page, specs in (('Phone Sign Up Settings', signup_rules.SETTINGS), ('App Crash Settings', crash_rules.SETTINGS)):
        for s in specs:
            add(s['key'], page, s['default'], f"{s['low']} to {s['high']}", s.get('owner_only', False))
    for key, (default, low, high) in mail_rules.LIMITS.items():
        add(key, 'Notification Service Settings', default, f'{low} to {high}')
    for key, (low, high) in notice_rules.LIMITS.items():
        add(key, 'Notification Service Settings', getattr(notice_rules.Timing, key), f'{low} to {high}')
    for key, path, names in (('max_sign_in_days', 'portal/mobile.py', ('SIGN_IN_DAYS_DEFAULT', 'SIGN_IN_DAYS_MIN', 'SIGN_IN_DAYS_MAX')),
                             ('trace_keep_days', 'portal/trace.py', ('KEEP_DEFAULT', 'KEEP_MIN', 'KEEP_MAX'))):
        default, low, high = numbers(path, *names)
        add(key, 'Native Sign-in Settings', default, f'{low} to {high}')
    return out


def row(key, page, default, limits):
    return f'| `{key}` | {page} | {default} | {limits} |'


def raised(source):
    """{code} a server module refuses with: a text argument that is a code, `code='...'` and `{'code': '...'}`."""
    found = set()

    def take(node):
        for n in ast.walk(node):  # also the two ends of `'a' if x else 'b'`
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and re.fullmatch(CODE, n.value):
                found.add(n.value)

    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            name = getattr(node.func, 'id', None) or getattr(node.func, 'attr', '')
            if REFUSES.search(name):
                for a in node.args:
                    if isinstance(a, ast.Constant) and isinstance(a.value, str) and '_' in a.value or isinstance(a, ast.IfExp):
                        take(a.body if isinstance(a, ast.IfExp) else a)
                        if isinstance(a, ast.IfExp):
                            take(a.orelse)
            for k in node.keywords:
                if k.arg == 'code' and isinstance(k.value, (ast.Constant, ast.IfExp)):
                    take(k.value)
        elif isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value == 'code' and isinstance(v, ast.Constant):
                    take(v)
    return found


def asked(source):
    """{code} the app's Kotlin compares a refusal with: `code == "x"`, `code in setOf("x")` and the branches of `when (code)`."""
    source = re.sub(r'/\*.*?\*/|//[^\n]*', '', source, flags=re.S)
    found = set(re.findall(r'\bcode\b[\w"\])]*\s*[!=]=\s*"(%s)"' % CODE, source))
    for group in re.findall(r'\bcode\s+!?in\s+\w+Of\(([^)]*)\)', source):
        found |= set(re.findall(r'"(%s)"' % CODE, group))
    for start in re.finditer(r'\bwhen\s*\([^()]*\bcode\b[^()]*(?:\([^()]*\))?[^()]*\)\s*\{', source):
        depth, at = 1, start.end()
        while depth and at < len(source):
            depth += {'{': 1, '}': -1}.get(source[at], 0)
            at += 1
        for branch in re.findall(r'((?:"%s"\s*,?\s*)+)->' % CODE, source[start.end():at]):
            found |= set(re.findall(r'"(%s)"' % CODE, branch))
    return found


def server_files():
    return [p for p in SERVER.glob('**/*.py') if 'test' not in p.name and 'tests' not in p.parts]


def guide_texts():
    return '\n'.join(p.read_text(encoding='utf-8') for p in sorted(GUIDES.glob('*.md')))


def codes():
    """The codes that must be explained: raised in a module the app calls, or asked for by the app and raised by the server."""
    every, called = set(), set()
    for path in server_files():
        got = raised(path.read_text(encoding='utf-8'))
        every |= got
        if path.relative_to(SERVER).as_posix() in contract.MODULES:
            called |= got
    app = set()
    for path in (ROOT / 'mobile-native').glob('*/src/main/**/*.kt'):
        app |= asked(path.read_text(encoding='utf-8'))
    return called | (app & every)


def unnamed(names, text):
    return sorted(n for n in names if f'`{n}`' not in text)


class Settings(unittest.TestCase):
    guide = (GUIDES / 'phone-app.md').read_text(encoding='utf-8')

    def test_every_setting_has_its_default_and_range(self):
        missing = [row(k, *v) for k, v in sorted(rows().items()) if row(k, *v) not in self.guide]
        self.assertEqual([], missing, 'docs/guides/phone-app.md, "Every setting": put these rows in (or correct them)')

    def test_the_guide_names_no_setting_that_is_gone(self):
        table = re.findall(r'^\| `(%s)`' % CODE, self.guide.split('<!-- settings:start -->')[1].split('<!-- settings:end -->')[0], re.M)
        self.assertEqual([], sorted(set(table) - set(rows())))
        self.assertEqual(len(table), len(set(table)))

    def test_the_other_settings_pages(self):
        text, missing = guide_texts(), []
        for page in PAGES:
            path = SERVER / page
            for f in json.loads((path / f'{path.name}.json').read_text(encoding='utf-8'))['fields']:
                if f['fieldtype'] not in LAYOUT and not f.get('read_only') and f'`{f["fieldname"]}`' not in text:
                    missing.append(f'{path.name}: {f["fieldname"]}')
        self.assertEqual([], missing, 'no guide names these settings')

    def test_the_apps_own_list_is_the_servers(self):
        source = (ROOT / 'mobile-native/core/src/main/kotlin/com/example/erp/core/AppSettings.kt').read_text(encoding='utf-8')
        keys = set(re.findall(r'= (?:OneOf|Texts|Whole|YesNo)\("(%s)"' % CODE, source))
        self.assertGreater(len(keys), 40)
        self.assertEqual([], unnamed(keys - set(rows()), self.guide), 'settings of the app alone that its guide does not name')

    def test_a_forgotten_setting_is_found(self):
        key, values = next(iter(sorted(rows().items())))
        without = self.guide.replace(row(key, *values), '')
        self.assertNotIn(row(key, *values), without)
        changed = (values[0], values[1] + '1', values[2])
        self.assertNotIn(row(key, *changed), self.guide)


class RefusalCodes(unittest.TestCase):
    def test_every_code_is_explained(self):
        found = codes()
        self.assertGreater(len(found), 200)
        self.assertEqual([], unnamed(found, guide_texts()), 'no guide explains these refusal codes (docs/guides/phone-app.md, "Refusal codes")')

    def test_the_readers(self):
        self.assertEqual({'a_b', 'c_d', 'e', 'f_g', 'h_i'}, raised(
            "refuse('Sentence.', 'a_b')\nraise RuleError('Words', 'c_d')\nx(code='e')\ny = {'code': 'f_g'}\n_no('h_i')\nother('not_one')"))
        self.assertEqual({'k_l', 'm_n'}, raised("refuse('x', 'k_l' if y else 'm_n')"))
        self.assertEqual({'a_b', 'c', 'd_e', 'f_g', 'h_i'}, asked(
            'if (reply.code == "a_b" || code != "c") x()\nif (code in setOf("d_e")) y()\n'
            'when (no.code) { "f_g", "h_i" -> { z("nothing_here") }\n else -> null }\nval other = "not_one" // code == "gone"'))

    def test_a_forgotten_code_is_found(self):
        self.assertEqual(['brand_new_code'], unnamed({'brand_new_code', 'not_allowed'}, guide_texts()))


if __name__ == '__main__':
    unittest.main()
