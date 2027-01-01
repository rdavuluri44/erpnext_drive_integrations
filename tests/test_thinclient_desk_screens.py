"""The desks of a multi-desk PC after the desks' keys service was removed (owner, 19 December 2026: "i wanted that
undone completely at the server level and at the client level", "go, remove it completely"), and the desk screens of
the same day ("go A, texts fine"):

- each desk enrols with its own approval code; nothing of the desks' keys service is left (server or thin client), and
  a settings file or kept copy that still carries host.desk_keys passes with the value left out;
- a desk's approval page: "This desk needs an administrator's approval. Send this code to your administrator.";
- under "Desk N: press any key on the keyboard for this screen.": "Then this desk shows its approval code.", only
  while that desk has not joined (the desk says so over its channel; the PC keeps a mark on TC_DESKS);
- desk node names <PC's node name>-d<N>, asked of the PC over the channel, its own name after 30 seconds without one;
- one code per desk: a restarted join waits on the approval already asked for.

tailscale, sway and QEMU are faked; the image's own files are imported for real. Written with AI assistance (Claude
Code)."""
import importlib.machinery
import importlib.util
import json
import os
import re
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
SBIN = RFS / 'usr/local/sbin'
HS = ROOT / 'integrations' / 'headscale'
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
os.environ.setdefault('THINCLIENT_LIB', str(LIB))

import tcdesks  # noqa: E402
import tchost  # noqa: E402
import tcsettings  # noqa: E402

DESK_TEXT = "This desk needs an administrator's approval."
SEND_TEXT = 'Send this code to your administrator.'
HINT_TEXT = 'Then this desk shows its approval code.'


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Removed(unittest.TestCase):
    """Nothing of the desks' keys service is left, on the server or on the thin client."""

    def test_the_files_are_gone(self):
        for path in (HS / 'thinclient_desks.py', HS / 'systemd/headscale-thinclient-desks.service',
                     RFS / 'etc/systemd/system/thinclient-desks-sync.service', ROOT / 'tests/test_thinclient_desk_keys.py'):
            self.assertFalse(path.exists(), path)

    def test_no_port_no_policy_line_no_host_entry(self):
        for name in ('policy.hujson', 'signin-gate-nginx.conf', 'signin-gate.compose.yml'):
            text = (HS / name).read_text(encoding='utf-8')
            self.assertNotIn('8088', text, name)
            self.assertNotIn('desk-keys', text, name)
            self.assertNotIn('DESK_KEYS', text, name)

    def test_the_thin_client_has_no_part_of_it(self):
        found = []
        for path in RFS.rglob('*'):
            if path.is_file() and path.suffix not in ('.png', '.svg', '.woff2', '.ttf', '.ico'):
                try:
                    text = path.read_text(encoding='utf-8')
                except (UnicodeDecodeError, OSError):
                    continue
                for word in ('desk_keys', 'desks-sync', 'desks_sync', 'keys_from_host', 'DESK_KEYS', 'DESK_SYNC',
                             'thinclient_desks', 'key_ask', 'keys_round', 'tc_desk_keys', 'desk_join(', 'JOIN_WANTED'):
                    if word in text:
                        found.append((path.relative_to(RFS).as_posix(), word))
        # the one name kept on purpose: tcsettings.RETIRED, so a file that still carries the setting passes
        self.assertEqual(found, [('usr/local/lib/thinclient/tcsettings.py', 'desk_keys')])
        unit = (RFS / 'etc/systemd/system/thinclient-tailnet.service').read_text(encoding='utf-8')
        self.assertNotIn('desks-sync', unit)

    def test_a_file_or_kept_copy_that_still_carries_the_setting_passes_without_it(self):
        self.assertNotIn('desk_keys', tcsettings.DEFAULTS['host'])
        for value in (True, False):
            out = tcsettings.check({'host': {'desk_keys': value, 'desks_max': 3}})
            self.assertNotIn('desk_keys', out['host'])
            self.assertEqual(out['host']['desks_max'], 3)
            got = tchost.checked_settings({'desk_keys': value, 'desks_max': 2})
            self.assertEqual(got['desks_max'], 2)
            self.assertNotIn('desk_keys', got)
        self.assertIsNone(tchost.checked_settings({'desks_max': 2, 'something_else': 1}), 'other names still refused')

    def test_the_desks_kernel_line_has_no_key_flag(self):
        line = tchost.desk_cmdline('boot=live quiet tc_desk_keys=1 console=tty1', 2, False)
        self.assertIn('tc_desk=2', line.split())
        self.assertIn('tc_desk_keys=1', line.split(), 'an unknown word on the host line is not ours to drop')
        self.assertNotIn('tc_desk_keys=1', tchost.desk_cmdline('boot=live quiet', 2, False).split())


class Channel(unittest.TestCase):
    def test_what_the_host_takes(self):
        self.assertEqual(tchost.parse_agent_line('{"enrol":"want"}', 1), ('enrol', 'want'))
        self.assertEqual(tchost.parse_agent_line('{"pcname":"want"}', 2), ('pcname', 'want'))
        self.assertEqual(tchost.parse_agent_line('{"joined":true}', 2), ('joined', True))
        self.assertEqual(tchost.parse_agent_line('{"joined":false}', 2), ('joined', False))
        for bad in ('{"join":"want"}', '{"joined":1}', '{"joined":"yes"}', '{"pcname":"thinclient-1"}'):
            self.assertIsNone(tchost.parse_agent_line(bad, 1), bad)

    def test_what_the_desk_takes(self):
        self.assertEqual(tcdesks.answer('{"pcname":"thinclient-71d070"}'), ('pcname', 'thinclient-71d070'))
        self.assertEqual(tcdesks.answer('{"pcname":"none"}'), ('pcname', None))
        for bad in ('{"pcname":"Bad Name"}', '{"pcname":"' + 'a' * 61 + '"}', '{"join":{"name":"x","key":"y"}}',
                    '{"pcname":3}'):
            self.assertIsNone(tcdesks.answer(bad), bad)
        self.assertEqual(tcdesks.answer('{"enrol":"none"}'), ('enrol', None))

    def test_names(self):
        self.assertEqual(tcdesks.desk_name('thinclient-71d070', 2), 'thinclient-71d070-d2')
        self.assertEqual(tcdesks.desk_name('', 2), '')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'node-name'
            self.assertEqual(tcdesks.pc_name(str(path)), '')
            path.write_text('thinclient-71d070\n', encoding='utf-8')
            self.assertEqual(tcdesks.pc_name(str(path)), 'thinclient-71d070')
            path.write_text('<script>\n', encoding='utf-8')
            self.assertEqual(tcdesks.pc_name(str(path)), '')


class DeskName(unittest.TestCase):
    """In a desk VM: its name after its PC, asked over the channel; its own name when the PC does not say."""

    def setUp(self):
        self.run = Path(tempfile.mkdtemp())
        for name in ('PCNAME_WANTED', 'PCNAME_FILE', 'ENROL_WANTED', 'ENROL_FILE'):
            mock.patch.object(tcdesks, name, str(self.run / Path(getattr(tcdesks, name)).name)).start()
        self.addCleanup(mock.patch.stopall)

    def answer_with(self, line):
        def wait():
            for _ in range(500):
                if os.path.exists(tcdesks.PCNAME_WANTED):
                    self.assertEqual(tcdesks.wanted(), ['pcname'])
                    tcdesks.take(*tcdesks.answer(line))
                    return
                threading.Event().wait(0.01)
        thread = threading.Thread(target=wait, daemon=True)
        thread.start()
        return thread

    def test_the_host_answers(self):
        self.answer_with('{"pcname":"thinclient-71d070"}')
        self.assertEqual(tcdesks.pc_name_for_desk(2, wait=5, sleep=lambda s: threading.Event().wait(0.01)),
                         'thinclient-71d070-d2')
        self.assertFalse(os.path.exists(tcdesks.PCNAME_WANTED))
        # a restarted join asks no more: the answer is kept for this start
        with mock.patch.object(tcdesks, '_write') as write:
            self.assertEqual(tcdesks.pc_name_for_desk(2, wait=0), 'thinclient-71d070-d2')
        self.assertFalse(write.called)

    def test_the_host_knows_none_or_does_not_answer(self):
        self.answer_with('{"pcname":"none"}')
        self.assertEqual(tcdesks.pc_name_for_desk(1, wait=5, sleep=lambda s: threading.Event().wait(0.01)), '')
        # P394: an answer without a name is not kept, so the join's next try asks again
        self.assertFalse(os.path.exists(tcdesks.PCNAME_FILE))
        clock = iter(range(0, 1000, 10))
        slept = []
        self.assertEqual(tcdesks.pc_name_for_desk(1, sleep=slept.append, clock=lambda: next(clock)), '')
        self.assertLessEqual(len(slept), 4, 'at most PCNAME_WAIT (30 s)')
        self.assertEqual(tcdesks.PCNAME_WAIT, 30)
        self.assertFalse(os.path.exists(tcdesks.PCNAME_WANTED))

    def test_the_desk_asks_for_it_over_its_channel(self):
        desk = load('thinclient_desk_screens_desk', SBIN / 'thinclient-desk')
        open(tcdesks.PCNAME_WANTED, 'w').close()
        self.assertIn(tchost.agent_message('pcname', 'want'), desk.wants())


class DeskJoinedState(unittest.TestCase):
    def test_joined_waiting_or_not_known(self):
        desk = load('thinclient_desk_screens_desk2', SBIN / 'thinclient-desk')
        with tempfile.TemporaryDirectory() as tmp:
            ip, flag = Path(tmp) / 'tailnet-ip', Path(tmp) / 'approval-needed'
            self.assertIsNone(desk.joined_state(str(ip), str(flag)))
            flag.write_text('', encoding='utf-8')
            self.assertIs(desk.joined_state(str(ip), str(flag)), False)
            ip.write_text('100.64.0.9\n', encoding='utf-8')
            self.assertIs(desk.joined_state(str(ip), str(flag)), True)
            with mock.patch.object(desk, 'joined_state', return_value=False), \
                    mock.patch.object(desk, 'kiosk_up_since', return_value=None):
                self.assertIn(tchost.agent_message('joined', False), desk.news())
            with mock.patch.object(desk, 'joined_state', return_value=None), \
                    mock.patch.object(desk, 'kiosk_up_since', return_value=None):
                self.assertFalse([m for m in desk.news() if b'joined' in m])


class Tailnet(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.tmp = tmp
        self.run, self.data = tmp / 'run', tmp / 'data'
        self.run.mkdir()
        self.data.mkdir()
        conf = tmp / 'tailnet.json'
        conf.write_text(json.dumps({'login_server': 'https://vpn.example.com', 'hostname_prefix': 'p281f'}),
                        encoding='utf-8')
        os.environ.update(THINCLIENT_TAILNET_CONF=str(conf), THINCLIENT_DATA=str(self.data),
                          THINCLIENT_RUN=str(self.run), THINCLIENT_CMDLINE=str(tmp / 'cmdline'))
        (tmp / 'cmdline').write_text('boot=live quiet\n', encoding='utf-8')
        self.mod = load('thinclient_tailnet_desk_screens', SBIN / 'thinclient-tailnet')
        mock.patch.object(self.mod, 'state_dir', return_value=str(self.data / 'state')).start()
        mock.patch.object(self.mod, 'firewall').start()
        mock.patch.object(self.mod, 'signin_route').start()
        mock.patch.object(self.mod, 'vault_status', return_value='open').start()
        mock.patch.object(self.mod, 'hostname', return_value='p281f-4f39a2').start()
        mock.patch.object(self.mod, 'log').start()
        mock.patch.object(self.mod.tchost, 'PC_NAME_FILE', str(self.run / 'node-name')).start()
        self.addCleanup(mock.patch.stopall)
        self.calls = []

    def fake(self, backend):
        def run(args, **kw):
            self.calls.append(list(args))
            out = b''
            if 'status' in args:
                out = json.dumps({'BackendState': backend}).encode()
            elif args[-2:] == ['ip', '-4']:
                out = b'100.100.0.22\n'
            return mock.Mock(returncode=0, stdout=out, stderr=b'')
        return run

    # -- the approval page --
    def test_a_desks_page_has_the_owners_texts_only(self):
        page = self.mod.approval_page('ABCD EFGH', 'https://desk.example.com/', '', is_desk=True)
        words = re.sub(r'<script>.*?</script>', '', page, flags=re.S)
        words = re.sub(r'<[^>]+>', '\n', words)
        lines = [line.strip() for line in words.splitlines() if line.strip()]
        self.assertEqual(lines, ['Approval needed', DESK_TEXT, SEND_TEXT, 'ABCD EFGH'])
        self.assertNotIn('stick', page)
        # with the company server's address too (a Universal Client's desk): still the desk's texts
        self.assertIn(DESK_TEXT, self.mod.approval_page('X', '', 'erp.example.com', is_desk=True))
        self.assertNotIn('erp.example.com', self.mod.approval_page('X', '', 'erp.example.com', is_desk=True))

    def test_the_pc_and_stick_pages_are_unchanged(self):
        stick = self.mod.approval_page('ABCD', '', '')
        self.assertIn("This stick needs an administrator's approval", stick)
        self.assertIn('Give this code to an administrator:', stick)
        self.assertIn('This page goes on by itself once it is approved.', stick)
        self.assertNotIn(DESK_TEXT, stick)
        first = self.mod.approval_page('ABCD', '', 'erp.example.com')
        self.assertIn("This PC needs your company administrator's approval", first)

    def test_the_page_served_in_a_desk_is_the_desks(self):
        with mock.patch.object(self.mod.tcdesks, 'desk_number', return_value=2), \
                mock.patch.object(self.mod, 'approval_page', return_value='x') as page:
            server = self.mod.serve_approval(lambda: 'ABCD')
            try:
                import urllib.request
                urllib.request.urlopen(f'http://127.0.0.1:{self.mod.APPROVAL_PORT}/', timeout=5).read()
            finally:
                server.shutdown()
                server.server_close()
        self.assertIs(page.call_args.kwargs['is_desk'], True)

    def test_the_page_stays_through_a_short_restart(self):
        page = self.mod.approval_page('ABCD', 'https://desk.example.com/', '', is_desk=True)
        self.assertIn('++gone>=3', page)
        self.assertIn('gone=0', page)
        self.assertEqual(self.mod.APPROVAL_GONE_POLLS, 3)

    # -- the desk's name after its PC --
    def test_a_desk_joins_under_its_pcs_name(self):
        with mock.patch.object(self.mod.tcdesks, 'desk_number', return_value=2), \
                mock.patch.object(self.mod.tcdesks, 'pc_name_for_desk', return_value='thinclient-71d070-d2'), \
                mock.patch.object(self.mod.subprocess, 'run', side_effect=self.fake('Stopped')):
            self.assertEqual(self.mod.cmd_up(), 0)
        up = [c for c in self.calls if 'up' in c][0]
        self.assertIn('--hostname=thinclient-71d070-d2', up)
        self.assertFalse(os.path.exists(self.run / 'node-name'), 'a desk never writes the PC name file')

    def test_a_desk_whose_pc_does_not_say_waits_and_never_takes_its_own_name(self):
        # ~~takes its own name~~ (replaced 25 December 2026, P394: a session's device is the node's name, never one
        # made from a network card): the join fails for now and is tried again 30 seconds later (Restart=on-failure)
        with mock.patch.object(self.mod.tcdesks, 'desk_number', return_value=1), \
                mock.patch.object(self.mod.tcdesks, 'pc_name_for_desk', return_value=''), \
                mock.patch.object(self.mod.subprocess, 'run', side_effect=self.fake('Stopped')):
            self.assertEqual(self.mod.cmd_up(), 1)
        self.assertEqual([c for c in self.calls if 'up' in c], [])

    def test_a_desk_that_needs_a_code_shows_its_approval_page(self):
        with mock.patch.object(self.mod.tcdesks, 'desk_number', return_value=1), \
                mock.patch.object(self.mod.tcdesks, 'pc_name_for_desk', return_value='thinclient-71d070-d1'), \
                mock.patch.object(self.mod.subprocess, 'run', side_effect=self.fake('NeedsLogin')), \
                mock.patch.object(self.mod, 'wait_for_approval', return_value=True) as approval:
            self.assertEqual(self.mod.cmd_up(), 0)
        base, server = approval.call_args.args
        self.assertIn('--hostname=thinclient-71d070-d1', base)
        self.assertEqual(server, 'https://vpn.example.com')

    def test_the_pc_keeps_its_node_name_for_its_desks(self):
        with mock.patch.object(self.mod.tcdesks, 'desk_number', return_value=0), \
                mock.patch.object(self.mod.subprocess, 'run', side_effect=self.fake('Stopped')):
            self.assertEqual(self.mod.cmd_up(), 0)
        self.assertEqual((self.run / 'node-name').read_text(encoding='utf-8'), 'p281f-4f39a2\n')

    # -- one code per desk --
    def waiting(self, auth='https://vpn.example.com/register/hskey-authreq-ABCDEFGH', after_running=2):
        """tailscaled's status: waiting with the code, then Running after a few reads."""
        reads = {'n': 0}

        def status():
            reads['n'] += 1
            if reads['n'] > after_running:
                return {'BackendState': 'Running'}
            return {'BackendState': 'NeedsLogin', 'AuthURL': auth}
        return status

    def approval(self, base, server='https://vpn.example.com', status=None, flag=True):
        if flag:
            (self.run / 'approval-needed').write_text('', encoding='utf-8')
        page = mock.Mock()
        with mock.patch.object(self.mod, 'status', side_effect=status or self.waiting()), \
                mock.patch.object(self.mod.subprocess, 'Popen') as popen, \
                mock.patch.object(self.mod, 'serve_approval', return_value=page), \
                mock.patch.object(self.mod, 'announcer', return_value=threading.Event()), \
                mock.patch.object(self.mod, 'kiosk') as kiosk, \
                mock.patch.object(self.mod.time, 'sleep'):
            popen.return_value.poll.return_value = None
            ok = self.mod.wait_for_approval(base, server)
        return ok, popen, kiosk

    def base(self, name):
        return [self.mod.TAILSCALE, '--socket', self.mod.SOCKET, 'up', f'--hostname={name}',
                '--login-server=https://vpn.example.com', '--timeout=90s']

    def test_a_first_wait_asks_and_notes_what_it_waits_for(self):
        noted = []
        with mock.patch.object(self.mod, 'note_pending', side_effect=lambda s, n: noted.append((s, n))):
            ok, popen, kiosk = self.approval(self.base('thinclient-71d070-d1'), flag=False)
        self.assertTrue(ok)
        self.assertEqual(popen.call_count, 1)
        self.assertEqual(noted, [('https://vpn.example.com', 'thinclient-71d070-d1')])
        self.assertEqual(kiosk.call_args_list[0].args, (True,))
        self.assertFalse(os.path.exists(self.mod.PENDING_JOIN), 'done: the note is removed')

    def test_a_restarted_join_waits_on_the_same_code(self):
        self.mod.note_pending('https://vpn.example.com', 'thinclient-71d070-d1')
        ok, popen, kiosk = self.approval(self.base('thinclient-71d070-d1'), status=self.waiting(after_running=4))
        self.assertTrue(ok)
        self.assertFalse(popen.called, 'no second request, so no second code')
        self.assertNotIn(mock.call(True), kiosk.call_args_list, 'the browser is not restarted')

    def test_another_server_or_name_asks_anew(self):
        for server, name in (('https://other.example.com', 'thinclient-71d070-d1'),
                             ('https://vpn.example.com', 'p281f-4f39a2')):
            self.mod.note_pending(server, name)
            ok, popen, _kiosk = self.approval(self.base('thinclient-71d070-d1'))
            self.assertEqual(popen.call_count, 1, (server, name))

    def test_an_earlier_request_that_is_gone_is_asked_anew(self):
        self.mod.note_pending('https://vpn.example.com', 'thinclient-71d070-d1')
        reads = iter([{'BackendState': 'NeedsLogin', 'AuthURL': 'https://vpn.example.com/register/hskey-authreq-AAAA'},
                      {'BackendState': 'NeedsLogin'}, {'BackendState': 'NeedsLogin', 'AuthURL':
                      'https://vpn.example.com/register/hskey-authreq-BBBB'}] + [{'BackendState': 'Running'}] * 5)
        ok, popen, _kiosk = self.approval(self.base('thinclient-71d070-d1'), status=lambda: next(reads))
        self.assertTrue(ok)
        self.assertEqual(popen.call_count, 1)

    def test_the_pending_code_only_while_tailscaled_still_waits(self):
        self.mod.note_pending('https://vpn.example.com', 'n1')
        url = 'https://vpn.example.com/register/hskey-authreq-ABCDEFGH'
        self.assertEqual(self.mod.pending_code('https://vpn.example.com', 'n1',
                                               {'BackendState': 'NeedsLogin', 'AuthURL': url}), 'ABCD EFGH')
        self.assertEqual(self.mod.pending_code('https://vpn.example.com', 'n1', {'BackendState': 'Running'}), '')
        self.assertEqual(self.mod.pending_code('https://vpn.example.com', 'n2',
                                               {'BackendState': 'NeedsLogin', 'AuthURL': url}), '')
        os.unlink(self.mod.PENDING_JOIN)
        self.assertEqual(self.mod.pending_code('https://vpn.example.com', 'n1',
                                               {'BackendState': 'NeedsLogin', 'AuthURL': url}), '')

    def test_the_cause_a_settings_change_restarts_the_join(self):
        settings = (SBIN / 'thinclient-settings').read_text(encoding='utf-8')
        self.assertIn("'tailnet': [['systemctl', '--no-block', 'restart', 'thinclient-tailnet.service'],", settings)
        files = tcsettings.files(tcsettings.check({}))
        self.assertEqual(files['etc/thinclient/tailnet.json'][1], 'tailnet')


class HintBar(unittest.TestCase):
    def test_when_the_line_shows(self):
        P = tchost.PRESS_KEY
        self.assertTrue(tchost.hint_wanted(P, 'starting', False))
        self.assertTrue(tchost.hint_wanted(P, 'running', False))
        self.assertFalse(tchost.hint_wanted(P, 'running', True), 'joined: no line')
        self.assertFalse(tchost.hint_wanted(P, 'failed', False), 'not over "could not start"')
        self.assertFalse(tchost.hint_wanted(tchost.PLUG_KEYBOARD, 'running', False))
        self.assertFalse(tchost.hint_wanted('', 'running', False))

    def test_the_text_and_its_size(self):
        self.assertEqual(tchost.TEXT_PRESS_KEY_HINT, HINT_TEXT)
        self.assertEqual(tchost.bar_text(tchost.hint_line(2, True, 1920)), HINT_TEXT)
        self.assertEqual(tchost.bar_text(tchost.hint_line(2, False, 1920)), '')
        prompt = json.loads(tchost.bar_line(2, tchost.PRESS_KEY, 1024).rstrip(','))[0]['full_text']
        hint = json.loads(tchost.hint_line(2, True, 1024).rstrip(','))[0]['full_text']
        self.assertEqual(re.search(r'size="(\d+)"', prompt).group(1), re.search(r'size="(\d+)"', hint).group(1))

    def test_its_own_bar_just_under_the_prompt(self):
        text = tchost.sway_config({1: 'DP-1', 2: 'HDMI-A-1'}, {'DP-1': (2560, 1440)})
        for desk in (1, 2):
            self.assertIn(f'  id desk{desk}hint', text)
            self.assertIn(f'status_command /usr/local/sbin/thinclient-host hint {desk} ', text)
        height = tchost.hint_bar_height(1, 2560, 1440)
        self.assertIn(f'  height {height}', text)
        centre = 1440 - height / 2            # the hint bar is at the bottom; its line is centred in it
        self.assertGreater(centre, 1440 / 2)
        self.assertLess(centre - 1440 / 2, 100, 'about one and a half lines under the prompt')


@unittest.skipUnless(os.name == 'posix', 'thinclient-host needs a POSIX system')
class Host(unittest.TestCase):
    def setUp(self):
        self.host = load('thinclient_host_desk_screens', SBIN / 'thinclient-host')
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / 'desks').mkdir()
        (self.tmp / 'run').mkdir()
        self.said = []
        mock.patch.object(self.host, 'log', lambda *a: self.said.append(' '.join(map(str, a)))).start()
        mock.patch.object(self.host.tchost, 'DESKS_MOUNT', str(self.tmp / 'desks')).start()
        mock.patch.object(self.host, 'RUN', str(self.tmp / 'run')).start()
        self.sway = []
        mock.patch.object(self.host, 'swaymsg', lambda *w: self.sway.append(' '.join(w))).start()
        self.addCleanup(mock.patch.stopall)

    def host_object(self):
        host = self.host.Host.__new__(self.host.Host)
        host.desks, host.want, host.seats, host.devices, host.laptop = 2, {1: 'run', 2: 'run'}, {}, [], False
        host.asking, host.outputs, host.hint_due = None, {}, {}
        host.ready, host.failed, host.hello, host.stopping = set(), set(), set(), {}
        host.told = []
        host.tell = lambda desk, kind, value: host.told.append((desk, kind, value))
        return host

    def test_the_pc_tells_a_desk_its_node_name(self):
        host = self.host_object()
        with mock.patch.object(self.host.tcdesks, 'pc_name', return_value='thinclient-71d070'):
            host.message(2, '{"pcname":"want"}')
        with mock.patch.object(self.host.tcdesks, 'pc_name', return_value=''):
            host.message(1, '{"pcname":"want"}')
        self.assertEqual(host.told, [(2, 'pcname', 'thinclient-71d070'), (1, 'pcname', 'none')])

    def test_a_join_ask_is_not_taken(self):
        host = self.host_object()
        host.message(1, '{"join":"want"}')
        self.assertEqual((host.told, self.said), ([], []))

    def test_the_line_under_the_prompt_follows_the_desks_join(self):
        host = self.host_object()
        free = {'kind': 'keyboard', 'usb': '1-2', 'event': 'event3', 'bus': 1, 'addr': 2}
        with mock.patch.object(self.host.tchost, 'asking_desk', return_value=1), \
                mock.patch.object(self.host.tchost, 'free_keyboards', return_value=[free]):
            self.host.write_state(1, 'running')
            host.prompts()
            self.assertTrue(self.host.hint_shown(1))
            self.assertIn('bar desk1hint mode invisible', self.sway)
            self.assertIn(1, host.hint_due)
            host.message(1, '{"joined":true}')
            self.assertTrue(os.path.exists(self.tmp / 'desks' / 'desk1-joined'))
            self.assertFalse(self.host.hint_shown(1), 'joined: the line goes')
            self.assertNotIn(1, host.hint_due)
            host.message(1, '{"joined":false}')
            self.assertFalse(os.path.exists(self.tmp / 'desks' / 'desk1-joined'))
            self.assertTrue(self.host.hint_shown(1), 'its code shows again (its node ran out)')

    def test_the_hint_bar_is_shown_a_second_after_the_prompts(self):
        host = self.host_object()
        self.host.write_state(1, 'running')
        self.host.write_prompt(1, self.host.tchost.PRESS_KEY, False)
        now = [100.0]
        with mock.patch.object(self.host.time, 'monotonic', lambda: now[0]):
            host.show_bar(1)
            self.assertEqual(self.sway[:2], ['bar desk1 mode overlay', 'bar desk1hint mode invisible'])
            host.hints_round()
            self.assertNotIn('bar desk1hint mode overlay', self.sway)
            now[0] += self.host.tchost.HINT_AFTER_SECONDS
            host.hints_round()
        self.assertEqual(self.sway[-1], 'bar desk1hint mode overlay')
        self.assertGreaterEqual(self.host.tchost.HINT_AFTER_SECONDS, 1.0)

    def test_the_mark_is_kept_across_starts_and_goes_with_the_disk(self):
        host = self.host_object()
        host.message(2, '{"joined":true}')
        self.assertTrue(self.host.desk_joined(2))
        self.host.forget_joined(2)
        self.assertFalse(self.host.desk_joined(2))
        text = (SBIN / 'thinclient-host').read_text(encoding='utf-8')
        made = text.index("log(f'desk {desk}: making its own disk')")
        self.assertIn('forget_joined(desk)', text[made:made + 200])

    def test_the_hint_status_command(self):
        self.assertIn("cmd in ('bar', 'hint')", (SBIN / 'thinclient-host').read_text(encoding='utf-8'))


class DeskLabel(unittest.TestCase):
    """Owner, 19 December 2026 ("go, iii and iv as proposed"): "D1", "D2", ... left of the page's user icon, only on a
    PC running two or more desks. Moved into the Desk page's user menu on 20 December 2026 ("pl move that to within
    user menu. Also add TS ver. in user menu"): no label in a desk VM; tc_desk and tc_version through the extension."""

    def test_no_label_in_a_desk_vm(self):
        desk = load('thinclient_desk_label', SBIN / 'thinclient-desk')
        self.assertFalse(hasattr(tchost, 'TEXT_LABEL'))
        with tempfile.TemporaryDirectory() as tmp:
            line = Path(tmp) / 'cmdline'
            with mock.patch.object(tchost, 'CMDLINE', str(line)), \
                    mock.patch.object(tchost, 'MODE_FILE', str(Path(tmp) / 'mode.json')):
                for text in ('boot=live tc_desk=2 tc_desks=2', 'boot=live tc_desk=1 tc_desks=1', 'boot=live tc_desk=3'):
                    line.write_text(text, encoding='utf-8')
                    self.assertEqual(desk.label_text(), '', text)

    def test_the_host_tells_each_desk_how_many_desks_run_and_its_short_number(self):
        words = tchost.desk_cmdline('boot=live console=tty1 tc_desks=9 tc_short=v1.2', 2, False, 3, 'v1.13 test').split()
        self.assertIn('tc_desks=3', words)
        self.assertNotIn('tc_desks=9', words, "the host's own line never decides it")
        self.assertIn('tc_short=v1.13-test', words)
        self.assertNotIn('tc_short=v1.2', words)
        self.assertNotIn('tc_short', tchost.desk_cmdline('boot=live', 1, False, 2, ''))
        self.assertIn("tchost.desk_cmdline(tchost.cmdline(), desk, gl, info.get('desks', 2), tcshort.running())",
                      (SBIN / 'thinclient-host').read_text(encoding='utf-8'))

    def test_the_desk_page_gets_tc_desk_and_tc_version(self):
        host = load('thinclient_consent_host_info', SBIN / 'thinclient-consent-host')
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(host.tc_info('boot=live tc_desk=2 tc_desks=2 tc_short=v1.13', tmp),
                             {'type': 'tc-info', 'tc_desk': '2', 'tc_version': 'v1.13',
                              'can': ['lock', 'switch-off', 'keys-1225', 'support', 'keys-1228', 'over-1228', 'offline-1229', 'keys-1229', 'report']})   # P198, 25 and 28 December
            self.assertEqual(host.tc_info('boot=live tc_desk=1 tc_desks=1 tc_short=v1.14-test', tmp),
                             {'type': 'tc-info', 'tc_desk': '', 'tc_version': 'v1.14 test',
                              'can': ['lock', 'switch-off', 'keys-1225', 'support', 'keys-1228', 'over-1228', 'offline-1229', 'keys-1229', 'report']})
            self.assertEqual(host.tc_info('boot=live tc_desk=3', tmp)['tc_desk'], '3', 'an older host: two or more')
            # a PC without desks: its own slot's number (the version file beside the signed list)
            Path(tmp, 'version').write_text('20261220-abcdef0\n', encoding='utf-8')
            Path(tmp, 'latest.json').write_text('{"version": "20261220-abcdef0", "short": "v1.13"}', encoding='utf-8')
            self.assertEqual(host.tc_info('boot=live tc_slot=A', tmp), {'type': 'tc-info', 'tc_desk': '',
                                                                       'tc_version': 'v1.13',
                                                                       'can': ['lock', 'switch-off', 'keys-1225', 'support', 'keys-1228', 'over-1228', 'offline-1229', 'keys-1229', 'report']})
            self.assertEqual(host.tc_info('boot=live tc_slot=A tc_short=bogus', tmp)['tc_version'], '')
        ext = RFS / 'usr/share/thinclient/consent-extension'
        background = (ext / 'background.js').read_text(encoding='utf-8')
        self.assertIn("if (origin !== deskOrigin) { reply(null); return; }\n      infoWaiters", background)
        self.assertIn('window.thinclientInfo = Object.freeze({tc_desk: desk, tc_version: version, can: Object.freeze(can)});',
                      (ext / 'web-token.js').read_text(encoding='utf-8'))
        self.assertIn("{type: 'thinclient-info', tc_desk: reply.tc_desk, tc_version: reply.tc_version};",
                      (ext / 'content.js').read_text(encoding='utf-8'))


class DeskMinimums(unittest.TestCase):
    """Owner, 19 December 2026: desks (and the build VM) only with at least 4 processor cores and 2 monitors connected;
    otherwise the thin client runs directly on the PC."""
    good = dict(line='boot=live quiet tc_slot=A', own_disk='/dev/sda', internal=True, desktop=False, kvm=True, qemu=True,
                mem_mb=15800, floor_mb=8 * 1024 * 90 // 100, monitors=3, desks_part='/dev/sda7', free_bytes=None,
                cores=4, connected=2)

    def test_settings_with_defaults_and_limits(self):
        host = tcsettings.DEFAULTS['host']
        # min_monitors 2 -> 1 (owner, 21 December 2026): desk 2 starts when its monitor is plugged in later
        self.assertEqual((host['min_cpu_cores'], host['min_monitors']), (4, 1))
        self.assertEqual(tcsettings.LIMITS['host.min_cpu_cores'], (2, 64))
        self.assertEqual(tcsettings.LIMITS['host.min_monitors'], (1, 4))
        self.assertEqual(tcsettings.host_errors(dict(host)), [])
        for name, bad in (('min_cpu_cores', 1), ('min_cpu_cores', 65), ('min_monitors', 0), ('min_monitors', 5),
                          ('min_monitors', True), ('min_cpu_cores', '4')):
            self.assertTrue(tcsettings.host_errors(dict(host, **{name: bad})), (name, bad))

    def test_the_old_pc_runs_the_thin_client_directly(self):
        cfg = dict(tcsettings.DEFAULTS['host'])
        self.assertEqual(tchost.decide(cfg, self.good)[0], tchost.HOST)
        mode, reason, suggest = tchost.decide(cfg, dict(self.good, cores=2, connected=1))
        self.assertEqual(mode, tchost.NATIVE)
        self.assertIn('host.min_cpu_cores', reason)
        self.assertFalse(suggest)
        # One monitor at the start is a host since 21 December 2026 (host.min_monitors 1); with min_monitors 2 not
        self.assertEqual(tchost.decide(cfg, dict(self.good, connected=1))[0], tchost.HOST)
        mode, reason, _ = tchost.decide(dict(cfg, min_monitors=2), dict(self.good, connected=1))
        self.assertEqual(mode, tchost.NATIVE)
        self.assertIn('host.min_monitors', reason)
        self.assertEqual(tchost.decide(dict(cfg, min_cpu_cores=2), dict(self.good, cores=2))[0], tchost.HOST)
        self.assertFalse(tchost.decide(cfg, dict(self.good, internal=False, cores=2))[2],
                         'a stick on a PC under the minimums: no suggestion to install for desks')

    def test_a_host_that_no_longer_qualifies_keeps_its_desks_disks(self):
        # TC_DESKS is still there (desks_part): the decision is plain mode, and nothing in plain mode removes it
        self.assertEqual(tchost.decide(dict(tcsettings.DEFAULTS['host']), dict(self.good, cores=2))[0], tchost.NATIVE)
        host = (SBIN / 'thinclient-host').read_text(encoding='utf-8')
        mode = host[host.index('def cmd_mode'):host.index('def cmd_is')]
        self.assertNotIn('rmtree', mode)
        self.assertNotIn('unlink(os.path.join(tchost.DESKS_MOUNT', mode)

    def test_cores_not_threads(self):
        with tempfile.TemporaryDirectory() as tmp:
            for cpu, core in enumerate((0, 1, 0, 1)):      # 2 cores, 2 threads each
                topo = Path(tmp) / f'cpu{cpu}' / 'topology'
                topo.mkdir(parents=True)
                (topo / 'core_id').write_text(f'{core}\n', encoding='utf-8')
                (topo / 'physical_package_id').write_text('0\n', encoding='utf-8')
            (Path(tmp) / 'cpufreq').mkdir()
            self.assertEqual(tchost.cpu_cores(tmp), 2)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(tchost, 'threads', return_value=3):
            self.assertEqual(tchost.cpu_cores(tmp), 3, 'no topology: the thread count')

    def test_connected_monitors(self):
        self.assertEqual(tchost.connected_monitors([{'connected': True}, {'connected': False}, {'connected': True}]), 2)

    def test_the_build_vm_only_where_desks_could_run(self):
        tcbuildvm = __import__('tcbuildvm')
        cfg = dict(tcbuildvm.settings(os.devnull), enabled=True)
        facts = {'selected': True, 'disk': '/dev/sda', 'internal': True, 'kvm': True, 'qemu': True,
                 'too_small': '2 processor core(s), under the 4 desks need (host.min_cpu_cores)'}
        self.assertEqual(tcbuildvm.decide(cfg, facts), (tcbuildvm.REFUSED, facts['too_small']))
        buildvm = load('thinclient_buildvm_minimums', SBIN / 'thinclient-buildvm')
        with mock.patch.object(tchost, 'settings', return_value=dict(tcsettings.DEFAULTS['host'])), \
                mock.patch.object(tchost, 'cpu_cores', return_value=2), \
                mock.patch.object(tchost, 'outputs', return_value=[{'connected': True}]):
            self.assertIn('host.min_cpu_cores', buildvm.too_small())
        with mock.patch.object(tchost, 'settings', return_value=dict(tcsettings.DEFAULTS['host'])), \
                mock.patch.object(tchost, 'cpu_cores', return_value=4), \
                mock.patch.object(tchost, 'outputs', return_value=[{'connected': True}, {'connected': True}]):
            self.assertEqual(buildvm.too_small(), '')
        unit = (RFS / 'etc/systemd/system/thinclient-buildvm-check.service').read_text(encoding='utf-8')
        self.assertIn('thinclient-host-mode.service', unit)


if __name__ == '__main__':
    unittest.main()
