# Team tasks and the Inbox (`team-tasks`)

Guide: [team tasks and the Inbox](../../guides/team-tasks-and-inbox.md). SOP: [team tasks](../../sop/team-tasks.md).

## What it does for a person

They see what they have to do and what waits for them in one place, the same on the phone and in the Desk.

## Entry files

`team_tasks/rules.py` (who sees and does what; no Frappe), `team_tasks/service.py`, `team_tasks/permissions.py`,
`team_tasks/inbox.py` with `team_tasks/inbox_rules.py`; in the app `Tasks.kt` and `Inbox.kt` (core), `TasksScreen.kt`,
`ServerTasks.kt`, `InboxScreen.kt`.

## Server functions

`team_tasks.api.mine`, `team_tasks.api.board`, `team_tasks.api.task`, `team_tasks.api.finished`, `team_tasks.api.people`,
`team_tasks.api.add`, `team_tasks.api.act`; `team_tasks.inbox.home` (the Desk), `team_tasks.inbox.items`,
`team_tasks.inbox.read`.

## Records

`Team Task`, `Team Task Step` (the trail), `Team Task Level` (a designation's level), `Team Task Scope`,
`Team Task Scope Item`.

## Kept on the phone

Copies of the lists; new tasks and steps not sent yet, in the outbox.

## Roles

The level comes from the designation, the slice from what onboarding gave the person; no role of its own.

## Rules that must not be broken

- One Inbox for the Desk and the phone, from the same calls (P121).
- The task is our own record, not ERPNext's project task (P121).
- What a person may not open is left out of the Inbox. The one exception is a worker's notice that HR cancelled their own approved
  day: it stays, without a link, and the phone opens that one day (P24).
- Without signal a person's own steps are kept and sent later; what a manager decides waits for the open app (P121, BG-S4).

## Tests

`tests/test_team_tasks.py`, `tests/test_team_tasks_inbox.py`; in the app `TasksTest.kt`, `TasksScreensTest.kt`,
`ServerTasksTest.kt`, `InboxTest.kt`.

## What breaks if you change it

- **`rules.can_see`:** the framework's own lists use the same slices through `permissions.py`.
- **Levels and scopes:** chat rooms are filled from them.
- **How a notice and a notification are joined into one:** the reason goes along only when both have the same sentence, so an
  earlier notice about the same record never opens the wrong page.
- **`act`'s actions:** the send-only token names the ones it takes ([work kept offline](../offline-work.md)).
