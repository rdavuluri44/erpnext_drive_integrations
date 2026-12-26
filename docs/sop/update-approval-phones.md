# The phones that approve updates: adding and removing one

**Status:** draft, applies when built (P198: every step is on the page `/admin-updates`) · **Owner of this SOP:** owner ·
**Last reviewed:** 26 December 2026

The rules are in the guide [updates approved on a phone](../guides/updates-approved-on-a-phone.md).

## Purpose

A phone on this list can give every PC a program. The approving screen shows a code of the new phone, but nothing shows the same code on that phone, so
only people can make sure that it is the right one.

## Who

The owner makes the first list. After that **one person does both:** whoever starts a change on their own computer approves it on their own phone, and that phone must
count already. The person of the new phone only sits beside them.

## When

A: once per product. B: production's second phone, a new administrator or a new phone of an old one. C: a phone is lost, or an administrator is removed, leaves or is paused.
**The system does not do C by itself;** it tells the administrators every day until it is done. D: every phone on the list is lost.

## Steps

### A. The first phone

The owner, signed in on their own computer, opens `/admin-updates` and chooses "Use my phone". They must be an administrator too. "Download" gives `trusted_phones.json`; the operator puts it into the private
`config.json` as `trusted_phones`, and checks that `product` is the same in both. It can be made again until the first update is approved; after that, only B and C.

### B. Adding a phone

1. The two people sit together. The new phone's person is an administrator and has set up their key phone.
2. You, whose phone counts, open `/admin-updates` on your own computer, choose the person, and approve on your phone with the fingerprint. **A request on your phone that you did not start
   just now: "Not me".**
3. Never approve a phone for somebody who asked by mail or chat.

### C. Removing a phone

1. Another administrator, or the owner, chooses "Remove ...'s phone?" on `/admin-updates`, compares the code with the list (two phones may belong to one person), and approves on a phone that counts. For a lost phone: at once.
2. **Look at the page once more.** If it asks for the version that is out again (`phone_removed` in the overview), that one was approved on the phone you removed: approve it on
   another ([release](windows-client-release.md), C), or the PCs get no update from it any more.
3. The new list goes to the update server by itself. Until a PC has read it, the old phone still counts there.

**How many phones** (owner, 26 December 2026): a test site's list holds only the owner's phone; production has two people's, and either one approves alone, not both together. The system does
not enforce it. ~~Always two~~ (replaced 26 December 2026). The last one cannot be removed. When all are lost, every PC needs a visit (D); on a test site one lost phone is enough for that.

### D. Every phone on the list is lost

1. **Is one administrator of the list only paused?** A pause counts as "cannot act". If it is to end anyway, the owner lifts it first; that administrator then adds the owner's new phone (B), and no PC is visited.
2. The owner is an administrator (or adds themselves) and has set up a new key phone.
3. On their own computer the owner opens `/admin-updates`. It says that no phone on the list can approve any more: a reason, then approve on the new phone. ("Cancel" puts the question away until the page is opened again.)
4. The operator puts the new `trusted_phones` ("Download") into the private `config.json`, builds a **higher version** ([release](windows-client-release.md), A); it is approved on the new phone. A build made for the old
   phones is refused (`release_phones`).
5. In production add a second person's phone now (B), before the visits.
6. **Visit every PC:** start the new setup file there, as the person's own Windows user. It installs over the old version; what the program keeps stays. Tick off a list of all PCs. A PC not visited goes on working but
   gets no update, also no urgent one.

## Checks

The overview shows exactly the phones of the owner and of today's administrators; compare after every change of an administrator, and every quarter.

## Record

Date, whose phone, added or removed, who approved. The reason stays in the business system.

## When it goes wrong

- **A phone is on the list that nobody knows:** treat the business system as broken into. Remove it from a phone you trust, publish the list, tell the owner,
  and look at which versions were approved since.
- **`phone_not_trusted`:** your own phone does not count (yet). A new phone of yours is a new phone here too.
- **`phones_exist` at D:** a phone of the list belongs to an administrator who can act. Ask that person to add yours (B).
- **After a visit the old version is back:** the new one did not start there, and with the old one the old phones came back. That PC needs another visit.

## Private companion

Whose phones are on the list.
