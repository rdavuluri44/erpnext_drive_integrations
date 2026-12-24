# A trial of installing, updating and going back without administrator rights. Not the installer: that is chosen later.
# Every version gets its own folder; "current" is a link to one of them, so an update never writes over a running program.
#   try-install.ps1 -Version 0.0.1            copies out\app and makes it current
#   try-install.ps1 -Version 0.0.1 -Back      makes a version that is already there current again
#   try-install.ps1 -Remove                   removes the programs; the person's data folder stays
param([string]$Version = '', [string]$Source = "$PSScriptRoot\out\app", [string]$Root = "$env:LOCALAPPDATA\Programs\wc-trial", [switch]$Back, [switch]$Remove)
$ErrorActionPreference = 'Stop'
$current = Join-Path $Root 'current'

function Unlink { if (Test-Path $current) { [IO.Directory]::Delete($current, $false) } }    # the link only, never what it points to
if ($Remove) {
    if (Get-Process wc-shell -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$Root\*" }) { throw 'it is running' }
    if ((Split-Path $Root -Leaf) -ne 'wc-trial') { throw 'not the trial folder' }
    Unlink
    if (Test-Path $Root) { Remove-Item $Root -Recurse -Force }
    return
}
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw 'a version like 0.0.1 is needed' }
$target = Join-Path $Root $Version
if (-not $Back) {
    if (Test-Path $target) { throw 'this version is already there' }
    $part = "$target.part"
    if (Test-Path $part) { Remove-Item $part -Recurse -Force }
    New-Item $Root -ItemType Directory -Force | Out-Null
    Copy-Item $Source $part -Recurse
    Rename-Item $part $target                                        # half a copy never carries the version's name
}
if (-not (Test-Path (Join-Path $target 'wc-shell.exe'))) { throw 'this version is not there' }
Unlink
New-Item $current -ItemType Junction -Value $target | Out-Null
"current is $Version"
