# A joiner's access, application by application (A7)

**Status:** in use, partly · **Owner of this SOP:** admin · **Last reviewed:** 1 December 2026

The workflow and its rules are in the guides [roles and access](../guides/roles-and-access.md) and
[inviting and onboarding](../guides/invite-and-onboard.md).

## Purpose

A new person's first sign-in creates their business-system user with **Desk User only**; every other role is
stripped, even one a hook adds. Everything else is given by hand. Missed, the person cannot work; given too much,
they see what they should not.

## Who

- **Admin:** gives roles, memberships and mailboxes.
- **HR:** gives the employee record (designation, department, reporting line) and the team-task scope.
- **Manager:** says what the person needs, in the request.

## When

After the person has signed in once (step 5 of [invite a user](invite-a-user.md)), and again when they change job.

## Steps

1. **Business system roles:** give only the roles the request names. Do not invent a role or a designation (owner,
   1 December 2026).
2. **Employee record (HR):** user, designation, department, who they report to. The designation sets their
   team-task level ([team tasks](team-tasks.md)).
3. **Field attendance:** the person is put on a site's member list with their role there. Field roles and who may
   hold which are in the field attendance guide (being written with P159).
4. **Mail:** add the person to the **shared** mailboxes their work needs, with send-as where asked. If the site limits Mail in **Desk App Access**,
   also give the person the role that screen names for Mail (the Desk then shows Mail only to people with that role). Mailboxes are
   shared; there is no personal mailbox (owner, 26 November 2026).
5. **Drive and documents:** the person signs in to Drive and the document system once from the Desk, so their
   accounts exist; then add them to the spaces their work needs.
6. **Phone app:** the person installs it from the company's download page and signs in.
7. Tell the person, and the manager, that the access is ready.

## Checks

- Signed in as the person on the Desk, they see only the applications and menus their own roles connect to.
- They are in no group, mailbox or space the request did not name.

## Record

The request, what was given and the date, in the private operations repository (or the joiner's onboarding record).

## When it goes wrong

- **The person sees too much or too little:** correct the role, membership or employee record; never work around it
  with a shared account.
- **The first sign-in did not create a user:** check `cloud_combined_site` on the Desk's site (see
  [roles and access](../guides/roles-and-access.md)).

## Private companion

The list of roles per job, the shared mailboxes and spaces, and the site lists are in the private operations
repository.
