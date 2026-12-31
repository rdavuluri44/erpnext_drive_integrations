"""Who may keep, find, open and delete a copy, over the web on the real site (.github/workflows/form-copy.yml). Written with AI assistance (Claude)."""
import json
import os
import sys
import threading
import time

sys.path[:0] = ['/src/tools/new_site', '/src/tools/form_copy_trial']
import trial  # noqa: E402
from site_words import WORD  # noqa: E402
from trial import Browser, check  # noqa: E402

A, B, CALL = 'buyer@example.com', 'other@example.com', '/api/method/erpnext_drive_integrations.form_copy.api.'
WINDOW, SECOND = 'a' * 32, 'b' * 32
ORDER = 'Purchase Order'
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

    def keep(self, form='new-purchase-order-aaaaaaaaaa', window=WINDOW, new=True, base=None, person=None, kind=ORDER, **values):
        values = {'supplier': 'Example Supplier', **values}
        fields = {kind: [*values, 'items', 'trial_hidden', 'workflow_state', 'owner'], 'Purchase Order Item': ['item_code', 'qty', 'rate', 'trial_row_hidden']}
        rows = {'items': [{'name': 'new-row-1', 'new': True, 'values': {'item_code': 'Cement', 'qty': 3, 'rate': 7, 'trial_row_hidden': 'no'}}]}
        return self.call('keep', person=person or self.user, window=window, kind=kind, form=form, new=new, base=base,
                         content={'fields': fields, 'values': {**values, 'trial_hidden': 'no', 'owner': 'Administrator'}, 'rows': rows})

    def lost(self, live=()):
        return self.call('newest', live=None if live is None else list(live)).get('lost')


def ends(user):
    site(f'from frappe.sessions import clear_sessions\nclear_sessions(user={user!r}, force=True)\nout = 1')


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
    check('and gets nothing with the key', b.call('show', key=found['key'], live=[]).get('code') == 'gone')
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
from frappe.utils.password import set_encrypted_password
set_encrypted_password("User", {A!r}, "s" * 15, "api_secret")
out = 1''')
    import requests
    answer = requests.post(trial.WEB + CALL + 'newest', json={'live': []}, headers={'Host': trial.SITE, 'Authorization': f'token {"k" * 15}:{"s" * 15}'}, timeout=60)
    check('a key of the person opens nothing', '"lost": {' not in answer.text and '"key"' not in answer.text, (keys, answer.status_code, answer.text[:300]))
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
    said = a.call('show', key=found['key'], live=[])
    check('the form as it was left', (said.get('kind'), said.get('new')) == (ORDER, True) and said['content']['values'] == {'supplier': 'Example Supplier'}
          and said['content']['rows']['items'][0]['values'] == {'item_code': 'Cement', 'qty': 3, 'rate': 7}, said)
    text = json.dumps(said)
    check('a field without a right is not even named', not [w for w in ('trial_hidden', 'trial_row_hidden', 'owner', 'workflow_state') if w in text], text[:600])
    roles(A, ['Item Manager'])
    check('without the right to make an order: not asked', a.lost() is None)
    check('and not opened', a.call('show', key=found['key'], live=[]).get('code') == 'gone')
    roles(A, ['Purchase User', 'Purchase Manager', 'Stock User', 'Item Manager'])
    check('with it again: asked', a.lost() is not None)

    row = found['key']
    site(f'frappe.db.sql("update `tabUnsaved Form` set user=%s, session=%s where name=%s", ({B!r}, "x", {row!r}))\nout = 1')
    check('moved to another person: it opens for nobody', b.lost() is None and b.call('show', key=row, live=[]).get('code') == 'gone')
    site(f'frappe.db.sql("update `tabUnsaved Form` set user=%s where name=%s", ({A!r}, {row!r}))\nout = 1')
    check('back with its own person it does', (a.lost() or {}).get('key') == row)
    a.keep(form='new-purchase-order-dddddddddd', trial_note='of another')
    site(f'''other = frappe.db.sql("select content from `tabUnsaved Form` where name!=%s", ({row!r},))[0][0]
frappe.db.sql("update `tabUnsaved Form` set content=%s where name=%s", (other, {row!r}))\nout = 1''')
    check('nor with the content of another row', a.call('show', key=row, live=[]).get('code') == 'gone')

    print('Several')
    site('frappe.db.sql("update `tabUnsaved Form` set at=at-10")\nout = 1')
    for n in range(1, 24):
        a.keep(form=f'new-purchase-order-bbbbbbbb{n:02}', window=SECOND)
    check('at most twenty for a person, the oldest go', site(f'out = frappe.db.count("Unsaved Form", {{"user": {A!r}}})') == 20)
    check('one still open is not asked about', a.lost([SECOND]) is None)
    a.call('drop', person=A, window=SECOND, forms=None)
    check('the whole window dropped', a.lost() is None)

    limit = 'from erpnext_drive_integrations.custom_hr import app_settings\nfrappe.db.set_single_value("Phone App Settings", "unsaved_form_person_mb", %s)\nfrappe.clear_cache()\nout = app_settings.value("unsaved_form_person_mb")'
    check('one MB for a person', site(limit % 1) == 1)
    for n in range(3):
        said = a.keep(form=f'new-purchase-order-eeeeeeeee{n}', trial_note=os.urandom(200_000).hex())
        check('a large one is kept', said == {'kept': True}, said)
    sizes = site(f'out = frappe.db.sql("select size, length(content) from `tabUnsaved Form` where user=%s", ({A!r},))')
    check('together not above the limit, the newest stays', 0 < len(sizes) < 3 and sum(size for size, _ in sizes) <= 1_000_000 and all(size == there for size, there in sizes), sizes)
    site(limit % 10)
    a.call('drop', person=A, window=WINDOW, forms=None)

    print('A save whose copy cannot be deleted at that moment')
    a.keep(form='new-purchase-order-ffffffffff', trial_note='a word of the form')
    threading.Thread(target=site, args=('frappe.db.sql("select name from `tabUnsaved Form` for update")\nimport time\ntime.sleep(75)\nout = 1',)).start()
    time.sleep(12)
    held = {'doctype': ORDER, 'name': 'new-purchase-order-ffffffffff', '__islocal': 1, '__unsaved': 1, 'supplier': 'Example Supplier', 'company': 'Example Works', 'schedule_date': '2030-01-01', 'trial_note': 'a word of the form',
            'items': [{'doctype': 'Purchase Order Item', 'name': 'new-row-1', '__islocal': 1, 'item_code': 'Cement', 'qty': 3, 'rate': 7, 'schedule_date': '2030-01-01', 'uom': 'Nos', 'conversion_factor': 1}]}
    said = a.keep(form='new-purchase-order-ffffffffff', trial_note='a word of the form too')
    check('a copy says so and comes again', said.get('code') == 'busy', said)
    answer = a.http.post(trial.WEB + '/api/method/frappe.desk.form.save.savedocs', data={'doc': json.dumps(held), 'action': 'Save'}, timeout=300,
                         headers={'X-Frappe-CSRF-Token': a.token, 'X-Form-Copy': f'{WINDOW}|Purchase%20Order|new-purchase-order-ffffffffff'})
    check('the save itself is stored', answer.status_code == 200 and site('out = frappe.db.count("Purchase Order")') == 1, answer.text[-600:])
    logs = site('from frappe.deferred_insert import save_to_db\nsave_to_db()\nout = frappe.get_all("Error Log", fields=["*"], limit=0)')
    ours = [each for each in logs if 'was not deleted' in str(each)]
    check('the fault stands in the error log, once', len(ours) == 1 and 'QueryTimeoutError' in str(ours), (len(logs), [each.get('method') for each in logs]))
    check('and nothing there has a value of the form', not [each for each in logs if 'a word of the form' in str(each) or 'Cement' in str(each)], [each.get('method') for each in logs])
    a.call('drop', person=A, window=WINDOW, forms=None)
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
    said = a.call('show', key=(a.lost() or {}).get('key'), live=[])
    check('with the time it was read at', said.get('base') == modified and not said.get('new'), said)
    a.http.post(trial.WEB + '/api/method/frappe.desk.form.save.savedocs', data={'doc': json.dumps({**order, 'supplier': 'Nobody'}), 'action': 'Save'}, timeout=60,
                headers={'X-Frappe-CSRF-Token': a.token, 'X-Form-Copy': f'{WINDOW}|Purchase%20Order|{name}'})
    check('a save that was refused leaves it', a.lost() is not None)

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
    site('frappe.db.sql("delete from `tabPurchase Order`"); frappe.db.sql("delete from `tabPurchase Order Item`")\nout = 1')


if __name__ == '__main__':
    os.chdir('/bench/sites')
    main()
    print('FORMS_FAILED: ' + '; '.join(trial.failed) if trial.failed else 'FORMS_OK')
    sys.exit(bool(trial.failed))
