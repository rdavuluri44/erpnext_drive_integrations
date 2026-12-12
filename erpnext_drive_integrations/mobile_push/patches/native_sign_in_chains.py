"""RT-1: renewal tokens issued before the rule must not count as fresh first uses. Frappe never revoked a renewed
pair, so every older pair of a native sign-in (the same app client, person, browser sign-in and device) still holds
a usable refresh token. For each sign-in the newest pair, the one the phone holds, is kept; every older one is marked
used and never renewable (`reuses` 2) and its Frappe pair is revoked. Run once, after the migrate's model sync."""
import time

import frappe

from erpnext_drive_integrations.portal import mobile, sso


def execute():
    mobile.init_state()
    with sso.registry() as db:
        rows = db.execute('SELECT * FROM mobile_tokens WHERE site=? ORDER BY created DESC, rowid DESC',
                          (frappe.local.site,)).fetchall()
    newest, older = set(), {}
    for row in rows:
        key = (row['client'], row['user'], row['browser'], row['oidc_sid'], row['device'])
        if key in newest:
            older.setdefault((row['user'], row['client']), set()).add(row['hash'])
        else:
            newest.add(key)
    hashes = set().union(*older.values()) if older else set()
    with sso.registry() as db:
        now = int(time.time())
        db.executemany('UPDATE mobile_tokens SET replaced=COALESCE(replaced,?),reuses=2 WHERE hash=?',
                       [(now, h) for h in sorted(hashes)])
    for (user, client), found in older.items():
        mobile._revoke(user, client, found)
    frappe.db.commit()
