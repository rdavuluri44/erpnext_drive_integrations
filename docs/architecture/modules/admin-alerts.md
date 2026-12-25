# The admin's alert inbox (`admin-alerts`)

Guide: [admin alerts](../../guides/admin-alerts.md). SOP: [alerts and daily checks](../../sop/admin-alerts-and-daily-checks.md).

## What it does for a person

The admin sees every problem of every server and module in one list, once each, and gets a mail for a critical one.

## Entry files

`admin_alerts/api.py` (taking, closing and mailing alerts), `admin_alerts/hooks.py`, `www/admin_alerts.py`; on the servers
`tools/send_alert.py`.

## Server functions

`admin_alerts.api.report`: one check's result, from a server with its own token. Our own modules raise theirs through
`admin_alerts.api.upsert`; the phone alert watch asks there for its mail at once, past the mail queue (P351).

## Records

`System Alert`, one per problem.

## Kept on the phone

Nothing.

## Roles

The admin's role, set per site; System Manager by default.

## Rules that must not be broken

- One record per problem: a repeat counts up, a passing check closes it, a new failure opens it again (P72).
- Each server has its own token, and the business system keeps only its digest (P72).
- A server's token is never written in a file of the repository, a message or an output.

## Tests

The files in `tests/admin_alerts`, `tests/test_send_alert.py`.

## What breaks if you change it

- **An alert's key:** the open record is never closed and a second one appears.
- **`upsert`'s answer with `mail_now`:** the phone alert watch reads there which mail it was, and tries again when that one did
  not go out.
- **`report`'s fields:** the sender is installed on every server; old senders must still be understood.
- **The module itself:** attendance, alerts, phones, onboarding and the private network report their trouble here.
