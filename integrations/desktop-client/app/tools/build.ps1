# The unit tests, then the package (tools/package.py). Needs Python and Node.js; no compiler.
#   build.ps1 -Work C:\a\folder [-Name N] [-Version 1.2.3] [-Icons ...] [-Config config.json]   ->   <Work>\package
# -Checks also makes what the end-to-end checks need, with Visual Studio's C++ tools: <Work>\package-checks and <Work>\build.
param(
  [Parameter(Mandatory)][string]$Work,
  [string]$Version = '0.1.0',
  [string]$Name = 'WC',
  [string[]]$Icons,
  [string]$Config,
  [switch]$Checks
)
$ErrorActionPreference = 'Stop'
$app = Split-Path $PSScriptRoot
node --test "$app\tests\unit\*.test.js"
if ($LASTEXITCODE) { throw 'a unit test failed' }
$more = @('--work', $Work, '--name', $Name, '--version', $Version)
if ($Config) { $more += '--config', $Config }
if ($Icons) { $more += @('--icons') + $Icons }
python "$PSScriptRoot\package.py" @more
if ($LASTEXITCODE) { throw 'no package' }
if (-not $Checks) { return }
python "$PSScriptRoot\package.py" @more --checks
if ($LASTEXITCODE) { throw "no package for the checks" }
$vs = & "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
New-Item -ItemType Directory -Force "$Work\build" | Out-Null
foreach ($one in @(@('node', 'node-standin'), @('update', 'update-standin'))) {
  cmd /c "`"$vs\VC\Auxiliary\Build\vcvars64.bat`" >nul && cl /nologo /std:c++17 /EHsc /O1 /MT /DUNICODE /D_UNICODE /DWIN32_LEAN_AND_MEAN /Fo`"$Work\build\$($one[1]).obj`" /Fe`"$Work\build\$($one[1]).exe`" `"$app\tests\e2e\$($one[0]).cc`" ws2_32.lib"
  if ($LASTEXITCODE) { throw "$($one[1]) was not built" }
}
