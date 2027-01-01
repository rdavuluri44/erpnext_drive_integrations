"""What administrators do, as facts for the owner (P398): what is written down, the week's comparison, the agreed texts.

No Frappe here. The texts are the owner's agreed ones (27 December 2026), word for word.
"""
import csv
import io
import json
import re
import zipfile
from datetime import date, datetime, timedelta
from math import ceil
from pathlib import Path
from statistics import median
from urllib.parse import unquote

from erpnext_drive_integrations.custom_hr import personal_rules

LINE, STATE = 'Admin Record Line', 'Admin Record State'
KEEP_DAYS = (365, 180, 3650)   # default, least, most; the least is the shortest time the law allows for logs
# Far more than usual: so many times the person's usual day, never below the floor, and from the upper limit on always. NEW is for
# somebody with too few earlier days. Each: default, least, most.
MANY_TIMES, MANY_LEAST, MANY_NEW, MANY_LINES = (5, 2, 20), (200, 50, 2000), (500, 200, 2000), (2000, 200, 10000)
# The same for the records opened, exported or deleted.
ROWS_LEAST, ROWS_NEW, ROWS_LINES = (1000, 200, 5000), (2000, 500, 5000), (5000, 1000, 20000)
USUAL_DAYS, USUAL_NEEDS = 28, 5   # the days looked back, and on how many of them the person must have done something
LEAST_DAYS = KEEP_DAYS[1]
AGAIN_SECONDS = 60             # the same refused try, or the same record opened again, within this time is one
FLOOD, FLOOD_SECONDS = 600, 600   # more lines than this of one person in ten minutes: repeats are counted, not written one by one
EARLIER_WEEKS, ENOUGH_WEEKS = 8, 4
OFTEN = 3                      # refused tries of one kind in a week that move from "Refused" to "Please ask"
NIGHT = (22, 5)

# The records of what people did. Frappe's Error Log is not one: it holds faults of programs, and keeps its own days.
LOGS = frozenset({'Version', 'Activity Log', 'Permission Log', 'Access Log', 'Deleted Document', 'Console Log', 'Log Settings',
                  'API Request Log', 'Route History', 'View Log', 'Thin Client Web Log', LINE, STATE})

# Personal records by the words of the page. Which kinds are personal is the one list of custom_hr/personal_rules.py; beside it
# only the rows of a salary slip, which are read through their own kind, and health insurance.
PRIVATE = {**dict.fromkeys((*personal_rules.TYPES, *personal_rules.FACE_TYPES, 'Employee', 'Employee Health Insurance'), 'personnel'),
           'Salary Slip': 'salary', 'Salary Detail': 'salary', 'Bank Details Change Request': 'bank'}
# An administrator sees the name, department and phone of a person: opening Employee is daily work, a refusal there is not.
OPEN_TO_ADMINISTRATORS = frozenset({'Employee'})
WHATS = ('salary', 'bank', 'id_paper', 'personnel', 'report', 'owner', 'records', 'other')
# Who may do what: a change of one of these is counted apart.
ACCOUNTS = frozenset({'User', 'Has Role', 'Role', 'Role Profile', 'Module Profile', 'User Type', 'User Group', 'User Permission', 'DocPerm',
                      'Custom DocPerm', 'Custom Role', 'DocShare', 'User Invitation', 'OAuth Client', 'Social Login Key', 'LDAP Settings'})

# Frappe undoes what such a request wrote in the database, unless the function commits itself. So a call by GET that is not in QUIET
# is written down like any other; a page or a record asked for by GET is reading.
READING = frozenset({'GET', 'HEAD', 'OPTIONS', 'QUERY'})
QUIET = frozenset(line for line in Path(__file__).with_name('quiet_calls.txt').read_text(encoding='utf-8').splitlines()
                  if line and not line.startswith('#'))
RIGHTS = re.compile(r'^frappe\.(core\.(page\.permission_manager|doctype\.(user|role|role_profile|user_permission|user_invitation)|api\.user_invitation)|'
                    r'share|twofactor)\.|\.(admin_role_set|admin_user_enable|administrator_\w+|installed_(give|take|confirm)|owner_role_set|person_(un)?block|end_other_sessions)$')
APPROVE = re.compile(r'(^|_)(approve|decide|reject|apply_workflow)(_|$)')
PASS_RECORD = 'PC Browser Block'   # a 24-hour pass is saved on this record, with its end
SETTING = re.compile(r'(^|_)settings?_(set|save|change)|(^|_)(set|save|change|update)_\w*settings?($|_)')
DELETE = re.compile(r'^(delete|remove|clear|trash|purge|bulk_delete)')
EXPORT = re.compile(r'export|download_(multi_pdf|template|report|backup)')
OPEN = {'frappe.desk.form.load.getdoc', 'frappe.client.get', 'frappe.client.get_value', 'frappe.utils.print_format.download_pdf',
        'frappe.www.printview.get_html_and_style'}
MANY = {'frappe.desk.reportview.get', 'frappe.desk.reportview.get_list', 'frappe.client.get_list', 'frappe.desk.query_report.run',
        'frappe.desk.query_report.get_data_for_custom_field', 'frappe.desk.listview.get_assignee_groups'}
# Calls that run the function their caller names: {call: (where its name stands, its first argument, its second)}. That function is
# what was done. `run_doc_method` names a method of a document instead.
INNER = {'frappe.model.mapper.make_mapped_doc': ('method', 'source_name', None), 'frappe.model.mapper.map_docs': ('method', 'source_names', None),
         'frappe.desk.treeview.get_all_nodes': ('tree_method', 'doctype', 'parent'),
         'frappe.desk.search.search_link': ('query', 'doctype', 'txt'), 'frappe.desk.search.search_widget': ('query', 'doctype', 'txt'),
         'frappe.client.validate_link_and_fetch': ('query', 'doctype', 'docname'),
         'frappe.handler.upload_file': ('method', None, None), 'upload_file': ('method', None, None),
         'erpnext.manufacturing.doctype.workstation.workstation.update_job_card': ('method', None, None)}
# A method of a document. Frappe's own call, and ours in front of it, take `dt` and `dn`, else `docs`; that of its second interface
# takes `document`; that of Insights `docs`. What else stands beside them is not looked at.
ON_DOCUMENT = frozenset({'run_doc_method', 'runserverobj'})
SECOND = 'frappe.api.v2.run_doc_method'
# Frappe's door for AI tools: what a tool does, as the request it stands for. The rest of it only describes.
TOOL_DOOR = '/api/v2/mcp'
TOOLS = {'list_documents': 'GET', 'count_documents': 'GET', 'get_document': 'GET', 'create_document': 'POST', 'update_document': 'PUT',
         'delete_document': 'DELETE', 'call_method': 'POST', 'call_document_method': 'POST'}
TOOLS_TELL = frozenset({'search_doctypes', 'get_doctype_schema', 'search_methods', 'get_method_schema', 'list_document_methods'})
DOOR_TELLS = frozenset({'initialize', 'ping', 'server/discover', 'tools/list', 'notifications/initialized',
                        'resources/list', 'resources/read', 'resources/directory/read', 'skills/list', 'skills/get'})
# A quiet call that names a personal kind of record opened one. Not these: they show its fields, its rights, a link's title or one's
# own screen, nothing that stands in a record.
NAMES_ONLY = frozenset('''
frappe.desk.search.search_link frappe.desk.search.search_widget frappe.desk.search.get_link_title
frappe.desk.form.load.getdoctype frappe.desk.listview.get_list_settings frappe.model.utils.user_settings.get frappe.model.utils.user_settings.save
frappe.client.has_permission frappe.client.get_doc_permissions frappe.client.is_document_amended frappe.realtime.has_permission frappe.share.get_users
frappe.model.workflow.can_cancel_document frappe.model.workflow.get_common_transition_actions frappe.model.workflow.get_transitions
frappe.desk.doctype.dashboard_chart.dashboard_chart.get_charts_for_user frappe.desk.doctype.dashboard_chart.dashboard_chart.get_parent_doctypes
frappe.desk.doctype.number_card.number_card.get_cards_for_user frappe.desk.doctype.kanban_board.kanban_board.get_kanban_boards
frappe.desk.doctype.global_search_settings.global_search_settings.get_global_search_field_options
frappe.desk.doctype.list_view_settings.list_view_settings.get_default_listview_fields frappe.desk.doctype.custom_html_block.custom_html_block.get_custom_blocks_for_user
frappe.desk.doctype_settings.settings_map.get_settings_map frappe.desk.doctype_settings.settings_map.has_settings_map
frappe.desk.form.grid_import.get_column_map frappe.desk.form.linked_with.get_linked_doctypes frappe.printing.page.print.print.get_print_settings_to_show
frappe.custom.doctype.custom_field.custom_field.get_fields_label frappe.custom.doctype.customize_form.customize_form.get_orphaned_columns
frappe.custom.doctype.customize_form.customize_form.get_link_filters_from_doc_without_customisations
frappe.core.doctype.data_import.data_import.get_import_fields frappe.core.doctype.doctype.doctype.get_row_size_utilization
frappe.core.doctype.user_permission.user_permission.check_applicable_doc_perm frappe.core.doctype.user_permission.user_permission.get_applicable_for_doctype_list
frappe.core.page.permission_manager.permission_manager.get_permissions frappe.core.page.permission_manager.permission_manager.get_standard_permissions
frappe.contacts.address_and_contact.filter_dynamic_link_doctypes frappe.automation_engine.api.get_automation_capabilities
frappe.email.doctype.email_template.email_template.get_email_templates frappe.studio.api.get_doctype_fields frappe.studio.api.get_sort_fields
hrms.api.get_doctype_fields hrms.api.get_doctype_states hrms.api.get_permitted_fields_for_write hrms.api.get_workflow
erpnext_drive_integrations.custom_hr.api.phone_request_status'''.split())
NAMES_A_KIND = re.compile(r'doctype|(^|_)doc_type$|^document_type$|^dt$|^docs?$|^reference_type$')
# Calls that hand out a file, or what stands in it, by names that do not say so.
FILES = {'erpnext_drive_integrations.' + name for name in ('file_links.erp_files.read', 'file_links.api.fetch', 'file_links.api.chat_file', 'drive_store.api.file',
                                                          'file_links.mail_files.open', 'file_links.mail_files.received',
                                                          'onboarding.respond.document_pdf')} | {'frappe.core.api.file.get_spreadsheet_preview'}
BANK = {'hrms.hr.page.employee_profile.employee_profile.get_bank_number', 'erpnext_drive_integrations.custom_hr.pay_privacy.get_bank_number'}
BEFORE = frozenset({'delete', 'rights', 'export'})             # written before the act too
# Each one written with its name, also in a flood; so is every personal record that was opened (`whole`).
WHOLE = frozenset({'delete', 'rights', 'export', 'console', 'pass', 'tamper', 'approve', 'setting', 'file'})


def _json(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


def _word(value):
    return str(value)[:140] if isinstance(value, (str, int)) and not isinstance(value, bool) and value != '' else None


def about(form, call=''):
    """What a call names: [(kind of record or None, name or None)], the one it acts on first, and how many records it lists.
    Never anything else of it. A document handed in (`doc`) is what gets saved, whatever `doctype` says beside it."""
    ran, method = call.partition(':')[:2]
    if method and ran.rpartition('.')[2] in ON_DOCUMENT:
        if form.get('dt') and ran != SECOND and not ran.startswith('insights.'):
            return [(_word(form.get('dt')), _word(form.get('dn')) or _word(form.get('dt')))], None
        one = _json(form.get('document' if ran == SECOND else 'docs'))
        one = one if isinstance(one, dict) else {}
        return [(_word(one.get('doctype')), _word(one.get('name')))], None
    found, given = [], [each for key in ('doc', 'docs', 'document') for each in _several(_json(form.get(key))) if isinstance(each, dict)]
    names = _json(form.get('items') or form.get('names') or form.get('docnames'))
    names = names if isinstance(names, list) else []

    def add(doctype, name):
        if _word(doctype) and (_word(doctype), _word(name)) not in found:
            found.append((_word(doctype), _word(name)))
    name = form.get('name') or form.get('dn') or form.get('docname') or (names[0] if names else None)
    plain = (form.get('doctype') or form.get('dt') or ('permission_manager' in call and form.get('parent')), name)
    for each in given:
        if each.get('doctype') not in [kind for kind, _ in found]:
            add(each.get('doctype'), each.get('name') or each.get('docname'))
    # A name beside a document of the same kind, not given: the same record.
    add(plain[0], plain[1] or next((n for kind, n in found if kind == plain[0]), None))
    add(form.get('report_name') or form.get('report'), None)
    listed = len(names) or (len(given) if len(given) > 1 else None)
    return found or [(None, _word(name))], listed


def _several(value):
    return value if isinstance(value, list) else [value]


def _personal_kind(form):
    """The first personal kind of record that a call names: beside its name, in the document or in the filters it was given."""
    def look(values, deeper):
        for key, value in values.items():
            if isinstance(value, str) and value in PRIVATE and value not in OPEN_TO_ADMINISTRATORS and NAMES_A_KIND.search(str(key)):
                return value
            value = _json(value) if deeper else value
            found = look(value, False) if deeper and isinstance(value, dict) else next(
                (each[0] for each in value if isinstance(each, list) and len(each) > 2 and isinstance(each[0], str) and each[0] in PRIVATE and
                 each[0] not in OPEN_TO_ADMINISTRATORS), None) if deeper and isinstance(value, list) else None
            if found:
                return found
        return None
    return look(form, True)


def whole(act):
    return act['kind'] in WHOLE or act['kind'] in ('open', 'list') and act['what'] in PERSONAL


def _handed(form, name, first, second):
    """What the function `name` was given by a call that runs it, in the words of `about`."""
    given = {key: value for key, value in form.items() if key not in (first, second)}
    one, more = form.get(first), form.get(second)
    parsed = _json(one)
    if isinstance(parsed, dict) or isinstance(parsed, list) and any(isinstance(each, dict) for each in parsed):
        given['doc'] = parsed
    elif isinstance(parsed, list):
        given['names'] = parsed
    elif first == 'doctype' or name.startswith('frappe.client.') or name in OPEN or name in MANY:
        given.update({key: value for key, value in (('doctype', one), ('name', more)) if value})
    elif one:
        given['name'] = one
    return given


def _follow(verb, call, form):
    """(kind, call, form, the call it came through) of what really runs."""
    last, quiet = re.split('[./]', call)[-1], call
    if last in ON_DOCUMENT:
        last = _word(form.get('method')) or ''
        quiet = f'{about(form, call + ":")[0][0][0]}:{last}'
        return _kind(verb, call, last, quiet), f'{call}:{last}'[:140], form, None
    kind = _kind(verb, call, last, quiet)
    where, first, second = INNER.get(call) or (None, None, None)
    name = where and form.get(where)
    if not name:
        return kind, call, form, None
    if not isinstance(name, str):
        return 'change', call, form, None
    given, last = _handed({k: v for k, v in form.items() if k != where}, name, first, second), name.rpartition('.')[2]
    # One that names a function again takes that name from another place of the form than when it is called itself.
    inner = 'change' if name in INNER or last in ON_DOCUMENT else _kind(verb, name, last, name)
    return (kind, call, form, None) if inner is None else (inner, name[:140], given, call)


def _kind(verb, call, last, quiet):
    if verb == 'OPTIONS':   # Frappe answers it before it looks at the call
        return None
    if call in OPEN or call in BANK:
        return 'open'
    if call in MANY:
        return 'list'
    if quiet in QUIET:
        return None
    if 'system_console' in call or last in ('execute_code', 'console_execute'):
        return 'console'
    if EXPORT.search(last):
        return 'export'
    if last.startswith('download') or call in FILES:
        return 'file'
    if RIGHTS.search(call):
        return 'rights'
    return next((kind for pattern, kind in ((DELETE, 'delete'), (APPROVE, 'approve'), (SETTING, 'setting')) if pattern.search(last)), 'change')


METHOD = re.compile(r'/api/(?:v1/)?method/([^/]+)(?:/.*)?|/api/v2/method/(?:([^/]+)/)?([^/]+)/?', re.DOTALL)
RECORD = re.compile(r'/api/(?:v\d/)?(?:resource|document)/([^/]+)(?:/(.+?))??(?:/method/([^/]+))?/?', re.DOTALL)


def _tool(form):
    """(verb, method, record, form) of one request at the door for AI tools, or None when it only asks what there is. `method` and
    `record` as METHOD and RECORD find them in a path."""
    if form.get('method') in DOOR_TELLS:
        return None
    asked = form.get('params') if isinstance(form.get('params'), dict) else {}
    tool, given = asked.get('name'), asked.get('arguments') if isinstance(asked.get('arguments'), dict) else {}
    if form.get('method') != 'tools/call' or not isinstance(tool, str) or tool not in TOOLS:
        return None if isinstance(tool, str) and tool in TOOLS_TELL else ('POST', None, None, {})
    args = given.get('args' if tool.startswith('call_') else 'data')
    args = {key: value for key, value in (args if isinstance(args, dict) else {}).items() if key != 'cmd'}
    if tool == 'call_method':
        return 'POST', (None, _word(given.get('method')) or '', None, None), None, args
    name = str(given['name']) if given.get('name') not in (None, '') else None
    return TOOLS[tool], None, (None, _word(given.get('doctype')) or '', name, _word(given.get('method')) if tool == 'call_document_method' else None), args


def act(verb, path, form, status, is_single=lambda doctype: False, personal_report=lambda name: False):
    """What one request was, or None when it is nothing to write down: {'kind', 'what', 'call', 'type', 'name', 'rows'}, and where
    it applies 'also' (what else it named), 'path' (when a `cmd` ran instead of it) and 'failed'. A refusal is always written;
    reading only where it is personal or a record of what people did; any other call that is not in QUIET counts as a change, by GET
    too, also when it ended with an error. A call that runs the function its caller names is what that function is."""
    form = asked = form if hasattr(form, 'get') else {}
    door = False
    path = unquote(path or '/')
    # Frappe runs `cmd` first, whatever the path says.
    call, method, record = str(form.get('cmd') or '')[:140], None, None
    if not call:
        method, record = METHOD.fullmatch(path), RECORD.fullmatch(path)
        door = path.rstrip('/') == TOOL_DOOR and verb == 'POST'
        if door:
            tool = _tool(form)
            if tool is None and status not in (401, 403):
                return None
            verb, method, record, form = tool or ('POST', None, None, {})
        call = SECOND if not door and method and method[3] == 'run_doc_method' and not method[2] else method and (method[1] or (f'{method[2]}/{method[3]}' if method[2] else method[3])) or ''
    kind = through = None
    if call:
        kind, call, form, through = _follow(verb, call, form)
        personal = kind is None and verb != 'OPTIONS' and (through or call) not in NAMES_ONLY and _personal_kind(form)
    named, listed = about(form, call)
    if method and method[2]:
        named.insert(0, (_word(method[2]), None))
    doctype, name = named[0]
    if record:
        named = [(_word(record[1]), _word(record[2]))] + [each for each in named if each[0] and each[0] != record[1]]
        doctype, name = named[0]
        runs = verb not in ('PUT', 'PATCH', 'DELETE') and (record[3] or name and (form.get('run_method') or verb == 'POST' and form.get('method')))
        call = _word(runs) or 'resource'
        kind = _kind(verb, call, call, f'{doctype}:{call}') if runs else None
        # Beside what the method did, its answer carries the record.
        kind = kind or ('open' if name else 'list' if verb in READING else 'change') if runs or verb in READING else 'delete' if verb == 'DELETE' else 'change'
    elif not call and path.startswith(('/private/files/', '/backups/')):
        kind, call, name = 'file', path.split('/')[1], path[-140:]
    elif not call and path.startswith('/printview'):
        kind, call = 'open', 'printview'
    elif call:
        if kind == 'file':
            name = name or _word(form.get('file_url') or form.get('fid'))
        if personal:   # it says something of such a record, though it is a quiet call
            kind = 'open'
            if doctype != personal:
                doctype = personal
                named.insert(0, (doctype, name))
        if call in BANK:
            doctype, name = 'Employee', _word(form.get('employee'))
    else:
        kind = None if verb in READING else 'change'
    kinds = [each for each, _ in named if each]
    if kind in ('change', 'delete') and ACCOUNTS.intersection(kinds):
        kind = 'rights'
    if kind == 'change' and any(is_single(each) for each in kinds):
        kind = 'setting'
    if kind == 'change' and doctype == PASS_RECORD and (_json(form.get('doc') or form.get('docs')) or form).get('pass_until'):
        kind = 'pass'
    failed = status >= 400 and status not in (401, 403)
    kind = 'refused' if status in (401, 403) else None if failed and kind in ('open', 'list', 'file') else kind
    if kind is None:
        return None
    # Every kind it names, so that a harmless one beside it hides nothing.
    report = _word(form.get('report_name') or form.get('report'))
    whats = [PRIVATE[each] for each in kinds if each in PRIVATE and (kind == 'refused' or each not in OPEN_TO_ADMINISTRATORS)]
    whats += ['bank'] if call in BANK else ['report'] if report and personal_report(report) else []
    whats += ['records'] if LOGS.intersection(kinds) else []
    what = 'owner' if '.owner_api.' in call or '.admin_record.' in call else whats[0] if whats else None
    if kind in ('open', 'list') and not what:
        return None
    others = ', '.join(' '.join(filter(None, each)) for each in named if each[0] and each != (doctype, name))
    more = {'also': others[:140], 'path': path[:140] if asked.get('cmd') and path != '/' else None, 'failed': failed,
            'through': f'{TOOL_DOOR}, {through}' if door and through else TOOL_DOOR if door else through}
    return dict({'kind': kind, 'what': what or 'other', 'call': (call or path)[:140], 'type': doctype, 'name': name, 'rows': listed},
                **{key: value for key, value in more.items() if value})


def rows(answer):
    """How many rows an answer carries, as a number only."""
    if not hasattr(answer, 'get'):
        return None
    for found in (answer.get('docs'), answer.get('message'), answer.get('data')):
        if isinstance(found, dict):
            found = next((found[k] for k in ('values', 'result', 'data') if isinstance(found.get(k), (list, tuple))), None)
        if isinstance(found, (list, tuple)):
            return len(found)
    if answer.get('type') == 'csv' or str(answer.get('filename')).endswith(('.csv', '.xlsx')):
        return _file_rows(answer.get('filecontent') or answer.get('result'))
    return None


def _file_rows(content):
    """The rows of an exported file, without its heading: Frappe answers an Excel or a CSV file."""
    try:
        if isinstance(content, bytes) and content[:2] == b'PK':
            number, end = 0, b''
            with zipfile.ZipFile(io.BytesIO(content)) as book, book.open('xl/worksheets/sheet1.xml') as sheet:
                while part := sheet.read(1 << 20):
                    number += len(re.findall(rb'<row[ >]', end + part))
                    end = part[-4:]   # shorter than what is looked for
        elif isinstance(content, (bytes, str)) and content:
            number = sum(1 for _ in csv.reader(io.StringIO(content if isinstance(content, str) else content.decode('utf-8', 'replace'), newline='')))
        else:
            return None
    except Exception:  # noqa: BLE001 - another kind of file
        return None
    return max(0, number - 1)


# ---------- the week ----------

def monday(day):
    return day - timedelta(days=day.weekday())


def moment(at):
    return f'{at:%A} at {at:%H:%M}'


def _days_of(window, first):
    """The days of this week on which a window was open, `window` being its first and last day; the week when they are not known."""
    begin, end = window or (first, first + timedelta(days=6))
    begin, end = max(begin, first), min(end, first + timedelta(days=6))
    return days_text(begin, end) if begin <= end else week_text(first)


def week_text(first):
    return days_text(first, first + timedelta(days=6))


def days_text(first, last):
    if first == last:
        return day_text(first)
    return f'{first.day}{"" if first.month == last.month else f" {first:%B}"} to {last.day} {last:%B}'


def day_text(value):
    value = value if isinstance(value, date) else date.fromisoformat(value)
    return f'{value.day} {value:%B}'


ONE_MANY = {'approve': ('1 approval', '{n} approvals'), 'pass': ('1 pass with a reason', '{n} passes with a reason'),
            'setting': ('1 setting changed', '{n} settings changed'), 'delete': ('1 record deleted', '{n} records deleted'),
            'export': ('1 report exported', '{n} reports exported'), 'file': ('1 file downloaded', '{n} files downloaded'),
            'change': ('1 record changed', '{n} records changed'), 'rights': ('1 change of accounts and rights', '{n} changes of accounts and rights'),
            'console': ('the console used once', 'the console used {n} times'), 'log': ('1 log opened', '{n} logs opened'),
            'failed': ('1 action ended with an error', '{n} actions ended with an error')}
TRIED = {'salary': ('a salary slip', 'salary slips'), 'bank': ('bank details', 'bank details'), 'id_paper': ('an ID paper', 'ID papers'),
         'personnel': ('a personnel record', 'personnel records'), 'report': ('a report with personal data', 'reports with personal data'),
         'owner': ("the owner's page", "the owner's page"), 'records': ('a log', 'logs')}
TRIED_OTHER = 'tried {times} to do something else that is not allowed.'
FLOODED = 'did more than {n} actions within ten minutes on {moment}.'
PERSONAL = ('salary', 'bank', 'id_paper', 'personnel', 'report')
# Unusual: at least this many in the week, and more than three times this person's highest week before, the busiest one left out:
# one busy week does not raise the line for the eight that follow.
UNUSUAL = {'export': (5, 'exported {n} reports this week. Usually {usual}.'), 'delete': (10, 'deleted {n} records this week. Usually {usual}.'),
           'setting': (10, 'changed {n} settings this week. Usually {usual}.')}
FILES_LEAST, TIMES_MORE = 50, 3


def _times(n):
    return {1: 'once', 2: 'twice'}.get(n, f'{n} times')


def _times_done(each):
    return each.get('times') or 1


def _rows_done(each):
    """The records an act touched: a list of 400 is 400."""
    return ((each.get('rows') or 1) - each.get('had', 0)) * _times_done(each)


def _sums(acts):
    found = {}
    for each in acts:
        kind = 'failed' if each.get('failed') and each['kind'] != 'refused' else \
            'log' if each['kind'] in ('open', 'list') and each['what'] == 'records' else each['kind']
        found[kind] = found.get(kind, 0) + (each.get('rows') or 1 if kind == 'delete' else 1) * _times_done(each)
    return found


def _counting(acts, number):
    """(act, account, number) of what counts for "far more than usual": not what other parts told, nor the data moving in a window the
    owner opened. A refused try counts there too."""
    for each in acts:
        who = each.get('behind') or each.get('user')
        if who and each.get('kind') != 'told' and (not each.get('window') or each['kind'] in NOT_MOVING + ('refused', 'tamper')):
            n = number(each)
            if n:
                yield each, who, n


def _records(each):
    return _rows_done(each) if each['kind'] in ('open', 'list', 'export', 'delete') else 0


# What is counted: acts, and records opened, exported or deleted. One export of 9,000 rows is one act and 9,000 records.
COUNTED = {'by': _times_done, 'rows': _records}


def per_account(acts, kind):
    """{account: how many}."""
    by = {}
    for _, who, n in _counting(acts, COUNTED[kind]):
        by[who] = by.get(who, 0) + n
    return by


def events(acts, kind):
    """[(moment, account, how many)], oldest first."""
    return sorted((each['at'], who, n) for each, who, n in _counting(acts, COUNTED[kind]))


def stretches(events):
    """The parts of `events` that are looked at: each calendar day, and the 24 hours with the most when they go over midnight."""
    days = {}
    for each in events:
        days.setdefault(each[0].date(), []).append(each)
    best, most, start, n = [], 0, 0, 0
    for end, each in enumerate(events):
        n += each[2]
        while each[0] - events[start][0] >= timedelta(days=1):
            n -= events[start][2]
            start += 1
        if n > most:
            best, most = events[start:end + 1], n
    return [*days.values(), *([best] if best and best[0][0].date() != best[-1][0].date() else [])]


def usual(day, lines, kind, start, floor=0):
    """{account: its usual day} as known at the end of `day`, `lines` being {day: closing line} of this day and the 28 before it. It is the
    middle one of the days with any act in 28 days, the busiest fifth left out. With too few there, as after a pause, the line before
    says what was known. It is never more than twice that of 28 days before, or twice `start` when none was known then (`floor`: a
    lower one counts as this), so nobody raises their own in a few days."""
    near, one = {}, timedelta(days=1)
    for back in range(USUAL_DAYS):
        for who, n in ((lines.get(day - back * one) or {}).get(kind) or {}).items():
            near.setdefault(who, []).append(n)
    kept = lambda back: ((lines.get(day - back * one) or {}).get('usual') or {}).get(kind) or {}
    known, before = dict(kept(1)), kept(USUAL_DAYS)
    for who, numbers in near.items():
        if len(numbers) >= USUAL_NEEDS:
            numbers.sort()
            known[who] = min(median(numbers[:-ceil(len(numbers) / 5)]), 2 * max(before.get(who, start), floor))
    return known


def measured(by):
    """The accounts of {account: number} whose usual day counts: those that did a quarter or more, so that one act of a seldom used
    account alarms nobody. An account that did much alone is judged alone as well."""
    whole = sum(by.values())
    return [who for who, n in by.items() if 4 * n >= whole] or [max(by, key=by.get)]


def many_from(known, times, least, new, most):
    """From which number a day is far more than usual, `known` being the usual day."""
    return min(most, max(least, new if known is None else times * known))


def settle(acts):
    """Without the lines written before an act whose end is written too. One whose end never came stays, and counts as done."""
    ended = {a['begun'] for a in acts if a.get('begun') and not a.get('intent')}
    return [a for a in acts if not (a.get('intent') and a.get('begun') in ended)]


def _counted(acts):
    sums = _sums(acts)
    said = [one if sums[kind] == 1 else many.format(n=sums[kind]) for kind, (one, many) in ONE_MANY.items() if sums.get(kind)]
    return [', '.join(said) + '.'] if said else []


def _nights(acts):
    # `case`: a step of a question about one personal record; somebody else may have done it.
    return len({(a['at'] - timedelta(hours=NIGHT[1])).date() for a in acts if a['kind'] != 'case' and a['at'].hour >= NIGHT[0] or a['at'].hour < NIGHT[1]})


def _usual(numbers):
    return sorted(numbers)[len(numbers) // 2]


def _highest(numbers):
    return sorted(numbers)[-2] if len(numbers) > 1 else max(numbers)


def _approved(act, name):
    """One personal record that was approved for this administrator (agreed by the owner, 27 December 2026)."""
    record = TRIED.get(act['what'], TRIED['personnel'])[0]
    if act.get('whose'):
        record = f"{act['whose']}'s {re.sub('^an? ', '', record)}"
    return f'{name} read {record} on {moment(act["at"])}.'.strip() + (f' {act["by"]} approved it.' if act.get('by') else '')


def whole_weeks(first, since):
    """How many whole weeks were recorded before the week of `first`, the record having begun on the day `since`."""
    return max(0, (first - monday(since + timedelta(days=6))).days // 7) if since else 0


def page(acts, first, since, name='', windows=None):
    """One administrator's week: {heading: [sentence, ...]}, only facts. `acts`: this person's lines with `at` in the site's
    time; `first`: the Monday; `since`: the day the record began."""
    weeks = {}
    for each in settle(acts):
        weeks.setdefault(monday(each['at'].date()), []).append(each)
    mine = sorted(weeks.get(first, []), key=lambda a: a['at'])
    inside = [a for a in mine if a.get('window') and a['kind'] not in ('refused', 'tamper')]
    week = [a for a in mine if a not in inside]
    earlier = [[a for a in weeks.get(first - timedelta(weeks=n), []) if not a.get('window')]
               for n in range(1, min(EARLIER_WEEKS, whole_weeks(first, since)) + 1)]
    ask = [f'tried to change the records on {moment(a["at"])}. It was refused.' for a in week if a['kind'] == 'tamper']
    unusual, refused, opened, cases = [], [], {}, {}
    for each in mine:   # one record that the HR Head, or the owner, approved for them: one line for each case, also in a window
        if each['kind'] == 'open' and each.get('case'):
            cases.setdefault(each['case'], each)
    for each in week:
        # Should not be possible any more; if it was, the owner sees it. `case`: this one record was approved, and stands under Normal.
        if each['kind'] in ('open', 'list', 'export') and each['what'] in PERSONAL and not each.get('case'):
            opened.setdefault((each['what'], each['at'].date()), []).append(each)
    for (what, _day), found in opened.items():
        n, (one, many) = sum(_rows_done(a) for a in found), TRIED[what]
        ask.append(f'opened {one if n == 1 or one == many else f"{n} {many}"} on {moment(found[0]["at"])}.')
    for what, (one, many) in TRIED.items():
        n = sum(_times_done(a) for a in week if a['kind'] == 'refused' and a['what'] == what)
        if n >= OFTEN:
            ask.append(f'tried {n} times to open {many}. It was refused.')
        elif n:
            refused.append(f'tried {_times(n)} to open {one}.')
    n = sum(_times_done(a) for a in week if a['kind'] == 'refused' and a['what'] == 'other')
    if n:
        refused.append(TRIED_OTHER.format(times=_times(n)))
    floods = {}
    for each in week:
        if each.get('flood'):
            floods.setdefault(each['at'].date(), each['at'])
    unusual += [FLOODED.format(n=FLOOD, moment=moment(when)) for when in floods.values()]
    if len(earlier) >= ENOUGH_WEEKS:
        sums, before = _sums(week), [_sums(w) for w in earlier]
        if sums.get('file', 0) >= FILES_LEAST and sums['file'] > TIMES_MORE * _highest([b.get('file', 0) for b in before]):
            days = {}
            for each in week:
                if each['kind'] == 'file':
                    days[each['at'].date()] = days.get(each['at'].date(), 0) + _times_done(each)
            top = max(sorted(days), key=days.get)
            unusual.append(f'downloaded {days[top]} files on {top:%A}. No reason given.')
        for kind, (least, sentence) in UNUSUAL.items():
            n, others = sums.get(kind, 0), [b.get(kind, 0) for b in before]
            if n >= least and n > TIMES_MORE * _highest(others):
                unusual.append(sentence.format(n=n, usual=_usual(others)))
        n, others = _nights(week), [_nights(w) for w in earlier]
        if n >= 2 and n > _highest(others):
            usual = _usual(others)
            unusual.append(f'worked at night on {n} days, between 22:00 and 05:00. Usually {f"on {usual}" if usual else "never"}.')
    # Data moving is one line. Rights, approvals, passes and the console are no data moving: they are counted as always.
    moved = {}
    for each in inside:
        if each['kind'] not in NOT_MOVING and not each.get('case'):
            moved[each['window']] = moved.get(each['window'], 0) + _rows_done(each)
    normal = _counted(week + [a for a in inside if a['kind'] in NOT_MOVING]) + [
        MOVING.format(days=_days_of((windows or {}).get(window), first), n='1 action' if n == 1 else f'{n} actions') for window, n in moved.items()]
    found = {'Please ask': ask, 'Unusual': unusual, 'Normal': normal + [_approved(a, name) for a in cases.values()], 'Refused': refused}
    return {heading: lines for heading, lines in found.items() if lines}


TEXTS = {
    'off': 'The weekly report is off. Tell the administrators in writing first, then turn it on.',
    'ask_on': 'Were all administrators told in writing that their actions are recorded?',
    'on_now': 'The weekly report is on. The first one comes on Monday.',
    'nothing': 'Nothing was recorded for {name} this week.',
    'too_little': 'There is too little to compare with yet.',
    'failed': 'The report could not be opened. Try again.',
    'monday': 'The weekly report on the administrators is ready. Open it in the Desk.',
    'numbers': 'Record of {day}: {count} actions. Check number {number}.',
    'tamper': '{name} tried to change the records about administrators on {moment}. It was refused.',
    'missing': 'The record of {day} is missing. Call the person who runs the server.',
    'lost': 'Something administrators did could not be recorded. Call the person who runs the server.',
    'many_lines': '{name} did {n} things on {day}, far more than usual. Please ask why.',
    'changed': 'The records about administrators were changed. Call the person who runs the server.',
    'turned_on': 'The weekly report was turned on.',
    'turned_off': 'The weekly report was turned off.',
}


def text(code, **values):
    return TEXTS[code].format(**values)


# ---------- what others decided ----------

# Agreed by the owner on 27 December 2026: the page with its headings and this pattern of sentences. The code of an event: under which
# heading, and the sentence.
NOT_COMPLETE = 'Not complete'
SAID_TITLE = 'Who was let in, {week}'
SAID_LOST = 'This page is not complete. Call the person who runs the server.'
MAILBOXES, SIGN_IN, SETTINGS = 'Mailboxes', 'Sign-in service', 'Settings'
PASSES, INSTALLED = 'Browser passes', 'Administrators and heads'
LINKS = ' Open invitations for: {links}.'
LINKS_SHOWN = False   # a proposal the owner has not seen: not shown before it is agreed
AREAS = INSTALLED     # a heading of their own, 'Departments, projects and groups', is proposed and not agreed
OUTSIDE = INSTALLED   # a heading of their own is not agreed
SAID = {
    'line_mailbox_shared': (MAILBOXES, '{by} let {name} open the shared mailbox {mailbox}.{why}'),
    'line_mailbox_left': (MAILBOXES, '{by} let {name} read {box}, who has left, until {until}.{why}'),
    'line_mailbox_emergency': (MAILBOXES, '{by} let {name} read {box}, as an emergency, until {until}.{why}'),
    'line_mailbox_ended': (MAILBOXES, '{name} can no longer open {box}. It ended by itself.'),
    'line_mailbox_listed': (MAILBOXES, '{by} put {mailbox} on the list of shared mailboxes.'),
    'line_mailbox_closed': (MAILBOXES, '{by} closed the mailbox {mailbox} for {name}.'),
    'line_mailbox_own': (MAILBOXES, '{by} approved {mailbox} as the own mailbox of {name}.'),
    'line_mailbox_unknown': (MAILBOXES, '{name} was given the mailbox {mailbox} on the mail server. The HR Head did not decide this.'),
    'line_mailbox_asked': (MAILBOXES, '{by} asked the owner not to tell {whose} yet that {name} opened the mailbox.{why}'),
    'line_mailbox_held': (MAILBOXES, '{by} decided that {whose} is not told until {value} that {name} opened the mailbox.{why}'),
    'line_mailbox_again': (MAILBOXES, '{whose} still does not know that {name} opened the mailbox. The time is over, and the owner was asked again.'),
    'line_mailbox_released': (MAILBOXES, '{by} decided that {whose} is told that {name} opened the mailbox.'),
    'line_mailbox_untold': (MAILBOXES, '{whose} could not be told yet that {name} opened the mailbox. We keep trying.'),
    'line_mailbox_gone': (MAILBOXES, '{whose} has left and was not told that {name} opened the mailbox.'),
    'line_mailbox_extended': (MAILBOXES, '{by} let {name} read {box}, who has left, longer, until {until}.{why}'),
    'line_mailbox_successor': (MAILBOXES, '{by} decided that people who write to {whose}, who has left, are told to write to {name}.'),
    'line_mailbox_nobody': (MAILBOXES, '{by} decided that people who write to {whose}, who has left, are told no other address.'),
    'line_mailbox_off': (MAILBOXES, '{whose} has left. {mailbox} takes no mail and sends none.'),
    'line_mailbox_back': (MAILBOXES, '{whose} is back. {mailbox} takes mail and sends again.'),
    'line_mailbox_when': (SETTINGS, '{by} changed when people hear that their mailbox was opened in an emergency: {value}.'),
    'notice_content_mailbox': (SIGN_IN, '{by} gave {name} the mailbox {value} as their own.{used}'),
    'notice_content_username': (SIGN_IN, '{by} gave {name} the sign-in name {value}.{used}'),
    'notice_content_email': (SIGN_IN, '{by} gave {name} the mail address {value}.{used}'),
    'notice_content_chat': (SIGN_IN, '{by} gave {name} the chat name {value}.{used}'),
    'notice_content_groups': (SIGN_IN, '{by} changed the groups of {name}. They are now: {value}.'),
    'notice_content_account': (SIGN_IN, '{by} changed the account of {name}, or its password.'),
    'notice_content_setup': (SIGN_IN, '{by} changed the sign-in service: {name}.'),
    'notice_content_secret': (SIGN_IN, '{by} looked at or renewed a secret key of the sign-in service.'),
    'line_full_rights_ended': (SIGN_IN, "{name}'s full rights have ended. {changes}{open}"),
    # P414: proposed on 28 December 2026 and not agreed; no such access can be asked for before they are (outside_access/texts.py).
    'line_outside_in': (OUTSIDE, '{firm} ({count} people) reads projects {projects} until {last}. Asked by {asked}, confirmed by {confirmed}, approved by {approved}.'),
    'line_outside_out': (OUTSIDE, '{firm}: ended. {opened} records opened.'),
    'line_late': (NOT_COMPLETE, 'The record of {day} was closed more than a day late.'),
    'line_pass': (PASSES, '{by} gave {name} a pass for normal browsers until {until}.{why}'),
    'line_installed_on_administrator': (INSTALLED, '{by} chose {name} as administrator.'),
    'line_installed_on_hr_head': (INSTALLED, '{by} chose {name} as HR Head.'),
    'line_installed_on_department_head': (INSTALLED, '{by} chose {name} as head of {department}.'),
    'line_installed_off_administrator': (INSTALLED, '{by}: {name} is no longer administrator.'),
    'line_installed_off_hr_head': (INSTALLED, '{by}: {name} is no longer HR Head.'),
    'line_installed_off_department_head': (INSTALLED, '{by}: {name} is no longer head of {department}.'),
    'line_area_switch_on': (AREAS, '{by} switched on that only the top person of a department or project lets people in.'),
    'line_area_switch_off': (AREAS, '{by} switched off that only the top person of a department or project lets people in.'),
    'line_area_afresh': (AREAS, 'The list of who was let in was lost and begun afresh on the server.'),
    'line_area_changed': (AREAS, '{by} changed the {part} of {name}: {before} to {after}.'),
    'line_area_changed_more': (AREAS, '{by} changed {count} more of them on that day.'),
    'line_area_room': (AREAS, '{by} confirmed what the chat room {group} belongs to.'),
    'line_area_own_department': (AREAS, '{by} (head of {department}) confirmed {name} in {department}.'),
    'line_area_not_department': (AREAS, '{by} (head of {department}) did not confirm {name} in {department}.'),
    'line_area_own_project': (AREAS, '{by} (project manager of project {project}) confirmed {name} in project {project}.'),
    'line_area_not_project': (AREAS, '{by} (project manager of project {project}) did not confirm {name} in project {project}.'),
    'line_area_own_group': (AREAS, '{by} confirmed {name} at the site {group}.'),
    'line_area_not_group': (AREAS, '{by} did not confirm {name} at the site {group}.'),
    'line_area_own_level': (AREAS, '{by} confirmed {name} as {level}.'),
    'line_area_not_level': (AREAS, '{by} did not confirm {name} as {level}.'),
    'line_area_own_manager': (AREAS, '{by} confirmed {name} as project manager of project {manager}.'),
    'line_area_not_manager': (AREAS, '{by} did not confirm {name} as project manager of project {manager}.'),
    'line_area_in_department': (INSTALLED, '{by} (head of {department}) let {name} into {department}.'),
    'line_area_off_department': (AREAS, '{by} (head of {department}) took {name} out of {department}.'),
    'line_area_no_department': (AREAS, '{by} (head of {department}) did not let {name} into {department}.'),
    'line_area_over_department': (AREAS, '{name} can no longer see {department}. It ended by itself.'),
    'line_area_in_project': (AREAS, '{by} (project manager of project {project}) let {name} into project {project}.'),
    'line_area_off_project': (AREAS, '{by} (project manager of project {project}) took {name} out of project {project}.'),
    'line_area_no_project': (AREAS, '{by} (project manager of project {project}) did not let {name} into project {project}.'),
    'line_area_over_project': (AREAS, '{name} can no longer see project {project}. It ended by itself.'),
    'line_area_in_group': (AREAS, '{by} let {name} into {group}.'),
    'line_area_off_group': (AREAS, '{by} took {name} out of {group}.'),
    'line_area_no_group': (AREAS, '{by} did not let {name} into {group}.'),
    'line_area_over_group': (AREAS, '{name} can no longer see {group}. It ended by itself.'),
}
ROLES = {'hr_head': 'HR Head', 'owner': 'owner', 'administrator': 'administrator', 'server': 'on the server'}
MOVING = 'Set-up and data moving, {days}: {n}.'   # what an administrator did in a window the owner opened
NOT_MOVING = ('rights', 'approve', 'pass', 'console')
LIST_WAITS = 'You have not confirmed the list of heads and administrators yet. Open it on your phone.'


def doer(values):
    """Whose act it was: the name, and as what (`role`, which the part that kept the event says)."""
    role = ROLES.get(values.get('role'))
    return (values.get('by') or 'Somebody') + (f' ({role})' if role else '')


def _sentence(at, code, values):
    (heading, sentence), one_line = SAID[code], lambda value: ' '.join(str(value).split())
    given = {key: one_line(value) for key, value in values.items() if value not in (None, '')}
    end = datetime.fromtimestamp(int(given['until']), at.tzinfo) if 'until' in given else at + timedelta(hours=int(given.get('hours') or 0))
    if 'day' in given:
        given['day'] = day_text(given['day'])
    if 'count' in given:
        n = int(given['count'])
        given['changes'] = 'Nothing was changed.' if n == 0 else '1 change was made.' if n == 1 else f'{n:,} changes were made.'
    given['open'] = LINKS.format(links=given['links']) if LINKS_SHOWN and 'links' in given else ''
    words = dict.fromkeys(('name', 'mailbox', 'value', 'department', 'whose', 'project', 'group', 'manager', 'level', 'part', 'before', 'after'), 'not known')
    words.update(given, by=doer(given), why=f' Reason: {given["reason"]}' if 'reason' in given else '',
                 used=f' Also used by: {given["others"]}.' if 'others' in given else '',
                 box='the mailbox ' + (f'of {given["whose"]}' if 'whose' in given else given.get('mailbox', 'not known')),
                 until=moment(end) if end - at < timedelta(days=7) else day_text(end.date()))
    return heading, sentence.format(**words)


def said(events, whole=True, waits=False):
    """[{heading, lines}] of (local moment, code, values), each line with its moment and whose act it was. `waits`: the owner
    has not confirmed the list of heads and administrators."""
    parts = {}
    for at, code, values in sorted(events, key=lambda each: each[0]):
        if code not in SAID:
            whole = False
            continue
        try:
            heading, line = _sentence(at, code, values)
        except (KeyError, TypeError, ValueError, OverflowError, OSError):   # one that is damaged takes no other away
            whole = False
            continue
        parts.setdefault(heading, []).append(f'{moment(at)}: {line}')
    if not whole:
        parts.setdefault(NOT_COMPLETE, []).append(SAID_LOST)
    if waits:
        parts.setdefault(INSTALLED, []).append(LIST_WAITS)
    order = [h for h in dict.fromkeys(h for h, _ in SAID.values()) if h != NOT_COMPLETE] + [NOT_COMPLETE]
    return [{'heading': heading, 'lines': parts[heading]} for heading in order if heading in parts]


def keep_days(value, among=KEEP_DAYS):
    """The site config's number, never below the least; anything that is no number is the default."""
    default, least, most = among
    return max(least, min(most, value)) if isinstance(value, int) and not isinstance(value, bool) else default


def shown(at):
    return at.strftime('%Y-%m-%d %H:%M:%S') if isinstance(at, datetime) else str(at)[:19]


# ---------- what does not fit ----------

def runs(numbers):
    """Numbers that follow each other as one break: ['changed:<first>:<last>']."""
    found = []
    for number in sorted(set(numbers)):
        if found and found[-1][1] == number - 1:
            found[-1][1] = number
        else:
            found.append([number, number])
    return [f'changed:{first}:{last}' for first, last in found]


def not_told(problems, told):
    """The problems the owner has not heard of. A part of a break told before (its old lines are deleted day by day) is no news."""
    known = sorted([int(n) for n in p.split(':')[1:]] for p in told if p.startswith('changed:'))
    new = []
    for problem in problems:
        if problem.startswith('changed:'):
            first, last = map(int, problem.split(':')[1:])
            for a, b in known:
                first = b + 1 if a <= first <= b else first
            if first <= last:
                new.append(problem)
        elif problem not in told:
            new.append(problem)
    return new
