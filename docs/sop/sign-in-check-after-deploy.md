# The sign-in and sign-out check after a deploy (A8)

**Status:** in use · **Owner of this SOP:** owner · **Last reviewed:** 1 December 2026

The workflow and its rules are in the guides [sign-in](../guides/sign-in.md) and [the Desk](../guides/desk-portal.md).

## Purpose

The unit tests cannot see the live sign-in mapping or the browser's redirects. A deploy of the business system or
the sign-in service can break the approval claim, the passkey prompt or the sign-out path without any test failing.
A person checks it in a browser.

## Who

- **Owner** (or the operator, who reports the result to the owner).

## When

After **every** deploy of the business system or the sign-in service, on the test site first and on production after
promotion.

## Steps

1. In a fresh browser session (a private window), open the company website, then "Employee Zone".
2. The sign-in service asks for the passkey **once**; sign in with it.
3. The Desk opens. Open the business system, Drive, the document system and mail from the bar; none asks to sign in
   again.
4. Sign out from the person's button. You land on the company website (on the test site: the test site's own
   landing page, owner, 1 December 2026, P133).
5. Open the Desk's address again: the sign-in service asks for the passkey; nothing opens without it. Open Mail and
   chat from the Desk: they sign in again by themselves inside the Desk, with no second prompt (P139).
6. On the phone app: sign in and sign out once.
7. **Once, with the release that brings the renewal rule (P216, RT-1):** the migrate's patch
   `native_sign_in_chains` closes every older renewal token of each phone sign-in and keeps the newest. Write in the
   release record that two phones may have to sign in again through the browser, and why: (a) a phone whose renewal
   answer was lost during the migrate holds an older pair, which the patch closed; (b) two installs of the app
   authorized from the same browser sign-in on the same device kind share one sign-in, and only the newest pair is
   kept. Neither is a copied token; tell the person to sign in again.
8. **After a rebuild or upgrade of the sign-in service only:** in its admin screens, check that both **Invite users**
   and **Invitations** are there (24 November 2026, P49). Without them nobody can be invited.

## Checks

- One passkey prompt per sign-in; no application asks again.
- After sign-out, no application opens without a new sign-in.
- A made-up account outside the approved-user group is refused.

## Record

The result, with the deployed commit, in the pull request (test) or the release record (production).

## When it goes wrong

- **A second prompt, a loop, or an application that stays signed in:** roll back the release on that stack
  ([production release](production-release.md)) and record what was seen.
- **"This identity is not approved":** check the approval claim mapping and `cloud_approved_claim`
  ([sign-in](../guides/sign-in.md), section 5).

## Private companion

The addresses to open are in the private operations repository.
