# A full restore, or its rehearsal, on a clean server (F4)

**Status:** in use · **Owner of this SOP:** operator · **Last reviewed:** 1 December 2026

The workflow and its rules are in the guide [backups and recovery](../guides/operations-backups-and-recovery.md).

## Purpose

After a disaster, the whole system is rebuilt from the repository and the latest backup. A rehearsal on a spare
machine proves it works and how long it takes (measured 18 November 2026: about 24 minutes of machine time for six
stacks, plus image transfer or rebuild).

## Who

- **Owner:** decides to restore production.
- **Operator:** rebuilds.

## When

After a loss of production, or as a rehearsal (when the restore path changes, and at least once a year).

## Steps

1. Give the machine private-network access (on a host without a TUN device, run the network client in user-space mode
   and point restic at its proxy, as [disaster recovery](../disaster-recovery.md) describes).
2. Check its proxy for leftover forwards to other environments, and render its own routes.
3. Build and register every stack from the repository at the commit production ran
   ([building and deploying](../guides/operations-build-and-deploy.md)).
4. Restore the snapshot: `tools/backup_to_snapshot.py`, then `tools/restore_test_data.py`.
5. Rebuild the sign-in service with **production's** secret key: `tools/restore_identity.py secrets`, render,
   register, `tools/restore_identity.py load`. Without it, every application treats every user as new.
6. Check: sign-in ([sign-in check](sign-in-check-after-deploy.md)), each application's data, record counts against
   the backup.
7. **A rehearsal:** wipe the machine afterwards: no forwards, keys or data left.

## Checks

- Record counts match the backup; people sign in as themselves.

## Record

The time taken per step, the commit and the snapshot used, in the private operations repository.

## When it goes wrong

- **A stack does not build:** build it from our own copies of the upstreams ([restore from copies](upstream-copies-restore.md)).
- **The store is damaged:** [roll it back](backup-store-rollback.md) or use the [offline copy](offline-usb-copy.md).

## Private companion

Profiles, keys' locations and the spare machine are in the private operations repository.
