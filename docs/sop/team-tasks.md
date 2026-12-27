# Team tasks: levels, giving tasks and following them

*In use, partly.* Built: the record and its rules (P121, step 1); the Inbox on the Desk's home with "My work" and,
for supervisors and above, "Team" (step 2); the phone calls (`mine`, `board`, `task`, `people`, `finished`, `add`,
`act`), finished tasks, and a photo as proof (30 November 2026). Not built yet (P121 steps 3 to 6): picking tasks up
from other records, reminders, escalation and follow-ups. Steps that need them are marked *later*. The workflow
and its rules are in the [team tasks guide](../guides/team-tasks-and-inbox.md).

## Purpose

People meet this work in **the Inbox** (see [How we use the system](how-we-use-the-system.md)): their own under "My work", their team's under "Team". There is no screen called Tasks.

Every piece of work that needs a person has one, with a due date, and someone above can see that it is done. The
system enforces who may see and change a task. It cannot know who heads a department, who runs a project or
whether a designation's people sign in: people tell it, at the moments below.

## Who

- **HR Manager** (with the System Manager as stand-in): keeps the levels of the designations, and gives each
  person their projects and departments at onboarding.
- **Managers** (department heads, project managers) and **site supervisors and engineers**: give
  tasks, follow them, confirm finished ones.
- **Everyone with a login:** works their own tasks.

## When and what

### 1. When a designation is created or its role changes (HR Manager)

1. Open **Team Task Level** and add or correct the row for the designation.
2. Choose one of the six levels: Top management, Department head, Project manager, Site supervisor or engineer,
   Team member, No login.
3. A designation whose people do not sign in (workers recorded by a supervisor) gets **No login**. Such people
   cannot be given tasks.
4. "Top management" opens nothing by itself once the owner has switched `areas_by_top_person` on; the top person of an area lets such people in (section 7).
5. A designation without a row counts as Team member. Check the list against the designations once a quarter.

### 2. When a person is onboarded, or moves (HR Manager)

Part of onboarding, after the employee record exists ([Invite a user](invite-a-user.md)).

1. On the employee record: the user, the designation, the department and **who they report to**. A supervisor's
   team is the people who report to them.
2. For a **project manager:** open **Team Task Scope** for the person and add one row per project they run.
3. A **department head** is installed by the owner on the phone, with the department
   ([SOP](owner-setup-and-passing-on.md), E). ~~Add one row per department they head; with no row, the department of
   their own employee record.~~ *Replaced 27 December 2026: neither a row nor the designation makes a head.*
4. For someone who runs a project **and** heads a department: the project rows here, the department by the owner.
5. Nobody else gets rows: for other levels they open nothing.
6. When the person changes project, department or designation, correct the rows the same day.

### 3. Giving a task (managers, supervisors)

1. Give it a title that says what "done" is, a due date, the project (empty for head-office work) and the
   department.
2. Choose the person. A manager may leave it unassigned for a department or a project; it then shows as
   unassigned to everyone who manages that slice until someone has it.
3. Say what finishing needs: nothing, a note, or a file or photo. Tick the second check when you want to confirm
   it yourself.

### 4. Working a task (the responsible person)

1. Start it. If it cannot move, set it to waiting **with the reason**.
2. Finish it with the note or the file it asks for. On the phone, a photo can be the proof.
3. You cannot move your own due date: ask the person who gave the task.

### 5. Following up (managers)

1. Unassigned tasks in your slice: give each a person.
2. Finished tasks that wait for your check: confirm, or reopen with the reason.
3. A due date is moved only with a reason; it stays on the task's trail.
4. *Later:* overdue tasks are escalated to the next level by the system after the set days.

### 6. When a person leaves ([Leaver offboarding](leaver-offboarding.md))

1. Before the account is closed, their manager reassigns every open task of theirs.
2. The HR Manager removes the person's Team Task Scope.

### 7. Letting somebody look into a department, a project or a group

Who: the **head** for their department in every project, the **project manager** for their project, the **HR Head** for the company-wide and
closed groups. Nobody else can, and nobody stands in while the post is empty. All of this starts when the **owner** switches
`areas_by_top_person` on in Phone App Settings; before that they check that every top person's phone app has the screen.

1. Check that the person needs to read there: they see all its tasks and chat rooms, with earlier messages. Then let them in on the key phone.
2. **Take them out** the same day the need ends. It ends by itself only when they leave or are locked.
3. **The first day:** answer the list of people who could see your area until now. Until you answer they see nothing.
4. **When you take over** a department or a project: read who is let in, and take out who should not be.
5. **HR Head:** your own entry into a group needs the owner's yes.
6. **When somebody joins or moves** (new department, new site): their record alone opens nothing. The head confirms the department, the project
   manager the site, the HR Head a site of no project. Check that you know the person and expected them; if not, say no and tell the owner.
7. **New project manager, or a designation with a wider level for somebody without a department:** the HR Head confirms each one, after asking whoever wanted it.
   For administrators and HR people the owner does (before the handover the first administrator), and for everybody while there is no HR Head.
8. **A chat room that a new department, project or site would open:** the HR Head or the owner confirms it, only when the change was wanted.
   A room that was a group stays one until then.

### 8. The list of who was let in is lost, damaged or missing in a restored copy

Who: an administrator with access to the server, told to by the owner. Sign: a person is suddenly out of an area they were let into, and the
error log says "Who was let into a department or project cannot be read" or "Chat spaces not updated". Chat rooms stay as they are meanwhile.

1. First try to restore the sign-in registry from the backup of the same moment as the site. Then nothing below is needed.
2. If there is none: `bench --site <site> execute erpnext_drive_integrations.team_tasks.areas.begin_again`. It refuses while the list can be read, and outside
   the server.
3. It is a first day again: the own places of today's records count, but not those of administrators and HR, whom the top persons are asked about. Nobody is
   let in, and each top person is asked again. What stands in the records at that moment counts for everybody else, so **before running it** check with
   the HR Head and the owner:
   - who changed department, designation, site or project since the last Monday report, and whether each was wanted;
   - each project manager and each field site's people;
   - who reports to whom;
   - that no new department, project or site bears the name of a company-wide or closed chat room: such a room would open to it;
   - that each administrator's and HR person's second accounts are known (the same mobile number, private mail address or ID paper, or the same name and day of birth, on both records).
4. Tell the owner, the heads, the project managers and the HR Head. The owner's Monday report has a line.

## What is recorded, and where

Each letting in and taking out stands on the area's list and in the owner's Monday report.

Every action is on the task's trail (who, what, when, why). Changes to Team Task Level and Team Task Scope are
kept in their own change history.

## When it goes wrong

- **A person sees too much or too little:** check their designation's level, their Team Task Scope rows and who
  reports to them; correct the record, not the task.
- **A task belongs to nobody who can act** (its person left, or lost their login): the department head or project
  manager reassigns it.
- **A task was finished wrongly:** reopen it with the reason; do not add a second task for the same thing.
