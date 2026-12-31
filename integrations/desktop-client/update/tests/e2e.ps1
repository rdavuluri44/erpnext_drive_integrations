# The whole way on a real Windows, with a stand-in app: install without administrator rights, update, go back, autostart,
# removal. It writes to the Start menu, the autostart and Windows' list of installed apps, so it runs on GitHub's
# throw-away Windows only. Written with AI assistance (Claude).
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true') { throw 'only on a throw-away build machine' }
$update = Split-Path $PSScriptRoot
$work = New-Item -ItemType Directory "$env:RUNNER_TEMP\wc-e2e"
# The app's branch brings the real one; until then the test says itself what is pinned, in its own folder.
$lock = "$update\..\app\electron.lock.json"
if (-not (Test-Path $lock)) { $lock = "$work\electron.lock.json"; '{"version":"45.8.2","chromium":"156.0.8078.159","chromium_min":"156.0.8078.159"}' | Set-Content $lock }
$product = 'wc-e2e-test'; $name = 'ERP Desktop'; $publisher = 'Example Publisher Ltd.'      # as a release: the shown name is not the folder's
$root = "$env:LOCALAPPDATA\Programs\$product"
$entry = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$product"
$run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$link = "$([Environment]::GetFolderPath('Programs'))\$name.lnk"
function Check($what, $ok) { if (-not $ok) { throw "FAILED: $what" }; "ok: $what" }
function Await($what, [scriptblock]$is, $seconds = 60) {
  for ($end = (Get-Date).AddSeconds($seconds); (Get-Date) -lt $end; Start-Sleep -Milliseconds 300) { if (& $is) { return "ok: $what" } }
  Get-ChildItem $root -ErrorAction SilentlyContinue | Out-String | Write-Host
  Get-Content "$root\update.log", "$root\current.json", "$root\data\starts.txt" -ErrorAction SilentlyContinue | Write-Host
  throw "FAILED: $what"
}
function Pointer { try { Get-Content "$root\current.json" -Raw | ConvertFrom-Json } catch { $null } }
# Electron's helpers are the same wc.exe, started with --type=...; the stand-in's do not end by themselves, as after a crash.
function Programs { @(Get-CimInstance Win32_Process -Filter "Name = 'wc.exe'" | Where-Object ExecutablePath -like "$root\versions\*") }
function Apps { @(Programs | Where-Object CommandLine -notlike '*--type=*') }
function Helpers($version) { @(Programs | Where-Object { $_.CommandLine -like '*--type=*' -and $_.ExecutablePath -like "$root\versions\$version\*" }) }
function Starts { @(Get-Content "$root\data\starts.txt" -ErrorAction SilentlyContinue) }
function Updater($version, $word) {   # the updater has no console window: its answer comes through a file
  $p = Start-Process "$root\versions\$version\update.exe" $word -RedirectStandardOutput "$work\answer.json" -PassThru
  $null = $p.Handle; if (-not $p.WaitForExit(60000)) { throw "update.exe $word does not end" }   # -Wait would wait for the app too
  $script:answer = Get-Content "$work\answer.json" -Raw | ConvertFrom-Json; $script:ended = $p.ExitCode
  "update.exe $word -> $($p.ExitCode) $($answer | ConvertTo-Json -Compress)"
}

# Windows' own message box of one program: its text; it is closed as with OK. '' when none comes.
Add-Type @'
using System; using System.Text; using System.Runtime.InteropServices;
public static class Box {
  delegate bool Each(IntPtr h, IntPtr p);
  [DllImport("user32.dll")] static extern bool EnumWindows(Each f, IntPtr p);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] static extern IntPtr GetDlgItem(IntPtr h, int id);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, StringBuilder s);
  [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  public static string Take(string path) {
    string said = "";
    EnumWindows((h, p) => {
      uint pid; GetWindowThreadProcessId(h, out pid);
      var name = new StringBuilder(64); GetClassName(h, name, 64);
      if (name.ToString() != "#32770") return true;
      try { if (!string.Equals(System.Diagnostics.Process.GetProcessById((int)pid).MainModule.FileName, path, StringComparison.OrdinalIgnoreCase)) return true; } catch { return true; }
      var text = new StringBuilder(1024); SendMessage(GetDlgItem(h, 0xFFFF), 0x000D, (IntPtr)1024, text);
      said = text.ToString(); PostMessage(h, 0x0010, IntPtr.Zero, IntPtr.Zero); return false;
    }, IntPtr.Zero);
    return said;
  }
}
'@
function Says($what, $program, $text, $seconds = 60) {
  $said = ''
  for ($end = (Get-Date).AddSeconds($seconds); -not $said -and (Get-Date) -lt $end; Start-Sleep -Milliseconds 300) { $said = [Box]::Take($program) }
  Check "$what ($said)" ($said -ceq $text)
}

Push-Location $update
$env:CGO_ENABLED = '0'
foreach ($n in 'testserver', 'pack', 'testphone') { go build -o "$work\$n.exe" "./cmd/$n"; if ($LASTEXITCODE) { throw $n } }
go build -trimpath -ldflags '-s -w -H=windowsgui' -o "$work\update.exe" ./cmd/update; if ($LASTEXITCODE) { throw 'update' }
go build -tags standin -ldflags '-H=windowsgui' -o "$work\node.exe" ./cmd/standin; if ($LASTEXITCODE) { throw 'node' }
go build -o "$work\testapp.exe" ./cmd/testapp; if ($LASTEXITCODE) { throw 'testapp' }
$least = (Get-Content $lock -Raw | ConvertFrom-Json).chromium_min
foreach ($n in 'app', 'bad') {
  $crash = if ($n -eq 'bad') { '-X main.crash=yes' } else { '' }
  go build -ldflags "-H=windowsgui $crash -X 'main.engine=Chrome/$least Electron/45.8.2 '" -o "$work\$n.exe" ./cmd/standin; if ($LASTEXITCODE) { throw 'standin' }
  & "$work\testapp.exe" --exe "$work\$n.exe" --out "$work\$n"; if ($LASTEXITCODE) { throw 'testapp' }
}
Pop-Location

$pub = New-Item -ItemType Directory "$work\pub"
$server = Start-Process "$work\testserver.exe" $pub, "$work\server.cer", 18443 -PassThru
Await 'the server is there' { Test-Path "$work\server.cer" } | Out-Host
Import-Certificate "$work\server.cer" -CertStoreLocation Cert:\LocalMachine\Root | Out-Null
foreach ($c in 'stable', 'trial') { & "$work\testphone.exe" new --out "$work\phone" --product $product --channel $c; if ($LASTEXITCODE) { throw 'testphone' } }
@{ product = $product; name = $name; publisher = $publisher; update_url = 'https://localhost:18443/updates.list'; trusted_phones = (Get-Content "$work\phone\phones-stable.json" -Raw | ConvertFrom-Json)
  desk = 'https://erp.example.com/app'; sign_in_site = 'https://erp.example.com'; approval_url = 'https://erp.example.com/api/method/x.y'; hosts = @('erp.example.com:443=100.64.0.1:443') } |
  ConvertTo-Json -Depth 9 | Set-Content "$work\config.json"
function Approve($version, $more = @(), $kind = '') {
  & "$work\testphone.exe" approve --key "$work\phone\phone.pem" --release "$pub\release-$kind$version.json" --out "$pub\updates$(if ($kind) { '-trial' }).list" @more
  if ($LASTEXITCODE) { throw 'approve' }
}
function Release($version, $app = 'app', $more = @(), $kind = '', $trial = @()) {
  & "$work\pack.exe" build --app "$work\$app" --pages "$update\..\app\pages" --node "$work\node.exe" --node-tags standin --update "$work\update.exe" --config "$work\config.json" --version $version --icons "$update\..\..\..\branding\unformat" --out $pub --engine $lock @trial
  if ($LASTEXITCODE) { throw 'build' }
  Approve $version $more $kind
}
try {
  Release '1.0.0'
  $setup = "$pub\setup-1.0.0.exe"
  $info = (Get-Item $setup).VersionInfo
  Check 'the setup file has its name, publisher and version' ($info.ProductName -eq $name -and $info.CompanyName -eq $publisher -and $info.FileVersion -eq '1.0.0')
  Add-Type -AssemblyName System.Drawing
  Check 'the setup file has the icon' ([Drawing.Icon]::ExtractAssociatedIcon($setup).Width -gt 0)

  # A disk that is too small, in the place of the program's folder; and a setup file with one changed byte.
  $disk = "$work\small.vhdx"
  New-Item -ItemType Directory $root | Out-Null
  function DiskScript($lines) { $lines | Set-Content "$work\disk.txt"; diskpart /s "$work\disk.txt" | Out-Host; if ($LASTEXITCODE) { throw 'diskpart' } }
  DiskScript "create vdisk file=`"$disk`" maximum=64", "select vdisk file=`"$disk`"", 'attach vdisk', 'create partition primary', 'format fs=exfat quick', "assign mount=`"$root`""
  try {
    $p = Start-Process $setup -PassThru; $null = $p.Handle
    Says 'the disk is full at the setup' $setup 'The disk is full. Nothing was changed.'
    $p.WaitForExit(30000) | Out-Null
    Check 'and nothing was changed' ($p.ExitCode -eq 1 -and -not (Pointer) -and -not (Test-Path "$root\versions\*") -and -not (Test-Path $entry) -and (Get-Content "$root\update.log" -Raw) -match 'setup 1\.0\.0 disk_full')
    $env:WC_SMALL_DISK = $root
    Push-Location $update; go test -count=1 -v -run 'TestAFullDisk$' ./internal/wcu | Tee-Object -Variable tested | Out-Host; $bad = $LASTEXITCODE; Pop-Location
    Check 'a disk without one free byte: a start, and an update' (-not $bad -and "$tested" -match '--- PASS: TestAFullDisk')
  } finally {
    $env:WC_SMALL_DISK = $null
    DiskScript "select vdisk file=`"$disk`"", 'select partition 1', "remove mount=`"$root`"", 'detach vdisk'
    Remove-Item $root
  }
  $bytes = [IO.File]::ReadAllBytes($setup); $at = (Get-Item $setup).Length - 2MB; $bytes[$at] = $bytes[$at] -bxor 1
  [IO.File]::WriteAllBytes("$work\damaged.exe", $bytes)
  $p = Start-Process "$work\damaged.exe" -PassThru; $null = $p.Handle
  Says 'a damaged setup file' "$work\damaged.exe" 'The file is damaged. Nothing was changed.'
  $p.WaitForExit(30000) | Out-Null
  Check 'and it installed nothing' ($p.ExitCode -eq 1 -and -not (Test-Path $root))
  # As after a download that broke off: alone in a folder, where nothing may be written. Its mark is at the end.
  New-Item -ItemType Directory "$work\got" | Out-Null
  foreach ($missing in 10, 2MB) {
    Copy-Item $setup "$work\got\cut.exe" -Force
    $f = [IO.File]::OpenWrite("$work\got\cut.exe"); $f.SetLength($f.Length - $missing); $f.Close()
    $p = Start-Process "$work\got\cut.exe" -PassThru; $null = $p.Handle
    Says "a setup file without its last $missing bytes" "$work\got\cut.exe" 'The file is damaged. Nothing was changed.'
    $p.WaitForExit(30000) | Out-Null
    Check 'and it wrote nothing' ($p.ExitCode -eq 1 -and -not (Test-Path $root) -and @(Get-ChildItem "$work\got" -Force).Count -eq 1)
  }

  runas /machine:amd64 /trustlevel:0x20000 "`"$setup`" --quiet"   # an ordinary user's rights
  Await 'installed and started' { (Apps).Count -eq 1 -and (Starts).Count -eq 1 }
  Check "it runs without administrator rights ($(@(Starts)[0]))" (@(Starts)[0] -eq '1.0.0 [a user]')
  Await 'the entry in the list of installed apps' { (Get-ItemProperty $entry -ErrorAction SilentlyContinue).DisplayVersion -eq '1.0.0' }
  $e = Get-ItemProperty $entry
  Check 'its name, publisher, place and removal' ($e.DisplayName -eq $name -and $e.Publisher -eq $publisher -and $e.InstallLocation -eq $root -and $e.UninstallString -eq "`"$root\wc.exe`" --remove")
  Check 'the autostart' ((Get-ItemProperty $run).$product -eq "`"$root\wc.exe`" --autostart")
  $lnk = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
  Check 'the Start menu entry' ((Test-Path $link) -and $lnk.TargetPath -eq "$root\wc.exe")
  $folder = (New-Object -ComObject Shell.Application).Namespace((Split-Path $link))
  Check "the entry carries the app's Windows id" ($folder.ParseName((Split-Path $link -Leaf)).ExtendedProperty('System.AppUserModel.ID') -eq $product)

  # Windows takes the name above a notification, on a pinned icon and in its search from the app that has the process's id.
  Await 'the name Windows gives to that id, as on notifications' { @((New-Object -ComObject Shell.Application).Namespace('shell:AppsFolder').Items() | Where-Object Path -eq $product).Name -eq $name }
  foreach ($f in 'wc.exe', 'versions\1.0.0\wc.exe', 'versions\1.0.0\wc-node.exe', 'versions\1.0.0\update.exe') {
    $i = (Get-Item "$root\$f").VersionInfo
    Check "the file properties of $f" ($i.FileDescription -eq $name -and $i.ProductName -eq $name -and $i.CompanyName -eq $publisher -and $i.FileVersion -eq '1.0.0')
  }

  Updater '1.0.0' 'check'; Check 'nothing new' ($answer.result -eq 'none')
  $status = Get-Content "$root\update-status.json" -Raw | ConvertFrom-Json
  Check "the status file ($($status | ConvertTo-Json -Compress))" ($status.version -eq '1.0.0' -and $status.channel -eq 'stable' -and $status.reason -eq 'ok' -and $status.last_good)
  Start-Sleep 2      # a serial counts in whole seconds
  Approve '1.0.0' @('--paused')
  Updater '1.0.0' 'check'
  Check 'paused, without a new version' ($answer.result -eq 'none' -and (Test-Path "$root\paused.json") -and (Get-Content "$root\update-status.json" -Raw | ConvertFrom-Json).paused)
  Release '1.9.0' 'app' @() 'trial-' @('--trial', '--trial-phones', "$work\phone\phones-trial.json")
  Updater '1.0.0' 'check'; Check 'a trial beside the release is not offered' ($answer.result -eq 'none')
  $p = Start-Process "$pub\setup-trial-1.9.0.exe" '--quiet' -PassThru; $null = $p.Handle; $p.WaitForExit(60000) | Out-Null
  Check "a trial's setup file changes nothing here" ($p.ExitCode -eq 1 -and (Pointer).current -eq '1.0.0' -and @(Get-ChildItem "$root\versions").Count -eq 1)
  Release '1.1.0' 'app' @('--paused-below', '1.1.0')
  Updater '1.0.0' 'check'; Check 'the update is ready' ($answer.result -eq 'ready' -and $answer.version -eq '1.1.0')
  Check 'the pause stays until it runs' (Test-Path "$root\paused.json")
  Check 'the app still runs, with its helpers' ((Apps).Count -eq 1 -and (Helpers '1.0.0').Count -eq 4)
  $held = [IO.File]::Open("$root\versions\1.1.0\resources\app.asar", 'Open', 'Read', 'None')
  $clock = [Diagnostics.Stopwatch]::StartNew()
  $env:WC_UPDATE_ANSWER = '1'      # as this app asks; the switch below is asked for as by an app from before
  Updater '1.0.0' 'apply'
  $env:WC_UPDATE_ANSWER = $null
  $took = $clock.Elapsed.TotalSeconds
  while ($clock.Elapsed.TotalSeconds -lt 10) { Start-Sleep -Milliseconds 200 }
  $held.Close()
  Check "a file held for 10 seconds: the app hears a no ($took s)" ($took -gt 1.5 -and $took -lt 30 -and -not [Box]::Take("$root\versions\1.0.0\update.exe"))
  Check 'the app is still open, nothing is switched, and the update still waits' ($ended -eq 13 -and $answer.code -eq 'file_in_use' -and (Pointer).current -eq '1.0.0' -and (Apps).Count -eq 1 -and (Test-Path "$root\update-ready.json"))
  Updater '1.0.0' 'apply'
  Await 'the new version runs, the old one is kept' { $p = Pointer; $p.current -eq '1.1.0' -and $p.previous -eq '1.0.0' -and @(Starts)[-1] -like '1.1.0*' -and (Apps).Count -eq 1 }
  Check 'nothing of the old version runs beside it' ((Helpers '1.0.0').Count -eq 0)
  Await 'it came up: no longer on trial' { -not (Pointer).trial }
  Check 'and no longer paused' (-not (Test-Path "$root\paused.json"))
  Check 'the list of installed apps follows' ((Get-ItemProperty $entry).DisplayVersion -eq '1.1.0')

  Release '1.2.0' 'bad' @('--paused-below', '1.1.0')
  Updater '1.1.0' 'check'
  Updater '1.1.0' 'apply'
  Says 'a version that does not start: the starter says that the earlier one is back' "$root\wc.exe" 'The update did not work. The earlier version is back.' 90
  Await 'after two starts that failed the previous version is back' { (Pointer).current -eq '1.1.0' -and @(Starts)[-1] -like '1.1.0*' -and (Apps).Count -eq 1 }
  Check 'exactly two tries' (@(Starts | Where-Object { $_ -like '1.2.0*' }).Count -eq 2)
  Updater '1.1.0' 'check'; Check 'it is not offered again' ($answer.result -eq 'none')
  Release '1.2.1' 'bad' @('--paused-below', '1.1.0')
  Updater '1.1.0' 'check'
  $tries = (Starts).Count
  $p = Start-Process "$root\versions\1.1.0\update.exe" 'apply', '--quiet' -PassThru; $null = $p.Handle; $p.WaitForExit(60000) | Out-Null
  Await 'the same without anybody at the PC: the earlier version is back' { (Starts).Count -eq $tries + 3 -and (Pointer).current -eq '1.1.0' -and (Apps).Count -eq 1 }
  Start-Sleep 5
  Check 'and no box waits for somebody' (-not [Box]::Take("$root\wc.exe") -and -not @(Get-CimInstance Win32_Process -Filter "Name = 'wc.exe'" | Where-Object ExecutablePath -eq "$root\wc.exe"))

  Start-Sleep 2      # the status file counts in whole seconds
  $list = [IO.File]::ReadAllBytes("$pub\updates.list")
  Add-Content "$pub\updates.list" ' '
  Updater '1.1.0' 'check'; Check 'a changed list is refused, as damaged' ($answer.code -eq 'list_damaged' -and $ended -eq 12)
  $status = Get-Content "$root\update-status.json" -Raw | ConvertFrom-Json
  Check "the status file says so ($($status | ConvertTo-Json -Compress))" ($status.version -eq '1.1.0' -and $status.reason -eq 'list_damaged' -and $status.last_good -lt $status.last_try)

  & "$work\testphone.exe" new --out "$work\thief" --product $product --channel stable
  & "$work\testphone.exe" approve --key "$work\thief\phone.pem" --release "$pub\release-1.2.0.json" --out "$pub\updates.list" | Out-Null
  Updater '1.1.0' 'check'; Check 'an update approved on a phone that does not count is refused' ($answer.code -eq 'approval_unknown')

  $renamed = "$([Environment]::GetFolderPath('Programs'))\ERP Desktop 2.lnk"
  $config = Get-Content "$work\config.json" -Raw | ConvertFrom-Json; $config.name = 'ERP Desktop 2'; $config | ConvertTo-Json -Depth 9 | Set-Content "$work\config.json"
  [IO.File]::WriteAllBytes("$pub\updates.list", $list)
  Release '1.3.0' 'app' @('--too-old-after', '2020-01-31')
  Updater '1.1.0' 'check'
  Check 'too-old.json names the day' ((Get-Content "$root\too-old.json" -Raw | ConvertFrom-Json).after -eq '2020-01-31')
  Apps | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
  Await 'the app has ended' { (Apps).Count -eq 0 }
  Check 'it left helpers behind, as after a crash' ((Helpers '1.1.0').Count -eq 4)
  cmd /c (Get-ItemProperty $run).$product      # what Windows does after the sign-in
  Await 'the autostart finishes the update' { @(Starts)[-1] -like '1.3.0*--autostart' -and (Pointer).previous -eq '1.1.0' }
  Check 'what was left has ended' ((Helpers '1.1.0').Count -eq 0)
  Await 'a new name reaches the Start menu and the list' { (Test-Path $renamed) -and -not (Test-Path $link) -and (Get-ItemProperty $entry).DisplayName -eq 'ERP Desktop 2' }
  Await 'only two versions are kept' { Updater '1.3.0' 'check' | Out-Null; @(Get-ChildItem "$root\versions").Count -eq 2 }

  (Start-Process $setup '--quiet' -PassThru).WaitForExit(60000) | Out-Null
  Start-Sleep 3
  Check 'an old setup file changes nothing' ((Pointer).current -eq '1.3.0')

  Stop-Process $server.Id; $server.WaitForExit()
  Updater '1.3.0' 'check'; Check 'no network' ($answer.code -eq 'network' -and $ended -eq 11 -and (Pointer).current -eq '1.3.0')

  cmd /c (Get-ItemProperty $entry).UninstallString
  Await 'the folder is gone' { -not (Test-Path $root) }
  Await 'the entry is gone' { -not (Test-Path $entry) }
  Check 'the autostart is gone' (-not (Get-ItemProperty $run).$product)
  Check 'the Start menu entry is gone' (-not (Test-Path $link) -and -not (Test-Path $renamed))
  Await 'the remover deleted itself' { -not (Test-Path "$env:TEMP\wc-remove-*") } 90
  'everything passed'
} finally { Stop-Process $server.Id -ErrorAction SilentlyContinue }
