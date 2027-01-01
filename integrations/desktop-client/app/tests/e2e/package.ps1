# The whole release, with the real app and the real node: built, approved with a test phone made here, installed as an ordinary
# user, started, updated and removed. GitHub's throw-away Windows only.   package.ps1 <work folder of build.ps1> <empty work folder>
# Written with AI assistance (Claude).
param([Parameter(Mandatory)][string]$Built, [Parameter(Mandatory)][string]$Work)
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true') { throw 'only on a throw-away build machine' }
$module = (Resolve-Path "$PSScriptRoot\..\..\..").Path
New-Item -ItemType Directory -Force $Work, "$Work\pub", "$Work\pictures" | Out-Null
$product = 'wc-package-test'; $name = 'WC package test'
$root = "$env:LOCALAPPDATA\Programs\$product"
$entry = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$product"
function Log { if (Test-Path "$root\data\app.log") { Get-Content "$root\data\app.log" -Raw } else { '' } }
function Check($what, $ok) { if (-not $ok) { Log | Write-Host; throw "FAIL $what" }; "PASS $what" }
function Await($what, [scriptblock]$is, $seconds = 90) {
  for ($end = (Get-Date).AddSeconds($seconds); (Get-Date) -lt $end; Start-Sleep -Milliseconds 500) { if (& $is) { return "PASS $what" } }
  Get-Content "$root\update.log", "$root\current.json" -ErrorAction SilentlyContinue | Write-Host
  Get-Process wc, wc-node, update -ErrorAction SilentlyContinue | Format-Table Id, Path | Out-String | Write-Host
  Check $what $false
}
function Main($version) { @(Get-Process wc -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq "$root\versions\$version\wc.exe" -and $_.MainWindowHandle -ne 0 }) }
function Ours { @(Get-Process -ErrorAction SilentlyContinue | Where-Object Path -like "$root\*") }
# What the program says of itself at its start: this version, with the settings that lie beside it. Else every check here would be about something else.
function System($version) {
  $sum = (Get-FileHash "$root\versions\$version\config.json" -Algorithm SHA256).Hash.ToLower()
  $said = @([regex]::Matches((Log), 'this system: [^\r\n]*') | ForEach-Object Value)
  Check "it says that $version runs with its settings ($($said[-1]))" ($said.Count -gt 0 -and $said[-1] -ceq "this system: $version, settings $sum")
}
function Picture($file) {
  Add-Type -AssemblyName System.Drawing, System.Windows.Forms
  $s = [Windows.Forms.Screen]::PrimaryScreen.Bounds; $b = New-Object Drawing.Bitmap $s.Width, $s.Height
  [Drawing.Graphics]::FromImage($b).CopyFromScreen(0, 0, 0, 0, $b.Size); $b.Save("$Work\pictures\$file.png")
}

Push-Location "$module\update"
$env:CGO_ENABLED = '0'
foreach ($n in 'testserver', 'testphone') { go build -o "$Work\$n.exe" "./cmd/$n"; if ($LASTEXITCODE) { throw $n } }
Pop-Location
$server = Start-Process "$Work\testserver.exe" "$Work\pub", "$Work\server.cer", 18443 -PassThru
try {
  Await 'the update server is there' { Test-Path "$Work\server.cer" }
  Import-Certificate "$Work\server.cer" -CertStoreLocation Cert:\LocalMachine\Root | Out-Null
  foreach ($c in 'stable', 'trial') { & "$Work\testphone.exe" new --out "$Work\phone" --product $product --channel $c; if ($LASTEXITCODE) { throw 'testphone' } }
  # The example settings, with what this machine can give: no control server is there, so the node cannot connect.
  $config = Get-Content "$module\app\config.example.json" -Raw | ConvertFrom-Json -AsHashtable
  $config.product = $product; $config.name = $name; $config.trusted_phones = Get-Content "$Work\phone\phones-stable.json" -Raw | ConvertFrom-Json
  $config.update_url = 'https://localhost:18443/updates.list'; $config.control_url = 'https://localhost:9'
  $config | ConvertTo-Json -Depth 9 | Set-Content "$Work\config.json"
  function Approve($version, $more = @()) {
    & "$Work\testphone.exe" approve --key "$Work\phone\phone.pem" --release "$Work\pub\release-$kind$version.json" --out "$Work\pub\$list" @more
    if ($LASTEXITCODE) { throw 'the approval' }
  }
  function Release($version, $more = @()) {
    pwsh -NoProfile -File "$module\app\tools\build.ps1" -Work $Built -Version $version -Name $name | Out-Null; if ($LASTEXITCODE) { throw 'the app' }
    & "$module\update\build.ps1" -App "$Built\package" -Config "$Work\config.json" -Version $version -Out "$Work\pub" @trial
    Approve $version $more
  }
  # An engine older than chromium_min makes no release; a trial build has the same parts, but its own names and list.
  $lock = Get-Content "$module\app\electron.lock.json" -Raw | ConvertFrom-Json
  $old = [version]$lock.chromium -lt [version]$lock.chromium_min
  $trial = if ($old) { @{ Trial = $true; TrialPhones = "$Work\phone\phones-trial.json" } } else { @{} }
  $kind = if ($old) { 'trial-' } else { '' }; $list = "updates$(if ($old) { '-trial' }).list"
  $wrong = $false
  try { & "$module\update\build.ps1" -App "$Built\package" -Config "$Work\config.json" -Version 1.0.0 -Out "$Work\none" } catch { $wrong = "$_" -match 'wc.exe says' }
  Check 'an app built under another name is refused' $wrong
  Release '1.0.0'
  if ($old) {
    $said = pwsh -NoProfile -File "$module\update\build.ps1" -App "$Built\package" -Config "$Work\config.json" -Version 1.0.0 -Out "$Work\refused" 2>&1 | Out-String
    $no = $LASTEXITCODE -ne 0 -and $said -match 'REFUSED: the browser engine is Chromium' -and -not (Test-Path "$Work\refused\*")
    if (-not $no) { $said | Write-Host }
    Check 'the same build without -Trial is refused for its engine, and leaves no file' $no
  }
  Get-ChildItem "$Work\pub" | ForEach-Object { "{0}  {1:N1} MB  sha256 {2}" -f $_.Name, ($_.Length / 1MB), (Get-FileHash $_).Hash.ToLower() }

  runas /machine:amd64 /trustlevel:0x20000 "`"$Work\pub\setup-${kind}1.0.0.exe`" --quiet"      # an ordinary user's rights
  Await 'installed and started as an ordinary user' { (Main '1.0.0').Count -eq 1 } 180
  System '1.0.0'
  Await 'the real node is started and its state arrives' { (Log) -match 'node: (starting|lost|needs_approval|failed)' }
  "the node says, without a control server: $([regex]::Matches((Log), 'node: .*') | ForEach-Object Value | Select-Object -Unique | Join-String -Separator '; ')"
  Check 'the node accepts the settings' ((Log) -notmatch 'bad_config')
  Await 'the start page is shown' { (Log) -match 'page: start' }
  Start-Sleep 6; Picture 'package-1-start'
  python "$PSScriptRoot\rights.py" (Main '1.0.0')[0].Id; if ($LASTEXITCODE) { throw 'FAIL every page process is sandboxed' }
  $v = (Main '1.0.0')[0].MainModule.FileVersionInfo
  Check "the program has its name and version ($($v.FileDescription), $($v.FileVersion))" ($v.FileDescription -eq $name -and $v.FileVersion -like '1.0.0*')

  Release '1.1.0' @('--too-old-after', '2020-01-31')
  $p = Start-Process "$root\versions\1.0.0\update.exe" check -RedirectStandardOutput "$Work\answer.json" -PassThru; $null = $p.Handle; $p.WaitForExit(120000) | Out-Null
  Check "the update is ready ($(Get-Content "$Work\answer.json" -Raw))" ((Get-Content "$root\update-ready.json" -Raw | ConvertFrom-Json).version -eq '1.1.0')
  # The person presses "Update now" while another program holds a file of the new version; then once more without it.
  Await 'the running app is too old' { (Log) -match 'page: too-old' } 240
  $app = (Main '1.0.0')[0].Id
  $held = [IO.File]::Open("$root\versions\1.1.0\resources\app.asar", 'Open', 'Read', 'None')
  python "$PSScriptRoot\press.py" $app 'Update now' 'The program is still open. Restart the PC.'; Check 'a file is held: the app says so' (-not $LASTEXITCODE)
  Start-Sleep 12; Picture 'package-1b-held'
  python "$PSScriptRoot\press.py" $app '-' 'The program is still open. Restart the PC.'
  Check 'the app is still open and shows it' (-not $LASTEXITCODE -and (Main '1.0.0').Count -eq 1 -and (Main '1.0.0')[0].Id -eq $app -and (Test-Path "$root\update-ready.json"))
  $held.Close()
  python "$PSScriptRoot\press.py" $app 'Try again' '-'; Check 'Try again' (-not $LASTEXITCODE)
  Await 'the new version runs' { (Main '1.1.0').Count -eq 1 -and (Main '1.0.0').Count -eq 0 } 180
  Await 'it came up: no longer on trial' { -not (Get-Content "$root\current.json" -Raw | ConvertFrom-Json).trial }
  System '1.1.0'
  Check 'nothing of the old one runs' (@(Ours | Where-Object Path -like "$root\versions\1.0.0\*").Count -eq 0)
  Picture 'package-2-updated'

  # A pause reaches the running program at its first look, 2 minutes after its start; the version with the fix then installs
  # by itself, at the app's next look at the files (every 15 minutes), and the window stays put away.
  Approve '1.1.0' @('--paused')
  Await 'the pause reaches the running program' { (Log) -match 'page: paused' } 240
  Start-Sleep 3; Picture 'package-3-paused'
  (Main '1.1.0')[0].CloseMainWindow() | Out-Null
  Await 'Close puts it away' { (Log) -match '(?s)page: paused.*window: put away' } 20
  Release '1.2.0' @('--paused-below', '1.2.0')      # a list without a pause would end it at once, as after a false alarm
  $p = Start-Process "$root\versions\1.1.0\update.exe" check -PassThru; $null = $p.Handle; $p.WaitForExit(120000) | Out-Null
  Check 'the version with the fix is ready, and it is still paused' ((Test-Path "$root\update-ready.json") -and (Test-Path "$root\paused.json"))
  Await 'it installs by itself' { (Main '1.2.0').Count -eq 1 -and (Main '1.1.0').Count -eq 0 } 1020
  Await 'and ends the pause' { -not (Test-Path "$root\paused.json") -and -not (Get-Content "$root\current.json" -Raw | ConvertFrom-Json).trial }
  System '1.2.0'
  $new = ((Log) -split 'start: 1\.2\.0')
  Check 'started once, put away as before, and not paused' ($new.Count -eq 2 -and $new[1] -match 'window: put away' -and $new[1] -notmatch 'page: paused|window: in front')

  cmd /c (Get-ItemProperty $entry).UninstallString
  Await 'removed: no folder, no process' { -not (Test-Path $root) -and (Ours).Count -eq 0 }
  Check 'no entry left' (-not (Test-Path $entry))
  'the whole package passed'
} finally { Stop-Process $server.Id -ErrorAction SilentlyContinue }
