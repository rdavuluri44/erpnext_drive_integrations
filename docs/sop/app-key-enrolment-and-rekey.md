# Enrolment and re-keying of the phone app's key

**Purpose:** give each person one sign-in key, on their own phone, that only they can use, and make a new key only
when it is really them (P172, decision of 2 December 2026).

**Who:** the person; the project manager of their site (confirms identity, and is told of a new phone with the
right to undo it); HR or the project manager as the witness at enrolment; the admin (approves a new person); HR
(reviews an undone new phone).

**When:** a new person's first sign-in; a new phone; the phone's key destroyed because a fingerprint was added; a
lost key.

## First enrolment (in person)

1. The person brings their phone. The project manager checks their identity document against the employee record.
2. **Fingerprints:** the witness asks the person to open the phone's fingerprint settings and remove every
   fingerprint that is not their own. The witness watches, then ticks "other fingerprints removed" in the app.
3. The person reads and accepts the face attendance agreement (current version) in the language they choose.
4. The app registers the person's face with the guided live-face steps.
5. The project manager confirms the person in the app; the admin approves the request.
6. The invitation opens the app and the key is made on the phone, with the person's fingerprint.

**Record (kept by the system):** who witnessed, the "other fingerprints removed" tick, the agreement version and
language, the identity document checked, who confirmed and who approved, and when.

## Re-keying (a fingerprint was added, a new phone, a lost key)

Since P217 (S10, owner's answers of 11 December 2026 on #225) a new phone is **accepted at once** when the person
signed in on it with a qualifying passkey and the server's live face match passes; otherwise the project manager
confirms it, as before.

1. The phone must be online; a re-key is never decided on the phone alone.
2. The person signs in on the new phone with their passkey: a synced passkey on the new phone, or a QR sign-in
   through the old phone. The sign-in must be fresh (10 minutes by default, owner setting).
3. The person does the live face check in the app: the server asks for one random cue (turn left or right) and
   compares the face with the photo registered at enrolment. The match is made on the server, never on the phone.
4. **Accepted at once** when the face matches at the automatic line (the re-key line + 5 by default, owner setting)
   and the sign-in counts (`rekey_auto_passkey`: a synced passkey or a QR sign-in by default; owner setting). The
   person is told by mail; the project manager gets a notice in the app (no name in it) with **Undo**.
5. **Sent to the project manager** instead when any of these holds: the face is below the automatic line; the way the
   person signed in is unknown (the sign-in service sent no passkey mark; the request records "unknown"); the
   person's new phone was undone in the last 30 days (owner setting); automatic accepts are switched off. The project
   manager confirms it in the app, as before.
6. The new key is made with the person's fingerprint. The old phone's key is removed when the new one is enrolled.

**Undo (project manager, line manager or HR Head, within 72 hours by default, owner setting):** open the notice, press
Undo and give the reason. The new key is deleted, every session of the person ends (also at the sign-in service) and
the send-only token ends; HR is alerted and reviews it with the person. Suspending the person stays HR's own choice.
The old phone's key does not come back: the person asks for a new phone again. Within the next 30 days the person's
next new phone always waits for the project manager.

**After an Undo** the system keeps watching the person's account for a day after the invitation's end: a key that
appears late is removed and the admin is alerted. A later new phone of the person proves its own key by itself; the
person does nothing extra.

## What we check
- The face match is against the registered photo only, never against later self-updates.
- A re-key after an added fingerprint: the project manager asks the person why a fingerprint was added. A
  fingerprint that is not theirs is removed before the re-key.

## When it goes wrong
- **Face not recognised** (helmet, mask, injury, poor light): try again in good light without the helmet; if it
  still fails, the project manager and HR register the face again in person, as at enrolment.
- **Project manager not available:** the person's line manager or HR confirms instead, and the record says who.
- **A new phone accepted at once that the person did not ask for:** whoever got the notice presses Undo at once;
  HR then reviews it with the person.
- **Suspected sharing** (several re-keys, a fingerprint added again and again): HR reviews the record with the
  person; sharing a phone or fingerprint is a disciplinary matter.

## Daily check-in from the key phone
Every working day the person checks in with a photo from the phone that holds their key; the face is compared with
the registered face. The app asks for one quick random cue (blink, or turn left or right): online, the server issues a
single-use cue that lasts 30 seconds by default (owner setting, 10–120), and the check-in is signed by the key. At a Poor GPS site a check-in without a location is still allowed, always with the photo and
the face match. Without a check-in, after the grace window (default 60 minutes from shift start, admin setting 15–240), the person
cannot submit, verify, approve or pay.

- A check-in counts by the time it was taken, once it reaches the server. "Checked in, waiting to sync" (also a Poor
  GPS check-in waiting for the approver) counts as checked in for the grace window and the absent-day rule.
- The check-in photo is matched on the server. Without signal, the phone keeps the photo, the time it was taken and
  the cue, signed by the key, and sends them when it is back online; the server matches it then, or it goes to an
  approver. An ordinary staff phone holds no face data at all; only the phones of people who mark or register teams
  hold the team's face files.
- Absent or on leave with activity that day: sessions end and the day is flagged at once; the key is suspended only
  after HR confirms.

**Apple group (temporary):** members of the Apple group, who have no app key yet, may verify, approve and pay from their iPhone's Apple
sign-in until the ERP Mobile iPhone app exists (owner, 2 December 2026). This is temporary and ends when the iPhone
app ships; each such approval is recorded as "apple-signin".

**Accountability:** everything done with a person's key is that person's. The agreement says so.

**Record of a re-key (kept by the system):** the face scores and cue, how the person signed in (synced, QR through the
old phone, or unknown), who confirmed (or "accepted at once"), any Undo with its reason, and the straight photo,
kept privately for the Undo window only, then deleted.

Related: [second devices](second-devices.md), [face enrolment and consent](field-face-enrolment-and-consent.md),
[face attendance agreement](face-attendance-agreement.md). Private details (names, sites) are in the private
companion. AI-assisted by Claude Code.
