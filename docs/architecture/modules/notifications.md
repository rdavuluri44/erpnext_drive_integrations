# The notification service (`notifications`)

The whole way of an approval is on [approvals and alerts](../approvals-and-alerts.md). Guide:
[notifications and phone alerts](../../guides/notifications-and-phone-alerts.md).

## What it does for a person

They are told once about each thing: a decision rings, given work sounds, a notice waits in the Inbox and is mailed if
nobody reads it.

## Entry files

`notifications/service.py`, `notifications/rules.py` (kinds, sounds, times), `notifications/events.py` (what speaks),
`notifications/approvals.py`, `notifications/entry_points.py`, `notifications/mail.py` (new mail from the mail server),
`notifications/setup.py` (marks on workflows, at every migrate).

## Server functions

`notifications.api.waiting`, `notifications.api.approvals`, `notifications.api.approval_decide`;
`notifications.mail.stalwart_events` for the mail server. For our own code: `notifications.service.notify` and
`notifications.service.resolve`.

## Records

`Notification Record`, `Notification Service Settings`.

## Kept on the phone

See [approvals and alerts](../approvals-and-alerts.md).

## Roles

Each person reads only their own. The admin sets the times.

## Rules that must not be broken

- Three kinds: decide, work, inform; only a decision rings (P108).
- A thing that was decided closes its records and takes its alerts away (P108).
- A lost send job is found and queued again; a decision or work is mailed only when the phone was not reached (P299).
- A document under a workflow moves only through its workflow, by every route of the Desk (P118).
- A notice about something only the phone app can open (`APP_ONLY` in `notifications/rules.py`) carries no link, in the Inbox
  and in the mail (P24).

## Tests

`tests/test_notifications.py`, `tests/test_notification_service.py`, `tests/test_app_approvals.py`, `tests/test_mail_alerts.py`.

## What breaks if you change it

- **A reason's word** (`DAY_CANCELLED` for example): attendance writes it, the Inbox lets the notice through by it, and installed
  apps open the right page by it.
- **`events.py`:** it runs on every saved document of every type, so an error or a slow step is felt everywhere.
- **`entry_points.py`** stands in front of the framework's own save and submit calls; after an upgrade each is compared
  ([upgrade checklist](../../sop/upgrade-checklist.md)).
- **Switched off**, `presence_hooks.py` takes over the guard on the queueing routes; keep the two in step.
