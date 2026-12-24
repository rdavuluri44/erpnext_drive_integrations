# Builds the Windows client's shell into out\app: one folder with everything in it, .NET included, that runs from anywhere.
# It opens no window. Needs the .NET SDK named in global.json; no administrator rights.
#   powershell -ExecutionPolicy Bypass -File build.ps1 [-Dotnet C:\path\dotnet.exe] [-Node C:\path\wc-node.exe] [-VcRuntime C:\path\Microsoft.VC145.CRT]
param([string]$Dotnet = "$env:USERPROFILE\.dotnet\dotnet.exe", [string]$Node = '', [string]$VcRuntime = '')
$ErrorActionPreference = 'Stop'
$env:DOTNET_CLI_TELEMETRY_OPTOUT = '1'; $env:DOTNET_NOLOGO = '1'
$out = Join-Path $PSScriptRoot 'out\app'
if (Test-Path $out) { Remove-Item $out -Recurse -Force }

function Run { & $Dotnet @args; if ($LASTEXITCODE -ne 0) { throw "dotnet $($args[0]) failed" } }
Push-Location $PSScriptRoot
try {
    # Locked: a package whose content differs from packages.lock.json stops the build, and so does a known advisory.
    foreach ($p in 'src\Wc.Shell', 'tests\Wc.Core.Tests') { Run restore $p --locked-mode --disable-build-servers }
    Run test 'tests\Wc.Core.Tests' -c Release --no-restore --disable-build-servers
    Run publish 'src\Wc.Shell' -c Release --no-restore --disable-build-servers -o $out
}
finally { Pop-Location }

# The licences ask for their texts to travel with the program.
$cache = Join-Path $env:USERPROFILE '.nuget\packages'
$notices = New-Item (Join-Path $out 'licences') -ItemType Directory
foreach ($id in 'cefsharp.common.netcore', 'chromiumembeddedframework.runtime.win-x64') {
    $folder = Get-ChildItem (Join-Path $cache $id) -Directory | Where-Object { (Select-String -Path "$PSScriptRoot\src\Wc.Shell\packages.lock.json" -Pattern ('"resolved": "' + [regex]::Escape($_.Name) + '"') -Quiet) } | Select-Object -First 1
    Get-ChildItem $folder.FullName -File -Recurse | Where-Object { $_.Name -match '^(LICENSE|CREDITS)' } | ForEach-Object { Copy-Item $_.FullName (Join-Path $notices "$id-$($_.Name)") -Force }
}
if (-not (Get-ChildItem $notices)) { throw 'no licence text found' }

# Microsoft's C++ runtime, which CefSharp needs, beside the program. Only Microsoft's own unchanged files; see the README
# for who may hand them on.
$vc = 'msvcp140.dll', 'vcruntime140.dll', 'vcruntime140_1.dll'
if ($VcRuntime) {
    foreach ($f in $vc) {
        $from = Join-Path $VcRuntime $f
        $signature = Get-AuthenticodeSignature $from
        if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'O=Microsoft Corporation') { throw "$f is not Microsoft's" }
        Copy-Item $from $out
    }
}
else { Write-Warning "without Microsoft's C++ runtime: the program starts only where it is installed" }
if ($Node) { Copy-Item $Node (Join-Path $out 'wc-node.exe') }

# What must hold for a person's PC, where no .NET is installed.
if (Get-ChildItem $out -Recurse -Filter 'CefSharp.BrowserSubprocess.exe') { throw "CefSharp's own subprocess program is in the folder" }
foreach ($f in 'wc-shell.exe', 'coreclr.dll', 'hostfxr.dll', 'libcef.dll', 'CefSharp.BrowserSubprocess.Core.dll') { if (-not (Test-Path (Join-Path $out $f))) { throw "missing $f" } }
$runtime = (Get-Content (Join-Path $out 'wc-shell.runtimeconfig.json') -Raw | ConvertFrom-Json).runtimeOptions
if (-not $runtime.includedFrameworks) { throw 'the folder does not carry its own .NET' }

$size = (Get-ChildItem $out -Recurse -File | Measure-Object Length -Sum)
'{0:N0} MB in {1} files, .NET {2}' -f ($size.Sum / 1MB), $size.Count, $runtime.includedFrameworks[0].version
