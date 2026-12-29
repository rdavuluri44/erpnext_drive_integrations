"""What an outside reader gets to see (P414): lists, one record, the ledger and attachments, always for the projects of the access.

Nothing here asks Frappe's rights: such an account has none. The limit stands in the question to the database itself, in one place each:

* `_seen` for records: a line counts with its own project, else with the record's; a record is seen when at least one line is, or, for a
  kind without lines, when its own project is one of them. A record without any project is never seen.
* `_ledger_where` for the ledger. ERPNext gives the lines for the party, the taxes and the bank the project of the record and the sum of all its lines
  (accounts_controller.get_gl_dict), so a voucher with anything of another project is left out as a whole (`_whole`).

`totals` adds up only lines that `_seen` lets through, so a total tells nothing that the reader could not add up from the records themselves.

Only fields named in rules.py are read. Drafts are not shown; cancelled records are, with their state. Where a record also has lines of other
projects, those lines, the sums over all lines, the project of the record and the attachments are left out, and `whole` is False. A record is
whole only when nothing of it belongs elsewhere: not its own project, not a line, not a row of any other table in it, and for a payment not one
of the records it pays (`_paid`), whatever kind they are.
"""
import frappe

from erpnext_drive_integrations.outside_access import rules


def _marks(name, values, params):
    """%(name0)s, %(name1)s, ... for IN; never empty, so never everything."""
    if not values:
        raise rules.Refused('outside_closed')
    params.update({f'{name}{i}': value for i, value in enumerate(values)})
    return ', '.join(f'%({name}{i})s' for i in range(len(values)))


def _type(doctype, kinds):
    spec = rules.TYPES.get(doctype) if isinstance(doctype, str) else None
    if not spec or spec['kind'] not in kinds:
        raise rules.Refused('outside_closed')
    return spec


def _line_project():
    return "COALESCE(NULLIF(r.`project`, ''), p.`project`, '')"


def _seen(doctype, spec, projects, params):
    marks = _marks('project', projects, params)
    where = 'p.`docstatus` IN (1, 2)'
    if spec['rows']:
        params['doctype'] = doctype
        where += (f" AND EXISTS (SELECT 1 FROM `tab{spec['rows']}` r WHERE r.`parent`=p.`name` AND r.`parenttype`=%(doctype)s"
                  f' AND {_line_project()} IN ({marks}))')
    else:
        where += f' AND p.`project` IN ({marks})'
    if spec.get('party'):
        where += f" AND p.`party_type` IN ({_marks('party', spec['party'], params)})"
    return where


def _days(field, first, last, params):
    where = ''
    if first:
        params['first'] = str(rules.day(first))
        where += f' AND {field}>=%(first)s'
    if last:
        params['last'] = str(rules.day(last))
        where += f' AND {field}<=%(last)s'
    return where


def _find(spec, text, params):
    text = ' '.join(str(text or '').split())[:rules.SEARCH_LONGEST]
    if not text:
        return ''
    params['text'] = '%' + text.replace('|', '||').replace('%', '|%').replace('_', '|_') + '%'
    fields = ['name', *(field for field in ('customer_name', 'supplier_name', 'party_name') if field in spec['head'])]
    return ' AND (' + ' OR '.join(f"p.`{field}` LIKE %(text)s ESCAPE '|'" for field in fields) + ')'


def _group(doctype, spec, by):
    """The question's words for one of rules.GROUPS or SORTS; never words of the caller."""
    fields = {'name': 'p.`name`', 'day': f"p.`{spec['day']}`", 'month': f"SUBSTR(p.`{spec['day']}`, 1, 7)", 'status': "COALESCE(p.`status`, '')", 'project': _line_project(),
              'party': "COALESCE(p.`party`, '')" if doctype == 'Payment Entry' else f"COALESCE(p.`{spec['head'][0]}`, '')"}
    return fields[by]


def _only(doctype, spec, only, projects, params):
    """(the rest of the question, the projects) for the records behind one total. `only`: {by, value}. Cancelled ones are in no total, so not here either."""
    if only is None:
        return '', projects
    by, value = (only.get('by'), only.get('value')) if isinstance(only, dict) else (None, None)
    if by not in rules.GROUPS or not isinstance(value, str) or len(value) > 140:
        raise rules.Refused('outside_closed')
    if by == 'project':
        if value not in projects:
            raise rules.Refused('outside_closed')
        return ' AND p.`docstatus`=1', [value]
    params['only'] = value
    return f' AND p.`docstatus`=1 AND {_group(doctype, spec, by)}=%(only)s', projects


def records(doctype, projects, kinds, first=None, last=None, text=None, start=0, limit=rules.PAGE, sort='day', down=True, only=None):
    """{total, items}: one page of a list. The count is of the same question, so it tells of nothing else."""
    spec, params = _type(doctype, kinds), {}
    if sort not in rules.SORTS:
        raise rules.Refused('outside_closed')
    more, projects = _only(doctype, spec, only, projects, params)
    where = _seen(doctype, spec, projects, params) + more + _days(f"p.`{spec['day']}`", first, last, params) + _find(spec, text, params)
    way = 'DESC' if down else 'ASC'
    total = frappe.db.sql(f'SELECT COUNT(*) FROM `tab{doctype}` p WHERE {where}', params)[0][0]
    fields = ', '.join(f'p.`{field}`' for field in ('name', 'docstatus', spec['day'], *spec['head']))
    params.update(limit=int(limit), start=max(0, int(start)))
    items = frappe.db.sql(f"SELECT {fields} FROM `tab{doctype}` p WHERE {where} ORDER BY {_group(doctype, spec, sort)} {way}, p.`name` {way} LIMIT %(limit)s OFFSET %(start)s",
                          params, as_dict=True)
    return {'total': int(total), 'items': [dict(row) for row in items]}


def totals(doctype, by, projects, kinds, most, first=None, last=None, text=None):
    """[{value, title, currency, count, amount}]: the sums of the lines that may be seen, by currency; cancelled records are left out. Above the limit nothing is
    shown, so no list of totals is of a part. Not for payments: their amounts are no lines."""
    spec, params = _type(doctype, kinds), {}
    if not spec['rows'] or by not in rules.GROUPS:
        raise rules.Refused('outside_closed')
    where = _seen(doctype, spec, projects, params) + _days(f"p.`{spec['day']}`", first, last, params) + _find(spec, text, params)
    marks, value = _marks('project', projects, params), _group(doctype, spec, by)
    title = f"MAX(p.`{spec['head'][1]}`)" if by == 'party' else value
    params['doctype'] = doctype
    rows = [dict(row) for row in frappe.db.sql(
        f"SELECT {value} AS `value`, {title} AS `title`, p.`currency` AS `currency`, COUNT(DISTINCT p.`name`) AS `count`, SUM(r.`amount`) AS `amount`"
        f" FROM `tab{doctype}` p JOIN `tab{spec['rows']}` r ON r.`parent`=p.`name` AND r.`parenttype`=%(doctype)s"
        f" WHERE {where} AND p.`docstatus`=1 AND {_line_project()} IN ({marks}) GROUP BY {value}, p.`currency` ORDER BY {value}, p.`currency` LIMIT {int(most) + 1}", params, as_dict=True)]
    if len(rows) > most:
        raise rules.Refused('too_many_rows')
    return rows


def record(doctype, name, projects, kinds):
    """One record, or Refused: the same answer for one that is not there and one that may not be seen."""
    spec, params = _type(doctype, kinds), {}
    where = _seen(doctype, spec, projects, params)
    params['name'] = str(name or '')
    fields = ', '.join(f'p.`{field}`' for field in ('name', 'docstatus', 'project', spec['day'], *spec['head'], *spec['whole']))
    found = frappe.db.sql(f'SELECT {fields} FROM `tab{doctype}` p WHERE p.`name`=%(name)s AND {where}', params, as_dict=True)
    if len(found) != 1 or found[0]['name'] != params['name']:
        raise rules.Refused('outside_closed')
    head, lines, whole = dict(found[0]), [], True
    if spec['rows']:
        params = {'name': head['name'], 'doctype': doctype}
        marks = _marks('project', projects, params)
        table = f"FROM `tab{spec['rows']}` r JOIN `tab{doctype}` p ON p.`name`=r.`parent` WHERE r.`parent`=%(name)s AND r.`parenttype`=%(doctype)s"
        fields = ', '.join(f'r.`{field}`' for field in spec['line'])
        lines = [dict(row) for row in frappe.db.sql(
            f'SELECT {fields}, {_line_project()} AS project {table} AND {_line_project()} IN ({marks}) ORDER BY r.`idx` LIMIT {rules.MOST_ROWS_OF_A_RECORD}',
            params, as_dict=True)]
        every = frappe.db.sql(f'SELECT COUNT(*) {table}', {'name': head['name'], 'doctype': doctype})[0][0]
        whole = int(every) == len(lines)
    if doctype == 'Payment Entry':
        lines, all_seen = _paid(head['name'], projects, kinds)
        whole = whole and all_seen
    whole = whole and not _elsewhere(doctype, head['name'], spec, projects)
    if head['project'] not in projects:
        whole = whole and not head['project']
        head['project'] = None
    if not whole:
        for field in spec['whole']:
            head.pop(field)
    return {'doctype': doctype, 'head': head, 'lines': lines, 'whole': whole}


def _elsewhere(doctype, name, spec, projects):
    """Whether a row of another table of this record (taxes, deductions, packed items, hours) names a project that is not of the access."""
    for field in frappe.get_meta(doctype).get_table_fields():
        if field.options == spec['rows'] or not frappe.get_meta(field.options).has_field('project'):
            continue
        params = {'name': name, 'doctype': doctype}
        marks = _marks('project', projects, params)
        if frappe.db.sql(f"SELECT 1 FROM `tab{field.options}` r WHERE r.`parent`=%(name)s AND r.`parenttype`=%(doctype)s"
                         f" AND COALESCE(r.`project`, '') NOT IN ('', {marks}) LIMIT 1", params):
            return True
    return False


def _paid(name, projects, kinds):
    """(the records a payment is for, only those that may be opened too; whether these are all of them and each is seen as a whole)."""
    found, whole = [], True
    for row in frappe.db.sql('SELECT `reference_doctype`, `reference_name`, `allocated_amount` FROM `tabPayment Entry Reference`'
                             " WHERE `parent`=%(name)s AND `parenttype`='Payment Entry' ORDER BY `idx`", {'name': name}, as_dict=True):
        try:
            seen = record(row['reference_doctype'], row['reference_name'], projects, kinds)
        except rules.Refused:
            whole = False
            continue
        whole = whole and seen['whole']
        found.append(dict(row))
    return found, whole


# ---------- the ledger ----------

def _whole(doctype, marks):
    """The question whether the record `p` of this kind has nothing of another project: what `record` calls whole. Kinds of the access do not count here."""
    rows, parts = rules.LEDGER_ROWS[doctype], [f"COALESCE(p.`project`, '') IN ('', {marks})"]
    if rows:
        mine = f"SELECT 1 FROM `tab{rows}` r WHERE r.`parent`=p.`name` AND r.`parenttype`='{doctype}'"
        parts += [f'EXISTS ({mine} AND {_line_project()} IN ({marks}))', f'NOT EXISTS ({mine} AND {_line_project()} NOT IN ({marks}))']
    else:
        parts[0] = f'p.`project` IN ({marks})'
    for field in frappe.get_meta(doctype).get_table_fields():
        if field.options != rows and frappe.get_meta(field.options).has_field('project'):
            parts.append(f"NOT EXISTS (SELECT 1 FROM `tab{field.options}` r WHERE r.`parent`=p.`name` AND r.`parenttype`='{doctype}' AND COALESCE(r.`project`, '') NOT IN ('', {marks}))")
    if doctype == 'Payment Entry':          # everything it pays is whole too, and is one of these kinds
        paid = ' OR '.join(f"(f.`reference_doctype`='{kind}' AND EXISTS (SELECT 1 FROM `tab{kind}` p WHERE p.`name`=f.`reference_name` AND p.`docstatus` IN (1, 2) AND {_whole(kind, marks)}))"
                           for kind in rules.TYPES if kind != doctype)
        parts.append(f"NOT EXISTS (SELECT 1 FROM `tabPayment Entry Reference` f WHERE f.`parent`=p.`name` AND f.`parenttype`='{doctype}' AND NOT ({paid}))")
    return ' AND '.join(parts)


def _ledger_where(projects, first, last, params, only=None):
    """`only`: one of the projects. Whether a voucher is whole is asked with all of them."""
    marks = _marks('project', projects, params)
    whole = ' OR '.join(f"(g.`voucher_type`='{kind}' AND EXISTS (SELECT 1 FROM `tab{kind}` p WHERE p.`name`=g.`voucher_no` AND {_whole(kind, marks)}))" for kind in rules.LEDGER_VOUCHERS)
    if only:
        params['only'] = only
    vouchers = _marks('voucher', rules.LEDGER_VOUCHERS, params)
    parties = _marks('party', rules.LEDGER_PARTIES, params)
    payers = _marks('payer', rules.TYPES['Payment Entry']['party'], params)
    return (f"g.`project` IN ({marks}){' AND g.`project`=%(only)s' if only else ''} AND ({whole}) AND g.`is_cancelled`=0 AND g.`voucher_type` IN ({vouchers})"
            f" AND COALESCE(g.`party_type`, '') IN ({parties})"
            f" AND (g.`voucher_type`<>'Payment Entry' OR EXISTS (SELECT 1 FROM `tabPayment Entry` e WHERE e.`name`=g.`voucher_no` AND e.`party_type` IN ({payers})))"
            + _days('g.`posting_date`', first, last, params))


def ledger(projects, kinds, most, first=None, last=None, project=None):
    """The lines of the ledger that belong to these projects. Above the limit nothing is shown, so no sum is of a part."""
    if 'ledger' not in kinds:
        raise rules.Refused('outside_closed')
    if project and project not in projects:
        raise rules.Refused('outside_closed')
    params = {}
    where = _ledger_where(projects, first, last, params, project)
    total = int(frappe.db.sql(f'SELECT COUNT(*) FROM `tabGL Entry` g WHERE {where}', params)[0][0])
    if total > most:
        raise rules.Refused('too_many_rows')
    fields = ', '.join(f'g.`{field}`' for field in rules.LEDGER)
    rows = [dict(row) for row in frappe.db.sql(f'SELECT {fields} FROM `tabGL Entry` g WHERE {where} ORDER BY g.`posting_date`, g.`voucher_no`, g.`name` LIMIT {int(most)}',
                                               params, as_dict=True)]
    return {'total': len(rows), 'items': rows, 'debit': sum(row['debit'] or 0 for row in rows), 'credit': sum(row['credit'] or 0 for row in rows)}


# ---------- attachments ----------

def attachments(doctype, seen):
    """What hangs on a record that is seen as a whole: [{file, title}]. A paper of a record with lines of other projects shows those too."""
    if not seen['whole']:
        return []
    rows = frappe.get_all('File', filters={'attached_to_doctype': doctype, 'attached_to_name': seen['head']['name'], 'is_folder': 0},
                          fields=['name', 'file_name', 'file_url', 'file_size'], order_by='creation asc', limit=100)
    return [{'file': row['name'], 'title': row['file_name']} for row in rows
            if str(row['file_url'] or '').startswith(('/private/files/', '/files/'))
            and str(row['file_name'] or '').lower().endswith((*rules.PICTURES, '.pdf')) and int(row['file_size'] or 0) <= rules.FILE_BYTES]
