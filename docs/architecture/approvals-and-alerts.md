# Approvals and alerts

Guides: [approvals on the phone](../guides/phone-approvals.md),
[notifications and phone alerts](../guides/notifications-and-phone-alerts.md),
[device and presence](../guides/device-and-presence.md). SOPs: [workflow approvals](../sop/workflow-approvals.md),
[phone alert key](../sop/phone-alert-key.md),
[alerts and daily checks](../sop/admin-alerts-and-daily-checks.md).

## What it does for a person

When something waits for their decision, the phone rings. They open it, read the whole document with its amounts, and
approve or reject with one fingerprint. An approval started on a computer is finished on the phone.

## Entry files

- App, `core`: `Inbox.kt`, `Notices.kt` (what a notice opens), `OtherApprovals.kt`, `ApprovalDocument.kt`, `SignedDecision.kt`
  (the signature, and the changes that are never sent late), `DecisionWindows.kt` (how long a decision may be sent late),
  `Alerts.kt` (every word an alert shows).
- App, Android: `InboxScreen.kt`, `ServerInbox.kt`, `ServerApprovals.kt`, `Decisions.kt`, `AlertCenter.kt`,
  `RingActivity.kt`, `WaitCheck.kt` (the phone's own check for a lost alert), `DecisionReminder.kt`.
- Server: `notifications/service.py` (the one door for every message), `notifications/rules.py`,
  `notifications/events.py`, `notifications/approvals.py` (documents under a workflow),
  `notifications/entry_points.py` (the Desk's own routes), `mobile_push/sender.py`, `mobile_push/alert_watch.py` (the watch
  that notices when alerts are stuck), `custom_hr/presence.py` (the decision's signature), `custom_hr/phone_requests.py` (started on a computer), `team_tasks/inbox.py`,
  `custom_hr/approval_routes.py` (leave, expense claims, shift requests).

## Server functions

- What waits: `notifications.api.waiting`, `team_tasks.inbox.items`, `team_tasks.inbox.read`.
- Documents: `notifications.api.approvals`, `notifications.api.approval`, `notifications.api.approval_document`,
  `notifications.api.approval_decide`, `notifications.api.approval_amend`.
- Attendance: `custom_hr.api.review`, `custom_hr.api.review_many`, `custom_hr.api.verify`, `custom_hr.api.hr_confirm`,
  `custom_hr.api.attendance_day_cancel` ([attendance and face](attendance-and-face.md)).
- From a computer: `custom_hr.api.phone_pending`. This phone's address: `mobile_push.api.register_device`,
  `mobile_push.api.unregister_device`.

## Records

`Notification Record` (one per person and thing, without any text), `Notification Service Settings`, `Mobile Device`,
`Mobile Push Send`, `Phone Approval Request`, `Presence Incident`; the framework's Workflow and Workflow Action.

## Kept on the phone

The marks of the alerts shown; a signed decision whose answer was lost, sealed in the outbox until the server answers, with the
words of its question when it names no document (a change started on a computer is never kept);
copies of the lists for reading. No amount from the Cockpit is kept (P141).

## Roles

Who may decide a document is its workflow's role and the person's approver on record; for attendance it is the project
manager, for HR's confirmations the HR Head or HR Exec. Being the admin does not make a person an approver of attendance
([roles and access](../guides/roles-and-access.md)).

## Rules that must not be broken

- Verify, approve and pay only on the key phone, each with its own signature, used once (P172, P217).
- An alert carries a sort and a mark, never a document, a name or an amount; the app writes the words (P108).
- Every message goes through `notifications.service.notify`, so there is one record per person and thing (P108). One is
  no thing that waits and has no record: `access_changed`, sent by `mobile_push/events.py` itself (P396).
- Every amount and the whole document are shown before money is approved (P238).
- Nobody moves their own document's state (P118).
- No approval is lost: a busy answer is sent again, an unknown one is asked for, a lost alert is tried again (P299, P319, P321).
- Time limits for late decisions come from the server, per kind (P311).
- A change or decision that names no document (a role, a setting, a site, a block, a whole attendance sheet) is taken only within
  `decision_signature_seconds`. After that the app never sends it again; it asks what became of it, and says "not made" only
  when that is certain (22 December 2026).
- A phone's clock that is ahead is said in the server's own sentence, never as "too late" (P372).
- The watch over the alerts runs outside the scheduler, because retries and reminders all need the scheduler (P351).

## Tests

`tests/test_notifications.py`, `tests/test_notification_service.py`, `tests/test_app_approvals.py`,
`tests/test_mobile_push.py`, `tests/test_mobile_push_behaviour.py`, `tests/test_phone_requests.py`, `tests/test_approval_routes.py`,
`tests/test_decision_windows.py`, `tests/test_presence_gates.py`, `tests/test_alert_watch_host.py`; in the app
`SignedDecisionTest.kt`, `LateChangesTest.kt`, `ClockAheadPagesTest.kt`, `DecisionReminderTest.kt`,
`OtherApprovalsTest.kt`, `AlertsTest.kt`, `AlertCenterTest.kt`, `WaitCheckTest.kt`, `ServerApprovalsTest.kt`,
`ServerInboxTest.kt`.

## What breaks if you change it

- **The signed text** (`SignedDecision.kt` and `custom_hr/presence_rules.py`): change both sides and the contract
  together, or every decision is refused.
- **The list of changes never sent late** stands in `SignedDecision.kt` and in `custom_hr/API.md`; a test holds both to the
  server's code.
- **An alert's fields** (`mobile_push/rules.py`): installed apps read them, and the contract covers them.
- **`notify` or a record's key:** reminders, the removal of an alert after the decision, the Inbox's count and mail as
  the fallback all find the record by it.
- **A workflow's states or marks:** the phone offers the actions the workflow has; see the SOP before changing one.
- **`waiting`:** the locked phone reads it with the send-only token ([work kept offline](offline-work.md)).
