"""The page of a reader from outside (P414), in a real browser, headless: it shows, filters, sorts, adds up and leads from a total to its records; it keeps nothing in the browser, starts no
download, prints nothing and gives nothing to the clipboard; the name and the time lie over it; and at the end nothing stays on the screen. The server is a stand-in here (its own tests:
tests/test_outside_access.py, tests/test_outside_browser.py). Written with AI assistance (Claude).
"""
import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from tests import test_desk_windows_client as wc

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'erpnext_drive_integrations'
API = 'erpnext_drive_integrations.outside_access.api.'
WHO = 'meena@audit.example'
NOW = 1893751200        # 4 January 2030, 10:00 UTC
PICTURE = 'data:image/jpeg;base64,/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAAA//EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AN//Z'
LINES = [{'posting_date': '2029-12-01', 'account': 'Sales', 'party_type': '', 'party': '', 'debit': 0, 'credit': 100, 'voucher_type': 'Sales Invoice', 'voucher_no': 'SI-1', 'project': 'A'},
         {'posting_date': '2029-12-02', 'account': 'Bank', 'party_type': '', 'party': '', 'debit': 40, 'credit': 0, 'voucher_type': 'Payment Entry', 'voucher_no': 'PE-1', 'project': 'A'},
         {'posting_date': '2030-01-02', 'account': 'Sales', 'party_type': '', 'party': '<img src=x onerror=BAD()>', 'debit': 0, 'credit': 20.5, 'voucher_type': 'Stock Entry', 'voucher_no': 'ST-1', 'project': 'A'}]


def made(user=WHO, outside=True):
    """(the page's values, its policy) from the real www/outside_read.py."""
    frappe = types.ModuleType('frappe')
    frappe.Redirect = type('Redirect', (Exception,), {})
    frappe.session = types.SimpleNamespace(user=user)
    frappe.local = types.SimpleNamespace(response_headers={}, flags=types.SimpleNamespace(redirect_location=None))
    frappe.sessions = types.SimpleNamespace(get_csrf_token=lambda: 'csrf-1')
    texts = importlib.util.module_from_spec(spec := importlib.util.spec_from_file_location('texts_', APP / 'outside_access/texts.py'))
    spec.loader.exec_module(texts)
    ours = types.ModuleType('erpnext_drive_integrations.outside_access')
    ours.texts = texts
    ours.browser_key = types.SimpleNamespace(SCRIPT='/assets/erpnext_drive_integrations/outside-key.js?v=1', origin=lambda: 'https://erp.example.com')
    ours.readers = types.SimpleNamespace(is_outside=lambda _: outside, clock=lambda: NOW)
    portal = types.ModuleType('erpnext_drive_integrations.portal')
    portal.web_app = types.SimpleNamespace(NAME_SETTINGS={}, settings=lambda _: {'name_on_screen_strength': 1})
    with mock.patch.dict(sys.modules, {'frappe': frappe, ours.__name__: ours, portal.__name__: portal}):
        page = importlib.util.module_from_spec(spec := importlib.util.spec_from_file_location('outside_read_', APP / 'www/outside_read.py'))
        spec.loader.exec_module(page)
        context = types.SimpleNamespace()
        try:
            page.get_context(context)
        except frappe.Redirect:
            return None, frappe.local.flags.redirect_location
    return vars(context), frappe.local.response_headers['Content-Security-Policy']


class ThePage(unittest.TestCase):
    def test_every_address_of_theirs_leads_to_a_file(self):
        """Frappe takes the address as the name of the file, unless a route says another one."""
        import runpy
        routes = {each['from_route']: each['to_route'] for each in runpy.run_path(str(APP / 'outside_access/hooks.py'))['website_route_rules']}
        self.assertEqual(set(routes), {'/outside-start', '/outside-office', '/outside-read'})
        for page in routes.values():
            self.assertTrue((APP / 'www' / (page + '.html')).is_file(), page)

    def test_who_gets_it(self):
        self.assertEqual(made('Guest'), (None, '/login'))
        self.assertEqual(made('head@x', outside=False), (None, '/'))

    def test_its_policy_lets_nothing_out(self):
        _, policy = made()
        self.assertIn("default-src 'none'", policy)
        self.assertIn('sandbox allow-scripts allow-same-origin', policy)
        for word in ('allow-downloads', 'allow-modals', 'allow-popups', 'allow-forms', 'blob:', '*.'):
            self.assertNotIn(word, policy)

    def test_the_script_writes_no_html_and_keeps_nothing(self):
        script = (APP / 'public/outside-read.js').read_text(encoding='utf-8')
        code = '\n'.join(line for line in script.splitlines() if not line.lstrip().startswith('//'))
        for word in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'localStorage', 'sessionStorage', 'indexedDB', 'caches', 'document.cookie', 'clipboard', 'createObjectURL', 'window.open', 'download'):
            self.assertNotIn(word, code)


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(unittest.TestCase):
    setUpClass = classmethod(wc.InABrowser.setUpClass.__func__)
    tearDownClass = classmethod(wc.InABrowser.tearDownClass.__func__)

    def setUp(self):
        import jinja2
        values, policy = made()
        self.html, self.policy = jinja2.Template((APP / 'www/outside_read.html').read_text(encoding='utf-8')).render(**values), policy
        self.asked, self.errors, self.notes, self.code, self.idle, self.ends = [], [], [], None, 0, NOW + 9 * 86400
        self.bare = None        # refused as Frappe does it, with no code of ours: 401 or 403; 'gone': no answer at all
        self.context = self.browser.new_context(viewport={'width': 1200, 'height': 800}, accept_downloads=True)
        self.addCleanup(self.context.close)

    def answer(self, name, body):
        if name == 'mine':
            return {'person': WHO, 'ends': self.ends, 'last_day': '2030-01-20', 'projects': ['A'], 'kinds': ['invoices', 'ledger'], 'lists': ['Sales Invoice'], 'rows': 1000, 'ask': 'Asha Rao', 'idle': self.idle}
        if name == 'still':
            return {'ends': self.ends}
        if name == 'records':
            rows = [{'name': 'SI-1', 'docstatus': 1, 'posting_date': '2029-12-01', 'customer': 'C1', 'customer_name': 'First & Co', 'status': 'Paid'}]
            return {'total': 1, 'items': rows}
        if name == 'totals':
            return {'items': [{'value': 'C1', 'title': 'First & Co', 'currency': 'INR', 'count': 1, 'amount': 100}, {'value': 'C2', 'title': 'Second', 'currency': 'INR', 'count': 2, 'amount': 50}]}
        if name == 'record':
            return {'doctype': 'Sales Invoice', 'whole': True, 'head': {'name': 'SI-1', 'docstatus': 1, 'customer_name': 'First & Co', 'grand_total': 100}, 'attachments': [{'file': 'f1', 'title': 'bill.pdf'}],
                    'lines': [{'idx': 1, 'item_name': 'Zinc', 'amount': 30}, {'idx': 2, 'item_name': 'Alum', 'amount': 70}]}
        if name == 'ledger':
            return {'total': 3, 'items': LINES, 'debit': 40, 'credit': 120.5}
        if name == 'attachment':
            return {'picture': PICTURE, 'pages': 2}
        if name == 'notes':
            return {'items': self.notes}
        if name == 'note_keep':
            if body.get('name'):
                self.notes[0]['text'] = body['text']
            else:
                self.notes.insert(0, {'name': 'n1', 'about': body['doctype'], 'record': body['record'], 'text': body['text'], 'at': NOW})
            return {'name': 'n1'}
        self.notes.clear()
        return {'name': 'n1'}

    def open(self, before=''):
        page = self.context.new_page()
        page.on('pageerror', lambda e: self.errors.append(str(e)))

        def route(r):
            url = r.request.url
            if url == 'https://erp.example.com/outside-read':
                return r.fulfill(status=200, content_type='text/html', body=self.html, headers={'Content-Security-Policy': self.policy})
            if '/assets/erpnext_drive_integrations/' in url:
                return r.fulfill(status=200, content_type='text/javascript', body=(APP / 'public' / url.split('?')[0].rsplit('/', 1)[1]).read_text(encoding='utf-8'))
            if API in url:
                name, body = url.rsplit('.', 1)[1], json.loads(r.request.post_data)
                self.asked.append((name, body))
                if self.bare == 'gone':
                    return r.abort('internetdisconnected')
                if self.bare:
                    return r.fulfill(status=self.bare, content_type='application/json', body=json.dumps({'exc_type': 'PermissionError', '_server_messages': '[]'}))
                if self.code:
                    return r.fulfill(status=403, content_type='application/json', body=json.dumps({'code': self.code}))
                return r.fulfill(status=200, content_type='application/json', body=json.dumps({'message': self.answer(name, body)}))
            self.asked.append((url, r.request.post_data))
            return r.fulfill(status=200, content_type='text/html', body='<title>elsewhere</title>', headers={'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': '*'})
        page.route('**/*', route)
        page.clock.install()
        if before:
            page.add_init_script(before)
        page.goto('https://erp.example.com/outside-read')
        page.wait_for_selector('#page table')
        self.addCleanup(lambda: self.assertEqual(self.errors, []))
        return page

    def tab(self, page, name):
        page.click(f'header button:has-text("{name}")')

    def test_a_list_its_totals_and_the_way_to_the_records(self):
        page = self.open()
        self.assertIn('Need a print or a file? Ask Asha Rao.', page.inner_text('header'))
        page.select_option('select', 'party')
        page.wait_for_selector('text=Second')
        self.assertIn('150.00', page.inner_text('tfoot'))
        page.click('td button:has-text("First & Co")')
        page.wait_for_selector('text=SI-1')
        self.assertEqual(self.asked[-1][1]['only'], {'by': 'party', 'value': 'C1'})
        page.click('th button:has-text("Status")')
        page.wait_for_selector('th[aria-sort=ascending]')
        self.assertEqual((self.asked[-1][1]['sort'], self.asked[-1][1]['down'], self.asked[-1][1]['only']), ('status', False, {'by': 'party', 'value': 'C1'}))
        page.click('td button:has-text("SI-1")')
        page.wait_for_selector('dl')
        self.assertIn('100.00', page.inner_text('tfoot'))
        page.click('th button:has-text("Item name")')
        self.assertLess(page.inner_text('tbody').index('Alum'), page.inner_text('tbody').index('Zinc'))
        page.click('button:has-text("bill.pdf")')
        page.wait_for_selector('#page img')
        self.assertIn('1 of 2', page.inner_text('#page'))
        self.assertTrue(page.is_disabled('button:has-text("Previous")'))

    def test_the_ledger_is_filtered_added_up_and_drilled_here(self):
        page = self.open()
        self.tab(page, 'Ledger')
        page.wait_for_selector('text=ST-1')
        self.assertIn('<img src=x', page.inner_text('tbody'), 'a text, no picture')
        self.assertEqual(page.locator('#page img').count(), 0)
        asked = len(self.asked)
        page.select_option('select', 'account')
        self.assertIn('-120.50', page.inner_text('tbody'))
        self.assertIn('-80.50', page.inner_text('tfoot'))
        page.click('td button:has-text("Sales")')
        self.assertEqual(page.locator('tbody tr').count(), 2)
        page.fill('input[type=search]', 'st-1')
        page.dispatch_event('input[type=search]', 'change')
        self.assertEqual(page.locator('tbody tr').count(), 1)
        self.assertEqual(len(self.asked), asked, 'the server is not asked again')
        self.assertEqual(page.locator('tbody button').count(), 0, 'a kind that is not open is no link')

    def test_a_note(self):
        page = self.open()
        page.click('td button:has-text("SI-1")')
        page.wait_for_selector('dl')
        page.fill('textarea', 'Ask <b>why</b>')
        page.click('button:has-text("Save note")')
        page.wait_for_selector('text=Saved')
        self.assertEqual(self.asked[-1], ('note_keep', {'text': 'Ask <b>why</b>', 'doctype': 'Sales Invoice', 'record': 'SI-1'}))
        self.tab(page, 'My notes')
        page.wait_for_selector('.note')
        self.assertIn('You cannot save them as a file', page.inner_text('#page'))
        self.assertIn('Ask <b>why</b>', page.inner_text('.note'))
        page.click('.note button:has-text("Delete")')
        self.assertEqual(self.asked[-1][0], 'notes', 'asked first')
        page.click('.note button:has-text("Delete")')
        page.wait_for_selector('.note', state='detached')
        self.assertEqual(self.asked[-1], ('note_drop', {'name': 'n1'}))

    def test_nothing_is_taken_along(self):
        page = self.open('window.print=()=>{window.PRINTED=1;};')
        self.assertEqual(page.evaluate("['copy','cut','contextmenu','dragstart'].map(k=>document.querySelector('tbody td').dispatchEvent(new Event(k,{bubbles:true,cancelable:true})))"), [False] * 4)
        self.assertTrue(page.evaluate("document.querySelector('input[type=search]').dispatchEvent(new Event('copy',{bubbles:true,cancelable:true}))"))
        self.assertEqual(page.evaluate("['p','s'].map(key=>document.body.dispatchEvent(new KeyboardEvent('keydown',{key,ctrlKey:true,bubbles:true,cancelable:true})))"), [False, False])
        page.emulate_media(media='print')
        self.assertEqual(page.evaluate("getComputedStyle(document.documentElement).display"), 'none')
        page.emulate_media(media='screen')
        got = []
        page.on('download', lambda d: got.append(d.suggested_filename))
        page.evaluate("()=>{const a=document.createElement('a');a.href='data:text/csv,a';a.download='a.csv';document.body.append(a);a.click();}")
        page.wait_for_timeout(500)
        self.assertEqual(got, [])

    def test_the_browser_keeps_nothing_that_was_read(self):
        page = self.open()
        self.tab(page, 'Ledger')
        page.wait_for_selector('text=ST-1')
        kept = page.evaluate("async()=>({l:localStorage.length,s:sessionStorage.length,c:(await caches.keys()).length,d:(await indexedDB.databases()).map(d=>d.name),k:document.cookie})")
        self.assertEqual((kept['l'], kept['s'], kept['c'], kept['k']), (0, 0, 0, ''))
        self.assertLessEqual(set(kept['d']), {'unformat-outside-reader'}, 'only the key of the browser')

    def test_the_name_and_the_time_lie_over_it(self):
        page = self.open()
        mark = page.evaluate("()=>{const s=getComputedStyle(document.getElementById('mark'));return[decodeURIComponent(s.backgroundImage),s.position,s.pointerEvents,s.zIndex];}")
        self.assertIn(WHO, mark[0])
        self.assertIn('2030', mark[0])
        self.assertEqual(mark[1:3], ['fixed', 'none'])
        self.assertGreater(int(mark[3]), 1000)

    def test_after_the_end_nothing_stays_on_the_screen(self):
        page = self.open()
        self.code = 'outside_ended'
        page.click('td button:has-text("SI-1")')
        page.wait_for_selector('text=Your access has ended.')
        self.assertNotIn('SI-1', page.inner_text('body'))
        self.assertNotIn('First & Co', page.inner_text('body'))

    def test_a_stop_reaches_a_page_nobody_touches(self):
        page = self.open()
        self.code = 'outside_ended'
        page.clock.run_for(80000)
        page.wait_for_selector('text=Your access has ended.')
        self.assertEqual(self.asked[-1][0], 'still')
        self.assertNotIn('SI-1', page.inner_text('body'))

    def test_after_a_real_stop_the_answers_carry_no_code_of_ours(self):
        for status in (401, 403):
            for touched in (False, True):
                with self.subTest(status=status, touched=touched):
                    self.bare = None
                    page = self.open()
                    self.bare = status
                    if touched:
                        page.click('td button:has-text("SI-1")')
                    else:
                        page.clock.run_for(80000)
                    page.wait_for_selector('text=Sign in again.')
                    self.assertEqual(self.asked[-1][0], 'record' if touched else 'still')
                    for word in ('SI-1', 'First & Co'):
                        self.assertNotIn(word, page.inner_text('body'))
                    self.assertEqual(page.locator('table, header button').count(), 0)

    def minutes(self, page, count):
        """One by one, with real time for the answers in between: a jump would look like a server that says nothing."""
        for _ in range(count):
            page.clock.run_for(60000)
            page.wait_for_timeout(300)

    def still_asked(self, page, times):
        for _ in range(100):            # each call is signed first, which takes real time
            if [each[0] for each in self.asked].count('still') >= times:
                return page.wait_for_timeout(100)
            page.wait_for_timeout(50)
        self.fail(f'asked {self.asked}')

    def test_three_minutes_without_an_answer_empty_the_screen(self):
        page = self.open()
        self.bare = 'gone'
        for turn in range(1, 3):
            page.clock.run_for(75000)
            self.still_asked(page, turn)
        self.assertIn('SI-1', page.inner_text('body'), 'a short gap in the network closes nothing')
        page.clock.run_for(120000)
        page.wait_for_selector('text=This did not work. Try again.')
        self.assertNotIn('SI-1', page.inner_text('body'))
        self.assertNotIn('First & Co', page.inner_text('body'))

    def test_an_answer_in_between_starts_the_three_minutes_anew(self):
        page = self.open()
        for turn in range(1, 7):
            self.bare = None if turn in (2, 4, 6) else 'gone'
            page.clock.run_for(75000)
            self.still_asked(page, turn)
        self.assertIn('SI-1', page.inner_text('body'))

    def test_a_note_that_cannot_be_read_is_not_written_over(self):
        self.notes = [{'name': 'n1', 'about': 'Sales Invoice', 'record': 'SI-1', 'text': "This note can't be shown.", 'unread': True, 'at': NOW},
                      {'name': 'n2', 'about': 'Sales Invoice', 'record': 'SI-1', 'text': 'Mine', 'at': NOW}]
        page = self.open()
        self.tab(page, 'My notes')
        page.wait_for_selector('.note')
        cards = page.locator('.note')
        self.assertEqual([[cards.nth(i).locator(f'button:has-text("{name}")').count() for name in ('Change', 'Delete')] for i in range(2)], [[0, 1], [1, 1]])

    def test_the_end_comes_by_itself(self):
        self.ends = NOW + 60
        page = self.open()
        page.clock.run_for(80000)
        page.wait_for_selector('text=Your access has ended.')
        self.assertNotIn('SI-1', page.inner_text('body'))

    def test_on_a_computer_of_ours_nobody_there_is_a_sign_out(self):
        self.idle = 5
        page = self.open("window.thinclientWebToken='t0k';")
        self.minutes(page, 4)
        page.keyboard.press('ArrowDown')
        self.minutes(page, 4)
        for _ in range(100):            # the call is signed first, which takes real time
            if [each[0] for each in self.asked].count('mine') > 1:
                break
            page.wait_for_timeout(50)
        self.assertEqual([each[0] for each in self.asked].count('mine'), 2, 'somebody who only scrolls stays signed in')
        with page.expect_navigation():
            page.clock.run_for(2 * 60000)
        # The wound clock also skips the moment the page gives the computer's helper, so here the two may arrive in either order.
        wanted = ('http://127.0.0.1:8768/session/end', 'portal.sso.finish_logout')
        for _ in range(100):
            missing = [end for end in wanted if not any(str(each[0]).endswith(end) for each in self.asked)]
            if not missing:
                break
            page.wait_for_timeout(50)
        self.assertEqual(missing, [], self.asked[-4:])


if __name__ == '__main__':
    unittest.main()
