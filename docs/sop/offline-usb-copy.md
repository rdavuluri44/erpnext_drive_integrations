# The offline copy of the backups (F2)

**Status:** in use from 1 December 2026; protection 3 in [disaster recovery](../disaster-recovery.md) ·
**Owner of this SOP:** owner · **Last reviewed:** 1 December 2026

## Purpose

The backups are on the storage server, protected by versioning and ZFS snapshots that production cannot delete. An
offline copy on a disk kept away from the servers survives what those cannot: the storage server itself lost,
stolen or encrypted.

## Who

- **Owner:** keeps the disk.
- **Operator:** makes the copy.

## When

**Monthly** (owner, 1 December 2026), and before any change to the storage server.

## Steps

1. Take the disk whose turn it is: **two disks are used in turn**, and one is always away from the office (owner, 1 December 2026).
   Connect it to a trusted machine on the private network.
2. Copy the backup repository to it with restic's own copy (`restic copy` into a repository on the disk, encrypted
   with the same backup password), so the copy is a restic repository that restores the same way.
3. Check the copy with `restic check` against the disk.
4. Disconnect the disk and take it away from the office; bring the other one back for next month.

## Checks

- The copy's newest snapshot is the latest night's.
- `restic check` passes on the disk.

## Record

The date, the newest snapshot on the disk, and where the disk is kept, in the private operations repository.

## When it goes wrong

- **The check fails:** make a new copy on another disk; keep the old disk until the new one passes.

## Private companion

Where the disk is kept is in the private operations repository.

**Decided** (owner, 1 December 2026): monthly; two disks used in turn; one always away from the office; checked at the
[quarterly recovery check](quarterly-recovery-check.md).
