"""The two popups of the keys (owner, 28 December 2026), in a real browser:

| Situation | What happens |
| Ctrl + the key above Tab, let go at once | the last two applications change places, no popup |
| The same, Ctrl held | the applications' popup, above the middle; the arrows move, Enter and a click open, Escape closes |
| Ctrl+Tab | the same with the tabs of the application in front, the most recently used first, below the middle |
| Ctrl let go | the marked one opens |

The program around the Desk tells the keys (event "key"); 0.9.0 of the Windows client tells neither "ctrl-up" nor the arrows, and must
work as before. Written with AI assistance.
"""
import unittest

from tests import desk_keys_page as shared
from tests import test_desk_windows_client as wc

APPS, TABS = '#ph-switcher', '#ph-tabswitch'
MANY = wc.APPS + [{'id': 'x%d' % i, 'name': 'Extra %d' % i, 'url': '/desk/x%d' % i, 'logo': 'x'} for i in range(12)]


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class Popups(shared.Browser):
    def tell(self, page, *names):
        for name in names:
            page.evaluate('n=>ON.key(n)', name)

    def marked(self, page, box=APPS):
        return page.locator(box + ' [aria-selected=true]' + (' span' if box == TABS else '')).inner_text()

    def open_two(self, page):
        page.evaluate("document.querySelector('[data-app-id=drive]').click();document.querySelector('[data-app-id=erpnext]').click()")

    def tab(self, page):
        return page.locator('#ph-filetabs [aria-selected=true]').inner_text()

    def test_a_quick_press_swaps_at_once_without_a_popup(self):
        page = self.desk()
        self.open_two(page)
        for wanted in ('#drive', '#erpnext', '#drive'):
            self.tell(page, 'app-next', 'ctrl-up')
            self.assertEqual(self.at(page), wanted, 'no time passed')
            self.assertFalse(page.locator(APPS).is_visible())
            page.clock.run_for(60)
        # once the program has told a release, a press soon after another is not taken for a quick one
        self.tell(page, 'app-next')
        self.run_on(page, 200)
        self.assertTrue(page.locator(APPS).is_visible())
        self.tell(page, 'ctrl-up')
        self.assertEqual(self.at(page), '#erpnext')

    def test_the_client_in_use_works_as_before(self):
        page = self.desk(first="window.CAN=['lock','keys-1225','web','support'];")
        self.open_two(page)
        page.keyboard.press('Control')
        self.tell(page, 'app-next')
        self.assertEqual(self.at(page), '#drive', 'a release seen just before')
        page.clock.run_for(1000)
        self.tell(page, 'app-next')
        self.run_on(page, 1000)
        self.assertTrue(page.locator(APPS).is_visible())
        self.run_on(page, 5000)
        self.assertEqual(self.at(page), '#erpnext', 'the release was never seen')
        page.evaluate("document.querySelector('[data-app-id=admin]').click()")
        page.clock.run_for(1000)
        self.tell(page, 'tab-next')
        self.run_on(page, 6000)
        self.assertEqual(self.tab(page), 'Alerts')

    def test_arrows_enter_escape_in_the_page(self):
        for page in (self.desk(), self.thin()):
            self.open_two(page)
            page.keyboard.down('Control')
            page.keyboard.press('Backquote')
            self.run_on(page, 300)
            self.assertEqual(self.marked(page), 'Drive')
            page.keyboard.press('ArrowRight')
            third = self.marked(page)
            self.assertNotIn(third, ('Drive', 'ERP'))
            page.keyboard.press('ArrowLeft')
            page.keyboard.press('ArrowLeft')
            self.assertEqual(self.marked(page), 'ERP')
            page.keyboard.press('ArrowLeft')
            self.assertEqual(self.marked(page), 'User', 'round the end')
            page.keyboard.press('Escape')
            self.assertFalse(page.locator(APPS).is_visible())
            self.assertEqual(self.at(page), '#erpnext')
            page.keyboard.press('Backquote')
            self.run_on(page, 300)
            page.keyboard.press('Enter')
            self.assertEqual(self.at(page), '#drive', 'opened with Ctrl still held')
            page.keyboard.up('Control')
            self.settle(page)
            self.assertEqual(self.at(page), '#drive', 'letting go does nothing more')

    def test_the_words_of_the_program_do_the_same_and_only_in_a_popup(self):
        page = self.desk()
        self.open_two(page)
        self.tell(page, 'enter', 'left', 'cancel', 'constructor', 'ctrl-up')
        self.assertEqual(self.at(page), '#erpnext')
        self.tell(page, 'app-next', 'right', 'left')       # before it is painted
        self.assertEqual(self.marked(page), 'Drive')
        self.tell(page, 'enter', 'ctrl-up')
        self.assertEqual(self.at(page), '#drive')
        page.clock.run_for(1000)
        self.tell(page, 'app-next', 'cancel', 'ctrl-up')
        self.assertEqual((self.at(page), page.locator(APPS).is_visible()), ('#drive', False))

    def test_up_and_down_by_rows(self):
        page = self.desk(apps=MANY)
        self.tell(page, 'app-next')
        self.run_on(page, 300)
        place = lambda: page.locator(APPS + ' [aria-selected=true]').bounding_box()
        first = place()
        self.tell(page, 'down')
        below = place()
        self.assertGreater(below['y'], first['y'] + 40)
        self.tell(page, 'up')
        self.assertEqual(place(), first)
        box = page.locator(APPS).bounding_box()
        self.assertTrue(box['y'] >= 0 and box['y'] + box['height'] <= 400, 'above the middle')

    def test_many_tabs_stand_in_rows_and_long_names_in_two_lines(self):
        page = self.desk()
        page.evaluate("document.querySelector('[data-app-id=admin]').click()")
        self.settle(page)
        self.tell(page, 'tab-next')
        self.run_on(page, 300)
        page.evaluate("(()=>{const b=document.getElementById('ph-tabswitch'),one=b.firstElementChild;for(let i=0;i<14;i++){const c=one.cloneNode(true);"
                      "c.id='x'+i;c.setAttribute('aria-selected','false');c.querySelector('span').textContent='Quotation for the new bridge at the river, second version '+i;b.append(c);}})()")
        tiles = [t.bounding_box() for t in page.locator(TABS + ' button').all()]
        box, name = page.locator(TABS).bounding_box(), page.locator(TABS + ' button span').last.bounding_box()
        self.assertGreater(len({t['y'] for t in tiles}), 1, 'a new row when one is full')
        self.assertTrue(box['x'] >= 0 and box['x'] + box['width'] <= page.viewport_size['width'] and box['y'] + box['height'] <= page.viewport_size['height'])
        self.assertTrue(24 <= name['height'] <= 40, 'two lines, no third')

    def test_a_click_opens(self):
        page = self.desk()
        self.open_two(page)
        page.keyboard.down('Control')
        self.tell(page, 'app-next')
        self.run_on(page, 300)
        page.locator(APPS + ' button', has_text='Mail').click()
        page.keyboard.up('Control')
        self.assertEqual((self.at(page), page.locator(APPS).is_visible()), ('#mail', False))

    def test_the_tabs_the_most_recently_used_first(self):
        page = self.desk()
        page.evaluate("document.querySelector('[data-app-id=admin]').click()")
        self.settle(page)
        page.get_by_role('tab', name='Devices').click()
        self.tell(page, 'tab-next', 'ctrl-up')
        self.assertEqual((self.tab(page), page.locator(TABS).is_visible()), ('Admin', False), 'quick: the last two change places')
        page.clock.run_for(1000)
        self.tell(page, 'tab-next')
        self.run_on(page, 300)
        self.assertEqual(page.locator(TABS + ' button span').all_inner_texts(), ['Admin', 'Devices', 'Alerts'])
        tiles = [t.bounding_box() for t in page.locator(TABS + ' button').all()]
        self.assertEqual((len({t['y'] for t in tiles}), sorted(t['x'] for t in tiles)), (1, [t['x'] for t in tiles]), 'side by side, like the applications')
        self.assertEqual(page.locator(TABS + ' button>:first-child:is(svg,img,i)').count(), 3, 'each with a picture')
        self.assertEqual(self.marked(page, TABS), 'Devices')
        self.assertGreaterEqual(page.locator(TABS).bounding_box()['y'], 400, 'below the middle')
        self.tell(page, 'down')
        self.assertEqual(self.marked(page, TABS), 'Alerts')
        self.tell(page, 'ctrl-up')
        self.assertEqual(self.tab(page), 'Alerts')
        page.clock.run_for(1000)
        self.tell(page, 'tab-next')
        self.run_on(page, 300)
        self.tell(page, 'cancel', 'ctrl-up')
        self.assertEqual(self.tab(page), 'Alerts')

    LISTEN = ("window.GOT=[];addEventListener('keydown',e=>GOT.push((e.ctrlKey?'Ctrl+':'')+e.key));"
              "document.getElementById('f').focus();")

    def heard(self, page):
        """Two applications, a listener in each; the one in front has its field's cursor."""
        self.open_two(page)
        self.settle(page, 2000)
        return [f for f in page.frames if f is not page.main_frame and not f.evaluate(self.LISTEN)]

    def got(self, frames):
        return [k for f in frames for k in f.evaluate('GOT') if 'Control' not in k and k != 'Shift']

    def test_enter_held_down_never_reaches_the_opened_page(self):
        for told in (False, True):
            page = self.desk(own=shared.ERP_PAGE, apps=[dict(a, url='/desk/' + a['id']) for a in wc.APPS])
            frames = self.heard(page)
            page.keyboard.down('Control')
            if told:
                self.tell(page, 'app-next')
            else:
                page.keyboard.press('Backquote')
            self.run_on(page, 300)
            for _ in range(6):                          # the press and the key's own repeats
                page.keyboard.down('Enter')
                self.run_on(page, 100)
            self.assertEqual((self.at(page), page.locator(APPS).is_visible()), ('#drive', False), 'open at the press')
            page.keyboard.up('Control')
            page.keyboard.down('Enter')
            self.run_on(page, 100)
            self.assertEqual(self.got(frames), [], told)
            page.keyboard.up('Enter')
            self.run_on(page, 300)
            page.keyboard.press('a')
            self.assertEqual(self.got(frames), ['a'], 'then the page has the keyboard')
            self.assertEqual(page.evaluate("document.activeElement.tagName"), 'IFRAME')

    def enter_held(self, own=shared.ERP_PAGE):
        """The popup has opened Drive with Enter, and Enter and Ctrl are still down."""
        page = self.desk(own=own, apps=[dict(a, url='/desk/' + a['id']) for a in wc.APPS])
        frames = self.heard(page)
        page.keyboard.down('Control')
        page.keyboard.press('Backquote')
        self.run_on(page, 300)
        page.keyboard.down('Enter')
        self.assertEqual(self.at(page), '#drive')
        return page, frames

    def test_a_held_enter_without_repeats_for_long_does_not_give_the_page_the_keyboard(self):
        page, frames = self.enter_held()
        for step in (lambda: None, lambda: page.keyboard.up('Control'), lambda: page.locator('[data-app-id=erpnext]').click()):
            step()
            page.clock.run_for(10000)                   # far longer than any pause between two repeats
            page.wait_for_timeout(50)
            page.keyboard.down('Enter')
            self.assertEqual(self.got(frames), [])
        page.keyboard.up('Enter')
        self.run_on(page, 300)
        page.keyboard.press('a')
        self.assertEqual((self.at(page), self.got(frames)), ('#erpnext', ['a']), page.evaluate("document.activeElement.outerHTML.slice(0,200)"))

    def test_a_page_that_takes_the_keyboard_itself_gets_none_of_a_held_enter(self):
        page, frames = self.enter_held(own=self.GRABS)
        for f in frames:
            f.evaluate("window.GRAB=setInterval(()=>{window.focus();document.getElementById('g').focus();},1);0")
        for _ in range(40):
            page.keyboard.down('Enter')
            page.wait_for_timeout(5)
        self.assertEqual(self.got(frames), [])
        for f in frames:
            f.evaluate("clearInterval(GRAB)")
        page.keyboard.up('Enter')
        page.keyboard.up('Control')
        self.run_on(page, 3000)                         # the release may have gone to the page: then 1.2 seconds end it
        page.keyboard.press('a')
        self.assertEqual(set(self.got(frames)), {'a'})     # this page writes each key down twice

    def test_a_release_that_only_the_page_sees(self):
        page, frames = self.enter_held(own=self.GRABS)
        page.wait_for_timeout(100)
        front = next(f for f in frames if f.evaluate("document.visibilityState==='visible'&&innerWidth>0"))
        front.evaluate("window.focus();document.getElementById('g').focus()")
        page.keyboard.up('Enter')
        page.keyboard.up('Control')
        self.run_on(page, 3000)
        self.assertEqual(page.evaluate("[document.activeElement.tagName,document.getElementById('ph-keys')===document.activeElement]"), ['IFRAME', False])
        page.keyboard.press('a')
        self.assertEqual(set(self.got(frames)), {'a'})

    def test_a_new_press_counts_while_the_old_key_is_still_held_for_the_desk(self):
        page, frames = self.enter_held()
        page.keyboard.up('Control')
        # The release is lost on the way; the next press is a new one, not a repeat
        page.evaluate("window.LOSE=e=>{if(e.key==='Enter'){e.stopImmediatePropagation();removeEventListener('keyup',LOSE,true);}};addEventListener('keyup',LOSE,true)")
        page.keyboard.up('Enter')
        page.keyboard.press('Alt+Space')
        page.keyboard.type('ERP')
        page.keyboard.press('Enter')
        self.assertEqual((page.locator('#ph-commands').is_visible(), self.at(page)), (False, '#erpnext'))
        self.assertEqual(self.got(frames), [])
        self.run_on(page, 300)
        page.keyboard.press('a')
        self.assertEqual(self.got(frames), ['a'])

    def test_a_held_key_told_by_the_program_or_let_go_in_another_window(self):
        page = self.desk(own=shared.ERP_PAGE, apps=[dict(a, url='/desk/' + a['id']) for a in wc.APPS])
        frames = self.heard(page)
        self.tell(page, 'app-next')
        self.run_on(page, 300)
        page.evaluate("ON.key('enter')")
        page.keyboard.down('Enter')                     # a program that tells the key and lets the page see it too
        self.tell(page, 'ctrl-up')
        page.clock.run_for(10000)
        page.keyboard.down('Enter')
        self.assertEqual(self.got(frames), [], 'the release will be seen: only that ends it')
        page.keyboard.up('Enter')
        self.run_on(page, 300)
        page.keyboard.press('a')
        self.assertEqual(self.got(frames), ['a'])
        page, frames = self.enter_held()                      # Enter down, off to another window, let go there, back
        page.evaluate("dispatchEvent(new Event('blur'))")
        page.clock.run_for(10000)
        page.evaluate("dispatchEvent(new Event('focus'))")
        page.keyboard.down('Enter')                     # or it is down all the same
        page.clock.run_for(10000)
        page.wait_for_timeout(50)
        page.keyboard.down('Enter')
        self.assertEqual(self.got(frames), [])
        page.evaluate("dispatchEvent(new Event('blur'));dispatchEvent(new Event('focus'))")
        self.run_on(page, 2000)
        page.keyboard.press('a')
        self.assertEqual(self.got(frames)[-1:], ['Ctrl+a'], 'the page has the keyboard again')

    def test_an_arrow_before_the_popup_is_drawn_and_the_cursor_afterwards(self):
        page = self.desk(own=shared.ERP_PAGE, apps=[dict(a, url='/desk/' + a['id']) for a in wc.APPS])
        frames = self.heard(page)
        page.keyboard.down('Control')
        page.keyboard.press('Backquote')
        # The page tells the Desk of the key by a message; the Desk has the keyboard once it has read it, on a busy computer a few
        # milliseconds later. A key pressed before that is held for the Desk by the page (the test after this one).
        for _ in range(200):
            if page.evaluate("document.activeElement.id") == 'ph-keys':
                break
            page.wait_for_timeout(2)
        self.assertFalse(page.locator(APPS).is_visible())
        page.keyboard.press('ArrowLeft')            # before the popup is drawn, 150 ms after the press
        self.assertEqual((self.marked(page), self.got(frames)), ('ERP', []))
        page.keyboard.press('Escape')
        page.keyboard.up('Control')
        self.run_on(page, 300)
        page.keyboard.press('b')
        self.assertEqual(self.got(frames), ['b'])
        front = [f for f in frames if f.evaluate("document.hasFocus()")][0]
        self.assertEqual(front.evaluate("document.activeElement.id+document.activeElement.value"), 'fb', 'in the field, where the cursor was')

    def test_an_arrow_at_once_is_for_the_popup(self):
        page = self.desk(own=shared.ERP_PAGE, apps=[dict(a, url='/desk/' + a['id']) for a in wc.APPS])
        frames = self.heard(page)
        page.keyboard.down('Control')
        page.keyboard.press('Backquote')
        page.keyboard.press('ArrowLeft')                # at once, whoever has the keyboard by now
        self.run_on(page, 300)
        self.assertEqual((self.marked(page), self.got(frames)), ('ERP', []))

    def early(self, page, frames, *keys):
        """Keys in the application's page while the Desk has not read its message yet; the words that wait for the Desk."""
        page.evaluate('HOLD=true')
        for key in keys:
            {'+': page.keyboard.down, '-': page.keyboard.up}.get(key[0], page.keyboard.press)(key.lstrip('+-'))
        page.wait_for_timeout(50)
        self.assertEqual(self.got(frames), [], keys)
        words = page.evaluate('HELD.map(e=>e.data.key)')
        page.evaluate('FREE()')
        return words

    def test_what_is_pressed_before_the_desk_hears_of_the_popup_never_reaches_the_page(self):
        for keys, words, where in (
                (('+Control', 'Backquote', 'ArrowLeft', '-Control'), ['app-next', 'left', 'ctrl-up'], '#erpnext'),
                (('+Control', 'Backquote', 'ArrowRight', 'ArrowLeft', 'Enter', '-Control'), ['app-next', 'right', 'left', 'ctrl-up'], '#drive'),
                (('+Control', 'Backquote', 'Escape', '-Control'), ['app-next', 'cancel', 'ctrl-up'], '#erpnext'),
                (('+Control', 'Backquote', '-Control', 'Enter', 'Tab', 'Shift+Tab', 'ArrowDown'), ['app-next', 'ctrl-up', 'down'], '#drive')):
            page = self.desk(own=shared.ERP_PAGE, first=self.HELD, apps=[dict(a, url='/desk/' + a['id']) for a in wc.APPS])
            frames = self.heard(page)
            self.assertEqual(self.early(page, frames, *keys), words)
            self.run_on(page, 2000)
            self.assertEqual(self.at(page), where, keys)
            page.keyboard.press('Enter')
            page.keyboard.press('ArrowLeft')
            self.assertEqual(self.got(frames), ['Enter', 'ArrowLeft'], 'the page in front has every key')
            page.context.close()

    def test_no_key_stays_dead_in_a_page_when_nothing_opens(self):
        page = self.desk(own=shared.ERP_PAGE, first=self.HELD, apps=[dict(a, url='/desk/' + a['id']) for a in wc.APPS])
        frames = self.heard(page)
        self.assertEqual(self.early(page, frames, 'Control+Tab', 'Enter'), ['tab-next', 'ctrl-up'])     # one page, no tabs to choose from
        page.wait_for_timeout(50)
        page.keyboard.press('Enter')                    # the Desk said so: at once
        self.assertEqual(self.got(frames), ['Enter'])
        page.evaluate('HOLD=true')
        page.keyboard.press('Control+Tab')              # a Desk that never says anything
        page.wait_for_timeout(1600)
        page.keyboard.press('Enter')
        self.assertEqual(self.got(frames), ['Enter', 'Enter'])

    def test_a_field_of_the_desk_keeps_the_cursor_after_a_cancel(self):
        page = self.desk()
        page.evaluate("const i=document.createElement('input');i.id='own';document.body.append(i);i.focus()")
        self.tell(page, 'app-next', 'cancel', 'ctrl-up')
        self.assertEqual(page.evaluate('document.activeElement.id'), 'own')

    def test_the_fallback_starts_again_after_each_word(self):
        page = self.desk()
        self.open_two(page)
        self.tell(page, 'app-next')
        self.run_on(page, 4000)
        self.tell(page, 'right')
        self.run_on(page, 4000)
        self.assertTrue(page.locator(APPS).is_visible())
        self.run_on(page, 1500)
        self.assertFalse(page.locator(APPS).is_visible(), 'the release was never told')

    def test_never_both_open(self):
        page = self.desk()
        page.evaluate("document.querySelector('[data-app-id=drive]').click();document.querySelector('[data-app-id=admin]').click()")
        self.settle(page)
        self.tell(page, 'tab-next')
        self.run_on(page, 300)
        self.tell(page, 'app-next')
        self.run_on(page, 300)
        self.assertEqual((page.locator(APPS).is_visible(), page.locator(TABS).is_visible()), (True, False))
        self.assertEqual(self.tab(page), 'Alerts', 'the marked tab opened')
        self.tell(page, 'cancel', 'ctrl-up')
        self.assertEqual(self.at(page), '#admin')

    def test_nothing_to_choose_no_popup(self):
        page = self.desk()
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        self.tell(page, 'tab-next')
        self.run_on(page, 300)
        self.assertFalse(page.locator(TABS).is_visible())


if __name__ == '__main__':
    unittest.main()
