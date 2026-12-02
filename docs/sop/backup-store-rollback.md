# Rolling the backup store back after tampering (F3)

**Status:** in use, partly · **Owner of this SOP:** owner · **Last reviewed:** 1 December 2026

The workflow and its rules are in the guide [backups and recovery](../guides/operations-backups-and-recovery.md) and
[`docs/disaster-recovery.md`](../disaster-recovery.md), "Ransomware and compromised accounts".

## Purpose

If production is compromised, its backup key can add and prune backups, but not delete old versions or switch
versioning off (P40); and the storage server takes daily ZFS snapshots of the store, kept 60 days, which production
cannot reach at all. When the store is damaged, it is rolled back before anything is restored from it.

## Who

- **Owner:** administers the storage server and decides the rollback.
- **Operator:** checks the store before and after.

## When

When the backups look damaged, deleted or encrypted, or production is suspected compromised.

## Steps

1. Cut production's access to the store first (revoke its backup key in the storage console), so it cannot write
   during the rollback.
2. On the storage server, list the backup dataset's `backup-guard-*` snapshots and pick the newest from before the
   damage.
3. Roll the dataset back to it (or clone it and serve the clone, to keep the damaged state for investigation).
4. From a clean machine with the read-only key, run `restic check` and list the snapshots.
5. Create a new key for production only after production itself is clean again.

## Checks

- `restic check` passes; the newest snapshot is from before the damage.
- `harden_storage.py verify` passes once production has its new key.

## Record

What was found, which snapshot was used, and the time, in the private operations repository, as an incident.

## When it goes wrong

- **Every snapshot is damaged:** restore from the [offline copy](offline-usb-copy.md).

## Private companion

The storage server, the dataset's name and the console are in the private operations repository.
