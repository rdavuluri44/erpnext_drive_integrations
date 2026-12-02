# The mail sender accounts of the ERP and the sign-in service

**Status:** in use · **Owner of this SOP:** operator · **Last reviewed:** 1 December 2026 (P162)

## Purpose

The ERP and the sign-in service send their mail (notices, invitations, recovery links, alerts) through two
sender-only service accounts on our mail server. Each may only sign in and send, from the shared `noreply` address,
and only from its own listed networks. They are made by a tool, but their networks, their passwords and where the
ERP and the sign-in service keep them are set by hand. A wrong network stops all system mail; a leaked password
lets someone send as the company.

## Who

- **Operator:** makes and changes the accounts, and enters them in the ERP and the sign-in service.
- **Owner:** gives the go for a production change, as for any production change.

## When

- At set-up of the mail server.
- When the ERP's or the sign-in service's network address changes (a move, a recreate on another network).
- When a sender's password may have been seen, or once a year.

## Steps

1. Put the senders in the private profile: one per sender (for example `smtp-erp`, `identity-noreply`),
   `shared_sender: noreply`, and a non-empty `allowed_networks` list for each.
2. Run `integrations/mail/smtp_senders.py --profile <private> --output <private>` on production (it refuses test).
   It makes or reuses each account (sign in and send only, a member of `noreply`, its app password limited to the
   listed networks) and writes the password only to the private output.
3. **ERP:** in the Email Account, use the `noreply` address as From, the service identity as login, its password,
   the SMTP host name, port 465 and SSL; no incoming mail.
4. **Sign-in service:** its mail settings use its own service identity, SSL on 465 and the `noreply` From address.
5. Check: an authenticated TLS connection works and a test message arrives with the expected sender, to a recipient
   who agreed to receive it.

## Checks

- Each account can only sign in and send; it reads no mailbox.
- Each account's networks are only the sending service's own.
- No password is in Git, a chat, a ticket or a browser.

## Record

Which accounts exist, their networks and the date of each change or rotation: in the private companion. Passwords
only in the ERP's and the sign-in service's encrypted fields and the private output.

## When it goes wrong

- **System mail stops after a move:** the sender's networks no longer match; update `allowed_networks`, run the tool
  again (it keeps the same credentials), check again.
- **A password may have been seen:** make a new one by removing the old credential and running the tool; update the
  ERP or the sign-in service at once; record it.

## Decisions behind this SOP

- "Sole integration sender" (`docs/mail-smtp.md`): one sender-only service account each for the ERP and the
  sign-in service, limited to their networks.
- 27 November 2026 (owner, P57): the boot check's alert mail may connect to the mail server's private address while
  still checking the certificate.
- 29 November 2026 (owner, P18): people use mail only in our own clients; port 465 is open only for these sender
  accounts, on a private address.

## Private companion

The account names per site, their networks and where their passwords are kept are in the private operations
repository.
