# SOP: The founding roles' phone keys (one-time bootstrap)

**Purpose:** give the founding roles of a system their phone keys. Verify and approve happen only on a key phone
(P172), and on the first day nobody has one, so the first sign-ups cannot be decided the normal way: the second person
has nobody who may check their identity. The owner approves those few requests on the server (owner, 5 and
6 December 2026). After them, everyone else is checked by their project manager (or the HR Head when they have none)
and approved on a key phone.

**The order, and the role each step is for** (`role` in the command):
The server enforces the first step: no other founding role is approved before the first admin has a phone key.
1. `first_admin`: the first admin. Open only while nobody has an enrolled phone key.
2. `hr_head`: the first HR Head. Open only while no person holding the HR Head role, other than an admin, has an
   enrolled key. Admins hold the HR Head role too, but for this step they do not count, and an admin cannot take it
   (an admin comes in as `second_admin`) (owner, 7 December 2026).
3. `second_admin`: a second admin. Open only while exactly one admin has an enrolled key (so at most two admins come
   in this way).
4. `project_manager`: the first project manager of a site. Open only while that site (one the person is a project
   manager of, in the site's team) has no project manager with an enrolled key.
5. Everyone else: through their project managers, on a key phone.

Each step closes by itself when its condition no longer holds, and only one approval of a kind waits for its phone
at a time (for project managers: one per site).

**Who:** the owner, or a person the owner names for that day, together with the operator who has access to the
server. The person being founded is present with their phone.

**When:** once per founding role per system (production; a rebuilt system; a test system that is reset), in the
order above, before the people who depend on them sign up.
Never to replace a key: a person who had a key re-keys the normal way.

## Before starting
1. The person has an active account in the business system with the role of the step (admin role, HR Head role, or
   project manager role and a place in the site's team as an approver), and an active account in the
   sign-in service (not a sign-in administrator: those get their key from a sign-in administrator).
2. The owner (or the named person) meets the person and sees an original identity document.
3. On the admin's phone, check the list of fingerprints and faces with them: only their own.

## Steps
1. The admin installs the phone app and presses **Request access**. The phone shows a 6-digit check code.
2. The operator finds the request's name in the business system (Phone Sign-up Request, newest, state "Pending
   identity") and checks the name and mail address on it with the admin.
3. The operator runs, on the business system's server (the site name and container are in the private companion):

       bench --site <site> execute erpnext_drive_integrations.phone_app.signup.bootstrap_founding \
         --kwargs "{'name': '<request>', 'check_code': '<code on the phone>', 'id_document': '<document seen>', 'issued_by': '<owner, or the named person and their role>', 'role': '<first_admin | hr_head | second_admin | project_manager>'}"

   (`bootstrap_first_admin` with the same arguments minus `role` still works and is the first step.)

4. The answer says `Approved`, `bootstrap: True` and the role. Within moments the app receives its invitation and makes its
   key; the admin confirms with their fingerprint.
5. The person signs in on the phone. The admins approve there; the project managers confirm identities there.

## What is recorded
- On the request: "Founding approval", the founding role, who issued it, the document seen, the time, and a line on its timeline.
- An alert to the admins' inbox.
- The operator writes the date, the system and who issued it in the private records (release log).

## When it goes wrong
- **`bootstrap_closed`:** the condition of this step no longer holds (see the order above), or an earlier approval of
  this kind is still waiting for its phone. Use the normal approval on a key phone; or wait until the earlier invitation has run out, or refuse that
  request in the business system, then run it again.
- **`not_an_admin`, `not_hr_head`, `not_a_project_manager`:** the account does not hold the role of the step. For
  `hr_head`, also when the account is an admin: use `second_admin` for an admin.
- **`bootstrap_role_unknown`:** the role is not one of the four.
- **`check_code_wrong`:** read the code again from the phone that asked. A new request has a new code.
- **`expired`:** the admin presses Request access again.
- **`signin_admin_account`, `no_signin_account`, `no_erp_user`:** set the accounts right (see "Before starting").
- **The phone was lost before anyone else enrolled:** remove its key in the sign-in service, refuse the old request,
  and start again from step 1.

AI-assisted by Claude Code.
