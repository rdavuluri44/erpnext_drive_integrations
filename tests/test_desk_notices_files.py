"""The Desk: the archive and links to files (see test_desk_notices.py).
Written with AI assistance.
"""
import json
import unittest
from urllib.parse import quote

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc
from tests.desk_notices_page import SITE


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
    def test_the_archives_notes(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('file_archive.api.state', {'ok': True, 'files': {'f1': {'state': 'archived', 'until': None}, 'f2': {'state': 'coming', 'until': None}, 'f3': {'state': 'here', 'until': None}}})
        self.answers('file_archive.api.ask', {'ok': True, 'state': 'asked'})
        self.answers('file_archive.api.news', [{'ok': True, 'news': [{'id': 'm1', 'kind': 'drive', 'file': 'x!1', 'name': 'Old.pdf', 'event': 'arrived', 'until': '2027-03-14 00:00:00', 'open': '/received-file?id=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'}]}, {'ok': True, 'news': []}])
        self.answers('file_archive.api.seen', {'ok': True})
        page = self.client()
        self.assertEqual((self.notice(page), self.buttons(page)), ('Old.pdf is back from the archive. You can open it until 14 March.', ['Open']))
        page.evaluate("document.querySelector('[data-app-id=drive]').click()")
        self.run_on(page, 1000)
        for _ in range(100):     # the frame comes when the browser has it, not when our clock says so
            drive = next((f for f in page.frames if 'drive.example' in f.url), None)
            if drive:
                break
            page.wait_for_timeout(100)
        self.assertTrue(drive, 'Drive has no frame')
        drive.evaluate("""addEventListener('message',e=>{if(e.data&&e.data.type==='web-files')parent.postMessage({source:'cloud-session',type:'web-files',id:e.data.id,ok:true,
items:['f1','f2','f3',''].map((id,i)=>({id,name:'Plan'+i+'.pdf',folder:false,size:2048,space:'s',path:'Plan'+i+'.pdf'}))},'https://erp.example.com');})""")
        page.evaluate("OUTSIDE({type:'tabs',tabs:[1]})")
        self.run_on(page, 2000)
        page.evaluate("document.getElementById('ph-web-add').click()")
        self.run_on(page, 2000)
        rows = lambda: [' '.join(x.split()) for x in page.locator('#ph-web-pick-list').inner_text().split('Plan')[1:]]
        self.assertEqual(rows(), ['0.pdf In the archive Ask for it', '1.pdf Coming from the archive', '2.pdf 2 KB', '3.pdf 2 KB'])
        page.click('#ph-web-pick-list >> text=Ask for it')
        self.run_on(page, 1000)
        self.assertEqual(page.inner_text('#ph-say-text'), 'Plan0.pdf is in the archive. It will be here within 24 hours. We will tell you.')
        self.assertEqual(rows()[0], '0.pdf Coming from the archive')
        self.assertEqual(self.called('ask')[-1], {'kind': 'drive', 'id': 'f1'})

    def test_a_file_back_from_the_archive_opens(self):
        came = {'id': 'm1', 'kind': 'links', 'file': 'KMF-1', 'name': 'Old.pdf', 'event': 'arrived', 'until': '2027-03-14', 'open': '/received-file?id=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'}
        self.answers('file_archive.api.news', [{'ok': True, 'news': [came]}, {'ok': True, 'news': []}])
        self.answers('file_archive.api.seen', {'ok': True})
        page = self.client()
        self.press(page, 'Open')
        for _ in range(20):
            self.run_on(page, 1000)
            if page.evaluate("getComputedStyle(document.getElementById('ph-frames')).display!=='none'&&location.hash.includes('erpnext')"):
                break
            page.wait_for_timeout(100)
        # the stand-in answers with a page, not with a file: it is shown, not lost
        self.assertIn('https://erp.example.com/received-file?id=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', [f.url for f in page.frames])
        self.assertEqual(self.called('seen'), [{'id': 'm1'}])

    def test_a_link_to_a_file_from_a_mail_in_the_windows_client(self):
        page = self.client()
        page.evaluate("document.querySelector('[data-status=mail]').click()")
        page.evaluate("path=>ON['open-link']({path})", self.FILE)
        self.assertTrue(self.file_shown(page))       # the stand-in answers with a page
        self.assertEqual(self.notice(page), '')
        page.close()
        page = self.client()                         # with a file (204: nothing is shown, as with a download) the mail stays
        page.route('**/received-file**', lambda route: route.fulfill(status=204, body=''))
        page.evaluate("document.querySelector('[data-status=mail]').click()")
        page.evaluate("path=>ON['open-link']({path})", self.FILE)
        self.run_on(page, 3000)
        self.assertEqual(page.evaluate("document.querySelector('[data-status][aria-current]').dataset.status"), 'mail')
        self.assertEqual(self.notice(page), '')

    def test_unsaved_work_is_not_lost_to_a_file_from_a_mail(self):
        page = self.client(own="""<!doctype html><title>x</title><script>window.__cloudSessionGuard=true;window.DIRTY=true;addEventListener('message',e=>{if(e.data&&e.data.type==='unsaved?')parent.postMessage({source:'cloud-session',type:'unsaved',value:DIRTY},'*');});
parent.postMessage({source:'cloud-session',type:'ready'},'*');</script>""")
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        self.run_on(page, 2000)
        page.wait_for_timeout(200)
        erp = next(f for f in page.frames if '/desk/setup' in f.url)
        page.evaluate("path=>ON['open-link']({path})", self.FILE)
        for _ in range(20):
            self.run_on(page, 1000)
            if page.locator('#ph-say').is_visible():
                break
            page.wait_for_timeout(100)
        self.assertEqual(page.inner_text('#ph-say-text'), 'This link opens when your work in ERP is saved.')
        self.assertIn('/desk/setup', erp.url)
        erp.evaluate('window.DIRTY=false')
        self.assertTrue(self.file_shown(page))

    def test_a_link_to_a_file_on_a_thin_client(self):
        """Its extension hands over only the Desk's own addresses, so the file's page goes there (session.js) and the Desk opens what the address names."""
        page = self.thin(['support'])
        page.evaluate("window.OKS=[];addEventListener('message',e=>{if(e.data&&e.data.source==='desk'&&e.data.type==='open-link')OKS.push(e.data.ok);})")
        page.evaluate("path=>postMessage({source:'thinclient',type:'open-link',path},location.origin)", '/?file=1#open:' + self.FILE)
        self.assertTrue(self.file_shown(page))
        self.assertEqual(page.evaluate('OKS'), [True])
        page.close()
        page = self.thin(['support'], query='?thinclient=1&open=' + quote(self.FILE, safe=''))   # the Desk was loaded anew for it
        self.assertTrue(self.file_shown(page))
        page.close()
        # No answer from the Desk: the extension adds its marker and loads the address; the query differs, so it does load.
        page = self.thin(['support'], query='?file=1&thinclient=1#open:' + self.FILE)
        self.assertTrue(self.file_shown(page))

    def test_every_receiver_takes_both_ids_of_a_file_and_no_log_holds_them(self):
        """file_links.kept_files makes two ids: the link's own and a person's own (the archive's Open)."""
        app = wc.ROOT / 'erpnext_drive_integrations'
        made = (app / 'file_links/kept_files.py').read_text(encoding='utf-8')
        self.assertIn(r"LINK, PERSONAL = r'[A-Za-z0-9_-]{43}', r'([A-Za-z0-9-]{4,70})_([0-9a-f]{64})'", made, 'another form: check the receivers below')
        for path in (app / 'www/place_holder.html', app / 'public/session.js', app / 'file_archive/kinds/links.py',
                     wc.ROOT / 'integrations/desktop-client/app/src/core.js'):
            self.assertIn('[A-Za-z0-9_-]{20,140}', path.read_text(encoding='utf-8'), f'{path.name}: 43, and 69 to 135 characters')
        nginx = (wc.ROOT / 'deployment/erp/frappe.conf.template').read_text(encoding='utf-8')
        block = nginx[nginx.index('location ~ ^/((mail|chat)-signed-in|received-file)$'):]
        self.assertIn('access_log off;', block[:block.index('}')])

    def test_the_file_page_on_its_own_goes_to_the_desk_only_on_a_thin_client(self):
        js = (wc.ROOT / 'erpnext_drive_integrations/public/session.js').read_text(encoding='utf-8')
        out = wc.node(r"""const run=(href,thin,framed)=>{const u=new URL(href),went=[];const location={hostname:u.hostname,pathname:u.pathname,search:u.search,hash:u.hash,origin:u.origin,href,replace:x=>went.push(x)};
const window={location,matchMedia:()=>({matches:false})};window.self=window;window.top=framed?{}:window;const document={cookie:thin?'a=1; cloud_thinclient=1':'a=1'};
try{new Function('window','location','document','localStorage','matchMedia','history',CODE)(window,location,document,{getItem:()=>null},window.matchMedia,{});}catch(_){}return went;};
const at='https://erp.example.com/received-file?id='+'a'.repeat(43);console.log(JSON.stringify([run(at,true),run(at,false),run(at,true,true),run('https://erp.example.com/received-file?id=x',true),run('https://files.example.com/received-file?id='+'a'.repeat(43),true)]));""".replace('CODE', json.dumps(js)))
        self.assertEqual(out[0], ['/?file=1#open:' + self.FILE], 'after a #, so no server log holds the id')
        self.assertEqual(out[1:], [[], [], [], []])

    def test_a_download_told_by_the_thin_client_is_recorded_once(self):
        self.answers('web_sites_api.record', lambda b: {'ok': True} if b['site'] == 'tax' else {'ok': False, 'error': 'not_found'})
        page = self.thin(['support'], )
        tell = lambda **d: page.evaluate("d=>postMessage(Object.assign({source:'thinclient',type:'download'},d),location.origin)", d)
        tell(site='tax', name='Form.pdf', size=12)
        self.run_on(page, 5000)
        self.assertEqual(self.called('record'), [{'site': 'tax', 'direction': 'down', 'name': 'Form.pdf', 'size': 12}])
        tell(site='tax', name='No size.pdf')
        tell(site='nobody', name='x.pdf', size=1)
        tell(site={'a': 1}, name='x.pdf')
        tell(name='x.pdf')
        self.run_on(page, 130000)       # an ERP that says no is not asked again
        self.assertEqual([(b['site'], b['size']) for b in self.called('record')], [('tax', 12), ('tax', 0), ('nobody', 1)])
        self.assertEqual(self.notice(page), '')

    def test_only_a_path_on_our_own_host_opens(self):
        for path in ('', None, 'https://evil.example.net/x', '//evil.example.net/x', '/\\\\evil.example.net', 'javascript:1', '/desk/user', '/api/method/x?id=' + 'a' * 43, '/received-file?id=abc', '/received-file?id=' + 'a' * 43 + '&x=1'):
            self.answers('file_archive.api.news', {'ok': True, 'news': [{'id': 'm1', 'kind': 'links', 'file': 'K', 'name': 'Old.pdf', 'event': 'arrived', 'until': '2027-03-14', 'open': path}]})
            page = self.base(client=False)
            self.run_on(page, 6000)
            self.assertIn('is back from the archive', self.notice(page))
            self.assertNotIn('Open', self.buttons(page), path)
            page.close()


if __name__ == '__main__':
    unittest.main()
