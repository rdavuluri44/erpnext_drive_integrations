# Group membership in the sign-in service, and the Apple exception group (A4)

**Status:** in use · **Owner of this SOP:** admin · **Last reviewed:** 1 December 2026

The workflow and its rules are in the guide [roles and access](../guides/roles-and-access.md).

## Purpose

Groups in the sign-in service decide **whether** a person may sign in, and to which applications. A person left in a
group keeps a way in; a person missing from one cannot work. The groups are the first gate, so the admin keeps them
exact.

## Who

- **Admin:** adds and removes members.
- **Owner:** decides who is in the exception groups (the Apple group) and who administers the sign-in service.
- **Manager or HR:** asks for the change (joiner, role change, leaver).

## When

- A person joins, changes role or leaves.
- A person starts or stops using an Apple device.
- Once a quarter: a review of every group.

## Steps

1. **The approved-user group** (portable name `Workspace Users`): staff and agreed collaborators. Add a person only
   through an invitation ([invite a user](invite-a-user.md)); remove them when they leave
   ([leavers](leaver-offboarding.md)).
2. **Mail Archive Readers:** only the one archive account. Never add a staff account.
3. **authentik Admins:** only the people the owner names. After the move the group gives no full rights any more: those come
   [for 30 minutes](super-admin-dual-approval.md). Never tick "superuser" on a group.
4. **Testers:** only the people the owner adds for the test site. The group is flat, with no parents.
5. **The Apple exception group** (owner, 26 November 2026, decision "Apple users: Apple Passwords until the Apple
   app"): every person who signs in from an Apple device, until the Apple version of the app exists. Its members
   keep an extra tablet session, because Apple Passwords keys cannot be tied to one device. Add a person when they
   start on an Apple device; remove them when they move to the Android app.
6. **Outside Readers** (P414): never add or remove anybody by hand. The business system does it at the approval and at the end; an account put in by hand gets nothing and is taken out within the hour. When an outside
   reader becomes one of the staff, add them to the approved-user group as in step 1: that ends the outside access.
7. **Unused-key grace days** are set per group by the admin (7 when not set) *(applies when P82 is built)*.

## Checks

- Every member of the approved-user group has an active employee or an agreed collaborator record.
- Nobody is in Admins, Archive Readers or Testers whom the owner did not name.
- The Apple group holds only people who use an Apple device.

## Record

The sign-in service keeps its own event log of every group change. For an exception-group change, write the
owner's word and the date in the private operations repository.

## When it goes wrong

- **A person reaches an application they should not:** remove them from the group at once, then find out how they
  were added (the event log), and tell the owner.
- **A person cannot sign in after joining:** check they are in the approved-user group and that their passkey comes
  from an approved provider ([changing the providers](passkey-providers-change.md)).

## Private companion

The deployment's real group names (the Apple group's name among them) and the list of named administrators and
testers are in the private operations repository.
