# First sign-in on the test PC: OpenSSH server (key sign-in for the host), no sleep. Written with AI assistance (Claude).
$ErrorActionPreference = 'Continue'
Start-Transcript -Path C:\ProgramData\winvm-firstlogon.log -Append | Out-Null
$src = Split-Path -Parent $MyInvocation.MyCommand.Path
$msi = Get-ChildItem $src -Filter 'OpenSSH-Win64*.msi' | Select-Object -First 1
if ($msi) {
  Copy-Item $msi.FullName C:\ProgramData\openssh.msi
  $p = Start-Process msiexec.exe -ArgumentList '/i', 'C:\ProgramData\openssh.msi', '/qn', '/norestart', '/l*v', 'C:\ProgramData\winvm-openssh-msi.log' -Wait -PassThru
  "msiexec exit $($p.ExitCode)"
}
if (-not (Get-Service sshd -ErrorAction SilentlyContinue)) {
  'sshd missing after the MSI: trying the Windows capability (needs the internet)'
  Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
}
New-Item -ItemType Directory -Force C:\ProgramData\ssh | Out-Null
Copy-Item (Join-Path $src 'winvm-host.pub') C:\ProgramData\ssh\administrators_authorized_keys -Force
icacls C:\ProgramData\ssh\administrators_authorized_keys /inheritance:r /grant 'Administrators:F' /grant 'SYSTEM:F'
New-Item -Path HKLM:\SOFTWARE\OpenSSH -Force | Out-Null
New-ItemProperty -Path HKLM:\SOFTWARE\OpenSSH -Name DefaultShell -Value "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -PropertyType String -Force | Out-Null
Set-Service sshd -StartupType Automatic
Restart-Service sshd
if (-not (Get-NetFirewallRule -Name winvm-sshd -ErrorAction SilentlyContinue)) {
  New-NetFirewallRule -Name winvm-sshd -DisplayName 'winvm sshd' -Enabled True -Direction Inbound -Protocol TCP -Action Allow -LocalPort 22 -Profile Any
}
powercfg /change monitor-timeout-ac 0
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
Set-Content C:\ProgramData\winvm-ready.txt (Get-Date).ToString('s')
Stop-Transcript | Out-Null
