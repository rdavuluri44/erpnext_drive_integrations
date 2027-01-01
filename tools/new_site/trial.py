"""P403: our app on a brand-new site, with the real Frappe, ERPNext, Frappe HR and the two apps for India of the versions we pin.

Run by .github/workflows/new-site.yml inside a throwaway container, from the folder `sites`. It installs, migrates twice, runs the setup
wizard over the web as the built-in Administrator and then tries to bring the set-up about again. Made-up names only.
"""
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import requests

SITE, WEB = 'new.localhost', 'http://127.0.0.1:8000'
FIRST, SECOND, THIRD = 'first@example.com', 'second@example.com', 'third@example.com'
BUILT_IN = secrets.token_hex(12)
W = '/api/method/frappe.desk.page.setup_wizard.setup_wizard.'
failed = []


def check(what, good, seen=''):
    print(('  ok      ' if good else '  FAILED  ') + what + ('' if good else f': {seen}'))
    if not good:
        failed.append(what)


def frappe_command(*words, fine=True):
    done = subprocess.run([sys.executable, '-m', 'frappe.utils.bench_helper', 'frappe', *words], capture_output=True, text=True)
    if done.returncode and fine:
        print(done.stdout[-3000:], done.stderr[-6000:])
        sys.exit(f'STOPPED: {words[:3]} answered {done.returncode}')
    return done


LOOK = '''
import json, frappe
frappe.init(site=%r); frappe.connect()
from erpnext_drive_integrations.custom_hr import administrators, app_settings, ownership
from frappe.email.email_body import get_footer
stored = frappe.db.get_singles_dict("Phone App Settings")
newest = app_settings.newest_record() or {}
app_settings.check_settings()
system = frappe.db.get_singles_dict("System Settings")
state = ownership.read()
print("LOOK" + json.dumps({
  "stamp": stored.get("hr_link_stamp_since"), "official": (newest.get("app") or {}).get("hr_link_stamp_since"),
  "versions": frappe.db.count("Phone App Settings Version"), "held": app_settings.check_settings()["held"],
  "alerts": frappe.get_all("System Alert", fields=["*"], limit=50) if frappe.db.exists("DocType", "System Alert") else None,
  "number_format": system.get("number_format"), "language": system.get("language"), "time_zone": system.get("time_zone"),
  "complete": frappe.is_setup_complete(), "holders": administrators.holders(),
  "admins": state.get("admins") if isinstance(state, dict) else str(state),
  "roles": {u: frappe.get_all("Has Role", filters={"parent": u, "parenttype": "User"}, pluck="role") for u in frappe.get_all("User", pluck="name")},
  "footer": get_footer(None), "advertised": frappe.get_hooks("default_mail_footer"),
  "errors": frappe.get_all("Error Log", fields=["name", "method", "error"], order_by="creation asc", limit=0),
}, default=str))
frappe.db.commit()
'''


def look():
    return in_the_site(LOOK % SITE)


def in_the_site(code):
    """Runs this in the site as the server does, and answers what it prints after LOOK."""
    done = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    line = next((line for line in done.stdout.splitlines() if line.startswith('LOOK')), None)
    if not line:
        sys.exit(f'STOPPED: the site cannot be read\n{done.stderr[-4000:]}')
    return json.loads(line[4:])


KNOWN = set()   # the error log's rows that were looked at


def nothing_only_logged(when, now, expected=()):
    """A step that failed, was logged and passed over looks like a good update from outside: it is a failure here. `expected`: the beginnings of
    the titles this turn must write."""
    new = [row for row in now['errors'] if row['name'] not in KNOWN]
    KNOWN.update(row['name'] for row in now['errors'])
    wrong = [row for row in new if not str(row['method']).startswith(tuple(expected))]
    check(f'{when}: no step only wrote an error into the log', not wrong, '\n'.join(f"{row['method']}\n{str(row['error'])[-1500:]}" for row in wrong))
    for each in expected:
        check(f'{when}: the log names "{each}"', any(str(row['method']).startswith(each) for row in new), [row['method'] for row in new])


def settings_are_well(when, now, stamp=None):
    check(f'{when}: ERPNext still has its line for the end of a mail', 'ERPNext' in str(now['advertised']), now['advertised'])
    check(f'{when}: no mail of ours ends with it', 'ERPNext' not in now['footer'] and 'Sent via' not in now['footer'], now['footer'])
    check(f'{when}: the time stamp is in the settings version', now['stamp'] and now['stamp'] == now['official'], (now['stamp'], now['official']))
    check(f'{when}: no security setting counts as written around the page', now['held'] == [], now['held'])
    alarms = [a for a in now['alerts'] or [] if 'outside its page' in json.dumps(a) and str(a.get('status', '')).lower() == 'open']
    check(f'{when}: no alarm', not alarms, alarms)
    if stamp:
        check(f'{when}: the time stamp has not moved', now['stamp'] == stamp, (stamp, now['stamp']))


class Browser:
    def __init__(self, user=None, password=None):
        self.http, self.web = requests.Session(), WEB
        self.http.headers['Host'] = SITE
        if user:
            answer = self.post('/api/method/login', usr=user, pwd=password)
            check(f'{user.split("@")[0]} signs in', answer.status_code == 200, answer.text[-3500:])

    def post(self, path, **values):
        return self.http.post(WEB + path, data=values, timeout=600, allow_redirects=False)

    def get(self, path):
        return self.http.get(WEB + path, timeout=60, allow_redirects=False)

    def rest(self, how, path, **values):
        return self.http.request(how, WEB + '/api/resource/' + path, json=values, timeout=60)

    def who(self):
        return self.get('/api/method/frappe.auth.get_logged_user').json().get('message')


def wizard_args(email, password):
    today = time.gmtime(time.time() + 19800)        # in India, as the site
    year = today.tm_year - (today.tm_mon < 4)       # the fiscal year today is in
    return json.dumps({'language': 'English', 'country': 'India', 'timezone': 'Asia/Kolkata', 'currency': 'INR', 'full_name': 'First Person',
                       'email': email, 'password': password, 'company_name': 'Example Works', 'company_abbr': 'EW',
                       'chart_of_accounts': 'Standard', 'fy_start_date': f'{year}-04-01', 'fy_end_date': f'{year + 1}-03-31', 'setup_demo': 0})


def main():
    # The trial builds no assets. Frappe reads their list whenever a form is customised, and wants every page part a form names in it.
    os.makedirs('assets', exist_ok=True)
    if not os.path.exists('assets/assets.json'):
        with open('assets/assets.json', 'w') as out:
            json.dump({f'{part.parts[2]}.page.{part.parent.name.replace("_", "-")}.island.js': f'/assets/frappe/dist/js/{part.name}'
                       for part in Path('../apps').glob('*/*/*/page/*/*.island.js')}, out)
    print('A new site')
    frappe_command('new-site', SITE, '--db-root-password', os.environ.get('DB_ROOT', 'throwaway'), '--admin-password', BUILT_IN,
                   '--mariadb-user-host-login-scope=%')
    for app in ('erpnext', 'hrms', 'india_compliance', 'india_payroll', 'payment_integration_utils', 'razorpayx_integration', 'insights'):
        frappe_command('--site', SITE, 'install-app', app)
    done = frappe_command('--site', SITE, 'install-app', 'erpnext_drive_integrations', fine=False)
    check('our app installs before the wizard', done.returncode == 0, (done.stdout + done.stderr)[-3000:])
    if failed:
        return
    import pay_levels
    pay_levels.as_it_stands('after the install', check, in_the_site)
    now = look()
    check('the formats of India are set although no language is chosen', now['number_format'] == '#,##,###.##' and not now['language'],
          (now['number_format'], now['language']))
    settings_are_well('after the install', now)
    nothing_only_logged('after the install', now)
    stamp = now['stamp']
    print('The first migrate')
    frappe_command('--site', SITE, 'migrate', '--skip-search-index')
    now = look()
    settings_are_well('after the first migrate', now, stamp)
    nothing_only_logged('after the first migrate', now)

    print('The setup wizard, over the web')
    web = open('/bench/logs/web.txt', 'w')
    server = subprocess.Popen([sys.executable, '-m', 'frappe.utils.bench_helper', 'frappe', '--site', SITE, 'serve', '--port', '8000', '--noreload'],
                              stdout=web, stderr=web)
    try:
        for _ in range(60):
            try:
                requests.get(WEB + '/api/method/ping', headers={'Host': SITE}, timeout=5)
                break
            except requests.RequestException:
                time.sleep(1)
        over_the_web(stamp)
    finally:
        server.terminate()


def over_the_web(stamp):
    built_in, password = Browser('Administrator', BUILT_IN), secrets.token_hex(12) + 'Aa!'
    answer = built_in.post(W + 'setup_complete', args=wizard_args(FIRST, password))
    check('the wizard ends well', answer.status_code == 200 and (answer.json().get('message') or {}).get('status') == 'ok', answer.text[-3000:])
    if failed:
        return print(json.dumps(look()['errors'], indent=1).replace('\\n', '\n')[-6000:])
    now = look()
    held = now['roles'].get(FIRST) or []
    check('the site is set up', now['complete'] and now['language'], now['complete'])
    check('its first user is the administrator, in the record too', now['holders'] == [FIRST] == now['admins'], (now['holders'], now['admins']))
    check('without the report reader role', 'System Manager' in held and 'Phone Report Reader' not in held, held)
    print('  the first user holds:', ', '.join(sorted(held)))
    check('the browser goes on as the first user', built_in.who() == FIRST, built_in.who())

    print('Set-up cannot be brought about again')
    first, again = Browser(FIRST, password), Browser('Administrator', BUILT_IN)
    for who, browser in (('the first user', first), ('the built-in account', again)):
        for call, values in (('setup_complete', {'args': wizard_args(SECOND, password)}),
                             ('initialize_system_settings_and_user', {'system_settings_data': '{}', 'user_data': wizard_args(SECOND, password)}),
                             ('complete_app_setup', {'country': 'India'})):
            answer = browser.post(W + call, **values)
            check(f'{who}: {call} is refused', answer.status_code == 403 and 'server_only' in answer.text, (answer.status_code, answer.text[-300:]))
    row = first.get('/api/resource/Installed Applications/Installed Applications').json().get('data', {}).get('installed_applications', [])
    for each in row:
        if each.get('app_name') in ('frappe', 'erpnext'):
            answer = first.rest('PUT', f'Installed Application/{each["name"]}', is_setup_complete=0)
            check(f'{each["app_name"]} is not marked as new again', answer.status_code >= 400, (answer.status_code, answer.text[-200:]))
    first.rest('PUT', 'System Settings/System Settings', setup_complete=0)   # a field nobody decides by: the wizard stays shut
    for who, browser in (('the first user', first), ('the built-in account', again)):
        answer = browser.post(W + 'setup_complete', args=wizard_args(SECOND, password))
        check(f'{who}: the wizard is refused after that too', answer.status_code == 403, answer.status_code)
        answer = browser.rest('POST', 'User', email=SECOND, first_name='Second', send_welcome_email=0,
                              roles=[{'role': 'Phone Report Reader'}, {'role': 'System Manager'}])
        check(f'{who} makes no second one with both roles', answer.status_code >= 400, (answer.status_code, answer.text[-300:]))
        answer = browser.rest('POST', 'User', email=SECOND, first_name='Second', send_welcome_email=0, roles=[{'role': 'Phone Report Reader'}])
        check(f'{who} does not give the report reader role', answer.status_code >= 400 and 'owner_only' in answer.text, (answer.status_code, answer.text[-300:]))
    now = look()
    check('nobody holds the report reader role and no second user is there',
          SECOND not in now['roles'] and not [u for u, r in now['roles'].items() if 'Phone Report Reader' in r], list(now['roles']))

    print('Ordinary work goes on')
    answer = first.rest('POST', 'User', email=THIRD, first_name='Third', send_welcome_email=0)
    check('the administrator makes an ordinary account', answer.status_code == 200, (answer.status_code, answer.text[-900:]))
    answer = first.rest('PUT', f'User/{FIRST}', first_name='Priya')
    check('nobody changes their own name', answer.status_code == 403 and 'name_fixed' in answer.text, (answer.status_code, answer.text[-900:]))
    answer = first.rest('PUT', f'User/{FIRST}', bio='New here')
    check('the first user changes something else in their own account', answer.status_code == 200, (answer.status_code, answer.text[-900:]))
    now = look()
    # Every new account gets the profile role of the thin clients; it opens nothing of others.
    check('which gives nobody a role', now['holders'] == [FIRST] and 'Phone Report Reader' not in now['roles'][FIRST]
          and not set(now['roles'].get(THIRD) or []) - {'All', 'Guest', 'Desk User', 'Personal profile on thin clients'}, now['roles'].get(THIRD))

    print('The signed-out page')
    for path in ('/signed_out', '/signed-out'):
        answer = first.get(path)
        check(f'{path}, signed in: on to the end of the sign-out', answer.status_code == 302 and answer.headers.get('Location') ==
              'https://erp.example.com/api/method/erpnext_drive_integrations.portal.sso.finish_logout', (answer.status_code, answer.headers.get('Location')))
        answer = first.get(path + '?redirect-to=https://evil.example.net/&location=https://evil.example.net/')
        check(f'{path}: no address from the link is followed', 'evil' not in str(answer.headers.get('Location')), answer.headers.get('Location'))
    answer = Browser().get('/signed_out')
    check('/signed_out, signed out: the page', answer.status_code == 200 and 'You’re signed out' in answer.content.decode(), answer.status_code)
    first.get('/api/method/erpnext_drive_integrations.portal.sso.finish_logout')
    check('the end of the sign-out signs out, so nothing goes round', first.get('/signed_out').status_code == 200)

    print('The first sign-in after the cache was emptied')
    frappe_command('--site', SITE, 'clear-cache')
    Browser(FIRST, password)

    print('Personal records in the other apps')
    import records
    first = Browser(FIRST, password)   # the step before signed this account out
    records.look_at(first, FIRST, check, in_the_site, Browser)

    print('Yearly pay and bank details, asked for by an HR Exec, a manager and an employee')
    pay_levels.tried(check, in_the_site, Browser)

    print('Many people sign in at the same moment')
    import tickets
    tickets.at_once(first, check, in_the_site, Browser)
    print('Who made a record, with and without the guard')
    import makers
    makers.tried(first, check, in_the_site)

    print('Approval routes for leave, expense claims and shift requests')
    import routes
    routes.tried(check, in_the_site)

    print('The people without attendance, day by day')
    import closing
    closing.tried(check, in_the_site)

    print('The unfinished papers of the day before, and a paper that comes late')
    import papers
    papers.tried(check, in_the_site)

    print('Nobody under 18')
    import ages
    ages.tried(check, in_the_site, Browser, Browser(FIRST, password))

    print('Files in a mail, with several calls at the same moment')
    import mail_links
    mail_links.tried(check, in_the_site)

    print('The ERP\'s own mails, through Frappe\'s queue to a mail server')
    import erp_mails
    erp_mails.tried(check, frappe_command)

    print('What Guest keeps: a deletion Frappe refuses, a leaving that is taken back, a rename')
    import guest_boxes
    guest_boxes.tried(check, in_the_site)

    print('More companies, over the web: the first of another country, and a second in India')
    for country, currency, short in (('United Arab Emirates', 'AED', 'EU'), ('South Africa', 'ZAR', 'EZ'), ('Italy', 'EUR', 'EI'), ('India', 'INR', 'E2')):
        answer = first.rest('POST', 'Company', company_name=f'Example {country}', abbr=short, country=country, default_currency=currency,
                            chart_of_accounts='Standard', create_chart_of_accounts_based_on='Standard Template')
        check(f'a company in {country}', answer.status_code == 200, (answer.status_code, answer.text[-1500:]))

    records.ticked_before(check, in_the_site)
    pay_levels.put_rights(check, in_the_site)
    import old_rows
    old_rows.put(check, in_the_site)
    KNOWN.update(row['name'] for row in look()['errors'])   # of the work over the web until here
    print('Two more migrates')
    for turn in ('second', 'third'):
        done = frappe_command('--site', SITE, 'migrate', '--skip-search-index')
        now = look()
        settings_are_well(f'after the {turn} migrate', now, stamp)
        nothing_only_logged(f'after the {turn} migrate', now, old_rows.LOGGED if turn == 'second' else ())
        check(f'after the {turn} migrate: the same administrator', now['holders'] == [FIRST] == now['admins'], (now['holders'], now['admins']))
        records.gone_after(check, in_the_site)
        pay_levels.after_migrate(f'after the {turn} migrate', check, in_the_site, done.stdout)
        if turn == 'second':
            old_rows.seen(check, in_the_site)
    print('The error log of the site:')
    for row in now['errors']:
        print('   ', row['method'], '|', str(row['error']).strip().splitlines()[-1][:300] if row['error'] else '')

    print('A failed call with the master password in it: where the password lies afterwards')
    for name in ('monitor', 'enable_frappe_logger'):
        frappe_command('--site', SITE, 'set-config', '-p', name, '1')
    import secrets_in_logs
    secrets_in_logs.tried(check, FIRST, password)

    print('The owner record, with real connections at the same moment')
    import owner_record
    owner_record.tried(check)

    print('What somebody from outside may open')
    import outside_readers
    outside_readers.tried(check, in_the_site)

    print('Two people decide about one key at the same moment, with real connections')
    frappe_command('--site', SITE, 'set-config', '-p', 'cloud_test_copy', 'True')   # this site is thrown away after the last step
    os.environ['CLOUD_DEPLOYMENT_TIER'] = 'test'
    for part in ('held_by_hr', 'mark_and_lift', 'let_in_again'):
        done = frappe_command('--site', SITE, 'execute', 'erpnext_drive_integrations.custom_hr.real_database_integration_tests.run',
                              '--kwargs', json.dumps({'site': SITE, 'only': part}), fine=False)
        for line in done.stdout.splitlines():
            print('   ', line)
        good = done.returncode == 0 and 'REAL_DATABASE_PASS' in done.stdout
        check(f'the check on the real database: {part}', good, done.returncode)
        if not good:
            print(done.stderr[-6000:])


if __name__ == '__main__':
    main()
    print('NEW_SITE_FAILED: ' + '; '.join(failed) if failed else 'NEW_SITE_OK')
    sys.exit(bool(failed))
