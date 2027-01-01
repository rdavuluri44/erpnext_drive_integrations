#!/usr/bin/env python3
"""Which faults does an ONLYOFFICE image have, and does our build of its spreadsheet script repair them? One table (P61).

    faults.py                                      everything: the untouched image, then with our build. Needs Docker and Playwright; takes hours
    faults.py --image IMAGE --untouched            another image alone: a new release our build is not made for yet
    faults.py --only OFFICE-20 --only OFFICE-21    some faults
    faults.py start image|ours|image-bare|ours-bare    only starts an editor; bare: without our page and plugin
    faults.py try image|ours [part ...]            one side, some parts (undo-more: that of undo_trial.py); the answers go to out/faults-....json; exit code 1, see judged
    faults.py table FILE ...                       the table from such answers

--kit is the folder with our two built files (default: editor/ beside this file). Never where an editor for people runs: the container is made anew.
Every case is judged by what is right, the same on both sides. "there" = at least one case of the fault went wrong, or the server's log had a changesError in
that part; "gone" = the trial ended by itself, with all its cases, and those of the fault are right; "not known" = anything else.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT, DS = HERE.parents[1], '/var/www/onlyoffice/documentserver'
NAME = 'editor'                      # the trials ask for it by this name
FILTER, TABLE, FOLLOW, UNDO, RULES, LOCK, COPY, HIDDEN, CUT, ARRAY, JOIN = 'filter_trial.py', 'table_trial.py', 'follow_trial.py', 'undo_trial.py', 'rules_trial.py', 'lock_trial.py', 'copy_trial.py', 'hidden_rows_trial.py', 'cut_trial.py', 'array_trial.py', 'join_trial.py'
# register entry: (the fault in one line, the trials and their parts, the cases that show it; none named = all of them; by part where its parts show it in different cases)
FAULTS = {
    'OFFICE-2': ('a column of a view with nothing inside: the file does not open', ((FILTER, 'view'),), ('a column with nothing inside', 'the same, shown to two people')),
    'OFFICE-8': ('a view made from a date filter: the save fails', ((FILTER, 'clean'),), ('filtered by a month, a view made from it', 'filtered by an hour, a view made from it', 'filtered by a minute, a view made from it', 'filtered by a second, a view made from it')),
    'OFFICE-11': ('our rule: a typed date shows as 22-Dec-26', ((RULES, 'rules'),), ('a typed date',)),
    'OFFICE-14': ('row height counts one line of a merged, wrapped text', ((RULES, 'rules'),), ('row height of a merged, wrapped text', 'row height beside hidden rows, fixed heights and turned or tall cells')),
    'OFFICE-15': ('a view that does not know the table: a filter stops the editor', ((FILTER, 'view'), (FILTER, 'clean')),
                  {'view': ('the view has no entry', 'the entry is from when the table was a range', 'an entry of a table that is gone', 'a plain range',
                            'a stored sort rule', 'another person filtered in Default first'),
                   'clean': ('the own view, made anew at every opening', 'the filter waits for the own view', 'two people at once', 'a column put in and taken back, own view',
                             'OK with everything ticked, own view')}),
    'OFFICE-16': ('our rule: stored private views are left out', ((FILTER, 'clean'),), ('start clean', 'only private views, one cell typed', 'a filter from an older tab, in a stored private view')),
    'OFFICE-17': ('a view made from a filter by words shows no rows', ((FILTER, 'clean'),), ('filtered by words, a view made from it',)),
    'OFFICE-19': ('filter buttons off and on: the old filter stays in the view', ((FILTER, 'made'), (FOLLOW, 'left')), ()),
    'OFFICE-20': ('a table whose file spells out its heading row: the heading is sorted along', ((TABLE, 'heading'),), ()),
    'OFFICE-21': ('a table renamed while views filter it: the filter cannot be cleared', ((TABLE, 'rename'),), ()),
    'OFFICE-22': ('hidden rows do not follow their records', ((FOLLOW, 'one'), (FOLLOW, 'two'), (FOLLOW, 'more'), (FOLLOW, 'again'), (FOLLOW, 'large')), ()),
    'OFFICE-23': ('table rows deleted under a filter take hidden rows along', ((FOLLOW, 'stay'), (COPY, 'moved')), ()),
    'OFFICE-24': ("undo with two people changes the other's cells", ((UNDO, 'cases'), (UNDO, 'attached'), (UNDO, 'tables'), (UNDO, 'more'), (UNDO, 'notes'), (UNDO, 'noteplace'), (LOCK, 'locks'), (LOCK, 'asked')), ()),
    'OFFICE-27': ('a column left without a filter in a view, two views of one name, or a name too long: Excel refuses the saved file', ((FILTER, 'excel'),), ()),
    'OFFICE-32': ('a deleted view brought back, or a sheet copied: the view holds its tables twice', ((FILTER, 'excel'),),
                  ('a view deleted and brought back', 'a view deleted and brought back, then copied', 'a sheet copied with its view')),
    'OFFICE-35': ('a filter asked for twice, or a column put in: a view holds a column twice, or under the old number', ((FILTER, 'excel'),),
                  ('a filter asked for twice, a merged heading, a column put in', 'a table and two lists: buttons back on, and a filter by the value of a cell')),
    'OFFICE-28': ("a coloured rule's formula keeps the old cell when cells move", ((UNDO, 'rule'), (UNDO, 'onto')), ()),
    'OFFICE-29': ('several views deleted at once: wrong ones go', ((FILTER, 'several'),), ()),
    'OFFICE-30': ('a drop-down list looks at the wrong cells after rows or columns were deleted', ((LOCK, 'sources'),), ()),
    'OFFICE-34': ('a formula is copied and one end passes the other: the $ stays at the wrong end', ((UNDO, 'sign'),), ()),
    'OFFICE-33': ("a copy of the workbook changes the real one's name of a table", ((COPY, 'copies'), (COPY, 'copies-undo')), ()),
    'OFFICE-36': ('a heading gets another word while a column comes in before the table: the next column gets it', ((COPY, 'renamed'), (COPY, 'renamed-old')), ()),
    'OFFICE-39': ('a heading that is not a text with its column\'s name: Excel does not open the file', ((COPY, 'headings'), (COPY, 'headings-text')), ()),
    'OFFICE-38': ('the visible rows of a filtered list deleted: the hidden rows lose their drop-down lists and notes, a chart below moves too far', ((HIDDEN, 'hidden'),),
                  tuple(f'{step}: {what}' for step in ('deleted', 'deleted, taken back and done again') for what in ('drop-down lists', 'notes', 'a chart starts in row'))),
    'OFFICE-40': ('cells cut to another sheet: formulas, names, lists and charts keep the old sheet\'s name and show 0', ((CUT, 'cut-to-sheet'),), ()),
    'OFFICE-42': ('a part of an array formula is deleted, cleared, filled or moved away: the rest keeps the whole area, two people see other numbers', ((ARRAY, 'arrays'),), ()),
    'OFFICE-44': ('somebody who opens a file while a colleague works in it stays shut out of the place where the colleague was', ((JOIN, 'joining'),), ()),
    'OFFICE-26': ("rows or columns deleted: a colleague's text lands in another row", ((FOLLOW, 'rows'), (FOLLOW, 'blocks')), ()),
}
# Faults we know and do not repair yet: always a line of the table, never tried here, no reason for a red round. When the repair joins, its line moves up to FAULTS.
NOT_REPAIRED = {
    'OFFICE-41': "each lock of a colleague draws the whole selection again: with thousands of locks the page stands still for minutes",
}
# Repairs that no trial here can judge: the fault was never seen, so a green round proves nothing about them.
NOT_TRIED = {
    'OFFICE-18': 'a redraw while a document is loaded again (found in the code, never reproduced)',
}
# A repair outside the spreadsheet script, with a trial of its own (start_trial.py, the round's part `start`): the table reads what that one printed.
START = ('OFFICE-37', 'a file stays grey when some of the editor\'s scripts come first')
# How many cases each part has. A part with another number, or without its closing RESULT line, proves nothing: it was cut off or changed.
CASES = {(FILTER, 'view'): 8, (FILTER, 'clean'): 15, (FILTER, 'made'): 12, (FILTER, 'excel'): 15, (FILTER, 'several'): 2, (TABLE, 'heading'): 13, (TABLE, 'rename'): 8, (RULES, 'rules'): 3, (UNDO, 'cases'): 14, (UNDO, 'attached'): 15,
         (UNDO, 'tables'): 14, (UNDO, 'more'): 11, (UNDO, 'notes'): 22, (UNDO, 'noteplace'): 6, (UNDO, 'rule'): 54, (UNDO, 'sign'): 2, (UNDO, 'onto'): 10, (FOLLOW, 'left'): 5, (FOLLOW, 'one'): 4, (FOLLOW, 'two'): 6, (FOLLOW, 'more'): 10, (FOLLOW, 'again'): 4,
         (FOLLOW, 'large'): 1, (FOLLOW, 'stay'): 12, (FOLLOW, 'rows'): 6, (FOLLOW, 'blocks'): 12, (LOCK, 'locks'): 46, (LOCK, 'asked'): 41, (LOCK, 'sources'): 56,
         (COPY, 'copies'): 4, (COPY, 'copies-undo'): 6, (COPY, 'renamed'): 16, (COPY, 'renamed-old'): 2, (COPY, 'moved'): 7,
         (COPY, 'headings'): 17, (COPY, 'headings-text'): 26, (HIDDEN, 'hidden'): 48, (CUT, 'cut-to-sheet'): 50, (ARRAY, 'arrays'): 72, (JOIN, 'joining'): 32}
# These judge ONLYOFFICE's own screens: our page would open a view of one's own at the first filter. The stress trial tries the same repairs with our page.
BARE = (FOLLOW, UNDO, LOCK, COPY, HIDDEN, CUT, ARRAY, JOIN)
LINE = re.compile(r'^(ok   |WRONG) (.+)$')
SERVER = "the server's log has a changesError"
EXCEL = 'Excel refuses a saved file'          # every workbook a trial gets back is looked at (filter_trial.look_at), whatever the part is about
UNTIDY = 'a saved file is not as it should be'      # Excel opens it
BLIND = 'the untouched editor we pin does not show this fault any more: the trial has gone blind, or is no longer about it'
WORSE = ('ok', 'refused', 'broke', 'WRONG')     # refused: the editor said that it cannot, and nothing has changed


def naming(cases, part):
    """The cases of this part that show a fault; none = all of them."""
    return cases[part] if isinstance(cases, dict) else cases


def pinned():
    return json.loads((HERE / 'filter-view-check.json').read_text(encoding='utf-8'))['image']


def docker(*a, ok=True):
    done = subprocess.run(['docker', *a], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if ok and done.returncode:
        raise SystemExit(f'docker {a[0]}: {done.stderr.strip()[-600:]}')
    return done.stdout.strip()


def start(side, image, kit, bare=False):
    """A fresh editor on localhost:8080, as a site has it; `image`: without our build of the script; `bare`: without our page and plugin. Says the version and which build runs."""
    if docker('ps', '-aq', '-f', f'name=^{NAME}$') and not docker('ps', '-aq', '-f', f'name=^{NAME}$', '-f', 'label=faults=trial'):
        raise SystemExit(f'a container named {NAME} that is not of this trial runs here')
    docker('rm', '-f', NAME, ok=False)
    mounts, first = {ROOT / 'deployment/config/onlyoffice-local-production-linux.json': '/etc/onlyoffice/documentserver/local-production-linux.json'}, ''
    if not bare:
        mounts[HERE / 'plugins/visiblecells'] = DS + '/sdkjs-plugins/visiblecells'
        mounts[HERE / 'editor-wopi.ejs'] = DS + '/web-apps/apps/api/wopi/editor-wopi.ejs'
    if side == 'ours':
        mounts[Path(kit).resolve()], first = '/opt/cloud/editor', 'python3 -I /opt/cloud/editor/use.py || exit 9; '
    docker('run', '-d', '--name', NAME, '--label', 'faults=trial', '--add-host', 'office-collaboration:172.17.0.1', '--add-host', 'files:host-gateway', '-p', '127.0.0.1:8080:80', '-e', 'JWT_ENABLED=false', '-e', 'JWT_SECRET=made-up', '-e', 'WOPI_ENABLED=true',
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
    runs = docker('exec', NAME, 'python3', '-I', '/opt/cloud/editor/use.py', '--which') if side == 'ours' else 'image'
    print(f'editor {version}, script: {runs}', flush=True)
    if side == 'ours' and not runs.startswith('ours'):
        raise SystemExit('our build is not made for this image: build it from its source first (source/build_cell.py)')
    if side == 'ours' and (Path(kit) / 'start').is_dir() and not runs.endswith(' start=ours'):
        raise SystemExit('our files of the start are not in use (source/start_files.py, OFFICE-37)')
    return version


def own_error(line):
    """Did the editor's own script throw it? The first place in the error decides: a call of the trial that the editor does not know fails in the trial."""
    first = re.search(r'\\n\s+at (.*?)(?:\\n|"|$)', line)
    return '/sdkjs/cell/sdk-all' in (first[1] if first else line)


def read(lines):
    """What each case said, from a trial's lines: ok, refused, WRONG or 'broke' (it could not be tried). Of two answers with one name the worse one stays."""
    said = []
    for line in lines:
        if found := LINE.match(line.rstrip()):
            said.append([found[2].strip(), 'ok' if found[1].startswith('ok') else 'WRONG'])
        elif said and said[-1][1] == 'WRONG' and 'the trial broke' in line and not own_error(line):
            said[-1][1] = 'broke'
        elif said and said[-1][1] == 'ok' and line.strip().startswith('refused ['):
            said[-1][1] = 'refused'
    worst = {}
    for case, answer in said:
        worst[case] = max(answer, worst.get(case, 'ok'), key=WORSE.index)
    return worst


def closing(lines, part, code):
    """The trial's last word, 'all right' or 'wrong: ...'; None when it did not come to its end or its exit code says something else."""
    ends = [line.strip()[len(f'RESULT {part} '):] for line in lines if line.startswith(f'RESULT {part} ')]
    return ends[0] if len(ends) == 1 and code == (0 if ends[0] == 'all right' else 1) else None


def published(image):
    """The image's own two files in a folder: three trials give them to the one person whose tab is older than the server."""
    folder = Path('out/published').resolve()
    folder.mkdir(parents=True, exist_ok=True)
    made = docker('create', image)
    for name in ('sdk-all.js', 'sdk-all-min.js'):
        docker('cp', '-L', f'{made}:{DS}/sdkjs/cell/{name}', str(folder / name))
    docker('rm', made)
    return str(folder)


def answers(script, part, image):
    given = [part] + (['ours'] if script == FOLLOW else [])
    older = {(UNDO, 'more'): 'PUBLISHED_SCRIPT', (FILTER, 'clean'): 'PUBLISHED_SCRIPT', (COPY, 'renamed-old'): 'OLD_KIT'}.get((script, part))
    environ = {**os.environ, **({older: published(image)} if older else {})}
    run = subprocess.Popen([sys.executable, '-u', str(HERE / script), *given], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=environ, text=True, encoding='utf-8', errors='replace')
    lines = []
    for line in run.stdout:
        print(line, end='', flush=True)
        lines.append(line)
    return {'cases': read(lines), 'end': closing(lines, part, run.wait())}


def chosen(only, parts=()):
    """The parts to run, each once; a trial that is not in this revision is left out. Two trials have a part `more`: undo-more and follow-more name one of them."""
    want = {}
    for entry, (_, trials, _) in FAULTS.items():
        for script, part in trials:
            if (not only or entry in only) and (not parts or part in parts or f'{script.split("_")[0]}-{part}' in parts) and (HERE / script).is_file():
                want[script, part] = True
    return list(want)


def attempt(side, image, kit, only=(), parts=()):
    todo, found = chosen(only, parts), {'side': side, 'image': image, 'version': '', 'said': {}}
    if not todo:
        raise SystemExit('no such part')
    for bare in (False, True):
        group = [(script, part) for script, part in todo if (script in BARE) == bare]
        if group:
            found['version'] = start(side, image, kit, bare)
        for script, part in group:
            print(f'\n== {side}: {script} {part}', flush=True)
            found['said'][f'{script} {part}'] = answers(script, part, image)
    Path('out').mkdir(exist_ok=True)
    Path('out', '-'.join(['faults', side, *parts]) + '.json').write_text(json.dumps(found, indent=1), encoding='utf-8')
    return found


def verdict(founds, side, entry):
    """'there', 'gone' or 'not known', and what says so."""
    _, trials, named = FAULTS[entry]
    wrong, open_ = [], []
    for script, part in trials:
        cases = naming(named, part)
        tried = [found['said'][f'{script} {part}'] for found in founds if found['side'] == side and f'{script} {part}' in found['said']]
        if not tried:
            open_.append(f'{part}: not tried')
        for one in tried:
            said = {case: x for case, x in one['cases'].items() if not cases or case in cases}
            wrong += [case for case, x in said.items() if x == 'WRONG']
            open_ += [case for case, x in said.items() if x == 'broke'] + [f'{case}: not tried' for case in cases if case not in said]
            if SERVER in (one['end'] or ''):
                wrong.append(f'{part}: {SERVER}')
            if not one['end']:
                open_.append(f'{part}: the trial did not come to its end')
            elif len(one['cases']) != CASES.get((script, part)):
                open_.append(f'{part}: {len(one["cases"])} cases, not {CASES.get((script, part))}')
    return ('there', wrong) if wrong else ('not known', open_) if open_ else ('gone', [])


def blind(founds):
    """Faults that the untouched editor we pin no longer shows, though every trial of them ran to its end. That image has them: a trial that says otherwise
    sees nothing any more, and its green with our build proves nothing. Another image may have them mended."""
    ours = [f for f in founds if f['side'] == 'image' and f.get('image') == pinned()]
    return [entry for entry in FAULTS if verdict(ours, 'image', entry)[0] == 'gone'] if ours else []


def judged(found):
    """One side's answers: what the untouched image is known for, by register entry, and what nobody may pass over. With our build that is every wrong
    or missing case; on the untouched image every one that no entry names. A case that is refused as a whole, with nothing changed, is right."""
    known, bad = {}, []
    for trial, one in found['said'].items():
        script, part = trial.split(' ', 1)
        named = [(entry, naming(cases, part)) for entry, (_, trials, cases) in FAULTS.items() if (script, part) in trials]

        def tell(what, entries):
            if found['side'] == 'image' and entries:
                known.setdefault(', '.join(entries), []).append(f'{part}: {what}')
            else:
                bad.append(f'{trial}: {what}')
        for case, x in one['cases'].items():
            if x not in ('ok', 'refused'):
                tell(f'{case} ({x})', [entry for entry, cases in named if not cases or case in cases])
        for what in (SERVER, EXCEL):
            if what in (one['end'] or ''):
                tell(what, [entry for entry, _ in named])
        if not one['end']:
            bad.append(f'{trial}: the trial did not come to its end')
        elif len(one['cases']) != CASES.get((script, part)):
            bad.append(f'{trial}: {len(one["cases"])} cases, not {CASES.get((script, part))}')
    bad += [f'{entry}: {BLIND}' for entry in blind([found])]
    return known, bad


def tell(found):
    """The last lines of a part, and its exit code: a red case makes the job red."""
    known, bad = judged(found)
    for entry, cases in known.items():
        print(f'\nKNOWN in the untouched image, {entry}:', *cases, sep='\n- ')
    if bad:
        print('\nNOT RIGHT:', *bad, sep='\n- ', flush=True)
    else:
        print('\nNothing else is wrong.' if known else '\nAll right.', flush=True)
    return 1 if bad else 0


def unnamed(founds):
    """Cases that went wrong or broke with our build and that no fault names: they would be seen nowhere else."""
    bad = []
    for found in founds:
        for trial, one in found['said'].items() if found['side'] == 'ours' else ():
            script, part = trial.split(' ', 1)
            named = [naming(cases, part) for _, trials, cases in FAULTS.values() if (script, part) in trials]
            bad += [f'- {trial}: {kind}' for kind in (EXCEL, UNTIDY) if kind in (one['end'] or '')]
            bad += [f'- {trial}: {case}: {x}' for case, x in one['cases'].items() if x not in ('ok', 'refused') and not any(not cases or case in cases for cases in named)]
    return bad


def start_said(path):
    """'there', 'gone' or 'not known', from the lines of start_trial.py. None: nobody asked."""
    if path is None:
        return None
    text = Path(path).read_text(encoding='utf-8') if Path(path).is_file() else ''
    found = re.search(r'^RESULT (\d+) of (\d+) did not open', text, re.M)
    if found and int(found[1]):
        return 'there'
    return 'gone' if found and int(found[2]) and not re.search('^could not be tried', text, re.M) else 'not known'


def table(founds, only=(), start=None):
    """One line per fault. Exit code 1 when something is not gone with our build, or another case went wrong with it."""
    version, tried = ', '.join(sorted({f['version'] for f in founds})), {f['side'] for f in founds}
    lines, bad = ['| Entry | Fault | Version | Untouched | With ours | Ours needed |', '|---|---|---|---|---|---|'], []
    for entry, (fault, _, _) in FAULTS.items():
        if only and entry not in only:
            continue
        untouched, ours = verdict(founds, 'image', entry), verdict(founds, 'ours', entry)
        needed = {'there': 'yes', 'gone': 'no', 'not known': 'not known'}[untouched[0]]
        lines.append(f'| {entry} | {fault} | {version} | {untouched[0]} | {ours[0] if "ours" in tried else "not tried"} | {needed} |')
        if 'ours' in tried and ours[0] != 'gone':
            bad.append(f'- {entry}: {ours[0]}' + (' (' + '; '.join(ours[1]) + ')' if ours[1] else ''))
    lines += [f'| {entry} | {fault} | {version} | known, not tried here | not repaired | yes |' for entry, fault in NOT_REPAIRED.items() if not only or entry in only]
    lines += [f'| {entry} | {fault} | {version} | not tried | not tried | not known |' for entry, fault in NOT_TRIED.items() if not only or entry in only]
    if not only:
        opens = start_said(start)
        lines.append(f'| {START[0]} | {START[1]} | {version} | known, not tried here | {opens or "not tried"} | yes |')
        if opens not in (None, 'gone'):
            bad.append(f'- {START[0]}: {opens} (the part start of the round)')
    bad += [f'- {entry}: {BLIND}' for entry in blind(founds) if not only or entry in only]
    others = unnamed(founds)
    trials = {side: {trial for f in founds if f['side'] == side for trial in f['said']} for side in ('image', 'ours')}
    refused = [f'- {trial}: {case}' for f in founds if f['side'] == 'ours' for trial, one in f['said'].items() for case, x in one['cases'].items() if x == 'refused']
    alone = sorted(trials['ours'] - trials['image']) if trials['image'] else []
    text = '\n'.join(lines + (['', 'Tried only with ours, so the untouched image was not asked: ' + ', '.join(alone)] if alone else []) + (['', 'With our build, refused as a whole, and nothing has changed:', *refused] if refused else []) + (['', 'With our build, not proven gone:', *bad] if bad else []) + (['', 'With our build, wrong and no fault of the list:', *others] if others else []))
    print('\n' + text)
    Path('out').mkdir(exist_ok=True)
    Path('out/faults.md').write_text(text + '\n', encoding='utf-8')
    return 1 if bad or others else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('what', nargs='*')
    parser.add_argument('--image', default=pinned())
    parser.add_argument('--kit', default=str(HERE / 'editor'))
    parser.add_argument('--only', action='append', default=[], choices=list(FAULTS))
    parser.add_argument('--untouched', action='store_true')
    parser.add_argument('--start', help='before table: the lines start_trial.py printed; missing or red turns the table red')
    asked = parser.parse_args()
    what, rest = asked.what[:1], asked.what[1:]
    if what == ['table']:
        return table([json.loads(Path(p).read_text(encoding='utf-8')) for p in rest], asked.only, asked.start)
    side, _, bare = (rest[:1] or [''])[0].partition('-')
    if side in ('image', 'ours') and (what == ['start'] and bare in ('', 'bare') or what == ['try'] and not bare):
        if what == ['try']:
            return tell(attempt(side, asked.image, asked.kit, asked.only, rest[1:]))
        start(side, asked.image, asked.kit, bool(bare))
        return 0
    if what:
        parser.error('start image|ours|image-bare|ours-bare, try image|ours, table, or nothing')
    try:
        return table([attempt(side, asked.image, asked.kit, asked.only) for side in (['image'] if asked.untouched else ['image', 'ours'])], asked.only)
    finally:
        for one in docker('ps', '-aq', '-f', 'label=faults=trial').split():
            docker('rm', '-f', one, ok=False)


if __name__ == '__main__':
    sys.exit(main())
