"""P415: the one browser of an outside reader's own laptop: the real `outside_access` on the small Frappe of `test_outside_access`, and the real page script
(`public/outside-key.js`) in node, whose signatures the real server code checks.

These checks fail if a second browser is let in with the same link; if the link works after its end, or after a newer one; if a call is answered that
is unsigned, signed by another key, changed on its way, sent twice, or too old; if anything can be said beside the signed body; if a session made before a new link goes on;
if a wrong clock on the laptop keeps somebody out; if a code counts on a computer that is not proven, or if wrong ones use up somebody's code; or if the key could be read out of the browser. Written with AI assistance (Claude).
"""
import base64
import importlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_outside_access as access  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec, utils  # noqa: E402

CLOCK, HEAD, MEENA, APP = access.CLOCK, access.HEAD, access.MEENA, access.APP
PATH = f'/api/method/{APP}.outside_access.api.mine'


class Laptop:
    """A browser with its key."""
    def __init__(self):
        self.private = ec.generate_private_key(ec.SECP256R1())
        self.key = base64.b64encode(self.private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)).decode()

    def sign(self, said):
        r, s = utils.decode_dss_signature(self.private.sign(said, ec.ECDSA(hashes.SHA256())))
        return base64.b64encode(r.to_bytes(32, 'big') + s.to_bytes(32, 'big')).decode()


class Case(access.Base):
    def setUp(self):
        super().setUp()
        self.name, self.mine = self.let_in(people=[MEENA]), Laptop()
        self.as_('Administrator')
        self.service.tick()
        self.word = self.mailed()

    def mailed(self):
        """What stands behind the # in the newest mail."""
        found = access.MAILS[-1]['message'].partition('href="https://erp.example.com/outside-start#')[2].partition('"')[0]
        self.assertRegex(found, r'\A[0-9a-f]{64}\Z')
        return found

    def start(self, laptop=None, word=None, signature=None):
        laptop, word = laptop or self.mine, self.word if word is None else word
        self.as_('Guest')
        access.FRAPPE.local.response = {}
        try:
            return self.browser.start(word, laptop.key, signature or laptop.sign(self.browser.message('first', self.browser._hash(word))))['url']
        except access.Refusal:
            return access.FRAPPE.local.response['code']


class TheFirstBrowser(Case):
    def test_the_first_one_counts_and_may_come_again(self):
        self.assertNotIn('invite', [call[0] for call in self.signin.calls], 'no link of the sign-in service before a browser has shown its key')
        self.assertIn('signin.example', self.start())
        self.assertIn('signin.example', self.start(), 'the passkey was not made: once more')
        self.assertEqual(self.start(Laptop()), 'outside_other_browser')

        def has_one(user, place):
            raise self.rules.Refused('has_key')
        self.signin.invite = has_one
        self.assertEqual(self.start(), 'outside_link_over')

    def test_the_links_word_is_kept_nowhere(self):
        self.start()
        kept = json.dumps([dict(row) for row in access.DB.con.execute('SELECT * FROM `tabOutside Access Browser`')])
        self.assertNotIn(self.word, kept + str(access.LOGGED))
        self.assertIn(self.mine.key, kept)

    def test_a_link_ends(self):
        for wrong in ('x', 'ab' * 32):
            self.assertEqual(self.start(word=wrong), 'outside_link_over')
        self.assertEqual(self.start(signature=Laptop().sign(b'x')), 'outside_closed', 'only who has the key can put it in')
        self.assertIsNone(self.browser._row({'user': MEENA})['browser_key'])
        CLOCK[0] += timedelta(days=7, seconds=1)
        self.assertEqual(self.start(), 'outside_link_over')

    def test_a_new_link_ends_the_old_browser_and_the_old_link(self):
        self.start()
        self.as_(access.ADMIN)
        self.api.invite_again(self.name, MEENA)
        old, self.word = self.word, self.mailed()
        self.assertEqual(self.start(word=old), 'outside_link_over')
        other = Laptop()
        self.assertIn('signin.example', self.start(other))
        self.assertEqual(self.start(), 'outside_other_browser')

    def test_after_a_stop_nothing_counts(self):
        self.start()
        self.as_(HEAD)
        self.api.stop(self.name)
        self.assertEqual(self.start(), 'outside_link_over')
        self.assertIsNone(self.browser._row({'user': MEENA})['browser_key'])

    def test_the_sign_in_service_does_not_answer(self):
        self.signin.no = MEENA
        self.assertEqual(self.start(), 'signin_service_unavailable')
        self.signin.no = None
        self.assertEqual(self.start(Laptop()), 'outside_other_browser', 'the first one stays the first')
        self.assertIn('signin.example', self.start())


class EveryCall(Case):
    def setUp(self):
        super().setUp()
        self.browser.signed = self.signed_call
        self.start()
        CLOCK[0] += timedelta(days=1)            # the first day has come
        self.session = {'created': int(CLOCK[0].timestamp()), 'browser': 'b1', 'user': MEENA, 'bound': self.browser._hash(self.mine.key)}
        self.words = 0

    def call(self, laptop=None, body=b'{}', sent=None, at=None, once=None, path=PATH, signed_path=None, header=None, query=b'', kind='application/json'):
        """None: open. Else the code."""
        self.words += 1
        at, once = self.readers.clock() if at is None else at, once or f'{self.words:032x}'
        signature = (laptop or self.mine).sign(self.browser.message('call', signed_path or path, at, once, self.browser._hash(body)))
        access.FRAPPE.request = types.SimpleNamespace(path='/', method='POST', query_string=query, mimetype=kind, get_data=lambda: body if sent is None else sent)
        access.FRAPPE.headers['X-Outside-Proof'] = f'{at}.{once}.{signature}' if header is None else header
        access.FRAPPE.local.response = {}
        try:
            self.door(path)
        except access.Refusal as error:
            self.error = error
            return access.FRAPPE.local.response['code']

    def test_only_its_own_signature_opens(self):
        self.assertIsNone(self.call())
        self.assertEqual(self.call(Laptop()), 'outside_other_browser')
        for header in ('', '..', f'{self.readers.clock()}.{"a" * 32}.', 'x.y.z'):
            self.assertEqual(self.call(header=header), 'outside_other_browser')
        self.assertNotIsInstance(self.error, access.NotSignedIn, 'the sign-in goes on')

    def test_the_call_and_its_body_are_covered(self):
        self.assertEqual(self.call(sent=b'{"start":50}'), 'outside_other_browser')
        self.assertEqual(self.call(signed_path=PATH[:-4] + 'ledger'), 'outside_other_browser')
        self.assertEqual(self.call(query=b'start=50'), 'outside_closed')
        self.assertEqual(self.call(kind='application/x-www-form-urlencoded'), 'outside_closed')

    def test_once(self):
        self.assertIsNone(self.call(once='c' * 32))
        self.assertEqual(self.call(once='c' * 32), 'outside_closed')

    def test_now(self):
        now = self.readers.clock()
        for at in (now - 61, now + 61, 0):
            self.assertEqual(self.call(at=at), 'outside_time')
            self.assertEqual(access.FRAPPE.local.response['outside_time'], now, 'the page learns the time here')
        self.assertIsNone(self.call(at=now - 59))

    def test_a_refusal_is_written_down_once_an_hour(self):
        count = lambda: access.DB.count('Outside Access Event', {'act': 'refused'})
        self.call(at=0)
        self.assertEqual(count(), 0, 'every page asks for the time like this')
        self.call(Laptop())
        self.call(Laptop())
        self.assertEqual(count(), 1)
        self.session['browser'] = 'b2'
        self.call(Laptop())
        self.assertEqual(count(), 2, 'another sign-in')

    def test_a_session_of_another_browser_is_over(self):
        for bound in (None, self.browser._hash(Laptop().key)):
            self.session['bound'] = bound
            self.assertEqual(self.call(), 'outside_sign_in_again')
        del self.session['bound']       # before the migrate
        self.assertEqual(self.call(), 'outside_sign_in_again')

    def test_a_new_link_ends_the_open_session(self):
        self.as_(access.ADMIN)
        self.api.invite_again(self.name, MEENA)
        self.assertEqual(self.call(), 'outside_sign_in_again')

    def test_on_our_computer_the_key_is_the_sessions_own_and_ends_without_use(self):
        """No browser is kept in the record: the session holds the key that was made at this sign-in."""
        here = Laptop()
        self.places('Both')
        access.DB.set_value('Outside Access Browser', self.browser._row({'user': MEENA})['name'], 'browser_key', None)
        self.session.update(bound='office:' + here.key, hash='h1')
        self.assertEqual(self.call(here), 'outside_sign_in_again', 'nobody signed in here')
        self.browser._busy('h1')
        self.assertIsNone(self.call(here))
        self.assertEqual(self.call(self.mine), 'outside_other_browser')
        with mock.patch.object(access.FRAPPE.cache, 'set_value') as kept:
            self.assertEqual(self.call(self.mine), 'outside_other_browser')
            kept.assert_not_called()                # a refused call keeps nothing open
            self.assertIsNone(self.call(here, path=self.browser.STILL))
            kept.assert_not_called()                # nor does the page's own question, once a minute
            self.assertIsNone(self.call(here))
        self.assertEqual((kept.call_args.args[0], kept.call_args.kwargs['expires_in_sec']), (self.browser._idle('h1'), 900))
        access.FRAPPE.cache.delete_value(self.browser._idle('h1'))              # as after 15 minutes
        self.assertEqual(self.call(here), 'outside_sign_in_again')

    def places(self, choice):
        access.DB.set_value('Outside Access', self.name, 'reads_on', choice)
        self.readers.forget()

    def test_a_place_that_is_gone_ends_its_open_session(self):
        self.assertIsNone(self.call())
        self.places('Our computer')
        self.assertEqual(self.call(), 'outside_sign_in_again')
        here = Laptop()
        self.session.update(bound='office:' + here.key, hash='h1')
        self.browser._busy('h1')
        self.assertIsNone(self.call(here))
        self.places('Own laptop')
        self.assertEqual(self.call(here), 'outside_sign_in_again')

    def test_the_staff_signs_nothing(self):
        access.FRAPPE.headers.clear()
        self.door('/api/method/anything', user=HEAD)


class TheCode(access.Base):
    """The first time on a computer of ours: the computer, then the code from the mail."""
    def setUp(self):
        super().setUp()
        self.name = self.let_in(people=[MEENA], reads_on='Our computer')
        self.as_('Administrator')
        self.service.tick()
        self.code = re.search(r'[A-Z2-9]{5}-[A-Z2-9]{5}', access.MAILS[-1]['message']).group()
        self.wrong = ('B' if self.code[0] == 'A' else 'A') + self.code[1:]
        self.office = importlib.import_module(f'{APP}.outside_access.our_computers')
        self.office.proven = lambda word, computer: (computer['device'], 'thin-client') if isinstance(computer, dict) and computer.get('signature') else None
        once = importlib.import_module(f'{APP}.private_network.once')
        patch = mock.patch.object(once, 'frappe', access.FRAPPE)
        patch.start()
        self.addCleanup(patch.stop)

    def enter(self, code, device='pc-1', word=None, computer=None):
        self.as_('Guest')
        access.FRAPPE.local.response = {}
        word = self.office.word()['word'] if word is None else word
        try:
            return self.office.enter(word, code, {'device': device, 'signature': 's'} if computer is None else computer)['url']
        except access.Refusal:
            return access.FRAPPE.local.response['code']

    def test_the_right_code_on_a_proven_computer(self):
        self.assertIn('signin.example', self.enter(self.code))
        self.assertEqual(self.signin.calls[-1], ('invite', MEENA, 'office', False))
        self.assertIn('signin.example', self.enter(' ' + self.code.lower().replace('-', ' ')), 'the phone did not work: once more')

    def test_no_computer_of_ours_gets_no_answer_about_a_code(self):
        for computer, code in (({}, 'outside_only_office'), ('null', 'outside_only_office'), ({'machine_key': ''}, 'outside_pc'), ({'session_id': ''}, 'outside_thin')):
            for typed in (self.code, self.wrong):
                self.assertEqual(self.enter(typed, computer=computer), code)
        self.assertNotIn('invite', [call[0] for call in self.signin.calls])

    def test_a_word_is_signed_once(self):
        word = self.office.word()['word']
        self.assertIn('signin.example', self.enter(self.code, word=word))
        for old in (word, 'x', 'ab' * 32):
            self.assertEqual(self.enter(self.code, word=old), 'outside_failed')

    def test_wrong_codes_stop_one_computer_and_use_up_nobodys_code(self):
        self.assertEqual([self.enter(self.wrong) for _ in range(5)], ['outside_code_wrong'] * 4 + ['outside_code_pause'])
        self.assertEqual(self.alerts, ['outside-code:pc-1'], 'the administrators are told, once')
        self.assertEqual(self.enter(self.code), 'outside_code_pause', 'also the right one waits here')
        self.assertIn('signin.example', self.enter(self.code, device='pc-2'), 'and works at the next computer')

    def test_slow_trying_from_many_computers_is_seen(self):
        for number in range(49):
            self.assertEqual(self.enter(self.wrong, device=f'pc-{number}'), 'outside_code_wrong')
        self.assertIn('signin.example', self.enter(self.code), 'a right one is not counted')
        self.assertEqual(self.alerts, [])
        self.enter(self.wrong, device='pc-60')
        self.enter(self.wrong, device='pc-61')
        self.assertEqual((self.alerts, access.FRAPPE.expires), (['outside-code-many'], {'p415:code:all': 86400}))

    def test_right_codes_are_not_counted_and_nonsense_is(self):
        for _ in range(7):
            self.assertIn('signin.example', self.enter(self.code))
        for typed in ('', None, 'x', 'A' * 5000, ['A']):
            answer = self.enter(typed)
        self.assertEqual(answer, 'outside_code_pause')

    def test_a_code_ends_with_its_days_with_a_newer_one_and_with_the_access(self):
        self.as_(access.ADMIN)
        old = self.code
        self.api.invite_again(self.name, MEENA)
        self.assertEqual(self.enter(old), 'outside_code_wrong')
        self.code = re.search(r'[A-Z2-9]{5}-[A-Z2-9]{5}', access.MAILS[-1]['message']).group()

        def has_one(user, place):
            raise self.rules.Refused('has_key')
        self.signin.invite, real = has_one, self.signin.invite
        self.assertEqual(self.enter(self.code), 'outside_code_over')
        self.signin.invite = real
        CLOCK[0] += timedelta(days=7, seconds=1)
        self.assertEqual(self.enter(self.code), 'outside_code_over')
        CLOCK[0] -= timedelta(days=7)
        self.as_(HEAD)
        self.api.stop(self.name)
        self.assertEqual(self.enter(self.code), 'outside_code_wrong')

    def test_the_sign_in_service_does_not_answer(self):
        self.signin.no = MEENA
        self.assertEqual([self.enter(self.code) for _ in range(6)], ['signin_service_unavailable'] * 6, 'and that is no wrong code')


@unittest.skipUnless(shutil.which('node'), 'needs node')
class ThePageScript(EveryCall):
    """The browser's side as it is, against the server's side as it is. The laptop's clock is decades wrong."""
    RUN = r"""
const kept={},sent=[];const later=(o,f)=>setImmediate(()=>o[f]&&o[f]());
const objects={get:k=>({result:kept[k]}),put:(v,k)=>{kept[k]=v;return{};}};
const put=(n,v)=>Object.defineProperty(globalThis,n,{value:v,configurable:true,writable:true});
put('indexedDB',{open(){const r={result:{createObjectStore(){},close(){},transaction(){const t={objectStore:()=>objects};later(t,'oncomplete');return t;}}};later(r,'onsuccess');return r;}});
put('navigator',{locks:{request:(n,f)=>f()}});put('location',{origin:'https://erp.example.com'});put('window',globalThis);
Date.now=()=>0;
const el=()=>({append(...a){(this.kids=this.kids||[]).push(...a);}});let form=null;
put('document',{createElement:el,body:{append(f){form=f;}}});put('HTMLFormElement',function(){});HTMLFormElement.prototype.submit=function(){};
put('fetch',async(url,o)=>{sent.push({url,body:o.body,proof:o.headers['X-Outside-Proof'],credentials:o.credentials});
 if(url.endsWith('.start'))return{ok:true,json:async()=>({message:{url:'next'}})};
 return sent.length===2?{ok:false,json:async()=>({code:'outside_time',outside_time:@TIME@})}:{ok:true,json:async()=>({message:7})};});
@SCRIPT@
(async()=>{const url=await outsideKey.first('@WORD@');await outsideKey.signIn({challenge:'d'.repeat(64),csrf:'t',action:'/prove'});
 const answer=await outsideKey.call('records',{doctype:'Sales Invoice',text:'Zürich'},'t'),before=sent.slice();
 const laptops=kept.pair;sent.length=0;window.thinclientWebToken='t0k';
 put('fetch',async(url,o)=>{sent.push({url,body:o.body,token:o.headers['X-Thinclient-Web-Token'],credentials:o.credentials});
  const a=url.endsWith('/status')?{next_id:'a'.repeat(32),device:'pc-1'}:url.endsWith('/proof')?{key:'k',signature:'s'}:url.endsWith('.word')?{message:{word:'e'.repeat(64)}}:{message:{url:'there'}};
  return{ok:true,json:async()=>a};});
 const laptop=Object.fromEntries(form.kids.map(k=>[k.name,k.value]));
 await outsideKey.signIn({challenge:'f'.repeat(64),csrf:'t',action:'/prove',place:'office'});
 const office=Object.fromEntries(form.kids.map(k=>[k.name,k.value])),entered=await outsideKey.enter('ABCDE');
 const pages=sent.splice(0);sent.push(...before);kept.pair=laptops;
 let out='kept';try{await crypto.subtle.exportKey('pkcs8',kept.pair.privateKey);out='given';}catch(_){}
 console.log(JSON.stringify({url,sent,answer,out,office,entered,pages,form:laptop}));})();
"""

    def test_the_server_takes_what_the_page_signs(self):
        script = (access.ROOT / APP / 'public/outside-key.js').read_text(encoding='utf-8')
        run = self.RUN.replace('@WORD@', self.word).replace('@TIME@', str(self.readers.clock())).replace('@SCRIPT@', script)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'p.js'
            path.write_text(run, encoding='utf-8')
            done = subprocess.run(['node', str(path)], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:800])
        said = json.loads(done.stdout)
        first = json.loads(said['sent'][0]['body'])
        self.assertEqual((said['url'], said['answer'], said['out']), ({'url': 'next'}, {'message': 7}, 'kept'))
        self.assertEqual((said['sent'][0]['credentials'], len(said['sent'])), ('omit', 3), 'the time is asked for once, then it goes')
        # On a computer of ours: a new key, and the computer's proof over the same challenge.
        there = said['office']
        self.assertNotEqual(there['key'], first['key'])
        self.assertTrue(self.browser.fits(there['key'], there['signature'], self.browser.message('signin', 'f' * 64)))
        self.assertEqual(json.loads(there['computer']), {'session_id': 'a' * 32, 'device': 'pc-1', 'was': '', 'key': 'k', 'signature': 's'})
        self.assertEqual(json.loads(said['pages'][1]['body']), {'challenge': 'f' * 64, 'session_id': 'a' * 32, 'device': 'pc-1', 'profile': 'work'})
        for page in said['pages']:
            self.assertEqual((page['credentials'], page.get('token')), ('omit', 't0k' if page['url'].startswith('http://127.0.0.1:8768/') else None), page['url'])
        self.assertEqual(said['entered'], {'url': 'there'})
        # The same mail's link once more, before any browser had opened it.
        access.DB.set_value('Outside Access Browser', self.browser._row({'user': MEENA})['name'], 'browser_key', None)
        self.assertIn('signin.example', self.browser.start(**first)['url'])
        self.assertTrue(self.browser.fits(first['key'], said['form']['signature'], self.browser.message('signin', 'd' * 64)))
        call, self.session['bound'] = said['sent'][2], self.browser._hash(first['key'])
        path, body = call['url'], call['body'].encode()
        self.assertTrue(path.endswith('.api.records'))
        self.assertIsNone(self.call(path=path, sent=body, header=call['proof']))
        self.assertEqual(self.call(path=path, sent=body, header=call['proof']), 'outside_closed', 'the same once more')


if __name__ == '__main__':
    unittest.main()
