# Builds wc.dll and puts the package together. Needs Visual Studio's C++ tools, CMake, Ninja and Python.
#   build.ps1 -Work C:\an\empty\folder   ->   <Work>\package
# A deployment gives its own -Name, -Icons (PNG files up to 256 pixels) and -Config (config.json).
param(
  [Parameter(Mandatory)][string]$Work,
  [string]$Version = '0.1.0',
  [string]$Name = 'WC',
  [string[]]$Icons = @(16, 32, 48, 192 | ForEach-Object { "$PSScriptRoot\..\..\..\..\branding\unformat\favicon-$_.png" }),
  [string]$Config
)
$ErrorActionPreference = 'Stop'
$app = Split-Path $PSScriptRoot
$cef = python "$PSScriptRoot\get_cef.py" "$Work\cef"
if ($LASTEXITCODE) { throw 'CEF was not fetched' }

# The compiler's settings of a "x64 Native Tools" window.
$vs = & "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
cmd /c "`"$vs\VC\Auxiliary\Build\vcvars64.bat`" >nul && set" | ForEach-Object { if ($_ -match '^([^=]+)=(.*)$') { Set-Item "env:$($Matches[1])" $Matches[2] } }

New-Item -ItemType Directory -Force "$Work\icon" | Out-Null
python "$PSScriptRoot\make_ico.py" "$Work\icon\wc.ico" @Icons
if ($LASTEXITCODE) { throw 'no icon' }

cmake -S $app -B "$Work\build" -G Ninja -DCMAKE_BUILD_TYPE=Release "-DCEF_ROOT=$cef" "-DWC_VERSION=$Version" "-DWC_NAME=$Name" "-DWC_ICON=$Work/icon/wc.ico"
if ($LASTEXITCODE) { throw 'cmake failed' }
cmake --build "$Work\build"
if ($LASTEXITCODE) { throw 'the build failed' }
& "$Work\build\unit.exe"
if ($LASTEXITCODE) { throw "a unit test failed ($LASTEXITCODE)" }

# What only the checks' own build may have. That build has to show all four, or this would look for the wrong words.
function Switches($dll) {
  $text = [Text.Encoding]::Latin1.GetString([IO.File]::ReadAllBytes("$Work\build\$dll"))
  $wide = { param($s) [Text.Encoding]::Latin1.GetString([Text.Encoding]::Unicode.GetBytes($s)) }
  @('fake-device', (& $wide 'WC_PAUSE_WAIT'), (& $wide 'WC_TOGETHER'), (& $wide 'WC_HOLD_CHAT') | Where-Object { $text.Contains($_, [StringComparison]::Ordinal) }).Count
}
if (Switches 'wc.dll') { throw 'wc.dll has a switch of the checks' }
if ((Switches 'wc-fake-media.dll') -ne 4) { throw 'the look for the switches of the checks finds too few' }

$out = New-Item -ItemType Directory -Force "$Work\package"
Copy-Item "$cef\Release\bootstrap.exe" "$out\wc.exe"
Copy-Item "$Work\build\wc.dll" $out
python "$PSScriptRoot\brand.py" "$out\wc.dll" "$out\wc.exe"
if ($LASTEXITCODE) { throw 'wc.exe did not get its name and icon' }
if ($Config) { Copy-Item $Config "$out\config.json" }
if (Test-Path "$app\pages") {
  New-Item -ItemType Directory -Force "$out\pages" | Out-Null
  Get-ChildItem "$app\pages" -File | Where-Object Extension -in '.html', '.css', '.js', '.svg' | Copy-Item -Destination "$out\pages"
}
foreach ($f in 'chrome_elf.dll', 'd3dcompiler_47.dll', 'dxcompiler.dll', 'libcef.dll', 'v8_context_snapshot.bin', 'vk_swiftshader.dll', 'vk_swiftshader_icd.json', 'vulkan-1.dll') { Copy-Item "$cef\Release\$f" $out }
foreach ($f in 'chrome_100_percent.pak', 'chrome_200_percent.pak', 'resources.pak', 'icudtl.dat') { Copy-Item "$cef\Resources\$f" $out }
New-Item -ItemType Directory -Force "$out\locales" | Out-Null
Copy-Item "$cef\Resources\locales\en-US.pak" "$out\locales"
# The licences of what is in it: ours, CEF's and everything Chromium lists. The node's and the updater's: notices.ps1.
New-Item -ItemType Directory -Force "$out\licences" | Out-Null
Copy-Item "$app\..\..\..\LICENSE" "$out\licences\LICENSE.txt"
Copy-Item "$cef\LICENSE.txt" "$out\licences\CEF-LICENSE.txt"
Copy-Item "$cef\CREDITS.html" "$out\licences\CEF-CREDITS.html"

# No Visual C++ files are needed: our code links the static runtime.
$needs = @(dumpbin /nologo /dependents "$out\wc.dll" | Select-String '\.dll' | ForEach-Object { $_.Line.Trim() })
"wc.dll needs: $($needs -join ', ')"
if ($needs -match 'vcruntime|msvcp|api-ms-win-crt') { throw 'wc.dll needs the Visual C++ files' }
