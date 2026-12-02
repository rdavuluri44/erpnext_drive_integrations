# The photo store's Drive account and its token

**Status:** in use · **Owner of this SOP:** operator · **Last reviewed:** 1 December 2026 (P162)

## Purpose

Site photos from the phone app are written into each project's Drive space by one dedicated Drive account that
belongs to the ERP (owner, 24 November 2026, P74). The account and its first app token are made by hand; after
that the ERP renews the token by itself. When the renewal fails, nobody's photos are stored, so a person must
notice and act.

## Who

- **Operator:** makes the account and the first token, puts the token on the server, and fixes a failed renewal.
- **Admin:** reads the alert and calls the operator.

## When

- At set-up of a new site (production or test).
- When the admin inbox reports that the store could not write or renew its token.
- After a test data refresh: the test site needs its own account and token, never production's.

## Steps

### Set up

1. In Drive, make one account for the store (a neutral name such as `erp-photo-store`). It may create project spaces;
   it is nobody's personal account and nobody signs in with it.
2. Make its first app token with Drive's own command line on the server:
   `ocis auth-app create --user-name=<account> --expiration=720h`. The token goes straight into the ERP's private
   site config, never into a chat, a ticket or Git.
3. In the ERP's site config, `drive_store`: `url` (Drive's internal address), `account`, `account_id`, `token`.
   Run `bench migrate`.
4. Check: take a photo in the phone app, see it in the project's space under the site and date folder, with its
   tags and a 256 px preview.

### When the renewal fails

1. The ERP renews the token by itself when it ends within five days; it never renews for a different account.
2. If the admin inbox reports a failed renewal, the operator makes a new token as in step 2 and replaces it in the
   site config. Photos sent meanwhile wait on the phones and are sent again; nothing is lost.

## Checks

- The store account is not enrolled in the document worker, and site people have no write rights in project photo
  spaces ([document worker](document-worker-enrolment.md)).
- **Nobody deletes a work photo** (owner, 24 November 2026): not people, not the store, not the admin.

## Record

The set-up date, the account name and each manual token replacement: in the private companion. The token itself
only on the server.

## When it goes wrong

- **A test site writes into production's Drive:** stop the test site's store at once (remove `drive_store` from its
  site config), tell the owner, record it as an incident. Each site has its own account and token.
- **Photos missing from a space:** check the store's Error Log entries and the token's expiry before anything else.

## Decisions behind this SOP

- 24 November 2026 (owner, P74): work photos in each project's Drive space, reached only through the ERP; access
  follows site membership; nobody deletes a work photo; receipts and scans go to the DMS instead.

## Private companion

The account name per site, where its token lives, and the dates of manual replacements are in the private
operations repository.
