"""The Desk sends Chat's files to the ERP and brings them back (P181), on its real page in a browser; the ERP is a stand-in.
Written with AI assistance.
"""
import json
import unittest
from urllib.parse import parse_qs

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc

API = '/api/method/erpnext_drive_integrations.file_links.api.'
SEND = """([d,text])=>parent.postMessage(Object.assign({source:'cloud-session',type:'chat-file',id:'1',call:'send',room:'!a:chat.test',people:'',name:'plan & x.pdf',
 request:'web-1',file:new File([text],'other name',{type:'application/pdf'})},d),'https://erp.example.com')"""

CARDS = '/api/method/erpnext_drive_integrations.file_links.cards.'


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
    def open(self, files={'on': True, 'most_mb': 25}):      # noqa: B006
        was = wc.CHAT_FILES
        wc.CHAT_FILES = files
        self.addCleanup(setattr, wc, 'CHAT_FILES', was)
        page = self.base(client=False)
        self.uploads, self.gets, self.held = [], [], []
        self.says = (200, {'message': {'link': 'FL-1', 'message': {'msgtype': 'm.text', 'body': 'x'}}})
        self.file = (200, 'application/octet-stream', b'four')

        def upload(route):
            self.uploads.append((dict(route.request.headers), route.request.post_data_buffer or b''))
            if self.says is None:
                page.waiting.discard(route.request)
                return self.held.append(route)
            return route.fulfill(status=self.says[0], content_type='application/json', body=json.dumps(self.says[1]))

        def get(route):
            self.gets.append(route.request.url.split('?')[1])
            return route.abort() if self.file is None else route.fulfill(status=self.file[0], content_type=self.file[1], body=self.file[2],
                                                                                   headers={'Content-Disposition': "attachment; filename*=UTF-8''plan%20%26%20x.pdf"})
        page.route('**' + API + 'chat_upload', upload)
        page.route('**' + API + 'chat_file?*', get)
        self.looks, self.look = [], (200, 'application/json', b'{}')

        def look(route):
            asked = route.request
            self.looks.append((asked.method, asked.url.split('.cards.')[1], parse_qs(asked.post_data), asked.headers.get('x-frappe-csrf-token')))
            return route.abort() if self.look is None else route.fulfill(status=self.look[0], content_type=self.look[1], body=self.look[2])
        page.route('**' + CARDS + '*', look)
        for host in ('chat', 'mail'):
            self.frame(page, host).evaluate("""window.GOT=[];addEventListener('message',async e=>{const d=e.data;if(!d||!['files','chat-file'].includes(d.type))return;
              const x=Object.assign({from:e.origin},d);if(d.file)x.file=[d.file.type,await d.file.text()];if(!('loaded'in x))GOT.push(x);else (window.PART=window.PART||[]).push(x);})""")
        return page

    @staticmethod
    def frame(page, host):
        return next(f for f in page.frames if f.url.startswith('https://%s.example.com' % host))

    def ask(self, page, host='chat', text='four', **data):
        self.frame(page, host).evaluate(SEND, [data, text])
        self.run_on(page, 1000)
        page.wait_for_timeout(200)
        return self.frame(page, host).evaluate('GOT.splice(0)')

    def test_chat_is_told_that_the_desk_can_only_when_it_can(self):
        for files, told in (({'on': True, 'most_mb': 25}, [{'from': 'https://erp.example.com', 'source': 'cloud-desk', 'type': 'files', 'on': True, 'most_mb': 25}]), ({}, [])):
            page = self.open(files)
            for host in ('chat', 'mail'):
                self.frame(page, host).evaluate("parent.postMessage({source:'cloud-session',type:'ready',signedIn:true},'https://erp.example.com')")
            self.run_on(page, 1000)
            self.assertEqual(self.frame(page, 'chat').evaluate('GOT'), told)
            self.assertEqual(self.frame(page, 'mail').evaluate('GOT'), [])
            if not files:
                self.assertEqual((self.ask(page), self.uploads), ([], []), 'without the feature nothing is sent')

    def test_a_file_goes_to_the_erp_and_its_message_comes_back(self):
        page = self.open()
        got = self.ask(page, people='["ravi.p"]')
        self.assertEqual([(d['from'], d['id'], d['message']) for d in got], [('https://erp.example.com', '1', {'msgtype': 'm.text', 'body': 'x'})])
        headers, body = self.uploads[0]
        self.assertEqual(headers.get('x-frappe-csrf-token'), 'c')
        for name, value in (('room', '!a:chat.test'), ('name', 'plan & x.pdf'), ('request_id', 'web-1'), ('people', '["ravi.p"]')):
            self.assertIn(('name="%s"\r\n\r\n%s\r\n' % (name, value)).encode(), body)
        self.assertIn(b'name="file"; filename="file"', body)
        self.assertIn(b'four', body)

    def test_a_refusal_comes_back_with_its_code_and_sentence(self):
        page = self.open()
        self.says = (403, {'code': 'type_refused', '_server_messages': json.dumps([json.dumps({'message': 'Files of this <b>type</b> are not sent in chat.'})])})
        self.assertEqual([(d['code'], d['said']) for d in self.ask(page)], [('type_refused', 'Files of this type are not sent in chat.')])
        self.says = (413, {})
        self.assertEqual([d['code'] for d in self.ask(page)], ['file_too_large'])
        self.says = (502, {})
        self.assertEqual([(d['code'], d['said']) for d in self.ask(page)], [('', '')])

    def test_a_stopped_one_answers_nothing(self):
        page = self.open()
        self.says = None
        self.assertEqual(self.ask(page), [])
        self.frame(page, 'chat').evaluate("parent.postMessage({source:'cloud-session',type:'chat-file-stop',id:'1'},'https://erp.example.com')")
        self.run_on(page, 1000)
        self.says = (200, {'message': {'message': {'body': 'second'}}})
        self.assertEqual([d['message']['body'] for d in self.ask(page)], ['second'], 'the number is free again')

    def test_an_upload_without_any_answer_ends_after_two_minutes(self):
        page = self.open()
        self.says = None
        self.assertEqual(self.ask(page), [])
        page.waiting.clear()
        page.clock.run_for(121000)
        page.wait_for_timeout(300)
        self.assertEqual([d['code'] for d in self.frame(page, 'chat').evaluate('GOT')], [''])

    def test_a_file_is_brought_back_whole_or_small(self):
        page = self.open()
        self.assertEqual([(d['file'], d['name']) for d in self.ask(page, call='get', link='FL-1', small=False)], [(['application/octet-stream', 'four'], 'plan & x.pdf')])
        self.file = (200, 'image/png', b'p')
        self.assertEqual([d['file'] for d in self.ask(page, call='get', link='FL-1', small=True)], [['image/png', 'p']])
        self.assertEqual(self.gets, ['link=FL-1', 'link=FL-1&preview=1'])
        self.file = (200, 'application/json', json.dumps({'message': {'ok': False, 'code': 'file_gone', 'message': 'Gone.'}}).encode())
        self.assertEqual([(d['code'], d['said']) for d in self.ask(page, call='get', link='FL-1')], [('file_gone', 'Gone.')])
        self.file = None
        self.assertEqual([d['code'] for d in self.ask(page, call='get', link='FL-1')], ['no_connection'])

    def test_how_files_look_is_asked_for_together(self):
        page = self.open()
        cards = [{'id': 'chat:FL-1', 'may_open': True, 'file': 'n1', 'name': 'a.pdf', 'size': 5, 'kind': 'pdf', 'picture': True},
                 {'id': 'chat:FL-2', 'may_open': False, 'code': 'link_revoked', 'message': 'Withdrawn.', 'again': False}]
        self.look = (200, 'application/json', json.dumps({'message': {'cards': cards}}).encode())
        self.assertEqual([d['cards'] for d in self.ask(page, call='cards', links=['FL-1', 'FL-2'])], [cards])
        method, call, body, csrf = self.looks.pop()
        self.assertEqual((method, call, csrf), ('POST', 'cards', 'c'))
        self.assertEqual({k: json.loads(v[0]) for k, v in body.items()}, {'files': ['chat:FL-1', 'chat:FL-2']})
        self.look = (429, 'application/json', json.dumps({'message': {'ok': False, 'code': 'rate_limited', 'message': 'Later.'}}).encode())
        self.assertEqual([(d['code'], d['said']) for d in self.ask(page, call='cards', links=['FL-1'])], [('rate_limited', 'Later.')])
        self.look = (404, 'text/html', b'<p>not there</p>')
        self.assertEqual([d['code'] for d in self.ask(page, call='cards', links=['FL-1'])], [''])
        self.look = None
        self.assertEqual([d['code'] for d in self.ask(page, call='cards', links=['FL-1'])], ['no_connection'])

    def test_a_small_picture_or_why_not(self):
        page = self.open()
        self.look = (200, 'image/jpeg', b'j')
        self.assertEqual([d['file'] for d in self.ask(page, call='picture', link='FL-1')], [['image/jpeg', 'j']])
        self.assertEqual(self.looks, [('POST', 'picture', {'id': ['chat:FL-1']}, 'c')])
        self.look = (200, 'application/json', json.dumps({'message': {'ok': False, 'code': 'busy', 'message': '', 'again': True, 'wait': 3}}).encode())
        self.assertEqual([(d['code'], d['again'], d['wait']) for d in self.ask(page, call='picture', link='FL-1')], [('busy', True, 3)])
        self.look = (200, 'text/html', b'<p>x</p>')
        self.assertEqual([(d['code'], 'file' in d) for d in self.ask(page, call='picture', link='FL-1')], [('', False)], 'only a picture is one')

    def test_nobody_else_and_nothing_else(self):
        page = self.open()
        self.assertEqual(self.ask(page, host='mail'), [])
        self.assertEqual(self.ask(page, host='mail', call='get', link='FL-1'), [])
        for wrong in ({'call': 'delete'}, {'call': 'send', 'file': 'text'}, {'call': 'send', 'room': 5}, {'call': 'send', 'name': 'x' * 1001},
                      {'call': 'get', 'link': '../x'}, {'call': 'get', 'link': 'FL-1&preview=1'}, {'call': 'get', 'link': ['FL-1']},
                      {'call': 'cards'}, {'call': 'cards', 'links': []}, {'call': 'cards', 'links': 'FL-1'}, {'call': 'cards', 'links': ['FL-1', '../x']},
                      {'call': 'cards', 'links': ['FL-1'] * 51}, {'call': 'picture'}, {'call': 'picture', 'link': 'mail:1'}):
            self.assertEqual([d['code'] for d in self.ask(page, **wrong)], ['not_asked_right'], wrong)
        for wrong in ({'id': ''}, {'id': 5}, {'id': 'x' * 41}):
            self.assertEqual(self.ask(page, **wrong), [], wrong)
        self.assertEqual(self.ask(page, host='mail', call='cards', links=['FL-1']), [])
        self.assertEqual((self.uploads, self.gets, self.looks), ([], [], []))


if __name__ == '__main__':
    unittest.main()
