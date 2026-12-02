# Moving a mail domain to our mail server

**Status:** designed (P19, P70; paused by the owner until sign-up and enrolment are ready) · **Owner of this SOP:**
owner · **Last reviewed:** 1 December 2026 (P162)

## Purpose

Moving a domain's mail from another provider to our server changes where the world delivers mail. Done in the wrong
order, mail is lost or bounces. The order, the checks and the way back are written here.

## Who

- **Owner:** approves the window and every DNS change; holds the registrar and DNS accounts.
- **Operator:** prepares our server, copies the mailboxes, checks delivery.

## When

When the owner starts the move of a domain (P19, P70).

## Steps

1. **Before anything changes:**
   - the old provider stays active through the whole move and the rollback window;
   - our server's reverse DNS (PTR) and outside delivery are verified;
   - the owner's decisions for this move are written down: mail only (contacts and calendars stay out of scope), and
     where the domain's DNS is managed during the move (owner, 27 November 2026: it stays with its current DNS
     provider for the move; the registrar transfer is a later, separate step, before any cancellation of the old
     service).
2. **Prepare our server:** add the domain and its own DKIM keys from the private profile, through the repository
   (a pull request; never by hand), rehearsed first on the test site with a made-up domain.
3. **Mailboxes:** make each mailbox as the owner decided ([mailboxes](mailboxes-and-membership.md)), then copy the
   old mail with a documented, tested route; reconcile every folder, the dates and the flags, and keep a protected
   copy of the source.
4. **DNS, in the owner's window:** SPF, DKIM and DMARC first; MX last. Keep the old route and reconcile mail that
   reached either side during the rollback window.
5. **Check:** a message from outside arrives; a reply reaches outside; the mail lands in the inbox, not spam.

## Checks

- No message is lost: both sides reconciled at the end of the window.
- The old provider is not cancelled before the registrar transfer is done.

## Record

Each step, its time and the owner's go: in the release record and the private companion.

## When it goes wrong

- **Mail bounces or vanishes after the MX change:** put the MX back to the old provider (the rollback), tell the
  owner, reconcile.

## Decisions behind this SOP

- 21 November 2026 (owner): the domain move is taken up together with the production mail domain on our server
  (P19, P70).
- 27 November 2026 (owner, P19): mail only; existing mailboxes move as personal mailboxes; DNS stays with its current
  provider for the move; paused until sign-up and enrolment are ready.

## Private companion

The domains, the mailboxes, the DNS and registrar accounts and the move plan are in the private operations
repository.
