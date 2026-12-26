# SOP: The archive for old files (P397)

**Status:** draft, applies when released (P397) · **Owner of this SOP:** admin · **Last reviewed:** 26 December 2026

## Purpose

Once a file is in the archive, the two copies there are the only ones. The system copies, compares and checks by itself. A
person chooses two places that are really two, keeps the key, and acts when a store or a copy fails. If the key is lost, every
archived file is lost.

## Who

- **Operator:** the stores, the key, the set-up command.
- **Admin:** File Archive Settings, the alerts, the list of archived files.
- **Owner:** decides which kinds of file are archived.

## When

At the set-up; when an alert comes; when a store is replaced; at every quarterly recovery check.

## Steps

**Set up**
1. Choose two places: for example a share of the NAS, and a bucket on another machine. Not two
   shares of one NAS, not a share and a bucket of the same machine, not this server's own disk. The set-up refuses what it
   can see (one machine, also under another name). It cannot see a machine that has several addresses, or two virtual
   machines on one computer: check that yourself.
2. On each, let deleted and overwritten copies be kept for a while: snapshots on a NAS, versions on a bucket, with an access key
   that may not delete versions or change that rule.
3. Make the key on the server and write it into the deployment profile without showing it on a screen. Put it in the password
   manager and in the offline copy at once.
4. Mount the share, deploy, and run `bench --site <site> execute erpnext_drive_integrations.file_archive.service.setup`. It
   marks both stores, sends a generated copy to each, reads it back and deletes it. `keeps_deleted` says whether a bucket
   keeps versions; for a folder it cannot say, so look at the NAS yourself.
5. The admin switches the kind on. The next morning: look at the list, ask for one file, and open it when it has come.

**A new key.** Put the new one first in `keys` and leave the old ones behind it: old copies open only with their old key.

**A store is lost.** Put an empty one in its place in the profile and run the set-up with `--kwargs "{'replace': 1}"` (or `2`).
Every file gets its second copy again over the next nights. Until then there is one copy: do not touch the other store.

**The ERP's database was put back to an earlier day.** Files that were moved after that day have no entry in the archive any
more: their bytes are not here, and only their copies are left. Do this before anything in the stores is touched:
1. Delete nothing in either store. Do not clean up "unknown" copies: they may be the only ones.
2. Run `bench --site <site> execute erpnext_drive_integrations.file_archive.found.copies`. It only looks: how many copies no entry
   names, how large they are, and whether they open.
3. Run it again with `--kwargs "{'adopt': True}"`. Each copy that is a file whose record is here, by SHA-256, gets its entry
   back; the file is "In the archive" and can be asked for.
4. `left` counts the rest. Their records are not in this database (they came after that day). Keep them; look for their records
   in the newer backup, and give the list to the owner. Nothing removes them by itself: copies
   without any record stay until somebody removes them by hand, and so outlive the keeping time.
5. Ask for one of the adopted files and open it. If the files themselves were put back too, there is nothing to adopt: the archive
   notices by itself that they are here.

**Quarterly.** Read the key from the password manager and compare it with the one on the server ("same" or "different", never
shown). Ask for one archived file of each kind and open it.

## Checks

- Both stores are in two places, and both keep deleted copies.
- The key in the password manager is the same as the one in use.
- The test site uses neither production's stores nor its key.

## Record

The list of archived files (who asked and when, the state, the problem) is kept by the system. Write in the private release
record: the date of the set-up, which places, the date the key was compared.

## When it goes wrong

- **"Some files could not be moved to the archive. Nothing was lost; they are still where they were."** Look at the code in
  the list ([the guide](../guides/file-archive.md) explains each): mostly a share that is not mounted or a full store. It is
  tried again by itself.
- **"A file from the archive could not be delivered in time."** Look at the list the same day. With `store_missing` bring
  the store back. With `both_copies_wrong` do not delete anything: get the copy from the NAS's snapshot or the bucket's
  older version, put it in its place under the same name, and ask for the file again. If that fails, tell the owner.
- **"File archive: damaged_here":** a file's bytes here are not the ones its record names. When a copy was right, the file is
  whole again; look at this server's disk. When none was, or it was never archived: get the file from the backup.
- **"File archive: not_deleted":** a file's time is over, but a store did not delete its copies. Bring the store back; it is
  tried again every hour of the night.
- **`key_missing`:** put the older key back into `keys`, behind the first one. No copy is lost meanwhile.
- **`original_missing`:** see "The ERP's database was put back" above; otherwise get the file from the backup.
- **`one_copy_only`:** look at the store with the bad copy before the other one fails too.
- **Never** empty a store, change the mark `archive-store-id` or remove an old key.

## Private companion

The two places, their addresses, where the key is kept, and who holds access.

AI-assisted by Claude Code.
