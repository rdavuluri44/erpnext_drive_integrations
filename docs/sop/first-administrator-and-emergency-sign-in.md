# First administrator and the emergency sign-in (A3)

**Status:** in use · **Owner of this SOP:** owner · **Last reviewed:** 25 December 2026

The workflow and its rules are in the guides [sign-in](../guides/sign-in.md) and
[the backup door](../guides/backup-door.md).

## Purpose

A fresh sign-in service needs one chosen administrator, and an administrator who loses their passkey needs a way
back in that does not depend on the sign-in service working for them. Done wrong, upstream's own setup page stays
open (anyone could make themselves administrator), or nobody can administer accounts at all.

## Who

- **Owner:** chooses the first administrator and keeps the server's SSH access in the password manager.
- **Operator:** runs the commands on the server, over the private network.

## When

- Once, when a sign-in service is set up or rebuilt.
- Whenever an administrator has lost every passkey, or no administrator can sign in.

## Steps

**A fresh sign-in service:**
1. Deploy the identity stack from the repository, with upstream's bootstrap password still set.
2. Run `integrations/authentik/first-admin/first-admin.sh <server container>` with `FIRST_ADMIN_EMAIL` and
   `FIRST_ADMIN_NAME` (no password). It switches off the built-in `akadmin` and prints a one-time link that lasts
   24 hours.
3. Give the link to the chosen administrator in person or by phone, never in a chat group, ticket or log. They open
   it on their own device and register a passkey from an approved provider.
4. Remove the bootstrap password from the environment and redeploy.
5. **On a new site** the business system's setup wizard runs before single sign-on is switched on there; the order is in the guide
   [the owner and the administrators](../guides/owner-and-administrators.md), section 2.
6. **The first administrator then names the owner in the business system** (P398, with the release that brings it; owner, 25 December 2026):
   [setting up the owner](owner-setup-and-passing-on.md). From then on only the owner adds or removes administrators.
7. On an existing instance where `akadmin` is still on, run the tool with `--akadmin-only`. It refuses when no other
   active administrator has a passkey.

**An administrator lost their passkey:**
1. **Created by `first-admin.sh`:** rerun it for the same mail address. It prints a new link, and the earlier link
   stops working.
2. **Any administrator:** from a root shell on the server, run `docker exec <server container> ak create_recovery_key
   10 <username>` and open the printed path within 10 minutes.
3. Signed in once, the administrator adds a passkey from an approved provider, then removes the lost one under
   their own MFA devices.

## Checks

- `akadmin` is inactive; upstream's setup page does not open.
- The administrator signs in with the new passkey in a fresh browser session.
- **Who administers the sign-in service** is looked at whenever the owner or an administrator changes: whoever can change accounts there can become
  anybody in the business system. As few people as possible, and its event log is read.
- No link or recovery path is left in a log, ticket, chat or shell history that others read.

## Record

In the private operations repository: the date, which administrator, which path (fresh setup, rerun or recovery
key), and who did it. Never the link itself.

## When it goes wrong

- **The owner lost their phone:** not this SOP: [getting ownership back](ownership-recovery.md).
- **The link expired:** rerun the tool; the old link is dead anyway.
- **The server cannot be reached:** use the provider's rescue console with the owner's account (recovery
  essentials, [disaster recovery](../disaster-recovery.md)).
- **A link was exposed:** create a new one at once (which ends the old one) and tell the owner.

## Private companion

The server, container names and the administrators' accounts are in the private operations repository.
