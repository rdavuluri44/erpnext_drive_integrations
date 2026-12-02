# Enrolment and re-keying of the phone app's key

**Purpose:** give each person one sign-in key, on their own phone, that only they can use, and make a new key only
when it is really them (P172, decision of 2 December 2026).

**Who:** the person; the project manager of their site (confirms identity); HR or the project manager as the
witness at enrolment; the admin (approves a new person).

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

1. The phone must be online; a re-key is never decided on the phone alone.
2. The person does the live face check in the app: the server asks for one random cue (blink, turn left or right)
   and compares the face with the photo registered at enrolment.
3. The project manager receives the request and confirms it in the app.
4. Only then is the new key made, with the person's fingerprint.

## What we check
- The face match is against the registered photo only, never against later self-updates.
- A re-key after an added fingerprint: the project manager asks the person why a fingerprint was added. A
  fingerprint that is not theirs is removed before the re-key.

## When it goes wrong
- **Face not recognised** (helmet, mask, injury, poor light): try again in good light without the helmet; if it
  still fails, the project manager and HR register the face again in person, as at enrolment.
- **Project manager not available:** the person's line manager or HR confirms instead, and the record says who.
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

Related: [second devices](second-devices.md), [face enrolment and consent](field-face-enrolment-and-consent.md),
[face attendance agreement](face-attendance-agreement.md). Private details (names, sites) are in the private
companion. AI-assisted by Claude Code.
