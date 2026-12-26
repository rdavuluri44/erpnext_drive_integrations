#!/usr/bin/env python3
"""Run mock-based rules/security suites in separate processes, without a live site.

Every skipped test is counted and named (P312). In CI a skip that is not in tests/allowed-skips.txt fails the run, and
a line there that skipped nothing gets a warning. Elsewhere (another system, tools not installed) skips are only named:
CI's Linux is the one place that judges them. `CI=true python tools/run_unit_tests.py` judges here too.
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

root=pathlib.Path(__file__).resolve().parents[1]
ALLOWED=root/'tests'/'allowed-skips.txt'


def allowed_skips(text):
    """{test id: reason} from lines `test id | reason`; a line without a reason is refused."""
    found={}
    for line in text.splitlines():
        if not line.strip() or line.startswith('#'):continue
        name,_,reason=(part.strip() for part in line.partition('|'))
        if not name or not reason or name in found:raise SystemExit(f'{ALLOWED.name}: needs `test id | reason`, once: {line}')
        found[name]=reason
    return found


def skip_name(test):
    """The test's id; the class's when the class itself is marked as skipped, so the list needs one line for it."""
    kind=type(test)
    return f'{kind.__module__}.{kind.__qualname__}' if getattr(kind,'__unittest_skip__',False) else test.id()


class Runner(unittest.TextTestRunner):
    """The usual runner, which also writes the skips of its one file down for the parent process."""
    def run(self,test):
        result=super().run(test)
        pathlib.Path(os.environ['UNIT_TEST_SKIPS']).write_text(json.dumps([(skip_name(t),why) for t,why in result.skipped]),encoding='utf-8')
        return result


def judge(skips,allowed,ci):
    """Print every skip; the exit code: 1 when CI skipped a test that is not on the list."""
    names={}
    for name,why in skips:names.setdefault(name,[]).append(why)
    print(f'{len(skips)} tests skipped')
    for name,whys in sorted(names.items()):
        print(f'  {"allowed" if name in allowed else "NOT ON THE LIST" if ci else "skipped"}: {name} ({len(whys)}): {whys[0]}')
    if not ci:
        print('Skips are judged in CI only (tests/allowed-skips.txt)')
        return 0
    for name in sorted(set(allowed)-set(names)):
        print(f'::warning file=tests/allowed-skips.txt::{name} was not skipped in this run; remove its line only if it runs in CI too')
    unlisted=sorted(set(names)-set(allowed))
    if unlisted:print(f'FAILED: {len(unlisted)} skips are not in tests/allowed-skips.txt. Make the test run, or add `test id | reason` there.')
    return 1 if unlisted else 0


def main():
    allowed=allowed_skips(ALLOWED.read_text(encoding='utf-8'))
    files=sorted((root/'tests').rglob('test_*.py'))
    skips,failed=[],[]
    with tempfile.TemporaryDirectory() as tmp:
        for number,p in enumerate(files):
            # Loaded as a module, not run as a script: a script stops at its unittest.main(), so tests written below it never ran.
            note=pathlib.Path(tmp)/str(number)
            env=dict(os.environ,PYTHONPATH=os.pathsep.join([str(p.parent),str(root),os.environ.get('PYTHONPATH','')]),UNIT_TEST_SKIPS=str(note))
            result=subprocess.run([sys.executable,__file__,'--one',p.stem],cwd=root,env=env)
            if result.returncode:  # the later files still run, so one run names every file that fails
                failed.append(p.relative_to(root).as_posix())
                continue
            skips+=json.loads(note.read_text(encoding='utf-8'))
    if failed:
        print(f'FAILED: {len(failed)} of {len(files)} isolated test suites:')
        for name in failed:print(f'  {name}')
    else:print(f'{len(files)} isolated test suites passed; no live database used')
    raise SystemExit(judge(skips,allowed,bool(os.environ.get('CI'))) or (1 if failed else 0))


if __name__=='__main__':
    if sys.argv[1:2]==['--one']:
        sys.path[0]=str(root)  # as `python -m unittest` has it, not tools/
        unittest.main(module=None,argv=['python -m unittest',*sys.argv[2:]],testRunner=Runner)
    else:main()
