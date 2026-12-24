# Puts a release together: the app's package + the pages + wc-node.exe + the updater + a deployment's settings.
#   build.ps1 -App <Work>\package -Config <private profile>\config.json -Version 1.2.3 -Out C:\an\empty\folder
#             [-Logo logo.svg] [-Icons folder with favicon-*.png] [-Node wc-node.exe] [-Key wc-update.pem]
#             [-ExpiresDays 60] [-TooOldAfter 2027-01-31]
# -> <Out>\wc-1.2.3.zip, and with -Key also <Out>\updates.list and <Out>\setup-1.2.3.exe.
# The settings, a client's logo and icons, and the key come from outside this repository. Without -Key nothing is signed
# (a build machine); sign later, on the operator's computer: "pack sign", see the README.
param([Parameter(Mandatory)][string]$App, [Parameter(Mandatory)][string]$Config, [Parameter(Mandatory)][string]$Version,
  [Parameter(Mandatory)][string]$Out, [string]$Logo = '', [string]$Icons = '', [string]$Node = '', [string]$Key = '',
  [int]$ExpiresDays = 60, [string]$TooOldAfter = '')
$ErrorActionPreference = 'Stop'
$module = Split-Path $PSScriptRoot
if (-not $Icons) { $Icons = "$module\..\..\branding\unformat" }
function Full($p) { if ($p) { $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($p) } else { '' } }
$App = Full $App; $Config = Full $Config; $Out = Full $Out; $Logo = Full $Logo; $Icons = Full $Icons; $Node = Full $Node; $Key = Full $Key
function Need($what) { if ($LASTEXITCODE) { throw "$what failed" } }
$work = Join-Path ([IO.Path]::GetTempPath()) "wc-build-$([guid]::NewGuid().ToString('N'))"
New-Item $work -ItemType Directory | Out-Null
$env:CGO_ENABLED = '0'; $env:GOOS = 'windows'; $env:GOARCH = 'amd64'
try {
  if (-not $Node) {
    Push-Location "$module\node"
    try { go build -mod=readonly -trimpath -ldflags '-s -w' -o "$work\wc-node.exe" .; Need 'the node' } finally { Pop-Location }
    $Node = "$work\wc-node.exe"
  }
  Push-Location $PSScriptRoot
  try {
    go build -mod=readonly -trimpath -ldflags '-s -w -H=windowsgui' -o "$work\update.exe" ./cmd/update; Need 'the updater'
    go build -mod=readonly -trimpath -o "$work\pack.exe" ./cmd/pack; Need 'pack'
  } finally { Pop-Location }
  $more = @(); if ($Logo) { $more = '--logo', $Logo }
  & "$work\pack.exe" build --app $App --pages "$module\app\pages" --node $Node --update "$work\update.exe" --config $Config --version $Version --icons $Icons --out $Out @more
  Need 'the package'
  if ($Key) {
    $more = @(); if ($TooOldAfter) { $more = '--too-old-after', $TooOldAfter }
    & "$work\pack.exe" sign --package "$Out\wc-$Version.zip" --key $Key --expires-days $ExpiresDays --out $Out @more
    Need 'the signature'
  }
} finally { Remove-Item $work -Recurse -Force }
