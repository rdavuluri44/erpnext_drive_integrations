# Who does what in field attendance

**Status:** draft, applies when built (P159; on #218's line, not yet on production) · **Owner of this SOP:** HR ·
**Last reviewed:** 2 December 2026

## Purpose

One page per role, so that everyone knows what is theirs, what they approve and what they must never do. The rule
behind it is the owner's, for the whole organisation, every department and every module: **the approving authority
never does transactional work**. A project manager approves; HR and the admin do the transactions. The system
enforces every line below; this page explains them.

## Who

Every role in field attendance. Roles are given by the admin ([project setup](field-project-setup.md)).

## When

Read it when you take a role, and whenever your role changes.

## Steps

Find your role below. These rules hold for every role (owner, 1 December 2026):

- **Face attendance is always on**; there is no switch that turns it off. The only face setting of a site is
  "Face check at own check-in".
- **An engineer may lead a team**, like a supervisor; that team's marks go straight to the project manager, since
  nobody checks their own marks.
- **Nobody adds themselves to a site's member list**: another admin must. **Every change of a site's project
  manager alerts the HR Head** (bell, Inbox, admin alert inbox).
- **Face files on a phone** go only to supervisors, engineers, HR Execs (for their sites), the HR Head and the
  admin; never to a project manager or to an HR User who is no project's HR Exec. **A phone holds only the faces
  of the sites its person works at** (owner, 1 December 2026): a supervisor, engineer or HR Exec gets the workers
  of their own sites; the HR Head and the admin, who cover every project, get every site's. When a person is added
  to or removed from a site, their phone's faces follow at its next face download.
- **A face registered again after a face-model upgrade** is used at once only when the server confirms it is the
  same person as the confirmed old face; otherwise it waits for the project manager, who confirms it like any
  registration.
- **A project manager's own check-in or check-out away from the site** is confirmed by the HR Head (or whom the
  approval screen names), never by the project manager themselves.
- **Who registers a face, and why only the HR Exec** (owner, 2 December 2026; the developer's 5.8 on #225, the owner
  keeps his rule). The **HR Exec** of the worker's project registers the face (or the HR Head or the admin), and the
  **project manager** of the worker's site alone confirms it. Supervisors and engineers never register, also not at
  a remote site where the HR Exec is not present. A new worker **does not start work until** their face is
  registered and confirmed and their team approved: registration day is day one. So the HR Exec registers the worker
  **once the worker is there**, at the site, on the day they join, and plans that visit; the timing at a remote site
  is the HR Exec's to arrange, not a reason to let someone else register. Why: registering a face is the identity
  check behind every later mark; the person who checks identity is HR, never the people whose marks depend on it,
  and the project manager who approves the attendance confirms it.
- **Who asks for a worker's re-registration** (owner, 2 December 2026; 5.9 on #225): the worker's own supervisor, the
  engineer assigned to that supervisor, or an engineer who leads the worker's team; and a supervisor or engineer of
  **another team of the worker's department** at the worker's site, whose request is **flagged** for the project
  manager, as their marks of such a worker are. Never across departments, and never a project manager. The HR Exec
  then registers the worker again and the project manager confirms it.
- **Checking in or out yourself without a location** works only at a site the admin marked **Poor GPS site**, for
  every role, a project manager included (the owner's answer, 2 December 2026); a check-in there needs the face check
  on the selfie, a check-out does not; check-ins and check-outs without a location count towards a no-location review
  ([own check-in](own-check-in.md)).

### Admin (role System Manager)

| Does | Approves | Never |
|---|---|---|
| Sets up projects: sites, fences, shifts, members, site settings, the approval screen; gives roles; may ask for team setups and changes and register faces anywhere; sets a field worker to Left | Nothing in attendance | Approves attendance, confirms a face registration or a project manager's away check-in; removes a face by hand; registers their own face; adds themselves to a site's member list (another admin does) |

### HR Head (role HR Manager)

| Does | Approves | Never |
|---|---|---|
| Works across every project: asks for team setups and changes, registers faces (also HR people's), records a corrected day's attendance by hand while a rejection's exception is open, sets a field worker to Left; is told of every change of a site's project manager | What the approval screen gives the HR Head: by default teams (either one), a project manager's check-in or check-out away from the site, supervisor reviews (either one) | Approves attendance (the project manager's alone); confirms a face registration; approves their own request; removes a face by hand; registers their own face |

### HR Exec (role HR User, named "HR Exec" on a project)

| Does | Approves | Never |
|---|---|---|
| Works for their project only: asks for every worker's first team and team changes, registers faces (not an HR person's: the HR Head or the admin does), records a corrected day's attendance by hand while a rejection's exception is open, sets a field worker of the project to Left; may also be a supervisor there and mark a few support employees; checks in at that site | Nothing | Approves anything; is the project manager of the same project; registers their own face; removes a face by hand; sees anyone else's pay records |

### Project manager (role Field Attendance Approver, Approver on the site)

| Does | Approves | Never |
|---|---|---|
| Their own check-in (no fence: away from the site it waits for the HR Head) | **All attendance** of the project (approve, reject, the face queue); every face registration and re-registration (including one after a face-model change the server could not confirm as the same person); a rejection's exception review; teams and supervisor reviews when the approval screen says so | Marks anyone's attendance; registers or removes a face; asks for a team change; is a supervisor, engineer or HR Exec, of any project (refused when they act); approves their own attendance, request or away check-in |

### Engineer (role Field Attendance Verifier, Verifier on the site)

| Does | Approves | Never |
|---|---|---|
| May lead a team of their own, like a supervisor (its marks go straight to the project manager); marks the teams of the supervisors assigned to them and, flagged, other teams' workers of their departments; where the site uses the engineer's check, verifies or flags the supervisors' marks | Nothing (a verification is a check, not an approval) | Verifies their own marks (they go to the project manager's bulk report); marks another department; moves workers; registers or removes a face |

### Supervisor (role Field Supervisor, Supervisor on the site)

| Does | Approves | Never |
|---|---|---|
| Marks their own team by face (by hand only after the failed face checks the settings allow) and, flagged for the project manager, other teams' workers of their department | Nothing | Marks another department; moves a worker, even for one shift; registers or removes a face; marks themselves (their own check-in is separate) |

### Worker

| Does | Approves | Never |
|---|---|---|
| Stands for the face check when the supervisor marks them | Nothing | Withdraws their face (face attendance is part of the employment; the face goes only when they leave) |

### Pay records, for every role

Owner, 1 December 2026 (decisions 13 and 26):

- **Who sees pay records:** only the person they are for, the HR Head (role HR Manager) and the admin (System
  Manager). Pay records are payslips, salary structure assignments, additional salaries, tax exemption declarations
  and proofs, benefit applications, claims and ledger entries, withholdings, incentives, retention bonuses, leave
  encashments, promotions, other income, payroll corrections and bank details change requests.
- **HR Exec (HR User) sees none of anyone else's pay**, and the HR Head runs payroll.
- **A manager never sees the pay records of the people reporting to them:** the system shows a manager only their
  own, whatever "reports to" says, also in the Employee record's dashboard and when making a payslip from a
  timesheet.
- **Nobody shares or assigns a pay record** to anyone but its person, the HR Head or the admin, and never to
  everyone: the system refuses it.
- **The salary package and bank details on the Employee record** (CTC, salary mode, bank name, account number, IBAN,
  IFSC code) are shown to the HR Head and the admin only, also on Frappe HR's Employee Profile page and in the
  Employee record's counts. A person sees their own in our app's My HR ("my pay details"), not on the Employee form
  and not in Frappe HR's own phone pages (its profile no longer shows a person their own salary package or bank).
- **What the HR Head does now, not the HR Exec:**
  - sets the salary package, salary mode and bank details of new and existing employees (an HR Exec can neither set
    nor see them);
  - reviews Bank Details Change Requests;
  - makes Employee Promotions, Payroll Corrections and Additional Salaries (also an advance's return through an
    Additional Salary), and runs payroll.
- **Saved report views:** an HR Exec's saved report or list view with a pay column, or over a pay record, stops
  working (Frappe refuses the column or the rows); the HR Head keeps such views.
- **Reports and charts:** Insights shows the ERP's own tables to each reader with that reader's permissions, so these
  rules apply there too. But a chart or dashboard shared with "Everyone", and an alert, run with the permissions of
  the person who made them. So never share a chart, dashboard or alert built on pay records with "Everyone", or with a
  role other than the HR Head and the admin. Never connect Insights to the ERP database through a separate database
  connection: that connection applies none of these rules.
- **The admin** (System Manager) reads every Employee record and pay record, as the HR Head does; the system gives the
  admin that read right at every migrate.

## Checks

- Nobody holds two roles at one project that the tables above forbid. The system refuses the site otherwise
  (`pm_also_marks`).
- Every project has a project manager and an HR Exec.
- Only supervisors, engineers, HR Execs, the HR Head and the admin get the face files on their phone; a project
  manager and an HR User who is no HR Exec get none (owner, 1 December 2026).
- Each site has a chat room, a room per team (with its workers who have a login) and a room per department; they
  follow the approved teams by themselves.

## Record

Who holds which role is kept in the users' roles and the sites' member lists, with their history. Who did what is
kept on each record (entries, team requests, registrations, exceptions).

## When it goes wrong

- **Someone needs a right their role does not give:** do not lend an account or add a role "for now". Tell the
  admin; a change of role is the owner's or the HR Head's decision.
- **An approver is away:** the approval screen names who else may approve where it allows "either". Stand-ins for
  attendance come with the delegation matrix (P110).

## Private companion

Who holds which role at which project is in the private operations repository.
