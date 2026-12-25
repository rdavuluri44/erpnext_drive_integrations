# The phones that approve updates: adding and removing one

**Status:** draft, applies when built (P198: the calls are built, the administrator's page is not) · **Owner of this SOP:** owner ·
**Last reviewed:** 25 December 2026

The rules are in the guide [updates approved on a phone](../guides/updates-approved-on-a-phone.md).

## Purpose

A phone on this list can give every PC a program. The approving screen shows a code of the new phone, but nothing shows the same code on that phone, so
only people can make sure that it is the right one.

## Who

The owner makes the first list. After that **one person does both:** whoever starts a change on their own computer approves it on their own phone, and that phone must
count already. The person of the new phone only sits beside them.

## When

A: once per product. B: a new administrator or a new phone of an old one. C: a phone is lost, or an administrator is removed, leaves or is paused.
**The system does not do C by itself.**

## Steps

### A. The first phone

The owner, signed in on their own computer, makes the first list (`first_phones`). Today they must be an administrator too. The operator puts the answer,
`trusted_phones`, into the private `config.json`. It can be made again until the first update is approved; after that, only B and C.

### B. Adding a phone

1. The two people sit together. The new phone's person is an administrator and has set up their key phone.
2. You, whose phone counts, start it on your own computer (`start_phones`, `add`) and approve on your phone with the fingerprint. **A request on your phone that you did not start
   just now: "Not me".**
3. Never approve a phone for somebody who asked by mail or chat.

### C. Removing a phone

1. Another administrator, or the owner, starts it (`start_phones`, `remove`) and approves on a phone that counts. For a lost phone: at once.
2. **Look at `phone_removed` in the overview.** If it is true, the update that is out was approved on that phone: approve the same version again on
   another ([release](windows-client-release.md), C), or the PCs get no update from it any more.
3. The operator copies the new list to the update server. Until a PC has read it, the old phone still counts there.

**Always keep two people's phones on the list.** The last one cannot be removed. When all are lost, every PC needs a new setup file by hand, **and the server
has no way yet to begin a new list** (below).

## Checks

The overview shows exactly the phones of the owner and of today's administrators; compare after every change of an administrator, and every quarter.

## Record

Date, whose phone, added or removed, who approved. In the reason write nothing private: the published list carries it.

## When it goes wrong

- **A phone is on the list that nobody knows:** treat the business system as broken into. Remove it from a phone you trust, publish the list, tell the owner,
  and look at which versions were approved since.
- **`phone_not_trusted`:** your own phone does not count (yet). A new phone of yours is a new phone here too.
- **All phones on the list are lost:** every PC needs a new setup file with a new first list. Once an update was approved, `first_phones` answers `phones_exist` and no
  call or command starts over: this is a gap to be closed (P198). Until then the developer must help on the server.

## Private companion

Whose phones are on the list.
