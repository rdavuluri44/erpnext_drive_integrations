#Requires -RunAsAdministrator
<#
.SYNOPSIS
  Remove the thin client from a Windows office desktop (P195): the boot entry, the scheduled task, the boot files on
  the EFI partition, the TC_DATA partition (wiped first, P218), and C: grows back to its old size. Run in PowerShell
  as administrator:
  .\uninstall-thinclient.ps1   (Windows must be started; start it from the menu's "Windows" entry).
  Afterwards delete the PC's node on the private network's server (headscale nodes delete -i <id>).
  A setup already removed from the stick (P218, 11 December 2026: the stick renamed the record
  install.json.removed-from-stick): only what Windows has to do itself is left, and done here: the boot entry's copy
  in Windows' store and the scheduled task removed, C: grown back, Fast startup as it was.
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param()
$ErrorActionPreference = 'Stop'
$stateDir = Join-Path $env:ProgramData 'ThinClient'
$state = Join-Path $stateDir 'install.json'
$taskName = 'ThinClientBootOrder'
$marker = '# thinclient-desktop'
function Say($text) { Write-Host "[thin client] $text" }

$fromStick = $false
if ((-not (Test-Path $state)) -and (Test-Path "$state.removed-from-stick")) {
  # Removed from the stick: the boot files, the boot entry and TC_DATA are gone already.
  $state = "$state.removed-from-stick"; $fromStick = $true
  Say 'The thin client was removed from this PC with the stick: finishing what Windows has to do itself'
}
if (-not (Test-Path $state)) { throw "No thin client set up by install-thinclient.ps1 on this PC ($state is missing)." }
$s = Get-Content $state -Raw | ConvertFrom-Json
# A record from before the stages is a finished setup. A setup that stopped part-way has a stage, and only what that
# stage reached is undone: started (nothing on the disk), shrunk, partition, efi, entry, done.
$stage = if ($s.stage) { $s.stage } else { 'done' }
if ($stage -like 'regrow-*') { $stage = 'done' }   # a larger TC_DATA was being made (P222): the setup itself is complete
$order = @('started', 'shrunk', 'partition', 'efi', 'entry', 'done')
function Reached($name) { $order.IndexOf($stage) -ge $order.IndexOf($name) }
if (-not $PSCmdlet.ShouldProcess('this PC', "remove the thin client (setup stage: $stage)")) { return }

$bl = Get-BitLockerVolume -MountPoint 'C:' -ErrorAction SilentlyContinue
if ((Reached 'efi') -and $bl -and $bl.ProtectionStatus -eq 'On') {
  Say 'BitLocker is on: suspending it for the next restart only'
  Suspend-BitLocker -MountPoint 'C:' -RebootCount 1 | Out-Null
}

Say 'Removing the boot entry and the scheduled task'
if ($s.entry) {
  & bcdedit /delete $s.entry | Out-Null
  & bcdedit /set '{fwbootmgr}' displayorder '{bootmgr}' /addfirst | Out-Null
}
Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue

if ((Reached 'efi') -and -not $fromStick) {
  Say 'Removing the boot files from the EFI partition'
  $letter = (68..90 | ForEach-Object { [char]$_ } | Where-Object { -not (Test-Path "$($_):\") } | Select-Object -Last 1)
  & mountvol "$($letter):" /S
  try {
    $e = "$($letter):"
    if (Test-Path "$e\EFI\thinclient") { Remove-Item -Recurse -Force "$e\EFI\thinclient" }
    # The copy of the record the stick reads (P218, 11 December 2026).
    if (Test-Path "$e\EFI\thinclient-record") { Remove-Item -Recurse -Force "$e\EFI\thinclient-record" }
    if ((Test-Path "$e\EFI\debian\grub.cfg") -and ((Get-Content "$e\EFI\debian\grub.cfg" -TotalCount 1) -like "$marker*")) {
      Remove-Item -Force "$e\EFI\debian\grub.cfg"
      if (-not (Get-ChildItem "$e\EFI\debian" -Force)) { Remove-Item -Force "$e\EFI\debian" }
    }
    # P223: systemd-boot's settings and our lines on the EFI partition (only ours: their first line is our mark)
    $files = @("$e\loader\loader.conf") + @(Get-ChildItem "$e\loader\entries" -Filter 'tc-*.conf' -File -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })
    foreach ($f in $files) {
      if ((Test-Path $f) -and ((Get-Content $f -TotalCount 1) -like '# thinclient-sdboot*')) { Remove-Item -Force $f }
    }
    foreach ($dir in "$e\loader\entries", "$e\loader") {
      if ((Test-Path $dir) -and -not (Get-ChildItem $dir -Force)) { Remove-Item -Force $dir }
    }
  } finally {
    & mountvol "$($letter):" /D
  }
}

# TC_DATA is wiped before it is deleted (P218, owner's coordinator, 11 December 2026: nothing of the thin client stays
# in the freed space). Only inside the TC_DATA volume, never by raw writes to the disk that holds C:: TC_DATA gets a
# drive letter for a moment, each of its files is overwritten with zeros and deleted, then Windows' own
# "cipher /w" overwrites all of the volume's free space (0x00, 0xFF, then random), and the letter is removed. Only then
# is the partition deleted and C: grown back. If any step fails, the script stops before deleting the partition, says
# so, and leaves TC_DATA as it was (letter removed, hidden again), so it can be run again.
function Wipe-Files([string]$root) {
  $count = 0
  $zeros = New-Object byte[] 1048576
  foreach ($file in (Get-ChildItem -LiteralPath $root -Recurse -File -Force)) {
    $left = [int64]$file.Length
    $stream = [System.IO.File]::Open($file.FullName, 'Open', 'Write', 'None')
    try {
      while ($left -gt 0) { $n = [int][math]::Min($left, [int64]$zeros.Length); $stream.Write($zeros, 0, $n); $left -= $n }
      $stream.Flush($true)
    } finally { $stream.Close() }
    Remove-Item -LiteralPath $file.FullName -Force
    $count++
  }
  return $count
}
function Wipe-TcData($part, [string]$label) {
  $mb = [int64]($part.Size / 1MB)
  if (-not $label) {
    # A setup that stopped before the format: no file system, so nothing of the thin client was ever written there.
    Say "TC_DATA was never formatted (the setup stopped before it): nothing to wipe"
    return
  }
  $hidden = $part.IsHidden
  if ($hidden) { Set-Partition -DiskNumber $s.disk -PartitionNumber $part.PartitionNumber -IsHidden $false }
  $letter = (68..90 | ForEach-Object { [char]$_ } | Where-Object { -not (Test-Path "$($_):\") } | Select-Object -Last 1)
  if (-not $letter) { throw 'No free drive letter for TC_DATA, so it could not be wiped' }
  Add-PartitionAccessPath -DiskNumber $s.disk -PartitionNumber $part.PartitionNumber -AccessPath "$($letter):\"
  try {
    Say "Wiping TC_DATA ($mb MB): its files overwritten with zeros and deleted"
    $files = Wipe-Files "$($letter):\"
    Say "Wiping TC_DATA's free space with Windows' cipher /w (zeros, ones, then random; this takes a few minutes)"
    & cipher.exe "/w:$($letter):\" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "cipher /w ended with code $LASTEXITCODE" }
    Say "Wiped $files files and all of TC_DATA's free space ($mb MB in all)"
  } finally {
    Remove-PartitionAccessPath -DiskNumber $s.disk -PartitionNumber $part.PartitionNumber -AccessPath "$($letter):\" -ErrorAction SilentlyContinue
    if ($hidden) { Set-Partition -DiskNumber $s.disk -PartitionNumber $part.PartitionNumber -IsHidden $true -ErrorAction SilentlyContinue }
  }
}

# A larger TC_DATA being made when the setup stopped (P222): its files wait on C:, and are wiped with it below.
$regrowCopy = Join-Path $stateDir 'regrow'
if (Test-Path $regrowCopy) {
  Say "Wiping the copy of TC_DATA's files that waited on C: (a larger TC_DATA was being made)"
  Wipe-Files $regrowCopy | Out-Null
  Remove-Item -Recurse -Force $regrowCopy
}
if ($s.partition_offset -and -not $fromStick) {
  Say 'Removing the TC_DATA partition'
  $part = Get-Partition -DiskNumber $s.disk | Where-Object { $_.Offset -eq [int64]$s.partition_offset }
  if ($part) {
    if ($part.GptType -eq '{bc13c2ff-59e6-4262-a352-b275fd6f7172}') {
      # P223: systemd-boot's XBOOTLDR type; Windows reads the volume only as a basic data partition
      Set-Partition -DiskNumber $s.disk -PartitionNumber $part.PartitionNumber -GptType '{ebd0a0a2-b9e5-4433-87c0-68b6b72699c7}'
      $part = Get-Partition -DiskNumber $s.disk -PartitionNumber $part.PartitionNumber
    }
    $label = (Get-Volume -Partition $part -ErrorAction SilentlyContinue).FileSystemLabel
    # A setup that stopped before the format leaves a partition with no label: still ours, at the recorded place.
    if ($label -and $label -ne 'TC_DATA') { throw "The partition at the recorded place is '$label', not TC_DATA: not removed." }
    try { Wipe-TcData $part $label }
    catch {
      throw "The wipe of TC_DATA failed ($($_.Exception.Message)). TC_DATA is not deleted and C: is not grown back; nothing else was changed in this step. Run .\uninstall-thinclient.ps1 again, or tell IT."
    }
    Remove-Partition -DiskNumber $s.disk -PartitionNumber $part.PartitionNumber -Confirm:$false
  }
}
# Also at stage "started": a stop right after the shrink, before the record caught up, still gets C: back. Only to
# its size before the setup: free space the PC had before stays free.
$max = (Get-PartitionSupportedSize -DriveLetter C).SizeMax
if ($s.c_size_before) { $max = [math]::Min([int64]$max, [int64]$s.c_size_before) }
if ($max -gt (Get-Partition -DriveLetter C).Size) {
  Say 'Growing C: back'
  Resize-Partition -DriveLetter C -Size $max
}
# Fast startup as it was before the setup (recorded by install-thinclient.ps1 since 8 December 2026).
if ($null -ne $s.hiberboot_before) {
  $power = 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power'
  if ($s.hiberboot_before -eq 'unset') { Remove-ItemProperty -Path $power -Name HiberbootEnabled -ErrorAction SilentlyContinue }
  else { Set-ItemProperty -Path $power -Name HiberbootEnabled -Value ([int]$s.hiberboot_before) -Type DWord }
  Say 'Fast startup is set back as it was'
}
Remove-Item -Force $state
if (Reached 'entry') {
  Say 'Done. The PC starts Windows as before. Delete its node on the private network server.'
} else {
  Say 'Done. The part-way setup is undone; the PC is as it was.'
}
