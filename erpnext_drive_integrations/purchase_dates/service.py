"""The four dates of a purchase (P418): what the settings say on this site, and what comes in through a gate.

Written with AI assistance (Claude Code).
"""
import frappe
from frappe.utils import cint, flt

from erpnext_drive_integrations.purchase_dates import rules

SETTINGS, RIGHT = 'Purchase Date Settings', 'Purchase Date Right'


def settings():
    return rules.settings(frappe.db.get_singles_dict(SETTINGS))


def may(what, user=None):
    answered = frappe.get_all(RIGHT, filters={'parent': SETTINGS, 'parenttype': SETTINGS, 'what': what}, pluck='role')
    return rules.allowed(what, answered, frappe.get_roles(user or frappe.session.user))


def corrects(doc):
    """The cancelled paper of the same supplier that this new one corrects (amended), or None."""
    if not doc.get('amended_from') or not frappe.db.exists(doc.doctype, {'name': doc.amended_from, 'docstatus': 2, 'supplier': doc.supplier}):
        return None
    return frappe.get_doc(doc.doctype, doc.amended_from)


def sends_back(doc):
    """A return. ERPNext lets the tick stand on a paper that brings goods in; that is none."""
    return bool(cint(doc.get('is_return')) and not any(flt(row.get('qty')) > 0 or flt(row.get('rejected_qty')) > 0 for row in doc.get('items') or []))


def is_goods(row):
    """Something that comes through a gate: stock or a machine, not a service."""
    if not row.get('item_code'):
        return False
    item = frappe.get_cached_value('Item', row.item_code, ['is_stock_item', 'is_fixed_asset'])
    return bool(item and (item[0] or item[1]))


def is_stock(row):
    return bool(row.get('item_code') and frappe.get_cached_value('Item', row.item_code, ['is_stock_item', 'is_fixed_asset'])[0])


def from_own_company(doc):
    """Between our own companies: asked from the supplier's record, not from the paper."""
    return bool(doc.get('supplier') and frappe.get_cached_value('Supplier', doc.supplier, 'is_internal_supplier'))


def left_out(warehouse, field):
    """Whether this warehouse, or one above it, is ticked as having no gate or no weighbridge."""
    place = warehouse and frappe.db.get_value('Warehouse', warehouse, ['lft', 'rgt'])
    return bool(place and frappe.db.exists('Warehouse', {'lft': ['<=', place[0]], 'rgt': ['>=', place[1]], field: 1}))


def is_weighed(row):
    """Whether the line is bought or kept in a unit of weight, by ERPNext's own list of units."""
    units = [unit for unit in (row.get('uom'), row.get('stock_uom')) if unit]
    return bool(units and any(frappe.db.exists('UOM Conversion Factor', {'category': 'Mass', field: ['in', units]}) for field in ('from_uom', 'to_uom')))
