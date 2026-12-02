# The quarterly recovery check (F1)

**Status:** in use · **Owner of this SOP:** owner · **Last reviewed:** 1 December 2026

The workflow and its rules are in the guide [backups and recovery](../guides/operations-backups-and-recovery.md); the
list of what is kept is in [`docs/disaster-recovery.md`](../disaster-recovery.md).

## Purpose

Everything needed to rebuild is in Git or in the backups, except a few things only the owner holds: the backup
password, the storage server's admin access, the SSH keys and the account logins with their recovery codes. If any of
them is lost or out of date, no backup can be restored. Once a quarter, the owner proves they still work.

## Who

- **Owner,** with the operator.

## When

Every three months, and after any change to one of the items.

## Steps

1. **Recovery essentials** ([disaster recovery](../disaster-recovery.md), "What the owner keeps outside the servers"):
   for each item, check it is in the password manager, current, and (items 1 to 3) on the offline copy.
2. **The backup password opens the backups:** the operator restores the latest snapshot's list with it (the weekly
   drill proves the data; this proves the password the owner holds).
3. **The SSH keys open every server**, and the providers' rescue consoles open with the owner's accounts.
4. **Our copies of the upstreams:** pull a few back and check their digests
   ([restore from copies](upstream-copies-restore.md)).
5. **The backup door** of every admin tool: sign in with its local administrator over the private network
   ([the backup door](../guides/backup-door.md)).
6. **The offline copy** is current ([offline copy](offline-usb-copy.md)).
7. **The mail archive reader's sign-ins:** the owner reads the list of its sign-ins since the last check
   ([mail archive access](mail-archive-access.md), step 4); any sign-in nobody can explain is an incident (owner,
   1 December 2026).

## Checks

- Every item opens what it is meant to open; nothing needed a new password to be made on the spot.

## Record

The date and one line per item (works / renewed / missing) in the private operations repository.

## When it goes wrong

- **An item is lost:** renew it at once (a new key, a new recovery code) while the systems still work, and record it.
- **The backup password does not open the backups:** stop; this is the most serious case. Tell the operator, check the
  root-only password file on production, and do not change anything until it is understood.

## Private companion

Where each item is kept is in the private operations repository; the items themselves only in the password manager.
