#!/usr/bin/env python3
"""A real call between two made-up people in the chat page we pin (P140, register CHAT-11).

    sudo python3 two_people.py <folder for pictures> [<another Element Web image, for the second person>]

For a throw-away Linux machine only (GitHub's runner). It starts the pinned images of deployment/stacks/chat.compose.json (Synapse,
Element Web, LiveKit, lk-jwt-service) with the settings integrations/chat/configure.py writes, behind an nginx with the same paths as our
proxy and a certificate of its own. Two people sign in, each in a headless Chrome of their own; the camera and the microphone are Chrome's made-up ones.

Not as on a site: people sign in with a word made here instead of the sign-in service; Synapse keeps its data in a file (SQLite); Chrome
gives the camera and the microphone without asking; the page is not inside the Desk; there is no real network between the two."""
import hashlib
import hmac
import importlib.util
import json
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHAT = HERE.parent
STACK = json.loads((HERE.parents[2] / 'deployment/stacks/chat.compose.json').read_text(encoding='utf-8'))['services']
OUT = Path(sys.argv[1])
WORK = Path('/tmp/two-people')
OWN, BRIDGE = '100.64.7.1', '172.17.0.1'      # this machine on the "private network", and Docker's own bridge
FRONT = '10.99.7.1'                            # where the proxy listens: some of GitHub's machines have a port 443 of their own
SERVER, WEB, CALLS = 'chat.example.net', 'chat-web.example.net', 'chat-call.example.net'
SECOND = 'second-' + WEB
SYNAPSE = 'http://127.0.0.1:8008'
ASKED = '.mx_Dialog,.mx_AppPermission'         # Element's windows, and its question before a foreign widget
failed = []
clock = []       # an empty page of the browser: waiting on it lets the news of the other pages (a new frame, a request) come in
last = ['']      # why the last try inside until() did not work


def load(name):
    spec = importlib.util.spec_from_file_location(name, CHAT / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


configure = load('configure')


def run(*command, check=True):
    got = subprocess.run([str(part) for part in command], capture_output=True, text=True)
    if check and got.returncode:
        raise SystemExit('failed: %s: %s' % (' '.join(map(str, command[:3])), got.stderr[-800:]))
    return got.stdout + got.stderr


def check(what, ok, more=''):
    print(('ok      ' if ok else 'FAILED  ') + what + ('' if ok or more == '' else ' (%s)' % (more,)), flush=True)
    if not ok:
        failed.append(what)
    return bool(ok)


def ask(method, path, body=None, token=None):
    """(status, answer) of the chat server."""
    request = urllib.request.Request(SYNAPSE + path, None if body is None else json.dumps(body).encode(), method=method,
                                     headers={'Content-Type': 'application/json', **({'Authorization': 'Bearer ' + token} if token else {})})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return answer.status, json.loads(answer.read() or b'{}')
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b'{}')


def until(test, seconds, step=0.5):
    last[0] = ''
    end = time.time() + seconds
    while time.time() < end:
        try:
            value = test()
            if value:
                return value
        except Exception as error:
            last[0] = str(error)[:700]
        if clock:
            clock[0].wait_for_timeout(step * 1000)
        else:
            time.sleep(step)
    return None


def certificates():
    """One authority made here, and its certificate for the names."""
    run('openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-subj', '/CN=trial', '-keyout', WORK / 'ca.key', '-out', WORK / 'ca.pem')
    run('openssl', 'req', '-newkey', 'rsa:2048', '-nodes', '-subj', '/CN=' + SERVER, '-keyout', WORK / 'site.key', '-out', WORK / 'site.csr')
    (WORK / 'names').write_text('subjectAltName=' + ','.join('DNS:' + name for name in (SERVER, WEB, SECOND, CALLS)))
    run('openssl', 'x509', '-req', '-in', WORK / 'site.csr', '-CA', WORK / 'ca.pem', '-CAkey', WORK / 'ca.key', '-CAcreateserial', '-days', '2',
        '-extfile', WORK / 'names', '-out', WORK / 'site.pem')


def proxy():
    """The paths of tools/prepare_ingress.py: the chat server, the chat page, and the two halves of the call host."""
    site = ('server { listen ' + FRONT + ':443 ssl; server_name %s; ssl_certificate /own/site.pem; ssl_certificate_key /own/site.key; '
            'client_max_body_size 50m; %s }\n')
    goes = ('location %s { proxy_pass http://%s; proxy_http_version 1.1; proxy_set_header Host $host; proxy_set_header X-Forwarded-Proto https; '
            'proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection $up; proxy_read_timeout 600s; } ')
    (WORK / 'nginx.conf').write_text(
        'events {}\nhttp {\nmap $http_upgrade $up { default upgrade; "" close; }\n' + site % (SERVER, goes % ('/', '127.0.0.1:8008'))
        + site % (WEB, goes % ('/', '127.0.0.1:8081')) + site % (SECOND, goes % ('/', '127.0.0.1:8082'))
        + site % (CALLS, goes % ('/livekit/jwt/', '127.0.0.1:8080/') + goes % ('/livekit/sfu/', BRIDGE + ':7880/')) + '}\n')


def servers(second):
    made_here = {name: secrets.token_hex(24) for name in configure.REQUIRED}
    values = configure.settings({
        **made_here, 'CHAT_SERVER_NAME': SERVER, 'CHAT_PUBLIC_URL': 'https://%s/' % SERVER, 'CHAT_AUTH_URL': 'https://chat-auth.example.net/',
        'CHAT_WEB_URL': 'https://%s/' % WEB, 'UPSTREAM_ID': '01J' + '0' * 23, 'UPSTREAM_ISSUER': 'https://sso.example.net/', 'ALERTS_APP_ID': 'com.example.app',
        'APP_REDIRECT': 'https://erp.example.net/chat-signed-in', 'FEDERATION': 'off', 'VIRUS_SCAN': 'off',
        # Here the "stack's own network" is this machine itself.
        'NETWORK_SUBNET': '127.0.0.0/24', 'CALLS': 'on', 'CALL_URL': 'https://%s/' % CALLS, 'CALL_SIGNAL_ADDRESS': BRIDGE})
    own = configure.homeserver(values)
    # The only two things of the chat server's settings that differ here: who signs in, and where the data lies.
    del own['matrix_authentication_service']
    own['password_config'] = {'enabled': True}
    own['registration_shared_secret'] = values['SHARED_SECRET']
    own['database'] = {'name': 'sqlite3', 'args': {'database': '/data/homeserver.db'}}
    for folder in ('synapse', 'data', 'call', 'auth'):
        (WORK / folder).mkdir()
    (WORK / 'synapse/homeserver.yaml').write_text(json.dumps(own))
    (WORK / 'synapse/bridge.yaml').write_text(json.dumps(configure.bridge(values)))
    (WORK / 'synapse/company_rules.py').write_text(configure.COMPANY_RULES)
    (WORK / 'synapse/call-auth.yaml').write_text(json.dumps(configure.call_auth(values)))
    (WORK / 'auth/registration.yaml').write_text(json.dumps(configure.call_auth(values)))
    (WORK / 'call/livekit.yaml').write_text(json.dumps(configure.call_server(values)))
    (WORK / 'call/start.sh').write_text(configure.call_start(values))
    page = json.loads((CHAT / 'element-config.json').read_text(encoding='utf-8'))
    page['default_server_config']['m.homeserver']['base_url'] = 'https://' + SERVER
    for part in ('oidc_static_clients', 'sso_redirect_options', 'oidc_metadata'):
        del page[part]      # the sign-in service, which is not here
    texts = page['custom_translations_url']
    for name, host in (('web', WEB), ('web-second', SECOND)):
        page['custom_translations_url'] = texts.replace('chat-web.example.com', host)
        (WORK / (name + '.json')).write_text(json.dumps(page))
    run('chmod', '-R', 'a+rX', WORK)
    run('chmod', '-R', 'a+rwX', WORK / 'data')

    here = ('docker', 'run', '-d', '--network', 'host')
    trust = ('-v', '%s:/own:ro' % WORK, '-e', 'SSL_CERT_FILE=/own/ca.pem')
    given = lambda settings: [part for name, value in settings.items() for part in ('-e', '%s=%s' % (name, value))]
    run(*here, '--name', 'synapse', '-v', '%s:/config:ro' % (WORK / 'synapse'), '-v', '%s:/data' % (WORK / 'data'),
        *given(STACK['synapse']['environment']), STACK['synapse']['image'])
    entry = STACK['call']['entrypoint']
    run(*here, '--name', 'call', '-v', '%s:/config:ro' % (WORK / 'call'), *trust, '--entrypoint', entry[0], STACK['call']['image'], *entry[1:])
    settings = {name: re.sub(r'\$\{[^}]*\}', '', value) for name, value in STACK['call-auth']['environment'].items()}
    settings.update(LIVEKIT_URL=configure.call_addresses(values)[0], LIVEKIT_KEY=values['CALL_KEY'], LIVEKIT_SECRET=values['CALL_SECRET'],
                    LIVEKIT_HS_SERVER_NAME=SERVER, LIVEKIT_CS_API_URL_OVERRIDES=SERVER + '=http://chat-synapse:8008')
    run(*here, '--name', 'call-auth', '-v', '%s:/config:ro' % (WORK / 'auth'), *trust, *given(settings), STACK['call-auth']['image'])
    for name, image, port in (('web', STACK['web']['image'], 8081), ('web-second', second, 8082)):
        run(*here, '--name', name, '-e', 'ELEMENT_WEB_PORT=%d' % port, '-v', '%s:/app/config.json:ro' % (WORK / (name + '.json')),
            '-v', '%s:/modules/cloud-desk:ro' % (CHAT / 'web-module'), image)
    run(*here, '--name', 'proxy', '-v', '%s:/etc/nginx/nginx.conf:ro' % (WORK / 'nginx.conf'), '-v', '%s:/own:ro' % WORK, STACK['links']['image'])
    return values


def person(values, name):
    """A made-up person, signed in."""
    nonce = ask('GET', '/_synapse/admin/v1/register')[1]['nonce']
    word = secrets.token_hex(12)
    mac = hmac.new(values['SHARED_SECRET'].encode(), '\0'.join((nonce, name, word, 'notadmin')).encode(), hashlib.sha1).hexdigest()
    status, made = ask('POST', '/_synapse/admin/v1/register', {'nonce': nonce, 'username': name, 'password': word, 'admin': False, 'mac': mac,
                                                               'displayname': name.split('.')[0].title()})
    if status != 200:
        raise SystemExit('no person: %s %s' % (status, made.get('errcode')))
    return made


# Kept by every page and frame: the connections of the call, and every window that asked something, also one that was gone again at once.
WATCH = '''
window.all = []; window.asked = [];
{ const Real = window.RTCPeerConnection; if (Real) window.RTCPeerConnection = new Proxy(Real, { construct: (t, a, n) => { const pc = Reflect.construct(t, a, n); window.all.push(pc); return pc } }) }
new MutationObserver(() => { for (const one of document.querySelectorAll('%s')) { const words = (one.innerText || '').trim().slice(0, 200); if (words && !window.asked.includes(words)) window.asked.push(words) } })
  .observe(document, { childList: true, subtree: true, characterData: true })
''' % ASKED
# What arrived from the other one: sound with energy in it, pictures that were decoded.
ARRIVED = '''async () => { const out = { energy: 0, frames: 0, ways: [] }
  for (const pc of window.all) { const by = {}; (await pc.getStats()).forEach(s => { by[s.id] = s })
    for (const s of Object.values(by)) {
      if (s.type === 'inbound-rtp' && s.kind === 'audio') out.energy += s.totalAudioEnergy || 0
      if (s.type === 'inbound-rtp' && s.kind === 'video') out.frames += s.framesDecoded || 0
      if (s.type === 'transport' && s.selectedCandidatePairId) { const r = by[by[s.selectedCandidatePairId].remoteCandidateId]; out.ways.push(r.protocol + ' ' + r.address + ':' + r.port) } } }
  return out }'''
# How many pictures on the page have light in them and move.
MOVING = '''async () => { const shot = v => { const c = document.createElement('canvas'); c.width = 64; c.height = 36; const x = c.getContext('2d'); x.drawImage(v, 0, 0, 64, 36); return [...x.getImageData(0, 0, 64, 36).data] }
  const all = [...document.querySelectorAll('video')].filter(v => v.videoWidth && v.getBoundingClientRect().width > 20), first = all.map(shot)
  await new Promise(r => setTimeout(r, 1500))
  return all.map((v, n) => { const now = shot(v), light = now.reduce((a, b) => a + b, 0) / now.length; return light > 70 && now.some((one, i) => Math.abs(one - first[n][i]) > 24) }).filter(Boolean).length }'''
CALLED = '''() => [...document.querySelectorAll('.mx_ToastContainer .mx_Toast_toast')].map(e => e.innerText.replace(/\\s+/g, ' ').slice(0, 80) + (e.getBoundingClientRect().width ? '' : ' [not shown]'))'''


class Page:
    def __init__(self, browser, who, host):
        self.who, self.outside, self.errors = who, set(), []
        self.context = browser.new_context(ignore_https_errors=True, viewport={'width': 1280, 'height': 800})
        self.context.add_init_script(WATCH)
        self.context.on('request', self.went)
        self.page = self.context.new_page()
        self.said = []
        self.page.on('console', lambda line: self.said.append('%.1f %s' % (time.time() % 1000, line.text[:300])) if 'element-call' in (line.location or {}).get('url', '') else None)
        self.page.on('pageerror', lambda error: self.errors.append(str(error)[:200]))
        address = 'https://%s/' % host
        self.page.goto(address + 'config.json')      # an address of the page's own that starts nothing
        self.page.evaluate('kept => { for (const [k, v] of Object.entries(kept)) localStorage.setItem(k, v) }', {
            'mx_hs_url': 'https://' + SERVER, 'mx_user_id': who['user_id'], 'mx_access_token': who['access_token'], 'mx_has_access_token': 'true',
            'mx_device_id': who['device_id'], 'mx_is_guest': 'false'})
        self.page.goto(address)
        if not until(lambda: self.page.evaluate("!!document.querySelector('#uf-chat-pane .uf-head')"), 60):
            self.shot('not-signed-in')
            raise SystemExit('a page did not sign in: %s' % self.errors[:5])

    def went(self, request):
        host = re.match(r'(?:https?|wss?)://([^/:]+)', request.url)
        if host:
            self.outside.add(host[1])

    def room(self, name):
        for _ in range(5):      # every closed heading opened
            head = self.page.locator('#uf-chat-pane .uf-head[aria-expanded=false]')
            if not head.count():
                break
            head.first.click()
            self.page.wait_for_timeout(300)
        self.page.locator('#uf-chat-pane .uf-room', has_text=name).first.click()
        self.page.locator('.mx_RoomHeader').wait_for(timeout=20000)

    def frame(self):
        return next((one for one in self.page.frames if '/widgets/element-call/' in one.url), None)

    def arrived(self):
        return self.frame().evaluate(ARRIVED) if self.frame() else {'energy': 0, 'frames': 0, 'ways': []}

    def moving(self):
        return self.frame().evaluate(MOVING) if self.frame() else 0

    def press(self, *words):
        """The first of these buttons that the room's header has."""
        def found():
            for word in words:
                head = self.page.locator('.mx_RoomHeader')
                button = head.locator('.mx_RoomHeader_join_button') if word == 'Join' else head.get_by_role('button', name=word, exact=True)
                if button.count() and button.first.is_enabled():
                    button.first.click(timeout=5000)
                    return word
            return None
        return until(found, 20)

    def in_call(self):
        """In the call, over the page before it where one is shown."""
        def there():
            frame = self.frame()
            before = frame.get_by_test_id('lobby_joinCall')
            if before.count() and before.first.is_visible():
                before.first.click(timeout=5000)
                self.said.append('%.1f --- pressed: Join call' % (time.time() % 1000))
                self.page.wait_for_timeout(1500)
            return frame.get_by_test_id('incall_leave').count() > 0
        return until(there, 60)

    def hang_up(self):
        self.frame().get_by_test_id('incall_leave').first.click(timeout=8000)

    def shot(self, name):
        self.page.screenshot(path=str(OUT / (name + '.png')))

    def asked(self):
        found = []
        for frame in self.page.frames:
            try:
                found += frame.evaluate('window.asked || []')
            except Exception:
                pass
        return found


def ask_calls():
    """The token service's own answer, through the proxy."""
    return run('curl', '-s', '-o', '/dev/null', '-w', '%{http_code}', '--cacert', WORK / 'ca.pem', 'https://%s/livekit/jwt/healthz' % CALLS, check=False)


def in_the_call(one, room):
    """Who is in this room's call, as the chat server knows it."""
    state = ask('GET', '/_matrix/client/v3/rooms/%s/state' % room, token=one['access_token'])[1]
    return sorted(event['sender'] for event in state if event['type'] == 'org.matrix.msc3401.call.member' and event['content'])


def tickets():
    return len(re.findall(r'generated SFU access token \(app-service\)', run('docker', 'logs', 'call-auth')))


def one_call(one, two, room, words, button, name, rooms):
    print('\n' + words, flush=True)
    one.room(rooms[0])
    two.room(rooms[1])
    before = tickets()
    check('the first person finds the button', one.press(button), [b.get_attribute('aria-label') or b.inner_text() for b in one.page.locator('.mx_RoomHeader button').all()])
    check('and is in the call', one.in_call(), one.errors[-3:])
    print('        what the page of the second person has about the call:', until(lambda: two.page.evaluate(CALLED), 6), flush=True)
    joined = two.press('Join')      # the button shown while a call runs
    if not check('the second person joins', joined and two.in_call(), (joined, two.errors[-3:], last[0])):
        two.shot(name + '-second-not-in')
        print('        the call page said:', *[line for line in two.said if '/sync' not in line][:110], sep='\n          ', flush=True)
        raise SystemExit('without two people there is nothing more to try')
    for who, word in ((one, 'first'), (two, 'second')):
        check('the %s hears the other' % word, until(lambda: who.arrived()['energy'] > 0, 40), who.arrived())
        if button == 'Video call':
            check('the %s gets the picture of the other' % word, until(lambda: who.arrived()['frames'] > 20, 40), who.arrived())
            check("two moving pictures are on the %s's screen" % word, until(lambda: who.moving() >= 2, 25), who.moving())
        ways = set(who.arrived()['ways'])
        check('only over the private network', ways == {'udp %s:7882' % OWN}, ways)
    people = in_the_call(one.who, room)
    check('the chat server names both in the call', people == sorted((one.who['user_id'], two.who['user_id'])), people)
    took = tickets() - before
    print('        tickets that came through the chat server:', took, flush=True)
    one.shot(name + '-first')
    two.shot(name + '-second')
    return took


def freeze(mark):
    """The second person's Chrome (started with this mark) stops at once, as a computer that lost its power: its connections stay open and nothing comes any more."""
    rows = [line.split(None, 2) for line in run('ps', '-eo', 'pid=,ppid=,args=').splitlines()]
    found = {pid for pid, _, words in rows if mark in words and '--type=' not in words}
    while True:
        more = {pid for pid, parent, _ in rows if parent in found} - found
        if not more:
            break
        found |= more
    run('kill', '-STOP', *sorted(found))
    return sorted(found)


def tried(launch, browser, asha, ravi, site, direct, same):
    one, two = Page(browser, asha, WEB), Page(launch('--trial-second'), ravi, SECOND)
    for who in (one, two):
        print('        %s: Element Web %s' % (who.who['user_id'], who.page.evaluate("fetch('/version').then(r => r.text())").strip()), flush=True)
    took = one_call(one, two, site, '1. A video call in a room', 'Video call', '1-room', ('North site', 'North site'))
    if same:
        check('both took their ticket through the chat server', took >= 2, took)

    print('\n2. One of them shares the screen', flush=True)
    one.frame().get_by_test_id('incall_screenshare').first.click(timeout=8000)
    pictures = "[...document.querySelectorAll('video')].filter(v => v.videoWidth).length"
    check('the other gets a third picture', until(lambda: two.frame().evaluate(pictures) >= 3, 25), two.frame().evaluate(pictures))
    two.shot('2-screen-second')

    print('\n3. The second one hangs up, and comes back', flush=True)
    two.hang_up()
    alone = lambda: in_the_call(asha, site) == [asha['user_id']]
    check('the chat server hears it', until(alone, 20), in_the_call(asha, site))
    check('and joins again', two.press('Join') and two.in_call(), last[0])
    check('and hears again', until(lambda: two.arrived()['energy'] > 0, 40))

    print("\n4. The second one's page is gone without a word", flush=True)
    check('both are in the call', until(lambda: len(in_the_call(asha, site)) == 2, 20), in_the_call(asha, site))
    asked, outside = two.asked(), set(two.outside)
    stopped = freeze('--trial-second')
    gone = time.time()
    check('the place in the call is free within two minutes', until(alone, 120), in_the_call(asha, site))
    print('        after %d seconds' % (time.time() - gone), flush=True)
    check('the token service saw it by itself, without a goodbye', re.search('event=ParticipantConnectionAborted', run('docker', 'logs', 'call-auth')),
          re.findall(r'event=(\w+)', run('docker', 'logs', 'call-auth'))[-3:])
    one.shot('4-first-alone')
    run('kill', '-KILL', *stopped, check=False)
    one.hang_up()
    check('the call is over', until(lambda: not in_the_call(asha, site), 20))

    two = Page(launch('--trial-third'), ravi, SECOND)
    one_call(one, two, direct, '5. A voice call between two people', 'Voice call', '5-direct', ('Ravi', 'Asha'))

    print('\n6. The token service is started again during the call', flush=True)
    here = lambda: in_the_call(asha, direct)
    before = [who.arrived()['energy'] for who in (one, two)]
    run('docker', 'restart', 'call-auth')
    check('it answers again', until(lambda: 'Starting service' in run('docker', 'logs', '--since', '20s', 'call-auth') and ask_calls() == '200', 40))
    check('nobody is thrown out', here() == sorted((asha['user_id'], ravi['user_id'])), here())
    for who, heard, word in zip((one, two), before, ('first', 'second')):
        check('the %s still hears the other' % word, until(lambda: who.arrived()['energy'] > heard, 20), (heard, who.arrived()))
    two.hang_up()
    check('who hangs up is out', until(lambda: here() == [asha['user_id']], 20), here())
    check('and joins again', two.press('Join') and two.in_call(), last[0])
    check('and hears again', until(lambda: two.arrived()['energy'] > 0, 40))
    asked += two.asked()
    outside |= two.outside
    stopped = freeze('--trial-third')
    check('who joined again and then vanishes is out within two minutes', until(lambda: here() == [asha['user_id']], 120), here())
    run('kill', '-KILL', *stopped, check=False)

    print('\n7. What people were asked, and where the pages went', flush=True)
    asked += one.asked()
    check('no window asked anything', not asked, asked)
    outside |= one.outside
    check('no address but ours', outside <= {SERVER, WEB, SECOND, CALLS}, outside)
    print('        page errors:', (one.errors + two.errors)[:6], flush=True)


def the_ticket(asha, meera, site):
    print('\nThe ticket', flush=True)
    announced = ask('GET', '/_matrix/client/v1/rtc/transports', token=asha['access_token'])[1]
    print('        the chat server names:', json.dumps(announced), flush=True)
    wants = {'url': announced['transports'][0]['url'], 'server_name': SERVER, 'room_id': site, 'slot_id': 'm.call#ROOM', 'member_id': 'one'}
    for prefix in ('v1', 'unstable/io.element.msc4195'):
        path = '/_matrix/client/%s/rtc/livekit/get_token' % prefix
        until(lambda: ask('POST', path, wants, asha['access_token'])[0] == 200, 30)
        got = ask('POST', path, wants, asha['access_token'])
        check('a member gets one (%s)' % prefix, got[0] == 200 and bool(got[1].get('jwt')), (got[0], got[1].get('errcode')))
        got = ask('POST', path, wants, meera['access_token'])
        check('somebody who is not in the room does not', got[0] == 403, (got[0], got[1].get('errcode')))
    got = ask('POST', path, {**wants, 'url': wants['url'] + '/'}, asha['access_token'])
    check("another address than the token service's own is refused", got[0] == 400, (got[0], got[1].get('errcode')))


def main():
    from playwright.sync_api import sync_playwright
    second = sys.argv[2] if len(sys.argv) > 2 else STACK['web']['image']
    OUT.mkdir(parents=True, exist_ok=True)
    WORK.mkdir()
    print('port 443 before us:', run('ss', '-ltnpH', 'sport = :443', check=False).strip() or 'nobody', flush=True)
    for words in ('link add tailscale0 type dummy', 'addr add %s/32 dev tailscale0' % OWN, 'addr add %s/32 dev lo' % FRONT, 'link set tailscale0 up'):
        run('ip', *words.split())
    with open('/etc/hosts', 'a') as names:
        names.write('\n%s %s %s %s %s\n127.0.0.1 chat-synapse chat-call-auth\n' % (FRONT, SERVER, WEB, SECOND, CALLS))
    certificates()
    proxy()
    values = servers(second)
    try:
        if not until(lambda: ask('GET', '/_matrix/client/versions')[0] == 200, 90):
            raise SystemExit('the chat server does not answer')
        for name, path in ((WEB, '/config.json'), (SECOND, '/config.json'), (SERVER, '/_matrix/client/versions'), (CALLS, '/livekit/jwt/healthz'), (CALLS, '/livekit/sfu/')):
            answers = lambda: run('curl', '-s', '-o', '/dev/null', '-w', '%{http_code}', '--cacert', WORK / 'ca.pem', 'https://' + name + path, check=False)
            if not until(lambda: answers() == '200', 30):
                raise SystemExit('nothing answers at %s%s (%s)' % (name, path, answers()))
        asha, ravi, meera = (person(values, name) for name in ('asha.k', 'ravi.m', 'meera.s'))
        # As the business system's bot makes its rooms: everybody in the room may be in its call.
        site = ask('POST', '/_matrix/client/v3/createRoom', {
            'name': 'North site', 'preset': 'private_chat', 'invite': [ravi['user_id']],
            'power_level_content_override': {'events': {'org.matrix.msc3401.call.member': 0}}}, asha['access_token'])[1]['room_id']
        # As Element makes a chat between two people.
        direct = ask('POST', '/_matrix/client/v3/createRoom', {'preset': 'trusted_private_chat', 'is_direct': True, 'invite': [ravi['user_id']]}, asha['access_token'])[1]['room_id']
        for me, you in ((asha, ravi), (ravi, asha)):
            ask('PUT', '/_matrix/client/v3/user/%s/account_data/m.direct' % me['user_id'], {you['user_id']: [direct]}, me['access_token'])
        entry = lambda room: ask('GET', '/_matrix/client/v3/rooms/%s/state/m.room.member/%s' % (room, ravi['user_id']), token=asha['access_token'])[1]
        check('the invitations are taken by themselves', until(lambda: entry(site)['membership'] == entry(direct)['membership'] == 'join', 20))
        the_ticket(asha, meera, site)
        with sync_playwright() as driver:
            launch = lambda *mark: driver.chromium.launch(channel='chrome', headless=True, args=[
                '--no-sandbox', '--ignore-certificate-errors', '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream',
                '--autoplay-policy=no-user-gesture-required', *mark])
            browser = launch()
            clock.append(browser.new_context().new_page())
            try:
                tried(launch, browser, asha, ravi, site, direct, len(sys.argv) < 3)
            finally:
                clock.clear()
                for number, context in enumerate(browser.contexts[1:]):
                    context.pages[0].screenshot(path=str(OUT / ('last-%d.png' % number)))
                browser.close()
    finally:
        print(run('docker', 'ps', '-a', '--format', '{{.Names}} {{.Status}}', check=False))
        for name in ('synapse', 'call', 'call-auth', 'proxy'):
            lines = [line for line in run('docker', 'logs', name, check=False).splitlines() if name != 'synapse' or (re.search(r' - ERROR | - WARNING |/rtc/', line) and 'logcontext' not in line and 'log context' not in line)]
            if name == 'proxy':
                lines = [line for line in lines if not re.search(r'OPTIONS |/sync\?|" 200 .*(GET|sfu_webhook)|/(bundles|i18n|fonts|modules)/', line)]
            print('\n--- %s ---\n%s' % (name, '\n'.join(re.sub(r'eyJ[\w.-]+', '<ticket>', line)[:260] for line in lines[-40:])), flush=True)
    print('\n%s' % ('all good' if not failed else 'FAILED: ' + '; '.join(failed)))
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
