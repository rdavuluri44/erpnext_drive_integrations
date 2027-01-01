# Changing the approved passkey providers (A5)

**Status:** in use · **Owner of this SOP:** operator · **Last reviewed:** 2 December 2026

The workflow and its rules are in the guide [sign-in](../guides/sign-in.md).

## Purpose

Only passkeys from accepted providers sign in: the key our phone app makes (ERP Mobile), and Apple Passwords for
the Apple exception group (owner, 2 December 2026, P82). Google Password Manager, Samsung Pass, Bitwarden, Chrome on
Mac and security keys are refused; they are kept in the file's `refused` list for the record (P79 accepted the first
four until then). The list exists in several places the sign-in service needs, so a change made by hand in one place
leaves the others behind. Our app is not in the sign-in service's own provider list: the copies name Apple
Passwords only, and only the app-keys rule (`integrations/authentik/app-keys`) lets the app's keys in, together with
its gates. Never install this list on a sign-in service where the app-keys rule is not fully applied: nobody but the Apple group could
sign in there (owner, 1 January 2027: production is a decision of its own).

**Outside readers have a list of their own** (`outside_readers` in the same file, 28 December 2026, P414): Windows Hello, Apple Passwords, Chrome on Mac. It holds only in their own two flows
([guide](../guides/sign-in.md#outside-readers)). Never copy a mark from it into the list for everybody. A change there goes the same way; in step 4 apply `outside-reader/outside_reader.py`.

## Who

- **Owner:** decides to add or remove a provider (the "go").
- **Operator:** makes the change through a pull request and applies it.

## When

When the owner decides a provider is added or removed, for example when people cannot register with the ones on
the list.

## Steps

1. Edit `integrations/authentik/passkey-providers.json` on a branch: an accepted provider goes in `providers` with
   its kind (`app`, `apple-group` or `synced`), a removed one moves to `refused` with the date of the owner's word.
   An `app` provider also needs the app-keys profile's `app_aaguid` and signing digests.
2. Run `tools/sync_passkey_providers.py`; it rewrites every copy the sign-in service needs. Commit the result.
3. Run `tests/test_passkey_providers.py`. Open the pull request with the owner's reason.
4. Apply it to the test sign-in service first, together with the app-keys rule
   (`configure_app_keys.sh <server> <profile> apply <backup dir>`, then its `native-test` and `smoke.sh`); register
   a passkey from the new provider with a made-up account, and check that a provider not on the list is refused.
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
