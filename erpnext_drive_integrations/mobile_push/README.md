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

**The one alert of this module's own (P396; owner and MD, 25 December 2026):** `access_changed`, "Your access in the app has
changed.", to the person whose role, place in a site's team or account changed. Nothing but its kind.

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
  `register_device` answers `{ok, waiting}`: `waiting` counts the person's alerts waiting for a retry; those last tried
  on another address (a new phone) are made due at once (P353); a count only.
- `events.py`: a disabled person's phones are removed. P396: `on_user_update` and `on_site_update` follow every save of a User
  and a Field Site and tell who got, lost or changed a role or a place (once in a request; also the person who made the
  change, when it is their own); an account just switched off gets one last alert (`sender.last_alert`): its phones are switched
  off with the save, tried once, then deleted. Not told: a new account, a save that changes neither, a deleted Field Site, an install or a migrate.
  An error while queueing stops no save: it is in the server's log.
  **What sends an alert, and to whom, is decided by the
  notification service** (`../notifications/`): it uses this module to reach phones, so an event has one trigger.
- `Mobile Push Send` (DocType, System Manager read only; P299): an alert Google has not taken yet, per phone: kind,
  tries, first and next try, Google's last answer (a status code or the kind of network trouble), the alert id and
  the data message **without the push address** (read from the person's current `Mobile Device` at each try, P352;
  only a fingerprint of the tried address is kept, so `UNREGISTERED` removes only that phone). Deleted once Google takes
  the alert; a send given up stays a week (`events.clean_up`).
- `sender.py`: queued after commit on the `push` queue once the site names it under `workers` and a live worker
  listens on it (this bench's `<bench id>:push`; RQ asked at most once a minute), `short` otherwise (`queue()`,
  P299). `enqueue_once` queues a job once by its id and moves one still waiting on another queue to the current one. A try whose time comes after
  the feature was switched off or the key removed is dropped quietly (a decision among them is mailed). Google token signed with the service-account key (RS256,
  PyJWT), cached until a minute before expiry. Only Google's `UNREGISTERED` answer (FCM v1: `NOT_FOUND` with the
  error code `UNREGISTERED`, sent for an address that is gone) **deletes that phone's record for good** (P158; before,
  it was only switched off), as a sign-out does; a phone still in use registers again at its next sign-in. A bare 404
  or a `NOT_FOUND` without that code (also what a wrong project in the key file answers, for every phone) and a 400
  never do, so one mistake cannot remove every phone. Trouble with the key file or with Google (refused, timed out, no network) is logged without the address
  and never stops the caller: `deliver` then returns 0.
- **Retries (P299, S1 on #225, 17 December 2026; Firebase's "sending at scale" rules):** only network trouble,
  timeouts and Google's 429, 500 and 503 are tried again; 400, 401, 403 and 404 never. The waits grow with a random
  spread (about 10 s, 30 s, 90 s, 4.5 min, 13.5 min, then 20 min, each up to a quarter longer), a 429 waits at least
  60 s, and Google's `Retry-After` is honoured; after 60 minutes the send is given up (Error Log "Mobile push given
  up"). The next try and the count are in `Mobile Push Send`, so a worker or Redis restart loses nothing: `sweep`
  (every minute) queues each due try once (job id `mobile_push_send:<row>`, `deduplicate`), `resend` makes it.
  `pending(record)` tells the notification service a try is still running, so it waits before mailing (its
  `reached` / `not_reached` are called when the tries end). One worker-log line per try: `push <kind>
  sent|retry|failed attempt <n>`, never an address, a person or a message.
- **`alert_id` (P299):** every message carries a fixed id in `data`, the same in every try of one alert (for a
  waiting record a hash of the record's name, `rules.alert_id`; otherwise a random one per alert), so the phone
  shows a repeat only once (custom_hr API.md, "Phone alerts"). Data only: there is no notification block, so no
  `android.notification.tag`.
- **`watchdog` (every 5 minutes, P299, S6):** one admin alert (or one Error Log entry without the admin inbox) while
  sends are more than 10 minutes past their next try, or decisions and works wait unsent for more than 10 minutes
  (critical: no worker takes the jobs), while the number waiting grew over three runs, or when an alert for a
  decision or work was given up in the last hour; resolved when none holds. Without the inbox, one Error Log entry
  per set of problem kinds (changing counts do not log again). A second, `info`,
  alert stays open while the `push` queue is not set up. Counts only.
- **`alert_watch.check` (P351, a host timer every 5 minutes, outside the scheduler):** one critical admin alert,
  "Phone alerts are stuck", mailed at once (not through the mail queue), while the minute sweep has not started for
  3 minutes or is switched off (the scheduler or its worker stopped), a push job (`deliver`, `resend`) has waited 2 minutes
  on `short` or `push`, or a send waits more than 2 minutes past its next try; resolved with "Phone alerts are going out again."
  Needs no scheduler job and no worker; the inbox row is its state; a mail that did not go out fails the run and is
  sent at the next (`Partially Sent` counts as sent). While its alert is open, or for 15 minutes after it resolved,
  the watchdog's backlog alert stays a warning (one mail per problem). Each run checks in (cache stamp, one-time DB
  marker); the watchdog raises "The phone alert check has stopped" (critical) when an installed watch has not checked
  in for 30 minutes, counted from its own return after a gap; once open it stays open until a real check-in. A
  scheduler paused on purpose for more than 2 hours: one warning, `alert-watch-paused` (not mailed). `alert_watch.retire` forgets the watch on a site that
  no longer runs it. Not judged while the scheduler is paused on purpose. Installed with `deployment/alert-watch.*` (`docs/production-moves.md`).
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
- **Alert life (`rules.TTL`):** a day for `approval`, `verify`, `returned` and `approve_on_phone` (P299, S3: a phone
  switched off or in a tunnel for more than an hour still gets it; Firebase: hours to a day for an actionable alert)
  and for `send_wake` and `remove` (so the alert never arrives without its removal); an hour for every other kind.
- **`send_wake` (BG-S9, 10 December 2026):** a day instead of an
  hour, carrying nothing but its kind, at high priority, so a silent key phone with unsent work sends it as soon as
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
notification service (but `access_changed`, `events.py`). The phone side is `mobile/` (mobile-app module).

## Configuration

Maintainers, test site first:

1. A Firebase project with the app's Android package (`APP_ID`) added; the app build gets its
   `google-services.json` (see `mobile/README.md`).
2. In Firebase: Project settings, Service accounts, **Generate new private key**. Place the JSON file on the
   server, readable only by the Frappe user and **outside the site folder** (site files go into backups and test
   refreshes), for example `/home/frappe/secrets/fcm-key.json`, mounted read-only. The test site and production
   each get their own file; never put it in the repository, chat or a ticket.
3. `bench --site <site> set-config mobile_push_fcm_key_file /home/frappe/secrets/fcm-key.json`
4. `bench --site <site> migrate` (creates `Mobile Device` and `Mobile Push Send`), restart web and workers.
5. The push queue (P299): `bench set-config -g workers '{"push": {"timeout": 120}}' --parse` and one more worker,
   `bench worker --queue push` (guide "Notifications and phone alerts", section 2). Until then pushes use `short`
   and the admin inbox shows "Phone alerts use the short queue".
6. The phone alert watch (P351): the host timer `deployment/alert-watch.*` on the server (`docs/production-moves.md`).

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
keeps the phone; P299: what is tried again and what is not, the waits, `Retry-After`, the 60-minute cut-off, the
next try kept in the database, the sweep's job id, the alert id in every try, the alert life, the watchdog). Who is
alerted and when: `python tests/test_notification_service.py`; a changed access (P396): `python tests/test_access_changed.py`.

## Licenses

Our code: as `LICENSE`. Frappe Framework (MIT). FCM is a Google service used over HTTPS; no Google code is included.

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude); changes follow the repository → permanent test → production workflow and are accepted by the owner (see AGENTS.md).
