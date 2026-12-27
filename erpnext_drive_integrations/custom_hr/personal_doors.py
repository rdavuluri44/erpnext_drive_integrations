"""Frappe's own forms that would show an administrator a hidden value (owner, 27 December 2026: no administrator sees personal data).

Levels and rights hold for lists, forms and reports. These places read the whole record on their own instead:

* **Names.** A series, a naming rule or `autoname` may name a field, and its value then stands in the name of every new record, which
  everybody reads. No hidden field goes into a name; of a personal record type only the fields in `NAMING`. The preview of a series
  took its example from the last record, whatever it was; it gets none now.
* **Previews** of a notification or web hook run on the form as it was sent, so the check at saving (`personal_data.guard_about`) never saw it.
* **Audit Trail** compares two records without asking for a right. A **heatmap** counts past every right, also through a link, and Frappe keeps
  the result of a chart for whoever asks next. The **next record** can be asked for by the order of any field. A **workflow**'s condition gets the whole record.
* **RQ Job** lists the arguments of every job. A **personal data download** can be asked for in another person's name.

Read in Frappe 16.63.1: look again at every upgrade (docs/upstream-customizations.md, FRAPPE-NEW-SITE).
"""
import hashlib
import json
import re

import frappe

from erpnext_drive_integrations.custom_hr import personal_rules as rules

# What may stand in the name of a personal record. Everything else in one is a person's.
NAMING = frozenset({'naming_series', 'employee', 'company', 'department', 'branch', 'posting_date', 'payroll_date', 'payroll_period', 'start_date', 'end_date',
                    'from_date', 'to_date'})
# Custom fields that the apps we install make themselves (Payment Integration Utils, India Compliance), with the source they ship: the
# bank details of a payment stand on level 7, the driver's name on an invoice is printed. With another source they are told of.
OF_THE_APPS = {('Payment Entry', 'party_bank_account_no'): 'party_bank_account.bank_account_no',
               ('Payment Entry', 'party_bank_ifsc'): 'party_bank_account.branch_code',
               **{(about, 'driver_name'): 'driver.full_name' for about in ('Purchase Invoice', 'Purchase Receipt', 'Sales Invoice')}}
FOUND = 'personal_doors_found'      # in the database: what the record was told of last


def _may():
    from erpnext_drive_integrations.custom_hr import administrators
    return administrators._may()


def _refuse():
    from erpnext_drive_integrations.custom_hr import administrators
    administrators.refuse('server_only')


def _closed(about):
    """Whether such a record is shown by none of these forms, to somebody who does not see everybody's records."""
    from erpnext_drive_integrations.custom_hr import personal_data
    return about in personal_data.SENT or about in rules.HIDDEN or about in rules.CHILDREN


def _sees_all():
    from erpnext_drive_integrations.custom_hr import personal_data
    return _may() or personal_data.sees_all()


# ---------- names ----------

def names_hidden(about, series):
    """Whether this series, prefix or `autoname` puts a hidden value into the name."""
    words = set(re.findall(r'\w+', str(series or ''))) - NAMING
    if not any(rules.hidden_field(about, word) for word in words):
        return False
    meta = frappe.get_meta(about)
    return any(rules.hidden_field(about, word) and meta.has_field(word) for word in words)


def names_with(about, field, what, value):
    """The same for a Property Setter: `autoname` of the record type, or the choices of its series."""
    return (what == 'autoname' or field == 'naming_series' and what in ('options', 'default')) and names_hidden(about, value)


def guard_naming_rule(doc, method=None):
    if _may():
        return
    before = doc.get_doc_before_save()
    for each in (doc, before) if before else (doc,):
        about = each.get('document_type')
        if about in rules.RIGHTS or about in rules.HIDDEN or names_hidden(about, ' '.join(
                [str(each.get('prefix') or ''), *(str(row.get('field') or '') for row in each.get('conditions') or [])])):
            _refuse()


class NamingPreview:
    """Mixed into Document Naming Settings: the example shows the series itself."""

    def _fetch_last_doc_if_available(self):
        return None


# ---------- previews, comparisons, lists ----------

def _may_read(about, name):
    """Asked, not thrown by Frappe: its own sentence would stand beside ours."""
    if not frappe.get_doc(about, name).has_permission('read'):
        _refuse()


def _may_preview(doc, field, name):
    from erpnext_drive_integrations.custom_hr import personal_data
    if _may():
        return
    personal_data.guard_about(doc)
    if _closed(doc.get(field)):
        _refuse()
    _may_read(doc.get(field), name)


class NotificationPreview:
    @frappe.whitelist()
    def preview_meets_condition(self, preview_document):
        _may_preview(self, 'document_type', preview_document)
        return super().preview_meets_condition(preview_document)

    @frappe.whitelist()
    def preview_message(self, preview_document):
        _may_preview(self, 'document_type', preview_document)
        return super().preview_message(preview_document)

    @frappe.whitelist()
    def preview_subject(self, preview_document):
        _may_preview(self, 'document_type', preview_document)
        return super().preview_subject(preview_document)


class WebhookPreview:
    @frappe.whitelist()
    def preview_meets_condition(self, preview_document):
        _may_preview(self, 'webhook_doctype', preview_document)
        return super().preview_meets_condition(preview_document)

    @frappe.whitelist()
    def preview_request_body(self, preview_document):
        _may_preview(self, 'webhook_doctype', preview_document)
        return super().preview_request_body(preview_document)


class Comparison:
    """Mixed into Audit Trail."""

    @frappe.whitelist()
    def compare_document(self):
        about = self.get('doctype_name')
        if _closed(about) and not _sees_all():
            _refuse()
        self.validate()
        if not _may():
            for name in self.get_amended_documents():
                _may_read(about, name)
        return super().compare_document()


class Jobs:
    """Mixed into RQ Job: a job carries the record, the mail or the person's data it works on, and so does the text of its error."""

    def load_from_db(self):
        super().load_from_db()
        if not _may():
            self.arguments = self.exc_info = None

    @classmethod
    def get_list(cls, filters=None, start=0, page_length=20, order_by='creation desc', fields=None, as_list=False, **more):
        rows = super().get_list(filters=filters, start=start, page_length=page_length, order_by=order_by, fields=fields, as_list=False, **more)
        if not _may():
            for row in rows:
                row['arguments'] = row['exc_info'] = None
        return [[row.get(each) if isinstance(each, str) else None for each in fields or ['name']] for row in rows] if as_list else rows


def guard_download(doc, method=None):
    """Personal Data Download Request: everybody asks for their own data. Another person's holds their mails and printed reports."""
    if doc.get('user') != frappe.session.user and not _may():
        _refuse()


def guard_workflow(doc, method=None):
    """A condition and a computed value get the whole record. Of the types that administrators read in part, none is computed with."""
    about = doc.get('document_type')
    if about in rules.HIDDEN and not _may() and (
            any(row.get('condition') for row in doc.get('transitions') or [])
            or any(row.get('evaluate_as_expression') or row.get('update_field') in rules.HIDDEN[about] for row in doc.get('states') or [])):
        _refuse()


# What every record has and everybody who reads it may know.
EVERY_RECORD = frozenset({'name', 'creation', 'modified', 'modified_by', 'owner', 'idx', 'docstatus'})


def _readable(about, parent=None):
    """The fields this person reads, by their exact names: the database takes PAN_NUMBER for pan_number."""
    return EVERY_RECORD | set(frappe.get_meta(about).get_permitted_fieldnames(parenttype=parent, permission_type='read'))


@frappe.whitelist()
def next_record(doctype, value, prev, filters=None, sort_order='desc', sort_field='creation'):
    """In place of `frappe.desk.form.utils.get_next`."""
    if not isinstance(sort_field, str) or sort_field not in _readable(doctype) and not (_sees_all() and frappe.get_meta(doctype).has_field(sort_field)):
        _refuse()
    from frappe.desk.form import utils
    return utils.get_next(doctype, value, prev, filters=filters, sort_order=sort_order, sort_field=sort_field)


def _plain_filters(about, filters):
    """Whether these filters name only fields of this record type (or of a table in it) that this person reads. Frappe counts a heatmap past
    every right, and takes `link.field` for a field of the linked record. A shape we do not know is a no."""
    try:
        filters = frappe.parse_json(filters) if isinstance(filters, str) else filters
    except ValueError:
        return False
    if not filters:
        return True
    if isinstance(filters, dict):
        filters = [[field, *(value if isinstance(value, (list, tuple)) else ('=', value))] for field, value in filters.items()]
    if not isinstance(filters, (list, tuple)):
        return False
    tables = {field.get('options') for field in frappe.get_meta(about).fields if field.get('fieldtype') in ('Table', 'Table MultiSelect')}
    for each in filters:
        if not isinstance(each, (list, tuple)) or len(each) < 3 or not all(isinstance(part, str) for part in each[:2]):
            return False
        kind, field, value = (about, each[0], each[2]) if len(each) == 3 else (each[0], each[1], each[3])
        if kind != about and kind not in tables or field not in _readable(kind, about if kind != about else None):
            return False
        if isinstance(value, dict) or isinstance(value, (list, tuple)) and any(isinstance(one, (dict, list, tuple)) for one in value):
            return False
    return True


@frappe.whitelist()
def chart(chart_name=None, chart=None, no_cache=None, filters=None, from_date=None, to_date=None, timespan=None, time_interval=None,
          heatmap_year=None, refresh=None):
    """In place of `frappe.desk.doctype.dashboard_chart.dashboard_chart.get`."""
    from frappe.desk.doctype.dashboard_chart import dashboard_chart
    asked = frappe.get_doc('Dashboard Chart', chart_name) if chart_name else frappe.parse_json(chart) or {}
    about = asked.get('document_type')
    if asked.get('type') == 'Heatmap' and asked.get('chart_type') != 'Group By' and not _sees_all():
        if _closed(about) or not frappe.has_permission(about, 'read', throw=False):
            _refuse()
        if any(asked.get(each) and asked.get(each) not in _readable(about) for each in ('based_on', 'value_based_on')) \
                or not all(_plain_filters(about, each) for each in (asked.get('filters_json'), filters)):
            _refuse()
    given = {key: value for key, value in dict(chart_name=chart_name, chart=chart, no_cache=no_cache, filters=filters, from_date=from_date, to_date=to_date,
                                               timespan=timespan, time_interval=time_interval, heatmap_year=heatmap_year, refresh=refresh).items() if value is not None}
    return dashboard_chart.get(**given)


def install():
    """Once in a process (personal_templates.install): Frappe keeps the result of a chart, also of the charts apps bring, under the chart's name for
    whoever asks next. Counted with one person's rights, it is shown to all. So each count is kept under a name nobody asks for, and then
    dropped: everybody's is counted anew, with their own rights."""
    from frappe.utils import dashboard
    plain = dashboard.generate_and_cache_results
    if getattr(plain, 'personal', False):
        return

    def generate_and_cache_results(args, function, cache_key, chart):
        once = 'chart-once:' + frappe.generate_hash(length=20)
        try:
            return plain(args, function, once, chart)
        finally:
            frappe.cache.delete_value(once)
    generate_and_cache_results.personal = True
    dashboard.generate_and_cache_results = generate_and_cache_results


def forget_charts():
    """After a migrate: the results kept before this rule."""
    frappe.cache.delete_keys('chart-data:')


# ---------- what is there already ----------

def _shows(about, field, what, value):
    """Whether a stored setting shows a hidden value elsewhere. Settings that show nothing, and our own levels, are not meant."""
    from erpnext_drive_integrations.custom_hr import administrators
    hidden = rules.HIDDEN.get(about, {})
    on = value not in (None, '', 0, '0')
    return on and (
        what in rules.SHOWN and field in hidden
        or what in rules.SHOWING and bool(set(re.split(r'[\s,]+', str(value))) & set(hidden))
        or what == 'is_virtual' and about in administrators._WHOLE
        or what == 'fetch_from' and administrators._fetches(about, value)
        or bool(names_with(about, field, what, value))) or what == 'permlevel' and field in hidden and str(value or 0) != str(hidden[field])


def _shows_field(row):
    ours = OF_THE_APPS.get((row.get('dt'), row.get('fieldname')))
    return any(_shows(row.get('dt'), row.get('fieldname'), what, row.get(what)) for what in SETTINGS
               if not (what == 'fetch_from' and ours and row.get(what) == ours))


def _shows_rule(row):
    about = row.get('document_type')
    return about in rules.RIGHTS or about in rules.HIDDEN or names_hidden(about, row.get('prefix'))


SETTINGS = ('is_virtual', 'fetch_from', 'options', 'default', *rules.SHOWN[:-1])
STORED = (('Property Setter', ('doc_type', 'field_name', 'property', 'value'),
           lambda row: _shows(row.get('doc_type'), row.get('field_name'), row.get('property'), row.get('value'))),
          ('Custom Field', ('dt', 'fieldname', *SETTINGS), _shows_field),
          ('Document Naming Rule', ('document_type', 'prefix'), _shows_rule))


def stored():
    """Property Setters, Custom Fields and naming rules of this site that would be refused today, by name. Changes nothing. A row that cannot
    be read (its record type went with an app) is logged and left out."""
    found = []
    for kind, fields, shows in STORED:
        for row in frappe.get_all(kind, fields=['name', *fields]) or []:
            try:
                if shows(row):
                    found.append(f"{kind} {row['name']}")
            except Exception:  # noqa: BLE001
                frappe.log_error(title=f"Personal data: could not check {kind} {row['name']}"[:140])
    return sorted(found)


def tell_stored():
    """After a migrate: what was made before these rules stands in the owner's record, once, and is printed for the operator. A person decides
    about each; nothing is deleted. It never stops a migrate: what failed is logged, and looked at again after the next one."""
    from erpnext_drive_integrations.custom_hr import ownership
    try:
        found = stored()
        mark = hashlib.sha256(json.dumps(found).encode()).hexdigest() if found else None
        if found and frappe.db.get_global(FOUND) != mark:
            text = f'{len(found)} settings from before show hidden personal values elsewhere: ' + ', '.join(found[:50])
            ownership.record(text)
            print(text)
        frappe.db.set_global(FOUND, mark)
    except Exception:  # noqa: BLE001
        frappe.log_error(title='Personal data: the settings from before could not be checked')
        print('Personal data: the settings from before could not be checked. See the error log.')
