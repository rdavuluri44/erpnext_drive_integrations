# A secret exposed, and rotating secrets (H1)

**Status:** in use for exposure; rotation by hand · **Owner of this SOP:** the operator; the owner decides rotation ·
**Last reviewed:** 1 December 2026

The rules are in `AGENTS.md` ("Never print secret values"; "Keep environment-specific secrets and business data
outside Git") and in the guides [building and deploying](../guides/operations-build-and-deploy.md) and
[backups and recovery](../guides/operations-backups-and-recovery.md).

## Purpose

Secrets stay outside Git, out of chats, logs and outputs. When one is exposed anyway, it is reported at once and
replaced, so the exposed copy is worthless.

## Who

- **Whoever notices** (person or agent) reports at once.
- **Operator:** rotates the secret on the servers.
- **Owner:** decides the rotation and its moment; keeps recovery items in the password manager.

## When

At once, on any exposure: printed in a terminal or chat, committed to Git (even on a branch), pasted in a pull
request, an issue or a ticket, sent by mail, or left in a file outside its protected place. Also when a person with
access leaves, and **once a year for every long-lived service token** (API keys, app passwords, service accounts'
tokens, signing and webhook keys) (owner, 1 December 2026, "as recommended"). The operator keeps the list of
long-lived secrets with each one's last rotation date in the private companion and works through it in the month the
year is up.

## Steps

1. **Never print a secret to check it:** show key names, or "same / different", never values; redaction covers
   nested values. Pass secrets between steps on the server.
2. **On exposure:** tell the owner at once, in plain words: which secret (its name, not its value), where it was
   exposed, who could have seen it.
3. **Propose rotation** and, on the owner's word, rotate: make the new value on the server or in the provider, update
   every place that uses it (from the private list of where each secret lives), restart what reads it, check the
   service works, then revoke the old value.
4. **If it reached Git:** remove it from the current files at once; the owner decides whether history is rewritten.
   Rotation is needed either way, because a public push can already have been copied.
5. **Record** the event (what, when, rotated or not) in the handover and an event receipt; never the value.

## Checks

- The old value no longer works.
- Nothing in the repository, the handover or the logs holds the value.

## Record

The private handover and event receipts (names and dates only).

## When it goes wrong

- **A service breaks after rotation:** find the place still holding the old value (the private list); never put the
  old value back.
- **The secret cannot be rotated** (for example a provider's recovery code): tell the owner, who decides.

## Private companion

The list of every secret, where it lives and how to rotate it, is in the private operations repository; the values
are in the owner's password manager and on the servers only.
