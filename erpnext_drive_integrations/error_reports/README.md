# "Report error" (`error-reports`)

## Purpose

A person who is stopped tells the administrators with one button (P107). The rules, the calls and the state are in the [guide](../../docs/guides/report-error.md). So far this module holds the
grey rule (what of a picture, a sentence and a log may leave a device) and the calls that take a report. The cases and the button follow. Written with AI assistance (Claude).

## Contents

- `grey.json`: the rule as data, with examples and the result expected; every page of ours as open or private; the button words that may be drawn again.
- `grey.py`: reads it in Python. No Frappe and nothing of ours: the thin client carries it and `grey.json` unchanged.
- `api.py`, `rules.py`, `service.py`, `files.py`: the calls, what a report may hold, who sent it, and the encrypted picture and log.
- `cases.py`: the store of the cases, not decided yet; without one nothing is taken.
- `grey.js`: reads it in JavaScript, for the Windows client and the Desk.

## Requirements

For the grey rule none. For the calls `custom-hr` (the settings), `fault-logs` (the thin client's ticket) and the proxy's routes.

## Reuse

Copy `grey.json` with one of the two readers. `sentence(text, private, names)`, `log(text, names)` (the whole log at once), `private_page(page)` (`privatePage` in JavaScript) and `label(text)`.

## Configuration

| Setting (Phone App Settings) | Default | Range |
|---|---|---|
| `error_reports_per_hour` | 6 | 1 to 60 |
| `error_reports_per_day` | 20 | 1 to 200 |
| `error_report_parts_days` | 14 | 1 to 30 |
| `error_report_store_mb` | 1024 | 128 to 10240 |

Feature switch `error_reports` in `cloud_features`. What is private is no setting: nobody can switch it off.

## Tests

`python -m unittest tests.test_error_reports tests.test_grey_rule` (needs Node.js). Not covered: a name in a log line that nobody quoted and that the client didn't know.

## Licenses

- Frappe Framework — MIT — https://github.com/frappe/frappe
