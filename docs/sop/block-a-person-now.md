# Block a person now, from the admin's phone

**Status:** applies when the phone app's screen is released (server calls built, owner's go 6 December 2026) · **Owner of this SOP:** admin · **Last reviewed:** 25 December 2026

The rules are in the guide [device and presence](../guides/device-and-presence.md), section "Block a person now".

## Purpose

A person's phone is lost or stolen, an account is taken over, or someone must lose access at once. One action on
the admin's phone removes the person's face phones, suspends their phone key at the sign-in service and ends all
their sign-in sessions. It is a manual decision: nothing blocks a person by itself.

## Who

- **Admin**, on their own key phone, after the day's check-in. Never for oneself.
- **The owner cannot be blocked** (owner, 25 December 2026, P398, with the release that brings it). ~~An owner's account may be blocked by an
  admin; every owner is then told at once in their ERP notifications and by mail, without names (P242, owner, 14 December 2026).~~ *Replaced*,
  because a stolen administrator phone could shut the owner out. Once an owner is set up, this holds.
- **Another administrator is paused instead:** [emergency pause](administrator-emergency-pause.md). Only the owner lifts that.
- **Before an owner is set up,** another admin may be blocked only while a second admin with an enrolled phone key is left; otherwise the
  server refuses (`last_admin`) so the site is never locked out. Use
  [the first administrator and emergency sign-in](first-administrator-and-emergency-sign-in.md) if that was the
  intent.

## When

When a phone is lost or stolen, a person is suspected of misuse, or a leaver must lose access before HR finishes
([leaver off-boarding](leaver-offboarding.md)).

## Steps

1. Open the person in the admin screens (the lists of face phones, blocked tablets and sign-ups help find them).
2. Press "Block now", write the reason (5 to 1,000 characters; who, when and why is kept) and confirm.
3. Read the answer: each of the three steps (face phones, phone key, sessions) shows **done**, **nothing to do** or
   **failed** with a code. For every **failed** step, finish it by hand: remove the face phone in the Desk (Field Face
   Phone), suspend the key or end the sessions at the sign-in service. The sessions step also ends Drive, mail and chat
   (P198); when it **failed** because the sign-in service or chat did not answer, the system goes on asking for a day. The admin also gets a critical alert when a
   step failed. When it says "Not done: this person's phone may still send waiting work. Block the person again.", do
   just that: a send-only token is left (point 5), and the sign-in service cannot end it.
4. Tell the person's project manager and HR.
5. A lost or stolen phone may still hold entries made before it was lost and a send-only token that sends them while
   the phone is locked (owner, 6 December 2026; the guide's "Sending while the phone is locked"). Ending the
   sessions in step 3 ends that token too (`end_reason` `sessions_ended` on the person's **Phone Send Token**
   record in the Desk). If the sessions step **failed**, check that record and, if it is still **Live**, run the
   block again; until it ends, the phone can still send what its owner made on it, and nothing else.

## What is recorded

The Activity Log entry `block-person` (who blocked whom, each step's outcome, the reason) and an alert in the admin
inbox without names; for the pause of an administrator also a notice to the owner. When no owner could be told
(none enabled, or the notice failed), a critical alert says so and the Activity Log entry reads "owners not told":
tell the owner yourself.

A block the database undid leaves none of these. It leaves one critical alert, without a name: "A block of a person was
not finished. Open the app and block the person again." It closes by itself once that person is blocked with every step
done, and only then: it can also open although the block was done in the meantime (the same block sent twice at the same
moment). Block the person again in that case too; blocking twice does no harm.

Another admin who sees this alert finds out whom it is about at the sign-in service: the key that was suspended at the
time of the alert, with a reason that starts with `block-person:`. An alert that is no longer needed can be deleted in
the Desk (System Alert).

## Lifting the block

- Face phone: the admin's or HR's "Lift" (`face_phone_lift`), then the person registers the phone again.
- Phone key: lift the suspension at the sign-in service (or "Lift" on the incident when one exists).
- Tablet: "Allow tablet" (`tablet_allow`).

## When it goes wrong

- **A step failed because the sign-in service could not be reached:** retry later; sessions in this system already
  ended, those in other applications may live until they expire.
- **The phone says the block is still being carried out, or "No answer yet. This must reach the company system within
  2 minutes. When there is a connection, open this again and look before you do it again.":**
  the block is not finished yet. When the database undid it, the phone key is usually suspended already, but the face
  phones are not removed and the phone may still send its waiting work (its send-only token is live again). Do not wait
  for the phone:
  - The server takes the same block again only within two minutes of your first fingerprint (the
    setting `decision_signature_seconds`, 120 by default). "Try again" asks for the fingerprint once more, but it is the
    same request and goes with the first signature, so it does not give you more time.
  - A block the phone saved is sent only when the phone is unlocked, the app comes to the front or the network changes,
    which is often too late.
  - The phone says "Your change was not made: ..." or "It could not be checked whether this was done: ...": block the
    person again.
  - The phone says "Only a part of this was done: ... Do it again: blocking twice does no harm.": block the person again.
  - The phone says "This was done: ...": the block was carried out. Read the three steps in the Activity Log entry.
  - The phone says "The company system has your change: ... If you are not sure that it worked, do it again: blocking
    twice does no harm.": the block arrived, but its answer could not be read. Read the Activity Log entry; if there is
    none or a step is missing, block the person again.
  - The alert "A block of a person was not finished" is open, or there is no Activity Log entry: block the person again,
    from another admin's phone if yours still keeps the first one and shows no block button.
- **Blocked the wrong person:** lift as above and tell the person; the record stays.
