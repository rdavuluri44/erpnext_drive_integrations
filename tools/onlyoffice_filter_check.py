#!/usr/bin/env python3
"""Does the pinned editor still fail to save after a new sheet view on a date-filtered sheet? (P61, register OFFICE-8)

Run on the test host, never on production:  python3 tools/onlyoffice_filter_check.py [--sudo] [--image IMAGE]

It starts a throwaway editor (the pinned image, or --image for a version not yet pinned) and a headless browser on
a private Docker network with no way out, opens the two made-up workbooks in tests/fixtures/onlyoffice/, and removes
everything again. It needs no sign-in, no Drive and no real file.

Exit code: 0 fixed, 1 still broken, 2 the check could not decide.
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / 'integrations/onlyoffice/filter-view-check.json'
FIXTURES = ROOT / 'tests/fixtures/onlyoffice'
NAME = 'office-filter-check'
BROWSER_IMAGE = 'local/office-filter-check-browser:1.65'
BROWSER_BUILD = 'FROM mcr.microsoft.com/playwright/python:v1.65.2-noble\nRUN pip install -q playwright==1.65.2\n'
# (name, file, make a new sheet view, edit a cell, must save on a healthy editor)
CASES = [('number filter, new sheet view', 'number-filter.xlsx', True, False),
         ('date filter, edit only, no view', 'date-filter.xlsx', False, True),
         ('date filter, new sheet view', 'date-filter.xlsx', True, False)]
SUBJECT = 'date filter, new sheet view'
SAVED, FAILED = 2, 3


def verdict(results):
    """results: {case name: final editor status}. The two controls must save, or nothing is proved."""
    controls = [results.get(name) for name, *_ in CASES if name != SUBJECT]
    if any(status != SAVED for status in controls):
        return 'inconclusive'
    return {SAVED: 'fixed', FAILED: 'broken'}.get(results.get(SUBJECT), 'inconclusive')


def inside():
    """Runs in the browser container: serves the workbooks and the editor page, drives the editor."""
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
    from playwright.sync_api import sync_playwright
    me, editor, callbacks = f'http://{NAME}-browser:8000', f'http://{NAME}-editor', []

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory='/w', **k)

        def log_message(self, *a):
            pass

        def do_GET(self):
            if not self.path.startswith('/page?'):
                return super().do_GET()
            key, name = self.path.split('?', 1)[1].split('&')
            config = {'documentType': 'cell', 'width': '100%', 'height': '100%',
                      'document': {'fileType': 'xlsx', 'key': key, 'title': name, 'url': f'{me}/{name}'},
                      'editorConfig': {'mode': 'edit', 'callbackUrl': f'{me}/callback',
                                       'user': {'id': 'checker', 'name': 'checker'}}}
            page = ('<!doctype html><meta charset="utf-8"><style>html,body{margin:0;height:100%%}</style>'
                    '<div id="ed"></div><script src="%s/web-apps/apps/api/documents/api.js"></script><script>'
                    'var c=%s;c.events={onDocumentReady:function(){window.ready=1}};new DocsAPI.DocEditor("ed",c);'
                    '</script>') % (editor, json.dumps(config))
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            self.end_headers()
            self.wfile.write(page.encode())

        def do_POST(self):
            callbacks.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(b'{"error":0}')

    server = ThreadingHTTPServer(('0.0.0.0', 8000), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    results = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        def attempt(workbook, view, edit):
            key, page = uuid.uuid4().hex, browser.new_page(viewport={'width': 1400, 'height': 900})
            try:
                page.goto(f'{me}/page?{key}&{workbook}')
                page.wait_for_function('window.ready===1', timeout=90000)
            except Exception:
                page.close()
                return 'did not load'
            time.sleep(8)
            frame = next(f for f in page.frames if 'spreadsheeteditor' in f.url)
            if view:                           # the call behind View, Sheet view, New
                frame.evaluate('()=>Asc.editor.asc_addNamedSheetView(null,true)')
            if edit:
                frame.evaluate('()=>Asc.editor.asc_findCell("F3")')
                time.sleep(1)
                page.mouse.click(700, 500)
                page.keyboard.type('x')
                page.keyboard.press('Enter')
            time.sleep(12)
            page.close()
            final, deadline = 'no answer', time.time() + 120
            while time.time() < deadline and final == 'no answer':
                final = next((c['status'] for c in callbacks if c.get('key') == key and c.get('status') in (2, 3, 4)),
                             'no answer')
                time.sleep(1)
            return final

        for name, workbook, view, edit in CASES:
            for _try in range(3):              # a page now and then fails to load, or closes without an answer
                results[name] = attempt(workbook, view, edit)
                print(name, '->', results[name], flush=True)
                if results[name] in (SAVED, FAILED):
                    break
    server.shutdown()
    print('RESULTS ' + json.dumps(results))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--sudo', action='store_true', help='run docker through sudo -n')
    parser.add_argument('--corrected', action='store_true', help='with our build of the script (integrations/onlyoffice/editor)')
    parser.add_argument('--image', help='editor image to check; default: the pinned one')
    args = parser.parse_args()
    image = args.image or json.loads(RECORD.read_text(encoding='utf-8'))['image']
    docker = (['sudo', '-n'] if args.sudo else []) + ['docker']

    def run(*a, **k):
        return subprocess.run(docker + list(a), capture_output=True, text=True, **k)

    def must(*a, **k):
        done = run(*a, **k)
        if done.returncode:
            raise SystemExit(f'docker {a[0]} failed: {done.stderr.strip()[-400:]}')
        return done

    def clean():
        run('rm', '-f', f'{NAME}-editor', f'{NAME}-browser')
        run('network', 'rm', NAME)

    if run('image', 'inspect', BROWSER_IMAGE).returncode:
        must('build', '-t', BROWSER_IMAGE, '-', input=BROWSER_BUILD)
    clean()
    work = Path(tempfile.mkdtemp(prefix=NAME))
    try:
        for source in FIXTURES.glob('*.xlsx'):
            shutil.copy(source, work)
        shutil.copy(__file__, work / 'check.py')
        work.chmod(0o755)
        must('network', 'create', '--internal', NAME)
        must('run', '-d', '--name', f'{NAME}-editor', '--network', NAME, '--memory', '3g', '--cpus', '2',
             '-e', 'JWT_ENABLED=false', '-e', 'ALLOW_PRIVATE_IP_ADDRESS=true',
             *(('-v', f'{ROOT}/integrations/onlyoffice/editor:/opt/cloud/editor:ro',
                '--entrypoint', '/bin/sh') if args.corrected else ()), image,
             *(('-c', 'python3 -I /opt/cloud/editor/use.py || exit 9; exec /app/ds/run-document-server.sh') if args.corrected
               else ()))
        if args.corrected:
            time.sleep(5)
            print(run('logs', f'{NAME}-editor').stdout[:200])
        for _ in range(90):
            if run('exec', f'{NAME}-editor', 'curl', '-fs', 'http://localhost/healthcheck').stdout.strip() == 'true':
                break
            time.sleep(4)
        else:
            raise SystemExit('the editor did not become healthy')
        time.sleep(90)                         # a first start restarts its services once, after building fonts
        done = run('run', '--rm', '--name', f'{NAME}-browser', '--network', NAME, '--memory', '1500m',
                   '-v', f'{work}:/w:ro', BROWSER_IMAGE, 'python3', '/w/check.py', '--inside', timeout=1500)
        line = next((x for x in done.stdout.splitlines() if x.startswith('RESULTS ')), None)
        if not line:
            raise SystemExit('the browser run gave no result: ' + done.stderr.strip()[-600:])
        results = json.loads(line[8:])
    finally:
        clean()
        shutil.rmtree(work, ignore_errors=True)
    outcome = verdict(results)
    print(chr(10).join(x for x in done.stdout.splitlines() if ' -> ' in x))
    for name, *_ in CASES:
        print(f'{name}: {({SAVED: "saved", FAILED: "SAVE FAILED"}).get(results.get(name), results.get(name))}')
    print(f'{image}: {outcome}')
    return {'fixed': 0, 'broken': 1}.get(outcome, 2)


if __name__ == '__main__':
    if '--inside' in sys.argv:
        inside()
    else:
        sys.exit(main())
