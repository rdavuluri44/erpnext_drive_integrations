"""The admin console's history, read only: who changed which setting, person or site, when and why (`history`).

It is put together from the records that exist, and only from what they hold:

* `Phone App Settings Version`: the values of the pages `app` and `face`, version by version.
* Frappe's `Version`: the other five settings pages, the modules of a role, a person's roles and account, a site.
* `Computer Change Request`: a change started on a computer (saved, or stopped with "Not me").
* `Activity Log`: the lines of the admin's phone, of a blocked person and of the zones. They carry the reason. Only
  the exact lines `admin_phone.record`, `admin_tools.record` and `site_zones._record` write are read; any other one is
  shown as it stands, without a before and an after.

One change leaves a row in several of them; rows of the same person about the same thing, at most NEAR apart, are one
item. No mail address, and so no sign-in name, is ever shown (`_shown`): a person by their full name. A field that is no
setting of `admin_phone.pages` is named but its values are not shown. `undo` is only what /admin-computer may be opened
with; nothing is changed here.
"""
import datetime
import html
import json
import re

import frappe
from frappe import _

from erpnext_drive_integrations.custom_hr import admin_phone, admin_tools, app_settings, computer_changes, site_zones

SCOPES = ('setting', 'person', 'site')
PAGE, FETCH, MOST, ROUNDS = 50, 200, 3200, 5
NEAR = datetime.timedelta(seconds=10)  # one change writes all its rows in one request
LAST = '~'  # sorts after every item's id
KEY_PHONE, COMPUTER, SAVED = 'Key phone', 'Computer and key phone', 'Change history'
HIDDEN = '(a mail address, not shown)'
SITE = 'Field Site'

# Our own records an admin changes that keep no change history (`track_changes` 0): (record, what, why).
GAPS = (
    ('Field Site Member', 'Who is on a site', 'This list keeps no history of its own. People put on or taken off are '
                                              'shown here from the history of their site.'),
    ('Field Site Asset', 'Machines allowed at a site', 'This list keeps no history of its own. Machines put on or taken '
                                                       'off are shown here from the history of their site.'),
    ('Phone App Module Rule', 'Modules of a role', 'This list keeps no history of its own. A changed row is shown here '
                                                   'from the history of the settings page.'),
    ('Desk App Access Rule', 'Who sees which app on the start page', 'Changes are not shown here. They are in the '
                                                                     'history of the page Desk App Access.'),
    ('Desk Command', 'Commands of the command box', 'Changes are not shown here. They are in the history of the page '
                                                    'Commands.'),
    ('Cockpit Card', 'Figures on the Cockpit', 'Changes are not shown here. They are in the history of the page Cockpit '
                                               'Settings.'),
    ('Thin Client Device', 'Thin clients', 'Changes are not shown here. They are in the history of the page Thin Client '
                                           'Profile Settings.'),
    ('Thin Client Site', 'Sites of the thin clients', 'Changes are not shown here. They are in the history of the page '
                                                      'Thin Client Profile Settings.'),
    ('Thin Client Restricted Hours', 'Hours of the thin clients', 'Changes are not shown here. They are in the history '
                                                                  'of the page Thin Client Profile Settings.'),
    ('Thin Client Office Hours', 'Hours of the thin clients', 'Changes are not shown here. They are in the history '
                                                              'of the page Thin Client Profile Settings.'),
    ('Thin Client Web Site', 'Websites', 'Changes are not shown here. They are in the history of the page Thin Client '
                                         'Web Sites.'),
    ('Thin Client Web Address', 'Addresses of these websites', 'Changes are not shown here. They are in the history of '
                                                               'the page Thin Client Web Sites.'),
    ('Response Rule', 'Who may send and approve response links', 'No history is kept. Only who changed it last can be '
                                                                 'seen, not what it was before.'),
)

ADDRESS = re.compile(r'[^\s<>()",;:]+@[^\s<>()",;:]*')  # an Activity Log line is cut short, perhaps right after the @
NOTE = re.compile(r'Started on the computer signed in at \S+ \S+ \(sign-in [^()\s]+\), '
                  r'confirmed on the key phone signed in at \S+ \S+ \(sign-in [^()\s]+\)\. ')
SETTING = re.compile(r'setting (\w+)\.(\w+): (.*)', re.S)
ROLE = re.compile(r'(\S+): (add|remove) role (.+)')
ACCOUNT = re.compile(r'(\S+): account (on|off)')
SITE_SAVED = re.compile(r'(?:save_site|create_shifts) (.+)')
SITE_SETTINGS = re.compile(r'(.+?) settings \w+=[^,=]*(?:, \w+=[^,=]*)*')
BLOCKED = re.compile(r'(\S+) blocked')
STEPS = re.compile(r'face_phones: \w+, phone_key: \w+, sessions: \w+(?:, chat: \w+)?(?:, owners not told)?\. (.*)', re.S)


def _refuse(message, code):
    computer_changes._refuse(message, code)


class _Reader:
    """One call: the settings pages, the people's names and the values now, each read once."""

    def __init__(self):
        self.pages = admin_phone.pages()
        self.settings = {(page, key): (doctype, label, default, key in owner_only)
                         for page, (doctype, items, owner_only) in self.pages.items()
                         for key, label, default, _range in items}
        self.page_of = {doctype: page for page, (doctype, _items, _owner_only) in self.pages.items()}
        # ponytail: every account's name in one read; read only the names shown if a site ever has many thousands
        self.names = {str(row['name']).casefold(): row.get('full_name') for row in
                      frappe.get_all('User', fields=['name', 'full_name'], limit=0)}
        self.now = {}

    def person(self, user):
        name = self.names.get(str(user or '').casefold())
        return name if name and '@' not in name else _('Name not known')

    def plain(self, text):
        """A text for the page: the sign-in name of an account as `person` shows it, any other mail address hidden."""
        def shown(found):
            address = found.group(0).rstrip('.')
            return (self.person(address) if address.casefold() in self.names else _(HIDDEN)) + found.group(0)[len(address):]
        return ADDRESS.sub(shown, text) if text else text

    def text(self, page, key, value):
        """A setting's value as the console shows it; an empty one stands for the default."""
        _doctype, _label, default, _owner = self.settings[(page, key)]
        text = admin_phone.as_text(value) or admin_phone.as_text(default)
        return '\n'.join(self.person(line) for line in text.splitlines()) if _holds_people(page, key) else text

    def value_now(self, page, key):
        doctype = self.settings[(page, key)][0]
        if doctype not in self.now:
            self.now[doctype] = frappe.db.get_singles_dict(doctype, cast=False) or {}
        return self.text(page, key, self.now[doctype].get(key))


def _holds_people(page, key):
    return page == 'app' and app_settings.BY_KEY[key].kind == 'users'


def _item(id_, at, user, scope, what, title, ref, source, before=None, after=None, reason=None, page=None, key=None):
    return dict(id=id_, at=at, user=user, scope=scope, what=what, title=title, ref=ref, source=source, before=before,
                after=after, reason=reason, page=page, key=key)


def _setting(read, id_, at, user, page, key, source, before=None, after=None, reason=None):
    return _item(id_, at, user, 'setting', (page, key), read.settings[(page, key)][1], f'{page}.{key}', source, before,
                 after, reason, page, key)


def _time(value):
    return frappe.utils.get_datetime(value)


# ---------- the records with values ----------

def _loads(text):
    try:
        found = json.loads(text or '{}')
    except (TypeError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def _versions(read, until, limit):
    """What differs between two settings versions that follow each other. A key only one of them holds (a setting that
    came or went with a release) is nobody's change."""
    rows = frappe.get_all(app_settings.VERSION_DOCTYPE, filters={'changed_at': ['<=', until]}, limit=limit,
                          fields=['name', 'version', 'settings', 'changed_at', 'changed_by'], order_by='version desc')
    out = []
    for newer, older in zip(rows, rows[1:]):
        new, old = _loads(newer['settings']), _loads(older['settings'])
        for page in ('app', 'face'):
            then, now = old.get(page) or {}, new.get(page) or {}
            for key in sorted(set(then) & set(now)):
                if then[key] != now[key] and (page, key) in read.settings:
                    out.append(_setting(read, f'v{newer["version"]}:{page}.{key}', _time(newer['changed_at']),
                                        newer['changed_by'], page, key, f'Settings version {newer["version"]}',
                                        read.text(page, key, then[key]), read.text(page, key, now[key])))
    return rows, out, 'changed_at'


def _pairs(rows):
    """[(a, b), ...] of a Version's list, whatever else is in it left out."""
    return [r for r in rows if isinstance(r, (list, tuple))] if isinstance(rows, list) else []


def _table(data, table, fields):
    """The rows of one table a save put in and took out, as [(values, 1 or -1)]. A page that replaces the whole list
    writes every row as taken out and put in again: those are no change."""
    count = {}
    for name, sign in (('added', 1), ('removed', -1)):
        for entry in _pairs(data.get(name)):
            if len(entry) > 1 and entry[0] == table and isinstance(entry[1], dict):
                row = tuple(str(entry[1].get(f) if entry[1].get(f) is not None else '') for f in fields)
                count[row] = count.get(row, 0) + sign
    return [(dict(zip(fields, row)), sign) for row, sign in sorted(count.items()) if sign]


def _saved(read, scope, ref, until, limit):
    """Frappe's own change history of the settings pages, the people and the sites."""
    doctypes = {'setting': list(read.page_of), 'person': ['User'], 'site': [SITE]}
    filters = {'ref_doctype': ['in', sum((doctypes[s] for s in SCOPES if scope in ('all', s)), [])],
               'creation': ['<=', until]}
    if ref and scope in ('person', 'site'):
        filters['docname'] = ref
    rows = frappe.get_all('Version', filters=filters, limit=limit, order_by='creation desc',
                          fields=['name', 'ref_doctype', 'docname', 'data', 'creation', 'owner'])
    out = []
    for row in rows:
        data = _loads(row['data'])
        made = _person if row['ref_doctype'] == 'User' else _site if row['ref_doctype'] == SITE else _page
        for number, fields in enumerate(made(read, row, data)):
            out.append(dict(_item(f'f{row["name"]}:{number}', _time(row['creation']), row['owner'], source=SAVED,
                                  **fields)))
    return rows, out, 'creation'


def _parts(changes):
    """[(field, before, after), ...] of a list of changed fields. Frappe keeps a text's line breaks as <br>."""
    return [(entry[0], *(re.sub(r'<br\s*/?>', '\n', v) if isinstance(v, str) else v for v in entry[1:]))
            for entry in _pairs(changes) if len(entry) == 3 and isinstance(entry[0], str)]


def _changed(data):
    return _parts(data.get('changed'))


def _rows_changed(data):
    """[(table, the row's number as the Desk shows it, field, before, after), ...]: rows edited where they stand."""
    return [(entry[0], entry[1] + 1, *part) for entry in _pairs(data.get('row_changed'))
            if len(entry) == 4 and isinstance(entry[1], int) for part in _parts(entry[3])]


def _page(read, row, data):
    page = read.page_of[row['ref_doctype']]
    if page not in ('app', 'face'):  # those two are in the settings versions
        for key, old, new in _changed(data):
            if (page, key) in read.settings:
                before, after = read.text(page, key, old), read.text(page, key, new)
                if before != after:
                    yield dict(scope='setting', what=(page, key), title=read.settings[(page, key)][1], page=page, key=key,
                               ref=f'{page}.{key}', before=before, after=after)
            else:
                yield dict(scope='setting', what=(page, key), title=_label(row['ref_doctype'], key), ref=page, page=page)
    if page == 'app':
        roles = {}
        for values, sign in _table(data, app_settings.MODULE_RULES, ('role', 'modules')):
            roles.setdefault(values['role'], {})[sign] = '\n'.join(app_settings._lines(values['modules']))
        for role, found in sorted(roles.items()):
            before, after = found.get(-1), found.get(1)
            if len(found) == 1:  # the role's whole row was put on the table or taken off it
                (sign, text), = found.items()
                before, after = _put(sign, text.replace('\n', ', '))
            yield dict(scope='setting', what=('app', app_settings.MODULE_RULES, role), page='app', ref='app',
                       title=_('Modules shown to the role {0}').format(role), before=before, after=after)
        for table, number, field, before, after in _rows_changed(data):  # says which row, not which role
            if table == app_settings.MODULE_RULES:
                yield dict(scope='setting', what=('app', table, number, field), page='app', ref='app',
                           title=_('Modules by role, row {0}: {1}').format(number, _label('Phone App Module Rule', field)),
                           before=admin_phone.as_text(before), after=admin_phone.as_text(after))


def _label(doctype, field):
    return frappe.get_meta(doctype).get_label(field) or field


def _role_title(name, role, given):
    return (_('{0}: role {1} given') if given else _('{0}: role {1} taken away')).format(name, role)


def _account_title(name, on):
    return (_('{0}: company system access turned on') if on else _('{0}: company system access turned off')).format(name)


def _person(read, row, data):
    """Only the roles and the account's switch; nothing else of a person's record is an admin's change to show here."""
    user, name = row['docname'], read.person(row['docname'])
    for key, _old, new in _changed(data):
        if key == 'enabled':
            yield dict(scope='person', what=(user.casefold(), 'account'), ref=user,
                       title=_account_title(name, str(new) in ('1', 'True')))
    for values, sign in _table(data, 'roles', ('role',)):
        yield dict(scope='person', what=(user.casefold(), 'role', values['role']), ref=user,
                   title=_role_title(name, values['role'], sign > 0))


def _put(sign, text):
    """(before, after) of somebody or something put on a list or taken off it, each saying which."""
    return (None, _('Put on: {0}').format(text)) if sign > 0 else (_('Taken off: {0}').format(text), None)


def _site(read, row, data):
    site = row['docname']

    def entry(label, before, after):
        return dict(scope='site', what=(site,), ref=site, title=f'{site}: {label}', before=before, after=after)
    for key, old, new in _changed(data):
        yield entry(_label(SITE, key), admin_phone.as_text(old), admin_phone.as_text(new))
    for values, sign in _table(data, 'members', ('user', 'team_role', 'department', 'verifier', 'enabled')):
        more = [values['team_role'], values['department']]
        if values['verifier']:
            more.append(_('checked by {0}').format(read.person(values['verifier'])))
        if values['enabled'] in ('0', 'False'):
            more.append(_('switched off'))
        text = f'{read.person(values["user"])} ({", ".join(m for m in more if m)})'
        yield entry(_label(SITE, 'members'), *_put(sign, text))
    for values, sign in _table(data, 'assets', ('asset',)):
        yield entry(_label(SITE, 'assets'), *_put(sign, values['asset']))
    for table, number, _field, before, after in _rows_changed(data):
        yield entry(_('{0}, row {1}').format(_label(SITE, table), number),
                    *(admin_phone.as_text(v) for v in (before, after)))


# ---------- the records with reasons ----------

def _requests(read, until, limit):
    rows = frappe.get_all(computer_changes.DOCTYPE, limit=limit, order_by='closed_at desc', filters={
        'closed_because': ['in', [computer_changes.SAVED, computer_changes.NOT_ME]], 'closed_at': ['<=', until]},
        fields=['name', 'user', 'setting_page', 'setting_key', 'before_value', 'new_value', 'reason', 'closed_because',
                'closed_at'])
    out = []
    for row in rows:
        page, key = row['setting_page'], row['setting_key']
        if (page, key) not in read.settings:
            continue
        found = _setting(read, f'c{row["name"]}', _time(row['closed_at']), row['user'], page, key, COMPUTER,
                         reason=row['reason'])
        if row['closed_because'] == computer_changes.SAVED:
            found.update(before=read.text(page, key, row['before_value']), after=read.text(page, key, row['new_value']))
        else:
            found.update(what=(page, key, 'stopped'),
                         title=_('{0}: change stopped with "Not me"').format(found['title']))
        out.append(found)
    return rows, out, 'closed_at'


def _split(subject, content, prefix):
    """(the line, its note or '', its reason) of a row written as `<prefix>: <line>` with `<note><line>. <reason>`; the
    reason is None when the line was cut at 140 characters or the two do not fit together."""
    line, note = subject[len(prefix) + 2:], ''
    found = NOTE.match(content)
    if found:
        note, content = found.group(0), content[found.end():]
    whole = len(subject) < 140 and content.startswith(line + '. ')
    return line, note, content[len(line) + 2:] if whole else None


def _logged(read, until, limit):
    prefixes = (admin_phone.RECORD, admin_tools.RECORD, computer_changes.RECORD, site_zones.RECORD)
    rows = frappe.get_all('Activity Log', filters={'creation': ['<=', until]}, limit=limit, order_by='creation desc',
                          or_filters=[['subject', 'like', f'{prefix}: %'] for prefix in prefixes],
                          fields=['name', 'subject', 'content', 'creation', 'user'])
    out = []
    for row in rows:
        subject, content = (html.unescape(str(row.get(f) or '')) for f in ('subject', 'content'))
        prefix = next((p for p in prefixes if subject.startswith(p + ': ')), None)
        if prefix is None or subject == f'{computer_changes.RECORD}: stopped with "Not me"':
            continue  # the second: its change request is kept and says which setting
        found = _read_line(read, prefix, subject, content)
        out.append(_item(f'a{row["name"]}', _time(row['creation']), row['user'], **found))
    return rows, out, 'creation'


def _read_line(read, prefix, subject, content):
    """One Activity Log line in the exact form its writer gives it, else as plain text."""
    line, note, reason = _split(subject, content, prefix)
    scope = {computer_changes.RECORD: 'setting', site_zones.RECORD: 'site', admin_tools.RECORD: 'person'}.get(prefix)
    if prefix == admin_phone.RECORD:
        found = SETTING.fullmatch(line)
        if found and (found.group(1), found.group(2)) in read.settings:
            page, key, values = found.groups()
            known = _setting(read, '', None, None, page, key, COMPUTER if note else KEY_PHONE, reason=reason)
            if reason is not None and values.count(' -> ') == 1:
                known['before'], known['after'] = (
                    read.text(page, key, '' if v == 'None' else _number(v)) for v in values.split(' -> '))
            return {k: v for k, v in known.items() if k not in ('id', 'at', 'user')}
        whole = reason is not None  # a name cut short is no name
        for pattern, made in ((ROLE, lambda m: dict(what=(m[1].casefold(), 'role', m[3]), title=_role_title(
                read.person(m[1]), m[3], m[2] == 'add'))), (ACCOUNT, lambda m: dict(
                what=(m[1].casefold(), 'account'), title=_account_title(read.person(m[1]), m[2] == 'on')))):
            found = whole and pattern.fullmatch(line)
            if found:
                return dict(made(found), scope='person', ref=found[1], source=KEY_PHONE, reason=reason)
        found = whole and SITE_SAVED.fullmatch(line)
        if found:
            return dict(scope='site', what=(found[1],), title=_('{0}: site setup saved').format(found[1]), ref=found[1],
                        source=KEY_PHONE, reason=reason)
        scope = 'site' if line.startswith(('save_site', 'create_shifts')) else 'setting' if line.startswith(
            'setting ') else 'person'
    if prefix == admin_tools.RECORD:
        found, steps = BLOCKED.fullmatch(line), STEPS.fullmatch(content)
        if found and steps and len(subject) < 140:
            return dict(scope=scope, what=(found[1].casefold(), 'blocked'), ref=found[1], source=KEY_PHONE,
                        title=_('{0}: blocked').format(read.person(found[1])), reason=steps[1])
    if prefix == site_zones.RECORD and reason is not None:
        found = SITE_SETTINGS.fullmatch(line)
        if found:
            return dict(scope=scope, what=(found[1],), title=line, ref=found[1], source='Activity Log', reason=reason)
    return dict(scope=scope, what=('line', subject), title=line, ref=None, source='Activity Log', reason=reason)


def _number(text):
    """A number as Python wrote it into the line (5.0) as the page shows it (5); any other text as it is."""
    try:
        return admin_phone.as_text(float(text)) if re.fullmatch(r'-?\d+\.\d+', text) else text
    except ValueError:
        return text


# ---------- one list ----------

def _other_value(record, line):
    """Whether both name a number as the new value, and not the same one: then they are two changes."""
    try:
        one, other = (float(str(i['after']).replace(',', '')) for i in (record, line))
    except ValueError:
        return False
    return one != other


def _merge(records, *told):
    """`records` with the reasons of `told` (lists of items, the surest first): a line about the same thing, by the same
    person, at most NEAR away is that change itself; one without a record stands alone. Two lines of one list are always
    two changes.
    ponytail: a site saved on the phone without any change leaves only its line; a change of that site in the Desk by the
    same person within NEAR then shows the line's reason. The line would have to name what changed to tell them apart."""
    index = {}
    for item in records:
        index.setdefault((item['scope'], item['what']), []).append(item)
    out = list(records)
    for lines in told:
        alone = []
        for line in lines:
            same = [r for r in index.get((line['scope'], line['what']), ()) if abs(r['at'] - line['at']) <= NEAR
                    and str(r['user']).casefold() == str(line['user']).casefold() and not _other_value(r, line)]
            if not same:
                alone.append(line)
                continue
            nearest = min(same, key=lambda r: abs(r['at'] - line['at']))['at']
            for record in same:
                if record['at'] == nearest:
                    record['reason'] = record['reason'] or line['reason']
                    if line['source'] == COMPUTER or record['source'] not in (COMPUTER, KEY_PHONE):
                        record['source'] = line['source']
        for line in alone:
            out.append(line)
            index.setdefault((line['scope'], line['what']), []).append(line)
    return out


def _gather(read, scope, ref, before, limit):
    """(every complete item before `before`, from where on older rows were left unread or None)."""
    until = before + NEAR
    found = [_versions(read, until, limit), _requests(read, until, limit)] if scope in ('all', 'setting') else [
        ([], [], None)] * 2
    found += [_saved(read, scope, ref, until, limit), _logged(read, until, limit)]
    horizon = max((_time(rows[-1][field]) for rows, _items, field in found if len(rows) >= limit), default=None)
    versions, requests, saved, logged = (items for _rows, items, _field in found)
    items = _merge(versions + saved, requests, logged)
    # Within NEAR of the horizon a line's other half may be unread: left for the next page.
    return [i for i in items if horizon is None or i['at'] > horizon + NEAR], horizon


def _cursor(text):
    newest = frappe.utils.now_datetime() + NEAR
    if text in (None, ''):
        return newest, ''
    at, _bar, id_ = str(text)[:300].partition('|')
    try:
        return min(datetime.datetime.fromisoformat(at).replace(tzinfo=None), newest), id_
    except ValueError:
        _refuse(_('This page of the history cannot be found. Open the history again.'), 'cursor_invalid')


def _undo(read, item):
    """The value to start a change with that puts back what was there: only for a plain setting that still has the value
    this change gave it. Never where the text shown is not the value itself: accounts are shown by name, a mail address
    is not shown, and an Activity Log line alone is a text Frappe may have cleaned."""
    page, key = item['page'], item['key']
    if key is None or item['before'] is None or item['after'] is None or item['before'] == item['after'] \
            or _holds_people(page, key) or item['id'].startswith('a') or read.plain(item['before']) != item['before']:
        return None
    _doctype, _label, default, owner_only = read.settings[(page, key)]
    if owner_only or not computer_changes._same(default, read.value_now(page, key), item['after']):
        return None
    return {'page': page, 'key': key, 'value': item['before']}


def _shown(read, item):
    """The one way out: every text goes through `plain` here, whichever record it came from."""
    return {'id': item['id'], 'at': str(item['at'])[:19], 'scope': item['scope'], 'title': read.plain(item['title']),
            'before': read.plain(item['before']), 'after': read.plain(item['after']), 'by': read.person(item['user']),
            'reason': read.plain(item['reason']) or None, 'source': item['source'], 'page': item['page'],
            'key': item['key'], 'undo': _undo(read, item)}


@frappe.whitelist(methods=['GET'])
@computer_changes.limited(600, 'GET')
def history(scope='all', ref=None, search=None, cursor=None):
    """The changes, newest first, PAGE at a time; `next` is the `cursor` of the page after, null at the end. `ref`: one
    setting (`page.key`), person or site. `search`: a text, taken letter by letter (% and _ are no wildcards), looked for
    in what is shown. A page may hold few items, or none, and still have a next one."""
    computer_changes.require_admin_computer()
    if scope not in ('all', *SCOPES):
        _refuse(_('This part of the history was not found. Open the history again.'), 'scope_unknown')
    ref, search = str(ref or '').strip(), str(search or '').strip()[:100].casefold()
    before, last = _cursor(cursor)
    read, limit, found = _Reader(), FETCH, []

    def wanted(item):
        return ((scope == 'all' or item['scope'] == scope) and (not ref or str(item['ref']).casefold() == ref.casefold())
                and (item['at'], item['id']) < (before, last))
    for _round in range(ROUNDS):
        items, horizon = _gather(read, scope, ref, before, limit)
        found = sorted(filter(wanted, items), key=lambda i: (i['at'], i['id']), reverse=True)
        shown = [_shown(read, i) for i in found]
        kept = [(i, s) for i, s in zip(found, shown) if not search or any(
            search in str(s[f] or '').casefold() for f in ('title', 'before', 'after', 'by', 'reason'))]
        if kept or horizon is None:
            break
        if horizon + NEAR < before:
            before, last, limit = horizon + NEAR, LAST, FETCH
        elif limit < MOST:
            limit *= 4
        else:  # ponytail: more than MOST rows within seconds (an import); the rest of those seconds is left out
            before, last, limit = horizon - NEAR, LAST, FETCH
    page = kept[:PAGE]
    if len(kept) > PAGE:
        after = f'{page[-1][0]["at"].isoformat()}|{page[-1][0]["id"]}'
    elif horizon is not None:
        after = f'{min(before, horizon + NEAR).isoformat()}|{LAST}'
    else:
        after = None
    return {'items': [s for _item_, s in page], 'next': after,
            'gaps': [{'what': _(what), 'why': _(why)} for _doctype, what, why in GAPS]}
