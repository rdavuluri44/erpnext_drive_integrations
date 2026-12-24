@echo off
rem Set up the thin client on this Windows PC (P195): runs install-thinclient.ps1 as administrator with this build's
rem fingerprint (the SHA-256 of SHA256SUMS), written in here when the bundle was built (owner, 8 December 2026).
rem Compare the fingerprint below with the one in the release record or the administrator's message.
set SUMS=@SUMS@
net session >nul 2>&1
if errorlevel 1 (
  echo Asking Windows for administrator rights...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
echo Bundle fingerprint: %SUMS%
rem P296 (owner, 18 December 2026): PowerShell's own error text never reaches the screen. The script shows its one
rem failure text itself and ends with code 2; code 1 means PowerShell stopped before or outside the script (a wrong
rem argument, a damaged file): its error went to install-errors.log, and the general failure text and its one next
rem step are shown here.
if not exist "%ProgramData%\ThinClient" mkdir "%ProgramData%\ThinClient"
rem PowerShell's error output goes to a file of its own while it runs, and is added to install-errors.log after: the
rem scripts write that log themselves, and a file cmd holds open for the redirection refused their lines (P296, 19
rem December 2026: a removal that stopped on a Windows 11 PC left install-errors.log empty).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-thinclient.ps1" -SumsSha256 %SUMS% 2>"%ProgramData%\ThinClient\install-stderr.tmp"
set TCRC=%ERRORLEVEL%
type "%ProgramData%\ThinClient\install-stderr.tmp" >> "%ProgramData%\ThinClient\install-errors.log" 2>nul
del "%ProgramData%\ThinClient\install-stderr.tmp" 2>nul
if %TCRC% EQU 1 (
  echo [thin client] It did not work. Nothing was changed.
  echo [thin client] Run install.cmd again, or tell IT.
)
echo.
pause
