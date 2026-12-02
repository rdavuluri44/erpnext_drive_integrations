# Office computers: issuing and removing company certificates (A17)

**Status:** draft, applies when built (P82) · **Owner of this SOP:** admin · **Last reviewed:** 1 December 2026

The rules are in the guide [sign-in](../guides/sign-in.md).

## Purpose

Office computers are bound to the company by a certificate from our own certificate authority (smallstep step-ca),
not by the sign-in service's paid stage (owner, 26 November 2026, decision "Office computers are bound by company
certificates, not authentik's paid stage"). The proxy asks for the certificate on the host names computers use, and
the sign-in service checks it against an allow-list the admin keeps. A computer that is not on the list cannot sign
in, even with a valid passkey. A certificate left on a computer that left the office is a way in.

## Who

- **Admin:** issues, lists and removes computer certificates.
- **Manager:** asks for a computer to be added, and says when one leaves or is replaced.

## When

- A new office computer, or a replaced one.
- A computer leaves the office, is sold, scrapped, lost or stolen.
- Every month, in the [device and session review](device-and-session-review.md).

## Steps

1. **New computer:** on the manager's request, issue a certificate for that computer from the certificate
   authority, install it in the computer's own protected store so it cannot be copied off, and add the computer to
   the allow-list with its name and the person or desk it belongs to.
2. Check from that computer that the Desk opens after the passkey, and from a computer without the certificate that
   it is refused.
3. **Computer leaves or is lost:** remove it from the allow-list at once and revoke its certificate. For a lost or
   stolen computer, also end the sessions of the people who used it.
4. The phone app's host names never ask for a certificate; nothing is installed on phones.

## Checks

- Every computer on the allow-list is in the office and named.
- A revoked certificate is refused.

## Record

The date, the computer, who asked and what was done, in the private operations repository.

## When it goes wrong

- **A computer on the list is not in the office:** remove it and tell the owner; treat it as an incident if it was
  used.
- **A person cannot sign in from an office computer:** check that the computer is on the list and its certificate
  has not expired; never take the certificate check off for one person.

## Private companion

The certificate authority's address, the host names and the allow-list are in the private operations repository.
