# Builds wc.dll and puts the package together. Needs Visual Studio's C++ tools, CMake, Ninja and Python.
#   build.ps1 -Work C:\an\empty\folder   ->   <Work>\package
param([Parameter(Mandatory)][string]$Work)
$ErrorActionPreference = 'Stop'
$app = Split-Path $PSScriptRoot
$cef = python "$PSScriptRoot\get_cef.py" "$Work\cef"
if ($LASTEXITCODE) { throw 'CEF was not fetched' }

# The compiler's settings of a "x64 Native Tools" window.
$vs = & "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
cmd /c "`"$vs\VC\Auxiliary\Build\vcvars64.bat`" >nul && set" | ForEach-Object { if ($_ -match '^([^=]+)=(.*)$') { Set-Item "env:$($Matches[1])" $Matches[2] } }

cmake -S $app -B "$Work\build" -G Ninja -DCMAKE_BUILD_TYPE=Release "-DCEF_ROOT=$cef"
if ($LASTEXITCODE) { throw 'cmake failed' }
cmake --build "$Work\build"
if ($LASTEXITCODE) { throw 'the build failed' }

$out = New-Item -ItemType Directory -Force "$Work\package"
Copy-Item "$cef\Release\bootstrap.exe" "$out\wc.exe"
Copy-Item "$Work\build\wc.dll" $out
foreach ($f in 'chrome_elf.dll', 'd3dcompiler_47.dll', 'dxcompiler.dll', 'libcef.dll', 'v8_context_snapshot.bin', 'vk_swiftshader.dll', 'vk_swiftshader_icd.json', 'vulkan-1.dll') { Copy-Item "$cef\Release\$f" $out }
foreach ($f in 'chrome_100_percent.pak', 'chrome_200_percent.pak', 'resources.pak', 'icudtl.dat') { Copy-Item "$cef\Resources\$f" $out }
New-Item -ItemType Directory -Force "$out\locales" | Out-Null
Copy-Item "$cef\Resources\locales\en-US.pak" "$out\locales"
Copy-Item "$cef\LICENSE.txt" "$out\CEF-LICENSE.txt"
Copy-Item "$cef\CREDITS.html" "$out\CEF-CREDITS.html"

# No Visual C++ files are needed: our code links the static runtime.
$needs = @(dumpbin /nologo /dependents "$out\wc.dll" | Select-String '\.dll' | ForEach-Object { $_.Line.Trim() })
"wc.dll needs: $($needs -join ', ')"
if ($needs -match 'vcruntime|msvcp|api-ms-win-crt') { throw 'wc.dll needs the Visual C++ files' }
