#!/usr/bin/env python3
"""After-release check: every ERP role that sends mail reaches the outgoing mail server (P261, 15 December 2026).

Production sent no mail for about a month: the ERP containers had no route to the mail server's private port (the
host entry that points the mail server's name at its internal address was missing), the SMTP connection failed, and
nothing stopped a release. This check runs `release_checks.outgoing_mail()` (the noreply sender's own TLS session and a
NOOP; no message is sent) inside each ERP role container and fails when any of them cannot reach the server.

    python3 tools/check_erp_mail.py --site SITE --suffix STACK_SUFFIX [--roles backend,queue-short,queue-long,scheduler]
    python3 tools/check_erp_mail.py --site SITE --container NAME [--container NAME ...]

Containers are named `<role>-<suffix>` (the ERP stack's naming). Prints one line per role (PASS or FAIL with the
reason; never a secret) and exits 1 when any role fails or is missing. Run on the ERP host as root, after the
migrate and restart of a release (docs/sop/production-release.md, step 8).
"""
import argparse
import json
import subprocess
import sys

DEFAULT_ROLES = ('backend', 'queue-short', 'queue-long', 'scheduler')  # the roles that send mail
MARK = 'MAIL_CHECK='
CODE = '''import os, json
os.chdir('/home/frappe/frappe-bench/sites')
import frappe
frappe.init(site=SITE)
frappe.connect()
try:
    from erpnext_drive_integrations.operations import release_checks
    print(MARK + json.dumps(release_checks.outgoing_mail()))
finally:
    frappe.destroy()
'''


def code_for(site):
    return CODE.replace('SITE', repr(site)).replace('MARK', repr(MARK))


def parse(output):
    """The role's answer from the container's output: {"ok", "problem"}; a missing or broken answer is a failure."""
    for line in reversed((output or '').splitlines()):
        if line.startswith(MARK):
            try:
                answer = json.loads(line[len(MARK):])
            except ValueError:
                break
            if isinstance(answer, dict) and isinstance(answer.get('ok'), bool):
                return {'ok': answer['ok'], 'problem': answer.get('problem')}
            break
    return {'ok': False, 'problem': 'no answer from the check'}


def check_container(name, site, run=subprocess.run):
    try:
        done = run(['docker', 'exec', name, '/home/frappe/frappe-bench/env/bin/python', '-c', code_for(site)],
                   capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as error:
        return {'ok': False, 'problem': 'the container could not be asked: ' + type(error).__name__}
    if done.returncode != 0 and MARK not in (done.stdout or ''):
        missing = 'No such container' in (done.stderr or '')
        return {'ok': False, 'problem': 'container missing' if missing else
                'the check did not run (exit %d)' % done.returncode}
    return parse(done.stdout)


def main(argv=None, run=subprocess.run, out=print):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--site', required=True)
    parser.add_argument('--suffix')
    parser.add_argument('--roles', default=','.join(DEFAULT_ROLES))
    parser.add_argument('--container', action='append', default=[])
    args = parser.parse_args(argv)
    names = list(args.container)
    if args.suffix:
        names += ['%s-%s' % (role.strip(), args.suffix) for role in args.roles.split(',') if role.strip()]
    if not names:
        parser.error('name the containers (--container) or the stack suffix (--suffix)')
    failed = 0
    for name in names:
        result = check_container(name, args.site, run)
        if result['ok']:
            out('PASS outgoing mail server reached from %s' % name)
        else:
            failed += 1
            out('FAIL outgoing mail server not reached from %s: %s' % (name, result['problem']))
    out('SUMMARY %d of %d roles reach the outgoing mail server' % (len(names) - failed, len(names)))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
