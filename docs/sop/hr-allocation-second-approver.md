# Second approver for leave allocations

**Status:** decided (owner, 16 December 2026: yes, one HR person makes the allocation, another approves it; #383, P282) · **Owner of this SOP:** owner (the setting), HR Managers · **Last reviewed:** 16 December 2026

The rules are in the guide [HR acting for someone](../guides/hr-writes.md) (rule Q5 and the hooks); the texts are in
[the texts](../guides/hr-writes-texts.md), sections 4, 5 and 10.

## Purpose

Large amounts of leave days are never given by one person alone. Above the owner's limit a second, different HR
Manager approves them, on the phone and on the Desk.

## Who

- **Owner:** sets `leave_allocation_second_approver_days` (0 is off).
- **HR person (maker):** gives the days; above the limit they wait.
- **Another HR Manager:** approves or rejects. Never the maker under any account, never for their own or an owner's record.

## When

- Setting it: once, and whenever the owner changes the limit.
- Deciding: whenever "Leave days waiting for a second HR manager" shows a row.

## Steps

1. Owner: set the limit in the admin settings (owner-only), for example 30. The total counted is every day given to
   the employee, of every kind, in the 12 months touching the new period, with earned leave still to come.
2. Maker: give the days as usual. Above the limit the answer is "Leave days asked: ... Another HR manager approves
   them before they count." On the Desk, save the allocation (or the Leave Policy Assignment) and leave the submit to
   another HR Manager.
3. Second HR Manager: open the waiting list, check the request against the person's file, write a reason and
   approve or reject with the fingerprint. On the Desk: submit it, or Discard it with a comment.
4. A larger amount on a given allocation: cancel it and amend it with the larger amount; the amendment waits again.

## Checks

- An approved allocation is submitted; a rejected one is kept (cancelled) with "Rejected: {reason}".
- The Activity Log has "leave days approved" or "leave days rejected" with the reason.

## Record

The Activity Log lines and the allocation's comment. Nothing else to write.

## When it goes wrong

- **"Leave days cannot be given on the phone until the company system is updated"**: migrate has not run; ask the admin.
- **Only one HR Manager:** nobody can approve above the limit. The owner names a second one or raises the limit.
- **The Administrator account is exempt** (installs, migrations, the scheduler): never share it with people who do HR work.
