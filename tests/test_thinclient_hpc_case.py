"""The round's multi-desk PC case (hpc) against the owner's rule of 21 December 2026 ("if 8gb, one desk and one
buildvm with the desk priority rule, if 16gb, second desk is available") and the spare-screen text of 22 December 2026:
the desks it waits for come from the mode file, desk 2 held back by memory passes, and monitor 2's reading is judged
against the text in tchost.py. Pure parsing only, so it runs on any system (tclib takes fcntl only for its locks); the
case itself runs on the build machine (tc-round.sh). Written with AI assistance (Claude Code)."""
import importlib
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
TESTING = MODULE / 'testing'
LIB = MODULE / 'rootfs' / 'usr' / 'local' / 'lib' / 'thinclient'
sys.path.insert(0, str(TESTING))
sys.path.insert(0, str(LIB))

try:
    import fcntl  # noqa: F401
    HAVE_FCNTL = True
except ImportError:   # the harness runs on Linux only
    HAVE_FCNTL = False

with mock.patch.dict(sys.modules, {} if HAVE_FCNTL else {'fcntl': types.ModuleType('fcntl')}):
    tccases = importlib.import_module('tccases')
import tchost  # noqa: E402
import tcsettings  # noqa: E402

# The mode line as an 8 GB virtual PC printed it (round of 28 December 2026), shortened
HELD = {'mode': 'host', 'reason': 'desk 1 only: 7909 MiB of memory, under the 16 GB desk 2 needs '
        '(host.second_desk_memory_gb)', 'mem_mb': 7909, 'connected': 2, 'monitors': 2, 'desks': 1,
        'outputs': {'1': 'Virtual-1'}, 'memory_held': True}
TEXTS = tccases.host_texts(str(MODULE))
SPARE = 'A second desk needs 16 GB of memory in this PC. Ask IT.'


def shell_out(info, extra=''):
    mode = json.dumps(info) if info is not None else ''
    return f'host-mode unit: active\nkvm=yes\nmem_mb=7909\ncpus=4\nmode={mode}\nhost=yes\n{extra}'


def state(desk1='running', desk2_unit='inactive', desks=1):
    lines = [f'desk 1: {desk1}; monitor Virtual-1; devices: none']
    if desks > 1:
        lines.append('desk 2: running; monitor Virtual-2; devices: none')
    return '\n'.join(lines + ['this PC set up (own enrolment and approval): yes',
                              f'units: desk1=active desk2={desk2_unit} screen=active', 'qemu=1'])


def reading(text, facts=''):
    return f'{tccases.SPARE_READING[0]}\n{text}\n{tccases.SPARE_READING[1]}\n{facts}'


class ModeTest(unittest.TestCase):
    def test_the_mode_line_and_the_desks_it_starts(self):
        self.assertEqual(tccases.wanted_desks(tccases.mode_info(shell_out(HELD))), 1)
        self.assertEqual(tccases.wanted_desks(tccases.mode_info(shell_out(dict(HELD, desks=2)))), 2)
        self.assertIsNone(tccases.mode_info(shell_out(None)))       # "mode=" with nothing after it
        self.assertIsNone(tccases.mode_info('host=yes'))            # no mode line at all
        self.assertIsNone(tccases.mode_info('mode={"mode": "ho'))   # cut off
        self.assertIsNone(tccases.wanted_desks({'mode': 'host'}))

    def test_the_wait_ends_when_the_wanted_desks_run_or_all_failed(self):
        self.assertEqual(tccases.desks_settled(state(), 1), 'up')   # desk 2 is not waited for on an 8 GB host
        self.assertIsNone(tccases.desks_settled(state(), 2))
        self.assertEqual(tccases.desks_settled(state(desks=2), 2), 'up')
        self.assertEqual(tccases.desks_settled(state('failed'), 1), 'failed')
        self.assertIsNone(tccases.desks_settled(state('starting'), 1))
        self.assertEqual(tccases.unit_states(state()), {'desk1': 'active', 'desk2': 'inactive', 'screen': 'active'})

    def test_the_state_command_names_each_unit(self):
        for unit in ('desk1=$(systemctl is-active thinclient-desk@1.service)',
                     'desk2=$(systemctl is-active thinclient-desk@2.service)',
                     'screen=$(systemctl is-active thinclient-host-screen.service)'):
            self.assertIn(unit, tccases.DESKWIN_STATE)

    def test_the_reason_the_case_reads_is_the_one_the_product_writes(self):
        cfg = tcsettings.check({})['host']
        facts = {'mode': 'host', 'kvm': True, 'qemu': True, 'own_disk': '/dev/vda', 'internal': True, 'mem_mb': 7909,
                 'floor_mb': 7000, 'second_floor_mb': 15000, 'monitors': 2, 'cores': 4, 'threads': 4,
                 'desks_part': '/dev/vda9', 'connected': 2, 'line': ''}
        mode, reason, _ = tchost.decide(cfg, facts)
        self.assertEqual(mode, tchost.HOST, reason)
        self.assertTrue(reason.startswith('desk 1 only'), reason)


class DesksUpTest(unittest.TestCase):
    def test_desk_1_running_and_desk_2_held_back_passes(self):
        result, text = tccases.desks_up_result(shell_out(HELD), True, state(), 'hpc')
        self.assertEqual(result, tccases.PASS)
        self.assertEqual(text, 'desk 1 running; desk 2 held back by memory (host.second_desk_memory_gb, owner 21 Dec)')

    def test_desk_2_started_on_an_8_gb_host_fails(self):
        result, text = tccases.desks_up_result(shell_out(HELD), True, state(desk2_unit='active'), 'hpc')
        self.assertEqual(result, tccases.FAIL)
        self.assertIn('thinclient-desk@2 is active', text)

    def test_desk_1_not_running_fails_and_a_third_level_is_not_run(self):
        self.assertEqual(tccases.desks_up_result(shell_out(HELD), False, state('starting'), 'hpc')[0], tccases.FAIL)
        third = shell_out(HELD, '--- third level, kvm: 0 bytes in 45 s\n--- third level, tcg: 812 bytes in 9 s\n')
        result, text = tccases.desks_up_result(third, False, state('starting'), 'hpc')
        self.assertEqual(result, tccases.NOT_RUN)
        self.assertIn('desk 2 held back by memory', text)

    def test_no_mode_line_needs_a_look(self):
        result, text = tccases.desks_up_result(shell_out(None), True, state(), 'hpc')
        self.assertEqual(result, tccases.LOOK)
        self.assertIn('mode line (mode.json) is missing', text)

    def test_a_16_gb_host_still_needs_both_desks(self):
        both = dict(HELD, desks=2, memory_held=False, reason='2 desks: every condition holds')
        self.assertEqual(tccases.desks_up_result(shell_out(both), True, state(desks=2), 'hpc')[0], tccases.PASS)
        self.assertEqual(tccases.desks_up_result(shell_out(both), False, state(), 'hpc')[0], tccases.FAIL)


class SpareScreenTest(unittest.TestCase):
    def test_the_agreed_text_comes_from_the_product_and_the_default_setting(self):
        self.assertEqual(TEXTS['NO_SECOND_DESK'], SPARE)
        self.assertEqual(tccases.SPARE_GB, tcsettings.check({})['host']['second_desk_memory_gb'])
        self.assertEqual(tchost.spare_text(tchost.SPARE_MEMORY, tccases.SPARE_GB), SPARE)

    def test_the_text_on_monitor_2_passes(self):
        out = shell_out(HELD, reading('A second desk needs 16 GB of memory in this PC. Ask IT.'))
        result, text = tccases.spare_result(out, TEXTS, 'hpc')
        self.assertEqual(result, tccases.PASS, text)
        self.assertIn(SPARE, text)

    def test_a_black_monitor_2_fails_with_what_the_pc_has(self):
        facts = ('spare_bar=Virtual-2 \nspare_cmd=/usr/bin/python3 /usr/local/sbin/thinclient-host spare 1280 memory 16\n'
                 'outputs=Virtual-1=on Virtual-2=on\nscreen=active\n')
        result, text = tccases.spare_result(shell_out(HELD, reading('', facts)), TEXTS, 'hpc')
        self.assertEqual(result, tccases.FAIL)
        self.assertIn('read "nothing (a plain screen)"', text)
        self.assertIn('spare bar: on Virtual-2; its text command: running; outputs sway drives: Virtual-1=on '
                      'Virtual-2=on; host screen: active', text)
        result, text = tccases.spare_result(shell_out(HELD, reading('', 'spare_bar=\nspare_cmd=\n')), TEXTS, 'hpc')
        self.assertIn('spare bar: none in the host screen configuration; its text command: not running', text)

    def test_not_read_fails_no_mode_line_needs_a_look_and_no_spare_port_is_not_run(self):
        self.assertEqual(tccases.spare_result(shell_out(HELD), TEXTS, 'hpc')[0], tccases.FAIL)
        self.assertEqual(tccases.spare_result(shell_out(None), TEXTS, 'hpc')[0], tccases.LOOK)
        full = dict(HELD, desks=2, memory_held=False, connected=2)
        self.assertEqual(tccases.spare_result(shell_out(full), TEXTS, 'hpc')[0], tccases.NOT_RUN)
        self.assertEqual(tccases.spare_result(shell_out({'mode': 'native'}), TEXTS, 'hpc')[0], tccases.NOT_RUN)

    def test_the_state_command_reads_the_bar_from_the_host_screens_configuration(self):
        self.assertIn(tchost.SWAY_SOCKET, tccases.SPARE_STATE)
        self.assertIn(tchost.SWAY_CONFIG.replace('\\', '/'), tccases.SPARE_STATE)   # os.path.join on Windows
        config = tchost.sway_config({1: 'Virtual-1'}, {'Virtual-1': (1280, 800), 'Virtual-2': (1280, 800)}, True,
                                    ['Virtual-2'], tchost.SPARE_MEMORY, 16)
        self.assertIn('  id spare\n  output Virtual-2\n  mode overlay', config)
        self.assertIn('status_command /usr/local/sbin/thinclient-host spare 1280 memory 16', config)

    def test_the_case_reads_the_second_output_and_keeps_the_line(self):
        src = (TESTING / 'tccases.py').read_text(encoding='utf-8')
        body = src.split('def _spare_check(')[1].split('\ndef ')[0]
        self.assertIn("p.shot('spare', head=1)", body)
        self.assertIn("p.read_screen('spare', shoot=False)", body)
        hpc = src.split('def hpc_pc(')[1].split('\ndef ')[0]
        self.assertIn("_host_check(run, p, case, spare=True)", hpc)
        self.assertIn("run.result(f'{case} spare screen'", hpc)


if __name__ == '__main__':
    unittest.main()
