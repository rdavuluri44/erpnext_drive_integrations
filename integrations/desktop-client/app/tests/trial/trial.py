#!/usr/bin/env python3
"""The checks of a trial on a test site that a script can do. Every check only reads. Written with AI assistance (Claude).
"closed without a sign-in" is seen from outside, so it may be the sign-in service in front that closes; what the business system itself
answers to a person without the right is tried by people.

    python trial.py web --profile runtime-profile.json          from any computer: the addresses, as somebody who is not signed in
    python trial.py numbers --bench "<bench command>" --out before.json      on the server: who has which role, as counts
    python trial.py compare before.json after.json              nobody lost a role or an account over an update
    python trial.py server --bench "<bench command>" [--details report.json]  on the server, after the migrate

`--bench` is the beginning of the command on that server, for example "docker exec backend bench --site erp.example.com".
Names and addresses come from the profile or an argument. From the profile only `hosts` and `support_relay.host` are read. The
screen shows check names, codes and counts, never a value; names go only into the file of `--details`, which only its maker may read.
Ends with 0 (all passed), 1 (something failed) or 2 (something could not be tried)."""
import argparse
import ast
import base64
import http.client
import json
import os
import shlex
import socket
import ssl
import subprocess
import sys
import time

PASS, FAIL, NOT_RUN, LOOK = 'PASS', 'FAIL', 'NOT RUN', 'LOOK'
E = 'erpnext_drive_integrations.'
CLOSED = (301, 302, 303, 307, 401, 403, 404)      # to the sign-in, or refused
CERTIFICATE_DAYS = 14
ALIVE = {'chat': '/_matrix/client/versions', 'chat-call': '/livekit/jwt/healthz'}      # these have no page at "/"
NO_PAGE = ('relay',)     # no web page at all: only the certificate, and the relay's own check below
# The internet relay of calls was taken out on 25 December 2026. An older profile may still name it; nothing answers there.
GONE = ('chat-turn',)
PAGES = ('/admin-report', '/admin-updates', '/admin-board', '/admin-computer', '/admin-console', '/received-file', '/data-window', '/full-rights', '/app')
CALLS = ('admin_record.api.report', 'admin_record.api.copy', 'custom_hr.owner_api.owner_state', 'custom_hr.owner_api.administrators_list',
         'custom_hr.personal_api.mine', 'custom_hr.personal_api.waiting', 'custom_hr.personal_api.owner_data_list',
         'custom_hr.personal_api.window_choices', 'desktop_updates.api.overview')
NUMBERS = ('select r.role, count(distinct u.name) from `tabHas Role` r join `tabUser` u on u.name=r.parent and u.enabled=1 '
           "where r.parenttype='User' group by r.role",
           "select user_type, count(*) from `tabUser` where enabled=1 group by user_type")


class Results(list):
    def add(self, mark, name, note=''):
        self.append((mark, name))
        print(f'{mark:8}{name}' + (f': {note}' if note else ''), flush=True)

    def end(self):
        marks = [mark for mark, _ in self]
        print('SUMMARY ' + ', '.join(f'{marks.count(mark)} {mark}' for mark in (PASS, FAIL, NOT_RUN, LOOK)))
        return 1 if FAIL in marks or not marks else 2 if NOT_RUN in marks else 0


# ---------- from outside ----------

def ask(address, path, headers=None, method='GET'):
    """(status, where it leads). `address`: a host name, or http://127.0.0.1:<port> for the stand-ins. No redirect is followed."""
    if address.startswith('http://127.0.0.1:'):
        line = http.client.HTTPConnection(address[len('http://'):], timeout=15)
    else:
        line = http.client.HTTPSConnection(address, timeout=15, context=ssl.create_default_context())
    try:
        line.request(method, path, headers={'User-Agent': 'trial-check', **(headers or {})})
        answer = line.getresponse()
        answer.read(1 << 16)
        return answer.status, answer.getheader('Location') or ''
    finally:
        line.close()


def certificate_days(host):
    with socket.create_connection((host, 443), timeout=15) as plain:
        with ssl.create_default_context().wrap_socket(plain, server_hostname=host) as line:
            return (ssl.cert_time_to_seconds(line.getpeercert()['notAfter']) - time.time()) / 86400


def hosts_of(path):
    """Only the host names: the profile also holds secrets, so nothing else of it is kept or shown."""
    try:
        with open(path, encoding='utf-8') as file:
            whole = json.load(file)
        hosts = {name: host for name, host in whole['hosts'].items() if isinstance(host, str) and host and name not in GONE}
        relay = whole.get('support_relay')
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        raise SystemExit('The profile cannot be read, or has no "hosts".') from None
    if relay:
        hosts['relay'] = relay.get('host') if isinstance(relay, dict) and relay.get('host') else hosts.get('erp')
    return hosts


def web(hosts, results):
    def check(name, host, path, good, **more):
        if host not in hosts:
            return results.add(NOT_RUN, name, f'the profile names no "{host}"')
        for again in (True, False):     # one answer may get lost on the way; two are a fault
            try:
                status, leads = ask(hosts[host], path, **more)
                break
            except (OSError, http.client.HTTPException) as error:
                if not again:
                    return results.add(FAIL, name, type(error).__name__)
        results.add(PASS if good(status, leads) else FAIL, name, str(status))

    for name in sorted(hosts):
        if name not in NO_PAGE:
            check(f'{name} answers', name, ALIVE.get(name, '/'), lambda status, _: status < 500)
        if not hosts[name].startswith('http://127.0.0.1:'):
            try:
                days = int(certificate_days(hosts[name]))
                results.add(PASS if days >= CERTIFICATE_DAYS else FAIL, f'{name} certificate', f'{days} days left')
            except OSError as error:
                results.add(FAIL, f'{name} certificate', type(error).__name__)
    check('the sign-in service is alive', 'sso', '/-/health/live/', lambda status, _: status in (200, 204))
    check('the page for senders opens without a sign-in', 'erp', '/file-request', lambda status, _: status == 200)
    for path in PAGES:
        check(f'closed without a sign-in: {path}', 'erp', path, lambda status, _: status in CLOSED)
    for call in CALLS:
        check(f'closed without a sign-in: {call}', 'erp', f'/api/method/{E}{call}', lambda status, _: status in CLOSED)
    check('Drive gives no app tokens', 'drive', '/auth-app/tokens', lambda status, _: status == 403)
    made_up = 'Basic ' + base64.b64encode(b'nobody:nothing').decode()
    check('Drive takes no password', 'drive', '/', lambda status, _: status == 403, headers={'Authorization': made_up})
    page = {'Sec-Fetch-Dest': 'document', 'Sec-Fetch-Mode': 'navigate'}
    for path in ('/', '/index.html'):
        check(f'the chat page {path} leads to the Desk', 'chat-web', path, headers=page,
              good=lambda status, leads: status in (301, 302, 307, 308) and hosts.get('erp', '\0') in leads)
    zeros = '0' * 64
    check('the help relay refuses a made-up address', 'relay', f'/support-relay/{"0" * 32}/1-{zeros}-{zeros}', lambda status, _: status == 403)


# ---------- on the server ----------

class Unusable(Exception):
    pass


def bench(command, method, *args):
    """What `bench execute` answers. Its error text may hold values, so only the kind of failure is told."""
    line = [*shlex.split(command), 'execute', method, *(['--args', json.dumps(args)] if args else [])]
    try:
        done = subprocess.run(line, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Unusable(type(error).__name__) from None
    if done.returncode:
        raise Unusable(f'the command ended with {done.returncode}')
    return answer_in(done.stdout)


def answer_in(text):
    """The answer is the last value printed: from the first line on that makes the rest one value. Nothing printed: None."""
    lines = text.strip().splitlines()
    for start in range(len(lines)):
        rest = '\n'.join(lines[start:])
        for read in (json.loads, ast.literal_eval):
            try:
                return read(rest)
            except (ValueError, SyntaxError, MemoryError, RecursionError):
                pass
    if lines:
        raise Unusable('the answer cannot be read')
    return None


def _same_person(answer):
    return PASS if answer['clean'] is True else FAIL, f'{answer["sign_ins"]} sign-ins, {answer["without_the_claim"]} without the claim, setting {answer["setting"]}'


def _keys(answer):
    refused = [row for row in answer or [] if row['refused']]
    return FAIL if refused else PASS, f'{len(answer or [])} accounts with a key, {len(refused)} refused'


def _roles(answer):
    return LOOK if answer else PASS, f'{len(answer or {})} administrators lose a role at the next migrate'


def _texts(answer):
    mark = FAIL if answer['stops'] else LOOK if answer['print_one'] else PASS
    return mark, f'{len(answer["stops"])} stop, {len(answer["print_one"])} to be printed once'


def _papers(answer):
    count = sum((answer or {}).values())
    return FAIL if count else PASS, f'{count} public files of personal records'


def _links(answer):
    waiting = {key: len(answer.get(key) or ()) for key in ('untrusted_links', 'without_employee', 'approvers_refused')}
    return LOOK if any(waiting.values()) else PASS, ', '.join(f'{key} {count}' for key, count in waiting.items())


SERVER = (('each session belongs to the person at the sign-in service', 'portal.same_person.check', _same_person),
          ('programs with a key are on the owner\'s list', 'custom_hr.api_keys.with_a_key', _keys),
          ('roles the update takes from administrators', 'custom_hr.personal_roles.affected', _roles),
          ('the company\'s own texts still print', 'custom_hr.personal_data.formats_that_stop', _texts),
          ('no paper of a personal record is public', 'custom_hr.personal_data.public_papers', _papers),
          ('accounts and employee records', 'custom_hr.hr_requests.release_report', _links))


def server(command, results, details=None):
    kept = {}
    for name, method, judge in SERVER:
        try:
            answer = kept[method] = bench(command, E + method)
            results.add(*(lambda mark, note: (mark, name, note))(*judge(answer)))
        except Unusable as error:
            results.add(NOT_RUN, name, str(error))
        except (KeyError, TypeError, AttributeError):
            results.add(NOT_RUN, name, 'an answer of another form')
    if details:
        keep(details, kept)


def keep(path, value):
    """A new file that only its maker may read; never over an older one, which may be the only "before"."""
    try:
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8') as file:
            json.dump(value, file, indent=1, default=str)
    except FileExistsError:
        raise SystemExit('That file is there already. Name a new one.') from None


def numbers(command):
    try:
        roles, kinds = ({str(name): int(count) for name, count in bench(command, 'frappe.db.sql', query) or ()} for query in NUMBERS)
    except Unusable as error:
        raise SystemExit(f'The numbers cannot be read: {error}.') from None
    return {'roles': roles, 'accounts': kinds}


def compare(before, after, results):
    for part in ('accounts', 'roles'):
        less = {name: (count, after[part].get(name, 0)) for name, count in before[part].items() if after[part].get(name, 0) < count}
        for name, (was, now) in sorted(less.items()):
            results.add(FAIL if part == 'accounts' else LOOK, f'{part}: {name}', f'{was} before, {now} now')
        if not less:
            results.add(PASS, f'{part}: none fewer than before')


def main(argv=None):
    parser = argparse.ArgumentParser(description='The checks of a trial that a script can do. Every check only reads.')
    parts = parser.add_subparsers(dest='part', required=True)
    one = parts.add_parser('web')
    one.add_argument('--profile')
    one.add_argument('--host', action='append', default=[], metavar='NAME=ADDRESS', help='beside or instead of the profile\'s')
    for name in ('numbers', 'server'):
        one = parts.add_parser(name)
        one.add_argument('--bench', required=True)
        one.add_argument('--out' if name == 'numbers' else '--details', required=name == 'numbers')
    one = parts.add_parser('compare')
    one.add_argument('before')
    one.add_argument('after')
    asked, results = parser.parse_args(argv), Results()
    if asked.part == 'numbers':
        keep(asked.out, numbers(asked.bench))
        print('Kept.')
        return 0
    if asked.part == 'web':
        hosts = hosts_of(asked.profile) if asked.profile else {}
        if any('=' not in one for one in asked.host):
            parser.error('--host is NAME=ADDRESS')
        hosts.update(one.split('=', 1) for one in asked.host)
        web(hosts, results)
    elif asked.part == 'server':
        server(asked.bench, results, asked.details)
    else:
        loaded = []
        for path in (asked.before, asked.after):
            with open(path, encoding='utf-8') as file:
                loaded.append(json.load(file))
        compare(*loaded, results)
    return results.end()


if __name__ == '__main__':
    sys.exit(main())
