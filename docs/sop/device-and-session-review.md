# Device and session review (A12)

**Status:** draft, applies when built (P82) · **Owner of this SOP:** admin · **Last reviewed:** 1 December 2026

The rules are in the guides [sign-in](../guides/sign-in.md) and [leavers](../guides/leavers.md).

## Purpose

Under P82 each person has one phone and one computer session, keys unused for a set number of days are removed by
the sign-in server, and office computers carry company certificates. A key on a phone that was lost, left in a
drawer or passed on without anyone saying so is a way in. The review finds what the automatic removal does not.

## Who

- **Admin:** reviews and removes.
- **Project manager:** confirms in person when a field phone is in doubt.

## When

Once a month, and whenever a person leaves or reports a lost or replaced device.

## Steps

1. List each person's registered devices, keys and open sessions in the sign-in service.
2. Remove any device or key of a person who has left, and any second phone or computer session beyond the one
   allowed.
3. Check the unused-key grace days per group (7 when not set; the admin sets them per group, owner, 26 November
   2026); keys past the period should already be gone.
4. For a device in doubt, ask the project manager to check the phone in person before removing it.
5. **Tablets:** a tablet (Android or iPad) has a key only if it was asked for and the admin approved it (owner,
   30 November 2026). Remove any tablet key nobody asked for. A tablet key signs in that tablet only.
6. **Office computers:** check the list of allowed computer certificates
   ([office computer certificates](office-computer-certificates.md)); remove every computer that left the office,
   was replaced or is unknown.
7. **Phones below Android 14:** note how many active phones the app reports below Android 14. Computer sign-in by
   QR runs through our own app on those phones only for as long as any remain (owner, 26 November 2026); when the
   count reaches zero, tell the owner, so the add-on can be retired.
8. **Sign-in places:** the sign-in service keeps each sign-in's approximate place (city and country) for 90 days,
   then only the learned usual places; only the sign-in admin sees them (owner, 26 November 2026). Unusual places
   are handled as they arrive ([admin alerts](admin-alerts-and-daily-checks.md)); here, check that office and site
   networks are still marked as usual and that no person's place list is kept longer.

9. **A phone that keeps being signed out, or a sign-in ended as `refresh_reused`:** open the person's (or the
   phone's) newest app requests: on the admin's phone, or in the Desk report **App Request Trace** (System Manager;
   kept 14 days by default). `refresh_reused` means an old renewal token was sent again after the newer pair was
   already in use: the sign-in was ended for safety. The person did nothing wrong; they sign in again. Again and
   again, or with no lost signal to explain it, treat it as a copied token: [block the person now](block-a-person-now.md) and tell the owner (owner, TR-1 and
   RT-1 on #225, P216).

## Checks

- No leaver holds a key, device or session.
- Nobody holds more than the allowed phone and computer session (the Apple exception group excepted until the Apple
  app exists).

## Record

The date, what was removed and why, in the private operations repository.

## When it goes wrong

- **A key was used after its owner left:** end its sessions, remove it, and tell the owner at once; treat it as an
  incident.

## Private companion

None beyond the review records.
