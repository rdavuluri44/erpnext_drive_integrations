THIN CLIENT ON AN OFFICE DESKTOP, WITHOUT A STICK (P195, P218)

Written with AI assistance (Claude). Full steps: docs/sop/thin-client-image.md, "Office desktop without a stick".

This is the TC_INSTALL drive of a thin-client stick (P218): plug the stick into a running PC and this folder shows as
a drive. The installers run from here; nothing needs copying. Windows keeps this drive read-only. On a Linux PC see
linux/README.txt. A PC without a system, or with unallocated space, can also be set up from the stick itself: hold
Shift while the stick starts and choose "Install on this PC".

What it does
- Takes 4 GB from the end of C: for one partition (TC_DATA; 2 GB when C: cannot give 4 GB, with a note). Nothing on
  C: is changed.
- Puts the signed boot files on the EFI partition and a boot entry first, named in the bundle's boot-name file
  (the deployment's own name). A menu offers that name (starts after a few seconds), "Windows" and any other system
  the PC has (found at each start).
- At the first start the screen shows a code: the administrator approves the PC on the private network's server.

Before you start
1. Back up anything important on the PC. Have the BitLocker recovery key at hand (Microsoft account or IT record).
2. Sign in to Windows as an administrator. Close other programs.

Set up
1. Plug in the stick and open its TC_INSTALL drive (or a copy of this whole folder).
2. Right-click install.cmd and choose "Run as administrator". It runs install-thinclient.ps1 with this build's
   fingerprint (the SHA-256 of SHA256SUMS, written into install.cmd when the bundle was built). Compare the
   fingerprint it prints with the one in the release record or the administrator's message: install.cmd sits in
   the same folder, so on its own it catches a damaged copy, not a changed one.
   (By hand: PowerShell as administrator, Set-ExecutionPolicy -Scope Process Bypass, then
   .\install-thinclient.ps1 -SumsSha256 <fingerprint>.)
   The setup also turns off Windows' Fast startup, so the Wi-Fi card works in the thin client; the uninstall puts
   it back. If a step fails, the script undoes what it made and stops: the PC is as before.
3. Take the stick out and restart. The thin client starts. Give the code on the screen to the administrator.

Upgrade a PC that already has the thin client
- Run install.cmd from a current stick's TC_INSTALL drive as administrator, as above. It shows
  "Installed: X . This bundle: Y" and 1 Upgrade, 2 Remove, 3 Cancel.
- Upgrade copies the new version next to the one in use, replaces the boot files and the menu, and the next start
  tries the new version. If it does not start twice, the PC goes back to the version before by itself. No new
  approval: the PC keeps its vault. A TC_DATA smaller than 4 GB is made 4 GB first when C: can give the room (its
  files wait on C: for a moment; if it stops part-way, run install.cmd again and choose Upgrade).
- Remove asks for REMOVE typed and runs uninstall-thinclient.ps1 (below).
- Removed with the stick instead (start the PC from the stick, hold Shift, "Remove from this PC")? Then C: and Fast
  startup were left as they were: run .\uninstall-thinclient.ps1 (or install.cmd) in Windows afterwards to finish.
- PCs set up with this bundle or later also take new versions over the network by themselves, like the sticks.

Undo
- Start Windows (choose "Windows" in the menu), then as administrator, from the TC_INSTALL drive:
  .\uninstall-thinclient.ps1
  It removes the boot entry, the task and the boot files, wipes TC_DATA (its files overwritten and deleted, then
  Windows' cipher /w over its free space; a few minutes), deletes it and gives the space back to C:. If the wipe
  fails it stops before deleting TC_DATA and says so: run it again, or tell IT.

If something goes wrong
- BitLocker asks for the recovery key: type it in. The script suspends BitLocker for one restart, but some PCs still ask.
- The PC goes straight to Windows: Secure Boot may refuse the boot files. In the PC's firmware setup allow
  "Microsoft 3rd-party UEFI CA" (sometimes "Allow Microsoft UEFI CA"), or use a stick.
- The setup stopped part-way (power cut, crash): start Windows and run .\uninstall-thinclient.ps1; it undoes only
  what was made.
- After a Windows update the PC starts Windows again: start Windows once; a task puts the thin client first again.
