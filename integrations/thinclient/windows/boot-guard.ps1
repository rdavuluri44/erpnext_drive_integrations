<#
.SYNOPSIS
  The thin client's start-order guard on a Windows PC (P305, 20 December 2026). Run by the scheduled task
  ThinClientBootOrder as SYSTEM: at every Windows start, every 15 minutes, and at once when BitLocker logs anything.
  Written with AI assistance (Claude Code).

.DESCRIPTION
  Before P305 the task only put the thin client first in the firmware's start order again (a Windows update may move
  it). It now first checks that the thin client can start: its data partition (TC_DATA, found by its place on the disk
  from the installer's record) is there, still systemd-boot's XBOOTLDR type, not BitLocker (its first sector does not
  read "-FVE-FS-") and readable as FAT32 labelled TC_DATA.
  - All well: the thin client goes first in the start order, as before.
  - Not well (a Lenovo IdeaPad that encrypts every fixed drive encrypted TC_DATA on 20 December 2026, and the PC no
    longer reached Windows by itself): Windows Boot Manager goes first instead, so the PC starts Windows; the EFI
    partition gets systemd-boot's Windows line (tc-ow-windows, "Windows", the line P249 agreed), so systemd-boot starts
    Windows by itself when someone picks "Thin Client" in the firmware's menu (with TC_DATA unreadable it has no other
    line); and the finding goes to C:\ProgramData\ThinClient\install-errors.log (once per change). Nothing is shown
    on the screen. Running install.cmd and choosing Remove, then install.cmd again, sets the thin client up afresh.
  It never changes BitLocker, a partition, or anything of Windows' own.

  Until 24 December 2026 the task also did the thin client's Windows jobs (a restart into Windows for a job only Windows
  can do, and back). They were removed (owner, 23 December 2026: "we focus on windows app rather than TC installed
  alongside windows"); the code is at the tag archive/tc-next-to-windows-20261223. A job note an earlier thin client left
  on TC_DATA (windows-job.json) is not read.
.PARAMETER Check
  Change nothing: print what was found (used by install-thinclient.ps1 right after a setup or an upgrade).
#>
param([switch]$Check)
$ErrorActionPreference = 'Stop'
$stateDir = Join-Path $env:ProgramData 'ThinClient'
$state = Join-Path $stateDir 'install.json'
$errorsLog = Join-Path $stateDir 'install-errors.log'
$last = Join-Path $stateDir 'boot-guard.txt'
$xbootldrType = '{bc13c2ff-59e6-4262-a352-b275fd6f7172}'
$sdMark = '# thinclient-sdboot'
$windowsLine = "$sdMark`ntitle Windows`nefi /EFI/Microsoft/Boot/bootmgfw.efi`n"   # tcsdboot.windows_entry(), P249
function Log($text) { try { Add-Content -Path $errorsLog -Value "$((Get-Date).ToString('s')) boot-guard: $text" } catch { } }

# What is wrong with TC_DATA: '' when the thin client can start from it.
function Tc-Problem($r) {
  if (-not ('TcDisk' -as [type])) { Add-Type -Path (Join-Path $PSScriptRoot 'tcdisk.cs') }
  $dev = [TcDisk]::Find([int]$r.disk, [int64]$r.partition_offset)
  if (-not $dev) { return 'TC_DATA is not on the disk at the place the record names' }
  $type = ([TcDisk]::Info($dev) -split '\|')[2]
  if ($type -ne $xbootldrType) { return "TC_DATA's type is $type, not systemd-boot's XBOOTLDR" }
  if ([TcDisk]::BitLocker($dev)) { return 'Windows BitLocker has encrypted TC_DATA (its first sector reads -FVE-FS-)' }
  try { $label = ([TcDisk]::Volume($dev) -split '\|')[0] } catch { return "TC_DATA cannot be read: $($_.Exception.Message)" }
  if ($label -ne 'TC_DATA') { return "the partition at TC_DATA's place is labelled '$label'" }
  ''
}

try { $r = [IO.File]::ReadAllText($state) | ConvertFrom-Json } catch { $r = $null }
if (-not $r -or ([string]$r.stage) -ne 'done' -or -not $r.entry -or -not $r.partition_offset) {
  if ($Check) { 'no finished setup' }
  return   # no finished setup (or one being changed): nothing to guard
}
try { $why = Tc-Problem $r } catch { $why = "TC_DATA could not be checked: $($_.Exception.Message)" }
if ($Check) { if ($why) { "problem: $why" } else { 'ok' }; return }

$before = try { [IO.File]::ReadAllText($last).Trim() } catch { '' }
if (-not $why) {
  & bcdedit /set '{fwbootmgr}' displayorder $r.entry /addfirst | Out-Null
  if ($before -and $before -ne 'ok') { Log 'TC_DATA is readable again: the thin client is first in the start order again' }
  Set-Content -Path $last -Value 'ok'
  return
}
& bcdedit /set '{fwbootmgr}' displayorder '{bootmgr}' /addfirst | Out-Null
$code = $LASTEXITCODE
# systemd-boot's Windows line on the EFI partition, when the EFI partition holds our systemd-boot settings.
$esp = ''
try {
  $letter = 68..90 | ForEach-Object { [char]$_ } | Where-Object { -not (Test-Path "$($_):\") } | Select-Object -Last 1
  if ($letter) {
    & mountvol "$($letter):" /S | Out-Null
    try {
      $conf = "$($letter):\loader\loader.conf"
      $line = "$($letter):\loader\entries\tc-ow-windows.conf"
      if ((Test-Path -LiteralPath $conf) -and ((Get-Content -LiteralPath $conf -TotalCount 1) -like "$sdMark*") -and
          (Test-Path -LiteralPath "$($letter):\EFI\Microsoft\Boot\bootmgfw.efi") -and -not (Test-Path -LiteralPath $line)) {
        New-Item -ItemType Directory -Force -Path "$($letter):\loader\entries" | Out-Null
        [IO.File]::WriteAllText($line, $windowsLine, [Text.Encoding]::ASCII)
        $esp = '; systemd-boot''s Windows line written on the EFI partition'
      }
    } finally { & mountvol "$($letter):" /D | Out-Null }
  }
} catch { $esp = "; the EFI partition could not be changed: $($_.Exception.Message)" }
if ($before -ne $why) {
  Log "$why. Windows Boot Manager is first in the start order (bcdedit exit $code)$esp. To set the thin client up again: install.cmd, Remove, then install.cmd."
}
Set-Content -Path $last -Value $why
