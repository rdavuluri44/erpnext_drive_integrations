# Roles and access: groups in the sign-in service, roles in the business system

**State:** live. The field-attendance roles change with the owner's decisions of 1 December 2026 (P155, P159), which
are being built on the face-server line and are not on main yet. Last checked against the code: 1 December 2026
(main `00630bb`).

## 1. What it is for, and who uses it

Two layers decide what a person can do:

1. **Groups in the sign-in service** decide **whether** a person may sign in, and to which applications.
2. **Roles in the business system** (and each application's own rights) decide **what** they may do once inside.

A menu that is hidden is never the security. The business system's permission checks always decide.

- **The admin** manages the groups and gives each person their roles.
- **The owner** decides who is in the exception groups and who administers the sign-in service.
- **HR** says which designation, projects and departments a person has, at onboarding.

## 2. Setting it up from scratch

1. **Groups in the sign-in service** (from `integrations/authentik/configuration.json`):
   - **the approved-user group** (portable name `Workspace Users`): staff and agreed collaborators. Only its members
     pass the passkey gate and get the approval claim;
   - **Mail Archive Readers:** the one archive account; it reaches mail only;
   - **authentik Admins:** the sign-in administrators;
   - **Testers** (on the test sign-in service, or bound to each test application): the people who may open the
     test site, in one flat group with no parents;
   - **the Apple exception group:** every Apple user until the Apple version of the app exists (its name is in the
     private companion).
2. **Bind each application to its group** (the blueprint does this):
   - the business system, Drive, the DMS and mail admit the approved-user group;
   - mail also admits Mail Archive Readers, with engine mode "any", used only where every binding is a plain group
     binding.
3. **In the business system,** turn on `cloud_combined_site` on the Desk's site. A new person's first sign-in then
   creates their user with the role **Desk User** only; every other role is stripped, even one a hook adds.
4. **Give business roles** by hand after the first sign-in. Follow the joiner's list (SOP [A7](../sop/joiner-access.md)): ERP
   roles, site membership, mailbox, Drive and DMS.
5. **Team tasks:** map each designation to its level (`Team Task Level`) and give each manager their projects and
   departments (`Team Task Scope`) at onboarding. See the [team tasks SOP](../sop/team-tasks.md).
6. **Check:** sign in as a made-up person of each kind on the test site and see that they get only their
   applications, and only the menus their own roles connect to.

## 3. The workflow

**A person joins:**
1. They are invited into the approved-user group (see [invite and onboard](invite-and-onboard.md)).
2. Their first sign-in creates a business-system user with Desk User only.
3. The admin gives their roles, site memberships and mailbox.
4. HR's onboarding gives their designation, which also sets their team-task level, and their projects and departments.

**What a person sees:**
- An application and a menu item show only when one of the person's **own** roles is connected to them. Grants
  everybody gets (All, Guest, Desk User) do not count.
- The Desk and the phone app use the same rule.

**The administrators and the owner** (P398; owner, 25 December 2026; built, not released): only the owner gives or takes the administrator role, and nobody but the owner
passes ownership on. Administrators are equal. See [the owner and the administrators](owner-and-administrators.md).

**A person changes job:** the admin changes their roles and groups; HR changes their designation.

**A person leaves:** see [leavers](leavers.md).

**Field attendance roles** (supervisor, engineer, project manager, HR and admin). These are set by membership of a
Field Site, not by sign-in groups:
- The owner's rule of 1 December 2026 applies to the whole organisation, every department and every module: **the
  project manager is the approving authority and never does transactional work** (registering, removing, moving).
- **"Field Attendance Manager" is retired.** Its rights go to the admin (System Manager).
- **HR has two levels:** HR Head (all projects) and HR Exec (one project).
- The full picture is in the field-attendance guide that comes with that work (P159).

**Exceptions:**
- **The person signs in but sees nothing:** they have only Desk User. Give their roles.
- **The person is refused at sign-in:** they are not in the approved-user group, or the account is inactive.

## 4. The rules

| Rule | Who decided, when, why | Decision log |
|:--|:--|:--|
| Only members of the approved-user group may sign in; the approval claim is sent only for them. | Owner, from the first sign-in design; one claim name since P49 (20 November 2026). | "Sign-in settings the ERP depends on are one setting each…" |
| A new user gets Desk User only; business roles are given by the administrator afterwards. | Agent design, accepted with the combined site: signup hooks must not grant business access. | — (code note in `portal/combined.py`; see gaps) |
| Show an application or a menu only when one of the person's own roles connects to it; a hidden menu is not security. | The MD, 8 November 2026. | — (code note in `onboarding/access.py`; see gaps) |
| Test access through one flat Testers group; production access is separate. | Owner, 19 November 2026: inherited groups made everyone a tester. | "Test access through one flat "Testers" group" |
| The mail archive is read by one dedicated account with a passkey, in its own group, admitted by mail only. | Owner, 24 November 2026 (P69). | "The mail archive reader signs in with a passkey, to mail only (P69)" |
| Every Apple user is in the Apple exception group until the Apple app exists; the admin takes each person out when they have set up the app. | Owner, 30 November 2026 (P82, P50): Apple Passwords keys travel with the Apple ID, accepted until the Apple app. | "Apple users: Apple Passwords until the Apple app…" |
| A person's team-task level comes from their designation, set at onboarding. | Owner, 29 November 2026 (P121). | "Team tasks: our own record; a person's level comes from the designation…" |
| A person is named by their user in approvals and delegation. | Owner, 28 November 2026 (P110). | "A person is named by the user in approvals and delegation (P110)" |
| The project manager approves and never transacts, across the whole organisation. | Owner, 1 December 2026 (P155). **Being built** on the face-server line. | P155 (decision log entry comes with that work) |
| No made-up roles or designations. | Owner, 1 December 2026, after a "Field Attendance Manager" role had been invented; retired for the admin (System Manager). | P155 |
| HR Head = HR Manager, all projects; HR Exec = HR User named on the project's member list, one project. | Owner, 1 December 2026 (P159). **Being built.** | P159 |
| The first administrator is chosen at setup; `akadmin` is off. | Owner, 25 November 2026 (P77). | "Choose the first administrator at setup…" |
| Top-level admin rights for one short session (about an hour), approved by a second person the owner names, never self-approved; signing in as another user follows the same rule; it covers the server, deployment-tool and database administrators too. Until built, the owner is told every time. | Owner, 1 December 2026 (P28). **Decided, to be built.** | "The owner's answers to the open points of the SOPs" |
| One phone per person holds the app's key. Verify, approve and pay only on that phone; submit on any signed-in device. | Owner, 2 December 2026 (P172). **Decided, to be built.** | "Device and presence security… (P172)" |
| Second devices: laptops, desktops and thin clients by QR from the phone, one at a time; a tablet with its own key only for top executives, allowed by the admin. | Owner, 2 December 2026 (P172). **Decided, to be built.** | "Device and presence security… (P172)" |
| No check-in today (after a grace window, default 60 min, admin 15–240): no submit, verify, approve or pay. The daily check-in is a photo with a one-second random cue, a server-issued single-use cue online (`check_in_cue_seconds`, default 30, owner 10–120), signed by the key. Promoters are exempt by an admin control. Offline check-ins are accepted, kept signed on the phone and matched by the server on reconnect (or sent to an approver). | Owner, 2 December 2026 (P172). **Decided, to be built.** | "Device and presence security… (P172)" |
| Absent or on leave with activity: sessions end and the day is flagged at once; the key is suspended only after HR confirms. A check-in counts by its capture time; "waiting to sync" counts as checked in. Own check-ins are matched on the server; ordinary staff phones hold no face data; the face files are only on phones that mark or register teams. | Owner, 2 December 2026 (P172). **Decided, to be built.** | "Device and presence security… (P172)" |
| Work from home is asked and approved with the leave application; never for supervisors. | Owner, 2 December 2026 (P172). **Decided, to be built.** | "Device and presence security… (P172)" |
| Only the admin approves a waiting thin client, on the page "Thin clients waiting", after typing the last six characters of its code as the person at the PC reads them out over the phone; the built-in Administrator account cannot. | Owner, 13 December 2026 (P234): "lets just keep this to admin only ... user spells out over phone to confirm". | "Thin clients: the admin approves a waiting one on a page, after the code is read out over the phone (P234)" |
| After the admin's first approval, a thin client whose TPM proves it (that exact TPM, Secure Boot on, a start we released) approves itself and renews its private-network key at start; a failed proof is the admin's approval as before. The first approval of a new PC stays with the admin. | Owner, 23 December 2026 (P366): "steps 3 and 4 on from day 1 / we do this way". Changes the row above for PCs the admin already approved. | "Thin clients prove themselves with the PC's TPM after the first approval (P366 steps 1-4)" |

## 5. In the code

**Where:**
- `integrations/authentik/configuration.json`: groups, bindings, the approval mapping
  (`cloud_approved: active and in the approved-user group`, plus `groups`) and the profile mapping (`groups`);
- `erpnext_drive_integrations/portal/sso.py` (`ensure_app_user`) and `portal/combined.py` (`ensure_user`,
  `new_central_user`): user creation with Desk User only;
- `onboarding/access.py`: what is shown by own roles;
- `team_tasks/`: levels and scope;
- `integrations/authentik/archive-reader/`: the archive reader's access.

**Settings:**
- `cloud_combined_site` and `cloud_sso_auto_provision` (site config; see [sign-in](sign-in.md));
- `public_replacements` maps the portable group name to the deployment's;
- `also_groups` in the test client profile admits extra groups on a test application.

**Fixed in code:**
- the generic roles that do not count for what is shown: All, Guest, Desk User;
- the apps ruled by that check: erpnext, hrms, india_compliance, onboarding;
- the combined site also creates a "Mailbox Administrator" role.

**Refusals:** "This identity is not approved" (not approved, or the mail address does not match); "This account is
disabled" or "This account is disabled on this app".

**Tests:**
- `tests/test_signin_settings.py`;
- `tests/test_app_menu_link.py`;
- the archive reader's `archive-reader/test_native.py`;
- `tests/test_team_tasks.py`.

## 6. SOPs and related guides

- **SOPs:**
  - [invite a user](../sop/invite-a-user.md);
  - [team tasks](../sop/team-tasks.md) (C11);
  - [group membership](../sop/sign-in-groups.md) (A4), [admin impersonation](../sop/admin-impersonation.md) (A6),
    [a joiner's access](../sop/joiner-access.md) (A7).
- **Guides:** [the owner and the administrators](owner-and-administrators.md), [sign-in](sign-in.md), [invite and onboard](invite-and-onboard.md), [leavers](leavers.md),
  [the backup door](backup-door.md).
- **Work items:** P49, P69, P77, P82, P110, P121, P155, P159.
