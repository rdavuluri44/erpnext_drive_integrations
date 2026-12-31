#!/usr/bin/env python3
"""Which faults does an ONLYOFFICE image have, and does our build of its spreadsheet script repair them? One table (P61).

    faults.py                                      everything: the untouched image, then with our build. Needs Docker and Playwright; takes hours
    faults.py --image IMAGE --untouched            another image alone: a new release our build is not made for yet
    faults.py --only OFFICE-20 --only OFFICE-21    some faults
    faults.py start image|ours|plain               only starts an editor
    faults.py try image|ours [part ...]            one side, some parts; the answers go to out/faults-....json
    faults.py table FILE ...                       the table from such answers

--kit is the folder with our two built files (default: editor/ beside this file). Never where an editor for people runs: the container is made anew.
Every case is judged by what is right, the same on both sides. "there" = at least one case of the fault went wrong; "not known" = a case could not be tried.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT, DS = HERE.parents[1], '/var/www/onlyoffice/documentserver'
NAME = 'editor'                      # the trials ask for it by this name
FILTER, TABLE, FOLLOW, UNDO, RULES = 'filter_trial.py', 'table_trial.py', 'follow_trial.py', 'undo_trial.py', 'rules_trial.py'
# register entry: (the fault in one line, the trial and its parts, the cases that show it; none named = all of them)
FAULTS = {
    'OFFICE-2': ('a column of a view with nothing inside: the file does not open', (FILTER, 'view'), ('a column with nothing inside', 'the same, shown to two people')),
    'OFFICE-8': ('a view made from a date filter: the save fails', (FILTER, 'clean'), ('filtered by a month, a view made from it',)),
    'OFFICE-11': ('our rule: a typed date shows as 22-Dec-26', (RULES, 'rules'), ('a typed date',)),
    'OFFICE-14': ('row height counts one line of a merged, wrapped text', (RULES, 'rules'), ('row height of a merged, wrapped text',)),
    'OFFICE-15': ('a view that does not know the table: a filter stops the editor', (FILTER, 'view'),
                  ('the view has no entry', 'the entry is from when the table was a range', 'an entry of a table that is gone', 'another person filtered in Default first')),
    'OFFICE-16': ('our rule: stored private views are left out', (FILTER, 'clean'), ('start clean', 'only private views, one cell typed')),
    'OFFICE-17': ('a view made from a filter by words shows no rows', (FILTER, 'clean'), ('filtered by words, a view made from it',)),
    'OFFICE-19': ('filter buttons off and on: the old filter stays in the view', (FILTER, 'made'), ()),
    'OFFICE-20': ('a table whose file spells out its heading row: the heading is sorted along', (TABLE, 'heading'), ()),
    'OFFICE-21': ('a table renamed while views filter it: the filter cannot be cleared', (TABLE, 'rename'), ()),
    'OFFICE-22': ('hidden rows do not follow their records', (FOLLOW, 'one', 'two', 'more'), ()),
    'OFFICE-23': ('table rows deleted under a filter take hidden rows along', (FOLLOW, 'stay'), ()),
    'OFFICE-24': ("undo with two people changes the other's cells", (UNDO, 'cases'), ()),
}
LINE = re.compile(r'^(ok   |WRONG) (.+)$')


def pinned():
    return json.loads((HERE / 'filter-view-check.json').read_text(encoding='utf-8'))['image']


def docker(*a, ok=True):
    done = subprocess.run(['docker', *a], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if ok and done.returncode:
        raise SystemExit(f'docker {a[0]}: {done.stderr.strip()[-600:]}')
    return done.stdout.strip()


def start(side, image, kit):
    """A fresh editor on localhost:8080, as a site has it; `image`: without our build of the script; `plain`: without our page too. Says the version and which build runs."""
    if docker('ps', '-aq', '-f', f'name=^{NAME}$') and not docker('ps', '-aq', '-f', f'name=^{NAME}$', '-f', 'label=faults=trial'):
        raise SystemExit(f'a container named {NAME} that is not of this trial runs here')
    docker('rm', '-f', NAME, ok=False)
    mounts = {ROOT / 'deployment/config/onlyoffice-local-production-linux.json': '/etc/onlyoffice/documentserver/local-production-linux.json',
              HERE / 'plugins/visiblecells': DS + '/sdkjs-plugins/visiblecells'}
    first = ''
    if side != 'plain':
        mounts[HERE / 'editor-wopi.ejs'] = DS + '/web-apps/apps/api/wopi/editor-wopi.ejs'
    if side == 'ours':
        mounts[Path(kit).resolve()], first = '/opt/cloud/editor', 'python3 /opt/cloud/editor/use.py || exit 9; '
    docker('run', '-d', '--name', NAME, '--label', 'faults=trial', '--add-host', 'office-collaboration:172.17.0.1', '-p', '127.0.0.1:8080:80', '-e', 'JWT_ENABLED=false', '-e', 'JWT_SECRET=made-up', '-e', 'WOPI_ENABLED=true',
           '-e', 'GENERATE_FONTS=false', '--entrypoint', '/bin/sh', *(x for a, b in mounts.items() for x in ('-v', f'{a}:{b}:ro')), image,
           '-c', first + 'exec /app/ds/run-document-server.sh')
    # the image starts its services twice; a file opened in between is closed again
    for asked, right in ((('curl', '-fs', 'http://localhost/healthcheck'), lambda said: said == 'true'),
                         (('grep', '-c', 'server listening', '/var/log/onlyoffice/documentserver/docservice/out.log'), lambda said: said.isdigit() and int(said) >= 2)):
        for _ in range(110):
            if docker('inspect', '-f', '{{.State.Running}}', NAME) != 'true':
                raise SystemExit('the editor stopped: ' + docker('logs', '--tail', '20', NAME, ok=False)[-1500:])
            if right(docker('exec', NAME, *asked, ok=False)):
                break
            time.sleep(4)
        else:
            raise SystemExit('the editor did not become ready')
    time.sleep(15)
    found = re.search(r'Version: ([\d.]+) \(build:(\d+)\)', docker('exec', NAME, 'head', '-c', '1500', DS + '/sdkjs/cell/sdk-all-min.js'))
    version = '.'.join(found.groups()) if found else 'unknown'
    runs = docker('exec', NAME, 'python3', '/opt/cloud/editor/use.py', '--which') if side == 'ours' else 'image'
    print(f'editor {version}, script: {runs}', flush=True)
    if side == 'ours' and not runs.startswith('ours'):
        raise SystemExit('our build is not made for this image: build it from its source first (source/build_cell.py)')
    return version


def read(lines):
    """What each case said, from a trial's lines: ok, WRONG or 'broke' (it could not be tried). An error out of the editor's own script is a wrong answer."""
    said, last = {}, None
    for line in lines:
        if found := LINE.match(line.rstrip()):
            last = found[2].strip()
            said[last] = 'ok' if found[1].startswith('ok') else 'WRONG'
        elif last and said[last] == 'WRONG' and 'the trial broke' in line and '/sdkjs/cell/sdk-all' not in line:
            said[last] = 'broke'
    return said


def answers(script, part):
    given = [part] + (['ours'] if script == FOLLOW else [])
    run = subprocess.Popen([sys.executable, '-u', str(HERE / script), *given], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
    lines = []
    for line in run.stdout:
        print(line, end='', flush=True)
        lines.append(line)
    run.wait()
    return read(lines)


def chosen(only, parts=()):
    """The parts to run, each once; a trial that is not in this revision is left out."""
    want = {}
    for entry, (_, (script, *names), _) in FAULTS.items():
        for part in names:
            if (not only or entry in only) and (not parts or part in parts) and (HERE / script).is_file():
                want[script, part] = True
    return list(want)


def attempt(side, image, kit, only=(), parts=()):
    found = {'side': side, 'image': image, 'version': start(side, image, kit), 'said': {}}
    for script, part in chosen(only, parts):
        print(f'\n== {side}: {script} {part}', flush=True)
        found['said'][f'{script} {part}'] = answers(script, part)
    Path('out').mkdir(exist_ok=True)
    Path('out', '-'.join(['faults', side, *parts]) + '.json').write_text(json.dumps(found, indent=1), encoding='utf-8')
    return found


def verdict(founds, side, entry):
    """'there', 'gone' or 'not known', and the cases that say so."""
    _, (script, *parts), cases = FAULTS[entry]
    said = {}
    for part in parts:
        for found in founds:
            if found['side'] == side:
                said.update({(part, case): x for case, x in found['said'].get(f'{script} {part}', {}).items() if not cases or case in cases})
    wrong = [case for (_, case), x in said.items() if x == 'WRONG']
    if wrong:
        return 'there', wrong
    whole = {part for part, _ in said} == set(parts) and (not cases or {case for _, case in said} == set(cases))
    return ('gone' if whole and all(x == 'ok' for x in said.values()) else 'not known'), [case for (_, case), x in said.items() if x == 'broke']


def table(founds, only=()):
    """One line per fault. Exit code 1 when something is not gone with our build."""
    version, tried = ', '.join(sorted({f['version'] for f in founds})), {f['side'] for f in founds}
    lines, bad = ['| Entry | Fault | Version | Untouched | With ours | Ours needed |', '|---|---|---|---|---|---|'], []
    for entry, (fault, _, _) in FAULTS.items():
        if only and entry not in only:
            continue
        alone, ours = verdict(founds, 'image', entry), verdict(founds, 'ours', entry)
        needed = {'there': 'yes', 'gone': 'no', 'not known': 'not known'}[alone[0]]
        lines.append(f'| {entry} | {fault} | {version} | {alone[0]} | {ours[0] if "ours" in tried else "not tried"} | {needed} |')
        if 'ours' in tried and ours[0] != 'gone':
            bad.append(f'- {entry}: {ours[0]}' + (' (' + '; '.join(ours[1]) + ')' if ours[1] else ''))
    text = '\n'.join(lines + (['', 'With our build, not proven gone:', *bad] if bad else []))
    print('\n' + text)
    Path('out').mkdir(exist_ok=True)
    Path('out/faults.md').write_text(text + '\n', encoding='utf-8')
    return 1 if bad else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('what', nargs='*')
    parser.add_argument('--image', default=pinned())
    parser.add_argument('--kit', default=str(HERE / 'editor'))
    parser.add_argument('--only', action='append', default=[], choices=list(FAULTS))
    parser.add_argument('--untouched', action='store_true')
    asked = parser.parse_args()
    what, rest = asked.what[:1], asked.what[1:]
    if what == ['table']:
        return table([json.loads(Path(p).read_text(encoding='utf-8')) for p in rest], asked.only)
    if what in (['start'], ['try']) and rest[:1] in (['image'], ['ours'], ['plain']):
        start(rest[0], asked.image, asked.kit) if what == ['start'] else attempt(rest[0], asked.image, asked.kit, asked.only, rest[1:])
        return 0
    if what:
        parser.error('start image|ours, try image|ours, table, or nothing')
    try:
        return table([attempt(side, asked.image, asked.kit, asked.only) for side in (['image'] if asked.untouched else ['image', 'ours'])], asked.only)
    finally:
        for one in docker('ps', '-aq', '-f', 'label=faults=trial').split():
            docker('rm', '-f', one, ok=False)


if __name__ == '__main__':
    sys.exit(main())
