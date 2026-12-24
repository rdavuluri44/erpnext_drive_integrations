# Removing Windows or Linux from a thin-client PC

**Status:** draft, applies when released (P266; built and unit-tested 16 December 2026; from a stick since the P274
update, owner 16 December 2026: "agreed. add it to this update") · **Owner of this SOP:** operator · **Last reviewed:**
16 December 2026

## Purpose

A PC that has the thin client next to Windows (or Linux) can drop that other system from **a thin-client stick's** start
menu: **"Remove Windows (keep the thin client)"** (P296, owner 18 December 2026; named after the system found: "Remove
Linux (keep the thin client)"; two of a kind keep their own names, "Remove Windows 10 (keep the thin client)"). Before
P296 the line read "Remove Windows from this PC". It erases that system and everything stored in it, for good; the thin client stays and
keeps working, with its approval and settings. Whether the other system and its files are still needed is a person's
decision that no code can make, so this SOP exists (owner, 15 December 2026: "this is such a dangerous task. pl add
multiple warnings.. atleast make the user type ERASE two times. tell him this can't be undone").

Use "Remove the installed thin client" (the same stick menu; "Remove the thin client from this PC" before P296)
instead when the PC should go back to Windows only.

Since P296 the stick's start menu (Space while the PC starts, then Enter on "Started from: USB stick") looks at the PC
itself when it opens, so the "normal start first" of step 1 is no longer needed with a stick on the P296 update.

Since the P274 update (owner, 16 December 2026) both "Remove" lines are on the stick's menu only, and only on a PC
with the thin client next to another system; the PC's own menu no longer offers them (it shows Thin Client · Windows ·
Make a new stick · Reset this thin client). The stick learns what the PC has at a normal start on it, so it is started
once before (step 1). Replaced: until then the lines were on the PC's own menu (P266, 15 December 2026).

## Who

- **Operator** (IT or support): checks, backs up, runs the removal, checks the restart.
- **The PC's last user or their manager:** confirms in writing that nothing more is needed from the other system.

## When

When a PC set up next to Windows is to be a thin client only, for example after its users have moved all their files
to the Drive.

## Before you start

1. Ask the PC's last user or their manager whether anything on Windows is still needed (files, a program, a licence
   key). Record their answer and the date in the PC's support ticket.
2. Copy what is still needed to the Drive (start Windows from the start menu: hold Space, press Enter on the one line,
   choose "Windows": it starts once, at the next start).
3. Note the PC's name and its version (`thinclient-stick status` in the support report).

## Steps

1. Put a thin-client stick in (one of the company's, on the current version) and start the PC from it (the PC's boot
   menu, or the stick first in the boot order). Let it start normally once: after about two minutes (a minute and a
   half after the first-start page or the kiosk shows) its menu knows this PC's systems. The stick changes nothing on
   the PC's disk at that start (P274: it uses only its own partitions).
2. Restart the PC from the stick and hold **Space** until the one line "Started from: USB stick" shows; press Enter.
   Choose **"Remove Windows (keep the thin client)"** (the line names the system to be removed; with two systems, check
   it is the right one).
3. Read the warning; type **ERASE** and press Enter. Read the last check; type **ERASE** again and press Enter. Any
   other answer, or Enter alone, stops with nothing changed.
4. Wait about a minute ("Removing Windows… Don't switch off the PC."). On **"Done. Windows is removed."** take the
   stick out and press Enter: the PC restarts into the thin client from its own disk.
5. After the restart, check that the thin client is approved and works, and (after a minute and a half, once the start
   is marked good) that the start menu shows only **Thin client · Reset this thin client · Make a new stick**.
6. Record in the ticket: date, PC, version, what was removed, who agreed.

## What it removes and keeps

- Removed: the system's partition; with the last Windows also the disk's recovery and reserved partitions, Windows'
  boot files and its firmware start entry. For Linux: its own partitions, its boot folder and start entry.
- Kept: the thin client's partitions, settings, approval and saved Wi-Fi. Other data partitions (a D: drive) are not
  removed. The freed space stays unused.

## When it goes wrong

- **"Windows could not be removed. The thin client still works."**: press Enter; the PC restarts into the stick's start
  menu. Take the stick out and restart. Send a support report: the reason is in it (`make-stick.log`). Partitions that changed since the
  menu was written, a mounted partition or a disk without GPT stop the removal before anything is changed; a failure
  half-way may have removed part of the system (the other system will then no longer start).
- **The stick's menu has no "Remove" line:** the stick has not started normally on this PC yet (step 1), the thin
  client is not installed on this PC, or no other system was found on it. Start it normally once and try again.
- **The menu still shows "Windows" after the removal:** the menu is rewritten at the first good start (a minute and a
  half after the kiosk is up); restart once more.
- **The wrong system was removed:** it cannot be undone. Restore from the user's backup.

Written with AI assistance (Claude Code).
