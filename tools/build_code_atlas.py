#!/usr/bin/env python3
"""The code atlas: which app call reaches which server function, record, role, phone storage and test.

    python tools/build_code_atlas.py              # write .build/code-atlas/atlas.json and CODE_ATLAS.html
    python tools/build_code_atlas.py --check      # fail when the two files are not what this checkout gives
    python tools/build_code_atlas.py --self-check # a handful of known facts, asserted; writes nothing

Developer tool only: nothing of it is in the server's app or the phone's APK, and the two files it writes are for one's own
computer: they are not published. Run it only on a checkout you trust: it imports hooks.py with the hook files,
custom_hr/contract.py and tests/test_module_manifest.py from it. It reads the tracked files of this
checkout (never a site, a server or a secret) and needs `tools/code_atlas_requirements.txt` in its own venv (Kotlin is
read with tree-sitter; Python with the standard library's `ast`; the hooks by running the hook fragments against a
stand-in `frappe`, as tests/test_hook_composition.py does).

What it reuses: modules.json with the matcher of tests/test_module_manifest.py, the module list of custom_hr/contract.py,
the calls of custom_hr/send_token.py. Two rules: every link carries where it was
found (file:line) and how; whatever it cannot follow (a DocType in a variable, a computed name) is listed under `dynamic`,
never dropped.
"""
import argparse
import ast
import bisect
import collections
import datetime
import functools
import importlib
import itertools
import json
import re
import subprocess
import sys
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = 'erpnext_drive_integrations'
OUTPUTS = '.build/code-atlas/'  # ignored by git: the map stays on the computer that made it
OUT = ROOT / OUTPUTS
CENTRAL_ROLES = APP + '/custom_hr/access.py'  # where the app's role names and role checks are meant to live
HTTP = ['DELETE', 'GET', 'POST', 'PUT']
FOREIGN = ('frappe.', 'hrms.', 'erpnext.')
METHOD = re.compile(r'(?:erpnext_drive_integrations|frappe|hrms|erpnext)(?:\.\w+){2,}')


# ---------- the checkout ----------

def git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, check=True, capture_output=True).stdout.decode('utf-8')


def when(stamp):
    """The commit's own time as git gives it (`%cI`), in words: never this computer's clock, so a second run says the same."""
    t = datetime.datetime.fromisoformat(stamp.replace('Z', '+00:00'))
    return f'{t.day} {t:%B %Y, %H:%M} ({t.isoformat()[-6:]})'


def tracked():
    return sorted(n for n in git('ls-files', '-z').split('\0') if n and (ROOT / n).is_file())


def text_of(name):
    return (ROOT / name).read_text(encoding='utf-8')


def is_test(name):
    base = name.rsplit('/', 1)[-1]
    return (name.startswith('tests/') or '/src/test/' in name or '/tests/' in name or base.endswith('integration_tests.py')
            or base == 'load_test.py' or '/__tests__/' in name or bool(re.search(r'\.test\.\w+$|_test\.go$', base))
            or (base.startswith('test_') and (not name.startswith((APP, 'tools/')) or base == 'test_checkout.py')))


# ---------- nothing private in the output ----------

# The code holds no secrets, but a constant may look like an address or a key: it is named by its place, never copied.
PRIVATE = re.compile(r'https?://|\b\d{1,3}(?:\.\d{1,3}){3}\b|[\w.+-]+@[\w-]+\.\w|[A-Za-z]:[\\/]|(?<![\w/])/(?:home|root|Users|srv|opt)/'
                     r'|\b(?!frappe\.)[\w-]+\.(?:com|in|org|net|io|dev|cloud|local|internal|co|app|ts\.net)\b(?![\w(./])|\b[A-Fa-f0-9]{24,}\b|\b(?=[\w+/]*\d)(?![\w+/]*/[a-z]+/)[A-Za-z0-9+/]{44,}={0,2}')


def clean(value, limit=170):
    value = re.sub(r'\s+', ' ', str(value)).strip()
    if PRIVATE.search(value):
        return '(not shown: looks like an address or a key; see the line)'
    return value if len(value) <= limit else value[:limit - 3] + '...'


# ---------- Python ----------

class Dyn(Exception):
    """A value this tool cannot follow; the text says why."""


class Mod:
    def __init__(self, path):
        self.path, self.dotted = path, path[:-3].replace('/', '.').removesuffix('.__init__')
        self.package = self.dotted if path.endswith('__init__.py') else self.dotted.rpartition('.')[0]
        self.tree = ast.parse(text_of(path), filename=path)
        self.funcs, self.classes, self.consts = {}, {}, collections.defaultdict(list)
        self.alias = aliases(self.tree.body, self.package)
        self._top(self.tree.body)

    def _top(self, body):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.funcs[node.name] = node
            elif isinstance(node, ast.ClassDef):
                self.classes[node.name] = node
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        self.funcs[f'{node.name}.{item.name}'] = item
                    elif isinstance(item, ast.Assign) and isinstance(item.targets[0], ast.Name):
                        self.consts[f'{node.name}.{item.targets[0].id}'].append(item.value)
            elif isinstance(node, (ast.If, ast.Try, ast.With, ast.For)):
                for part in ('body', 'orelse', 'finalbody'):
                    self._top(getattr(node, part, []))
                for handler in getattr(node, 'handlers', []):
                    self._top(handler.body)
            else:
                for name, value in bound(node):
                    self.consts[name].append(value)


def bound(node):
    """(name, value node) of an assignment; `a, b = 1, 2` gives two. A name bound to part of a call gives its Pick."""
    if isinstance(node, ast.AnnAssign) and node.value and isinstance(node.target, ast.Name):
        yield node.target.id, node.value
    for target in node.targets if isinstance(node, ast.Assign) else ():
        if isinstance(target, ast.Name):
            yield target.id, node.value
        elif isinstance(target, (ast.Tuple, ast.List)):
            same = isinstance(node.value, (ast.Tuple, ast.List)) and len(node.value.elts) == len(target.elts)
            for at, item in enumerate(target.elts):
                if isinstance(item, ast.Name):
                    yield item.id, node.value.elts[at] if same else ast.Subscript(node.value, ast.Constant(at), ast.Load())


def aliases(body, package):
    """Imported names: name -> dotted path. `body`: statements, searched through (a function's lazy imports too)."""
    found = {}
    for top in body:
        for node in [top] if isinstance(top, (ast.Import, ast.ImportFrom)) else (
                [] if isinstance(top, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else ast.walk(top)):
            if isinstance(node, ast.Import):
                for a in node.names:
                    found[a.asname or a.name.split('.')[0]] = a.name if a.asname else a.name.split('.')[0]
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ''
                if node.level:
                    up = package.split('.')[:len(package.split('.')) - node.level + 1]
                    base = '.'.join(up + ([base] if base else []))
                for a in node.names:
                    found[a.asname or a.name] = f'{base}.{a.name}'
    return found


class Python:
    """Every tracked Python file, and what its names mean."""

    def __init__(self, names):
        self.mods = {}
        for name in names:
            mod = Mod(name)
            self.mods[mod.dotted] = mod
        self.by_path = {m.path: m for m in self.mods.values()}

    def follow(self, dotted, depth=0):
        """(module, name inside it) for a dotted path of ours, through re-exports; None for others' code."""
        parts = dotted.split('.')
        for cut in range(len(parts), 0, -1):
            mod = self.mods.get('.'.join(parts[:cut]))
            if mod:
                rest = '.'.join(parts[cut:])
                head = rest.split('.')[0]
                if head and head not in mod.funcs and head not in mod.classes and head not in mod.consts and head in mod.alias and depth < 5:
                    return self.follow(mod.alias[head] + rest[len(head):], depth + 1) or (mod, rest)
                return mod, rest
        return None


class Scope:
    """One function (nested ones included) or a module's own statements, for following names."""

    def __init__(self, py, mod, qual, node):
        self.py, self.mod, self.qual, self.node = py, mod, qual, node
        self.cls = qual.rpartition('.')[0]
        self.locals, self.params, self.loops = collections.defaultdict(list), set(), {}
        self.alias = {}
        if qual == '<module>':
            self.nodes = []
            todo = list(node.body)
            while todo:
                n = todo.pop()
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    todo += n.decorator_list
                    continue
                if isinstance(n, ast.ClassDef):
                    todo += [i for i in n.body if not isinstance(i, (ast.FunctionDef, ast.AsyncFunctionDef))]
                    continue
                self.nodes.append(n)
                todo += ast.iter_child_nodes(n)
        else:
            self.nodes = list(ast.walk(node))
            self.alias = aliases([n for n in self.nodes if isinstance(n, (ast.Import, ast.ImportFrom))], mod.package)
        for n in self.nodes:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                a = n.args
                self.params |= {p.arg for p in a.args + a.posonlyargs + a.kwonlyargs + [x for x in (a.vararg, a.kwarg) if x]}
            elif isinstance(n, (ast.For, ast.AsyncFor, ast.comprehension)):
                self._loop(n.target, n.iter)
            elif isinstance(n, ast.NamedExpr):
                self.locals[n.target.id].append(n.value)
            elif isinstance(n, (ast.withitem,)) and isinstance(n.optional_vars, ast.Name):
                self.locals[n.optional_vars.id].append(n.context_expr)
            elif qual != '<module>':
                for name, value in bound(n):
                    self.locals[name].append(value)
                    if isinstance(value, ast.Attribute) and (self.canon(value) or '').startswith('frappe'):
                        self.alias.setdefault(name, self.canon(value))
        self.nodes.sort(key=lambda n: (getattr(n, 'lineno', 0), getattr(n, 'col_offset', 0)))

    def _loop(self, target, over, path=()):
        if isinstance(target, ast.Name):
            self.loops.setdefault(target.id, []).append((over, path))
        elif isinstance(target, (ast.Tuple, ast.List)):
            for at, item in enumerate(target.elts):
                self._loop(item, over, path + (at,))

    def canon(self, node):
        """The dotted path a name stands for (`service.x` -> the module's path + x), or None."""
        if isinstance(node, ast.Name):
            n = node.id
            if n in self.alias:
                return self.alias[n]
            if n in self.params or n in self.locals and self.qual != '<module>' or n in self.loops:
                return None
            if n in self.mod.funcs or n in self.mod.classes or n in self.mod.consts:
                return f'{self.mod.dotted}.{n}'
            return self.mod.alias.get(n, n)
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id in ('self', 'cls') and self.cls:
                return f'{self.mod.dotted}.{self.cls}.{node.attr}'
            base = self.canon(node.value)
            return f'{base}.{node.attr}' if base else None
        return None

    def values(self, node, depth=0):
        """Every value the expression can have, each a plain Python value; Dyn when one of them cannot be followed."""
        if depth > 14:
            raise Dyn('too many steps to follow')
        go = lambda n: self.values(n, depth + 1)  # noqa: E731
        if isinstance(node, ast.Constant):
            return [node.value]
        if isinstance(node, ast.JoinedStr):
            parts = [go(p.value) if isinstance(p, ast.FormattedValue) else [p.value] for p in node.values]
            return [''.join(map(str, c)) for c in itertools.islice(itertools.product(*parts), 200)]
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.BitOr)):
            out = []
            for a, b in itertools.product(go(node.left), go(node.right)):
                try:
                    out.append(a + b if isinstance(node.op, ast.Add) else (*a, *b))
                except TypeError as exc:
                    raise Dyn('a sum of unlike things') from exc
            return out
        if isinstance(node, ast.IfExp):
            return go(node.body) + go(node.orelse)
        if isinstance(node, ast.BoolOp):
            return [v for part in node.values for v in go(part)]
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            out = []
            for item in node.elts:
                if isinstance(item, ast.Starred):
                    out += [x for v in go(item.value) for x in v]
                else:
                    try:
                        found = go(item)
                        out.append(found[0] if len(found) == 1 else None)
                    except Dyn:
                        out.append(None)  # a hole: the other items stay readable
            return [tuple(out)]
        if isinstance(node, ast.Dict):
            out = {}
            for key, value in zip(node.keys, node.values):
                try:
                    if key is None:
                        out.update(go(value)[0])
                    else:
                        try:
                            out[go(key)[0]] = go(value)[0]
                        except Dyn:
                            out[go(key)[0]] = None
                except (Dyn, TypeError, ValueError):
                    pass
            return [out]
        if isinstance(node, ast.Subscript):
            base = go(node.value)
            if isinstance(node.slice, ast.Slice):
                raise Dyn('a slice')
            try:
                keys = go(node.slice)
            except Dyn:
                keys = None  # any of them
            out = []
            for b in base:
                if not isinstance(b, (dict, tuple)):
                    raise Dyn('part of a value read at run time')
                if keys is None:
                    out += b.values() if isinstance(b, dict) else b
                else:
                    for k in keys:
                        try:
                            out.append(b[k])
                        except (KeyError, IndexError, TypeError) as exc:
                            raise Dyn('a key that is not in the constant') from exc
            return out
        if isinstance(node, ast.Call):
            return self._called(node, go)
        if isinstance(node, ast.Name):
            n = node.id
            if n in self.loops:
                out = []
                for over, path in self.loops[n]:
                    for item in go(over):
                        for part in item:
                            for at in path:
                                part = part[at] if isinstance(part, tuple) and at < len(part) else None
                            if part is None:
                                raise Dyn(f'`{n}` runs over values read at run time')
                            out.append(part)
                return out
            if n in self.locals and self.qual != '<module>':
                if n in self.params:
                    raise Dyn(f'comes in as the parameter `{n}`')
                return [v for value in self.locals[n] for v in go(value)]
            if n in self.params:
                raise Dyn(f'comes in as the parameter `{n}`')
        dotted = self.canon(node)
        found = dotted and self.py.follow(dotted)
        if found:
            mod, name = found
            if name in mod.consts:
                scope = self if mod is self.mod and self.qual == '<module>' else module_scope(self.py, mod)
                return [v for value in mod.consts[name] for v in scope.values(value, depth + 1)]
            if name.partition('.')[0] in mod.classes and '.' in name:
                raise Dyn('an attribute set at run time')
        raise Dyn('read at run time' if isinstance(node, (ast.Attribute, ast.Name)) else f'made by a {type(node).__name__.lower()}')

    def _called(self, node, go):
        name = self.canon(node.func)
        if name in ('frozenset', 'set', 'tuple', 'list', 'sorted') and len(node.args) <= 1:
            if not node.args:
                return [()]
            return [tuple(v) if not isinstance(v, str) else (v,) for v in go(node.args[0])]
        if name == 'str' and len(node.args) == 1:
            return go(node.args[0])
        if name == 'dict' and not node.args:
            out = {}
            for k in node.keywords:
                try:
                    out[k.arg] = go(k.value)[0]
                except Dyn:
                    out[k.arg] = None
            return [out]
        if name == 'dict.fromkeys':
            return [{k: None for k in v} for v in go(node.args[0])]
        if isinstance(node.func, ast.Attribute) and node.func.attr in ('items', 'keys', 'values', 'get'):
            out = []
            for base in go(node.func.value):
                if not isinstance(base, dict):
                    raise Dyn('read at run time')
                if node.func.attr == 'get':
                    try:
                        out += [base.get(k) for k in go(node.args[0])]
                    except Dyn:
                        out += base.values()
                    out += go(node.args[1]) if len(node.args) > 1 else []
                else:
                    out.append(tuple(getattr(base, node.func.attr)()))
            return out
        raise Dyn(f'answered by `{clean(ast.unparse(node.func), 60)}` at run time')


_module_scopes = {}


def module_scope(py, mod):
    if mod.path not in _module_scopes:
        _module_scopes[mod.path] = Scope(py, mod, '<module>', mod.tree)
    return _module_scopes[mod.path]


READ, WRITE, CREATE, DELETE, META = 'read', 'write', 'create', 'delete', 'meta'
# frappe call -> what it does to the DocType named by its first argument (or `doctype=`)
RECORD_CALLS = {
    **dict.fromkeys(('get_all', 'get_list', 'get_cached_doc', 'get_cached_value', 'get_single', 'get_last_doc', 'get_value', 'db.get_value',
                     'db.get_values', 'db.get_all', 'db.get_list', 'db.exists', 'db.count', 'db.get_single_value', 'db.get_singles_dict',
                     'client.get_list', 'client.get', 'client.get_value', 'client.get_count', 'qb.DocType', 'query_builder.DocType', 'qb.from_', 'qb.get_query',
                     'get_lazy_doc', 'db.get_singles_value'), READ),
    **dict.fromkeys(('db.set_value', 'db.set_single_value', 'set_value', 'qb.update', 'db.bulk_update', 'rename_doc'), WRITE),
    **dict.fromkeys(('new_doc', 'db.bulk_insert', 'qb.into'), CREATE),
    **dict.fromkeys(('delete_doc', 'delete_doc_if_exists', 'db.delete', 'db.truncate'), DELETE),
    **dict.fromkeys(('get_meta', 'has_permission', 'db.has_column', 'db.table_exists', 'db.add_index', 'db.add_unique', 'reload_doctype',
                     'db.get_table_columns', 'clear_document_cache', 'permissions.has_permission', 'db.updatedb'), META)}
DOC_WRITES = {'save': WRITE, 'submit': WRITE, 'cancel': WRITE, 'db_set': WRITE, 'insert': CREATE, 'delete': DELETE, 'db_insert': CREATE, 'db_update': WRITE,
              'add_roles': WRITE, 'remove_roles': WRITE}
SQL_TABLE = re.compile(r'`tab([A-Z\0][^`]*)`')
SQL_VERB = re.compile(r'\b(SELECT|UPDATE|INSERT|DELETE|REPLACE|TRUNCATE|ALTER)\b', re.I)
OUTGOING = re.compile(r'(?:requests(?:\.Session)?|session|http)\.(?:get|post|put|delete|patch|head|request)$|urllib\.request\.(?:urlopen|Request)$')


class Function:
    def __init__(self, fid, mod, qual, node):
        self.id, self.mod, self.qual, self.node = fid, mod, qual, node
        self.line = getattr(node, 'lineno', 1)
        self.edges = {}      # function id -> (line, how)
        self.records = []    # (DocType, op, line, how, call)
        self.roles = []      # (role, line, literal?)
        self.ignores = []    # lines with ignore_permissions
        self.frappe = {}     # frappe call that guards -> line
        self.pending = []    # accesses whose DocType is a parameter: (param, op, line, call)
        self.returns = None  # the DocTypes of the document it answers
        self.passes = None   # the parameter it answers unchanged (`_saved(doc)`)


class Server:
    """The functions of the server's app: calls, records, roles, and what could not be followed."""

    def __init__(self, py, dynamic):
        self.py, self.dynamic, self.funcs, self.ids = py, dynamic, [], {}
        self.scopes = {}
        for mod in sorted(py.mods.values(), key=lambda m: m.path):
            if not mod.path.startswith(APP + '/') or is_test(mod.path):
                continue
            for qual, node in [('<module>', mod.tree), *sorted(mod.funcs.items(), key=lambda i: i[1].lineno)]:
                f = Function(len(self.funcs), mod, qual, node)
                self.funcs.append(f)
                self.ids[f'{mod.dotted}.{qual}'] = f.id
                self.scopes[f.id] = module_scope(py, mod) if qual == '<module>' else Scope(py, mod, qual, node)
        for f in self.funcs:
            if f.qual in f.mod.funcs and '.' not in f.qual:
                names = [a.arg for a in f.node.args.posonlyargs + f.node.args.args]
                given = {n.value.id if isinstance(n.value, ast.Name) else None for n in ast.walk(f.node) if isinstance(n, ast.Return)}
                if len(given) == 1 and given <= set(names) and not given & set(self.scopes[f.id].locals):
                    f.passes = names.index(given.pop())
        for _ in range(3):  # what a helper answers may itself come from a helper
            for f in self.funcs:
                f.returns = f.returns or self._returns(f)
        for f in self.funcs:
            self._read(f)
        self._arguments()

    def find(self, dotted):
        """The function a dotted path names (a class: its __init__), or None."""
        found = dotted and self.py.follow(dotted)
        if not found:
            return None
        base = f'{found[0].dotted}.{found[1]}'
        return self.ids.get(base, self.ids.get(base + '.__init__'))

    def _note(self, cat, f, node, reason, expr=None):
        entry = dict(cat=cat, file=f.mod.path, line=getattr(node, 'lineno', f.line), fn=f.qual,
                     expr=clean(expr or ast.unparse(node), 110), why=reason)
        self.dynamic.append(entry)
        return entry

    def _doc_types(self, scope, node, seen=0):
        """The DocTypes of the document an expression gives: get_doc('X', n), get_doc({'doctype': 'X'}), new_doc('X'), a
        helper that answers one, or a variable holding one of these."""
        if seen > 6:
            raise Dyn('too many steps to follow')
        if isinstance(node, ast.Name):
            if node.id in scope.params:
                raise Dyn(f'the document comes in as the parameter `{node.id}`')
            if node.id in scope.locals:
                return [d for value in scope.locals[node.id] for d in self._doc_types(scope, value, seen + 1)]
            raise Dyn(f'where the document `{node.id}` comes from is not followed')
        if isinstance(node, ast.IfExp):
            return self._doc_types(scope, node.body, seen + 1) + self._doc_types(scope, node.orelse, seen + 1)
        if isinstance(node, ast.BoolOp):
            return [d for v in node.values for d in self._doc_types(scope, v, seen + 1)]
        if isinstance(node, ast.Call):
            name = scope.canon(node.func) or ''
            if name in ('frappe.get_doc', 'frappe.new_doc', 'frappe.get_cached_doc', 'frappe.get_single', 'frappe.get_last_doc', 'frappe.get_lazy_doc'):
                return self._named(scope, node)
            if name == 'frappe.copy_doc' and node.args or isinstance(node.func, ast.Attribute) and node.func.attr in ('insert', 'save') and not node.args:
                return self._doc_types(scope, node.args[0] if node.args else node.func.value, seen + 1)
            inner = self.find(name)
            if inner is not None and self.funcs[inner].returns:
                return self.funcs[inner].returns
            if inner is not None and self.funcs[inner].passes is not None and len(node.args) > self.funcs[inner].passes:
                return self._doc_types(scope, node.args[self.funcs[inner].passes], seen + 1)
            raise Dyn(f'the document is answered by `{clean(ast.unparse(node.func), 60)}`')
        raise Dyn('the document is reached through another object')

    def _named(self, scope, call):
        """The DocType(s) a frappe call names."""
        arg = next((k.value for k in call.keywords if k.arg in ('doctype', 'dt')), call.args[0] if call.args else None)
        if arg is None:
            if any(k.arg is None for k in call.keywords):
                raise Dyn('the arguments are passed on as **')
            raise Dyn('no DocType is named')
        out = []
        for v in self._doctype_values(scope, arg):
            v = v.get('doctype') if isinstance(v, dict) else v
            if not isinstance(v, str) or not v:
                raise Dyn('the DocType inside the document is read at run time')
            out.append(v)
        return sorted(set(out))

    @staticmethod
    def _doctype_values(scope, arg):
        """`values`, but a dict only needs its `doctype` to be known (also behind `**`)."""
        node = arg
        if isinstance(node, ast.Name) and node.id in scope.locals and node.id not in scope.params and len(scope.locals[node.id]) == 1:
            node = scope.locals[node.id][0]
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value == 'doctype':
                    return scope.values(v)
        if isinstance(node, ast.Call) and scope.canon(node.func) == 'dict':
            for k in node.keywords:
                if k.arg == 'doctype':
                    return scope.values(k.value)
        return scope.values(arg)

    def _returns(self, f):
        if f.qual == '<module>':
            return None
        scope, out = self.scopes[f.id], set()
        for n in scope.nodes:
            if isinstance(n, ast.Return) and n.value is not None and not (isinstance(n.value, ast.Constant) and n.value.value is None):
                try:
                    out |= set(self._doc_types(scope, n.value))
                except Dyn:
                    return None
        return sorted(out) or None

    def _read(self, f):
        scope = self.scopes[f.id]
        docstrings = {id(n.body[0].value) for n in scope.nodes if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.Module)) and n.body
                      and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        inside = {id(p) for n in scope.nodes if isinstance(n, ast.JoinedStr) for p in n.values}
        for n in scope.nodes:
            if isinstance(n, (ast.Name, ast.Attribute)) and isinstance(n.ctx, ast.Load):
                dotted = scope.canon(n)
                target = self.find(dotted) if dotted and dotted.startswith(APP) else None
                if target is not None and target != f.id:
                    f.edges.setdefault(target, (n.lineno, 'name'))
                if dotted in ('frappe.session.user', 'frappe.get_roles'):
                    f.frappe.setdefault(dotted, n.lineno)
                if dotted and dotted.startswith(APP) and dotted.rpartition('.')[2].isupper():
                    try:
                        for v in scope.values(n):
                            for role in [v] if isinstance(v, str) else [x for x in v if isinstance(x, str)] if isinstance(v, tuple) else ():
                                f.roles.append((role, n.lineno, False))
                    except (Dyn, TypeError):
                        pass
            if isinstance(n, ast.keyword) and n.arg == 'ignore_permissions' and not (isinstance(n.value, ast.Constant) and not n.value.value):
                f.ignores.append(n.value.lineno)
            if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Attribute) and n.targets[0].attr == 'ignore_permissions':
                f.ignores.append(n.lineno)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings and id(n) not in inside:
                f.roles.append((n.value, n.lineno, True))
                self._sql(f, n, n.value)
            if isinstance(n, ast.JoinedStr):
                self._sql(f, n, ''.join(self._piece(scope, p) for p in n.values))
            if isinstance(n, ast.Call):
                self._call(f, scope, n)
            if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Call) and scope.canon(n.value.func) == 'globals':
                self._note('name_made_at_run_time', f, n, 'a module name read or set by a computed name')

    @staticmethod
    def _piece(scope, part):
        if isinstance(part, ast.Constant):
            return part.value
        try:
            found = scope.values(part.value)
            return str(found[0]) if len(found) == 1 else '\0'
        except Dyn:
            return '\0'

    def _sql(self, f, node, text):
        for m in SQL_TABLE.finditer(text):
            if '\0' in m.group(1):
                self._note('doctype_in_variable', f, node, 'the table name in raw SQL is a variable', 'raw SQL on a table named by a variable')
                continue
            verb = SQL_VERB.search(text)
            verb = verb.group(1).upper() if verb else ''
            first = SQL_TABLE.search(text)
            op = {'UPDATE': WRITE, 'INSERT': CREATE, 'REPLACE': WRITE, 'DELETE': DELETE}.get(verb, READ) if m.start() == first.start() else READ
            f.records.append((m.group(1), op, node.lineno, 'raw SQL', 'sql'))

    def _call(self, f, scope, n):
        name = scope.canon(n.func) or ''
        short = name.removeprefix('frappe.') if name.startswith('frappe.') else ''
        attr = n.func.attr if isinstance(n.func, ast.Attribute) else ''
        if short in RECORD_CALLS or short == 'get_doc':
            op = RECORD_CALLS.get(short)
            if short == 'get_doc':
                arg = n.args[0] if n.args else None
                named = any(k.arg == 'doctype' for k in n.keywords) or len(n.args) > 1 or isinstance(arg, ast.Constant)
                op = READ if named else CREATE
            try:
                types_ = self._named(scope, n)
                if op == CREATE and short == 'get_doc' and len(n.args) == 1 and self._is_text(scope, n.args[0]):
                    op = READ  # get_doc(SINGLE)
                how = 'literal' if n.args and isinstance(n.args[0], ast.Constant) else 'constant followed' if len(types_) == 1 else 'one of these'
                for t in types_:
                    f.records.append((t, op, n.lineno, how, short))
            except Dyn as why:
                entry = self._note('doctype_in_variable', f, n, str(why), f'frappe.{short}({", ".join(ast.unparse(a) for a in n.args[:1])}, ...)')
                m = re.search(r'parameter `(\w+)`$', str(why))
                if m:
                    f.pending.append((m.group(1), op, n.lineno, short, entry))
        elif attr in DOC_WRITES and not name.startswith((APP, 'frappe.')) and (attr in ('db_set', 'add_roles', 'remove_roles') or not n.args):
            try:
                for t in self._doc_types(scope, n.func.value):
                    f.records.append((t, DOC_WRITES[attr], n.lineno, 'the document followed', attr))
            except Dyn as why:
                self._note('document_in_variable', f, n, str(why), f'{clean(ast.unparse(n.func.value), 60)}.{attr}()')
        elif short in ('enqueue', 'call', 'get_attr', 'get_module', 'enqueue_doc') or name in ('importlib.import_module', 'eval', 'exec', '__import__', 'compile'):
            self._by_name(f, scope, n, short or name)
        elif name in ('getattr', 'setattr', 'hasattr', 'delattr') and len(n.args) > 1 and not isinstance(n.args[1], ast.Constant):
            try:
                scope.values(n.args[1])
            except Dyn as why:
                self._note('getattr_by_variable', f, n, str(why))
        elif OUTGOING.search(name) and (n.args or n.keywords):
            arg = next((k.value for k in n.keywords if k.arg == 'url'), n.args[0] if n.args else None)
            try:
                if arg is not None:
                    scope.values(arg)
            except Dyn as why:
                self._note('computed_url', f, n, str(why), f'{name}({ast.unparse(arg)}, ...)')
        elif short == 'db.sql' or short == 'db.sql_list':
            try:
                scope.values(n.args[0])
            except (Dyn, IndexError):
                if not any(isinstance(x, ast.Constant) and isinstance(x.value, str) and '`tab' in x.value for x in scope.nodes):
                    self._note('sql_in_variable', f, n, 'the statement is built elsewhere')
        elif isinstance(n.func, ast.Subscript) or isinstance(n.func, ast.Call) and scope.canon(n.func.func) == 'getattr':
            self._note('call_by_variable', f, n, 'the function called is picked at run time', ast.unparse(n.func) + '(...)')
        if short in ('only_for', 'has_permission') or attr == 'check_permission' or short == 'permissions.has_permission':
            f.frappe.setdefault('frappe.' + short if short else 'check_permission', n.lineno)

    @staticmethod
    def _is_text(scope, node):
        try:
            return all(isinstance(v, str) for v in scope.values(node))
        except Dyn:
            return False

    def _by_name(self, f, scope, n, call):
        arg = next((k.value for k in n.keywords if k.arg in ('method', 'cmd')), n.args[0] if n.args else None)
        if arg is None:
            return
        target = self.find(scope.canon(arg)) if isinstance(arg, (ast.Name, ast.Attribute)) and (scope.canon(arg) or '').startswith(APP) else None
        if target is not None and not isinstance(arg, ast.Constant) and scope.canon(arg).rpartition('.')[2] in self.funcs[target].qual:
            f.edges[target] = (n.lineno, 'job' if call.startswith('enqueue') else 'by name')
            return
        try:
            for v in scope.values(arg):
                if not isinstance(v, str):
                    raise Dyn('not a name')
                target = self.find(v) if v.startswith(APP) else None
                if target is not None:
                    f.edges[target] = (n.lineno, 'job' if call.startswith('enqueue') else 'by name')
                elif v.startswith(APP) and not self.py.follow(v)[1] == '':
                    self._note('call_by_variable', f, n, 'names a function of ours that is not there', f'{call}: {v}')
        except Dyn as why:
            self._note('call_by_variable', f, n, str(why), f'{call}({ast.unparse(arg)}, ...)')

    def _arguments(self):
        """A DocType that comes in as a parameter: what the callers pass. The `dynamic` entry stays, with what was found."""
        callers = collections.defaultdict(list)
        for f in self.funcs:
            scope = self.scopes[f.id]
            for n in scope.nodes:
                if isinstance(n, ast.Call):
                    target = self.find(scope.canon(n.func)) if (scope.canon(n.func) or '').startswith(APP) else None
                    if target is not None:
                        callers[target].append((f, scope, n))
        for f in self.funcs:
            for param, op, line, short, entry in f.pending:
                args = f.node.args
                order = [a.arg for a in args.posonlyargs + args.args]
                if '.' in f.qual and order[:1] in (['self'], ['cls']):
                    order = order[1:]
                found, lost = set(), 0
                for _, scope, call in callers[f.id]:
                    value = next((k.value for k in call.keywords if k.arg == param), None)
                    if value is None and param in order and order.index(param) < len(call.args):
                        value = call.args[order.index(param)]
                    try:
                        found |= {v.get('doctype') if isinstance(v, dict) else v for v in self._doctype_values(scope, value)} if value is not None else set()
                        lost += value is None
                    except (Dyn, TypeError):
                        lost += 1
                found = sorted(v for v in found if isinstance(v, str) and v)
                for t in found:
                    f.records.append((t, op, line, 'passed in by a caller', short))
                entry['found'] = found
                entry['why'] += f'; {len(callers[f.id])} calls found, {lost} of them not followed' if callers[f.id] else '; no call found'

    def reach(self, start):
        """Every function a call can reach: id -> (steps, came from, line, how). Shortest way first."""
        seen, todo = {start: (0, None, 0, '')}, collections.deque([start])
        while todo:
            at = todo.popleft()
            for to, (line, how) in sorted(self.funcs[at].edges.items()):
                if to not in seen and self.funcs[to].qual != '<module>':
                    seen[to] = (seen[at][0] + 1, at, line, 'job' if how == 'job' or seen[at][3] == 'job' else how)
                    todo.append(to)
        return seen


# ---------- Kotlin ----------

# tree-sitter-kotlin 1.1.0 stops at some valid Kotlin: a soft keyword used as a name (`open(x)`), a typed lambda pattern,
# `if (a) for (...)`, an `else` on the next line, `set(a, b)` after a property, `else for (...) f(a, b)` (HrRequestsScreen.kt line
# 110), an object with a one-line body (`object : A by b { override fun c() = d }`). Each step rewrites one of these with the same
# number of bytes, so every place stays where it is, and names and texts are always read from the real source. A step is
# kept only when it leaves fewer errors; what still does not parse is listed under `dynamic` (kotlin_not_parsed).
_SOFT = (rb'open|inner|data|value|annotation|enum|sealed|infix|operator|inline|external|tailrec|override|final|abstract|public|internal|'
         rb'private|protected|lateinit|const|vararg|noinline|crossinline|expect|actual')
_STEPS = [
    (re.compile(rb'\b(?:' + _SOFT + rb')\b(?=[ \t]*(?:[(.,)=?\]:}{+\-*/<>&|]|!!|\r?$))|(?<=\.)(?:' + _SOFT + rb')\b', re.M), lambda m: m.group(0)[:-1] + b'Q'),
    (re.compile(rb'(\{ ?\([\w, ]+\))(: [^{}\n]*?)(?= ->)'), lambda m: m.group(1) + b' ' * len(m.group(2))),
    (re.compile(rb'\bif (\(.*\)) for \('), lambda m: b'i_ ' + m.group(1) + b';for ('),
    (re.compile(rb'(?m)^((?:(?!//).)*?)(\r?\n)(?=[ \t]*else\b(?! ->))'), lambda m: m.group(1) + b' ' * len(m.group(2))),
    (re.compile(rb'\bset(?=\([^()\n]*,)'), lambda m: b'seQ'),
    (re.compile(rb'(?m)(object(?: \w+)? \{ .*) (\}\r?$)'), lambda m: m.group(1) + b';' + m.group(2)),
    (re.compile(rb'(\belse\s+)for(?= \()'), lambda m: m.group(1) + b'if '),
    (re.compile(rb'(object : [^{}\n]*\{ [^{}\n]*[^{}\n;]) \}'), lambda m: m.group(1) + b';}')]
STORE_CALLS = {'put': 'write', 'get': 'read', 'read': 'read', 'sealed': 'read', 'has': 'read', 'contains': 'read', 'remove': 'remove',
               **{f'put{t}': 'write' for t in ('String', 'Int', 'Long', 'Boolean', 'Float', 'StringSet')},
               **{f'get{t}': 'read' for t in ('String', 'Int', 'Long', 'Boolean', 'Float', 'StringSet')}}
LISTED = {'setOf', 'listOf', 'mapOf', 'mutableSetOf', 'arrayOf', 'mutableMapOf', 'Route', 'listOfNotNull', 'containsAll', 'contains', 'assertEquals'}


def kotlin_errors(root):
    out, todo = [], [root]
    while todo:
        n = todo.pop()
        if n.type == 'ERROR' or n.is_missing:
            out.append((n.start_byte, n.end_byte))
        elif n.has_error:
            todo += n.children
    return out


class Kotlin:
    """One Kotlin file: its declarations, constants, calls and storage. `ctx` of a node: (owner classes, function, property)."""

    def __init__(self, path, parser):
        self.path, self.raw = path, (ROOT / path).read_bytes()
        self.lines = [m.start() for m in re.finditer(rb'\n', self.raw)]
        self.test = is_test(path) or '/src/debug/' in path or 'TestParts' in path
        source, tree = self.raw, parser.parse(self.raw)
        errors = kotlin_errors(tree.root_node)
        size = lambda e: (sum(b - a for a, b in e), len(e))  # noqa: E731
        rolling = source
        for rule, by in _STEPS if errors or tree.root_node.has_error else ():
            rolling = rule.sub(by, rolling)
            for text in (rolling, rule.sub(by, source)):
                assert len(text) == len(self.raw)
                other = parser.parse(text)
                found = kotlin_errors(other.root_node)
                if size(found) < size(errors) or size(found) == size(errors) and not other.root_node.has_error:
                    source, tree, errors = text, other, found
        self.errors = errors
        self.package, self.imports = '', {}
        self.decls, self.consts, self.locals = {}, collections.defaultdict(list), collections.defaultdict(dict)
        self.functions, self.enums, self.calls, self.exprs, self.names = [], [], [], [], {}
        self.params = collections.defaultdict(set)
        self._walk(tree.root_node)
        self.tree = tree

    def text(self, n):
        return self.raw[n.start_byte:n.end_byte].decode('utf-8', 'replace')

    def line(self, n):
        return bisect.bisect_left(self.lines, n.start_byte) + 1

    def _child(self, n, *kinds):
        return next((c for c in n.children if c.type in kinds), None)

    def _walk(self, root):
        todo = [(root, None, (), '', '')]
        while todo:
            n, up, owner, fn, prop = todo.pop()
            kind = n.type
            link = (n, up, owner, fn, prop)
            if kind in ('line_comment', 'block_comment', 'shebang'):
                continue
            if kind == 'package_header':
                self.package = self.text(self._child(n, 'qualified_identifier', 'identifier') or n)
                continue
            if kind == 'import':
                path = self.text(self._child(n, 'qualified_identifier', 'identifier') or n)
                name = self._child(n, 'identifier')
                star = self.text(n).rstrip().endswith('*')
                self.imports[path + '.*' if star else self.text(name) if name is not None and path != self.text(name) else path.rpartition('.')[2]] = path
                continue
            if kind in ('class_declaration', 'object_declaration', 'companion_object'):
                name = self._child(n, 'identifier')
                name = self.text(name) if name is not None and kind != 'companion_object' else 'Companion' if kind == 'companion_object' else '?'
                if name != 'Companion':
                    private = 'private' in self.text(self._child(n, 'modifiers')) if self._child(n, 'modifiers') else False
                    if not owner and not fn:
                        self.decls[name] = (self.line(n), 'class', private)
                    owner = (*owner, name)
                fn, prop = '', ''
            elif kind == 'function_declaration':
                name = n.child_by_field_name('name') or self._child(n, 'identifier')
                name = self.text(name) if name is not None else '?'
                mods = self._child(n, 'modifiers')
                mods = self.text(mods) if mods is not None else ''
                if not owner and not fn:
                    self.decls.setdefault(name, (self.line(n), 'fun', 'private' in mods))
                if not fn:
                    self.functions.append((name, '.'.join(owner), self.line(n), '@Composable' in mods, n))
                    fn = f'{name}@{n.start_byte}'
                self._parameters(n, fn)
            elif kind == 'class_parameters' or kind == 'primary_constructor':
                self._parameters(n, 'class ' + '.'.join(owner))
            elif kind == 'property_declaration':
                var = self._child(n, 'variable_declaration')
                name = self._child(var, 'identifier') if var is not None else None
                if name is not None:
                    name = self.text(name)
                    at = [c.type for c in n.children]
                    value = n.children[at.index('=') + 1] if '=' in at and at.index('=') + 1 < len(at) else None
                    if fn:
                        self.locals[fn].setdefault(name, []).append(value)
                    else:
                        getter = self._child(n, 'getter')
                        self.consts['.'.join(owner), name].append((value if value is not None else getter, self.line(n), 'const' in self.text(n)[:80]))
                        if not owner:
                            self.decls.setdefault(name, (self.line(n), 'val', 'private' in self.text(n)[:40]))
                        prop = name
            elif kind == 'enum_entry':
                self.enums.append((owner, link))
            elif kind == 'call_expression':
                self.calls.append(link)
            elif kind == 'binary_expression' and up and up[0].type != 'binary_expression' and self._child(n, '+') is not None:
                self.exprs.append(link)
            elif kind in ('string_literal', 'multiline_string_literal', 'navigation_expression'):
                self.exprs.append(link)
            elif kind == 'identifier':
                word = self.text(n)
                self.names.setdefault(word, self.line(n))
                if up and up[0].type not in ('navigation_expression', 'variable_declaration', 'parameter', 'import', 'qualified_identifier') and word[:1].isupper():
                    self.exprs.append(link)
            link = (n, up, owner, fn, prop)
            todo += [(c, link, owner, fn, prop) for c in reversed(n.children) if c.is_named or c.has_error]

    def _parameters(self, n, key):
        todo = list(n.children)
        while todo:
            c = todo.pop()
            if c.type in ('parameter', 'class_parameter'):
                name = self._child(c, 'identifier')
                if name is not None:
                    self.params[key].add(self.text(name))
            elif c.type in ('function_value_parameters', 'class_parameters', 'primary_constructor'):
                todo += c.children

    def arguments(self, call):
        """[(name or '', value node)] of a call."""
        out = []
        for c in call.children:
            if c.type == 'value_arguments':
                for a in c.children:
                    if a.type == 'value_argument':
                        named = [x.type for x in a.children]
                        value = [x for x in a.children if x.is_named]
                        if value:
                            out.append((self.text(value[0]) if '=' in named and len(value) > 1 else '', value[-1]))
        return out

    def callee(self, call):
        head = call.children[0] if call.children else None
        while head is not None and head.type == 'call_expression':
            head = head.children[0]
        return self.text(head).lstrip('!') if head is not None else ''


HOLE = '\0'


class Phone:
    """All Kotlin files together: constants followed across files."""

    def __init__(self, names, dynamic):
        from tree_sitter import Language, Parser
        import tree_sitter_kotlin
        parser = Parser(Language(tree_sitter_kotlin.language()))
        self.dynamic = dynamic
        self.files = {n: Kotlin(n, parser) for n in names if n.endswith('.kt')}
        self.owners = collections.defaultdict(list)  # last class name -> files
        for path, k in self.files.items():
            for owner in {o for o, _ in k.consts} | set(k.decls):
                self.owners[owner.rpartition('.')[2]].append((path, owner))
            for start, end in k.errors:
                n = bisect.bisect_left(k.lines, start) + 1
                dynamic.append(dict(cat='kotlin_not_parsed', file=path, line=n, fn='', expr=f'lines {n} to {bisect.bisect_left(k.lines, end) + 1}',
                                    why='the Kotlin grammar stops here: names inside are read, the class or function they belong to may be missing'))
        self._memo = {}

    def look(self, k, ctx, name, seen):
        """The value of a bare name in a file: a local, a constant of the classes around it, an import, the package."""
        _, _, owner, fn, _ = ctx
        if fn and name in k.locals[fn]:
            values = k.locals[fn][name]
            if len(values) == 1 and values[0] is not None:
                return self.value(k, ctx, values[0], seen + 1)
            raise Dyn(f'`{name}` is set in more than one place' if len(values) > 1 else f'`{name}` is set later')
        if fn and name in k.params[fn]:
            raise Dyn(f'comes in as the parameter `{name}`')
        for cut in range(len(owner), -1, -1):
            if ('.'.join(owner[:cut]), name) in k.consts:
                return self.const(k, '.'.join(owner[:cut]), name, seen)
            if name in k.params['class ' + '.'.join(owner[:cut])]:
                raise Dyn(f'comes in as the parameter `{name}`')
        target = k.imports.get(name)
        if target:
            before, _, last = target.rpartition('.')
            return self.member(k, before.removesuffix('.Companion').rpartition('.')[2], last, seen, package=before)
        same = [f for f in self.files.values() if f.package == k.package and ('', name) in f.consts and not f.test | k.test]
        if len(same) == 1:
            return self.const(same[0], '', name, seen)
        raise Dyn(f'`{name}` is set at run time')

    def member(self, k, owner, name, seen, package=''):
        found = [(p, o) for p, o in self.owners.get(owner, ()) if (o, name) in self.files[p].consts]
        found = [f for f in found if f[0] == k.path] or [f for f in found if not self.files[f[0]].test] or found
        if not found and package:
            found = [(p, '') for p, f in self.files.items() if f.package == package and ('', name) in f.consts]
        if len(found) != 1:
            raise Dyn(f'`{owner}.{name}` is not a constant' if not found else f'`{owner}.{name}` is defined {len(found)} times')
        return self.const(self.files[found[0][0]], found[0][1], name, seen)

    def const(self, k, owner, name, seen=0):
        """(text, file, line of its definition)."""
        key = k.path, owner, name
        if key not in self._memo:
            self._memo[key] = Dyn('refers to itself')
            values = k.consts[owner, name]
            try:
                if len(values) != 1 or values[0][0] is None:
                    raise Dyn(f'`{name}` is set at run time')
                ctx = (values[0][0], None, tuple(owner.split('.')) if owner else (), '', name)
                self._memo[key] = (self.value(k, ctx, values[0][0], seen + 1)[0], k.path, values[0][1])
            except Dyn as why:
                self._memo[key] = why
        if isinstance(self._memo[key], Dyn):
            raise self._memo[key]
        return self._memo[key]

    def value(self, k, ctx, n, seen=0, holes=False):
        """The text an expression gives: (text, file, line where it is written). `holes`: an unknown part becomes HOLE."""
        if seen > 12:
            raise Dyn('too many steps to follow')
        here = k.path, k.line(n)
        try:
            if n.type in ('string_literal', 'multiline_string_literal'):
                raw, out, at = k.text(n).strip('"'), '', 0
                for m in re.finditer(r'\\(.)|\$\{([^{}]*)\}|\$([A-Za-z_]\w*)', raw):
                    out += raw[at:m.start()]
                    at = m.end()
                    if m.group(1):
                        out += m.group(1)
                        continue
                    name = m.group(2) or m.group(3)
                    try:
                        parts = name.split('.')
                        if not all(re.fullmatch(r'\w+', p) for p in parts):
                            raise Dyn('a computed text')
                        out += (self.look(k, ctx, name, seen + 1) if len(parts) == 1 else self.member(k, parts[-2], parts[-1], seen + 1))[0]
                    except Dyn:
                        if not holes:
                            raise
                        out += HOLE
                return (out + raw[at:], *here)
            if n.type == 'binary_expression' and k._child(n, '+') is not None:
                sides = [c for c in n.children if c.is_named]
                return (''.join(self.value(k, ctx, s, seen + 1, holes)[0] for s in sides), *here)
            if n.type == 'parenthesized_expression':
                return self.value(k, ctx, next(c for c in n.children if c.is_named), seen + 1, holes)
            if n.type == 'identifier':
                return self.look(k, ctx, k.text(n), seen + 1)
            if n.type == 'navigation_expression':
                parts = re.sub(r'\s', '', k.text(n)).split('.')
                if all(re.fullmatch(r'\w+', p) for p in parts) and len(parts) > 1:
                    if parts[-2] == 'Companion':
                        parts.pop(-2)
                    return self.member(k, parts[-2], parts[-1], seen + 1)
        except Dyn:
            if holes:
                return HOLE, *here
            raise
        if holes:
            return HOLE, *here
        raise Dyn(f'made by a {n.type.replace("_", " ")} at run time')

    def use(self, k, link):
        """How an expression is used: (kind, callee). `call`: handed to a function; `listed`: in a table or set, or compared;
        `value`: returned or kept."""
        n, up, *_ = link
        came = n
        while up:
            p = up[0]
            if p.type in ('lambda_literal', 'function_body', 'function_declaration', 'property_declaration', 'when_entry', 'control_structure_body', 'statements', 'block'):
                return 'value', ''
            if p.type in ('equality_expression', 'in_expression', 'when_condition', 'comparison_expression') or p.type == 'binary_expression' and k._child(p, '==', '!=', 'in', '!in'):
                return 'listed', 'compared'
            if p.type == 'call_expression' and came.type == 'value_arguments':
                callee = re.sub(r'\s', '', k.callee(p))
                return ('listed' if callee.rpartition('.')[2] in LISTED else 'call'), clean(callee, 60)
            came, up = p, up[1]
        return 'value', ''

    def endpoint_uses(self):
        """Every place that names a server function: (path, line, function, class, kind, callee, method, defined at, literal?)."""
        for path, k in sorted(self.files.items()):
            done = set()
            for link in k.exprs:
                n, up, owner, fn, prop = link
                if any(a <= n.start_byte and n.end_byte <= b for a, b in done):
                    continue
                text = k.text(n)
                if up and up[0].type == 'navigation_expression':
                    continue
                whole = None
                try:
                    whole = self.value(k, link, n)
                except Dyn as why:
                    if n.type == 'binary_expression' or '"' in text[:1]:
                        guess = self.value(k, link, n, holes=True)[0]
                        if HOLE in guess and re.search(r'(?:^|/)(?:erpnext_drive_integrations|frappe|hrms|erpnext)\.[\w.]*\0', guess) and not re.search(r'\s', guess.split(HOLE)[0]):
                            self.dynamic.append(dict(cat='endpoint_computed', file=path, line=k.line(n), fn='.'.join(owner), expr=clean(text, 110), why=str(why), test=k.test))
                            done.add((n.start_byte, n.end_byte))
                        elif HOLE in guess and '/api/' in guess:
                            self.dynamic.append(dict(cat='computed_url', file=path, line=k.line(n), fn='.'.join(owner), expr=clean(text, 110), why=str(why), test=k.test))
                            done.add((n.start_byte, n.end_byte))
                    continue
                if METHOD.fullmatch(whole[0]):
                    done.add((n.start_byte, n.end_byte))
                    if prop and not fn and up and up[0].type == 'property_declaration':
                        yield dict(file=path, line=k.line(n), fn=prop, owner='.'.join(owner), kind='defined', callee='', method=whole[0], at=whole[1:], literal=False)
                        continue
                    kind, callee = self.use(k, link)
                    yield dict(file=path, line=k.line(n), fn=fn.partition('@')[0] or prop, owner='.'.join(owner), kind=kind, callee=callee,
                               method=whole[0], at=whole[1:], literal='string' in n.type and '$' not in text)

    def storage(self):
        """What is kept on the phone: [store, key, op, file, line, function, how]; folders as store `folder: ...`."""
        out, held = [], {}
        where = lambda k, n: bisect.bisect_left(k.lines, n.children[0].end_byte - 1) + 1  # noqa: E731 - in a chain over lines, the call's own
        makers = collections.defaultdict(set)  # a function of any file that answers a store -> that store
        for path, k in sorted(self.files.items()):
            if k.test:
                continue
            holders = {}  # variable or function name -> store name
            opened = {}
            held[path] = holders, opened
            for link in k.calls:
                n, up, owner, fn, prop = link
                callee = re.sub(r'\s', '', k.callee(n))
                last = callee.rpartition('.')[2]
                if not (callee in ('Safe', 'com.example.erp.app.Safe') or last == 'getSharedPreferences') or n.children[0].type == 'call_expression':
                    continue
                args = k.arguments(n)
                try:
                    if last == 'Safe':
                        store = 'Safe: ' + (self.value(k, link, args[1][1])[0] if len(args) > 1 else self.member(k, 'Safe', 'FILE', 0)[0])
                    else:
                        store = 'SharedPreferences: ' + self.value(k, link, args[0][1])[0]
                except (Dyn, IndexError) as why:
                    if path.endswith('/Safe.kt'):
                        continue
                    self.dynamic.append(dict(cat='storage_name_in_variable', file=path, line=where(k, n), fn=fn.partition('@')[0], expr=clean(k.text(n), 110), why=str(why)))
                    continue
                opened[n.start_byte, n.end_byte] = store
                p, came = up, n
                while p and p[0].type in ('navigation_expression', 'call_expression') and p[0].start_byte == came.start_byte:
                    p = p[1]
                if p and p[0].type in ('property_declaration', 'getter', 'function_body') or p and p[1] and p[1][0].type in ('property_declaration', 'function_declaration'):
                    name = prop or fn.partition('@')[0]
                    owner_node = p
                    while owner_node and owner_node[0].type not in ('property_declaration', 'function_declaration'):
                        owner_node = owner_node[1]
                    if owner_node:
                        var = k._child(owner_node[0], 'variable_declaration')
                        ident = k._child(var, 'identifier') if var is not None else owner_node[0].child_by_field_name('name')
                        name = k.text(ident) if ident is not None else name
                        holders[name] = store
                        if owner_node[0].type == 'function_declaration' and k.text(owner_node[0]).count('\n') < 3:
                            makers[name].add((store, k.package, path))
        for path, (holders, opened) in held.items():
            k = self.files[path]
            if path.endswith('/Safe.kt'):
                continue
            text = k.raw.decode('utf-8')
            for name, found in makers.items():
                if len(found) == 1 and name not in holders and name in k.names:
                    store, package, _ = next(iter(found))
                    if package == k.package and next(iter(found))[2] != path and re.search(rf'(?<![\w.]){name}\(', text) and name not in k.decls:
                        holders[name] = store
                        holders.update({m.group(1): store for m in re.finditer(rf'va[lr] (\w+)(?:: \w+)? = {name}\(', text)})
            typed = {}
            for name, kind in re.findall(r'\b(\w+): (Safe|SharedPreferences)\b', text):
                same = {v for v in holders.values() if v.startswith(kind + ':')} | {v for v in opened.values() if v.startswith(kind + ':')}
                if name not in holders:
                    typed[name] = next(iter(same)) if len(same) == 1 else None
            holders.update({name: store for name, store in typed.items() if store})
            for link in k.calls:
                n, up, owner, fn, prop = link
                callee = k.callee(n)
                last = re.sub(r'\s', '', callee).rpartition('.')[2]
                args = k.arguments(n)
                if last == 'File' and len(args) == 2 and re.search(r'(?:noBackupFilesDir|filesDir|cacheDir)$', k.text(args[0][1])):
                    place = re.search(r'\w+$', k.text(args[0][1])).group(0)
                    name = self.value(k, link, args[1][1], holes=True)[0]
                    if HOLE in name:
                        self.dynamic.append(dict(cat='storage_key_in_variable', file=path, line=where(k, n), fn=fn.partition('@')[0], expr=clean(k.text(n), 110), why='the file name is made at run time'))
                    out.append((f'folder: {place}', clean(name.replace(HOLE, '*')), 'file', path, where(k, n), fn.partition('@')[0] or prop, 'constant followed'))
                    continue
                if last not in STORE_CALLS or not args or n.children[0].type == 'call_expression' and not callee:
                    continue
                store = self._store(k, link, callee, holders, opened)
                if not store:
                    head = re.match(r'\w+', callee)
                    if re.fullmatch(r'(?:put|get)(?:String|Int|Long|Boolean|Float|StringSet)', callee) or head and (head.group(0) in typed or re.search(r'safe$|prefs$|preferences$', head.group(0), re.I)) and '.' in callee:
                        self.dynamic.append(dict(cat='storage_name_in_variable', file=path, line=where(k, n), fn=fn.partition('@')[0], expr=clean(k.text(n), 110),
                                                 why='which store this is comes from the code around it or the caller'))
                    continue
                keys = []
                position = 1 if callee.startswith('SendSafe.') else 0
                if len(args) <= position:
                    continue
                first = args[position][1]
                if first.type == 'call_expression' and k.callee(first) in ('mapOf', 'emptyMap', 'if') or first.type == 'if_expression':
                    todo = [first, *[a[1] for a in args[1:2]]]
                    while todo:
                        c = todo.pop()
                        if c.type == 'infix_expression' and 'to' in [k.text(x) for x in c.children]:
                            keys.append((c.children[0], 'write'))
                        elif c.type == 'call_expression' and k.callee(c) in ('listOf', 'setOf'):
                            keys += [(a[1], 'remove') for a in k.arguments(c)]
                        else:
                            todo += [x for x in c.children if x.is_named]
                else:
                    keys.append((first, STORE_CALLS[last]))
                for node, op in keys:
                    guess = self.value(k, link, node, holes=True)[0]
                    if HOLE in guess:
                        self.dynamic.append(dict(cat='storage_key_in_variable', file=path, line=where(k, n), fn=fn.partition('@')[0], expr=clean(k.text(n), 110),
                                                 why='the key is a prefix and a value' if guess.strip(HOLE) else 'the key is a variable'))
                        if not guess.strip(HOLE):
                            continue
                    out.append((store, clean(guess.replace(HOLE, '*')), op, path, where(k, n), fn.partition('@')[0] or prop, 'constant followed'))
        return sorted(set(out))

    def _store(self, k, link, callee, holders, opened):
        n, up = link[0], link[1]
        if callee.startswith('SendSafe.'):
            return 'SendSafe: ' + self.member(k, 'SendSafe', 'FILE', 0)[0]
        came = n
        while True:
            for (a, b), store in opened.items():
                if came.start_byte <= a and b <= n.children[0].end_byte or came is not n and came.start_byte == a:
                    return store
            m = re.match(r'!*(?:this\.)?(\w+)', k.text(came))
            if m and m.group(1) in holders:
                return holders[m.group(1)]
            while up and up[0].type not in ('call_expression', 'function_declaration', 'class_declaration', 'object_declaration'):
                up = up[1]
            if not up or up[0].type != 'call_expression':
                break
            came, up = up[0], up[1]
        if k.callee(n) in STORE_CALLS and re.match(r'(?:put|get)[A-Z]', k.callee(n)) and len(set(holders.values())) == 1:
            return next(iter(holders.values()))
        return None


# ---------- hooks: what frappe runs by itself ----------

def leaves(value, way=()):
    """Every text inside a hook's value, with the keys that lead to it."""
    if isinstance(value, str):
        yield way, value
    elif isinstance(value, dict):
        for key, inner in value.items():
            yield from leaves(inner, (*way, str(key)))
    elif isinstance(value, (list, tuple, set)):
        for inner in value:
            yield from leaves(inner, way)


def composed(features):
    """hooks.py and its fragments, run against a stand-in frappe: {(hook, keys, target): files that say it}."""
    kept = {n: m for n, m in sys.modules.items() if n == 'frappe' or n.split('.')[0] == APP}
    for name in kept:
        del sys.modules[name]
    stand_in = types.ModuleType('frappe')
    stand_in.conf = {'cloud_features': features}
    sys.modules['frappe'] = stand_in
    sys.path.insert(0, str(ROOT))
    found = collections.defaultdict(set)
    try:
        root = importlib.import_module(APP + '.hooks')
        fragments = [m for n, m in sorted(sys.modules.items()) if n.startswith(APP + '.') and n.endswith('hooks') and m is not root]
        for module in [*fragments, root]:
            for name, value in vars(module).items():
                if not name.startswith('_') and isinstance(value, (str, dict, list, tuple)):
                    for way, text in leaves(value):
                        if text.startswith(APP + '.') and (name, way, text) not in found or module is not root and text.startswith(APP + '.'):
                            found[name, way, text].add(module.__name__.replace('.', '/') + '.py')
        return {k: sorted(v) for k, v in found.items() if any(text == k[2] for _, text in leaves(vars(root).get(k[0])))}
    finally:
        sys.path.remove(str(ROOT))
        for name in [n for n in sys.modules if n == 'frappe' or n.split('.')[0] == APP]:
            del sys.modules[name]
        sys.modules.update(kept)


def hook_links(server, features, dynamic):
    on, off = composed(dict.fromkeys(features, True)), composed(dict.fromkeys(features, False))
    out = []
    for key in sorted(set(on) | set(off)):
        hook, way, target = key
        fid = server.find(target)
        for path in (on.get(key) or off.get(key)):
            lines = text_of(path).splitlines()
            line = next((i for i, t in enumerate(lines, 1) if target in t), None) or next((i for i, t in enumerate(lines, 1) if re.search(rf'\b{re.escape(target.rpartition(".")[2])}\b', t)), 1)
            out.append(dict(hook=hook, on=' / '.join(way), target=target, fid=fid, file=path, line=line,
                            when='always' if key in on and key in off else 'feature on' if key in on else 'only with a feature off'))
        if fid is None and server.py.follow(target) and server.py.follow(target)[1]:
            dynamic.append(dict(cat='hook_target_missing', file=path, line=line, fn='', expr=target, why='the hook names a function that is not there'))
    path = APP + '/hooks.py'
    line = next((i for i, t in enumerate(text_of(path).splitlines(), 1) if 'cloud_legacy_rpc_aliases' in t), 1)
    dynamic.append(dict(cat='hook_from_site_config', file=path, line=line, fn='', expr='override_whitelisted_methods.update(...)',
                        why='old names of calls come from the private site config; which names a site answers to is not in this repository'))
    return out


# ---------- endpoints ----------

# What a guard function checks, by its name: the endpoint reaches it within GUARD_STEPS calls. A guard that is reached is
# not proof that every path passes it; the place where it is called is given, so a person can look.
GUARD_STEPS = 3
GUARDS = [
    ('signed-in user', r'require_user|require_signed_in|_signed_in|signed_in'),
    ('admin (System Manager)', r'is_manager|require_manager|require_admin|is_admin|_admin|is_hr_or_admin'),
    ('owner', r'is_owner|require_owner|_owner_only|owner_only'),
    ('HR role', r'is_hr|is_hr_head|is_hr_exec|require_hr|hr_people'),
    ('site and team role', r'require_site|site_access|holds_role|has_membership|approval_access|entry_access|can_verify|self_sites|engineer_\w+|project_manager_anywhere|refuse_project_manager'),
    ('own rule (may, can, allowed, require, refuse)', r'_?may_\w+|_?can_\w+|_?allowed|_?check_role|_?check_access|_?check_permission|_?require_\w+|_?refuse_\w+'),
    ('key phone (presence)', r'guard|decides|require_phone|check_in_proof'),
    ('phone key signature', r'verify_signature|require_signed_decision|check_signed_receive|verified|signed_document|_signed'),
    ('request ID (once only)', r'once|is_repeat')]
FRAPPE_GUARDS = {'frappe.only_for': 'frappe role check', 'frappe.has_permission': 'frappe permission check', 'check_permission': 'frappe permission check',
                 'frappe.permissions.has_permission': 'frappe permission check', 'frappe.get_roles': 'reads the roles'}


def guard_of(f):
    if f.qual == '<module>' or not f.mod.path.startswith(APP):
        return None
    name = f.qual.rpartition('.')[2]
    if name in ('guard', 'verified', 'once', 'is_repeat') and not f.mod.path.endswith(('presence.py', 'request_log.py')):
        return None
    return next((g for g, rule in GUARDS if re.fullmatch(rule, name)), None)


def endpoints(server, dynamic):
    """Every whitelisted function: the decorator read from the source, what it reaches read from the call graph."""
    py, out = server.py, []
    calls = module_scope(py, py.by_path[APP + '/custom_hr/send_token.py'])
    send = calls.values(ast.Name('CALLS', ast.Load()))[0]
    contract = module_scope(py, py.by_path[APP + '/custom_hr/contract.py']).values(ast.Name('MODULES', ast.Load()))[0]

    def add(path, f, deco, name_line, made=None):
        guest, methods = False, HTTP
        scope = module_scope(py, f.mod)
        for k in deco.keywords if isinstance(deco, ast.Call) else ():
            try:
                value = scope.values(k.value)[0] if made is None or k.arg != 'methods' else made
            except Dyn as why:
                dynamic.append(dict(cat='endpoint_option_in_variable', file=f.mod.path, line=name_line, fn=f.qual, expr=f'{k.arg}={ast.unparse(k.value)}', why=str(why)))
                continue
            if k.arg == 'allow_guest':
                guest = bool(value)
            elif k.arg == 'methods':
                methods = [value] if isinstance(value, str) else sorted(value or HTTP)
        way = server.reach(f.id)
        reads, guards = {}, {}
        ignores = []
        for to, (steps, _, _, how) in way.items():
            g = server.funcs[to]
            for doctype, op, line, link, call in g.records:
                if op != META:
                    at = reads.setdefault((doctype, op), [steps, g.mod.path, line, link, how == 'job'])
                    if steps < at[0]:
                        reads[doctype, op] = [steps, g.mod.path, line, link, how == 'job']
            if steps <= GUARD_STEPS:
                kind = guard_of(g) if to != f.id else None
                if kind:
                    source = server.funcs[way[to][1]]
                    guards.setdefault((kind, g.qual.rpartition('.')[2]), [steps, source.mod.path, way[to][2]])
                for call, line in g.frappe.items():
                    if call in FRAPPE_GUARDS:
                        guards.setdefault((FRAPPE_GUARDS[call], call), [steps, g.mod.path, line])
                ignores += [(steps, g.mod.path, line) for line in g.ignores]
        limits = []
        for d in getattr(f.node, 'decorator_list', []):
            text = ast.unparse(d)
            if 'limit' in text.partition('(')[0]:
                limits.append((clean(text, 90), d.lineno))
        out.append(dict(path=path, fid=f.id, file=f.mod.path, line=name_line, methods=methods, guest=guest, send=path in send,
                        contract=f.mod.path.removeprefix(APP + '/') in contract, limits=limits, ignores=sorted(ignores)[:3],
                        guards=sorted((k, n, *v) for (k, n), v in guards.items()), uses=sorted((d, op, *v) for (d, op), v in reads.items()), made=made is not None))

    for f in server.funcs:
        if f.qual == '<module>':
            continue
        scope = module_scope(py, f.mod)
        for d in f.node.decorator_list:
            name = scope.canon(d.func if isinstance(d, ast.Call) else d) or ''
            if name == 'frappe.whitelist' or name == f'{f.mod.dotted}._whitelist':
                add(f'{f.mod.dotted}.{f.qual}', f, d, f.node.lineno)
    # Endpoints made in a loop over a table: `for ... in WRAPPED: globals()[_name] = frappe.whitelist(...)(...)`.
    for mod in py.mods.values():
        if not mod.path.startswith(APP) or is_test(mod.path):
            continue
        for loop in [n for n in mod.tree.body if isinstance(n, ast.For)]:
            for n in ast.walk(loop):
                if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Subscript) and isinstance(n.targets[0].value, ast.Call) and 'frappe.whitelist' in ast.unparse(n.value):
                    scope = module_scope(py, mod)
                    names = [t.id for t in loop.target.elts]
                    at = names.index(ast.unparse(n.targets[0].slice))
                    way = next((i for i, x in enumerate(names) if 'methods' in x), None)
                    table = py.follow(scope.canon(loop.iter))
                    rows = table[0].consts[table[1]][0].elts
                    for row, node in zip(scope.values(loop.iter)[0], rows):
                        makers = [server.find(f'{mod.dotted}.{c.func.id}') for c in ast.walk(loop) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)]
                        f = Function(len(server.funcs), mod, row[at], node)
                        f.edges = {m: (n.lineno, 'made in a loop') for m in makers if m is not None}
                        server.funcs.append(f)
                        server.ids[f'{mod.dotted}.{row[at]}'] = f.id
                        server.scopes[f.id] = scope
                        deco = ast.Call(ast.Name('x', ast.Load()), [], [ast.keyword('methods', ast.Constant(None))])
                        add(f'{mod.dotted}.{row[at]}', f, deco, node.lineno, made=list(row[way] or HTTP) if way is not None else HTTP)
                        out[-1]['replaces'] = row[0]
    return sorted(out, key=lambda e: e['path']), sorted(send), contract


# ---------- records, roles, settings, switches ----------

def doctypes(names):
    out = []
    for name in names:
        parts = name.split('/')
        if name.startswith(APP) and name.endswith('.json') and len(parts) > 3 and parts[-3] == 'doctype' and parts[-1] == parts[-2] + '.json':
            d = json.loads(text_of(name))
            if d.get('doctype') != 'DocType':
                continue
            lines = text_of(name).splitlines()
            at = lambda text: next((i for i, t in enumerate(lines, 1) if text in t), 1)  # noqa: E731
            perms, seen = [], collections.Counter()
            for p in d.get('permissions', []):
                hits_ = [i for i, t in enumerate(lines, 1) if re.search(rf'"role"\s*:\s*{re.escape(json.dumps(p.get("role")))}', t)]
                line = hits_[min(seen[p.get('role')], len(hits_) - 1)] if hits_ else 1
                seen[p.get('role')] += 1
                perms.append([p.get('role'), ' '.join(k for k in ('read', 'write', 'create', 'delete', 'submit', 'cancel', 'amend', 'report', 'export', 'import', 'share', 'print', 'email', 'select', 'if_owner') if p.get(k)),
                              p.get('permlevel', 0), line])
            out.append(dict(name=d['name'], file=name, line=at('"name"'), single=bool(d.get('issingle')), child=bool(d.get('istable')), track=bool(d.get('track_changes')),
                            fields=[[f['fieldname'], f['fieldtype'], clean(' | '.join((f.get('options') or '').split('\n')), 160) if f['fieldtype'] in ('Link', 'Table', 'Table MultiSelect', 'Select') else '',
                                     (('reqd ' if f.get('reqd') else '') + ('unique ' if f.get('unique') else '') + ('level ' + str(f['permlevel']) if f.get('permlevel') else '')).strip()]
                                    for f in d.get('fields', []) if f.get('fieldname') and f['fieldtype'] not in ('Section Break', 'Column Break', 'Tab Break')],
                            perms=perms, controller=name[:-5] + '.py' if name[:-5] + '.py' in names else ''))
    return sorted(out, key=lambda d: d['name'])


# Role names that are also everyday words, users or DocTypes (Employee): counted in permissions only, not in code.
AMBIGUOUS = {'All', 'Guest', 'Administrator'}


def role_links(server, types_, phone, names):
    """role -> uses: [file, line, function, how]. A role name is any role of a DocType, report, page or workspace here, or of access.py."""
    known = {p[0] for d in types_ for p in d['perms']}
    listed = []
    for name in names:
        if name.startswith(APP) and name.endswith('.json') and any(f'/{k}/' in name for k in ('report', 'page', 'workspace', 'fixtures')):
            data = json.loads(text_of(name))
            for item in data if isinstance(data, list) else [data]:
                if item.get('doctype') == 'Role':
                    known.add(item.get('role_name') or item['name'])
                for r in item.get('roles') or ():
                    known.add(r['role'])
                    line = next((i for i, t in enumerate(text_of(name).splitlines(), 1) if json.dumps(r['role']) in t), 1)
                    listed.append((r['role'], name, line, item['name'], f'may open this {item["doctype"].lower()}'))
    central = server.py.by_path[CENTRAL_ROLES]
    scope = module_scope(server.py, central)
    for const, values in central.consts.items():
        for value in values:
            try:
                found = scope.values(value)[0]
            except Dyn:
                continue
            if 'ROLE' in const or const in ('HR_EXEC', 'SUPERVISOR', 'APPROVER', 'VERIFIER'):
                known |= {found} if isinstance(found, str) else set(found)
    known -= {None, ''}
    AMBIGUOUS.update(known & {d for f in server.funcs for d, *_ in f.records} | known & {d['name'] for d in types_})
    uses = collections.defaultdict(set)
    for f in server.funcs:
        for text, line, literal in f.roles:
            if text in known and text not in AMBIGUOUS:
                uses[text].add((f.mod.path, line, f.qual, 'literal' if literal else 'constant followed'))
    for role, name, line, what, how in listed:
        uses[role].add((name, line, what, how))
    quoted = re.compile(r'(["\'])(' + '|'.join(re.escape(r) for r in sorted(known - AMBIGUOUS, key=len, reverse=True)) + r')\1')
    for name in names:
        if name.endswith(('.kt', '.js', '.ts', '.tsx', '.html')) and not is_test(name):
            for i, t in enumerate(text_of(name).splitlines(), 1):
                for m in quoted.finditer(t):
                    test_only = '/src/debug/' in name
                    uses[m.group(2)].add((name, i, '', 'the same text (test builds only)' if test_only else 'the same text'))
    return sorted(known), {r: sorted(uses[r]) for r in sorted(known)}


def settings_of(server, path):
    mod = server.py.by_path[path]
    scope, out = module_scope(server.py, mod), []
    order = [a.arg for a in mod.funcs['Setting.__init__'].args.args][1:]
    for node in ast.walk(ast.parse(text_of(path))):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'Setting':
            given = {**dict(zip(order, node.args)), **{k.arg: k.value for k in node.keywords}}
            row = {}
            for key, value in given.items():
                try:
                    found = scope.values(value)
                    row[key] = found[0] if len(found) == 1 else None
                except Dyn:
                    row[key] = None
            row['line'] = node.lineno
            if isinstance(row.get('key'), str):
                out.append(row)
            else:
                out += [{**row, 'key': f'(made in a loop: {clean(ast.unparse(given["key"]), 60)})'}]
    return out


def word_places(phone, server, words):
    """word -> places where the same text stands as a quoted literal, in the app's and the server's own code."""
    found = collections.defaultdict(list)
    quoted = re.compile(r'(["\'])(' + '|'.join(sorted(map(re.escape, words), key=len, reverse=True)) + r')\1')
    for path in [*sorted({f.mod.path for f in server.funcs}), *sorted(p for p, k in phone.files.items() if not k.test)]:
        for i, t in enumerate(text_of(path).splitlines(), 1):
            for m in quoted.finditer(t):
                found[m.group(2)].append((path, i))
    return found


def config_keys(server, dynamic):
    """Private site-config keys the server reads: key -> places. Values are never here: they live on the server."""
    out = collections.defaultdict(set)
    for f in server.funcs:
        scope = server.scopes[f.id]
        for n in scope.nodes:
            node = None
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'get' and n.args:
                base, node = n.func.value, n.args[0]
            elif isinstance(n, ast.Subscript) and not isinstance(n.slice, ast.Slice):
                base, node = n.value, n.slice
            if node is None or scope.canon(base) not in ('frappe.conf', 'frappe.local.conf'):
                continue
            try:
                for key in scope.values(node):
                    if isinstance(key, str):
                        out[key].add((f.mod.path, n.lineno, f.qual))
            except Dyn as why:
                dynamic.append(dict(cat='config_key_in_variable', file=f.mod.path, line=n.lineno, fn=f.qual, expr=clean(ast.unparse(n), 110), why=str(why)))
    return {k: sorted(v) for k, v in sorted(out.items())}


def switches(server):
    """The features of hooks.py and the code that asks for one: `frappe.conf.get('cloud_features').get(name)`."""
    path = APP + '/hooks.py'
    mod = server.py.by_path[path]
    scope = module_scope(server.py, mod)
    names = list(scope.values(ast.Name('_feature', ast.Load())))
    off, always = scope.values(ast.Name('_OFF_UNLESS_ON', ast.Load()))[0], scope.values(ast.Name('_ALWAYS', ast.Load()))[0]
    line = next(n.lineno for n in ast.walk(mod.tree) if isinstance(n, ast.For) and getattr(n.target, 'id', '') == '_feature')
    uses = collections.defaultdict(set)
    for f in server.funcs:
        inside = 'cloud_features' in {n.value for n in server.scopes[f.id].nodes if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        if inside and f.qual != '<module>':
            for n in server.scopes[f.id].nodes:
                if isinstance(n, ast.Constant) and n.value in names:
                    uses[n.value].add((f.mod.path, n.lineno, f.qual))
    return [dict(name=n, default='always on' if n in always else 'off unless true' if n in off else 'on unless false', file=path, line=line,
                 fragment=(always.get(n) or f'{APP}.{n}.hooks').replace('.', '/') + '.py', uses=sorted(uses[n])) for n in names]


# ---------- who sees what: the start answer and the app's Access rules ----------

def matrix(server, phone, types_, roles):
    py = server.py
    keys = collections.defaultdict(list)  # a key of the start answer -> where the server writes it
    for dotted, level in (('custom_hr.api.bootstrap', 'start answer'), ('custom_hr.app_start.extras', 'start answer'),
                          ('custom_hr.app_settings.for_phone', 'start answer'), ('custom_hr.app_grants.granted', 'item of `granted`')):
        fid = server.find(f'{APP}.{dotted}')
        f, scope = server.funcs[fid], server.scopes[fid]
        for n in scope.nodes:
            if isinstance(n, ast.Call) and scope.canon(n.func) == 'dict':
                keys_ = [(k.arg, k.value.lineno) for k in n.keywords if k.arg]
            elif isinstance(n, ast.Dict):
                keys_ = [(k.value, k.lineno) for k in n.keys if isinstance(k, ast.Constant)]
            elif isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Subscript) and isinstance(n.targets[0].slice, ast.Constant):
                keys_ = [(n.targets[0].slice.value, n.lineno)]
            else:
                continue
            for key, line in keys_:
                if isinstance(key, str) and re.fullmatch(r'[a-z_]\w*', key):
                    keys[key].append((f.mod.path, line, level))
    access = next(k for p, k in phone.files.items() if p.endswith('/core/Access.kt'))
    raw = access.raw.decode('utf-8')
    facts, rules, screens = [], [], []
    for name, owner, line, _, node in access.functions:
        body = access.text(node)
        start = access.line(node)
        if owner != 'Access':
            continue
        if name == 'facts':
            call = body[body.index('return Facts('):]
            offset = start + body[:body.index('return Facts(')].count('\n')
            for m in re.finditer(r'\b(\w+) = ((?:.|\n)*?)(?=,\s*(?://[^\n]*\n\s*)*\w+ = |,?\s*\)\s*\}?\s*$)', call):
                facts.append([m.group(1), sorted(set(re.findall(r'"(\w+)"', m.group(2)))), access.path, offset + call[:m.start(1)].count('\n')])
        used = sorted(set(re.findall(r'facts\??\.(\w+)', body)))
        if used and name != 'facts':
            callers = [(p, i) for p, k in sorted(phone.files.items()) if not k.test for i, t in enumerate(text_of(p).splitlines(), 1)
                       if f'Access.{name}(' in t and not t.strip().startswith(('*', '//', '/*'))]
            rules.append([name, used, access.path, line, callers])
        if name == 'screens':
            for i, t in enumerate(body.splitlines()):
                m = re.search(r'if \((.*)\) out \+= (.*)', t)
                if m:
                    screens.append([re.findall(r'Screen\.(\w+)', m.group(2)), clean(m.group(1), 150), access.path, start + i])
    assert raw and facts and rules
    entries = []
    for path, k in sorted(phone.files.items()):
        for owner, (node, _, _, _, _) in k.enums:
            if owner[-1:] in (('Place',), ('Tool',)) and path.endswith('AppFrame.kt'):
                text = k.text(node)
                get = lambda key: (re.search(rf'\b{key} = ([\w."]+)', text) or [None, ''])[1].strip('"').rpartition('.')[2]  # noqa: E731,B023
                title = re.search(r'\("([^"]*)"', text)
                entries.append([owner[-1], re.match(r'\s*(?:/\*.*?\*/\s*)?(\w+)', text, re.S).group(1), title.group(1) if title else '', get('module'), get('screen'),
                                get('testOnly') == 'true', get('needsServer') == 'true', (re.search(r'Group\.(\w+)', text) or [None, ''])[1], path, k.line(node)])
    # The server's own role checks: each function of custom_hr/access.py (and its team rules) with the role names it reads.
    team_roles = next(([o for o in f[2].split(' | ') if o] for d in types_ if d['name'] == 'Field Site Member' for f in d['fields'] if f[0] == 'team_role'), [])
    checks = []
    for f in server.funcs:
        if f.qual == '<module>' or not f.mod.path.startswith(APP):
            continue
        named = sorted({t for t, _, _ in f.roles if t in roles})
        teams = sorted({t for t, _, literal in f.roles if literal and t in team_roles and f.mod.path.startswith(APP + '/custom_hr/')})
        if named and (f.mod.path == CENTRAL_ROLES or guard_of(f) or 'frappe.get_roles' in f.frappe) or teams and f.mod.path == CENTRAL_ROLES:
            checks.append([f.id, named, teams, sum(f.id in x.edges for x in server.funcs)])
    return dict(keys=[[k, sorted(set(v))] for k, v in sorted(keys.items())], facts=facts, rules=rules, screens=screens, entries=entries, checks=checks, team_roles=team_roles)


def manifest():
    """What Android lets the app do, and which parts other apps can reach."""
    path = 'mobile-native/app/src/main/AndroidManifest.xml'
    out = []
    text = re.sub(r'<!--.*?-->', lambda m: re.sub(r'[^\n]', ' ', m.group(0)), text_of(path), flags=re.S)
    for m in re.finditer(r'<(uses-permission|permission|activity|activity-alias|service|receiver|provider)\b([^>]*)', text):
        attr = dict(re.findall(r'android:(\w+)="([^"]*)"', m.group(2)))
        line = text[:m.start()].count('\n') + 1
        out.append([m.group(1), clean(attr.get('name', ''), 110), attr.get('exported') == 'true', clean(attr.get('permission', ''), 90), path, line])
    return out


# ---------- tests ----------

def test_links(server, names, phone, graph):
    """What each test file reaches: imported modules (also those loaded by path) and the server functions it names."""
    ours = {m.path: m for m in server.py.mods.values() if m.path.startswith(APP) and not is_test(m.path)}
    by_mod, by_base = collections.defaultdict(list), collections.defaultdict(list)
    for p in ours:
        by_base[p.rpartition('/')[2]].append(p)
    for f in server.funcs:
        if f.qual != '<module>':
            by_mod[f.mod.path].append(f)
    out = []
    for path, mod in sorted(server.py.by_path.items()):
        if not is_test(path) or not (path.startswith(('tests/', APP)) or '/tests/' in path):
            continue
        scope = Scope(server.py, mod, '<all>', mod.tree)
        texts, words, mods, funcs = [], {}, {}, {}
        for n in scope.nodes:
            line = getattr(n, 'lineno', 1)
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                if len(n.value) < 400:
                    texts.append((n.value, line))
                    words.setdefault(n.value.rpartition('.')[2], line)
                for m in METHOD.findall(n.value) if n.value.startswith(APP) or APP + '.' in n.value else ():
                    found = server.py.follow(m)
                    if found and found[0].path in ours:
                        mods.setdefault(found[0].path, (line, 'named'))
                        if server.find(m) is not None:
                            funcs.setdefault(server.find(m), (line, 'full name'))
            elif isinstance(n, ast.Attribute):
                words.setdefault(n.attr, line)
                dotted = scope.canon(n) or ''
                if dotted.startswith(APP) and server.find(dotted) is not None:
                    funcs.setdefault(server.find(dotted), (line, 'import'))
            elif isinstance(n, ast.Name):
                words.setdefault(n.id, line)
                dotted = scope.canon(n) or ''
                if dotted.startswith(APP) and server.find(dotted) is not None:
                    funcs.setdefault(server.find(dotted), (line, 'import'))
            elif isinstance(n, (ast.Import, ast.ImportFrom)):
                for dotted in aliases([n], mod.package).values():
                    found = dotted.startswith(APP) and server.py.follow(dotted)
                    if found and found[0].path in ours:
                        mods.setdefault(found[0].path, (line, 'import'))
        source = text_of(path)
        for text, line in texts:  # a module loaded by its path: spec_from_file_location(HR / 'x.py')
            if text.endswith('.py') or re.fullmatch(r'[a-z_]+(?:/[a-z_]+)*', text):
                tail = text if text.endswith('.py') else text + '.py'
                found = [p for p in by_base.get(tail.rpartition('/')[2], ()) if p.endswith('/' + tail) or p == tail]
                near = [p for p in found if all(part in source for part in p.split('/')[1:-1])]
                if text.endswith('.py') or 'spec_from_file_location' in source:
                    for p in near if len(near) == 1 else ():
                        mods.setdefault(p, (line, 'loaded by path'))
        for p in mods:
            for f in by_mod[p]:
                last = f.qual.rpartition('.')[2]
                if f.id not in funcs and last in words:
                    funcs[f.id] = (words[last], 'module loaded and the name used')
        out.append(dict(file=path, kind='live' if path.endswith('integration_tests.py') else 'python', mods=mods, funcs=funcs, words=words))
    for path, k in sorted(phone.files.items()):
        if '/src/test/' in path:
            out.append(dict(file=path, kind='kotlin', mods={p: (line, how) for p, (line, how) in graph[path].items()}, funcs={}, words={}))
    return out


def kotlin_graph(phone):
    """file -> {file it uses: (line, how)} through the names of top-level declarations."""
    where = collections.defaultdict(list)
    for path, k in phone.files.items():
        for name, (_, kind, private) in k.decls.items():
            if not private:
                where[name].append((path, k.package, kind))
    out = {}
    for path, k in phone.files.items():
        links = {}
        for name, line in k.names.items():
            for other, package, _ in where.get(name, ()):
                if other == path or phone.files[other].test and not k.test:
                    continue
                if k.imports.get(name) == f'{package}.{name}' or f'{package}.*' in k.imports:
                    how = 'import'
                elif package == k.package:
                    how = 'same package' if name[:1].isupper() else 'same package, a shared name'
                else:
                    continue
                if other not in links or how == 'import' and links[other][1] != 'import':
                    links[other] = (line, how)
        for name, target in k.imports.items():
            for other, package, _ in where.get(target.rpartition('.')[2], ()):
                if f'{package}.{target.rpartition(".")[2]}' == target and other != path:
                    links.setdefault(other, (k.names.get(name, 1), 'import'))
        for m in re.finditer(rb'com\.example\.erp\.(?:\w+\.)*([A-Z]\w*)', k.raw):  # written out in full
            whole = m.group(0).decode()
            for other, package, _ in where.get(m.group(1).decode(), ()):
                if whole == f'{package}.{m.group(1).decode()}' and other != path:
                    links.setdefault(other, (bisect.bisect_left(k.lines, m.start()) + 1, 'import'))
        out[path] = links
    return out


# ---------- everybody else who calls an endpoint ----------

TEXTS = ('.js', '.mjs', '.ts', '.tsx', '.html', '.py', '.json', '.yml', '.yaml', '.sh', '.go', '.conf', '.example', '.ps1', '.txt', '.md', '.service', '.timer', '.xml', '.toml')


COMPUTED = re.compile(r'''/api/method/(?:\$\{|["'`]\s*\+)|\bmethod:\s*(?:`[^`]*\$\{|[A-Za-z_]\w*\s*[+}]|[A-Z_]{3,}\b)|frappe\.x?call\((?:method|m|name|[A-Z]\w*)\b''')


def other_callers(names, ends, dynamic):
    """endpoint -> [[file, line, how, kind]] outside the native app: full name in the text, or the module's name in the file and
    the function's name beside it (weaker, marked)."""
    out = collections.defaultdict(list)
    paths = {e['path']: e for e in ends}
    modules = collections.defaultdict(dict)
    for e in ends:
        modules[e['path'].rpartition('.')[0]][e['path'].rpartition('.')[2]] = e
    prefix = re.compile(APP + r'(?:\.\w+)+')
    read = 0
    for name in names:
        if not name.endswith(TEXTS) or name.startswith('mobile-native/') or name.endswith('package-lock.json'):
            continue
        text = text_of(name) if (ROOT / name).stat().st_size < 3_000_000 else ''
        read += 1
        if name.endswith(('.js', '.ts', '.tsx', '.html')) and name.startswith((APP, 'mobile/src/')) and '__tests__' not in name:
            for i, t in enumerate(text.splitlines(), 1):
                m = COMPUTED.search(t)
                if m:
                    dynamic.append(dict(cat='page_call_computed', file=name, line=i, fn='', expr=clean(t[max(0, m.start() - 10):m.end() + 60], 110),
                                        why='the page puts the name of the call together at run time; names standing in the same file are matched to the module it names'))
        if APP not in text:
            continue
        kind = ('test' if is_test(name) else 'doc' if name.endswith('.md') or name.startswith('docs/') else 'old app' if name.startswith('mobile/')
                else 'server' if name.startswith(APP) and name.endswith('.py') else 'desk page' if name.startswith(APP) else name.split('/')[0])
        named = {}
        for i, t in enumerate(text.splitlines(), 1):
            for m in prefix.finditer(t):
                if m.group(0) in paths:
                    e = paths[m.group(0)]
                    if not (name == e['file'] and i == e['line']) and (m.group(0), name) not in named:
                        named[m.group(0), name] = (i, 'full name')
                elif m.group(0) in modules and not name.endswith('.md') and not name.endswith('.py'):
                    if t[m.end():m.end() + 1] == '.' or re.search(r'(?:API|BASE|PREFIX|method)', t):
                        for j, u in enumerate(text.splitlines(), 1):
                            for last, e in modules[m.group(0)].items():
                                if re.search(rf'["\'`.}}]{last}\b', u):
                                    named.setdefault((e['path'], name), (j, 'the module named in this file and the name used'))
        for (path, _), (line, how) in named.items():
            out[path].append([name, line, how, kind])
    return out, read


# ---------- the atlas ----------

BLIND = [
    'What runs only on a site: Server Scripts, Client Scripts, Workflows, Custom Fields, property setters and role permissions changed in the Desk, and the private site config (only its key names are here).',
    'Frappe\'s own automatic work: a DocType controller\'s validate / on_update is tied to its DocType by its file, not by each save; REST document routes (/api/resource) reach every DocType by its permissions.',
    'Guards are found by the name of the function reached, within three calls. Reached is not proof that every path passes it; the call\'s place is given.',
    'A function counts as reached when its name is used in the caller, also in a branch that never runs. Reading DocTypes of a call can therefore be more than one request touches.',
    'Kotlin is followed between files by the names of its top-level declarations, not by the compiler: a call through an interface leads to the interface, not to the class behind it. Links by a shared name are marked.',
    'A test link says a test names the function or loads its module; not that the test checks the behaviour (no coverage run).',
    'Other repositories, other apps and people calling an endpoint are not visible.',
    'Anything listed under Not resolved.']


def build():
    dynamic, names = [], tracked()
    sys.path.insert(0, str(ROOT))
    spec = importlib.import_module('tests.test_module_manifest')  # its own matcher, not a second one
    spec.pattern = functools.lru_cache(None)(spec.pattern)  # the same patterns for 2,500 files
    contract_ = importlib.import_module(APP + '.custom_hr.contract')
    modules = json.loads(text_of('modules.json'))['modules']
    py = Python([n for n in names if n.endswith('.py')])
    server = Server(py, dynamic)
    phone = Phone([n for n in names if n.startswith('mobile-native/')], dynamic)
    ends, send, contract = endpoints(server, dynamic)
    assert tuple(contract) == tuple(contract_.MODULES)
    types_ = doctypes(set(names))
    roles, role_uses = role_links(server, types_, phone, names)
    flags = switches(server)
    hooks = hook_links(server, [f['name'] for f in flags], dynamic)
    config = config_keys(server, dynamic)
    settings = [dict(s, page=page, file=path) for page, path in (('Phone App Settings', APP + '/custom_hr/app_settings.py'), ('Field Face Settings', APP + '/custom_hr/face_settings.py'))
                for s in settings_of(server, path)]
    who = matrix(server, phone, types_, set(roles) - AMBIGUOUS)
    graph = kotlin_graph(phone)
    tests = test_links(server, names, phone, graph)
    uses = list(phone.endpoint_uses())
    storage = phone.storage()
    others, texts_read = other_callers(names, ends, dynamic)
    words = word_places(phone, server, {s['key'] for s in settings if '(' not in s['key']} | {k for k, _ in who['keys']})

    index, files = {}, []

    def at(path):
        if path not in index:
            index[path] = len(files)
            files.append(path)
        return index[path]

    # endpoint links
    by_path = {e['path']: e for e in ends}
    app = collections.defaultdict(list)
    for u in uses:
        app[u['method']].append(u)
    routes = []
    outbox = next(k for p, k in phone.files.items() if p.endswith('/core/Outbox.kt'))
    for link in outbox.calls:
        n = link[0]
        if outbox.callee(n) == 'Route' and len(outbox.arguments(n)) == 6:
            a = [v for _, v in outbox.arguments(n)]
            routes.append([outbox.text(a[0]).strip('"'), phone.value(outbox, link, a[1])[0], outbox.text(a[2]).strip('"').replace('null', ''),
                           outbox.text(a[3]).rpartition('.')[2], outbox.text(a[4]) == 'true', at(outbox.path), outbox.line(n)])
    kept = {u['method']: [at(u['file']), u['line']] for u in uses if u['file'].endswith('/core/OfflineCopies.kt') and u['fn'] == 'KEPT'}
    test_of = collections.defaultdict(list)
    for i, t in enumerate(tests):
        for fid, (line, how) in t['funcs'].items():
            test_of[fid].append([i, line, how])
    lasts = collections.Counter(e['path'].rpartition('.')[2] for e in ends)
    inner = collections.defaultdict(list)
    for f in server.funcs:
        for to, (line, how) in f.edges.items():
            if f.id != to:
                inner[to].append((f, line, how))
    hooked = collections.defaultdict(list)
    for h in hooks:
        if h['fid'] is not None:
            hooked[h['fid']].append(h)

    sources = [text_of(t['file']) if t['kind'] != 'kotlin' else '' for t in tests]
    source_words = [set(re.findall(r'\w+', source)) for source in sources]

    def same_name(last):
        """Tests that only hold the same word: a source check ('def x' looked for in the file's text) or a shared name."""
        found = []
        if lasts[last] <= 1 and len(last) > 4:
            for i, source in enumerate(sources):
                if last in source_words[i]:
                    m = re.search(rf'\bdef {last}\b', source) or re.search(rf'\b{last}\b', source)
                    found.append([i, source[:m.start()].count('\n') + 1, 'reads its source text' if m.group(0).startswith('def ') and '    def ' + last not in source else 'only the same name'])
        return found

    def app_rows(method, test):
        return [[at(u['file']), u['line'], (u['owner'] + '.' if u['owner'] else '') + u['fn'], u['kind'], u['callee'], at(u['at'][0]), u['at'][1],
                 'literal' if u['literal'] else 'constant followed']
                for u in app.get(method, ()) if phone.files[u['file']].test == test and u['kind'] != 'defined']

    rows = []
    for e in ends:
        last = e['path'].rpartition('.')[2]
        real = app_rows(e['path'], False)
        named = sorted(test_of.get(e['fid'], ()))
        weak = [] if named else same_name(last)
        kt_tests = sorted({at(u['file']) for u in app.get(e['path'], ()) if '/src/test/' in u['file']})
        inside = [[at(f.mod.path), line, f.qual, how] for f, line, how in inner.get(e['fid'], ()) if not e['made']]
        by_hook = [[at(h['file']), h['line'], h['hook'], h['on']] for h in hooked.get(e['fid'], ())]
        outside = [[at(n), line, how, kind] for n, line, how, kind in others.get(e['path'], ())]
        rows.append(dict(path=e['path'], fid=e['fid'], at=[at(e['file']), e['line']], methods=e['methods'], guest=e['guest'], send=e['send'], contract=e['contract'], made=e['made'],
                         **({'replaces': e['replaces']} if e.get('replaces') else {}),
                         limits=e['limits'], guards=[[k, n, s, at(p), line] for k, n, s, p, line in e['guards']], ignores=[[s, at(p), line] for s, p, line in e['ignores']],
                         uses=[[d, op, s, at(p), line, how + (' (in a background job)' if job else '')] for d, op, s, p, line, how, job in e['uses']],
                         app=real, preview=app_rows(e['path'], True) and [r for r in app_rows(e['path'], True) if '/src/test/' not in files[r[0]]],
                         others=outside, inside=inside, hooks=by_hook, tests=named, weak_tests=weak, kotlin_tests=kt_tests,
                         outbox=[r for r in routes if r[1] == e['path']], kept=kept.get(e['path'], [])))

    called_real = {m: app_rows(m, False) for m in app}
    missing = [[m, r] for m, r in sorted(called_real.items()) if r and m.startswith(APP) and m not in by_path]
    foreign = [[m, r] for m, r in sorted(called_real.items()) if r and m.startswith(FOREIGN)]
    get_only = [[e['path'], e['methods'], r[0], r[1], r[4]] for e in rows for r in e['app'] if 'GET' not in e['methods'] and re.search(r'(?:^|\.)(?:reader\.call|read|fetch)$', r[4]) and r[4] != 'read']

    def run(t):
        path = t['file']
        if t['kind'] == 'python':
            return f'python -m pytest {path} -q'
        if t['kind'] == 'live':
            return f'(on a test site only) {path}'
        part, _, rest = path.removeprefix('mobile-native/').partition('/src/test/')
        return f'gradle :{part}:{"test" if part == "core" else "testDebugUnitTest"} --tests "{phone.files[path].package}.{rest.rpartition("/")[2][:-3]}"'

    owner = {}
    for n in names:
        for m in modules:
            if spec.matches(n, m['paths']) and not spec.matches(n, m.get('exclude', [])):
                owner[n] = m['id']
    for path, how in [(p, 'package') for p in phone.files]:
        at(path)
    for f in server.funcs:
        at(f.mod.path)
    dynamic.sort(key=lambda d: (d['cat'], d['file'], d['line'], d['expr']))
    test_side = lambda d: bool(d.get('test')) or is_test(d['file'])  # noqa: E731
    whitelist = sum(not e['made'] for e in rows)
    kinds = collections.Counter(n.rpartition('.')[2] for n in names)
    edges = lambda f: [[to, line, {'name': 0, 'job': 1, 'by name': 2}.get(how, 3)] for to, (line, how) in sorted(f.edges.items())]  # noqa: E731
    records = [[f.id, d, op, line, how, call] for f in server.funcs for d, op, line, how, call in sorted(set(f.records))]
    mine = {d['name'] for d in types_}
    atlas = dict(
        meta={},
        files=files,
        modules=[dict(id=m['id'], title=m['title'], depends=m['depends_on'], tests=[at(t) if (ROOT / t).is_file() else t for t in m['tests']], files=sum(o == m['id'] for o in owner.values())) for m in modules],
        file_module={},
        endpoints=rows,
        functions=[[at(f.mod.path), f.line, f.qual, edges(f)] for f in server.funcs],
        records=records,
        doctypes=[dict(d, file=at(d['file']), controller=at(d['controller']) if d['controller'] else None) for d in types_],
        doctypes_of_others=sorted({r[1] for r in records} - mine),
        hooks=[[h['hook'], h['on'], h['target'], h['fid'], at(h['file']), h['line'], h['when']] for h in hooks],
        storage=[[s, k, op, at(p), line, fn, how] for s, k, op, p, line, fn, how in storage],
        outbox=routes,
        roles_not_counted_in_code=sorted(AMBIGUOUS & set(roles)),
        roles={r: [[at(p), line, fn, how] for p, line, fn, how in role_uses[r]] for r in roles},
        matrix=dict(keys=[[k, [[at(p), line, level] for p, line, level in v], [[at(p), i] for p, i in words.get(k, ()) if p.endswith('.kt')][:12]] for k, v in who['keys']],
                    facts=[[n, k, at(p), i] for n, k, p, i in who['facts']], rules=[[n, u, at(p), i, [[at(q), j] for q, j in c]] for n, u, p, i, c in who['rules']],
                    screens=[[s, c, at(p), i] for s, c, p, i in who['screens']], entries=[[*e[:8], at(e[8]), e[9]] for e in who['entries']], checks=who['checks'], team_roles=who['team_roles']),
        settings=[dict(key=s['key'], page=s['page'], label=clean(s.get('label') or ''), kind=s.get('kind') or 'number', default=clean(s.get('default')), low=s.get('low'), high=s.get('high'),
                       owner_only=bool(s.get('owner_only')), phone=s.get('phone') is not False, at=[at(s['file']), s['line']],
                       uses=[[at(p), i] for p, i in words.get(s['key'], ()) if (p, i) != (s['file'], s['line'])]) for s in settings],
        switches=[dict(f, file=at(f['file']), fragment=at(f['fragment']) if (ROOT / f['fragment']).is_file() else f['fragment'], uses=[[at(p), i, q] for p, i, q in f['uses']]) for f in flags],
        config={k: [[at(p), i, q] for p, i, q in v] for k, v in config.items()},
        build_fields=[[m.group(1), at('mobile-native/app/build.gradle.kts'), i] for i, t in enumerate(text_of('mobile-native/app/build.gradle.kts').splitlines(), 1) for m in [re.search(r'buildConfigField\("\w+", "(\w+)"', t)] if m],
        manifest=[[*m[:4], at(m[4]), m[5]] for m in manifest()],
        kotlin=[[at(p), k.test, [[at(o), line, {'import': 0, 'same package': 1}.get(how, 2)] for o, (line, how) in sorted(graph[p].items())]] for p, k in sorted(phone.files.items())],
        tests=[[at(t['file']), t['kind'], run(t), [[at(p), line, how] for p, (line, how) in sorted(t['mods'].items())], [[fid, line, how] for fid, (line, how) in sorted(t['funcs'].items())]] for t in tests],
        parity=dict(missing=missing, foreign=foreign, reads_without_get=get_only,
                    unused=[e['path'] for e in rows if not e['app']]),
        dynamic=[[d['cat'], at(d['file']), d['line'], d['fn'], d['expr'], d['why'], d.get('found') or [], test_side(d)] for d in dynamic])
    atlas['file_module'] = {str(i): owner[p] for i, p in enumerate(files) if p in owner}
    commit, date = git('log', '-1', '--first-parent', '-m', '--no-patch', '--format=%H %cI').split()
    dyn_app = [d for d in dynamic if not test_side(d)]
    atlas['meta'] = dict(
        what='Generated by tools/build_code_atlas.py from the tracked files of one checkout; do not edit.', commit=commit, date=date, made_from=when(date),
        changed_since=bool(git('status', '--porcelain', '--untracked-files=no').strip()), contract_fingerprint=contract_.FINGERPRINT, cannot_see=BLIND,
        counts=dict(
            files_tracked=len(names), files_read=dict(python=len(py.mods), kotlin=len(phone.files), doctype_json=len(types_), other_text=texts_read - kinds['py']),
            endpoints=len(rows), endpoints_with_decorator=whitelist, endpoints_made_in_a_loop=len(rows) - whitelist, endpoints_guest=sum(e['guest'] for e in rows), endpoints_send_token=sum(e['send'] for e in rows),
            endpoints_named_by_app=sum(bool(e['app']) for e in rows), app_methods_named=sum(bool(r) for r in called_real.values()), app_methods_of_others=len(foreign), app_methods_missing_on_server=len(missing),
            endpoints_not_named_by_app=len(atlas['parity']['unused']),
            functions=len(server.funcs), function_links=sum(len(f.edges) for f in server.funcs), record_uses=len(records), doctypes=len(types_), doctypes_of_others=len(atlas['doctypes_of_others']),
            permission_rows=sum(len(d['perms']) for d in types_), roles=len(roles), role_uses=sum(map(len, role_uses.values())), role_uses_outside_access=sum(p != CENTRAL_ROLES for r in role_uses.values() for p, *_ in r),
            hooks=len(hooks), settings=len(settings), switches=len(flags), config_keys=len(config), start_answer_keys=len(who['keys']),
            storage_keys=len({(s, k) for s, k, *_ in storage}), storage_uses=len(storage), outbox_routes=len(routes), kept_copies=len(kept),
            tests_python=sum(t['kind'] == 'python' for t in tests), tests_kotlin=sum(t['kind'] == 'kotlin' for t in tests), tests_live=sum(t['kind'] == 'live' for t in tests),
            dynamic_unresolved=len(dyn_app), dynamic_unresolved_in_tests=len(dynamic) - len(dyn_app), dynamic_by_kind=dict(sorted(collections.Counter(d['cat'] for d in dyn_app).items()))))
    return atlas


def dumps(atlas):
    """Compact, and one entry a line, so a change of the code shows as a small change here."""
    line = lambda v: json.dumps(v, ensure_ascii=False, separators=(',', ':'))  # noqa: E731
    parts = []
    for key, value in atlas.items():
        if key != 'meta' and isinstance(value, list) and value:
            text = '[\n' + ',\n'.join(line(v) for v in value) + '\n]'
        elif key != 'meta' and isinstance(value, dict) and value:
            text = '{\n' + ',\n'.join(f'{line(k)}:{line(v)}' for k, v in value.items()) + '\n}'
        else:
            text = json.dumps(value, ensure_ascii=False, indent=1) if key == 'meta' else line(value)
        parts.append(f'{line(key)}:{text}')
    return '{\n' + ',\n'.join(parts) + '\n}\n'


def private(atlas):
    """Places in the atlas that look like an address, a local path or a key; the run stops on one."""
    out, todo = [], [(atlas, '')]
    while todo:
        value, way = todo.pop()
        if isinstance(value, str) and PRIVATE.search(value):
            out.append(way)
        elif isinstance(value, dict):
            todo += [(v, f'{way}/{k}') for k, v in value.items()] + [(k, f'{way}/(key)') for k in value]
        elif isinstance(value, list):
            todo += [(v, f'{way}/{i}') for i, v in enumerate(value)]
    return [w for w in out if w != '/meta/commit']


def page(text):
    data = text.replace('<', '\\u003c')
    return PAGE.replace('/*DATA*/', data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    parser.add_argument('--check', action='store_true', help='fail when the two files are not what this checkout gives')
    parser.add_argument('--self-check', action='store_true', help='assert a handful of known facts; writes nothing')
    args = parser.parse_args(argv)
    sys.dont_write_bytecode = True
    started = time.perf_counter()
    atlas = build()
    found = private(atlas)
    if found:
        print('Not written: text that looks like an address, a local path or a key at', *found[:20], sep='\n  ')
        return 1
    if args.self_check:
        self_check(atlas)
        print('self-check: ok')
        return 0
    text = dumps(atlas)
    outputs = {'atlas.json': text, 'CODE_ATLAS.html': page(text)}
    if args.check:
        old = OUT / 'atlas.json'
        same = old.is_file() and {k: v for k, v in json.loads(old.read_text(encoding='utf-8')).items() if k != 'meta'} == {k: v for k, v in json.loads(text).items() if k != 'meta'}
        print('code atlas: current' if same else 'code atlas: out of date; run tools/build_code_atlas.py')
        return 0 if same else 1
    OUT.mkdir(parents=True, exist_ok=True)
    for name, value in outputs.items():
        (OUT / name).write_text(value, encoding='utf-8', newline='\n')
    print(json.dumps(atlas['meta']['counts'], indent=1))
    print(f'written: {", ".join(f"{OUTPUTS}{n} ({len(v.encode()) // 1024} KB)" for n, v in outputs.items())} in {time.perf_counter() - started:.1f} s')
    return 0


def self_check(atlas):
    """Facts read by hand in the source; when one of them changes in the code on purpose, change it here too."""
    assert (when('2026-12-05T09:07:28+05:30'), when('2026-12-25T08:19:28Z')) == ('5 December 2026, 09:07 (+05:30)', '25 December 2026, 08:19 (+00:00)')
    ends = {e['path']: e for e in atlas['endpoints']}
    start, check_in = ends[APP + '.custom_hr.api.bootstrap'], ends[APP + '.custom_hr.api.self_check_in']
    assert start['methods'] == ['GET', 'POST'] and not start['guest'] and start['app'], start
    assert check_in['send'] and check_in['outbox'] and any(u[0] == 'Field Attendance Entry' and u[1] == CREATE for u in check_in['uses']), check_in['uses']
    assert {e['path'] for e in atlas['endpoints'] if e['send']} >= {APP + '.team_tasks.api.add'} and not [m for m, rows in atlas['parity']['missing'] if any(r[3] == 'call' for r in rows)], 'the app calls something the server does not answer'
    perms = {d['name']: d['perms'] for d in atlas['doctypes']}
    assert any(p[0] == 'System Manager' for p in perms['Phone App Settings'])
    assert {'Supervisor', 'Verifier', 'Approver'} <= set(atlas['matrix']['team_roles'])
    assert {'granted', 'manager', 'hr'} <= {k[0] for k in atlas['matrix']['keys']}
    assert {s[0] for s in atlas['storage']} >= {'Safe: safe', 'SendSafe: send', 'SharedPreferences: account'}
    assert atlas['dynamic'] and all(d[1] < len(atlas['files']) and d[2] for d in atlas['dynamic'])


PAGE = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>Code atlas</title>
<style>
:root{color-scheme:light dark;--bg:#fff;--fg:#17202a;--dim:#4a5763;--line:#c6ced6;--soft:#f2f5f8;--link:#0b4f9e;--bad:#9c1c13;--warn:#7a4a00;--ok:#14602f}
@media(prefers-color-scheme:dark){:root{--bg:#12171c;--fg:#e9eef3;--dim:#aeb9c4;--line:#3b4752;--soft:#1b232a;--link:#8fc1ff;--bad:#ff9d94;--warn:#f2c66d;--ok:#8edba6}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,"Segoe UI",sans-serif}
header{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 20px 0;z-index:2}
h1{font-size:18px;margin:0 0 2px}h2{font-size:19px;margin:22px 0 6px}h3{font-size:16px;margin:18px 0 4px}
header small,.dim{color:var(--dim)}
nav{display:flex;flex-wrap:wrap;gap:2px;margin-top:8px}
nav a{padding:8px 12px;color:var(--fg);text-decoration:none;border-bottom:3px solid transparent}
nav a[aria-current]{border-color:var(--link);font-weight:600}
main{max-width:1280px;padding:8px 20px 60px}
a{color:var(--link)}
input,select{font:inherit;color:inherit;background:var(--bg);border:1px solid var(--dim);border-radius:6px;padding:9px 11px}
input[type=search]{width:min(640px,100%)}
.wrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;margin:6px 0 12px}
th,td{text-align:left;vertical-align:top;padding:5px 10px 5px 0;border-bottom:1px solid var(--line)}
th{font-size:13px;color:var(--dim);font-weight:600}
code{font:13px/1.45 ui-monospace,Consolas,monospace;overflow-wrap:anywhere}
.n{font-variant-numeric:tabular-nums;text-align:right;padding-right:18px}
.bad{color:var(--bad)}.warn{color:var(--warn)}.ok{color:var(--ok)}
textarea{width:100%;font:13px/1.45 ui-monospace,Consolas,monospace;color:inherit;background:var(--soft);border:1px solid var(--line);border-radius:6px;padding:10px}
details{margin:6px 0}summary{cursor:pointer;padding:4px 0}
button{font:inherit;color:inherit;background:var(--soft);border:1px solid var(--dim);border-radius:6px;padding:7px 12px;cursor:pointer}
:focus-visible{outline:3px solid var(--link);outline-offset:2px}
</style>
</head>
<body>
<header><h1>Code atlas</h1><small id="from"></small><nav id="nav"></nav></header>
<main id="main"></main>
<script type="application/json" id="data">/*DATA*/</script>
<script>
'use strict';
const A = JSON.parse(document.getElementById('data').textContent), M = A.meta, main = document.getElementById('main');
const APP = 'erpnext_drive_integrations.';
const esc = v => String(v ?? '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
const go = (kind, id, text) => `<a href="#x/${kind}/${encodeURIComponent(id)}">${esc(text ?? id)}</a>`;
const short = f => f.replace('/src/main/kotlin/com/example/erp/', '/.../').replace('/src/test/kotlin/com/example/erp/', '/test/.../');
const at = (file, line) => `<a href="#x/file/${encodeURIComponent(A.files[file])}" title="${esc(A.files[file])}"><code>${esc(short(A.files[file]))}${line ? ':' + line : ''}</code></a>`;
const ends = new Map(A.endpoints.map(e => [e.path, e])), endOf = new Map(A.endpoints.map(e => [e.fid, e]));
const end = p => go('endpoint', p, p.replace(APP, ''));
const callers = A.functions.map(() => []);
A.functions.forEach((f, i) => f[3].forEach(([to, line, how]) => callers[to].push([i, line, how])));
const fnName = i => A.files[A.functions[i][0]].replace('erpnext_drive_integrations/', '') + ' ' + A.functions[i][2];
const HOW = ['named in the code', 'in a background job', 'by its name in a text', 'made in a loop'];

// A table that shows its first rows and the rest on demand.
let held = [];
function table(head, rows, first = 40) {
  if (!rows.length) return '<p class="dim">None found.</p>';
  const draw = list => list.map(r => '<tr>' + r.map(c => `<td${typeof c === 'number' ? ' class="n"' : ''}>${c ?? ''}</td>`).join('') + '</tr>').join('');
  const id = held.push(rows.slice(first)) - 1;
  return `<div class="wrap"><table><thead><tr>${head.map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${draw(rows.slice(0, first))}</tbody></table></div>` +
    (rows.length > first ? `<button data-more="${id}">Show ${rows.length - first} more</button>` : '');
}
document.addEventListener('click', e => {
  const b = e.target.closest('[data-more]');
  if (!b) return;
  const rows = held[b.dataset.more];
  b.previousElementSibling.querySelector('tbody').insertAdjacentHTML('beforeend', rows.map(r => '<tr>' + r.map(c => `<td${typeof c === 'number' ? ' class="n"' : ''}>${c ?? ''}</td>`).join('') + '</tr>').join(''));
  b.remove();
});

const flagsOf = e => [e.guest ? '<span class="warn">without sign-in</span>' : '', e.send ? 'send-only token' : '', e.contract ? 'in contract.py' : '', e.made ? 'made in a loop' : ''].filter(Boolean).join(', ');
const endRow = e => [end(e.path), e.methods.length === 4 ? 'any' : e.methods.join(' '), flagsOf(e), at(...e.at)];
const END = ['Endpoint', 'Methods', 'Marks', 'Where'];

// Everything that reaches one of these server functions: id -> [steps, next one on the way, line, how].
function up(start) {
  const seen = new Map([...start].map(i => [i, [0, null, 0, 0]])), todo = [...start];
  for (let k = 0; k < todo.length; k++) for (const [from, line, how] of callers[todo[k]])
    if (!seen.has(from) && A.functions[from][2] !== '<module>') { seen.set(from, [seen.get(todo[k])[0] + 1, todo[k], line, how]); todo.push(from); }
  return seen;
}
const hooksOf = new Map();
A.hooks.forEach(h => { if (h[3] !== null) hooksOf.set(h[3], [...(hooksOf.get(h[3]) || []), h]); });
const kt = new Map(A.kotlin.map(k => [k[0], k])), ktUp = new Map();
A.kotlin.forEach(([f, , links]) => links.forEach(([to, line, how]) => ktUp.set(to, [...(ktUp.get(to) || []), [f, line, how]])));
const testByFile = new Map(A.tests.map((t, i) => [t[0], i]));
const moduleOf = new Map(A.modules.map(m => [m.id, m]));

function commands(strong, further, files, loads = new Set()) {
  const own = new Set(files.map(f => A.file_module[f]).filter(Boolean));
  const listed = new Set([...own].flatMap(m => moduleOf.get(m).tests).filter(t => testByFile.has(t)).map(t => testByFile.get(t)));
  const lines = set => [...set].sort((a, b) => a - b).map(i => A.tests[i][2]);
  const load = new Set([...loads].filter(i => !strong.has(i))), far = new Set([...further].filter(i => !strong.has(i) && !load.has(i))), rest = new Set([...listed].filter(i => !strong.has(i) && !load.has(i) && !far.has(i)));
  const box = (title, set, open) => `<details ${open ? 'open' : ''}><summary>${title}: ${set.size}</summary>${set.size ? `<textarea readonly rows="${Math.min(12, set.size + 1)}">${esc(lines(set).join('\n'))}</textarea>` : ''}</details>`;
  return '<h3>Tests to run</h3><p class="dim">Python: from the top folder, one file at a time (each puts its own stand-in frappe in place). Kotlin: from mobile-native.</p>' +
    box('Name it', strong, true) + (load.size ? box('Load its file', load, true) : '') + box('Name an endpoint, a function or a file it reaches', far, strong.size + load.size === 0) + box('Others that modules.json lists for ' + (own.size ? [...own].map(esc).join(', ') : 'its module'), rest, false);
}

// What depends on a set of server functions.
function serverBlast(start, files) {
  files = [...new Set([...files, ...[...start].map(i => A.functions[i][0])])];
  const seen = up(start), hit = [], strong = new Set(), loads = new Set(), further = new Set(), hooks = [];
  for (const [i, [steps, via]] of seen) {
    if (endOf.has(i)) hit.push([endOf.get(i), steps, via]);
    for (const h of hooksOf.get(i) || []) hooks.push([h, steps]);
  }
  A.tests.forEach((t, n) => { if (t[4].some(f => start.has(f[0]))) strong.add(n); else if (t[3].some(m => files.includes(m[0]) && m[2] !== 'named')) loads.add(n); if (t[4].some(f => seen.get(f[0])?.[0] === 1)) further.add(n); });
  hit.sort((a, b) => a[1] - b[1] || (a[0].path < b[0].path ? -1 : 1));
  hit.forEach(([e]) => { e.tests.forEach(t => further.add(t[0])); e.kotlin_tests.forEach(f => testByFile.has(f) && further.add(testByFile.get(f))); });
  const app = new Map();
  hit.forEach(([e, steps]) => e.app.forEach(r => { const k = r[0] + ':' + r[1]; if (!app.has(k)) app.set(k, [at(r[0], r[1]), esc(r[2]), end(e.path), steps]); }));
  const near = [...seen].filter(([, v]) => v[0] === 1);
  return `<h3>Functions that use it directly (${near.length})</h3>` + table(['Function', 'Where it is used', 'How'], near.map(([i, v]) => [go('function', i, fnName(i)), at(A.functions[i][0], v[2]), HOW[v[3]]]), 15) +
    `<h3>Endpoints that reach it (${hit.length})</h3>` + table(['Endpoint', 'Steps', 'Marks', 'Through'], hit.map(([e, s, via]) => [end(e.path), s, flagsOf(e), via === null ? 'is it' : go('function', via, fnName(via))]), 20) +
    `<h3>Hooks and timed jobs that reach it (${hooks.length})</h3>` + table(['Hook', 'On', 'Function', 'Steps', 'Where', 'When'], hooks.map(([h, s]) => [esc(h[0]), esc(h[1]), go('function', h[3], h[2].replace(APP, '')), s, at(h[4], h[5]), esc(h[6])]), 15) +
    `<h3>Places in the phone app behind these endpoints (${app.size})</h3>` + table(['Place', 'In', 'Endpoint', 'Steps'], [...app.values()], 20) + commands(strong, further, files, loads);
}
function kotlinBlast(files) {
  const start = new Set(files), direct = new Map(), all = new Set(files), todo = [...files];
  files.forEach(f => (ktUp.get(f) || []).forEach(l => { if (!start.has(l[0]) && !direct.has(l[0])) direct.set(l[0], l); }));
  while (todo.length) for (const [f] of ktUp.get(todo.pop()) || []) if (!all.has(f) && !testByFile.has(f)) { all.add(f); todo.push(f); }
  const strong = new Set([...direct.keys()].filter(f => testByFile.has(f)).map(f => testByFile.get(f))), further = new Set();
  [...direct.keys()].forEach(f => (ktUp.get(f) || []).forEach(l => testByFile.has(l[0]) && further.add(testByFile.get(l[0]))));
  const real = [...direct.values()].filter(l => !testByFile.has(l[0]));
  return `<h3>App files that use it directly (${real.length})</h3>` + table(['File', 'How'], real.map(l => [at(l[0], l[1]) + (kt.get(l[0])[1] ? ' <span class="dim">test builds only</span>' : ''), ['imported', 'same package', 'same package, only a shared name'][l[2]]]), 20) +
    `<p class="dim">${all.size - files.length} app files reach it in any number of steps.</p>` + commands(strong, further, files);
}

const KINDS = {
  endpoint(id) {
    const e = ends.get(id); if (!e) return null;
    return `<p>${e.methods.length === 4 ? 'Any method' : e.methods.join(', ')}. ${flagsOf(e)} ${at(...e.at)} ${e.replaces ? '<br>Stands in for <code>' + esc(e.replaces) + '</code>' : ''}</p>` +
      (e.limits.length ? `<p>Limits: ${e.limits.map(l => `<code>${esc(l[0])}</code> ${at(e.at[0], l[1])}`).join('; ')}</p>` : '') +
      `<h3>Phone app (${e.app.length})</h3>` + table(['Place', 'In', 'Use', 'Name defined at', 'Link'], e.app.map(r => [at(r[0], r[1]), esc(r[2]), esc(r[3] === 'call' ? 'handed to ' + r[4] : r[3] === 'listed' ? 'in a list or compared' + (r[4] ? ' (' + r[4] + ')' : '') : 'kept or returned'), at(r[5], r[6]), esc(r[7])])) +
      (e.outbox.length ? '<h3>Without signal (the app\'s outbox table)</h3>' + table(['Row', 'Action', 'Class', 'Switched on', 'Where'], e.outbox.map(r => [esc(r[0]), esc(r[2]), {QUEUE: 'kept and sent later', NEVER: 'never kept', ASK: 'asked first'}[r[3]] || esc(r[3]), r[4] ? 'yes' : 'no', at(r[5], r[6])])) : '') +
      (e.kept.length ? `<p>Its answer is kept on the phone for reading without signal (store <code>safe-copies</code>): ${at(...e.kept)}</p>` : '') +
      `<h3>Guards within three calls (${e.guards.length})</h3>` + table(['Checks', 'By', 'Steps', 'Asked at'], e.guards.map(g => [esc(g[0]), `<code>${esc(g[1])}</code>`, g[2], at(g[3], g[4])])) +
      (e.ignores.length ? `<p>Uses <code>ignore_permissions</code> at ${e.ignores.map(i => at(i[1], i[2]) + (i[0] ? ` (${i[0]} steps)` : '')).join(', ')}</p>` : '') +
      `<h3>Records (${e.uses.length})</h3>` + table(['DocType', 'Does', 'Steps', 'Where', 'Link'], [...e.uses].sort((a, b) => a[2] - b[2]).map(u => [go('doctype', u[0]), esc(u[1]), u[2], at(u[3], u[4]), esc(u[5])]), 25) +
      `<h3>Other callers (${e.others.length + e.inside.length + e.hooks.length})</h3>` + table(['Who', 'Where', 'Link'], [...e.others.map(o => [esc(o[3]), at(o[0], o[1]), esc(o[2])]), ...e.inside.map(o => ['server function ' + esc(o[2]), at(o[0], o[1]), esc(o[3])]), ...e.hooks.map(o => ['hook ' + esc(o[2]), at(o[0], o[1]), esc(o[3])])]) +
      `<h3>Tests that name it (${e.tests.length})</h3>` + table(['Test', 'Link'], [...e.tests, ...e.weak_tests].map(t => [at(A.tests[t[0]][0], t[1]), esc(t[2])])) +
      '<h2>If this changes</h2>' + serverBlast(new Set([e.fid]), []);
  },
  function(id) { const f = A.functions[id]; return f && `<p>${at(f[0], f[1])}</p><h3>It uses (${f[3].length})</h3>` + table(['Function', 'At', 'How'], f[3].map(l => [go('function', l[0], fnName(l[0])), at(f[0], l[1]), HOW[l[2]]]), 15) +
      '<h3>Records it touches</h3>' + table(['DocType', 'Does', 'Where', 'Link'], A.records.filter(r => r[0] === +id).map(r => [go('doctype', r[1]), esc(r[2]), at(f[0], r[3]), esc(r[4])]), 20) + '<h2>If this changes</h2>' + serverBlast(new Set([+id]), []); },
  doctype(id) {
    const d = A.doctypes.find(x => x.name === id), rows = A.records.filter(r => r[1] === id), start = new Set(rows.map(r => r[0]).filter(i => A.functions[i][2] !== '<module>'));
    if (!d && !rows.length) return null;
    const links = A.doctypes.flatMap(x => x.fields.filter(f => ['Link', 'Table', 'Table MultiSelect'].includes(f[1]) && f[2] === id).map(f => [go('doctype', x.name), esc(f[0]), esc(f[1])]));
    return (d ? `<p>${at(d.file, d.line)} ${d.single ? 'One settings page. ' : ''}${d.child ? 'A table inside another record. ' : ''}${d.track ? 'Changes are tracked. ' : 'Changes are not tracked. '}${d.controller !== null ? 'Controller ' + at(d.controller) : ''}</p>` +
      '<h3>Roles</h3>' + table(['Role', 'May', 'Level', 'Where'], d.perms.map(p => [go('role', p[0]), esc(p[1]), p[2], at(d.file, p[3])])) +
      `<details><summary>Fields: ${d.fields.length}</summary>${table(['Field', 'Kind', 'Options', 'Marks'], d.fields.map(f => [`<code>${esc(f[0])}</code>`, esc(f[1]), esc(f[2]), esc(f[3])]), 200)}</details>` : '<p>A DocType of Frappe, ERPNext, HRMS or another app; its definition is not in this repository.</p>') +
      `<h3>Code that touches it (${rows.length})</h3>` + table(['Function', 'Does', 'Where', 'Link'], rows.map(r => [go('function', r[0], fnName(r[0])), esc(r[2]), at(A.functions[r[0]][0], r[3]), esc(r[4])]), 25) +
      `<h3>Fields that point to it (${links.length})</h3>` + table(['DocType', 'Field', 'Kind'], links, 15) +
      '<h3>Hooks on it</h3>' + table(['Hook', 'On', 'Function', 'Where'], A.hooks.filter(h => h[1].split(' / ')[0] === id).map(h => [esc(h[0]), esc(h[1]), h[3] === null ? esc(h[2]) : go('function', h[3], h[2].replace(APP, '')), at(h[4], h[5])]), 15) +
      '<h2>If this changes</h2>' + serverBlast(start, d && d.controller !== null ? [d.controller] : []);
  },
  file(id) {
    const f = A.files.indexOf(id); if (f < 0) return null;
    const own = A.file_module[f], head = `<p>Module: ${own ? esc(own) + ' (' + esc(moduleOf.get(own).title) + ')' : 'a file of the repository itself'}</p>`;
    if (kt.has(f)) return head + '<h3>Endpoints it names</h3>' + table(['Endpoint', 'Place', 'In', 'Use'], A.endpoints.flatMap(e => [...e.app, ...e.preview].filter(r => r[0] === f).map(r => [end(e.path), at(r[0], r[1]), esc(r[2]), esc(r[3] + ' ' + r[4])])), 25) +
      '<h3>Phone storage it uses</h3>' + table(['Store', 'Key', 'Does', 'Where'], A.storage.filter(s => s[3] === f).map(s => [go('storage', s[0] + ' | ' + s[1], s[0]), `<code>${esc(s[1])}</code>`, esc(s[2]), at(s[3], s[4])]), 20) + '<h2>If this changes</h2>' + kotlinBlast([f]);
    const inside = A.functions.map((x, i) => [x, i]).filter(([x]) => x[0] === f), t = testByFile.get(f);
    if (t !== undefined) return head + `<p>A test. Run it: <code>${esc(A.tests[t][2])}</code></p><h3>Files it loads or names</h3>` + table(['File', 'Link'], A.tests[t][3].map(m => [at(m[0]) + ` <span class="dim">line ${m[1]} here</span>`, esc(m[2])])) + '<h3>Functions it names</h3>' + table(['Function', 'Line here', 'Link'], A.tests[t][4].map(m => [go('function', m[0], fnName(m[0])), m[1], esc(m[2])]));
    if (!inside.length) return head + '<p class="dim">Read only for the names standing in it; no functions are followed in this kind of file.</p>';
    return head + `<h3>Functions (${inside.length})</h3>` + table(['Function', 'Line'], inside.map(([x, i]) => [go('function', i, x[2]), x[1]]), 15) + '<h2>If this changes</h2>' + serverBlast(new Set(inside.filter(([x]) => x[2] !== '<module>').map(([, i]) => i)), [f]);
  },
  storage(id) {
    const [s, k] = id.split(' | '), rows = A.storage.filter(r => r[0] === s && r[1] === k); if (!rows.length) return null;
    const files = [...new Set(rows.map(r => r[3]))], near = A.endpoints.filter(e => e.app.some(r => files.includes(r[0]) && r[3] !== 'listed'));
    return table(['Does', 'Where', 'In', 'Link'], rows.map(r => [esc(r[2]), at(r[3], r[4]), esc(r[5]), esc(r[6])])) + `<h3>Endpoints called in the same file (${near.length})</h3><p class="dim">A weak link: only the file is shared.</p>` + table(END, near.map(endRow), 15) + '<h2>If this changes</h2>' + kotlinBlast(files);
  },
  role(id) {
    const uses = A.roles[id]; if (!uses) return null;
    const files = uses.map(u => u[0] + ' ' + u[2]), start = new Set(A.functions.map((f, i) => files.includes(f[0] + ' ' + f[2]) && f[2] !== '<module>' ? i : -1).filter(i => i >= 0));
    return '<h3>Records it may use</h3>' + table(['DocType', 'May', 'Level', 'Where'], A.doctypes.flatMap(d => d.perms.filter(p => p[0] === id).map(p => [go('doctype', d.name), esc(p[1]), p[2], at(d.file, p[3])])), 30) +
      `<h3>Places that name it (${uses.length})</h3>` + table(['Where', 'In', 'Link'], uses.map(u => [at(u[0], u[1]), esc(u[2]), esc(u[3])]), 30) + '<h2>If this changes</h2>' + serverBlast(start, []);
  },
  setting(id) {
    const s = A.settings.find(x => x.key === id); if (!s) return null;
    const server = s.uses.filter(u => !kt.has(u[0])), start = new Set(server.map(u => inner(u[0], u[1])).filter(i => i !== null));
    return `<p>${esc(s.label)}. Page ${go('doctype', s.page)}, default <code>${esc(s.default)}</code>${s.low !== null ? `, from ${esc(s.low)} to ${esc(s.high)}` : ''}. ${s.owner_only ? 'Only the owner changes it. ' : ''}${s.phone ? 'Sent to the phone.' : 'The server\'s own.'} ${at(...s.at)}</p>` +
      `<h3>Places with the same text (${s.uses.length})</h3>` + table(['Where', 'Side'], s.uses.map(u => [at(...u), kt.has(u[0]) ? 'phone' : 'server']), 30) + '<h2>If this changes</h2>' + serverBlast(start, []);
  },
  'switch'(id) { const s = A.switches.find(x => x.name === id); return s && `<p>${esc(s.default)}. Listed ${at(s.file, s.line)}; its hooks: ${typeof s.fragment === 'number' ? at(s.fragment) : esc(s.fragment)}</p><h3>Hooks it brings</h3>` + table(['Hook', 'On', 'Function', 'Where'], A.hooks.filter(h => h[4] === s.fragment).map(h => [esc(h[0]), esc(h[1]), h[3] === null ? esc(h[2]) : go('function', h[3], h[2].replace(APP, '')), at(h[4], h[5])]), 30) + '<h3>Code that asks for it</h3>' + table(['Where', 'In'], s.uses.map(u => [at(u[0], u[1]), esc(u[2])])) + '<h2>If this changes</h2>' + serverBlast(new Set(s.uses.map(u => inner(u[0], u[1])).filter(i => i !== null)), []); },
  config(id) { const uses = A.config[id]; return uses && '<p>A key of the private site config. Its value is never in this repository.</p>' + table(['Where', 'In'], uses.map(u => [at(u[0], u[1]), esc(u[2])])) + '<h2>If this changes</h2>' + serverBlast(new Set(uses.map(u => inner(u[0], u[1])).filter(i => i !== null)), []); },
};
function inner(file, line) { let best = null; A.functions.forEach((f, i) => { if (f[0] === file && f[1] <= line && f[2] !== '<module>' && (best === null || f[1] >= A.functions[best][1])) best = i; }); return best; }

const INDEX = [...A.endpoints.map(e => ['endpoint', e.path, e.path]), ...A.doctypes.map(d => ['doctype', d.name, d.name]), ...A.doctypes_of_others.map(d => ['doctype', d, d]), ...Object.keys(A.roles).map(r => ['role', r, r]),
  ...A.settings.map(s => ['setting', s.key, s.key + ' ' + s.label]), ...A.switches.map(s => ['switch', s.name, s.name]), ...Object.keys(A.config).map(k => ['config', k, k]),
  ...[...new Set(A.storage.map(s => s[0] + ' | ' + s[1]))].map(s => ['storage', s, s]), ...A.files.map(f => ['file', f, f]), ...A.functions.map((f, i) => ['function', i, fnName(i)]).filter(f => !f[2].endsWith('<module>'))].map(r => [...r, r[2].toLowerCase()]);
function find(q, kind) {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const found = INDEX.filter(r => (!kind || r[0] === kind) && words.every(w => r[3].includes(w)));
  const score = r => (r[3] === q.toLowerCase() || r[3].endsWith('.' + q.toLowerCase()) ? 0 : r[3].endsWith(' ' + q.toLowerCase()) ? 1 : 2);
  return found.sort((a, b) => score(a) - score(b) || a[3].length - b[3].length);
}
const seg = p => esc(p.replace(APP, ''));
const PAGES = {
  search: ['Search and blast radius', q => {
    setTimeout(() => {
      const box = document.getElementById('q'), kind = document.getElementById('k'), show = () => {
        const rows = box.value.trim() ? find(box.value.trim(), kind.value) : [];
        document.getElementById('hits').innerHTML = box.value.trim() ? `<p class="dim">${rows.length} found</p>` + table(['Kind', 'Name'], rows.slice(0, 300).map(r => [r[0], go(r[0], r[1], r[2])]), 50) : '';
      };
      box.oninput = kind.oninput = show; box.value = q || ''; show(); box.focus();
    });
    return `<h2>If I change this, what depends on it?</h2><p>Type part of a name: an endpoint, a function, a file, a DocType, a role, a setting, a storage key. Open it to see who uses it and which tests to run.</p>
      <p><input type="search" id="q" aria-label="Search" placeholder="self_check_in"> <select id="k" aria-label="Kind"><option value="">Everything</option>${Object.keys(KINDS).map(k => `<option>${k}</option>`).join('')}</select></p><div id="hits"></div>`;
  }],
  numbers: ['Numbers', () => {
    const flat = Object.entries(M.counts).flatMap(([k, v]) => typeof v === 'object' ? Object.entries(v).map(([a, b]) => [k + ': ' + a, b]) : [[k, v]]);
    return `<h2>What was read and found</h2>${table(['Count', 'Number'], flat.map(([k, v]) => [esc(k.replaceAll('_', ' ')), v]), 99)}<h2>What this map cannot see</h2><ul>${M.cannot_see.map(t => `<li>${esc(t)}</li>`).join('')}</ul>
      <h2>Modules</h2><p class="dim">From modules.json.</p>${table(['Module', 'What', 'Needs', 'Files', 'Tests'], A.modules.map(m => [esc(m.id), esc(m.title), esc(m.depends.join(', ')), m.files, m.tests.length]), 99)}`;
  }],
  endpoints: ['Endpoints', () => `<h2>Every call the server answers (${A.endpoints.length})</h2>` + table(END, A.endpoints.map(endRow), 400)],
  parity: ['App and server', () => {
    const P = A.parity, list = l => table(END, l.map(p => endRow(ends.get(p))), 60);
    return `<h2>Named in the app, not on the server (${P.missing.length})</h2>` + table(['Name', 'Places'], P.missing.map(([m, r]) => [`<code>${seg(m)}</code>`, r.map(x => at(x[0], x[1]) + ' ' + esc(x[4])).join('<br>')])) +
      `<h2>Called by the app, answered by Frappe or HRMS (${P.foreign.length})</h2>` + table(['Name', 'Places'], P.foreign.map(([m, r]) => [`<code>${esc(m)}</code>`, r.map(x => at(x[0], x[1])).join('<br>')])) +
      `<h2>Name not in the app's source (${P.unused.length})</h2><p class="dim">The names of tests/endpoint_classes.txt, held to the code by tests/test_atlas_parity.py.</p>` + list(P.unused);
  }],
  roles: ['Roles, grants, switches', () => {
    const X = A.matrix, D = n => A.doctypes.find(d => d.name === n), names = Object.keys(A.roles);
    return `<h2>Roles</h2>` + (A.roles_not_counted_in_code.length ? `<p class="dim">${esc(A.roles_not_counted_in_code.join(', '))}: also a DocType, a user or an everyday word, so its places in code are not counted.</p>` : '') + table(['Role', 'DocTypes it may read', 'may write', 'Places in code', 'of them outside access.py'], names.map(r => [go('role', r), new Set(A.doctypes.filter(d => d.perms.some(p => p[0] === r && p[1].split(' ').includes('read'))).map(d => d.name)).size, new Set(A.doctypes.filter(d => d.perms.some(p => p[0] === r && p[1].split(' ').includes('write'))).map(d => d.name)).size, A.roles[r].length, A.roles[r].filter(u => !A.files[u[0]].endsWith('custom_hr/access.py')).length])) +
      `<h2>Server functions that decide by role (${X.checks.length})</h2>` + table(['Function', 'ERPNext roles', 'Role at the site', 'Used by'], X.checks.map(c => [go('function', c[0], fnName(c[0])), esc(c[1].join(', ')), esc(c[2].join(', ')), c[3]]), 60) +
      `<h2>Role at a site</h2><p>${go('doctype', 'Field Site Member')}, field <code>team_role</code>: ${esc(X.team_roles.join(', '))}</p>` +
      `<h2>What the app shows to whom</h2><p class="dim">Facts the app reads from the start answer (core Access.kt). Hiding is not security: the server decides every call.</p>` + table(['Fact', 'Keys of the start answer', 'Where'], X.facts.map(f => [`<code>${esc(f[0])}</code>`, esc(f[1].join(', ')), at(f[2], f[3])])) +
      '<h3>Rules</h3>' + table(['Rule', 'Uses the facts', 'Where', 'Asked at'], X.rules.map(r => [`<code>${esc(r[0])}</code>`, esc(r[1].join(', ')), at(r[2], r[3]), r[4].map(c => at(...c)).join('<br>')])) +
      '<h3>Screens</h3>' + table(['Screen', 'Shown when', 'Where'], X.screens.map(s => [esc(s[0].join(', ')), `<code>${esc(s[1])}</code>`, at(s[2], s[3])])) +
      '<h3>Places and tools of the app frame</h3>' + table(['Kind', 'Name', 'Title', 'Module', 'Screen', 'Test builds only', 'Needs the server', 'Group', 'Where'], X.entries.map(e => [e[0], esc(e[1]), esc(e[2]), esc(e[3]), esc(e[4]), e[5] ? '<span class="warn">yes</span>' : '', e[6] ? 'yes' : '', esc(e[7]), at(e[8], e[9])]), 99) +
      `<h2>Keys of the start answer (bootstrap)</h2><p class="dim">The phone side is matched by the same text only.</p>` + table(['Key', 'Written at', 'Same text in the app'], X.keys.map(k => [`<code>${esc(k[0])}</code>`, k[1].map(v => at(v[0], v[1]) + ' ' + esc(v[2])).join('<br>'), k[2].map(v => at(...v)).join('<br>')]), 99) +
      `<h2>Modules per role</h2><p>${go('doctype', 'Phone App Module Rule')}: ${esc((D('Phone App Module Rule')?.fields || []).map(f => f[0] + ' (' + f[1] + (f[2] ? ': ' + f[2] : '') + ')').join('; '))}</p>` +
      `<h2>Admin settings (${A.settings.length})</h2>` + table(['Setting', 'What', 'Page', 'Default', 'Range', 'Who', 'To the phone', 'Uses'], A.settings.map(s => [go('setting', s.key), esc(s.label), esc(s.page), esc(s.default), s.low !== null ? esc(s.low + ' to ' + s.high) : '', s.owner_only ? 'owner only' : '', s.phone ? 'yes' : 'no', s.uses.length]), 200) +
      `<h2>Feature switches (cloud_features)</h2>` + table(['Switch', 'State when not set', 'Asked in code'], A.switches.map(s => [go('switch', s.name), esc(s.default), s.uses.length])) +
      `<h2>Keys of the private site config (${Object.keys(A.config).length})</h2>` + table(['Key', 'Places'], Object.entries(A.config).map(([k, v]) => [go('config', k), v.length]), 99) +
      '<h2>Values given to the app when it is built</h2>' + table(['Name', 'Where'], A.build_fields.map(b => [`<code>${esc(b[0])}</code>`, at(b[1], b[2])]), 40) +
      '<h2>Android permissions and parts</h2>' + table(['Kind', 'Name', 'Open to other apps', 'Needs', 'Where'], A.manifest.map(m => [esc(m[0]), `<code>${esc(m[1])}</code>`, m[2] ? '<span class="warn">yes</span>' : '', esc(m[3]), at(m[4], m[5])]), 80);
  }],
  storage: ['Phone storage', () => {
    const keys = new Map(); A.storage.forEach(s => { const k = s[0] + ' | ' + s[1]; keys.set(k, [...(keys.get(k) || []), s]); });
    return `<h2>What the app keeps on the phone (${keys.size})</h2><p class="dim">"Safe" files are sealed with a key that opens after the fingerprint; "SendSafe" is sealed without it, for sending while locked. SharedPreferences and folders say nothing about sealing by themselves: see the code. A key with * is a prefix and a value.</p>` +
      table(['Store', 'Key', 'Written at', 'Read at', 'Removed at'], [...keys].map(([k, l]) => { const w = op => l.filter(s => s[2] === op).map(s => at(s[3], s[4])).join('<br>'); return [esc(l[0][0]), go('storage', k, l[0][1]), w('write') + w('file'), w('read'), w('remove')]; }), 200) +
      `<h2>Calls kept while there is no signal (the outbox table, ${A.outbox.length} rows)</h2>` + table(['Row', 'Call', 'Action', 'Class', 'Switched on', 'Where'], A.outbox.map(r => [esc(r[0]), ends.has(r[1]) ? end(r[1]) : `<span class="bad">${seg(r[1])}</span>`, esc(r[2]), esc(r[3]), r[4] ? 'yes' : 'no', at(r[5], r[6])]), 99) +
      '<h2>Answers kept for reading without signal</h2>' + table(END, A.endpoints.filter(e => e.kept.length).map(endRow));
  }],
  dynamic: ['Not resolved', () => {
    const say = {call_by_variable: 'A function picked at run time', computed_url: 'An address put together at run time', doctype_in_variable: 'A DocType in a variable', document_in_variable: 'A document whose DocType is not followed', getattr_by_variable: 'getattr or setattr with a name in a variable', hook_from_site_config: 'Hooks from the private site config', kotlin_not_parsed: 'Kotlin the parser stops at', name_made_at_run_time: 'Names made at run time', storage_key_in_variable: 'A storage key in a variable', page_call_computed: 'A page that puts a call\'s name together', endpoint_computed: 'An endpoint put together at run time', hook_target_missing: 'A hook that names a missing function', config_key_in_variable: 'A config key in a variable', endpoint_option_in_variable: 'An option of an endpoint in a variable', sql_in_variable: 'SQL built elsewhere', storage_name_in_variable: 'A storage file\'s name in a variable'};
    const rows = A.dynamic.filter(d => !d[7]), cats = [...new Set(rows.map(d => d[0]))], show = l => table(['Where', 'In', 'Code', 'Why', 'Found through its callers'], l.map(d => [at(d[1], d[2]), esc(d[3]), `<code>${esc(d[4])}</code>`, esc(d[5]), d[6].map(x => go('doctype', x)).join(', ')]), 25);
    return `<h2>What the tool could not follow (${rows.length})</h2><p>Each is a real place in the code whose target is only known while it runs. Links through them are missing in this map unless the last column names them.</p>` +
      cats.map(c => { const l = rows.filter(d => d[0] === c); return `<details><summary>${esc(say[c] || c)}: ${l.length}</summary>${show(l)}</details>`; }).join('') + `<details><summary>In tests: ${A.dynamic.length - rows.length}</summary>${show(A.dynamic.filter(d => d[7]))}</details>`;
  }],
};
document.getElementById('from').textContent = `Made from commit ${M.commit.slice(0, 12)} of ${M.made_from}${M.changed_since ? ' with local changes' : ''}. Contract fingerprint ${M.contract_fingerprint}.`;
function route() {
  const [tab, kind, ...rest] = location.hash.slice(1).split('/');
  held = [];
  const now = tab === 'x' ? 'search' : PAGES[tab] ? tab : 'search';
  document.getElementById('nav').innerHTML = Object.entries(PAGES).map(([k, [t]]) => `<a href="#${k}" ${k === now ? 'aria-current="page"' : ''}>${t}</a>`).join('');
  if (tab === 'x') {
    const id = decodeURIComponent(rest.join('/')), body = Object.hasOwn(KINDS, kind) ? KINDS[kind](id) : null;
    main.innerHTML = `<p><a href="#search">Search again</a></p><h2>${esc(kind === 'function' && A.functions[id] ? fnName(id) : id.replace(APP, ''))} <small class="dim">${esc(kind)}</small></h2>` + (body ?? '<p>Not in this atlas.</p>');
  } else main.innerHTML = PAGES[now][1](kind ? decodeURIComponent(kind) : '');
  window.scrollTo(0, 0);
}
addEventListener('hashchange', route);
route();
</script>
</body>
</html>
'''


if __name__ == '__main__':
    sys.exit(main())
