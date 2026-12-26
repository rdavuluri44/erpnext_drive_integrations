# A copy of all company files or the database, made on the server

**Status:** in use from the owner's decision of 26 December 2026 (P398) · **Owner of this SOP:** owner · **Last reviewed:** 26 December 2026

The rules are in the guide [the owner and the administrators](../guides/owner-and-administrators.md).

## Purpose

Nobody downloads a backup or the archive of all private files in a browser. The nightly backup runs by itself and needs nobody. What is left is a
rare copy made by hand on the server, for example to move to another system. Two people decide on it, and it is written down.

**No program enforces this:** whoever has full access to the server can copy anything. That is why it is an SOP.

## Who

- **Administrator who asks:** writes the reason.
- **Second administrator:** agrees or refuses. Never the same person. Where there is only one administrator, the owner decides; on a
  test system with one person, that person writes the reason and goes on.
- **Operator:** makes the copy, only after both names are in the record.

## When

Moving to another system, or a repair that cannot use the nightly backup. **Not for:** a backup (it runs by itself), a restore
([full restore](full-restore.md)), or an auditor's or a legal request: open the few files that are needed, one by one.

## Steps

1. The administrator writes: the reason, what is copied, where it goes, who receives it, and the day it is deleted.
2. The second administrator reads it, asks why less would not do, and writes "agreed" or "refused" with name and time.
3. The operator makes the copy, encrypted, and only of what was agreed. It goes straight to the agreed place, never through a private laptop,
   mail or chat. The password travels another way than the copy.
4. The operator deletes what is left on the server.
5. On the agreed day the receiver deletes the copy, and the administrator who asked checks it.

## Checks

- The record has both names before the time of the copy.
- Nothing of the copy is left on the server.
- After the agreed day the copy is gone.

## Record

In the private operations records: reason, content, place, receiver, both names with times, the operator, when it was made and when it was
deleted. No passwords.

## When it goes wrong

- **The second administrator cannot be reached:** wait, or ask the owner. No copy is so urgent that one person decides.
- **A copy was made without the second name:** tell the owner at once, write it down as an incident, find every copy and delete it.
- **A copy is lost or went to the wrong person:** the same, and the owner decides whom to inform.
