# Reading for people from outside (`outside-access`, P409)

Auditors, accountants and inspectors read chosen records of chosen projects for a time, in a browser. They change nothing, print and save nothing, and the access ends by
itself.

## Purpose

What it does and why, every rule, setting and refusal: [the guide](../../docs/guides/outside-access.md). What a person does by hand:
[the procedure](../../docs/sop/outside-access.md). The words are in `texts.py`: in use as proposed, reviewed by the owner later.

## Contents

- `rules.py`: what is open. Kinds, fields and vouchers; whatever is not named is closed.
- `readers.py`: who is an outside reader and until when. The sign-in asks it too.
- `door.py`: what Frappe and `custom_hr/administrators.py` call. It asks `guards.py`; an error there stops only people from outside.
- `guards.py`: the door and what stands behind it, the account; `records.py`: the records. `hooks.py` is loaded always, whatever features are switched off.
- `browser_key.py`: the one browser of a person's own laptop: the mail's link, its key, the signature of every sign-in and call (P415). Its side in the browser: `public/outside-key.js`.
- `our_computers.py`: a thin client or ERP Desktop proves itself, and the code from the mail (P415). Its page: `www/outside_office`.
- `reading.py`: lists, totals, records, the ledger. `notes.py`: the reader's own notes. The page: `www/outside_read`, `public/outside-read.js` (P414). `pages.py`: an attachment as pictures.
- `service.py`: asking, approving, ending, the jobs. `api.py`: the calls. `check.py`: for the test site.
- The records `Outside Access` (with `Outside Access Person` and `Outside Access Project`) `Outside Access Event`, `Outside Access Browser` and `Outside Access Note`.

## Requirements

Frappe and ERPNext on MariaDB; the common sign-in (`portal/sso.py`) and its side of this (`portal/outside_signin.py`); Pillow and pypdfium2, both
pinned for the ERP image already.

## Reuse

A further kind of record: one entry in `TYPES` in `rules.py` with its fields, and a test that a line of another project and a record without one stay
hidden. Never a kind that may hold pay.

## Configuration

Five settings in Phone App Settings, changed by the owner: `outside_days`, `outside_days_most`, `outside_session_hours`, `outside_idle_minutes`, `outside_report_rows`. Defaults and ranges: the guide.

## Tests

`python -m unittest tests.test_outside_access tests.test_outside_browser tests.test_outside_page tests.test_outside_signin tests.test_account_names`. The questions to the database run on real tables (SQLite). With `OUTSIDE_APPS`
set to the sources of the installed apps, the checks over every call and every kind of record run over those too.

## Licenses

AGPL-3.0-or-later. pypdfium2 (Apache-2.0 or BSD-3-Clause) with PDFium, and Pillow (MIT-CMU), are used as they are. Written with AI assistance (Claude Code).
