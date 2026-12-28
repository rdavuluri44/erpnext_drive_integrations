"""P398: a call with the master password in its body fails, as it should and by an error nobody expected; the password must then lie in
nothing the server keeps or prints. On the real site, through Frappe's own web application, in this process.

Everything that writes is switched on: the Error Log, the monitor, the request log, Frappe's Recorder, and the lines of the console. Afterwards
the whole database, both Redis and every file of the site and of the logs are searched. Each body carries a second word, which nobody hides: where
that word is found, the password would have been found too.

Run by trial.py, which hands over the words and the sign-in.
"""
import base64
import contextlib
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from unittest import mock

SITE = 'new.localhost'
CALL = '/api/method/erpnext_drive_integrations.custom_hr.owner_api.'
TEXTS = ('char', 'varchar', 'text', 'mediumtext', 'longtext', 'tinytext', 'json')


def tried(check, user, password):
    """From trial.py. `user` signs in with `password`. What the other process needs goes to it as its input, not on its command line."""
    words = {'password': f'Quartz!{secrets.token_hex(9)}Aa7', 'known': 'seen' + secrets.token_hex(9), 'unhidden': f'Lemon!{secrets.token_hex(9)}Aa7',
             'header': secrets.token_hex(20), 'header_unhidden': secrets.token_hex(20), 'code': 'c' + secrets.token_hex(9),
             'address': f'{secrets.token_hex(9)}@mail.example', 'signup_id': 's' + secrets.token_hex(24), 'install_id': 'i' + secrets.token_hex(16),
             'signup_unhidden': 's' + secrets.token_hex(24)}
    # As the new phone sends it: the document, encoded, holds the signup_id once more.
    words['proof'] = base64.urlsafe_b64encode(json.dumps({'signup_id': words['signup_id'], 'key_pk': 'k-1'}).encode()).decode().rstrip('=')
    done = subprocess.run([sys.executable, '-u', __file__, 'run'], capture_output=True, text=True, timeout=1200,
                          input=json.dumps(dict(words, user=user, sign_in=password)))
    for line in done.stdout.splitlines():
        if line.startswith('CHECK'):
            each = json.loads(line[5:])
            check(each['what'], each['good'], each['seen'])
        elif line.startswith('found'):
            print('   ', line)
    check('no line of the console has the password', words['password'] not in done.stdout + done.stderr)
    check('no line of the console has the header of the signature', words['header'] not in done.stdout + done.stderr)
    check('no line of the console has a code, an address or what names a request',
          not any(words[each] in done.stdout + done.stderr for each in ('code', 'address', 'signup_id', 'install_id', 'proof')))
    if done.returncode or 'ALL TRIED' not in done.stdout:
        text = done.stdout[-1500:] + done.stderr[-6000:]
        for word in (*words.values(), password):
            text = text.replace(word, '<a word of the trial>')
        print(text)
        check('the search for the password ran to its end', False, done.returncode)


def check(what, good, seen=''):
    print('CHECK' + json.dumps({'what': what, 'good': bool(good), 'seen': str(seen)[:1500]}))


def places(words):
    """{word: the places that hold it}: every table, both Redis, every file of the site and of the logs."""
    import frappe
    from frappe.utils.background_jobs import get_redis_conn
    found = {word: set() for word in words}

    def look(place, value):
        for word in words:
            if word.encode() in value:
                found[word].add(place)

    frappe.init(SITE)
    frappe.connect()
    try:
        columns = {}
        for table, column, kind in frappe.db.sql('SELECT table_name, column_name, data_type FROM information_schema.columns WHERE table_schema=DATABASE()'):
            if str(kind).lower() in TEXTS:
                columns.setdefault(table, []).append(f'CAST(`{column}` AS BINARY)')     # as bytes: the columns are not all of one collation
        for table, names in columns.items():
            for word in words:
                if frappe.db.sql(f"SELECT 1 FROM `{table}` WHERE LOCATE(%s, CONCAT_WS(' ', {', '.join(names)})) > 0 LIMIT 1", (word,)):
                    found[word].add('table ' + table)
        # `execute_command`: Frappe's own class would put the site's name before a key it reads, and unpack the value.
        for which, redis in (('cache', frappe.cache), ('queue', get_redis_conn())):
            for key in redis.execute_command('KEYS', '*'):
                kind = redis.execute_command('TYPE', key)
                kind = kind.decode() if isinstance(kind, bytes) else str(kind)
                read = {'string': ('GET', key), 'list': ('LRANGE', key, 0, -1), 'hash': ('HGETALL', key), 'set': ('SMEMBERS', key),
                        'zset': ('ZRANGE', key, 0, -1)}.get(kind)
                if read:
                    name = key.decode('utf-8', 'replace') if isinstance(key, bytes) else str(key)
                    look(f'redis {which} {name.split("|")[-1]}', repr(redis.execute_command(*read)).encode())
    finally:
        frappe.destroy()
    for folder in (Path('/bench/logs'), Path(SITE)):
        for file in folder.rglob('*'):
            if file.is_file():
                with contextlib.suppress(OSError):
                    look(f'file {file.name}', file.read_bytes())
    return found


def main():
    given = json.loads(sys.stdin.read())
    password, known, unhidden, user, header, header_unhidden = (given[each] for each in (
        'password', 'known', 'unhidden', 'user', 'header', 'header_unhidden'))
    import frappe
    import frappe.app
    import frappe.recorder
    import frappe.utils.logger
    from erpnext_drive_integrations.custom_hr import administrators, owner_recovery, owner_rules, ownership, presence
    from erpnext_drive_integrations.phone_app import signup
    from werkzeug.test import Client
    browser = Client(frappe.app.application)

    def post(path, signature=header, **values):
        answer = browser.post(path, base_url=f'http://{SITE}', json=values, buffered=True,
                              headers={'Accept': 'application/json', 'X-Signed-Decision': f'{signature}.{signature}'})
        status, text = answer.status_code, answer.get_data(as_text=True)
        answer.close()      # only then Frappe writes what comes after an answer
        return status, text

    def recorded(on):
        frappe.init(SITE)
        frappe.connect()
        frappe.recorder.RecorderConfig(explain=False).store()
        frappe.client_cache.set_value(frappe.recorder.RECORDER_INTERCEPT_FLAG, on)
        frappe.destroy()

    def breaks(*_, **__):
        raise ZeroDivisionError('unexpected, for the trial')

    def says_it(value, *_):
        raise ValueError(f'unexpected: {value}')

    def body(**more):
        return dict(more, seen_by_the_search=known, request_id=secrets.token_hex(12))

    status, text = post('/api/method/login', usr=user, pwd=given['sign_in'])
    check('the person of the trial signs in', status == 200, text[-600:])
    recorded(True)
    phone = {each: given[each] for each in ('signup_id', 'install_id')}
    every = dict(phone, code=given['code'], address=given['address'])
    # Refused, as on any day: this browser is no phone, and the request of the new phone is unknown.
    for call, more in (('owner_confirm', {}), ('owner_password_set', {}), ('owner_recover_password', phone)):
        status, text = post(CALL + call, **body(master_password=password, **more))
        check(f'{call}: refused', 400 <= status < 500, (status, text[-300:].replace(password, '<the password>')))
    # Broken in the middle, by an error nobody expected; the last two by one that even has the password in its sentence.
    for call, more, module, name, broken in (
            ('owner_confirm', {}, ownership, 'names_of', breaks), ('owner_password_set', {}, ownership, 'names_of', breaks),
            ('owner_recover_password', phone, owner_recovery, '_request', breaks),
            ('owner_password_set', {}, owner_rules, 'password_problem', says_it), ('owner_password_set', {}, owner_rules, 'password_hash', says_it)):
        with mock.patch.object(ownership, 'signed', lambda: user), mock.patch.object(ownership, 'signed_owner', lambda: user), \
                mock.patch('erpnext_drive_integrations.portal.sso.session_subject', lambda: 'trial'), mock.patch.object(module, name, broken):
            if name == 'password_hash':
                with mock.patch.object(owner_rules, 'password_problem', lambda *_: None):
                    status, text = post(CALL + call, **body(master_password=password, **more))
            else:
                status, text = post(CALL + call, **body(master_password=password, **more))
        check(f'{call}, {name}: breaks', status >= 500, (status, text[-300:].replace(password, '<the password>')))
        check(f'{call}, {name}: the answer does not say the password', password not in text)
    # The check of the signature itself breaks, with the header in its hands.
    with mock.patch.object(ownership, 'require_app', lambda: user), mock.patch.object(presence, 'signed_decisions_on', lambda: True), \
            mock.patch.object(presence, 'request_device', lambda: 'phone'), mock.patch.object(presence, '_verified_by', breaks), \
            mock.patch('erpnext_drive_integrations.portal.mobile.token_binding_now', lambda: 'trial'):
        status, text = post(CALL + 'owner_password_set', **body(master_password=password))
        check('owner_password_set, the check of the signature: breaks', status >= 500, (status, text[-300:].replace(password, '<the password>')))
    # A code, an address and what names the request of a new phone: the call breaks at its start, and before it begins, in a hook of the sign-in.
    phone_calls = CALL.replace('custom_hr.owner_api', 'phone_app.mobile_signup')
    for path, module, name in ((CALL + 'owner_recover_code', owner_recovery, '_request'), (CALL + 'owner_recover_state', owner_recovery, '_request'),
                               (phone_calls + 'status', signup, 'status'), (phone_calls + 'rekey_cue', signup, 'rekey_cue')):
        sent = every if path.startswith(CALL) else dict(phone, key_pk='k-1', key_proof=given['proof'] + '.c2lnbmF0dXJl')
        for where, what in ((module, name), (administrators, 'check_request')):
            with mock.patch.object(where, what, breaks):
                status, text = post(path, **body(**sent))
            check(f'{path.rsplit(".", 1)[-1]}, {what}: breaks', status >= 500, status)
    with mock.patch.object(administrators, 'check_request', breaks):
        status, text = post(CALL + 'owner_mail_set', **body(address=given['address']))
        check('owner_mail_set, check_request: breaks', status >= 500, status)
    check('the place where Frappe hides fields is ours', getattr(frappe.utils.logger.sanitized_dict, 'hides_ours', False))
    with mock.patch.object(ownership, '_hide', lambda *_: None), mock.patch.object(administrators, 'check_request', breaks):
        post(CALL + 'owner_recover_state', **body(signup_id=given['signup_unhidden']))
    # The search itself: without what hides it, the Recorder does keep a password.
    with mock.patch.object(ownership, 'hide_secrets', lambda *_, **__: None):
        post(CALL + 'owner_recover_password', signature=header_unhidden, **body(master_password=unhidden, signup_id='x' * 48, install_id='y' * 36))
    recorded(False)

    found = places([password, known, unhidden, header, header_unhidden, given['signup_unhidden'], given['proof'], *every.values()])
    print('found the word nobody hides in: ' + ', '.join(sorted(found[known])))
    everywhere = ' '.join(found[known])
    check('the search sees what the Recorder kept', 'recorder-requests' in everywhere, everywhere)
    check('and what the Error Log kept', 'Error Log' in everywhere, everywhere)
    check('and a file of the logs', 'file ' in everywhere, everywhere)
    check('without what hides it the Recorder keeps the password', any('recorder' in place for place in found[unhidden]), sorted(found[unhidden]))
    check('and the header of the signature', any('recorder' in place for place in found[header_unhidden]), sorted(found[header_unhidden]))
    check('the password lies nowhere', not found[password], sorted(found[password]))
    check('the header of the signature lies nowhere', not found[header], sorted(found[header]))
    kept = ' '.join(found[given['signup_unhidden']])
    check('without what hides it the Error Log keeps what names a request', 'Error Log' in kept, kept)
    check('and a file of the logs keeps it', 'file ' in kept, kept)
    for each, value in dict(every, key_proof=given['proof']).items():
        check(f'{each} lies nowhere', not found[value], sorted(found[value]))
    print('ALL TRIED')


if __name__ == '__main__' and sys.argv[1:] == ['run']:
    main()
