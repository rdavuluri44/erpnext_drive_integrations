# Installing the Windows client on a PC

**Status:** draft, applies when built (P198; not tried on a real PC yet) · **Owner of this SOP:** admin ·
**Last reviewed:** 27 December 2026

## Purpose

The setup asks nothing and needs no administrator rights, so what can go wrong is before and after it: a wrong file, a PC
that cannot sign in by phone, or a code approved for the wrong person. Until the program carries a Windows signature it goes
**on test PCs only**.

## Who

The person who uses the PC, signed in to Windows as themselves. The admin gives them the setup file and approves the PC.

## When

A person gets the Windows client; a new or reinstalled PC; a second person starts using the same PC (each Windows user
installs it once).

## Steps

1. **Check the PC:** Windows 11, version 23H2 or newer (Settings, System, About); about 1 GB free; Bluetooth on (Settings,
   Bluetooth & devices). A desktop without Bluetooth gets a USB adapter first.
2. **The admin gives the setup file** `setup-<version>.exe` from the place named in the private companion, never by mail
   or chat, and its SHA-256 from the release record. Compare: `Get-FileHash <file>` in PowerShell. Different: stop, tell the
   operator.
3. **Sign in to Windows as the person**, not as an administrator: the program belongs to the Windows user who runs the setup.
4. Run the setup file. The program is not signed for Windows, so Windows may warn about an unknown publisher: go on only on a
   test PC and only after step 2 matched. If Windows asks for an administrator's password, stop: it should not.
5. The window opens and shows a code. The PC makes its signing key now, in its security chip if it has a working one. The admin approves it: [approving](thin-client-approval.md), section A2.
6. The person signs in with their phone. Windows may ask once whether the app may use passkeys: Yes.
7. **Try it with the person:** Close puts the window away and the taskbar brings it back; one page prints; one download arrives
   in Drive, Personal, Downloads; Ctrl and the key above Tab switches the apps, Ctrl+Tab the tabs, Alt+Space opens the command box; "Lock" in the person's menu locks Windows.
   Say it now: **F5 and Alt+F4 do nothing,** on purpose, and there is only one window. Restart the PC once: the program is on the taskbar again by itself.
8. Pinning to the taskbar is the person's choice: right-click the taskbar icon. Windows allows no program to do it alone.

**Removing it:** Windows Settings, Apps, Installed apps, the program, Uninstall. The program and its data go; the person's
files are in Drive and stay. If a support session on this PC matters for an open case, copy its record first
([support viewing](windows-client-support-viewing.md)). **Then the admin removes the PC's device** from the private network
([devices](private-network-devices.md)): removing the program does not do it.

**Repair:** run the same setup file again. An older setup file changes nothing.

## Checks

- The device in Devices has the tag `tag:desktopclient` and an expiry date.
- The list of approved clients shows the kind of key. A PC with a chip that shows the other kind: note it, and look in the PC's firmware settings whether
  the TPM is on and ready. Work goes on either way.
- The setup file is of the present list of phones that approve updates. After a day `overview` shows a last check for this PC. A PC that never had a good
  check raises an alert only after 7 days: look for it here.
- After a restart the program is on the taskbar and no window opened by itself.

## Record

Person, PC name, device name (`wc-` and eight characters), version and date, in the device list of the private companion.

## When it goes wrong

- **"This file was blocked" for a file from one of our own sites:** it is of a type that is never saved, for example a shortcut (guide [the Windows client](../guides/desktop-client.md), section 4). Its sender sends the document itself
  instead. Do not look for a way round.
- **The PC asks for a code again although nobody removed it:** its chip was cleared, or it was set up anew. Approve it again after a call with the person.
- **"This program is not set up on this PC."** The settings in the package are missing or wrong: a new package from the
  operator.
- **"The program could not start."** Restart; then run the setup file again; then send `engine.log` and `app.log` from the
  program's `data` folder to the operator. They hold no password and no page's text.
- **"The disk is full."** Free some space, then start it again.
- **"The file is damaged. Nothing was changed."** Fetch the setup file again and compare its SHA-256. If it says so again, tell the operator.
- **"The program is still open. Restart the PC."** or **"An update is running. Try again in a minute."** Do that, then start the setup file again.
- **"This Windows is too old."** Update Windows to 11 23H2 or newer first.
- **"The update did not work. The earlier version is back."** The person can go on working. Tell the operator the version; it is not offered to this PC again.
- **Nothing happens after the setup:** `update.log` in `%LOCALAPPDATA%\Programs\<product>` ends with a code; its meaning is in
  the [updater's README](../../integrations/desktop-client/update/README.md).
- **"Phone sign-in is not available on this PC right now."** No Bluetooth: an adapter.
- **It stays on "Starting" or "Waiting for the network":** check the internet connection, then that the control server is up.

## Private companion

Where the setup file and its SHA-256 are, which PCs are test PCs, the list of devices.
