# Teams: setting them up and changing them

**Status:** draft, applies when built (P159; on #218's line, not yet on production) · **Owner of this SOP:** HR ·
**Last reviewed:** 1 December 2026

## Purpose

Each worker is in one supervisor's team within the worker's department. The team decides who answers for the
worker's attendance. Teams are set up once, and change only when a worker really moves to another team. Nobody moves
a worker directly: the HR Exec asks, and an approver decides. Then a change is never quiet, and the project manager
always sees attendance that did not come from the worker's own team.

## Who

- **HR Exec** of the project (role HR User, named "HR Exec" on the site): asks for a worker's first team and for
  every change. The **HR Head** (HR Manager) and the **admin** may ask too.
- **Approver** (from Field Approval Settings; by default either one):
  - for a first team: the **project manager** of the project or the **HR Head**;
  - for a change: the **project manager** or the **HR Head**.

  Never the person who asked.
- **Supervisor or engineer:** marks their own team and, flagged, other teams' workers of their own departments.
  Never moves a worker.
- **Project manager:** approves attendance, and sees the flagged marks until a team is matched again. Never asks
  for a team change (a project manager approves, never transacts).

## When

- **First team:** for every new worker, before their first day (the [project setup](field-project-setup.md) on day
  one, then each joiner).
- **Change:** when a worker moves to another supervisor's team for good, and the flagged marks show that it is
  more than a day.

## Steps

**Setting up a first team (HR Exec).**

1. Check the worker's **Department** on their employee record. A worker without one cannot be put in a team.
2. In the app (or the field team page), choose the worker among those without a team, and the **supervisor** of
   the worker's department at this project. Add a remark when it helps. Send the request.
   - A new worker created or imported with a first site and supervisor on their employee record gets the request
     made by itself; check that it is there.
   - Nobody under 18 gets a team ([nobody under 18](nobody-under-18.md)).
3. The approver is told ("A new worker's team needs your approval"). Until it is approved, the worker cannot be
   marked (`no_team`). Their face can be registered meanwhile.

**Changing a team (HR Exec).**

4. Choose the worker and the new supervisor (or engineer) of the **same department**: teams never cross
   departments (`other_department`). A worker who really moves to **another department** goes with a team change
   that names the new department: the new supervisor must mark for it, and the department is written on the
   employee record when the change is approved. The department on the employee record cannot be changed by hand to
   one the worker's supervisor does not mark for, nor while a request for the worker waits. Send the request.
5. One request waits per worker at a time (`request_pending`). Until it is approved, the worker **stays in the old
   team**.

**Deciding (the approver).**

6. Open the team requests waiting for you. Check that the worker really works with the new supervisor, ask the
   supervisor or the project manager if unsure, and **Approve** or **Reject**. You cannot decide a request you made
   yourself (`own_request`).
7. Approved, the team changes at once, and the history keeps who asked, who approved and when. The new supervisor
   and the person who asked are told.

**Marking another supervisor's worker (supervisor or engineer).**

8. On any day a supervisor or engineer may mark a worker of **another team of their own department**, by face as
   usual. A face mark of such a worker is a normal face mark: not a hand mark, and it does not count towards any
   hand-marking limit. A **real hand mark or a picked name** of such a worker (after the failed face checks) is a hand
   mark like any other: it counts towards that worker's and that supervisor's limits.
9. The entry is **flagged** ("marked by another team's supervisor of the department") and goes straight to the
   project manager. It skips the engineer's check and is never approved by itself.
10. A worker of **another department** is refused (`other_department`), and so is a worker of your own team
    whose department was changed since. The first supervisor to mark a worker for a shift wins; a second is refused
    (`already_marked`).

**The project manager's view.**

11. In **Approvals**, a flagged entry shows who marked it and the worker's own supervisor: check it as you would a
    hand mark.
12. When the same worker is flagged day after day with the same supervisor, ask the HR Exec to change the team.
    The flags stop once the team is matched again.

**Rules that go with teams (owner, 1 December 2026).**

13. **An engineer may lead a team**, like a supervisor: the HR Exec asks for it with the engineer as the team's
    lead. That team's marks go straight to the project manager, since nobody checks their own marks.
14. **Nobody adds themselves to a site's member list**: another admin must add them. **Every change of a site's
    project manager alerts the HR Head** (bell, Inbox, admin alert inbox).
15. **Face files on a phone** go only to supervisors, engineers, HR Execs (for their sites), the HR Head and the
    admin, and **only the faces of the sites that person works at** (owner, 1 December 2026); the HR Head and the
    admin get every site's. A change of site membership reaches the phone at its next face download.
16. **A face registered again after a face-model upgrade** is used at once only when the server confirms it is the
    same person as the confirmed old face; otherwise it waits for the project manager.
17. **Chat rooms follow the teams by themselves:** each site has a site room, a room per supervisor's or engineer's
    team (with the team's workers who have a login) and **one room per department**; an approved team change, or a
    worker leaving, updates them. Nobody makes or edits these rooms by hand.

## Checks

- Every worker has an approved team in their own department.
- No request waits for more than a working day.
- A worker flagged with the same other supervisor for several days has a team change asked for.

## Record

The system keeps every request and its decision: who asked, who approved or rejected, when, and the remarks. It also
keeps every change of team in the worker's assignment history (Field Assignment Event), and every flagged mark on its
entry. Nothing else needs to be written down.

## When it goes wrong

- **A request is refused for the department:** fix the worker's department on their employee record, or ask the
  admin to add the department to the supervisor's member rows. Do not put the worker in another department's team.
- **A worker cannot be marked (`no_team`):** their first team is not approved yet. Ask the approver.
- **A request was approved by mistake:** ask for a change back; the history keeps both.
- **The approver is away:** the approval screen says who else may approve (either, by default). Stand-ins come with
  the delegation matrix (P110).
- **The only HR Head asked for it and the item says "HR Head":** nobody can approve their own request. Ask the admin
  to set the item to Either, or have a second HR Head.
- **A worker left:** setting them to Left (the HR Exec, the HR Head or the admin only) ends their team and closes
  their waiting requests. If they are rehired, it is a new onboarding: a new first team asked for and approved, and
  a new face registered and confirmed.

## Private companion

The departments in use at each project and who approves there are in the private operations repository.
