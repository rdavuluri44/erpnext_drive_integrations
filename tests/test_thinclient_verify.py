"""P221: the start-time image check (tc-verify-slot), the stick's BIOS loader and the signed list kept in a slot."""
import contextlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(ROOT / 'tests'))
import stick_manifest  # noqa: E402
from test_thinclient_stick import load  # noqa: E402

VERIFY = MODULE / 'rootfs/usr/local/lib/thinclient/tc-verify-slot'
LIVE_STEP = MODULE / 'rootfs/usr/lib/live/boot/0031-thinclient-verify'
HOOK = MODULE / 'rootfs/etc/initramfs-tools/hooks/thinclient-verify'
SH = shutil.which('sh')
BUSYBOX = shutil.which('busybox')
# A refused start's only screen text (owner, 31 December 2026), after the screen is cleared.
STOP_TEXT = 'This PC did not start and will switch off. Turn it on again. If it happens again, ask your administrator.'
CLEAR = '\033[2J\033[H'


def fake_gpgv(folder, ok):
    """A stand-in for gpgv: accepts or refuses every signature (the real one is tested on the virtual PC)."""
    path = Path(folder) / ('gpgv-ok' if ok else 'gpgv-bad')
    path.write_text('#!/bin/sh\nexit %d\n' % (0 if ok else 1), encoding='utf-8', newline='\n')
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


@unittest.skipUnless(SH and os.name != 'nt', 'needs a POSIX sh')
class VerifySlot(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.site = self.root / 'site'
        (self.site / 'v2').mkdir(parents=True)
        for name, data in (('vmlinuz', b'k' * 100), ('initrd.img', b'i' * 200), ('filesystem.squashfs', b's' * 5000)):
            (self.site / 'v2' / name).write_bytes(data)
        (self.site / 'v2' / 'install.tar').write_bytes(b't' * 300)
        info = stick_manifest.manifest(self.site, 'v2')
        # As stick_manifest.py writes it (indent 2), so the start-up image reads the real shape.
        self.list_text = json.dumps(info, indent=2) + '\n'
        self.slot = self.root / 'slot'
        (self.slot / 'live').mkdir(parents=True)
        shutil.copy(self.site / 'v2/vmlinuz', self.slot / 'vmlinuz')
        shutil.copy(self.site / 'v2/initrd.img', self.slot / 'initrd.img')
        shutil.copy(self.site / 'v2/filesystem.squashfs', self.slot / 'live/filesystem.squashfs')
        (self.slot / 'version').write_text('v2\n', encoding='utf-8')
        (self.slot / 'latest.json').write_text(self.list_text, encoding='utf-8')
        (self.slot / 'latest.json.sig').write_bytes(b'sig')
        self.keyring = self.root / 'update-keyring.gpg'
        self.keyring.write_bytes(b'key')

    def check(self, ok=True, keyrings=None):
        env = dict(os.environ, TC_VERIFY_GPGV=fake_gpgv(self.root, ok),
                   TC_VERIFY_KEYRINGS=str(self.keyring) if keyrings is None else keyrings)
        done = subprocess.run([SH, str(VERIFY), 'check', str(self.slot), str(self.slot / 'live/filesystem.squashfs')],
                              capture_output=True, text=True, env=env)
        return done.returncode, done.stdout.strip()

    def test_a_slot_that_matches_its_signed_list_is_verified(self):
        self.assertEqual(self.check(), (0, 'verified v2'))

    def test_a_changed_system_image_is_refused(self):
        (self.slot / 'live/filesystem.squashfs').write_bytes(b'x' * 5000)   # same size, other bytes
        code, out = self.check()
        self.assertEqual(code, 3)
        self.assertIn('filesystem.squashfs does not match', out)

    def test_a_changed_kernel_of_another_size_is_refused(self):
        (self.slot / 'vmlinuz').write_bytes(b'k' * 101)
        code, out = self.check()
        self.assertEqual(code, 3)
        self.assertIn('vmlinuz is 101 bytes', out)

    def test_a_list_not_signed_by_our_key_is_refused(self):
        self.assertEqual(self.check(ok=False)[0], 2)

    def test_a_slot_whose_version_is_not_the_lists_is_refused(self):
        (self.slot / 'version').write_text('v1\n', encoding='utf-8')
        self.assertEqual(self.check()[0], 4)

    def test_no_list_or_no_key_starts_unverified(self):
        (self.slot / 'latest.json.sig').unlink()
        self.assertEqual(self.check(), (10, 'unverified no signed list in this slot'))
        self.assertEqual(self.check(keyrings='')[0], 11)

    def check_release(self, ok=True, keyrings=None):
        env = dict(os.environ, TC_VERIFY_GPGV=fake_gpgv(self.root, ok),
                   TC_VERIFY_KEYRINGS=str(self.keyring) if keyrings is None else keyrings)
        done = subprocess.run([SH, str(VERIFY), 'check', str(self.slot), str(self.slot / 'live/filesystem.squashfs'),
                               'release'], capture_output=True, text=True, env=env)
        return done.returncode, done.stdout.strip()

    def test_a_layer_the_list_does_not_name_is_refused_even_without_a_list(self):
        (self.slot / 'live/zz-extra.squashfs').write_bytes(b'z')
        code, out = self.check()
        self.assertEqual(code, 6)
        self.assertIn('zz-extra.squashfs', out)
        (self.slot / 'latest.json.sig').unlink()
        self.assertEqual(self.check()[0], 6)

    def test_every_kind_of_layer_and_module_file_and_per_pc_folder_is_refused(self):
        for name in ('a.ext4', 'b.ext2', 'c.ext3', 'd.xfs', 'e.jffs2', 'filesystem.module', 'filesystem.x.module',
                     '525400123456/zz.squashfs'):
            with self.subTest(name=name):
                path = self.slot / 'live' / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'z')
                self.assertEqual(self.check()[0], 6)
                path.unlink()
        (self.slot / 'live/extra.dir').mkdir()
        self.assertEqual(self.check()[0], 6)

    def test_files_that_are_not_layers_are_left_alone(self):
        for name in ('filesystem.size', 'filesystem.packages', 'notes.txt'):
            (self.slot / 'live' / name).write_bytes(b'n')
        self.assertEqual(self.check(), (0, 'verified v2'))

    def test_a_release_stick_refuses_a_slot_without_a_list_or_a_system_without_our_key(self):
        self.assertEqual(self.check_release(), (0, 'verified v2'))
        self.assertEqual(self.check_release(keyrings='')[0], 5)
        (self.slot / 'latest.json').unlink()
        code, out = self.check_release()
        self.assertEqual(code, 5)
        self.assertIn('this stick needs one', out)
        self.assertEqual(self.check()[0], 10)   # a test stick: still started "unverified"

    def test_the_list_is_read_from_its_real_shape_including_the_install_entry(self):
        info = json.loads(self.list_text)
        self.assertIn('install', info)   # an entry with a sha256 of its own must not be taken for a system file
        (self.slot / 'live/filesystem.squashfs').write_bytes(b't' * 300)
        self.assertEqual(self.check()[0], 3)


class StartUpImage(unittest.TestCase):
    def test_the_live_boot_step_replaces_live_boots_media_check_and_falls_back(self):
        text = LIVE_STEP.read_text(encoding='utf-8')
        self.assertIn('Verify_checksums ()', text)
        self.assertTrue(LIVE_STEP.name > '0030-verify-checksums')   # read after live-boot's own, so it wins
        self.assertIn('tc-verify-slot check', text)
        self.assertIn('trial= tries=0', text)                       # a refused trial gives way at once
        self.assertIn('slot="${_TC_OTHER}"', text)                  # a refused good slot gives way to a checked one
        self.assertIn('poweroff -n -f', text)                          # neither: no start, no shell
        self.assertNotIn('panic', text)

    def test_release_marks_and_unsafe_start_options(self):
        text = LIVE_STEP.read_text(encoding='utf-8')
        self.assertIn('EFI/thinclient/release-stick', text)
        self.assertIn('${_TC_RELEASE}', text)
        self.assertIn('release=%s', text)               # the running system learns it (thinclient-stick update)
        build = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')
        self.assertIn('::EFI/thinclient/release-stick', build)
        self.assertIn('mkslot 3 TC_B "$work/b"', build)
        self.assertIn('"$work/install/live/"', build)

    @unittest.skipUnless(SH and os.name != 'nt', 'needs a POSIX sh')
    def test_the_step_refuses_start_options_that_take_a_system_from_elsewhere(self):
        def unsafe(**env):
            script = '. "$1"; Tc_unsafe_options; echo "rc=$?"'
            done = subprocess.run([SH, '-c', script, 'sh', str(LIVE_STEP)], capture_output=True, text=True,
                                  env=dict({k: v for k, v in os.environ.items()
                                            if k not in ('MODULE', 'PERSISTENCE', 'FETCH', 'MODULETORAM')}, **env))
            return done.stdout.strip().splitlines()
        self.assertEqual(unsafe(MODULE='filesystem'), ['rc=1'])
        self.assertEqual(unsafe(MODULE='evil'), ['module=evil', 'rc=0'])
        self.assertEqual(unsafe(PERSISTENCE='true'), ['persistence', 'rc=0'])
        self.assertEqual(unsafe(FETCH='http://x/y.squashfs'), ['fetch', 'rc=0'])
        self.assertEqual(unsafe(MODULETORAM='x.squashfs'), ['toram=x.squashfs', 'rc=0'])

    @unittest.skipUnless(SH and os.name != 'nt', 'needs a POSIX sh')
    def test_an_office_desktop_is_a_release_one_by_any_of_its_marks(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / 'live').mkdir()
        (root / 'live-b').mkdir()
        cmd = root / 'cmdline'
        cmd.write_text('boot=live tc_route=desktop tc_slot=A\n', encoding='utf-8')
        script = '. "$1"; _TC_ROUTE=desktop; _TC_MEDIUM="$2"; _TC_SLOT=A; Tc_release; echo "rc=$?"'

        def release():
            text = LIVE_STEP.read_text(encoding='utf-8').replace('$(cat /proc/cmdline)', f'$(command cat {cmd})')
            step = root / 'step'
            step.write_text(text, encoding='utf-8', newline='\n')
            return subprocess.run([SH, '-c', script, 'sh', str(step), str(root)], capture_output=True,
                                  text=True).stdout.strip()
        self.assertEqual(release(), 'rc=1')
        for place in ('release-stick', 'live/release-stick', 'live-b/release-stick'):
            with self.subTest(place=place):
                (root / place).write_text('x', encoding='utf-8')
                self.assertEqual(release(), 'rc=0')
                (root / place).unlink()

    def run_check(self, line, bad=(), env=None):
        """Verify_checksums on an office desktop's TC_DATA (no mounts), with a stand-in for tc-verify-slot that refuses
        a slot folder holding a file named bad. Returns (console and stand-in output lines, grubenv text)."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        medium = self.last_medium = root / 'medium'
        for folder in ('live', 'live-b'):
            (medium / folder).mkdir(parents=True)
            (medium / folder / 'filesystem.squashfs').write_bytes(b's')
        for folder in bad:
            (medium / folder / 'bad').write_text('x', encoding='utf-8')
        env_text = '# GRUB Environment Block\nslot=A\n'
        (medium / 'grubenv').write_text(env_text + '#' * (1024 - len(env_text)), encoding='utf-8', newline='\n')
        (root / 'run').mkdir()
        (root / 'tmp').mkdir()
        (root / 'cmdline').write_text(line + '\n', encoding='utf-8')
        fake = root / 'tc-verify-slot'
        fake.write_text('#!/bin/sh\nif [ -e "$2/bad" ]; then echo "refused file"; exit 3; fi\n'
                        'echo "verified v1"; exit 0\n', encoding='utf-8', newline='\n')
        fake.chmod(0o755)
        text = (LIVE_STEP.read_text(encoding='utf-8')
                .replace('/tmp/', f'{root}/tmp/')   # first: the folders put in below may be under /tmp
                .replace('$(cat /proc/cmdline)', f'$(command cat {root}/cmdline)')
                .replace('/usr/local/lib/thinclient/tc-verify-slot', str(fake))
                .replace('/run/thinclient-verify', f'{root}/run/thinclient-verify')
                .replace('> /dev/console', f'>> {root}/console')
                .replace('> /dev/kmsg', f'>> {root}/kmsg'))
        step = root / 'step'
        step.write_text(text, encoding='utf-8', newline='\n')
        script = ('mount () { return 1; }; umount () { :; }; sync () { :; }; sleep () { wait; }; '
                  'reboot () { echo REBOOT; exit 0; }; poweroff () { echo POWEROFF; exit 0; }; '
                  '. "$1"; Verify_checksums "$2"; echo "rc=$?"')
        keep = {k: v for k, v in os.environ.items()
                if k not in ('MODULE', 'PERSISTENCE', 'FETCH', 'MODULETORAM', 'PLAIN_ROOT')}
        keep.update(env or {})
        done = subprocess.run([SH, '-c', script, 'sh', str(step), str(medium)], capture_output=True, text=True,
                              env=keep)
        console = (root / 'console').read_text(encoding='utf-8') if (root / 'console').exists() else ''
        kmsg = (root / 'kmsg').read_text(encoding='utf-8') if (root / 'kmsg').exists() else ''
        self.last_console = console
        return console.splitlines() + kmsg.splitlines() + done.stdout.split(), \
            (medium / 'grubenv').read_text(encoding='utf-8')

    @unittest.skipUnless(SH and os.name != 'nt', 'needs a POSIX sh')
    def test_a_tool_start_checks_its_image_and_fails_closed_as_a_normal_start(self):
        # 20 December 2026: since P313 the tools are lines of the start list, with no tc_slot (the slot helpers stay
        # off) but tc_check=<the slot of the image they start>; the start-up image's check reads it
        base = 'boot=live verify-checksums toram tc_route=desktop live-media-path=/live tc_data=1A2B'
        normal = f'{base} tc_slot=A tc_boot=current'
        tool = f'{base} tc_mode=makestick tc_check=A systemd.unit=thinclient-install.target'
        for line in (normal, tool):
            with self.subTest(line=line):
                out, _ = self.run_check(line)
                self.assertIn('rc=0', out)
                self.assertTrue(any('Image check, slot A: verified v1' in o for o in out), out)
                # owner, 22 December 2026 (Table 5): the result goes to the log, never to the PC's screen
                self.assertNotIn('Image check', self.last_console)
                self.assertTrue(any(o.startswith('<5>thinclient-verify: Image check, slot A') for o in out), out)
                # a refused image is not started; the other slot is started when it checks out
                out, env = self.run_check(line, bad=('live',))
                self.assertTrue(any('slot A was not started' in o for o in out), out)
                self.assertIn('REBOOT', out)
                self.assertNotIn('rc=0', out)
                self.assertIn('\nslot=B\n', env)
                # neither: the PC turns off
                out, env = self.run_check(line, bad=('live', 'live-b'))
                self.assertIn('POWEROFF', out)
                self.assertNotIn('rc=0', out)
                self.assertIn('\nslot=A\n', env)
        # a start with no slot of its own and no tc_check (the stick's install bundle) is not checked, as before
        out, _ = self.run_check(f'{base} tc_mode=install systemd.unit=thinclient-install.target', bad=('live',))
        self.assertEqual(out, ['rc=0'])
        # tc_check counts only in a tool's start
        out, _ = self.run_check(f'{base} tc_check=A', bad=('live',))
        self.assertEqual(out, ['rc=0'])

    def screen_after_clear(self):
        """What a refused start leaves on the PC's screen: the console after its last clear."""
        return self.last_console.rsplit(CLEAR, 1)[-1]

    @unittest.skipUnless(SH and os.name != 'nt', 'needs a POSIX sh')
    def test_a_refused_start_shows_only_the_agreed_text_and_still_switches_off(self):
        # owner, 31 December 2026: one text, no reason and no old advice on the screen; off after two minutes
        text = LIVE_STEP.read_text(encoding='utf-8')
        stop = text[text.index('Tc_stop ()'):]
        stop = stop[:stop.index('\n}\n')]
        self.assertIn('sleep 120', stop)
        self.assertLess(stop.index('sleep 120'), stop.index('poweroff -n -f'))
        self.assertNotIn('Write the stick again', text)
        line = 'boot=live verify-checksums toram tc_route=desktop live-media-path=/live tc_data=1A2B tc_slot=A'
        out, env = self.run_check(line, bad=('live', 'live-b'))
        self.assertIn('POWEROFF', out)
        self.assertNotIn('rc=0', out)
        self.assertIn('\nslot=A\n', env)
        self.assertIn(CLEAR, self.last_console)
        self.assertEqual(self.screen_after_clear(), STOP_TEXT + '\n')
        # the reason goes to the log (and a serial console, where the test rounds wait for it)
        self.assertTrue(any(o.startswith('<5>thinclient-verify: Start refused: refused_check Neither version on this '
                                         'stick passed its check.') for o in out), out)

    @unittest.skipUnless(SH and os.name != 'nt', 'needs a POSIX sh')
    def test_the_reason_of_a_refused_start_goes_into_a_note_beside_the_boot_state(self):
        line = 'boot=live verify-checksums toram tc_route=desktop live-media-path=/live tc_data=1A2B tc_slot=A'
        self.run_check(line, bad=('live', 'live-b'))
        note = (self.last_medium / 'start-refused.txt').read_bytes()
        self.assertEqual(note, b'refused_check Neither version on this stick passed its check. Slot A: refused '
                               b'file. Slot B: refused file.')
        self.assertNotIn('refused file', self.screen_after_clear())
        # an unsafe start option is refused at once: its reason goes into the note, not onto the screen
        self.run_check(line, env={'MODULE': 'evil'})
        note = (self.last_medium / 'start-refused.txt').read_text(encoding='ascii')
        self.assertEqual(note, 'refused_start_line The start line asks for a system from elsewhere (module=evil).')
        self.assertEqual(self.screen_after_clear(), STOP_TEXT + '\n')
        self.assertNotIn('module=evil', self.screen_after_clear())

    def note(self, reason, before=None):
        """Tc_note on an office desktop's TC_DATA (a folder): the note's bytes."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        if before is not None:
            (root / 'start-refused.txt').write_bytes(before)
        script = 'mount () { return 1; }; sync () { :; }; . "$1"; _TC_ROUTE=desktop; _TC_MEDIUM="$2"; Tc_note "$3"'
        subprocess.run([SH, '-c', script, 'sh', str(LIVE_STEP), str(root), reason], check=True, capture_output=True)
        return (root / 'start-refused.txt').read_bytes()

    @unittest.skipUnless(SH and os.name != 'nt', 'needs a POSIX sh')
    def test_the_note_begins_with_the_refusals_code_word_when_it_has_one(self):
        # owner, 31 December 2026: refused_start_line or refused_check, then the reason; a refusal without a code
        # (the boot partition not found, when a second mount of it works) writes the reason alone
        text = LIVE_STEP.read_text(encoding='utf-8')
        self.assertIn('Tc_stop refused_start_line "The start line asks', text)
        self.assertIn('Tc_stop refused_check "Neither version', text)
        self.assertIn('Tc_stop "" "The stick\'s boot partition was not found."', text)
        for code, reason, want in (('refused_check', 'why', b'refused_check why'), ('', 'why', b'why')):
            with self.subTest(code=code):
                root = Path(tempfile.mkdtemp())
                self.addCleanup(shutil.rmtree, root)
                script = ('mount () { return 1; }; sync () { :; }; sleep () { wait; }; poweroff () { exit 0; }; '
                          '. "$1"; _TC_ROUTE=desktop; _TC_MEDIUM="$2"; Tc_stop "$3" "$4"')
                step = root / 'step'
                (root / 'cmdline').write_text('boot=live\n', encoding='utf-8')
                step.write_text(LIVE_STEP.read_text(encoding='utf-8').replace('> /dev/console', f'>> {root}/console')
                                .replace('$(cat /proc/cmdline)', f'$(command cat {root}/cmdline)')
                                .replace('> /dev/kmsg', f'>> {root}/kmsg'), encoding='utf-8', newline='\n')
                subprocess.run([SH, '-c', script, 'sh', str(step), str(root), code, reason], check=True,
                               capture_output=True)
                self.assertEqual((root / 'start-refused.txt').read_bytes(), want)

    @unittest.skipUnless(SH and os.name != 'nt', 'needs a POSIX sh')
    def test_the_note_is_one_cleaned_line_of_at_most_512_printable_characters_overwritten_each_time(self):
        reason = 'first\tline\nsecond\rline \x01\x7f caf\u00e9 ' + 'x' * 600
        got = self.note(reason)
        self.assertEqual(len(got), 512)
        self.assertTrue(all(0x20 <= b <= 0x7e for b in got), got[:80])
        self.assertTrue(got.startswith(b'first line second line  caf x'), got[:80])
        self.assertEqual(self.note('short', before=b'an older and longer note ' * 10), b'short')

    @unittest.skipUnless(BUSYBOX and os.name != 'nt', 'needs busybox (the start-up image\'s shell and tools)')
    def test_the_note_is_cleaned_the_same_by_busybox(self):
        tools = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tools)
        for name in ('sh', 'tr', 'head', 'printf'):
            (tools / name).symlink_to(BUSYBOX)
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        script = 'mount () { return 1; }; sync () { :; }; . "$1"; _TC_ROUTE=desktop; _TC_MEDIUM="$2"; Tc_note "$3"'
        reason = 'a\tb\nc \x01\x7f caf\u00e9 ' + 'y' * 600
        subprocess.run([str(tools / 'sh'), '-c', script, 'sh', str(LIVE_STEP), str(root), reason], check=True,
                       capture_output=True, env=dict(os.environ, PATH=str(tools)))
        got = (root / 'start-refused.txt').read_bytes()
        self.assertEqual(len(got), 512)
        self.assertTrue(got.startswith(b'a b c  caf y'), got[:40])

    def run_stick(self, efi_mounts, env=None):
        """Verify_checksums on a stick (slot A refused, slot B too), with TC_EFI mountable or not. Returns (output
        lines, the note's bytes or None)."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        medium, other, efi = root / 'medium', root / 'other', root / 'efi'
        for folder in (medium, other):
            (folder / 'live').mkdir(parents=True)
            (folder / 'live/filesystem.squashfs').write_bytes(b's')
            (folder / 'bad').write_text('x', encoding='utf-8')
        (efi / 'EFI/debian').mkdir(parents=True)
        env_text = '# GRUB Environment Block\nslot=A\n'
        (efi / 'EFI/debian/grubenv').write_text(env_text + '#' * (1024 - len(env_text)), encoding='utf-8',
                                                newline='\n')
        for name in ('run', 'tmp', 'mark'):
            (root / name).mkdir()
        (root / 'cmdline').write_text('boot=live verify-checksums toram tc_slot=A\n', encoding='utf-8')
        fake = root / 'tc-verify-slot'
        fake.write_text('#!/bin/sh\nif [ -e "$2/bad" ]; then echo "refused file"; exit 3; fi\n'
                        'echo "verified v1"; exit 0\n', encoding='utf-8', newline='\n')
        fake.chmod(0o755)
        text = (LIVE_STEP.read_text(encoding='utf-8')
                .replace('/tmp/', f'{root}/tmp/')   # first: the folders put in below may be under /tmp
                .replace('$(cat /proc/cmdline)', f'$(command cat {root}/cmdline)')
                .replace('/usr/local/lib/thinclient/tc-verify-slot', str(fake))
                .replace('/run/thinclient-verify', f'{root}/run/thinclient-verify')
                .replace('/run/tc-efi', str(efi)).replace('/run/tc-other', str(other))
                .replace('/run/tc-mark', str(root / 'mark'))
                .replace('> /dev/console', f'>> {root}/console')
                .replace('> /dev/kmsg', f'>> {root}/kmsg'))
        step = root / 'step'
        step.write_text(text, encoding='utf-8', newline='\n')
        script = ('Tc_own_or_label () { echo "/dev/null/$1"; }; '
                  'mount () { case "$*" in *vfat*) return "$TC_EFI_RC" ;; esac; return 0; }; umount () { :; }; '
                  'sync () { :; }; sleep () { wait; }; reboot () { echo REBOOT; exit 0; }; '
                  'poweroff () { echo POWEROFF; exit 0; }; . "$1"; Verify_checksums "$2"; echo "rc=$?"')
        keep = {k: v for k, v in os.environ.items()
                if k not in ('MODULE', 'PERSISTENCE', 'FETCH', 'MODULETORAM', 'PLAIN_ROOT')}
        keep.update(env or {}, TC_EFI_RC='0' if efi_mounts else '1')
        done = subprocess.run([SH, '-c', script, 'sh', str(step), str(medium)], capture_output=True, text=True,
                              env=keep)
        self.last_console = (root / 'console').read_text(encoding='utf-8') if (root / 'console').exists() else ''
        note = efi / 'EFI/debian/start-refused.txt'
        return done.stdout.split(), (note.read_bytes() if note.exists() else None)

    @unittest.skipUnless(SH and os.name != 'nt', 'needs a POSIX sh')
    def test_a_stick_keeps_the_note_on_its_efi_part_and_none_when_that_cannot_be_mounted(self):
        out, note = self.run_stick(efi_mounts=True)
        self.assertIn('POWEROFF', out)
        self.assertEqual(note, b'refused_check Neither version on this stick passed its check. Slot A: refused '
                               b'file. Slot B: refused file.')
        self.assertEqual(self.screen_after_clear(), STOP_TEXT + '\n')
        out, note = self.run_stick(efi_mounts=True, env={'MODULE': 'evil'})
        self.assertIn('POWEROFF', out)
        self.assertEqual(note, b'refused_start_line The start line asks for a system from elsewhere (module=evil).')
        # the known gap (owner, 31 December 2026): TC_EFI cannot be mounted, so no note; the screen is the same
        out, note = self.run_stick(efi_mounts=False)
        self.assertIn('POWEROFF', out)
        self.assertIsNone(note)
        self.assertEqual(self.screen_after_clear(), STOP_TEXT + '\n')

    def test_nothing_in_the_start_reads_the_note(self):
        # owner, 31 December 2026 (security review): only "thinclient-stick good" reads it; the start-up image only
        # writes it, and no menu, loader or other helper names it
        names = []
        for path in MODULE.rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts:
                try:
                    if 'start-refused' in path.read_text(encoding='utf-8'):
                        names.append(path.relative_to(MODULE).as_posix())
                except (UnicodeDecodeError, OSError):
                    pass
        self.assertEqual(sorted(names), ['rootfs/usr/lib/live/boot/0031-thinclient-verify',
                                         'rootfs/usr/local/sbin/thinclient-stick'])
        text = LIVE_STEP.read_text(encoding='utf-8')
        uses = [line.strip() for line in text.splitlines()
                if 'start-refused' in line and not line.lstrip().startswith('#')]
        self.assertEqual(uses, ['_TC_NOTE="${_TC_MEDIUM}/start-refused.txt"',
                                '_TC_NOTE=/run/tc-efi/EFI/debian/start-refused.txt'])
        self.assertEqual([line.strip() for line in text.splitlines() if '_TC_NOTE}' in line],
                         ['if [ -L "${_TC_NOTE}" ] || { [ -e "${_TC_NOTE}" ] && [ ! -f "${_TC_NOTE}" ]; }',
                          '{ printf \'%s\' "${_TC_LINE}" > "${_TC_NOTE}"; } 2>/dev/null || true'])

    def stop_with(self, note_body, make=None):
        """Tc_stop on an office desktop, with Tc_note replaced by `note_body` (None: the real one) and the two minutes
        not waited: (seconds it took, the console's text, the shell's output, the folder)."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        if make:
            make(root)
        (root / 'cmdline').write_text('boot=live\n', encoding='utf-8')
        step = root / 'step'
        step.write_text(LIVE_STEP.read_text(encoding='utf-8').replace('> /dev/console', f'>> {root}/console')
                        .replace('$(cat /proc/cmdline)', f'$(command cat {root}/cmdline)')
                        .replace('> /dev/kmsg', f'>> {root}/kmsg'), encoding='utf-8', newline='\n')
        # with the real note, the two minutes wait for its job (a note that blocks then fails the test by its timeout)
        wait = '' if note_body else 'wait; '
        script = ('mount () { return 1; }; sync () { :; }; sleep () { ' + wait + 'echo SLEEP "$1"; }; '
                  'poweroff () { echo POWEROFF; exit 0; }; . "$1"; '
                  + (f'Tc_note () {{ {note_body}; }}; ' if note_body else '') +
                  '_TC_ROUTE=desktop; _TC_MEDIUM="$2"; Tc_stop refused_check "why"')
        began = time.monotonic()
        done = subprocess.run([SH, '-c', script, 'sh', str(step), str(root)], capture_output=True, text=True,
                              timeout=30)
        took = time.monotonic() - began
        console = (root / 'console').read_text(encoding='utf-8') if (root / 'console').exists() else ''
        return took, console, done.stdout.split(), root

    @unittest.skipUnless(SH and os.name != 'nt', 'needs a POSIX sh')
    def test_a_note_that_never_finishes_neither_holds_the_screen_nor_the_switch_off(self):
        # review of 31 December 2026: a stick that does not answer must not leave a blank screen that never goes off
        root_pid = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root_pid, True)
        pid_file = root_pid / 'pid'

        def stop_the_sleeper():
            try:
                os.kill(int(pid_file.read_text().strip()), 9)
            except (OSError, ValueError):
                pass
        self.addCleanup(stop_the_sleeper)
        took, console, out, _ = self.stop_with(f"sh -c 'echo $$ > {pid_file}.new; mv {pid_file}.new {pid_file}; "
                                               "exec sleep 60'")
        self.assertLess(took, 20)
        for _ in range(200):          # the note's job is still running on its own: its sleeper is stopped at the end
            if pid_file.exists():
                break
            time.sleep(0.05)
        self.assertTrue(pid_file.exists(), 'the note step was started')
        self.assertEqual(console.rsplit(CLEAR, 1)[-1], STOP_TEXT + '\n')
        self.assertEqual(out, ['SLEEP', '120', 'POWEROFF'])
        # the sentence comes before anything is mounted or written
        text = LIVE_STEP.read_text(encoding='utf-8')
        stop = text[text.index('Tc_stop ()'):]
        stop = stop[:stop.index('\n}\n')]
        self.assertLess(stop.index('This PC did not start'), stop.index('Tc_note'))
        self.assertIn(') < /dev/null > /dev/null 2>&1 &', stop)
        self.assertLess(stop.index('&\n'), stop.index('sleep 120'))

    @unittest.skipUnless(SH and os.name != 'nt', 'needs a POSIX sh')
    def test_a_fifo_link_or_folder_named_like_the_note_is_left_alone(self):
        def fifo(root):
            os.mkfifo(root / 'start-refused.txt')

        def link(root):
            (root / 'vault.img').write_bytes(b'v' * 64)
            (root / 'start-refused.txt').symlink_to(root / 'vault.img')

        def folder(root):
            (root / 'start-refused.txt').mkdir()
        for make in (fifo, link, folder):
            with self.subTest(make=make.__name__):
                took, console, out, root = self.stop_with(None, make)
                self.assertLess(took, 20)
                self.assertEqual(out[-1], 'POWEROFF')
                self.assertEqual(console.rsplit(CLEAR, 1)[-1], STOP_TEXT + '\n')
                if make is link:
                    self.assertEqual((root / 'vault.img').read_bytes(), b'v' * 64, 'never written through a link')

    def test_the_hook_carries_the_script_gpgv_and_every_update_keyring(self):
        text = HOOK.read_text(encoding='utf-8')
        self.assertIn('copy_exec /usr/bin/gpgv', text)
        self.assertIn('update-keyring*.gpg', text)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('hooks/thinclient-verify', customize)          # made executable in the image


class BiosLoader(unittest.TestCase):
    def test_the_stick_gets_a_bios_loader_in_the_gap_and_keeps_its_partition_numbers(self):
        text = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')
        self.assertIn('sgdisk -n 7:34:2047 -t 7:ef02 -c 7:TC_BIOS', text)
        self.assertIn('grub-mkimage -O i386-pc', text)
        self.assertIn('$((0x5c))', text)      # the start code learns where core.img starts
        self.assertIn('count=440', text)      # only the start code: the protective MBR's table stays
        self.assertIn('--signed-list', text)
        container = (MODULE / 'stick_in_container.sh').read_text(encoding='utf-8')
        self.assertIn('grub-pc-bin', container)

    def test_the_menu_offers_the_pcs_own_disk_on_bios_only(self):
        text = (MODULE / 'templates/stick-grub.cfg').read_text(encoding='utf-8')
        # P265: and only on a PC started from a stick, when that disk has a partition table
        self.assertIn('if [ "$tc_case" != disk -a "$grub_platform" = pc ]; then', text)
        self.assertIn('probe --set=tcown --partmap (hd1)', text)
        self.assertIn('drivemap -s (hd0) (hd1)', text)


class KeptList(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        cmd = self.root / 'cmdline'
        cmd.write_text('boot=live tc_slot=A quiet\n', encoding='utf-8')
        self.mod = load(str(cmd))
        self.parts = {name: self.root / name for name in ('TC_EFI', 'TC_A', 'TC_B')}
        for path in self.parts.values():
            path.mkdir()
        (self.parts['TC_EFI'] / 'EFI/debian').mkdir(parents=True)
        self.state = self.parts['TC_EFI'] / 'EFI/debian/grubenv'
        self.mod.write_state(str(self.state), {'slot': 'A', 'trial': '', 'tries': '0', 'version_a': 'v2', 'version_b': ''})

        @contextlib.contextmanager
        def mounted(label, rw=True):
            yield str(self.parts[label])
        for name, value in (('mounted', mounted), ('MEDIUM', str(self.root / 'no-medium')),
                            ('VERIFY', str(self.root / 'verify'))):
            patch = mock.patch.object(self.mod, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def serve(self, version='v2'):
        site = self.root / 'site'
        (site / version).mkdir(parents=True, exist_ok=True)
        for name, data in (('vmlinuz', b'k' * 100), ('initrd.img', b'i' * 200), ('filesystem.squashfs', b's' * 5000)):
            (site / version / name).write_bytes(data)
        (site / 'latest.json').write_text(json.dumps(stick_manifest.manifest(site, version)), encoding='utf-8')
        (site / 'latest.json.sig').write_bytes(b'sig')
        return {'update_url': site.as_uri(), 'update_max_kbps': 0}

    def fill_slot(self, slot, version, squash=b's' * 5000):
        folder = self.parts[f'TC_{slot}']
        (folder / 'live').mkdir(exist_ok=True)
        (folder / 'vmlinuz').write_bytes(b'k' * 100)
        (folder / 'initrd.img').write_bytes(b'i' * 200)
        (folder / 'live/filesystem.squashfs').write_bytes(squash)
        (folder / 'version').write_text(version + '\n', encoding='utf-8')

    def test_an_update_keeps_its_signed_list_in_the_slot_it_wrote(self):
        conf = self.serve('v3')
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.update(conf), 0)
        self.assertEqual((self.parts['TC_B'] / 'latest.json.sig').read_bytes(), b'sig')
        self.assertEqual(json.loads((self.parts['TC_B'] / 'latest.json').read_text(encoding='utf-8'))['version'], 'v3')

    def test_an_update_of_a_release_stick_marks_the_slot_it_wrote_and_of_a_test_stick_does_not(self):
        conf = self.serve('v3')
        (self.root / 'verify').write_text('slot=A\nresult=verified v2\nseconds=1\nrelease=1\n', encoding='utf-8')
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.update(conf), 0)
        self.assertTrue((self.parts['TC_B'] / 'release-stick').exists())

    def test_an_update_of_a_test_stick_leaves_no_mark(self):
        conf = self.serve('v3')
        (self.root / 'verify').write_text('slot=A\nresult=unverified no signed list in this slot\nrelease=0\n',
                                          encoding='utf-8')
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.update(conf), 0)
        self.assertFalse((self.parts['TC_B'] / 'release-stick').exists())

    def test_an_unverified_slot_gets_the_published_list_when_it_is_for_its_version_and_matches(self):
        self.fill_slot('A', 'v2')
        (self.root / 'verify').write_text('slot=A\nresult=unverified no signed list in this slot\nseconds=0\n')
        conf = self.serve('v2')
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.backfill_list('A', conf), 'kept')
        self.assertTrue((self.parts['TC_A'] / 'latest.json.sig').exists())

    def test_a_changed_slot_or_another_version_gets_no_list(self):
        self.fill_slot('A', 'v2', squash=b'x' * 5000)
        (self.root / 'verify').write_text('result=unverified no signed list in this slot\n')
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.backfill_list('A', self.serve('v2')), 'mismatch')
            self.assertEqual(self.mod.backfill_list('A', self.serve('v9')), 'another version')
        self.assertFalse((self.parts['TC_A'] / 'latest.json').exists())

    def test_a_verified_start_or_no_check_does_nothing(self):
        (self.root / 'verify').write_text('result=verified v2\n')
        self.assertEqual(self.mod.backfill_list('A', {'update_url': 'file:///nowhere'}), 'nothing to do')


if __name__ == '__main__':
    unittest.main()
