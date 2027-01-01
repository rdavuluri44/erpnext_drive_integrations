#!/usr/bin/env python3
"""Trial (P17): Drive's own page, with our script, looks at every file before its upload starts: picked, dropped, and in a folder.

Starts the Drive release we pin on 127.0.0.1 with a generated person and made-up files, opens its page in a browser and sends files the ways a
person does. Then it asks Drive what has arrived. Nobody answers for the Desk here, so the table that ships counts. Run by GitHub
(`.github/workflows/drive-file-rule-trial.yml`):

    file_rule_trial.py <the ocis program> [folder for a picture and the page's text when it stops]

Written with AI assistance (Claude Code).
"""
import json
import pathlib
import re
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.parse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from links_trial import Drive  # noqa: E402
from drive_trial import BASE, WRONG, call, graph, props, say  # noqa: E402

SCRIPT = '/assets/apps/cloud-workspace/workspace-trial.js'
TEXTS = ('Programs are not allowed.', 'Locked files are not allowed. Unlock it and attach it again.')
REFUSED = ('tool.exe', 'notes.txt', 'locked.zip', 'locked.7z', 'inside.zip')
PASSES = ('plan.pdf', 'open.zip', 'locked.pdf')


def files(folder):
    """The same made-up files, by the programs people make them with (zip and 7z)."""
    folder.mkdir(parents=True)
    (folder / 'plan.pdf').write_bytes(b'%PDF-1.7\n' + b'made up ' * 500)
    (folder / 'locked.pdf').write_bytes(b'%PDF-1.7\n1 0 obj <<>> endobj\ntrailer << /Encrypt 5 0 R >>\n%%EOF')
    (folder / 'tool.exe').write_bytes(b'MZ' + bytes(200))
    (folder / 'notes.txt').write_bytes(b'MZ\x90\0' + bytes(200))
    (folder / 'run.bat').write_bytes(b'echo made up')
    for command in (['zip', '-q', '-P', 'made-up', 'locked.zip', 'plan.pdf'], ['zip', '-q', 'open.zip', 'plan.pdf'], ['zip', '-q', 'inside.zip', 'run.bat'],
                    ['7z', 'a', '-bd', '-pmade-up', 'locked.7z', 'plan.pdf']):
        subprocess.run(command, cwd=folder, check=True, stdout=subprocess.DEVNULL)
    (folder / 'run.bat').unlink()
    return [str(folder / name) for name in REFUSED + PASSES]


def arrived(user, dav):
    return sorted(urllib.parse.unquote(href).rstrip('/').rsplit('/', 1)[1] for href in re.findall(r'<d:href>([^<]+)', props(user, dav, '1')))


def drop(page, paths):
    """Real files and folders, as from the computer's own windows; a made-up event in the page could hold no folder."""
    box = page.locator('#files-view').bounding_box()
    at = {'x': box['x'] + box['width'] / 2, 'y': box['y'] + box['height'] / 2, 'data': {'items': [], 'files': paths, 'dragOperationsMask': 1}}
    chrome = page.context.new_cdp_session(page)
    for kind in ('dragEnter', 'dragOver', 'drop'):
        chrome.send('Input.dispatchDragEvent', {'type': kind, **at})
        time.sleep(1)


def pick(page, field, what):
    """The page has its two upload fields only while the menu "Upload" is open."""
    page.click('#upload-menu-btn', timeout=30000)
    page.set_input_files(field, what, timeout=30000)


def kept(page, out):
    """What the page showed when the trial stopped, so that the run explains itself."""
    out.mkdir(parents=True, exist_ok=True)
    print('       the page is at', page.url, 'and says:', page.inner_text('body')[:1500], flush=True)
    (out / 'page.html').write_text(page.content(), encoding='utf-8')
    page.screenshot(path=str(out / 'page.png'))


def main(ocis, out=None):
    from playwright.sync_api import sync_playwright
    drive, priya = Drive(ocis), ('priya', secrets.token_urlsafe(18) + 'aA1!')
    work = pathlib.Path(tempfile.mkdtemp(prefix='file-rule-'))
    try:
        drive.start('false')
        graph(drive.admin, 'POST', 'v1.0/users', {'displayName': 'Priya', 'onPremisesSamAccountName': 'priya', 'mail': 'priya@example.com', 'passwordProfile': {'password': priya[1]}})
        dav = f"/dav/spaces/{graph(priya, 'GET', 'v1.0/me/drive')['id']}"
        ours = (pathlib.Path(__file__).resolve().parent / 'workspace.js').read_text(encoding='utf-8')
        with sync_playwright() as play:
            page = play.chromium.launch().new_context(ignore_https_errors=True, locale='en-US', viewport={'width': 1400, 'height': 900}).new_page()
            page.on('pageerror', lambda error: print('       the page says:', str(error)[:300], flush=True))

            def config(route):
                answer = route.fetch()
                route.fulfill(response=answer, body=json.dumps({**answer.json(), 'scripts': [{'src': SCRIPT, 'async': False}]}))
            page.route('**/config.json', config)
            page.route('**' + SCRIPT, lambda route: route.fulfill(body=ours, content_type='text/javascript; charset=utf-8'))
            try:
                page.goto(BASE + '/files/spaces/personal')
                page.fill('#oc-login-username', priya[0], timeout=60000)
                page.fill('#oc-login-password', priya[1])
                page.click('button[type=submit]')
                page.wait_for_selector('#files-view', timeout=90000)
                page.wait_for_function('() => window.__cloudFileRule', timeout=30000)
                time.sleep(5)
                waysin = (('picked', lambda paths, folder: pick(page, '#files-file-upload-input', paths)),
                          ('a folder picked', lambda paths, folder: pick(page, '#files-folder-upload-input', folder)),
                          ('dropped', lambda paths, folder: drop(page, paths)),
                          ('a folder dropped', lambda paths, folder: drop(page, [folder])))
                for way, send in waysin:
                    before, folder = set(arrived(priya, dav)), work / way.replace(' ', '-')
                    paths = files(folder)
                    send(paths, str(folder))
                    time.sleep(15)
                    shown = page.inner_text('body')
                    now = set(arrived(priya, dav)) - before
                    if folder.name in now:
                        now = set(arrived(priya, f'{dav}/{folder.name}')) - {folder.name}
                    say(f'{way}: what Drive has', sorted(now), sorted(PASSES))
                    say(f'{way}: the person reads why', [text in shown for text in TEXTS], [True, True])
                    for name in PASSES:
                        call(priya, 'DELETE', f'{dav}/{name}')
                    page.reload()
                    page.wait_for_selector('#files-view', timeout=90000)
                    time.sleep(5)
            except Exception:
                if out:
                    kept(page, pathlib.Path(out))
                raise
            if WRONG and out:
                kept(page, pathlib.Path(out))
    finally:
        drive.stop()
    if WRONG:
        raise SystemExit('not so: ' + '; '.join(map(str, WRONG)))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
