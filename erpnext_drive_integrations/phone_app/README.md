# Phone app server parts

## Purpose

What the phone app needs from the server that is not attendance (P150; owner, 1 December 2026):

- **Crash reports**, received only on our own server, with no personal data.
- **Cockpit cards**: which of ERPNext's own Number Cards each role sees on the phone's Cockpit. The figures are read
  through ERPNext's own call, as the signed-in person.

## Contents

- `api.py`: the two calls (`report_crash`, `cockpit_cards`), part of the contract fingerprint (`custom_hr/contract.py`).
- `crash_rules.py` and `cockpit_rules.py`: the rules without Frappe, with every default and range in one place.
- `crash.py` and `cockpit.py`: storing, counting, alerting and cleaning up, and the card list, on the site.
- `doctype/`: **App Crash Report**, **App Crash Settings**, **Cockpit Settings** and its row **Cockpit Card**.
- `hooks.py`: the hourly "rising" check, the daily clean-up, and making the default cards at migrate.

## Requirements

Frappe and ERPNext as for the rest of this app. The admin inbox module (`admin_alerts`) for the alerts: without it,
reports are still stored and nothing fails. HRMS for the leave and employee cards, which are left out when it is not
installed.

## Reuse

Any Frappe site can use it. Crash reports need nothing else. The card list works with any Number Card a site has, and
the defaults that name this app's records are made only where those records exist.

## Configuration

- Feature switch: `phone_app` in `cloud_features` (on unless set to `false`). Frappe module: **Phone App**.
- `bench --site <site> migrate` creates the records and the default cards.
- The settings are below: **App Crash Settings** and **Cockpit Settings**, both admin only.

## Crash reports

`POST /api/method/erpnext_drive_integrations.phone_app.api.report_crash` with `report` (a JSON object), signed in
with an account that uses the app: a desk account (System User) that is an employee or holds one of the app's roles
(Field Supervisor, Field Attendance Verifier, Field Attendance Approver, HR Manager, HR User, Accounts Manager,
System Manager).
Website and portal accounts are refused (`not_allowed`). The app keeps a report from before sign-in and sends it after
the person signs in: there is no open endpoint.

| Field | Need | What |
|:--|:--|:--|
| `report_id` | yes | a UUID the app makes for this report; a resend with the same ID answers `repeated: true` |
| `kind` | no | `crash` (default), `anr` or `native` |
| `app_version` | yes | for example `0.4.1+ab12cd` (letters, digits, `. + _ -`, up to 40) |
| `app_build` | no | the version code, a whole number below 2^31 |
| `android_sdk` | yes | the Android API level, 21 to 60 |
| `device` | no | `Build.MANUFACTURER` + " " + `Build.MODEL` only, for example `Samsung SM-A155F`; never the device name the person set, nor the Bluetooth name |
| `occurred_at` | yes | ISO 8601 with a zone, for example `2026-12-01T10:15:00Z`; stored rounded down to the hour |
| `screen` | no | the screen's code name, for example `team.mark`; no number of three or more digits (it could be an ID) |
| `stack` | yes | the stack trace |

**Nothing personal is kept:**
- Any other field is refused (`crash_field_not_allowed`).
- Of the stack, only lines that name code are kept: the exception's class (only as the first line or after
  "Caused by:" or "Suppressed:"), the frames and native frames. Messages are cut after the class name, and every other
  line is dropped (the count of dropped lines is kept). A frame's location is kept only when it is a file name
  (`File.kt:12`, `SourceFile:12`, `Unknown Source`, `Native Method`); anything else becomes `?`. A kept line is at
  most 300 characters.
- Android's random install folders in native paths (`/data/app/~~…==/package-…==/`) become `~~*` and `package-*`,
  before the report is stored and grouped.
- The sender is not stored, not even as the record's owner: the record is written as Administrator, and its times are
  rounded down to the hour. The person is counted for the hourly limit by an HMAC keyed with the site's encryption
  key, kept in the cache for an hour. Every report counts, refused ones too.
- The fingerprint that tells a repeat from a mismatch is taken of the cleaned report only, so a cut message cannot be
  guessed against it.

**Answer:** `{ok, report_id, repeated, group}`. `group` is the crash group: one fingerprint per kind of failure (the
kind, the exception class and the first six frames without line numbers).

**Refusals** carry a `code`: `crash_invalid` (a field is wrong; the sentence says which), `crash_field_not_allowed`,
`crash_too_large`, `crash_rate_limited`, `request_id_mismatch` (the same report ID with other content),
`not_signed_in`, `not_allowed` (not an account that uses the app), `not_available` (the feature switch is off).
Two copies of one report arriving at the same moment: the second answers `repeated: true`.

**Alerts** go to the admin inbox (source `phone-app`), naming code and versions only:
- a **new kind of crash** (the first report of a group) opens one alert, `crash.<group>`, up to the hourly cap;
  above it, one alert (`crashes.new_kinds`) says how many new kinds came that hour, so a made-up flood cannot fill the
  inbox;
- **crashes are rising** (`crashes.rising`) opens when the reports in an hour reach the setting, and the hourly
  check resolves it when both the hour that just ended and the current one are below the line.

**Who reads them:** the admin (System Manager), in the Desk list **App Crash Report** (filter by group, version or
kind). To let another role read them, the admin gives that role read in ERPNext's own Role Permissions Manager.

**Settings** (**App Crash Settings**, admin only, every change kept in the versions):

| Setting | Default | Range |
|:--|:--|:--|
| Days a crash report is kept (`retention_days`) | 30 | 7 to 180 |
| Largest crash report in KB (`max_report_kb`) | 64 | 8 to 256 |
| Crash reports one person may send in an hour (`reports_per_person_hour`) | 20 | 1 to 120 |
| Crash reports in an hour that raise the "rising" alert (`rising_per_hour`) | 20 | 5 to 1000 |
| New kinds of crash with an alert each, in an hour (`new_kind_alerts_per_hour`) | 5 | 1 to 50 |

The defaults and ranges are in one place, `crash_rules.py`, and are checked on save. A stored value outside its
range reads as the default. Old reports are deleted every day, for good, in one statement, also while the feature
switch is off (the clean-up is registered outside it).

The crash library inside the app is the app developer's choice, through "Choosing a tool"; the app maps its report
to the fields above.

## Cockpit cards

`GET /api/method/erpnext_drive_integrations.phone_app.api.cockpit_cards`, signed in.

Answers `{cards: [...], skipped: [...]}`. Each card carries `name`, `label`, `type`, `function`, `currency`,
`money`, `color`, `show_percentage_stats`, and `call` with `args`. The phone asks ERPNext for the figure by calling
`call` with `args`, signed in as the person: `frappe.desk.doctype.number_card.number_card.get_result`, or a Custom
card's own method only when the admin has listed that method in Cockpit Settings. ERPNext's permissions decide what is
counted, so each person sees only their own slice. No call of ours computes a figure.

- A card the person may not read (no read on its document type, ERPNext's own rule for Number Cards) is left out,
  before the twelve places are counted.
- Cards the phone cannot read are listed in `skipped` with a reason: `report_card`, `dynamic_filters` (Desk
  JavaScript), `custom_card` (a Custom card whose method the admin has not allowed: a Dashboard Manager may edit
  Number Cards, so the phone never calls a method only because a card names it), `filters_invalid`, `no_method`,
  `no_card`, `no_doctype` (the card's document type is gone).
- At most 12 cards per person.
- `money` is true for a card with a currency. Managers' Cockpit may show amounts (owner, 1 December 2026). Alerts,
  the locked screen and the phone's stored copy carry no amounts.

**Settings** (**Cockpit Settings**, admin only, every change kept in the versions):
- **Use my own table instead of the default cards** (default: unticked). While it is unticked, each role sees the
  defaults below.
- **Cards per role**: a role, a Number Card and an order. Each pair is allowed once, and Guest or All are never
  allowed.
- **Methods a Custom card may name** (default: none): one dotted method path per line, at most 20. Only the admin can
  change it. On save each must exist on the site, be whitelisted and answer GET (the phone calls it with GET); the
  general `frappe.client` calls are never allowed. A method that later stops passing these checks is dropped.

The cards themselves are edited in ERPNext's own **Number Card** screen.

**Default cards**, made once at migrate when their document type exists. An existing card of the same name is never
changed, and the made ones are remembered (a hidden field in Cockpit Settings), so a default the admin deletes stays
deleted. A card that cannot be made is logged and never stops the migrate:

| Card | Counts |
|:--|:--|
| Attendance waiting for approval | Field Attendance Entry, Submitted or Verified |
| Attendance waiting for the engineer | Field Attendance Entry, Pending Verification |
| Face captures waiting for review | Field Face Capture, Needs review |
| Check-ins waiting for HR | Field Attendance Entry, HR confirmation needed, Submitted |
| Open attendance exceptions | Field Attendance Exception, Open or Under review |
| Leave applications waiting | Leave Application, Open |
| Active employees | Employee, Active |
| Paid this month | Payment Entry, Pay, submitted, this month: the sum of the paid amount (money) |
| Open admin alerts | System Alert, Open |
| Phone app crashes this week | App Crash Report, this week |

**Default cards per role:**

| Role | Cards |
|:--|:--|
| Field Supervisor | waiting for approval; waiting for the engineer |
| Field Attendance Verifier (engineer) | waiting for the engineer |
| Field Attendance Approver (project manager) | waiting for approval; face captures waiting |
| HR Manager | check-ins waiting for HR; open exceptions; leave waiting; active employees |
| HR User | leave waiting (HR confirmations are the HR Head's, HR Manager) |
| Accounts Manager | paid this month |
| System Manager (admin) | open admin alerts; crashes this week; open exceptions; paid this month |

## Tests

Each file runs on its own, as CI runs them (`tools/run_unit_tests.py`): each fakes Frappe for itself, so the two do
not run together in one process.

    PYTHONPATH=. python tests/test_phone_app_crash.py
    PYTHONPATH=. python tests/test_phone_app_cockpit.py

### Not tested here

The offline tests fake Frappe (`tests/test_phone_app_crash.py`, `tests/test_phone_app_cockpit.py`). These are checked
on the test site:
- ERPNext's `get_result` with the `Timespan` filters;
- that the test accounts the app uses are System Users (a Website User is refused with `not_allowed`), and Redis's
  pipeline through `frappe.cache`;
- the default cards being made at migrate;
- a forced crash on a test phone arriving with nothing personal in it.

## Licenses

Our code: as `LICENSE`. Frappe Framework (MIT). ERPNext's Number Card and its `get_result` call are used as they are,
not copied.

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude Code). Changes follow the repository → permanent
test → production workflow and are accepted by the owner (see AGENTS.md).
