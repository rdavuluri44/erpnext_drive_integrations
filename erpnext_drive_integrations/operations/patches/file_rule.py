"""The table File Rule takes the place of `chat_refused_types` (owner, 1 January 2027: "build the file rule into the current build").

Endings somebody added to that list go on counting as programs, now everywhere. What the list had from the beginning is in
`programs.KINDS`. The other old setting, `mail_refuse_programs`, is not carried over: programs are refused.
"""
import frappe

from erpnext_drive_integrations.file_links import programs, rule_table
from erpnext_drive_integrations.operations import settings_defaults

OLD_PAGE, OLD = 'File Link Settings', 'chat_refused_types'


def execute():
    rows = dict(frappe.db.sql('SELECT field, value FROM `tabSingles` WHERE doctype=%s', (OLD_PAGE,)))
    added = [one for one in rule_table.endings(rows.get(OLD)) if one not in programs.KINDS and one.isalnum()
             and len(one) <= rule_table.MORE_LONGEST][:rule_table.MORE_MOST]
    if added:
        settings_defaults.set_decided([[rule_table.PAGE, rule_table.MORE, '\n'.join(added), ['']]],
                                      'endings that were refused in chat, now in the table for all files')
