# Notifications and phone alerts

## 1. What it is for, and who uses it

One service decides who is told what and how. It sends **decisions** to the phone (with a ring), **work** with a
normal sound, and **notices** to the Inbox, with mail as the fallback. Phone alerts go straight to Google's
Firebase Cloud Messaging (FCM) as data-only messages; the app writes every word itself.

| Role | Gets |
|:--|:--|
| A person who must decide (an approver, a verifier, the maker of a returned entry) | a ringing phone alert, a reminder every 4 hours by day, a mail when they have no phone |
| A person given work, or whose work is overdue | an alert with the normal sound |
| Everyone | notices in the Inbox; an unread notice by mail once |
| Admin | the device list, the key file, the service settings |

## 2. Setting it up from scratch

1. `bench --site <site> migrate` creates **Notification Record**, **Notification Service Settings** and **Mobile
   Device**.
2. **Firebase** (test site first; each site has its own key):
   1. a Firebase project with the app's Android package added;
   2. generate a service-account key;
   3. place it on the server outside the site folder, readable only by the Frappe user;
   4. `bench --site <site> set-config mobile_push_fcm_key_file <path>`;
   5. restart web and workers.
   Never put the key in the repository, a chat or a ticket.
3. Without the key nothing is sent and nothing fails: decisions and work go by mail.
3a. **The push queue** (P299; one small worker of its own, so a long face sync or send drain never holds up an
   approval alert):
   1. name the queue in the bench's `common_site_config.json`:
      `bench set-config -g workers '{"push": {"timeout": 120}}' --parse`
      (in the compose stack: add it to the `configurator` service's command);
   2. start one worker for it: `bench worker --queue push` (in the compose stack: a `queue-push` service like
      `queue-short`, with the command `bench worker --queue push`);
   3. restart web, workers and the scheduler.
   Until both are done pushes stay on `short`, as before, and the admin inbox shows "Phone alerts use the short
   queue". A queue that is named but has no live worker is not used either (the app asks RQ once a minute), and the
   same alert says so; if pushes still stall, the watchdog raises "Phone alerts are not going out" (critical) after
   10 minutes, and decisions not sent within 60 minutes are mailed.
3b. **Upgrading to P299:** send jobs queued before the release carry several records each and no job id. They
   still run: each record is claimed before it is sent, so the minute sweep cannot send one twice, and a record
   they never reach is picked up by the sweep. Draining the `short` queue before the deploy is tidier but not
   needed. Run `bench migrate` (it creates **Mobile Push Send**).
4. **Notification Service Settings** (Desk page, System Manager): keep the defaults unless the company asks
   otherwise.
5. ERP outgoing mail (the `noreply` sender, see [mail.md](mail.md)) for the fallback and the notice mail.
6. **Check at the end:**
   - a workflow approval rings a signed-in phone;
   - the phone shows only the sort ("Payment waiting"), never a name or an amount;
   - deciding elsewhere removes the alert;
   - `bench doctor` lists a worker for `push`, and the admin inbox has no "Phone alerts" alert open;
   - a notice left unread is mailed once after 4 hours, between 07:00 and 21:00.

## 3. The workflow

1. **Something waits** (any ERPNext Workflow Action, or an attendance entry to approve, verify or correct). The
   service writes one Notification Record per person and thing and, after the save commits, sends the phone a
   message with:
   - the reason (`approval`, `verify`, `returned`);
   - `needs` and `sound`;
   - the sort (`about`);
   - a **mark**.
2. The phone writes a fixed sentence and rings. It opens the details only after the app lock, by asking the server
   "what waits for me" (`api.waiting`) as the signed-in person.
3. **While it waits,** the person is reminded every 4 hours, only between 07:00 and 21:00.
4. **When it is decided,** by anyone and anywhere, its records close and every phone that got it receives a
   content-free "remove" message. The hourly run closes what the events missed.
5. **A notice** is kept on its record for the Inbox and is not sent anywhere. If it is still unread after 4 hours,
   the hourly job mails it once: one mail per person, by day only, never for a notice older than 2 days.
6. **Phones:** each person has one phone. Registering a new phone removes the older one. A disabled user's phones
   are removed. Phones switched off, or not seen for 90 days, are deleted daily.

**Exceptions:**
- **No phone:** one mail when the decision starts to wait, and no reminders.
- **The workflow already mails its approvers:** no second mail; the record says `workflow mail`.
- **Google is busy or the network drops** (no answer, 429, 500, 503; P299): the phone channel tries again with
  growing waits (10 s at first, at least 60 s after a 429, Google's `Retry-After` honoured) for up to 60 minutes; the
  record says `phone not reached yet` and is reminded like any other. If the tries end without reaching the phone,
  the mail goes then (or the workflow's own mail), and the record says `mail, phone not reached`; the phone is still
  reminded every 4 hours. The tries are kept in the database (**Mobile Push Send**), so a restart loses none.
- **Google refuses the message** (400, 401, 403, 404) **or the key file is missing:** logged without the address,
  never tried again, and mail goes at once. Only Google's `UNREGISTERED` removes a phone; a bare 404 or a 400 never
  does.
- **A send job is lost** (a worker or Redis restart): the minute sweeps queue it again, once (the same job id, so
  never twice at a time). Still not sent after 60 minutes: the mail goes, and the phone is reminded from then on.
- **The phone channel is switched off** while tries wait: they are dropped quietly, and a decision among them is
  mailed.
- **Alerts stuck or given up:** the 5-minute watchdog raises an admin alert ("Phone alerts are not going out"):
  check that the `push` worker and the scheduler run (`bench doctor`), then the server's outbound network to Google.
- **The same alert arrives twice** (Google took a try but its answer was lost): every message carries a fixed
  `alert_id`, so the app shows it once.
- **A removal is lost:** the phone corrects its own list from `items` in "what waits for me".

## 4. The rules

- **One notification service, one trigger, one record per person and thing** (owner, 27 and 28 November 2026;
  decision "The notification service", P108).
- **Three kinds; only a decision rings** (owner, 29 November 2026; README of `notifications`, decision "The phone
  app has five places"). ~~Two kinds, decide and inform~~ (28 November 2026).
- **Notices are read in the Inbox, not in a chat room** (owner, 29 November 2026). ~~Inform goes to the person's
  read-only Notices room in chat~~ (28 November 2026).
- **A notice not read in the Inbox is mailed once, after 4 hours** (owner, 29 November 2026, evening; decision "A
  notice not read in the Inbox is mailed once", P108). The numbers were the agent's, and the owner may change them.
- **The service's times are admin settings with defaults and limits** (owner, 30 November 2026). A wrong stored
  value falls back to its default and is logged.
- **Alerts go directly to Google FCM, data only; one phone per person** (owner, 26 November 2026; decision "Mobile
  alerts go directly to Google FCM", P108). ~~Relay through Expo's push service~~ (replaced then).
- **A phone alert carries a sort and a mark, never the document, its ID, the site or a name** (owner, 28 November
  2026; decision "Phone alerts carry a sort and a mark"). ~~Kind, document type and ID, site~~ (26 November
  2026).
- **Google's trouble never stops a notice; only `UNREGISTERED` switches a phone off** (owner, 29 November 2026, "do
  now"; decision "The phone channel", P123). ~~404 or `UNREGISTERED` switches a phone off~~ (26 November 2026).
  Also (owner, 30 November 2026): only the listed fields go into a message; the daily clean-up after 90 days; the
  feature switch also closes the calls.
- **Failed sends are tried again for an hour, by Firebase's rules; mail only after that; alerts that ask for a
  decision live a day; pushes have their own queue, a minute sweep and a 5-minute watchdog; every alert has a fixed
  alert id** (owner, 17 December 2026, issue #225: "alert-fix plan S1-S4, S6 and the event id, as one PR"; decision
  P299). ~~No retry; the first failure mails at once; every alert an hour; the `short` queue~~ (P123, 29 November
  2026).
- **Every word an alert shows is written by the app;** a signal carrying ready-made text is never sent (decision
  "Alerts in the native app", P50).
- **The approval's full page also while the phone is in use, by the person's own switch** (the developer, 28
  November 2026; decision "Native app: the approval's full page").
- **Every money document shows its amount; the whole document can be read; a mistaken decision is put right by
  cancel and amend, never by delete** (decided: owner, 16 December 2026; decision "Approvals: every
  amount, the whole document, and amend from the phone", P238). **Money is never approved without its amount**, whatever app or client asks through our approval calls (Frappe's own `apply_workflow` for the Desk is outside): `approval_decide` refuses a move towards approval (`rules.moves_forward`, from the person's own transitions: not a send, withdraw, send-back, cancel or reject) with `amount_missing` when the document is money and its amount or currency cannot be read by that person, or its amount reads exactly 0 while a line value column (`rules.VALUE_COLUMNS`: `amount`, `base_amount`, `net_amount`, `base_net_amount`, `basic_amount`; never rates, price list rates or discounts, so a real 0 stays decidable) is non-zero or cannot be read by the person (fails closed) (`rules.empty_amount`; then `amount` is `null` in `approval` and `approval_document`, never "0.00"). A Stock Entry for Manufacture or Repack shows `total_incoming_value` (ERPNext leaves `total_amount` empty for these; `rules.PURPOSE_AMOUNTS`; also when an admin's line names `total_amount` again). A Material Request's amount is its lines' `amount` summed exactly and shown to the field's decimals, in the currency the field's options give. **Who amends** (owner, 14 December 2026): the person who made the cancelled document; or a colleague in the maker's department (each from their active Employee record) who is also in every project the document names (any Link to Project, in its header or its lines; listed in the project's Users table; no project named: the department alone) and who may create that document type anyway; never anyone who approved it or an earlier version it was amended from (moved its workflow state, or is named in Frappe HR's `leave_approver` or `expense_approver`) or would approve it (holds a role of any of its workflow's transitions other than those marked "Sends for approval" or "Withdraws the request");
  refused `amend_approver` or `amend_not_maker_colleague`. ~~An amount only for payments, purchase orders and
  invoices and expense claims~~ (P118, 28 November 2026).

## 5. In the code

| Part | Where |
|:--|:--|
| The service | `erpnext_drive_integrations/notifications/service.py` (`notify`, `resolve`, hourly `remind` and `mail_notices`, daily `purge`) |
| Triggers | `notifications/events.py` (Workflow Action, Notification Log, saves and deletes) |
| Rules and settings | `notifications/rules.py` (`Timing`, `LIMITS`, `about`, `mark`) |
| "What waits for me" | `notifications/api.py` → `waiting` (GET) |
| Approvals in the app (P118, P238) | `notifications/approvals.py`; calls `approvals`, `approval`, `approval_document` (GET), `approval_decide`, `approval_amend` (POST); amounts `rules.AMOUNTS` and `rules.amounts`; refusal codes in `custom_hr/API.md` (`not_cancelled`, `already_amended`, `amend_off`, `reason_needed`, ...) |
| Phone channel | `erpnext_drive_integrations/mobile_push/` (`api.register_device`, `api.unregister_device`, `sender.py`, `rules.message`, daily `events.clean_up`) |
| Retries, sweep, watchdog (P299) | `mobile_push/sender.py` (`deliver`, `resend`, every-minute `sweep`, 5-minute `watchdog`, `queue`), `mobile_push/rules.py` (`outcome`, `next_try`, `retry_after`, `alert_id`, `TTL`), DocType `Mobile Push Send`; `notifications/service.py` (`sweep`, `reached`, `not_reached`) |
| App side | `mobile-native/core/.../Alerts.kt`, `mobile-native/app/.../AlertCenter.kt` |
| Tests | `tests/test_notifications.py`, `test_notification_service.py`, `test_mobile_push.py`, `test_mobile_push_behaviour.py` |
| Upstream register | FRAPPE-29 |

**Message fields** (each at most 32 characters; anything else is dropped): the kind (`approval`, `verify`,
`returned`, `reminder`, `remove`), `needs` (`decide`, `work`, `inform`), `sound` (`ring`, `normal`, `silent`),
`about` (`attendance`, `payment`, `purchase`, `leave`, `petty_cash`, `store`, `task`, `face` for a first face
registration waiting for the people who may confirm it, P290: its alerts are run again on a move of the worker, a
project manager joining or leaving the site, and hourly, so they follow who may decide), the mark, and for a reminder
`count` and `oldest_hours`; on a mail `read`, `what` (`mail`; ML-A1, 10 December 2026); and in every message
`alert_id` (P299), the same in every try of one alert. **The mark** is the first 32 hex characters of an HMAC-SHA-256 over the person, the
document type and the ID, keyed with the site's own encryption key.

**Settings** (Notification Service Settings; checked on save):

| Setting | Default | Range |
|:--|:--|:--|
| Day starts, day ends | 07:00, 21:00 | at least 5 hours |
| Remind every (hours) | 4 | 1 to 24 |
| Mail unread notices once | on | on / off |
| Mail after (hours) | 4 | 1 to 48 |
| Not when older than (days) | 2 | 1 to 14, and longer than "mail after" |
| Keep closed records (days) | 90 | 30 to 3650 |
| More money document types (`approval_amounts`, P238) | empty: the built-in money types | at most 100 lines `Document Type: amount_field, currency_field`, or `Document Type: -` for a type that carries no money (default: Task, Leave Application, Shift Request, Attendance Request, Appraisal); a business-app type, a Currency or Float field, a link to Currency. Any other workflow type with a Currency field (header or lines) is money, and the phone shows no amount and does not decide it unless one header field is named `grand_total`, `base_grand_total`, `total`, `paid_amount` or `amount`: name its field here |
| Amended from the phone (`approval_amend_doctypes`, P238) | empty: Purchase Order, Purchase Invoice, Purchase Receipt, Material Request, Stock Entry, Expense Claim, Employee Advance, Leave Application | one type per line, each a business-app type that is submitted; never Payment Entry, Payment Order, Payroll Entry, Salary Slip, Journal Entry or Payment Request, in any capitals (payments are amended on the Desk only for now: owner, 16 December 2026); `none` for no type |
| `mobile_push_fcm_key_file` (site config) | none: nothing sent | a path outside the site folder |
| `cloud_features.notifications`, `cloud_features.mobile_push` | on | on / off |
| `workers.push` (common_site_config, P299) | not set: pushes on `short` | set together with a `bench worker --queue push` |
| Retries | 429, 500, 503 and network trouble; waits from 10 s (60 s after a 429), `Retry-After` honoured; given up after 60 minutes | fixed in code (Firebase's rules) |
| Alert life | a day for approval, verify, returned, approve on phone and send wake; an hour for the rest | fixed in code |
| Watchdog | every 5 minutes; stuck = more than 10 minutes past the next try | fixed in code |
| Device calls | 30 an hour per person | fixed in code |
| Device clean-up | off, or not seen for 90 days | fixed in code |

## 6. SOPs and related guides

- SOPs: [phone-alert-key.md](../sop/phone-alert-key.md) (placing and rotating the Firebase key),
  [how-we-use-the-system.md](../sop/how-we-use-the-system.md), [attendance-approval.md](../sop/attendance-approval.md).
- Guides: [team-tasks-and-inbox.md](team-tasks-and-inbox.md), [mail.md](mail.md), [chat.md](chat.md) (chat
  alerts go through the chat stack's own gateway).
- Work items: P50, P103, P108, P123, P299.
