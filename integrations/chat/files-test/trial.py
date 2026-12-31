"""Files sent in Chat go to Drive (P181): our module's files.js in the real Element Web (register CHAT-18).

    python integrations/chat/files-test/trial.py <folder with Element's own files, /app of its image> [folder for pictures] [room version, 10 or 12]

.github/workflows/chat-files-real.yml runs it with the image we pin. Headless Chrome (Playwright) frames Element as the Desk does. The chat
server and the Desk's page are stand-ins with made-up names, on 127.0.0.1 only; tests/test_desk_chat_files.py tries the Desk's real page.
Not covered: our own chat server, Drive, and the thin client's or the Windows client's own handling of a saved file.
Written with AI assistance.
"""
import base64, hashlib, http.server, json, re, sys, threading, time, urllib.parse
from pathlib import Path
from playwright.sync_api import sync_playwright
EL, MOD = Path(sys.argv[1]), Path(__file__).resolve().parents[1] / 'web-module'
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else None
VERSION = sys.argv[3] if len(sys.argv) > 3 else '10'
DESK, WEB, HS = 8481, 8482, 8483
S, ME, BOT = 'chat.test', '@asha.k:chat.test', '@erp:chat.test'
T0 = 1766900000000
PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAoAAAAKCAIAAAACUFjqAAAAEklEQVR4nGNgYPiPB41KY0MAn4dj'
                       'nS0t3qMAAAAASUVORK5CYII=')
sent, uploads, pushes, refuse, made, direct, wake = [], [], [], [], [], [], threading.Condition()


def ev(kind, content, key=None, n=[0], sender=BOT):
    n[0] += 1
    out = {'type': kind, 'content': content, 'sender': sender, 'event_id': '$e%d' % n[0], 'origin_server_ts': T0 + n[0]}
    if key is not None: out['state_key'] = key
    return out
def rid(name):      # version 12 names a room by a hash alone, without the server's name
    if VERSION == '12': return '!' + base64.urlsafe_b64encode(hashlib.sha256(name.encode()).digest()).decode().rstrip('=')
    return '!%s:%s' % (name, S)
def message(link, name, size, kind, **more):
    return dict({'msgtype': 'm.text', 'body': '%s (%d)\nhttps://erp.test/file/%s\nThis link is valid for 30 days.' % (name, size, link),
                 'com.unformat.file_link': {'link': link, 'name': name, 'size': size, 'type': kind}}, **more)
def member(user, name): return ev('m.room.member', {'membership': 'join', 'displayname': name}, user)
def room(name, people, line):
    state = [ev('m.room.create', {'creator': ME, 'room_version': VERSION}, ''), *people,
             ev('m.room.power_levels', {'users_default': 0, 'events_default': 0, 'users': {} if VERSION == '12' else {BOT: 100}}, ''),
             ev('m.room.join_rules', {'join_rule': 'invite'}, ''), ev('m.room.name', {'name': name}, ''),
             ev('m.room.history_visibility', {'history_visibility': 'shared'}, '')]
    return {'state': {'events': state}, 'timeline': {'events': line, 'limited': False, 'prev_batch': 'p'}, 'ephemeral': {'events': []}, 'account_data': {'events': []},
            'unread_notifications': {'notification_count': 0, 'highlight_count': 0}, 'summary': {'m.joined_member_count': len(people), 'm.invited_member_count': 0}}
RAVI, NOOR = '@ravi.p:' + S, '@noor.s:' + S
joins = []
ROOMS = {'site': room('Site', [member(ME, 'Asha'), member(BOT, 'ERP'), member(RAVI, 'Ravi')],
                      [ev('m.room.message', {'msgtype': 'm.text', 'body': 'Hello'}), ev('m.room.message', message('FL-DOC1', 'plan.pdf', 2048, 'application/pdf'), sender=RAVI),
                       ev('m.room.message', message('FL-PIC1', 'gate.png', 900, 'image/png'), sender=RAVI),
                       ev('m.room.message', message('FL-NAME', 'invoice.exe', 7, 'text/plain'), sender=RAVI),
                       ev('m.room.message', message('FL-GONE', 'old.pdf', 5, 'application/pdf'), sender=RAVI),
                       ev('m.room.message', message('FL-SAME', 'gate again.png', 900, 'image/png'), sender=RAVI),
                       ev('m.room.message', message('FL-LATE', 'late.xlsx', 5, 'text/plain'), sender=RAVI)]),
         'two': room('Ravi', [member(ME, 'Asha'), member(RAVI, 'Ravi')], [ev('m.room.message', {'msgtype': 'm.text', 'body': 'Hi'}, sender=RAVI)]),
         'alone': room('Alone', [member(ME, 'Asha')], [ev('m.room.message', {'msgtype': 'm.text', 'body': 'Note'}, sender=ME)]),
         'far': room('Far', [member(ME, 'Asha'), member('@eva:else.test', 'Eva')], [ev('m.room.message', {'msgtype': 'm.text', 'body': 'Hi'})])}
FIRST = {'next_batch': 's1', 'rooms': {'join': {rid(k): v for k, v in ROOMS.items()}}, 'account_data': {'events': [{'type': 'm.push_rules', 'content': {'global': {}}}]},
         'device_one_time_keys_count': {'signed_curve25519': 50}, 'device_unused_fallback_key_types': ['signed_curve25519'], 'device_lists': {'changed': [], 'left': []}, 'to_device': {'events': []}, 'presence': {'events': []}}
SEED = '<p>Signed in<script>for(const [k,v] of Object.entries(%s))localStorage.setItem(k,v)</script>' % json.dumps(
    {'mx_hs_url': 'http://127.0.0.1:%d' % HS, 'mx_user_id': ME, 'mx_access_token': 't', 'mx_has_access_token': 'true', 'mx_device_id': 'DEV', 'mx_is_guest': 'false'})


class Quiet(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def log_message(self, *_): pass
    def handle_one_request(self):
        try: super().handle_one_request()
        except ConnectionError: self.close_connection = True
    def out(self, code, body, kind='application/json'):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        for k, v in (('Content-Type', kind), ('Content-Length', str(len(body))), ('Access-Control-Allow-Origin', '*'), ('Access-Control-Allow-Headers', '*'), ('Access-Control-Allow-Methods', '*')): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)


class Hs(Quiet):
    def do_OPTIONS(self): self.out(200, {})
    def go(self):
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        u = urllib.parse.urlparse(self.path); p = urllib.parse.unquote(u.path); q = urllib.parse.parse_qs(u.query)
        if '/media/' in p and p.endswith('/upload'):
            uploads.append(len(body)); return self.out(200, {'content_uri': 'mxc://%s/old%d' % (S, len(uploads))})
        if '/send/m.room.message/' in p:
            if refuse: refuse.pop(); return self.out(403, {'errcode': 'M_FORBIDDEN', 'error': 'refused once'})
            content = json.loads(body); room_id = p.split('/rooms/')[1].split('/')[0]
            one = ev('m.room.message', content, sender=ME); one['unsigned'] = {'transaction_id': p.rsplit('/', 1)[1]}
            with wake: sent.append((room_id, content)); pushes.append((room_id, one)); wake.notify_all()
            return self.out(200, {'event_id': one['event_id']})
        if p.endswith('/createRoom'):
            made.append(json.loads(body))
            ROOMS['new'] = room('New', [member(ME, 'Asha'), ev('m.room.member', {'membership': 'invite'}, made[0]['invite'][0], sender=ME)], [])
            with wake:
                pushes.extend((rid('new'), e) for e in ROOMS['new']['state']['events'])
                wake.notify_all()
            return self.out(200, {'room_id': rid('new')})
        if '/join/' in p or p.endswith('/join'):
            joins.append(p)
            ROOMS['asked'] = room('Noor', [member(NOOR, 'Noor'), member(ME, 'Asha')], [])
            with wake: pushes.extend((rid('asked'), e) for e in ROOMS['asked']['state']['events']); wake.notify_all()
            return self.out(200, {'room_id': rid('asked')})
        if self.command == 'PUT' and p.endswith('/account_data/m.direct'):
            with wake: direct.append(json.loads(body)); pushes.append((None, {'type': 'm.direct', 'content': direct[-1]})); wake.notify_all()
            return self.out(200, {})
        if p.endswith('/versions'): return self.out(200, {'versions': ['v1.1', 'v1.5', 'v1.11', 'v1.12'], 'unstable_features': {}})
        if p.endswith('/account/whoami'): return self.out(200, {'user_id': ME, 'device_id': 'DEV'})
        if p.endswith('/login'): return self.out(200, {'flows': [{'type': 'm.login.password'}]})
        if p.endswith('/sync'):
            since = (q.get('since') or [''])[0]
            if not since: return self.out(200, FIRST)
            n = int(since[1:])
            with wake:
                wake.wait_for(lambda: len(pushes) >= n, 8)
                got = pushes[n - 1:]
            joined = {}
            asks = {room_id: one for room_id, one in got if 'invite_state' in one}
            for room_id, one in [x for x in got if x[0] and 'invite_state' not in x[1]]: joined.setdefault(room_id, {'timeline': {'events': [], 'limited': False}})['timeline']['events'].append(one)
            return self.out(200, {'next_batch': 's%d' % (n + len(got)), 'device_one_time_keys_count': {'signed_curve25519': 50}, 'device_unused_fallback_key_types': ['signed_curve25519'], 'rooms': {'join': joined, 'invite': asks}, 'account_data': {'events': [one for room_id, one in got if not room_id]}})
        here = next((v for k, v in ROOMS.items() if rid(k) in p), None)
        if here and p.endswith('/members'): return self.out(200, {'chunk': [e for e in here['state']['events'] if e['type'] == 'm.room.member']})
        if here and '/state/m.room.member/' in p:
            one = next((e for e in here['state']['events'] if e.get('state_key') == p.rsplit('/', 1)[1]), None)
            return self.out(200, one['content']) if one else self.out(404, {'errcode': 'M_NOT_FOUND', 'error': 'no'})
        if p.endswith('/media/config'): return self.out(200, {'m.upload.size': 50 * 1048576})
        if '/filter' in p: return self.out(200, {'filter_id': 'f'})
        if p.endswith('/capabilities'): return self.out(200, {'capabilities': {'m.room_versions': {'default': VERSION, 'available': {VERSION: 'stable'}}}})
        if p.endswith('/pushrules/'): return self.out(200, {'global': {k: [] for k in ('override', 'content', 'room', 'sender', 'underride')}})
        if p.endswith('/keys/upload'): return self.out(200, {'one_time_key_counts': {'signed_curve25519': 50}})
        if p.endswith('/keys/query'): return self.out(200, {'device_keys': {}, 'failures': {}})
        if '/messages' in p: return self.out(200, {'chunk': [], 'start': 'p'})
        if '/profile/' in p: return self.out(200, {'displayname': 'Asha'})
        if '/relations/' in p or '/threads' in p: return self.out(200, {'chunk': []})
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
            return self.out(200, (MOD / p.rsplit('/', 1)[1]).read_text('utf-8').replace('https://erp.example.com', 'http://localhost:%d' % DESK).encode(), 'text/javascript')
        if p == '/seed': return self.out(200, SEED.encode(), 'text/html')
        f = EL / (p.strip('/') or 'index.html')
        if not f.is_file(): return self.out(404, b'', 'text/plain')
        kind = {'.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.wasm': 'application/wasm', '.json': 'application/json', '.svg': 'image/svg+xml'}.get(f.suffix, 'application/octet-stream')
        body = f.read_bytes()
        if f.name == 'index.html': body = re.sub(rb'<meta http-equiv="Content-Security-Policy".*?>', b'', body, flags=re.S)
        self.out(200, body, kind)


# The Desk's page: it keeps what Chat asked, and answers by the file's name.
DESK_PAGE = """<body style="margin:0"><script>
window.got=[];window.busy=1;window.late=1;
const CARDS={'FL-DOC1':['n1','plan.pdf',2048,'pdf',true],'FL-PIC1':['n2','gate.png',900,'picture',true],'FL-SAME':['n2','gate again.png',900,'picture',true],
 'FL-NAME':['n3','invoice.txt',7,'document',false],'FL-LATE':['n4','late.xlsx',5,'sheet',false]};
window.asked=[];window.stops=[];window.n=0;
const PIC=Uint8Array.from(atob('%s'),c=>c.charCodeAt(0));
const link=(id,d)=>({msgtype:'m.text',body:d.name+' (1 KB)\\nhttps://erp.test/file/'+id+'\\nThis link is valid for 30 days.','com.unformat.file_link':{link:id,name:d.name,size:d.file.size,type:d.file.type}});
const say=m=>f.contentWindow.postMessage(Object.assign({source:'cloud-desk'},m),'http://localhost:%d');
addEventListener('message',e=>{const d=e.data;if(!d||d.source!=='cloud-session')return;got.push(d.type);
 if(d.type==='chat-file-stop')return stops.push(d.id);if(d.type!=='chat-file')return;
 const back=x=>say(Object.assign({type:'chat-file',id:d.id},x));
 if(d.call==='send'){asked.push({call:'send',room:d.room,people:d.people,name:d.name,size:d.file.size,kind:d.file.type,request:d.request});
  back({loaded:1,total:4});
  if(/slow|silent/.test(d.name))return;
  if(/erp down/.test(d.name)||window.down)return back({code:'',said:''});
  if(/drive down/.test(d.name))return back({code:'drive_unavailable',said:'Drive cannot be reached now. Try again in a few minutes.'});
  if(window.left&&!d.people){window.left=0;return back({code:'room_unknown',said:'x'});}
  if(/virus/.test(d.name))return back({code:'infected',said:'Not agreed yet.'});
  if(/refused/.test(d.name))return back({code:'type_refused',said:'Files of this type are not sent in chat.'});
  return setTimeout(()=>back({message:link('FL-NEW'+(++n),d)}),50);}
 if(d.call==='cards'){asked.push({call:'cards',links:d.links});return back({cards:d.links.map(l=>{const id='chat:'+l,c=CARDS[l];
   if(l==='FL-DOC1'&&window.withdrawn)return {id,may_open:false,code:'link_revoked',message:'This link was withdrawn.',again:false};
   if(l==='FL-GONE')return {id,may_open:false,code:'file_gone',message:'The file is no longer in Drive.',again:false};
   if(l==='FL-LATE'&&window.late){window.late=0;return {id,may_open:false,code:'drive_unavailable',message:'Not now.',again:true};}
   return c?{id,may_open:true,file:c[0],name:c[1],size:c[2],kind:c[3],picture:c[4]}:{id,may_open:true,file:'x'+l,name:'new',size:70,kind:'picture',picture:!window.sensitive};})});}
 if(d.call==='picture'){asked.push({call:'picture',link:d.link});if(window.ended)return back({code:'link_revoked',said:'This link was withdrawn.',again:false});if(d.link==='FL-DOC1'&&window.busy){window.busy=0;return back({code:'busy',again:true,wait:1});}
  return back({file:new Blob([PIC],{type:'image/jpeg'})});}
 asked.push({call:'get',link:d.link});
 if(d.link==='FL-GONE')return back({code:'file_gone',said:'The file is no longer in Drive.'});
 back({file:new Blob([PIC],{type:'application/octet-stream'}),name:{'FL-DOC1':'plan.pdf','FL-NAME':'invoice.txt'}[d.link]||'x'});});
</script><iframe id=f allow="microphone" style="border:0;width:1200px;height:700px" src="http://localhost:%d/#/room/%s"></iframe>""" % (base64.b64encode(PNG).decode(), WEB, WEB, rid('site'))


class Desk(Quiet):
    def do_GET(self): self.out(200, DESK_PAGE.encode(), 'text/html')


for port, handler in ((DESK, Desk), (WEB, Web), (HS, Hs)):
    threading.Thread(target=http.server.ThreadingHTTPServer(('127.0.0.1', port), handler).serve_forever, daemon=True).start()
ok = []
def check(name, good, more=''): ok.append(bool(good)); print('ok  ' if good else 'FAIL', name, '' if good else more, flush=True); shot('fail%d' % len(ok)) if not good else None
shot = lambda name: None
with sync_playwright() as pw:
    b = pw.chromium.launch(channel='chrome', headless=True, args=['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'])
    page = b.new_page(viewport={'width': 1200, 'height': 720}, accept_downloads=True)
    if OUT: shot = lambda name: page.screenshot(path=str(OUT / (name + '.png')))
    errors, logs = [], []
    page.on('pageerror', lambda e: errors.append(str(e)[:300])); page.on('console', lambda m: logs.append(m.text[:200]))
    page.goto('http://localhost:%d/seed' % WEB)
    page.goto('http://localhost:%d/' % DESK)
    frame = lambda: next((f for f in page.frames if ':%d' % WEB in f.url), None)
    def wait(test, s=15):
        end = time.time() + s
        while time.time() < end:
            try:
                if test(): return True
            except Exception: pass
            page.wait_for_timeout(100)
        return False
    if not wait(lambda: 'ready' in page.evaluate('got') and frame().locator('.mx_BasicMessageComposer_input').is_visible(), 60):
        check('Element is there', False, str(errors[:3]) + '\n'.join(logs[-30:])); sys.exit(1)
    asked = lambda call: [a for a in page.evaluate('asked') if a['call'] == call]
    words = lambda: frame().locator('.mx_RoomView_MessageList, .mx_RoomView_messagePanel').first.inner_text()
    go = lambda name: (frame().evaluate("h=>{location.hash=h}", '#/room/' + rid(name)), wait(lambda: rid(name) in urllib.parse.unquote(frame().url) and frame().locator('.mx_BasicMessageComposer_input').is_visible()), page.wait_for_timeout(700))
    choose = lambda name, kind, body: (frame().locator('input[type=file]').first.set_input_files({'name': name, 'mimeType': kind, 'buffer': body}))
    def confirm(): frame().locator('.mx_Dialog [data-testid="dialog-primary-button"], .mx_Dialog .mx_Dialog_primary').first.click(timeout=8000)
    dialog = lambda: ' '.join(frame().locator('.mx_Dialog').all_inner_texts())
    closed = lambda: [page.keyboard.press('Escape') for _ in range(2)] and page.wait_for_timeout(300)

    # The Desk has not said that it can: everything as before.
    choose('before.txt', 'text/plain', b'x'); confirm()
    check('without the Desk Element sends as before', wait(lambda: len(uploads) == 1 and len(sent) == 1) and sent[0][1].get('msgtype') == 'm.file' and not asked('send'), (uploads, sent))
    page.evaluate("say({type:'files',on:true,most_mb:1})")

    # What the others sent.
    cards = lambda: frame().locator('.uf-file-message')
    check('the messages with a file are drawn as cards', wait(lambda: cards().count() == 6), cards().count())
    check('name and size, no address', 'plan.pdf' in words() and '2 KB' in words() and 'erp.test' not in words(), words()[-300:])
    one = lambda link: frame().locator('[data-file="%s"]' % link)
    def seen(link): one(link).scroll_into_view_if_needed(); page.wait_for_timeout(300)
    for link in ('FL-PIC1', 'FL-DOC1', 'FL-SAME'): seen(link); check(link + ' shows its small picture by itself', wait(lambda: one(link).locator('.uf-file-picture img').count() == 1), page.evaluate('asked'))
    drawn = sorted(a['link'] for a in asked('picture'))
    check('one picture for the same file, a busy server asked again', drawn in (['FL-DOC1', 'FL-DOC1', 'FL-PIC1'], ['FL-DOC1', 'FL-DOC1', 'FL-SAME']), drawn)
    check('the files were asked for together', sorted(asked('cards')[0]['links']) == ['FL-DOC1', 'FL-GONE', 'FL-LATE', 'FL-NAME', 'FL-PIC1', 'FL-SAME'], asked('cards'))
    check('the card has the ERP\'s name and an icon for its kind', 'invoice.txt' in one('FL-NAME').inner_text() and one('FL-NAME').get_attribute('data-kind') == 'document' and one('FL-NAME').locator('svg').count() == 1, one('FL-NAME').inner_text())
    check('a file one may not open says why, without a picture', 'The file is no longer in Drive.' in one('FL-GONE').inner_text() and one('FL-GONE').locator('img').count() == 0, one('FL-GONE').inner_text())
    check('not known yet is no refusal', 'Not now.' not in words() and one('FL-LATE').get_attribute('data-kind') == '', words()[-300:])
    check('and is asked again', wait(lambda: one('FL-LATE').get_attribute('data-kind') == 'sheet', 25) and asked('cards')[-1]['links'] == ['FL-LATE'], asked('cards'))
    check('nothing was opened for all this', not asked('get'), asked('get')); shot('cards')
    with page.expect_download(timeout=8000) as saved: frame().locator('[data-file="FL-DOC1"] button').click()
    check('a document is saved under its name', saved.value.suggested_filename == 'plan.pdf', saved.value.suggested_filename)
    with page.expect_download(timeout=8000) as saved: frame().locator('[data-file="FL-NAME"] button').click()
    check('under the ERP\'s name for it, not the message\'s', saved.value.suggested_filename == 'invoice.txt', saved.value.suggested_filename)
    frame().locator('[data-file="FL-PIC1"] button').click()
    check('a picture opens large', wait(lambda: frame().locator('.uf-file-view img').is_visible())); shot('picture')
    frame().locator('.uf-file-view').click(); check('and closes with a click', wait(lambda: frame().locator('.uf-file-view').count() == 0))
    frame().locator('[data-file="FL-GONE"] button').click()
    check('a refusal is said in the ERP\'s words', wait(lambda: 'The file is no longer in Drive.' in words()))

    # Sending: the paperclip, a paste, a drop.
    choose('gate 4.png', 'image/png', PNG); confirm()
    check('a picture goes to the Desk', wait(lambda: len(sent) == 2) and asked('send')[0]['name'] == 'gate 4.png' and asked('send')[0]['room'] == rid('site') and asked('send')[0]['people'] == '', (asked('send'), sent[1:]))
    check('its message is the ERP\'s', sent[1][1].get('com.unformat.file_link', {}).get('link') == 'FL-NEW1' and sent[1][1]['msgtype'] == 'm.text' and 'url' not in sent[1][1] and 'info' not in sent[1][1], sent[1])
    check('the sender sees it at once', wait(lambda: frame().locator('[data-file="FL-NEW1"] img').count() == 1) and not [a for a in asked('get') + asked('picture') if a['link'] == 'FL-NEW1'], asked('get'))
    drop = """([type,where])=>{const d=new DataTransfer();d.items.add(new File([new Uint8Array(30)],type+'.txt',{type:'text/plain'}));const at=document.querySelector(where);
      at.dispatchEvent(type==='paste'?new ClipboardEvent('paste',{clipboardData:d,bubbles:true,cancelable:true}):new DragEvent('drop',{dataTransfer:d,bubbles:true,cancelable:true}));}"""
    frame().locator('.mx_BasicMessageComposer_input').click()
    frame().evaluate(drop, ['paste', '.mx_BasicMessageComposer_input']); confirm()
    check('a pasted file', wait(lambda: len(sent) == 3) and asked('send')[-1]['name'] == 'paste.txt', asked('send'))
    frame().evaluate(drop, ['drop', '.mx_RoomView_messagePanel, .mx_RoomView_timeline']); confirm()
    check('a dropped file', wait(lambda: len(sent) == 4) and asked('send')[-1]['name'] == 'drop.txt', asked('send'))
    check('each with its own request', len({a['request'] for a in asked('send')}) == 3)

    # Not sent: cancelled, too large, refused.
    choose('slow.txt', 'text/plain', b'x'); confirm()
    check('Element\'s own progress bar', wait(lambda: frame().locator('.mx_UploadBar').is_visible())); shot('progress')
    frame().locator('.mx_UploadBar button, .mx_UploadBar [role=button]').first.click()
    check('Cancel ends it at the Desk too', wait(lambda: len(page.evaluate('stops')) == 1) and wait(lambda: not frame().locator('.mx_UploadBar').is_visible()) and len(sent) == 4)
    count = len(asked('send'))
    choose('large.bin', 'application/octet-stream', bytes(1048577)); confirm()
    check('too large: the agreed sentence, nothing sent', wait(lambda: 'larger than 1 MB' in frame().locator('.uf-file-say').inner_text()) and len(asked('send')) == count, dialog()); shot('too-large')
    frame().locator('.uf-file-say button').click(); check('no second window', dialog() == '', dialog())
    choose('refused.exe', 'application/octet-stream', b'x'); confirm()
    check('a refused type: the ERP\'s sentence', wait(lambda: 'Files of this type' in frame().locator('.uf-file-say').inner_text())); frame().locator('.uf-file-say button').click()
    choose('virus.txt', 'text/plain', b'x'); confirm()
    check('a refusal without an agreed sentence: Element\'s own window', wait(lambda: 'virus.txt' in dialog()) and 'Not agreed' not in dialog(), dialog()); shot('failed'); closed()
    for down in ('erp down.txt', 'drive down.txt'):
        choose(down, 'text/plain', b'x'); confirm()
        check(down + ': Element\'s own window', wait(lambda: down in dialog()) and not frame().locator('.mx_UploadBar').is_visible(), dialog()); closed()
    choose('silent.txt', 'text/plain', b'x'); confirm(); began = time.time()
    check('no answer at all: it ends by itself', wait(lambda: 'silent.txt' in dialog(), 150) and time.time() - began > 100 and len(page.evaluate('stops')) == 2, (time.time() - began, dialog())); closed()
    check('none of them was sent', len(sent) == 4, sent[4:])

    # Opened again: asked again. The business system no longer gives a picture: the icon, also for the sender's own.
    page.evaluate('window.sensitive=1'); before = len(asked('cards')); go('two'); go('site')
    check('a chat opened again asks again', wait(lambda: len(asked('cards')) > before and 'FL-NEW1' in sum((a['links'] for a in asked('cards')[before:]), [])), asked('cards')[before:])
    check('without a picture now: the icon', wait(lambda: one('FL-NEW1').locator('svg').count() == 1 and one('FL-NEW1').locator('img').count() == 0), ''); page.evaluate('window.sensitive=0')

    page.evaluate('window.withdrawn=1'); go('two'); go('site')
    check('a right that ended leaves no picture', wait(lambda: 'withdrawn' in one('FL-DOC1').inner_text() and one('FL-DOC1').locator('img').count() == 0), one('FL-DOC1').inner_text())
    page.evaluate('window.withdrawn=0;window.ended=1'); before = len(asked('picture')); go('two'); go('site'); seen('FL-DOC1')
    check('nor in memory: it is asked for again, and refused', wait(lambda: 'withdrawn' in one('FL-DOC1').inner_text()) and one('FL-DOC1').locator('img').count() == 0 and 'FL-DOC1' in [a['link'] for a in asked('picture')[before:]], asked('picture')[before:])
    page.evaluate('window.ended=0')

    # A reply keeps its relation.
    tile = frame().locator('.mx_EventTile', has=frame().locator('[data-file="FL-DOC1"]')).first
    tile.hover(); frame().locator('.mx_MessageActionBar [aria-label="Reply"]').first.click(timeout=8000)
    check('the reply\'s line has no address', wait(lambda: frame().locator('.mx_ReplyPreview').is_visible()) and 'erp.test' not in frame().locator('.mx_ReplyPreview').inner_text(), '')
    choose('answer.txt', 'text/plain', b'x'); confirm()
    check('a file as a reply', wait(lambda: len(sent) == 5) and bool(sent[4][1].get('m.relates_to', {}).get('m.in_reply_to')) and 'com.unformat.file_link' in sent[4][1], sent[4:])
    tile.locator('.uf-file').click(button='right')
    check('the message\'s menu', wait(lambda: frame().locator('.mx_MessageContextMenu').is_visible()))
    check('has no "View source" on a file', wait(lambda: not frame().locator('.mx_MessageContextMenu [aria-label="View source"]').is_visible()), ''); closed()

    # The business system has left this room: the file goes to the people in it.
    gone = ev('m.room.member', {'membership': 'leave'}, BOT)
    ROOMS['site']['state']['events'] = [gone if e.get('state_key') == BOT else e for e in ROOMS['site']['state']['events']]
    with wake: pushes.append((rid('site'), gone)); wake.notify_all()
    page.wait_for_timeout(1000); page.evaluate('window.left=1'); choose('left.txt', 'text/plain', b'x'); confirm()
    check('a room the ERP has left: its people are named', wait(lambda: len(sent) == 6) and [a['people'] for a in asked('send')[-2:]] == ['', '["ravi.p"]'], asked('send')[-2:])

    # Chats without the business system.
    go('two'); choose('for ravi.txt', 'text/plain', b'x'); confirm()
    check('a chat of two names the other one', wait(lambda: len(sent) == 7) and asked('send')[-1]['people'] == '["ravi.p"]' and sent[6][0] == rid('two'), (asked('send')[-1:], sent[6:]))
    go('alone'); choose('mine.txt', 'text/plain', b'x'); confirm()
    check('alone in a chat: nobody is named', wait(lambda: len(sent) == 8) and asked('send')[-1]['people'] == '[]', asked('send')[-1:])
    go('far'); before = len(uploads); choose('far.txt', 'text/plain', b'x'); confirm()
    check('with somebody of another server: as before', wait(lambda: len(uploads) == before + 1 and len(sent) == 9) and sent[8][1]['msgtype'] == 'm.file', sent[8:])

    # A voice message.
    go('site'); page.keyboard.press('Escape')
    record = frame().locator('.mx_MessageComposer_voiceMessage, [aria-label="Voice Message"]')
    if not record.first.is_visible():
        frame().locator('.mx_MessageComposer_buttonMenu, [aria-label="More options"]').last.click(timeout=8000); page.wait_for_timeout(300)
    record.first.click(timeout=8000); page.wait_for_timeout(2500); shot('voice')
    post = frame().locator('.mx_MessageComposer_sendMessage, [aria-label="Send voice message"]').first
    page.evaluate('window.down=1'); tries = len(asked('send')); post.click(timeout=8000); wait(lambda: len(asked('send')) > tries); page.wait_for_timeout(800); shot('voice-failed')
    check('a voice message that failed is still there', len(sent) == 9 and frame().locator('.mx_VoiceMessagePrimaryContainer, .mx_VoiceRecordComposerTile_delete').first.is_visible())
    page.evaluate('window.down=0'); post.click(timeout=8000)
    good = wait(lambda: len(sent) == 10, 20)
    check('a voice message goes to Drive', good and sent[9][1].get('com.unformat.voice', {}).get('duration', 0) > 500 and 'url' not in sent[9][1] and asked('send')[-1]['name'].startswith('Voice message'), (sent[9:], asked('send')[-1:], logs[-8:]))
    if good:
        frame().locator('[data-file="%s"] button' % sent[9][1]['com.unformat.file_link']['link']).click()
        check('and is heard here', wait(lambda: frame().locator('.uf-file-message audio').count() == 1))
    other = frame().evaluate("""async room=>{const c=window.mxMatrixClientPeg.get(),up=await c.uploadContent(new Blob(['x'],{type:'audio/ogg'}));
      try{await c.sendMessage(room,{msgtype:'m.audio',body:'x',url:up.content_uri});return 'sent';}catch(e){return e.message;}}""", rid('two'))
    check('a voice message for another chat is not posted', other == 'another chat' and len(sent) == 10, (other, sent[10:]))
    refuse.append(1)
    tries = frame().evaluate("""async room=>{const c=window.mxMatrixClientPeg.get(),up=await c.uploadContent(new Blob(['x'],{type:'audio/ogg'})),out=[];
      const press=()=>c.sendMessage(room,{msgtype:'m.audio',body:'x',url:up.content_uri}).then(()=>'sent',e=>e.message);
      const unsent=()=>c.getRoom(room).getPendingEvents().filter(e=>e.status==='not_sent');
      out.push(await press());for(const e of unsent())c.cancelPendingEvent(e);       // the person deletes the unsent line; Element blocks later ones until then
      out.push(...await Promise.all([press(),press()]));out.push(await press());return out;}""", rid('site'))
    check('refused once, a second press posts it, once', 'refused once' in tries[0] and tries[1:3] == ['sent', 'sent'] and len(sent) == 11 and 'com.unformat.file_link' in sent[10][1], (tries, sent[10:]))
    check('a press after that posts nothing', tries[3] == 'already sent' and not refuse, tries)
    refuse.append(1)
    again = frame().evaluate("""async room=>{const c=window.mxMatrixClientPeg.get(),up=await c.uploadContent(new Blob(['x'],{type:'audio/ogg'}));
      const first=await c.sendMessage(room,{msgtype:'m.audio',body:'x',url:up.content_uri}).then(()=>'sent',e=>e.message),r=c.getRoom(room);
      for(const e of r.getPendingEvents().filter(e=>e.status==='not_sent'))await c.resendEvent(e,r);return first;}""", rid('site'))
    check('Element\'s own Retry posts the file too', 'refused once' in again and len(sent) == 12 and 'com.unformat.file_link' in sent[11][1], (again, sent[11:]))
    check('the stand-in address was never sent', 'in-drive' not in json.dumps(sent))
    check('the chat server got only the two files of before', len(uploads) == 2, uploads)
    check('no address anywhere on the page', 'erp.test' not in frame().evaluate('document.body.innerText'))

    # P17: a mail to a colleague that goes to Chat instead: its text stands in the right message field, and nothing is sent.
    with wake: pushes.append((None, {'type': 'm.direct', 'content': {RAVI: [rid('two')]}})); wake.notify_all()
    go('site'); page.wait_for_timeout(500); before = len(sent)
    write = lambda name, text, files=False: page.evaluate('m=>say(m)', {'type': 'write', 'name': name, 'text': text, 'files': files})
    field = lambda: frame().locator('.mx_MessageComposer .mx_BasicMessageComposer_input').first.inner_text()
    line = lambda: ' '.join(frame().locator('#uf-chat-letter').all_inner_texts())
    write('ravi.p', 'Offer\n\nHello Ravi', True)
    check('a letter to one person: the chat with them, its text not sent', wait(lambda: rid('two') in urllib.parse.unquote(frame().url) and 'Offer' in field() and 'Hello Ravi' in field()) and len(sent) == before, (frame().url, field()))
    check('its files are in Mail', 'Drafts' in line(), line()); shot('letter'); frame().locator('#uf-chat-letter button').click()
    go('site'); check('nothing in the other chat', 'Hello Ravi' not in field(), field())
    write('', 'To several'); check('for several people the person picks the chat', wait(lambda: 'Choose a chat' in line()) and 'To several' not in field(), line())
    go('alone'); check('and the text comes along', wait(lambda: 'To several' in field()) and line() == '', (field(), line()))
    go('site'); write('', 'Again'); wait(lambda: 'Choose a chat' in line()); frame().locator('#uf-chat-letter button', has_text='This chat').click()
    check('also into the chat that is open', wait(lambda: 'Again' in field()), field())
    write('', 'Never'); wait(lambda: 'Choose a chat' in line()); frame().locator('#uf-chat-letter button', has_text='Cancel').click(); go('far')
    check('Cancel leaves it in Mail', line() == '' and 'Never' not in field(), (line(), field()))
    write('eva.n', 'Hello Eva')
    check('nobody has written to them yet: the chat is made', wait(lambda: len(made) == 1 and 'Hello Eva' in field() and rid('new') in urllib.parse.unquote(frame().url), 25), (made, frame().url, line()))
    check('with one person, noted as a chat of two', made and made[0]['invite'] == ['@eva.n:' + S] and direct and direct[-1].get('@eva.n:' + S) == [rid('new')] and direct[-1].get(RAVI) == [rid('two')], (made, direct))
    with wake:
        pushes.append((rid('asked'), {'invite_state': {'events': [ev('m.room.create', {'creator': NOOR, 'room_version': VERSION}, '', sender=NOOR), member(NOOR, 'Noor'),
                                                                  ev('m.room.member', {'membership': 'invite', 'is_direct': True, 'displayname': 'Asha'}, ME, sender=NOOR)]}})); wake.notify_all()
    page.wait_for_timeout(1500); write('noor.s', 'Hello Noor')
    check('they have asked for a chat already: that one is joined, no second one', wait(lambda: 'Hello Noor' in field() and rid('asked') in urllib.parse.unquote(frame().url), 25)
          and len(made) == 1 and len(joins) == 1 and direct[-1].get(NOOR) == [rid('asked')], (made, joins, direct[-1:], frame().url, line()))
    check('nothing of it was sent', len(sent) == before, sent[before:])
    check('no error of a page', not errors, errors[:5])
    shot('end'); b.close()
print(sum(ok), 'of', len(ok))
sys.exit(0 if all(ok) else 1)
