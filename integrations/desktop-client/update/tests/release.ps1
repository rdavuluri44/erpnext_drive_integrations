# build.ps1 with the real node, and stand-ins for the app: a release is put together, signed and read again. It installs
# nothing and shows nothing. Written with AI assistance (Claude).
$ErrorActionPreference = 'Stop'
$update = Split-Path $PSScriptRoot
$node = Get-Content "$update\..\node\README.md" -Raw
if ($node -match '-tags "\$\(cat ') {   # step 0's command, until the node's branch is merged with this one
  Write-Host '::warning::NOT TESTED: the node on this branch is still the one of step 0; build.ps1 refuses it'
  exit 0
}
$work = Join-Path ([IO.Path]::GetTempPath()) "wc-release-$([guid]::NewGuid().ToString('N'))"
New-Item -ItemType Directory "$work\app" | Out-Null
try {
  $least = (Get-Content "$update\..\app\cef.lock.json" -Raw | ConvertFrom-Json).chromium_min
  function Engine($version) { [IO.File]::WriteAllText("$work\app\libcef.dll", "chromium-$version", [Text.Encoding]::Unicode) }
  Engine $least
  New-Item -ItemType Directory "$work\app\licences" | Out-Null
  foreach ($f in 'LICENSE.txt', 'CEF-LICENSE.txt', 'CEF-CREDITS.html') { [IO.File]::WriteAllText("$work\app\licences\$f", 'a stand-in ' * 100) }
  Push-Location $update
  try {
    go build -o "$work\pack.exe" ./cmd/pack; if ($LASTEXITCODE) { throw 'pack' }
    foreach ($f in 'wc.exe', 'wc.dll') { go build -ldflags '-H=windowsgui' -o "$work\app\$f" ./cmd/standin; if ($LASTEXITCODE) { throw 'standin' } }
  } finally { Pop-Location }
  $public = (& "$work\pack.exe" keygen --out "$work\keys") -replace '.*"([^"]+)"$', '$1'
  $settings = @{ product = 'release-test'; name = 'ERP Desktop'; publisher = 'Example Publisher Ltd.'; update_url = 'https://updates.example.com/updates.list'
    update_key = $public; desk = 'https://erp.example.com/app'; approval_url = 'https://erp.example.com/api/method/x.y'
    sign_in_site = 'https://erp.example.com'; control_url = 'https://net.example.com'; hosts = @('erp.example.com:443=100.64.0.1:443') }
  $settings | ConvertTo-Json | Set-Content "$work\config.json"
  & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.0 -Out "$work\out" -Key "$work\keys\wc-update.pem" -First
  & "$work\pack.exe" check --setup "$work\out\setup-1.0.0.exe"; if ($LASTEXITCODE) { throw 'the setup file' }
  $refused = $false
  try { & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.1 -Out "$work\none" -Key "$work\keys\wc-update.pem" } catch { $refused = "$_" -match '-Last' }
  if (-not $refused -or (Test-Path "$work\none")) { throw 'a release was made without the last list' }
  Engine '156.0.8078.149'      # known critical flaw: no release, and a trial only when it is asked for
  $refused = $false
  try { & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.1 -Out "$work\out" -Node "$work\pack.exe" } catch { $refused = $true }
  if (-not $refused -or (Test-Path "$work\out\wc-*1.0.1.zip")) { throw 'a wrong node was taken' }
  $node = "$work\wc-node.exe"
  Expand-Archive "$work\out\wc-1.0.0.zip" "$work\made"
  foreach ($f in 'wc.exe', 'wc.dll', 'wc-node.exe', 'update.exe') {
    $i = (Get-Item "$work\made\$f").VersionInfo
    if ($i.FileDescription -ne 'ERP Desktop' -or $i.ProductName -ne 'ERP Desktop' -or $i.CompanyName -ne 'Example Publisher Ltd.') { throw "$f has not our names" }
  }
  Copy-Item "$work\made\wc-node.exe" $node
  $refused = $false
  try { & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.1 -Out "$work\out" -Node $node -Key "$work\keys\wc-update.pem" } catch { $refused = $true }
  if (-not $refused -or (Test-Path "$work\out\*1.0.1*")) { throw 'a release with an old browser engine was made' }
  & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.1 -Out "$work\out" -Node $node -Key "$work\keys\wc-update.pem" -Trial -First
  & "$work\pack.exe" check --setup "$work\out\setup-trial-1.0.1.exe"; if ($LASTEXITCODE) { throw 'the trial setup file' }
  if ((Get-Content "$work\out\updates.list" -Raw) -notmatch '"version": "1.0.0"' -or (Get-Content "$work\out\updates-trial.list" -Raw) -notmatch '"channel": "trial"') { throw 'the lists are mixed up' }
  Engine $least
  $settings.approval_url = 'https://erp.example.com'
  $settings | ConvertTo-Json | Set-Content "$work\config.json"
  $refused = $false
  try { & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.1 -Out "$work\out" -Node "$work\pack.exe" } catch { $refused = $true }
  if (-not $refused -or (Test-Path "$work\out\wc-1.0.1.zip")) { throw 'a wrong approval_url was taken' }
  $settings.approval_url = 'https://erp.example.com/api/method/x.y'
  $settings | ConvertTo-Json | Set-Content "$work\config.json"
  $settings.sign_in_site = 'https://sso.example.com'
  $settings | ConvertTo-Json | Set-Content "$work\config.json"
  $refused = $false
  try { & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.1 -Out "$work\out" -Node $node } catch { $refused = $true }
  if (-not $refused -or (Test-Path "$work\out\wc-1.0.1.zip")) { throw 'a sign_in_site outside hosts was taken' }
  $settings.sign_in_site = 'https://erp.example.com'
  $settings | ConvertTo-Json | Set-Content "$work\config.json"
  $settings.update_key = (& "$work\pack.exe" keygen --out "$work\new") -replace '.*"([^"]+)"$', '$1'
  $settings | ConvertTo-Json | Set-Content "$work\config.json"
  & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.2 -Out "$work\changed" -Node $node -Key "$work\new\wc-update.pem" -Last "$work\out\updates.list" -LastKey $public
  if (-not (Test-Path "$work\changed\updates.list")) { throw 'no release after a change of keys' }
  Remove-Item "$work\app\licences\CEF-CREDITS.html"
  $refused = $false
  try { & "$update\build.ps1" -App "$work\app" -Config "$work\config.json" -Version 1.0.2 -Out "$work\out" -Node "$work\pack.exe" } catch { $refused = "$_" -match 'CEF-CREDITS' }
  if (-not $refused) { throw 'a package without a licence notice was made' }
  'the release is whole, and wrong settings are refused'
  exit 0
} finally { Remove-Item $work -Recurse -Force }
