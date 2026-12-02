# Reading the mail archive

**Status:** in use · **Owner of this SOP:** owner · **Last reviewed:** 1 December 2026 (P162)

## Purpose

Every message that passes the mail server is copied into an archive that nobody can delete from. One dedicated reader
account may read it, read-only. Reading someone's company mail is a serious step, so who may ask, who reads and how
it is recorded are written here. The reader's sign-ins are the access log.

## Who

- **Owner:** approves every look into the archive. For a leaver's mail, only the owner opens it (owner,
  1 December 2026; [leavers](leaver-offboarding.md)).
- **The archive reader:** one dedicated account in the group Mail Archive Readers; it signs in with a passkey, to
  mail only.
- **Admin:** keeps the reader account and its group membership.

## When

- A business or legal request to find a message (a dispute, an audit, a leaver's mail the owner needs).
- Once a quarter: review the reader's sign-ins.

## Steps

1. The request names what is looked for and why. The owner approves it in writing.
2. The reader signs in to the webmail with the reader account's passkey and searches the archive, read-only.
3. Only the messages asked for are passed on.
4. **Quarterly review:** the owner reads the list of the reader's sign-ins (the mail server's log of `auth.success`
   for that account) and checks that each one matches an approved request.

## Checks

- Every sign-in of the reader matches an approved request.
- Nobody but the reader account is in Mail Archive Readers.

## Record

Each request, its approval, the date and what was passed on: in the private companion. The sign-ins are in the mail
server's log on its data volume, which is backed up.

## When it goes wrong

- **A sign-in with no approved request:** tell the owner at once; remove the reader's passkey; find who used it.
- **The log is missing:** the log folder must be on the data volume ([mail server after a restart](mail-server-restart.md)).

## Decisions behind this SOP

- 24 November 2026 (P69): a journal copy of every message, no permanent deletion, one read-only reader whose
  sign-ins are the access log.
- 26 November 2026 (P69): the archive reader signs in with a passkey, to mail only.
- 1 December 2026 (owner): after a person leaves, only the owner opens their mail.
- 1 December 2026 (owner, "as recommended"): the reader's sign-ins are reviewed once a quarter, at the quarterly
  recovery check (`quarterly-recovery-check.md`).

## Private companion

The reader account, its group and the request record are in the private operations repository.
