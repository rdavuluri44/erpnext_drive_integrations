#!/usr/bin/env python3
"""Every decision written down (P161; owner's working agreements, "Every decision written down", 1 December 2026).

A decision that lives only in a chat, a comment or an agent's memory is not recorded. This check makes the record
a condition of every pull request instead of something someone has to remember:

1. every decision-log entry (one `###` heading in docs/decisions.md) that is checked has a Where line naming at
   least one SOP (`docs/sop/<name>.md`) or workflow guide (`docs/guides/<name>.md`), or saying
   "no manual step: <reason>";
2. every SOP or guide a Where line names exists;
3. an SOP or guide changed by the pull request holds no open point without a P item on the same line: a line or
   list item labelled "Open:" or "Still open:", or a list item under an "Open points" heading;
4. a pull request that changes behaviour (code, doctypes, hooks, settings, deployment files) also changes an SOP
   or a guide, or its description has a line "No doc change: <reason>".

Which entries rule 1 checks:
- in a pull request (`--base`): every entry the pull request adds or changes;
- on a push (no `--base`): every entry dated on or after START_DATE.
`--all` lists every entry that has no SOP or guide in its Where line, as P162's work list, and never fails.
"""
import argparse
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
DECISIONS = 'docs/decisions.md'
SOP_DIR = 'docs/sop'
GUIDE_DIR = 'docs/guides'
# TODO(P162): once every older entry names its SOP or guide, move this to the project's first day (2026-11-17) so
# a push checks the whole log. Until then a push checks the entries from the day after the check was built, so
# main stays green while P162 works through the older ones; a pull request always checks what it adds.
START_DATE = '2026-12-02'

DATE = re.compile(r'^##\s+(\d{4}-\d{2}-\d{2})\s*$')
ENTRY = re.compile(r'^###\s+(.+?)\s*$')
WHERE = re.compile(r'^\s*(?:[-*]\s*)?\**\s*Where\s*:?\s*\**\s*:?', re.I)
DOC_REF = re.compile(r'(?:docs/)?(sop|guides)/([A-Za-z0-9._-]+\.md)')
NO_MANUAL = re.compile(r'no manual step\s*:\s*\S', re.I)
# A real open point is a line or list item that starts with the label "Open:" (case-sensitive) or "Still open:",
# bold or not, or a list item under a heading "Open points". Ordinary words ("what is still open", "a file will not
# open") are not open points.
OPEN_LABEL = re.compile(r'^\s*(?:[-*+]|\d+[.)])?\s*(?:\*\*|__|\*|_)?(?:Open|Still open|still open)'
                        r'(?:(?:\*\*|__|\*|_)?\s*:|:\s*(?:\*\*|__|\*|_))')
OPEN_SECTION = re.compile(r'^#{2,6}\s+Open points(?:\s|$)')
HEADING = re.compile(r'^#{1,6}\s')
LIST_ITEM = re.compile(r'^\s*(?:[-*+]|\d+[.)])\s+(.*)$')
P_ITEM = re.compile(r'\bP\d{1,4}\b')
NO_DOC_CHANGE = re.compile(r'^\s*No doc change\s*:\s*\S', re.I | re.M)

# Files whose change alters what the system does. Markdown inside them is documentation, not behaviour.
BEHAVIOUR_PREFIXES = ('erpnext_drive_integrations/', 'integrations/', 'deployment/')
DOC_PREFIXES = (SOP_DIR + '/', GUIDE_DIR + '/')


def entries(text):
    """The decision log as a list of {date, title, lines, start}, one per `###` heading."""
    found, date, current = [], None, None
    for number, line in enumerate(text.splitlines(), 1):
        day = DATE.match(line)
        if day:
            date, current = day.group(1), None
            continue
        head = ENTRY.match(line)
        if head:
            current = {'date': date, 'title': head.group(1), 'lines': [], 'start': number}
            found.append(current)
            continue
        if line.startswith('## '):
            current = None
            continue
        if current is not None:
            current['lines'].append(line)
    return found


def where_lines(entry):
    """The Where line of an entry with its continuation lines (indented, until a blank line or the next bullet)."""
    out, taking = [], False
    for line in entry['lines']:
        if WHERE.match(line):
            out.append(line)
            taking = True
        elif taking and line.strip() and (line.startswith('  ') or line.startswith('\t')) and \
                not re.match(r'^\s*[-*]\s+\*\*', line):
            out.append(line)
        else:
            taking = False
    return out


def references(entry):
    """(SOP and guide paths named in the Where lines, whether it says "no manual step: <reason>")."""
    text = '\n'.join(where_lines(entry))
    paths = sorted({f'docs/{kind}/{name}' for kind, name in DOC_REF.findall(text)})
    return paths, bool(NO_MANUAL.search(text))


def entry_problems(entry, root=ROOT):
    paths, no_manual = references(entry)
    label = f"{DECISIONS}:{entry['start']} \"{entry['title']}\""
    problems = []
    if not paths and not no_manual:
        problems.append(f'{label}: its Where line names no SOP (docs/sop/) or guide (docs/guides/), '
                        'and does not say "no manual step: <reason>"')
    for path in paths:
        if not (root / path).is_file():
            problems.append(f'{label}: names {path}, which does not exist')
    return problems


def open_points(path, text):
    problems, in_section = [], False
    for number, line in enumerate(text.splitlines(), 1):
        if HEADING.match(line):
            in_section = bool(OPEN_SECTION.match(line))
            continue
        item = LIST_ITEM.match(line)
        is_open = bool(OPEN_LABEL.match(line))
        if not is_open and in_section and item:
            content = item.group(1).lstrip('*_ ')
            is_open = not content.startswith(('Decided', 'decided', '~~', 'None', 'No open'))
        if is_open and not P_ITEM.search(line) and not line.lstrip().lstrip('-*+ ').startswith('~~'):
            problems.append(f'{path}:{number}: an open point without a P item on the same line: {line.strip()[:120]}')
    return problems


def git(*args, root=ROOT):
    # UTF-8 always: on Windows the default text encoding is not UTF-8, so the base file would read differently
    # from the working file and unchanged entries would count as changed.
    return subprocess.run(('git',) + args, cwd=root, check=True, capture_output=True, text=True,
                          encoding='utf-8').stdout


def changed_files(base, root=ROOT):
    return [p for p in git('diff', '--name-only', f'{base}...HEAD', root=root).splitlines() if p]


def base_text(base, path, root=ROOT):
    try:
        return git('show', f'{base}:{path}', root=root)
    except subprocess.CalledProcessError:
        return ''


def is_behaviour(path):
    return path.startswith(BEHAVIOUR_PREFIXES) and not path.lower().endswith('.md')


def changed_entries(now, before):
    """Entries the pull request adds or changes: a heading not in the base, or the same heading with other text."""
    old = {(e['date'], e['title']): e['lines'] for e in entries(before)}
    return [e for e in entries(now) if old.get((e['date'], e['title'])) != e['lines']]


def check(base=None, pr_body='', root=ROOT, start_date=START_DATE):
    text = (root / DECISIONS).read_text(encoding='utf-8')
    problems = []
    if base:
        files = changed_files(base, root=root)
        chosen = changed_entries(text, base_text(base, DECISIONS, root=root)) if DECISIONS in files else []
    else:
        files = []
        chosen = [e for e in entries(text) if e['date'] and e['date'] >= start_date]
    for entry in chosen:
        problems += entry_problems(entry, root=root)
    for path in files:
        if path.startswith(DOC_PREFIXES) and path.endswith('.md') and (root / path).is_file():
            problems += open_points(path, (root / path).read_text(encoding='utf-8'))
    behaviour = [p for p in files if is_behaviour(p)]
    if behaviour and not any(p.startswith(DOC_PREFIXES) for p in files) and not NO_DOC_CHANGE.search(pr_body or ''):
        shown = ', '.join(behaviour[:5]) + (' …' if len(behaviour) > 5 else '')
        problems.append(f'this pull request changes behaviour ({shown}) but no SOP (docs/sop/) or guide '
                        '(docs/guides/); change the one that describes it, or add a line "No doc change: <reason>" '
                        'to the description')
    return problems


def worklist(root=ROOT):
    """Every entry without an SOP or guide in its Where line, and every open point without a P item (P162)."""
    text = (root / DECISIONS).read_text(encoding='utf-8')
    missing = [e for e in entries(text) if not any(references(e))]
    opens = []
    for folder in (SOP_DIR, GUIDE_DIR):
        for path in sorted((root / folder).glob('*.md')) if (root / folder).is_dir() else []:
            opens += open_points(path.relative_to(root).as_posix(), path.read_text(encoding='utf-8'))
    return missing, opens


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--base', help='the pull request base, for example origin/main')
    parser.add_argument('--pr-body', default='', help="the pull request's description")
    parser.add_argument('--all', action='store_true', help="list P162's work and exit 0")
    args = parser.parse_args(argv)
    if args.all:
        missing, opens = worklist()
        total = len(entries((ROOT / DECISIONS).read_text(encoding='utf-8')))
        for e in missing:
            print(f"{DECISIONS}:{e['start']} [{e['date']}] {e['title']}")
        for line in opens:
            print(line)
        print(f'{len(missing)} of {total} decision entries name no SOP or guide; '
              f'{len(opens)} open points without a P item')
        return 0
    problems = check(base=args.base, pr_body=args.pr_body)
    for line in problems:
        print(line)
    if problems:
        print(f'{len(problems)} problem(s): every decision is written down (P161; docs/guides/README.md)')
        return 1
    print('decisions documented: clean')
    return 0


if __name__ == '__main__':
    sys.exit(main())
