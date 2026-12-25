"""P371: values the owner decided for the sites, set once at a release, and what our settings pages' defaults are.

Every number, tick and choice box of our settings pages (Single doctypes) has a default in its doctype JSON, checked by
tests/test_settings_defaults.py, which also saves every page as its form sends it. Boxes that an update leaves empty are
filled by `settings_fill.fill`. A step of the same purpose stood here until 25 December 2026 (owner: one step is enough).
"""
import json
import pathlib

APP = pathlib.Path(__file__).resolve().parents[1]
# The boxes the form turns from empty into 0 (numbers) or a first choice: number, tick and choice boxes.
FILLED_TYPES = ('Int', 'Float', 'Percent', 'Currency', 'Check', 'Select')


def single_doctypes(root=APP):
    """{doctype name: its JSON} for every Single doctype of this app, read from the code."""
    found = {}
    for path in sorted(pathlib.Path(root).glob('*/doctype/*/*.json')):
        if path.stem != path.parent.name:
            continue
        try:
            meta = json.loads(path.read_text(encoding='utf-8'))
        except ValueError:
            continue
        if isinstance(meta, dict) and meta.get('doctype') == 'DocType' and meta.get('issingle'):
            found[meta['name']] = meta
    return found


def defaults(meta):
    """{field: default} of the page's number, tick and choice boxes that have a default."""
    return {f['fieldname']: f['default'] for f in meta.get('fields') or ()
            if f.get('fieldtype') in FILLED_TYPES and f.get('default') not in (None, '')}


def empty(value):
    return value is None or (isinstance(value, str) and not value.strip())


def to_fill(page_defaults, stored):
    """The boxes stored empty (no row, None or blank) and their defaults; a stored value, 0 included, is kept."""
    return {field: default for field, default in page_defaults.items() if empty(stored.get(field))}


def _stored(frappe, doctype):
    # The stored rows themselves: get_single_value turns a missing number into 0.
    rows = frappe.db.sql('SELECT field, value FROM `tabSingles` WHERE doctype=%s', (doctype,))
    return {field: value for field, value in rows}


def log(frappe, doctype, changes, text):
    """Log a direct write as a settings change is logged: a Version row on the page (its history: field, before,
    after) and a note on its timeline. `changes` is [(field, before, after)]. A direct write is used because the page's
    own Save runs its checks on every other box, and an owner-only number refuses a save made during a migrate."""
    frappe.get_doc({'doctype': 'Version', 'ref_doctype': doctype, 'docname': doctype, 'data': json.dumps(
        {'changed': [[field, before, after] for field, before, after in changes], 'added': [], 'removed': [],
         'row_changed': []}, default=str)}).insert(ignore_permissions=True)
    frappe.get_doc({'doctype': 'Comment', 'comment_type': 'Info', 'reference_doctype': doctype,
                    'reference_name': doctype, 'content': text}).insert(ignore_permissions=True)


# --- Values decided for a release ----------------------------------------------------------------------------------
# A value the owner decides for the sites is set at a release by a one-time patch (patches.txt, post_model_sync), never
# as a code default: the code keeps the defaults for every site. A patch runs once per site, in the update's migrate,
# on the test site first and then production, and before the after-migrate `settings_fill.fill`, so a box the owner decided
# to keep at 0 is stored as 0 before the fill could give it its default. Each change is [doctype, field, new value,
# [values it may replace]] ('' is empty); it is set only while the page still holds one of them, so a value someone
# set since is kept and reported. Written directly and logged with `log`. Example:
# operations/patches/decided_settings_values.py.


def same(stored, value):
    """Whether a stored value is `value`: empty is ''; numbers compare as numbers ('9' and 9.0 are 9)."""
    if empty(stored) or empty(value):
        return empty(stored) and empty(value)
    try:
        return float(stored) == float(value)
    except (TypeError, ValueError):
        return str(stored).strip() == str(value).strip()


def plan(changes, pages, stored_of):
    """What `set_decided` does: [{doctype, field, before, after, outcome}], outcome `set`, `already` (it holds the
    value) or `kept` (someone set another value). A page or field that is not one of ours is refused (ValueError)."""
    rows = []
    for change in changes:
        if not isinstance(change, (list, tuple)) or len(change) != 4 or not isinstance(change[3], (list, tuple)):
            raise ValueError(f'A change is [doctype, field, new value, [values it may replace]]: {change!r}')
        doctype, field, after, replaces = change
        meta = pages.get(doctype)
        if meta is None:
            raise ValueError(f'{doctype} is not one of our settings pages.')
        if field not in {f['fieldname'] for f in meta.get('fields') or ()}:
            raise ValueError(f'{doctype} has no field {field}.')
        before = stored_of(doctype).get(field)
        outcome = ('already' if same(before, after) else
                   'set' if any(same(before, old) for old in replaces) else 'kept')
        rows.append({'doctype': doctype, 'field': field, 'before': '' if empty(before) else before, 'after': after,
                     'outcome': outcome})
    return rows


def set_decided(changes, reason):
    """A release patch's step: set decided values on this site (see above). Answers the rows of `plan`, printed in the
    migrate output for the release record; a page that could not be written is named in the error log, its rows say
    `failed`, and the other pages are still set."""
    import frappe
    if empty(reason):
        raise ValueError('Name the reason: the item, who decided and when.')
    stored = {}

    def stored_of(doctype):
        if doctype not in stored:
            stored[doctype] = _stored(frappe, doctype)
        return stored[doctype]
    rows = plan(changes, single_doctypes(), stored_of)
    for doctype in dict.fromkeys(r['doctype'] for r in rows if r['outcome'] == 'set'):
        mine = [r for r in rows if r['doctype'] == doctype and r['outcome'] == 'set']
        try:
            for row in mine:
                frappe.db.set_single_value(doctype, row['field'], row['after'])
            log(frappe, doctype, [(r['field'], r['before'] or None, r['after']) for r in mine],
                f'Set at the release ({reason}): ' + ', '.join(
                    f"{r['field']} {r['before'] or 'empty'} -> {r['after']}" for r in mine))
        except Exception:  # noqa: BLE001 - named in the error log and the migrate output, for the release record
            frappe.log_error(title=f'{reason}: the decided values of {doctype} could not be set',
                             message=frappe.get_traceback())
            for row in mine:
                row['outcome'] = 'failed'
    for row in rows:
        print(f"Decided settings ({reason}): {row['doctype']}.{row['field']}: {row['before'] or 'empty'} -> "
              f"{row['after']}: {row['outcome']}")
    return rows
