# build.ps1 with the real node, and stand-ins for the app: a release is put together and read again. It installs
# nothing and shows nothing. Written with AI assistance (Claude).
$ErrorActionPreference = 'Stop'
$update = Split-Path $PSScriptRoot
$node = Get-Content "$update\..\node\README.md" -Raw
if ($node -match '-tags "\$\(cat ') {   # step 0's command, until the node's branch is merged with this one
  Write-Host '::warning::NOT TESTED: the node on this branch is still the one of step 0; build.ps1 refuses it'
  exit 0
}
# The app's branch brings the real one; until then the test says itself what is pinned.
$lock = "$update\..\app\electron.lock.json"; $made = -not (Test-Path $lock)
$work = Join-Path ([IO.Path]::GetTempPath()) "wc-release-$([guid]::NewGuid().ToString('N'))"
New-Item -ItemType Directory "$work\app" | Out-Null
try {
  if ($made) { '{"version":"45.8.2","chromium":"156.0.8078.159","chromium_min":"156.0.8078.159"}' | Set-Content $lock }
  $least = (Get-Content $lock -Raw | ConvertFrom-Json).chromium_min
  function Engine($version) {
    Push-Location $update
    try {
      go build -ldflags "-H=windowsgui -X 'main.engine=Chrome/$version Electron/45.8.2 '" -o "$work\electron.exe" ./cmd/standin; if ($LASTEXITCODE) { throw 'standin' }
    } finally { Pop-Location }
    & "$work\testapp.exe" --exe "$work\electron.exe" --out "$work\app"; if ($LASTEXITCODE) { throw 'testapp' }
  }
  # the notices that the app's build has to bring, as notices.ps1 names them
  $notices = @([regex]::Matches(([regex]::Match((Get-Content "$update\..\app\tools\notices.ps1" -Raw), "(?m)^foreach \(\`$f in ('LICENSE\.txt'.*?)\)").Groups[1].Value), "'([^']+)'") | ForEach-Object { $_.Groups[1].Value } | Where-Object { $_ -ne 'GO-NOTICES.txt' })
  if ($notices.Count -lt 3) { throw 'which notices does notices.ps1 want?' }
  New-Item -ItemType Directory "$work\app\licences" | Out-Null
  foreach ($f in $notices) { [IO.File]::WriteAllText("$work\app\licences\$f", 'a stand-in ' * 100) }
  Push-Location $update
  try {
    foreach ($n in 'pack', 'testphone', 'testapp') { go build -o "$work\$n.exe" "./cmd/$n"; if ($LASTEXITCODE) { throw $n } }
  } finally { Pop-Location }
  Engine $least
  foreach ($c in 'stable', 'trial') { & "$work\testphone.exe" new --out "$work\phone" --product release-test --channel $c; if ($LASTEXITCODE) { throw 'testphone' } }
  $trial = @{ Trial = $true; TrialPhones = "$work\phone\phones-trial.json" }
  $settings = @{ product = 'release-test'; name = 'ERP Desktop'; publisher = 'Example Publisher Ltd.'; update_url = 'https://updates.example.com/updates.list'
    trusted_phones = (Get-Content "$work\phone\phones-stable.json" -Raw | ConvertFrom-Json); desk = 'https://erp.example.com/app'; approval_url = 'https://erp.example.com/api/method/x.y'
    sign_in_site = 'https://erp.example.com'; control_url = 'https://net.example.com'; hosts = @('erp.example.com:443=100.64.0.1:443') }
  $settings | ConvertTo-Json -Depth 9 | Set-Content "$work\config.json"
  & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.0 -Out "$work\out" | Tee-Object -Variable said
  & "$work\pack.exe" check --setup "$work\out\setup-1.0.0.exe"; if ($LASTEXITCODE) { throw 'the setup file' }
  $code = @($said | Select-String '^Code ([0-9A-HJKMNP-TV-Z]{4}(-[0-9A-HJKMNP-TV-Z]{4}){3})$').Matches.Groups[1].Value
  $list = & "$work\testphone.exe" approve --key "$work\phone\phone.pem" --release "$work\out\release-1.0.0.json" --out "$work\out\updates.list"
  if (-not $code -or $list -notcontains "Code $code" -or $list -notcontains 'release-test 1.0.0') { throw 'the phone does not show the code of the build' }
  Engine '156.0.8078.149'      # known critical flaw: no release, and a trial only when it is asked for
  $refused = $false
  try { & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.1 -Out "$work\out" -Node "$work\pack.exe" } catch { $refused = $true }
  if (-not $refused -or (Test-Path "$work\out\wc-*1.0.1.zip")) { throw 'a wrong node was taken' }
  $node = "$work\wc-node.exe"
  Expand-Archive "$work\out\wc-1.0.0.zip" "$work\made"
  foreach ($f in 'wc.exe', 'wc-node.exe', 'update.exe') {
    $i = (Get-Item "$work\made\$f").VersionInfo
    if ($i.FileDescription -ne 'ERP Desktop' -or $i.ProductName -ne 'ERP Desktop' -or $i.CompanyName -ne 'Example Publisher Ltd.') { throw "$f has not our names" }
  }
  Copy-Item "$work\made\wc-node.exe" $node
  $refused = $false
  try { & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.1 -Out "$work\out" -Node $node } catch { $refused = $true }
  if (-not $refused -or (Test-Path "$work\out\*1.0.1*")) { throw 'a release with an old browser engine was made' }
  & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.1 -Out "$work\out" -Node $node @trial
  & "$work\pack.exe" check --setup "$work\out\setup-trial-1.0.1.exe"; if ($LASTEXITCODE) { throw 'the trial setup file' }
  if ((Get-Content "$work\out\release-trial-1.0.1.json" -Raw | ConvertFrom-Json).channel -ne 'trial') { throw 'a trial build for the release channel' }
  $refused = $false
  try { & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.2 -Out "$work\none" -Node $node -Trial } catch { $refused = $true }
  if (-not $refused -or (Test-Path "$work\none\*")) { throw 'a trial build with the phones of a release was made' }
  Engine $least
  $settings.approval_url = 'https://erp.example.com'
  $settings | ConvertTo-Json -Depth 9 | Set-Content "$work\config.json"
  $refused = $false
  try { & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.1 -Out "$work\out" -Node "$work\pack.exe" } catch { $refused = $true }
  if (-not $refused -or (Test-Path "$work\out\wc-1.0.1.zip")) { throw 'a wrong approval_url was taken' }
  $settings.approval_url = 'https://erp.example.com/api/method/x.y'
  $settings | ConvertTo-Json -Depth 9 | Set-Content "$work\config.json"
  $settings.sign_in_site = 'https://sso.example.com'
  $settings | ConvertTo-Json -Depth 9 | Set-Content "$work\config.json"
  $refused = $false
  try { & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.1 -Out "$work\out" -Node $node } catch { $refused = $true }
  if (-not $refused -or (Test-Path "$work\out\wc-1.0.1.zip")) { throw 'a sign_in_site outside hosts was taken' }
  $settings.sign_in_site = 'https://erp.example.com'
  $settings | ConvertTo-Json -Depth 9 | Set-Content "$work\config.json"
  Set-Content "$work\app\libcef.dll" 'left from before Electron'
  $refused = $false
  try { & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.2 -Out "$work\out" -Node $node } catch { $refused = $true }
  if (-not $refused -or (Test-Path "$work\out\wc-1.0.2.zip")) { throw 'a package with files of CEF was made' }
  Remove-Item "$work\app\libcef.dll"
  Remove-Item "$work\app\licences\$($notices[-1])"
  $refused = $false
  try { & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.2 -Out "$work\out" -Node "$work\pack.exe" } catch { $refused = "$_" -match [regex]::Escape($notices[-1]) }
  if (-not $refused) { throw 'a package without a licence notice was made' }
  'the release is whole, and wrong settings are refused'
  exit 0
} finally { if ($made) { Remove-Item $lock -ErrorAction SilentlyContinue }; Remove-Item $work -Recurse -Force }
