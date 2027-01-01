"""Who may keep, find, open and delete a copy, over the web on the real site (.github/workflows/form-copy.yml). Written with AI assistance (Claude)."""
import json
import os
import sys
import threading
import time
from pathlib import Path

sys.path[:0] = ['/src/tools/new_site', '/src/tools/form_copy_trial']
import trial  # noqa: E402
from site_words import WORD  # noqa: E402
from trial import Browser, check  # noqa: E402

A, B, CALL = 'buyer@example.com', 'other@example.com', '/api/method/erpnext_drive_integrations.form_copy.api.'
WINDOW, SECOND, THIRD, FOURTH = 'a' * 32, 'b' * 32, 'c' * 32, 'd' * 32
ORDER = 'Purchase Order'
ENDED = Path('/bench/logs/server-part-ended')
IN = '''
import json, frappe
frappe.init(site="new.localhost"); frappe.connect(); frappe.set_user("Administrator")
from erpnext_drive_integrations.form_copy import service
%s
frappe.db.commit()
print("LOOK" + json.dumps(out, default=str))
'''


def site(code):
    return trial.in_the_site(IN % code)


class Person(Browser):
    def __init__(self, user):
        super().__init__(user, WORD)
        self.user = user
        self.token = site(f'''
from frappe.sessions import hash_sid
table = frappe.qb.DocType("Sessions")
row = frappe.qb.from_(table).select(table.sessiondata).where(table.sid == hash_sid({self.http.cookies.get("sid")!r})).run()
out = {{"token": json.loads(row[0][0]).get("csrf_token") if row else None}}''')['token'] or ''

    def call(self, name, **values):
        answer = self.http.post(trial.WEB + CALL + name, json=values, headers={'X-Frappe-CSRF-Token': self.token}, timeout=60)
        try:
            return answer.json().get('message') or {'http': answer.status_code}
        except ValueError:
            return {'http': answer.status_code}

    def keep(self, form='new-purchase-order-aaaaaaaaaa', window=WINDOW, new=True, base=None, person=None, kind=ORDER, took=None, **values):
        values = {'supplier': 'Example Supplier', **values}
        fields = {kind: [*values, 'items', 'trial_hidden', 'workflow_state', 'owner'], 'Purchase Order Item': ['item_code', 'qty', 'rate', 'trial_row_hidden']}
        rows = {'items': [{'name': 'new-row-1', 'new': True, 'values': {'item_code': 'Cement', 'qty': 3, 'rate': 7, 'trial_row_hidden': 'no'}}]}
        return self.call('keep', person=person or self.user, window=window, kind=kind, form=form, new=new, base=base, took=took,
                         content={'fields': fields, 'values': {**values, 'trial_hidden': 'no', 'owner': 'Administrator'}, 'rows': rows})

    def show(self, key, live=()):
        return self.call('show', key=key, live=list(live))

    def lost(self, live=()):
        return self.call('newest', live=None if live is None else list(live)).get('lost')


def ends(user):
    site(f"""from frappe.sessions import clear_sessions
for left in range(9, -1, -1):
    try:
        clear_sessions(user={user!r}, force=True)
        break
    except frappe.QueryDeadlockError:       # a page used its session at this very moment
        frappe.db.rollback()
        if not left:
            raise
out = 1""")


def roles(user, names):
    site(f'doc = frappe.get_doc("User", {user!r})\ndoc.set("roles", [{{"role": r}} for r in {names!r}])\ndoc.save(ignore_permissions=True)\nout = 1')


def main():
    a, b = Person(A), Person(B)
    print('Keep')
    said = a.keep()
    check('a new order is kept', said == {'kept': True}, said)
    check('nothing is an order', site('out = frappe.db.count("Purchase Order")') == 0)
    row = site('out = frappe.db.sql("select * from `tabUnsaved Form`", as_dict=True)')[0]
    check('neither the type, the name nor a value stands there in plain words', not [w for w in ('Purchase', 'purchase', 'Cement', 'Supplier') if w in json.dumps(row)], row.keys())
    check('while its window is open it is not lost', a.lost([WINDOW]) is None)
    check('and not when the browser cannot say which windows are open', a.lost(None) is None)
    found = a.lost()
    check('its window is gone: it is', (found or {}).get('type') == ORDER, found)
    for wrong, code in (({'person': B}, 'other_person'), ({'kind': 'User', 'form': 'new-user-aaaaaaaaaa'}, 'left_out'), ({'kind': 'System Settings'}, 'left_out'), ({'kind': 'No Such Type'}, 'left_out'),
                        ({'kind': 'Journal Entry', 'form': 'new-journal-entry-aaaaaaaaaa'}, 'no_right'), ({'window': 'x'}, 'bad_request'), ({'form': 'PO-1'}, 'bad_request')):
        said = a.keep(**wrong)
        check(f'{code}: {wrong}', said.get('code') == code, said)

    print('Only the person')
    check('the other person is asked nothing', b.lost() is None)
    check('and gets nothing with the key', b.show(found['key']).get('code') == 'gone')
    b.call('drop', keys=[found['key']])
    check('and deletes nothing', a.lost() is not None)
    site(f'from frappe.utils.password import update_password\nupdate_password("Administrator", {WORD!r})\nout = 1')
    admin = Person('Administrator')
    check('the built-in account is asked nothing', admin.lost() is None)
    for who, browser in (('the other person', b), ('the built-in account', admin)):
        for path in ('/api/resource/Unsaved Form', f'/api/resource/Unsaved Form/{found["key"]}', '/api/method/frappe.client.get_list?doctype=Unsaved Form&fields=["*"]',
                     '/api/method/frappe.desk.reportview.get?doctype=Unsaved Form&fields=["*"]&view=Report', f'/api/method/frappe.client.get?doctype=Unsaved Form&name={found["key"]}',
                     '/api/method/frappe.desk.search.search_link?doctype=Unsaved Form&txt='):
            answer = browser.get(path)
            # The built-in account gets past Frappe's rights: with the key it sees who, when, how large, and the encrypted text.
            check(f'{who}: {path[:60]}', 'Cement' not in answer.text and 'Purchase Order' not in answer.text, answer.text[:300])
    for path in ('/api/resource/Unsaved Form', '/api/method/frappe.client.get_list?doctype=Unsaved Form&fields=["*"]'):
        answer = a.get(path)
        check(f'the person too: {path[:60]}', answer.status_code == 403 or not (answer.json().get('data') or answer.json().get('message')), answer.text[:300])
    keys = site(f'''
doc = frappe.get_doc("User", {A!r}); doc.api_key = "k" * 15; doc.api_secret = "s" * 15
doc.flags.ignore_validate = True; doc.db_set("api_key", "k" * 15)
from frappe.utils.password import set_api_secret
set_api_secret({A!r}, "s" * 15)
# on the owner's list for these two checks: any other key is refused at the door (custom_hr/api_keys.py), before our call is asked. An owner-only
# setting counts only with a settings version that says the same (app_settings.held_back).
from erpnext_drive_integrations.custom_hr import app_settings
frappe.db.set_single_value("Phone App Settings", "api_key_accounts", {A!r})
app_settings.record_version("Trial", official={{"api_key_accounts": [{A!r}]}})
frappe.clear_cache()
out = app_settings.value("api_key_accounts")''')
    check('the account is on the list of those that may have a key', keys == [A], keys)
    import requests
    signed = requests.get(trial.WEB + '/api/method/frappe.auth.get_logged_user', headers={'Host': trial.SITE, 'Authorization': f'token {"k" * 15}:{"s" * 15}'}, timeout=60)
    check('a key of the person signs in, so the next check says something', signed.status_code == 200 and signed.json().get('message') == A, (signed.status_code, signed.text[:200]))
    answer = requests.post(trial.WEB + CALL + 'newest', json={'live': []}, headers={'Host': trial.SITE, 'Authorization': f'token {"k" * 15}:{"s" * 15}'}, timeout=60)
    # our own rule says so (service.me), not an error on the way
    check('a key of the person opens nothing', answer.status_code == 200 and answer.json().get('message') == {'code': 'not_own_sign_in'}, (answer.status_code, answer.text[:300]))
    site(f'''
from frappe.utils.password import remove_encrypted_password
remove_encrypted_password("User", {A!r}, "api_secret")
frappe.db.set_value("User", {A!r}, "api_key", None)
from erpnext_drive_integrations.custom_hr import app_settings
frappe.db.set_single_value("Phone App Settings", "api_key_accounts", "")
app_settings.record_version("Trial", official={{"api_key_accounts": []}})
frappe.clear_cache()
out = 1''')
    site(f'''
from frappe.sessions import hash_sid
sid = hash_sid({b.http.cookies.get("sid")!r})
table = frappe.qb.DocType("Sessions")
data = json.loads(frappe.qb.from_(table).select(table.sessiondata).where(table.sid == sid).run()[0][0])
data["user"] = {A!r}; data["impersonated_by"] = "Administrator"
frappe.qb.update(table).set(table.user, {A!r}).set(table.sessiondata, json.dumps(data)).where(table.sid == sid).run(); frappe.cache.hdel("session", sid)
out = 1''')
    said = b.call('newest', live=[])
    check('who works as the person is refused', said.get('code') == 'not_own_sign_in', said)
    ends(A)
    a, b = Person(A), Person(B)

    print("Open, with today's rights")
    said = a.show(found['key'])
    check('the form as it was left', (said.get('kind'), said.get('new')) == (ORDER, True) and said['content']['values'] == {'supplier': 'Example Supplier'}
          and said['content']['rows']['items'][0]['values'] == {'item_code': 'Cement', 'qty': 3, 'rate': 7}, said)
    check('while a page has it open nobody is asked about it', a.lost([THIRD, found['key']]) is None and a.show(found['key'], [found['key']]).get('code') == 'gone')
    check('and it is asked about when that page is gone too', (a.lost() or {}).get('key') == found['key'])
    text = json.dumps(said)
    check('a field without a right is not even named', not [w for w in ('trial_hidden', 'trial_row_hidden', 'owner', 'workflow_state') if w in text], text[:600])
    roles(A, ['Item Manager'])
    check('without the right to make an order: not asked', a.lost() is None)
    check('and not opened', a.show(found['key']).get('code') == 'gone')
    roles(A, ['Purchase User', 'Purchase Manager', 'Stock User', 'Item Manager'])
    check('with it again: asked', a.lost() is not None)

    row = found['key']
    site(f'frappe.db.sql("update `tabUnsaved Form` set user=%s, session=%s where name=%s", ({B!r}, "x", {row!r}))\nout = 1')
    check('moved to another person: it opens for nobody', b.lost() is None and b.show(row).get('code') == 'gone')
    site(f'frappe.db.sql("update `tabUnsaved Form` set user=%s where name=%s", ({A!r}, {row!r}))\nout = 1')
    check('back with its own person it does', (a.lost() or {}).get('key') == row)
    a.keep(form='new-purchase-order-dddddddddd', trial_note='of another')
    site(f'''other = frappe.db.sql("select content from `tabUnsaved Form` where name!=%s", ({row!r},))[0][0]
frappe.db.sql("update `tabUnsaved Form` set content=%s where name=%s", (other, {row!r}))\nout = 1''')
    check('nor with the content of another row', a.show(row).get('code') == 'gone')

    print('Several')
    site('frappe.db.sql("update `tabUnsaved Form` set at=at-10")\nout = 1')
    for n in range(1, 24):
        a.keep(form=f'new-purchase-order-bbbbbbbb{n:02}', window=SECOND)
    check('at most twenty for a person, the oldest go', site(f'out = frappe.db.count("Unsaved Form", {{"user": {A!r}}})') == 20)
    check('one still open is not asked about', a.lost([SECOND]) is None)
    a.call('drop', person=A, window=SECOND, forms=[[ORDER, f'new-purchase-order-bbbbbbbb{n:02}'] for n in range(1, 24)])
    check('all forms of the window dropped', a.lost() is None)
    check('a form that was only dropped is kept again when it is changed again', a.keep(form='new-purchase-order-bbbbbbbb01', window=SECOND) == {'kept': True})
    a.call('drop', person=A, window=SECOND, forms=[[ORDER, 'new-purchase-order-bbbbbbbb01']], leave=True)
    said = a.keep(form='new-purchase-order-bbbbbbbb01', window=SECOND)
    check('given up with the page: what was still on its way is refused', said.get('code') == 'saved' and a.lost() is None, said)
    site('frappe.db.sql("delete from `tabUnsaved Form`")\nout = 1')

    limit = 'from erpnext_drive_integrations.custom_hr import app_settings\nfrappe.db.set_single_value("Phone App Settings", "unsaved_form_person_mb", %s)\nfrappe.clear_cache()\nout = app_settings.value("unsaved_form_person_mb")'
    check('one MB for a person', site(limit % 1) == 1)
    for n in range(3):
        said = a.keep(form=f'new-purchase-order-eeeeeeeee{n}', trial_note=os.urandom(200_000).hex())
        check('a large one is kept', said == {'kept': True}, said)
    sizes = site(f'out = frappe.db.sql("select size, length(content) from `tabUnsaved Form` where user=%s", ({A!r},))')
    check('together not above the limit, the newest stays', 0 < len(sizes) < 3 and sum(size for size, _ in sizes) <= 1_000_000 and all(size == there for size, there in sizes), sizes)
    site(limit % 10)
    site('frappe.db.sql("delete from `tabUnsaved Form`")\nout = 1')

    print('A save whose copy cannot be deleted at that moment')
    a.keep(form='new-purchase-order-ffffffffff', trial_note='a word of the form')
    threading.Thread(target=site, args=('frappe.db.sql("select name from `tabUnsaved Form` for update")\nimport time\ntime.sleep(75)\nout = 1',)).start()
    time.sleep(12)
    held = {'doctype': ORDER, 'name': 'new-purchase-order-ffffffffff', '__islocal': 1, '__unsaved': 1, 'supplier': 'Example Supplier', 'company': 'Example Works', 'schedule_date': '2030-01-01', 'trial_note': 'a word of the form',
            'items': [{'doctype': 'Purchase Order Item', 'name': 'new-row-1', '__islocal': 1, 'item_code': 'Cement', 'qty': 3, 'rate': 7, 'schedule_date': '2030-01-01', 'uom': 'Nos', 'conversion_factor': 1}]}
    said = a.keep(form='new-purchase-order-ffffffffff', trial_note='a word of the form too')
    check('a copy says so and comes again', said.get('code') == 'busy', said)
    began = time.time()
    answer = a.http.post(trial.WEB + '/api/method/frappe.desk.form.save.savedocs', data={'doc': json.dumps(held), 'action': 'Save'}, timeout=300,
                         headers={'X-Frappe-CSRF-Token': a.token, 'X-Form-Copy': f'{WINDOW}|Purchase%20Order|new-purchase-order-ffffffffff'})
    took = time.time() - began
    check('the save itself is stored', answer.status_code == 200 and site('out = frappe.db.count("Purchase Order")') == 1, answer.text[-600:])
    check(f'and its answer does not wait for the lock: {took:.0f} seconds', took < 30, took)
    logs = site('from frappe.deferred_insert import save_to_db\nsave_to_db()\nout = frappe.get_all("Error Log", fields=["*"], limit=0)')
    ours = [each for each in logs if 'was not deleted' in str(each)]
    check('the fault stands in the error log, once', len(ours) == 1 and 'QueryTimeoutError' in str(ours), (len(logs), [each.get('method') for each in logs]))
    check('and nothing there has a value of the form', not [each for each in logs if 'a word of the form' in str(each) or 'Cement' in str(each)], [each.get('method') for each in logs])
    time.sleep(max(0, 80 - (time.time() - began)))       # until the lock is gone
    site('frappe.db.sql("delete from `tabPurchase Order`"); frappe.db.sql("delete from `tabPurchase Order Item`"); frappe.db.sql("delete from `tabError Log`"); frappe.db.sql("delete from `tabUnsaved Form`")\nout = 1')

    print('A save that arrived')
    a.keep(form='new-purchase-order-cccccccccc')
    order = {'doctype': ORDER, 'name': 'new-purchase-order-cccccccccc', '__islocal': 1, '__unsaved': 1, 'supplier': 'Example Supplier', 'company': 'Example Works', 'schedule_date': '2030-01-01',
             'items': [{'doctype': 'Purchase Order Item', 'name': 'new-row-1', '__islocal': 1, 'item_code': 'Cement', 'qty': 3, 'rate': 7, 'schedule_date': '2030-01-01', 'uom': 'Nos', 'conversion_factor': 1}]}
    answer = a.http.post(trial.WEB + '/api/method/frappe.desk.form.save.savedocs', data={'doc': json.dumps(order), 'action': 'Save'}, timeout=60,
                         headers={'X-Frappe-CSRF-Token': a.token, 'X-Form-Copy': f'{WINDOW}|Purchase%20Order|new-purchase-order-cccccccccc'})
    check('the order is saved', answer.status_code == 200, answer.text[-900:])
    check('its copy is gone, though nobody told the server that the page heard of it', a.lost() is None)
    said = a.keep(form='new-purchase-order-cccccccccc')
    check('a copy that comes too late is refused', said.get('code') == 'saved', said)
    name, modified = site('out = frappe.db.sql("select name, cast(modified as char) from `tabPurchase Order`")[0]')
    said = a.keep(form=name, new=False, base=modified)
    check('a changed saved order is kept', said == {'kept': True}, said)
    said = a.show((a.lost() or {}).get('key'))
    check('with the time it was read at', said.get('base') == modified and not said.get('new'), said)
    a.http.post(trial.WEB + '/api/method/frappe.desk.form.save.savedocs', data={'doc': json.dumps({**order, 'supplier': 'Nobody'}), 'action': 'Save'}, timeout=60,
                headers={'X-Frappe-CSRF-Token': a.token, 'X-Form-Copy': f'{WINDOW}|Purchase%20Order|{name}'})
    check('a save that was refused leaves it', a.lost() is not None)

    print('Opened in another window')
    key = a.lost()['key']
    said = a.keep(form=name, window=THIRD, new=False, base=modified, trial_note='typed anew without opening it')
    check('a page that did not open it leaves it alone', site('out = frappe.db.count("Unsaved Form", {"content": ("is", "set")})') == 2, said)
    said = a.keep(form='new-purchase-order-aaaaaaaaaa', window=FOURTH, took=key)
    check('nor does it go with another form', site(f'out = frappe.db.exists("Unsaved Form", {key!r})') == key, said)
    a.call('drop', person=A, window=FOURTH, forms=[[ORDER, 'new-purchase-order-aaaaaaaaaa']])
    said = a.keep(form=name, window=THIRD, new=False, base=modified, trial_note='from the new page', took=key)
    rows = site('out = frappe.db.sql("select name from `tabUnsaved Form` where saved is null")')
    check('the first copy of the new page takes the place of the old one', said == {'kept': True} and len(rows) == 1 and rows[0][0] != key, (said, rows))
    fresh = site(f'out = frappe.get_doc("Purchase Order", {name!r}).as_dict()')
    answer = a.http.post(trial.WEB + '/api/method/frappe.desk.form.save.savedocs', data={'doc': json.dumps({**fresh, 'trial_note': 'saved', '__unsaved': 1}), 'action': 'Save'}, timeout=60,
                         headers={'X-Frappe-CSRF-Token': a.token, 'X-Form-Copy': f'{FOURTH}|Purchase%20Order|{name}|{rows[0][0]}'})
    check('saved before any copy of the new page arrived: the old one is gone', answer.status_code == 200 and a.lost() is None, answer.text[-600:])
    a.keep()

    print('An older computer our sign-in has ended, which never loaded a page again')
    site('frappe.db.sql("delete from `tabUnsaved Form`")\nout = 1')
    a.keep()
    newer = Person(A)
    said = site(f'''
import os, tempfile, time
from erpnext_drive_integrations.portal import sso
frappe.conf["cloud_sso_enforced"] = 1
sso.STATE_PATH = os.path.join(tempfile.mkdtemp(), "register.db")
sso.init_state()
old, new = {a.http.cookies.get("sid")!r}, {newer.http.cookies.get("sid")!r}
with sso.registry() as db:
    for sid, browser in ((old, "older"), (new, "newer")):
        db.execute("INSERT INTO browsers(id, user, created) VALUES(?, ?, ?)", (browser, {A!r}, int(time.time())))
        db.execute("INSERT INTO sessions(site, hash, browser, oidc_sid, user, created) VALUES(?, ?, ?, ?, ?, ?)", (frappe.local.site, sso.digest(sid), browser, browser, {A!r}, int(time.time())))
frappe.session.user, frappe.session.sid = {A!r}, new
out = [len(service._lost({A!r}, set()))]
with sso.registry() as db:
    out.append(sso.end_older_computers(db, {A!r}, "newer"))
out += [len(service._lost({A!r}, set())), len(frappe.db.sql("select 1 from `tabSessions` where user=%s", ({A!r},)))]''')
    check('not lost while it stands; lost once it is ended, though Frappe still has its session', said[:3] == [0, ['older'], 1] and said[3] >= 2, said)

    print('The ended computer: another of its calls is at the same session at this moment')
    said = site(f'''
import types
from erpnext_drive_integrations.portal import sso
from frappe.sessions import delete_session, hash_sid
ours = frappe.local.db
frappe.connect()
other, frappe.local.db = frappe.local.db, ours
frappe.set_user("Administrator")
table = frappe.qb.DocType("Sessions")
def others(statement):
    """The other call, each time in a transaction of its own: how many rows it changed, and at which try."""
    for turn in range(1, 11):
        other.rollback()
        try:
            other.sql(str(statement))
            changed = other._cursor.rowcount
            other.commit()
            return changed, turn
        except frappe.QueryDeadlockError:
            if turn == 10:
                raise
def left(look):
    other.rollback()
    rows = len(other.sql(str(look)))
    other.rollback()
    return rows
out = []
for what in ("used", "deleted"):
    raw = "trial-" + what
    row = table.sid == hash_sid(raw)       # as Frappe keeps it
    look = frappe.qb.from_(table).select(table.user).where(row)
    frappe.qb.into(table).columns(table.sid, table.user, table.sessiondata, table.lastupdate, table.status).insert(hash_sid(raw), {A!r}, "{{}}", frappe.utils.now(), "Active").run()
    frappe.db.commit()
    seen = len(look.run())       # and this call goes on seeing it so
    hit, turn = others(frappe.qb.update(table).set(table.lastupdate, frappe.utils.add_to_date(None, seconds=5, as_string=True)).where(row) if what == "used" else frappe.qb.from_(table).delete().where(row))
    tried = []
    def logout(raw=raw):
        tried.append(raw)
        delete_session(raw, user={A!r}, reason="trial")
    frappe.local.login_manager = types.SimpleNamespace(logout=logout)
    sso.end_session_here()
    out.append([what, seen, hit, len(tried), left(look), turn])
other.close()''')
    print('    which, seen before, changed by the other, how often tried, left, tries of the other call:', said)
    check('used by another call: refused by the database once, then done', said[0][:5] == ['used', 1, 1, 2, 0], said)
    check('deleted by another call: gone all the same', said[1][:3] == ['deleted', 1, 1] and said[1][4] == 0, said)

    print('The end of a copy')
    site('frappe.db.sql("update `tabUnsaved Form` set at=at-7*86400-5")\nout = 1')
    check('after seven days: not asked', a.lost() is None)
    check('and deleted by the daily job', site('service.clean_up()\nout = frappe.db.count("Unsaved Form")') == 0)
    a.keep()
    check('a block deletes them', site(f'from erpnext_drive_integrations.custom_hr import admin_tools\nadmin_tools._tell_modules({A!r})\nout = frappe.db.count("Unsaved Form")') == 0)
    a.keep()
    site(f'doc = frappe.get_doc("User", {A!r}); doc.enabled = 0; doc.save(ignore_permissions=True)\nout = 1')
    check('an account that is switched off too', site('out = frappe.db.count("Unsaved Form")') == 0)
    site(f'doc = frappe.get_doc("User", {A!r}); doc.enabled = 1; doc.save(ignore_permissions=True)\nout = 1')
    errors = site('out = [r for r in frappe.get_all("Error Log", fields=["method", "error"], limit=0) if "nsaved form" in str(r) or "form_copy" in str(r) or "Cement" in str(r)]')
    check('the error log has nothing of it', not errors, errors)
    site('frappe.db.sql("delete from `tabPurchase Order`"); frappe.db.sql("delete from `tabPurchase Order Item`"); frappe.db.sql("delete from `tabUnsaved Form`")\nout = 1')


if __name__ == '__main__':
    os.chdir('/bench/sites')
    ENDED.unlink(missing_ok=True)
    main()
    ENDED.touch()       # its own orders and copies are gone; the browser part looks for this
    print('FORMS_FAILED: ' + '; '.join(trial.failed) if trial.failed else 'FORMS_OK')
    sys.exit(bool(trial.failed))
