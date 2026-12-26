# Archive for old files (`file-archive`, P397)

Files older than three years move to slow storage. Their entry stays in its place; a person asks for the file and has it
within 24 hours. **Every kind of file is off by default**, and until two stores are set up nothing can move.

## Purpose

The main server gets space back. The copies need space elsewhere: two copies in two places, so in total more is used, not
less. How it works, the rules and the trials: [the guide](../../docs/guides/file-archive.md). What a person does by hand:
[the SOP](../../docs/sop/file-archive.md).

## Contents

- `engine.py`: moves, brings back, checks and deletes; `rules.py`: settings, states, times; `sealing.py`: the encryption of
  the copies; `stores.py`: a folder or an S3 bucket. These four need no Frappe.
- `found.py`: finds copies that no entry names, after the database was put back to an earlier day, and gives them back.
- `ledger.py`: the records; `service.py`: the jobs, the alerts, the set-up and what other modules call; `api.py`: the calls;
  `guards.py`, `hooks.py`; the records `Archived File`, `Archive Request` and `File Archive Settings`.
- `kinds/__init__.py`: what the engine asks of a kind of file; `kinds/links.py`: the files that came in through a file request.
- `integrations/file-archive/`: the trials for mail and Drive.

## Requirements

Frappe on MariaDB, a `long` queue worker, and two stores that are not one place. `cryptography` and `requests` come with
Frappe. The admin alerts module, for its two alerts.

## Reuse

For another kind of file write one adapter (`kinds/__init__.py` says what it must do and what must raise) and name it in
`adapters()`. The kind's own rule that deletes a file calls `service.forget(kind, id)` in the same transaction.

## Configuration

`File Archive Settings` (administrators; defaults and ranges in the guide). The stores and the key are in the deployment
profile, site config `file_archive`: `{"stores": [{"type": "folder", "path": "..."}, {"type": "s3", "url": "...", "bucket":
"...", "access_key": "...", "secret_key": "..."}], "keys": ["<base64 of 32 random bytes>"]}`; `region` and `prefix` may be
given for S3. Never in this repository. `cloud_features.file_archive: false` leaves the module out.

## Tests

`python -m unittest tests.test_file_archive` (stores in folders and an S3 server on 127.0.0.1; every step cut off before and
after). `python integrations/file-archive/mail_trial.py` needs only `openssl`; the Drive trial runs on GitHub
(`.github/workflows/file-archive-trial.yml`).

## Licenses

AGPL-3.0-or-later. The S3 signature follows Amazon's public description; the test uses its published example. Written with
AI assistance (Claude Code).
