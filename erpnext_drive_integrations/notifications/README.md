# Notification service

## Purpose

One function through which the business system tells a person something (P108; owner, 27 November 2026). Every
message has a **kind**:

- **decide**: something waits for this person's decision. It alerts the phone, round the clock. While it still
  waits, the person is reminded every 4 hours, but only between 07:00 and 21:00 (the site's time).
- **work**: work was given to this person, or their work is overdue (owner, 29 November 2026). It reaches the
  phone with the normal sound and does not ring. It stays open until the module that asked closes it (`resolve`);
  it gets no 4-hour reminders and is not counted in "what waits for me", which is about decisions.
- **inform**: the person only needs to know. It is read in the Inbox, on the Desk and in the phone app (owner,
  29 November 2026): no Notices room in chat, no phone message. It never rings. A notice still unread after 4 hours
  is mailed once (owner, 29 November 2026, evening).

**Only a decision rings** (owner, 29 November 2026). Every phone message carries two short fields so the phone
need not guess: `needs` (`decide`, `work` or `inform`) and `sound` (`ring`, `normal` or `silent`).

| Kind | `needs` | `sound` | Reasons |
|---|---|---|---|
| A decision waits | `decide` | `ring` | `approval`, `verify`, `returned`, `hr_confirm` |
| Work given to me, or overdue | `work` | `normal` | `given`, `overdue` |
| A notice | `inform` | `silent` | none yet |

**Notices in the Inbox.** An `inform` record is the notice itself: `notify` keeps its sentence as `subject`, marks it
`inbox` and sends nothing. The Inbox call of team tasks (P121, `team_tasks.inbox`) reads the person's notices of the
last 30 days that have no `read_at`, and sets `read_at` when the person reads them, so a read notice leaves the
Inbox. Each person's read-only Notices room in chat is no longer posted to; group rooms for announcements (chat
spaces, P73) are a different thing and stay.

**Unread notices by mail** (owner, 29 November 2026, evening: notices also by mail for people who do not open the
Inbox). The hourly job `mail_notices` mails each person their notices that are still unread 4 hours after they
came: one mail per person with each notice's sentence and link, between 07:00 and 21:00 only, and each notice once
(`mailed_at`). A notice older than 2 days is not mailed, so nobody gets a pile at once (for example on the first
run after a release). A notice read in the Inbox in time is never mailed, nor one read in Frappe's own bell (P325:
`entry_points.bell_mark_as_read` and `bell_mark_all_as_read` stand in front of Frappe's two calls and set `read_at` on
the same person's `inform` record of the same notice, `service.read_with_bell`: about the same document, with the same
sentence. So whatever writes both gives them one sentence; a notice with no line of its own in the bell stays unread,
and so does one about an approval through Apple sign-in whose call named no document, since its bell line has none). A notice only
the phone app opens (`APP_ONLY`: a worker's cancelled day, P24) has its sentence and no link.

Mail is the fallback for a decision or work when the person has no phone. Each event is sent once per person. When
something is decided, by anyone and anywhere, its alert is removed from the phones. Since P299 (S2 on #225, 17
December 2026) a phone Google did not take the alert for yet (no network, Google busy) is tried again by the phone
channel for up to an hour; the record says `phone not reached yet`, the hourly reminder includes it, and the mail goes
only when the tries end without reaching the phone (`not_reached`; by the hourly run after 70 minutes at the latest).
The record then says `mail, phone not reached` (or `workflow mail, phone not reached`) and the phone is still
reminded. Before, the first failed send mailed at once and the record was never reminded.

**What leaves the server** (owner, 28 November 2026): to the phone, a reason (`approval`, `verify`, `returned`),
`needs` and `sound` (see the table above), a short code for the sort of thing (`about`: `attendance`, `payment`, `purchase`,
`leave`, `petty_cash`, `store`, `task`, `signup` for a phone sign-up waiting for its identity check or approval, P82; `face` for a first face registration waiting for the project managers who may confirm it, P290 (closed when decided; `state_now` keeps it while it waits; removed with the registration when the face is deleted, since Frappe refuses to delete a record a Notification Record points to); none for other document types; a rejected attendance's exception, P156, is
`attendance`) and a **mark**. The mark stands for the thing
without saying what it is: only this server can compute it, and it is different for every person. A reminder
carries a count and the oldest wait in hours. A removal carries the mark alone. Since 2 December 2026 (S5 on #225)
every message with a mark also carries `seq`, the order of its record (`rules.sequence`; a removal the highest of
the records it closed), so the phone ignores a late removal of an earlier alert (custom_hr API.md, "Phone alerts"). Never a document type, a document
ID, a site, a person's name, an amount or a text. The phone learns what a mark stands for from "what waits for me",
as the signed-in person. The mail for a decision says only that something waits, with the link. A notice's text
stays on this server, on its record, and is shown in the Inbox to the person it is for.

## Contents

- `service.py`
  - `notify(users, kind, doctype, name, reason, state, site, deadline, text)`: the one function. It writes one
    `Notification Record` per person and thing and sends after the save commits (the `push` queue once the site
    has a worker for it, `short` until then; P299).
  - `resolve(doctype, name, current_state)`: closes the waiting records of a thing that left the state they were
    made for, and sends the content-free "remove this alert" message (`kind: remove`, with each phone's own
    mark) to the phones that got one, the deciding person's included.
  - `remind` (hourly): closes what the events missed, then sends one reminder per person (`kind: reminder`).
  - `mail_notices` (hourly): the mail of notices still unread after 4 hours (see above).
  - `purge` (daily): removes closed records after 90 days. What still waits is never removed.
  - `sweep` (every minute, P299): a decision or work made 2 to 60 minutes ago whose send job never ran (lost with a
    worker or a Redis restart) is queued again, under the same job id as its first job (`notify` queues one job per
    record), so it is never sent twice; one still not sent after 60 minutes gets the mail and is then reminded.
  - `unsent(minutes)`: the watchdog's count of decisions and works not sent yet.
  - `reached`, `not_reached`, `still_waits` (P299): what the phone channel's later tries report back.
- `events.py`: what makes the service speak. `Workflow Action` after insert (any ERPNext approval: every enabled
  person who holds one of its roles and may read the document, never the person who moved it there);
  `Notification Log` after insert (custom-hr's attendance notices: to approve, to verify, or returned). Any saved or
  deleted document closes its own waiting records; document types without a workflow return at once.
- `api.waiting` (GET, for the signed-in person only): "what waits for me". How many decisions wait, since when the
  oldest waits and the nearest known deadline: in total, per kind of thing and per site. Then the things
  themselves (`items`, oldest first): `mark`, `reason`, `about`, `doctype`, `docname`, `site`, `state` (the state it
  waited in, P230), `waiting_since`,
  `deadline`. With them the app opens the thing an alert's mark stands for, and sets its own list right when a
  removal was lost: an alert whose mark is not in `items` is no longer waiting. Chat and mail unread counts are
  not in it: the app asks those servers.
- `api.waiting` items also carry `path`, the Desk link (`/desk/<document-type>/<ID>`; P118).
- `api.approvals`, `api.approval` (GET) and `api.approval_decide` (POST), in `approvals.py` (P118): the other
  approvals in the phone app (ERPNext and Frappe HR documents under a workflow; not our own modules' documents). The
  list comes from the same waiting records as `waiting`. Each item: title, who made it, since when, the amount from
  the document as it is now (field permissions respected), the state, the version (`modified`), the actions this
  person may take, and who else it waits for. A decision takes one of those actions through ERPNext's own
  `apply_workflow`, on the version (required) and state the person saw, under a row lock, once per request ID
  (required). Answer codes: `done`, `queued`, `decided`, `changed`, `busy`, `own_document`, `raised_by_you` (the HR
  person who made a leave for someone, Q11 on #383), `not_allowed`, `refused`, `request_id_mismatch`. `approvals` pages with `after` and answers `next`. Shapes in `custom_hr/API.md`.
- Each item of `approvals` and `approval` also says what the document is for: project (or how many), site, department,
  cost centre and party, by the names the person may see (`approvals._context`, `rules.NAME_FIELDS`), and `due_at`. Read
  from the document as it is now, never kept in the waiting record and never in a phone alert.
- P238 (13 December 2026): the amount and currency of **every money document type** (`rules.AMOUNTS`, extended by
  the admin's `approval_amounts`; `Type: -` for a type without money, default `rules.NOT_MONEY`; any other workflow type is money when it has
  a Currency field anywhere or pays, its amount only from one header field of `rules.AMOUNT_NAMES`: `rules.judged_amount`)
  and `money` (true for such a type, so the app knows a missing amount is missing);
  `api.approval_document` (GET): the whole document (header, tables with their lines, attachments) as the person may
  read it, numbers as exact decimal text,
  each Currency value with its own currency, texts cut at 2000 characters and the answer under 4 MB; `api.approval_amend` (POST): a cancelled document amended into a new draft
  as Frappe's Amend button does (key phone, signed, `version`, `reason`, `request_id`, Activity Log), only for the
  types of `approval_amend_doctypes`, as the document type's own amend permission allows, and only by its maker or a
  colleague in the maker's department and the document's project, never an approver (`amend_approver`,
  `amend_not_maker_colleague`; owner, 14 December 2026). Settings (Notification
  Service Settings, checked on save by `approvals.check_settings`): `approval_amounts` (default: empty, the built-in
  list; at most 100 lines `Document Type: amount_field, currency_field`, a business-app type, a Currency or Float
  field, a link to Currency) and `approval_amend_doctypes` (default: empty, Purchase Order, Purchase Invoice, Purchase Receipt, Material
  Request, Stock Entry, Expense Claim, Employee Advance, Leave Application; `none` for no type; each a submittable
  business-app type, never a payment type: payments are amended on the Desk only for now, owner, 16 December 2026).
- `entry_points` (through `override_whitelisted_methods` on Frappe's client, form, bulk and `run_doc_method` calls,
  and an auth hook on the REST, v2 `run_doc_method` and MCP routes, after the caller is signed in): where a person's
  own request names a document under an active workflow,
  a submission is refused when the workflow has a submitted state and a cancellation when it has a cancel step
  (`not_through_workflow`); saves inside the request are left alone. The Bank Reconciliation Tool's calls that make
  an entry run ERPNext's own code with the submit held back (`hold_submit`) for a document type under such a
  workflow, so the entry is a draft for its approval (`waits_for_approval`); the same for ERPNext's other calls that
  make and submit one document (`entry_points.WRAPPED`; positional arguments bound to ERPNext's names, ERPNext's
  own HTTP methods kept). Only the outermost document is held. A Subcontracting Order asked to be submitted is saved
  as a draft instead; a split batch's Repack entry is held and the batch still answered; Production Plan's and Job
  Card's methods (`SUBMIT_SWITCHES`) run with their own submit switch off for a gated type. Data Import's "Submit
  after import" is refused for such a type (`check_data_import`, and again at start), and so is a "Document Status"
  column of 1 (`refuse_import_submit`).
- `approvals.guard_own_approval` (validate, before submit, before update after submit, before cancel): the people a
  document belongs to (who made it or an amended earlier version, the employee it is for or pays) may
  move its state only through a transition ticked "Sends for approval" or "Withdraws the request", into a cancelled
  state, or back into the first state (`own_document` otherwise), whichever way it is moved. `events` leaves such
  people out of a document's waiting records. `setup.install` (after every migrate) makes the two marks on Workflow
  Transition (ticking the existing sending steps the first time) and switches on Frappe HR's own "prevent self
  approval" settings for leave and expense claims; `setup.keep_self_approval_blocks` refuses unticking them;
  `setup.check_marks` refuses a mark on a deciding step when a workflow is saved, and change tracking is on for
  Workflow. See `docs/sop/workflow-approvals.md`.
- `Notification Record` (DocType, System Manager, read only): who, kind, why, about what, the state it was in,
  since when, how it was sent (`phone`, `mail`, `workflow mail`; `inbox` for a notice; P299: `phone not reached yet`,
  `mail, phone not reached`, `workflow mail, phone not reached`, `sending` while a send job has claimed it (counted
  as unsent again after 10 minutes), and `not sent, no mail address` when nothing could
  be sent, so the minute sweep leaves it), reminders, when it was
  closed; for a notice only, its sentence (`subject`), when it was read (`read_at`) and when it was mailed
  (`mailed_at`). A decision or work holds no text.
- `rules.py`: the decisions without Frappe (channels, one record per person and thing, reminder hours, 90 days,
  the numbers of "what waits for me", the `about` codes and the mark).

**The mark:** the first 32 hex characters of HMAC-SHA-256 over the person, the document type and the document ID,
keyed with the site's own encryption key (`encryption_key` in the site's configuration, which Frappe creates). A
site restored with another key computes other marks; the phones then set their lists right from `items`.

**Choices (owner, 28 November 2026):**

- The phone channel (`mobile_push`) keeps the phone list and the sending; its own triggers moved here, so an
  event has one trigger and a phone rings once.
- A returned attendance entry counts as `decide`: it waits for the person who made it.
- A project manager's own day that waits for HR's confirmation (custom-hr's `hr_confirmations`) waits as `decide` with
  reason `hr_confirm`, from the check-in or an approved day's check-out until HR decides (owner, 2 December 2026, 4.5
  on #225); the record's state is `Waiting for HR` (`rules.attendance_state`), so it closes when HR decides.
- Nothing sends `inform` or `work` yet. `notify` accepts them for the modules that will (admin alerts, document
  notices; team tasks for work given and overdue).
- A person without a phone gets one mail when the decision starts to wait and no reminders. Where the document's
  workflow already mails its approvers (`Send Email Alert`), the service sends no second mail and records
  `workflow mail`.
- Whether Google accepted a phone message is recorded; whether the phone showed it is not known to the server.
- The portal's older opt-in browser alerts (`portal/push.py`, `cloud_push_enabled`) are unchanged and still have
  their own triggers.

## Requirements

Frappe / ERPNext as for the rest of this app. For phone alerts the `mobile-push` module with its key; for notices
the Inbox of the `team-tasks` module; outgoing mail for the fallback.

## Reuse

Any Frappe site can use it. The approval trigger is the standard `Workflow Action`; only the attendance part reads
`Field Attendance Entry` (custom-hr) and does nothing where that DocType is absent. Another module calls
`service.notify(...)` and, for a decision of its own, `service.resolve(...)` when it is decided.

## Configuration

`bench --site <site> migrate` creates `Notification Record` and `Notification Service Settings`. Nothing else is needed:
without the phone key decisions and work go by mail.

**Notification Service Settings** (a page on the desk for System Managers): the service's operational choices for this
site, with the defaults below. The limits are checked on save with a plain sentence, the checked value is what is stored
(an emptied one is its default), every change is kept in the
page's version history, and a value that is missing or out of its limits falls back to its default (logged), so a
setting never stops the service (`rules.Timing`, `rules.timing`, `service.timing`).

| Setting | Default | Limits |
| --- | --- | --- |
| Day starts, Day ends (reminders and notice mail only in between) | 07:00, 21:00 | at least 5 hours; "Day ends" 00:00 means midnight |
| Remind every (hours) | 4 | 1 to 24 |
| Mail unread notices once | on | |
| Mail after (hours) | 4 | 1 to 48 |
| Not when older than (days) | 2 | 1 to 14, and longer than "Mail after" |
| Keep closed records (days) | 90 | 30 to 3650 |
| Alert phones about new mail (P149) | on | |
| Silent outside the day window (new mail without a sound at night) | on | |
| Mail: refresh counts at most every (seconds) | 30 | 10 to 600 |
| Mail: sound for new mail at most every (seconds) | 60 | 0 to 900 |
| Mail: ignore mail-server events older than (seconds) | 360 | 60 to 3600 |
| Mail: keep the list of who reaches which mailbox (seconds) | 600 | 60 to 3600 |
| Mail: refresh shared mailboxes with at most (members) | 50 | 2 to 500 |

Switch the service off with `cloud_features: {"notifications": false}`; then nothing triggers a phone alert either.

### Mail alerts (P149; owner, 1 December 2026)

`mail.stalwart_events` takes the mail server's signed webhook (POST only, rate-limited, served on the private entry
point only; refused unless signed with the current or, during a change of key, the previous key; the body is never
stored or logged) and sends the phones of everyone who reaches the mailbox one content-free alert: the kind `mail`
(new mail from outside) or `read` (mail changed elsewhere; always silent, at most once per mailbox per interval;
with `what: "mail"`, ML-A1, 10 December 2026, so the phone clears its mail alert) and the mailbox's JMAP account ID
as the mark. Events older than their window or seen before are dropped (an event is
remembered a minute past its window; the throttles are atomic Redis SET NX EX). When every event of several batches
is too old, the admin inbox is told (the clocks). A refusal answers 403 or 413 without raising, so the inbox alert
and the log survive Frappe's rollback. Wrong signatures open an admin inbox alert; other trouble is logged as a fixed
text, at most once an hour. Mailboxes may be
shared (owner, 26 November 2026): every person who reaches a group mailbox is told. The rules are in `mail_rules.py`;
the set-up is in `integrations/mail/README.md` and the SOP `docs/sop/mail-in-the-phone-app.md`. Private site config:
`cloud_mail_alerts` (`signature_key_file`, `previous_signature_key_file`, `jmap_url`, `account_reader_file`) and,
optionally, `cloud_mail_logins`. `cloud_features: {"mail_alerts": false}` switches it off (the method then answers
`ignored`).

On a test site, mail follows the test site's own rules for outgoing mail (see the work list, test-site items).

## Tests

`python tests/test_notifications.py`: the rules. `python tests/test_notification_service.py`: the real service and
triggers on a fake site. They fail if an event could be sent twice, if a decision's alert or mail could carry
content, if a document, a site or its name could go to a phone, if a phone could ring for information, if a notice could go
anywhere but its record for the Inbox and, unread after 4 hours, one mail (never at night, never twice, never
when read, never older than 2 days), if a decision or work could keep a text, if a reminder could go out at night or more often than every
4 hours per person, if a decided thing could stay on a phone, or if a waiting record could be removed.
`python tests/test_mail_alerts.py`: the mail alerts. They fail if an unsigned webhook were taken, if anything of a
message could reach a phone, if a member of a shared mailbox were left out, if `read` could ring or repeat within 30
seconds, or if the mail server were set to send more than its two events.

## Licenses

Our code: as `LICENSE`. Frappe Framework (MIT).

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude); changes follow the repository → permanent test → production workflow and are accepted by the owner (see AGENTS.md).
