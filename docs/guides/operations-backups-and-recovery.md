# Backups, disaster recovery and the quarterly check

How production is backed up off the server every night, how we prove the backups restore, how the backups are
protected against a compromised server, and how the whole system is rebuilt after a loss.

## 1. What it is for, and who uses it

- **Operator:** installs and watches the backup, runs drills and rehearsals, rebuilds.
- **Owner:** keeps the recovery essentials outside the servers, administers the storage server, decides to restore
  production, and does the quarterly check.
- **Admin:** sees backup and drill failures in the alert inbox.

## 2. Setting it up from scratch

Follow `integrations/backup/README.md` and `docs/disaster-recovery.md`. In order:

1. **Storage:** an S3 bucket on RustFS on the home storage server (RAID10 pool), reachable from production over the
   private network only.
2. **Keys:** a read-write key for production and a separate read-only key for the drill host.
3. **Tamper resistance:** `harden_storage.py apply` (bucket versioning, non-current versions kept 30 days), the policy
   from `harden_storage.py policy` on production's key (no version deletes, no versioning, lifecycle or policy
   changes), and `harden_storage.py verify` from production.
4. **Snapshots of the store:** `integrations/backup/zfs-snapshot-guard.sh` as a root cron job on the storage server,
   daily, keeping 60 days (TrueNAS's own snapshot tasks refuse its app storage).
5. **Backup profile** (root-only) from `backup-production.example.json`: databases with their container and kind,
   `stop_and_copy` groups (Drive's oCIS listed before its editor bridge), live `paths` (including the sign-in
   service's media and invitation templates), `exclude`, `retention`. A root-only password file, also in the owner's
   password manager.
6. `backup.py --profile P init` once; install the nightly timer.
7. **Restore drill** on the test host with the read-only key (`restore-drill.example.json`, weekly timer).
8. **Monitors:** the backup and drill report monitors reporting to the alert inbox (see
   [monitoring and alerts](operations-monitoring-and-alerts.md)).
9. **Recovery essentials** written down outside the servers (see the rules below).
10. **Check at the end:** a first backup and a first drill pass; `harden_storage.py verify` passes.

## 3. The workflow

**Every night:** databases are dumped online (MariaDB `--single-transaction --all-databases`, PostgreSQL
`pg_dumpall`); Drive and Mail are stopped for seconds, copied, and restarted in the listed order, each after the
previous one is healthy; the snapshot is uploaded; old snapshots are pruned (7 daily, 4 weekly, 6 monthly).

**Every week:** the drill restores the latest snapshot on the test host and imports every dump into a throwaway
database without network; its report says why an import failed. The drill removes its databases' storage and
fails when something of its own is left.

**Every quarter** (owner, with the operator): the recovery essentials are reviewed, the copies of the upstreams are
pulled back and checked (see [upstream watch and copies](operations-upstream-watch-and-copies.md)), and the backup
door of every admin tool is tried.

**Full restore** (a disaster, or a rehearsal on a clean machine):
1. Give the machine private-network access.
2. Check its proxy for leftover forwards to other environments and render its own routes.
3. Restore the snapshot (`tools/backup_to_snapshot.py`, then `tools/restore_test_data.py`).
4. Rebuild the sign-in service from the repository with **production's** secret key (`tools/restore_identity.py
   secrets`, render, register, `tools/restore_identity.py load`).
5. Wipe a rehearsal machine afterwards: no forwards, keys or data left.

**Exceptions:**
- **A backup or drill failed:** urgent the same day; a second missed night means there is no fresh backup.
- **The drill names something under `left_behind`:** it is a container, a volume or a folder the drill made itself. Look
  what still holds it, then remove exactly that name.
- **The drill was killed hard (a power cut):** it could not clear up. Look for containers named `restore-drill-…` and
  their volumes, and remove them by name.
- **The backup store was tampered with:** roll it back to the last good ZFS snapshot first.
- **Hit by ransomware today:** restore yesterday's backup onto a clean server.

## 4. The rules (logic)

- **Nightly Restic backups to RustFS on the home storage server, 7 daily, 4 weekly, 6 monthly, with a weekly drill and
  daily ZFS snapshots kept 60 days.** Decision log, 18 November 2026, "Backups: Restic to S3 storage on a home NAS,
  protected by ZFS snapshots": off-server, encrypted, no cloud cost; production has no login on the storage server.
- **Versioned bucket; production cannot delete old versions.** P40 (`docs/disaster-recovery.md`): a compromised
  production server holds a key that can also delete.
- **Recovery essentials kept by the owner outside the servers, reviewed every three months:** the backup encryption
  password, the storage server's admin access, the SSH keys, and the provider, registrar, GitHub, private-network,
  messaging-business and sign-in logins with recovery codes. Decision log, 18 November 2026, "Recovery essentials kept
  by the owner" (P41): everything else is reproducible from Git and the backups.
- **A full restore rehearsal on a spare machine.** Decision log, 18 November 2026 (P39): only a full restore proves
  the recovery time. Measured: 9.3 GiB downloaded in 10.5 minutes, databases imported in 26 seconds; six stacks
  rebuilt and loaded in about 24 minutes.
- **The sign-in service is rebuilt with production's secret key.** Decision log, 18 November 2026, "Sign-in rebuilt
  from the repository with production's secret key (P44)": users' sign-in identifiers derive from it.
- **Stopped containers are started in order, each after the previous is healthy.** P80 (backup README): the editor
  bridge otherwise races Drive's start.
- **The drill waits for the real database server, keeps its errors and retries once.** Decision log, 30 November 2026,
  "The restore drill waits for the real database server (P132)" (owner's go), after a drill failed with no visible
  cause.
- **The drill removes everything it made, its databases' storage included, and fails when something of its own is left.**
  Decision log, 31 December 2026, "The restore drill removes its databases' storage" (owner). It never touches
  anything it did not make. A drill that is stopped clears up first, and one that ends early writes a failed report. The
  same clearing up is in `tools/backup_to_snapshot.py`.
- **Backups are encrypted, off the server, protected from production, checked for missed runs, and restored in a
  drill.** Owner, 27 November 2026 (working agreements, "What every project's system has").
- **An offline copy every month, on two disks used in turn, one always away from the office, checked at the
  quarterly recovery check.** Owner, 1 December 2026 (decision "The owner's answers to the open points of the SOPs" (1 December 2026)): it survives the loss of the storage server.
- **Restoring an item for someone other than its owner is approved by the person's manager (work files), HR (HR
  records) or the owner (mail).** Owner, 1 December 2026 (decision "The owner's answers to the open points of the SOPs" (1 December 2026)).

## 5. In the code

| Part | Where |
|:--|:--|
| Backup | `integrations/backup/backup.py` (`init`, `run`, `check`), `cloud-backup.service.example`, `cloud-backup.timer.example` |
| Drill | `integrations/backup/restore_drill.py`, `restore-drill.timer.example` |
| Protection | `integrations/backup/harden_storage.py` (`apply`, `policy`, `verify`), `zfs-snapshot-guard.sh` |
| Full restore | `tools/backup_to_snapshot.py`, `tools/restore_test_data.py`, `tools/restore_identity.py` |
| Monitors | `integrations/monitoring/job_probe.py`, `cloud-backup-monitor.*`, `cloud-restore-drill-monitor.*` |
| Tests | `tests/backup/test_backup.py`, `tests/test_backup_to_snapshot.py` |

**Settings:**

| Setting | Default | Range | Who changes it |
|:--|:--|:--|:--|
| `retention` | 7 daily, 4 weekly, 6 monthly | profile | owner's decision |
| `start_wait_seconds` | 120 | 0 to 600 | operator |
| Stop grace for `stop_and_copy` | 30 s | code | via pull request |
| Backup schedule | 02:30 daily, random delay up to 15 minutes | timer | via pull request |
| Drill schedule | Sundays 05:00 | timer | via pull request |
| Non-current versions kept | 30 days | `harden_storage.py` | owner |
| ZFS snapshots kept | 60 days | `zfs-snapshot-guard.sh` | owner |
| Backup report freshness | 26 hours | monitor | via pull request |
| Drill report freshness | 8 days | monitor | via pull request |

## 6. SOPs and related guides

- SOPs: [alerts and daily checks](../sop/admin-alerts-and-daily-checks.md) (F5), [restore from our
  copies](../sop/upstream-copies-restore.md). [the quarterly recovery
  check](../sop/quarterly-recovery-check.md) (F1), [the offline copy](../sop/offline-usb-copy.md) (F2), [rolling the store back](../sop/backup-store-rollback.md) (F3),
  [a full restore](../sop/full-restore.md) (F4), [restoring one item](../sop/restore-one-item.md) (F6).
- Guides: [monitoring and alerts](operations-monitoring-and-alerts.md), [upstream watch and copies](operations-upstream-watch-and-copies.md).
- Work items: P02, P39, P40, P41, P44, P80, P132.
