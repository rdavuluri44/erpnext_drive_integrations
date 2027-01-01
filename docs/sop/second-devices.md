# Second devices: laptops, desktops, thin clients and tablets

**Purpose:** let people work at a desk without lending their sign-in, and keep every verify, approve and pay on
the person's own phone (P172, decision of 2 December 2026).

**Who:** the person; the admin (allows tablets and sets the network rule).

**When:** someone needs to work on a computer or a tablet.

## The rules
- **Laptops, desktops and thin clients** sign in by scanning the QR code with the phone app. One second device at a
  time: a new one ends the old one. The phone's own sign-in is never pushed out by it.
- **Where the QR sign-in is offered (P322):** only in a test build of the phone app that talks to the test site,
  made with the build setting `erpQrRoute=on` (a build with it on that talks to any other server does not build).
  Every other build has it off, and a production release refuses to build with it on, until it works
  end to end on the test site and the owner decides (owner, 20 December 2026). With it off, the phone says "Sign in
  on a computer comes in a later build."; sign in on the computer with the passkey as usual.
  With it on, the phone's page shows the exact sign-in name to type on the computer (P383).
- **Tablets with their own key** are only for top executives, case by case. The admin decides and records why.
- **On a second device you can view, draft and submit. Verify, approve and pay are only on your phone.** The second
  device shows "Approve on your phone".
- A second device is signed out after 15–60 minutes without use (default 30, owner setting) and after 4 hours in any case (enforced by the ERP), with its Drive, mail and chat.
- **Network rule (admin setting, off by default):** when on, a second device works only while the phone is on the
  same network (a phone hotspot counts), checked every 15–30 minutes (default 15). Outside it, the second device
  locks until they are together again.

**Apple group (temporary):** members of the Apple group, who have no app key yet, may verify, approve and pay from their iPhone's Apple
sign-in until the ERP Mobile iPhone app exists (owner, 2 December 2026). This is temporary and ends when the iPhone
app ships; each such approval is recorded as "apple-signin".

## How the admin allows a tablet
1. A top executive asks; the admin checks the role and the reason.
2. The admin allows the tablet for that person and records the reason.
3. The person enrols the tablet's key with their phone at hand; the tablet takes the second-device slot.
4. Review the list of allowed tablets every quarter; remove any that are no longer needed.

## What we record
Every approval records the phone, the session and the network. Every allowed tablet records who allowed it, when
and why.

## When it goes wrong
- **Signed out mid-work:** sign in again by QR; drafts are kept.
- **"Approve on your phone" but no phone at hand:** the approval waits; it is never done on the second device.
- **Network rule locks the device at a site without Wi-Fi:** use the phone's hotspot, or the admin turns the rule
  off for that site.
- **A device signed in that the person does not recognise:** the person ends it from the app at once and tells the
  admin; the admin ends all their sessions and checks the record.

Related: [enrolment and re-keying](app-key-enrolment-and-rekey.md),
[device and session review](device-and-session-review.md). AI-assisted by Claude Code.
