"""The phone app and the server name the same calls (P390, 24 December 2026).

Read from the source, never from the map of tools/build_code_atlas.py: no site, no Frappe, no parser package.
1. Every server call the Kotlin app names exists as a whitelisted function here, also one put together from a prefix
   constant (`HR + "name"`) and one that only stands in a table (Outbox.ROUTES).
2. tests/endpoint_classes.txt names every other whitelisted function, one name a line, so a new one is added on purpose. A
   line for a function that is gone, or that the app now calls, fails too.
What it does not read: a name that travels through a variable or a parameter before something is added to it, one read from a
server's answer or a setting, and a function whitelisted by code outside this repository.
"""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = 'erpnext_drive_integrations'
CLASSES = Path(__file__).with_name('endpoint_classes.txt')
# Calls of Frappe and Frappe HR: their source is not in this repository, so a new one is looked up there and added here.
OF_OTHERS = {
    'frappe.client.get', 'frappe.client.get_list', 'frappe.core.doctype.file.file.download_file',
    'frappe.desk.doctype.number_card.number_card.get_result', 'frappe.integrations.oauth2.authorize',
    'frappe.integrations.oauth2.get_token', 'frappe.integrations.oauth2.revoke_token', 'hrms.api.get_holidays_for_employee',
    'hrms.api.get_leave_applications', 'hrms.api.get_leave_balance_map'}
ROOTS = rf'(?:{SERVER}|frappe|hrms|erpnext)'
FULL = rf'{ROOTS}(?:\.\w+){{2,}}'
# The only files of the app that write the address of a call: they put a name read elsewhere behind it, or look for it.
ADDRESSES = {'DrawnFence.kt', 'HttpTransport.kt', 'KeyFlow.kt', 'PrivateLink.kt', 'SignIn.kt'}
HOLE = '\0'  # stands for `$x` or `${...}` in the text of a string
STOP = re.compile(r'"""|"|//|/\*|\{|\}|\'(?:\\u\w{4}|\\.|[^\'\\\n])\'')
# The two places where a wrapper of frappe.whitelist is made, and the one where functions are made from a table.
WRAPPERS = {'custom_hr/presence.py', 'private_network/tpm.py', 'private_network/waiting.py'}
TABLE = 'notifications/entry_points.py'


class Kotlin:
    """One Kotlin file read once: `bare` is the source with the same places, comments and the texts of strings blanked (a text
    of one word stays); what stands in a template stays too, since it is code. `strings`: (start, end, text, in a template)."""

    def __init__(self, source):
        self.source, self.strings, self.templates = source, [], []
        self.out = list(re.sub(r'[^\n]', ' ', source))
        self.code(0, 0)
        self.bare = ''.join(self.out)

    def line(self, at):
        return self.source.count('\n', 0, at) + 1

    def code(self, at, depth):
        """Reads code up to the end of the file, or up to the `}` that closes the template it stands in."""
        source, braces = self.source, 0
        while True:
            m = STOP.search(source, at)
            end = m.start() if m else len(source)
            self.out[at:end] = source[at:end]
            if not m:
                return end
            at, what = m.end(), m.group(0)
            if what in ('"', '"""'):
                at = self.string(m.start(), what, depth)
            elif what == '//':
                at = found if (found := source.find('\n', at)) >= 0 else len(source)
            elif what == '/*':  # Kotlin's block comments nest
                level = 1
                while level and (n := re.compile(r'/\*|\*/').search(source, at)):
                    level, at = level + (1 if n.group(0) == '/*' else -1), n.end()
                at = len(source) if level else at
            elif what in '{}':
                braces += 1 if what == '{' else -1
                if braces < 0 and depth:
                    return m.start()
                self.out[m.start()] = what

    def string(self, start, quote, depth):
        source, at, text = self.source, start + len(quote), ''
        while at < len(source) and not source.startswith(quote, at):
            simple = re.compile(r'\$`?([A-Za-z_]\w*)').match(source, at)
            if source.startswith('${', at):
                end = self.code(at + 2, depth + 1)
                self.templates.append((at, end))
                at, text = end + 1, text + HOLE
            elif simple:
                self.out[at + 1:simple.end()] = source[at + 1:simple.end()]
                self.templates.append((at, simple.end()))
                at, text = simple.end(), text + HOLE
            else:
                size = 2 if source[at] == '\\' and quote == '"' else 1
                at, text = at + size, text + source[at:at + size]
        while quote == '"""' and source.startswith('"', at + 3):  # a raw text may end in quotes of its own
            at, text = at + 1, text + '"'
        end = min(at + len(quote), len(source))
        self.strings.append((start, end, text, bool(depth)))
        self.out[start], self.out[end - 1] = '"', '"'
        if re.fullmatch(r'\w+', text):
            self.out[start:end] = source[start:end]
        return end

    def templated(self, at):
        return any(a <= at < b for a, b in self.templates)

    def grows(self, at):
        """What ends here goes on: with `+` and something that may belong to a name, or with `.plus`. `NAME + "?"` does not."""
        m = re.compile(r'\s*(?:\)\s*)*(\+|\.\s*plus\b)\s*("?)').match(self.bare, at)
        return bool(m) and not (m.group(1) == '+' and m.group(2) and re.match(r'[^\w.$"]', self.source[m.end():m.end() + 1]))


def constants(kotlin):
    """(prefix constants, constants that hold a whole name) of one file: {name: (value, place, place of its text)}, and the
    lines where a constant that holds a part of a name is not private or has the name of another one."""
    prefixes, whole, unclear = {}, {}, []
    text_at = {start: text for start, _, text, _ in kotlin.strings}
    for m in re.finditer(r'(private )?(?:const )?va[lr] (\w+)(?:\s*:\s*String)?\s*=\s*(?=(")|(\w+)\s*\+\s*"\w+"(?!\s*\+))', kotlin.bare):
        text = text_at.get(m.start(3), '') if m.group(3) else ''
        if re.fullmatch(rf'{ROOTS}\.(?:\w+\.)*', text) and m.group(1):
            if m.group(2) in prefixes:
                unclear.append(kotlin.line(m.start()))
                continue
            prefixes[m.group(2)] = text, m.start(), m.start(3)
        elif re.fullmatch(FULL, text) or m.group(4) in prefixes:
            whole[m.group(2)] = text, m.start(), m.start(3)
    return prefixes, whole, unclear


def owner(kotlin, at):
    """The object or class a constant stands in: `Calls` of `Calls.HR`."""
    open_ones, named = [], None  # the names of the blocks still open at this place
    for m in re.finditer(r'\b(?:object|class|interface)\s+(\w+)|[{}]', kotlin.bare[:at]):
        if m.group(1):
            named = m.group(1)
        elif m.group(0) == '{':
            open_ones, named = open_ones + [named], None
        elif open_ones:
            open_ones.pop()
    return ([name for name in open_ones if name and name != 'companion'] or ['this'])[-1]


def kotlin_calls(kotlin, addresses=False, held=()):
    """(calls, unclear) of one Kotlin file: {name: line}, and the lines where a name is made in a way this cannot read.
    `addresses`: the file may write `/api/method/`; `held`: constants of other files that hold a whole name (`Calls.READ`)."""
    kotlin = Kotlin(kotlin) if isinstance(kotlin, str) else kotlin
    line, bare, calls = kotlin.line, kotlin.bare, {}
    prefixes, whole, unclear = constants(kotlin)
    homes = {place for _, _, place in prefixes.values()}
    for start, end, text, inside in kotlin.strings:
        if re.fullmatch(FULL, text):
            calls.setdefault(text, line(start))
            if inside or kotlin.grows(end) or re.match(r'\s*\.', bare[end:end + 40]):
                unclear.append(line(start))
        elif start not in homes and (re.search(rf'{SERVER}(?!\|)', text) or re.search(r'(?<![\w.])(?:frappe|hrms|erpnext)\.', text)):
            unclear.append(line(start))  # a part of a name, or a name with something round it (`a|b`: a pattern, SpeedRecord.kt)
        elif 'api/method' in text and not (addresses and re.fullmatch(rf'/api/method/(?:{HOLE}(?:\?.*)?)?', text)):
            unclear.append(line(start))
    for name, (prefix, home, _) in prefixes.items():
        for m in re.finditer(rf'(?<![\w."])(va[lr] )?{name}\b(?!")(?:\s*\+\s*"(\w+)")?', bare):
            if m.group(2) and not (kotlin.templated(m.start()) or kotlin.grows(m.end()) or re.match(r'\s*\.', bare[m.end():m.end() + 40])):
                calls.setdefault(prefix + m.group(2), line(m.start()))
            elif not m.group(1):
                unclear.append(line(m.start()))
        # The prefix after a dot: `this.HR`, `Calls.HR` (Calls: the object it stands in), or any `x.HR` joined. `Tool.HR` alone is
        # another thing of the same name.
        for m in re.finditer(rf'(?<=\.){name}\b(\s*\+)?', bare):
            if m.group(1) or kotlin.templated(m.start()) or re.search(rf'\b(?:this|{owner(kotlin, home)})\.$', bare[:m.start()][-80:]):
                unclear.append(line(m.start()))
    # A constant with a whole name that something is added to, here or from another file.
    names = re.compile(r'(?:\b(\w+)\s*\.\s*)?\b(\w+)\b')
    spots = [m for m in re.finditer(names.pattern + r'(?=\s*(?:\)\s*)*(?:\+|\.\s*plus\b))', bare) if kotlin.grows(m.end())]
    # In a text; one that is only compared (`${if (method == Calls.READ) ...}`) stands in no name.
    compared = lambda m: re.search(r'(?:[=!]=|\bin)\s*$', bare[:m.start()][-20:]) or re.match(r'\s*(?:[=!]=|!?in\b)', bare[m.end():m.end() + 20])  # noqa: E731
    spots += [m for a, b in kotlin.templates for m in names.finditer(bare, a, b) if not compared(m)]
    unclear += [line(m.start()) for m in spots if f'{m.group(1)}.{m.group(2)}' in held or m.group(2) in whole and m.group(1) in (None, 'this', owner(kotlin, whole[m.group(2)][1]))]
    return calls, sorted(set(unclear))


def app_calls():
    """Every call the app's own source names (sources of tests and of test builds left out): {name: file:line}, and the unclear
    places."""
    calls, unclear, files = {}, [], {}
    for path in sorted((ROOT / 'mobile-native').glob('**/src/*/**/*.kt')):
        place = path.relative_to(ROOT).as_posix()
        if '/build/' not in place and not re.search('test|debug', place.split('/src/')[1].split('/')[0].lower()):
            files[place] = Kotlin(path.read_text(encoding='utf-8'))
    held = {f'{owner(k, home)}.{name}' for k in files.values() for name, (_, home, _) in constants(k)[1].items()}
    for place, kotlin in files.items():
        found, lost = kotlin_calls(kotlin, place.rpartition('/')[2] in ADDRESSES, held)
        for name, line in found.items():
            calls.setdefault(name, f'{place}:{line}')
        unclear += [f'{place}:{line}' for line in lost]
    return calls, unclear


def whitelisted(source, place):
    """(full names, unclear) of the whitelisted functions of one Python file: a direct decorator is read, so are the known
    wrappers and the known table; the line of every other use of `whitelist` is unclear."""
    tree, found, read = ast.parse(source), set(), set()
    module, names = f'{SERVER}.{place[:-3].replace("/", ".")}', {'whitelist'} | ({'_whitelist'} if place in WRAPPERS else set())
    last = lambda n: n.attr if isinstance(n, ast.Attribute) else n.id if isinstance(n, ast.Name) else None  # noqa: E731

    def visit(node, way):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for deco in child.decorator_list if way is not None else ():
                    if isinstance(deco, ast.Call) and last(deco.func) in names:
                        found.add(f'{module}.{way}{child.name}')
                        read.add(deco.func)
            inner = f'{way}{child.name}.' if isinstance(child, ast.ClassDef) and way is not None else None if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) else way
            visit(child, inner)

    visit(tree, '')
    for node in tree.body:
        if place in WRAPPERS and (isinstance(node, ast.FunctionDef) and node.name == '_whitelist' or isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == '_whitelist'):
            read.update(ast.walk(node))
        if place == TABLE and isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == 'WRAPPED':
            table = [f'{module}.{row.elts[1].value}' for row in node.value.elts]
        if place == TABLE and isinstance(node, ast.For) and ast.unparse(node.iter) == 'WRAPPED':
            found.update(table)
            read.update(ast.walk(node))
    other = lambda n: (last(n) in ('whitelist', '_whitelist') or isinstance(n, ast.ImportFrom) and any(a.name in ('whitelist', '_whitelist') for a in n.names)  # noqa: E731
                       or isinstance(n, ast.Call) and last(n.func) == 'getattr' and any(isinstance(a, ast.Constant) and a.value == 'whitelist' for a in n.args))
    return found, sorted({n.lineno for n in ast.walk(tree) if n not in read and other(n)})


def server_calls(unclear=None):
    """The full names of the server's whitelisted functions; the places this cannot read are added to `unclear`."""
    out = set()
    for path in sorted((ROOT / SERVER).rglob('*.py')):
        source = path.read_text(encoding='utf-8')
        if 'whitelist' in source:
            found, lost = whitelisted(source, path.relative_to(ROOT / SERVER).as_posix())
            out |= found
            if unclear is not None:
                unclear += [f'{path.relative_to(ROOT).as_posix()}:{line}' for line in lost]
    return out


def listed(text):
    """The names of tests/endpoint_classes.txt, in full."""
    return [f'{SERVER}.{line.strip()}' for line in text.splitlines() if line.strip() and not line.startswith('#')]


def problems(calls, server, known):
    """What does not fit, one sentence each; nothing when app, server and list agree."""
    out = [f'{place} names {name}, which the server does not have' for name, place in calls.items() if name.startswith(SERVER) and name not in server]
    out += [f'{place} names {name}, a call of Frappe or Frappe HR that is not in OF_OTHERS' for name, place in calls.items()
            if not name.startswith(SERVER) and name not in OF_OTHERS]
    out += [f'{name} does not stand in the app and has no line in endpoint_classes.txt' for name in sorted(server) if name not in calls and name not in known]
    for name in known:
        if name not in server:
            out.append(f'endpoint_classes.txt has a line for {name}, which is gone')
        elif name in calls:
            out.append(f'endpoint_classes.txt has a line for {name}, which the app calls now ({calls[name]})')
    return out


class Parity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.calls, cls.unclear = app_calls()
        cls.unread = []
        cls.server = server_calls(cls.unread)
        cls.known = listed(CLASSES.read_text(encoding='utf-8'))

    def test_every_call_of_the_app_is_on_the_server_and_every_other_function_has_its_line(self):
        self.assertEqual([], problems(self.calls, self.server, self.known))

    def test_no_name_is_made_in_a_way_this_check_cannot_read(self):
        self.assertEqual([], self.unclear, 'write a call as "full.name" or PREFIX + "name", the prefix a private constant of the same file')
        self.assertEqual([], self.unread, 'write `@frappe.whitelist(...)` straight above the function')

    def test_it_reads_the_whole_app_and_server(self):
        # Guards the reader itself: an empty search would find nothing wrong.
        for name in ('bootstrap', 'phone_heartbeat', 'self_check_in'):
            self.assertIn(f'{SERVER}.custom_hr.api.{name}', self.calls)
            self.assertIn(f'{SERVER}.custom_hr.api.{name}', self.server)
        self.assertEqual([], [place for place in self.calls.values() if re.search('/(?:test|debug)', place)])
        self.assertGreater(len(self.calls), 150)
        self.assertGreater(len(self.server), 300)
        self.assertIn(f'{SERVER}.notifications.entry_points.form_savedocs', self.server, 'one of those made from a table')

    def test_a_renamed_call_fails(self):
        name = f'{SERVER}.custom_hr.api.bootstrap'
        calls = {**{n: p for n, p in self.calls.items() if n != name}, name + '_dummy': 'Dummy.kt:1'}
        self.assertEqual([f'Dummy.kt:1 names {name}_dummy, which the server does not have',
                          f'{name} does not stand in the app and has no line in endpoint_classes.txt'], problems(calls, self.server, self.known))

    def test_a_function_without_a_line_and_a_line_without_its_function_fail(self):
        gone, *rest = self.known
        self.assertEqual([f'{gone} does not stand in the app and has no line in endpoint_classes.txt'], problems(self.calls, self.server, rest))
        self.assertEqual([f'endpoint_classes.txt has a line for {gone}, which is gone'], problems(self.calls, self.server - {gone}, self.known))
        called = f'{SERVER}.custom_hr.api.bootstrap'
        self.assertEqual([f'endpoint_classes.txt has a line for {called}, which the app calls now ({self.calls[called]})'],
                         problems(self.calls, self.server, [*self.known, called]))

    def test_a_name_from_a_prefix_is_read_and_a_computed_one_is_told(self):
        source = ('private const val PHONE = "erpnext_drive_integrations.phone_app.api."\n// PHONE + "in_a_comment"\n'
                  'val a = Route("C49", PHONE + "phone_heartbeat", "ask PHONE", Tool.PHONE)\nval b = "erpnext_drive_integrations.x.api.y"\n')
        self.assertEqual(({f'{SERVER}.x.api.y': 4, f'{SERVER}.phone_app.api.phone_heartbeat': 3}, []), kotlin_calls(source))
        self.assertEqual([2], kotlin_calls('object Calls { private const val HR = "hrms.api." }\nval a = call(Calls.HR, Tool.HR)')[1])
        for computed in ('PHONE + name', '"${PHONE}name"', '"$PHONE.name"', 'PHONE + "a_" + b', 'call(PHONE)', '"erpnext_drive_integrations.x.$y"',
                         '"erpnext_drive_integrations" + rest', 'const val F = "frappe.client."', '"hrms.api." + name', '"erpnext." + name',
                         'const val P = "erpnext_drive_integrations.phone_app.api."', 'Calls.PHONE + "name"', 'this.PHONE', '"${Calls.PHONE}name"',
                         'private const val PHONE = "hrms.api."',
                         # a whole name that something is added to
                         '"erpnext_drive_integrations.x.api.y" + z', '"hrms.api.get_y".plus(z)', '"${"hrms.api.get_y"}_z"', '"${PHONE + "name"}_z"', 'PHONE + "name".plus(z)',
                         'val y = "hrms.api.get_y"; val z = y + "_z"', 'val y = PHONE + "y"; val z = "${y}_z"', 'val z = Calls.READ + z', '"$x${Calls.READ}"',
                         # addresses, and names of others that are no whole name
                         '"/api/method/$y"', '"/api/method/" + y', '"frappe.ping"', '"frappe.client.$y"', '"frappe.client.get?x=1"', '"cmd=hrms.api.get_y"',
                         # a comment sign in a text does not hide the rest of the line
                         '"${f("a//b")}" + PHONE', '"${f("/*")}${PHONE}y"'):
            self.assertEqual([5], kotlin_calls(source + computed, held={'Calls.READ'})[1], computed)
        for compared in ('"${if (m == Calls.READ) "one" else "two"}"', '"${if (Calls.READ != m) "one" else "two"}"'):
            self.assertEqual([], kotlin_calls(source + compared, held={'Calls.READ'})[1], compared)
        home = Kotlin('object A {\n    class B { fun f() { g() } }\n    const val C = "hrms.api.get_y"\n}\nconst val D = "hrms.api.get_z"')
        self.assertEqual(['A', 'this'], [owner(home, home.source.index(f'const val {name}')) for name in 'CD'])
        for fine in ('"/api/method/"', '"/api/method/$y"', '"/api/method/$y?$z"', '"/api/method/" + Calls.READ + "?" + z'):
            self.assertEqual([], kotlin_calls(source + fine, True, {'Calls.READ'})[1], fine)
        self.assertEqual([5], kotlin_calls(source + '"/api/method/frappe_x.$y"', True)[1])
        self.assertEqual(({'hrms.api.get_y': 2}, []), kotlin_calls('/* a /* b */ "frappe.x." */ val c = \'"\' // "\nval d = "${f("a//b") { "}" }}" to "hrms.api.get_y"'))

    def test_only_a_direct_decorator_and_the_known_wrappers_are_read_on_the_server(self):
        api = f'{SERVER}.x.api.'
        self.assertEqual(({api + 'a', api + 'Doc.b'}, []), whitelisted('@frappe.whitelist()\ndef a(): pass\nclass Doc:\n    @frappe.whitelist()\n    def b(self): pass\n', 'x/api.py'))
        for strange in ('_open = frappe.whitelist(allow_guest=True)', 'x = frappe.whitelist()(f)', 'def _guest(**k): return frappe.whitelist(**k)', 'from frappe import whitelist',
                        'from frappe import whitelist as w', 'w = getattr(frappe, "whitelist")', '@_whitelist()\ndef a(): pass', '@frappe.whitelist\ndef a(): pass',
                        'def f():\n    @frappe.whitelist()\n    def a(): pass', 'for _name in WRAPPED: globals()[_name] = frappe.whitelist()(f)'):
            found, unread = whitelisted(strange, 'x/api.py')
            self.assertEqual((set(), 1), (found, len(unread)), strange)
        self.assertEqual(1, len(whitelisted('def _whitelist(**k): return frappe.whitelist(**k)\n@_whitelist()\ndef a(): pass\n_open = _whitelist()', 'private_network/waiting.py')[1]))

    def test_the_list_is_in_order(self):
        self.assertEqual(sorted(set(self.known)), self.known)


if __name__ == '__main__':
    unittest.main()
