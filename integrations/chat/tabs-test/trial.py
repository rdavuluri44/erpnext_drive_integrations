"""Our module's tabs (P369) in the real Element Web, before a new version is pinned (register CHAT-8).

    python integrations/chat/tabs-test/trial.py <folder of the unpacked element-vX.Y.Z.tar.gz> [folder for pictures]
    python integrations/chat/tabs-test/trial.py <the same folder> --serve http://localhost:<port of the Desk's page>

The second line only serves, for a trial with the real Desk page, until it is stopped. Open http://localhost:8472/seed once in the same browser (it signs in),
then frame http://localhost:8472/. The Desk's page must be on http://localhost too, or the browser keeps the sign-in apart. While it runs:
http://127.0.0.1:8473/trial/leave?room=splan takes the person out of a room or project, /trial/unread?room=splan&n=3 brings a message.
Rooms: north (nsite, nplan), south (splan), ho (acc), team.

Take the release's own archive and compare its SHA-256 with the one GitHub names. Headless Chrome (Playwright) frames Element as the Desk does; the
chat server is a stand-in with fixed answers, and so is the page in the place of Element Call. Everything runs on 127.0.0.1, with made-up names.
Not covered: our own chat server, and the sound and picture of a real call.
"""
import http.server, json, re, sys, threading, time, urllib.parse
from pathlib import Path
EL, MOD = Path(sys.argv[1]), Path(__file__).resolve().parents[1] / 'web-module'
DESK, WEB, HS = 8471, 8472, 8473
SERVE = sys.argv[3].rstrip('/') if len(sys.argv) > 3 and sys.argv[2] == '--serve' else ''
ORIGIN = SERVE or 'http://localhost:%d' % DESK
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 and not SERVE else None     # a folder for pictures
S, ME = 'chat.test', '@asha.k:chat.test'
T0 = 1766900000000
calls, pushes, wake = [], [], threading.Condition()

def ev(kind, content, key=None, n=[0], sender='@erp:' + S):
    n[0] += 1
    out = {'type': kind, 'content': content, 'sender': sender, 'event_id': '$e%d' % n[0], 'origin_server_ts': T0 + n[0]}
    if key is not None: out['state_key'] = key
    return out
def rid(name): return '!%s:%s' % (name, S)
def room(name, children=None, unread=0, space=False):
    state = [ev('m.room.create', dict({'creator': '@erp:' + S, 'room_version': '10'}, **({'type': 'm.space'} if space else {})), ''),
             ev('m.room.member', {'membership': 'join', 'displayname': 'Asha'}, ME), ev('m.room.member', {'membership': 'join'}, '@erp:' + S),
             ev('m.room.power_levels', {'users_default': 0, 'events_default': 0, 'users': {'@erp:' + S: 100}, 'events': {'org.matrix.msc3401.call.member': 0, 'org.matrix.msc4075.rtc.notification': 0}}, ''),
             ev('m.room.join_rules', {'join_rule': 'invite'}, ''), ev('m.room.name', {'name': name}, ''),
             ev('m.room.history_visibility', {'history_visibility': 'shared'}, '')]
    for child in children or []: state.append(ev('m.space.child', {'via': [S]}, rid(child)))
    line = [] if space else [ev('m.room.message', {'msgtype': 'm.text', 'body': 'Hello from ' + name})]
    return {'state': {'events': state}, 'timeline': {'events': line, 'limited': False, 'prev_batch': 'p'}, 'ephemeral': {'events': []}, 'account_data': {'events': []},
            'unread_notifications': {'notification_count': unread, 'highlight_count': 0}, 'summary': {'m.joined_member_count': 2, 'm.invited_member_count': 0}}
ROOMS = {'north': room('North', ['nsite', 'nplan'], space=True), 'south': room('South', ['splan'], space=True), 'ho': room('Office', ['acc'], space=True),
         'nsite': room('North site', unread=2), 'nplan': room('North Plan'), 'splan': room('South Plan', unread=1), 'acc': room('Accounts'), 'team': room('A team')}
FIRST = {'next_batch': 's1', 'rooms': {'join': {rid(k): v for k, v in ROOMS.items()}}, 'account_data': {'events': [{'type': 'm.push_rules', 'content': {'global': {'override': [{'rule_id': 'trial.call', 'default': False, 'enabled': True, 'actions': ['notify'],
             'conditions': [{'kind': 'event_match', 'key': 'type', 'pattern': 'org.matrix.msc4075.rtc.notification'}]}]}}}]},
         'device_one_time_keys_count': {'signed_curve25519': 50}, 'device_unused_fallback_key_types': ['signed_curve25519'], 'device_lists': {'changed': [], 'left': []}, 'to_device': {'events': []}, 'presence': {'events': []}}

# In the place of Element Call: it says that it joined, and counts on. A new start of the page would begin at 0 again.
CALL = b"""<body style="background:#264">A call<script>
window.born=Math.random();window.ticks=0;setInterval(()=>ticks++,100);
const q=new URLSearchParams(location.search+'&'+location.hash.split('?')[1]);window.seen=[];
const id=q.get('widgetId');const send=(action,data)=>parent.postMessage({api:'fromWidget',widgetId:id,requestId:'r'+Math.random(),action,data},'*');
addEventListener('message',e=>{const m=e.data;if(!m||m.api!=='toWidget')return;seen.push(m.action);
 parent.postMessage(Object.assign({},m,{response:m.action==='capabilities'?{capabilities:['m.always_on_screen']}:m.action==='supported_api_versions'?{supported_versions:['0.0.1','0.0.2']}:{}}),'*');
 if(m.action==='notify_capabilities')setTimeout(()=>{send('io.element.join',{});send('set_always_on_screen',{value:true});},200);});
send('content_loaded',{});
</script>"""
SEED = '<p>Signed in<script>for(const [k,v] of Object.entries(%s))localStorage.setItem(k,v)</script>' % json.dumps(
    {'mx_hs_url': 'http://127.0.0.1:%d' % HS, 'mx_user_id': ME, 'mx_access_token': 't', 'mx_has_access_token': 'true', 'mx_device_id': 'DEV', 'mx_is_guest': 'false'})
class Quiet(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def log_message(self, *_): pass
    def handle_one_request(self):
        try: super().handle_one_request()
        except ConnectionError: self.close_connection = True
    def out(self, code, body, kind='application/json', more=()):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        for k, v in (('Content-Type', kind), ('Content-Length', str(len(body))), ('Access-Control-Allow-Origin', '*'), ('Access-Control-Allow-Headers', '*'), ('Access-Control-Allow-Methods', '*'), *more): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)
class Hs(Quiet):
    def do_OPTIONS(self): self.out(200, {})
    def go(self):
        size = int(self.headers.get('Content-Length') or 0); self.rfile.read(size)
        u = urllib.parse.urlparse(self.path); p = u.path; q = urllib.parse.parse_qs(u.query); calls.append((self.command, p))
        if p.startswith('/trial/') and (q.get('room') or [''])[0] in ROOMS:
            name = q['room'][0]
            if p == '/trial/leave': leave(name)
            else: message(name, int((q.get('n') or ['1'])[0]))
            return self.out(200, {})
        if p.endswith('/versions'): return self.out(200, {'versions': ['v1.1', 'v1.5', 'v1.11', 'v1.12'], 'unstable_features': {'org.matrix.msc4143': True}})
        if p.endswith('/account/whoami'): return self.out(200, {'user_id': ME, 'device_id': 'DEV'})
        if p.endswith('/login'): return self.out(200, {'flows': [{'type': 'm.login.password'}]})
        if p.endswith('/sync'):
            since = (q.get('since') or [''])[0]
            if not since: return self.out(200, FIRST)
            n = int(since[1:])
            with wake:
                wake.wait_for(lambda: len(pushes) >= n, 8)
                got = pushes[n - 1:]
            body = {'next_batch': 's%d' % (n + len(got)), 'device_one_time_keys_count': {'signed_curve25519': 50}, 'device_unused_fallback_key_types': ['signed_curve25519'], 'rooms': {'join': {}, 'leave': {}}}
            for one in got:
                for part in one: body['rooms'][part].update(one[part])
            return self.out(200, body)
        if p.endswith('/rtc/transports'): return self.out(200, {'rtc_transports': [{'type': 'livekit', 'livekit_service_url': 'http://127.0.0.1:%d/lk' % HS}]})
        if p.startswith('/.well-known/matrix/client'): return self.out(200, {'m.homeserver': {'base_url': 'http://127.0.0.1:%d' % HS}, 'org.matrix.msc4143.rtc_foci': [{'type': 'livekit', 'livekit_service_url': 'http://127.0.0.1:%d/lk' % HS}]})
        if '/filter' in p: return self.out(200, {'filter_id': 'f'})
        if p.endswith('/capabilities'): return self.out(200, {'capabilities': {'m.room_versions': {'default': '10', 'available': {'10': 'stable'}}}})
        if p.endswith('/pushrules/'): return self.out(200, {'global': {k: [] for k in ('override', 'content', 'room', 'sender', 'underride')}})
        if p.endswith('/keys/upload'): return self.out(200, {'one_time_key_counts': {'signed_curve25519': 50}})
        if p.endswith('/keys/query'): return self.out(200, {'device_keys': {}, 'failures': {}})
        if '/messages' in p: return self.out(200, {'chunk': [], 'start': 'p'})
        if '/profile/' in p: return self.out(200, {'displayname': 'Asha'})
        if '/members' in p: return self.out(200, {'chunk': []})
        if '/relations/' in p or '/threads' in p: return self.out(200, {'chunk': []})
        if '/account_data/' in p and self.command == 'GET': return self.out(404, {'errcode': 'M_NOT_FOUND', 'error': 'no'})
        if self.command in ('PUT', 'POST'): return self.out(200, {})
        return self.out(404, {'errcode': 'M_NOT_FOUND', 'error': 'no'})
    do_GET = do_POST = do_PUT = do_DELETE = go
class Web(Quiet):
    def do_GET(self):
        p = urllib.parse.urlparse(self.path).path
        if p.startswith('/config'):
            return self.out(200, dict(json.loads((MOD.parent / 'element-config.json').read_text('utf-8')), default_server_config={'m.homeserver': {'base_url': 'http://127.0.0.1:%d' % HS, 'server_name': S}},
                                      modules=['/modules/cloud-desk/index.js'], custom_translations_url=None, oidc_static_clients={}, sso_redirect_options={}))
        if p in ('/modules/cloud-desk/index.js', '/modules/cloud-desk/files.js'):
            return self.out(200, (MOD / p.rsplit('/', 1)[1]).read_text('utf-8').replace('https://erp.example.com', ORIGIN).encode(), 'text/javascript')
        if p.startswith('/widgets/element-call/'): return self.out(200, CALL, 'text/html')
        if p == '/seed': return self.out(200, SEED.encode(), 'text/html')
        f = EL / (p.strip('/') or 'index.html')
        if not f.is_file(): return self.out(404, b'', 'text/plain')
        kind = {'.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.wasm': 'application/wasm', '.json': 'application/json', '.svg': 'image/svg+xml'}.get(f.suffix, 'application/octet-stream')
        body = f.read_bytes()
        if f.name == 'index.html': body = re.sub(rb'<meta http-equiv="Content-Security-Policy".*?>', b'', body, flags=re.S)
        self.out(200, body, kind)
class Desk(Quiet):
    def do_GET(self):
        self.out(200, ('<body style="margin:0"><script>window.got=[];addEventListener("message",e=>{if(e.data&&e.data.source==="cloud-session")got.push(Object.assign({at:performance.now()},e.data))});'
                       'window.say=m=>f.contentWindow.postMessage(Object.assign({source:"cloud-desk"},m),"http://localhost:%d");</script>'
                       '<iframe id=f style="border:0;width:1200px;height:700px" src="http://localhost:%d/"></iframe>' % (WEB, WEB)).encode(), 'text/html')
for port, handler in ((WEB, Web), (HS, Hs)) if SERVE else ((DESK, Desk), (WEB, Web), (HS, Hs)):
    threading.Thread(target=http.server.ThreadingHTTPServer(('127.0.0.1', port), handler).serve_forever, daemon=True).start()
def push(**rooms):
    with wake: pushes.append(rooms); wake.notify_all()
def leave(name): push(leave={rid(name): {'timeline': {'events': [ev('m.room.member', {'membership': 'leave'}, ME)], 'limited': False}, 'state': {'events': []}}})
def rings(name):
    """Somebody starts a call in this room: the entry in the call, and the word that a call has started."""
    now = int(time.time() * 1000)
    entry = dict(ev('org.matrix.msc3401.call.member', {'application': 'm.call', 'call_id': '', 'scope': 'm.room', 'device_id': 'THEIRS', 'expires': 14400000, 'created_ts': now, 'm.call.intent': 'video',
                 'focus_active': {'type': 'livekit', 'focus_selection': 'oldest_membership'}, 'foci_preferred': [{'type': 'livekit', 'livekit_service_url': 'http://127.0.0.1:%d/lk' % HS, 'livekit_alias': rid(name)}]},
                 '_@erp:%s_THEIRS_m.call' % S), origin_server_ts=now)
    word = dict(ev('org.matrix.msc4075.rtc.notification', {'notification_type': 'notification', 'sender_ts': now, 'lifetime': 60000, 'm.call.intent': 'video', 'm.mentions': {'user_ids': [], 'room': True},
                'm.relates_to': {'rel_type': 'm.reference', 'event_id': entry['event_id']}}), origin_server_ts=now)
    push(join={rid(name): {'timeline': {'events': [entry, word], 'limited': False}}})
def message(name, n): push(join={rid(name): {'timeline': {'events': [ev('m.room.message', {'msgtype': 'm.text', 'body': 'x%d' % n})], 'limited': False}, 'unread_notifications': {'notification_count': n, 'highlight_count': 0}}})
if SERVE:
    print('serving for', ORIGIN, flush=True)
    while True: time.sleep(60)
from playwright.sync_api import sync_playwright

ok = []
def check(name, good, more=''): ok.append(bool(good)); print('ok  ' if good else 'FAIL', name, more if not good else '')
with sync_playwright() as pw:
    b = pw.chromium.launch(channel='chrome', headless=True)
    page = b.new_page(viewport={'width': 1200, 'height': 720})
    logs = []; page.on('console', lambda m: logs.append(m.text[:260])); errors = []; page.on('pageerror', lambda e: errors.append(str(e)[:200]))
    shot = lambda name: page.screenshot(path=str(OUT / (name + '.png'))) if OUT else None
    page.goto('http://localhost:%d/seed' % WEB)
    page.goto('http://localhost:%d/' % DESK)
    frame = lambda: next((f for f in page.frames if ':%d' % WEB in f.url), None)
    last = lambda: page.evaluate("[...got].reverse().find(m=>m.type==='tabs')||null")
    def wait(test, s=30):
        end = time.time() + s
        while time.time() < end:
            try:
                if test(): return True
            except Exception: pass
            page.wait_for_timeout(100)
        return False
    up = wait(lambda: page.evaluate("got.some(m=>m.type==='ready'&&m.signedIn===true)"), 60)
    check('Element is signed in and says ready', up, str(errors[:3]) + str(calls[-12:]))
    if not up: print('\n'.join(logs[-45:])); shot('fail'); sys.exit(1)
    frame().evaluate("window.__same='yes'")
    say = lambda **m: page.evaluate("m=>say(m)", m)
    # The Desk's text size and mode become Element's own. The size had stopped working unseen: Element had renamed its setting.
    size = lambda: frame().evaluate("getComputedStyle(document.documentElement).fontSize")
    for font, theme, wanted, dark in ((1.15, 'dark', '18px', True), (0.9, 'light', '14px', False), (1, 'light', '16px', False)):
        say(type='look', font=font, theme=theme)
        check('text size %s and %s' % (font, theme), wait(lambda: size() == wanted and frame().evaluate("document.body.className.includes('dark')") == dark, 8),
              (size(), frame().evaluate("document.body.className")))
    pane = lambda: frame().evaluate("[...document.querySelectorAll('#uf-chat-pane .uf-head .uf-name')].map(e=>e.textContent)")
    items = lambda: frame().evaluate("[...document.querySelectorAll('#uf-chat-pane ul:not([hidden]) .uf-room .uf-name')].map(e=>e.textContent)")
    title = lambda: frame().evaluate("(document.querySelector('.mx_RoomHeader_heading')||{}).textContent||''")
    say(type='tabs?'); wait(last)
    m = last(); check('the list', m['ready'] and sorted((p['name'], p['unread']) for p in m['projects']) == [('North', 2), ('Office', 0), ('South', 1)], m)
    check('rooms with their project', sorted(r['name'] for r in m['rooms'] if r['project'] == rid('north')) == ['North Plan', 'North site'], m)
    say(type='tab', round=1, kind='project', id=rid('north'))
    check('project North: its room opens', wait(lambda: title() == 'North site' or title() == 'North Plan'), title()); check('only North in the pane, and what belongs to no project', wait(lambda: pane() == ['North', 'Other rooms']), pane())
    check('both rooms below each other', sorted(items()) == ['North Plan', 'North site'], items())
    say(type='tab', round=2, kind='project', id=rid('north')); frame().evaluate("location.hash='#/room/'+encodeURIComponent('%s')" % rid('nplan')); wait(lambda: title() == 'North Plan')
    box = frame().locator('.mx_BasicMessageComposer_input'); box.click(); box.type('half a sentence')
    say(type='tab', round=3, kind='project', id=rid('south')); check('project South', wait(lambda: title() == 'South Plan' and pane() == ['South', 'Other rooms']), (title(), pane()))
    check('round and current told', wait(lambda: last()['round'] == 3 and last()['current'] == {'project': rid('south'), 'room': rid('splan')}), last())
    frame().locator('.mx_BasicMessageComposer_input').click(); check('no draft of the other room here', frame().locator('.mx_BasicMessageComposer_input').inner_text().strip() == '')
    say(type='tab', round=4, kind='project', id=rid('north')); check('back in North: the room left last', wait(lambda: title() == 'North Plan'), title())
    check('the draft is still there', wait(lambda: 'half a sentence' in frame().locator('.mx_BasicMessageComposer_input').inner_text(), 5), '')
    say(type='tab', round=5, kind='room', id=rid('acc')); check('one room: Accounts', wait(lambda: title() == 'Accounts'), title())
    check('no left pane', wait(lambda: not frame().locator('#uf-chat-pane').is_visible(), 5))
    wide = lambda: frame().evaluate("document.querySelector('.mx_RoomView').getBoundingClientRect().width")
    check('the room has the whole width', wait(lambda: wide() > 1150, 4), wide())
    shot('room')
    say(type='tab', round=6, kind='all', id=''); check('all: the pane is back with every project', wait(lambda: frame().locator('#uf-chat-pane').is_visible() and pane() == ['North', 'Office', 'South', 'Other rooms'], 5), pane())
    check('and the room is beside it again', wait(lambda: wide() < 1000, 4), wide())
    say(type='tab', round=7, kind='project', id=rid('nobody')); page.wait_for_timeout(1500); check('an unknown id changes nothing, and its round is told', last()['round'] == 7 and title() == 'Accounts', last())
    say(type='tab', round=2, kind='project', id=rid('south')); page.wait_for_timeout(500); check('an old round changes nothing', title() == 'Accounts')
    # The call window (owner, 31 December 2026) while a tab shows one other room: dark, then as narrow as a phone; Join opens the call's room.
    window = lambda: frame().evaluate('''() => { const box = document.querySelector('.mx_ToastContainer .mx_Toast_toast:has(.mx_IncomingCallToast_content)'); if (!box || !box.getClientRects().length) return null
      const at = box.getBoundingClientRect(), join = [...box.querySelectorAll('.mx_IncomingCallToast_buttons button')].pop(), r = join.getBoundingClientRect()
      return { words: box.innerText.replace(/\\s+/g, ' '), left: at.left, right: at.right, wide: innerWidth, back: getComputedStyle(box).backgroundColor, ink: getComputedStyle(box.querySelector('h2')).color,
        free: join.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)) } }''')
    light = lambda colour: sum(float(n) for n in re.findall(r'[\d.]+', colour)[:3]) / 3
    say(type='tab', round=8, kind='room', id=rid('acc')); wait(lambda: not frame().locator('#uf-chat-pane').is_visible(), 5)
    say(type='look', font=1, theme='dark', dark=True); rings('nplan')      # as the Desk says it: without its word 'dark' our colours stay the light ones
    told = lambda kind: page.evaluate("k=>got.filter(m=>m.type===k)", kind)
    check('the Desk is told of the call, with the room and its time', wait(lambda: len(told('call')) == 1, 15) and {k: told('call')[0][k] for k in ('room', 'name', 'direct', 'window')} == {'room': rid('nplan'), 'name': 'North Plan', 'direct': False, 'window': True} and 0 < told('call')[0]['left'] <= 60000, told('call'))
    check('a call in another room is seen in the tab of one room', wait(window, 15), frame().evaluate("mxToastStore.getToasts().map(t=>t.priority+' '+t.key)"))
    wait(lambda: frame().evaluate("document.body.className.includes('dark')"), 8); page.wait_for_timeout(500)
    here = window() or {}; print('     the window:', here); shot('call-window-dark')
    check('with its words, and Join within reach', 'Group call started' in here.get('words', '') and 'North Plan' in here['words'] and '@' not in here['words'] and here['free'], here)
    check('dark: light words on a dark window', here and light(here['back']) < 60 and light(here['ink']) > 180, here)
    page.evaluate("f.style.width='360px'"); page.wait_for_timeout(700); here = window() or {}; shot('call-window-narrow')
    check('narrow: the whole window is on the screen', here and here['wide'] == 360 and here['left'] >= 0 and here['right'] <= 360 and here['free'], here)
    page.evaluate("f.style.width='1200px'"); say(type='look', font=1, theme='light', dark=False); page.wait_for_timeout(500)
    say(type='call-join', id='$nobody'); page.wait_for_timeout(700)
    check('an unknown id does nothing', title() == 'Accounts' and bool(window()), title())
    say(type='tab', round=9, kind='room', id=rid('acc')); say(type='call-join', id=told('call')[0]['id'])      # the Desk names its tab in the same moment
    check("Join opens the call's room", wait(lambda: title() == 'North Plan', 8), title())
    check('the pane is back, and the Desk is told the room', wait(lambda: frame().locator('#uf-chat-pane').count() and last()['current'] == {'project': rid('north'), 'room': rid('nplan')}, 6), last())
    check('the Desk hears that nothing waits any more', wait(lambda: [m['id'] for m in told('call-end')] == [told('call')[0]['id']], 8), told('call-end'))
    check('the call opened there, and the window is gone', wait(lambda: any('element-call' in f.url for f in page.frames) and not window(), 10), window())
    there = next((f for f in page.frames if 'element-call' in f.url), None)
    if there: wait(lambda: there.evaluate('ticks') > 5, 10); there.evaluate("send('io.element.hangup',{});send('set_always_on_screen',{value:false});send('io.element.close',{})")
    check('that call is over', wait(lambda: not any('element-call' in f.url for f in page.frames), 8))
    # A call goes on when the tab changes.
    say(type='tab', round=20, kind='room', id=rid('acc')); wait(lambda: title() == 'Accounts')
    call = lambda: next((f for f in page.frames if 'element-call' in f.url), None)
    video = frame().locator('.mx_RoomHeader button:has(path[d^="M6 4h10a2"])').first      # the camera: 1.12.38 gives it no label
    video.click(timeout=8000)
    check('a call starts', wait(lambda: call().evaluate("ticks") > 5, 10)); born = call().evaluate("born"); shot('call')
    for n, (kind, name, there) in enumerate((('project', 'north', 'North'), ('room', 'splan', 'South Plan'), ('all', '', ''), ('project', 'north', 'North'))):
        ticks = call().evaluate("ticks")
        say(type='tab', round=21 + n, kind=kind, id=rid(name) if name else ''); wait(lambda: title().startswith(there), 5); page.wait_for_timeout(1200)
        check('the call goes on in ' + (there or 'all'), title().startswith(there) and call() and call().evaluate("born") == born and call().evaluate("ticks") > ticks + 8, title())
        if n == 0: shot('call-elsewhere')
    say(type='tab', round=29, kind='room', id=rid('acc')); wait(lambda: title() == 'Accounts'); page.wait_for_timeout(500)
    check('back in its room: the same call', call() and call().evaluate("born") == born)
    # Element folds the left pane when a call opens, in a tab or not; it is there again when the call is over.
    call().evaluate("send('io.element.hangup',{});send('set_always_on_screen',{value:false});send('io.element.close',{})")
    check('the call is over', wait(lambda: not call(), 5))
    say(type='tab', round=30, kind='project', id=rid('north'))
    check('after the call the left pane is there', wait(lambda: frame().evaluate("document.querySelector('#uf-chat-pane').getBoundingClientRect().width") > 150, 4))
    say(type='tab', round=31, kind='project', id=rid('north')); wait(lambda: pane() == ['North', 'Other rooms'])
    before = page.evaluate("got.filter(m=>m.type==='tabs').length")
    for n in range(3, 13):
        message('splan', n); page.wait_for_timeout(150)
    check('unread of another project arrives by itself', wait(lambda: next(p for p in last()['projects'] if p['name'] == 'South')['unread'] == 12, 6), last())
    at = page.evaluate("got.filter(m=>m.type==='tabs').map(m=>m.at)")[before:]; check('at most once a second', len(at) <= 5 and all(b - a > 900 for a, b in zip(at, at[1:])), at)
    leave('splan')
    check('a room that was left is gone from the list', wait(lambda: all(r['name'] != 'South Plan' for r in last()['rooms']), 6), last())
    leave('north')
    check('a project that was left is gone', wait(lambda: [p['name'] for p in last()['projects']] == ['Office', 'South'], 6), last())
    check('and the pane shows what there is', wait(lambda: pane()[:2] == ['Office', 'South'], 4), pane())
    check('the same page all the time, never loaded again', frame().evaluate("window.__same") == 'yes')
    check('one sign-in to the server only', sum(1 for c in calls if c[1].endswith('/whoami')) <= 2, sum(1 for c in calls if c[1].endswith('/whoami')))
    shot('all')
    print('page errors:', errors[:5]); b.close()
print(sum(ok), 'of', len(ok))
sys.exit(0 if all(ok) else 1)
