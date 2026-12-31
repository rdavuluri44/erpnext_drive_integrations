# Off-server backups with Restic (`backup`)

Encrypted, deduplicated nightly backups of a Docker/Coolify host to
S3-compatible storage, plus a restore drill that proves the backups restore.

## Purpose

P02: protect production (ERP, sign-in, Drive, DMS, Mail and their
configuration) against loss of the server. Backups go to an S3 bucket on the
owner's TrueNAS (RustFS, on the RAID10 `tank` pool) over the tailnet. The
restore drill runs on the test host and imports every database dump into a
throwaway container, so "backup succeeded" is checked by an actual restore.
Every dump needs its kind (`mariadb` or `postgres`) in the drill profile's
`database_kinds`. A dump the profile does not know fails the drill by name
("no kind in the drill profile"), and the other databases are still checked.

## Contents

- `integrations/backup/backup.py`: `init`, `run`, `check` from a private profile
- `integrations/backup/restore_drill.py`: restore latest snapshot and verify. A throwaway database counts as
  ready only when it answers over TCP (the images' setup server listens on the socket only); an import cut off
  is tried once more in a fresh container; the report keeps the import's error lines (values masked) and names
  a failed import instead of stopping with a traceback (P132). At the end it removes each container with the
  storage Docker made for it, and checks that they are gone. Anything of its own that is left is named in the
  report (`left_behind`) and fails the drill. It touches only what it made itself. When it is stopped
  (`systemctl stop`, a shutdown) it clears up first. A drill that ends early, a profile that is not valid
  included, writes a failed report (`ended_early`). Without a report: a profile that cannot be read as JSON, is
  not private to root, or names no full path for `state`; then only the service's own failure shows it.
- **Killed hard** (a power cut, `kill -9`) the drill cannot clear up, and the next drill does not look for what an
  earlier one left, apart from its scratch folder. Look for containers named `restore-drill-…` and their volumes by
  hand.
- `integrations/backup/*.example.json`: profile templates (no secrets)
- `integrations/backup/*.service.example`, `*.timer.example`: systemd units
- `tests/backup/test_backup.py`

## Requirements

Root on the host, Docker, network access to the S3 endpoint. Restic runs from
a digest-pinned image (`restic/restic` 0.18.0); nothing is installed on the
host. An S3 bucket with a **read-write key for the source host** and a
separate **read-only key for the drill host**.

## Reuse

Copy `integrations/backup/`. Write a root-only profile from the example
(databases with their container and kind, `stop_and_copy` groups for stores
that are unsafe to copy live, `paths` copied live, `exclude`, `retention`),
a root-only password file and an S3 env file (`AWS_ACCESS_KEY_ID=`,
`AWS_SECRET_ACCESS_KEY=`). Run `backup.py --profile P init` once, then install
the timer.

## Configuration

- Databases are dumped online: MariaDB `--single-transaction --all-databases`,
  PostgreSQL `pg_dumpall`. No downtime.
- `stop_and_copy` containers are stopped (30 s grace), copied to staging with
  `cp -a` and restarted in a `finally` block, before the upload; the stop
  time is recorded per group in `last-run.json`. They are started **in the
  listed order**, each only after the previous one reports healthy (bounded by
  `start_wait_seconds`, default 120, 0 to 600). List a service before anything
  that registers with it: Drive's `ocis` before its editor bridge
  (`collaboration`), which otherwise races Drive's start and can fail to
  register (P80). Every container is started even if a wait times out.
- Include the ERP's whole sites volume in `paths`, not only its `files` folders: files outside senders gave us lie in
  `private/file_requests` (P397).
- Include the sign-in service's media volume (authentik `/data`: branding,
  invitation pages) and invitation templates in `paths`; its database is in
  `databases` and its secret key lives in the Coolify compose under
  `/data/coolify` (P44: a rebuilt sign-in service must reuse that key).
- Tamper resistance (P40): `harden_storage.py apply` (admin key, run once)
  turns on bucket versioning and a lifecycle rule keeping non-current versions
  30 days; `harden_storage.py policy` prints the policy for the source host's
  key (no version deletes, no versioning/lifecycle/policy changes);
  `harden_storage.py verify` proves it from the source host with a canary.
- Retention defaults: 7 daily, 4 weekly, 6 monthly (`forget --prune`).
- The encryption password lives in a root-only file **and in the owner's
  password manager**: without it the backups cannot be read by anyone,
  including the owner. Never store it in Git, chat or the bucket.
- The drill uses `--no-lock` with the read-only key and network-less
  throwaway databases from pinned images; it deletes its scratch data and the databases' storage.

## SQLite databases (P201)

A service that keeps its state in SQLite and has no shell or dump tool in its image (the private network's control
server, Headscale) is backed up with a **stop-and-copy group**: its container stops for a few seconds while the
volume is copied, so the database file, its write-ahead log and the key files are consistent. The restore drill's
`sqlite_files` (`name: path relative to the restored backup`) opens each restored database from the scratch copy and
checks `PRAGMA integrity_check` and the number of tables (`minimum_tables`); a missing or damaged file fails the drill.

## Tests

- `tests/backup/test_backup.py`: validation, secrets only as files, read-only
  source mounts, ordering (dumps → brief stop → upload → retention),
  restart after a failed copy, drill restore arguments, and that the drill removes what it made: after a good
  import, a failed one, a database that does not start, and a stop at any moment.

## Licenses

- Restic: BSD-2-Clause, https://github.com/restic/restic (used as a pinned
  container image, not vendored)
- RustFS: Apache-2.0, https://github.com/rustfs/rustfs (storage service, not
  vendored)

Developed with AI assistance (Claude); the owner reviews and is responsible.
