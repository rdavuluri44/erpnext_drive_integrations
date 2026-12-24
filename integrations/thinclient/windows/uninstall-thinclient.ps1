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
  A record that is empty or damaged (P271, 15 December 2026: an earlier try stopped and left install.json empty, and
  ConvertFrom-Json stopped the installer): what the earlier setup left is found on the disk instead (Find-Leftovers:
  a TC_DATA partition after C:, room taken from C:, our boot files on the EFI partition, our firmware entry), written
  as a new record (the damaged one is kept as install.json.damaged), and undone as usual. Fast startup stays as it is
  then: the record of how it was is lost.
.PARAMETER Survey
  Change nothing: return what an earlier setup left on this PC (used by install-thinclient.ps1 to show it).
.PARAMETER FromInstaller
  Run by install-thinclient.ps1: a failure is logged and handed back to it, and it shows the text.
.NOTES
  P296 (owner, 18 December 2026): a failure shows "The removal did not finish. Run it again to complete it." once
  something was changed (also when it finishes a removal started from the stick), and "It did not work. Nothing was
  changed." with "Run install.cmd again, or tell IT." when it stopped before any change. Never PowerShell's error: the
  details go to C:\ProgramData\ThinClient\install-errors.log. Progress lines say "the thin client's data", not TC_DATA.
  A PC whose Windows started its device encryption (BitLocker) on TC_DATA is removed too (see Wipe-TcData).
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param([switch]$Survey, [switch]$FromInstaller)
$ErrorActionPreference = 'Stop'
$stateDir = Join-Path $env:ProgramData 'ThinClient'
$state = Join-Path $stateDir 'install.json'
$taskName = 'ThinClientBootOrder'
$marker = '# thinclient-desktop'
function Say($text) { Write-Host "[thin client] $text" }
# P296 (18 December 2026): details that do not belong on the screen (what the wipe skipped, BitLocker on TC_DATA) go
# to the installer's log in the same folder.
$errorsLog = Join-Path $stateDir 'install-errors.log'
function Log($text) {
  try {
    New-Item -ItemType Directory -Force $stateDir | Out-Null
    Add-Content -Path $errorsLog -Value "$((Get-Date).ToString('s')) uninstall: $text"
  } catch { }
}
# Routine details that are not failures (owner, 20 December 2026: "yes", to moving "not wiped, deleted as it is" out of the
# errors log) go to install-checks.txt beside it.
$checksLog = Join-Path $stateDir 'install-checks.txt'
function Check($text) {
  try {
    New-Item -ItemType Directory -Force $stateDir | Out-Null
    Add-Content -Path $checksLog -Value "$((Get-Date).ToString('s')) uninstall: $text"
  } catch { }
}
# P296: whether this run has changed anything yet (read by install-thinclient.ps1 too, after a failure handed back).
$global:ThinClientRemoveChanged = $false
function Changing { $global:ThinClientRemoveChanged = $true }
trap {
  $err = $_
  $line = "failed: $($err.Exception.Message)"
  if ($err.InvocationInfo) { $line += " | line $($err.InvocationInfo.ScriptLineNumber): $(([string]$err.InvocationInfo.Line).Trim())" }
  if ($err.ScriptStackTrace) { $line += " | $($err.ScriptStackTrace -replace '\r?\n', ' <- ')" }
  Log $line
  if ($FromInstaller) { break }   # install-thinclient.ps1 shows the text (and logs it too)
  if ($global:ThinClientRemoveChanged) { Say 'The removal did not finish. Run it again to complete it.' }
  else { Say 'It did not work. Nothing was changed.'; Say 'Run install.cmd again, or tell IT.' }
  exit 2
}

$fromStick = $false
if ((-not (Test-Path $state)) -and (Test-Path "$state.removed-from-stick")) {
  # Removed from the stick: the boot files, the boot entry and TC_DATA are gone already.
  $state = "$state.removed-from-stick"; $fromStick = $true
  Say 'The thin client was removed from this PC with the stick: finishing what Windows has to do itself'
}
$xbootldrType = '{bc13c2ff-59e6-4262-a352-b275fd6f7172}'
$sdMark = '# thinclient-sdboot'

# The record, read safely (P271): $null when it is missing, empty, not JSON, or not one of our records (no disk).
function Read-Record($path) {
  try { $raw = [IO.File]::ReadAllText($path) } catch { return $null }
  if (-not $raw -or -not $raw.Trim()) { return $null }
  try { $r = $raw | ConvertFrom-Json } catch { return $null }
  if ($r -isnot [pscustomobject] -or -not $r.PSObject.Properties['disk']) { return $null }
  return $r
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

# What an earlier setup left on this PC, found on the disk (P271): a record to undo, as install-thinclient.ps1 writes
# one, with "found" listing what is there in words for the screen. Only what is certainly ours counts: a partition
# labelled TC_DATA or of systemd-boot's XBOOTLDR type after C: on C:'s disk, our marked boot files on the EFI partition,
# a firmware entry that starts \EFI\thinclient\shimx64.efi. C: grows back only over a TC_DATA right after it, or over
# unallocated room right after it of the size a setup takes (1 to 8 GB). Reads only; never throws.
function Find-Leftovers {
  $c = Get-Partition -DriveLetter C
  $r = [ordered]@{ stage = 'started'; disk = $c.DiskNumber; c_size_before = [int64]$c.Size; leftovers = $true
                   found = @() }
  $order = @('started', 'shrunk', 'partition', 'efi', 'entry')
  function Up($to) { if ($order.IndexOf($to) -gt $order.IndexOf($r.stage)) { $r.stage = $to } }
  $cEnd = [int64][math]::Ceiling(($c.Offset + $c.Size) / 1MB) * 1MB
  try {
    $tc = Get-Partition -DiskNumber $c.DiskNumber | Where-Object { $_.Offset -ge $cEnd } | Where-Object {
      $_.GptType -eq $xbootldrType -or (Get-Volume -Partition $_ -ErrorAction SilentlyContinue).FileSystemLabel -eq 'TC_DATA'
    } | Select-Object -First 1
  } catch { $tc = $null }
  if ($tc) {
    Up 'partition'
    $r.partition_offset = [int64]$tc.Offset
    $r.found += "partition|$([math]::Round($tc.Size / 1GB, 1))"
    if ($tc.Offset -eq $cEnd) { $r.c_size_before = [int64]($tc.Offset + $tc.Size - $c.Offset) }
  } else {
    try {
      $gap = [int64](Get-PartitionSupportedSize -DriveLetter C).SizeMax - [int64]$c.Size
      if ($gap -ge 1023MB -and $gap -le 8193MB) {
        Up 'shrunk'
        $r.c_size_before = [int64]$c.Size + $gap
        $r.found += "shrunk|$([math]::Round($gap / 1GB, 1))"
      }
    } catch { }
  }
  $letter = (68..90 | ForEach-Object { [char]$_ } | Where-Object { -not (Test-Path "$($_):\") } | Select-Object -Last 1)
  if ($letter) {
    & mountvol "$($letter):" /S 2>$null | Out-Null
    try {
      $e = "$($letter):"
      $ours = (Test-Path "$e\EFI\thinclient") -or (Test-Path "$e\EFI\thinclient-record") -or
              ((Test-Path "$e\EFI\debian\grub.cfg") -and ((Get-Content "$e\EFI\debian\grub.cfg" -TotalCount 1) -like "$marker*")) -or
              ((Test-Path "$e\loader\loader.conf") -and ((Get-Content "$e\loader\loader.conf" -TotalCount 1) -like "$sdMark*"))
      if ($ours) { Up 'efi'; $r.found += 'efi|' }
    } catch { } finally {
      & mountvol "$($letter):" /D 2>$null | Out-Null
    }
  }
  try {
    $blocks = ((& bcdedit /enum firmware /v) -join "`n") -split "`n\s*`n"
    $entry = $blocks | Where-Object { $_ -match '\\EFI\\thinclient\\shimx64\.efi' } | Select-Object -First 1
    if ($entry -and $entry -match '\{[0-9a-fA-F-]{36}\}') { Up 'entry'; $r.entry = $Matches[0]; $r.found += 'entry|' }
  } catch { }
  [pscustomobject]$r
}

if ($Survey) { return Find-Leftovers }
if (-not (Test-Path $state)) { throw "No thin client set up by install-thinclient.ps1 on this PC ($state is missing)." }
$s = Read-Record $state
if (-not $s) {
  # P271: the record of an earlier setup is empty or damaged. What it left is found on the disk and undone.
  Say 'The note of an earlier setup is damaged: removing what that setup left on this PC'
  $s = Find-Leftovers
  if ($fromStick) { $s.stage = 'started' }   # removed with the stick: only Windows' part is left
  Copy-Item -Force $state "$(Join-Path $stateDir 'install.json').damaged"
  $s | ConvertTo-Json | Set-Content $state
}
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
  Changing
  Suspend-BitLocker -MountPoint 'C:' -RebootCount 1 | Out-Null
}

Say 'Removing the boot entry and the scheduled task'
if ($s.entry) {
  Changing
  & bcdedit /delete $s.entry | Out-Null
  & bcdedit /set '{fwbootmgr}' displayorder '{bootmgr}' /addfirst | Out-Null
}
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
  Changing
  Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
}
# P305: the start-order guard's files (the task above ran them)
$guardDir = Join-Path $env:ProgramFiles 'ThinClient'
if (Test-Path -LiteralPath $guardDir) {
  Changing
  Remove-Item -LiteralPath $guardDir -Recurse -Force -ErrorAction SilentlyContinue
}

if ((Reached 'efi') -and -not $fromStick) {
  Say 'Removing the boot files from the EFI partition'
  $letter = (68..90 | ForEach-Object { [char]$_ } | Where-Object { -not (Test-Path "$($_):\") } | Select-Object -Last 1)
  & mountvol "$($letter):" /S
  try {
    $e = "$($letter):"
    Changing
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
# P296 (18 December 2026, a laptop whose Windows had started its device encryption on TC_DATA while a setup that
# stopped at stage "partition" left it with a drive letter): the wipe opened BitLocker's own file
# 'System Volume Information\FVE2.{...}', Windows holds it open, and the removal stopped, again at every run. Now:
# - Windows' own folders on the volume (System Volume Information, which holds BitLocker's files, and $RECYCLE.BIN)
#   are not ours and are never opened; a file the system holds open is skipped and named in the log;
# - BitLocker on TC_DATA is read first (owner, 18 December 2026): when Get-BitLockerVolume reports that it has started
#   there (encrypting, encrypted, paused, decrypting, or locked), TC_DATA is not wiped: it is deleted as it is, since
#   it is removed anyway, and C: grows back. An encryption or decryption in progress is paused first, so it does not
#   race the delete. C:'s BitLocker is never touched here, but for the one-restart suspend above. The installer, since
#   P296, never leaves TC_DATA with a drive letter, so Windows' device encryption cannot start on it again.
$systemFolders = @('System Volume Information', '$RECYCLE.BIN')
function Wipe-Files([string]$root) {
  $count = 0
  $zeros = New-Object byte[] 1048576
  $listErrors = @()
  $files = foreach ($top in (Get-ChildItem -LiteralPath $root -Force)) {
    if ($systemFolders -contains $top.Name) { continue }
    if ($top.PSIsContainer) {
      Get-ChildItem -LiteralPath $top.FullName -Recurse -File -Force -ErrorAction SilentlyContinue -ErrorVariable +listErrors
    } else { $top }
  }
  foreach ($err in $listErrors) { Log "wipe: could not list $($err.TargetObject): $($err.Exception.Message)" }
  foreach ($file in $files) {
    $left = [int64]$file.Length
    try { $stream = [System.IO.File]::Open($file.FullName, 'Open', 'Write', 'None') }
    catch { Log "wipe: skipped $($file.FullName), held by the system: $($_.Exception.Message)"; continue }
    Changing
    try {
      while ($left -gt 0) { $n = [int][math]::Min($left, [int64]$zeros.Length); $stream.Write($zeros, 0, $n); $left -= $n }
      $stream.Flush($true)
    } finally { $stream.Close() }
    Remove-Item -LiteralPath $file.FullName -Force
    $count++
  }
  return $count
}
# A program's output, its error lines too, kept for the log and never on the screen; Windows PowerShell would stop at
# its first error line while $ErrorActionPreference is 'Stop'. $LASTEXITCODE is the program's.
function Run-Quiet([scriptblock]$program) {
  $eap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
  try { & $program 2>&1 | ForEach-Object { [string]$_ } } finally { $ErrorActionPreference = $eap }
}
# BitLocker on the volume at $mount ("Z:"), or $null: Get-BitLockerVolume, which Windows' device encryption has too.
function Get-TcBitLocker([string]$mount) {
  try { Get-BitLockerVolume -MountPoint $mount -ErrorAction SilentlyContinue } catch { $null }
}
# P296 (19 December 2026): whether TC_DATA can be wiped is decided first, and a wipe never blocks the delete of a
# partition already checked as ours (its place, the record's size, its label where it can be read); only a label that is
# not TC_DATA stops the removal. A letter it has already (Windows' or a person's, such as T:) is used: Windows refuses a
# second ("Cannot assign multiple drive letters", a laptop's TC_DATA that BitLocker had locked after a restart). No
# wipe, straight to the delete, when BitLocker has started on it in any way (encrypting, encrypted, paused,
# decrypting), when it is locked or its protection is unknown, when Get-BitLockerVolume fails for it, when its volume
# cannot be read (no file system, size 0), or when it cannot be mounted. Hidden, TC_DATA has no volume Windows can
# name: its label is read once it has a letter. Every decision and every failure is in the log.
function Wipe-TcData($part) {
  $mb = [int64]($part.Size / 1MB)
  # P296: by its place on the disk, never by Windows' partition number ("partitions by place" above)
  $at = [int64]$part.Offset
  $hidden = $part.IsHidden
  $added = $false
  $have = @(Part-Letters $part)
  if ($have.Count) {
    $letter = $have[0].Substring(0, 1)
    Log "TC_DATA at offset $at has the letter $($letter): already; it is used"
  } else {
    $letter = (68..90 | ForEach-Object { [char]$_ } | Where-Object { -not (Test-Path "$($_):\") } | Select-Object -Last 1)
    if (-not $letter) { Check 'no free drive letter for TC_DATA: not wiped, deleted'; return }
    try {
      if ($hidden) { Set-Part $s.disk $at @{ IsHidden = $false } }
      Add-PartPath $s.disk $at "$($letter):\"
      $added = $true
    } catch {
      if ("$_" -like 'LAYOUT:*') { throw }
      Check "TC_DATA could not be given a letter ($($_.Exception.Message)): not wiped, deleted"
      return
    }
  }
  try {
    $vol = Get-Volume -DriveLetter $letter -ErrorAction SilentlyContinue
    $label = [string]$vol.FileSystemLabel
    Log "TC_DATA at offset $at at $($letter): label '$label', file system '$($vol.FileSystem)', size $($vol.Size)"
    if ($label -and $label -ne 'TC_DATA') { throw "LAYOUT: the partition at the recorded place is '$label', not TC_DATA: not removed." }
    # BitLocker first, whatever the label says (a locked volume shows none).
    $why = ''
    if (Get-Command Get-BitLockerVolume -ErrorAction SilentlyContinue) {
      try {
        $bv = Get-BitLockerVolume -MountPoint "$($letter):" -ErrorAction Stop
        if ($bv) {
          $state = "$($bv.VolumeStatus), protection $($bv.ProtectionStatus), $($bv.LockStatus)"
          if ([string]$bv.VolumeStatus -ne 'FullyDecrypted' -or [string]$bv.LockStatus -eq 'Locked' -or
              [string]$bv.ProtectionStatus -eq 'Unknown') { $why = "TC_DATA has BitLocker ($state)" }
          if ([string]$bv.VolumeStatus -like '*InProgress') {
            Changing
            $paused = Run-Quiet { & manage-bde.exe -pause "$($letter):" }
            Log "manage-bde -pause: $($paused -join ' ')"
          }
        }
      } catch { $why = "BitLocker could not be read for TC_DATA ($($_.Exception.Message))" }
    }
    if (-not $why -and (-not $vol -or -not [string]$vol.FileSystem -or -not [int64]$vol.Size)) {
      $why = 'its volume cannot be read (no file system: never formatted, or locked)'
    }
    if ($why) { Check "$($why): not wiped, deleted as it is"; return }
    try {
      Say "Wiping the thin client's data ($mb MB): its files overwritten with zeros and deleted"
      $files = Wipe-Files "$($letter):\"
      Say "Wiping the free space of the thin client's data with Windows' cipher /w (zeros, ones, then random; this takes a few minutes)"
      Changing
      $out = Run-Quiet { & cipher.exe "/w:$($letter):\" }
      $code = $LASTEXITCODE
      if ($code -ne 0) { throw "cipher /w ended with code $($code): $(($out | Select-Object -Last 3) -join ' ')" }
      Say "Wiped $files files and all the free space of the thin client's data ($mb MB in all)"
    } catch {
      Log "the wipe of TC_DATA did not finish ($($_.Exception.Message)): it is deleted as it is"
    }
  } finally {
    if ($added) {
      try { Remove-PartPath $s.disk $at "$($letter):\" } catch { Log "the letter could not be taken from TC_DATA: $_" }
      if ($hidden) { try { Set-Part $s.disk $at @{ IsHidden = $true } } catch { if ("$_" -like 'LAYOUT:*') { throw }; Log "TC_DATA could not be hidden again: $_" } }
    }
  }
}

# A larger TC_DATA being made when the setup stopped (P222): its files wait on C:, and are wiped with it below.
$regrowCopy = Join-Path $stateDir 'regrow'
if (Test-Path $regrowCopy) {
  Say "Wiping the copy of the thin client's data that waited on C: (it was being made larger)"
  Changing
  Wipe-Files $regrowCopy | Out-Null
  Remove-Item -Recurse -Force $regrowCopy
}
if ($s.partition_offset -and -not $fromStick) {
  Say "Removing the thin client's data"
  $part = Get-Partition -DiskNumber $s.disk | Where-Object { $_.Offset -eq [int64]$s.partition_offset }
  if ($part) {
    # P296: checked first (one partition there, its own number, no shared IDs on the disk) and, when the record
    # has it, the size the setup made.
    $part = Find-Part $s.disk ([int64]$s.partition_offset)
    if ($s.partition_size -and [int64]$part.Size -ne [int64]$s.partition_size) {
      throw "LAYOUT: the partition at the recorded place is $($part.Size) bytes, the record says $($s.partition_size): not removed."
    }
    if ($part.GptType -eq '{bc13c2ff-59e6-4262-a352-b275fd6f7172}') {
      # P223: systemd-boot's XBOOTLDR type; Windows reads the volume only as a basic data partition
      Changing
      Set-PartType $s.disk ([int64]$part.Offset) '{ebd0a0a2-b9e5-4433-87c0-68b6b72699c7}'   # P296: diskpart, by its place
      $part = Find-Part $s.disk ([int64]$part.Offset)
    }
    # A setup that stopped before the format leaves a partition with no label: still ours, at the recorded place. The
    # label is read once TC_DATA is mounted (in Wipe-TcData), and a volume that is not TC_DATA stops it there.
    # Only a partition that turns out not to be TC_DATA stops here (LAYOUT); a wipe that cannot be done is logged and
    # TC_DATA is deleted as it is (P296, 19 December 2026).
    try { Wipe-TcData $part }
    catch {
      if ("$_" -like 'LAYOUT:*') { throw "$_ TC_DATA is not deleted and C: is not grown back." }
      Log "the wipe step failed ($($_.Exception.Message)): TC_DATA is deleted as it is"
    }
    Changing
    Remove-Part $s.disk ([int64]$part.Offset) ([int64]$part.Size)   # P296: only this partition; the disk checked after
  }
}
# Desks next to Windows (owner, 20 December 2026): TC_DESKS, made by the thin client in the room the setup left free,
# goes too, so C: grows back over it. Only a Linux data partition inside the recorded room; anything else stays.
if ($s.desks_offset -and -not $fromStick) {
  $from = [int64]$s.desks_offset; $to = $from + [int64]$s.desks_mb * 1MB
  foreach ($p in @(Get-Partition -DiskNumber $s.disk | Where-Object { $_.GptType -eq '{0fc63daf-8483-4772-8e79-3d69d8477de4}' -and [int64]$_.Offset -ge $from -and ([int64]$_.Offset + [int64]$_.Size) -le $to })) {
    Log "removing the desks' disks (TC_DESKS) at offset $($p.Offset)"
    Changing
    Remove-Part $s.disk ([int64]$p.Offset) ([int64]$p.Size)
  }
}
# The build VM next to Windows (P279; owner, 21 December 2026): TC_BUILD, made by the thin client in the room the setup
# left free, goes too. The thin client makes TC_BUILD and TC_DESKS each in the largest free space, so when the two rooms
# touch, TC_BUILD may start in the desks' room: the two count as one room then. Only a Linux data partition wholly
# inside that room; anything else stays.
if ($s.build_offset -and -not $fromStick) {
  $from = [int64]$s.build_offset; $to = $from + [int64]$s.build_mb * 1MB
  if ($s.desks_offset) {
    $dFrom = [int64]$s.desks_offset; $dTo = $dFrom + [int64]$s.desks_mb * 1MB
    if ($dTo -eq $from) { $from = $dFrom } elseif ($to -eq $dFrom) { $to = $dTo }
  }
  foreach ($p in @(Get-Partition -DiskNumber $s.disk | Where-Object { $_.GptType -eq '{0fc63daf-8483-4772-8e79-3d69d8477de4}' -and [int64]$_.Offset -ge $from -and ([int64]$_.Offset + [int64]$_.Size) -le $to })) {
    Log "removing the build VM's disk (TC_BUILD) at offset $($p.Offset)"
    Changing
    Remove-Part $s.disk ([int64]$p.Offset) ([int64]$p.Size)
  }
}
# Also at stage "started": a stop right after the shrink, before the record caught up, still gets C: back. Only to
# its size before the setup: free space the PC had before stays free.
$max = (Get-PartitionSupportedSize -DriveLetter C).SizeMax
if ($s.c_size_before) { $max = [math]::Min([int64]$max, [int64]$s.c_size_before) }
if ($max -gt (Get-Partition -DriveLetter C).Size) {
  Say 'Growing C: back'
  Changing
  Resize-Partition -DriveLetter C -Size $max
}
# Fast startup as it was before the setup (recorded by install-thinclient.ps1 since 8 December 2026).
if ($null -ne $s.hiberboot_before) {
  $power = 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power'
  Changing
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
