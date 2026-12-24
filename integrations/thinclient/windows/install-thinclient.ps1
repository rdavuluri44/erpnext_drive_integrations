#Requires -RunAsAdministrator
<#
.SYNOPSIS
  Set up the thin client on a Windows office desktop, without a stick (P195, owner 7 December 2026).

.DESCRIPTION
  Run from the bundle folder (the thin-client stick's TC_INSTALL drive since P218), in PowerShell as administrator:
  .\install-thinclient.ps1
  1. Checks: UEFI, the bundle's checksums, room to shrink C:, no other Linux boot files on the EFI partition.
  2. Suspends BitLocker for the next restart only (a changed boot order may otherwise ask for the recovery key), and
     turns off Windows' Fast startup, which leaves the Wi-Fi card half asleep for the thin client (owner, 8 December
     2026); the uninstaller puts the old setting back.
  A record (install.json) is written before C: changes and updated at every step. If a step fails, what was made so far
  is undone at once by uninstall-thinclient.ps1, which also cleans up after a setup that stopped part-way.
  3. Shrinks C: by -PartitionMB (default 4096) and makes one FAT32 partition, label TC_DATA, of systemd-boot's XBOOTLDR
     type from the start (P305): Windows never mounts it, gives it no drive letter, and BitLocker (device encryption,
     a policy that encrypts every fixed drive) cannot encrypt it. tcdisk.cs formats it and the files are written
     through its partition device. It holds the system files and the node's vault file. Nothing on C: is touched.
  4. Copies Debian's Microsoft-signed shim and signed grub to the EFI partition (\EFI\thinclient, the menu in
     \EFI\debian\grub.cfg), so Secure Boot stays on.
  5. Adds a firmware boot entry and puts it first, named "Thin Client" (15 December 2026; P206 named it by the profile's brand_name). The
     menu shows that name, "Windows" and any other system it finds at each start (P218); the thin client starts after
     a few seconds. A scheduled task (boot-guard.ps1, P305) puts the entry first again if a Windows update moves it,
     but only while TC_DATA can be started from: if Windows encrypted it anyway, or it is gone or unreadable, Windows
     Boot Manager goes first instead, so the PC always reaches Windows (the finding in install-errors.log).
  The first start shows "This stick needs an administrator's approval" and a code: the administrator approves it on the
  private network's server (approve-thinclient.sh CODE). Undo everything with .\uninstall-thinclient.ps1.

  On a PC already set up (owner, 10 December 2026; the choice since 11 December 2026: "if that pc happens to have
  thinclient already, it can compare the two and give a choice"), it shows
      Installed: <version> . This bundle: <version>   1 Upgrade   2 Remove   3 Cancel
  (-Action Upgrade or -Action Remove chooses without asking). Upgrade: the new system goes into the slot that is not
  in use (\live or \live-b on TC_DATA), the boot files and the menu are replaced, and the next start tries the new
  version; if it does not start twice, the PC goes back to the version before by itself. The vault, so the PC's
  approval, its saved Wi-Fi and its settings are kept. A TC_DATA smaller than 4096 MB is made 4096 MB first when C: can
  give the room and TC_DATA sits right after C: (P222): its files are copied to C:, TC_DATA is made again larger, and
  the files go back; a stop part-way is picked up by running the same command again. Otherwise it keeps its size and
  the script says so. Remove asks for REMOVE typed and runs uninstall-thinclient.ps1. Later versions arrive over the
  network by themselves (the update address in the signed settings), as on the sticks.
  A copy of the record is kept on the EFI partition (\EFI\thinclient-record\install.json), where the stick finds the
  setup to upgrade or remove it. A setup removed from the stick leaves Windows' record renamed
  install.json.removed-from-stick: this script, or uninstall-thinclient.ps1, then finishes in Windows (C: grown back,
  Fast startup as it was, the scheduled task removed) before anything else.
  A setup that stopped part-way (P296, owner 18 December 2026: its record's stage is not "done", or its record is
  damaged and the disk shows what it left) shows
      The thin client's setup on this PC stopped part-way. It has to be removed before it can be set up again.
      1. Remove (the PC starts Windows as before)   2. Cancel
  and nothing else: Remove runs uninstall-thinclient.ps1.
  A failure shows one of the agreed texts (P296), never PowerShell's error; the details go to
  C:\ProgramData\ThinClient\install-errors.log:
      before anything changed, or a setup that was undone:  It did not work. Nothing was changed.
      an upgrade:                                           The update did not finish. The thin client still starts its previous version.
      a removal (also finishing one started from the stick), or the undo of a setup:
                                                            The removal did not finish. Run it again to complete it.
  followed, where there is one, by the one next step: Run install.cmd again, or tell IT.

  The menu finds TC_DATA by the partition's own ID, never by its label: a thin-client stick plugged into the PC has a
  partition labelled TC_DATA too.

.PARAMETER PartitionMB
  Size of the thin client's partition, taken from the end of C: (default 4096 since P222, 1024 to 8192). Without it,
  a C: that cannot give 4096 MB but can give 2048 MB gives 2048 MB, and the script says so.
.PARAMETER Action
  On a PC already set up: Ask (default: the choice on screen), Upgrade or Remove.
.PARAMETER SumsSha256
  The SHA-256 of the bundle's SHA256SUMS, as published in the release record. When given, a bundle whose list differs
  is refused; without it the fingerprint is shown for the person to compare.
.PARAMETER WhatIf
  Show what would be done; change nothing.
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param([ValidateRange(1024, 8192)][int]$PartitionMB = 4096,
      [ValidatePattern('^[0-9a-fA-F]{64}$')][string]$SumsSha256,
      [ValidateSet('Ask', 'Upgrade', 'Remove')][string]$Action = 'Ask')
$partitionGiven = $PSBoundParameters.ContainsKey('PartitionMB')
$growToMB = 4096      # P222: an upgrade makes a smaller TC_DATA this large when C: can give the room
$floorMB = 2048       # a new setup on a C: that cannot give $PartitionMB gets this, when PartitionMB was not given
# Next to Windows the thin client runs one desk and nothing else (owner, 23 December 2026: "its either a lone_TC or a
# windows client (WC)"; "ok" to dropping desks next to Windows): this installer no longer asks for room for desks or
# for a build machine, and never shrinks C: for them. The room an earlier version took for them (the record's
# desks_offset and build_offset) stays as it is; Remove still deletes it, so C: grows back over it. The code as it was
# is kept at the tag archive/tc-next-to-windows-20261223.
# P305: the thin client's data was encrypted by Windows BitLocker (found when install.cmd runs on a PC with the thin client).
$lockedText = 'Windows BitLocker has locked the thin client''s data, so the thin client cannot start. This PC now starts Windows.'   # agreed, 20 December 2026
$lockedUpgradeText = 'The update cannot go on locked data. To use the thin client again: run install.cmd, choose 2 (Remove), then run install.cmd again.'   # agreed, 20 December 2026

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$stateDir = Join-Path $env:ProgramData 'ThinClient'
$state = Join-Path $stateDir 'install.json'
$espType = '{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}'
# P223: TC_DATA is systemd-boot's second partition (XBOOTLDR): its entries and the system's kernel are read there.
# Windows does not mount a partition of that type (no volume, no letter, nothing BitLocker can encrypt). Since P305 it
# has that type from the moment it is made and keeps it; tcdisk.cs formats it and it is written through its device.
$xbootldrType = '{bc13c2ff-59e6-4262-a352-b275fd6f7172}'
$basicType = '{ebd0a0a2-b9e5-4433-87c0-68b6b72699c7}'
$sdMark = '# thinclient-sdboot'
$taskName = 'ThinClientBootOrder'
$marker = '# thinclient-desktop'
function Say($text) { Write-Host "[thin client] $text" }
# P287 (17 December 2026): the installer keeps its own log (what it showed, install-log.txt) and a note of what it
# found on this PC (install-checks.txt: the PC's model and firmware, its disk controllers and their mode, the disks,
# Secure Boot, BitLocker), both in C:\ProgramData\ThinClient, so a setup that fails on one PC can be read afterwards,
# also from the thin client itself (the admin's look inside reads them read-only). Nothing new is shown on the screen.
$checks = Join-Path $stateDir 'install-checks.txt'
try {
  New-Item -ItemType Directory -Force $stateDir | Out-Null
  Start-Transcript -Path (Join-Path $stateDir 'install-log.txt') -Append | Out-Null
} catch { }
function Note($text) { try { Add-Content -Path $checks -Value "$((Get-Date).ToString('s')) $text" } catch { } }
# P296 (owner, 18 December 2026): a failure shows one agreed text, true for where the script was ($phase), and the one
# next step; what failed, where (the script's line) and at which stage of the record go to install-errors.log in the
# same folder, never to the screen. The trap catches every error that is not handled where it happens, so no
# PowerShell error text reaches the console; install.cmd shows the general text if PowerShell stops before this script
# runs (its errors go to that log too).
#   check    nothing has changed yet                    It did not work. Nothing was changed.
#   setup    the record is written; a failure is undone  the same once the undo finished; else the removal's text
#   upgrade  the version in use is kept until the end    The update did not finish. The thin client still starts its previous version.
#            (TC_DATA being made larger, the old one deleted: The update did not finish. Run install.cmd again, or tell IT.)
#   remove   uninstall-thinclient.ps1 runs               The removal did not finish. Run it again to complete it.
#                                                        (the general text when it stopped before it changed anything)
$errorsLog = Join-Path $stateDir 'install-errors.log'
$failText = 'It did not work. Nothing was changed.'
$updateFailText = 'The update did not finish. The thin client still starts its previous version.'
$removeFailText = 'The removal did not finish. Run it again to complete it.'
$hint = 'Run install.cmd again, or tell IT.'
$phase = 'check'
$undoFailed = $false
$global:ThinClientRemoveChanged = $false   # set by uninstall-thinclient.ps1 at its first change
function Log-Failure($err, $where) {
  try {
    New-Item -ItemType Directory -Force $stateDir | Out-Null
    $stage = try { [string](([IO.File]::ReadAllText($state)) | ConvertFrom-Json).stage } catch { 'no record' }
    $line = "$((Get-Date).ToString('s')) $where (record stage: $stage)"
    if ($err -is [Management.Automation.ErrorRecord]) {
      $line += ": $($err.Exception.Message)"
      if ($err.InvocationInfo) { $line += " | line $($err.InvocationInfo.ScriptLineNumber): $(([string]$err.InvocationInfo.Line).Trim())" }
      if ($err.ScriptStackTrace) { $line += " | $($err.ScriptStackTrace -replace '\r?\n', ' <- ')" }
    } elseif ($null -ne $err) { $line += ": $err" }
    Add-Content -Path $errorsLog -Value $line
  } catch { }
}
function Show-Failure {
  # A larger TC_DATA being made (P222) that stopped after the old one was deleted: the version before does not start
  # until install.cmd is run again, so it is not said (owner's text, 18 December 2026). Also when this run stopped
  # before its upgrade began (the checks): "Nothing was changed" would be false to the person.
  if ($phase -in @('check', 'upgrade')) {
    $stage = try { [string](([IO.File]::ReadAllText($state)) | ConvertFrom-Json).stage } catch { '' }
    if ($stage -in @('regrow-deleted', 'regrow-made')) { Say 'The update did not finish. Run install.cmd again, or tell IT.'; return }
  }
  switch ($phase) {
    'upgrade' { Say $updateFailText; Say $hint }
    'remove' { if ($global:ThinClientRemoveChanged) { Say $removeFailText } else { Say $failText; Say $hint } }
    default { if ($undoFailed) { Say $removeFailText } else { Say $failText; Say $hint } }
  }
}
trap {
  Log-Failure $_ "install-thinclient.ps1 failed ($phase)"
  Show-Failure
  try { Stop-Transcript | Out-Null } catch { }
  exit 2
}
function Note-Pc {
  try {
    $cs = Get-CimInstance Win32_ComputerSystem -ErrorAction SilentlyContinue
    $bios = Get-CimInstance Win32_BIOS -ErrorAction SilentlyContinue
    $board = Get-CimInstance Win32_BaseBoard -ErrorAction SilentlyContinue
    Note "pc: $($cs.Manufacturer) $($cs.Model) ($($cs.SystemFamily)); board $($board.Manufacturer) $($board.Product); firmware $($bios.SMBIOSBIOSVersion) $($bios.ReleaseDate); memory $([math]::Round($cs.TotalPhysicalMemory / 1MB)) MB"
    # The disk controllers: a RAID-class controller (PCI class 0104) is Intel RST in RAID or VMD mode, which the
    # thin client can see only through Linux's vmd driver (VMD), never when RST remaps an NVMe disk (P270).
    foreach ($c in Get-CimInstance Win32_SCSIController -ErrorAction SilentlyContinue) {
      $ids = (Get-CimInstance Win32_PnPEntity -Filter "DeviceID='$($c.PNPDeviceID -replace '\\', '\\')'" -ErrorAction SilentlyContinue).CompatibleID -join ' '
      $cc = if ($ids -match 'CC_([0-9A-F]{4,6})') { $Matches[1] } else { '?' }
      $dev = if ($c.PNPDeviceID -match 'VEN_([0-9A-F]{4})&DEV_([0-9A-F]{4})') { "$($Matches[1]):$($Matches[2])".ToLower() } else { '?' }
      Note "controller: $($c.Name) [$dev] class $cc driver $($c.DriverName)"
    }
    foreach ($c in Get-CimInstance Win32_IDEController -ErrorAction SilentlyContinue) {
      $dev = if ($c.PNPDeviceID -match 'VEN_([0-9A-F]{4})&DEV_([0-9A-F]{4})') { "$($Matches[1]):$($Matches[2])".ToLower() } else { '?' }
      Note "controller: $($c.Name) [$dev] (IDE/AHCI)"
    }
    foreach ($d in Get-Disk -ErrorAction SilentlyContinue) {
      Note "disk $($d.Number): $($d.FriendlyName), bus $($d.BusType), $($d.PartitionStyle), $([math]::Round($d.Size / 1GB)) GB, boot $($d.IsBoot), system $($d.IsSystem)"
    }
    $sb = try { Confirm-SecureBootUEFI } catch { 'not UEFI or not readable' }
    $bl = Get-BitLockerVolume -MountPoint 'C:' -ErrorAction SilentlyContinue
    Note "secure boot: $sb; bitlocker on C: $(if ($bl) { "$($bl.ProtectionStatus), $($bl.VolumeStatus)" } else { 'not readable' })"
  } catch { Note "pc: could not be read: $_" }
}
Note "---- install-thinclient.ps1 started (action $Action)"
Note-Pc

# ---- shared by the setup and the upgrade ----
# grub's state file (the same format grub writes): exactly 1024 bytes, "key=value" lines, padded with '#'.
function Read-GrubEnv($path) {
  $map = [ordered]@{}
  if ([IO.File]::Exists($path)) {
    foreach ($line in ([IO.File]::ReadAllText($path) -split "`n" | Select-Object -Skip 1)) {
      if ($line -match '^([A-Za-z_][A-Za-z0-9_]*)=(.*)$') { $map[$Matches[1]] = $Matches[2] }
    }
  }
  $map
}
function Write-GrubEnv($path, $map) {
  $text = "# GRUB Environment Block`n" + (($map.Keys | ForEach-Object { "$_=$($map[$_])`n" }) -join '')
  if ($text.Length -gt 1024) { throw 'The boot state is too large.' }
  [IO.File]::WriteAllBytes($path, [Text.Encoding]::ASCII.GetBytes($text.PadRight(1024, '#')))
}
# The FAT32 volume's ID, as Linux and grub name it (XXXX-XXXX).
# P305: read from the file system on TC_DATA's partition device (it has no drive letter to name it by).
function Get-DataUuid($dev) {
  $serial = (TcData-Volume $dev).Serial
  if ($serial -notmatch '^[0-9A-Fa-f]{8}$') { throw "Could not read the ID of the TC_DATA partition." }
  ($serial.Substring(0, 4) + '-' + $serial.Substring(4, 4)).ToUpper()
}
# The bundle's menu with this PC's partition ID written in; line ends kept as they are (grub reads LF).
function Write-Menu($dest, $uuid) {
  $text = [IO.File]::ReadAllText((Join-Path $here 'efi\grub.cfg'))
  if (-not $text.Contains('@DATA_UUID@')) { throw "The bundle's menu has no place for the partition's ID: an old bundle?" }
  [IO.File]::WriteAllText($dest, $text.Replace('@DATA_UUID@', $uuid), [Text.Encoding]::ASCII)
}
# A version name as plain text (P204, 10 December 2026). The installer before P195 kept Get-Content's whole answer
# in its record: the text plus the path it was read from (a network share's name). Read back, that was written into
# the boot settings as "@{value=...; PSPath=...}". Only the text is kept now; anything that is not a version name
# becomes ''.
function Plain-Version($v) {
  if ($null -eq $v) { return '' }
  if ($v -isnot [string] -and $v.PSObject.Properties['value']) { $v = $v.value }
  $v = ([string]$v).Trim()
  if ($v -match '^[0-9A-Za-z][0-9A-Za-z._-]{0,63}$') { return $v }
  return ''
}
# P223: one of systemd-boot's lines for this PC, from the bundle's (slot A, this version): the slot's folder, the
# version and the title; ASCII and LF, as systemd-boot reads them.
function Sd-Entry($slot, $uuid, $v, $title) {
  $t = [IO.File]::ReadAllText((Join-Path $here 'efi\entries\tc-z1-good-A.conf')).Replace('@DATA_UUID@', $uuid)
  if ($slot -eq 'B') {
    $t = $t.Replace(' /live/', ' /live-b/').Replace('live-media-path=/live ', 'live-media-path=/live-b ').Replace('tc_slot=A', 'tc_slot=B')
  }
  if ($v) { $t = $t -replace '(?m)^version .*$', "version $v" }
  if ($title) { $t = $t -replace '(?m)^title .*$', "title $title" }
  $t
}
# P313 follow-up (21 December 2026): the PC's own list is whole from the first start, before the thin client has ever
# run (until then the running thin client's sd_sync wrote the tool lines, about a minute after its first start, so the
# first starts showed only "Thin client" and "Windows"). The same in linux/install-thinclient.sh (sd_title, sd_tools).
# Sd-Title: the title of a thin-client line for the slot in $folder, "Thin client (v1.13)" (tcsdboot.shown_title) from
# the slot's short-version; '' (the bundle's own "Thin client") when it has none. sd_sync writes the number again from
# the signed list first (tcshort).
function Sd-Title($folder) {
  $p = "$folder\short-version"
  if (-not [IO.File]::Exists($p)) { return '' }
  $short = ([IO.File]::ReadAllText($p) -split "`n")[0].Trim()
  if ($short -cnotmatch '^v1\.[1-9][0-9]{0,4}( test)?$') { return '' }
  $base = ([IO.File]::ReadAllText((Join-Path $here 'efi\entries\tc-z1-good-A.conf')) -split "`n" |
           Where-Object { $_ -like 'title *' } | Select-Object -First 1).Substring(6).TrimEnd("`r")
  "$base ($short)"
}
# Write-SdTools: "Reset this thin client" (tc-m1-reset) and "Make a new stick" (tc-m0-makestick) from the bundle, for the
# good slot, as tcsdboot.desktop_entries writes them (tc_check=<slot>, no tc_slot), under the same names, so sd_sync
# later rewrites the same two files (no second copy). A bundle from before P313 has none.
function Write-SdTools($slot, $uuid, $folder) {
  foreach ($id in 'tc-m1-reset', 'tc-m0-makestick') {
    $src = Join-Path $here "efi\entries\$id.conf"
    if (-not [IO.File]::Exists($src)) { continue }
    $t = [IO.File]::ReadAllText($src).Replace('@DATA_UUID@', $uuid)
    if ($slot -eq 'B') {
      $t = $t.Replace(' /live/', ' /live-b/').Replace('live-media-path=/live ', 'live-media-path=/live-b ').Replace('tc_check=A', 'tc_check=B')
    }
    Write-Text "$folder\$id.conf" $t
  }
}
function Write-Text($path, $text) { [IO.File]::WriteAllText($path, $text.Replace("`r`n", "`n"), [Text.Encoding]::ASCII) }
# P249: systemd-boot's own lines are off (no "EFI Default Loader", no "Reboot Into Firmware Interface"), so Windows is
# our own line on the EFI partition (\loader\entries\tc-ow-windows.conf). A bundle from before P249 has none.
function Write-EspEntries($espRoot) {
  Get-ChildItem (Join-Path $here 'efi\esp-entries') -Filter 'tc-*.conf' -File -ErrorAction SilentlyContinue |
    ForEach-Object { Write-Text "$espRoot\loader\entries\$($_.Name)" ([IO.File]::ReadAllText($_.FullName)) }
}
# ---- partitions by place, never by number: begin (P296, 19 December 2026; the same in both scripts) ----
# A Windows 11 virtual PC (Recovery partition after C:, Setup's default) stopped with CRITICAL_PROCESS_DIED during a
# setup and never started again: TC_DATA, made between C: and Recovery, is 4th on the disk but Windows numbered it 5,
# and the change of its type, made by partition number, wrote over the Recovery partition's entry (two partitions with
# one ID; Windows lost C:). So a partition is never named by its number here: it is found by its place on the disk
# (its offset), checked (exactly one there, Windows' number names it alone, no two partitions share an ID), and the
# object itself is handed to Set-Partition, Add-/Remove-PartitionAccessPath and Remove-Partition. Every change is
# checked against the whole disk's layout before and after it: only that partition, only that change. Anything else
# stops the script (the agreed failure text; the details in the log).
# The Windows virtual PC's probes then showed Set-Partition -GptType itself writes the Recovery partition's ID into
# TC_DATA's entry on that layout, and that diskpart's "set id=... override" changes the type alone. So the type is
# changed by diskpart only (Set-PartType), at a partition number diskpart first confirms by the byte offset it reports
# for it; Set-Partition is used for the hidden and no-letter attributes only, each change checked as above.
# Details for the log: the uninstaller's Log, the installer's Note (install-checks.txt).
function Part-Note([string]$text) {
  if (Get-Command Log -CommandType Function -ErrorAction SilentlyContinue) { Log $text }
  elseif (Get-Command Note -CommandType Function -ErrorAction SilentlyContinue) { Note $text }
}
function Get-Layout([int]$disk) {
  @(Get-Partition -DiskNumber $disk | Sort-Object { [int64]$_.Offset } | ForEach-Object {
    [pscustomobject]@{ Number = [int]$_.PartitionNumber; Offset = [int64]$_.Offset; Size = [int64]$_.Size
                       Guid = [string]$_.Guid; Type = [string]$_.GptType; Hidden = [bool]$_.IsHidden
                       NoDefault = [bool]$_.NoDefaultDriveLetter; Letter = [string]$_.DriveLetter } })
}
function Layout-Text($layout) { ($layout | ForEach-Object { "#$($_.Number)@$($_.Offset)+$($_.Size) $($_.Guid) $($_.Type) h=$($_.Hidden) n=$($_.NoDefault) $($_.Letter)" }) -join '; ' }
function Find-Part([int]$disk, [int64]$offset) {
  $all = @(Get-Partition -DiskNumber $disk)
  $here = @($all | Where-Object { [int64]$_.Offset -eq $offset })
  if ($here.Count -ne 1) { throw "LAYOUT: $($here.Count) partitions at offset $offset on disk $disk, not one: not touched." }
  $p = $here[0]
  if (@($all | Where-Object { $_.PartitionNumber -eq $p.PartitionNumber }).Count -ne 1) {
    throw "LAYOUT: Windows' partition number $($p.PartitionNumber) names more than one partition on disk ${disk}: not touched."
  }
  $ids = @($all | ForEach-Object { [string]$_.Guid } | Where-Object { $_ })
  if (@($ids | Select-Object -Unique).Count -ne $ids.Count) { throw "LAYOUT: two partitions on disk $disk share one ID: not touched. $(Layout-Text (Get-Layout $disk))" }
  $p
}
# What changed on the disk between two layouts: '' when only the partition at $offset changed, and only in $change.
function Compare-Layout($before, $after, [int64]$offset, [hashtable]$change, [switch]$Removed) {
  $want = if ($Removed) { $before.Count - 1 } else { $before.Count }
  if ($after.Count -ne $want) { return "$($after.Count) partitions after, $want expected" }
  $ids = @($after | ForEach-Object { $_.Guid } | Where-Object { $_ })
  if (@($ids | Select-Object -Unique).Count -ne $ids.Count) { return 'two partitions share one ID' }
  foreach ($b in $before) {
    $a = @($after | Where-Object { $_.Offset -eq $b.Offset })
    if ($b.Offset -eq $offset -and $Removed) { if ($a.Count) { return 'the partition was not removed' }; continue }
    if ($a.Count -ne 1) { return "the partition at $($b.Offset) is gone or doubled" }
    $a = $a[0]
    foreach ($k in 'Size', 'Guid', 'Type', 'Hidden', 'NoDefault') {
      # The partition changed may differ in what was changed (Windows may report it a moment later); every other
      # partition, and everything else of this one, must be as it was.
      $from = @{ Type = 'GptType'; Hidden = 'IsHidden'; NoDefault = 'NoDefaultDriveLetter' }[$k]
      if ($b.Offset -eq $offset -and $from -and $change -and $change.ContainsKey($from)) { continue }
      if ([string]$a.$k -ne [string]$b.$k) { return "the partition at $($b.Offset): $k is '$($a.$k)', '$($b.$k)' before" }
    }
    if ($b.Letter -eq 'C' -and $a.Letter -ne 'C') { return 'C: moved' }
  }
  return ''
}
function Assert-Layout($before, $after, [int64]$offset, [hashtable]$change, [switch]$Removed) {
  $why = Compare-Layout $before $after $offset $change -Removed:$Removed
  if ($why) { throw "LAYOUT: the disk's partitions changed unexpectedly ($why). Before: $(Layout-Text $before). After: $(Layout-Text $after)" }
}
# A change to the partition at $offset (IsHidden, NoDefaultDriveLetter), checked as above. Never its type.
function Set-Part([int]$disk, [int64]$offset, [hashtable]$change) {
  if ($change.ContainsKey('GptType')) { throw 'A partition type is changed with Set-PartType only.' }
  $before = Get-Layout $disk
  $p = Find-Part $disk $offset
  $p | Set-Partition @change
  Assert-Layout $before (Get-Layout $disk) $offset $change
}
function Add-PartPath([int]$disk, [int64]$offset, [string]$path) {
  $before = Get-Layout $disk
  Find-Part $disk $offset | Add-PartitionAccessPath -AccessPath $path
  Assert-Layout $before (Get-Layout $disk) $offset @{}
}
# Every drive letter of the partition ("X:\"): a partition can have more than one (Windows' or a person's, and ours).
function Part-Letters($p) {
  $paths = @($p.AccessPaths | Where-Object { [string]$_ -match '^[A-Za-z]:\\$' } | ForEach-Object { [string]$_ })
  $dl = [string]$p.DriveLetter
  if ($dl -match '^[A-Za-z]$' -and $paths -notcontains "$($dl):\") { $paths += "$($dl):\" }
  $paths
}
function Remove-PartPath([int]$disk, [int64]$offset, [string]$path) {
  Find-Part $disk $offset | Remove-PartitionAccessPath -AccessPath $path
}
function Invoke-DiskPart([string[]]$lines) {
  $file = [IO.Path]::GetTempFileName()
  try {
    [IO.File]::WriteAllLines($file, $lines)
    $eap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { $out = @(& diskpart.exe /s $file 2>&1 | ForEach-Object { [string]$_ }) } finally { $ErrorActionPreference = $eap }
    $code = $LASTEXITCODE
  } finally { Remove-Item -LiteralPath $file -Force -ErrorAction SilentlyContinue }
  if ($code) { throw "diskpart ended with code $code ($($lines -join '; ')): $(($out | Select-Object -Last 4) -join ' ')" }
  $out
}
# The type of the partition at $offset, by diskpart: its number for the partition is taken only when its own
# "detail partition" reports that very byte offset (a plain number, in any language). Checked as above afterwards.
# diskpart's number for the partition at $offset: Windows' number, taken only when diskpart's own "detail partition"
# reports that very byte offset for it (a plain number, in any language).
function DiskPart-Number([int]$disk, [int64]$offset) {
  $n = [int](Find-Part $disk $offset).PartitionNumber
  $detail = Invoke-DiskPart @("select disk $disk", "select partition $n", 'detail partition')
  if (-not ($detail -match "(^|\D)$offset(\D|$)")) {
    throw "LAYOUT: diskpart's partition $n on disk $disk does not report offset $offset`: not touched. $(($detail | Select-Object -Last 12) -join ' | ')"
  }
  $n
}
function Set-PartType([int]$disk, [int64]$offset, [string]$type) {
  $before = Get-Layout $disk
  $n = DiskPart-Number $disk $offset
  # On the Windows 11 virtual PC "set id" kept every ID and the other partitions as they were, but cleared this
  # partition's no-default-letter attribute, and Set-Partition refuses a partition that is no longer a data partition.
  # So the same diskpart run puts back the attributes it had (bit 63 no default letter, bit 62 hidden; TC_DATA has no
  # other), and the check is strict again: only the type has changed.
  $was = @($before | Where-Object { $_.Offset -eq $offset })[0]
  $attr = [uint64]0
  if ($was.NoDefault) { $attr += [uint64]9223372036854775808 }
  if ($was.Hidden) { $attr += [uint64]4611686018427387904 }
  $done = Invoke-DiskPart @("select disk $disk", "select partition $n", "set id=$($type.Trim('{', '}')) override",
                            ('gpt attributes=0x{0:X16}' -f $attr), 'detail partition')
  try { Update-Disk -Number $disk -ErrorAction SilentlyContinue } catch { }
  # Windows reports hidden and no-letter as they really are for a data partition only (for any other type, such as
  # the EFI partition, MSR or XBOOTLDR, it derives them): so diskpart's own "Attrib: 0X..." is checked as well, and for
  # a type that is not a data partition the layout check leaves those two out for this partition.
  $raw = @($done | Select-String -Pattern '0[xX]([0-9A-Fa-f]{16})' | ForEach-Object { $_.Matches[0].Groups[1].Value })
  if (-not $raw.Count -or [Convert]::ToUInt64($raw[-1], 16) -ne $attr) {
    throw "LAYOUT: diskpart reports attributes $(if ($raw.Count) { $raw[-1] } else { 'none' }) for the partition at offset $offset, not $('{0:X16}' -f $attr)."
  }
  $change = @{ GptType = $type }
  if ($type -ne '{ebd0a0a2-b9e5-4433-87c0-68b6b72699c7}') { $change.IsHidden = $null; $change.NoDefaultDriveLetter = $null }
  Assert-Layout $before (Get-Layout $disk) $offset $change
  $now = [string](Find-Part $disk $offset).GptType
  if ($now -ne $type) { throw "LAYOUT: the partition at offset $offset has type $now after diskpart, not $type." }
}
# Deletes the partition at $offset, only when its size is $size; nothing else on the disk may change.
function Remove-Part([int]$disk, [int64]$offset, [int64]$size) {
  $before = Get-Layout $disk
  $p = Find-Part $disk $offset
  if ([int64]$p.Size -ne $size) { throw "LAYOUT: the partition at offset $offset is $($p.Size) bytes, not $size`: not removed." }
  # Its drive letters go first (one Windows or a person gave it: a removal stopped on a TC_DATA mounted as T:).
  foreach ($path in @(Part-Letters $p)) {
    try { Remove-PartPath $disk $offset $path }
    catch { Part-Note "the letter $path could not be taken from the partition at offset $offset ($($_.Exception.Message)); deleting it anyway" }
  }
  try { Find-Part $disk $offset | Remove-Partition -Confirm:$false }
  catch {
    # Windows may refuse to delete a volume BitLocker protects (a removal stopped there on a Windows 11 PC):
    # diskpart's "delete partition override" deletes it at the number it confirms by the offset (above).
    Part-Note "Remove-Partition refused the partition at offset $offset ($($_.Exception.Message)): deleting it with diskpart"
    $n = DiskPart-Number $disk $offset
    $out = Invoke-DiskPart @("select disk $disk", "select partition $n", 'delete partition override')
    Part-Note "diskpart delete partition override: $(($out | Select-Object -Last 2) -join ' ')"
  }
  try { Update-Disk -Number $disk -ErrorAction SilentlyContinue } catch { }
  Assert-Layout $before (Get-Layout $disk) $offset @{} -Removed
}
# ---- partitions by place, never by number: end ----
# P223: TC_DATA's type. Since P305 only ever to XBOOTLDR ($xbootldrType): a TC_DATA set up before P223 as a basic data
# partition becomes one once, at its upgrade.
function Set-TcDataType($r, $to) {
  $p = Get-Partition -DiskNumber $r.disk -ErrorAction SilentlyContinue | Where-Object { $_.Offset -eq [int64]$r.partition_offset }
  if ($p -and $p.GptType -ne $to) { Set-PartType $r.disk ([int64]$r.partition_offset) $to }
}
function Free-Letter { 68..90 | ForEach-Object { [char]$_ } | Where-Object { -not (Test-Path "$($_):\") } | Select-Object -Last 1 }
# P305 (owner, 20 December 2026: "you find the fix and include the fix in next build"): TC_DATA is never a volume
# Windows can encrypt. A Lenovo IdeaPad whose Windows encrypts every fixed drive encrypted TC_DATA with BitLocker after
# a setup; systemd-boot then found no lines and the PC no longer reached Windows by itself. BitLocker (device
# encryption, a policy, a person) works on volumes the mount manager knows, and only a basic data partition becomes one
# (Microsoft: PARTITION_INFORMATION_GPT); P296's hidden and no-letter attributes did not cover the minutes in which
# TC_DATA was a basic data partition with a drive letter for the copy (and again at every upgrade). So TC_DATA is made
# with systemd-boot's XBOOTLDR type from the start and keeps it: formatted by tcdisk.cs (FAT32 written raw; Windows'
# format refuses such a partition) and read and written through its partition device (\\?\GLOBALROOT\Device\HarddiskN\
# PartitionM), found by its place on the disk. It never gets a drive letter, a volume name, or a basic data type again
# (Mount-TcData, Hide-TcData and the type changes of P223 and P296 are gone from the installer).
if (-not ('TcDisk' -as [type])) { Add-Type -Path (Join-Path $here 'tcdisk.cs') }
# The partition device of TC_DATA at $offset on $disk ("\\?\GLOBALROOT\Device\Harddisk0\Partition5"), checked: one
# device at that place, systemd-boot's XBOOTLDR type. File commands on it take -LiteralPath (the path holds a "?").
function TcData-Path([int]$disk, [int64]$offset) {
  $dev = [TcDisk]::Find($disk, $offset)
  if (-not $dev) { throw "LAYOUT: no partition device at offset $offset on disk $disk`: not touched." }
  $type = ([TcDisk]::Info($dev) -split '\|')[2]
  if ($type -ne $xbootldrType) { throw "LAYOUT: the partition at offset $offset has type $type, not systemd-boot's XBOOTLDR: not touched." }
  $dev
}
# What Windows' FAT driver reads on it: Label, Serial (8 hex digits), FileSystem, Size, Free. BitLocker is named
# first: an encrypted TC_DATA has no file system Windows reads there.
function TcData-Volume([string]$dev) {
  if ([TcDisk]::BitLocker($dev)) { throw 'BITLOCKER: Windows BitLocker has encrypted the thin client''s data (its first sector reads -FVE-FS-).' }
  $f = [TcDisk]::Volume($dev) -split '\|'
  [pscustomobject]@{ Label = $f[0]; Serial = $f[1]; FileSystem = $f[2]; Size = [int64]$f[3]; Free = [int64]$f[4] }
}
# A new TC_DATA: an XBOOTLDR partition at $offset, $size bytes, nothing else on the disk changed, then FAT32 labelled
# TC_DATA (a random volume ID; the menu names it by that ID). Returns the partition.
function New-TcData([int]$disk, [int64]$offset, [int64]$size) {
  $layout = Get-Layout $disk
  $part = New-Partition -DiskNumber $disk -Offset $offset -Size $size -GptType $xbootldrType
  Assert-Layout $layout @(Get-Layout $disk | Where-Object { $_.Offset -ne [int64]$part.Offset }) 0 @{}
  $part
}
function Format-TcData($part) {
  $disk = [int]$part.DiskNumber; $at = [int64]$part.Offset
  $layout = Get-Layout $disk
  $dev = TcData-Path $disk $at
  $b = [byte[]]::new(4); [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
  [void][TcDisk]::FormatFat32($dev, $at, [int64](Find-Part $disk $at).Size, 'TC_DATA', [BitConverter]::ToUInt32($b, 0))
  Assert-Layout $layout (Get-Layout $disk) $at @{}
  if ((TcData-Volume $dev).Label -ne 'TC_DATA') { throw 'The new TC_DATA cannot be read back after the format.' }
  $dev
}
# Every file under $from copied to $to (folders made), Windows' own folders left out; each copy checked by its hash.
function Copy-Tree([string]$from, [string]$to, [string]$what) {
  $from = $from.TrimEnd('\')
  foreach ($f in @(Get-ChildItem -LiteralPath $from -Recurse -File -Force)) {
    $rel = $f.FullName.Substring($from.Length + 1)
    if ($rel -like 'System Volume Information\*' -or $rel -like '$RECYCLE.BIN\*') { continue }
    $dest = Join-Path $to $rel
    [void][IO.Directory]::CreateDirectory((Split-Path -Parent $dest))
    [IO.File]::Copy($f.FullName, $dest, $true)
    if ((Get-FileHash -LiteralPath $f.FullName).Hash -ne (Get-FileHash -LiteralPath $dest).Hash) { throw "The copy of $rel $what does not match." }
  }
}
# The start-order guard (boot-guard.ps1, P305): the scheduled task runs it as SYSTEM at every Windows start, every 15
# minutes and whenever BitLocker logs something. It puts the thin client first only while TC_DATA can be started from;
# otherwise Windows Boot Manager, and systemd-boot's Windows line on the EFI partition, so the PC always reaches Windows.
# Its files go to Program Files\ThinClient (only administrators can change them: it runs as SYSTEM).
$guardDir = Join-Path $env:ProgramFiles 'ThinClient'
function Install-Guard {
  New-Item -ItemType Directory -Force $guardDir | Out-Null
  foreach ($name in 'boot-guard.ps1', 'tcdisk.cs') { Copy-Item -Force (Join-Path $here $name) (Join-Path $guardDir $name) }
  $ps = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
  $script = Join-Path $guardDir 'boot-guard.ps1'
  $xml = @"
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Thin client: start order and its data partition (P305)</Description></RegistrationInfo>
  <Triggers>
    <BootTrigger><Enabled>true</Enabled></BootTrigger>
    <TimeTrigger><StartBoundary>2026-01-01T00:00:00</StartBoundary><Enabled>true</Enabled><Repetition><Interval>PT15M</Interval></Repetition></TimeTrigger>
    <EventTrigger><Enabled>true</Enabled><Subscription>&lt;QueryList&gt;&lt;Query Id="0"&gt;&lt;Select Path="Microsoft-Windows-BitLocker/BitLocker Management"&gt;*&lt;/Select&gt;&lt;/Query&gt;&lt;/QueryList&gt;</Subscription></EventTrigger>
  </Triggers>
  <Principals><Principal id="Author"><UserId>S-1-5-18</UserId><RunLevel>HighestAvailable</RunLevel></Principal></Principals>
  <Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><ExecutionTimeLimit>PT5M</ExecutionTimeLimit><StartWhenAvailable>true</StartWhenAvailable></Settings>
  <Actions Context="Author"><Exec><Command>$ps</Command><Arguments>-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$script"</Arguments></Exec></Actions>
</Task>
"@
  Register-ScheduledTask -TaskName $taskName -Xml $xml -Force | Out-Null
}
# What the guard finds right now ('ok', or 'problem: ...'), for the log; never stops the script.
function Guard-Check {
  try { [string](& (Join-Path $guardDir 'boot-guard.ps1') -Check) } catch { "not checked: $($_.Exception.Message)" }
}
# P305 follow-up: the guard put in place (or brought up to date) and run once now, so the start order is right before
# the next restart, also on a PC set up before P305 whose task still put the thin client first whatever it found.
# Never stops the script: a failure is logged.
function Run-Guard {
  try {
    Install-Guard
    & (Join-Path $guardDir 'boot-guard.ps1') | Out-Null
    Note "guard run: $(Guard-Check)"
  } catch { Note "the start-order guard could not be put in place or run: $($_.Exception.Message)" }
}
# Whether Windows encrypted TC_DATA (its first sector reads -FVE-FS-); $false when it cannot be told (logged).
function Test-TcEncrypted($r) {
  try {
    $dev = [TcDisk]::Find([int]$r.disk, [int64]$r.partition_offset)
    return [bool]($dev -and [TcDisk]::BitLocker($dev))
  } catch { Note "whether BitLocker encrypted TC_DATA could not be read: $($_.Exception.Message)"; return $false }
}
# The copy of the record on the EFI partition (P218, 11 December 2026), where the stick finds a setup made in Windows.
# $esp is the EFI partition's drive (mounted with mountvol). Only what the stick needs, as text.
function Save-EspRecord($esp, $r) {
  $copy = [ordered]@{ origin = 'windows'; stage = [string]$r.stage; version = [string]$r.version
                      partition_offset = [string]$r.partition_offset; partition_mb = [string]$r.partition_mb
                      data_uuid = [string]$r.data_uuid; installed = [string]$r.installed }
  New-Item -ItemType Directory -Force "$esp\EFI\thinclient-record" | Out-Null
  $copy | ConvertTo-Json | Set-Content -Encoding ASCII "$esp\EFI\thinclient-record\install.json.tmp"
  Move-Item -Force "$esp\EFI\thinclient-record\install.json.tmp" "$esp\EFI\thinclient-record\install.json"
}
# P222: an upgrade makes a TC_DATA smaller than $growToMB that large, when it sits right after C: and C: can give the
# room. Windows cannot move or grow a FAT32 partition, so: its files are copied to C: and checked (regrow-copied), TC_DATA
# is deleted (regrow-deleted), C: shrinks and TC_DATA is made again, larger, at the new end of C: (regrow-made), the
# files go back and are checked, and the menu names the new partition at once. Each stage is in the record: a stop
# part-way is picked up by running install.cmd again. The vault file is copied as it is, so the PC keeps its approval.
function Save-Upgrade($r) { $r | ConvertTo-Json | Set-Content $state }
# P287 (17 December 2026): a record read back from install.json holds only the fields its writer gave it (an older
# installer's, or the one the P271 clean-up writes, has no "version"), and assigning a field it lacks stops the script
# ("The property 'version' cannot be found on this object"). A field of a read record is always set with this.
function Set-Field($obj, $name, $value) { $obj | Add-Member -Force -NotePropertyName $name -NotePropertyValue $value }
function Grow-TcData($r) {
  $copy = Join-Path $stateDir 'regrow'
  $stage = [string]$r.stage
  if ($stage -notlike 'regrow-*') {
    $part = Get-Partition -DiskNumber $r.disk | Where-Object { $_.Offset -eq [int64]$r.partition_offset }
    if (-not $part) { throw 'The TC_DATA partition is not at the place the record names: not touched.' }
    $mb = [int64][math]::Floor($part.Size / 1MB)
    if ($mb -ge ($growToMB - 64)) { return }
    $c = Get-Partition -DriveLetter C
    $cEnd = [int64][math]::Ceiling(($c.Offset + $c.Size) / 1MB) * 1MB
    $delta = [int64]($growToMB - 1) * 1MB - [int64]$part.Size
    $delta = [int64][math]::Ceiling($delta / 1MB) * 1MB
    if ($c.DiskNumber -ne $part.DiskNumber -or $cEnd -ne $part.Offset) {
      Say "The thin client's data is $mb MB and keeps its size: it does not sit right after C:. It holds two versions of today's size."
      return
    }
    if (($c.Size - $delta) -lt (Get-PartitionSupportedSize -DriveLetter C).SizeMin) {
      Say "The thin client's data is $mb MB and keeps its size: C: cannot give $([math]::Round($delta / 1MB)) MB more. It holds two versions of today's size."
      return
    }
    $d = TcData-Path $r.disk ([int64]$part.Offset)   # P305: by its place, never mounted
    $vol = TcData-Volume $d
    if ($vol.Label -ne 'TC_DATA') { throw "The partition at the recorded place is '$($vol.Label)', not TC_DATA: not touched." }
    $used = $vol.Size - $vol.Free
    if ((Get-Volume -DriveLetter C).SizeRemaining -lt ($used + $delta + 1GB)) {
      Say "The thin client's data is $mb MB and keeps its size: C: has too little free space to hold its files for a moment."
      return
    }
    Say "Making the thin client's data $growToMB MB (now $mb MB): its files go to C: for a moment ($([math]::Round($used / 1MB)) MB)"
    if (Test-Path $copy) { Remove-Item -Recurse -Force $copy }
    New-Item -ItemType Directory -Force $copy | Out-Null
    Copy-Tree $d $copy 'on C: (TC_DATA is left as it was)'
    $r | Add-Member -Force regrow_offset ([string]([int64]$r.partition_offset - $delta))
    $r | Add-Member -Force stage 'regrow-copied'; Save-Upgrade $r
  }
  if ($r.stage -eq 'regrow-copied') {
    $part = Get-Partition -DiskNumber $r.disk | Where-Object { $_.Offset -eq [int64]$r.partition_offset }
    if ($part) {
      $label = try { (TcData-Volume (TcData-Path $r.disk ([int64]$part.Offset))).Label } catch { '' }
      if ($label -and $label -ne 'TC_DATA') { throw "The partition at the recorded place is '$label', not TC_DATA: not removed." }
      Remove-Part $r.disk ([int64]$part.Offset) ([int64]$part.Size)   # P296: by its place, nothing else touched
    }
    $r | Add-Member -Force stage 'regrow-deleted'; Save-Upgrade $r
  }
  if ($r.stage -eq 'regrow-deleted') {
    $newOffset = [int64]$r.regrow_offset
    $c = Get-Partition -DriveLetter C
    if (($c.Offset + $c.Size) -gt $newOffset) { Say "Shrinking C: for the larger thin client's data"; Resize-Partition -DriveLetter C -Size ($newOffset - $c.Offset) }
    $new = Get-Partition -DiskNumber $r.disk | Where-Object { $_.Offset -eq $newOffset }
    if (-not $new) { $new = New-TcData $r.disk $newOffset ([int64]($growToMB - 1) * 1MB) }   # P305: XBOOTLDR from the start
    $newOffset = [int64]$new.Offset
    $label = try { (TcData-Volume (TcData-Path $r.disk $newOffset)).Label } catch { '' }
    if ($label -ne 'TC_DATA') { [void](Format-TcData $new) }
    Set-Field $r partition_offset $newOffset
    $r | Add-Member -Force partition_size ([int64]$new.Size)
    $r | Add-Member -Force partition_mb $growToMB
    $r | Add-Member -Force stage 'regrow-made'; Save-Upgrade $r
  }
  if ($r.stage -eq 'regrow-made') {
    $part = Get-Partition -DiskNumber $r.disk | Where-Object { $_.Offset -eq [int64]$r.partition_offset }
    if (-not $part) { throw 'The new TC_DATA partition is not where the record names it: run install.cmd again.' }
    $d = TcData-Path $r.disk ([int64]$part.Offset)   # P305
    Say "Putting the files back on the thin client's data"
    Copy-Tree $copy $d 'on TC_DATA (run install.cmd again; the files stay on C: until it does)'
    $uuid = Get-DataUuid $d
    # The menu names the new partition at once, so the PC starts the thin client even if the rest stops.
    $esp = "$(Free-Letter):"
    & mountvol $esp /S
    try { Write-Menu "$esp\EFI\debian\grub.cfg" $uuid } finally { & mountvol $esp /D }
    $r | Add-Member -Force data_uuid $uuid
    Remove-Item -Recurse -Force $copy
    $r | Add-Member -Force stage 'done'; Save-Upgrade $r
    Say "The thin client's data is now $growToMB MB"
  }
}
# P296 follow-up (owner, 18 December 2026): the version this PC really starts, from TC_DATA's boot state (grubenv: the
# good slot and its version), not the record. A laptop was told "This PC already has version X: nothing to do" while
# it started the version before from slot A: X sat in slot B, downloaded, and its trial had fallen back. '' when it
# cannot be read (the record's version is used then). P305: read through TC_DATA's partition device, its type unchanged.
function Read-RunningVersion($r) {
  try {
    $p = Get-Partition -DiskNumber $r.disk -ErrorAction SilentlyContinue | Where-Object { $_.Offset -eq [int64]$r.partition_offset }
    if (-not $p) { return '' }
    if ($p.GptType -ne $xbootldrType) { Note "TC_DATA is not systemd-boot's XBOOTLDR ($($p.GptType)): its version is not read"; return '' }
    $boot = Read-GrubEnv "$(TcData-Path $r.disk ([int64]$r.partition_offset))\grubenv"   # P305: read where it is, never mounted
    $good = if ($boot['slot'] -eq 'B') { 'B' } else { 'A' }
    return (Plain-Version $boot["version_$($good.ToLower())"])
  } catch {
    if ("$_" -like 'LAYOUT:*') { throw }   # the disk did not look as expected: stop, never go on
    Note "the running version could not be read: $_"; return ''
  }
}
function Ask-Choice($prompt, $allowed) {
  $answer = (Read-Host $prompt).Trim()
  if ($allowed -contains $answer) { return $answer }
  return ''
}
# P296 (owner, 18 December 2026): the one screen for a setup that stopped part-way, whether its record names the stage
# it reached or is damaged (P271). Only Remove and Cancel: a part-way setup is never upgraded or set up over. $true when
# Remove was chosen (-Action Remove chooses it without asking; -Action Upgrade is refused, nothing changed).
function Ask-PartWay {
  Write-Host ''
  Say "The thin client's setup on this PC stopped part-way. It has to be removed before it can be set up again."
  $choice = $Action
  if ($choice -eq 'Ask') {
    Say '  1. Remove (the PC starts Windows as before)'
    Say '  2. Cancel'
    $choice = switch (Ask-Choice 'Type 1 or 2' @('1', '2')) { '1' { 'Remove' } default { 'Cancel' } }
  }
  if ($choice -eq 'Upgrade') { throw '-Action Upgrade: the setup on this PC stopped part-way; it can only be removed.' }
  if ($choice -eq 'Cancel') { Say 'Stopped. Nothing was changed.'; return $false }
  return $true
}
# uninstall-thinclient.ps1, run from here: its failure comes back to this script (-FromInstaller), which shows the text.
function Run-Uninstall { & (Join-Path $here 'uninstall-thinclient.ps1') -FromInstaller }

# ---- 1. checks (nothing changes yet) ----
# A setup removed from the stick: Windows finishes its part first (C: back, Fast startup, the task), then goes on.
if ((-not (Test-Path $state)) -and (Test-Path "$state.removed-from-stick")) {
  Say 'The thin client was removed from this PC with the stick: finishing that in Windows first'
  $phase = 'remove'
  Run-Uninstall
  $phase = 'check'
}
# The record, read safely (P271): $null when it is missing, empty, not JSON, or not one of our records (no disk).
function Read-Record($path) {
  try { $raw = [IO.File]::ReadAllText($path) } catch { return $null }
  if (-not $raw -or -not $raw.Trim()) { return $null }
  try { $r = $raw | ConvertFrom-Json } catch { return $null }
  if ($r -isnot [pscustomobject] -or -not $r.PSObject.Properties['disk']) { return $null }
  return $r
}
$upgrade = $null
$damaged = (Test-Path $state) -and -not (Read-Record $state)
if ($damaged) {
  # P271 (15 December 2026): an earlier try stopped and left its note empty or damaged ("ConvertFrom-Json : Invalid
  # JSON primitive" stopped this script). What it left is looked for on the disk. Nothing: the setup starts again.
  # Something: it is a setup that stopped part-way, and since P296 (owner, 18 December 2026) it gets the same one
  # screen as a record that names its stage, Remove or Cancel (P271's "Clean up and start again" is gone).
  $left = & (Join-Path $here 'uninstall-thinclient.ps1') -Survey -FromInstaller
  $found = @($left.found | Where-Object { $_ })
  if (-not $found.Count) {
    Write-Host ''
    Say 'An earlier setup stopped before it changed anything. Setting up the thin client again.'
    Move-Item -Force $state "$state.damaged"
  } else {
    Note "a setup that stopped part-way (damaged record) left: $($found -join ', ')"
    if (-not (Ask-PartWay)) { return }
    $phase = 'remove'
    Say 'Cleaning up what the earlier setup left (this can take a few minutes)'
    Run-Uninstall 6>$null | Out-Null   # its own lines go unseen here
    Say 'Done. What the earlier setup left is removed. The PC starts Windows as before.'
    return
  }
} elseif (Test-Path $state) {
  $upgrade = Read-Record $state
  Set-Field $upgrade version (Plain-Version $upgrade.version)
  $was = if ($upgrade.stage) { $upgrade.stage } else { 'done' }
  # P296 (owner, 18 December 2026): a setup that stopped part-way (any stage of the record but "done": started, shrunk,
  # partition, efi, entry, or one this script does not know) can only be removed. A PC whose setup stopped at
  # "partition" was offered Upgrade, which stopped with a PowerShell error. Only Remove and Cancel are offered now;
  # Remove runs uninstall-thinclient.ps1, which undoes what the record's stage reached. A larger TC_DATA being made
  # (regrow-*, P222) is an upgrade that stopped, not a setup: Upgrade picks it up, as before.
  if (([string]$was) -ne 'done' -and ([string]$was) -notlike 'regrow-*') {
    Note "a setup that stopped part-way (stage $was) was found"
    if (-not (Ask-PartWay)) { return }
    Note "removing the setup that stopped part-way (stage $was)"
    $phase = 'remove'
    Run-Uninstall
    return
  }
  $bundleVersion = Plain-Version (Get-Content (Join-Path $here 'version') -TotalCount 1)
  $running = ''
  if (([string]$was) -notlike 'regrow-*') {
    $running = Read-RunningVersion $upgrade
    if ($running -and $running -ne $upgrade.version) {
      Note "the record says version $($upgrade.version), the PC starts $running (TC_DATA's boot state): $running is used"
      Set-Field $upgrade version $running   # written back to the record when the upgrade finishes
    }
  }
  # P305 follow-up: a TC_DATA that Windows encrypted (the laptop of 20 December 2026; set up before P305) cannot start
  # and cannot be updated. The guard goes in and runs at once (Windows first in the start order), and the person is
  # told before the choice; Remove still works (the uninstaller deletes an encrypted TC_DATA without a wipe, P296).
  $locked = (([string]$was) -notlike 'regrow-*') -and (Test-TcEncrypted $upgrade)
  if ($locked) {
    Log-Failure 'Windows BitLocker has encrypted TC_DATA (its first sector reads -FVE-FS-): the guard puts Windows first' 'install-thinclient.ps1 found'
    Run-Guard
  }
  Write-Host ''
  Say 'The thin client is already on this PC.'
  if ($locked) { Say $lockedText }
  Say "  Installed: $(if ($upgrade.version) { $upgrade.version } else { 'unknown' }) $([char]0x00B7) This bundle: $bundleVersion"
  $regrowing = ([string]$was) -like 'regrow-*'
  if ($regrowing) { Say "  The thin client's data was being made larger when it stopped: Upgrade picks that up." }
  $choice = $Action
  if ($choice -eq 'Ask') {
    Say '  1. Upgrade (keeps the PC''s approval and its saved Wi-Fi)'
    Say '  2. Remove (the PC starts Windows as before)'
    Say '  3. Cancel'
    $choice = switch (Ask-Choice 'Type 1, 2 or 3' @('1', '2', '3')) { '1' { 'Upgrade' } '2' { 'Remove' } default { 'Cancel' } }
    if ($choice -eq 'Remove' -and (Read-Host 'Type REMOVE (capital letters) to go ahead, or press Enter to stop') -cne 'REMOVE') { $choice = 'Cancel' }
  }
  if ($choice -eq 'Cancel') { Say 'Stopped. Nothing was changed.'; return }
  if ($choice -eq 'Remove') { $phase = 'remove'; Run-Uninstall; return }
  if ($locked) { Say $lockedUpgradeText; return }   # P305 follow-up: Upgrade on locked data changes nothing more
  if (-not $upgrade.partition_offset) { throw "The record ($state) does not say where TC_DATA is: run uninstall-thinclient.ps1 first, then this again." }
} elseif ($Action -ne 'Ask' -and -not $damaged) {
  throw "-Action ${Action}: the thin client is not set up on this PC ($state is missing)."
}
$uefi = $true
try { $secureBoot = Confirm-SecureBootUEFI } catch [System.PlatformNotSupportedException] { $uefi = $false } catch { $secureBoot = $false }
if (-not $uefi) { throw 'This PC starts in legacy BIOS mode: the thin client needs UEFI. Use a stick, or switch the PC to UEFI first.' }
Say ("Secure Boot is " + $(if ($secureBoot) { 'on (the signed shim is used)' } else { 'off' }))

# SHA256SUMS sits beside the files it checks: alone it catches a damaged copy, not a changed one. Its own fingerprint
# is published in the release record and compared through another channel (docs/sop/thin-client-image.md).
$sums = (Get-FileHash -Algorithm SHA256 (Join-Path $here 'SHA256SUMS')).Hash.ToLower()
if ($SumsSha256) {
  if ($sums -ne $SumsSha256.ToLower()) { throw "SHA256SUMS is not the published one ($sums): the bundle was changed. Not installed." }
  Say 'SHA256SUMS matches the published fingerprint'
} else {
  Say "SHA-256 of SHA256SUMS: $sums. Compare it with the release record, or run again with -SumsSha256 <fingerprint>."
}
Say 'Checking the bundle against SHA256SUMS'
foreach ($line in Get-Content (Join-Path $here 'SHA256SUMS')) {
  if (-not $line.Trim()) { continue }
  $hash, $rel = $line -split '\s+', 2
  $file = Join-Path $here ($rel.Trim() -replace '/', '\')
  if (-not (Test-Path $file)) { throw "Missing from the bundle: $rel" }
  if ((Get-FileHash -Algorithm SHA256 $file).Hash.ToLower() -ne $hash.ToLower()) { throw "Damaged file in the bundle: $rel" }
}
$system = (Get-ChildItem (Join-Path $here 'live') | Measure-Object -Sum Length).Sum
$version = Plain-Version (Get-Content (Join-Path $here 'version') -TotalCount 1)
if (-not $version) { throw "The bundle's version file does not hold a version name: not installed." }
# The name of the PC's boot entry (P206, 10 December 2026: brand_name in the build profile; a bundle without it: ours).
# Since 15 December 2026 always "Thin Client" (owner: "its not <company> until its enrolled"), whatever the bundle's
# boot-name says; an upgrade renames an existing entry to it (below).
$bootName = 'Thin Client'

if ($upgrade) {
  # ---- the upgrade: the new system into the idle slot, new boot files and menu, then a trial at the next start ----
  if ($upgrade.version -eq $version -and -not $regrowing) {
    if ($running -and $running -eq $version) { $upgrade | ConvertTo-Json | Set-Content $state }   # the record matches what starts
    Run-Guard   # P305 follow-up: a PC brought to this version by the thin client's own update gets the guard too
    Say "This PC already has version ${version}: nothing to do."
    return
  }
  if (-not $regrowing) {
    $part = Get-Partition -DiskNumber $upgrade.disk | Where-Object { $_.Offset -eq [int64]$upgrade.partition_offset }
    if (-not $part) { throw 'The TC_DATA partition is not at the place the record names: not touched.' }
  }
  if (-not $PSCmdlet.ShouldProcess('this PC', "upgrade the thin client from $($upgrade.version) to $version")) { return }
  $phase = 'upgrade'   # P296: from here a failure says the update did not finish
  Run-Guard   # P305 follow-up: the guard first, so a step below that stops still leaves the start order guarded
  $bl = Get-BitLockerVolume -MountPoint 'C:' -ErrorAction SilentlyContinue
  if ($bl -and $bl.ProtectionStatus -eq 'On') {
    Say 'BitLocker is on: suspending it for the next restart only (it resumes by itself)'
    Suspend-BitLocker -MountPoint 'C:' -RebootCount 1 | Out-Null
  }
  # P305: TC_DATA stays systemd-boot's XBOOTLDR (one set up before P223 as a basic data partition becomes one first,
  # once), and is read and written through its partition device, never mounted. One that Windows encrypted is not
  # touched: the update stops with its text, and the start-order guard keeps the PC starting Windows.
  Set-TcDataType $upgrade $xbootldrType
  Grow-TcData $upgrade
  $part = Get-Partition -DiskNumber $upgrade.disk | Where-Object { $_.Offset -eq [int64]$upgrade.partition_offset }
  if (-not $part) { throw 'The TC_DATA partition is not at the place the record names: not touched.' }
  $d = TcData-Path $upgrade.disk ([int64]$part.Offset)
  $vol = TcData-Volume $d
  $label = $vol.Label
  if ($label -ne 'TC_DATA') { throw "The partition at the recorded place is '$label', not TC_DATA: not touched." }
  $uuid = Get-DataUuid $d
  $envPath = "$d\grubenv"
  $boot = Read-GrubEnv $envPath
  $good = if ($boot['slot'] -eq 'B') { 'B' } else { 'A' }
  if ($boot["version_$($good.ToLower())"] -eq $version) { Say "This PC already runs version ${version}: nothing to do."; return }
  $idle = if ($good -eq 'A') { 'B' } else { 'A' }
  $dir = if ($idle -eq 'A') { 'live' } else { 'live-b' }
  $inIdle = 0
  if (Test-Path -LiteralPath "$d\$dir") { $inIdle = (Get-ChildItem -LiteralPath "$d\$dir" -File | Measure-Object -Sum Length).Sum }
  $free = $vol.Free + $inIdle
  if ($free -lt $system * 1.05) {
    throw "TC_DATA has no room for a second version ($([math]::Round($free / 1MB)) MB free, $([math]::Round($system / 1MB)) MB needed). Run uninstall-thinclient.ps1, then this again with a larger -PartitionMB."
  }
  Say "Copying version $version into slot $idle; the version in use ($($upgrade.version), slot $good) stays as the way back"
  if (Test-Path -LiteralPath "$d\$dir") { Remove-Item -LiteralPath "$d\$dir" -Recurse -Force }
  [void][IO.Directory]::CreateDirectory("$d\$dir")
  foreach ($f in Get-ChildItem (Join-Path $here 'live') -File) { [IO.File]::Copy($f.FullName, "$d\$dir\$($f.Name)", $true) }
  # P221: a release stick's bundle carries the signed list and the release-stick mark in live\ (copied above); the mark
  # also goes on TC_DATA itself, so a slot whose list is missing is refused at the start, not started unverified.
  if (Test-Path (Join-Path $here 'live\release-stick')) { Copy-Item (Join-Path $here 'live\release-stick') -Destination "$d\release-stick" -Force }
  Set-Content -LiteralPath "$d\$dir\version" -Value $version
  foreach ($name in 'vmlinuz', 'initrd.img', 'filesystem.squashfs') {
    if ((Get-FileHash -LiteralPath "$d\$dir\$name").Hash -ne (Get-FileHash (Join-Path $here "live\$name")).Hash) { throw "The copy of $name on TC_DATA does not match the bundle." }
  }
  # A PC set up before the slots: its system is in \live (slot A) and its menu found TC_DATA by the label.
  if (-not $boot['slot']) { $boot['slot'] = 'A'; $boot['version_a'] = $upgrade.version }

  $esp = "$(Free-Letter):"
  & mountvol $esp /S
  try {
    if ((Test-Path "$esp\EFI\debian\grub.cfg") -and -not ((Get-Content "$esp\EFI\debian\grub.cfg" -TotalCount 1) -like "$marker*")) {
      throw 'The EFI partition has a Debian boot menu that is not ours: not touched.'
    }
    if ((Test-Path "$esp\loader\loader.conf") -and -not ((Get-Content "$esp\loader\loader.conf" -TotalCount 1) -like "$sdMark*")) {
      throw 'The EFI partition has systemd-boot settings that are not ours (\loader\loader.conf): not touched.'
    }
    # P223: systemd-boot's menu before systemd-boot goes in. A PC that started GRUB until now keeps it as one more
    # line (the way back) until systemd-boot has started it once; its first start through systemd-boot is a trial.
    $moving = -not ([Text.Encoding]::ASCII.GetString([IO.File]::ReadAllBytes("$esp\EFI\thinclient\grubx64.efi")).Contains('.sdmagic'))
    Say 'Writing systemd-boot''s menu (its settings on the EFI partition, its lines on the thin client''s data)'
    [void][IO.Directory]::CreateDirectory("$d\loader\entries")
    New-Item -ItemType Directory -Force "$esp\loader\entries" | Out-Null
    Get-ChildItem -LiteralPath "$d\loader\entries" -Filter 'tc-*.conf' -File | ForEach-Object { Remove-Item -LiteralPath $_.FullName -Force }
    $goodName = if ($moving) { "tc-z1-good-$good+2-0.conf" } else { "tc-z1-good-$good.conf" }
    $goodDir = if ($good -eq 'A') { 'live' } else { 'live-b' }
    Write-Text "$d\loader\entries\$goodName" (Sd-Entry $good $uuid $boot["version_$($good.ToLower())"] (Sd-Title "$d\$goodDir"))
    Write-Text "$d\loader\entries\tc-z2-trial-$idle+2-0.conf" (Sd-Entry $idle $uuid $version (Sd-Title (Join-Path $here 'live')))   # P296: the same words
    Write-SdTools $good $uuid "$d\loader\entries"   # P313 follow-up: the tools start the good slot, as sd_sync's
    Write-Text "$esp\loader\loader.conf" ([IO.File]::ReadAllText((Join-Path $here 'efi\loader.conf')))
    Write-EspEntries "$esp"   # P249
    if ($moving) {
      New-Item -ItemType Directory -Force "$esp\EFI\thinclient\grub" | Out-Null
      Copy-Item "$esp\EFI\thinclient\grubx64.efi" "$esp\EFI\thinclient\grub\grubx64.efi" -Force
      Write-Text "$esp\loader\entries\tc-z0-grub.conf" (((Sd-Entry 'A' $uuid '' '') -replace '\n(version|linux|initrd|options) [^\n]*', '').TrimEnd("`n") + "`nefi /EFI/thinclient/grub/grubx64.efi`n")   # P296: the same words
      $boot['sdboot'] = 'trial'
    }
    Say 'Replacing the boot files and the menu on the EFI partition'
    Copy-Item (Join-Path $here 'efi\shimx64.efi'), (Join-Path $here 'efi\mmx64.efi'), (Join-Path $here 'efi\grubx64.efi') "$esp\EFI\thinclient\" -Force
    Write-Menu "$esp\EFI\debian\grub.cfg" $uuid
    $upgrade | Add-Member -Force data_uuid $uuid
    $upgrade | Add-Member -Force version $version
    Save-EspRecord $esp $upgrade
  } finally {
    & mountvol $esp /D
  }
  # Last: the trial. Until this is written, the PC starts the version it had.
  $boot['trial'] = $idle; $boot['tries'] = '2'; $boot["version_$($idle.ToLower())"] = $version
  Write-GrubEnv $envPath $boot
  if ($upgrade.entry) {
    & bcdedit /set $upgrade.entry description $bootName | Out-Null   # an entry made before P206 is renamed
    & bcdedit /set '{fwbootmgr}' displayorder $upgrade.entry /addfirst | Out-Null
  }
  Install-Guard   # P305: the start-order task runs the guard (in place since the start of the upgrade; brought up to date)
  $power = 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power'
  if ($null -eq $upgrade.hiberboot_before) {
    $before = (Get-ItemProperty -Path $power -Name HiberbootEnabled -ErrorAction SilentlyContinue).HiberbootEnabled
    $upgrade | Add-Member -Force hiberboot_before $(if ($null -eq $before) { 'unset' } else { [int]$before })
    if ($before -ne 0) { Say 'Turning off Fast startup'; Set-ItemProperty -Path $power -Name HiberbootEnabled -Value 0 -Type DWord }
  }
  $upgrade | Add-Member -Force upgraded_from $upgrade.version
  $upgrade | Add-Member -Force upgraded (Get-Date).ToString('s')
  $upgrade | Add-Member -Force data_uuid $uuid
  Set-Field $upgrade version $version
  $upgrade | ConvertTo-Json | Set-Content $state
  Note "upgrade done: version $version; guard: $(Guard-Check)"
  Say "Done. Restart the PC: it starts version $version. If it does not start twice, it goes back to the version before by itself."
  Say 'No new approval is needed: the PC keeps its vault.'
  return
}

$need = $system + 160MB
if ($need -gt ($PartitionMB * 1MB)) { throw "The partition is too small for this system: use -PartitionMB $([math]::Ceiling($need / 1MB) + 64)" }
if (($system * 2.1 + 100MB) -gt ($PartitionMB * 1MB)) {
  Say "Note: $PartitionMB MB holds one version only, so updates over the network will be skipped. Use -PartitionMB $([math]::Ceiling(($system * 2.1 + 100MB) / 1MB)) or more for updates."
}

$c = Get-Partition -DriveLetter C
$disk = Get-Disk -Number $c.DiskNumber
if ($disk.PartitionStyle -ne 'GPT') { throw 'The system disk is not GPT: not supported.' }
$supported = Get-PartitionSupportedSize -DriveLetter C
$newSize = $c.Size - [int64]$PartitionMB * 1MB
if (($newSize -lt $supported.SizeMin) -and -not $partitionGiven -and (($c.Size - [int64]$floorMB * 1MB) -ge $supported.SizeMin) -and (($system + 160MB) -le ($floorMB * 1MB))) {
  Say "Note: C: cannot give $PartitionMB MB, so the thin client's data gets $floorMB MB. That holds two versions of today's size; a later, larger version may need more room (free some space on C:, then run install.cmd again: an upgrade makes it $growToMB MB)."
  $PartitionMB = $floorMB
  $newSize = $c.Size - [int64]$PartitionMB * 1MB
}
if ($newSize -lt $supported.SizeMin) {
  throw "C: cannot give up $PartitionMB MB (Windows can shrink it to $([math]::Round($supported.SizeMin / 1GB, 1)) GB at most). Free some space, or run Disk Cleanup, then try again."
}
$esp = Get-Partition -DiskNumber $c.DiskNumber | Where-Object { $_.GptType -eq $espType } | Select-Object -First 1
if (-not $esp) { throw 'No EFI system partition on the system disk.' }

$letter = Free-Letter
& mountvol "$($letter):" /S
try {
  $cfg = "$($letter):\EFI\debian\grub.cfg"
  if ((Test-Path $cfg) -and -not ((Get-Content $cfg -TotalCount 1) -like "$marker*")) {
    throw 'The EFI partition already has a Debian boot menu (another Linux on this PC): not touched. Use a stick instead.'
  }
  $free = (Get-CimInstance Win32_Volume -Filter "DriveLetter='$($letter):'" -ErrorAction SilentlyContinue).FreeSpace
  if ($free -and $free -lt 20MB) { throw 'The EFI partition has less than 20 MB free.' }
} finally {
  & mountvol "$($letter):" /D
}

if (-not $PSCmdlet.ShouldProcess('this PC', 'set up the thin client')) { return }

# ---- 2. BitLocker: suspended for the next restart only ----

$bl = Get-BitLockerVolume -MountPoint 'C:' -ErrorAction SilentlyContinue
if ($bl -and $bl.ProtectionStatus -eq 'On') {
  Say 'BitLocker is on: suspending it for the next restart only (it resumes by itself)'
  Suspend-BitLocker -MountPoint 'C:' -RebootCount 1 | Out-Null
}

# ---- the record, written before anything changes on the disk, so a failure part-way can always be undone ----
# stage: started (nothing on the disk yet) -> shrunk (C: is smaller) -> partition -> efi -> entry -> done.
New-Item -ItemType Directory -Force $stateDir | Out-Null
$rec = [ordered]@{ stage = 'started'; disk = $c.DiskNumber; c_size_before = $c.Size; partition_mb = $PartitionMB
                   installed = (Get-Date).ToString('s'); version = $version }
function Save-Record { $rec | ConvertTo-Json | Set-Content $state }
Save-Record
$phase = 'setup'   # P296: from here a failure is undone (below), then the trap shows the text

try {
  # ---- Fast startup off: Windows otherwise hibernates its drivers at shutdown and the Wi-Fi card stays unusable ----
  $power = 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power'
  $before = (Get-ItemProperty -Path $power -Name HiberbootEnabled -ErrorAction SilentlyContinue).HiberbootEnabled
  $rec.hiberboot_before = $(if ($null -eq $before) { 'unset' } else { [int]$before }); Save-Record
  if ($before -ne 0) {
    Say 'Turning off Fast startup (Windows starts a few seconds slower; the Wi-Fi card works in the thin client)'
    Set-ItemProperty -Path $power -Name HiberbootEnabled -Value 0 -Type DWord
  }

  # ---- 3. the thin client's partition ----
  Say "Shrinking C: by $PartitionMB MB"
  Resize-Partition -DriveLetter C -Size $newSize
  $rec.stage = 'shrunk'; Save-Record
  $c = Get-Partition -DriveLetter C
  $offset = [int64][math]::Ceiling(($c.Offset + $c.Size) / 1MB) * 1MB
  # P305: TC_DATA is systemd-boot's XBOOTLDR partition from the moment it is made, so Windows never has a volume, a
  # drive letter or anything BitLocker could encrypt there; tcdisk.cs formats it and the files go in through its
  # partition device. P296 (19 December 2026): from here TC_DATA is found by its place on the disk only, never by
  # Windows' partition number (see "partitions by place"), and the disk's other partitions (EFI, MSR, C:, Recovery)
  # are checked unchanged after every step.
  $layout = Get-Layout $c.DiskNumber
  $part = New-Partition -DiskNumber $c.DiskNumber -Offset $offset -Size ([int64]($PartitionMB - 1) * 1MB) -GptType $xbootldrType
  $rec.partition_offset = $part.Offset; $rec.partition_size = $part.Size; $rec.stage = 'partition'
  Save-Record
  $tcAt = [int64]$part.Offset
  Assert-Layout $layout @(Get-Layout $c.DiskNumber | Where-Object { $_.Offset -ne $tcAt }) 0 @{}
  $d = Format-TcData $part
  Say "Copying the system files to the thin client's data"
  [void][IO.Directory]::CreateDirectory("$d\live")
  foreach ($f in Get-ChildItem (Join-Path $here 'live') -File) { [IO.File]::Copy($f.FullName, "$d\live\$($f.Name)", $true) }
  if (Test-Path (Join-Path $here 'live\release-stick')) { Copy-Item (Join-Path $here 'live\release-stick') -Destination "$d\release-stick" -Force }   # P221
  Copy-Item (Join-Path $here 'version') -Destination "$d\version"
  Set-Content -LiteralPath "$d\live\version" -Value $version
  foreach ($name in @(Get-ChildItem (Join-Path $here 'live') -File | ForEach-Object Name)) {
    if ((Get-FileHash -LiteralPath "$d\live\$name").Hash -ne (Get-FileHash (Join-Path $here "live\$name")).Hash) { throw "The copy of $name on TC_DATA does not match the bundle." }
  }
  # The partition's own ID, for the menu (never the label: a stick plugged in has a TC_DATA too), and the boot state
  # the menu and the updates keep: slot A is \live.
  $uuid = Get-DataUuid $d
  $rec.data_uuid = $uuid; Save-Record
  Write-GrubEnv "$d\grubenv" ([ordered]@{ slot = 'A'; trial = ''; tries = '0'; version_a = $version; version_b = ''; sdboot = 'on' })
  # P223: systemd-boot's line for the thin client, on TC_DATA (systemd-boot's XBOOTLDR partition)
  [void][IO.Directory]::CreateDirectory("$d\loader\entries")
  Write-Text "$d\loader\entries\tc-z1-good-A.conf" (Sd-Entry 'A' $uuid $version (Sd-Title (Join-Path $here 'live')))
  Write-SdTools 'A' $uuid "$d\loader\entries"   # P313 follow-up: the whole list from the first start
  # The vault file: zeros here; the thin client makes it an encrypted vault at its first start, bound to this PC.
  & fsutil file createnew "$d\vault.img" 67108864 | Out-Null
  if ($LASTEXITCODE) { throw 'Could not make the vault file on the TC_DATA partition.' }
  Set-Content -LiteralPath "$d\wifi-name" -Value '' -NoNewline

  # ---- 4. boot files on the EFI partition ----
  $letter = Free-Letter
  & mountvol "$($letter):" /S
  try {
    $e = "$($letter):"
    if ((Test-Path "$e\EFI\debian\grub.cfg") -and -not ((Get-Content "$e\EFI\debian\grub.cfg" -TotalCount 1) -like "$marker*")) {
      throw 'The EFI partition already has a Debian boot menu (another Linux on this PC): not touched. Use a stick instead.'
    }
    $rec.stage = 'efi'; Save-Record
    if ((Test-Path "$e\loader\loader.conf") -and -not ((Get-Content "$e\loader\loader.conf" -TotalCount 1) -like "$sdMark*")) {
      throw 'The EFI partition already has systemd-boot settings (\loader\loader.conf): not touched. Use a stick instead.'
    }
    New-Item -ItemType Directory -Force "$e\EFI\thinclient", "$e\EFI\debian", "$e\loader\entries" | Out-Null
    Write-Text "$e\loader\loader.conf" ([IO.File]::ReadAllText((Join-Path $here 'efi\loader.conf')))   # P223
    Write-EspEntries "$e"   # P249
    Copy-Item (Join-Path $here 'efi\shimx64.efi'), (Join-Path $here 'efi\mmx64.efi'), (Join-Path $here 'efi\grubx64.efi') "$e\EFI\thinclient\"
    Write-Menu "$e\EFI\debian\grub.cfg" $uuid
    Save-EspRecord $e ([pscustomobject]@{ stage = 'done'; version = $version; partition_offset = $rec.partition_offset
                                          partition_mb = $PartitionMB; data_uuid = $uuid; installed = $rec.installed })
  } finally {
    & mountvol "$($letter):" /D
  }

  # ---- 5. the firmware boot entry, first in the order ----
  $copy = & bcdedit /copy '{bootmgr}' /d $bootName
  $guid = [regex]::Match(($copy -join ' '), '\{[0-9a-fA-F-]{36}\}').Value
  if (-not $guid) { throw "bcdedit did not return a new entry: $copy" }
  $rec.entry = $guid; $rec.stage = 'entry'; Save-Record
  & bcdedit /set $guid path '\EFI\thinclient\shimx64.efi' | Out-Null
  if ($LASTEXITCODE) { throw 'bcdedit could not point the new entry at the boot files.' }
  & bcdedit /set '{fwbootmgr}' displayorder $guid /addfirst | Out-Null
  if ($LASTEXITCODE) { throw 'bcdedit could not put the thin client first in the boot order.' }
  # P305: the task runs the start-order guard (boot-guard.ps1) instead of a plain bcdedit line: the thin client first
  # only while TC_DATA can be started from, Windows first otherwise.
  Install-Guard

  $rec.stage = 'done'; Save-Record
  Note "setup done: version $version, TC_DATA $uuid, boot entry $guid; guard: $(Guard-Check)"
} catch {
  $failure = $_
  Note "setup failed at stage $($rec.stage): $failure"
  # P296: the details go to install-errors.log, the undo's own lines too; the screen shows only the one failure text
  # (the trap): "It did not work. Nothing was changed." once the undo has put the PC back as it was, else the
  # removal's text (running install.cmd again offers Remove for the setup that stopped part-way).
  Log-Failure $failure "setup failed at stage $($rec.stage); undoing it with uninstall-thinclient.ps1"
  try {
    Run-Uninstall *>&1 | ForEach-Object {
      try { Add-Content -Path $errorsLog -Value "$((Get-Date).ToString('s'))   undo: $_" } catch { }
    }
  } catch {
    Log-Failure $_ 'the undo did not finish'
    $undoFailed = $true
  }
  throw $failure
}
Say "Done. Restart the PC: it starts the thin client after a few seconds (choose Windows in the menu to start Windows)."
Say 'At the first start the screen shows a code: give it to the administrator, who approves the PC.'
