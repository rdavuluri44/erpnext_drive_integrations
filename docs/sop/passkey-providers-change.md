# Changing the approved passkey providers (A5)

**Status:** in use · **Owner of this SOP:** operator · **Last reviewed:** 1 December 2026

The workflow and its rules are in the guide [sign-in](../guides/sign-in.md).

## Purpose

Only passkeys from approved providers are accepted: Apple Passwords, Bitwarden (also with Vaultwarden), Google
Password Manager and Chrome on Mac (owner, 25 November 2026, P79). Anything else is refused, including providers
that report no identity. The list exists in several places the sign-in service needs, so a change made by hand in
one place leaves the others behind.

**Outside readers have a list of their own** (`outside_readers` in the same file, 28 December 2026, P414): Windows Hello, Apple Passwords, Chrome on Mac. It holds only in their own two flows
([guide](../guides/sign-in.md#outside-readers)). Never copy a mark from it into the list for everybody. A change there goes the same way; in step 4 apply `outside-reader/outside_reader.py`.

## Who

- **Owner:** decides to add or remove a provider (the "go").
- **Operator:** makes the change through a pull request and applies it.

## When

When the owner decides a provider is added or removed, for example when people cannot register with the ones on
the list.

## Steps

1. Edit `integrations/authentik/passkey-providers.json` on a branch.
2. Run `tools/sync_passkey_providers.py`; it rewrites every copy the sign-in service needs. Commit the result.
3. Run `tests/test_passkey_providers.py`. Open the pull request with the owner's reason.
4. Apply it to the test sign-in service first; register a passkey from the new provider with a made-up account, and
   check that a provider not on the list is refused.
5. After the owner merges, apply it to production with the [production release](production-release.md) steps.

## Checks

- Every copy matches the file (the test fails otherwise).
- A passkey from a removed provider is refused at the next sign-in; people who used it registered a new one first.

## Record

The decision-log entry in the same pull request (what was added or removed, and why), and the release record.

## When it goes wrong

- **People are locked out after a removal:** add the provider back through the same steps, then move those people
  to an approved provider one by one with a recovery invitation ([invite a user](invite-a-user.md)).
- **The copies disagree:** rerun the sync tool; never edit a copy by hand.

## Private companion

None.
