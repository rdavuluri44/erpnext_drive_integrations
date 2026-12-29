#!/usr/bin/env python3
"""Trial: Drive's own public links off, with the one setting the release we pin has for it (OCIS_ENABLE_PUBLIC_SHARING).

Starts Drive (ownCloud Infinite Scale) on 127.0.0.1 with generated people and files, first with links on, then off, then on again,
and looks at every way a link is made (Graph, both OCS versions, a space, an upload box, an internal link opened up), at links
that exist already, at sharing with colleagues, at our programs' app token, and at the page itself in a browser. Nothing of ours.
Run by GitHub (`.github/workflows/drive-links-trial.yml`):

    links_trial.py <the ocis program>

It fails when something docs/guides/files-and-links.md or register entry DRIVE-11 says about this is not so.

Written with AI assistance (Claude Code).
"""
import json
import os
import pathlib
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'file-archive'))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import count_links  # noqa: E402
from drive_trial import BASE, WRONG, call, graph, props, say  # noqa: E402

OCS = '/ocs/v{}.php/apps/files_sharing/api/v1/shares'
VIEWER = 'b1e2218d-eef8-4d4c-b82d-0f1a1b48f3b5'
WORDS = b'the words in the report'


class Drive:
    def __init__(self, ocis):
        self.ocis, self.work, self.server = ocis, pathlib.Path(tempfile.mkdtemp(prefix='drive-links-')), None
        self.admin = ('admin', secrets.token_urlsafe(18))
        self.env = {**os.environ, 'OCIS_BASE_DATA_PATH': str(self.work / 'data'), 'OCIS_CONFIG_DIR': str(self.work / 'config'),
                    'OCIS_URL': BASE, 'OCIS_INSECURE': 'true', 'PROXY_HTTP_ADDR': '127.0.0.1:9200', 'PROXY_ENABLE_BASIC_AUTH': 'true',
                    'IDM_ADMIN_PASSWORD': self.admin[1], 'OCIS_LOG_LEVEL': 'error', 'OCIS_ADD_RUN_SERVICES': 'auth-app',
                    'PROXY_ENABLE_APP_AUTH': 'true', 'OCIS_SHARING_PUBLIC_SHARE_MUST_HAVE_PASSWORD': 'false'}
        subprocess.run([ocis, 'init', '--insecure', 'true'], env=self.env, check=True, stdout=subprocess.DEVNULL)

    def start(self, links):
        self.stop()
        log = open(self.work / 'log', 'ab')
        self.server = subprocess.Popen([self.ocis, 'server'], env={**self.env, 'OCIS_ENABLE_PUBLIC_SHARING': links}, stdout=log, stderr=log)
        for _ in range(120):
            try:
                if call(self.admin, 'GET', '/graph/v1.0/me/drives')[0] == 200:
                    time.sleep(3)
                    return
            except OSError:
                pass
            time.sleep(1)
        raise SystemExit('the server did not start:\n' + (self.work / 'log').read_text(errors='replace')[-3000:])

    def stop(self):
        if self.server:
            self.server.terminate()
            self.server.wait(60)
            self.server = None


def make(user, drive, item, kind, root=False):
    """(status, answer) of Graph's createLink; root: on the whole space."""
    where = f'v1beta1/drives/{drive}/' + ('root' if root else f'items/{item}')
    status, _, body = call(user, 'POST', f'/graph/{where}/createLink', json.dumps({'type': kind}).encode(), {'Content-Type': 'application/json'})
    return status, json.loads(body or b'{}')


def change(user, drive, item, link, value):
    return call(user, 'PATCH', f'/graph/v1beta1/drives/{drive}/items/{item}/permissions/{link}', json.dumps(value).encode(),
                {'Content-Type': 'application/json'})[0]


def ocs(user, version, fields):
    """The code inside the answer of the older call, which the desktop and phone programs use."""
    _, _, body = call(user, 'POST', OCS.format(version) + '?format=json', urllib.parse.urlencode(fields).encode(),
                      {'OCS-APIRequest': 'true', 'Content-Type': 'application/x-www-form-urlencoded'})
    return json.loads(body)['ocs']['meta']['statuscode']


def capability(user):
    _, _, body = call(user, 'GET', '/ocs/v1.php/cloud/capabilities?format=json', headers={'OCS-APIRequest': 'true'})
    return json.loads(body)['ocs']['data']['capabilities']['files_sharing']['public']['enabled']


def every_way(user, home, ids, space, opened):
    """What each way to a public link answers: {name: allowed}."""
    file_id, folder_id, _ = ids
    name = 'new-' + secrets.token_hex(4)       # a folder without a link: for a quick link Drive hands back one that is there already
    call(user, 'MKCOL', f'/dav/spaces/{home}/{name}')
    time.sleep(1)
    new_id = re.search(r'<oc:fileid>([^<]+)', props(user, f'/dav/spaces/{home}/{name}'))[1]
    out = {}
    for kind in ('view', 'edit'):
        out[f'Graph, file, {kind}'] = make(user, home, file_id, kind)[0] == 200
    for kind in ('view', 'upload', 'edit', 'createOnly'):
        out[f'Graph, folder, {kind}'] = make(user, home, folder_id, kind)[0] == 200
    out['Graph, a whole space'] = make(user, space, None, 'view', root=True)[0] == 200
    for version, good in ((1, 100), (2, 200)):
        out[f'OCS {version}, by path'] = ocs(user, version, {'shareType': 3, 'path': '/report.txt', 'permissions': 1}) == good
        out[f'OCS {version}, by id'] = ocs(user, version, {'shareType': 3, 'space_ref': file_id, 'permissions': 1}) == good
        out[f'OCS {version}, no permission named'] = ocs(user, version, {'shareType': 3, 'space_ref': file_id}) == good
        out[f'OCS {version}, upload box'] = ocs(user, version, {'shareType': 3, 'space_ref': folder_id, 'permissions': 4}) == good
        out[f'OCS {version}, quick link'] = ocs(user, version, {'shareType': 3, 'space_ref': new_id, 'permissions': 1, 'quicklink': 'true'}) == good
    out['an internal link opened up'] = change(user, home, file_id, opened, {'link': {'type': 'view'}}) == 200
    if out['an internal link opened up']:      # back again for the next round
        change(user, home, file_id, opened, {'link': {'type': 'internal'}})
    return out


def ways_in(token):
    """Every address an existing link opens at, without a sign-in: {address: status}."""
    q, mark = urllib.parse.quote(token), {'public-token': token}
    return {'/dav/public-files/': call(None, 'GET', f'/dav/public-files/{q}/report.txt')[0],
            '/remote.php/dav/public-files/': call(None, 'GET', f'/remote.php/dav/public-files/{q}/report.txt')[0],
            '/dav/public-files/ with the header': call(None, 'GET', f'/dav/public-files/{q}/report.txt', headers=mark)[0],
            '/s/ (the page)': call(None, 'GET', f'/s/{q}')[0]}


def on_the_page(user, file_id, shown):
    """The sharing panel and the Shares page in a browser, signed in as a person."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as play:
        browser = play.chromium.launch()
        page = browser.new_context(ignore_https_errors=True, locale='en-US', viewport={'width': 1400, 'height': 900}).new_page()
        page.goto(f'{BASE}/f/{urllib.parse.quote(file_id)}?details=sharing')
        page.fill('#oc-login-username', user[0], timeout=60000)
        page.fill('#oc-login-password', user[1])
        page.click('button[type=submit]')
        try:
            page.wait_for_selector('#oc-files-sharing-sidebar', timeout=60000)
            page.wait_for_selector('#new-collaborators-form, #oc-files-file-link', timeout=30000)
            time.sleep(3)
        except Exception:
            print('       the page:', page.url, '\n', page.inner_text('body')[:1500], flush=True)
            raise
        say('page: the box to share with colleagues is there', page.locator('#new-collaborators-form').count() > 0, True)
        say('page: the part "Public links"', page.locator('#oc-files-file-link').count() > 0, shown)
        say('page: "Add link"', page.locator('#files-file-link-add').count() > 0, shown)
        page.goto(f'{BASE}/files/shares/with-others')
        page.wait_for_selector('#shares-navigation', timeout=60000)
        time.sleep(2)
        say('page: "Shared via link" in the Shares page', 'Shared via link' in page.inner_text('body'), shown)
        browser.close()


def trial(drive):
    admin, priya, arun = drive.admin, ('priya', secrets.token_urlsafe(18) + 'aA1!'), ('arun', secrets.token_urlsafe(18) + 'aA1!')
    print('--- links on, as Drive comes')
    drive.start('true')
    for one in (priya, arun):
        graph(admin, 'POST', 'v1.0/users', {'displayName': one[0].title(), 'onPremisesSamAccountName': one[0],
                                            'mail': one[0] + '@example.com', 'passwordProfile': {'password': one[1]}})
    arun_id = graph(arun, 'GET', 'v1.0/me')['id']
    priya_id = graph(priya, 'GET', 'v1.0/me')['id']
    home = graph(priya, 'GET', 'v1.0/me/drive')['id']
    dav = f'/dav/spaces/{home}'
    call(priya, 'PUT', f'{dav}/report.txt', WORDS)
    call(priya, 'MKCOL', f'{dav}/folder')
    space = graph(admin, 'POST', 'v1.0/drives', {'name': 'Project one'})['id']
    manager = '312c0871-5ef7-4b3a-85b6-0e4074c64049'
    graph(admin, 'POST', f'v1beta1/drives/{space}/root/invite',
          {'recipients': [{'objectId': priya_id, '@libre.graph.recipient.type': 'user'}], 'roles': [manager]})
    time.sleep(2)
    file_id, folder_id = (re.search(r'<oc:fileid>([^<]+)', props(priya, f'{dav}/{name}'))[1] for name in ('report.txt', 'folder'))
    internal = make(priya, home, file_id, 'internal')[1]['id']
    ids = (file_id, folder_id, internal)
    old = make(priya, home, file_id, 'view')[1]
    old_token = old['link']['webUrl'].rsplit('/', 1)[1]
    before = every_way(priya, home, ids, space, internal)
    say('every way makes a link (else this trial proves nothing)', sorted(k for k, v in before.items() if not v), [])
    say('programs are told that links are on', capability(priya), True)
    opened = ways_in(old_token)
    print('       an existing link opens at:', opened)
    on_the_page(priya, file_id, True)

    print('--- links off, as we set it')
    drive.start('false')
    say('ways a person can still make one', sorted(k for k, v in every_way(priya, home, ids, space, internal).items() if v), [])
    say('the administrator either', make(admin, space, None, 'view', root=True)[0] == 200, False)
    say('programs are told that links are off', capability(priya), False)
    say('a link for signed-in colleagues can still be made', make(priya, home, file_id, 'internal')[0], 200)
    graph(priya, 'POST', f'v1beta1/drives/{home}/items/{file_id}/invite',
          {'recipients': [{'objectId': arun_id, '@libre.graph.recipient.type': 'user'}], 'roles': [VIEWER]})
    time.sleep(2)
    shared = graph(arun, 'GET', 'v1beta1/me/drive/sharedWithMe')['value']
    say('sharing with a colleague works', [one['name'] for one in shared], ['report.txt'])
    status, _, body = call(priya, 'POST', '/auth-app/tokens?expiry=72h&label=trial')
    token = json.loads(body)['token'] if status == 200 else ''
    say('our programs read a file with their app token', call((priya[0], token), 'GET', f'{dav}/report.txt')[2], WORDS)
    say('the list of programs that open files answers', call(priya, 'GET', '/app/list')[0], 200)
    on_the_page(priya, file_id, False)

    print('--- a link made before')
    rows = count_links.count(count_links.links(drive.work / 'data'), time.time())
    print('       count_links.py says:', rows)
    everybodys = call(priya, 'GET', OCS.format(1) + '?format=json&share_types=3&reshares=true', headers={'OCS-APIRequest': 'true'})[2]
    listed = [one for one in json.loads(everybodys)['ocs']['data'] if str(one['share_type']) == '3']
    say('it counts as many as Drive lists (its person made them all)', rows['internal'] + rows['public'], len(listed))
    say('internal ones among them', rows['internal'], sum(int(one['permissions']) == 0 for one in listed))
    say('it still opens at the same addresses', ways_in(old_token), opened)
    say('its maker can still let it write', change(priya, home, file_id, old['id'], {'link': {'type': 'edit'}}), 200)
    say('and still delete it', call(priya, 'DELETE', f'/graph/v1beta1/drives/{home}/items/{file_id}/permissions/{old["id"]}')[0], 204)
    say('after that it is closed', call(None, 'GET', f'/dav/public-files/{old_token}/report.txt')[0], 404)
    print('--- on again')
    drive.start('true')
    say('every way works again', sorted(k for k, v in every_way(priya, home, ids, space, internal).items() if not v), [])


def main(ocis):
    drive = Drive(ocis)
    try:
        trial(drive)
    finally:
        drive.stop()
        shutil.rmtree(drive.work, ignore_errors=True)
    if WRONG:
        raise SystemExit(f'{len(WRONG)} findings are not as the guide says: {WRONG}')


if __name__ == '__main__':
    main(os.path.abspath(sys.argv[1]))
