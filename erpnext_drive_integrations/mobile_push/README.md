# Mobile push

## Purpose

Alerts to the mobile app while it is closed (owner, 26 November 2026), the way large Indian apps do it: ERPNext
sends a **data-only, high-priority message directly to Google's Firebase Cloud Messaging (FCM)**; the app on the
phone writes the visible text itself and, for approvals, shows the full-page ringing alert. No other relay.

**What alerts** (owner): something new **waits for your approval or check** (any ERPNext workflow approval, and
attendance to approve or verify), and your entry was **returned** to you. Approved entries and other
notifications send nothing.

**What leaves the server** (owner, 28 November 2026): the kind (`approval`, `verify`, `returned`; from the
notification service also `reminder` and `remove`), a short code for the sort of thing (`about`, such as
`payment`), a mark that stands for the thing without saying what it is, and the service's short fields (`needs` and
`sound`: only a decision rings, work has the normal sound, a notice is silent; and for a reminder a count and
hours). Never a document type, a document ID, a site or its name, a person's name,
an amount or other business data: `rules.message` drops those fields whoever passes them. The phone opens the
details only after the app lock, from ERPNext, as the signed-in person.

## Contents

- `Native Sign-in Settings` (single DocType, System Manager only; P134): the maximum age of a phone app sign-in,
  30 days by default, 1 to 90, checked on save, changes kept in its versions. It lives here because the portal is
  not a Frappe module folder; the rule and its default are in `portal/mobile.py`, which enforces it (portal README).
  Since P216 also the trace's keep time (`trace_keep_days`, 14 days, 1 to 30; TR-1); its default is written by the
  patch `patches/sign_in_defaults.py`. `patches/native_sign_in_chains.py` (RT-1) closes the phone renewal tokens
  issued before the renewal rule (portal README).
- `App Request Trace` (DocType, System Manager read only; TR-1, P216) and the Script Report of the same name: what
  each phone app request got, written by `portal/trace.py` (portal README). Here for the same reason as the settings.
- `Mobile Device` (DocType, System Manager only): one row per phone: person, platform, push address (hidden),
  on/off, registered. **One phone per person**: registering a new phone removes the older one; the same push
  address signed in by someone else moves to them; a disabled user's phones are removed.
- `api.register_device(token, platform)`, `api.unregister_device(token)`: POST only, for the signed-in person only.
- `events.py`: a disabled person's phones are removed. **What sends an alert, and to whom, is decided by the
  notification service** (`../notifications/`): it uses this module to reach phones, so an event has one trigger.
- `sender.py`: queued after commit on the `short` queue; Google token signed with the service-account key (RS256,
  PyJWT), cached until a minute before expiry. Only Google's `UNREGISTERED` answer (FCM v1: `NOT_FOUND` with the
  error code `UNREGISTERED`, sent for an address that is gone) **deletes that phone's record for good** (P158; before,
  it was only switched off), as a sign-out does; a phone still in use registers again at its next sign-in. A bare 404
  or a `NOT_FOUND` without that code (also what a wrong project in the key file answers, for every phone) and a 400
  never do, so one mistake cannot remove every phone. Trouble with the key file or with Google (refused, timed out, no network) is logged without the address
  and never stops the caller: `deliver` then returns 0, and the notification service mails instead. No retry: a
  missed alert still shows in the app.
- `api.py`: a removed phone is deleted for good (no copy of its address in Deleted Document), and each person may
  call each of the two calls 30 times an hour; with `cloud_features.mobile_push: false` the calls are refused too.
- A message carries only the notification service's own extra fields (`needs`, `sound`, `count`, `oldest_hours`,
  and `what` on a mail `read`, ML-A1),
  each at most 32 characters; anything else is dropped. Beside a mark it also carries `seq` (S5, 2 December 2026:
  the order of the messages for that mark, digits; `send` and `deliver` take each person's in `seqs`), so the phone
  can ignore a removal older than the alert it shows.
- **Priority (P158):** a message the phone shows nothing for (`remove`, which takes an alert away or lowers a count
  quietly) goes at FCM's `NORMAL` priority and is never collapsed (each removal names its own alert); every other
  kind (a decision, work, a returned entry, a reminder, which rings again) stays `HIGH`. Android lets an app wake
  the phone at high priority only for messages that show something, and lowers an app that does it for messages
  that show nothing. `rules.QUIET_KINDS` lists the quiet kinds; `rules.message` and `rules.priority` are part of the
  app's contract fingerprint (`custom_hr/contract.py`).
- **`send_wake` (BG-S9, 10 December 2026):** the one kind with a longer life (`rules.TTL`, a day instead of an
  hour), carrying nothing but its kind, at high priority, so a silent key phone with unsent work sends it as soon as
  it is back in signal (`custom_hr/send_token.wake_job`). Like `receiver_wake` it shows nothing; if Android lowers
  the app for it, it is the first kind to move to `QUIET_KINDS`.
- `events.clean_up` (daily): phone records switched off, or not seen for 90 days, are deleted for good; a phone in
  use registers again at its next sign-in.
- `rules.py`: the rules without Frappe.

## Requirements

Frappe / ERPNext as for the rest of this app; `PyJWT[crypto]` and `requests` (already dependencies). Outbound
HTTPS from the workers to `oauth2.googleapis.com` and `fcm.googleapis.com`. A Firebase project (free plan).

## Reuse

Any Frappe site can use it: call `sender.send(users, kind, about, marks)`, where `marks` gives each person's
own mark for the thing. The triggers are in the
notification service. The phone side is `mobile/` (mobile-app module).

## Configuration

Maintainers, test site first:

1. A Firebase project with the app's Android package (`APP_ID`) added; the app build gets its
   `google-services.json` (see `mobile/README.md`).
2. In Firebase: Project settings, Service accounts, **Generate new private key**. Place the JSON file on the
   server, readable only by the Frappe user and **outside the site folder** (site files go into backups and test
   refreshes), for example `/home/frappe/secrets/fcm-key.json`, mounted read-only. The test site and production
   each get their own file; never put it in the repository, chat or a ticket.
3. `bench --site <site> set-config mobile_push_fcm_key_file /home/frappe/secrets/fcm-key.json`
4. `bench --site <site> migrate` (creates `Mobile Device`), restart web and workers.

Without `mobile_push_fcm_key_file` nothing is sent and nothing fails. Switch the whole feature off with
`cloud_features: {"mobile_push": false}`. iPhone (Apple APNs) comes later with the Apple Developer account;
`register_device` accepts Android only until then.

## Tests

`python tests/test_mobile_push.py`: the rules on the real module (data only, no text, document or site for Google, dead addresses
only on `UNREGISTERED`, the service's fields never replace the message's) and the surface (POST only, own
records only, sending after commit, nothing secret in logs, the device list for System Managers only).
`python tests/test_mobile_push_behaviour.py`: the calls and the sender as they run, on a fake site with Google
faked (my phone replaced, deleted for good, another person cannot remove it; Google's trouble returns 0; an
`UNREGISTERED` answer deletes the phone's record; a bare 404 or a `NOT_FOUND` without that code
keeps the phone). Who is alerted and when: `python tests/test_notification_service.py`.

## Licenses

Our code: as `LICENSE`. Frappe Framework (MIT). FCM is a Google service used over HTTPS; no Google code is included.

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude); changes follow the repository → permanent test → production workflow and are accepted by the owner (see AGENTS.md).
