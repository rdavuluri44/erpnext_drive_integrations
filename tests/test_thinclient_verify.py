"""P221: the start-time image check (tc-verify-slot), the stick's BIOS loader and the signed list kept in a slot."""
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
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
        self.assertIn('poweroff -f', text)                          # neither: no start, no shell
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

    def run_check(self, line, bad=(), screen_fifo=False, console_fifo=False, this=None):
        """Verify_checksums on an office desktop's TC_DATA (no mounts), with a stand-in for tc-verify-slot that refuses
        a slot folder holding a file named bad. Returns (console and stand-in output lines, grubenv text)."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        medium = root / 'medium'
        for folder in ('live', 'live-b'):
            (medium / folder).mkdir(parents=True)
            (medium / folder / 'filesystem.squashfs').write_bytes(b's')
        for folder in bad:
            (medium / folder / 'bad').write_text('x', encoding='utf-8')
        env_text = '# GRUB Environment Block\nslot=A\n'
        (medium / 'grubenv').write_text(env_text + '#' * (1024 - len(env_text)), encoding='utf-8', newline='\n')
        (root / 'run').mkdir()
        (root / 'cmdline').write_text(line + '\n', encoding='utf-8')
        fake = root / 'tc-verify-slot'
        fake.write_text('#!/bin/sh\nif [ -e "$2/bad" ]; then echo "refused file"; exit 3; fi\n'
                        'echo "verified v1"; exit 0\n', encoding='utf-8', newline='\n')
        fake.chmod(0o755)
        text = (LIVE_STEP.read_text(encoding='utf-8')
                .replace('$(cat /proc/cmdline)', f'$(command cat {root}/cmdline)')
                .replace('/usr/local/lib/thinclient/tc-verify-slot', str(fake))
                .replace('/run/thinclient-verify', f'{root}/run/thinclient-verify')
                .replace('> /dev/console', f'>> {root}/console')
                .replace('> /dev/kmsg', f'>> {root}/kmsg'))
        step = root / 'step'
        step.write_text(text, encoding='utf-8', newline='\n')
        # sleep: the long waits skipped, the short ones (Tc_say's tenths of a second for the screen) kept
        script = ('mount () { return 1; }; umount () { :; }; sync () { :; }; '
                  'sleep () { case "$1" in 0.*) command sleep "$1" ;; esac; }; '
                  'reboot () { echo REBOOT; exit 0; }; poweroff () { echo POWEROFF; exit 0; }; '
                  '. "$1"; Verify_checksums "$2"; echo "rc=$?"')
        keep = {k: v for k, v in os.environ.items()
                if k not in ('MODULE', 'PERSISTENCE', 'FETCH', 'MODULETORAM', 'PLAIN_ROOT')}
        keep['TC_SCREEN_DEV'] = str(root / 'screen')
        keep['TC_CONSOLE_DEV'] = str(root / 'console')
        keep['TC_THIS_SYSTEM'] = str(root / 'this-system')
        if this is not None:   # the start line the build wrote (thinclient.py render)
            (root / 'this-system').write_text(this + '\n', encoding='utf-8', newline='\n')
        if screen_fifo:   # a named pipe nobody reads: opening it blocks, as a screen that does not answer
            os.mkfifo(root / 'screen')
        if console_fifo:  # the same for the console itself (no serial port named: /dev/console is the screen)
            os.mkfifo(root / 'console')
        done = subprocess.run([SH, '-c', script, 'sh', str(step), str(medium)], capture_output=True, text=True,
                              env=keep, timeout=60)
        if screen_fifo:
            (root / 'screen').unlink()
        if console_fifo:
            (root / 'console').unlink()
        console = (root / 'console').read_text(encoding='utf-8') if (root / 'console').exists() else ''
        kmsg = (root / 'kmsg').read_text(encoding='utf-8') if (root / 'kmsg').exists() else ''
        self.last_kmsg = kmsg
        self.last_console = console
        self.last_screen = (root / 'screen').read_text(encoding='utf-8') if (root / 'screen').exists() else ''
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

    @unittest.skipUnless(SH and os.name != 'nt', 'needs a POSIX sh')
    def test_a_refusal_reaches_the_screen_whatever_the_console_and_never_twice(self):
        # 28 December 2026: a stick whose line names the serial port last (boot.serial_log) was refused on a laptop
        # with no serial port; every text went to /dev/console, the serial port, and the screen kept the start line
        # until the PC turned off. The texts are Table 5's "as today"; only where they go is new.
        texts = ('The system in slot A was not started: file.', 'Neither version on this stick passed its check.',
                 'This PC is not started from it. Write the stick again from the current download, or ask IT.')
        base = 'boot=live verify-checksums toram tc_route=desktop live-media-path=/live tc_data=1A2B tc_slot=A'
        for consoles, on_screen in (('console=tty0 console=ttyS0,115200n8', True),   # serial last: the screen too
                                    ('console=ttyS0,115200n8 console=tty0', False),  # the screen is the console
                                    ('', False)):                                     # no console= at all
            with self.subTest(consoles=consoles):
                out, _ = self.run_check(f'{base} {consoles}'.strip(), bad=('live', 'live-b'))
                self.assertIn('POWEROFF', out)
                for text in texts:
                    self.assertEqual(self.last_console.count(text), 1, self.last_console)   # as before
                    self.assertEqual(self.last_screen.count(text), 1 if on_screen else 0, self.last_screen)
                # the check's own line stays off the screen (Table 5); the screen is cleared once, before its first
                # line, so the second text never wipes the first
                self.assertNotIn('Image check', self.last_screen)
                self.assertEqual(self.last_screen.count('\033[2J'), 1 if on_screen else 0)
                self.assertTrue(self.last_screen.startswith('\033[2J') if on_screen else True)
        # the other slot taking over is said on the screen too
        out, _ = self.run_check(f'{base} console=tty0 console=ttyS0,115200n8', bad=('live',))
        self.assertIn('REBOOT', out)
        self.assertIn('Starting the other version on this stick', self.last_screen)
        # a screen that never answers (a write that blocks) holds up neither the texts on the console nor the
        # switching off
        out, _ = self.run_check(f'{base} console=tty0 console=ttyS0,115200n8', bad=('live', 'live-b'),
                                screen_fifo=True)
        self.assertIn('POWEROFF', out)
        self.assertEqual(self.last_console.count(texts[2]), 1, self.last_console)
        # 28 December 2026: with serial_log off the console IS the screen; a console that never answers holds up
        # neither the switching off nor the other slot taking over
        out, _ = self.run_check(base, bad=('live', 'live-b'), console_fifo=True)
        self.assertIn('POWEROFF', out)
        out, grubenv = self.run_check(base, bad=('live',), console_fifo=True)
        self.assertIn('REBOOT', out)
        self.assertIn('slot=B', grubenv)

    def test_the_hook_carries_the_script_gpgv_and_every_update_keyring(self):
        text = HOOK.read_text(encoding='utf-8')
        self.assertIn('copy_exec /usr/bin/gpgv', text)
        self.assertIn('update-keyring*.gpg', text)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('hooks/thinclient-verify', customize)          # made executable in the image


class StartLine(unittest.TestCase):
    """29 December 2026 (owner: "go, add that line"): every start logs "this system: <version>, settings <SHA-256 of
    the profile file>", the same line as the Windows client's, written at build time and logged by the image check."""

    LINE = re.compile(r'this system: [A-Za-z0-9._-]{1,64}, settings [0-9a-f]{64}')

    def test_the_build_writes_the_line_with_the_profile_files_own_sha256(self):
        sys.path.insert(0, str(MODULE))
        import thinclient as tc
        profile = MODULE / 'profile.example.json'
        want = f'this system: 20261229-abc1234, settings {hashlib.sha256(profile.read_bytes()).hexdigest()}'
        with tempfile.TemporaryDirectory() as d:
            with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(tc.main(['render', '--profile', str(profile), '--out', d, '--version', '20261229-abc1234']), 0)
            got = (Path(d) / 'rootfs' / tc.THIS_SYSTEM).read_text(encoding='utf-8')
        self.assertEqual(got, want + '\n')   # exactly the line: nothing else in the file
        self.assertRegex(got.strip(), '^' + self.LINE.pattern + '$')
        with self.assertRaises(tc.ProfileError):
            tc.this_system_line('v1', 'not-a-sha')

    def test_the_build_uses_the_cli_render_and_the_hook_copies_the_line(self):
        self.assertIn('thinclient.py" render --profile "$profile"', (MODULE / 'build.sh').read_text(encoding='utf-8'))
        hook = (MODULE / 'rootfs/etc/initramfs-tools/hooks/thinclient-verify').read_text(encoding='utf-8')
        self.assertIn('cp -p /etc/thinclient/this-system "${DESTDIR}/etc/thinclient/this-system"', hook)
        # the build reads it back out of the finished start-up image and stops when it is missing or different
        build = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        made = build.index('update-initramfs -u -k all')
        check = build.index('in_root unmkinitramfs', made)
        self.assertIn('[ "$got" = "$want" ] || {', build[check:])
        self.assertIn('exit 1', build[check:build.index('done', check)])

    @unittest.skipUnless(SH and os.name != 'nt', 'needs a POSIX sh')
    def test_every_start_logs_the_line_first_also_a_refused_one(self):
        this = 'this system: 20261229-abc1234, settings ' + 'a' * 64
        base = 'boot=live verify-checksums toram tc_route=desktop live-media-path=/live tc_data=1A2B'
        runs = StartUpImage('run_check')
        runs.addCleanup = self.addCleanup
        for bad in ((), ('live', 'live-b')):
            with self.subTest(refused=bool(bad)):
                runs.run_check(f'{base} tc_slot=A tc_boot=current', bad=bad, this=this)
                first = runs.last_kmsg.splitlines()[0]
                self.assertEqual(first, f'<5>thinclient-verify: {this}')   # the journal shows "this system: ..."
                self.assertEqual(runs.last_kmsg.count('this system: '), 1)
        runs.run_check(f'{base} tc_slot=A tc_boot=current', this=None)   # an image without the file: no such line
        self.assertNotIn('this system:', runs.last_kmsg)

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
