"""The Desk's boxes over an outside website in the Windows client (owner, 28 December 2026: "the change of screen is a bit surprising
and unpolished"), in a real browser. The client is a stand-in: with "over-web" it lays the Desk above the website; without it, or when
it says no, the website goes away meanwhile, as before. Written with AI assistance.
"""
import contextlib
import unittest

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc
from tests.desk_notices_page import SITE, SUPPORT, THIN_WEB

NEW = SUPPORT + """CAN.push('over-web','put-away');window.OVER=true;
EXTRA.web.over=on=>{WEB.push(['over',on,document.body.classList.contains('ph-over')]);return(on?OVER===null:window.DEAF)?new Promise(()=>{}):Promise.resolve(OVER||!on?{ok:true}:{ok:false,code:'not_now'});};
EXTRA.web.tab=id=>{WEB.push(['tab',id]);};EXTRA.escaped=u=>{SAID.push(['escaped',u]);};"""
SEEN = ("()=>['ph-top','ph-switcher','ph-tabswitch','ph-commands','ph-user-menu','ph-homeview','ph-frames','ph-name'].filter(id=>{const e=document.getElementById(id);"
        "return e&&e.getClientRects().length&&getComputedStyle(e).visibility==='visible';})")


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class OverTheWebsite(shared.Browser):
    def outside(self, first=NEW):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'allowed'})
        page = self.base(first=first, name={'name': 'Asha Rao', 'strength': 1, 'now': 1798000000})
        page.evaluate("document.querySelector('[data-app-id=drive]').click();document.querySelector('[data-app-id=erpnext]').click()")
        page.evaluate("OUTSIDE({type:'blocked',host:'tax.example.net'})")
        self.run_on(page, 2000)
        self.tabs(page, 'b')
        self.assertTrue(page.evaluate("document.getElementById('ph-web').hasAttribute('aria-current')"))
        page.evaluate('WEB.length=0')
        return page

    def tabs(self, page, current):
        page.evaluate("c=>OUTSIDE({type:'tabs',tabs:['a','b','c'].map(id=>({site:'tax',id,title:'<b>'+id,current:id===c,active:id===c}))})", current)
        page.wait_for_timeout(20)

    def web(self, page):
        page.wait_for_timeout(30)
        return [w for w in page.evaluate('WEB.splice(0)') if w[0] != 'sites']

    def test_the_command_box_and_the_popups_without_a_flip(self):
        page = self.outside()
        page.evaluate("ON.key('commands')")
        self.assertEqual(self.web(page), [['over', True, True]], 'the class is on before the client is asked; the website is not hidden')
        self.assertEqual(page.evaluate(SEEN), ['ph-top', 'ph-commands'])
        self.assertEqual(page.evaluate('[document.body,document.documentElement].map(e=>getComputedStyle(e).backgroundColor)'), ['rgba(0, 0, 0, 0)'] * 2)
        page.keyboard.press('Escape')
        self.assertEqual(self.web(page), [['over', False, True]])
        self.assertFalse(page.evaluate("document.body.classList.contains('ph-over')"))
        for word, box in (('app-next', 'ph-switcher'), ('tab-next', 'ph-tabswitch')):
            page.clock.run_for(1000)
            page.evaluate('w=>ON.key(w)', word)
            self.run_on(page, 300)
            self.assertEqual(self.web(page), [['over', True, True]])
            self.assertEqual(page.evaluate(SEEN), ['ph-top', box])
            page.evaluate("ON.key('cancel');ON.key('ctrl-up')")
            self.assertEqual(self.web(page), [['over', False, True]])

    def test_a_quick_swap_only_hides_the_website_and_back(self):
        page = self.outside()
        page.evaluate("ON.key('app-next');ON.key('ctrl-up')")
        self.assertEqual((self.web(page), page.evaluate('location.hash')), ([['hide']], '#erpnext'))
        page.clock.run_for(1000)
        page.evaluate("ON.key('app-next');ON.key('ctrl-up')")
        page.wait_for_timeout(30)
        self.assertTrue(page.evaluate("document.getElementById('ph-web').hasAttribute('aria-current')"))

    def test_another_application_from_the_popup(self):
        page = self.outside()
        page.evaluate("ON.key('app-next')")
        self.run_on(page, 300)
        self.assertIn('Browser', page.locator('#ph-switcher button').all_inner_texts())
        page.evaluate("ON.key('enter');ON.key('ctrl-up')")
        self.assertEqual(self.web(page), [['over', True, True], ['hide'], ['over', False, True]], 'hidden first, so that it does not flash')
        self.assertEqual(page.evaluate('location.hash'), '#erpnext')

    def test_the_browsers_tabs(self):
        page = self.outside()
        page.evaluate("ON.key('tab-next');ON.key('ctrl-up')")
        self.assertEqual(self.web(page), [['tab', 'a']])
        self.tabs(page, 'a')
        page.clock.run_for(1000)
        page.evaluate("ON.key('tab-next')")
        self.run_on(page, 300)
        self.assertEqual(page.locator('#ph-tabswitch button span').all_inner_texts(), ['<b>a', '<b>b', '<b>c'], 'the last used first, as text')
        page.evaluate("ON.key('down');ON.key('ctrl-up')")
        self.assertEqual([w for w in self.web(page) if w[0] == 'tab'], [['tab', 'c']])

    def test_a_client_that_says_no_or_nothing_hides_the_website_as_before(self):
        for answer in ('false', 'null'):
            page = self.outside()
            page.evaluate('OVER=' + answer)
            page.evaluate("ON.key('commands')")
            self.run_on(page, 2000)
            self.assertEqual(self.web(page)[-1], ['hide'], answer)
            self.assertFalse(page.evaluate("document.body.classList.contains('ph-over')"))
            self.assertTrue(page.locator('#ph-commands').is_visible())
            page.keyboard.press('Escape')
            self.run_on(page, 300)
            self.assertTrue(page.evaluate("document.getElementById('ph-web').hasAttribute('aria-current')"), 'and it is back')
            page.close()

    def test_a_client_that_does_not_answer_the_end_never_leaves_the_desk_unseen(self):
        page = self.outside()
        page.evaluate("DEAF=true;ON.key('commands')")
        self.run_on(page, 300)
        page.keyboard.press('Escape')
        self.assertTrue(page.evaluate("document.body.classList.contains('ph-over')"))
        page.evaluate("document.querySelector('[data-app-id=drive]').click()")
        self.run_on(page, 2000)
        self.assertEqual(page.evaluate(SEEN)[0:1] + [page.evaluate("document.body.classList.contains('ph-over')")], ['ph-top', False])
        self.assertIn('ph-frames', page.evaluate(SEEN))

    def test_a_helper_who_comes_to_see_the_screen_meanwhile(self):
        page = self.person(page_of=self.outside)
        self.ask(page)
        page.evaluate("ON.key('commands')")
        self.run_on(page, 300)
        self.assertEqual(self.web(page)[-1], ['over', True, True])
        self.mine = dict(self.mine, state='taken', helper='Ravi', attempt=1)
        self.run_on(page, 5000)
        self.mine = dict(self.mine, state='allowed')
        page.evaluate("VIEW({type:'state',state:'allowed',helper:'Ravi'})")
        self.run_on(page, 2000)
        page.evaluate("document.querySelector('[data-app-id=drive]').click()")
        self.run_on(page, 2000)
        said = self.web(page)
        self.assertIn(['hide'], said)
        self.assertIn(['over', False, True], said)
        self.assertFalse(page.evaluate("document.body.classList.contains('ph-over')"))

    def test_the_client_in_use_hides_the_website(self):
        page = self.outside(SUPPORT)
        page.evaluate("ON.key('commands')")
        self.assertEqual(self.web(page), [['hide']])
        page.keyboard.press('Escape')
        self.run_on(page, 1000)
        page.evaluate("ON.key('app-next')")
        self.assertEqual(self.web(page), [['hide']])
        self.run_on(page, 300)
        self.assertTrue(page.locator('#ph-switcher').is_visible())

    def test_the_client_ends_it(self):
        page = self.outside()
        for open_, box in (("ON.key('commands')", '#ph-commands'), ("ON.key('app-next')", '#ph-switcher'), ("document.getElementById('ph-user').click()", '#ph-user-menu')):
            page.clock.run_for(1000)
            page.evaluate(open_)
            self.run_on(page, 300)
            self.assertTrue(page.locator(box).is_visible(), box)
            page.evaluate("OUTSIDE({type:'over',on:false})")
            self.assertEqual((page.locator(box).is_visible(), page.evaluate("document.body.classList.contains('ph-over')")), (False, False), box)

    def test_a_click_beside_the_popup_closes_it(self):
        page = self.outside()
        page.keyboard.down('Control')
        page.evaluate("ON.key('app-next')")
        self.run_on(page, 300)
        page.mouse.click(30, 700)
        page.keyboard.up('Control')
        self.assertFalse(page.locator('#ph-switcher').is_visible())
        self.assertEqual(self.web(page), [['over', True, True], ['over', False, True]], 'the website stays')

    def test_another_box_takes_the_website_away(self):
        page = self.outside()
        page.evaluate("document.getElementById('ph-say').showModal()")
        self.assertEqual(self.web(page), [['hide']])

    def test_escape_is_told_once_and_whether_it_was_used(self):
        page = self.outside()
        said = lambda: (self.run_on(page, 50), page.evaluate("SAID.filter(s=>s[0]==='escaped').map(s=>s[1])"))[1]
        page.keyboard.press('Escape')
        self.assertEqual(said(), [False])
        page.click('#ph-user')
        page.keyboard.press('Escape')
        self.assertEqual(said(), [False, True])
        page.evaluate("ON.key('commands')")
        page.keyboard.press('Escape')
        self.assertEqual(said(), [False, True, True])
        page.keyboard.press('Escape')
        self.assertEqual(said(), [False, True, True, False])



@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class ThinClient(shared.Browser):
    """The thin client's words (its list "can" and the Desk's hello name "keys-1228"); its Browser is a window of its own."""
    FIRST = THIN_WEB + "WEBNOW.show=200;WEBNOW.switched=0;window.HELLO=[];addEventListener('message',e=>{if(e.data?.source==='desk'&&e.data.type==='hello')HELLO.push(e.data.can);});"

    def outside(self, can=('keys-1225', 'keys-1228')):
        page = self.base(client=False, query='?thinclient=1', first=self.FIRST)
        page.evaluate("can=>{window.thinclientInfo={tc_desk:'',tc_version:'v1.27',can};dispatchEvent(new Event('thinclient-info'));}", list(can))
        page.evaluate("document.querySelector('[data-app-id=drive]').click();document.querySelector('[data-app-id=erpnext]').click()")
        for _ in range(20):
            self.run_on(page, 1000)
            if page.locator('#ph-web').is_visible():
                break
        page.click('#ph-web')
        self.run_on(page, 2000)
        self.assertEqual(page.evaluate(self.FRONT)[0], True)
        page.evaluate('WEBNOW.said=[]')
        return page

    def tell(self, page, *words):
        for word in words:
            page.evaluate("key=>postMessage({source:'thinclient',type:'key',key},location.origin)", word)
        page.wait_for_timeout(40)

    def open(self, page, box='#ph-switcher'):
        self.run_on(page, 300)
        return page.locator(box).is_visible()

    def test_the_hello_names_it(self):
        self.assertIn('keys-1228', self.outside().evaluate('HELLO')[0])

    def test_a_key_taken_from_the_desks_own_window_is_answered_and_is_none_of_the_browsers(self):
        page = self.outside()
        page.evaluate("window.TAKEN=[];addEventListener('message',e=>{if(e.source===window&&e.data?.source==='desk'&&e.data.type==='key-taken')TAKEN.push(e.data.id);});document.querySelector('[data-app-id=erpnext]').click()")
        self.run_on(page, 100)
        self.assertEqual(page.evaluate(self.FRONT)[:2], [False, ['erpnext']])
        send = lambda *all_: [page.evaluate("m=>postMessage({source:'thinclient',type:'key',...m},location.origin)", m) for m in all_] and page.wait_for_timeout(40)
        send({'key': 'app-next', 'id': 't-1', 'front': 'desk'})
        self.assertTrue(self.open(page))
        self.assertEqual(page.evaluate(self.FRONT)[:2], [False, ['erpnext']], 'the Browser is not taken for the window in front')
        marked = lambda: page.locator('#ph-switcher [aria-selected=true]').inner_text()
        first = marked()
        send({'key': 'app-next', 'id': 't-2', 'front': 'desk'})
        self.assertNotEqual(marked(), first)
        send({'key': 'app-previous', 'id': 't-3', 'front': 'desk'})
        self.assertEqual(marked(), first, 'with Shift one back')
        send({'key': 'cancel'}, {'key': 'ctrl-up'})
        self.assertEqual(page.evaluate('TAKEN'), ['t-1', 't-2', 't-3'])
        page.evaluate("(()=>{const f=document.createElement('iframe');document.body.append(f);f.contentWindow.eval(\"parent.postMessage({source:'thinclient',type:'key',key:'app-next',id:'t-4',front:'desk'},'*')\");})()")
        page.wait_for_timeout(40)
        self.assertEqual(page.evaluate('TAKEN.length'), 3, 'from a page inside')

    def test_a_quick_press_in_its_browser_and_the_count_that_comes_with_it(self):
        page = self.outside()
        page.evaluate("WEBNOW.switched=1;WEBNOW.open=true;WEBNOW.shown=false")
        self.tell(page, 'app-next', 'ctrl-up')
        self.assertEqual(page.evaluate(self.FRONT)[:2], [False, ['erpnext']])
        self.run_on(page, 9000)
        self.assertFalse(self.open(page), 'the count of the same press opens nothing')
        self.assertEqual(page.evaluate(self.FRONT)[:2], [False, ['erpnext']])
        page.evaluate("for(const[t,o]of[['keydown',{code:'Backquote',key:'`',ctrlKey:true}],['keyup',{key:'Control'}]])document.dispatchEvent(new KeyboardEvent(t,{bubbles:true,cancelable:true,...o}))")
        self.assertEqual(page.evaluate(self.FRONT)[0], True, 'and back')

    def test_the_count_first_then_the_word(self):
        page = self.outside()
        page.evaluate("WEBNOW.switched=1;WEBNOW.open=true;WEBNOW.shown=false;dispatchEvent(new Event('focus'))")
        page.wait_for_selector('#ph-switcher')
        marked = page.locator('#ph-switcher [aria-selected=true]').inner_text()
        self.tell(page, 'app-next')
        self.assertEqual(page.locator('#ph-switcher [aria-selected=true]').inner_text(), marked, 'one press, one step')
        self.tell(page, 'ctrl-up')
        self.assertEqual(page.evaluate(self.FRONT)[:2], [False, ['erpnext']])

    def counted(self, page, count):
        """The thin client's count, read now."""
        page.evaluate("n=>{WEBNOW.switched=n;WEBNOW.open=true;WEBNOW.shown=false;dispatchEvent(new Event('focus'))}", count)
        page.wait_for_timeout(60)
        return self.open(page)

    def test_two_presses_before_the_count_is_read(self):
        page = self.outside()
        self.tell(page, 'app-next', 'ctrl-up', 'app-next', 'ctrl-up')
        self.assertFalse(self.counted(page, 2))
        self.assertTrue(self.counted(page, 3), 'a count without its word opens it, as with a thin client without the words')

    def test_two_presses_and_one_count_after_the_other(self):
        page = self.outside()
        self.tell(page, 'app-next', 'ctrl-up', 'app-next', 'ctrl-up')
        self.assertEqual([self.counted(page, n) for n in (1, 2, 3)], [False, False, True])

    def test_a_word_whose_count_never_comes(self):
        page = self.outside()
        self.tell(page, 'app-next', 'ctrl-up')
        page.clock.run_for(4000)
        self.assertFalse(self.counted(page, 0))
        self.assertTrue(self.counted(page, 1), 'a later count counts')

    def test_no_count_belongs_to_the_command_box_or_home(self):
        for word in ('commands', 'home'):
            page = self.outside()
            self.tell(page, word)
            page.evaluate("document.getElementById('ph-commands').close()")
            self.assertTrue(self.counted(page, 1), word)

    def test_no_word_is_counted_while_a_question_is_open(self):
        page = self.outside()
        page.evaluate("document.getElementById('ph-say').showModal()")
        self.tell(page, 'app-next', 'ctrl-up')
        page.evaluate("document.getElementById('ph-say').close()")
        self.assertTrue(self.counted(page, 1))

    def test_the_words_move_open_and_cancel(self):
        page = self.outside()
        self.tell(page, 'app-next')
        self.assertTrue(self.open(page))
        self.tell(page, 'right', 'enter', 'ctrl-up')
        self.assertEqual(page.evaluate(self.FRONT)[1], ['drive'])
        page.click('#ph-web')
        self.run_on(page, 1000)
        self.tell(page, 'app-next')
        self.assertTrue(self.open(page))
        self.tell(page, 'cancel', 'ctrl-up')
        self.assertEqual((self.open(page), page.evaluate(self.FRONT)[0]), (False, True))

    def test_the_command_box_and_home_from_its_browser(self):
        page = self.outside()
        self.tell(page, 'commands')
        self.assertTrue(self.open(page, '#ph-commands'))
        self.assertEqual(page.evaluate('WEBNOW.said.splice(0)'), ['hide'])
        page.keyboard.press('Escape')
        self.run_on(page, 1000)
        self.assertEqual(page.evaluate('WEBNOW.said.splice(0)'), ['show'])
        self.tell(page, 'home')
        self.run_on(page, 1000)
        self.assertEqual((page.evaluate('WEBNOW.said'), page.evaluate(self.FRONT)[:2], page.evaluate('location.hash')), (['hide'], [False, []], ''))

    def test_only_from_this_window_and_only_when_the_thin_client_names_it(self):
        page = self.outside(can=('keys-1225',))
        self.tell(page, 'app-next')
        self.assertFalse(self.open(page), 'not named')
        page = self.outside()
        page.evaluate("(()=>{const f=document.createElement('iframe');document.body.append(f);f.contentWindow.eval(\"parent.postMessage({source:'thinclient',type:'key',key:'app-next'},'*')\");})()")
        page.wait_for_timeout(40)
        self.assertFalse(self.open(page), 'from a page inside')



@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class SmallWindow(ThinClient):
    """The thin client that names "over-1228": the open box in one small window above its Browser. The thin client is a stand-in that
    answers the Desk's messages; that it places the window and gives it the keyboard is not tried here."""
    FIRST = ThinClient.FIRST + """window.ASKED=[];window.TC={ok:true};addEventListener('message',e=>{const d=e.data;if(e.source!==window||d?.type!=='thinclient-over-ask')return;ASKED.push(d);if(TC)postMessage({type:'thinclient-over',id:d.id,...TC},location.origin);});"""

    def outside(self, can=('keys-1225', 'keys-1228', 'over-1228')):
        return super().outside(can)

    def over(self, page, *words):
        with page.expect_popup() as found:
            self.tell(page, *words)
            page.clock.run_for(200)
        page.wait_for_timeout(40)
        return found.value

    def to_thin(self, page):
        page.wait_for_timeout(40)
        return page.evaluate('ASKED.splice(0)')

    @staticmethod
    def last(small, key='', up='', click=''):
        """What ends the window, done a moment later: Playwright waits for ever for a press in a window that closes under it."""
        small.evaluate("""([key,up,click])=>{const c=new MessageChannel();c.port1.onmessage=()=>{const at=click?[...document.querySelectorAll('button,[role=option]')].find(b=>b.id===click||b.innerText.trim()===click):document.activeElement||document.body,o={bubbles:true,cancelable:true};
if(click){for(const e of[new PointerEvent('pointerdown',o),new MouseEvent('click',o)])at.dispatchEvent(e);}else at.dispatchEvent(new KeyboardEvent(up?'keyup':'keydown',{key:key||up,...o}));};c.port2.postMessage(0);}""", [key, up, click])
        with contextlib.suppress(Exception):
            small.wait_for_event('close', timeout=3000)

    def ended(self, page):
        """The Desk closed the window and told it."""
        asked = self.to_thin(page)
        for _ in range(100):
            if len(page.context.pages) == 1 and asked:
                break
            with contextlib.suppress(Exception):        # the window may close under it: the clock is that of both
                page.clock.run_for(20)
            page.wait_for_timeout(20)
            asked += page.evaluate('ASKED.splice(0)')
        return len(page.context.pages) == 1 and [a['on'] for a in asked] == [False]

    def test_the_hello_names_it(self):
        self.assertIn('over-1228', self.outside().evaluate('HELLO')[0])

    def test_the_popup_with_its_keys(self):
        page = self.outside()
        small = self.over(page, 'app-next')
        ask = self.to_thin(page)[0]
        box = page.evaluate("(()=>{const r=document.getElementById('ph-switcher').getBoundingClientRect();return[r.left,r.top,r.width,r.height]})()")
        self.assertEqual(sorted(ask), ['box', 'id', 'on', 'type'])
        for got, want in zip((ask['box'][k] for k in ('x', 'y', 'width', 'height')), box):
            self.assertLessEqual(abs(got - want), 1)
        self.assertEqual(page.evaluate('WEBNOW.said'), [], 'the Browser stays')
        self.assertEqual(small.url, 'about:blank')
        self.assertTrue(small.evaluate('window.opener===null&&!document.scripts.length&&!document.querySelector("[href],[onclick]")'))
        marked = lambda: small.locator('[aria-selected=true]').inner_text()
        first = marked()
        self.assertIn('Browser', small.locator('button').all_inner_texts())
        small.keyboard.down('Control')
        small.keyboard.press('ArrowRight')
        small.wait_for_timeout(30)
        self.assertNotEqual(marked(), first)
        small.keyboard.press('ArrowLeft')
        small.wait_for_timeout(30)
        self.assertEqual(marked(), first)
        self.last(small, up='Control')
        self.assertTrue(self.ended(page))
        self.assertEqual((page.evaluate('WEBNOW.said'), page.evaluate(self.FRONT)[:2]), (['hide'], [False, ['erpnext']]))

    def test_escape_and_a_click_in_the_popup(self):
        page = self.outside()
        small = self.over(page, 'app-next')
        self.to_thin(page)
        self.last(small, 'Escape')
        self.assertTrue(self.ended(page))
        self.assertEqual((page.evaluate('WEBNOW.said'), page.evaluate(self.FRONT)[0]), ([], True))
        page.clock.run_for(2000)
        small = self.over(page, 'app-next')
        self.to_thin(page)
        self.last(small, click='Drive')
        self.assertTrue(self.ended(page))
        self.assertEqual((page.evaluate('WEBNOW.said'), page.evaluate(self.FRONT)[1]), (['hide'], ['drive']))

    HAS = "(()=>{const a=document.activeElement;return a.tagName==='IFRAME'?a.name:a.id})()"
    LET_GO = "k=>document.activeElement.dispatchEvent(new KeyboardEvent('keyup',{key:k,bubbles:true,cancelable:true}))"

    @staticmethod
    def stop_clock(page):
        """From here on the page's clock goes only with run_for: a busy computer does not use up the page's own limits."""
        page.clock.pause_at(page.evaluate('Date.now()') / 1000 + 30)

    def closed_by(self, key):
        """The popup's small window, closed by this key at the press; the release is not seen here."""
        page = self.outside()
        self.stop_clock(page)
        small = self.over(page, 'app-next')
        if key == 'Enter':
            small.keyboard.down('Control')
            for _ in range(20):
                if small.locator('[aria-selected=true]').inner_text() == 'Drive':
                    break
                small.keyboard.press('ArrowRight')
                small.wait_for_timeout(30)
        self.to_thin(page)
        self.last(small, key)
        self.assertTrue(self.ended(page))
        return page

    def drive_by_command(self, page):
        """Escape leads back to the Browser: the next application opened is the one that needs the keyboard."""
        small = self.over(page, 'commands')
        self.to_thin(page)
        small.keyboard.type('driv')
        page.evaluate(self.TYPED, '')
        page.wait_for_timeout(40)
        self.last(small, 'Enter')
        self.assertTrue(self.ended(page))
        self.assertEqual(page.evaluate(self.FRONT)[1], ['drive'])

    def test_a_key_of_the_small_window_whose_release_never_comes(self):
        page = self.closed_by('Enter')
        self.assertEqual(page.evaluate(self.FRONT)[1], ['drive'])
        self.assertNotEqual(page.evaluate(self.HAS), 'place-holder-drive', 'Enter may still be down')
        self.run_on(page, 2000)
        self.assertEqual(page.evaluate(self.HAS), 'place-holder-drive')

    def test_escape_in_the_small_window_whose_release_never_comes(self):
        page = self.closed_by('Escape')
        self.drive_by_command(page)
        self.run_on(page, 2000)
        self.assertEqual(page.evaluate(self.HAS), 'place-holder-drive')

    def test_a_key_of_the_small_window_let_go(self):
        page = self.closed_by('Enter')
        self.assertNotEqual(page.evaluate(self.HAS), 'place-holder-drive')
        page.evaluate(self.LET_GO, 'Enter')
        page.clock.run_for(20)
        self.assertEqual(page.evaluate(self.HAS), 'place-holder-drive', 'at once')
        page = self.closed_by('Escape')
        self.assertNotEqual(page.evaluate(self.HAS), 'ph-web')
        page.evaluate(self.LET_GO, 'Escape')
        page.clock.run_for(20)
        self.assertEqual(page.evaluate(self.HAS), 'ph-web', 'what had the keyboard before has it again at once')

    def test_a_key_of_the_small_window_that_stays_down(self):
        page = self.closed_by('Enter')
        page.keyboard.down('Enter')
        self.run_on(page, 5000)
        self.assertNotEqual(page.evaluate(self.HAS), 'place-holder-drive', 'a repeat was seen, so the release will be')
        page.keyboard.up('Enter')
        page.clock.run_for(20)
        self.assertEqual(page.evaluate(self.HAS), 'place-holder-drive')

    ALT_SPACE = "document.dispatchEvent(new KeyboardEvent('keydown',{code:'Space',key:' ',altKey:true,bubbles:true,cancelable:true}))"

    def test_a_new_press_counts_while_the_old_key_may_still_be_held(self):
        for first, second in (('Enter', 'Enter'), ('Escape', 'Enter'), ('Escape', 'Escape')):
            page = self.closed_by(first)                # no release, and the 1.2 seconds are not over
            page.evaluate("document.dispatchEvent(new KeyboardEvent('keyup',{key:'Control',bubbles:true}))")
            if first == 'Enter':                        # Drive is in front: the box stands in the page
                page.evaluate(self.ALT_SPACE)
                page.keyboard.type('ERP')
                page.keyboard.press(second)
            else:                                       # the Browser is in front: again a small window
                small = self.over(page, 'commands')
                small.keyboard.type('ERP')
                page.evaluate(self.TYPED, '')
                page.wait_for_timeout(40)
                self.last(small, second)
            self.assertFalse(page.locator('#ph-commands').is_visible(), (first, second))
            self.run_on(page, 3000)
            if second == 'Enter':
                self.assertEqual((page.evaluate(self.FRONT)[1], page.evaluate(self.HAS)), (['erpnext'], 'place-holder-erpnext'), (first, second))

    def test_a_quick_swap_opens_no_window(self):
        page = self.outside()
        self.tell(page, 'app-next', 'ctrl-up')
        self.run_on(page, 1000)
        self.assertEqual((self.to_thin(page), page.evaluate('WEBNOW.said'), page.evaluate(self.FRONT)[:2]), ([], ['hide'], [False, ['erpnext']]))

    def test_the_command_box(self):
        page = self.outside()
        small = self.over(page, 'commands')
        self.to_thin(page)
        small.keyboard.type('driv')
        small.wait_for_timeout(40)
        self.assertEqual((page.input_value('#ph-cmd-find'), small.input_value('#ph-cmd-find')), ('driv', 'driv'))
        self.assertEqual(small.locator('[role=option]').first.inner_text(), 'Drive')
        page.evaluate(self.TYPED, '')
        page.wait_for_timeout(40)
        self.last(small, 'Enter')
        self.assertTrue(self.ended(page))
        self.assertEqual((page.evaluate('WEBNOW.said'), page.evaluate(self.FRONT)[1]), (['hide'], ['drive']))

    def test_the_menu_under_the_name(self):
        page = self.outside()
        with page.expect_popup() as found:
            page.click('#ph-user')
        small = found.value
        small.wait_for_timeout(40)
        self.to_thin(page)
        self.assertEqual(page.evaluate('WEBNOW.said'), [])
        small.locator('button[data-colour-choice]:not([aria-pressed=true])').first.click()
        small.wait_for_timeout(40)
        self.assertEqual(small.evaluate("document.documentElement.getAttribute('style')"), page.evaluate("document.documentElement.getAttribute('style')"))
        small.keyboard.press('ArrowDown')
        small.wait_for_timeout(40)
        self.assertEqual(small.locator('.ph-at').count(), 1)
        self.last(small, click='ph-shortcuts-open')
        page.wait_for_timeout(60)
        self.assertTrue(self.ended(page))
        self.assertEqual((page.locator('#ph-shortcuts').is_visible(), page.evaluate('WEBNOW.said')), (True, ['hide']), 'the list itself opens in the page')

    def test_the_thin_client_closes_it(self):
        for word, box in (('app-next', '#ph-switcher'), ('commands', '#ph-commands')):
            page = self.outside()
            small = self.over(page, word)
            self.to_thin(page)
            small.close()
            page.clock.run_for(400)
            page.wait_for_timeout(40)
            self.assertEqual((page.locator(box).is_visible(), page.evaluate(self.FRONT)[0], page.evaluate('WEBNOW.said'), self.to_thin(page)), (False, True, [], []), word)

    def test_no_answer_or_no(self):
        for answer in (None, {'ok': False, 'code': 'not_now'}):
            page = self.outside()
            page.evaluate('a=>{TC=a;}', answer)
            self.tell(page, 'commands')
            page.wait_for_timeout(40)
            self.run_on(page, 3000)
            self.assertTrue(page.locator('#ph-commands').is_visible())
            self.assertEqual((page.evaluate('WEBNOW.said'), len(page.context.pages)), (['hide'], 1))
            page.keyboard.press('Escape')
            self.run_on(page, 1000)
            self.assertEqual(page.evaluate('WEBNOW.said'), ['hide', 'show'])

    def test_a_window_without_the_keyboard_or_that_cannot_be_drawn(self):
        for what, broken in (('no keyboard', 'w.document.hasFocus=()=>false'), ('not drawn', "Object.defineProperty(w.document.head,'replaceChildren',{value(){throw new Error('no');}})")):
            page = self.outside()
            page.evaluate("()=>{const open=window.open;window.open=(...a)=>{const w=open(...a);" + broken + ";return w;};}")
            self.tell(page, 'commands')
            page.wait_for_timeout(60)
            self.run_on(page, 2000)
            self.assertEqual([a['on'] for a in self.to_thin(page)], [True, False], what)
            for _ in range(100):
                if len(page.context.pages) == 1:
                    break
                page.wait_for_timeout(20)
            self.assertEqual((len(page.context.pages), page.evaluate('WEBNOW.said'), page.locator('#ph-commands').is_visible()), (1, ['hide'], True), what)

    TYPED = "text=>postMessage({source:'thinclient',type:'typed',text},location.origin)"

    def test_what_was_typed_on_the_way_to_the_command_box(self):
        page = self.outside()
        small = self.over(page, 'commands')
        both = lambda: (small.wait_for_timeout(60), page.input_value('#ph-cmd-find'), small.input_value('#ph-cmd-find'))[1:]
        small.keyboard.type('ve')
        page.evaluate(self.TYPED, 'dri')
        self.assertEqual(both(), ('drive', 'drive'), 'before what was typed directly')
        small.keyboard.type('x')
        self.assertEqual(both(), ('drivex', 'drivex'), 'the caret stays behind it')
        small.keyboard.press('Backspace')
        small.wait_for_timeout(40)
        self.assertEqual((small.locator('[role=option]').first.inner_text(), page.evaluate(self.FRONT)[0]), ('Drive', True), 'found, not started')

    def test_it_comes_before_the_small_window_is_there(self):
        page = self.outside()
        page.evaluate('TC=null')
        self.tell(page, 'commands')
        page.evaluate(self.TYPED, 'dri')
        page.wait_for_timeout(40)
        with page.expect_popup() as found:
            page.evaluate("id=>postMessage({type:'thinclient-over',id,ok:true},location.origin)", self.to_thin(page)[0]['id'])
        found.value.wait_for_timeout(40)
        found.value.keyboard.type('ve')
        found.value.wait_for_timeout(40)
        self.assertEqual(page.input_value('#ph-cmd-find'), 'drive')

    def test_it_comes_with_the_box_in_the_page(self):
        page = self.outside()
        page.evaluate("TC={ok:false,code:'not_now'}")
        self.tell(page, 'commands')
        page.wait_for_timeout(40)
        page.keyboard.type('ve')
        page.evaluate(self.TYPED, 'd\n\tri\x00')
        page.wait_for_timeout(40)
        page.keyboard.type('!')
        self.assertEqual(page.input_value('#ph-cmd-find'), 'drive!')
        page.keyboard.press('Escape')
        self.run_on(page, 1000)
        self.tell(page, 'commands')
        page.wait_for_timeout(40)
        page.evaluate(self.TYPED, '<b>' + 'x' * 200)
        page.wait_for_timeout(40)
        self.assertEqual((page.input_value('#ph-cmd-find'), page.locator('#ph-commands b').count()), ('<b>' + 'x' * 97, 0))

    def test_it_is_dropped_without_the_box_and_from_anywhere_else(self):
        page = self.outside()
        value = lambda: (page.wait_for_timeout(40), page.input_value('#ph-cmd-find'))[1]
        page.evaluate(self.TYPED, 'secret')
        self.assertEqual(value(), '')
        self.over(page, 'commands')
        self.assertEqual(value(), '', 'not kept for later')
        for wrong in (None, 5, {'a': 1}):
            page.evaluate(self.TYPED, wrong)
        page.evaluate("(()=>{const f=document.createElement('iframe');document.body.append(f);f.contentWindow.eval(\"parent.postMessage({source:'thinclient',type:'typed',text:'forged'},'*')\");})()")
        self.assertEqual(value(), '', 'a frame says it')
        page.evaluate("document.getElementById('ph-say').showModal()")
        page.evaluate(self.TYPED, 'secret')
        self.assertEqual(value(), '', 'another box is in front')
        page = self.outside()
        self.over(page, 'app-next')
        page.evaluate(self.TYPED, 'secret')
        self.assertEqual(value(), '', 'the popup is open')
        self.assertNotIn('secret', page.content())
        page = self.outside(can=('over-1228',))
        page.evaluate("document.getElementById('ph-commands').showModal()")
        page.evaluate(self.TYPED, 'secret')
        self.assertEqual(value(), '', 'a thin client that does not name the words')

    def waiting(self, direct='', page=None):
        """The command box in the small window, its text still on the way."""
        page = page or self.outside(can=('keys-1225', 'keys-1228', 'over-1228', 'switch-off'))
        self.stop_clock(page)
        page.evaluate("window.OFF=0;addEventListener('message',e=>{if(e.source===window&&e.data?.type==='thinclient-switch-off-ask')OFF++;})")
        small = self.over(page, 'commands')
        if direct:
            small.keyboard.type(direct)
        return page, small

    def ran(self, page):
        page.wait_for_timeout(60)
        for _ in range(6 if not page.locator('#ph-commands').is_visible() else 0):
            self.run_on(page, 1000)
        return page.evaluate("(location.hash==='#drive'?['drive']:[]).concat(OFF?['Switch off']:[])"), page.locator('#ph-commands').is_visible()

    def test_an_enter_waits_for_the_text_and_runs_the_hit_for_all_of_it(self):
        page, small = self.waiting('ve')
        small.keyboard.press('Enter')
        self.assertEqual(self.ran(page), ([], True))
        page.clock.run_for(400)
        page.evaluate(self.TYPED, 'dri')
        self.assertEqual(self.ran(page), (['drive'], False))

    def test_the_end_of_a_word_never_switches_off(self):
        page, small = self.waiting('ff')
        self.assertEqual(page.locator('#ph-cmd-list [role=option]').first.inner_text(), 'Switch off')
        small.keyboard.press('Enter')
        page.evaluate(self.TYPED, 'hando')
        self.assertEqual(self.ran(page), ([], True))
        self.assertEqual(page.input_value('#ph-cmd-find'), 'handoff')

    def test_a_text_that_comes_too_late_or_never_starts_nothing(self):
        page, small = self.waiting('ff')
        small.keyboard.press('Enter')
        page.clock.run_for(600)
        self.assertEqual(self.ran(page), ([], True))
        page.evaluate(self.TYPED, 'switch o')
        self.assertEqual(self.ran(page), ([], True), 'the old Enter is gone')
        self.last(small, 'Enter')
        self.assertEqual(self.ran(page), (['Switch off'], False), 'a new one counts at once')

    def test_without_a_text_only_the_first_enter_is_lost(self):
        page, small = self.waiting('drive')
        small.keyboard.press('Enter')
        page.clock.run_for(300)
        small.keyboard.press('Enter')
        self.assertEqual(self.ran(page), ([], True), 'still the same wait')
        page.clock.run_for(300)
        self.last(small, 'Enter')
        self.assertEqual(self.ran(page), (['drive'], False), 'no text came: 500 ms after the first Enter it counts')

    def test_a_held_enter_is_one_enter(self):
        page, small = self.waiting('ff')
        small.keyboard.down('Enter')
        page.clock.run_for(600)
        small.keyboard.down('Enter')
        self.assertEqual(self.ran(page), ([], True), 'the repeat after the wait')
        page.evaluate(self.TYPED, 'switch o')
        small.keyboard.down('Enter')
        self.assertEqual(self.ran(page), ([], True), 'and after the text')

    def test_the_wait_belongs_to_the_command_box_alone(self):
        page, small = self.waiting()
        self.last(small, 'Escape')
        page.clock.run_for(2000)
        small = self.over(page, 'app-next')
        self.last(small, 'Enter')
        self.run_on(page, 2000)
        self.assertEqual(page.evaluate(self.FRONT)[:2], [False, ['erpnext']], 'the popup does not wait')
        page.evaluate("document.dispatchEvent(new KeyboardEvent('keyup',{key:'Control',bubbles:true}));document.dispatchEvent(new KeyboardEvent('keydown',{code:'Space',key:' ',altKey:true,bubbles:true,cancelable:true}))")
        page.keyboard.type('drive')
        page.keyboard.press('Enter')
        self.assertEqual(self.ran(page), (['drive'], False), 'nor the next command box, opened in the page')

    def test_an_empty_text_lets_the_enter_go(self):
        page, small = self.waiting('drive')
        small.keyboard.press('Enter')
        page.evaluate(self.TYPED, '')
        self.assertEqual(self.ran(page), (['drive'], False))
        page, small = self.waiting()
        small.keyboard.press('ArrowDown')
        second = page.locator('#ph-cmd-list [aria-selected=true]').inner_text()
        page.evaluate(self.TYPED, '')
        page.wait_for_timeout(40)
        self.assertEqual(page.locator('#ph-cmd-list [aria-selected=true]').inner_text(), second, 'nothing changed, the choice stays')

    def test_a_moved_choice_is_never_run_as_another_command(self):
        page, small = self.waiting()
        small.keyboard.press('ArrowDown')
        small.keyboard.press('Enter')
        page.evaluate(self.TYPED, 'dri')
        self.assertEqual(self.ran(page), ([], True))
        self.assertEqual(page.locator('#ph-cmd-list [aria-selected=true]').inner_text(), 'Drive')
        for after in ('ArrowDown', 'x'):
            page, small = self.waiting()
            small.keyboard.press('Enter')
            small.keyboard.press(after)
            page.evaluate(self.TYPED, '')
            self.assertEqual(self.ran(page), ([], True), after)

    def test_an_enter_right_after_the_text_took_the_choice_away(self):
        def moved():
            page, small = self.waiting()
            marked = lambda: page.locator('#ph-cmd-list [aria-selected=true]').inner_text()
            while marked() != 'Drive':
                small.keyboard.press('ArrowDown')
            page.evaluate(self.TYPED, 'switch')
            page.wait_for_timeout(40)
            self.assertEqual(marked(), 'Switch off')
            return page, small
        page, small = moved()
        small.keyboard.press('Enter')
        page.clock.run_for(300)
        small.keyboard.press('Enter')
        self.assertEqual(self.ran(page), ([], True))
        page.clock.run_for(300)
        self.last(small, 'Enter')
        self.assertEqual(self.ran(page), (['Switch off'], False), '500 ms later it counts')
        for early in ('ArrowDown', ' '):
            page, small = moved()
            small.keyboard.press(early)
            self.last(small, 'Enter')
            self.assertEqual(self.ran(page), (['Switch off'], False), early)

    def test_a_second_text_and_a_click(self):
        page, small = self.waiting()
        page.evaluate(self.TYPED, 'dri')
        page.evaluate(self.TYPED, 'zz')
        page.wait_for_timeout(40)
        self.assertEqual(page.input_value('#ph-cmd-find'), 'dri')
        page, small = self.waiting('drive')
        self.last(small, click='Drive')
        self.assertEqual(self.ran(page), (['drive'], False), 'a click does not wait')

    def test_a_box_not_opened_by_the_thin_client_waits_for_nothing(self):
        page = self.outside()
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        self.run_on(page, 1000)
        page.evaluate("window.OFF=0;document.dispatchEvent(new KeyboardEvent('keydown',{code:'Space',key:' ',altKey:true,bubbles:true,cancelable:true}))")
        page.keyboard.type('drive')
        page.keyboard.press('Enter')
        self.assertEqual(self.ran(page), (['drive'], False))

    def test_an_answer_after_two_seconds_still_counts(self):
        page = self.outside()
        page.evaluate('TC=null')
        self.tell(page, 'commands')
        page.wait_for_timeout(40)
        asked = self.to_thin(page)
        page.clock.run_for(2000)
        self.assertEqual(page.evaluate('WEBNOW.said'), [], 'still waiting')
        with page.expect_popup() as found:
            page.evaluate("id=>postMessage({type:'thinclient-over',id,ok:true},location.origin)", asked[0]['id'])
        found.value.wait_for_timeout(40)
        self.run_on(page, 2000)
        self.assertEqual((page.evaluate('WEBNOW.said'), len(page.context.pages)), ([], 2))

    def test_all_is_decided_before_the_thin_client_gives_the_keys_back(self):
        """4 seconds after its key; with no answer at all, and with a late one whose window gets no keyboard."""
        for late in (False, True):
            page = self.outside()
            page.evaluate("()=>{const open=window.open;window.open=(...a)=>{const w=open(...a);w.document.hasFocus=()=>false;return w;};TC=null;}")
            self.tell(page, 'app-next')
            page.clock.run_for(200)
            page.wait_for_timeout(40)
            asked = self.to_thin(page)
            page.clock.run_for(1900)
            if late:
                page.evaluate("id=>postMessage({type:'thinclient-over',id,ok:true},location.origin)", asked[0]['id'])
                page.wait_for_timeout(200)
                self.assertEqual(page.evaluate('WEBNOW.said'), [])
            page.clock.run_for(1550)
            page.wait_for_timeout(60)
            self.assertEqual((page.evaluate('WEBNOW.said'), page.locator('#ph-switcher').is_visible()), (['hide'], True), late)

    def test_a_window_that_has_the_keyboard_stays(self):
        page = self.outside()
        self.over(page, 'commands')
        self.run_on(page, 3000)
        self.assertEqual(([a['on'] for a in self.to_thin(page)], len(page.context.pages), page.evaluate('WEBNOW.said')), ([True], 2, []))

    def test_closed_before_the_answer(self):
        page = self.outside()
        page.evaluate('TC=null')
        self.tell(page, 'commands')
        page.keyboard.press('Escape')
        asked = self.to_thin(page)
        self.assertEqual([a['on'] for a in asked], [True, False])
        page.evaluate("id=>postMessage({type:'thinclient-over',id,ok:true},location.origin)", asked[0]['id'])
        page.wait_for_timeout(60)
        self.assertEqual((len(page.context.pages), page.evaluate('WEBNOW.said')), (1, []))

    def test_a_name_is_text_and_nothing_comes_from_outside(self):
        page = self.outside()
        page.evaluate("()=>{const a=document.querySelector('[data-app-id=drive]');a.querySelector('svg,img')?.remove();a.insertAdjacentHTML('afterbegin','<img src=\"https://elsewhere.example.net/i.png\" onerror=\"window.BAD=1\">');}")
        seen = []
        page.context.on('request', lambda r: seen.append(r.url))
        small = self.over(page, 'app-next')
        self.assertEqual(small.locator('img[src*=elsewhere],[onerror]').count(), 0)

    def test_it_ends_when_a_helper_begins_to_see_the_screen(self):
        self.FIRST += self.THIN
        page = self.person(page_of=lambda **_o: self.outside(can=('keys-1228', 'over-1228', 'support')))
        self.ask(page)
        self.mine = dict(self.mine, state='taken', helper='Ravi', attempt=1)
        self.run_on(page, 5000)
        self.assertTrue(page.evaluate(self.FRONT)[0])
        self.to_thin(page)
        page.evaluate('WEBNOW.said=[]')
        self.over(page, 'commands')
        self.assertEqual([a['on'] for a in self.to_thin(page)], [True])
        self.mine = dict(self.mine, state='allowed')
        page.evaluate("postMessage({source:'thinclient',type:'support-state',state:'allowed',helper:'Ravi'},location.origin)")
        self.assertTrue(self.ended(page))
        self.run_on(page, 1000)
        self.assertEqual((page.evaluate('WEBNOW.said'), page.locator('#ph-commands').is_visible()), (['hide'], True), 'the box stands in the page then')

    # the counting of the older thin client does not apply here
    test_a_quick_press_in_its_browser_and_the_count_that_comes_with_it = test_the_count_first_then_the_word = None
    test_two_presses_before_the_count_is_read = test_two_presses_and_one_count_after_the_other = None
    test_a_word_whose_count_never_comes = test_no_count_belongs_to_the_command_box_or_home = None
    test_no_word_is_counted_while_a_question_is_open = test_the_words_move_open_and_cancel = None
    test_the_command_box_and_home_from_its_browser = test_only_from_this_window_and_only_when_the_thin_client_names_it = None


if __name__ == '__main__':
    unittest.main()
