# Set up a project for field attendance

**Status:** draft, applies when built (P159; on #218's line, not yet on production) · **Owner of this SOP:** admin ·
**Last reviewed:** 1 December 2026

## Purpose

Field attendance is only as good as its setup. If a project's fence is wrong, workers are refused or marked from
anywhere. If roles are mixed up, one person approves their own work. If departments are missing, supervisors cannot
mark anyone outside their own team. If teams are not set up, nobody can be marked at all. This checklist sets up one
project from nothing, in order, so that day one works without trial and error. The system enforces each rule below;
the order, the values and the people are the admin's to get right.

## Who

- **Admin** (System Manager): creates the site, its members, its settings and the approval screen.
- **HR Head** (role HR Manager): names the project's HR Exec and checks that every worker's employee record has the
  right department.
- **HR Exec** of the project (role HR User, named "HR Exec" on the site): asks for the teams and registers the faces.
- **Project manager** of the project: approves the teams (or the HR Head does, as the approval screen says) and
  confirms every face registration.

## When

Before the first day of field attendance at a new project, and again for any project whose fence, shifts, people or
departments change.

## Steps

**1. The people and their roles in ERPNext (admin, HR Head).**

1. Every worker has an **active Employee** record of the project's company with the right **Department** (for
   example Mechanical, Civil, Support, Survey, Crusher). A worker without a department cannot be put in a team
   (`no_department`).
2. Every person who signs in has an enabled **User** with the role for their job:
   - project manager: **Field Attendance Approver**;
   - supervisor: **Field Supervisor**;
   - engineer: **Field Attendance Verifier**;
   - HR Exec: **HR User**;
   - HR Head: **HR Manager**;
   - admin: **System Manager**.

   Do not give anyone a role "just in case": a role is a right. There is no "Field Attendance Manager" any more.

**2. The Field Site: one per project, with its fence (admin).**

3. Desk, **Field Site**, New. Fill in:
   - the **company** and the **project**;
   - the **site name**;
   - the fence: **latitude**, **longitude** and **radius** in metres;
   - the **GPS accuracy limit** (the default 200 m suits most sites).

   For this deployment a project has **one fence**, so one Field Site per project. Stand at the middle of the work
   area to take the coordinates, and make the radius cover the whole area, and no more.
4. Shifts: choose the **day shift** and, if the project works at night, the **night shift** (Shift Types; the field
   attendance page's "Create shifts" makes Day 07:00–19:00 and Night 19:00–07:00 if they do not exist).

**3. The members, their roles and departments (admin).**

5. In the site's **Members** table, add:
   - the **project manager** (team role Approver); at least one is required;
   - each **supervisor** (Supervisor), with the **Department** they mark for: one row per department for someone
     who marks for two;
   - each **engineer** (Verifier), with their department or departments; on each supervisor's row, the
     **Attendance Engineer** who checks that supervisor's marks, if the engineer's check is used (step 8); the same
     engineer on every department row of one supervisor;
   - the **HR Exec** (HR Exec);
   - **Staff** who check in themselves (office staff with an employee record and a login).
6. The system refuses, and you must not try to work around:
   - **the project manager as a supervisor, engineer or HR Exec of the same site** (`pm_also_marks`): a project
     manager approves, never marks or does HR's work. At **another** site the save is not refused, but a project
     manager anywhere is refused every mark, registration and team request everywhere when they try to act, so do
     not list them as a supervisor, engineer or HR Exec anywhere (the release check
     `project_managers_who_mark_anywhere` lists anyone who is);
   - **you adding yourself** to the member list, in any role (`self_added`): another admin adds you;
   - a person listed twice for the same role and department;
   - a supervisor whose engineer is not an engineer of this site;
   - removing a supervisor's or engineer's department row while their team still has workers of that department
     (ask for those workers' team changes first).

   Every change of the site's **project manager** is told to the HR Head (bell, Inbox, admin alert inbox): expect a
   question from them if it was not agreed.

   An **engineer may lead a team** of their own, like a supervisor (owner, 1 December 2026); that team's marks go
   straight to the project manager, since nobody checks their own marks.

   An **HR Exec may also be a supervisor** of the site (for a few support employees); their marks go to the project
   manager like anyone's. Nobody registers their own face, and an HR person's face (an HR Exec's) is registered by
   the **HR Head or the admin**.

**4. The site's settings (admin), each with its default.**

**Face attendance is always on** (owner, 1 December 2026, after the legal opinion): there is no server-wide face
switch and no per-site one for team attendance. A company-wide fault is put right by a code fix and a new release,
never by switching face off. There is no attendance system before this one, so **the day the workers are registered
is day one**. The only face setting a site has is **"Face check at own check-in"** (step 9); "Poor GPS site" (also
step 9) makes a check-in without a location need the face check there too.

7. **Attendance needs approval:** on (default) for projects. Off only for an office where an online check-in
   inside the fence should count at once.
8. **Engineer checks attendance before the project manager:** off (default). On for larger projects where an
   engineer checks each supervisor's marks first. An engineer's own marks, and marks of another team's worker
   (step 11), always go straight to the project manager.
9. **Face check at own check-in:** Not required (default). Required where a person's own check-in selfie must
   match their registered face.
   **Poor GPS site:** off (default; owner, 2 December 2026). Tick it only where phones really get no location fix
   (a tunnel, a deep basement), with the owner's agreement. Off, nobody checks in or out themselves without a
   location there (`location_needed`), a project manager included. On, a check-in without a location is taken, always
   with the selfie checked against the person's own registered face with the live check (whatever the face and
   selfie settings say), always for an approver, and many of them in a week open a no-location review (step 13).
   Every change is kept in the site's history. See [own check-in](own-check-in.md).
10. Also, with their defaults:
    - **A worker marked present needs a photograph:** on;
    - **Own check-in without a selfie:** off;
    - **Live-person step required for faces:** off.

    Change these only with a reason the owner agreed.

**5. The approval screen, once for all projects (admin).**

11. Desk, **Field Approval Settings**. For each item, the **project manager**, the **HR Head** or **either**:

    | Item | Default |
    |---|---|
    | Setting up a worker's first team | Either |
    | Changing a worker's team | Either |
    | A project manager's own check-in or check-out away from the site | HR Head |
    | A supervisor review (many hand marks) | Either |
    | A no-location review (many own check-ins and check-outs without a location) | Either |

    Fixed and not on the screen: **approving attendance** and **confirming a face registration** are the project
    manager's alone. Nobody approves their own request, whatever the screen says, and a project manager never
    confirms their own away check-in. Every change to the screen is kept in its history.

    **Mind the HR Head's own requests:** where an item is set to **HR Head** and there is only one HR Head, that
    person's own requests (a team they asked for) can be approved by nobody. Set such an item to **Either**, or have a
    second HR Head.

**6. The hand-marking and exception settings, once for all projects (the owner decides the numbers).**

12. Desk, **Field Face Settings**: the hand-marking allowance and the face settings, with their ranges (the module
    README lists them):
    - failed face checks before marking by hand: default 5, range 1 to 5;
    - hand marks of one worker in a week before re-registration: default 3, range 3 to 5;
    - the share of a supervisor's marks by hand that opens a supervisor review: default 10%, range 5 to 15%;
    - days a phone may go without syncing before it marks nobody: default 2, range 1 to 3 (owner-only).

    Leave the defaults unless the owner decided otherwise.
13. Desk, **Field Attendance Exception Settings**: days before an open exception is reminded of (default 3, range 1
    to 14), and days with an own check-in or check-out without a location (a day once) in a rolling 7 days that open a no-location review (default 3,
    range 1 to 7; owner, 2 December 2026).

**7. Check the departments (admin).**

14. Run the read-only release check `teams_outside_departments` (the module README: `bench --site <site> execute
    erpnext_drive_integrations.custom_hr.service.teams_outside_departments`): it lists workers whose department their
    supervisor does not mark for, and workers with no department. Settle every row before day one.

**8. Teams, then faces (HR Exec, then the approvers).**

15. The **HR Exec** asks for every worker's first team: the worker, and the supervisor (or engineer) of the
    worker's department ([teams](field-teams.md)). A team never crosses departments.
16. The **project manager** or the **HR Head** (as the approval screen says) approves the teams. Until a worker's
    team is approved, nobody can mark them (`no_team`).
17. The **HR Exec** registers each worker's face ([face enrolment](field-face-enrolment-and-consent.md)); the
    **project manager** confirms each one. A worker can be registered while their first team waits; until the face
    is confirmed they cannot be marked.
18. Day one: the supervisors mark their teams by face.

Chat rooms follow by themselves: a site room, a room per supervisor's or engineer's team (with the team's workers who
have a login) and a room per department at the site. Nobody makes them by hand.

## Checks

- [ ] Every worker of the project has an active Employee with the right department.
- [ ] The site has one project manager or more, none of them a supervisor, engineer or HR Exec there.
- [ ] Every supervisor and engineer row names a department.
- [ ] The HR Exec row is there, and the HR Exec holds the role HR User.
- [ ] The fence covers the work area and no more.
- [ ] The site settings are at their defaults, or changed with the owner's agreement.
- [ ] The approval screen shows the defaults, or the owner's choice.
- [ ] Every worker's first team is approved, and every worker's face is confirmed, before day one.

## Record

The system keeps the site's history (who changed the fence, the members or a setting, and when), the approval
screen's history, every team request and its decision, and every face registration and its confirmation. Note
in the private companion which people hold which role at which project.

## When it goes wrong

- **The site will not save, `pm_also_marks`:** one person is both the project manager and a supervisor, engineer or
  HR Exec. Choose one role for them; give the other to someone else.
- **A team request is refused, `other_department` or `no_department`:** the supervisor does not mark for the
  worker's department, or the worker's employee record has none. Fix the member row or the employee record first;
  never put a worker in another department's team.
- **Workers are refused at the fence:** check the coordinates and the radius on a map; do not widen the radius to
  make refusals go away without knowing why.
- **Nobody can be marked on day one:** the teams are not approved, or the faces are not confirmed. Check the team
  requests and the registrations waiting.

## Private companion

The projects' names, their fences, who holds which role where, and the departments in use are in the private
operations repository.
