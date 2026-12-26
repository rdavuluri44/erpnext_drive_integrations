# Writes the licence notices of the Go programs in the package into <App>\licences, from what is really built into them:
# each program carries the list of its modules and the Go version. Stops when a notice is missing, Electron's and ours too.
#   notices.ps1 -App <package folder> -Programs wc-node.exe, update.exe -Sources <node's folder>, <updater's folder>
# Written with AI assistance (Claude).
param([Parameter(Mandatory)][string]$App, [Parameter(Mandatory)][string[]]$Programs, [Parameter(Mandatory)][string[]]$Sources)
$ErrorActionPreference = 'Stop'
$texts = [ordered]@{}
$go = (go env GOROOT).Trim()
for ($i = 0; $i -lt $Programs.Count; $i++) {
  $said = @(go version -m $Programs[$i]); if ($LASTEXITCODE -or $said.Count -lt 2) { throw "$($Programs[$i]): no list of its modules" }
  $with = ($said[0] -split ': ')[-1].Trim().Split(' ')[0]
  $here = (go env GOVERSION).Trim()
  if ($with -ne $here) { throw "$($Programs[$i]) was built with $with, here is $here" }
  if (-not $texts.Contains("Go $with")) { $texts["Go $with"] = @('LICENSE', 'PATENTS' | ForEach-Object { Get-Content "$go\$_" -Raw }) }
  $modules = @(); $last = $null
  foreach ($line in $said) {
    $f = $line.Trim() -split "`t"
    if ($f[0] -eq 'dep') { $modules += , @($f[1], $f[2]) }
    elseif ($f[0] -eq '=>') { $modules[-1] = @($f[1], $f[2]) }       # another module stands in for it
  }
  Push-Location $Sources[$i]
  try {
    foreach ($m in $modules) {
      $key = "$($m[0]) $($m[1])"
      if ($texts.Contains($key)) { continue }
      $dir = (go mod download -json "$($m[0])@$($m[1])" | ConvertFrom-Json).Dir       # checked against go.sum
      if (-not $dir) { throw "${key}: its source was not found" }
      $files = @(Get-ChildItem $dir -Recurse -File | Where-Object { $_.Name -match '^(LICEN[CS]E|COPYING|NOTICE|PATENTS|COPYRIGHT|UNLICENSE)([.-].*)?$' -and $_.Extension -ne '.go' -and $_.FullName -notmatch '\\testdata\\' } | Sort-Object FullName)
      if (-not ($files | Where-Object { $_.DirectoryName -eq (Get-Item $dir).FullName })) { throw "${key}: it has no licence file" }
      $texts[$key] = @($files | ForEach-Object { "[$($_.FullName.Substring($dir.Length + 1) -replace '\\', '/')]`n" + (Get-Content $_.FullName -Raw) } )
    }
  } finally { Pop-Location }
}
$to = New-Item -ItemType Directory -Force "$App\licences"
$all = foreach ($key in $texts.Keys) { ('=' * 80); $key; ('=' * 80); $texts[$key]; '' }
$all -join "`n" | Set-Content "$to\GO-NOTICES.txt" -Encoding utf8
foreach ($f in 'LICENSE.txt', 'ELECTRON-LICENSE.txt', 'CHROMIUM-LICENSES.html', 'GO-NOTICES.txt') {
  if (-not (Test-Path "$to\$f") -or (Get-Item "$to\$f").Length -lt 1000) { throw "licences\$f is missing" }
}
"licences: Go and $($texts.Count - 1) modules, $([int]((Get-Item "$to\GO-NOTICES.txt").Length / 1KB)) KB"
