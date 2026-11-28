# Team tasks (`team-tasks`)

Work that needs a person and a finish: each task has one responsible person, a due date and a trail, and every level of the organisation sees its own slice of what is pending.

## Purpose

The business system knows about recurring jobs, filings, maintenance and renewals, and it alerts; it did not give each of them a person or follow them until they were done (P121; owner, 28 November 2026). This module is the first step: the task record, who may see and do what, and the calls the Desk board and the phone app will use. Picking tasks up from other records, reminders, escalation and the screens are later steps of P121 and are **not in this module yet**.

**Levels (owner, 29 November 2026).** Every designation maps to one of six pre-defined levels of the escalation matrix. The level is set when the designation is listed, and a person gets it through their employee record when they are onboarded.

| Level | Sees, besides their own tasks and the ones they gave |
|---|---|
| Top management | everything |
| Department head | their departments, in every project |
| Project manager | every department, in their projects |
| Site supervisor or engineer | the tasks of the people who report to them |
| Team member | nothing more |
| No login | nothing; such a person cannot be given a task |

A person at one of the three management levels who was given both projects and departments sees both together. Projects and departments given to anyone below those levels open nothing.

**A task** has a title, a kind, a priority, a due date, a project (empty for head-office work), a department, one responsible person, the person who gave it, what finishing needs (nothing, a note, or a file or photo), whether a second person confirms it, where it came from, and its trail.

| Action | From | To | Who | Needs |
|---|---|---|---|---|
| start | Open, Waiting | In progress | the responsible person, or someone who manages the task | |
| wait | Open, In progress | Waiting | the same | a reason |
| done | Open, In progress, Waiting | Done | the same | the note or file the task asks for |
| confirm | Done | Done, confirmed | someone who manages the task, never the person who finished it | the task asks for a second check |
| reopen | Done, Cancelled | Open | someone who manages the task | a reason |
| cancel | Open, In progress, Waiting | Cancelled | someone who manages the task | a reason |
| assign | Open, In progress, Waiting | unchanged | a manager to anyone with a login; a supervisor to their team or themselves | |
| move_due | Open, In progress, Waiting | unchanged | the person who gave it or a manager; never the responsible person for themselves (top management aside) | a reason and the new date |

"Manages the task" means: gave it, or it lies in the slice their level opens. "Overdue" and "due this week" are worked out from the due date, never stored. A task is cancelled with a reason, never deleted. Every action is one line on the trail: who, what, when, why, and the old and new value.

## Contents

- `rules.py`: every decision, without Frappe: the levels, who sees a task, who may take which action, the states, what "done" asks for, the dates, the board's numbers and grid, "my tasks". The Desk and the phone get their figures from the same functions, so they cannot disagree.
- `service.py`: the part that touches records.
  - `who(user)`: the person's level (employee → designation → `Team Task Level`), their projects and departments (`Team Task Scope`; a department head without rows heads the department of their employee record) and their team (employees who report to them).
  - `add(values, source=None)` and `act(name, action, ...)`: the only ways a task is made or changed. A `source` key makes a task once: the same thing is never picked up twice.
  - `assignable()`: active employees with a login whose designation is not "No login".
- `api.py`: the calls, for the signed-in person only: `mine`, `board`, `task`, `people` (GET); `add`, `act` (POST). A refusal by the rules is an answer `{"ok": false, "code", "message"}`, not an error. `act` takes the `revision` the screen showed and refuses a task that changed since (`changed`). Each task carries `can`: the actions that will work for this person now.
- `permissions.py`: Frappe's own lists, reports and forms show a person the same slice. Nothing is written through them.
- DocTypes: `Team Task` with its `Team Task Step` rows (the trail); `Team Task Level` (designation → level); `Team Task Scope` with `Team Task Scope Item` rows (a person's projects and departments).

## Requirements

Frappe and ERPNext as for the rest of this app. It reads ERPNext's `Employee` (user, designation, department, reports to, status), `Designation`, `Department` and `Project`. No other module of this repository is needed.

## Reuse

Any ERPNext site can use it. The levels are fixed in `rules.py`; which designation has which level, and who has which projects and departments, are records. Another module adds a task with `service.add(values, source={"app", "key", "doctype", "name"})`.

## Configuration

`bench --site <site> migrate` creates the DocTypes. Then, by the HR Manager or the System Manager:

1. **Team Task Level:** one row per designation that is not a plain team member. A designation without a row is "Team member".
2. **Team Task Scope:** at onboarding, the projects of a project manager and the departments of a department head (procedure: `docs/sop/team-tasks.md`).
3. The employee record carries the user, the designation, the department and who the person reports to.

Switch the module off with `cloud_features: {"team_tasks": false}`.

## Tests

`python tests/test_team_tasks.py`: the rules for real, and the real service, permission conditions and calls on a stand-in for Frappe kept in memory. One test per level proves each sees exactly its slice; others fail if a task could be finished without what it asks for, confirmed by the person who did it, moved by its own person, given to someone without a login, changed from a stale screen, picked up twice, or if the board's numbers could differ from the list behind them.

Not covered offline: the DocTypes on a real site, Frappe's list view with the permission condition, and two people acting at the same moment. Those are checked on the test site.

## Licenses

Our code: as `LICENSE`. Frappe Framework (MIT), ERPNext (GPL-3.0).

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude); changes follow the repository → permanent test → production workflow and are accepted by the owner (see AGENTS.md).
