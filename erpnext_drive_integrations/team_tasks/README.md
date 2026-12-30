# Team tasks (`team-tasks`)

Work that needs a person and a finish: each task has one responsible person, a due date and a trail, and every level of the organisation sees its own slice of what is pending.

## Purpose

The business system knows about recurring jobs, filings, maintenance and renewals, and it alerts; it did not give each of them a person or follow them until they were done (P121; owner, 28 November 2026). Step 1 is the task record, who may see and do what, and the calls. Step 2 is the **Inbox on the Desk's home page** (below) and the phone's Inbox and Tasks calls. Picking tasks up from other records, reminders, escalation and follow-ups are later steps of P121 and are **not in this module yet**.

**The Inbox (owner, 29 November 2026: one Inbox is the Desk's home).** From the top:

| Part | What it shows | Source |
|---|---|---|
| Cards | approvals waiting for me (with open alerts for administrators); the gist of my unread mail; my chat mentions | approvals: real; mail and chat: **examples** until the Desk passes those apps' counts |
| Needs my decision | approvals, checks and returned entries that wait for me; open system alerts for those who may read them | Frappe's Workflow Action (its own permission condition), the notification service's waiting records (P108), the admin alert inbox (P72) |
| My work | my tasks: overdue, today, this week, later, waiting for my confirmation, given by me. Supervisors and above switch **Mine \| Team**: the four numbers, by person, the tasks, and turnaround (last 30 days: done, share on time, average days from given to done) | this module |
| For my information | notices that only inform, newest first, last 30 days, unread marked; a notification and a record about the same thing are one notice, with the notification's subject and the record's `reason`; reading it (`read`) also reads the person's `inform` records about that thing, so the 4-hour notice mail does not follow (P325; this also covers the project manager change notice) | Frappe's Notification Log and the notification service's "inform" records |
| Dashboards | one tile per dashboard | **examples** until the dashboards exist (P53) |

One thing appears once: an approval the notification service also recorded is one line; a notice about something that waits for my decision is not repeated. A thing the person may no longer open is left out, with one exception: a worker's notice that HR cancelled their own approved day (P24, reason `day_cancelled`), which only the phone app opens, so it has no `path`. Parts with no source yet show their heading and example content marked "Example", with fixed made-up figures; an example goes when its source answers.

The phone shows the same parts in three tabs: Cockpit (dashboards), Tasks (`mine` and `board`) and Inbox (`items`), so a task is never also a line in the phone's Inbox.

**Levels (owner, 29 November 2026).** Every designation maps to one of six pre-defined levels of the escalation matrix. The level is set when the designation is listed, and a person gets it through their employee record when they are onboarded.

| Level | Sees, besides their own tasks and the ones they gave |
|---|---|
| Top management | until the owner switches `areas_by_top_person` on: everything; from then on nothing by itself, only their own place and what its top person lets them into (`areas.py`) |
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
| move_due | Open, In progress, Waiting | unchanged | the person who gave it or a manager; never the responsible person for themselves | a reason and the new date |

"Manages the task" means: gave it, or it lies in the slice their level opens. "Overdue" and "due this week" are worked out from the due date, never stored. A task is cancelled with a reason, never deleted. Every action is one line on the trail: who, what, when, why, and the old and new value.

## Contents

- `rules.py`: every decision, without Frappe: the levels, who sees a task, who may take which action, the states, what "done" asks for, the dates, the board's numbers and grid, "my tasks". The Desk and the phone get their figures from the same functions, so they cannot disagree.
- `service.py`: the part that touches records.
  - `who(user)`: the person's level (employee → designation → `Team Task Level`), their projects (`Team Task Scope`), the departments the owner installed them for (`custom_hr/installed.py`, since 27 December 2026; before the first migrate the designation and the rows, as until then) and their team (employees who report to them).
  - `add(values, source=None)` and `act(name, action, ...)`: the only ways a task is made or changed. A `source` key makes a task once: the same thing is never picked up twice.
  - `assignable()`: active employees with a login whose designation is not "No login".
- `api.py`: the calls, for the signed-in person only: `mine`, `board`, `task`, `people` (GET); `add`, `act` (POST). `add` takes `chat_room` and `chat_event` to make the task from a chat message (managers only; one task per message; the task carries `source_chat: {room, event}` to link back). A refusal by the rules is an answer `{"ok": false, "code", "message"}`, not an error. `act` takes the `revision` the screen showed and refuses a task that changed since (`changed`). Each task carries `can`: the actions that will work for this person now. Every user id has a display name next to it: `responsible_name`, `assigned_by_name`, `completed_by_name`, `checked_by_name`, and `by_name` on each trail step (the User's full name, else the id). `mine`, `board` and `finished` return the server's `today`. `task` answers the trail only to the people the admin setting `trace_visible_to` names (Phone App Settings, P141: `admin`, the default, or `all`); to others it answers an empty `trail` and `trail_hidden: true`. `finished(scope='mine'|'team', days=30, start=0, limit=50)` (GET) lists finished tasks of the last `days` days, newest finished first, with `completed_on`, `checked_by` and `total` for paging; `mine` is what I was responsible for or gave, `team` is my level's slice as on the board. `add` needs a `due_date`, today or later (`date_needed`). `act(..., action='done', photo=...)` takes an optional photo (a base64 data URL of a JPEG, PNG or WebP picture, at most about 3 MB): it is re-encoded as a JPEG of at most 1280 pixels a side and kept as a private File on the task (`proof_file`), readable only by people who may see the task, and it is the proof a task with `needs_proof = File` asks for.
- `areas.py` (27 December 2026): who was let into a department, a project or a group by its top person, sealed in the sign-in registry; the signed calls, the first day's list, what ends by itself, the lines of the Monday report, and `without_top()`. The hook `person_locked` (function(user)) tells it of an administrator's block.
- `permissions.py`: Frappe's own lists, reports and forms show a person the same slice. Nothing is written through them.
- `inbox_rules.py`: the Inbox without Frappe: what goes into which part, once each, in which order; the examples; `turnaround` is in `rules.py`.
- `inbox.py`: the Inbox calls, `home` (GET, the whole Desk Inbox) and `items` (GET, the phone's Inbox tab), and the readers of the records behind them. The notification service and the alert inbox are used only when installed.
- `offline_copy.py` (P198): which lines the Windows client, or a thin client that names `offline-1229`, may keep in memory for reading without a connection. `home` with `offline=1` (asked only by the Desk there) adds `offline: {"inbox": [keys], "tasks": [names]}`: own decisions and own tasks, at most 50 each. Left out: notices, alerts, the team's work, work given to others, a line about a document type that carries money or pay (the approvals' own judge, P238, failing closed), a task made from such a document, and a line whose words name an amount or pay. The words are judged strictly: four or more digits (however separated), forms such as 5L, 2.5cr, 10k or "twelve thousand", any number beside a word of money, and any title in a script other than Latin drop the line; full dates, month and financial years, times and record IDs do not, a bare year does. It is a filter, not a proof: a small bare number ("Handed 500 to Ravi") or slang still passes. The page passes `{title, detail}` of the named lines to `desktopClient.keepOffline`.
- `public/team_tasks/inbox.js` and `inbox.css`: the Desk's home view filled with the Inbox. Text only, never markup; a click asks the Desk to open the thing (`ph:open` event) and falls back to `?open=<path>`; colours from the Desk's variables, so light and dark follow it. `www/place_holder.html` loads the script with one line.
- DocTypes: `Team Task` with its `Team Task Step` rows (the trail); `Team Task Level` (designation → level); `Team Task Scope` with `Team Task Scope Item` rows (a person's projects and departments).

**Request IDs (30 November 2026):** `add` and `act` take an optional `request_id`, as the attendance calls do (P103,
`custom_hr/request_log.py`). The same ID sent again answers the first answer and changes nothing, so the phone's
retry after a lost answer never makes a second task; the same ID with other content is refused ("This request
identifier is already used."); a refused call keeps nothing. Without an ID the calls work as before.

**Late saves (owner, 6 December 2026):** `add` and `act` also take `made_at` and `clock_offset_s` for a write the
phone kept without signal and sent later (`custom_hr/late_save.py`; `custom_hr/API.md`, "A late save"). Older than
`late_save_max_days` (Phone App Settings, default 5, 1 to 30) it is refused as an answer `{"ok": false, "code":
"too_old_to_save"}`; a checker's `confirm` and `reopen` are decisions and refused when sent late (`online_only`). Sent with the phone's
send-only token (owner, 6 December 2026, BG-S4 and BG-S6; `custom_hr/API.md`, "Sending while the phone is locked"):
`act` only `start`, `wait` and `done` on a task the person is responsible for, `add` only a task for the person
themselves, each signed by the phone key when it was saved (`late_signed`, `late_signature`); anything else answers
`send_only`, a missing or wrong signature `signature_needed`, `signature_invalid` or `signature_mismatch`.

## Requirements

Frappe and ERPNext as for the rest of this app. It reads ERPNext's `Employee` (user, designation, department, reports to, status), `Designation`, `Department` and `Project`. The Inbox also reads Frappe's `Workflow Action` and `Notification Log`, and, when installed, the notification service's `Notification Record` (P108) and the admin alert inbox's `System Alert` (P72). No other module of this repository is needed.

## Reuse

Any ERPNext site can use it. The levels are fixed in `rules.py`; which designation has which level, and who has which projects and departments, are records. Another module adds a task with `service.add(values, source={"app", "key", "doctype", "name"})`.

## Configuration

`bench --site <site> migrate` creates the DocTypes. Then, by the HR Manager or the System Manager:

1. **Team Task Level:** one row per designation that is not a plain team member. A designation without a row is "Team member".
2. **Team Task Scope:** at onboarding, the projects of a project manager; the heads of departments are installed by the owner (27 December 2026) (procedure: `docs/sop/team-tasks.md`).
3. The employee record carries the user, the designation, the department and who the person reports to.

Switch the module off with `cloud_features: {"team_tasks": false}`.

The Inbox's dashboards are named in the private site setting `cloud_inbox_dashboards` (a list of names); without it, neutral names are shown. Both are examples until the dashboards exist.

## Tests

`python tests/test_team_tasks_inbox.py`: the Inbox's grouping for real (one line per thing, alerts first, notices not repeated, examples marked), turnaround, and the real calls over a stand-in: each person sees only their own decisions and notices and only what they may still open, alerts only for those who may read them, the team view from supervisor up, the phone's tab without tasks, the Inbox without the optional modules, and tasks from chat messages (managers only, once per message, bad identifiers refused).

`python tests/test_team_tasks.py`: the rules for real, and the real service, permission conditions and calls on a stand-in for Frappe kept in memory. One test per level proves each sees exactly its slice; others fail if a task could be finished without what it asks for, confirmed by the person who did it, moved by its own person, given to someone without a login, changed from a stale screen, picked up twice, or if the board's numbers could differ from the list behind them.

Not covered offline: the DocTypes on a real site, Frappe's list view with the permission condition, Frappe's own condition on Workflow Action, the Inbox drawn in a browser, and two people acting at the same moment. Those are checked on the test site.

## Licenses

Our code: as `LICENSE`. Frappe Framework (MIT), ERPNext (GPL-3.0).

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude); changes follow the repository → permanent test → production workflow and are accepted by the owner (see AGENTS.md).
