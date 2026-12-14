# Block a person now, from the admin's phone

**Status:** applies when the phone app's screen is released (server calls built, owner's go 6 December 2026) · **Owner of this SOP:** admin · **Last reviewed:** 14 December 2026

The rules are in the guide [device and presence](../guides/device-and-presence.md), section "Block a person now".

## Purpose

A person's phone is lost or stolen, an account is taken over, or someone must lose access at once. One action on
the admin's phone removes the person's face phones, suspends their phone key at the sign-in service and ends all
their sign-in sessions. It is a manual decision: nothing blocks a person by itself.

## Who

- **Admin**, on their own key phone, after the day's check-in. Never for oneself.
- **An owner's account** may be blocked by an admin; every owner is then told at once in their ERP notifications and
  by mail, without names (P242, owner, 14 December 2026). Check the Activity Log entry if you are an owner and did not
  expect it.
- **Another admin** may be blocked only while a second admin with an enrolled phone key is left; otherwise the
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
   Phone), suspend the key or end the sessions at the sign-in service. The admin also gets a critical alert when a
   step failed.
4. Tell the person's project manager and HR.
5. A lost or stolen phone may still hold entries made before it was lost and a send-only token that sends them while
   the phone is locked (owner, 6 December 2026; the guide's "Sending while the phone is locked"). Ending the
   sessions in step 3 ends that token too (`end_reason` `sessions_ended` on the person's **Phone Send Token**
   record in the Desk). If the sessions step **failed**, check that record and, if it is still **Live**, run the
   block again; until it ends, the phone can still send what its owner made on it, and nothing else.

## What is recorded

The Activity Log entry `block-person` (who blocked whom, each step's outcome, the reason) and an alert in the admin
inbox without names; for an owner's account also a notice to every owner (no names). When no owner could be told
(none enabled, or the notice failed), a critical alert says so and the Activity Log entry reads "owners not told":
tell the owner yourself.

## Lifting the block

- Face phone: the admin's or HR's "Lift" (`face_phone_lift`), then the person registers the phone again.
- Phone key: lift the suspension at the sign-in service (or "Lift" on the incident when one exists).
- Tablet: "Allow tablet" (`tablet_allow`).

## When it goes wrong

- **A step failed because the sign-in service could not be reached:** retry later; sessions in this system already
  ended, those in other applications may live until they expire.
- **Blocked the wrong person:** lift as above and tell the person; the record stays.
