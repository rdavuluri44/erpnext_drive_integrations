# Mail (`mail`)

Guide: [mail](../../guides/mail.md). SOPs: [mail in the phone app](../../sop/mail-in-the-phone-app.md),
[mailboxes and membership](../../sop/mailboxes-and-membership.md), [retention](../../sop/mail-retention-and-purge.md).
README: `integrations/mail/README.md`.

## What it does for a person

They read and send the company's mail in the Desk and in the phone app, for the mailboxes they were given. In the app, Mail is in
test builds and the phone test's release; a production release does not show it yet (P387).

## Entry files

`integrations/mail/overlay` (what we change in the webmail), `integrations/mail/stalwart_bootstrap.py`,
`integrations/mail/retention.py`, `integrations/mail/smtp_senders.py`; in the app `Jmap.kt` and `Mail.kt` (core),
`MailLink.kt`, `MailScreen.kt`, `ServerMailScreen.kt`. `custom_hr/mail_reach.py` says which mailboxes a person reaches.

## Server functions

The app speaks JMAP with the mail server. New mail is told to the business system at
`notifications.mail.stalwart_events`; files as links through [file links](file-links.md).

## Records

`Mailbox Administration`. The module's folder also holds the Desk's settings: `Desk App Access`, `Desk Web Settings`,
`Desk File Tab Settings`, and the thin clients' records.

## Kept on the phone

The mail session and the recent mail, in a sealed file of its own. Hidden past the offline hours, emptied with the wipe.

## Roles

Mailboxes are shared and given to people one by one; who has none sees a page that says so (P294).

## Rules that must not be broken

- Mail only in our own clients (29 November 2026).
- Company mail is kept: a journal copy, no permanent deletion, purged after the set years (P69).
- An alert for new mail carries no content (P149).

## Tests

`tests/test_mail_retention.py`, `tests/test_mail_clients_only.py`, `tests/test_webmail_overlay_base.py`,
`tests/test_desk_app_access.py`, `tests/test_mail_alerts.py`; in the app `JmapTest.kt`, `MailTest.kt`,
`MailLinkTest.kt`, `ServerMailScreenTest.kt`.

## What breaks if you change it

- **The overlay:** it is laid over one exact version of the webmail; an update compares both first.
- **The mail server's events:** phones stay silent when their form changes.
- **The Desk's settings records:** the portal reads them, not only mail.
