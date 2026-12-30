# Site entry and exit times for a missed check-in

**Built (P288; owner, 17 December 2026: "fence crossing is better. go!", agreed on #225).** Off until the owner sets
version 6 of the face and attendance agreement and switches `fence_times` on. Every text a person sees is in
[the texts](fence-times-texts.md), for the owner to agree.

## 1. What it is for

A person who checks themselves in sometimes forgets. With this switched on, the key phone notes only when it **entered**
and **left** the area (the fence circle) of the person's own site, during the shift. If the person later says "I was at
the site but missed my check-in", the approver sees those times for that one day and decides.

It is **not tracking**. Nothing else is recorded: no route, no positions, no points outside the fence, nothing outside
the shift window. Stored per event: the person, the site, entered or left, the time and the accuracy in metres.

## 2. Who

- **The person:** only people who check themselves in (the start answer lists their own check-in sites) and who
  accepted version 6 or later of the face and attendance agreement (their Active Biometric Consent; the start answer's
  `fence_times` says so, and every event is checked again, `agreement_needed`), only on their key phone (the phone that holds the send-only token), only for sites with a fence circle and a shift.
- **The approver:** the person's shift request approver on record (the Employee's, else the department's), or HR. The
  approver sees the times only for a day under review: a draft attendance request for that day that the person made
  themselves through "I was at the site but missed my check-in" (a draft anyone else made opens nothing). The person never reads
  them through the server, and nobody reads them in a list.
- **The owner:** switches it on (`fence_times`, owner-only) after the agreement text is in force.

## 3. Setting it up from scratch (checklist)

1. The app is installed and migrated (`bench --site <site> migrate`): migrate adds the Field Fence Event doctype and
   the three settings.
2. The lawyer and the owner approve the version 6 paragraph in the
   [face and attendance agreement](../sop/face-attendance-agreement.md) ("Proposed for version 6"); the owner sets the
   version on the server (site config `custom_hr_face` -> `agreement`).
3. The owner sets in Phone App Settings (SOP [phone app settings](../sop/phone-app-settings.md)):
   - `fence_times` (owner-only, no by default): yes switches it on.
   - `fence_shift_margin_minutes` (30; 0 to 180): how long before a shift's start and after its end a crossing counts.
   - `fence_keep_days` (45; 1 to 90): how long the times are kept; a daily job deletes older ones. If this changes from
     45, the agreement text must change too.
4. Each site has its fence (latitude, longitude, radius) and its shifts ([project setup](../sop/field-project-setup.md)).
   A radius under about 100 m is unreliable for the phone's geofencing; the check-in fence is used as it is.
5. The person opens **More → This phone**. "Site entry and exit times" shows **Off** with a short page that says what is
   noted and why, and **Allow all the time**. Android asks for location "Allow all the time". Not given: nothing is
   noted, and the app says so.

## 4. How it works

1. Every start answer on the key phone gives the app the person's check-in sites with their circles and shifts. The app
   registers the circles with the phone's own geofencing (Google Play services). Without a plan, a token or the
   permission, nothing is registered.
2. The phone reports "entered" or "left" a circle. The app keeps the site, which of the two, the phone's time and the
   accuracy, sealed in the second safe, only inside the shift window. The reported position is never kept or sent. A
   crossing from a made-up location (a mock location app) is dropped on the phone; the server refuses one too
   (`mock_location`).
3. The background sending sends each event with the send-only token and its own client ID (`fence_event`); a resend
   gets the first answer, so nothing is recorded twice. The server checks every rule again (on, key phone, own site,
   inside the shift window) and refuses anything else.
   A time that waited on the phone longer than `late_save_max_days` (5 days by default; 7 until 30 December 2026) is lost:
   the phone drops it without telling anybody, and it cannot be made again.
4. A missed check-in: in **More → HR → My attendance**, "I was at the site but missed my check-in" lists the last days
   without a check-in (at most 7, within the keep days). The person chooses the day and writes a reason; the app sends
   `fence_claim` (online only). The server makes an Attendance Request (On Duty, the reason as its explanation) as the
   person, in draft, and answers that day's times so the person sees what the approver will see. The approver opens the
   request on the Desk, reads the times (`fence_day`) and approves or rejects. Nothing is accepted by itself.
   Each time comes with `received_at`, when it reached the server. The approver's view shows a time that arrived long
   after it happened as "sent N hours late" (a phone without signal, or a weaker proof); the P283 approval screen
   (#391) shows that line when it takes over the decision.
5. A daily job deletes times older than `fence_keep_days`, and with them the request IDs kept for `fence_event` and
   `fence_claim` (App Request). Those keep only the record's name (and the claimed day), never a time.

## 5. Undo

Set `fence_times` to no: phones stop registering at their next start answer and the server refuses new times. To
remove the times at once, delete the Field Fence Event records (System Manager); the daily job deletes them anyway.

## 6. Where it lives

Server: `custom_hr/fence_rules.py` (rules without Frappe), `custom_hr/fence_times.py` (record, claim, day, purge), the
doctype `Field Fence Event`, `custom_hr/API.md` "Site entry and exit times". App: `core/FenceTimes.kt` (path table
F1-F11) and the folder `app/.../fence/` (geofencing, the sealed list, the screens), kept as its own unit.
