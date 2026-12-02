# Licence and contract review before the first client (J5)

**Status:** in use · **Owner of this SOP:** owner · **Last reviewed:** 1 December 2026

## Purpose

Before the first client signs, check that what we run and ship lets us serve a client under our branding, and that the contract says what the system really does. The owner decided on 1 December 2026 ("as recommended") that the owner schedules this review before the first client signs.

## Who

- **Owner:** schedules the review, reads the result, and signs off. Asks for legal advice where needed.
- **Operator or agent:** prepares the material below.

## When

Once, before the first client contract is signed. Again whenever a new app is adopted, a licence changes (see `upstream-licence-change.md`), or the service offered changes.

## Steps

1. **Licences:** from `docs/open-source.json`, list every app and library we run or ship, its licence (read from the licence file itself, not the label), and what it asks of us: notices, publishing our changes (AGPL for this repository), an About entry. Flag anything not on the accepted list.
2. **Branding:** confirm each upstream allows its branding to be replaced by ours, and that our own name and logo are replaced in a client's deployment where the contract says so (`replace-branding.md`).
3. **Data and privacy:** list what personal data the system keeps: faces, locations, real IP addresses, payslips, mail. For each, list where it is kept, how long, and who can read it, from the SOPs and guides. Compare this with the contract and the privacy notice.
4. **Service promises:** compare the contract's uptime, backup, restore and support promises with what the runbooks and SOPs deliver.
5. **Record:** write the result, any gap and the owner's decision on it in the private records. A gap that needs work becomes a P item.

## Checks

- Every app in the open-source list has its licence and obligations written down.
- The contract does not promise anything an SOP does not deliver.

## Record

The private records hold the review, with its date and the owner's sign-off. Client names never enter this public repository.

## When it goes wrong

- **A licence is not on the accepted list:** stop. Follow `upstream-licence-change.md` before the client signs.
- **The contract promises more than the system does:** change the contract, or open a P item and delay signing. The owner decides.
