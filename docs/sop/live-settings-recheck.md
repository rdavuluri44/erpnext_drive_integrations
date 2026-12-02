# Re-checking the settings made by hand (G4)

**Status:** in use · **Owner of this SOP:** operator · **Last reviewed:** 1 December 2026

The rules are in the guides [our changes upstream](../guides/operations-upstream-changes-and-posts.md) and
[building and deploying](../guides/operations-build-and-deploy.md).

## Purpose

Some settings live only in an application's own admin screen or database, not in our repository: no build will put
them back if an upgrade, a recreate or a migration resets them. The register lists them (for example FRAPPE-25: the
no-reply mail account, the social login key, the session length and the multiple-sessions switch; MAIL-7; DMS-5;
FRIGATE-3; HOST-1). They are checked by a person.

## Who

- **Operator.**

## When

After every upgrade, container recreate, restore or reboot of the stack that holds them.

## Steps

1. Open the register and find every entry of the stack that says "set by hand", "made by hand" or "re-check" a
   setting.
2. For each, compare the live value with the value in the private companion (values only by "same / different";
   never print a secret).
3. Put back any value that changed, the same way it was first set, and write down why it changed.
4. If a value can be moved into code or a rendered file, propose that as a work item: a setting held in code cannot
   drift.

## Checks

- Every listed setting of the stack is "same".

## Record

One line per setting in the pull request or the release record; a value that had to be put back is a manual live
change, recorded as an event ([event receipts](event-receipts.md)).

## When it goes wrong

- **A setting cannot be put back** (the screen is gone after an upgrade): stop, keep the old version if it is still
  running, and record it for the owner.

## Private companion

The live values and where each is set are in the register's private companion.
