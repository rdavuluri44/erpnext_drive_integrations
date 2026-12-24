# Checking a PC before installing the thin client

**Status:** draft, applies when built (P293): built and unit-tested; on production once the thin-client update carrying
it is released · **Owner of this SOP:** admin · **Last reviewed:** 17 December 2026

## Purpose

An install of the thin client next to Windows fails when the PC cannot take it: its disk is behind Intel RST, Windows'
disk is locked by BitLocker or has no room, the PC starts the old (BIOS) way, or it has no network the thin client can
use. "Check this PC" on the stick's start menu (called "Check PC compatibility to install Thin Client alongside your OS"
before the P296 update) finds this out first, in about a minute, without changing the PC, and
says in plain words what to change. When all is fine it goes straight on to the install in the same session. The full
result goes to the administrator with the PC's support report once the PC is approved.

Owner, 17 December 2026: "lets build a 'verify compatibility of this pc to run thinclient as an installed beside your
windows' ... this could avoid failed runs"; "include virtualization support and multiple desks in the report also. if
all goes nice, you let me install in the same session".

## Who

- **IT at the PC** (or the person setting it up): starts the check, reads the result, makes the change it names or
  installs.
- **The admin:** approves the PC as for any new PC, reads the full result in its support report, decides on what the
  person at the PC cannot change.

## When

- Before installing the thin client next to Windows on a PC.
- After an install next to Windows failed, before trying again.

## Steps

1. Plug a current thin-client stick into the PC and start the PC from it; hold **Space** while the PC starts, press Enter on the one line that shows ("Started from: USB stick" or "Started from: this PC (installed thin client)"; on an old BIOS PC Space opens the menu at once).
   Pick **Check this PC** in the start menu (P296).
2. Wait for the result ("Checking this PC… about one minute.").
3. Read the result:
   - **"This PC is ready."** Press **I** to install next to Windows: the install screens follow (choose the disk, type
     INSTALL), as "Install the thin client on this PC". The new PC shows its approval code at its first start. Or press
     Enter to restart and install later.
   - **"This PC can run the thin client from the stick, but it can't be installed next to Windows yet: ..."** Do what
     the reason says, then check again:
     - *Intel RST:* switch the storage mode to AHCI in the BIOS. **Windows may not start after this** unless it was
       prepared for it (Safe Mode once, or the maker's steps): ask the admin first.
     - *only N GB free next to Windows:* make room inside Windows (Disk Management, "Shrink Volume" on C:), or run
       `install.cmd` from the stick's TC_INSTALL drive inside Windows, which takes the room from C: itself.
     - *BitLocker is on:* turn it off in Windows first, or install from Windows with `install.cmd` (it suspends
       BitLocker for one restart); keep the recovery key at hand.
     - Any other reason: tell the admin.
   - **"No disk was found inside it. ..."** The PC runs the thin client from the stick only; tell the admin (a disk
     may be hidden by the firmware's storage mode, or the PC has none).
   - **"This PC can't run the thin client: ..."** Plug in a network cable or a USB Wi-Fi adapter, then check again.
   - **"Virtualization is switched off in this PC's BIOS. Switch it on to run more than one desk."** (on any result;
     owner, 18 December 2026) Switch on virtualization (Intel VT-x or AMD-V / SVM) in the PC's firmware settings
     when the PC is meant to run more than one desk, then check again.
4. Every result ends "The full result goes to your administrator once this PC is approved." Nothing else is needed at
   the PC. To let the admin see the full result, start the thin client from the same stick and have the PC approved
   (the stick sends it with its support report).
5. **The admin** reads `== Check PC compatibility to install Thin Client alongside your OS` in the PC's support report (or, over SSH on the thin client started from that
   stick, `cat /run/thinclient-data/check-pc.txt`) and keeps what matters with the work item in the private records.

## What is checked and recorded

- On the screen: only the result and its reasons. In `check-pc.txt` on the stick (the last check) and `check-pc.log`
  (one line per check): the start mode, Secure Boot, TPM, the disk controllers and their mode, each disk with its free
  space and what the install could do on it, BitLocker, virtualization, memory, the desks it could run, the graphics
  outputs, Wi-Fi, the wired cards and their cable, Bluetooth, and tc-diag's hardware, storage, disks, boot and Windows
  sections. No passwords, no network names.
- The desks the PC could run (P281's rules: virtualization, memory, the monitors it can drive) are in the full result
  only, for the admin; the screen does not show them (owner, 18 December 2026).

## When it goes wrong

| What happens | What it means | Next step |
|:--|:--|:--|
| No "Check this PC" line in the menu | The stick has an update from before P296 (then the line is the older "Check PC compatibility ..."), or the PC started from its own disk | Let the stick update (start it normally once), or use a newer stick |
| The result says "no network found" but a cable is in | The card has no driver in this system, or the cable or port is dead | Try another port or a USB adapter; the admin reads the wired cards in the full result |
| "Install next to Windows" leads to a screen that refuses the disk | The disks changed between the check and the install | Restart, check again; tell the admin |
| The admin's report has no `== Check PC compatibility to install Thin Client alongside your OS` part | The PC was not started from the same stick afterwards, or not approved yet | Start the thin client from that stick; approve it |

## Related

- Guide: [Thin clients](../guides/thin-clients.md), section 14.
- Module: `integrations/thinclient/README.md`, "Check PC compatibility to install Thin Client alongside your OS": what the screen says.
- SOPs: [Approving a thin client](thin-client-approval.md), [Looking inside a thin client](thin-client-look-inside.md).
- Work item: P293.

Written with AI assistance (Claude Code).
