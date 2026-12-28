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
