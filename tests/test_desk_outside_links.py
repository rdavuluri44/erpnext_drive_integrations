"""A link to another website, clicked in Mail, Chat, Drive or the editor on a thin client (owner, 27 December 2026; P198, P374).

The thin client refuses the page and tells the Desk so without an address. The application's page tells the Desk the host at the
click; only the two together ask for the site. Here the real overlay code runs in the real Desk page, headless: Mail's guard (its types
taken off by Node), Chat's module, Drive's script and the editor's start page. Stand-ins: the webmail's list of handlers for outside links
and its frame for a mail's text (as its own code has them at the pinned version), Element, Drive's own app, ONLYOFFICE, the
thin client's "refused". Written with AI assistance.
"""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc

ROOT = Path(__file__).resolve().parents[1]
FILES = {'mail': 'integrations/mail/overlay/components/cloud-session-guard.tsx', 'chat': 'integrations/chat/web-module/index.js',
         'drive': 'integrations/drive/workspace.js', 'office': 'integrations/onlyoffice/editor-wopi.ejs'}
TEXT = {name: (ROOT / path).read_text(encoding='utf-8') for name, path in FILES.items()}
LONG = 'https://user:pw@tender.example.org/private/path?token=secret#part'
LINKS = ('<a id="out" target="_blank" href="%s">x</a><a id="own" target="_blank" href="/f/1">x</a><a id="mailto" href="mailto:a@example.org">x</a>'
         '<a id="taken" href="https://taken.example.org/">x</a>' % LONG)
# The mail link is stopped before the browser hands it to the computer's own mail program (Windows could open a window for it on a
# developer's desktop). The page's code must not take that for a click kept by the page: for it the click looks untouched.
TAKEN = ("document.getElementById('taken').addEventListener('click',e=>e.preventDefault());"
         "document.getElementById('mailto').addEventListener('click',e=>{e.preventDefault();window.KEPT=e.defaultPrevented;"
         "Object.defineProperty(e,'defaultPrevented',{value:false});});")
STUBS = {
    'react': 'export const useEffect=f=>{(window.EFFECTS=window.EFFECTS||[]).push(f());};',
    '@/stores/auth-store': 'const s={isAuthenticated:false,client:null};export const useAuthStore={getState:()=>s,subscribe:()=>()=>{}};',
    '@/stores/account-store': 'export const useAccountStore={getState:()=>({accounts:[]})};',
    '@/stores/theme-store': "const s={theme:'light',setTheme(){}};export const useThemeStore={getState:()=>s};",
    '@/lib/cloud-session': "export const DESK='https://erp.example.com',logoutEpoch=()=>'',markRemoteCleanup=()=>{},keepDrafts=async()=>{},accountForDesk=()=>'';",
    '@/lib/desk-colours': 'export const applyDeskColour=()=>{};',
    '@/lib/plugin-hooks': """let all=[];export const uiHooks={onBeforeExternalLink:{register(id,f,order=100){const x={id,f,order};all=[...all,x].sort((a,b)=>a.order-b.order);
return{dispose(){all=all.filter(y=>y!==x);}};}}};window.HOOKS=()=>all.map(x=>x.id);
window.openLink=async href=>{href=new URL(href).href;for(const x of all)if(await x.f({href,target:'_blank',emailId:'e1'})===false)return;window.open(href,'_blank','noopener,noreferrer');};"""}
# The webmail's frame for a mail's text: no scripts in it; the page around hears the click, keeps it and opens the link itself.
MAIL_PAGE = """<!doctype html><title>mail</title><script type="importmap">%s</script>%s<div id="more"></div>
<iframe name="mailtext" sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox" srcdoc='<a id="out" target="_blank" href="%s">x</a>'></iframe>
<script type="module">import{CloudSessionGuard}from'/guard.js';CloudSessionGuard();const f=document.querySelector('iframe'),wire=()=>f.contentDocument.addEventListener('click',e=>{
const a=e.target.closest('a[href]');if(!a)return;e.preventDefault();e.stopPropagation();openLink(a.getAttribute('href'));},true);wire();f.addEventListener('load',wire);window.READY=1;</script><script>%s</script>"""
CHAT_PAGE = '<!doctype html><title>chat</title>' + LINKS + "<script>" + TAKEN + "</script><script type=\"module\">import C from'/module.js';await new C({}).load();window.READY=1;</script>"
DRIVE_PAGE = ('<!doctype html><title>drive</title><body>' + LINKS + '<iframe name="editor" src="https://office.example.com/start"></iframe><script>' + TAKEN
              + '</script><script src="/workspace.js"></script><script>window.READY=1;</script></body>')
EDITOR = TEXT['office'][TEXT['office'].index('/* DESK-KEYS-BEGIN */'):TEXT['office'].index('/* A cell being typed in is no change yet')]
START_PAGE = '<!doctype html><title>start</title><iframe name="frameEditor" src="/frame"></iframe><script>' + EDITOR + ';cloudFileTabKeys();window.READY=1;</script>'
FRAME_PAGE = ('<!doctype html><title>editor</title><button id="link">x</button><script>window.OPENED=[];document.getElementById("link").onclick=()=>OPENED.push(!!window.open(%s,"_blank"));</script>'
              % json.dumps(LONG))


def block(text):
    """The common function without its types and its indent."""
    text = text[text.index('/* DESK-LINKS-BEGIN */'):text.index('/* DESK-LINKS-END */')]
    for typed, plain in (('(w: Window, on: () => boolean, tell: (host: string) => void): (u: string) => void ', '(w,on,tell)'), ('(u: string)=>', 'u=>'),
                         ("'auxclick'] as const)", "'auxclick'])"), ('(e.target as Element)', 'e.target')):
        text = text.replace(typed, plain)
    return re.sub(r'\s+', ' ', text)


def node_24():
    node = shutil.which('node')
    return bool(node) and int(subprocess.run([node, '-p', 'process.versions.node.split(".")[0]'], capture_output=True, text=True).stdout or 0) >= 24


def without_types(text):
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, 'a.ts').write_text(text, encoding='utf-8')
        code = "console.log(require('module').stripTypeScriptTypes(require('fs').readFileSync(process.argv[1],'utf8')))"
        done = subprocess.run(['node', '-e', code, str(Path(folder, 'a.ts'))], capture_output=True, encoding='utf-8', timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr[-800:])
    return done.stdout


class Text(unittest.TestCase):
    def test_the_same_function_everywhere(self):
        self.assertEqual({block(text) for text in TEXT.values()}, {block(TEXT['drive'])})

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_only_the_host_leaves(self):
        out = wc.node(block(TEXT['chat']) + r"""
let on=false;const got=[],w={navigator:{userActivation:{isActive:true}},location:{href:'https://mail.example.com/a',host:'mail.example.com'},addEventListener(){}},say=deskLinks(w,()=>on,h=>got.push(h));
say('https://off.example.org/');on=true;for(const u of%s)say(u);
for(const n of[{userActivation:{isActive:false}},{}]){w.navigator=n;say('https://program.example.org/');}console.log(JSON.stringify(got));""" % json.dumps([
            LONG, 'HTTP://Tax.Example.NET:8443/x', '//cdn.example.net/x', 'https://mail.example.com/own', '/own', '#x', '', 'mailto:a@b.example', 'javascript:alert(1)',
            'data:text/html,x', 'blob:https://mail.example.com/1', 'tel:12', 'https://', 'not an address', 'undefined']))
        self.assertEqual(out, ['tender.example.org', 'tax.example.net', 'cdn.example.net'])


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
    HEAR = "window.HEARD=[];addEventListener('message',e=>{if(e.data&&e.data.type==='outside-link')HEARD.push([e.origin,e.data]);});"

    def open(self, app, frame='', query='?thinclient=1', client=False):
        """The Desk with this application in front, its page the real overlay; answers the page and the frame."""
        self.answer_later = []
        self.answers('web_sites_api.ask', lambda b: {'ok': False, 'error': 'no_reason'})
        page = self.base(client=client, query=query, first="if(window.top===window){%s}" % self.HEAR + ('' if client else shared.THIN_WEB))
        files = {'/guard.js': lambda: without_types(TEXT['mail']), '/module.js': lambda: TEXT['chat'], '/files.js': lambda: (ROOT / 'integrations/chat/web-module/files.js').read_text(encoding='utf-8'), '/workspace.js': lambda: TEXT['drive']}
        files.update({'/stub/%d.js' % n: lambda text=text: text for n, text in enumerate(STUBS.values())})
        pages = {'mail': MAIL_PAGE % (json.dumps({'imports': {name: '/stub/%d.js' % n for n, name in enumerate(STUBS)}}), LINKS, LONG, TAKEN),
                 'chat': CHAT_PAGE, 'drive': DRIVE_PAGE, 'office': START_PAGE}

        def serve(route):
            path, kind = '/' + route.request.url.split('/', 3)[3].split('?')[0], route.request.url.split('/')[2].split('.')[0]
            if path == '/held':
                return self.answer_later.append(route)
            if path in files:
                return route.fulfill(status=200, content_type='text/javascript; charset=utf-8', body=files[path]())
            route.fulfill(status=200, content_type='text/html; charset=utf-8', body=FRAME_PAGE if path == '/frame' else pages[kind])
        page.route(re.compile(r'^https://(mail|chat|drive|office)\.example\.com/'), serve)
        page.evaluate("id=>{location.hash='#'+id;}", app)
        page.evaluate("id=>{const f=document.querySelector('iframe[name=place-holder-'+id+']');f.src=f.src;}", app)
        host = 'https://' + ('office' if frame == 'frameEditor' else app) + '.example.com'
        found = None
        for _ in range(60):
            self.run_on(page, 1000)
            found = next((f for f in page.frames if f.name == (frame or 'place-holder-' + app) and (frame == 'mailtext' or f.url.startswith(host))), None)
            top = next((f for f in page.frames if f.name == 'place-holder-' + app), None)
            if found and top and top.evaluate('window.READY===1'):
                break
        self.assertTrue(found, [(f.name, f.url) for f in page.frames])
        self.run_on(page, 6000)
        return page, found

    def heard(self, page):
        self.run_on(page, 1000)
        return page.evaluate('HEARD.splice(0)')

    def by_itself(self, page, frame, code):
        """A program of the page does this without the person: the browser forgets the last click after five seconds. It waits for an
        answer from its server, as whatever a test calls in a page, its clock too, counts as a click."""
        frame.evaluate("()=>{fetch('/held').then(()=>{window.ACTIVE=navigator.userActivation.isActive;%s;window.DONE=1;});}" % code)
        page.wait_for_timeout(5500)
        self.answer_later.pop().fulfill(status=200, body='')
        page.wait_for_timeout(300)
        self.assertEqual(frame.evaluate('[ACTIVE,DONE]'), [False, 1])

    def refused(self, page):
        """The thin client's words a moment after the click."""
        page.evaluate("postMessage({source:'thinclient',type:'blocked'},location.origin)")
        self.run_on(page, 2000)

    def asks_for(self, page, host='tender.example.org'):
        self.assertFalse(page.locator('#ph-web-ask').is_visible(), 'the click alone asks nothing')
        self.refused(page)
        self.assertTrue(page.locator('#ph-web-ask').is_visible())
        self.assertEqual(self.called('ask'), [{'host': host, 'client': 'thin', 'reason': ''}])
        self.assertNotIn(host, page.locator('#ph-web-ask').inner_text(), 'shown nowhere before the person asks')

    def links(self, page, frame, origin):
        """Every kind of link on the application's own page."""
        for link in ('own', 'mailto', 'taken'):
            frame.click('#' + link)
        self.assertEqual(self.heard(page), [])
        self.assertIs(frame.evaluate('window.KEPT'), True, 'the mail link never leaves the browser')
        self.by_itself(page, frame, "document.getElementById('out').click();document.getElementById('out').dispatchEvent(new MouseEvent('click',{bubbles:true}))")
        self.assertEqual(self.heard(page), [], 'no person made this click')
        frame.click('#out')
        self.assertEqual(self.heard(page), [[origin, {'source': 'cloud-session', 'type': 'outside-link', 'host': 'tender.example.org'}]])
        frame.click('#out', button='middle')
        self.assertEqual([d['host'] for _, d in self.heard(page)], ['tender.example.org'])

    @unittest.skipUnless(node_24(), 'Node.js 24 takes the types off')
    def test_mail_its_page_and_a_mails_own_text(self):
        page, frame = self.open('mail')
        self.assertEqual(frame.evaluate('HOOKS()'), ['cloud-outside-link'])
        self.links(page, frame, 'https://mail.example.com')
        body = next(f for f in page.frames if f.name == 'mailtext')
        body.click('#out')
        self.assertEqual(self.heard(page), [['https://mail.example.com', {'source': 'cloud-session', 'type': 'outside-link', 'host': 'tender.example.org'}]])
        self.asks_for(page)

    @unittest.skipUnless(node_24(), 'Node.js 24 takes the types off')
    def test_a_file_link_that_became_a_request_is_not_told(self):
        page, frame = self.open('mail')
        frame.evaluate("import('@/lib/plugin-hooks').then(m=>{m.uiHooks.onBeforeExternalLink.register('cloud-file-request',async()=>false);})")
        next(f for f in page.frames if f.name == 'mailtext').click('#out')
        self.assertEqual(self.heard(page), [])

    def test_chat(self):
        page, frame = self.open('chat')
        self.links(page, frame, 'https://chat.example.com')
        self.asks_for(page)

    def test_drive(self):
        page, frame = self.open('drive')
        self.links(page, frame, 'https://drive.example.com')
        frame.evaluate("u=>{document.body.addEventListener('keydown',()=>window.open(u));}", LONG)
        frame.press('body', 'a')
        self.assertEqual([d['host'] for _, d in self.heard(page)], ['tender.example.org'])
        self.by_itself(page, frame, 'window.open("https://program.example.org/")')
        self.assertEqual(self.heard(page), [], 'a program without the person')
        frame.click('#out')
        self.heard(page)
        self.asks_for(page)

    def test_the_editor_in_drive(self):
        page, frame = self.open('drive', 'frameEditor')
        frame.click('#link')
        self.assertEqual(self.heard(page), [['https://drive.example.com', {'source': 'cloud-session', 'type': 'outside-link', 'host': 'tender.example.org'}]])
        self.assertEqual(frame.evaluate('OPENED'), [True], 'it opens as before')
        self.by_itself(page, frame, "document.getElementById('link').click()")
        self.assertEqual((self.heard(page), len(frame.evaluate('OPENED'))), ([], 2), 'a document that opens a link by itself')
        frame.click('#link')
        self.heard(page)
        self.asks_for(page)

    def test_a_plain_browser_and_the_windows_client_are_told_nothing(self):
        for client in (False, True):             # the Windows client's program tells the address itself
            for app in ('chat', 'drive'):
                page, frame = self.open(app, query='?thinclient=0', client=client)
                frame.press('#out', 'Enter')     # a click by the keyboard: the Desk's loading cover may still be there
                self.assertEqual(self.heard(page), [], (app, client))

    def test_the_host_is_used_once_and_not_for_long(self):
        page, frame = self.open('chat')
        frame.click('#out')
        self.heard(page)
        self.run_on(page, 11000)
        self.refused(page)
        self.assertEqual((self.called('ask'), self.notice(page)), ([], 'This site is not allowed.'))
        frame.click('#out')
        self.heard(page)
        self.refused(page)
        page.click('#ph-web-ask-cancel')
        self.run_on(page, 1000)
        self.refused(page)
        self.assertEqual(len(self.called('ask')), 1)

    def click_told(self, page, frame, host):
        frame.evaluate("h=>{parent.postMessage({source:'cloud-session',type:'outside-link',host:h},'*');}", host)
        self.heard(page)

    def test_only_while_the_application_of_the_click_is_on_the_screen(self):
        page, frame = self.open('chat')
        frame.click('#out')
        self.heard(page)
        page.click('a[data-app-id=drive]')           # the person went on: this refusal is another page's
        self.run_on(page, 500)
        self.refused(page)
        self.assertEqual((self.called('ask'), self.notice(page)), ([], 'This site is not allowed.'))
        self.click_told(page, frame, 'behind.example.org')
        page.evaluate("()=>{location.hash='#chat';}")
        self.run_on(page, 500)
        self.refused(page)
        self.assertEqual(self.called('ask'), [], 'told by an application that is not on the screen')

    def test_three_questions_in_a_row_whatever_the_hosts(self):
        page, frame = self.open('chat')
        hosts = ['a%d.example.org' % n for n in range(5)]
        for n, host in enumerate(hosts):
            self.click_told(page, frame, host)
            self.refused(page)
            self.assertEqual(page.locator('#ph-web-ask').is_visible(), n < 3, host)
            if n < 3:
                page.click('#ph-web-ask-cancel')
                self.run_on(page, 1000)
        self.assertEqual(self.notice(page), 'This site is not allowed.')
        self.run_on(page, 601000)                    # ten minutes later
        self.answers('web_sites_api.ask', lambda b: {'ok': True, 'state': 'sent'} if b['reason'] else {'ok': False, 'error': 'no_reason'})
        for n in range(4):                           # a request that is sent begins a new row
            self.click_told(page, frame, 'b%d.example.org' % n)
            self.refused(page)
            self.assertTrue(page.locator('#ph-web-ask').is_visible(), n)
            page.fill('#ph-web-ask-why', 'For the tender')
            page.click('#ph-web-ask-go')
            self.run_on(page, 1000)

    def test_only_our_own_frames_at_their_own_address(self):
        page, frame = self.open('chat')
        said = "{source:'cloud-session',type:'outside-link',host:%s}"
        page.evaluate("()=>{postMessage(%s,'*');}" % (said % "'top.example.org'"))                         # the Desk's own window
        page.evaluate("()=>{const f=document.createElement('iframe');f.name='stranger';f.src='https://chat.example.com/x';document.body.append(f);}")
        self.run_on(page, 3000)
        stranger = next(f for f in page.frames if f.name == 'stranger')
        stranger.evaluate("()=>{parent.postMessage(%s,'*');}" % (said % "'stranger.example.org'"))         # our address, not our frame
        for bad in ("'https://x.example.org/a?b'", "'<b>x</b>.example.org'", "{}", "'a'.repeat(300)+'.example.org'"):
            frame.evaluate("()=>{parent.postMessage(%s,'*');}" % (said % bad))
        self.assertEqual(len(self.heard(page)), 6)
        self.refused(page)
        self.assertEqual((self.called('ask'), self.notice(page)), ([], 'This site is not allowed.'))
        frame.goto('https://elsewhere.example.org/')                                                       # our frame, another address
        frame.evaluate("()=>{parent.postMessage(%s,'*');}" % (said % "'elsewhere.example.org'"))
        self.heard(page)
        self.refused(page)
        self.assertEqual(self.called('ask'), [])


if __name__ == '__main__':
    unittest.main()
