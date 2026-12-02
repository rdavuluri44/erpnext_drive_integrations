# The mail server after a restart or a settings change

**Status:** in use · **Owner of this SOP:** operator · **Last reviewed:** 1 December 2026 (P162)

## Purpose

The mail server (Stalwart) applies some settings only when it restarts: the journal copy of every message, the log
folder, new webhooks. Others it applies at once. After a restart or an upgrade, a person checks that the journal and
the log are still on, because a silent loss of the journal means company mail is no longer kept.

## Who

- **Operator:** restarts, upgrades and checks.

## When

- After a host reboot ([planned reboot](planned-reboot.md)), a recreate or an upgrade of the mail stack.
- After `retention.py apply`, or any change to the server's settings.

## Steps

1. Restart only through the repository's tools where one exists: `retention.py apply` restarts the server itself and
   then checks every setting it owns.
2. After any restart, run `integrations/mail/retention.py status` with its private profile: it must list nothing out
   of place (journal, no permanent deletion, the log folder on the data volume).
3. Sign in to the webmail in the Desk, open the Inbox, and send one message to yourself.
4. On an upgrade, also walk the mail entries of the register (MAIL-1 to MAIL-8) as the
   [upgrade checklist](upgrade-checklist.md) says.

## Checks

- `status` lists nothing out of place.
- The webmail signs in and a message arrives.

## Record

A restart outside a release is a live change: an event receipt ([event receipts](event-receipts.md)).

## When it goes wrong

- **`status` shows the journal off:** run `retention.py apply` again (it restarts and re-checks); if it stays off,
  tell the owner: mail received meanwhile was not copied, and `backfill` copies it once.
- **The webmail does not sign in after a restart:** check the sign-in service first, then the mail server's log.

## Decisions behind this SOP

- 24 November 2026 (P69): the journal starts only after a restart, and the log moves to the data volume, so the tool
  restarts the server and verifies.
- 24 November 2026 (P75): Stalwart 1.1.1 before retention, for the Sieve redirect fix the journal relies on.

## Private companion

The mail host and the restart record are in the private operations repository.
