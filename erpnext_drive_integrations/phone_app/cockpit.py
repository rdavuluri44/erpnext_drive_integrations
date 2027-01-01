"""Cockpit cards on the site. The rules are in `cockpit_rules.py`: the figures are ERPNext's own Number Cards, which
the phone reads through ERPNext's own call as the signed-in person; this file only lists which cards a person sees,
and makes the default cards once at migrate."""
import json

import frappe

from erpnext_drive_integrations.phone_app import cockpit_rules as rules

CARD_FIELDS = ['name', 'label', 'type', 'document_type', 'function', 'aggregate_function_based_on',
               'parent_document_type', 'method', 'filters_json', 'dynamic_filters_json', 'currency', 'color',
               'show_percentage_stats']


def _settings_exist():
    return frappe.db.exists('DocType', rules.SETTINGS_DOCTYPE)


def rows():
    """The setting's rows as (role, card, sequence): the defaults until the admin ticks "Use my own table" (a
    setting never saved reads as unticked, so a new site has the defaults), then the admin's table."""
    if not _settings_exist():
        return rules.default_rows()
    if not int(frappe.db.get_single_value(rules.SETTINGS_DOCTYPE, 'use_own_cards') or 0):
        return rules.default_rows()
    table = frappe.get_all(rules.ROW_DOCTYPE, filters={'parenttype': rules.SETTINGS_DOCTYPE},
                           fields=['role', 'number_card', 'sequence', 'idx'], order_by='idx asc')
    return [(row.role, row.number_card, row.sequence) for row in table]


def resolve(path):
    """The function behind a method path on this site, or None."""
    try:
        return frappe.get_attr(path)
    except Exception:
        return None


def method_refusal(path):
    """Why a Custom card may not use this method on this site (see `cockpit_rules.method_refusal`), or None."""
    return rules.method_refusal(path, resolve(path), frappe.whitelisted, frappe.allowed_http_methods_for_whitelisted_func)


def allowed_methods():
    """The methods the admin allows a Custom card to name (none by default). A stored list that no longer passes the
    format check counts as empty, and a method that no longer passes the site check (gone, no longer whitelisted or
    GET) is dropped, so a change in the code after the setting was saved cannot widen it."""
    if not _settings_exist():
        return ()
    try:
        methods = rules.parse_methods(frappe.db.get_single_value(rules.SETTINGS_DOCTYPE, 'allowed_custom_methods'))
    except ValueError:
        return ()
    return tuple(method for method in methods if method_refusal(method) is None)


def may_read(card, user):
    """ERPNext's own rule for a Number Card (as `number_card.has_permission`): the person may read its document
    type. The figure is then counted under their own permissions by `get_result`."""
    if not card.get('document_type'):
        return False
    return bool(frappe.has_permission(card['document_type'], 'read', user=user))


def _title_field(meta, user):
    """The document type's own title field, or empty: none set, no real column, or one this person may not read
    (Frappe's perm levels)."""
    name = meta.get_title_field()
    field = meta.get_field(name) if name and name != 'name' else None
    if not field or field.get('is_virtual'):
        return ''
    return name if int(field.get('permlevel') or 0) in meta.get_permlevel_access('read', user=user) else ''


def _code_names(meta):
    """Whether the type's records are named by a random code, which says nothing to a person: Frappe's `hash` and
    `UUID`, a type without any rule (Frappe then takes a hash), and our crash report, named by the phone's own UUID."""
    rule = str(meta.get('autoname') or '').strip().lower()
    return rule in ('hash', 'uuid', 'field:report_id') or (not rule and meta.get('naming_rule') != 'By script')


def list_facts(doctype, user, decided):
    """What a figure's list is, so the phone never offers a way that ends nowhere: `opens` ("approval" when a record
    is opened as an approval, by the approval page's own rule: `decided` is `approvals.decided_doctypes()`; else
    empty), `submittable`, `title_field` and `code_names`."""
    meta = frappe.get_meta(doctype)
    return {'opens': 'approval' if doctype in decided else '', 'submittable': bool(int(meta.get('is_submittable') or 0)),
            'title_field': _title_field(meta, user), 'code_names': _code_names(meta)}


def cards(user):
    """The person's cards: {cards: [...], skipped: [{name, reason}]}. A card the person may not read is left out
    silently (it is not theirs) before the twelve are counted; a card the phone cannot read is listed under
    `skipped`, so the admin can see why. Each card also says what its list is (`list_facts`)."""
    from erpnext_drive_integrations.notifications import approvals  # here: its service loads this package again
    names = rules.cards_for(frappe.get_roles(user), rows())
    methods = allowed_methods()
    decided = approvals.decided_doctypes() if names else []  # once for all cards
    out, skipped = [], []
    for name in names:
        if len(out) >= rules.MAX_CARDS:
            break
        card = frappe.db.get_value('Number Card', name, CARD_FIELDS, as_dict=True)
        if not card:
            skipped.append({'name': name, 'reason': 'no_card'})
            continue
        if card.get('document_type') and not frappe.db.exists('DocType', card['document_type']):
            skipped.append({'name': name, 'reason': 'no_doctype'})
            continue
        if not may_read(card, user):
            continue
        described, reason = rules.describe(card, methods)
        if reason:
            skipped.append({'name': name, 'reason': reason})
        else:
            out.append(dict(described, **list_facts(card['document_type'], user, decided)))
    return {'cards': out, 'skipped': skipped}


def _made():
    if not _settings_exist():
        return set()
    try:
        value = json.loads(frappe.db.get_single_value(rules.SETTINGS_DOCTYPE, 'defaults_made') or '[]')
    except ValueError:
        return set()
    return set(value) if isinstance(value, list) else set()


def ensure_default_cards():
    """At migrate: make each default card once, where its document type exists. A card of that name that is there
    already is left as it is; a default made before and deleted by the admin since stays deleted (the made ones are
    remembered in Cockpit Settings). One card that cannot be made is logged and never stops the migrate."""
    if not frappe.db.exists('DocType', 'Number Card'):
        return []
    done, made = _made(), []
    currency = frappe.db.get_default('currency') or ''
    for spec in rules.DEFAULT_CARDS:
        label = spec['label']
        if label in done or not frappe.db.exists('DocType', spec['document_type']):
            continue
        if frappe.db.exists('Number Card', label):
            done.add(label)
            continue
        try:
            frappe.get_doc({
                'doctype': 'Number Card', 'label': label, 'type': 'Document Type',
                'document_type': spec['document_type'], 'function': spec['function'],
                'aggregate_function_based_on': spec.get('aggregate_function_based_on'),
                'filters_json': json.dumps(spec['filters']), 'dynamic_filters_json': '[]', 'is_public': 1,
                'currency': currency if spec.get('money') else None, 'show_percentage_stats': 0,
            }).insert(ignore_permissions=True)
        except Exception:
            frappe.log_error(title=f'Cockpit default card not made: {label}')
            continue
        done.add(label)
        made.append(label)
    if _settings_exist():
        frappe.db.set_single_value(rules.SETTINGS_DOCTYPE, 'defaults_made', json.dumps(sorted(done)))
    return made
