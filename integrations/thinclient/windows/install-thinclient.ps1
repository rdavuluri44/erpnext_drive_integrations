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
  3. Shrinks C: by -PartitionMB (default 2048) and makes one FAT32 partition, label TC_DATA, without a drive letter.
     It holds the system files and the node's vault file. Nothing on C: is touched.
  4. Copies Debian's Microsoft-signed shim and signed grub to the EFI partition (\EFI\thinclient, the menu in
     \EFI\debian\grub.cfg), so Secure Boot stays on.
  5. Adds a firmware boot entry and puts it first, named by the bundle's boot-name (the profile's brand_name, P206). The
     menu shows that name, "Windows" and any other system it finds at each start (P218); the thin client starts after
     a few seconds. A scheduled task puts the entry first again if a Windows update moves it.
  The first start shows "This stick needs an administrator's approval" and a code: the administrator approves it on the
  private network's server (approve-thinclient.sh CODE). Undo everything with .\uninstall-thinclient.ps1.

  On a PC already set up (owner, 10 December 2026), the same command upgrades it in place: the new system goes into
  the slot that is not in use (\live or \live-b on TC_DATA), the boot files and the menu are replaced, and the next
  start tries the new version; if it does not start twice, the PC goes back to the version before by itself. The vault,
  so the PC's approval, its saved Wi-Fi and its settings are kept. Later versions arrive over the network by themselves
  (the update address in the signed settings), as on the sticks.

  The menu finds TC_DATA by the partition's own ID, never by its label: a thin-client stick plugged into the PC has a
  partition labelled TC_DATA too.

.PARAMETER PartitionMB
  Size of the thin client's partition, taken from the end of C: (default 2048, 1024 to 8192).
.PARAMETER SumsSha256
  The SHA-256 of the bundle's SHA256SUMS, as published in the release record. When given, a bundle whose list differs
  is refused; without it the fingerprint is shown for the person to compare.
.PARAMETER WhatIf
  Show what would be done; change nothing.
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param([ValidateRange(1024, 8192)][int]$PartitionMB = 2048,
      [ValidatePattern('^[0-9a-fA-F]{64}$')][string]$SumsSha256)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$stateDir = Join-Path $env:ProgramData 'ThinClient'
$state = Join-Path $stateDir 'install.json'
$espType = '{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}'
# P223: TC_DATA is systemd-boot's second partition (XBOOTLDR): its entries and the system's kernel are read there.
# Windows does not mount a partition of that type, so it is made a basic data partition for as long as we write to it.
$xbootldrType = '{bc13c2ff-59e6-4262-a352-b275fd6f7172}'
$basicType = '{ebd0a0a2-b9e5-4433-87c0-68b6b72699c7}'
$sdMark = '# thinclient-sdboot'
$taskName = 'ThinClientBootOrder'
$marker = '# thinclient-desktop'
function Say($text) { Write-Host "[thin client] $text" }

# ---- shared by the setup and the upgrade ----
# grub's state file (the same format grub writes): exactly 1024 bytes, "key=value" lines, padded with '#'.
function Read-GrubEnv($path) {
  $map = [ordered]@{}
  if (Test-Path $path) {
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
function Get-DataUuid($drive) {
  $serial = (Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='$drive'").VolumeSerialNumber
  if ($serial -notmatch '^[0-9A-Fa-f]{8}$') { throw "Could not read the ID of the TC_DATA partition ($drive)." }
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
# P223: one of systemd-boot's entries for this PC, from the bundle's (slot A, this version): the slot's folder, the
# version, the title, and which boot files it starts (tc_boot); ASCII and LF, as systemd-boot reads them.
function Sd-Entry($slot, $uuid, $v, $title, $boot) {
  $t = [IO.File]::ReadAllText((Join-Path $here 'efi\entries\tc-z1-good-A.conf')).Replace('@DATA_UUID@', $uuid)
  if ($slot -eq 'B') {
    $t = $t.Replace(' /live/', ' /live-b/').Replace('live-media-path=/live ', 'live-media-path=/live-b ').Replace('tc_slot=A', 'tc_slot=B')
  }
  if ($boot) { $t = $t.Replace('tc_boot=current', "tc_boot=$boot") }
  if ($v) { $t = $t -replace '(?m)^version .*$', "version $v" }
  if ($title) { $t = $t -replace '(?m)^title .*$', "title $title" }
  $t
}
function Write-Text($path, $text) { [IO.File]::WriteAllText($path, $text.Replace("`r`n", "`n"), [Text.Encoding]::ASCII) }
function Free-Letter { 68..90 | ForEach-Object { [char]$_ } | Where-Object { -not (Test-Path "$($_):\") } | Select-Object -Last 1 }

# ---- 1. checks (nothing changes yet) ----
$upgrade = $null
if (Test-Path $state) {
  $upgrade = Get-Content $state -Raw | ConvertFrom-Json
  $upgrade.version = Plain-Version $upgrade.version
  $was = if ($upgrade.stage) { $upgrade.stage } else { 'done' }
  if ($was -ne 'done') { throw "A setup on this PC stopped part-way (stage $was): run uninstall-thinclient.ps1 first, then this again." }
  if (-not $upgrade.partition_offset) { throw "The record ($state) does not say where TC_DATA is: run uninstall-thinclient.ps1 first, then this again." }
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
$bootName = 'Unformat'
if (Test-Path (Join-Path $here 'boot-name')) { $bootName = ([string](Get-Content (Join-Path $here 'boot-name') -TotalCount 1)).Trim() }
if ($bootName -cnotmatch '^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,31}$') { throw "The bundle's boot-name is not a boot name: not installed." }

if ($upgrade) {
  # ---- the upgrade: the new system into the idle slot, new boot files and menu, then a trial at the next start ----
  if ($upgrade.version -eq $version) { Say "This PC already has version ${version}: nothing to do."; return }
  $part = Get-Partition -DiskNumber $upgrade.disk | Where-Object { $_.Offset -eq [int64]$upgrade.partition_offset }
  if (-not $part) { throw 'The TC_DATA partition is not at the place the record names: not touched.' }
  if (-not $PSCmdlet.ShouldProcess('this PC', "upgrade the thin client from $($upgrade.version) to $version")) { return }
  $bl = Get-BitLockerVolume -MountPoint 'C:' -ErrorAction SilentlyContinue
  if ($bl -and $bl.ProtectionStatus -eq 'On') {
    Say 'BitLocker is on: suspending it for the next restart only (it resumes by itself)'
    Suspend-BitLocker -MountPoint 'C:' -RebootCount 1 | Out-Null
  }
  $hidden = $part.IsHidden
  if ($hidden) { Set-Partition -DiskNumber $part.DiskNumber -PartitionNumber $part.PartitionNumber -IsHidden $false }
  $wasXbootldr = ($part.GptType -eq $xbootldrType)   # P223: Windows mounts it only as a basic data partition
  if ($wasXbootldr) { Set-Partition -DiskNumber $part.DiskNumber -PartitionNumber $part.PartitionNumber -GptType $basicType }
  $letter = Free-Letter
  Add-PartitionAccessPath -DiskNumber $part.DiskNumber -PartitionNumber $part.PartitionNumber -AccessPath "$($letter):\"
  try {
    $d = "$($letter):"
    $label = (Get-Volume -DriveLetter $letter).FileSystemLabel
    if ($label -ne 'TC_DATA') { throw "The partition at the recorded place is '$label', not TC_DATA: not touched." }
    $uuid = Get-DataUuid $d
    $envPath = "$d\grubenv"
    $boot = Read-GrubEnv $envPath
    $good = if ($boot['slot'] -eq 'B') { 'B' } else { 'A' }
    if ($boot["version_$($good.ToLower())"] -eq $version) { Say "This PC already runs version ${version}: nothing to do."; return }
    $idle = if ($good -eq 'A') { 'B' } else { 'A' }
    $dir = if ($idle -eq 'A') { 'live' } else { 'live-b' }
    $inIdle = 0
    if (Test-Path "$d\$dir") { $inIdle = (Get-ChildItem "$d\$dir" -File | Measure-Object -Sum Length).Sum }
    $free = (Get-Volume -DriveLetter $letter).SizeRemaining + $inIdle
    if ($free -lt $system * 1.05) {
      throw "TC_DATA has no room for a second version ($([math]::Round($free / 1MB)) MB free, $([math]::Round($system / 1MB)) MB needed). Run uninstall-thinclient.ps1, then this again with a larger -PartitionMB."
    }
    Say "Copying version $version into slot $idle (\$dir); the version in use ($($upgrade.version), slot $good) stays as the way back"
    if (Test-Path "$d\$dir") { Remove-Item -Recurse -Force "$d\$dir" }
    New-Item -ItemType Directory -Force "$d\$dir" | Out-Null
    Copy-Item (Join-Path $here 'live\*') "$d\$dir\"
    Set-Content -Path "$d\$dir\version" -Value $version
    foreach ($name in 'vmlinuz', 'initrd.img', 'filesystem.squashfs') {
      if ((Get-FileHash "$d\$dir\$name").Hash -ne (Get-FileHash (Join-Path $here "live\$name")).Hash) { throw "The copy of $name on TC_DATA does not match the bundle." }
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
      $live = [IO.File]::ReadAllBytes("$esp\EFI\thinclient\grubx64.efi")
      $moving = -not ([Text.Encoding]::ASCII.GetString($live).Contains('.sdmagic'))
      Say 'Writing systemd-boot''s menu (its settings on the EFI partition, its lines on TC_DATA)'
      New-Item -ItemType Directory -Force "$d\loader\entries", "$esp\loader\entries" | Out-Null
      Get-ChildItem "$d\loader\entries" -Filter 'tc-*.conf' -File | Remove-Item -Force
      $goodName = if ($moving) { "tc-z1-good-$good+2-0.conf" } else { "tc-z1-good-$good.conf" }
      Write-Text "$d\loader\entries\$goodName" (Sd-Entry $good $uuid $boot["version_$($good.ToLower())"] $bootName '')
      Write-Text "$d\loader\entries\tc-z2-trial-$idle+2-0.conf" (Sd-Entry $idle $uuid $version "$bootName (new version)" '')
      Write-Text "$esp\loader\loader.conf" ([IO.File]::ReadAllText((Join-Path $here 'efi\loader.conf')))
      if ($moving) {
        New-Item -ItemType Directory -Force "$esp\EFI\thinclient\grub" | Out-Null
        Copy-Item "$esp\EFI\thinclient\grubx64.efi" "$esp\EFI\thinclient\grub\grubx64.efi" -Force
        Write-Text "$esp\loader\entries\tc-z0-grub.conf" "$sdMark`ntitle $bootName (GRUB)`nefi /EFI/thinclient/grub/grubx64.efi`n"
        $boot['sdboot'] = 'trial'
      }
      Say 'Replacing the boot files and the menu on the EFI partition'
      Copy-Item (Join-Path $here 'efi\shimx64.efi'), (Join-Path $here 'efi\mmx64.efi'), (Join-Path $here 'efi\grubx64.efi') "$esp\EFI\thinclient\" -Force
      Write-Menu "$esp\EFI\debian\grub.cfg" $uuid
    } finally {
      & mountvol $esp /D
    }
    # Last: the trial. Until this is written, the PC starts the version it had.
    $boot['trial'] = $idle; $boot['tries'] = '2'; $boot["version_$($idle.ToLower())"] = $version
    Write-GrubEnv $envPath $boot
  } finally {
    Remove-PartitionAccessPath -DiskNumber $part.DiskNumber -PartitionNumber $part.PartitionNumber -AccessPath "$($letter):\"
    if ($hidden) { Set-Partition -DiskNumber $part.DiskNumber -PartitionNumber $part.PartitionNumber -IsHidden $true }
  }
  # P223: TC_DATA is systemd-boot's XBOOTLDR partition from now on (also for a PC that started GRUB until now)
  Set-Partition -DiskNumber $part.DiskNumber -PartitionNumber $part.PartitionNumber -GptType $xbootldrType
  if ($upgrade.entry) {
    & bcdedit /set $upgrade.entry description $bootName | Out-Null   # an entry made before P206 is renamed
    & bcdedit /set '{fwbootmgr}' displayorder $upgrade.entry /addfirst | Out-Null
  }
  $power = 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power'
  if ($null -eq $upgrade.hiberboot_before) {
    $before = (Get-ItemProperty -Path $power -Name HiberbootEnabled -ErrorAction SilentlyContinue).HiberbootEnabled
    $upgrade | Add-Member -Force hiberboot_before $(if ($null -eq $before) { 'unset' } else { [int]$before })
    if ($before -ne 0) { Say 'Turning off Fast startup'; Set-ItemProperty -Path $power -Name HiberbootEnabled -Value 0 -Type DWord }
  }
  $upgrade | Add-Member -Force upgraded_from $upgrade.version
  $upgrade | Add-Member -Force upgraded (Get-Date).ToString('s')
  $upgrade | Add-Member -Force data_uuid $uuid
  $upgrade.version = $version
  $upgrade | ConvertTo-Json | Set-Content $state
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
  $part = New-Partition -DiskNumber $c.DiskNumber -Offset $offset -Size ([int64]($PartitionMB - 1) * 1MB) -AssignDriveLetter
  $rec.partition_offset = $part.Offset; $rec.partition_size = $part.Size; $rec.stage = 'partition'; Save-Record
  $vol = Format-Volume -Partition $part -FileSystem FAT32 -NewFileSystemLabel 'TC_DATA' -Confirm:$false
  $part = Get-Partition -DiskNumber $part.DiskNumber -PartitionNumber $part.PartitionNumber
  $d = "$($part.DriveLetter):"
  Say "Copying the system files to the TC_DATA partition ($d)"
  New-Item -ItemType Directory -Force "$d\live" | Out-Null
  Copy-Item (Join-Path $here 'live\*') "$d\live\"
  Copy-Item (Join-Path $here 'version') "$d\version"
  Set-Content -Path "$d\live\version" -Value $version
  # The partition's own ID, for the menu (never the label: a stick plugged in has a TC_DATA too), and the boot state
  # the menu and the updates keep: slot A is \live.
  $uuid = Get-DataUuid $d
  $rec.data_uuid = $uuid; Save-Record
  Write-GrubEnv "$d\grubenv" ([ordered]@{ slot = 'A'; trial = ''; tries = '0'; version_a = $version; version_b = ''; sdboot = 'on' })
  # P223: systemd-boot's line for the thin client, on TC_DATA
  New-Item -ItemType Directory -Force "$d\loader\entries" | Out-Null
  Write-Text "$d\loader\entries\tc-z1-good-A.conf" (Sd-Entry 'A' $uuid $version '' '')
  # The vault file: zeros here; the thin client makes it an encrypted vault at its first start, bound to this PC.
  & fsutil file createnew "$d\vault.img" 67108864 | Out-Null
  if ($LASTEXITCODE) { throw 'Could not make the vault file on the TC_DATA partition.' }
  Set-Content -Path "$d\wifi-name" -Value '' -NoNewline
  Remove-PartitionAccessPath -DiskNumber $part.DiskNumber -PartitionNumber $part.PartitionNumber -AccessPath "$d\"
  Set-Partition -DiskNumber $part.DiskNumber -PartitionNumber $part.PartitionNumber -NoDefaultDriveLetter $true
  # Hidden from Windows (GPT attribute), so nobody formats it by mistake; the thin client finds it by its ID.
  try { Set-Partition -DiskNumber $part.DiskNumber -PartitionNumber $part.PartitionNumber -IsHidden $true }
  catch { Say 'Note: the partition could not be marked hidden; it has no drive letter, which is enough.' }
  # P223: systemd-boot's XBOOTLDR partition (its type), where systemd-boot reads the entries and the system's kernel
  Set-Partition -DiskNumber $part.DiskNumber -PartitionNumber $part.PartitionNumber -GptType $xbootldrType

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
    Copy-Item (Join-Path $here 'efi\shimx64.efi'), (Join-Path $here 'efi\mmx64.efi'), (Join-Path $here 'efi\grubx64.efi') "$e\EFI\thinclient\"
    Write-Menu "$e\EFI\debian\grub.cfg" $uuid
    Write-Text "$e\loader\loader.conf" ([IO.File]::ReadAllText((Join-Path $here 'efi\loader.conf')))   # P223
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
  $action = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\bcdedit.exe" -Argument "/set {fwbootmgr} displayorder $guid /addfirst"
  $trigger = New-ScheduledTaskTrigger -AtStartup
  Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -User 'SYSTEM' -RunLevel Highest -Force | Out-Null

  $rec.stage = 'done'; Save-Record
} catch {
  $failure = $_
  Say "The setup failed: $failure"
  Say 'Undoing what was made so far (uninstall-thinclient.ps1)'
  try { & (Join-Path $here 'uninstall-thinclient.ps1') }
  catch { Say "The undo did not finish: $_. The record is kept in $state; run uninstall-thinclient.ps1 again." }
  throw $failure
}
Say "Done. Restart the PC: it starts the thin client after a few seconds (choose Windows in the menu to start Windows)."
Say 'At the first start the screen shows a code: give it to the administrator, who approves the PC.'
