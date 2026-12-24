# Turning an old PC into a thin client

**Status:** draft, applies when released (P233; built and tried on virtual PCs, 13 December 2026) · **Owner of this
SOP:** operator · **Last reviewed:** 13 December 2026

> **P296 (owner, 18 December 2026):** the line **"Erase this PC and install the thin client only"** is on the stick's
> start menu (our own menu: Space while the stick starts, then Enter on "Started from: USB stick"; on an old BIOS PC
> Space opens it at once), on UEFI and BIOS PCs, whenever a PC disk has something on it. It is not shown on a blank PC
> ("Install the thin client on this PC" takes the whole disk there, with the same screens) and never on a start from the
> PC's own disk. The screens and the two ERASE confirmations are unchanged.

## Purpose

An old office PC that runs the kiosk well (for example a Windows 7 PC from around 2010 on an MBR disk) is turned into a
thin client that starts from its own disk, so it needs no stick plugged in for good. The stick's hidden menu line
**"Erase this PC and install the thin client only"** erases one of the PC's own disks and writes a fresh thin client onto
it with the stick's own layout. It erases **everything** on that disk (Windows, programs, files): a person decides that
the PC's old system and files are no longer needed, and backs them up first. No code can decide that, so this SOP exists.

Use "Install on this PC (keep Windows)" instead when the PC's own system must stay (it adds the thin client beside Windows or Linux,
never erases). Use this procedure when the PC is to be a thin client only, and always for an old BIOS PC with an MBR
disk, which "Install on this PC (keep Windows)" does not touch.

## Who

- **Operator** (IT or the administrator): backs up, runs the erase, checks the first start.
- **Administrator:** approves the PC's code at its first start, as for any new stick.
- **The PC's last user or their manager:** confirms that nothing more is needed from the old disk.

## When

When an old PC is given a new life as a thin client, or a PC set up this way must be set up again (see "When it goes
wrong").

## Before you start: back up

1. Ask the PC's last user what on it is still needed (documents, desktop, downloads, mail files, browser bookmarks), and
   copy it to their Drive or to the office's file store. Check the copy opens.
2. Note anything the PC did that is not personal (a printer it shared, a licence, a program only it had). Tell the
   administrator before going on.
3. Record in the device record that the PC's old system is to be erased, with the date and who confirmed it.
4. Have a current stick (written from the current download, or made with "Make a new stick"). Its version is what the
   PC gets.

## Steps

1. Plug the stick into the PC and start it from the stick (an old BIOS PC: USB first in the BIOS setup's boot order,
   see "An old BIOS PC" in the [thin-client image SOP](thin-client-image.md)).
2. Hold **Space** while the stick starts, press Enter on "Started from: USB stick" (on an old BIOS PC the start menu
   opens at once) and choose **"Erase this PC and install the thin client only"** (after "Install the thin client on this
   PC", or, when the thin client is installed on the PC, after the Remove lines). On a blank disk the line is "Install
   the thin client on this PC" instead: the same screens, under that title.
3. The screen shows the stick's version and its image check ("verified" is expected; "unverified" means the PC starts
   unchecked until its first update online: carry on only if no current stick is at hand).
4. The screen lists the PC's **internal** disks only (the stick and every USB disk are never listed): each with its
   model, size, partition table, what is on it ("Windows", the name of a Linux, "Windows (BitLocker)") and its
   partitions. Check the model and size against the PC. A disk with a reason after it ("too small", "in use",
   "read-only") cannot be chosen.
5. Type the disk's number.
6. Choose the erase:
   - **Quick erase** (Enter or 1, the default): the partition table and every file system's signature are removed and
     the thin client is written over them. A few minutes. Old files could still be recovered with special tools from
     the parts of the disk the thin client does not use (most of a large disk). Enough when the disk held nothing
     confidential, or when the PC stays in the office.
   - **Full erase** (2): every block of the disk is overwritten with zeros first (or erased by the disk itself, where it
     can: eMMC and some SSDs), with the progress and an estimate on the screen. About 1 to 2 hours for a 250 GB hard disk
     from 2010; the PC must stay on. Use it when the disk held personal or confidential data (HR, accounts, mail).
7. Read the line "Erase: …" and type **ERASE** (capital letters). Anything else stops with nothing changed.
8. The screen shows each step and ends with "The thin client is on this PC's disk: version …, image check on it:
   verified" and the boot line: on a UEFI PC "The PC now starts the thin client first." (since 19 December 2026; the
   boot entry's number and name are in the log); on a BIOS PC "no firmware boot entry is needed". If it fails after
   the disk was erased, the screen says "It did not work. The disk has already been erased. Start the PC from the
   stick again and choose the same line once more.": do that.
9. **Take the stick out**, then press Enter. The screen waits until the stick is out: the PC's disk and the stick have
   the same partition names, and the thin client must not see both.
10. The PC restarts from its own disk and shows its **approval code**. Approve it as for any new stick (step 8 of "A
    USB stick that joins the private network" in the [thin-client image SOP](thin-client-image.md)). On an old BIOS PC,
    put the internal disk first in the BIOS boot order if it still tries USB first.

## Checks

- The PC starts with no stick in, and the support report after the first start says `system: verified`, the version,
  `start: BIOS` or `start: UEFI`, and `vault lock:` (a TPM 2.0 seal, or the hardware IDs).
- The PC keeps starting after a restart, and takes the next update like any thin client (the support report shows the
  new version a day after it is published).
- **The TPM note.** A PC with a **TPM 2.0** (switched on in its firmware) seals the thin client's saved state to what
  started it (P224): the strong lock. A PC with only a **TPM 1.2** (most office PCs from 2008 to 2015), or none, cannot
  seal: its saved state is locked with the PC's hardware IDs instead, which is weaker (someone who reads those IDs and
  copies the disk could start the copy as this PC). A PC whose maker left the IDs empty keeps no saved state at all and
  asks for approval at every start (P227). That is accepted for old PCs (P221); record "TPM 1.2" or "no TPM" in the
  device record, and keep such PCs where the office can see them. If the firmware has a TPM 2.0 that is switched off,
  switch it on before step 1.
- The disk's own serial number does not count among the PC's IDs (it is the thin client's own disk), so a PC that had
  few IDs before may now be "weak": the support report says so.

## Record

- The device record: the PC (model, serial), "erased and installed (quick/full)", the date, who confirmed the backup,
  the version, the TPM (2.0, 1.2 or none), BIOS or UEFI.
- The stick's own `make-stick.log` notes the run ("erase and install (quick): version … -> <disk model, size,
  serial>: written"); the support report of the stick sends it at the stick's next normal start.

## When it goes wrong

- **No disk is offered:** each internal disk's reason is on the screen. "too small": the thin client needs about 7 GB;
  "in use": a swap or volume the start-up switched on, or a disk held by a volume manager (take the disk out of the
  RAID or volume group in the old system first, or use a full erase from another tool); "its sectors are 4096 bytes":
  this disk cannot start the BIOS way, use another PC.
- **A disk you expected is missing:** a USB disk, an SD card or a disk the PC calls removable is never listed. An
  internal disk behind a RAID controller may show as one disk with the controller's name.
- **"Stopped: the image check refused this slot":** the stick was changed or damaged: do not use it, tell the
  administrator (an incident).
- **"Stopped" during the erase or the writing:** the disk is now neither the old system nor the thin client. Start
  again from step 1 (choose the same disk). If it stops again at the same place, the disk is failing: replace it.
- **"The stick was not taken out":** the PC restarts anyway. If it starts from the stick, take it out and restart.
- **The PC does not start from its own disk** ("No operating system", "no bootable device"): check the BIOS boot order
  (the internal disk first). Some old BIOSes want an active partition entry; for those, write the disk again from a
  stick made with `--pmbr-active` (stick_in_container.sh), as for "An old BIOS PC". On a UEFI PC, choose the entry
  named after the thin client in the firmware's boot menu (F12, F11 or Esc at power-on).
- **The PC must be set up again** (it no longer starts at all; a failed update alone falls back by itself): start it
  from a stick and choose this line again. Because the PC's disk and the stick share their partition names, the
  stick's start may use the system on the PC's disk instead of its own; the screen then says "this start uses the thin
  client on an internal disk, not the stick" and does not offer that disk (the running system is never erased). This
  version has no way around it: tell the administrator, who has the disk wiped with another tool (any Linux live stick:
  `wipefs -a` on the disk) before this procedure is run again.
- **Something went wrong after the old disk was erased:** the old system is gone; restore the backup onto the person's
  new place of work (their Drive), not onto this PC.

## Private companion

None: no site, host or person is named here. The device record is in the private operations repository.

AI assistance: written with Claude Code.
