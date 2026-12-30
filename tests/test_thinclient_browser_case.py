"""The thin-client round's browser case (owner, 28 December 2026: "build" for the seven points and picture B): its
stand-in settings pass the image's own checks, its DevTools client speaks WebSocket, the selectors it reads still
match the strip's code, the agreed titles, the QMP key steps, and its place in the full round and the tier table.
The case itself runs on the build machine only (tc-round.sh). Written with AI assistance (Claude Code)."""
import json
import re
import socket
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
TESTING = MODULE / 'testing'
LIB = MODULE / 'rootfs' / 'usr' / 'local' / 'lib' / 'thinclient'
EXT = MODULE / 'rootfs' / 'usr' / 'share' / 'thinclient' / 'web-extension'
sys.path.insert(0, str(TESTING))
sys.path.insert(0, str(LIB))
import tcbrowser_pc  # noqa: E402  (the helper inside the PC: standard library only)

try:
    import fcntl  # noqa: F401
    HAVE_FCNTL = True
except ImportError:   # the harness runs on Linux only
    HAVE_FCNTL = False


class StandInTest(unittest.TestCase):
    def test_the_desk_window_allows_the_apps_host_and_not_the_web_windows_sites(self):
        """Round of 29 December 2026: the Desk's frame cases had a Web window site in the Desk's frame, which the kiosk
        blocks ("Your organization doesn't allow you to view this site"); an app's host is allowed, as the apps are."""
        import tcsettings
        s = tcsettings.check(tcbrowser_pc.settings_raw(8))
        allow = tcsettings.chromium_policy(s)['URLAllowlist']
        self.assertIn(tcbrowser_pc.APP_DOMAIN, allow)
        self.assertIn(tcbrowser_pc.DESK_HOST.split('.', 1)[1], allow)      # as the image gives it with none set
        self.assertTrue(tcbrowser_pc.DESK_APP_HOST.endswith('.' + tcbrowser_pc.APP_DOMAIN))
        for i in range(8):
            self.assertFalse(any(tcbrowser_pc.site_host(i).endswith(h) for h in allow if '://' not in h))
        self.assertIn(tcbrowser_pc.DESK_APP_HOST, tcbrowser_pc.stand_in_hosts(8))
        # another site than the Desk's, so its frame has a renderer of its own (the crash case)
        self.assertNotEqual(tcbrowser_pc.DESK_APP_HOST.split('.', 1)[1], tcbrowser_pc.DESK_HOST.split('.', 1)[1])
        src = (TESTING / 'tcbrowser.py').read_text(encoding='utf-8')
        # desk-tabs, app-keys, crash, and the app's frame back after the blocked-site line
        self.assertEqual(src.count("site = f'https://{self.h.DESK_APP_HOST}/p1'"), 4)
        self.assertIn('return mod, mod.stand_in_hosts(n)', src)

    def test_test_settings_pass_the_images_own_check(self):
        import tcsettings
        raw = {'desk_url': f'https://{tcbrowser_pc.DESK_HOST}/', 'web': {'sites': tcbrowser_pc.sites(8)}}
        s = tcsettings.check(raw)
        self.assertEqual([x['name'] for x in s['web']['sites']], tcbrowser_pc.NAMES)
        files = tcsettings.files(s)
        # the Web browser's policy and flags, the kiosk's policy: the files the helper changes after apply
        for rel in ('etc/thinclient-web/flags', 'etc/thinclient-web/policy/web.json',
                    'etc/chromium/policies/managed/thinclient.json', 'etc/thinclient/browser-flags'):
            self.assertIn(rel, files)
        self.assertEqual('/' + 'etc/thinclient-web/policy/web.json', tcbrowser_pc.WEB_POLICY)
        self.assertEqual('/' + 'etc/chromium/policies/managed/thinclient.json', tcbrowser_pc.KIOSK_POLICY)
        # the stand-in's popup opens after the answer, not from a key press: the kiosk policy must allow the Desk's origin
        kiosk = json.loads(files['etc/chromium/policies/managed/thinclient.json'][0])
        self.assertIn(f'https://{tcbrowser_pc.DESK_HOST}', kiosk.get('PopupsAllowedForUrls', []))
        # printing as built: the Browser never, the Desk window yes (what the keys part expects)
        self.assertIs(json.loads(files['etc/thinclient-web/policy/web.json'][0])['PrintingEnabled'], False)
        self.assertIs(json.loads(files['etc/chromium/policies/managed/thinclient.json'][0])['PrintingEnabled'], True)

    def test_names_are_neutral_and_reserved(self):
        hosts = [tcbrowser_pc.DESK_HOST] + [tcbrowser_pc.site_host(i) for i in range(8)]
        self.assertTrue(all(h.endswith('.example') for h in hosts))   # RFC 2606: never a real site
        self.assertEqual(len(set(hosts)), len(hosts))

    def test_the_firewall_names_the_helper_uses(self):
        import tcweb
        rules = tcweb.firewall_rules(1000, [443])
        self.assertIn('table inet thinclient_web {', rules)
        self.assertIn('  chain out {', rules)
        self.assertTrue(tcweb.blocked_address('127.0.0.1'))   # why the helper adds its "tc-test" rule

    def test_the_web_unit_has_the_lists_the_helper_empties(self):
        unit = (MODULE / 'rootfs/etc/systemd/system/thinclient-web.service').read_text()
        self.assertIn('IPAddressDeny=', unit)
        self.assertIn('IPAddressAllow=', unit)


class PopupAndDeskTest(unittest.TestCase):
    def test_the_popup_is_found_inside_a_closed_shadow_root(self):
        option = lambda name, on: {'attributes': ['role', 'option', 'title', name, 'aria-selected', on]}  # noqa: E731
        doc = {'children': [{'children': [{'attributes': ['style', 'all:initial'], 'shadowRoots': [
            {'children': [{'attributes': ['class', 'box', 'role', 'listbox'], 'nodeId': 9,
                           'children': [option('Site Charlie', 'false'), option('Site Bravo', 'true')]}]}]}]}]}
        box = next(n for n in tcbrowser_pc.nodes(doc) if tcbrowser_pc.attrs(n).get('role') == 'listbox')
        names = [tcbrowser_pc.attrs(n)['title'] for n in tcbrowser_pc.nodes(box)
                 if tcbrowser_pc.attrs(n).get('role') == 'option']
        self.assertEqual(names, ['Site Charlie', 'Site Bravo'])

    def test_the_desk_stand_in_greets_with_keys_1228_and_records_the_words(self):
        page = tcbrowser_pc.DESK_PAGE % {'word': 'w', 'can': json.dumps(tcbrowser_pc.DESK_CAN)}
        self.assertIn('keys-1228', tcbrowser_pc.DESK_CAN)
        self.assertIn('over-1228', tcbrowser_pc.DESK_CAN)
        self.assertIn("type: 'thinclient-over-ask', id, on: true, box", page)
        self.assertIn("'popup,width=' + box.width + ',height=' + box.height", page)
        self.assertIn("type: 'thinclient-over-ask', id, on: false", page)
        self.assertIn("/web/hide", page)
        self.assertIn("source: 'desk', type: 'hello'", page)
        self.assertIn("d.source !== 'thinclient'", page)
        self.assertIn("kind: 'desk'", page)


class WebSocketTest(unittest.TestCase):
    def pair(self):
        a, b = socket.socketpair()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        client = object.__new__(tcbrowser_pc.WS)
        server = object.__new__(tcbrowser_pc.WS)
        client.s, client.buf, client.n = a, b'', 0
        server.s, server.buf, server.n = b, b'', 0
        return client, server

    def test_masked_frames_round_trip_short_and_long(self):
        client, server = self.pair()
        for size in (10, 300, 70000):
            msg = {'id': 1, 'x': 'y' * size}
            client.send(msg)
            self.assertEqual(server.recv(), msg)

    def test_unmasked_fragmented_answer_and_skipped_events(self):
        client, server = self.pair()
        event = json.dumps({'method': 'Page.loadEventFired'}).encode()
        body = json.dumps({'id': 1, 'result': {'result': {'value': 7}}}).encode()
        half = len(body) // 2
        server.s.sendall(bytes([0x81, len(event)]) + event                            # an event first
                         + bytes([0x01, 126]) + half.to_bytes(2, 'big') + body[:half]   # then the answer in two
                         + bytes([0x80, 126]) + (len(body) - half).to_bytes(2, 'big') + body[half:])
        with mock.patch.object(client, 'send'):
            self.assertEqual(client.call('Runtime.evaluate'), {'result': {'value': 7}})


class ContractTest(unittest.TestCase):
    """The words and capabilities the stand-in Desk relies on are the thin client's own."""

    def test_the_capabilities_and_words(self):
        ext = MODULE / 'rootfs/usr/share/thinclient/consent-extension'
        link = (ext / 'desk-link.js').read_text()
        self.assertIn("can.includes('over-1228')", link)
        self.assertIn("can.includes('keys-1228')", link)
        words = re.search(r"const CTRL_WORDS = \[([^\]]*)\]", link).group(1)
        for w in ('app-next', 'ctrl-up', 'left', 'right', 'up', 'down', 'enter', 'cancel'):
            self.assertIn(f"'{w}'", words)
        content = (ext / 'content.js').read_text()
        self.assertIn("d.type !== 'thinclient-over-ask'", content)
        self.assertIn("{type: 'thinclient-over', id: d.id, ok: true}", content)
        self.assertIn("'X-Thinclient-Web-Token'", (MODULE / 'rootfs/usr/local/sbin/thinclient-web-helper').read_text())


class StripSelectorsTest(unittest.TestCase):
    """The strip's code still makes what the case reads (a renamed one fails here, not in a round)."""

    def test_tabs_and_their_x(self):
        js = (EXT / 'tabs.js').read_text()
        self.assertIn("b.setAttribute('role', 'tab')", js)
        self.assertIn("b.setAttribute('aria-selected'", js)
        self.assertIn("x.className = 'close'", js)
        self.assertIn("name.className = 'name'", js)
        self.assertIn('id="tabs"', (EXT / 'tabs.html').read_text())

    def test_the_buttons_carry_the_titles_and_greyed_state_the_case_reads(self):
        js = (EXT / 'tabs.js').read_text()
        self.assertIn("const NAV_NAMES = {back: 'Back', forward: 'Forward', reload: 'Reload'};", js)
        self.assertIn('b.title = NAV_NAMES[name];', js)       # "Reload" also while it stops a load
        self.assertIn("b.setAttribute('aria-disabled', 'true')", js)
        self.assertNotIn("createElement('h1')", js)          # no heading above the tiles


def harness(name):
    """A harness module on any system: tclib takes fcntl only for its locks, which these tests never use."""
    import importlib
    import types
    with mock.patch.dict(sys.modules, {} if HAVE_FCNTL else {'fcntl': types.ModuleType('fcntl')}):
        return importlib.import_module(name)


# The round 20261224-83990ca's answer to the tabs reading (NAV_STATE, eleven lines): bash printed its "> " prompt for
# each line of the quoted expression before the helper's answer, on the answer's own line.
PROMPTED = '> ' * 21 + json.dumps({'value': [{'name': 'Site Alpha', 'active': True, 'site': 'site-a', 'close': True,
                                              'width': 180, 'nav': {'Forward': {'shown': True, 'off': True,
                                                                                'x': 535, 'y': 19.5}}}],
                                   'url': 'chrome-extension://x/tabs.html'})


class AnswerReadingTest(unittest.TestCase):
    """The round 20261224-83990ca: "no-answer" (so 0 tabs, no active tab) for an answer that was there."""

    def test_an_answer_behind_the_shells_prompts_is_read(self):
        tcbrowser = harness('tcbrowser')
        r = tcbrowser.last_json('\n' + PROMPTED + '\n')
        self.assertEqual(r['value'][0]['site'], 'site-a')
        self.assertEqual(tcbrowser.active_tab(r['value'])['name'], 'Site Alpha')

    def test_the_last_whole_object_counts_and_a_cut_one_does_not(self):
        tcbrowser = harness('tcbrowser')
        self.assertEqual(tcbrowser.last_json('noise\n{"a": 1}\n{"b": 2}\nprompt'), {'b': 2})
        self.assertEqual(tcbrowser.last_json('{"a": 1}\n> {"b": {"c": 2}}'), {'b': {'c': 2}})
        self.assertEqual(tcbrowser.last_json('{"a": 1}\n{"b": 2'), {'a': 1})            # cut short: the one before
        self.assertEqual(tcbrowser.last_json('{"a": 1} trailing'), {'error': 'no-answer', 'text': '{"a": 1} trailing'})
        self.assertEqual(tcbrowser.last_json('')['error'], 'no-answer')

    def test_the_value_of_a_multi_line_expression_reaches_the_case(self):
        tcbrowser = harness('tcbrowser')
        pc = mock.Mock(sh=mock.Mock(return_value=PROMPTED))
        self.assertEqual(tcbrowser.tabs(pc)[0]['nav']['Forward']['x'], 535)
        cmd = pc.sh.call_args[0][0]
        self.assertIn(tcbrowser.q(tcbrowser.NAV_STATE), cmd)     # the expression itself, lines and all

    def test_the_test_shell_prints_no_continuation_prompt(self):
        tcpc = harness('tcpc')

        class Shell:
            """The test shell's socket: answers each command as bash on the serial port would."""
            def __init__(self, *_a):
                self.out, self.sent = [], []

            def connect(self, _path):
                pass

            def settimeout(self, _t):
                pass

            def close(self):
                pass

            def sendall(self, data):
                self.sent.append(data)
                text = data.decode()
                m = re.search(r"printf '\\n__%s%s__ %s\\n' (\w+) (\w+)", text)
                if m:
                    ps2 = '' if 'PS2=' in b''.join(self.sent[:-1]).decode() else '> '
                    self.out.append((ps2 * text.count('\n', 0, m.start()) + '{"value": 1}\r\n'
                                     f'\r\n__{m.group(1)}{m.group(2)}__ 0\r\n').encode())

            def recv(self, _n):
                if self.out:
                    return self.out.pop(0)
                raise socket.timeout()
        shell = Shell()
        pc = object.__new__(tcpc.PC)
        pc.console = mock.Mock(shell_ready=mock.Mock(return_value=True))
        pc.work, pc.name = '.', 'pc'
        with mock.patch.object(tcpc.socket, 'socket', lambda *a: shell), mock.patch('time.sleep'):
            if not hasattr(tcpc.socket, 'AF_UNIX'):
                tcpc.socket.AF_UNIX = 1
                self.addCleanup(delattr, tcpc.socket, 'AF_UNIX')
            answer = pc.sh("python3 x eval 9222 tabs.html '(() => {\n  return 1;\n})()'")
        self.assertIn(b'PS2=', shell.sent[0])
        self.assertEqual(answer, '{"value": 1}')


class AppKeysTest(unittest.TestCase):
    """The apps' own keys (29 December 2026): each must reach the page with its modifiers, untouched."""

    def test_the_eighteen_keys_of_mail_chat_drive_and_the_browser(self):
        tcbrowser = harness('tcbrowser')
        labels = {app: [k[1] for k in tcbrowser.APP_KEYS if k[0] == app] for app in ('mail', 'chat', 'drive')}
        self.assertEqual(labels, {'mail': ['C', 'R', 'A', 'Delete', '/', 'Ctrl+Enter'],
                                  'chat': ['Ctrl+K', 'Alt+Up', 'Alt+Down', 'Ctrl+Shift+U', 'Up', 'Ctrl+D', 'M'],
                                  'drive': ['Ctrl+A', 'Ctrl+C', 'Ctrl+X', 'Ctrl+V', 'Space']})
        self.assertEqual([k[0] for k in tcbrowser.RELOAD_KEYS], ['F5', 'Ctrl+R'])
        for _app, label, steps, (_code, ctrl, alt, shift) in tcbrowser.APP_KEYS:
            self.assertEqual(('down:ctrl' in steps, 'down:alt' in steps, 'down:shift' in steps), (ctrl, alt, shift), label)

    def test_reached_stopped_and_missing(self):
        tcbrowser = harness('tcbrowser')
        want = ('KeyK', True, False, False)
        key = {'kind': 'key', 'code': 'KeyK', 'ctrl': True, 'alt': False, 'shift': False, 'dp': False}
        self.assertEqual(tcbrowser.app_key_verdict([key], want), 'reached')
        self.assertEqual(tcbrowser.app_key_verdict([dict(key, dp=True)], want), 'stopped')
        self.assertEqual(tcbrowser.app_key_verdict([dict(key, ctrl=False)], want), 'missing')
        self.assertEqual(tcbrowser.app_key_verdict([dict(key, kind='desk')], want), 'missing')

    def test_the_site_page_records_shift_and_a_stopped_default(self):
        self.assertIn('shift: !!e.shiftKey, dp: !!e.defaultPrevented', tcbrowser_pc.PAGE)

    def test_typing_in_a_field_and_the_reload_keys_run_with_the_app_keys(self):
        src = (TESTING / 'tcbrowser.py').read_text(encoding='utf-8')
        part = src[src.index('    def app_keys(self):'):src.index('    def reload_keys(self):')]
        self.assertIn('self.typing_keys()', part)
        self.assertIn('self.reload_keys()', part)
        self.assertIn("('app-keys', b.app_keys)", src)


class DeskPlaceTest(unittest.TestCase):
    """Review of 30 December 2026: a Desk frame case passes only once the frame is proved to have the keyboard."""

    def place(self, where, events=(), active=''):
        tcbrowser = harness('tcbrowser')
        b = object.__new__(tcbrowser.Browser)
        b.p, b.h = mock.Mock(), tcbrowser_pc
        clicks = []

        def js(_p, _port, _page, expr):
            return {'x': 100, 'y': 200} if 'getBoundingClientRect' in expr else active
        with mock.patch.object(tcbrowser, 'js', js), \
                mock.patch.object(tcbrowser, 'pcj', lambda *a, **k: clicks.append(a[1:])), \
                mock.patch.object(tcbrowser, 'ev_mark', lambda p: 0), \
                mock.patch.object(tcbrowser, 'events_since', lambda p, m: (list(events), 0)), \
                mock.patch('time.sleep'):
            return b.desk_place(9223, 'desk.tcdesk.example', where), clicks

    def test_the_apps_frame_must_record_the_click_from_its_own_host(self):
        own = {'kind': 'click', 'host': tcbrowser_pc.DESK_APP_HOST}
        self.assertEqual(self.place('site', [own])[0], '')
        self.assertIn('recorded no click', self.place('site', [])[0])
        self.assertIn('recorded no click', self.place('site', [dict(own, host='www.tcsitea.example')])[0])
        self.assertIn('recorded no click', self.place('site', [dict(own, kind='key')])[0])

    def test_a_frame_without_scripts_must_be_the_desks_active_element(self):
        for where in ('mail', 'own'):
            self.assertEqual(self.place(where, active=where)[0], '')
            self.assertIn('the keyboard is not in the frame', self.place(where, active='')[0])
        self.assertEqual(self.place('desk')[0], '')

    def test_every_frame_case_says_look_without_the_proof(self):
        src = (TESTING / 'tcbrowser.py').read_text(encoding='utf-8')
        for start, end in (('    def desk_tabs_in(', '    def desk_tabs_old('),
                           ('    def desk_tabs_old(', '    # ------------------------------------------------------------ 5c'),
                           ('    def app_keys(self):', '    def reload_keys(self):'),
                           ('    def crash_keys(self):', '    def crash_try(')):
            part = src[src.index(start):src.index(end)]
            self.assertIn('not_there = self.desk_place(', part, start)
            self.assertIn("LOOK, f'harness: {not_there}')", part, start)

    def test_a_failed_reading_of_the_record_raises(self):
        """Review of 30 December 2026: a mark of 0 or an empty list from a failed reading made old events new."""
        tcbrowser = harness('tcbrowser')
        for bad in ({'error': 'no-answer', 'text': ''}, {}, {'total': 'x'}, {'total': 3, 'events': 'x'}):
            with mock.patch.object(tcbrowser, 'pcj', lambda *a, **k: dict(bad)):
                self.assertRaises(RuntimeError, tcbrowser.ev_mark, None)
                self.assertRaises(RuntimeError, tcbrowser.events_since, None, 0)
        with mock.patch.object(tcbrowser, 'pcj', lambda *a, **k: {'total': 5, 'events': [{'kind': 'key'}]}):
            self.assertEqual(tcbrowser.ev_mark(None), 5)
            self.assertEqual(tcbrowser.events_since(None, 4), ([{'kind': 'key'}], 5))

    def test_a_recording_never_proved_counts_no_no_key(self):
        """Review of 30 December 2026: a failed reading now leaves the recording None (never proved), which "is False"
        let through to PASS."""
        tcbrowser = harness('tcbrowser')
        b = object.__new__(tcbrowser.Browser)
        for recording in (None, False):
            b.recording = recording
            self.assertEqual(b.no_key_note([])[0], tcbrowser.LOOK, recording)
        b.recording = True
        self.assertEqual(b.no_key_note([])[0], tcbrowser.PASS)
        self.assertEqual(b.no_key_note([{'key': 'k'}])[0], tcbrowser.FAIL)
        src = (TESTING / 'tcbrowser.py').read_text(encoding='utf-8')
        self.assertIn("'over click-outside', FAIL if why2 else (LOOK if self.recording is not True else PASS)", src)
        self.assertNotIn('recording is False', src)

    def blocked(self, click=None, active='site', events=(), recording=True, record_ok=True):
        tcbrowser = harness('tcbrowser')
        b = object.__new__(tcbrowser.Browser)
        b.p, b.h, b.recording = mock.Mock(), tcbrowser_pc, recording
        b.sites = tcbrowser_pc.sites(2)
        b.names = {s['id']: s['name'] for s in b.sites}
        said = []
        b.result = lambda name, verdict, text: said.append((name, verdict, text))

        def js(_p, _port, _page, expr):
            return {'x': 100, 'y': 200} if 'getBoundingClientRect' in expr else active

        def pcj(_p, cmd, *a, **k):
            if cmd == 'click':
                return {'clicked': [100, 200]} if click is None else click
            if not record_ok:
                return {'error': 'no-answer'}
            return {'total': 1, 'events': list(events)}
        with mock.patch.object(tcbrowser, 'js', js), mock.patch.object(tcbrowser, 'pcj', pcj), \
                mock.patch('time.sleep'):
            b.desk_blocked_site(9223, 'desk.tcdesk.example')
        self.assertEqual(said[-1][0], 'desk-tabs blocked-site')
        return said[-1][1:]

    def test_the_blocked_site_line_needs_the_click_the_keyboard_and_the_record(self):
        tcbrowser = harness('tcbrowser')
        self.assertEqual(self.blocked()[0], tcbrowser.PASS)
        site = {'kind': 'key', 'host': tcbrowser_pc.site_host(0)}
        self.assertEqual(self.blocked(events=[site])[0], tcbrowser.FAIL)
        self.assertEqual(self.blocked(events=[dict(site, host=tcbrowser_pc.DESK_APP_HOST)])[0], tcbrowser.PASS)
        for kw in ({'click': {'error': 'no-page'}}, {'active': ''}, {'record_ok': False}, {'recording': None},
                   {'recording': False}):
            self.assertEqual(self.blocked(**kw)[0], tcbrowser.LOOK, kw)

    def test_a_web_window_site_in_a_desk_frame_and_the_real_desks_errors(self):
        src = (TESTING / 'tcbrowser.py').read_text(encoding='utf-8')
        self.assertIn('self.desk_blocked_site(port, page)', src)
        self.assertIn("'desk-tabs blocked-site', FAIL if got else PASS", src)
        self.assertIn("self.result('desk-real errors', LOOK if errs else PASS", src)


class CrashKeysTest(unittest.TestCase):
    """29 December 2026: the Desk's keys after the renderer with the keyboard crashed, with no click and after one."""

    def test_the_helper_crashes_a_page_without_waiting_for_an_answer(self):
        src = (TESTING / 'tcbrowser_pc.py').read_text(encoding='utf-8')
        body = src[src.index('def crash(port, match):'):src.index('def attrs(node):')]
        self.assertIn("'method': 'Page.crash'", body)
        self.assertIn('ws.send(', body)
        self.assertNotIn("ws.call('Page.crash'", body)   # a dead renderer never answers
        self.assertIn("if cmd == 'crash':", src)
        self.assertIn('page(port, match, frames=True)', body)   # another site's frame is a target of its own

    def run_crash(self, events, fail_enable=False):
        """crash() against a stand-in DevTools: EVENTS come after Page.crash; what it printed."""
        sent, said = [], []

        class FakeWS:
            def __init__(self, *_a, **_k):
                self.buf, self.s, self.queue = b'', None, []

            def call(self, method, params=None):
                if fail_enable:
                    raise RuntimeError('DevTools closed the connection')
                sent.append(('call', method))
                return {}

            def send(self, obj):
                sent.append(('send', obj['method']))
                self.queue = list(events)
                self.buf = b'x' if self.queue else b''

            def recv(self):
                msg = self.queue.pop(0)
                self.buf = b'x' if self.queue else b''
                return msg
        target = {'webSocketDebuggerUrl': 'ws://127.0.0.1:9223/devtools/page/1', 'url': 'https://x/p1', 'type': 'iframe'}
        with mock.patch.object(tcbrowser_pc, 'WS', FakeWS), \
                mock.patch.object(tcbrowser_pc, 'page', lambda *a, **k: target), \
                mock.patch.object(tcbrowser_pc.select, 'select', lambda *a: ([], [], [])), \
                mock.patch.object(tcbrowser_pc.time, 'time', mock.Mock(side_effect=[0, 0, 1, 2, 9, 9, 9])), \
                mock.patch.object(tcbrowser_pc, 'out', said.append):
            tcbrowser_pc.crash(9223, 'https://x/p1')
        return sent, said[-1]

    def test_crashed_only_on_the_browsers_own_word(self):
        """Review of 30 December 2026: a crash case could pass with no crash; "crashed" needs Inspector.targetCrashed."""
        sent, said = self.run_crash([{'method': 'Inspector.detached'}, {'method': 'Inspector.targetCrashed'}])
        self.assertEqual(sent, [('call', 'Inspector.enable'), ('send', 'Page.crash')])
        self.assertEqual(said, {'crashed': 'https://x/p1', 'type': 'iframe'})
        _sent, said = self.run_crash([])            # silence
        self.assertEqual(said.get('error'), 'no-crash-event')
        self.assertNotIn('crashed', said)
        _sent, said = self.run_crash([], fail_enable=True)
        self.assertEqual(said.get('error'), 'no-crash-event')

    def test_no_crash_gives_look_not_pass(self):
        src = (TESTING / 'tcbrowser.py').read_text(encoding='utf-8')
        part = src[src.index('    def crash_try('):src.index('    # ------------------------------------------------------------ 6 ')]
        self.assertIn("if 'crashed' not in crashed:", part)
        self.assertIn("LOOK, f'harness: the renderer was not crashed", part)

    def test_frames_are_targets_only_when_asked(self):
        lst = [{'type': 'page', 'url': 'https://a/'}, {'type': 'iframe', 'url': 'https://b/p1'}]

        class R:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps(lst).encode()
        with mock.patch.object(tcbrowser_pc.urllib.request, 'urlopen', lambda *a, **k: R()):
            self.assertEqual([t['type'] for t in tcbrowser_pc.targets(9223)], ['page'])
            self.assertEqual([t['type'] for t in tcbrowser_pc.targets(9223, frames=True)], ['page', 'iframe'])

    def test_the_real_desk_says_its_errors_when_its_home_tabs_do_not_come(self):
        src = (TESTING / 'tcbrowser_pc.py').read_text(encoding='utf-8')
        self.assertIn("if cmd == 'load':", src)
        body = src[src.index('def load(port, match, url, seconds):'):src.index('def attrs(node):')]
        for event in ('Runtime.exceptionThrown', 'Runtime.consoleAPICalled', 'Log.entryAdded'):
            self.assertIn(event, body)
        case = (TESTING / 'tcbrowser.py').read_text(encoding='utf-8')
        part = case[case.index('    def desk_real(self):'):case.index('    def real_state(self, host):')]
        self.assertIn("pcj(p, 'load', KIOSK_PORT, host", part)
        self.assertIn('DESK_REAL_PROBE', part)

    def test_both_windows_both_ways_and_last_of_the_parts(self):
        src = (TESTING / 'tcbrowser.py').read_text(encoding='utf-8')
        part = src[src.index('    def crash_keys(self):'):src.index('    def crash_try(')]
        self.assertIn("for how in ('no-click', 'click'):", part)
        self.assertIn("self.crash_try('browser'", part)
        self.assertIn("self.crash_try('desk'", part)
        self.assertIn("('narrow', b.narrow), ('crash', b.crash_keys)):", src)


class ImageInPcTest(unittest.TestCase):
    """Before any case the run records the image as the running PC has it (reviewer, 29 December 2026)."""

    def test_the_build_id_and_build_info_are_read_from_the_pcs_output(self):
        tcbrowser = harness('tcbrowser')
        out = 'echo noise\nTCV=20261224-39b87bb\nTCI="version": "20261224-39b87bb"\n# '
        self.assertEqual(tcbrowser.image_in_pc(out), {'version': '20261224-39b87bb', 'info': '20261224-39b87bb'})
        self.assertEqual(tcbrowser.image_in_pc('TCV=\nTCI=\n'), {'version': '', 'info': ''})
        self.assertIn('/run/live/medium/version', tcbrowser.IMAGE_IN_PC)

    def test_no_case_runs_before_the_image_line(self):
        src = (TESTING / 'tcbrowser.py').read_text(encoding='utf-8')
        body = src[src.index('def browser(run, case'):]
        self.assertLess(body.index("f'{case} image'"), body.index('b.setup()'))
        self.assertIn("if not seen['version']:\n            return", body)


class FindBarTest(unittest.TestCase):
    """Ctrl+F's find bar read from the page's side (the screen reading never read its "1/1"), before Ctrl+F and after
    Esc only: a DevTools reading while the bar is open makes Chromium drop the found word's selection (round
    20261224-39b87bb)."""

    def test_open_with_the_word_then_closed_after_esc(self):
        tcbrowser = harness('tcbrowser')
        st, detail = tcbrowser.find_verdict('tcfindword', {'focus': True, 'sel': ''},
                                            {'focus': True, 'sel': 'tcfindword'}, [])
        self.assertEqual(st, tcbrowser.PASS, detail)

    def test_no_bar_the_page_got_the_word(self):
        tcbrowser = harness('tcbrowser')
        st, detail = tcbrowser.find_verdict('tcfindword', {'focus': True, 'sel': ''}, {'focus': True, 'sel': ''},
                                            list('tcfindword'))
        self.assertEqual(st, tcbrowser.FAIL)
        self.assertIn('the page got the keys tcfindword', detail)
        self.assertIn('not found', detail)

    def test_the_bar_stays_after_esc(self):
        tcbrowser = harness('tcbrowser')
        st, detail = tcbrowser.find_verdict('tcfindword', {'focus': True, 'sel': ''}, {'focus': False, 'sel': ''}, [])
        self.assertEqual(st, tcbrowser.FAIL)
        self.assertIn('did not get the keyboard back', detail)
        self.assertNotIn('not open', detail)

    def test_a_page_without_the_keyboard_cannot_say(self):
        tcbrowser = harness('tcbrowser')
        st, _ = tcbrowser.find_verdict('w', {'focus': False}, {'focus': True, 'sel': 'w'}, [])
        self.assertEqual(st, tcbrowser.LOOK)
        self.assertEqual(tcbrowser.find_verdict('w', None, None, [])[0], tcbrowser.LOOK)

    def test_the_page_is_not_read_while_the_bar_is_open(self):
        source = (TESTING / 'tcbrowser.py').read_text(encoding='utf-8')
        body = source[source.index('    def window_keys(self, window):'):]
        between = body[body.index("'tap:f'"):body.index("['tap:esc']")]
        self.assertNotIn('js(', between)

    def test_the_second_page_is_reached_by_a_click_on_its_link(self):
        # Chromium's history skips a page a script left without the person's click or key, so Back after a
        # location.href from DevTools found nothing behind (round 20261224-39b87bb); a person clicks the link.
        source = (TESTING / 'tcbrowser.py').read_text(encoding='utf-8')
        body = source[source.index('    def buttons(self):'):source.index('    def narrow(self):')]
        self.assertNotIn("location.href = ", body)
        self.assertIn('NEXT_LINK', body)
        self.assertIn("pcj(p, 'click', WEB_PORT, self.site_page(b)", body)
        self.assertIn('id="next" href="/p2"', (TESTING / 'tcbrowser_pc.py').read_text(encoding='utf-8'))

    def test_the_words_keys_from_a_site_and_the_desk(self):
        tcbrowser = harness('tcbrowser')
        evs = [{'kind': 'key', 'key': 'f', 'ctrl': True},                  # Ctrl+F itself
               {'kind': 'key', 'key': 'Control', 'ctrl': True},
               {'kind': 'key', 'key': 't', 'ctrl': False},
               {'kind': 'desk', 'type': 'keydown', 'key': 'c', 'ctrl': False},
               {'kind': 'desk', 'type': 'key', 'key': 'down'},             # a word the thin client posted
               {'kind': 'click', 'key': ''}]
        self.assertEqual(tcbrowser.word_keys(evs, 'tcfindword'), ['t', 'c'])


class HelperMarkTest(unittest.TestCase):
    """The round 20261224-83990ca: mark said "a bytes-like object is required, not 'str'" (a path given to tcmark.Font,
    which takes the font's bytes)."""

    def run_mark(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            tcbrowser_pc.mark()
        return json.loads(buf.getvalue())

    def test_the_tile_from_a_real_font_file(self):
        import tcmark
        font = next((f for f in tcmark.FONTS + ('C:/Windows/Fonts/arialbd.ttf',
                                                '/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf')
                     if Path(f).exists()), None)
        if not font:
            self.skipTest('no TrueType font on this computer')
        real = tcmark.Font.load
        with mock.patch.object(tcmark.Font, 'load', lambda paths=(font,): real((font,))):
            r = self.run_mark()
        self.assertNotIn('error', r)
        self.assertEqual((r['w'], r['h']), (r['want_w'], r['want_h']))
        self.assertIn('(sample.person@example.com)', r['line'])        # kept (owner, 28 December 2026)
        self.assertEqual(r['unset_strength'], 1)

    def test_no_font_is_said_not_an_error(self):
        import tcmark
        with mock.patch.object(tcmark.Font, 'load', side_effect=tcmark.FontError('no font found')):
            r = self.run_mark()
        self.assertNotIn('w', r)
        self.assertEqual(r['strength_default'], 1)


class WarningBarTest(unittest.TestCase):
    def test_no_warning_bar_over_the_strip_for_the_tests_flag(self):
        src = (TESTING / 'tcbrowser_pc.py').read_text(encoding='utf-8')
        self.assertIn("'--ignore-certificate-errors'", src)
        self.assertIn("'CommandLineFlagSecurityWarningsEnabled': False", src)


@unittest.skipUnless(HAVE_FCNTL, 'the harness runs on Linux')
class CaseTest(unittest.TestCase):
    def test_agreed_titles_and_constants(self):
        import tcbrowser
        self.assertEqual(tcbrowser.NAV_TITLES, ('Back', 'Forward', 'Reload'))
        self.assertEqual(tcbrowser.SEL_TAB, '#tabs [role=tab]')
        self.assertEqual(tcbrowser.MARK_STRENGTH, 1)
        self.assertIs(tcbrowser.EXPECT_NO_FLIP, True)
        self.assertFalse(hasattr(tcbrowser, 'OVER_VERB'))   # the guessed request shape is gone
        self.assertEqual(tcbrowser.MARK_OPACITY_1, 0.07)
        self.assertEqual(tcbrowser.WEB_PORT, tcbrowser_pc.WEB_PORT)
        self.assertEqual(tcbrowser.KIOSK_PORT, tcbrowser_pc.KIOSK_PORT)

    def test_last_json_and_quoting(self):
        import tcbrowser
        self.assertEqual(tcbrowser.last_json('noise\n{"a": 1}\n{"b": 2}\nprompt'), {'b': 2})
        self.assertEqual(tcbrowser.last_json('nothing')['error'], 'no-answer')
        self.assertEqual(tcbrowser.q("it's"), "'it'\\''s'")

    def test_in_the_full_round_and_the_tier_table(self):
        import tccases
        import tiers
        self.assertIn('browser', tccases.expand(tccases.FULL_ORDER))
        self.assertIn('browser', tccases.DEFAULT_SECS)
        self.assertEqual(tccases.OWN_MEMORY['browser'], 3072)
        d = tiers.decide(['integrations/thinclient/rootfs/usr/share/thinclient/web-extension/keys.js'], tiers.load())
        self.assertIn('browser', d['cases'])

    def test_key_steps_become_qmp_events(self):
        import tcpc
        pc = object.__new__(tcpc.PC)
        sent = []
        with mock.patch.object(tcpc.PC, 'qmp', lambda self, cmds, timeout=10: sent.append(cmds)), \
                mock.patch('time.sleep'):
            pc.key_events(['down:ctrl', 'tap:tab', 'sleep:0.5', 'up:ctrl'])
        downs = [[(e['data']['key']['data'], e['data']['down']) for c in cmds for e in c['arguments']['events']]
                 for cmds in sent]
        self.assertEqual(downs, [[('ctrl', True)], [('tab', True), ('tab', False)], [('ctrl', False)]])


if __name__ == '__main__':
    unittest.main()
