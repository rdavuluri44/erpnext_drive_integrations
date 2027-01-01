# The unfinished papers of the day before

**Status:** built (P417), not yet on the test site; who sees the list is not decided · **Owner of this SOP:** administrator · **Last reviewed:** 1 January 2027

The workflow and its rules are in the guide [The day closing of papers](../guides/day-closing.md).

## Purpose

No paper of yesterday stays half done: a leave nobody decided, an invoice or a payment that is still a draft.

## Who

- **The people chosen for a type of paper:** settle it. **Administrator:** chooses them, once the owner has decided who they are.

## When

Every working day, by noon. The list is ready at 9:00, or two hours after the end of a night shift that ends later than 7:00.

## Steps

1. **Once, administrator:** open **Unfinished Paper Type**, open each type and add the roles under **Roles that see them**. While a type says "Nobody sees this list yet.", nobody is told of it.
2. **Every morning:** open **Unfinished Paper** (the notice opens one of them) and choose State **Open**.
3. Open each paper. Finish it and submit it, or delete it when it was a mistake. A leave: its approver approves or rejects it.
4. State **Waiting** is a goods receipt that waits for its inspection. Nothing to do until the goods are inspected.
5. Nothing is ticked off in the list: a paper that is finished or deleted becomes **Settled** within 15 minutes.

## Checks

- By noon no row is Open.
- Once a week: filter the invoices, payments and receipts by **Entered late** and by **Changed late**, and ask where many come from one place.

## Record

The row keeps when the paper was listed and settled. Write nothing else.

## When it goes wrong

- **"... is more than 5 days ago. Use today's date.":** tick "Edit Posting Date and Time", set today, and save. The vendor's own date stays as it is.
- **"Arrival Date is more than 5 days ago. Ask the person who may correct it.":** do not change the arrival to get past it. Ask the person who may correct the gate entry.
- **A paper from before the ERP:** an administrator brings it in with Data Import; a bill also as an opening entry.
- **You see no list:** your role is not chosen, or you may not open those papers. Ask the administrator.
- **No list came at all:** the administrator checks that `day_closing` is yes in Phone App Settings and that the background jobs run.
