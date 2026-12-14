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
4. **Notification Service Settings** (Desk page, System Manager): keep the defaults unless the company asks
   otherwise.
5. ERP outgoing mail (the `noreply` sender, see [mail.md](mail.md)) for the fallback and the notice mail.
6. **Check at the end:**
   - a workflow approval rings a signed-in phone;
   - the phone shows only the sort ("Payment waiting"), never a name or an amount;
   - deciding elsewhere removes the alert;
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
- **Google or the key file fails:** this is logged without the address, and mail goes instead. Only Google's
  `UNREGISTERED` switches a phone off; a bare 404 or a 400 never does.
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
- **Every word an alert shows is written by the app;** a signal carrying ready-made text is never sent (decision
  "Alerts in the native app", P50).
- **The approval's full page also while the phone is in use, by the person's own switch** (the developer, 28
  November 2026; decision "Native app: the approval's full page").
- **Every money document shows its amount; the whole document can be read; a mistaken decision is put right by
  cancel and amend, never by delete** (MD, 13 December 2026, for the owner's review; decision "Approvals: every
  amount, the whole document, and amend from the phone", P238). **Who amends** (owner, 14 December 2026): the person who made the cancelled document; or a colleague in the maker's department (each from their active Employee record) who is also in every project the document names (any Link to Project, in its header or its lines; listed in the project's Users table; no project named: the department alone) and who may create that document type anyway; never anyone who approved it or an earlier version it was amended from (moved its workflow state, or is named in Frappe HR's `leave_approver` or `expense_approver`) or would approve it (holds a role of any of its workflow's transitions other than those marked "Sends for approval" or "Withdraws the request");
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
| App side | `mobile-native/core/.../Alerts.kt`, `mobile-native/app/.../AlertCenter.kt` |
| Tests | `tests/test_notifications.py`, `test_notification_service.py`, `test_mobile_push.py`, `test_mobile_push_behaviour.py` |
| Upstream register | FRAPPE-29 |

**Message fields** (each at most 32 characters; anything else is dropped): the kind (`approval`, `verify`,
`returned`, `reminder`, `remove`), `needs` (`decide`, `work`, `inform`), `sound` (`ring`, `normal`, `silent`),
`about` (`attendance`, `payment`, `purchase`, `leave`, `petty_cash`, `store`, `task`), the mark, and for a reminder
`count` and `oldest_hours`; on a mail `read`, `what` (`mail`; ML-A1, 10 December 2026). **The mark** is the first 32 hex characters of an HMAC-SHA-256 over the person, the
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
| Amended from the phone (`approval_amend_doctypes`, P238) | empty: Purchase Order, Purchase Invoice, Purchase Receipt, Material Request, Stock Entry, Expense Claim, Employee Advance, Leave Application | one type per line, each a business-app type that is submitted; never Payment Entry, Journal Entry, Payment Request or Payment Order, in any capitals (until the owner decides); `none` for no type |
| `mobile_push_fcm_key_file` (site config) | none: nothing sent | a path outside the site folder |
| `cloud_features.notifications`, `cloud_features.mobile_push` | on | on / off |
| Device calls | 30 an hour per person | fixed in code |
| Device clean-up | off, or not seen for 90 days | fixed in code |

## 6. SOPs and related guides

- SOPs: [phone-alert-key.md](../sop/phone-alert-key.md) (placing and rotating the Firebase key),
  [how-we-use-the-system.md](../sop/how-we-use-the-system.md), [attendance-approval.md](../sop/attendance-approval.md).
- Guides: [team-tasks-and-inbox.md](team-tasks-and-inbox.md), [mail.md](mail.md), [chat.md](chat.md) (chat
  alerts go through the chat stack's own gateway).
- Work items: P50, P103, P108, P123.
