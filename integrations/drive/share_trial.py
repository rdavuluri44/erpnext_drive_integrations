#!/usr/bin/env python3
"""Trial: Drive's page sends a sharing when the file is ready.

Starts Drive (ownCloud Infinite Scale, the release we pin) on 127.0.0.1 with generated people and files. Every upload is held for some
seconds, as the virus check holds it, by Drive's own step "delay". Then a file is shared on Drive's page in a browser with our script
(`workspace.js`) in it. Nothing of ours. Run by GitHub (`.github/workflows/drive-share-trial.yml`):

    share_trial.py <the ocis program>

It stops at the first thing that is not as the guide (docs/guides/files-and-links.md) says. Its log names the cases only: what the programs
under it print goes nowhere.

Written with AI assistance (Claude Code).
"""
import os
import pathlib
import re
import secrets
import shutil
import sys
import time
import urllib.parse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'file-archive'))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from drive_trial import BASE, call, graph, props  # noqa: E402
from links_trial import Drive  # noqa: E402

SCRIPT = pathlib.Path(__file__).with_name('workspace.js').read_text(encoding='utf-8')
HELD, LONG = 12, 50       # seconds every upload is held
CHECKING, LATER, SHARED = 'Checking the file\u2026 Keep this page open.', 'Not shared yet. Try again in a minute.', 'Share was added successfully'


class NotAsTheGuideSays(Exception):
    pass


LOG = sys.stdout


def tell(text):
    print(text, file=LOG, flush=True)


def say(what, found, wanted):
    """Names what is right; never what was found."""
    if found != wanted:
        raise NotAsTheGuideSays
    tell(f'  ok  {what}')


class Person:
    def __init__(self, admin, name):
        self.auth = (name, secrets.token_urlsafe(18) + 'aA1!')
        graph(admin, 'POST', 'v1.0/users', {'displayName': name.title(), 'onPremisesSamAccountName': name,
                                            'mail': name + '@example.com', 'passwordProfile': {'password': self.auth[1]}})
        self.id = graph(self.auth, 'GET', 'v1.0/me')['id']


def put(user, dav, name):
    """Stores a file or its next version; its id."""
    status = call(user, 'PUT', f'{dav}/{name}', f'the words in {name}, {time.time()}'.encode())[0]
    assert status in (201, 204), status
    return re.search(r'<oc:fileid>([^<]+)', props(user, f'{dav}/{name}'))[1]


def ready(user, dav, name):
    for _ in range(2 * LONG):
        if call(user, 'HEAD', f'{dav}/{name}')[0] == 200:
            time.sleep(1)
            return
        time.sleep(1)
    raise SystemExit(f'{name} was never ready')


def listed(user, drive, item):
    """The names in a file's sharing panel."""
    rows = graph(user, 'GET', f'v1beta1/drives/{drive}/items/{item}/permissions').get('value', [])
    who = [one.get('grantedToV2') or {} for one in rows]
    return [(to.get('user') or to.get('group') or {}).get('displayName') for to in who]


def opens(user, item):
    return call(user, 'GET', '/dav/spaces/' + urllib.parse.quote(item))[0]


class Page:
    """Drive's page in a browser, the sharing panel of one file open, with our script in it."""
    def __init__(self, play, person, item):
        self.browser = play.chromium.launch()
        context = self.browser.new_context(ignore_https_errors=True, bypass_csp=True, locale='en-US', viewport={'width': 1400, 'height': 900})
        self.page = page = context.new_page()
        page.goto(f'{BASE}/f/{urllib.parse.quote(item)}?details=sharing')
        page.fill('#oc-login-username', person.auth[0], timeout=60000)
        page.fill('#oc-login-password', person.auth[1])
        page.click('button[type=submit]')
        page.wait_for_selector('#new-collaborators-form', timeout=60000)
        page.add_script_tag(content=SCRIPT)

    def share(self, name, before=lambda: None):
        for turn in range(5):       # a name typed before the page is through with loading finds nobody: type it again
            self.page.fill('#files-share-invite-input', '')
            self.page.fill('#files-share-invite-input', name)
            try:
                self.page.locator('.vs__dropdown-option', has_text=name).first.click(timeout=6000)
                break
            except Exception:
                if turn == 4:
                    raise
        tell('  ok  the name is chosen')
        before()
        self.page.click('#new-collaborators-form-create-button')

    def notice(self):
        """Our words while the file is checked, or None."""
        try:
            return self.page.wait_for_selector('#uf-share-wait', timeout=4000).inner_text()
        except Exception:
            return None

    def message(self, seconds):
        """What Drive's page says in the end."""
        try:
            self.page.wait_for_selector('.oc-notification-message-title', timeout=seconds * 1000)
            time.sleep(1)
            return self.page.locator('.oc-notification-message-title:visible').all_inner_texts()
        except Exception:
            return None


def trial(drive, play):
    admin = drive.admin
    drive.start('false')        # Drive's own links to outsiders are off, as we set it
    maker, reader = Person(admin, 'priya'), Person(admin, 'arun')
    team = graph(admin, 'POST', 'v1.0/groups', {'displayName': 'Team'})['id']
    graph(admin, 'POST', f'v1.0/groups/{team}/members/$ref', {'@odata.id': f'https://localhost/graph/v1.0/users/{reader.id}'})
    me, you = maker.auth, reader.auth
    home = graph(me, 'GET', 'v1.0/me/drive')['id']
    dav = f'/dav/spaces/{home}'

    tell('--- a file that is ready')
    item = put(me, dav, 'ready.txt')
    ready(me, dav, 'ready.txt')
    page = Page(play, maker, item)
    page.share('Arun')
    say('the page says', page.message(20), [SHARED])      # read first: the message goes after 5 seconds
    say('none of our notices, and the other person opens it', (page.page.locator('#uf-share-wait').count(), opens(you, item)), (0, 200))
    page.browser.close()

    for who, name in (('Arun', 'person.txt'), ('Team', 'group.txt')):
        tell(f'--- a file still being checked, shared with {who}')
        item = put(me, dav, name)
        ready(me, dav, name)
        page = Page(play, maker, item)
        page.share(who, before=lambda: put(me, dav, name))
        say('our notice', page.notice(), CHECKING)
        say('then the page says', page.message(3 * HELD), [SHARED])
        say('our notice is gone', page.page.locator('#uf-share-wait').count(), 0)
        say('it is shared', (listed(me, home, item), opens(you, item)), ([who], 200))
        page.browser.close()

    tell('--- the page is closed while the file is checked')
    item = put(me, dav, 'closed.txt')
    ready(me, dav, 'closed.txt')
    page = Page(play, maker, item)
    page.share('Arun', before=lambda: put(me, dav, 'closed.txt'))
    say('our notice', page.notice(), CHECKING)
    page.browser.close()
    ready(me, dav, 'closed.txt')
    time.sleep(5)
    say('nobody has it', (listed(me, home, item), opens(you, item)), ([], 404))

    tell('--- checked for longer than 30 seconds')
    drive.env['POSTPROCESSING_DELAY'] = f'{LONG}s'
    drive.start('false')
    item = put(me, dav, 'long.txt')
    ready(me, dav, 'long.txt')
    page = Page(play, maker, item)
    page.share('Arun', before=lambda: put(me, dav, 'long.txt'))
    began = time.time()
    say('our notice', page.notice(), CHECKING)
    say('then the page says', page.message(45), [LATER])
    say('after about 30 seconds, and nothing was sent', (28 < time.time() - began < 40, listed(me, home, item)), (True, []))
    page.browser.close()


def run(ocis):
    from playwright.sync_api import sync_playwright
    drive = Drive(ocis)
    drive.env.update(POSTPROCESSING_STEPS='delay', POSTPROCESSING_DELAY=f'{HELD}s')
    try:
        with sync_playwright() as play:
            trial(drive, play)
    finally:
        drive.stop()
        shutil.rmtree(drive.work, ignore_errors=True)


def main(ocis):
    global LOG
    LOG = os.fdopen(os.dup(1), 'w', encoding='utf-8')
    nowhere = os.open(os.devnull, os.O_WRONLY)
    os.dup2(nowhere, 1)         # everything the programs under this one print
    os.dup2(nowhere, 2)
    try:
        run(ocis)
    except BaseException:       # whatever it was: a traceback would show answers
        tell('not as the guide says')
        os._exit(1)
    tell('all as the guide says')


if __name__ == '__main__':
    main(os.path.abspath(sys.argv[1]))
