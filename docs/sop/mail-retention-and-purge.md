# Keeping company mail, and the seven-year purge

**Status:** in use (keeping); the purge is installed only after its review · **Owner of this SOP:** owner ·
**Last reviewed:** 1 December 2026 (P162)

## Purpose

Company mail is kept: a delete only moves a message to Trash, Trash never empties itself, and every message is
copied to the archive. After at most seven years mail is removed everywhere, the archive included. Removing company
mail cannot be undone, so the purge starts only after a person has reviewed what it would remove.

## Who

- **Owner:** approves turning the purge on. **Staff are told once, 30 days before the purge is first turned on**, in
  the Inbox and by mail (owner, 1 December 2026, "as recommended"); the admin sends it and records the date.
- **Operator:** runs the counting run, installs the timers and checks them.

## When

- At set-up of mail retention: `retention.py apply`, then `backfill` once.
- Before the purge timer is installed, and after any change to `retention_days`.
- Daily: the drafts clean-up runs by itself.

## Steps

1. **Keep:** `integrations/mail/retention.py apply` with its private profile (it restarts the server and verifies),
   then `backfill` once to copy older mail into the archive.
2. **Drafts:** install the daily `drafts` timer (`deployment/mail-retention-drafts.*.example`). It removes only unsent
   drafts that have been in Trash, and nowhere else, for `draft_grace_hours` (default 24). A person who moves an
   unfinished draft to Trash has a day to get it back.
3. **Purge, counting first:** run `retention.py purge` (no `--apply`). It counts mail older than `retention_days`
   (default seven years) in every account. The owner reads the count.
4. Only with the owner's go: install the `purge` timer (`deployment/mail-retention-purge.*.example`), which runs
   `purge --apply` daily.
5. Check after each step: `retention.py status` lists nothing out of place.

## Checks

- `status` lists nothing out of place.
- The purge timer exists only after a reviewed counting run and the owner's go.

## Record

The counting run's numbers, the owner's go and the date the timer was installed: in the private companion and the
release record.

## When it goes wrong

- **The purge removed more than the count:** stop the timer at once; tell the owner; restore from the backup
  ([restore one item](restore-one-item.md)).
- **A person lost a draft:** it is in Trash for a day; after that it is gone (drafts never passed SMTP, so the archive
  has no copy).
- **Rollback of the whole policy:** `retention.py rollback` restores the replaced settings and switches the journal
  off, keeping the archive and its mail.

## Decisions behind this SOP

- 24 November 2026 (owner, P69): keep company mail with Stalwart Community: a journal copy, no permanent deletion,
  seven years at most, then removed everywhere by a scheduled purge after a reviewed count.
- 30 November 2026 (owner, option A): the ban on permanent deletion stays; replaced drafts move to Trash and are
  removed after a day. ~~Giving people back permanent delete~~ and ~~leaving the pile-up~~ were set aside.
- 1 December 2026 (owner, "as recommended"): staff are told once, 30 days before the purge is first turned on, in the
  Inbox and by mail.

## Private companion

The mail host, the profile and the counting-run record are in the private operations repository.
