"""P195 (owner, 7 December 2026): an office desktop without a stick. The bundle carries the signed boot files, the
system and two PowerShell scripts; it holds no key; the install is undone by the uninstall script; the risks are
handled (BitLocker suspended for one restart, the signed shim, the boot order restored after a Windows update)."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
WIN = MODULE / 'windows'
sys.path.insert(0, str(MODULE))
import thinclient as tc  # noqa: E402
import os  # noqa: E402
os.environ.setdefault('TC_WEB_NEVER', str(ROOT / 'tests/fixtures/thinclient_web_never.json'))  # P374: an image needs its never-list
sys.path.insert(0, str(MODULE / 'rootfs/usr/local/lib/thinclient'))
import tcsdboot  # noqa: E402
# pwsh on the GitHub runners; Windows PowerShell 5.1 on a Windows laptop (the version install.cmd runs).
POWERSHELL = shutil.which('pwsh') or (shutil.which('powershell') if sys.platform == 'win32' else None)


class Bundle(unittest.TestCase):
    def test_the_menu_starts_the_thin_client_and_offers_every_other_system(self):
        cfg = (MODULE / 'templates' / 'desktop-grub.cfg').read_text(encoding='utf-8')
        self.assertTrue(cfg.startswith('# thinclient-desktop'), 'the uninstaller recognises its own menu by this line')
        # Found by the partition's own ID, never the label a plugged-in stick also has (owner, 10 December 2026)
        self.assertNotIn('by-label', cfg)
        self.assertNotRegex(cfg, r'search [^\n]*--label')
        self.assertIn('search --no-floppy --fs-uuid --set=tcroot @DATA_UUID@', cfg)
        self.assertIn('live-media=/dev/disk/by-uuid/@DATA_UUID@', cfg)
        self.assertIn('tc_data=@DATA_UUID@', cfg)
        self.assertIn('tc_route=desktop tc_slot=$pick', cfg)
        self.assertIn('set timeout=@SECONDS@', cfg)
        # P218 (owner, 10 December 2026): no fixed Windows line; every system the PC has, found at each start
        self.assertNotIn('chainloader /EFI/Microsoft/Boot/bootmgfw.efi', cfg)
        self.assertIn('for tcdev in (*); do', cfg)
        self.assertIn('if [ -f $tcdev/EFI/Microsoft/Boot/bootmgfw.efi ]; then', cfg)
        self.assertIn('for tcefi in $tcdev/EFI/*; do', cfg)
        for loader in ('shimx64.efi', 'grubx64.efi', 'systemd-bootx64.efi'):
            self.assertIn(f'if [ -f "$tcefi/{loader}" ]', cfg)
        self.assertIn("'^([Bb][Oo][Oo][Tt]|[Mm]icrosoft|thinclient|debian)$'", cfg, 'our own files and the fallback copy')
        self.assertIn('"$tclabel" != TC_EFI -a "$tclabel" != TC_INSTALL', cfg, "a stick's partitions are left out")
        self.assertIn('{ set root=$2; chainloader $3 }', cfg)
        self.assertLess(cfg.index('menuentry "$tcstarted"'), cfg.index('menuentry "Windows"'))

    def test_the_wait_and_the_default_line_come_from_the_signed_settings(self):
        cfg = (MODULE / 'templates' / 'desktop-grub.cfg').read_text(encoding='utf-8')
        self.assertLess(cfg.index('load_env -f ($tcroot)/grubenv'), cfg.index('set timeout=$menu_wait'))
        # P249: menu_wait first; menu_seconds (written for menus from before P249) only without it
        self.assertIn('if [ -n "$menu_wait" ]; then set timeout=$menu_wait\nelif [ -n "$menu_seconds" ]; then '
                      'set timeout=$menu_seconds; fi', cfg)
        self.assertIn('submenu "$tcstarted" --hotkey " " --id thinclient {', cfg)   # P296: the line, a submenu
        self.assertEqual(cfg.count('--id tc-other'), 2, 'only the first other system can be the default')
        self.assertIn('if [ "$menu_default" = other ]; then', cfg)
        self.assertIn('-z "$trial"', cfg.split('if [ "$menu_default" = other ]')[1], 'never while a trial is pending')

    def test_the_boot_name_is_thin_client_everywhere_a_person_sees_it(self):
        # P206 (owner, 10 December 2026) named the boot by the deployment's brand; replaced 15 December 2026 (owner:
        # "its not <company> until its enrolled"): always "Thin Client", whatever the profile says
        # P296 (owner, 18 December 2026): both GRUB menus' line says where the PC started from instead
        cfg = (MODULE / 'templates' / 'desktop-grub.cfg').read_text(encoding='utf-8')
        self.assertIn('submenu "$tcstarted" --hotkey " " --id thinclient {', cfg)
        self.assertNotIn('menuentry "Thin client', cfg)
        stick_cfg = (MODULE / 'templates' / 'stick-grub.cfg').read_text(encoding='utf-8')
        self.assertIn('set tctitle="Thin client ($tcshort)"', stick_cfg, 'P313: the PC\'s own disk\'s list')
        desktop = (MODULE / 'build_desktop.sh').read_text(encoding='utf-8')
        self.assertIn('-e "s|@NAME@|$boot_name|"', desktop)
        self.assertIn('find efi live version boot-name -type f', desktop, 'the name is in the checked files')
        stick = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')
        self.assertIn('-e "s|@NAME@|$boot_name|"', stick)
        build = (MODULE / 'build.sh').read_text(encoding='utf-8')
        self.assertIn('cp "$work/render/boot-name.txt" "$dest/boot-name.txt"', build)
        install = (WIN / 'install-thinclient.ps1').read_text(encoding='utf-8')
        self.assertIn("bcdedit /copy '{bootmgr}' /d $bootName", install)
        self.assertIn('bcdedit /set $upgrade.entry description $bootName', install)
        self.assertNotIn("/d 'Thin client'", install)
        linux = (MODULE / 'linux' / 'install-thinclient.sh').read_bytes().decode('utf-8')
        self.assertIn("entry_label='Thin Client'", linux)
        self.assertIn("$bootName = 'Thin Client'", install)
        for text in (desktop, stick):
            self.assertIn("boot_name='Thin Client'", text)
            self.assertNotIn('boot_name=$(head', text)
        self.assertEqual(tc.BOOT_NAME, 'Thin Client')
        self.assertEqual(tcsdboot.BOOT_NAME, tc.BOOT_NAME)
        # one rule for the name in the profile check, the builders and both installers
        rule = "^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,31}$"
        for text in (desktop, stick, linux):
            self.assertIn(rule, text)
        self.assertEqual(tc.BRAND_NAME.pattern, rule)

    def test_the_profile_checks_the_brand_name_but_the_boot_name_is_always_thin_client(self):
        brand = json.loads((ROOT / 'branding/unformat/brand.json').read_text(encoding='utf-8'))
        self.assertEqual(tc.DEFAULTS['brand_name'], brand['name'])
        example = json.loads((MODULE / 'profile.example.json').read_text(encoding='utf-8'))
        for good in ('Unformat', 'Acme Ltd.', 'A1 (North)', 'x'):
            tc.check_profile(example | {'brand_name': good})
        for bad in ('', ' lead', 'quote"', 'dollar$', 'amp&', 'pipe|', 'back\\slash', 'x' * 33, 7):
            with self.assertRaises(tc.ProfileError, msg=repr(bad)):
                tc.check_profile(example | {'brand_name': bad})
        with tempfile.TemporaryDirectory() as out:
            tc.render(tc.check_profile(example | {'brand_name': 'Acme'}), Path(out), 'v1')
            self.assertEqual((Path(out) / 'boot-name.txt').read_text(encoding='utf-8'), 'Thin Client\n')

    def test_two_slots_with_a_trial_that_falls_back(self):
        # Updates for desktops (owner, 10 December 2026): slot A is /live, slot B /live-b, as the stick's slots.
        cfg = (MODULE / 'templates' / 'desktop-grub.cfg').read_text(encoding='utf-8')
        self.assertIn('load_env -f ($tcroot)/grubenv', cfg)
        self.assertIn('save_env -f ($tcroot)/grubenv tries trial', cfg)
        self.assertIn('if [ "$pick" = B ]; then set tcdir=live-b; else set pick=A; set tcdir=live; fi', cfg)
        self.assertIn('linux /$tcdir/vmlinuz', cfg)
        self.assertIn('initrd /$tcdir/initrd.img', cfg)
        self.assertIn('live-media-path=/$tcdir', cfg)
        stick = (MODULE / 'templates' / 'stick-grub.cfg').read_text(encoding='utf-8')
        trial = 'if [ -n "$trial" ]; then\n  if [ "$tries" = 2 ]; then set tries=1\n  elif [ "$tries" = 1 ]; then set tries=0'
        self.assertIn(trial, cfg)
        self.assertIn(trial, stick, 'the same fall-back rule as the stick')

    def test_the_builder_leaves_the_id_to_the_installer_and_drops_the_sticks_folder(self):
        text = (MODULE / 'build_desktop.sh').read_text(encoding='utf-8')
        self.assertIn("sed -e 's/ *live-media-path=[^ ]*//g' \"$src/stick-cmdline.txt\"", text)
        self.assertIn("grep -q '@DATA_UUID@'", text)

    def test_the_builder_checks_its_setting_and_ships_no_key(self):
        text = (MODULE / 'build_desktop.sh').read_text(encoding='utf-8')
        self.assertIn('--menu-seconds: 0 to 30', text)
        self.assertIn("out='' version='' seconds=5 dest=''", text, 'P313: the list shows from the first start')
        self.assertIn('mv "$dest/efi/sd/esp-entries" "$dest/efi/esp-entries"', text, "P249: Windows' own line")
        self.assertIn('shimx64.efi.signed', text)
        self.assertIn('SHA256SUMS', text)
        self.assertNotIn('authkey', text, 'no key in a desktop bundle: the first join is approved by an administrator')
        self.assertFalse((MODULE / 'desktop_in_container.sh').exists(), 'P218: no separate download')
        for name in ('build_desktop.sh', 'build_stick.sh', 'stick_in_container.sh'):
            if subprocess.run(['bash', '-n', str(MODULE / name)], capture_output=True).returncode not in (0,):
                self.fail(name + ' does not parse')

    def test_the_builder_refuses_a_bad_menu_time(self):
        with tempfile.TemporaryDirectory() as out:
            for bad in ('-1', '31', 'x'):
                done = subprocess.run(['bash', str(MODULE / 'build_desktop.sh'), '--out', out, '--version', 'v1',
                                       '--menu-seconds', bad], capture_output=True, text=True)
                self.assertNotEqual(done.returncode, 0, bad)


PARSE = r"""
$bad = 0
foreach ($f in $args) {
  $errors = $null
  [System.Management.Automation.Language.Parser]::ParseFile($f, [ref]$null, [ref]$errors) | Out-Null
  foreach ($e in $errors) { $bad++; "{0}:{1}: {2}" -f $f, $e.Extent.StartLineNumber, $e.Message }
}
exit $bad
"""


class Windows(unittest.TestCase):
    @unittest.skipUnless(POWERSHELL, 'PowerShell is not installed here; GitHub runners have pwsh')
    def test_scripts_parse(self):
        # A text check cannot see that "$version:" is a drive-qualified variable (10 December 2026): parse for real.
        scripts = [str(p) for p in sorted(WIN.glob('*.ps1'))]
        with tempfile.TemporaryDirectory() as tmp:
            check = Path(tmp) / 'parse.ps1'
            check.write_text(PARSE, encoding='utf-8')
            run = subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
                                  str(check), *scripts],
                                 capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    @unittest.skipUnless(shutil.which('pwsh'), 'PowerShell (pwsh) is not installed here; GitHub runners have it')
    def test_an_old_record_gives_a_plain_version_name(self):
        # P204: the installer before P195 kept Get-Content's whole answer as the version; read back from its JSON record
        # it is an object with the text and the path it came from, and that went into the boot settings.
        install = (WIN / 'install-thinclient.ps1').read_text(encoding='utf-8')
        function = re.search(r'(?ms)^function Plain-Version\(\$v\) \{.*?^\}$', install).group(0)
        check = function + r"""
$old = '{"version": {"value": "20261208-843c70e", "PSPath": "Microsoft.PowerShell.Core\\FileSystem::\\\\share\\x\\version", "ReadCount": 1}, "stage": "done"}' | ConvertFrom-Json
$out = @((Plain-Version $old.version), (Plain-Version '20261210-0f816b3'), (Plain-Version " 20261210-0f816b3`r`n"),
         (Plain-Version $null), (Plain-Version 'a b;c'), (Plain-Version '@{value=1}'))
$out -join '|'
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'check.ps1'
            path.write_text(check, encoding='utf-8')
            run = subprocess.run(['pwsh', '-NoProfile', '-NonInteractive', '-File', str(path)],
                                 capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.strip(), '20261208-843c70e|20261210-0f816b3|20261210-0f816b3|||')

    def test_the_version_name_is_made_plain_where_it_is_read(self):
        install = (WIN / 'install-thinclient.ps1').read_text(encoding='utf-8')
        self.assertIn('Set-Field $upgrade version (Plain-Version $upgrade.version)', install)
        self.assertIn("$version = Plain-Version (Get-Content (Join-Path $here 'version') -TotalCount 1)", install)
        self.assertNotRegex(install, r"version = \(Get-Content")

    def setUp(self):
        self.install = (WIN / 'install-thinclient.ps1').read_text(encoding='utf-8')
        self.uninstall = (WIN / 'uninstall-thinclient.ps1').read_text(encoding='utf-8')

    def test_runs_as_administrator_and_checks_first(self):
        for text in (self.install, self.uninstall):
            self.assertTrue(text.startswith('#Requires -RunAsAdministrator'))
        self.assertIn('SHA256SUMS', self.install)
        self.assertIn('Confirm-SecureBootUEFI', self.install)
        self.assertIn('Get-PartitionSupportedSize', self.install)
        self.assertLess(self.install.index('already has a Debian boot menu'),
                        self.install.index('Resize-Partition -DriveLetter C -Size $newSize'),
                        'the EFI partition is checked before C: is shrunk for a new setup')

    def test_bitlocker_is_suspended_for_one_restart_only(self):
        for text in (self.install, self.uninstall):
            self.assertIn("Suspend-BitLocker -MountPoint 'C:' -RebootCount 1", text)

    def test_the_signed_shim_is_the_boot_entry_and_it_comes_first(self):
        self.assertIn("path '\\EFI\\thinclient\\shimx64.efi'", self.install)
        self.assertIn("displayorder $guid /addfirst", self.install)
        self.assertIn('Register-ScheduledTask -TaskName $taskName -Xml $xml', self.install, 'a Windows update reordering is undone')
        # P305: the task runs the start-order guard, which puts the thin client first only while TC_DATA can start
        guard = (WIN / 'boot-guard.ps1').read_text(encoding='utf-8')
        self.assertIn("displayorder $r.entry /addfirst", guard)
        self.assertIn("displayorder '{bootmgr}' /addfirst", guard)

    def test_the_menu_gets_the_partitions_id_and_the_boot_state(self):
        self.assertIn("Write-Menu \"$e\\EFI\\debian\\grub.cfg\" $uuid", self.install)
        self.assertNotIn("Copy-Item (Join-Path $here 'efi\\grub.cfg')", self.install, 'never the bundle menu as it is')
        self.assertNotIn("Win32_LogicalDisk", self.install, 'P305: the ID is read on the partition device, no letter')
        self.assertIn("Write-GrubEnv \"$d\\grubenv\" ([ordered]@{ slot = 'A'", self.install)
        self.assertIn(".PadRight(1024, '#')", self.install, "grub's state file is exactly 1024 bytes")

    def test_a_pc_already_set_up_is_upgraded_in_place(self):
        # Owner, 10 December 2026: "allow upgrading to the new image if it already has earlier efi image".
        self.assertNotIn('Run uninstall-thinclient.ps1 first."', self.install.split('$upgrade = $null')[1][:300])
        up = self.install[self.install.index('if ($upgrade) {'):self.install.index('$need = $system + 160MB')]
        # P296: a part-way setup (a larger TC_DATA being made is picked up by Upgrade) gets only Remove or Cancel
        self.assertIn("if (([string]$was) -ne 'done' -and ([string]$was) -notlike 'regrow-*') {", self.install)
        self.assertNotIn("$was -ne 'done' -and -not $regrowing) { throw", self.install)
        self.assertIn("$idle = if ($good -eq 'A') { 'B' } else { 'A' }", up)
        self.assertIn("$dir = if ($idle -eq 'A') { 'live' } else { 'live-b' }", up)
        self.assertIn("-ne 'TC_DATA'", up, 'only our own partition is written to')
        self.assertNotIn('vault.img', up, 'the vault, so the approval, is kept')
        self.assertNotIn('Resize-Partition', up)
        # Owner, 23 December 2026: no room for desks or a build machine next to Windows (C: never shrinks for them)
        self.assertNotIn('desksWanted', self.install)
        self.assertNotIn('buildWanted', self.install)
        self.assertNotIn('New-Partition', up)
        self.assertNotIn('Format-Volume', up)
        # the trial is written last: until then the PC starts the version it had
        self.assertGreater(up.index("$boot['trial'] = $idle"), up.index('Write-Menu'))
        self.assertGreater(up.index("$boot['trial'] = $idle"), up.index("[IO.File]::Copy($f.FullName, \"$d\\$dir\\"))
        self.assertIn('$d = TcData-Path $upgrade.disk', up, 'P305: written through its partition device, never mounted')
        self.assertNotIn('Mount-TcData $', self.install)
        self.assertIn('Install-Guard', up, 'P305: an upgraded PC gets the start-order guard')

    def test_uninstall_undoes_everything(self):
        for step in ('bcdedit /delete', 'Unregister-ScheduledTask', 'EFI\\thinclient', 'Remove-Partition',
                     'SizeMax', 'Remove-Item -Force $state'):
            self.assertIn(step, self.uninstall)
        self.assertIn("-ne 'TC_DATA'", self.uninstall, 'only our own partition is removed')

    def test_a_failed_setup_is_undone(self):
        # acts-76's review, 7 December 2026: the record is written before C: shrinks, every step moves its stage, a
        # failure runs the uninstaller, and the uninstaller undoes only what the stage reached.
        rec = self.install.index("$rec = [ordered]@{ stage = 'started'")
        self.assertLess(rec, self.install.index('Resize-Partition -DriveLetter C -Size $newSize'),
                        'the record comes before the shrink')
        for stage in ('shrunk', 'partition', 'efi', 'entry', 'done'):
            self.assertIn(f"$rec.stage = '{stage}'", self.install)
        self.assertIn("& (Join-Path $here 'uninstall-thinclient.ps1')", self.install)
        self.assertIn('throw $failure', self.install)
        self.assertIn("$stage = if ($s.stage) { $s.stage } else { 'done' }", self.uninstall, 'old records are finished setups')
        self.assertIn('if ($s.partition_offset -and -not $fromStick)', self.uninstall)
        self.assertIn('if ($s.entry)', self.uninstall)
        self.assertIn('[int64]$s.c_size_before', self.uninstall, 'C: grows back only to its old size')
        self.assertIn('could not put the thin client first', self.install)

    def test_the_checksum_list_is_compared_with_the_published_one(self):
        self.assertIn('$SumsSha256', self.install)
        self.assertIn('the bundle was changed', self.install)

    def test_fast_startup_is_turned_off_and_put_back(self):
        """Owner, 8 December 2026: a dual-boot laptop's Wi-Fi did not work; Windows' Fast startup leaves the card
        half asleep. The old value is recorded first and set back by the uninstaller."""
        self.assertIn('HiberbootEnabled', self.install)
        self.assertLess(self.install.index('hiberboot_before'), self.install.index('Set-ItemProperty -Path $power'))
        self.assertIn('hiberboot_before', self.uninstall)
        self.assertIn("'unset'", self.uninstall)

    def test_install_cmd_runs_the_installer_as_administrator_with_the_fingerprint(self):
        cmd = (WIN / 'install.cmd').read_text(encoding='utf-8')
        self.assertIn('-Verb RunAs', cmd)
        self.assertIn('install-thinclient.ps1" -SumsSha256 %SUMS%', cmd)
        self.assertIn('set SUMS=@SUMS@', cmd)
        build = (MODULE / 'build_desktop.sh').read_text(encoding='utf-8')
        self.assertIn('s/@SUMS@/$sums/', build)
        self.assertIn('fingerprint (SHA-256 of SHA256SUMS)', build)
        # install.cmd is not in SHA256SUMS: the list covers efi, live and version only
        self.assertIn('find efi live version boot-name -type f', build)


LINUX = MODULE / 'linux'


class Linux(unittest.TestCase):
    """The Linux PC (owner, 7 December 2026: "in the uefi boot, pl add instructions for linux systems too")."""

    def setUp(self):
        self.install = (LINUX / 'install-thinclient.sh').read_text(encoding='utf-8')
        self.uninstall = (LINUX / 'uninstall-thinclient.sh').read_text(encoding='utf-8')
        self.readme = (LINUX / 'README.txt').read_text(encoding='utf-8')

    @staticmethod
    def code(text):
        """The script without its comment lines, so a comment cannot satisfy or break a check."""
        return '\n'.join(line for line in text.splitlines() if not line.lstrip().startswith('#'))

    def test_both_scripts_parse(self):
        for name in ('install-thinclient.sh', 'uninstall-thinclient.sh'):
            done = subprocess.run(['bash', '-n', str(LINUX / name)], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, name + ': ' + done.stderr)

    def test_the_bundle_carries_the_linux_scripts(self):
        text = (MODULE / 'build_desktop.sh').read_text(encoding='utf-8')
        self.assertIn('cp -r "$here/linux" "$dest/linux"', text)

    def test_never_shrinks_resizes_or_moves_a_partition(self):
        # P222 (owner, 11 December 2026): an upgrade grows a smaller TC_DATA into unallocated space right after it, at
        # the same start, and only there (grow_tc_data); nothing else is ever resized, and nothing is shrunk or moved.
        grow = re.search(r'(?ms)^grow_tc_data\(\) \{.*?^\}$', self.install).group(0)
        self.assertIn('run sgdisk -d "$pn" -n "$pn:$st:$want"', grow, 'the same partition, at the same start')
        self.assertIn('-u "$pn:$guid"', grow, 'and the same partition ID')
        self.assertIn('if [ "$want" -ge "$next" ]', grow, 'only into free space before the next partition')
        self.assertIn('[ "$size_mb" -lt $((grow_to_mb - 64)) ] || return 0', grow, 'only ever larger')
        self.assertIn('if [ "$fs" != ext4 ]', grow)
        self.assertRegex(grow, r'resize2fs "\$part" >', 'resize2fs without a size: it fills the partition, never shrinks')
        code = self.code(self.install.replace(grow, '')) + self.code(self.uninstall)
        for forbidden in ('resize2fs', 'resizepart', 'sgdisk -r', '--transpose', 'lvreduce', 'lvresize',
                          'btrfs filesystem resize', 'ntfsresize', 'parted'):
            self.assertNotIn(forbidden, code)
        self.assertNotRegex(code, r'sgdisk\b[^\n]*\s-(?:e|m|G|Z|z|o)\b', 'no table rewrite, merge or zap')
        self.assertIn('sgdisk -F', self.install, 'the free space is looked up, never made')
        self.assertIn('sgdisk -E', self.install)
        self.assertIn('never shrinks or moves a partition', self.install)
        self.assertIn('GParted', self.install, 'the person is told how to free space')

    def test_the_new_partition_is_tc_data_in_the_free_block(self):
        self.assertIn('sgdisk -n "$partnum:$start:$end"', self.install)
        self.assertIn('-c "$partnum:TC_DATA"', self.install)
        self.assertIn('-A "$partnum:set:62" -A "$partnum:set:63"', self.install, 'hidden and no automount, as on Windows')
        # P223: FAT32 with systemd-boot's XBOOTLDR type, where systemd-boot reads its lines and the system's kernel
        self.assertIn('mkfs.vfat -F 32 -n TC_DATA', self.install)
        self.assertIn('-t "$partnum:ea00"', self.install)
        self.assertIn('if [ "$end" -gt "$last" ]', self.install)

    def test_dry_run_changes_nothing(self):
        self.assertIn('--dry-run) dry=1', self.install)
        self.assertIn('--dry-run) dry=1', self.uninstall)
        self.assertIn('if [ "$dry" = 1 ]; then printf \'[dry-run] would run:\'', self.install)
        self.assertIn('[ "$dry" = 1 ] && return 0', self.install, 'no record in a dry run')
        self.assertIn('[ "$dry" = 1 ] || changing=1', self.install, 'a dry run never runs the uninstall')
        # Every change goes through run (printed, not done, in a dry run); none is called bare.
        for text, changes in ((self.install, ('sgdisk -n', 'mkfs.vfat', 'efibootmgr -q -c', 'efibootmgr -q -o',
                                              'systemctl enable', 'cp "$menu"')),
                              (self.uninstall, ('sgdisk -d', 'efibootmgr -q -b', 'efibootmgr -q -o',
                                                'rm -rf "$esp_mnt/EFI/thinclient"'))):
            for change in changes:
                self.assertRegex(text, r'(?m)\brun ' + re.escape(change), change)
                self.assertNotRegex(text, r'(?m)^\s*' + re.escape(change), change + ' is called without run')

    def test_refuses_without_root_uefi_or_a_complete_bundle(self):
        self.assertIn('[ "$(id -u)" -eq 0 ] || { say \'Run as root: sudo bash linux/install-thinclient.sh\'; exit 1; }', self.install)
        self.assertIn('[ -d /sys/firmware/efi ] || fail', self.install)
        self.assertIn('Missing from the bundle', self.install)
        self.assertIn('[ "$(id -u)" -eq 0 ] || { say \'Run as root: sudo bash uninstall-thinclient.sh\'; shown=1; exit 1; }', self.uninstall)
        checks = self.install.index('# ---- 1. checks')
        self.assertLess(checks, self.install.index('save_record\nrun cp'), 'the checks come before the first record')

    def test_the_checksum_list_is_checked_and_compared_with_the_published_one(self):
        self.assertIn('sha256sum --quiet --strict -c SHA256SUMS', self.install)
        self.assertIn('--sums-sha256) sums_expected=', self.install)
        self.assertIn('the bundle was changed. Not installed.', self.install)
        self.assertIn('SHA-256 of SHA256SUMS: $sums', self.install, 'without the option the fingerprint is shown')

    def test_stages_are_recorded_and_a_failure_is_undone(self):
        self.assertIn('state=$state_dir/install.json', self.install)
        for stage in ('started', 'partition', 'efi', 'entry'):
            self.assertRegex(self.install, rf"stage={stage}\b")
        self.assertIn("stage='done'; save_record", self.install)
        self.assertLess(self.install.index('stage=partition; save_record'), self.install.index('run sgdisk -n'),
                        'the partition is recorded before it is made')
        self.assertLess(self.install.index('stage=efi; save_record'), self.install.index('run mkdir -p "$esp_mnt'))
        self.assertLess(self.install.index('stage=entry; save_record'),
                        self.install.index('run efibootmgr -q -c -d "$esp_disk" -p "$esp_part" -L "$entry_label" -l "$loader"\n'
                                           'if [ "$dry" = 1 ]'))
        self.assertIn("trap 'fail \"A command failed (line $LINENO).\"' ERR", self.install)
        self.assertIn('bash "$here/uninstall-thinclient.sh"', self.install)
        self.assertIn('exit 1', self.install)

    def test_the_entry_is_the_signed_shim_and_comes_first(self):
        self.assertIn("loader='\\EFI\\thinclient\\shimx64.efi'", self.install)
        self.assertIn('-L "$entry_label" -l "$loader"', self.install)
        self.assertIn('efibootmgr -q -o "$entry${boot_order_before:+,$boot_order_before}"', self.install,
                      'first, then the old order')
        self.assertIn('thinclient-bootorder.service', self.install, 'a system update reordering is undone')
        self.assertIn('already has a Debian boot menu', self.install)
        self.assertLess(self.install.index('already has a Debian boot menu'), self.install.index('run sgdisk -n'),
                        'the EFI partition is checked before the disk changes')

    def test_uninstall_is_stage_aware_and_removes_only_what_is_ours(self):
        u = self.uninstall
        self.assertIn("order='started partition efi entry done'", u)
        self.assertIn('stage=${stage:-done}', u, 'a record without a stage is a finished setup')
        self.assertIn('if reached efi; then', u)
        self.assertIn('if reached partition && [ -n "$disk" ] && [ -n "$partnum" ] && [ -n "$start" ]', u)
        self.assertIn('if [ -n "$entry" ]', u, 'the boot entry only if recorded')
        self.assertIn('does not point at', u)
        self.assertIn('not at the recorded $start: not removed', u, 'the partition by its recorded start sector')
        self.assertIn('[ "$label" = TC_DATA ] || die', u, 'only our own partition is removed')
        self.assertIn('efibootmgr -q -o "$new"', u, 'the old boot order comes back')
        self.assertIn('head -n1 "$esp_mnt/EFI/debian/grub.cfg" | grep -q "^$marker"', u)
        self.assertIn('rm -f "$state"', u)

    def test_readme_explains_free_space_dry_run_and_undo(self):
        for words in ('UNALLOCATED', 'GParted', '--dry-run', '--sums-sha256', 'approves the PC',
                      'uninstall-thinclient.sh', 'AI assistance'):
            self.assertIn(words, self.readme)


def ps_function(text, name):
    return re.search(r'(?ms)^function ' + re.escape(name) + r'\b.*?^\}$', text).group(0)



class RecordFields(unittest.TestCase):
    """P287 (17 December 2026): on a PC whose note had "disk" but no "version" (an older install's, or the P271 clean-up's),
    install.cmd stopped at once with "Exception setting "version": The property 'version' cannot be found on this
    object". A field of a read record is now always set through Set-Field, which adds it when it is missing."""

    def setUp(self):
        self.install = (WIN / 'install-thinclient.ps1').read_text(encoding='utf-8')

    def test_no_field_of_a_read_record_is_assigned_directly(self):
        self.assertEqual(re.findall(r'\$(?:upgrade|r)\.[A-Za-z_]+ *= ', self.install), [])
        self.assertIn('Set-Field $upgrade version $version', self.install)

    @unittest.skipUnless(POWERSHELL, 'PowerShell is not installed here; GitHub runners have pwsh')
    def test_records_without_version_stage_or_fast_startup_note_are_read_and_updated(self):
        check = '\n'.join(ps_function(self.install, f) for f in ('Read-Record', 'Plain-Version', 'Set-Field')) + r"""
$dir = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid())
New-Item -ItemType Directory $dir | Out-Null
$out = @()
foreach ($body in @('{"disk": 0, "partition_offset": 5}', '{"stage": "started", "disk": 0, "c_size_before": 5, "leftovers": true, "found": []}',
                    '{"disk": 0, "version": "20261210-0f816b3", "stage": "done", "hiberboot_before": 1}')) {
  $p = Join-Path $dir 'install.json'
  [IO.File]::WriteAllText($p, $body)
  $upgrade = Read-Record $p
  Set-Field $upgrade version (Plain-Version $upgrade.version)
  $was = if ($upgrade.stage) { $upgrade.stage } else { 'done' }
  $shown = if ($upgrade.version) { $upgrade.version } else { 'unknown' }
  if ($null -eq $upgrade.hiberboot_before) { $upgrade | Add-Member -Force hiberboot_before 'unset' }
  Set-Field $upgrade partition_offset 7
  Set-Field $upgrade version '20261217-p287'
  $again = ($upgrade | ConvertTo-Json | ConvertFrom-Json)
  $out += "$was,$shown,$($again.version),$($again.partition_offset),$($again.hiberboot_before)"
}
Remove-Item -Recurse -Force $dir
$out -join '|'
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'check.ps1'
            path.write_text(check, encoding='utf-8')
            run = subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
                                  str(path)], capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.strip(), 'done,unknown,20261217-p287,7,unset|started,unknown,20261217-p287,7,unset|'
                                             'done,20261210-0f816b3,20261217-p287,7,1')


class DamagedRecord(unittest.TestCase):
    """P271 (owner, 15 December 2026): an empty or damaged install.json from an earlier try stopped the installer with
    "ConvertFrom-Json : Invalid JSON primitive". It is now read safely, treated as an earlier setup that stopped
    part-way: what it left is looked for on the disk, shown, and cleaned up (start again) or removed."""

    def setUp(self):
        self.install = (WIN / 'install-thinclient.ps1').read_text(encoding='utf-8')
        self.uninstall = (WIN / 'uninstall-thinclient.ps1').read_text(encoding='utf-8')

    def test_the_record_is_never_parsed_unguarded(self):
        for name, text in (('install', self.install), ('uninstall', self.uninstall)):
            self.assertNotIn('Get-Content $state -Raw | ConvertFrom-Json', text, name)
            self.assertIn('$raw | ConvertFrom-Json } catch { return $null }', text, name)
        self.assertEqual(ps_function(self.install, 'Read-Record'), ps_function(self.uninstall, 'Read-Record'),
                         'one way of reading the record')

    def test_the_installer_offers_only_remove_or_cancel(self):
        # P296 (owner, 18 December 2026): the same one screen as a part-way record; "Clean up and start again" is gone.
        part = self.install[self.install.index('if ($damaged) {'):self.install.index('} elseif (Test-Path $state) {')]
        for text in ("Say 'An earlier setup stopped before it changed anything. Setting up the thin client again.'",
                     "if (-not (Ask-PartWay)) { return }",
                     "Say 'Done. What the earlier setup left is removed. The PC starts Windows as before.'",
                     "-Survey -FromInstaller"):
            self.assertIn(text, part)
        for gone in ("Say '  1. Clean up and start again'", 'function Leftover-Words', 'Cleaned up. Setting up'):
            self.assertNotIn(gone, self.install)
        self.assertNotIn('throw', part, 'no PowerShell error on the screen')
        self.assertLess(self.install.index('if ($damaged) {'), self.install.index('try { $secureBoot = Confirm-SecureBootUEFI }'))

    def test_the_uninstaller_finds_what_was_left_when_the_record_is_damaged(self):
        self.assertIn('param([switch]$Survey, [switch]$FromInstaller)', self.uninstall)
        self.assertIn('if ($Survey) { return Find-Leftovers }', self.uninstall)
        self.assertIn('$s = Find-Leftovers', self.uninstall)
        self.assertLess(self.uninstall.index('$s = Read-Record $state'), self.uninstall.index('$s = Find-Leftovers'))

    @unittest.skipUnless(POWERSHELL, 'PowerShell is not installed here; GitHub runners have pwsh')
    def test_empty_truncated_and_valid_records(self):
        check = ps_function(self.install, 'Read-Record') + r"""
$dir = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid())
New-Item -ItemType Directory $dir | Out-Null
$out = @()
foreach ($body in @('', '   ', '{"stage": "started", "disk": 0, "c_size', 'null', '[1,2]', '{"stage": "done"}',
                    '{"stage": "shrunk", "disk": 0, "c_size_before": 5}')) {
  $p = Join-Path $dir 'install.json'
  [IO.File]::WriteAllText($p, $body)
  $r = Read-Record $p
  $out += $(if ($r) { "ok:$($r.stage)" } else { 'none' })
}
$out += $(if (Read-Record (Join-Path $dir 'missing.json')) { 'ok' } else { 'none' })
Remove-Item -Recurse -Force $dir
$out -join '|'
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'check.ps1'
            path.write_text(check, encoding='utf-8')
            run = subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
                                  str(path)], capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr)
        lines = run.stdout.strip().splitlines()
        self.assertEqual(lines[0], 'none|none|none|none|none|none|ok:shrunk|none')

    @unittest.skipUnless(POWERSHELL, 'PowerShell is not installed here; GitHub runners have pwsh')
    def test_the_survey_finds_only_what_is_ours(self):
        # The disk cmdlets are stood in for by functions (PowerShell prefers a function to a cmdlet or a program).
        fakes = r"""
$marker = '# thinclient-desktop'
$xbootldrType = '{bc13c2ff-59e6-4262-a352-b275fd6f7172}'
$sdMark = '# thinclient-sdboot'
$MB = 1048576
function Get-Partition { param($DriveLetter, $DiskNumber)
  if ($DriveLetter) { return [pscustomobject]@{ DiskNumber = 0; Offset = 100 * $MB; Size = 1000 * $MB } }
  $script:parts }
function Get-Volume { param($Partition, $ErrorAction) [pscustomobject]@{ FileSystemLabel = $Partition.Label } }
function Get-PartitionSupportedSize { param($DriveLetter) [pscustomobject]@{ SizeMax = 1000 * $MB + $script:gap } }
function mountvol { }
function Test-Path { param($Path) $script:esp -and $Path -like '*\EFI\thinclient' }
function bcdedit { $script:bcd }
"""
        check = fakes + ps_function(self.uninstall, 'Find-Leftovers') + r"""
$script:parts = @([pscustomobject]@{ Offset = 0; Size = 100 * $MB; GptType = 'esp'; Label = '' },
                  [pscustomobject]@{ Offset = 100 * $MB; Size = 1000 * $MB; GptType = 'basic'; Label = 'Windows' },
                  [pscustomobject]@{ Offset = 1100 * $MB; Size = 4095 * $MB; GptType = 'basic'; Label = 'TC_DATA' })
$script:gap = 0; $script:esp = $true
$script:bcd = @('Firmware Application (101fffff)', 'identifier {11111111-2222-3333-4444-555555555555}',
                'path \EFI\thinclient\shimx64.efi', 'description Thin Client', '',
                'Firmware Boot Manager', 'identifier {fwbootmgr}', 'displayorder {11111111-2222-3333-4444-555555555555}')
$r = Find-Leftovers
"$($r.stage)|$($r.partition_offset / $MB)|$($r.c_size_before / $MB)|$($r.entry)|$($r.found -join ',')"
$script:parts = @($script:parts[0], $script:parts[1], [pscustomobject]@{ Offset = 1100 * $MB; Size = 500 * $MB; GptType = 'basic'; Label = 'DATA' })
$script:gap = 4096 * $MB; $script:esp = $false; $script:bcd = @('Firmware Boot Manager', 'identifier {fwbootmgr}')
$r = Find-Leftovers
"$($r.stage)|$($r.partition_offset)|$($r.c_size_before / $MB)|$($r.entry)|$($r.found -join ',')"
$script:gap = 20000 * $MB
$r = Find-Leftovers
"$($r.stage)|$($r.c_size_before / $MB)|$(@($r.found).Count)"
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'check.ps1'
            path.write_text(check, encoding='utf-8')
            run = subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
                                  str(path)], capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr)
        lines = run.stdout.strip().splitlines()
        self.assertEqual(lines[0], 'entry|1100|5095|{11111111-2222-3333-4444-555555555555}|partition|4,efi|,entry|')
        self.assertEqual(lines[1], 'shrunk||5096||shrunk|4', 'a partition that is not ours is never counted')
        self.assertEqual(lines[2], 'started|1000|0', 'free room larger than a setup takes is not ours: C: stays')


# P296 (owner, 18 December 2026): the Windows installer and uninstaller run for real, from copies in a temporary folder,
# with every command that would touch a disk, a boot entry, BitLocker, the registry or a scheduled task replaced by a
# function (PowerShell prefers a function to a cmdlet or a program of the same name). The drive letter TC_DATA or the
# EFI partition gets is a subst letter on a temporary folder (a mapping for the user, removed at the end; no disk is
# involved), so the scripts read, write, wipe and delete real files there. The test process is not elevated, so a
# disk command that a fake missed would be refused by Windows. Windows only: subst and the held-file case.
FAKES = r"""
$MB = 1048576
Add-Type -TypeDefinition @'
using System; using System.IO;
public static class TcDisk {
  public static Action<string> Log; public static Func<long, string> Parts; public static string Data = "";
  public static string Label = "TC_DATA"; public static bool Encrypted; public static long At;
  public static string Find(int disk, long offset) { At = offset; Log("TcDisk.Find " + offset); return Parts(offset) == "" ? "" : Data; }
  public static string Info(string dev) { string i = Parts(At); if (i == "") throw new IOException("fake: no device"); return i; }
  public static string Volume(string dev) { if (Encrypted || Label == "") throw new IOException("fake: no file system"); return Label + "|ABCD1234|FAT32|4293918720|4194304000"; }
  public static bool BitLocker(string dev) { return Encrypted; }
  public static string FormatFat32(string dev, long offset, long length, string label, uint serial) {
    Log("TcDisk.FormatFat32 " + offset); string i = Parts(offset); if (i == "" || !i.EndsWith("{bc13c2ff-59e6-4262-a352-b275fd6f7172}")) throw new IOException("fake: not XBOOTLDR");
    Label = label; return "ABCD1234"; }
}
'@
$global:Calls = [System.Collections.ArrayList]@()
function Fake($t) { [void]$global:Calls.Add([string]$t) }
# A drive letter for a folder (subst: a mapping for this user, no disk is involved), so .NET's file calls see it too.
$global:Mapped = [System.Collections.ArrayList]@()
function Map-Letter($l, $folder) { & subst.exe "$($l):" $folder | Out-Null; [void]$global:Mapped.Add($l) }
function Unmap-Letter($l) { if ($global:Mapped -contains $l) { & subst.exe "$($l):" /D | Out-Null; $global:Mapped.Remove($l) } }
# P296 (19 December 2026): the scripts must never name a partition by Windows' number (a Windows 11 PC lost C: that
# way): every fake that changes a partition takes the partition object only, and refuses a number. The fakes log the
# partition's name (ESP, MSR, C, TC, Recovery), not its number.
function Get-Partition { param($DriveLetter, $DiskNumber, $PartitionNumber, $ErrorAction)
  if ($DriveLetter) { if ($global:TF.cFails) { throw 'fake: C: could not be read' }; return $global:TF.c }
  if ($PartitionNumber) { Fake "BY-NUMBER Get-Partition $PartitionNumber"; return @($global:TF.parts | Where-Object { $_.PartitionNumber -eq $PartitionNumber }) }
  @($global:TF.parts) }
function No-Number($n) { if ($null -ne $n) { Fake "BY-NUMBER $n"; throw "fake: a partition was named by its number ($n)" } }
function Set-Partition { param([Parameter(ValueFromPipeline = $true)] $InputObject, $DiskNumber, $PartitionNumber, $IsHidden, $GptType, $NoDefaultDriveLetter)
  process {
    No-Number $PartitionNumber
    $p = $InputObject
    if ($null -ne $NoDefaultDriveLetter) { Fake "nodefault $($p.Name)"; $p.NoDefaultDriveLetter = [bool]$NoDefaultDriveLetter }
    if ($null -ne $IsHidden) { Fake "hidden $($p.Name) $IsHidden"; $p.IsHidden = [bool]$IsHidden
      if ($global:TF.hideBug) { foreach ($q in $global:TF.parts) { if ($q.Name -eq 'Recovery') { $q.Guid = $p.Guid } } } }
    if ($GptType) {
      Fake "type $($p.Name) $GptType"; $p.GptType = $GptType
      # What the Windows 11 virtual PC showed: the change also landed on the Recovery partition's entry.
      if ($global:TF.typeBug) { foreach ($q in $global:TF.parts) { if ($q.Name -eq 'Recovery') { $q.Guid = $p.Guid } } }
    } } }
# diskpart: "select partition N" is Windows' number; "detail partition" reports its byte offset; "set id" changes its
# type alone. diskpartMisnumber: its partition N is another partition than Windows' N (it must then change nothing).
function diskpart.exe {
  $lines = [IO.File]::ReadAllLines($args[1]); $sel = $null; $out = @()
  foreach ($l in $lines) {
    if ($l -match '^select partition (\d+)$') {
      $n = [int]$Matches[1]
      if ($global:TF.diskpartMisnumber) { $n = if ($n -eq 4) { 5 } elseif ($n -eq 5) { 4 } else { $n } }
      $sel = @($global:TF.parts | Where-Object { $_.PartitionNumber -eq $n })[0]; $out += "Partition $n is now the selected partition." }
    elseif ($l -eq 'detail partition') { $out += "Partition $($sel.PartitionNumber)"; $out += "Type    : $($sel.GptType.Trim('{}'))"
      $v = [uint64]0; if ($sel.NoDefaultDriveLetter) { $v += [uint64]9223372036854775808 }; if ($sel.IsHidden) { $v += [uint64]4611686018427387904 }
      $out += ('Attrib  : 0X{0:X16}' -f $v); $out += "Offset in Bytes: $($sel.Offset)" }
    elseif ($l -match '^set id=(\S+) override$') { Fake "diskpart set id $($sel.Name) $($Matches[1])"; $sel.GptType = '{' + $Matches[1] + '}'
      $sel.NoDefaultDriveLetter = $false }   # as on the Windows 11 virtual PC (19 December 2026)
    elseif ($l -eq 'delete partition override') {
      if ($global:TF.diskpartDeleteFails) { $global:LASTEXITCODE = 2; return @('Virtual Disk Service error:', 'The volume is in use.') }
      Fake "diskpart delete $($sel.Name)"; $global:TF.parts = @($global:TF.parts | Where-Object { $_ -ne $sel }) }
    elseif ($l -match '^gpt attributes=0x([0-9A-F]{16})$') { Fake "diskpart attributes $($sel.Name) $($Matches[1])"
      $v = [Convert]::ToUInt64($Matches[1], 16)
      $sel.NoDefaultDriveLetter = [bool]($v -band [uint64]9223372036854775808); $sel.IsHidden = [bool]($v -band [uint64]4611686018427387904) }
  }
  $global:LASTEXITCODE = 0; $out }
function Update-Disk { param($Number, $ErrorAction) }
# As on Windows: a hidden partition has no volume Windows can name; a mounted one has its own label.
function Get-Volume { param($Partition, $DriveLetter, $ErrorAction)
  if ($DriveLetter) {
    $m = $global:TF.mounted["$DriveLetter"]
    if (-not $m) { $m = @($global:TF.parts | Where-Object { @($_.AccessPaths) -contains "$($DriveLetter):\" })[0] }
    # A volume BitLocker has locked: Windows shows its letter, no file system, size 0.
    if ($m -and $m.Locked) { return [pscustomobject]@{ FileSystemLabel = ''; FileSystem = ''; Size = 0; SizeRemaining = 0 } }
    $label = if ($m) { $m.Label } else { 'TC_DATA' }
    return [pscustomobject]@{ FileSystemLabel = $label; FileSystem = $(if ($label) { 'FAT32' } else { '' }); Size = 4095 * $MB; SizeRemaining = 4000 * $MB } }
  if ($Partition.IsHidden) { return $null }
  [pscustomobject]@{ FileSystemLabel = $Partition.Label } }
function Add-PartitionAccessPath { param([Parameter(ValueFromPipeline = $true)] $InputObject, $DiskNumber, $PartitionNumber, $AccessPath)
  process { No-Number $PartitionNumber
            if (@($InputObject.AccessPaths | Where-Object { $_ -match '^[A-Z]:\\$' }).Count) { throw 'fake: Cannot assign multiple drive letters to a partition.' }
            Fake "mount $($InputObject.Name)"; $global:TF.mounted[$AccessPath.Substring(0, 1)] = $InputObject
            $InputObject.AccessPaths = @(@($InputObject.AccessPaths) + $AccessPath | Where-Object { $_ })
            if (-not $InputObject.DriveLetter) { $InputObject.DriveLetter = $AccessPath.Substring(0, 1) }
            Map-Letter $AccessPath.Substring(0, 1) $global:TF.data } }
function Remove-PartitionAccessPath { param([Parameter(ValueFromPipeline = $true)] $InputObject, $DiskNumber, $PartitionNumber, $AccessPath)
  process {
    No-Number $PartitionNumber
    if ($global:TF.letterRemoveFails -and $AccessPath -eq 'T:\') { throw 'fake: the access path could not be removed' }
    Fake "unmount $($InputObject.Name) $($AccessPath.Substring(0, 1))"
    $InputObject.AccessPaths = @(@($InputObject.AccessPaths) | Where-Object { $_ -and $_ -ne $AccessPath })
    $InputObject.DriveLetter = $(if ($InputObject.AccessPaths.Count) { $InputObject.AccessPaths[0].Substring(0, 1) } else { $null })
    Unmap-Letter $AccessPath.Substring(0, 1) } }
function Remove-Partition { param([Parameter(ValueFromPipeline = $true)] $InputObject, $DiskNumber, $PartitionNumber, [switch]$Confirm)
  process {
    No-Number $PartitionNumber
    if ($global:TF.removeFails) { throw 'fake: the volume is in use' }
    if ($InputObject.DriveLetter) { throw "fake: the partition still has its letter $($InputObject.DriveLetter)" }
    if ($InputObject.Protected) { throw 'fake: The operation is not supported on a BitLocker-protected volume' }
    Fake "Remove-Partition $($InputObject.Name)"
    $global:TF.parts = @($global:TF.parts | Where-Object { $_ -ne $InputObject }) } }
function Resize-Partition { param($DriveLetter, $Size)
  $global:TF.resizeCalls = [int]$global:TF.resizeCalls + 1
  if ($global:TF.resizeFails -or ($global:TF.resizeFailFrom -and $global:TF.resizeCalls -ge $global:TF.resizeFailFrom)) { throw 'fake: the volume could not be resized' }
  Fake "Resize-Partition $([math]::Round($Size / $MB))"; $global:TF.c.Size = $Size }
function Get-PartitionSupportedSize { param($DriveLetter) [pscustomobject]@{ SizeMin = $(if ($global:TF.cMinMB) { [int64]$global:TF.cMinMB * $MB } else { 1000 * $MB }); SizeMax = $global:TF.cMax } }
function Get-Disk { param($Number) [pscustomobject]@{ PartitionStyle = 'GPT' } }
function Get-BitLockerVolume { param($MountPoint, $ErrorAction) if ($MountPoint -eq 'C:') { return $null }
  if ($global:TF.bitlockerThrows) { throw 'fake: the BitLocker volume could not be read' }
  if ($global:TF.tcLocked) { return [pscustomobject]@{ VolumeStatus = 'FullyEncrypted'; ProtectionStatus = 'Unknown'; LockStatus = 'Locked' } }
  $global:TF.bitlocker }
function Suspend-BitLocker { Fake 'Suspend-BitLocker' }
function manage-bde.exe { Fake "manage-bde $args"; $global:LASTEXITCODE = 0; 'paused' }
function cipher.exe { Fake "cipher $args"; $global:LASTEXITCODE = $global:TF.cipherCode }
function shutdown.exe { Fake "shutdown $args"; $global:LASTEXITCODE = 0 }
function bcdedit { Fake "bcdedit $args"; $global:LASTEXITCODE = 0
  if ($args[0] -eq '/enum') { @('Firmware Boot Manager', 'identifier {fwbootmgr}') }
  if ($args[0] -eq '/copy') { 'The entry was successfully copied to {11111111-2222-3333-4444-555555555555}.' } }
function mountvol { if ($args[1] -eq '/S') { Map-Letter $args[0].Substring(0, 1) $global:TF.esp } else { Unmap-Letter $args[0].Substring(0, 1) } }
function Get-ScheduledTask { param($TaskName, $ErrorAction) $null }
function Unregister-ScheduledTask { Fake 'Unregister-ScheduledTask' }
function Register-ScheduledTask { Fake 'Register-ScheduledTask' }
function Get-ItemProperty { param($Path, $Name, $ErrorAction) [pscustomobject]@{ HiberbootEnabled = 1 } }
function Set-ItemProperty { param($Path, $Name, $Value, $Type) Fake "Set-ItemProperty $Name $Value" }
function Remove-ItemProperty { param($Path, $Name, $ErrorAction) Fake "Remove-ItemProperty $Name" }
function Confirm-SecureBootUEFI { $true }
# The PC: 2 cores and no virtualization unless a test gives cores, virt and memoryGB (a PC that could run desks: since
# 23 December 2026 nothing is offered for it next to Windows); a desktop unless it gives chassis.
function Get-CimInstance { param($ClassName, $Filter, $ErrorAction)
  # someone signed in to Windows (an explorer.exe) only when a test says so
  if ($ClassName -eq 'Win32_Process') { if ($global:TF.signedIn) { return [pscustomobject]@{ Name = 'explorer.exe' } }; return }
  if ($ClassName -eq 'Win32_LogicalDisk') { return [pscustomobject]@{ VolumeSerialNumber = 'ABCD1234' } }
  if ($ClassName -eq 'Win32_Processor') { return [pscustomobject]@{ NumberOfCores = $(if ($global:TF.cores) { [int]$global:TF.cores } else { 2 }); VirtualizationFirmwareEnabled = [bool]$global:TF.virt } }
  if ($ClassName -eq 'Win32_ComputerSystem') { return [pscustomobject]@{ HypervisorPresent = $false; TotalPhysicalMemory = [int64]$(if ($global:TF.memoryGB) { $global:TF.memoryGB } else { 4 }) * 1GB * 95 / 100 } }
  if ($ClassName -eq 'Win32_PhysicalMemory') { return [pscustomobject]@{ Capacity = [int64]$(if ($global:TF.memoryGB) { $global:TF.memoryGB } else { 4 }) * 1GB } }
  if ($ClassName -eq 'Win32_SystemEnclosure') { return [pscustomobject]@{ ChassisTypes = @($(if ($global:TF.chassis) { [int]$global:TF.chassis } else { 3 })) } } }
function fsutil { Fake "fsutil"; if ($global:TF.fsutilFails) { $global:LASTEXITCODE = 1; return }
  [IO.File]::WriteAllBytes((Join-Path $global:TF.data 'vault.img'), [byte[]]::new(16)); $global:LASTEXITCODE = 0 }
function New-ScheduledTaskAction { 'action' }
# P305: TC_DATA's partition device (tcdisk.cs) is the TC_DATA folder here: Find gives it while a partition sits at
# TC_DATA's place, Info reports that partition's offset, size and type, BitLocker and Volume read the flags.
[TcDisk]::Log = [Action[string]] { param($t) Fake $t }
[TcDisk]::Data = $global:TF.data
if ($null -ne $global:TF.tcLabel) { [TcDisk]::Label = $global:TF.tcLabel }
[TcDisk]::Encrypted = [bool]$global:TF.tcEncrypted
[TcDisk]::Parts = [Func[long, string]] { param($o)
  $q = @($global:TF.parts | Where-Object { [int64]$_.Offset -eq $o })[0]
  if ($q) { "$($q.Offset)|$($q.Size)|$($q.GptType)" } else { '' } }
function New-ScheduledTaskTrigger { 'trigger' }
function Start-Transcript { }
function Stop-Transcript { }
function New-Partition { param($DiskNumber, $Offset, $Size, [switch]$AssignDriveLetter, $GptType)
  Fake "New-Partition letter=$([bool]$AssignDriveLetter) type=$GptType"
  if ($global:TF.newPartitionFails) { throw 'fake: the partition could not be made' }
  # P305: a basic data partition may still get a letter by itself (automount); one of XBOOTLDR's type never does.
  # Windows numbers the new partition 5 (the next free entry), though it is 4th on the disk, before Recovery (4).
  $type = if ($GptType) { $GptType } else { '{ebd0a0a2-b9e5-4433-87c0-68b6b72699c7}' }
  $basic = $type -eq '{ebd0a0a2-b9e5-4433-87c0-68b6b72699c7}'
  $p = [pscustomobject]@{ Name = 'TC'; PartitionNumber = 5; Offset = $Offset; Size = $Size; GptType = $type
                          Label = ''; IsHidden = (-not $basic); NoDefaultDriveLetter = $false; DiskNumber = 0
                          DriveLetter = $(if ($basic) { 'Q' }); AccessPaths = @($(if ($basic) { 'Q:\' }))
                          Guid = '{55555555-0000-0000-0000-000000000005}' }
  $global:TF.parts = @($global:TF.parts) + $p
  if ($global:TF.typeBugOnNew) { foreach ($q in $global:TF.parts) { if ($q.Name -eq 'Recovery') { $q.Guid = $p.Guid } } }
  # ...and after a rescan numbers them in disk order: a number kept from before now names the Recovery partition.
  foreach ($q in $global:TF.parts) { if ($q.Name -eq 'TC') { $q.PartitionNumber = 4 } elseif ($q.Name -eq 'Recovery') { $q.PartitionNumber = 5 } }
  [TcDisk]::Label = ''
  $p }
function Format-Volume { param($Partition, $FileSystem, $NewFileSystemLabel, $Confirm)
  Fake "Format-Volume $($Partition.Name)"; $Partition.Label = $NewFileSystemLabel
  'volume' }
function Read-Host { param($Prompt) $a = if ($global:TF.answers.Count) { [string]$global:TF.answers[0] } else { '' }
  $global:TF.answers = @($global:TF.answers | Select-Object -Skip 1); Write-Host "$($Prompt): $a"; $a }
"""


@unittest.skipUnless(POWERSHELL and sys.platform == 'win32', 'Windows PowerShell on Windows only (file locks)')
class WindowsFlows(unittest.TestCase):
    GB = 1024 ** 3
    MB = 1024 ** 2

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.here = self.tmp / 'bundle'
        (self.here / 'live').mkdir(parents=True)
        for name in ('install-thinclient.ps1', 'uninstall-thinclient.ps1'):
            text = (WIN / name).read_text(encoding='utf-8').replace('#Requires -RunAsAdministrator', '', 1)
            (self.here / name).write_text(text, encoding='utf-8')
        (self.here / 'live' / 'vmlinuz').write_bytes(b'kernel')
        (self.here / 'version').write_text('v2\n', encoding='ascii')
        import hashlib
        (self.here / 'SHA256SUMS').write_text(hashlib.sha256(b'kernel').hexdigest() + '  live/vmlinuz\n', encoding='ascii')
        for name in ('boot-guard.ps1', 'tcdisk.cs'):
            shutil.copy(WIN / name, self.here / name)
        self.pf = self.tmp / 'pf'
        self.pf.mkdir()
        self.pd = self.tmp / 'pd'
        (self.pd / 'ThinClient').mkdir(parents=True)
        self.data = self.tmp / 'tcdata'
        (self.data / 'live').mkdir(parents=True)
        (self.data / 'live' / 'filesystem.squashfs').write_bytes(b'x' * 3000)
        (self.data / 'version').write_text('v1', encoding='ascii')
        (self.data / 'System Volume Information').mkdir()
        self.fve = self.data / 'System Volume Information' / 'FVE2.{e40ad34d-dae9-4bc7-95bd-b16218c10f72}.4'
        self.fve.write_bytes(b'bitlocker')
        (self.data / '$RECYCLE.BIN').mkdir()
        (self.data / '$RECYCLE.BIN' / 'desktop.ini').write_bytes(b'r')
        self.esp = self.tmp / 'esp'
        self.esp.mkdir()
        self.state = self.pd / 'ThinClient' / 'install.json'
        self.c_before = 100 * self.GB
        self.tc_offset = 100 * self.MB + self.c_before - 4096 * self.MB

    def record(self, **fields):
        base = {'stage': 'partition', 'disk': 0, 'c_size_before': self.c_before, 'partition_mb': 4096,
                'installed': '2026-12-18T10:00:00', 'version': 'v1', 'hiberboot_before': 1,
                'partition_offset': self.tc_offset, 'partition_size': 4095 * self.MB}
        base.update(fields)
        self.state.write_text(json.dumps(base), encoding='utf-8')

    def run_ps(self, call, answers=(), hold=(), bitlocker='', cipher=0, **flags):
        """Runs `call` (a line of PowerShell) with the fakes; returns (screen lines, exit code, calls, log)."""
        setup = {'answers': list(answers), 'data': str(self.data), 'esp': str(self.esp), 'cipherCode': cipher,
                 'cMax': self.c_before, 'tc_offset': self.tc_offset, **flags}
        hold_lines = '\n'.join(f"$held += [IO.File]::Open('{p}', 'Open', 'ReadWrite', 'None')" for p in hold)
        script = rf"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$env:ProgramData = '{self.pd}'
$env:ProgramFiles = '{self.pf}'
$s = ConvertFrom-Json @'
{json.dumps(setup)}
'@
$global:TF = @{{}}
foreach ($p in $s.PSObject.Properties) {{ $global:TF[$p.Name] = $p.Value }}
$F = $global:TF
$F.answers = @($s.answers)
$F.mounted = @{{}}
$MB = 1048576
# A Windows 11 disk as Setup makes it: EFI, MSR, C:, then Recovery at the end; TC_DATA between C: and Recovery is
# numbered 5 by Windows, though it is 4th on the disk.
$C = [pscustomobject]@{{ Name = 'C'; PartitionNumber = 3; Offset = 116 * $MB; Size = [int64]$s.tc_offset - 116 * $MB; GptType = '{{ebd0a0a2-b9e5-4433-87c0-68b6b72699c7}}'; Label = 'Windows'; IsHidden = $false; NoDefaultDriveLetter = $false; DiskNumber = 0; DriveLetter = 'C'; Guid = '{{33333333-0000-0000-0000-000000000003}}' }}
$F.c = $C
$F.parts = @(
  [pscustomobject]@{{ Name = 'ESP'; PartitionNumber = 1; Offset = 1 * $MB; Size = 99 * $MB; GptType = '{{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}}'; Label = ''; IsHidden = $false; NoDefaultDriveLetter = $true; DiskNumber = 0; DriveLetter = $null; Guid = '{{11111111-0000-0000-0000-000000000001}}' }},
  [pscustomobject]@{{ Name = 'MSR'; PartitionNumber = 2; Offset = 100 * $MB; Size = 16 * $MB; GptType = '{{e3c9e316-0b5c-4db8-817d-f92df00215ae}}'; Label = ''; IsHidden = $false; NoDefaultDriveLetter = $true; DiskNumber = 0; DriveLetter = $null; Guid = '{{22222222-0000-0000-0000-000000000002}}' }},
  $C,
  [pscustomobject]@{{ Name = 'TC'; PartitionNumber = 5; Offset = [int64]$s.tc_offset; Size = 4095 * $MB; GptType = '{{ebd0a0a2-b9e5-4433-87c0-68b6b72699c7}}'; Label = 'TC_DATA'; IsHidden = $false; NoDefaultDriveLetter = $false; DiskNumber = 0; DriveLetter = $null; Guid = '{{55555555-0000-0000-0000-000000000005}}' }},
  [pscustomobject]@{{ Name = 'Recovery'; PartitionNumber = 4; Offset = [int64]$s.tc_offset + 4096 * $MB; Size = 750 * $MB; GptType = '{{de94bba4-06d1-4d40-a16a-bfd50179d6ac}}'; Label = 'Recovery'; IsHidden = $true; NoDefaultDriveLetter = $true; DiskNumber = 0; DriveLetter = $null; Guid = '{{44444444-0000-0000-0000-000000000004}}' }})
if ($s.noTc) {{ $F.parts = @($F.parts | Where-Object {{ $_.Name -ne 'TC' }}) }}
foreach ($q in $F.parts) {{ $q | Add-Member -Force AccessPaths @($(if ($q.DriveLetter) {{ "$($q.DriveLetter):\" }})) }}
foreach ($q in $F.parts) {{ if ($q.Name -eq 'TC') {{
  $q | Add-Member -Force Protected ([bool]$s.tcProtected)
  $q | Add-Member -Force Locked ([bool]$s.tcLocked)
  if ($s.tcLetter) {{ $q.DriveLetter = $s.tcLetter; $q.AccessPaths = @("$($s.tcLetter):\") }}
  if ($s.tcHidden) {{ $q.IsHidden = $true; $q.NoDefaultDriveLetter = $true }}
  if ($s.tcType) {{ $q.GptType = $s.tcType }}
  if ($null -ne $s.tcLabel) {{ $q.Label = $s.tcLabel }} }} }}
$F.bitlocker = {"[pscustomobject]@{ VolumeStatus = '" + bitlocker + "'; ProtectionStatus = 'Off'; LockStatus = 'Unlocked' }" if bitlocker else '$null'}
{FAKES}
if ($s.tcLetter -and -not $s.tcLocked) {{ Map-Letter $s.tcLetter $F.data }}   # the letter it was given, a real drive here
$held = @()
{hold_lines}
$global:LASTEXITCODE = 0
Write-Host '---- screen'
$code = 0
try {{ {call}; $code = $global:LASTEXITCODE }} finally {{
  foreach ($h in $held) {{ $h.Close() }}
  foreach ($l in @($global:Mapped)) {{ & subst.exe "$($l):" /D | Out-Null }}
}}
Write-Host '---- end'
"EXIT=$code"
'CALLS=' + ($global:Calls -join ';')
'PARTS=' + (($F.parts | Sort-Object {{ [int64]$_.Offset }} | ForEach-Object {{ "$($_.Name):$($_.Guid)" }}) -join ',')
"""
        path = self.tmp / 'harness.ps1'
        path.write_text(script, encoding='utf-8')
        run = subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(path)],
                             capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180,
                             cwd=self.tmp)
        self.assertEqual(run.stderr.strip(), '', 'no PowerShell error text: ' + run.stdout + run.stderr)
        out = run.stdout
        screen = out[out.index('---- screen') + 12:out.index('---- end')].strip('\r\n').splitlines()
        code_ = int(re.search(r'EXIT=(-?\d+)', out).group(1))
        calls = re.search(r'CALLS=(.*)', out).group(1).split(';')
        self.parts = re.search(r'PARTS=(.*)', out).group(1).split(',')
        self.assertFalse([c for c in calls if c.startswith('BY-NUMBER')], 'a partition was named by its number')
        log_path = self.pd / 'ThinClient' / 'install-errors.log'
        log = log_path.read_text(encoding='utf-8', errors='replace') if log_path.exists() else ''
        self.errors_log = log
        checks_path = self.pd / 'ThinClient' / 'install-checks.txt'   # routine details, such as "not wiped" (20 Dec 2026)
        log += checks_path.read_text(encoding='utf-8', errors='replace') if checks_path.exists() else ''
        for line in screen:
            self.assertNotIn(':\\', line, 'no file path on the screen')
            self.assertNotIn('TC_DATA', line, "the screen says the thin client's data")
            self.assertNotRegex(line, r'(?i)exception|at line|\+ ~|CategoryInfo', 'no PowerShell error on the screen')
        return screen, code_, calls, log

    INSTALL = "& (Join-Path '{here}' 'install-thinclient.ps1')"
    UNINSTALL = "& (Join-Path '{here}' 'uninstall-thinclient.ps1')"

    def install(self, args='', **kw):
        return self.run_ps(self.INSTALL.format(here=self.here) + ' ' + args, **kw)

    PART_WAY = ["[thin client] The thin client's setup on this PC stopped part-way. It has to be removed before it can be "
                "set up again.",
                '[thin client]   1. Remove (the PC starts Windows as before)',
                '[thin client]   2. Cancel']

    def test_the_laptop_with_device_encryption_on_tc_data_is_removed_on_a_re_run(self):
        # The real case: setup stopped at "partition"; Windows started its device encryption on TC_DATA; the boot
        # entry was never made; BitLocker's own file in System Volume Information is held open by Windows. Owner,
        # 18 December 2026: TC_DATA with BitLocker is not wiped, it is deleted as it is, and C: grows back.
        self.record()
        screen, code_, calls, log = self.install(answers=['1'], hold=[self.fve], bitlocker='EncryptionInProgress')
        self.assertEqual(code_, 0, screen)
        self.assertEqual([line for line in screen if line.strip()][:4], self.PART_WAY + ['Type 1 or 2: 1'])
        self.assertNotIn('Wiping', '\n'.join(screen))
        self.assertEqual(screen[-1], '[thin client] Done. The part-way setup is undone; the PC is as it was.')
        self.assertIn('manage-bde -pause Z:', calls, 'the encryption in progress is paused before the delete')
        self.assertFalse([c for c in calls if c.startswith('cipher')], 'not wiped')
        self.assertIn('Remove-Partition TC', calls)
        self.assertIn(f'Resize-Partition {self.c_before // self.MB}', calls, 'C: grows back to its size before')
        self.assertNotIn('Suspend-BitLocker', calls, "C:'s BitLocker is not touched (the setup never reached efi)")
        self.assertTrue(self.fve.exists())
        self.assertFalse(self.state.exists())
        self.assertIn('TC_DATA has BitLocker (EncryptionInProgress', log)

    def test_every_bitlocker_state_is_deleted_without_a_wipe(self):
        for status, paused in (('FullyEncrypted', False), ('EncryptionPaused', False), ('DecryptionInProgress', True),
                               ('EncryptionInProgress', True)):
            self.record()
            screen, code_, calls, log = self.install(answers=['1'], bitlocker=status)
            self.assertEqual(code_, 0, (status, screen))
            self.assertFalse([c for c in calls if c.startswith('cipher')], status)
            self.assertEqual('manage-bde -pause Z:' in calls, paused, status)
            self.assertIn('Remove-Partition TC', calls, status)
        self.record()
        screen, code_, calls, log = self.install(answers=['1'], bitlocker='FullyDecrypted')
        self.assertIn('cipher /w:Z:\\', calls, 'no BitLocker on TC_DATA: wiped as before')

    def test_without_bitlocker_tc_data_is_wiped_and_a_held_file_is_skipped(self):
        self.record()
        held = self.data / 'live' / 'held.bin'
        held.write_bytes(b'h')
        screen, code_, calls, log = self.install(answers=['1'], hold=[held, self.fve])
        self.assertEqual(code_, 0, screen)
        self.assertIn("[thin client] Wiping the thin client's data (4095 MB): its files overwritten with zeros and deleted",
                      screen)
        self.assertLess(calls.index('cipher /w:Z:\\'), calls.index('Remove-Partition TC'))
        self.assertIn('wipe: skipped', log)
        self.assertIn('held.bin', log)
        self.assertTrue(self.fve.exists(), "Windows' own folders are never opened")
        self.assertTrue((self.data / '$RECYCLE.BIN' / 'desktop.ini').exists())
        self.assertFalse((self.data / 'live' / 'filesystem.squashfs').exists(), 'our files are wiped and deleted')

    def test_a_removal_that_stops_part_way_says_so_and_a_re_run_finishes_it(self):
        self.record()
        screen, code_, calls, log = self.install(answers=['1'], removeFails=True, diskpartDeleteFails=True)
        self.assertEqual(code_, 2)
        self.assertEqual(screen[-1], '[thin client] The removal did not finish. Run it again to complete it.')
        self.assertIn('fake: the volume is in use', log, 'the details go to the log')
        self.assertTrue(self.state.exists(), 'the record is kept for the next run')
        screen, code_, calls, log = self.install(answers=['1'])
        self.assertEqual(code_, 0, screen)
        self.assertEqual(screen[-1], '[thin client] Done. The part-way setup is undone; the PC is as it was.')
        self.assertFalse(self.state.exists())

    def test_a_failed_wipe_is_logged_and_tc_data_deleted_as_it_is(self):
        # P296 (19 December 2026): a wipe never blocks the delete of a partition checked as ours.
        self.record(stage='done', entry='{11111111-2222-3333-4444-555555555555}')
        screen, code_, calls, log = self.install(answers=['2', 'REMOVE'], cipher=5)
        self.assertEqual(code_, 0, screen + [log])
        self.assertIn('Remove-Partition TC', calls)
        self.assertIn('the wipe of TC_DATA did not finish (cipher /w ended with code 5', log)
        self.assertFalse(self.state.exists())

    def test_cancel_and_upgrade_change_nothing_on_a_part_way_setup(self):
        self.record(stage='efi')
        screen, code_, calls, _ = self.install(answers=['2'])
        self.assertEqual([line for line in screen if line.strip()],
                         self.PART_WAY + ['Type 1 or 2: 2', '[thin client] Stopped. Nothing was changed.'])
        self.assertEqual(calls, [''])
        for answer in ('', '3', 'x'):
            screen, _, calls, _ = self.install(answers=[answer])
            self.assertEqual(screen[-1], '[thin client] Stopped. Nothing was changed.')
        screen, code_, calls, log = self.install('-Action Upgrade')
        self.assertEqual(code_, 2)
        self.assertEqual(screen[-2:], ['[thin client] It did not work. Nothing was changed.',
                                       '[thin client] Run install.cmd again, or tell IT.'])
        self.assertEqual(calls, [''])
        self.assertIn('it can only be removed', log)
        self.assertTrue(self.state.exists())

    def test_a_damaged_record_with_leftovers_gets_the_same_screen(self):
        self.state.write_text('{"stage": "started", "disk": 0, "c_size', encoding='utf-8')
        screen, code_, calls, _ = self.install(answers=['1'])
        self.assertEqual(code_, 0, screen)
        self.assertEqual([line for line in screen if line.strip()][:4], self.PART_WAY + ['Type 1 or 2: 1'])
        self.assertEqual(screen[-1], '[thin client] Done. What the earlier setup left is removed. The PC starts Windows '
                                     'as before.')
        self.assertNotIn('Clean up and start again', '\n'.join(screen))
        self.assertIn('Remove-Partition TC', calls)

    def test_finishing_a_removal_started_from_the_stick_that_stops(self):
        rec = {'stage': 'done', 'disk': 0, 'c_size_before': self.c_before, 'version': 'v1',
               'entry': '{11111111-2222-3333-4444-555555555555}', 'partition_offset': self.tc_offset}
        Path(str(self.state) + '.removed-from-stick').write_text(json.dumps(rec), encoding='utf-8')
        screen, code_, calls, log = self.install(resizeFails=True)
        self.assertEqual(code_, 2)
        self.assertEqual(screen[-1], '[thin client] The removal did not finish. Run it again to complete it.')
        self.assertNotIn('Remove-Partition TC', calls, 'the stick removed TC_DATA already')
        self.assertIn('fake: the volume could not be resized', log)

    def test_the_uninstaller_run_by_hand_shows_the_same_texts(self):
        screen, code_, calls, log = self.run_ps(self.UNINSTALL.format(here=self.here))
        self.assertEqual(code_, 2)
        self.assertEqual(screen, ['[thin client] It did not work. Nothing was changed.',
                                  '[thin client] Run install.cmd again, or tell IT.'])
        self.assertIn('is missing', log)
        self.record()
        screen, code_, calls, log = self.run_ps(self.UNINSTALL.format(here=self.here), removeFails=True,
                                                diskpartDeleteFails=True)
        self.assertEqual(screen[-1], '[thin client] The removal did not finish. Run it again to complete it.')

    def grubenv(self, **values):
        text = '# GRUB Environment Block\n' + ''.join(f'{k}={v}\n' for k, v in values.items())
        (self.data / 'grubenv').write_bytes(text.ljust(1024, '#').encode('ascii'))

    def test_a_failed_upgrade_says_the_previous_version_still_starts(self):
        self.record(stage='done')
        self.grubenv(slot='A', trial='', tries='0', version_a='v1', version_b='', sdboot='on')
        screen, code_, calls, log = self.install(answers=['1'])
        self.assertEqual(code_, 2, screen)
        self.assertEqual(screen[-2:], ['[thin client] The update did not finish. The thin client still starts its '
                                       'previous version.', '[thin client] Run install.cmd again, or tell IT.'])
        self.assertIn('initrd.img', log, 'the bundle here has no initrd.img: the copy check stops the upgrade')
        # A larger TC_DATA being made that stopped after the old one was deleted: the version before does not start.
        self.record(stage='regrow-deleted', regrow_offset=self.tc_offset - self.GB)
        screen, code_, calls, log = self.install(answers=['1'], cFails=True)
        self.assertEqual(code_, 2, screen)
        self.assertEqual(screen[-2:], ['[thin client] Checking the bundle against SHA256SUMS',
                                       '[thin client] The update did not finish. Run install.cmd again, or tell IT.'])

    def test_the_version_the_pc_starts_decides_not_the_record(self):
        # Owner, 18 December 2026: the record said the bundle's version (v2), but v2's trial in slot B had fallen back
        # and the PC started v1 from slot A. Upgrade is offered and writes v2 into slot B again.
        self.record(stage='done', version='v2')
        self.grubenv(slot='A', trial='', tries='0', version_a='v1', version_b='v2', sdboot='on')
        screen, code_, calls, log = self.install(answers=['1'], tcType=self.XBOOTLDR)
        self.assertIn('[thin client]   Installed: v1 \u00b7 This bundle: v2', screen)
        self.assertNotIn('nothing to do', '\n'.join(screen))
        self.assertTrue((self.data / 'live-b' / 'vmlinuz').exists(), 'written into slot B, the one not in use')
        self.assertTrue((self.data / 'grubenv').exists())
        # P305: read and written where it is: never mounted, never another type
        self.assertFalse([c for c in calls if c.startswith(('mount TC', 'diskpart set id', 'hidden TC'))], calls)
        # The PC starts the bundle's version: nothing to do, and the record is put right.
        self.record(stage='done', version='v1')
        self.grubenv(slot='B', trial='', tries='0', version_a='v1', version_b='v2', sdboot='on')
        screen, code_, calls, log = self.install(answers=['1'], tcType=self.XBOOTLDR)
        self.assertEqual(code_, 0, screen)
        self.assertIn('[thin client]   Installed: v2 \u00b7 This bundle: v2', screen)
        self.assertEqual(screen[-1], '[thin client] This PC already has version v2: nothing to do.')
        self.assertEqual(json.loads(self.state.read_text(encoding='utf-8-sig'))['version'], 'v2')
        # P305 follow-up: a PC brought to this version by the thin client's own update gets the guard here too.
        self.assertIn('Register-ScheduledTask', calls)
        self.assertTrue((self.pf / 'ThinClient' / 'boot-guard.ps1').exists(), 'the guard is in Program Files')

    # Owner, 23 December 2026 ("its either a lone_TC or a windows client (WC)"; "ok" to dropping desks next to
    # Windows): the installer no longer asks for the desks' room or the build machine's, on any PC, at a setup, an
    # upgrade or the same version; C: never shrinks for them. A record that has the rooms keeps them as they are.
    CAN = {'cores': 4, 'virt': True, 'memoryGB': 16}

    def same_version(self, **fields):
        self.record(stage='done', version='v2', **fields)
        self.grubenv(slot='B', trial='', tries='0', version_a='v1', version_b='v2', sdboot='on')

    def assert_no_room_question(self, screen, calls):
        text = '\n'.join(screen)
        for gone in ('Desks need', 'desks', 'build machine', 'Take 33 GB', 'Take 60 GB'):
            self.assertNotIn(gone, text)

    def test_same_version_on_a_pc_that_could_run_desks_asks_nothing(self):
        self.same_version()
        screen, code_, calls, log = self.install(answers=['1'], tcType=self.XBOOTLDR, **self.CAN)
        self.assertEqual(code_, 0, screen)
        self.assert_no_room_question(screen, calls)
        self.assertEqual(screen[-1], '[thin client] This PC already has version v2: nothing to do.')
        self.assertFalse([c for c in calls if c.startswith('Resize-Partition')], 'C: is not shrunk')
        self.assertFalse((self.data / 'build-vm').exists(), 'no build machine mark')

    def test_rooms_an_earlier_version_took_stay_as_they_are(self):
        self.same_version(desks_offset=self.tc_offset + 4096 * self.MB, desks_mb=33794,
                          build_offset=self.tc_offset + (4096 + 33794) * self.MB, build_mb=57222)
        screen, code_, calls, log = self.install(answers=['1'], tcType=self.XBOOTLDR, **self.CAN)
        self.assertEqual(code_, 0, screen)
        self.assertEqual(screen[-1], '[thin client] This PC already has version v2: nothing to do.')
        rec = json.loads(self.state.read_text(encoding='utf-8-sig'))
        self.assertEqual((rec['desks_mb'], rec['build_mb']), (33794, 57222), 'the record keeps them for Remove')
        self.assertFalse([c for c in calls if c.startswith(('Resize-Partition', 'Remove-Partition'))])

    def test_a_setup_on_a_pc_that_could_run_desks_takes_tc_data_only(self):
        self.bundle_efi()
        screen, code_, calls, log = self.install(noTc=True, **self.CAN)
        self.assertEqual(code_, 0, screen + [log])
        self.assert_no_room_question(screen, calls)
        self.assertIn('[thin client] Shrinking C: by 4096 MB', screen)
        rec = json.loads(self.state.read_text(encoding='utf-8-sig'))
        self.assertNotIn('desks_offset', rec)
        self.assertNotIn('build_offset', rec)
        self.assertFalse((self.data / 'build-vm').exists())

    def bundle_efi(self):
        efi = self.here / 'efi'
        (efi / 'entries').mkdir(parents=True)
        (efi / 'grub.cfg').write_text('# thinclient-desktop\nsearch --fs-uuid @DATA_UUID@\n', encoding='ascii')
        (efi / 'loader.conf').write_text('# thinclient-sdboot\ntimeout 3\n', encoding='ascii')
        (efi / 'entries' / 'tc-z1-good-A.conf').write_text(
            '# thinclient-sdboot\ntitle Thin Client\nversion v\nlinux /live/vmlinuz\noptions live-media-path=/live '
            'tc_slot=A tc_data=@DATA_UUID@\n', encoding='ascii')
        for name in ('shimx64.efi', 'mmx64.efi', 'grubx64.efi'):
            (efi / name).write_bytes(b'efi')

    XBOOTLDR = '{bc13c2ff-59e6-4262-a352-b275fd6f7172}'

    def test_a_new_tc_data_is_never_a_windows_volume(self):
        # P305 (owner, 20 December 2026): a laptop whose Windows encrypts every fixed drive encrypted TC_DATA. It is made
        # with systemd-boot's XBOOTLDR type (no volume, no letter, nothing BitLocker can take), formatted by tcdisk.cs
        # and written through its partition device; it never gets a letter, a basic data type or Format-Volume.
        self.bundle_efi()
        screen, code_, calls, log = self.install(noTc=True)
        self.assertEqual(code_, 0, screen + [log])
        self.assertIn('New-Partition letter=False type=' + self.XBOOTLDR, calls)
        self.assertLess(calls.index('New-Partition letter=False type=' + self.XBOOTLDR),
                        [i for i, c in enumerate(calls) if c.startswith('TcDisk.FormatFat32')][0])
        self.assertFalse([c for c in calls if c.split()[0] in ('mount', 'Format-Volume', 'hidden', 'nodefault')
                          or c.startswith('diskpart')], calls)
        self.assertTrue((self.data / 'vault.img').exists())
        self.assertTrue((self.data / 'live' / 'vmlinuz').exists())
        self.assertTrue((self.data / 'loader' / 'entries' / 'tc-z1-good-A.conf').exists())
        self.assertIn('Register-ScheduledTask', calls)
        self.assertTrue((self.pf / 'ThinClient' / 'boot-guard.ps1').exists(), 'the guard is in Program Files')
        checks = (self.pd / 'ThinClient' / 'install-checks.txt').read_text(encoding='utf-8', errors='replace')
        self.assertIn('guard: ok', checks)
        self.assertIn('[thin client] Done. Restart the PC: it starts the thin client after a few seconds (choose Windows '
                      'in the menu to start Windows).', screen)

    def guard(self, **kw):
        return self.run_ps(f"& (Join-Path '{self.here}' 'boot-guard.ps1')", **kw)

    def test_the_guard_puts_the_thin_client_first_only_while_tc_data_can_start(self):
        # P305: the scheduled task's guard. TC_DATA well: the thin client first, as before P305.
        entry = '{11111111-2222-3333-4444-555555555555}'
        self.record(stage='done', entry=entry)
        (self.esp / 'loader' / 'entries').mkdir(parents=True)
        (self.esp / 'loader' / 'loader.conf').write_text('# thinclient-sdboot\ntimeout 0\n', encoding='ascii')
        (self.esp / 'EFI' / 'Microsoft' / 'Boot').mkdir(parents=True)
        (self.esp / 'EFI' / 'Microsoft' / 'Boot' / 'bootmgfw.efi').write_bytes(b'efi')
        screen, code_, calls, log = self.guard(tcType=self.XBOOTLDR)
        self.assertEqual(code_, 0, screen)
        self.assertIn(f'bcdedit /set {{fwbootmgr}} displayorder {entry} /addfirst', calls)
        self.assertEqual(screen, [], 'nothing on the screen')
        self.assertFalse((self.esp / 'loader' / 'entries' / 'tc-ow-windows.conf').exists())
        # Windows encrypted TC_DATA (the laptop of 20 December 2026): Windows first, systemd-boot's Windows line on the
        # EFI partition (the agreed "Windows" line), the finding logged once; nothing on the screen.
        screen, code_, calls, log = self.guard(tcType=self.XBOOTLDR, tcEncrypted=True)
        self.assertEqual(code_, 0, screen)
        self.assertEqual(screen, [])
        self.assertIn('bcdedit /set {fwbootmgr} displayorder {bootmgr} /addfirst', calls)
        self.assertNotIn(f'bcdedit /set {{fwbootmgr}} displayorder {entry} /addfirst', calls)
        line = (self.esp / 'loader' / 'entries' / 'tc-ow-windows.conf').read_bytes()
        self.assertEqual(line.decode('ascii'), tcsdboot.windows_entry(), 'the same line the thin client writes (P249)')
        self.assertIn('boot-guard: Windows BitLocker has encrypted TC_DATA', log)
        screen, code_, calls, log2 = self.guard(tcType=self.XBOOTLDR, tcEncrypted=True)
        self.assertEqual(log2.count('boot-guard:'), 1, 'logged once per change')
        # Not XBOOTLDR, unreadable, or gone: Windows first as well.
        for flags in ({}, {'tcType': self.XBOOTLDR, 'tcLabel': ''}, {'noTc': True}):
            screen, code_, calls, log = self.guard(**flags)
            self.assertIn('bcdedit /set {fwbootmgr} displayorder {bootmgr} /addfirst', calls, flags)
        # A setup that is not finished (or being changed): the guard does nothing.
        self.record(stage='efi', entry=entry)
        screen, code_, calls, log = self.guard(tcType=self.XBOOTLDR, tcEncrypted=True)
        self.assertFalse([c for c in calls if c.startswith('bcdedit')], calls)

    # Windows jobs removed (owner, 23 December 2026): a job note an earlier thin client left on TC_DATA is not read, and
    # the guard never restarts the PC or renames the boot entry; it only keeps the start order, as P305 made it.
    def test_a_job_note_left_by_an_earlier_version_is_not_read(self):
        entry = '{11111111-2222-3333-4444-555555555555}'
        self.record(stage='done', entry=entry)
        note = {'format': 1, 'id': '0123456789abcdef', 'kind': 'entry-name', 'created': '2026-12-22T08:00:00Z',
                'tries': 1, 'state': 'waiting', 'result': '', 'finished': '', 'reported': False}
        (self.data / 'windows-job.json').write_text(json.dumps(note) + '\n', encoding='ascii')
        screen, code_, calls, log = self.guard(tcType=self.XBOOTLDR)
        self.assertEqual((code_, screen), (0, []), 'nothing on the screen')
        self.assertIn(f'bcdedit /set {{fwbootmgr}} displayorder {entry} /addfirst', calls)
        self.assertFalse([c for c in calls if c.startswith('shutdown') or 'bootsequence' in c or 'description' in c],
                         calls)
        self.assertEqual(json.loads((self.data / 'windows-job.json').read_text(encoding='ascii'))['state'], 'waiting')
        self.assertFalse((self.data / 'windows-jobs-ready.json').exists())
        self.assertNotIn('Windows job', log)

    def test_an_upgrade_of_an_encrypted_tc_data_stops_and_keeps_windows_reachable(self):
        # P305 follow-up: a PC set up before P305 whose TC_DATA Windows encrypted (the laptop of 20 December 2026). The
        # guard goes in and runs before the choice (Windows first), the person is told, and Upgrade changes nothing more.
        entry = '{11111111-2222-3333-4444-555555555555}'
        self.record(stage='done', version='v1', entry=entry)
        self.bundle_efi()
        screen, code_, calls, log = self.install(answers=['1'], tcType=self.XBOOTLDR, tcEncrypted=True)
        self.assertEqual(code_, 0, screen)
        self.assertIn('[thin client] ' + self.LOCKED, screen)
        self.assertLess(screen.index('[thin client] ' + self.LOCKED), screen.index('[thin client]   3. Cancel'),
                        'told before the choice')
        self.assertEqual(screen[-1], '[thin client] ' + self.LOCKED_UPGRADE)
        self.assertIn('Register-ScheduledTask', calls)
        self.assertIn('bcdedit /set {fwbootmgr} displayorder {bootmgr} /addfirst', calls, 'Windows first at once')
        self.assertNotIn(f'bcdedit /set {{fwbootmgr}} displayorder {entry} /addfirst', calls)
        self.assertIn('Windows BitLocker has encrypted TC_DATA', log)
        self.assertFalse([c for c in calls if c.startswith(('TcDisk.FormatFat32', 'Remove-Partition', 'diskpart',
                                                            'Resize-Partition'))], calls)
        self.assertFalse((self.data / 'live-b').exists(), 'nothing written on TC_DATA')
        # Cancel: told the same, nothing else.
        screen, code_, calls, log = self.install(answers=['3'], tcType=self.XBOOTLDR, tcEncrypted=True)
        self.assertEqual(code_, 0, screen)
        self.assertIn('[thin client] ' + self.LOCKED, screen)
        self.assertEqual(screen[-1], '[thin client] Stopped. Nothing was changed.')
        # Not encrypted: no such text.
        self.grubenv(slot='A', trial='', tries='0', version_a='v1', version_b='', sdboot='on')
        screen, code_, calls, log = self.install(answers=['3'], tcType=self.XBOOTLDR)
        self.assertNotIn('[thin client] ' + self.LOCKED, screen)

    # P305 follow-up: PLACEHOLDER texts, not agreed (20 December 2026); the installer's $lockedText and $lockedUpgradeText.
    LOCKED = ("Windows BitLocker has locked the thin client's data, so the thin client cannot start. "
              'This PC now starts Windows.')
    LOCKED_UPGRADE = ('The update cannot go on locked data. To use the thin client again: run install.cmd, choose 2 '
                      '(Remove), then run install.cmd again.')

    def test_a_setup_that_fails_on_tc_data_is_undone(self):
        self.bundle_efi()
        screen, code_, calls, log = self.install(noTc=True, fsutilFails=True)
        self.assertEqual(code_, 2, screen)
        self.assertEqual(screen[-2:], ['[thin client] It did not work. Nothing was changed.',
                                       '[thin client] Run install.cmd again, or tell IT.'])
        self.assertIn('Remove-Partition TC', calls[calls.index('fsutil'):])
        self.assertFalse(self.state.exists(), 'undone')

    def test_a_failed_setup_is_undone_and_says_nothing_was_changed_or_the_removal_did_not_finish(self):
        # A new setup whose shrink of C: fails: undone, so "nothing was changed" is true.
        screen, code_, calls, log = self.install(resizeFails=True, noTc=True)
        self.assertEqual(code_, 2, screen)
        self.assertEqual(screen[-2:], ['[thin client] It did not work. Nothing was changed.',
                                       '[thin client] Run install.cmd again, or tell IT.'])
        self.assertIn('undo: [thin client] Done.', log, "the undo's lines go to the log")
        self.assertFalse(self.state.exists())
        # C: shrank, the next step failed, and the undo cannot grow C: back: the removal's text.
        screen, code_, calls, log = self.install(resizeFailFrom=2, newPartitionFails=True, noTc=True)
        self.assertEqual(code_, 2, screen)
        self.assertEqual(screen[-1], '[thin client] The removal did not finish. Run it again to complete it.')
        self.assertIn('the undo did not finish', log)
        self.assertTrue(self.state.exists(), 'the record is kept: install.cmd offers Remove next time')

    # P296 (19 December 2026): a Windows 11 virtual PC lost C: when TC_DATA's type was changed by partition number
    # (TC_DATA, between C: and Recovery, is numbered 5 but is 4th on the disk). The layout in these tests is that one.
    LAYOUT_AFTER_SETUP = ['ESP:{11111111-0000-0000-0000-000000000001}', 'MSR:{22222222-0000-0000-0000-000000000002}',
                          'C:{33333333-0000-0000-0000-000000000003}', 'TC:{55555555-0000-0000-0000-000000000005}',
                          'Recovery:{44444444-0000-0000-0000-000000000004}']

    def test_a_setup_between_c_and_recovery_changes_tc_data_only(self):
        self.bundle_efi()
        screen, code_, calls, log = self.install(noTc=True)
        self.assertEqual(code_, 0, screen + [log])
        self.assertEqual(self.parts, self.LAYOUT_AFTER_SETUP)
        # P305: TC_DATA has its type from the moment it is made: no type change, no diskpart at all
        self.assertFalse([c for c in calls if c.startswith(('type ', 'diskpart'))], calls)
        changed = {c.split()[1] for c in calls if c.split()[0] in ('hidden', 'nodefault', 'mount', 'unmount',
                                                                    'Remove-Partition', 'Format-Volume')}
        changed |= {c.split()[3] for c in calls if c.startswith('diskpart set id')}
        self.assertLessEqual(changed, {'TC'}, 'only TC_DATA is ever changed')

    def test_a_disk_whose_numbers_do_not_match_changes_nothing(self):
        # diskpart's partition 5 is not the partition Windows numbers 5: its type is not changed. Since P305 a new
        # setup never changes a type; an upgrade of a TC_DATA set up before P223 (a basic data partition) does, once:
        # it stops, and the version in use still starts.
        self.record(stage='done', version='v1', entry='{11111111-2222-3333-4444-555555555555}')
        screen, code_, calls, log = self.install(answers=['1'], diskpartMisnumber=True)
        self.assertEqual(code_, 2, screen)
        self.assertEqual(screen[-2:], ['[thin client] The update did not finish. The thin client still starts its '
                                       'previous version.', '[thin client] Run install.cmd again, or tell IT.'])
        self.assertRegex(log, r"LAYOUT: diskpart's partition \d on disk 0 does not report offset")
        self.assertFalse([c for c in calls if c.startswith('diskpart set id')], 'no type is changed')

    def test_a_disk_that_changes_unexpectedly_stops_everything(self):
        # A change lands on the Recovery partition too (two partitions with one ID, as Set-Partition -GptType did on
        # the virtual PC): the setup stops, and the undo refuses to touch a disk in that state.
        self.bundle_efi()
        screen, code_, calls, log = self.install(noTc=True, typeBugOnNew=True)
        self.assertEqual(code_, 2, screen)
        self.assertEqual(screen[-1], '[thin client] The removal did not finish. Run it again to complete it.')
        self.assertIn("LAYOUT: the disk's partitions changed unexpectedly", log)
        self.assertFalse([c for c in calls if c.startswith('Remove-Partition')], 'nothing is deleted on such a disk')

    def test_remove_deletes_tc_data_only_and_keeps_recovery(self):
        self.record(stage='done', entry='{11111111-2222-3333-4444-555555555555}')
        screen, code_, calls, log = self.install(answers=['2', 'REMOVE'])
        self.assertEqual(code_, 0, screen + [log])
        self.assertEqual(self.parts, [p for p in self.LAYOUT_AFTER_SETUP if not p.startswith('TC:')])
        self.assertEqual([c for c in calls if c.startswith('Remove-Partition')], ['Remove-Partition TC'])

    def test_remove_refuses_a_partition_that_is_not_the_size_the_setup_made(self):
        self.record(partition_size=1234 * self.MB)
        screen, code_, calls, log = self.install(answers=['1'])
        self.assertEqual(code_, 2, screen)
        self.assertEqual(screen[-2:], ['[thin client] It did not work. Nothing was changed.',
                                       '[thin client] Run install.cmd again, or tell IT.'])
        self.assertIn('the record says', log)
        self.assertFalse([c for c in calls if c.startswith('Remove-Partition')])
        self.assertIn('TC:{55555555-0000-0000-0000-000000000005}', self.parts)

    def test_no_partition_is_named_by_its_number_in_either_script(self):
        for name in ('install-thinclient.ps1', 'uninstall-thinclient.ps1'):
            text = (WIN / name).read_text(encoding='utf-8')
            self.assertNotRegex(text, r'-PartitionNumber', name)
        install = (WIN / 'install-thinclient.ps1').read_text(encoding='utf-8')
        uninstall = (WIN / 'uninstall-thinclient.ps1').read_text(encoding='utf-8')
        block = lambda t: t[t.index('# ---- partitions by place, never by number: begin'):
                            t.index('# ---- partitions by place, never by number: end')]
        self.assertEqual(block(install), block(uninstall), 'one block, the same in both scripts')

    # P296 (19 December 2026), from the Windows 11 virtual PC round: Remove stopped on a TC_DATA that Windows had
    # encrypted with BitLocker and mounted as T: (the real laptop's case), and install-errors.log stayed empty.
    def test_remove_finishes_on_a_bitlocker_protected_tc_data_mounted_as_t_and_logs_why(self):
        self.record(stage='done', entry='{11111111-2222-3333-4444-555555555555}')
        flags = dict(bitlocker='FullyEncrypted', tcLetter='T', tcProtected=True)
        screen, code_, calls, log = self.install(answers=['2', 'REMOVE'], **flags)
        self.assertEqual(code_, 0, screen + [log])
        self.assertEqual(screen[-1], '[thin client] Done. The PC starts Windows as before. Delete its node on the private '
                                     'network server.')
        self.assertNotIn('Wiping', '\n'.join(screen), 'BitLocker on TC_DATA: deleted as it is')
        self.assertIn('unmount TC T', calls, 'its letter T: is taken away')
        self.assertLess(calls.index('unmount TC T'), calls.index('diskpart delete TC'))
        self.assertIn('diskpart delete TC', calls, "diskpart deletes it when Remove-Partition refuses")
        self.assertEqual(self.parts, [p for p in self.LAYOUT_AFTER_SETUP if not p.startswith('TC:')])
        self.assertIn(f'Resize-Partition {self.c_before // self.MB}', calls)
        self.assertIn('Remove-Partition refused the partition', log)
        self.assertIn('BitLocker-protected', log, 'the real reason is in the log')
        self.assertIn('TC_DATA has BitLocker (FullyEncrypted', log)
        self.assertFalse(self.state.exists())

    def test_a_second_remove_after_one_that_stopped_finishes_and_both_log_why(self):
        self.record(stage='done', entry='{11111111-2222-3333-4444-555555555555}')
        flags = dict(bitlocker='FullyEncrypted', tcLetter='T', tcProtected=True)
        screen, code_, calls, log = self.install(answers=['2', 'REMOVE'], diskpartDeleteFails=True, **flags)
        self.assertEqual(code_, 2, screen)
        self.assertEqual(screen[-1], '[thin client] The removal did not finish. Run it again to complete it.')
        self.assertIn('The volume is in use', log, 'the reason is logged')
        self.assertIn('TC:{55555555-0000-0000-0000-000000000005}', self.parts)
        self.assertTrue(self.state.exists(), 'the record is kept, still "done"')
        # The boot entry and the boot files are gone already; the record still says "done".
        screen, code_, calls, log = self.install(answers=['2', 'REMOVE'], **flags)
        self.assertEqual(code_, 0, screen + [log])
        self.assertEqual(self.parts, [p for p in self.LAYOUT_AFTER_SETUP if not p.startswith('TC:')])
        self.assertFalse(self.state.exists())

    def test_a_hidden_tc_data_is_wiped_its_label_read_once_mounted(self):
        # Hidden, TC_DATA has no volume Windows can name: its label was read as empty, and it was deleted unwiped.
        self.record(stage='done', entry='{11111111-2222-3333-4444-555555555555}')
        screen, code_, calls, log = self.install(answers=['2', 'REMOVE'], tcHidden=True,
                                                 tcType='{bc13c2ff-59e6-4262-a352-b275fd6f7172}')
        self.assertEqual(code_, 0, screen + [log])
        self.assertIn("[thin client] Wiping the thin client's data (4095 MB): its files overwritten with zeros and deleted",
                      screen)
        self.assertLess(calls.index('cipher /w:Z:\\'), calls.index('Remove-Partition TC'))
        self.assertIn("label 'TC_DATA'", log)

    def test_a_partition_that_is_not_tc_data_is_never_deleted(self):
        self.record(stage='done', entry='{11111111-2222-3333-4444-555555555555}')
        screen, code_, calls, log = self.install(answers=['2', 'REMOVE'], tcHidden=True, tcLabel='PHOTOS')
        self.assertEqual(code_, 2, screen)
        self.assertIn("is 'PHOTOS', not TC_DATA", log)
        self.assertFalse([c for c in calls if 'Remove-Partition' in c or 'diskpart delete' in c])

    # P296 (19 December 2026), round r2: after a restart BitLocker had locked TC_DATA, which kept its letter T:; Windows
    # showed no file system, size 0, protection unknown, and refused a second letter ("Cannot assign multiple drive
    # letters"), so the wipe stopped the removal before the delete.
    def test_a_locked_bitlocker_tc_data_with_its_letter_is_deleted_without_a_wipe(self):
        self.record(stage='done', entry='{11111111-2222-3333-4444-555555555555}')
        screen, code_, calls, log = self.install(answers=['2', 'REMOVE'], tcLetter='T', tcLocked=True, tcProtected=True,
                                                 tcLabel='')
        self.assertEqual(code_, 0, screen + [log])
        self.assertNotIn('Wiping', '\n'.join(screen))
        self.assertFalse([c for c in calls if c.startswith('cipher')])
        self.assertIn('TC_DATA has BitLocker (FullyEncrypted, protection Unknown, Locked): not wiped, deleted as it is', log)
        self.assertNotIn('not wiped', self.errors_log, 'a routine detail, not an error (owner, 20 December 2026)')
        self.assertIn('diskpart delete TC', calls)
        self.assertEqual(self.parts, [p for p in self.LAYOUT_AFTER_SETUP if not p.startswith('TC:')])
        self.assertIn(f'Resize-Partition {self.c_before // self.MB}', calls)
        self.assertFalse(self.state.exists())

    def test_bitlocker_that_cannot_be_read_or_a_letter_that_cannot_go_never_blocks_the_delete(self):
        self.record(stage='done', entry='{11111111-2222-3333-4444-555555555555}')
        screen, code_, calls, log = self.install(answers=['2', 'REMOVE'], bitlockerThrows=True)
        self.assertEqual(code_, 0, screen + [log])
        self.assertIn('BitLocker could not be read for TC_DATA', log)
        self.assertFalse([c for c in calls if c.startswith('cipher')])
        self.assertIn('Remove-Partition TC', calls)
        self.record(stage='done', entry='{11111111-2222-3333-4444-555555555555}')
        screen, code_, calls, log = self.install(answers=['2', 'REMOVE'], tcLetter='T', tcLocked=True, tcProtected=True,
                                                 tcLabel='', letterRemoveFails=True)
        self.assertEqual(code_, 0, screen + [log])
        self.assertIn('the letter T:\\ could not be taken from the partition', log)
        self.assertIn('diskpart delete TC', calls)

    def test_a_letter_tc_data_has_already_is_used_for_the_wipe(self):
        self.record(stage='done', entry='{11111111-2222-3333-4444-555555555555}')
        # The uninstaller run by hand (install.cmd's look at the running version takes the letter away first).
        screen, code_, calls, log = self.run_ps(self.UNINSTALL.format(here=self.here), tcLetter='T')
        self.assertEqual(code_, 0, screen + [log])
        self.assertIn('cipher /w:T:\\', calls, 'wiped at its own letter')
        self.assertNotIn('mount TC', calls, 'no second letter')
        self.assertIn("[thin client] Wiping the thin client's data (4095 MB): its files overwritten with zeros and deleted",
                      screen)
        self.assertIn('Remove-Partition TC', calls)


def _bash():
    """A POSIX bash (Git Bash on a Windows laptop; not Windows' own bash.exe, which starts WSL)."""
    found = shutil.which('bash')
    if found and sys.platform == 'win32' and 'system32' in found.lower():
        return None
    return found


BASH = _bash()
UUID = 'ABCD-1234'
CMDLINE = 'BOOT_IMAGE=/live/vmlinuz boot=live components quiet tc_slot=A panic=10'


class FirstStartList(unittest.TestCase):
    """P313 follow-up (21 December 2026): on the PC's own disk every start shows "Thin client (v1.N)", Windows, "Reset this
    thin client" and "Make a new stick" (owner, 20 December 2026). Before, the installers wrote only the thin client's
    line on TC_DATA, and the two tool lines came a minute after the first start (the running thin client's sd_sync), so
    the first starts showed two lines. Both installers now write the tool lines too, from the bundle, as
    tcsdboot.desktop_entries writes them, under the same names: sd_sync then has nothing to add or remove."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bundle = self.tmp / 'bundle'
        (self.bundle / 'live').mkdir(parents=True)
        (self.bundle / 'efi').mkdir()
        (self.tmp / 'cmdline').write_text(CMDLINE + '\n', encoding='utf-8')
        with mock.patch.dict('os.environ', {'TC_MENU_SECONDS': '5'}):
            self.assertEqual(tcsdboot.main(['tcsdboot.py', 'desktop', str(self.tmp / 'sd'), '20261221-new', 'X',
                                            str(self.tmp / 'cmdline')]), 0)
        shutil.move(str(self.tmp / 'sd' / 'loader' / 'entries'), str(self.bundle / 'efi' / 'entries'))
        (self.bundle / 'live' / 'short-version').write_text('v1.14 test\n', encoding='utf-8')
        self.base = tcsdboot.base_cmdline(CMDLINE)

    def wanted(self, state, versions, shorts):
        # wait 0: the bundle's lines carry no tc_wait (tcsdboot.main); with the admin's wait above 0, sd_sync adds it to
        # the thin client's lines in place (the same file names), the tool lines carry none
        return tcsdboot.desktop_entries(state, {'A': self.base, 'B': self.base}, 'X', UUID, versions, wait=0,
                                        shorts=shorts)

    def test_the_bundle_carries_both_tool_lines_for_slot_a(self):
        names = sorted(p.name for p in (self.bundle / 'efi' / 'entries').iterdir())
        self.assertEqual(names, ['tc-m0-makestick.conf', 'tc-m1-reset.conf', 'tc-z1-good-A.conf'])
        reset = (self.bundle / 'efi' / 'entries' / 'tc-m1-reset.conf').read_text(encoding='utf-8')
        self.assertIn(f'title {tcsdboot.TITLE_RESET}\n', reset)
        self.assertIn(' tc_check=A ', reset)
        self.assertNotIn('tc_slot', reset)

    # ---- the Linux installer (also the stick's install): its own functions, run by bash
    def run_sh(self, body):
        script = (MODULE / 'linux' / 'install-thinclient.sh').read_text(encoding='utf-8')
        funcs = '\n'.join(re.search(r'(?ms)^' + name + r'\(\) \{.*?^\}$', script).group(0)
                          for name in ('sd_entry', 'sd_title', 'sd_tools'))
        path = self.tmp / 'check.sh'
        path.write_text('set -euo pipefail\nbundle=$1; out=$2\n' + funcs + '\n' + body + '\n', encoding='utf-8',
                        newline='\n')
        out = self.tmp / 'out'
        out.mkdir()
        run = subprocess.run([BASH, str(path), self.bundle.as_posix(), out.as_posix()], capture_output=True,
                             text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        return out

    @unittest.skipUnless(BASH, 'no POSIX bash here')
    def test_linux_a_new_setup_writes_the_whole_list(self):
        out = self.run_sh(f'sd_entry A {UUID} 20261221-new "$(sd_title "$bundle/live")" > "$out/tc-z1-good-A.conf"\n'
                          f'sd_tools A {UUID} "$out"')
        wanted = self.wanted({'slot': 'A'}, {'A': '20261221-new'}, {'A': 'v1.14 test'})
        self.assertEqual(sorted(p.name for p in out.iterdir()),
                         ['tc-m0-makestick.conf', 'tc-m1-reset.conf', 'tc-z1-good-A.conf'])
        self.assertIn('title Thin client (v1.14 test)\n', (out / 'tc-z1-good-A.conf').read_text(encoding='utf-8'))
        for entry_id in (tcsdboot.RESET_ID, tcsdboot.MAKESTICK_ID):
            self.assertEqual((out / f'{entry_id}.conf').read_text(encoding='utf-8'), wanted[entry_id][1], entry_id)
        self.assertEqual(tcsdboot.plan(str(out), wanted), [], 'sd_sync later finds the same files: nothing to change')

    @unittest.skipUnless(BASH, 'no POSIX bash here')
    def test_linux_an_upgrade_points_the_tools_at_the_good_slot_b(self):
        old = self.tmp / 'live-b'
        old.mkdir()
        (old / 'short-version').write_text('v1.13\n', encoding='utf-8')
        out = self.run_sh(f'sd_entry B {UUID} 20261220-old "$(sd_title "{old.as_posix()}")" > "$out/tc-z1-good-B.conf"\n'
                          f'sd_entry A {UUID} 20261221-new "$(sd_title "$bundle/live")" > "$out/tc-z2-trial-A+2-0.conf"\n'
                          f'sd_tools B {UUID} "$out"')
        wanted = self.wanted({'slot': 'B', 'trial': 'A'}, {'A': '20261221-new', 'B': '20261220-old'},
                             {'A': 'v1.14 test', 'B': 'v1.13'})
        reset = (out / 'tc-m1-reset.conf').read_text(encoding='utf-8')
        self.assertIn('linux /live-b/vmlinuz\n', reset)
        self.assertIn(' live-media-path=/live-b ', reset)
        self.assertIn(' tc_check=B ', reset)
        self.assertEqual(tcsdboot.plan(str(out), wanted), [])

    @unittest.skipUnless(BASH, 'no POSIX bash here')
    def test_linux_without_a_short_number_or_tool_lines(self):
        (self.bundle / 'live' / 'short-version').write_text('20261221-new\n', encoding='utf-8')   # not a short number
        for entry_id in (tcsdboot.RESET_ID, tcsdboot.MAKESTICK_ID):   # a bundle from before P313
            (self.bundle / 'efi' / 'entries' / f'{entry_id}.conf').unlink()
        out = self.run_sh(f'sd_entry A {UUID} 20261221-new "$(sd_title "$bundle/live")" > "$out/tc-z1-good-A.conf"\n'
                          f'sd_tools A {UUID} "$out"')
        self.assertEqual([p.name for p in out.iterdir()], ['tc-z1-good-A.conf'])
        self.assertIn('title Thin client\n', (out / 'tc-z1-good-A.conf').read_text(encoding='utf-8'))

    def test_linux_both_paths_write_the_tools(self):
        sh = (MODULE / 'linux' / 'install-thinclient.sh').read_text(encoding='utf-8')
        self.assertIn('sd_tools A "$data_uuid" "$tc_mnt/loader/entries"', sh, 'a new setup')
        self.assertIn('sd_tools "$good" "$uuid" "$tc_mnt/loader/entries"', sh, 'an upgrade (after its rm of tc-*.conf)')
        upgrade = sh[sh.index('upgrade_setup() {'):]
        self.assertLess(upgrade.index('rm -f "$tc_mnt"/loader/entries/tc-*.conf'), upgrade.index('sd_tools "$good"'))

    # ---- the Windows installer: its own functions, run by PowerShell
    def run_ps(self, body):
        install = (WIN / 'install-thinclient.ps1').read_text(encoding='utf-8')
        funcs = '\n'.join(ps_function(install, name) for name in ('Sd-Entry', 'Sd-Title', 'Write-SdTools', 'Write-Text'))
        out = self.tmp / 'out'
        out.mkdir()
        path = self.tmp / 'check.ps1'
        path.write_text(f"$ErrorActionPreference = 'Stop'\n$here = '{self.bundle}'\n$out = '{out}'\n" + funcs + '\n'
                        + body + '\n', encoding='utf-8')
        run = subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
                              str(path)], capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        return out

    @unittest.skipUnless(POWERSHELL and sys.platform == 'win32', 'Windows only: the installer writes paths with a backslash')
    def test_windows_a_new_setup_writes_the_whole_list(self):
        out = self.run_ps(f"Write-Text \"$out\\tc-z1-good-A.conf\" (Sd-Entry 'A' '{UUID}' '20261221-new' "
                          "(Sd-Title (Join-Path $here 'live')))\n"
                          f"Write-SdTools 'A' '{UUID}' \"$out\"")
        wanted = self.wanted({'slot': 'A'}, {'A': '20261221-new'}, {'A': 'v1.14 test'})
        self.assertIn('title Thin client (v1.14 test)\n', (out / 'tc-z1-good-A.conf').read_text(encoding='utf-8'))
        for entry_id in (tcsdboot.RESET_ID, tcsdboot.MAKESTICK_ID):
            self.assertEqual((out / f'{entry_id}.conf').read_bytes().decode('ascii'), wanted[entry_id][1], entry_id)
        self.assertEqual(tcsdboot.plan(str(out), wanted), [])

    @unittest.skipUnless(POWERSHELL and sys.platform == 'win32', 'Windows only: the installer writes paths with a backslash')
    def test_windows_an_upgrade_points_the_tools_at_the_good_slot_b(self):
        old = self.tmp / 'live-b'
        old.mkdir()
        (old / 'short-version').write_bytes(b'v1.13\r\n')
        out = self.run_ps(f"Write-Text \"$out\\tc-z1-good-B.conf\" (Sd-Entry 'B' '{UUID}' '20261220-old' "
                          f"(Sd-Title '{old}'))\n"
                          f"Write-Text \"$out\\tc-z2-trial-A+2-0.conf\" (Sd-Entry 'A' '{UUID}' '20261221-new' "
                          "(Sd-Title (Join-Path $here 'live')))\n"
                          f"Write-SdTools 'B' '{UUID}' \"$out\"")
        wanted = self.wanted({'slot': 'B', 'trial': 'A'}, {'A': '20261221-new', 'B': '20261220-old'},
                             {'A': 'v1.14 test', 'B': 'v1.13'})
        self.assertIn(' tc_check=B ', (out / 'tc-m0-makestick.conf').read_text(encoding='utf-8'))
        self.assertEqual(tcsdboot.plan(str(out), wanted), [])

    def test_windows_both_paths_write_the_tools(self):
        ps1 = (WIN / 'install-thinclient.ps1').read_text(encoding='utf-8')
        self.assertIn("Write-SdTools 'A' $uuid \"$d\\loader\\entries\"", ps1, 'a new setup')
        self.assertIn('Write-SdTools $good $uuid "$d\\loader\\entries"', ps1, 'an upgrade')
        self.assertLess(ps1.index("Filter 'tc-*.conf' -File | ForEach-Object { Remove-Item"),
                        ps1.index('Write-SdTools $good'))
