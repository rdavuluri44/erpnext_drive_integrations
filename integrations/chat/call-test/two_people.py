#!/usr/bin/env python3
"""A real call between two made-up people in the chat page we pin (P140, register CHAT-11).

    sudo python3 two_people.py <folder for pictures> [<another Element Web image, for the second person>]

For a throw-away Linux machine only (GitHub's runner). It starts the pinned images of deployment/stacks/chat.compose.json (Synapse,
Element Web, LiveKit, lk-jwt-service) with the settings integrations/chat/configure.py writes, behind an nginx with the same paths as our
proxy and a certificate of its own. Two people sign in, each in a headless Chrome of their own; the camera and the microphone are Chrome's made-up ones.

Not as on a site: people sign in with a word made here instead of the sign-in service; Synapse keeps its data in a file (SQLite); Chrome
gives the camera and the microphone without asking; the page is not inside the Desk; there is no real network between the two."""
import base64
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
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHAT, ROOT = HERE.parent, HERE.parents[2]
STACK = json.loads((ROOT / 'deployment/stacks/chat.compose.json').read_text(encoding='utf-8'))['services']
OUT = Path(sys.argv[1])
WORK = Path('/tmp/two-people')
OWN, BRIDGE = '100.64.7.1', '172.17.0.1'      # this machine on the "private network", and Docker's own bridge
FRONT = '10.99.7.1'                            # where the proxy listens: some of GitHub's machines have a port 443 of their own
SERVER, WEB, CALLS = 'chat.example.net', 'chat-web.example.net', 'chat-call.example.net'
SECOND = 'second-' + WEB
PLAIN = 'plain-' + WEB                           # Element as it is published: without our module, our texts and our settings
SYNAPSE = 'http://127.0.0.1:8008'
DESK, SIGN_IN = 'erp.example.net', 'sso.example.net'      # the Desk's page: answered by the browser itself, nothing is asked over a network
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
    for _ in range(5):
        try:
            with urllib.request.urlopen(request, timeout=30) as answer:
                return answer.status, json.loads(answer.read() or b'{}')
        except urllib.error.HTTPError as error:
            said = error.code, json.loads(error.read() or b'{}')
        if said[0] != 429:      # asked too fast: it says how long to wait
            break
        time.sleep(said[1].get('retry_after_ms', 1000) / 1000 + 0.2)
    return said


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
    (WORK / 'names').write_text('subjectAltName=' + ','.join('DNS:' + name for name in (SERVER, WEB, SECOND, PLAIN, CALLS)))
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
        + site % (WEB, goes % ('/', '127.0.0.1:8081')) + site % (SECOND, goes % ('/', '127.0.0.1:8082; proxy_hide_header X-Frame-Options; proxy_hide_header Content-Security-Policy'))
        + site % (PLAIN, goes % ('/', '127.0.0.1:8083')) + site % (CALLS, goes % ('/livekit/jwt/', '127.0.0.1:8080/') + goes % ('/livekit/sfu/', BRIDGE + ':7880/')) + '}\n')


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
    # The second person's page is framed by the Desk in the last part: the module speaks to that Desk alone.
    (WORK / 'module').mkdir()
    for file in (CHAT / 'web-module').iterdir():
        (WORK / 'module' / file.name).write_text(file.read_text(encoding='utf-8').replace('https://erp.example.com', 'https://' + DESK), encoding='utf-8')
    page = json.loads((CHAT / 'element-config.json').read_text(encoding='utf-8'))
    page['default_server_config']['m.homeserver']['base_url'] = 'https://' + SERVER
    for part in ('oidc_static_clients', 'sso_redirect_options', 'oidc_metadata'):
        del page[part]      # the sign-in service, which is not here
    texts = page['custom_translations_url']
    for name, host in (('web', WEB), ('web-second', SECOND)):
        page['custom_translations_url'] = texts.replace('chat-web.example.com', host)
        (WORK / (name + '.json')).write_text(json.dumps(page))
    (WORK / 'web-plain.json').write_text(json.dumps({'default_server_config': {'m.homeserver': {'base_url': 'https://' + SERVER}}, 'element_call': {'use_exclusively': True}}))
    run('chmod', '-R', 'a+rX', WORK)
    run('chmod', '-R', 'a+rwX', WORK / 'data')

    here = ('docker', 'run', '-d', '--network', 'host')
    trust = ('-v', '%s:/own:ro' % WORK, '-e', 'SSL_CERT_FILE=/own/ca.pem')
    given = lambda settings: [part for name, value in settings.items() for part in ('-e', '%s=%s' % (name, value))]
    # The program that looks at files, as the chat stack mounts it (tools/runtime_mounts.py).
    run(*here, '--name', 'synapse', '-v', '%s:/config:ro' % (WORK / 'synapse'), '-v', '%s:/data' % (WORK / 'data'), '-v', '%s:/cloud-file-rule:ro' % (ROOT / 'integrations/mail/filter'),
        *given(STACK['synapse']['environment']), STACK['synapse']['image'])
    entry = STACK['call']['entrypoint']
    run(*here, '--name', 'call', '-v', '%s:/config:ro' % (WORK / 'call'), *trust, '--entrypoint', entry[0], STACK['call']['image'], *entry[1:])
    settings = {name: re.sub(r'\$\{[^}]*\}', '', value) for name, value in STACK['call-auth']['environment'].items()}
    settings.update(LIVEKIT_URL=configure.call_addresses(values)[0], LIVEKIT_KEY=values['CALL_KEY'], LIVEKIT_SECRET=values['CALL_SECRET'],
                    LIVEKIT_HS_SERVER_NAME=SERVER, LIVEKIT_CS_API_URL_OVERRIDES=SERVER + '=http://chat-synapse:8008')
    run(*here, '--name', 'call-auth', '-v', '%s:/config:ro' % (WORK / 'auth'), *trust, *given(settings), STACK['call-auth']['image'])
    for name, image, port in (('web', STACK['web']['image'], 8081), ('web-second', second, 8082)):
        run(*here, '--name', name, '-e', 'ELEMENT_WEB_PORT=%d' % port, '-v', '%s:/app/config.json:ro' % (WORK / (name + '.json')),
            '-v', '%s:/modules/cloud-desk:ro' % (WORK / 'module'), image)
    run(*here, '--name', 'web-plain', '-e', 'ELEMENT_WEB_PORT=8083', '-v', '%s:/app/config.json:ro' % (WORK / 'web-plain.json'), STACK['web']['image'])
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
window.all = []; window.asked = []; window.ringing = new Set();
{ const Sound = window.AudioBufferSourceNode?.prototype; if (Sound) { const { start, stop } = Sound   // a sound that goes round and round: Element's ringing
  Sound.start = function (...a) { if (this.loop) window.ringing.add(this); return start.apply(this, a) }
  Sound.stop = function (...a) { window.ringing.delete(this); return stop.apply(this, a) } } }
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
# The pictures of the own camera that go out: how many tracks there are, and how many pictures were sent.
SENT = '''async () => { const out = { tracks: 0, frames: 0 }
  for (const pc of window.all) { out.tracks += pc.getSenders().filter(s => s.track && s.track.kind === 'video' && s.track.readyState === 'live').length
    ;(await pc.getStats()).forEach(s => { if (s.type === 'outbound-rtp' && s.kind === 'video') out.frames += s.framesSent || 0 }) }
  return out }'''
# How many pictures on the page have light in them and move.
MOVING = '''async () => { const shot = v => { const c = document.createElement('canvas'); c.width = 64; c.height = 36; const x = c.getContext('2d'); x.drawImage(v, 0, 0, 64, 36); return [...x.getImageData(0, 0, 64, 36).data] }
  const all = [...document.querySelectorAll('video')].filter(v => v.videoWidth && v.getBoundingClientRect().width > 20), first = all.map(shot)
  await new Promise(r => setTimeout(r, 1500))
  return all.map((v, n) => { const now = shot(v), light = now.reduce((a, b) => a + b, 0) / now.length; return light > 70 && now.some((one, i) => Math.abs(one - first[n][i]) > 24) }).filter(Boolean).length }'''
CALLED = '''() => [...document.querySelectorAll('.mx_ToastContainer .mx_Toast_toast')].map(e => e.innerText.replace(/\\s+/g, ' ').slice(0, 80) + (e.getBoundingClientRect().width ? '' : ' [not shown]'))'''

# The call window as a person sees it: its visible words, where it stands, whether its buttons can be reached, and what else of Element's pop-ups is seen.
WINDOW = '''() => { const seen = e => e.getClientRects().length > 0 && getComputedStyle(e).visibility === 'visible', words = e => e.innerText.replace(/\\s+/g, ' ').trim()
  const all = [...document.querySelectorAll('.mx_ToastContainer .mx_Toast_toast')].filter(seen), box = all.find(e => e.querySelector('.mx_IncomingCallToast_content'))
  const out = { waiting: window.mxToastStore.getToasts().map(t => t.priority), others: all.filter(e => e !== box).map(words), ringing: window.ringing.size }
  if (!box) return out
  const at = box.getBoundingClientRect(), buttons = [...box.querySelectorAll('.mx_IncomingCallToast_buttons button')], edge = getComputedStyle(box.closest('.mx_ToastContainer'), '::before')
  return Object.assign(out, { words: words(box), title: words(box.querySelector('.mx_IncomingCallToast_title h2')), width: at.width, camera: box.querySelector('input[type=checkbox]')?.checked ?? null,
    inside: at.left >= 0 && at.top >= 0 && at.right <= innerWidth && at.bottom <= innerHeight, buttons: buttons.map(words), grey: buttons.length > 1 && (buttons.at(-1).disabled || buttons.at(-1).getAttribute('aria-disabled') === 'true'), name: (n => ({ cut: n.scrollWidth > n.clientWidth, isolated: getComputedStyle(n).unicodeBidi }))(box.querySelector('.mx_IncomingCallToast_AvatarWithDetails > :last-child > :first-child')), edge: edge.display !== 'none' && edge.content !== 'none',
    free: buttons.every(b => { const r = b.getBoundingClientRect(); return b.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)) }) }) }'''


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
                self.page.wait_for_timeout(1500)
                print('        THE PAGE BEFORE THE CALL: %s' % frame.evaluate("[...document.querySelectorAll('button')].filter(b => b.getClientRects().length).map(b => [b.dataset.testid, b.getAttribute('aria-label') || b.innerText, b.getAttribute('aria-checked') || b.getAttribute('aria-pressed') || b.dataset.kind].join(' | ')).concat('own picture: ' + [...document.querySelectorAll('video')].some(v => v.videoWidth && v.getClientRects().length))"), flush=True)
                before.first.click(timeout=5000)
                self.said.append('%.1f --- pressed: Join call' % (time.time() % 1000))
                self.page.wait_for_timeout(1500)
            return frame.get_by_test_id('incall_leave').count() > 0
        return until(there, 60)

    def hang_up(self):
        """The caller's page leaves by itself once the other has declined, perhaps in this very moment."""
        try:
            self.frame().get_by_test_id('incall_leave').first.click(timeout=8000)
        except Exception as error:
            if self.frame() is not None:
                raise
            print('        the call had ended already: %s' % str(error).splitlines()[0][:100], flush=True)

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


# In every page of the Desk, told by itself: a question from here would count as a person's press, and with one the browser lets the page ring.
TELLS = """{ const say = (...a) => console.log('trial:', ...a)
if (location.hostname === '%s' && window === top) { let was = null; setInterval(() => { const b = document.getElementById('ph-notice'), now = b && !b.hidden ? document.getElementById('ph-notice-text').textContent : ''; if (now !== was) { was = now; say('box', now) } }, 50) }
else { let up = false; setInterval(() => { try { if (!up && window.mxMatrixClientPeg.get().isInitialSyncComplete()) { up = true; say('chat is in') } } catch (_) {} }, 200)
  let was = ''; setInterval(() => { const now = [...(window.ringing || [])].map(s => s.context.state).join(); if (now !== was) { was = now; say('ring', now || 'none') } }, 100) } }""" % DESK


def in_from_elsewhere(who, room):
    """Another device of this person is in the room's call, told by the chat server alone. Gives the server's answer and what ends it."""
    entry = '/_matrix/client/v3/rooms/%s/state/org.matrix.msc3401.call.member/%s' % (room, urllib.parse.quote('_%s_OTHER_m.call' % who['user_id']))
    said = ask('PUT', entry, {'application': 'm.call', 'call_id': '', 'scope': 'm.room', 'device_id': 'OTHER', 'expires': 14400000, 'created_ts': int(time.time() * 1000), 'm.call.intent': 'video',
        'focus_active': {'type': 'livekit', 'focus_selection': 'oldest_membership'}, 'foci_preferred': [{'type': 'livekit', 'livekit_service_url': 'https://%s/livekit/jwt' % CALLS, 'livekit_alias': room}]}, who['access_token'])
    return said, lambda: ask('PUT', entry, {}, who['access_token'])


def announced(one, room, kind):
    """Another device of the first person starts a call in this room, told by the chat server alone. Gives what ends it."""
    me, now = one.who, int(time.time() * 1000)
    (status, member), end = in_from_elsewhere(me, room)
    told, word = ask('PUT', '/_matrix/client/v3/rooms/%s/send/org.matrix.msc4075.rtc.notification/%s' % (room, secrets.token_hex(8)), {'notification_type': kind, 'sender_ts': now, 'lifetime': 60000,
        'm.call.intent': 'video', 'm.mentions': {'user_ids': [], 'room': True}, 'm.relates_to': {'rel_type': 'm.reference', 'event_id': member.get('event_id', '')}}, me['access_token'])
    check('another device of the first person starts a call', status == told == 200, (member, word))
    return end


def more_calls(one, two, site, direct):
    look = lambda: two.page.evaluate(WINDOW)
    gone = lambda: 'words' not in look()
    title = lambda name: check('the room is named', ask('PUT', '/_matrix/client/v3/rooms/%s/state/m.room.name' % site, {'name': name}, one.who['access_token'])[0] == 200)
    for name, picture in (('Coordination of the night shift for the second section of the northern bypass and its bridges', '7-long-name'), ('\u0642\u0627\u0639\u0629 \u0627\u0644\u0627\u062c\u062a\u0645\u0627\u0639\u0627\u062a', '7-right-to-left')):
        print('\n7. A call in a room with %s' % ('a long name' if picture == '7-long-name' else 'a name written from right to left'), flush=True)
        title(name)
        end = announced(one, site, 'notification')
        check('the window is seen', until(lambda: not gone(), 15), look())
        two.page.wait_for_timeout(700)
        now = look()
        check('not wider than 360, whole on the screen, and its buttons free', now.get('width', 999) <= 360 and now['inside'] and now['free'], now)
        check('the name stands by itself' + (', cut with ...' if picture == '7-long-name' else ''), now.get('name') == {'cut': picture == '7-long-name', 'isolated': 'isolate'}, now.get('name'))
        two.shot(picture)
        end()
        check('the call ends, and the window goes', until(gone, 20), look())
    title('North site')

    print('\n7. A room calls, then a person', flush=True)
    ends = [announced(one, site, 'notification')]
    check("the room's window is seen", until(lambda: not gone(), 15), look())
    ends.append(announced(one, direct, 'ring'))
    two.page.wait_for_timeout(4000)
    now = look()
    print('        THE WINDOW NOW: %r, ringing: %s, waiting: %s' % (now.get('title'), now['ringing'], now['waiting']), flush=True)
    two.shot('7-room-then-person')
    for end in ends:
        end()
    check('both end', until(gone, 20), look())

    print('\n7. A person calls while the second one is in another call', flush=True)
    # The chat server takes one event in two seconds from a person, with thirty in reserve. This trial has used the first person's up by now, and her leaving a call would be refused.
    rest = lambda: clock[0].wait_for_timeout(45000)
    rest()
    two.room('North site')
    check('the first person calls', one.room('North site') is None and one.press('Video call') and one.in_call(), one.errors[-3:])
    line = two.page.locator('.mx_RoomView_MessageList').get_by_role('button', name='Join', exact=True)
    by_line = until(lambda: line.count() and line.last.is_visible(), 15)
    print("        joined by the call's line in the room:", bool(by_line), flush=True)
    if by_line:
        line.last.click(timeout=5000)
    else:
        two.press('Join')
    check('the second one is in the call', two.in_call(), two.errors[-3:])
    end = announced(one, direct, 'ring')
    check('the window is seen', until(lambda: not gone(), 15), look())
    check('Join is grey, Decline is not, and the running call covers neither', look().get('grey') is True and look()['buttons'] == ['Decline', 'Join'] and look()['free'] and look()['inside'], look())
    two.page.locator('.mx_IncomingCallToast_buttons').get_by_role('button', name='Join', exact=True).hover(force=True, timeout=5000)
    check('the hint says why', until(lambda: two.page.get_by_text('Ongoing call', exact=True).count() > 0, 5), last[0])
    two.page.wait_for_timeout(500)
    hint, card = two.page.get_by_text('Ongoing call', exact=True).last.bounding_box(), two.page.locator('.mx_ToastContainer .mx_Toast_toast').first.bounding_box()
    check('and the window does not cover it', hint and hint['y'] >= card['y'] + card['height'] - 1, (hint, card))
    two.shot('7-in-another-call')
    two.page.locator('.mx_IncomingCallToast_buttons').get_by_role('button', name='Decline', exact=True).click(timeout=5000)
    check('Decline sends the window away, and the running call goes on', until(gone, 10) and two.who['user_id'] in in_the_call(one.who, site) and two.frame() is not None, look())
    end()
    end = announced(one, direct, 'ring')
    check('called again: Join is grey', until(lambda: look().get('grey') is True, 15), look())
    two.hang_up()
    check('the first call is left: Join can be pressed', until(lambda: look().get('grey') is False, 15), look())
    until(lambda: two.frame() is None, 10)
    two.page.locator('.mx_IncomingCallToast_buttons').get_by_role('button', name='Join', exact=True).click(timeout=5000)
    check('and the second person is in the new call', two.in_call() and until(lambda: two.who['user_id'] in in_the_call(one.who, direct), 20), (in_the_call(one.who, direct), last[0]))
    two.hang_up()
    end()
    rest()
    check('the new call is over', until(lambda: not in_the_call(one.who, direct), 20), in_the_call(one.who, direct))
    for who in (two, one):
        if who.frame() and who.who['user_id'] in in_the_call(one.who, site):
            who.hang_up()
            who.page.wait_for_timeout(1500)
    check('the calls are over', until(lambda: not in_the_call(one.who, site) and gone(), 30), in_the_call(one.who, site))
    until(lambda: one.frame() is None and two.frame() is None, 15)


class Desk(Page):
    """The second person in the Desk: its real page as the server would draw it (tests/test_desk_windows_client.py), with stand-ins for the ERP and the sign-in service. Chat is the real one."""

    def __init__(self, browser, who, drawn=True):
        """drawn=False: the page as it was before 31 December 2026, with a hidden Chat that has no size."""
        sys.path.insert(0, str(ROOT))
        from tests import test_desk_windows_client as desk
        self.who, self.outside, self.errors, self.said, self.told = who, set(), [], [], []
        here = lambda text: text.replace('erp.example.com', DESK).replace('sso.example.com', SIGN_IN)
        whole = here(desk.render([desk.APPS[0], {**desk.APPS[3], 'url': 'https://%s/' % SECOND}])).replace('asha.r', who['user_id'][1:].split(':')[0])
        if not drawn:
            whole, cut = re.subn(r'body:not\(\.ph-active\) #ph-frames:has\(>\[name=place-holder-chat\]\)\{[^}]*\}#ph-frames>\.ph-frame\[name=place-holder-chat\]\[hidden\]\{[^}]*\}', '', whole)
            assert cut == 1
        whole = whole.replace('data-colour=""', 'data-colour="unformat"', 1)      # for the pictures
        self.browser = browser
        self.context = browser.new_context(ignore_https_errors=True, viewport={'width': 1280, 'height': 800})
        self.context.add_init_script(WATCH)
        self.context.add_init_script(TELLS)
        self.context.on('request', self.went)
        self.page = self.context.new_page()
        self.page.on('console', lambda line: self.told.append((time.time(), line.text[7:])) if line.text.startswith('trial: ') else None)
        self.page.on('pageerror', lambda error: self.errors.append(str(error)[:200]))
        self.page.on('console', lambda line: self.said.append(line.text[:300]) if line.type in ('error', 'warning') and not line.text.startswith('trial: ') else None)
        self.page.on('requestfailed', lambda r: self.said.append('%s %s' % (r.failure, r.url[:120])))
        steps = []

        def answer(route):
            url = route.request.url
            give = lambda body, kind='text/html; charset=utf-8', status=200: route.fulfill(status=status, content_type=kind, body=body)
            if '//' + SIGN_IN in url:
                class Ours:
                    request, abort = route.request, route.abort

                    @staticmethod
                    def fulfill(**what):
                        route.fulfill(**{**what, 'body': here(what['body'])})
                return desk.silent(Ours, 'yes', steps)
            if '/mail-signed-in' in url:
                while steps:
                    steps.pop().abort()
                return give(here(desk.ANSWER_PAGE))
            if '/api/' in url:
                return give(json.dumps({'message': desk.HOME if 'inbox.home' in url else {'items': []}}), 'application/json')
            if 'inbox.js' in url:
                return give(desk.INBOX, 'text/javascript; charset=utf-8')
            if '/place_holder' in url:
                return give(whole)
            return give('', status=404) if '/assets/' in url or url.endswith('.svg') else give('<!doctype html><title>ERP</title>An order, half written')
        self.context.route(re.compile('https://(%s|%s)/' % (re.escape(DESK), re.escape(SIGN_IN))), answer)
        self.page.goto('https://%s/config.json' % SECOND)
        self.page.evaluate('kept => { for (const [k, v] of Object.entries(kept)) localStorage.setItem(k, v) }', {
            'mx_hs_url': 'https://' + SERVER, 'mx_user_id': who['user_id'], 'mx_access_token': who['access_token'], 'mx_has_access_token': 'true',
            'mx_device_id': who['device_id'], 'mx_is_guest': 'false'})
        self.page.goto('https://%s/place_holder' % DESK)
        if drawn and not self.hears('chat is in', 0, 60):
            self.shot('desk-chat-not-in')
            raise SystemExit("the Desk's hidden Chat did not sign in: %s" % json.dumps({'errors': self.errors[:5], 'frames': [f.url[:100] for f in self.page.frames], 'told': self.told[-5:], 'said': self.said[-25:]}, indent=1))

    def hears(self, word, since, seconds):
        """The first time after `since` that a page told this (a word, or the start of it)."""
        return until(lambda: next((at for at, text in self.told if at >= since and text.startswith(word)), None), seconds, 0.1)

    def chat(self):
        return next(f for f in self.page.frames if f.url.startswith('https://' + SECOND) and '/widgets/' not in f.url)

    def front(self):
        return self.page.evaluate("[...document.querySelectorAll('.ph-frame')].filter(f => !f.hidden).map(f => f.name.replace('place-holder-', ''))")

    def icon(self):
        return self.page.locator('#ph-status [data-status=chat]').inner_text().strip()

    def costs(self):
        """Megabytes of the whole browser (shared parts counted once), and how much of one processor it takes over 30 quiet seconds."""
        system = self.browser.new_browser_cdp_session()
        look = lambda: system.send('SystemInfo.getProcessInfo')['processInfo']
        first = {p['id']: p['cpuTime'] for p in look()}
        clock[0].wait_for_timeout(30000)
        now = look()
        kept = 0
        for p in now:
            try:
                kept += int(re.search(r'^Pss:\s+(\d+)', Path('/proc/%d/smaps_rollup' % p['id']).read_text(), re.M).group(1))
            except OSError:
                pass
        return round(kept / 1024), round(sum(p['cpuTime'] - first.get(p['id'], 0) for p in now) / 30 * 100, 1)

    def box(self):
        return self.page.evaluate("document.getElementById('ph-notice').hidden ? [] : [document.getElementById('ph-notice-text').textContent, ...[...document.querySelectorAll('#ph-notice-acts button')].map(b => b.textContent)]")

    def press_box(self, word):
        self.page.locator('#ph-notice-acts').get_by_text(word, exact=True).click(timeout=5000)


def marks(reader, room):
    """The events this person's read marks stand at, as the other people's pages are told them."""
    # The server gives the same question the same stored answer for two minutes: each one is a little different.
    kept = json.dumps({'room': {'rooms': [room], 'timeline': {'limit': 1, 'not_senders': ['@%s:nowhere.example' % secrets.token_hex(8)]}}, 'presence': {'types': []}})
    found = ask('GET', '/_matrix/client/v3/sync?' + urllib.parse.urlencode({'filter': kept}), token=reader['other'])[1]
    events = found.get('rooms', {}).get('join', {}).get(room, {}).get('ephemeral', {}).get('events', [])
    return sorted(event for e in events if e['type'] == 'm.receipt' for event, kinds in e['content'].items() if any(reader['user_id'] in who for who in kinds.values()))


def before_and_after(launch, one, ravi, direct):
    """The Desk with Chat never opened: as it was, and with the hidden Chat that has a size. Numbers are printed; the page as it was is not judged."""
    online = lambda: ask('GET', '/_matrix/client/v3/presence/%s/status' % ravi['user_id'], token=one.who['access_token'])[1]
    one.room('Ravi')
    for drawn in (False, True):
        name = 'after' if drawn else 'before'
        print('\n8. The Desk with Chat not opened yet, %s the repair' % name, flush=True)
        until(lambda: online().get('presence') == 'offline', 90)
        print('        nobody is there. Colleagues are told:', online(), flush=True)
        desk = Desk(launch('--disable-features=LocalNetworkAccessChecks'), ravi, drawn)
        clock[0].wait_for_timeout(45000)
        print('        CHAT STARTED: %s   MEMORY AND PROCESSOR: %s MB, %s %%' % (any(text == 'chat is in' for _, text in desk.told), *desk.costs()), flush=True)
        print('        COLLEAGUES ARE TOLD:', online(), flush=True)
        one.shot('8-colleague-sees-' + name)
        number = desk.icon()
        ask('PUT', '/_matrix/client/v3/rooms/%s/send/m.room.message/icon-%s' % (direct, name), {'msgtype': 'm.text', 'body': 'Are you there?'}, one.who['access_token'])
        until(lambda: desk.icon() != number, 10)
        print('        THE NUMBER ON THE ICON: %r, after a message %r' % (number, desk.icon()), flush=True)
        if drawn:
            check('the number comes without opening Chat', desk.icon() != number, desk.icon())
        # Measured on 31 December 2026: a Chat that nobody touched is still "online" after four minutes (run 52993063038).
        opened = time.time()
        desk.page.click('#ph-status [data-status=chat]')
        check('Chat opens', desk.hears('chat is in', 0, 60) and until(lambda: desk.front() == ['chat'], 10), desk.told[-5:])
        clock[0].wait_for_timeout(3000)
        desk.page.mouse.move(700, 300)
        desk.page.mouse.click(700, 400)
        desk.page.click('[data-app-id=erpnext]')
        for minutes in (1, 4):
            clock[0].wait_for_timeout(max(0, (opened + minutes * 60 - time.time()) * 1000))
            print('        CHAT WAS OPENED ONCE, NOW ANOTHER APPLICATION, minute %d. COLLEAGUES ARE TOLD:' % minutes, online(), flush=True)
        one.shot('8-colleague-sees-left-' + name)
        desk.browser.close()


def the_first_press(launch, one, ravi, direct):
    """Calls that come before the person pressed anything in the Desk. Nothing is asked of the page before that press: a question would count as one."""
    def calls():
        one.room('Ravi')
        since = time.time()
        check('the first person calls', one.press('Voice call') and one.in_call(), one.errors[-3:])
        check('the box comes', desk.hears('box Asha is calling.', since, 15), desk.told[-5:])

    def ends(how):
        since = time.time()
        how()
        check('and goes', desk.hears('box', since, 15), desk.told[-5:])
        if one.frame() and one.who['user_id'] in in_the_call(one.who, direct):
            one.hang_up()
        check('the call is over', until(lambda: not in_the_call(one.who, direct) and one.frame() is None, 30), in_the_call(one.who, direct))

    def elsewhere():
        said, leave = in_from_elsewhere(ravi, direct)
        check('another device of the second person is in the call', said[0] == 200, said)
        one.page.wait_for_timeout(3000)
        leave()

    for case in ('all calls are over', 'one call is over and one still rings'):
        print('\n8. The first press in the Desk, when %s' % case, flush=True)
        desk = Desk(launch('--autoplay-policy=document-user-activation-required', '--disable-features=LocalNetworkAccessChecks'), ravi)
        calls()
        ends(one.hang_up)
        calls()
        if case == 'all calls are over':
            ends(elsewhere)
        check('nothing was heard before the press', not [text for _, text in desk.told if text.startswith('ring')], desk.told[-5:])
        since = time.time()
        desk.page.click('[data-app-id=erpnext]')
        desk.page.wait_for_timeout(4000)
        rings = [text for at, text in desk.told if at >= since and text.startswith('ring')]
        going = lambda: desk.chat().evaluate('window.ringing.size')
        if case == 'all calls are over':
            check('silence', not rings and going() == 0, (rings, going()))
        else:
            check('the call that still rings is heard, and it alone', rings == ['ring running'] and going() == 1, (rings, going()))
            ends(one.hang_up)
            check('and then silence', until(lambda: going() == 0, 5), going())
        desk.browser.close()


class Plain(Page):
    """Element as it is published, in a window of its own. What it does is told by the page itself: a question from here would count as a person's press."""
    def __init__(self, browser, who):
        self.who, self.outside, self.errors, self.said, self.told = who, set(), [], [], []
        self.browser = browser
        self.context = browser.new_context(ignore_https_errors=True, viewport={'width': 1280, 'height': 800})
        self.context.add_init_script(WATCH)
        self.context.add_init_script(TELLS)
        self.context.add_init_script("if (location.hostname === '%s') { for (const [k, v] of Object.entries(%s)) localStorage.setItem(k, v)\n  let was = null; setInterval(() => { const now = document.querySelector('.mx_IncomingCallToast_content') ? 'seen' : 'none'; if (now !== was) { was = now; console.log('trial:', 'window ' + now) } }, 50) }" % (PLAIN, json.dumps({
            'mx_hs_url': 'https://' + SERVER, 'mx_user_id': who['user_id'], 'mx_access_token': who['access_token'], 'mx_has_access_token': 'true', 'mx_device_id': who['device_id'], 'mx_is_guest': 'false'})))
        self.page = self.context.new_page()
        self.page.on('console', lambda line: self.told.append((time.time(), line.text[7:])) if line.text.startswith('trial: ') else None)
        self.page.on('pageerror', lambda error: self.errors.append(str(error)[:200]))
        self.page.goto('https://%s/' % PLAIN)
        if not self.hears('chat is in', 0, 60):
            self.shot('10-plain-not-in')
            raise SystemExit('the plain Element did not sign in: %s' % self.errors[:5])

    hears = Desk.hears

    def room(self, room_id):
        self.page.evaluate("id => { location.hash = '#/room/' + id }", room_id)
        self.page.locator('.mx_RoomHeader').wait_for(timeout=20000)


def element_alone(launch, one, ravi, meera, site, direct):
    """Two faults of Element that our module works round, in an Element without it. What is seen is printed and not judged: once Element has mended them, the workarounds go."""
    for missed in (1, 2):
        print('\n10. Element alone: %d missed before the first click' % missed, flush=True)
        clock[0].wait_for_timeout(90000)      # an earlier call is announced to a new page for as long as it would have rung
        two = Plain(launch('--autoplay-policy=document-user-activation-required'), ravi)
        two.page.wait_for_timeout(5000)
        for _ in range(missed):
            since = time.time()
            one.room('Ravi')
            check('the first person calls', one.press('Voice call') and one.in_call(), one.errors[-3:])
            check('its window is seen', two.hears('window seen', since, 15), two.told[-5:])
            two.page.wait_for_timeout(3000)
            since = time.time()
            one.hang_up()
            check('the caller hangs up, and the window goes', two.hears('window none', since, 15), two.told[-5:])
            check('the call is over', until(lambda: not in_the_call(one.who, direct) and one.frame() is None, 30), in_the_call(one.who, direct))
        print('        HEARD BEFORE THE CLICK:', [text for _, text in two.told if text.startswith('ring')], flush=True)
        since = time.time()
        two.page.mouse.click(700, 760)
        two.page.wait_for_timeout(5000)
        print('        HEARD AFTER THE CLICK:', [text for at, text in two.told if at >= since and text.startswith('ring')], flush=True)
        two.page.wait_for_timeout(60000)
        now = two.page.evaluate(WINDOW)
        print('        A MINUTE LATER: rings going: %s, a window: %s' % (now['ringing'], 'words' in now), flush=True)
        two.shot('10-element-alone-%d' % missed)
        if missed == 1:
            since = time.time()
            check('the first person calls once more', one.press('Voice call') and one.in_call(), one.errors[-3:])
            two.hears('window seen', since, 15)
            two.page.wait_for_timeout(3000)
            print('        THE NEXT CALL RINGS: rings going: %s' % two.page.evaluate(WINDOW)['ringing'], flush=True)
            one.hang_up()
            until(lambda: 'words' not in two.page.evaluate(WINDOW), 15)
            two.page.wait_for_timeout(5000)
            print('        AND IS OVER: rings going: %s' % two.page.evaluate(WINDOW)['ringing'], flush=True)
            until(lambda: not in_the_call(one.who, direct) and one.frame() is None, 30)
        two.browser.close()

    print('\n10. Element alone: a second call while the person is in one', flush=True)
    clock[0].wait_for_timeout(90000)
    third = type('Third', (), {'who': meera})
    pair = ask('POST', '/_matrix/client/v3/createRoom', {'preset': 'trusted_private_chat', 'is_direct': True, 'invite': [ravi['user_id']]}, meera['access_token'])[1]['room_id']
    ask('PUT', '/_matrix/client/v3/user/%s/account_data/m.direct' % ravi['user_id'], {one.who['user_id']: [direct], meera['user_id']: [pair]}, ravi['access_token'])
    two = Plain(launch(), ravi)
    two.room(site)
    one.room('North site')
    check('the first person calls', one.press('Video call') and one.in_call(), one.errors[-3:])
    check('the second one joins', two.press('Join') and two.in_call(), (two.errors[-3:], last[0]))
    end = announced(third, pair, 'ring')
    look = lambda: two.page.evaluate(WINDOW)
    check('the window of the other call is there', until(lambda: 'words' in look(), 15), look())
    two.page.wait_for_timeout(1500)
    now = look()
    print('        THE WINDOW: %r, its buttons can be reached: %s, rings going: %s' % (now.get('words'), now.get('free'), now['ringing']), flush=True)
    print('        WHAT LIES OVER ITS BUTTONS:', two.page.evaluate("[...document.querySelectorAll('.mx_IncomingCallToast_buttons button')].map(b => { const r = b.getBoundingClientRect(), e = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return b.contains(e) ? 'nothing' : e.tagName + ' in ' + (e.closest('#mx_PersistedElement_container') ? '#mx_PersistedElement_container' : '?') })"), flush=True)
    try:
        two.page.locator('.mx_IncomingCallToast_buttons').get_by_role('button', name='Decline', exact=True).click(timeout=5000)
        print('        DECLINE: could be pressed', flush=True)
    except Exception as error:
        print('        DECLINE: could not be pressed:', next((line.strip() for line in str(error).splitlines() if 'intercepts' in line), str(error).splitlines()[0])[:200], flush=True)
    two.shot('10-element-alone-covered')
    end()
    for who in (two, one):
        if who.frame():
            who.hang_up()
            who.page.wait_for_timeout(1500)
    check('the calls are over', until(lambda: not in_the_call(one.who, site), 30), in_the_call(one.who, site))
    two.browser.close()


def out_of_reach(two):
    """Chat is hidden, another application is in front: neither the keyboard, the mouse, the wheel nor a screen reader gets into it."""
    chat = two.chat()
    chat.evaluate("() => { window.reached = []; for (const kind of ['focusin', 'keydown', 'mousemove', 'mousedown', 'wheel']) addEventListener(kind, () => reached.push(kind), true) }")
    seen = set()
    for key in ['Tab'] * 60 + ['Shift+Tab'] * 60:
        two.page.keyboard.press(key)
        seen.add(two.page.evaluate("() => { const e = document.activeElement; return e ? e.tagName + ' ' + (e.name || e.id || '') : '' }"))
    for x, y in ((300, 300), (640, 400), (1000, 700)):
        two.page.mouse.move(x, y)
        two.page.mouse.wheel(0, 200)
        two.page.mouse.click(x, y)
    check('keyboard, mouse and wheel do not get into the hidden Chat', len(seen) > 3 and not any('place-holder-chat' in e for e in seen) and chat.evaluate('reached') == [] and not chat.evaluate('document.hasFocus()'),
          (sorted(seen), chat.evaluate('reached')))
    two.page.click('[data-app-id=erpnext]')
    two.page.wait_for_timeout(1000)
    here = "() => { const e = document.activeElement; return e.name || e.id || e.tagName }"
    for had in ('the application in front', 'the Desk itself'):
        if had == 'the Desk itself':
            two.page.focus('#ph-home')
        was = two.page.evaluate(here)
        chat.evaluate('window.focus()')
        two.page.keyboard.press('Shift')      # a key that does nothing in the Desk
        two.page.wait_for_timeout(300)
        check('%s has the keyboard, and a hidden Chat that asks for it does not get it' % had, two.page.evaluate(here) == was and chat.evaluate('reached') == [] and not chat.evaluate('document.hasFocus()'), (was, two.page.evaluate(here), chat.evaluate('reached')))
    tree = two.context.new_cdp_session(two.page).send('Accessibility.getFullAXTree')['nodes']
    names = [(n.get('role', {}).get('value'), n.get('name', {}).get('value')) for n in tree if not n.get('ignored')]
    check('a screen reader does not find it', ('Iframe', 'ERP') in names and ('Iframe', 'Chat') not in names, [n for n in names if n[0] == 'Iframe'])


def in_the_desk(one, two, site, direct):
    """The second person works in another application; Chat is loaded, hidden and signed in."""
    both = sorted((one.who['user_id'], two.who['user_id']))

    def calls(button, room, shown):
        one.room(room)
        since = time.time()
        check('the first person calls', one.press(button) and one.in_call(), one.errors[-3:])
        there = two.hears('box ' + shown, since, 15)
        started = two.hears('ring', since, 1)
        check('the box says "%s"' % shown, there, two.told[-6:])
        if there:
            print('        seen %.1f seconds after the caller pressed' % (there - since) + (', the ring began after %.1f' % (started - since) if started else ''), flush=True)
        return since

    def over(room):
        for who in (two, one):
            if who.frame() and who.who['user_id'] in in_the_call(one.who, room):
                who.hang_up()
                who.page.wait_for_timeout(1500)
        check('the call is over', until(lambda: not in_the_call(one.who, room), 30), in_the_call(one.who, room))
        until(lambda: one.frame() is None and two.frame() is None, 15)

    def heard(since):
        two.hears('ring', since, 5)
        two.page.wait_for_timeout(1000)
        return [text for at, text in two.told if at >= since and text.startswith('ring')]

    print('\n8. In the Desk, before the person pressed anything', flush=True)
    since = calls('Voice call', 'Ravi', 'Asha is calling.')
    # A browser lets a page make a sound only after a press somewhere in it. Said here, not judged: the owner has to know it.
    print('        THE RING BEFORE ANY PRESS:', heard(since), '(running: heard; suspended: silent)', flush=True)
    check('with Join and Decline', two.box() == ['Asha is calling.', 'Join', 'Decline'], two.box())
    check('Chat is not in front', 'chat' not in two.front(), two.front())
    two.shot('8-desk-call')
    since = time.time()
    two.press_box('Decline')
    check('Decline takes the box away', two.hears('box', since, 5) and two.box() == [], two.box())
    check('the call is declined in Chat, while its page is hidden', until(lambda: 'words' not in two.chat().evaluate(WINDOW) and not two.chat().evaluate(WINDOW)['ringing'], 10), two.chat().evaluate(WINDOW))
    check('and Chat did not come to the front', 'chat' not in two.front(), two.front())
    over(direct)

    print('\n8. In the Desk, at work in the ERP', flush=True)
    two.page.click('[data-app-id=erpnext]')
    order = until(lambda: next(f for f in two.page.frames if f.name == 'place-holder-erpnext'), 10)
    two.page.wait_for_timeout(3000)
    check('the ring of the call that was declined does not begin now', two.chat().evaluate('window.ringing.size') == 0 and 'ring running' not in [text for _, text in two.told][-1:], two.told[-4:])
    order.evaluate('window.same = 1')
    out_of_reach(two)
    here = "() => { const e = document.activeElement; return e.tagName + (e.name || e.id || '') }"
    was = two.page.evaluate(here)
    since = calls('Video call', 'Ravi', 'Asha is calling.')
    check('the ring is heard while Chat is hidden', 'ring running' in heard(since), heard(since))
    check('the keyboard stays where it was', two.page.evaluate(here) == was and not two.chat().evaluate('document.hasFocus()'), (was, two.page.evaluate(here)))
    two.shot('8-desk-call-erp')
    two.press_box('Join')
    check('the ringing ends', until(lambda: two.chat().evaluate('window.ringing.size') == 0, 8))
    check('Join opens Chat', until(lambda: two.front() == ['chat'], 5), two.front())
    check("in the call's room", until(lambda: two.chat().evaluate('decodeURIComponent(location.hash)').startswith('#/room/' + direct), 10), two.chat().evaluate('location.hash'))
    check('and the second person is in it', two.in_call() and until(lambda: in_the_call(one.who, direct) == both, 20), (in_the_call(one.who, direct), last[0]))
    check('and hears the other', until(lambda: two.arrived()['energy'] > 0, 40), two.arrived())
    two.page.wait_for_timeout(4000)
    check('and the other hears the second person: the microphone is on', until(lambda: one.arrived()['energy'] > 0, 40), one.arrived())
    check('no picture of the own camera is sent', two.frame().evaluate(SENT) == {'tracks': 0, 'frames': 0}, two.frame().evaluate(SENT))
    check('no box, and no window in Chat', two.box() == [] and 'words' not in two.chat().evaluate(WINDOW), two.box())
    check('the work in the ERP is as it was', order.evaluate('window.same') == 1)
    two.shot('8-desk-joined')
    over(direct)

    print('\n8. In the Desk: a message while Chat is hidden', flush=True)
    two.page.click('[data-app-id=erpnext]')
    two.page.wait_for_timeout(1500)
    new = lambda: two.chat().evaluate('id => window.mxMatrixClientPeg.get().getRoom(id).getUnreadNotificationCount()', direct)
    before = new()
    was = two.page.evaluate(here)
    read = lambda: marks({**two.who, 'other': one.who['access_token']}, direct)
    stood = read()
    check('a read mark of the second person is there, of what was read before', stood)
    ask('PUT', '/_matrix/client/v3/rooms/%s/send/m.room.message/unseen' % direct, {'msgtype': 'm.text', 'body': 'A message nobody has seen yet'}, one.who['access_token'])
    check('it arrives', until(lambda: new() == before + 1, 10), (before, new()))
    two.page.wait_for_timeout(8000)
    check('and stays unread, though its room is the open one', new() == before + 1, (before, new()))
    check('nobody sees the read mark move', read() == stood, (stood, read()))
    check('the keyboard stays where it was', two.page.evaluate(here) == was, (was, two.page.evaluate(here)))
    two.page.click('#ph-status [data-status=chat]')
    two.page.mouse.move(700, 400)
    two.page.mouse.click(700, 300)
    check('read, and marked as read, once the person opens Chat', until(lambda: new() == 0 and read() != stood, 20), (new(), stood, read()))
    two.page.click('[data-app-id=erpnext]')

    print('\n8. In the Desk: a call in a room', flush=True)
    calls('Video call', 'North site', 'Call started in North site.')
    check('with Join and a cross', two.box() == ['Call started in North site.', 'Join', '×'], two.box())
    two.shot('8-desk-room')
    two.press_box('×')
    check('the cross takes it away', until(lambda: two.box() == [], 5), two.box())
    over(site)
    calls('Video call', 'North site', 'Call started in North site.')
    since = time.time()
    over(site)
    check('the caller hangs up: the box goes', two.hears('box', since, 15) and two.box() == [], two.box())

    print('\n8. In the Desk: the call is answered on another device', flush=True)
    calls('Voice call', 'Ravi', 'Asha is calling.')
    since = time.time()
    said, leave = in_from_elsewhere(two.who, direct)
    check('another device of the second person is in the call', said[0] == 200, said)
    check('the box goes', two.hears('box', since, 15) and two.box() == [], two.box())
    leave()
    over(direct)

    print('\n8. A chat between two people has a name and a picture of its own, and the Desk is loaded again while it rings', flush=True)
    named = lambda name: ask('PUT', '/_matrix/client/v3/rooms/%s/state/m.room.name' % direct, {'name': name}, one.who['access_token'])
    said = named('Night shift')
    dot = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==')
    sent = urllib.request.Request(SYNAPSE + '/_matrix/media/v3/upload', dot, method='POST', headers={'Content-Type': 'image/png', 'Authorization': 'Bearer ' + one.who['access_token']})
    inside = json.loads(run('docker', 'exec', '--user', '991:991', 'synapse', 'python', '-B', '-c', load('check_calls').LOOK).splitlines()[-1])
    check("the operator's check finds that Chat takes a picture and refuses a program", inside == {'picture': '', 'scanner': 'clean', 'program': 'program'}, inside)
    program = urllib.request.Request(sent.full_url, b'MZ' + bytes(200), method='POST', headers=dict(sent.header_items()))
    try:
        with urllib.request.urlopen(program, timeout=90) as answer:
            code = answer.status
    except urllib.error.HTTPError as error:
        code = error.code
    check('a program is refused', code == 400, code)
    with urllib.request.urlopen(sent, timeout=90) as answer:
        picture = json.loads(answer.read())['content_uri']
    pictured = lambda what: ask('PUT', '/_matrix/client/v3/rooms/%s/state/m.room.avatar' % direct, what, one.who['access_token'])
    check('the chat has a picture', pictured({'url': picture})[0] == 200 and until(lambda: two.chat().evaluate('id => window.mxMatrixClientPeg.get().getRoom(id).getMxcAvatarUrl()', direct) == picture, 15), picture)
    check('the chat is named', said[0] == 200 and until(lambda: two.chat().evaluate('id => window.mxMatrixClientPeg.get().getRoom(id).name', direct) == 'Night shift', 15), said)
    calls('Voice call', 'Night shift', 'Asha is calling.')      # the box names the person who calls
    since = time.time()
    two.page.reload()
    back = two.hears('box Asha is calling.', since, 45)
    check('the box comes back', back, two.told[-8:])
    if back:
        print('        after %.1f seconds' % (back - since), flush=True)
        two.press_box('Decline')
        check('and Decline works', until(lambda: two.box() == [], 5), two.box())
    over(direct)
    two.page.click('#ph-status [data-status=chat]')
    one.room('Night shift')
    check('the first person calls, and Chat is in front', one.press('Voice call') and one.in_call(), one.errors[-3:])
    window = lambda: two.chat().evaluate(WINDOW).get('words', '')
    check("Chat's own window names the person who calls", until(lambda: 'Asha' in window(), 15) and 'Night shift' not in window(), window())
    drawn = "() => { const b = document.querySelector('.mx_IncomingCallToast_AvatarWithDetails'); return b && [b.children.length, getComputedStyle(b.firstElementChild).display] }"
    check("and does not show the chat's picture", until(lambda: two.chat().evaluate(drawn) == [2, 'none'], 5), two.chat().evaluate(drawn))
    two.shot('8-desk-chat-window')
    said = named('Day shift')
    check('the chat gets another name while it rings', said[0] == 200 and until(lambda: two.chat().evaluate('id => window.mxMatrixClientPeg.get().getRoom(id).name', direct) == 'Day shift', 10, 0.1), said)
    two.page.wait_for_timeout(2000)
    check('and the window still names the person who calls', 'Asha' in window() and 'Day shift' not in window(), window())
    over(direct)
    two.page.click('[data-app-id=erpnext]')
    named('')
    pictured({})
    one.page.wait_for_timeout(3000)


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


def rung(one, two, button, title, name, room, elsewhere, picture):
    """The first person calls; the second is in another room and has another pop-up of Element waiting. What the second sees."""
    one.room(room)
    two.room(elsewhere)
    two.page.evaluate("window.mxToastStore.addOrReplaceToast({ key: 'trial', priority: 99, title: 'Another pop-up', component: () => null })")
    two.page.wait_for_timeout(500)
    calm = two.page.evaluate(WINDOW)
    check('before the call no pop-up is seen, though one waits', calm['waiting'] and not calm['others'] and 'words' not in calm, calm)
    check('the first person calls', one.press(button) and one.in_call(), one.errors[-3:])
    until(lambda: two.page.evaluate("window.mxToastStore.getToasts().some(t => t.priority === 100)"), 20)
    until(lambda: 'words' in two.page.evaluate(WINDOW), 5)
    two.page.wait_for_timeout(1000)
    now = two.page.evaluate(WINDOW)
    print('        the window:', now, flush=True)
    two.shot(picture)
    seen = check('the second person sees the call window', now.get('width', 0) > 200 and now['inside'], now)
    video = button == 'Video call'
    says = '%s (\\w )?%s%s Decline Join' % (title, name, ' Join with video' if video else '')      # the letter is the round picture's
    check('it says "%s" and "%s", and nothing that was not agreed' % (title, name), seen and re.fullmatch(says, now['words']), now.get('words'))
    check('"Join with video" is off' if video else 'a voice call has no camera switch', seen and now['camera'] is (False if video else None), now.get('camera'))
    check('Decline and Join can be pressed', seen and now['buttons'] == ['Decline', 'Join'] and now['free'], now.get('buttons'))
    check('no technical address', seen and '@' not in now['words'] and SERVER not in now['words'], now.get('words'))
    check('no other pop-up, and nothing that shows that one waits', len(now['waiting']) > 1 and not now['others'] and not now.get('edge'), now)
    own = one.page.evaluate(WINDOW)
    check('the caller sees no window', 'words' not in own and not own['others'], own)
    return seen


def call_window(one, two, site, direct):
    here = lambda room: until(lambda: two.page.evaluate('decodeURIComponent(location.hash)').startswith('#/room/' + room), 10)
    gone = lambda: 'words' not in two.page.evaluate(WINDOW)
    pressed = lambda word: two.page.locator('.mx_IncomingCallToast_buttons').get_by_role('button', name=word, exact=True).click(timeout=5000)
    both = sorted((one.who['user_id'], two.who['user_id']))

    def over(room):
        for who in (two, one):
            if who.frame() and who.who['user_id'] in in_the_call(one.who, room):
                who.hang_up()
                who.page.wait_for_timeout(1500)
        check('the call is over', until(lambda: not in_the_call(one.who, room), 30), in_the_call(one.who, room))
        until(lambda: one.frame() is None and two.frame() is None, 15)

    def joined(room, camera=False):
        if camera:
            two.page.locator('.mx_IncomingCallToast_content input[type=checkbox]').click(timeout=5000)
            check('the person switches the camera on', two.page.evaluate(WINDOW)['camera'] is True, two.page.evaluate(WINDOW))
        pressed('Join')
        check('Join opens the room of the call', here(room), two.page.evaluate('location.hash'))
        check('and the second person is in it', two.in_call() and until(lambda: in_the_call(one.who, room) == both, 20), (in_the_call(one.who, room), last[0]))
        check('and hears the other', until(lambda: two.arrived()['energy'] > 0, 40), two.arrived())
        sent = lambda: two.frame().evaluate(SENT)
        if camera:
            check('the own camera is sent, as switched on', until(lambda: sent()['frames'] > 10, 30), sent())
        else:
            two.page.wait_for_timeout(5000)
            check('no picture of the own camera is sent', sent() == {'tracks': 0, 'frames': 0}, sent())
        two.shot('7-in-the-call-camera-%s-%s' % ('on' if camera else 'off', 'room' if room == site else 'direct'))
        after = two.page.evaluate(WINDOW)
        check('the window is gone, the ringing too, and no other pop-up comes in its place', 'words' not in after and not after['others'] and not after['ringing'], after)

    for button, title in (('Voice call', 'Incoming voice call'), ('Video call', 'Incoming video call')):
        picture = '7-direct-' + button.split()[0].lower()
        print('\n7. %s, one-to-one: declined' % title, flush=True)
        if rung(one, two, button, title, 'Asha', 'Ravi', 'North site', picture):
            # The window is there before its sound: the page fetches the sound when it is needed for the first time.
            check('it rings', until(lambda: two.page.evaluate(WINDOW)['ringing'] == 1, 10), two.page.evaluate(WINDOW))
            pressed('Decline')
            check('Decline sends the window away', until(gone, 10), two.page.evaluate(WINDOW))
            check('and the ringing ends', until(lambda: not two.page.evaluate(WINDOW)['ringing'], 5), two.page.evaluate(WINDOW))
            check('and the person stays in the room that was open', here(site), two.page.evaluate('location.hash'))
        over(direct)
        print('\n7. %s, one-to-one: joined' % title, flush=True)
        if rung(one, two, button, title, 'Asha', 'Ravi', 'North site', picture + '-again'):
            joined(direct)
        over(direct)
    for camera in (False, True):
        print('\n7. A call in a room: joined with the camera %s' % ('on' if camera else 'off'), flush=True)
        if rung(one, two, 'Video call', 'Group call started', 'North site', 'North site', 'Asha', '7-room'):
            joined(site, camera)
        over(site)


def freeze():
    """The second person's Chrome stops at once, as a computer that lost its power: its connections stay open and nothing comes any more."""
    rows = [line.split(None, 2) for line in run('ps', '-eo', 'pid=,ppid=,args=').splitlines()]
    found = {pid for pid, _, words in rows if '--trial-second' in words and '--type=' not in words}
    while True:
        more = {pid for pid, parent, _ in rows if parent in found} - found
        if not more:
            break
        found |= more
    run('kill', '-STOP', *sorted(found))
    return sorted(found)


def tried(launch, browser, asha, ravi, meera, site, direct, same):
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

    print('\n3. The token service is started again during the call', flush=True)
    here = lambda: in_the_call(asha, site)
    before = [who.arrived()['energy'] for who in (one, two)]
    run('docker', 'restart', 'call-auth')
    check('it answers again', until(lambda: ask_calls() == '200', 40), ask_calls())
    check('nobody is thrown out', here() == sorted((asha['user_id'], ravi['user_id'])), here())
    for who, heard, word in zip((one, two), before, ('first', 'second')):
        check('the %s still hears the other' % word, until(lambda: who.arrived()['energy'] > heard, 20), (heard, who.arrived()))

    print('\n4. The second one hangs up, and comes back', flush=True)
    two.hang_up()
    alone = lambda: in_the_call(asha, site) == [asha['user_id']]
    check('the chat server hears it', until(alone, 20), in_the_call(asha, site))
    check('and joins again', two.press('Join') and two.in_call(), last[0])
    check('and hears again', until(lambda: two.arrived()['energy'] > 0, 40))

    print("\n5. The second one's page is gone without a word", flush=True)
    check('both are in the call', until(lambda: len(in_the_call(asha, site)) == 2, 20), in_the_call(asha, site))
    asked, outside = two.asked(), set(two.outside)
    stopped = freeze()
    gone = time.time()
    check('the place in the call is free within two minutes', until(alone, 120), in_the_call(asha, site))
    print('        after %d seconds' % (time.time() - gone), flush=True)
    check('the token service saw it by itself, without a goodbye', re.search('event=ParticipantConnectionAborted', run('docker', 'logs', 'call-auth')),
          re.findall(r'event=(\w+)', run('docker', 'logs', 'call-auth'))[-3:])
    one.shot('5-first-alone')
    run('kill', '-KILL', *stopped, check=False)
    one.hang_up()
    check('the call is over', until(lambda: not in_the_call(asha, site), 20))

    two = Page(launch(), ravi, SECOND)
    one_call(one, two, direct, '6. A voice call between two people', 'Voice call', '6-direct', ('Ravi', 'Asha'))

    two.hang_up()
    check('one hangs up, and a call between two is over for both', until(lambda: not in_the_call(asha, direct), 20), in_the_call(asha, direct))

    call_window(one, two, site, direct)
    more_calls(one, two, site, direct)

    asked += two.asked()
    two.page.context.close()
    before_and_after(launch, one, ravi, direct)
    the_first_press(launch, one, ravi, direct)
    # The Desk's page comes from the trial and not from an address; Chrome's rule about the way from there to a private address has no meaning here.
    third = Desk(launch('--autoplay-policy=document-user-activation-required', '--disable-features=LocalNetworkAccessChecks'), ravi)
    in_the_desk(one, third, site, direct)

    print('\n9. What people were asked, and where the pages went', flush=True)
    asked += one.asked() + third.asked()
    check('no window asked anything', not asked, asked)
    outside |= one.outside | two.outside | (third.outside - {DESK, SIGN_IN})
    check('no address but ours', outside <= {SERVER, WEB, SECOND, CALLS}, outside)
    print('        page errors:', (one.errors + two.errors)[:6], flush=True)
    third.browser.close()
    if same:
        element_alone(launch, one, ravi, meera, site, direct)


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
        names.write('\n%s %s %s %s %s %s\n127.0.0.1 chat-synapse chat-call-auth\n' % (FRONT, SERVER, WEB, SECOND, PLAIN, CALLS))
    certificates()
    proxy()
    values = servers(second)
    try:
        if not until(lambda: ask('GET', '/_matrix/client/versions')[0] == 200, 90):
            raise SystemExit('the chat server does not answer')
        for name, path in ((WEB, '/config.json'), (SECOND, '/config.json'), (PLAIN, '/config.json'), (SERVER, '/_matrix/client/versions'), (CALLS, '/livekit/jwt/healthz'), (CALLS, '/livekit/sfu/')):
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
                tried(launch, browser, asha, ravi, meera, site, direct, len(sys.argv) < 3)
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
