# Team tasks and the Inbox

## 1. What it is for, and who uses it

Work that needs a person and a finish: each **task** has one responsible person, a due date and a trail. Every level
of the organisation sees its own slice of what is pending. **The Inbox** is the home of the Desk and of the phone:
decisions, my work, notices and dashboards in one place.

| Level (from the designation) | Sees, besides their own tasks and the ones they gave |
|:--|:--|
| Top management | everything |
| Department head | their departments, in every project |
| Project manager | every department, in their projects |
| Site supervisor or engineer | the tasks of the people who report to them |
| Team member | nothing more |
| No login | nothing; cannot be given a task |

The HR Manager (with the System Manager as stand-in) keeps the levels and each person's projects and departments.

## 2. Setting it up from scratch

1. `bench --site <site> migrate` creates **Team Task**, **Team Task Step**, **Team Task Level**, **Team Task
   Scope** and **Team Task Scope Item**.
2. **Team Task Level:** one row per designation that is not a plain team member, with one of the six levels.
   Designations whose people don't sign in get **No login**. A designation without a row counts as Team member.
3. **Each employee record** carries the user, the designation, the department and who they report to. A
   supervisor's team is the people who report to them.
4. **Team Task Scope** at onboarding: a project manager gets one row per project they run; a department head one
   row per department (none means the department on their own record). Nobody else gets rows.
5. Optional: name the Inbox's dashboards in the private site setting `cloud_inbox_dashboards`.
6. **Check at the end:** sign in as a team member, a supervisor and a project manager, and see that each sees
   exactly their slice; give a task, finish it with its proof, and confirm it as another person.

## 3. The workflow

**Giving and working a task:**
1. A manager or supervisor gives a task: a title that says what "done" is, a due date (today or later), the project
   (empty for head-office work), the department, the person, and what finishing needs (nothing, a note, or a file
   or photo). Optionally they ask for a second check.
2. The responsible person **starts** it. If it can't move, they set it to **waiting**, with a reason.
3. They finish it (**done**) with the note or the file it asks for. On the phone a photo can be the proof.
4. If a second check was asked, someone who manages the task **confirms** it. It is never the person who finished
   it.
5. Managers may **reopen** or **cancel** a task, with a reason, and **move the due date**, with a reason. A task's
   own person never moves their own date.
6. Every action is a line on the trail: who, what, when, why, and the old and new value. A task is never deleted.

**The Inbox, from the top:**
1. **Cards:** approvals waiting for me; the gist of my unread mail; my chat mentions.
2. **Needs my decision:** approvals, checks and returned entries; open system alerts for admins.
3. **My work:** overdue, today, this week, later, waiting for my confirmation, given by me. Supervisors and above
   switch between **Mine** and **Team**. "This week" and "due soon" are the next `tasks_soon_days` days (admin
   setting, default 7, from 1 to 30; P310); the phone suggests the same days as the due date of a new task.
4. **For my information:** notices from the last 30 days. A read notice leaves the list.
5. **Dashboards.**

Each thing appears once.

**On the phone,** the Inbox is three tabs: **Cockpit** (dashboards), **Tasks** (`mine`, `board`) and **Inbox**
(`items`, with no tasks in it). The bottom bar is Cockpit, Tasks, Inbox, Chat, More.

**Exceptions:**
- **A person leaves:** their manager reassigns every open task first; HR removes their Team Task Scope.
- **A person sees too much or too little:** correct their level, scope rows or reporting line, not the task.
- **A task belongs to nobody who can act:** the department head or project manager reassigns it.
- **The phone resends after a lost answer:** the same `request_id` returns the first answer and changes nothing.
- **No signal on the phone:** the phone keeps the new task or the action and sends it later with the time it was made
  (`made_at`, `clock_offset_s`); the server takes it up to `late_save_max_days` after it was made (7 by default) and
  refuses it after that (`too_old_to_save`): the person does it again. A checker's `confirm` or `reopen` is never kept
  for later (`online_only`).

## 4. The rules

- **Team tasks are built inside ERPNext; Vikunja and Gameplan were considered and set aside for now** (owner,
  28 November 2026; decision "Team tasks are built inside ERPNext", P121). Why: the work is caused by ERPNext
  records, so the task lives next to its cause, with no second server or users.
- **The task is our own record, not ERPNext's project Task, and a person's level comes from the designation, set at
  onboarding** (owner, 29 November 2026; decision "Team tasks: our own record", P121).
- **The agent's defaults, taken while the owner was away** (29 November 2026, listed in P121; each can be changed):
  - a supervisor sees the people who report to them, not a whole site;
  - team members don't see each other's tasks;
  - a person without an employee record counts as team member;
  - only `Administrator` is top management without a designation;
  - scope rows count only for the three management levels;
  - child departments are not followed.
- **One Inbox is the home of the Desk and the phone** (owner, 29 November 2026; decision "One Inbox is the home").
  The alerts and notifications buttons merge into it. ~~A Tasks counter beside the bell and a separate board~~
  (28 November 2026).
- **The phone has five places: Cockpit, Tasks, Inbox, Chat, More; it opens on Cockpit** (owner, with the app's
  developer, 29 November 2026; decision "The phone app has five places"). ~~Four places: Inbox, Cockpit, Chat,
  More~~ (earlier the same day). On the phone only, the word "Tasks" is shown after all.
- **Examples where nothing feeds a part yet,** marked "Example" (owner, 29 November 2026: "pl give some place
  holders and headers"; decision "The Inbox on the Desk's home page").
- **Names, finished tasks, a photo as proof; a new task needs a due date, not in the past** (owner, 30 November
  2026; decision "Team tasks for the phone app", P121).
- **A request ID on adding and acting** (30 November 2026; decision "Team tasks: a request ID", P121, P103).
- **A task write made without signal may be sent later, within an age limit; decisions stay online only** (owner,
  6 December 2026: "go with recommendation 1 to 5", item 3, on the developer's OUT-1 on #225; decision "Late saves
  from the phone"). Why: a field person often has no signal where the work is done; the write should not be lost,
  and the time it was really made is kept beside its arrival. A checker's `confirm` and `reopen` are decisions and
  are refused when sent late (`online_only`). Replaces: every write had to be sent at once.
- **Only approvals ring;** given and overdue work arrives with the normal sound (owner, 29 November 2026; see
  [notifications-and-phone-alerts.md](notifications-and-phone-alerts.md)).
- **"Make a task" on a chat message,** for managers, once per message (owner, 29 November 2026).
- **Not built yet** (P121 steps 3 to 6): picking tasks up from other records, reminders, escalation, follow-ups,
  and the real mail and chat card figures.

## 5. In the code

| Part | Where |
|:--|:--|
| The rules, without Frappe | `erpnext_drive_integrations/team_tasks/rules.py`, `inbox_rules.py` |
| Records | `service.py` (`who`, `add`, `act`, `assignable`), `permissions.py` |
| Calls | `api.py`: `mine`, `board`, `task`, `people`, `finished` (GET); `add`, `act` (POST). `inbox.py`: `home`, `items` (GET) |
| The Desk's home | `erpnext_drive_integrations/public/team_tasks/inbox.js`, `inbox.css` |
| Tests | `tests/test_team_tasks.py`, `tests/test_team_tasks_inbox.py` |
| Upstream register | ERPNEXT-4, FRAPPE-28, FRAPPE-31 |

**Actions** (`act`): `start`, `wait`, `done`, `confirm`, `reopen`, `cancel`, `assign`, `move_due`. Each task carries
`can`, the actions that will work for this person now.

**Refusal codes** (an answer `{"ok": false, "code", "message"}`, not an error): `not_allowed`, `changed` (the task
changed since the screen showed it), `wrong_state`, `unknown_action`, `reason_needed`, `proof_needed`,
`date_needed`, `title_needed`, `place_needed`, `bad_value`; a late save's `too_old_to_save`, `time_future`,
`time_invalid`, `clock_invalid`, and `online_only` (a `confirm` or `reopen` sent with `made_at`). The same
`request_id` sent with other content is refused.

**Late saves** (`custom_hr/late_save.py`, called by `api._late`): `add` and `act` take `made_at` (the phone's clock,
ISO 8601) and `clock_offset_s` (server minus phone, seconds). The corrected time is `made_at + clock_offset_s`; it is
kept on the request ID's `App Request` row as `made_on_phone_at`, beside the row's arrival time. A resend whose first
answer is kept gets that answer, whatever its age now.

**Settings:**

| Setting | Default | Who |
|:--|:--|:--|
| Team Task Level rows | none (Team member) | HR Manager |
| Team Task Scope rows | none | HR Manager, at onboarding |
| `cloud_inbox_dashboards` | neutral names | admin, site config (private) |
| `cloud_features.team_tasks` | on | admin |
| Proof photo | at most about 3 MB; re-encoded as JPEG, at most 1280 px a side | fixed in code |
| Turnaround window | the last 30 days | fixed in code |
| `finished` | `days=30`, `limit=50` | per call |
| `late_save_max_days` | 7 (1 to 30) | admin, Phone App Settings |

## 6. SOPs and related guides

- SOPs: [team-tasks.md](../sop/team-tasks.md), [how-we-use-the-system.md](../sop/how-we-use-the-system.md) ("The Inbox"),
  [leaver-offboarding.md](../sop/leaver-offboarding.md).
- Guides: [notifications-and-phone-alerts.md](notifications-and-phone-alerts.md), [chat.md](chat.md),
  [admin-alerts.md](admin-alerts.md).
- Work items: P50, P53, P103, P108, P121.
