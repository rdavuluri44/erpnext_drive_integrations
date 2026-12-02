# Enrolling a person in the document worker

**Status:** in use · **Owner of this SOP:** operator · **Last reviewed:** 1 December 2026 (P162)

## Purpose

The document worker takes new files from a person's Drive into the DMS (Paperless), keeping who may see them, and
leaves a link back in Drive. It works only for people who are enrolled, with their own Drive and DMS tokens. Who is
enrolled, and which person processes the shared office space, are set by hand; a wrong enrolment can make a
personal document visible to others, so the steps are written here.

## Who

- **Owner:** names the person whose enrolment processes the shared office space (the office processor).
- **Operator:** enrols and removes people, on the admin's word.
- **Admin:** asks for an enrolment for a joiner who needs the DMS; asks for removal for a leaver.

## When

- A person who needs their documents in the DMS joins ([joiner access](joiner-access.md)).
- A person leaves (remove their enrolment the same day, [leavers](leaver-offboarding.md)).
- After a test data refresh: run `tools/retarget_worker.py` so the test DMS links point at the test sites.

## Steps

1. Get the person's Drive user ID and a Drive app token, and their DMS user ID and API token. Tokens go straight to
   the server's private worker configuration; never into a chat, a ticket or Git.
2. `tools/enroll_worker.py` with those values and the office group.
3. **Never enrol the photo store's Drive account**, and never enrol anyone for a project photo space: site photos
   stay in Drive only ([photo store account](photo-store-drive-account.md)).
4. Check: the person uploads a PDF to their personal Drive folder; within a cycle it appears in the DMS, owned by
   them, tagged "ownCloud Personal"; in Drive it gets the tags `paperless` and `dms-<id>` and a shortcut in a
   `DMS Links` folder beside it.

## How it decides who sees a document

- **Personal drives** are read only through their owner's own enrolment; the document belongs to that person alone.
- **The shared office space** is read only through the office processor's enrolment; its documents are visible to
  the office group ("ownCloud Office").
- **Other project spaces are skipped.**
- **A duplicate** is reused only within the same owner and the same sharing; a duplicate whose sharing differs stops
  with "manual review required", so a personal document never becomes shared by accident.
- The worker never deletes in Drive and never changes the original file.

## Checks

- Every enrolled person still works here; nobody who left is enrolled.
- The office processor is the person the owner named.

## Record

Who was enrolled or removed, when, and on whose word: in the private companion. The tokens only on the server.

## When it goes wrong

- **A refused worker token** (the worker's log shows `HTTP Error 401` and its health file counts errors): first find
  which side refuses. A traceback ending in the cycle's Drive call (`/graph/v1.0/me/drives` or `/remote.php/dav/…`)
  is the person's Drive credential; a DMS call (`/api/…`) is their DMS token. Check the token without showing it,
  with a call from inside the worker that prints only the status code. The worker renews its own 30-day Drive
  credential five days before it expires; if Drive still refuses it, or the DMS refuses its token, enrol the person
  again with `tools/enroll_worker.py` (new tokens go straight into the worker's private configuration), then restart
  only the worker. On the test site `enroll_worker.py` also deletes every DMS token copied from production, so tell
  anyone else testing the DMS first. Confirm with the check in step 4, and record it as a manual live change.

- **"Manual review required":** look at both copies with the people concerned and decide which sharing is right;
  never force the shared one.
- **A document appears shared that should be personal:** remove it from the office group's view at once, tell the
  owner, and find which enrolment read it.

## Decisions behind this SOP

- 24 November 2026 (owner, P74): project photo spaces stay outside the worker; receipts, bills and scans go to the
  DMS.
- The worker's rules above (each document keeps its owner's permissions; the office space only through the office
  processor; the tags and the `DMS Links` shortcut) were built with the worker and are recorded in the decision log
  under "The document worker keeps each document's owner" (P162).

## Private companion

The enrolled people, the office processor and where the worker's configuration lives are in the private operations
repository.
