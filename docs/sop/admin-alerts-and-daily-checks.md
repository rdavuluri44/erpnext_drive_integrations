# Alerts and daily checks for the admin

**Status:** partly in use. The checks exist and write their results on the servers; **delivery to the admin (mail,
phone, the Desk widget) is decided but not built** (P72, P53), so today someone has to look · **Owner of this SOP:**
admin · **Last reviewed:** 29 November 2026

## Purpose

The system checks itself (sites reachable, backups made, restore drills, stacks in step with `main`, new security
advisories, replies to our upstream posts), but a result nobody reads protects nothing. The owner decided on 26
November 2026 that the **admin** receives the alerts and that the sign-in admin also sees alerts and exceptions in a
widget on their Desk. Until that delivery exists, this SOP is the daily look.

**Alert inbox, stage 1 (built 27 November 2026, live only once released):** the inbox in ERP (page
`/admin-alerts`), the mail for critical alerts and the daily summary.

**Stage 2 (built 29 November 2026, live only once released and installed on each server):** the boot check,
restart watch, HTTPS and certificate probe, backup and restore-drill monitors, drift check, editor file safety
watch and upstream watch report to the inbox (keys and severities in the module README,
`erpnext_drive_integrations/admin_alerts/README.md`). A server reports only once the operator has installed the
sender's token and config there. Once a check reports there, its step below becomes "look at the inbox"; until
then do the steps as written. The inbox does not replace step 3's reading of the digest or step 6.

## Who

- **Admin:** looks every working day and acts or passes on.
- **Operator** (a person or an agent with server access): reads what is only on the servers, and fixes.
- **Owner:** decides on anything marked urgent or needing a production change.

## When

Every working day, first thing. Also after any release, restart or power or network incident.

## Steps

1. **Monitoring page:** every site and service up; no disk, memory or certificate warning. A certificate with
   fewer than 21 days left is to renew now (the probe warns at 21 days; owner, 1 December 2026; see
   [certificates](certificate-expiry.md)).
2. **Backups:** last night's backup finished for every part (ERP, documents, sign-in, mail, files), and the
   weekly restore drill passed. A missing result is a failure, not "probably fine".
3. **Upstream watch digest** (new each day only when something changed): anything marked **upgrade now** goes to
   the owner the same day, before feature work. Anything under **Hold: stay on our version (licence)** goes to the
   owner the same day too, and follows [licence change](upstream-licence-change.md). Every finding that asks for
   action gets a decision within the week ([decide every finding](upstream-findings-decisions.md)); "over 7 days"
   in the summary line is 0 on a normal day. Read the "upstream posts" page
   of the digest for replies to our posts. The copy job's `status.json` on the test VM (P124) is less than two days
   old and lists no failures.
4. **Drift check:** every production stack clean. A stack "behind" means a release missed it.
5. **Office editor safety check:** no failed saves waiting.
6. **Mail health:** the mail health check is green and the sender accounts work.
7. **Sign-in exceptions (when P82 is built):** keys removed for no use, keys erased after wrong attempts, waiting
   or refused onboardings, unknown computers, failed certificate checks, and sign-ins from unusual places or
   networks. For an unusual place: ask the person, by phone or in person, whether it was them. If not, or if they
   cannot be reached and it looks wrong, end their sessions and remove the key; they onboard again. Mark known
   office and site networks as usual so they stop alerting.
8. Write one line for the day: all clear, or what was found and who has it.

## Checks

- Every item above was looked at, not assumed.
- Each finding has a person and a next step.

## Record

The day's line and any finding go where the private companion says (proposal: the day's handover, or a simple
log the owner can read). Incidents and manual changes on the servers get an event record (private operations
rules).

## When it goes wrong

- **A site or service is down:** tell the operator and the owner at once; after a restart follow the after-restart
  checklist (`docs/production-moves.md`).
- **A backup or restore drill failed:** treat it as urgent the same day; a second missed night means there is no
  recent copy.
- **An "upgrade now" finding:** the owner decides; the fix follows branch, test, merge, production like any
  change.
- **A check itself did not run:** that is a finding too (a timer stopped, a server was down).
- **A server stops reporting, or a mail says "ERP unreachable":** the operator reads the check unit's journal; one
  `send_alert:` line says why (token refused, inbox unreachable). A refused token means the server's token and the
  hash in the site config differ: make a new token as in the module README, never copy one between servers.
- **Nobody can look on a given day:** say so to the owner beforehand; the look is not optional.

## Private companion

Where each result is read (addresses, server paths, the monitoring page), who the operator is, and where the daily
line is written are in the private operations repository.

## "Network lost on <server>" (P128)

**Who:** the administrator. **When:** the mail arrives (the server's network check runs every two minutes and
mails once when it breaks, once when it is back).

1. Sign in to the server over the private network (the tailnet usually still works when the internet does not).
2. Look: `ip -4 -br addr` (does the main network card still have its address?), `ip route show default`,
   `networkctl status`.
3. If the card lost its address or its route (on the test server on 29 November 2026, the network service timed
   out under heavy load and marked the card failed): `sudo networkctl reconfigure <card>` re-applies its settings;
   nothing is changed. Then check again that a name resolves and the internet answers.
4. If the card has its address and the route but nothing answers: the router or the provider; note the time and
   tell the owner.
5. **Record** a live-change receipt in the private records (what was found, what was run, the time), and avoid
   several image builds at once on that server for the rest of the day.
6. **If it goes wrong:** if `reconfigure` does not bring the address back, do not reboot a production server
   without the owner's go; on the test server a reboot is acceptable after the running builds finished.
