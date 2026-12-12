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

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
WIN = MODULE / 'windows'
sys.path.insert(0, str(MODULE))
import thinclient as tc  # noqa: E402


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
        self.assertLess(cfg.index('menuentry "@NAME@"'), cfg.index('menuentry "Windows"'))

    def test_the_wait_and_the_default_line_come_from_the_signed_settings(self):
        cfg = (MODULE / 'templates' / 'desktop-grub.cfg').read_text(encoding='utf-8')
        self.assertLess(cfg.index('load_env -f ($tcroot)/grubenv'), cfg.index('set timeout=$menu_seconds'))
        self.assertIn('menuentry "@NAME@" --id thinclient {', cfg)
        self.assertEqual(cfg.count('--id tc-other'), 2, 'only the first other system can be the default')
        self.assertIn('if [ "$menu_default" = other ]; then', cfg)
        self.assertIn('-z "$trial"', cfg.split('if [ "$menu_default" = other ]')[1], 'never while a trial is pending')

    def test_the_boot_name_comes_from_the_profile_everywhere_a_person_sees_it(self):
        # P206 (owner, 10 December 2026): the boot showed the thin client's own name; it shows the deployment's brand
        for name in ('desktop-grub.cfg', 'stick-grub.cfg'):
            cfg = (MODULE / 'templates' / name).read_text(encoding='utf-8')
            self.assertRegex(cfg, r'menuentry "@NAME@" (--id thinclient )?\{')
            self.assertNotIn('menuentry "Thin client', cfg)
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
        self.assertIn('entry_label=$(head -n1 "$bundle/boot-name"', linux)
        # one rule for the name in the profile check, the builders and both installers
        rule = "^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,31}$"
        for text in (desktop, stick, install, linux):
            self.assertIn(rule, text)
        self.assertEqual(tc.BRAND_NAME.pattern, rule)

    def test_the_profile_checks_the_boot_name_and_defaults_to_our_brand(self):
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
            self.assertEqual((Path(out) / 'boot-name.txt').read_text(encoding='utf-8'), 'Acme\n')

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
        self.assertIn('--menu-seconds: 1 to 30', text)
        self.assertIn('shimx64.efi.signed', text)
        self.assertIn('SHA256SUMS', text)
        self.assertNotIn('authkey', text, 'no key in a desktop bundle: the first join is approved by an administrator')
        self.assertFalse((MODULE / 'desktop_in_container.sh').exists(), 'P218: no separate download')
        for name in ('build_desktop.sh', 'build_stick.sh', 'stick_in_container.sh'):
            if subprocess.run(['bash', '-n', str(MODULE / name)], capture_output=True).returncode not in (0,):
                self.fail(name + ' does not parse')

    def test_the_builder_refuses_a_bad_menu_time(self):
        with tempfile.TemporaryDirectory() as out:
            for bad in ('0', '31', 'x'):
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
    @unittest.skipUnless(shutil.which('pwsh'), 'PowerShell (pwsh) is not installed here; GitHub runners have it')
    def test_scripts_parse(self):
        # A text check cannot see that "$version:" is a drive-qualified variable (10 December 2026): parse for real.
        scripts = [str(p) for p in sorted(WIN.glob('*.ps1'))]
        with tempfile.TemporaryDirectory() as tmp:
            check = Path(tmp) / 'parse.ps1'
            check.write_text(PARSE, encoding='utf-8')
            run = subprocess.run(['pwsh', '-NoProfile', '-NonInteractive', '-File', str(check), *scripts],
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
        self.assertIn('$upgrade.version = Plain-Version $upgrade.version', install)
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
        self.assertIn('Register-ScheduledTask -TaskName $taskName', self.install, 'a Windows update reordering is undone')
        self.assertIn('-NoDefaultDriveLetter $true', self.install)

    def test_the_menu_gets_the_partitions_id_and_the_boot_state(self):
        self.assertIn("Write-Menu \"$e\\EFI\\debian\\grub.cfg\" $uuid", self.install)
        self.assertNotIn("Copy-Item (Join-Path $here 'efi\\grub.cfg')", self.install, 'never the bundle menu as it is')
        self.assertIn("Win32_LogicalDisk", self.install)
        self.assertIn("Write-GrubEnv \"$d\\grubenv\" ([ordered]@{ slot = 'A'", self.install)
        self.assertIn(".PadRight(1024, '#')", self.install, "grub's state file is exactly 1024 bytes")

    def test_a_pc_already_set_up_is_upgraded_in_place(self):
        # Owner, 10 December 2026: "allow upgrading to the new image if it already has earlier efi image".
        self.assertNotIn('Run uninstall-thinclient.ps1 first."', self.install.split('$upgrade = $null')[1][:300])
        up = self.install[self.install.index('if ($upgrade) {'):self.install.index('$need = $system + 160MB')]
        self.assertIn("if ($was -ne 'done' -and -not $regrowing) { throw", self.install,
                      'a part-way setup is still undone first (a larger TC_DATA being made is picked up)')
        self.assertIn("$idle = if ($good -eq 'A') { 'B' } else { 'A' }", up)
        self.assertIn("$dir = if ($idle -eq 'A') { 'live' } else { 'live-b' }", up)
        self.assertIn("-ne 'TC_DATA'", up, 'only our own partition is written to')
        self.assertNotIn('vault.img', up, 'the vault, so the approval, is kept')
        self.assertNotIn('Resize-Partition', up)
        self.assertNotIn('New-Partition', up)
        self.assertNotIn('Format-Volume', up)
        # the trial is written last: until then the PC starts the version it had
        self.assertGreater(up.index("$boot['trial'] = $idle"), up.index('Write-Menu'))
        self.assertGreater(up.index("$boot['trial'] = $idle"), up.index("Copy-Item (Join-Path $here 'live\\*')"))
        self.assertIn("-IsHidden $true", up, 'the partition is hidden again')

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
        self.assertIn('[ "$(id -u)" -eq 0 ] || fail', self.install)
        self.assertIn('[ -d /sys/firmware/efi ] || fail', self.install)
        self.assertIn('Missing from the bundle', self.install)
        self.assertIn('[ "$(id -u)" -eq 0 ] || die', self.uninstall)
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
