"""What a copy may hold: plain rules without the site (docs/guides/desk-portal.md). Written with AI assistance (Claude)."""
import json
import re

# Characters of the form's content as JSON. A purchase order with 300 lines stays below; what is larger has no copy.
MOST_SIZE = 2_000_000
BODY_MOST = 4 * MOST_SIZE       # the same in bytes of the request (UTF-8), with room for its other values
MOST_COPIES = 20                # for one person; the oldest go
MOST_ROWS = 5000
MARK_KEPT = 24 * 3600           # a saved form's mark, against a copy that arrives after the save

# Fields that hold no words of the person's, a secret, or somebody's signature.
TABLES = ('Table', 'Table MultiSelect')
NO_VALUE = ('Section Break', 'Column Break', 'Tab Break', 'HTML', 'Button', 'Image', 'Fold', 'Heading')
NEVER = ('Password', 'Signature')
# The set-up of the system itself: accounts, roles, scripts, connections, workflows; and records our own server writes.
SETUP_MODULES = ('Core', 'Custom', 'Integrations', 'Email', 'Workflow', 'Printing', 'Automation', 'Cloud Integrations', 'Mobile Push', 'Admin Record',
                 'Outside Access', 'Form Copy')

WINDOW = re.compile(r'[0-9a-f]{32}')


class Refused(Exception):
    """`code` is listed in the guide."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def left_out(meta, children, more=()):
    """Whether this type of form never has a copy. `children`: the metas of its tables; `more`: names from the hook `form_copy_left_out`."""
    return bool(meta.name in more or meta.get('issingle') or meta.get('istable') or meta.get('is_virtual') or meta.get('module') in SETUP_MODULES or
                any(df.fieldtype == 'Password' for each in (meta, *children) for df in each.fields))


def fields(meta, read, write, masked=(), state=None):
    """{field: its table's type, or None}: what the person may both read and write now. `state`: the workflow's own field, which is no content."""
    return {df.fieldname: (df.options if df.fieldtype in TABLES else None) for df in meta.fields
            if df.fieldtype not in NO_VALUE + NEVER and not df.get('is_virtual') and df.fieldname not in masked and df.fieldname != state
            and int(df.permlevel or 0) in read and int(df.permlevel or 0) in write}


def too_many(others, size, most):
    """Names of the copies that go. `others`: (name, size) of the person's other copies, the newest first; `size`: of the one just written."""
    gone = []
    for number, (name, other) in enumerate(others, 2):
        size += int(other or 0)
        if number > MOST_COPIES or size > most:
            gone.append(name)
    return gone


def _plain(value):
    return value is None or isinstance(value, (str, int, float, bool))


def _row_name(value):
    return isinstance(value, str) and 0 < len(value) <= 140


def clean(content, main, may):
    """The content with nothing but allowed fields. `may`: {type: fields()} of the form (`main`) and of its tables.

    content = {fields: {type: [names the page looked at]}, values: {field: value}, rows: {table: [{name, new, values}]}}. A name in `fields`
    without a value was empty in the form. What is not in `fields` was left out and is never shown as empty.

    Of a saved document the page says too what the person changed: `changed` (the names in the form; in a row its own) and `gone`
    ({table: names of the rows taken out}). Only that goes over the document again."""
    if not isinstance(content, dict) or not all(isinstance(content.get(key), dict) for key in ('fields', 'values', 'rows')):
        raise Refused('bad_request')
    asked, out = content['fields'], {'fields': {}, 'values': {}, 'rows': {}}
    for kind, allowed in may.items():
        names = asked.get(kind) or []
        if not isinstance(names, list):
            raise Refused('bad_request')
        out['fields'][kind] = sorted({name for name in names if isinstance(name, str) and name in allowed})

    def changed(kind, given):
        if not isinstance(given, list):
            raise Refused('bad_request')
        return sorted({name for name in given if isinstance(name, str) and name in out['fields'][kind]})

    def values(kind, given):
        if not isinstance(given, dict):
            raise Refused('bad_request')
        kept = {name: given[name] for name in out['fields'][kind] if may[kind][name] is None and given.get(name) is not None}
        if not all(_plain(value) for value in kept.values()):
            raise Refused('bad_request')
        return kept

    out['values'], count = values(main, content['values']), 0
    for table in out['fields'][main]:
        kind = may[main][table]
        if kind is None:
            continue
        rows = content['rows'].get(table) or []
        if not isinstance(rows, list) or kind not in may:
            raise Refused('bad_request')
        count += len(rows)
        if count > MOST_ROWS:
            raise Refused('too_big')
        if not all(isinstance(row, dict) and _row_name(row.get('name')) for row in rows):
            raise Refused('bad_request')
        out['rows'][table] = [{'name': row['name'], 'new': bool(row.get('new')), 'values': values(kind, row.get('values')),
                               **({'changed': changed(kind, row['changed'])} if row.get('changed') is not None else {})} for row in rows]
    if content.get('changed') is not None:
        gone = {} if content.get('gone') is None else content['gone']
        if not isinstance(gone, dict) or not all(isinstance(names, list) and len(names) <= MOST_ROWS and all(map(_row_name, names)) for names in gone.values()):
            raise Refused('bad_request')
        out['changed'], out['gone'] = changed(main, content['changed']), {table: names for table, names in gone.items() if table in out['rows']}
    return out


def plain_values(content, may, main):
    """The content as the fields of a document, for the question whether the person may make it."""
    return {**content['values'], **{table: [dict(row['values'], doctype=may[main][table]) for row in rows] for table, rows in content['rows'].items()}}


def pack(value):
    import base64
    import zlib
    return base64.b64encode(zlib.compress(json.dumps(value, separators=(',', ':'), ensure_ascii=False).encode())).decode()


def unpack(text):
    import base64
    import zlib
    return json.loads(zlib.decompress(base64.b64decode(text)))
