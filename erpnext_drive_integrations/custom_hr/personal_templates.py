"""Text with template code reads no personal data (owner, 27 December 2026).

Print formats, letter heads, notifications, mail templates, web pages, web hooks and assignment rules hold text with template code.
An administrator writes it, and Frappe renders it with functions that read and write the database past every right, also text that
was never saved (a preview). So the rule stands where every such text is rendered (`Environment.from_string`), not where it is
saved:

* **The installed apps' own texts** (their print formats, letter heads and pages, compared word for word) print as before. Their
  fingerprints are read from the files once per release and kept in Redis (`remember`).
* **Every other text** gets Frappe's own restricted functions (read only, no web request), and while it is rendered the database
  answers no query about personal records, copies, papers, bank accounts, bookings or sign-ins, and writes nothing. What the text asks
  itself must stand on a list (`personal_insights.open_types`, `personal_rules.OPEN_TEXT`): every other record type is closed. What the page
  was given (`doc`) is there as before: whoever prints a record may read it.
* `User` and `Employee` can be read in a text without their personal fields, and a company's or supplier's bank account by its name.
  Which calls and arguments pass stands on a short list (personal_calls.py); whatever is not understood is refused.
* The conditions of a workflow and of a web form's list (`get_workflow_safe_globals`) read through the same door.

Read in Frappe 16.63.1: look again at every upgrade (docs/upstream-customizations.md, HRMS-6).
"""
import functools
import hashlib
import json
import os
import re

import frappe

from erpnext_drive_integrations.custom_hr import owner_rules
from erpnext_drive_integrations.custom_hr import personal_calls as calls
from erpnext_drive_integrations.custom_hr import personal_rules as rules

DEPTH = 'personal_text_depth'      # how many foreign texts are being rendered in this request
LIFTED = 'personal_text_lifted'
PAGE = 'personal_page_source'
_WRITES = re.compile(r'^\W*(insert|update|delete|replace|alter|drop|truncate|create|rename|load|set\s+global|grant)\b', re.IGNORECASE)
_LOG = re.compile(r'^\W*insert\s+into\s+[`"]?tabError Log\b', re.IGNORECASE)
WHOLE = ('get_doc', 'get_cached_doc', 'get_last_doc')   # they answer the whole record
IN_FRAPPE = (*WHOLE, 'get_list', 'get_all')
IN_DB = ('get_list', 'get_all', 'get_value', 'get_single_value', 'exists', 'count')
# Every other function Frappe 16.63.1 gives a text. One that comes with a new version is not there until it was looked at.
_PLAIN = frozenset({
    'format', 'format_value', 'format_date', 'bold', 'errprint', 'get_meta', 'get_hooks', 'get_system_settings', 'get_url', 'render_template',
    'msgprint', 'throw', 'get_fullname', 'get_gravatar', 'get_identicon', 'sanitize_html', 'log_error', 'log', 'json_handler'})
_PLAIN_DB = frozenset({'escape', 'sql', 'get_default'})
_FOLDERS = {'print_format', 'letter_head'}
_own = None


def refuse():
    frappe.throw('Text with template code reads no personal data.', frappe.PermissionError)


# ---------- the apps' own texts ----------

def _leaves(value):
    if isinstance(value, str):
        yield value
        if value[:1] in ('[', '{'):   # a builder format keeps its texts in a JSON text
            try:
                yield from _leaves(json.loads(value))
            except ValueError:
                pass
    elif isinstance(value, dict):
        for each in value.values():
            yield from _leaves(each)
    elif isinstance(value, list):
        for each in value:
            yield from _leaves(each)


def _plain(text):
    return '\n'.join(line.rstrip() for line in str(text).strip().splitlines())


def _print(text):
    return hashlib.sha256(_plain(text).encode('utf-8', 'surrogatepass')).hexdigest()


def _release():
    """What is installed, read in a moment: a new image writes these files anew."""
    seen = []
    for app in sorted(frappe.get_installed_apps()):
        for name in ('__init__.py', 'hooks.py', 'modules.txt'):
            path = os.path.join(frappe.get_app_path(app), name)
            if os.path.exists(path):
                seen.append((app, name, os.stat(path).st_size, os.stat(path).st_mtime_ns))
    return hashlib.sha256(repr(seen).encode()).hexdigest()[:32]


def remember():
    """After every migrate, and by the first who asks: the fingerprints of the apps' own texts. Reading the files takes seconds, and every
    job is a process of its own."""
    found = _collect()
    frappe.cache.set_value(f'personal_own_texts:{_release()}', sorted(found), expires_in_sec=60 * 86400)
    return found


def _kept():
    found = frappe.cache.get_value(f'personal_own_texts:{_release()}')
    return frozenset(found) if found else remember()


def _collect():
    """Every text with template code in the installed apps' files: pages and formats, and the texts inside a format's JSON."""
    found = set()
    for app in frappe.get_installed_apps():
        for folder, folders, files in os.walk(frappe.get_app_path(app)):
            folders[:] = [each for each in folders if each not in ('node_modules', 'public', 'locale', '__pycache__')]
            formats = bool(set(folder.replace('\\', '/').split('/')) & _FOLDERS)
            for name in files:
                if not name.endswith(('.html', '.js', '.md')) and not (formats and name.endswith('.json')):
                    continue
                with open(os.path.join(folder, name), encoding='utf-8', errors='replace') as file:
                    text = file.read()
                if name.endswith('.json'):
                    found.update(_print(each) for each in _leaves(text) if '{' in each)
                elif '{{' in text or '{%' in text:
                    found.add(_print(text))
    return frozenset(found)


def is_own(text):
    """Whether this very text stands in the files of an installed app. The files are read once in a process."""
    global _own
    if getattr(frappe.local, PAGE, None) == text:
        return True
    if '{{' not in text and '{%' not in text:
        return False
    if _own is None:
        _own = _kept()
    return _print(text) in _own


# ---------- while a foreign text is rendered ----------

class _Foreign:
    def __enter__(self):
        setattr(frappe.local, DEPTH, getattr(frappe.local, DEPTH, 0) + 1)

    def __exit__(self, *_):
        setattr(frappe.local, DEPTH, getattr(frappe.local, DEPTH, 0) - 1)


class _Lifted:
    """One read that `functions` checks itself."""

    def __enter__(self):
        self.before = getattr(frappe.local, LIFTED, False)
        setattr(frappe.local, LIFTED, True)

    def __exit__(self, *_):
        setattr(frappe.local, LIFTED, self.before)


def watched(query):
    """Called with every query of Frappe's database connection."""
    if not getattr(frappe.local, DEPTH, 0):
        return
    text = str(query)
    if _WRITES.search(text):
        if not _LOG.search(text):
            refuse()
    elif not getattr(frappe.local, LIFTED, False) and (
            rules.reads_personal(text, accounts=False) or rules.reads_money(text) or owner_rules.SIGN_IN_TABLES.search(text)):
        refuse()


def _door(name, call):
    """A function that reads a record type, behind the list of what may be asked (personal_calls.py). The query itself is watched too;
    this also stands before a value that Frappe kept in memory."""
    @functools.wraps(call)
    def read(doctype, *args, **kwargs):
        if not calls.allowed(name, doctype, args, kwargs):
            refuse()
        if name not in WHOLE:
            if doctype != 'Bank Account':
                return call(doctype, *args, **kwargs)
            with _Lifted():
                if frappe.db.get_value('Bank Account', args[0] if args else kwargs['filters'], 'party_type') == 'Employee':
                    refuse()
                return call(doctype, *args, **kwargs)
        if doctype not in calls.PEOPLE:
            return call(doctype, *args, **kwargs)
        with _Lifted():
            doc = call(doctype, *args, **kwargs)
        if doctype == 'Bank Account':
            if doc.get('party_type') == 'Employee':
                refuse()
            return doc
        for field in list(doc):
            if rules.hidden_field(doctype, field) or doctype == 'User' and field in rules.SECRETS:
                doc.pop(field, None)
        return doc
    return read


def _default(call):
    """A default of the whole site by its key; a second word would ask for somebody's own."""
    @functools.wraps(call)
    def get_default(key, *more, **by_name):
        if more or by_name or not isinstance(key, str) or not key.strip():
            refuse()
        return call(key)
    return get_default


def _query_allowed(query):
    from erpnext_drive_integrations.custom_hr import personal_insights
    text = str(query)
    return not (_WRITES.search(text) or rules.reads_personal(text) or rules.reads_money(text) or rules.reads_inside(text)
                or owner_rules.SIGN_IN_TABLES.search(text)) and personal_insights.only_open(text, rules.OPEN_TEXT)


def _query(call):
    @functools.wraps(call)
    def sql(query, *args, **kwargs):
        if not _query_allowed(query):
            refuse()
        return call(query, *args, **kwargs)
    return sql


def functions():
    """The functions of a foreign text: Frappe's restricted ones, with these doors."""
    from frappe.utils import safe_exec
    out = safe_exec.render_safe_globals()
    for name in set(safe_exec.get_safe_globals()) - set(out):
        out[name] = None
    given, db = out['frappe'], out['frappe']['db']
    given.pop('qb', None)
    for place, known in ((given, _PLAIN | set(IN_FRAPPE)), (db, _PLAIN_DB | set(IN_DB))):
        for name in [name for name, what in place.items() if callable(what) and not isinstance(what, (type, dict)) and name not in known]:
            place.pop(name)
    db['sql'], db['get_default'] = _query(db['sql']), _default(db['get_default'])
    for place, names in ((given, IN_FRAPPE), (db, IN_DB)):
        for name in names:
            place[name] = _door(name, place[name])
    return dict(out)


def without_hidden(given):
    """What a foreign text gets, with a record that people read in part (Employee, an account) as this person may read it: a letter head
    would otherwise print the PAN for whoever may open the employee. Also inside lists and other values. A copy; the record itself stays whole."""
    return _shown(dict(given), {})


def _shown(value, seen):
    """`value`, or a copy where something in it was cut. `seen`: by id, so what holds itself ends."""
    if id(value) in seen:
        return seen[id(value)]
    if isinstance(value, dict):          # before asking for a method: a frappe._dict answers to every name
        if isinstance(value.get('doctype'), str) and value['doctype'] in rules.HIDDEN:
            shown = frappe.get_doc(dict(value))
            shown.apply_fieldlevel_read_permissions()
            seen[id(value)] = shown = shown.as_dict()
            return shown
        shown = seen[id(value)] = value.copy()
        cut = False
        for name, each in value.items():
            new = _shown(each, seen)
            if new is not each:
                shown[name], cut = new, True
    elif isinstance(value, (list, tuple)):
        shown = seen[id(value)] = list(value)
        cut = False
        for place, each in enumerate(value):
            new = _shown(each, seen)
            if new is not each:
                shown[place], cut = new, True
        if cut and isinstance(value, tuple):
            shown = tuple(shown)
    elif hasattr(type(value), 'apply_fieldlevel_read_permissions') and getattr(value, 'doctype', None) in rules.HIDDEN:
        shown, cut = object.__new__(type(value)), True
        shown.__dict__.update(value.__dict__)
        shown.apply_fieldlevel_read_permissions()
    else:
        return value
    seen[id(value)] = shown if cut else value
    return seen[id(value)]


def _guarded(kind):
    """The class of Frappe's template environment, whose `from_string` knows whose text it gets. An overlay keeps the class."""

    class Foreign(kind.template_class):
        def render(self, *args, **kwargs):
            with _Foreign():
                return super().render(without_hidden(dict(*args, **kwargs)))

        def generate(self, *args, **kwargs):
            yield self.render(*args, **kwargs)

        def make_module(self, vars=None, *args, **kwargs):
            with _Foreign():
                return super().make_module(without_hidden(vars) if vars else vars, *args, **kwargs)

    class Guarded(kind):
        personal = True

        def from_string(self, source, globals=None, template_class=None):
            if isinstance(source, str) and is_own(source):
                return super().from_string(source, globals, template_class)
            return super().from_string(source, {**(globals or {}), **functions()}, Foreign)
    return Guarded


_classes = {}


def guard(made):
    """Frappe's template environment with the rule in it."""
    kind = type(made)
    if not getattr(kind, 'personal', False):
        if kind not in _classes:
            _classes[kind] = _guarded(kind)
        made.__class__ = _classes[kind]
    return made


def _alone(call):
    """A workflow's condition is an expression, not a text: only its own reads are watched."""
    @functools.wraps(call)
    def read(*args, **kwargs):
        with _Foreign():
            return call(*args, **kwargs)
    return read


def searchable(field):
    """The search behind a link field takes the name of the field to search in, and several (ERPNext's `employee_query`) put it into
    their query as it is: a bank account would be found digit by digit. Lists, by contrast, check every field they filter by."""
    from erpnext_drive_integrations.custom_hr import administrators, personal_data
    named = str(field or '').strip().lower()
    if not (rules.names_birth_date(named) or rules.names_personal_field(named) or named in ('iban', 'bank_account_no')):
        return
    user = frappe.session.user
    if not (personal_data.sees_all(user) or named in ('iban', 'bank_account_no') and rules.ACCOUNTS & set(frappe.get_roles(user))):
        administrators.refuse('server_only')


def install():
    """auth_hooks and before_job, first of ours: put in place once in a process, before any text is rendered and before any call. The hook is part
    of the contract with the phone app, so what else belongs here is called here and is no hook of its own."""
    from erpnext_drive_integrations.custom_hr import personal_doors, real_calls
    real_calls.install()
    personal_doors.install()
    real_calls.check_request()
    from frappe.utils import jinja
    if getattr(jinja.get_jenv, 'personal', False):
        return
    from frappe.database.database import Database
    from frappe.model import workflow
    from frappe.website.page_renderers import template_page
    from frappe.desk import search
    made, sql, plain = jinja.get_jenv, Database.sql, search.sanitize_searchfield
    conditions, page = workflow.get_workflow_safe_globals, template_page.TemplatePage.render_template

    @functools.wraps(made)
    def get_jenv(*args, **kwargs):
        return guard(made(*args, **kwargs))

    @functools.wraps(sql)
    def watched_sql(self, query, *args, **kwargs):
        watched(query)
        return sql(self, query, *args, **kwargs)

    @functools.wraps(conditions)
    def get_workflow_safe_globals():
        out = conditions()
        db = out['frappe']['db']
        for name in ('get_value', 'get_list'):
            db[name] = _alone(_door(name, db[name]))
        return out

    @functools.wraps(page)
    def render_template(self):
        """A page of an app: its file with Frappe's frame around it."""
        setattr(frappe.local, PAGE, self.source)
        return page(self)

    @functools.wraps(plain)
    def sanitize_searchfield(searchfield):
        plain(searchfield)
        searchable(searchfield)

    Database.sql = watched_sql
    search.sanitize_searchfield = sanitize_searchfield   # Frappe imports it at every call
    workflow.get_workflow_safe_globals = get_workflow_safe_globals
    template_page.TemplatePage.render_template = render_template
    get_jenv.personal = True
    frappe.get_jenv = get_jenv
    jinja.get_jenv = get_jenv      # last: from here on `install` has nothing to do


def before_job(method=None, kwargs=None, transaction_type=None, **_more):
    install()


# ---------- which texts of the company stop ----------

# Records with template code: which are in use.
KEPT_TEXTS = {'Print Format': {'disabled': 0}, 'Letter Head': {'disabled': 0}, 'Notification': {'enabled': 1}, 'Email Template': {},
              'Web Page': {'published': 1}, 'Address Template': {}, 'Auto Email Report': {'enabled': 1}, 'Terms and Conditions': {'disabled': 0},
              'Contract Template': {}, 'Web Template': {}, 'Assignment Rule': {'disabled': 0}, 'Auto Repeat': {'disabled': 0}, 'Webhook': {'enabled': 1},
              'Workflow': {'is_active': 1}}
_READS = {f'frappe.{name}' for name in IN_FRAPPE} | {f'frappe.db.{name}' for name in IN_DB}


def why_it_stops(record):
    """(reasons that are certain, reasons to print one) for every text with template code in a record that no app brought."""
    certain, unsure = set(), set()
    if record.get('doctype') == 'Workflow':   # a condition is an expression
        for row in record.get('transitions') or []:
            if row.get('condition'):
                one, two = _read('{{ ' + ' '.join(row['condition'].split()) + ' }}')
                certain |= one
                unsure |= two
        return certain, unsure
    for text in _leaves({key: value for key, value in record.items() if key != 'doctype'}):
        if ('{{' in text or '{%' in text) and text[:1] not in ('[', '{') or text[:2] in ('{{', '{%'):
            if not is_own(text):
                one, two = _read(text)
                certain |= one
                unsure |= two
    return certain, unsure


def _read(text):
    import jinja2
    from jinja2 import nodes
    try:
        tree = jinja2.Environment(extensions=['jinja2.ext.do', 'jinja2.ext.loopcontrols']).parse(text)
    except jinja2.TemplateSyntaxError as error:
        return set(), {f'cannot be read: {error.message}'}
    ours, certain, unsure = functions(), set(), set()
    from frappe.utils import safe_exec
    every = safe_exec.get_safe_globals()
    named = {node.name for node in tree.find_all(nodes.Name) if node.ctx in ('store', 'param')} | {
        macro.name for macro in tree.find_all(nodes.Macro)}
    called = {id(call.node) for call in tree.find_all(nodes.Call)}
    for call in tree.find_all(nodes.Call):
        path = _path(call.node)
        first = path.partition('.')[0]
        if not path or first in named:
            continue
        what = _at(ours, path)
        if path in _READS:
            says, detail = _of_a_read(path, call)
            (certain if says == 'stops' else unsure if says else set()).add(detail)
        elif path == 'frappe.db.sql':
            query = call.args[0].value if call.args and isinstance(call.args[0], nodes.Const) else None
            if query is None:
                unsure.add('frappe.db.sql with a query put together')
            elif not _query_allowed(query):
                certain.add('frappe.db.sql reads a table that is closed to texts, or writes')
        elif what is None and _at(every, path) is not None:
            certain.add(f'{path} is not there for such a text')
        elif what is None and '.' not in path and path not in ('range', 'dict', 'lipsum', 'cycler', 'joiner', 'namespace', 'super', 'caller'):
            unsure.add(f'{path} is a function of another app')
        elif path.startswith(('frappe.call', 'frappe.render_template')):
            unsure.add(f'{path} runs something else')
    for node in tree.find_all(nodes.Getattr):
        if id(node) not in called and _path(node).startswith('frappe.qb'):
            certain.add('frappe.qb is not there for such a text')
    if any(tree.find_all((nodes.Include, nodes.Import, nodes.FromImport, nodes.Extends))):
        unsure.add('it brings in another text')
    return certain, unsure


def _path(node):
    """`frappe.db.get_value` of a call; empty when it is anything but names."""
    from jinja2 import nodes
    if isinstance(node, nodes.Name):
        return node.name
    if isinstance(node, nodes.Getattr):
        before = _path(node.node)
        return f'{before}.{node.attr}' if before else ''
    return ''


def _at(found, path):
    for name in path.split('.'):
        found = found.get(name) if isinstance(found, dict) else getattr(found, name, None)
        if found is None:
            return None
    return found


class _Later(str):
    """A part of a call that is known only when the text is printed."""


def _known(node, later):
    """The value of a part of a call, with `later` for what cannot be seen here."""
    from jinja2 import nodes
    if isinstance(node, nodes.Const):
        return node.value
    if isinstance(node, (nodes.List, nodes.Tuple)):
        return [_known(each, later) for each in node.items]
    if isinstance(node, nodes.Dict):
        return {_known(each.key, later): _known(each.value, later) for each in node.items}
    return later


def _of_a_read(path, call):
    if call.dyn_args or call.dyn_kwargs:
        return 'print', f'{path} with arguments that are not written in the text'
    name = path.rpartition('.')[2]

    def passes(later):
        """`later` stands for what is not written in the text."""
        args, kwargs = [_known(each, later) for each in call.args], {each.key: _known(each.value, later) for each in call.kwargs}
        doctype = args.pop(0) if args else kwargs.pop('doctype', later)
        return doctype, not isinstance(doctype, _Later) and calls.allowed(name, doctype, args, kwargs)
    doctype, good = passes(_Later('later'))
    if isinstance(doctype, _Later):
        return 'print', f'{path} of a record type that is not written in the text'
    if not good:
        return 'stops', f'{path} reads {doctype}' + ('' if calls.closed(doctype) else ' in a way that is not on the list')
    if not passes(_Later('? ?'))[1]:   # a name or a value may be anything, a field may not
        return 'print', f'{path} of {doctype} with a field that is not written in the text'
    if doctype in calls.PEOPLE and (name in WHOLE or doctype == 'Bank Account'):
        return 'print', f'{path} reads {doctype}: the parts about a person are left out or refused'
    return '', ''
