# Puts a release together: the app's package + the pages + wc-node.exe + the updater + a deployment's settings.
#   build.ps1 -App <Work>\package -Config <private profile>\config.json -Version 1.2.3 -Out C:\an\empty\folder
#             [-Logo logo.svg] [-Icons folder with favicon-*.png] [-Node wc-node.exe] [-Key wc-update.pem]
#             [-ExpiresDays 60] [-TooOldAfter 2027-01-31] [-Trial]
#             with -Key also: -Last <the published updates.list>, or -First when there is none yet (a list in -Out is found)
#             and -LastKey <the old public key> when -Last is signed with a key that the settings no longer name
#             (-LastDiffers: go on although a list of ours in -Out is another one)
# -> <Out>\wc-1.2.3.zip, and with -Key also <Out>\updates.list and <Out>\setup-1.2.3.exe.
# A browser engine older than chromium_min in app\cef.lock.json is refused. -Trial takes it, for our own test PCs only: the
# files are then called wc-trial-, setup-trial- and updates-trial.list, and no PC with a release takes them.
# The settings, a client's logo and icons, and the key come from outside this repository. Without -Key nothing is signed
# (a build machine); sign later, on the operator's computer: "pack sign", see the README.
param([Parameter(Mandatory)][string]$App, [Parameter(Mandatory)][string]$Config, [Parameter(Mandatory)][string]$Version,
  [Parameter(Mandatory)][string]$Out, [string]$Logo = '', [string]$Icons = '', [string]$Node = '', [string]$Key = '',
  [int]$ExpiresDays = 60, [string]$TooOldAfter = '', [switch]$Trial, [string]$Last = '', [switch]$First, [string]$LastKey = '', [switch]$LastDiffers)
$ErrorActionPreference = 'Stop'
$module = Split-Path $PSScriptRoot
if (-not $Icons) { $Icons = "$module\..\..\branding\unformat" }
function Full($p) { if ($p) { $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($p) } else { '' } }
$App = Full $App; $Config = Full $Config; $Out = Full $Out; $Logo = Full $Logo; $Icons = Full $Icons; $Node = Full $Node; $Key = Full $Key; $Last = Full $Last
if ($Key -and -not $Last -and -not $First -and -not (Test-Path "$Out\updates$(if ($Trial) { '-trial' }).list")) {
  throw '-Last <the published list> is needed, so that a pause in it is not lost; -First when there is none yet'
}
function Need($what) { if ($LASTEXITCODE) { throw "$what failed" } }
# The app carries its name and version in itself (Task Manager, Windows' questions): both are given again when it is built.
$says = (Get-Item "$App\wc.exe").VersionInfo; $name = (Get-Content $Config -Raw | ConvertFrom-Json).name
if ($says.FileDescription -and ($says.FileDescription -ne $name -or $says.FileVersion -notlike "$Version*")) {
  throw "wc.exe says $($says.FileDescription) $($says.FileVersion), not $name ${Version}: build the app with -Name and -Version"
}
# How the node is built stands in one place, its README: this takes the command from there, tags and all.
$found = [regex]::Match((Get-Content "$module\node\README.md" -Raw), '(?m)^\s+go build -p 2 -trimpath -tags "\$\(sed s/,(\w+)// (\S+tags\.txt)\)" -ldflags "([^"]+)" -o wc-node\.exe \.\s*$')
if (-not $found.Success) { throw 'the node README has no build command that this script understands' }
$without = $found.Groups[1].Value; $flags = $found.Groups[3].Value
$all = (Get-Content (Join-Path "$module\node" $found.Groups[2].Value) -Raw).Trim() -split ','
if ($all -notcontains $without) { throw "$without is not among the phone's tags" }
$tags = ($all | Where-Object { $_ -ne $without }) -join ','
$work = Join-Path ([IO.Path]::GetTempPath()) "wc-build-$([guid]::NewGuid().ToString('N'))"
New-Item $work -ItemType Directory | Out-Null
$env:CGO_ENABLED = '0'; $env:GOOS = 'windows'; $env:GOARCH = 'amd64'; $env:GOTOOLCHAIN = 'local'
try {
  if (-not $Node) {
    Push-Location "$module\node"
    try { go build -mod=readonly -p 2 -trimpath -tags $tags -ldflags $flags -o "$work\wc-node.exe" .; Need 'the node' } finally { Pop-Location }
    $Node = "$work\wc-node.exe"
  }
  Push-Location $PSScriptRoot
  try {
    go build -mod=readonly -trimpath -ldflags '-s -w -H=windowsgui' -o "$work\update.exe" ./cmd/update; Need 'the updater'
    go build -mod=readonly -trimpath -o "$work\pack.exe" ./cmd/pack; Need 'pack'
  } finally { Pop-Location }
  & "$module\app\tools\notices.ps1" -App $App -Programs $Node, "$work\update.exe" -Sources "$module\node", $PSScriptRoot
  $engine = @('--engine', "$module\app\cef.lock.json"); $kind = ''
  if ($Trial) { $engine += '--trial'; $kind = 'trial-' }
  $more = @(); if ($Logo) { $more = '--logo', $Logo }
  & "$work\pack.exe" build --app $App --pages "$module\app\pages" --node $Node --node-tags $tags --update "$work\update.exe" --config $Config --version $Version --icons $Icons --out $Out @engine @more
  Need 'the package'
  if ($Key) {
    $more = @(); if ($TooOldAfter) { $more = '--too-old-after', $TooOldAfter }
    if ($Last) { $more += '--last', $Last }; if ($First) { $more += '--first' }; if ($LastKey) { $more += '--last-key', $LastKey }; if ($LastDiffers) { $more += '--last-differs' }
    & "$work\pack.exe" sign --package "$Out\wc-$kind$Version.zip" --key $Key --expires-days $ExpiresDays --out $Out @engine @more
    Need 'the signature'
  }
} finally { Remove-Item $work -Recurse -Force }
