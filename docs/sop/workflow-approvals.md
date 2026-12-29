# Set up and decide approvals under an ERPNext workflow

**Status:** designed, applies when P118 is released · **Owner of this SOP:** admin · **Last reviewed:** 1 December 2026

## Purpose

Payments, purchases, leave, expense claims, stock entries and other business documents are approved through
ERPNext workflows, on the Desk and in the phone app. The system enforces the owner's rule that **nobody approves
their own request** (owner, 1 December 2026), and that a document under a workflow is **submitted or cancelled only
through it**. To tell "sending for approval" apart from "deciding", it relies on two marks the admin sets on each
workflow. A workflow set up without them stops its own people from sending their requests; one with a wrong mark
would let them approve their own.

## Who

- **Admin (System Manager):** sets up and changes workflows, and ticks the two marks.
- **The person a document belongs to** (who made it, or an earlier amended version of it; the employee a leave
  application or expense claim is for; the employee a payment goes to): sends it for approval, withdraws it, cancels
  it, or takes it back to the first state. Never decides it.
- **Approvers** (the roles the workflow names): decide, on the Desk or in the phone app.

## When

- Every time a workflow is made or changed (a new state, a new transition, a new role).
- After a release that installs P118 for the first time: check the marks the migrate set (step 3).

## What the admin checks and does

1. **Each transition that only sends the document for approval** (for example Draft to Pending, done by the role
   that edits the draft): tick **Sends for approval** on the transition. Without it, the document's own person is
   refused ("You cannot approve your own document") when they send it.
2. **Each transition that only takes the request back** (for example Pending to Withdrawn, done by the person who
   asked): tick **Withdraws the request**. A move back into the first state and a move into a cancelled state
   (document status 2) need no mark; they are never decisions.
3. **Never tick either mark on a transition that decides** (approve, reject, check, pay): that would let a person
   approve their own request. After the first P118 migrate, read the transitions it ticked (the migrate's log lists
   them: those out of a Draft first state, allowed to the role that edits it, into another draft state) and untick
   any that decides.
4. **A workflow that starts in its waiting state** (for example Pending to Approved, no Draft): nothing to tick; its
   own person can never move it, which is right.
5. **Submit and cancel go through the workflow.** A person cannot submit a document under an active workflow
   beside it (the Submit button, the API, a bulk submit, a new document saved already submitted) when the workflow
   has a submitted state: give every submitting step a transition into that state. Cancelling is refused the same
   way only when the workflow has a transition into a cancelled state; a workflow without one keeps the plain
   Cancel. The documents the system makes inside a person's request (a gain or loss journal, payroll, attendance from
   a leave request) are not affected.
   The system refuses a wrong mark when the workflow is saved: "Sends for approval" only on a step out of the first
   state into a draft state where someone else (another role) decides next, "Withdraws the request" never on a step
   into a submitted state. Every change to a workflow is in its version history: read it when a mark looks wrong.
6. **Frappe HR's "prevent self approval"** settings for leave and expense claims (HR Settings) stay ticked. The system
   ticks them at every migrate and refuses unticking them.
7. **The Bank Reconciliation Tool makes drafts** (owner, 1 December 2026). When an accountant creates a Journal
   Entry, a Payment Entry or an internal transfer from a bank transaction (one at a time or in bulk), and that kind of
   entry has an approval (an active workflow with a submitted state), the entry is made as a **draft**, not
   submitted. The accountant sees "The entry was made as a draft and waits for its approval. Match the bank
   transaction once it is approved." The entry then goes through its approval like any other. **After it is
   approved, the accountant matches the bank transaction with it** in the Bank Reconciliation Tool. Entries of a kind
   without an approval are made and matched at once, as before. The same holds for ERPNext's other buttons that make
   a document and submit it straight away: a payment request, a raw material request from a sales order, a stock
   entry made from an item, a subcontracting order, an asset transfer, a project budget and a proforma invoice. The
   person sees "It was made as a draft and waits for its approval." with a link to the draft. Also: **splitting a
   batch** makes the new batch at once, but its Repack stock entry is a draft until approved; a **Production Plan's
   "Make Material Request"** and a **Job Card's stock entry for a semi-finished item** save what they make as drafts
   ("What it makes was saved as a draft and waits for its approval."), even when "Submit" was ticked; a
   **Subcontracting Order** created from a Purchase Order with "Submit" asked is saved as a draft. A document that
   ERPNext makes inside another one's submission (for example an exchange gain or loss entry inside a payment) is not
   held: it is submitted with the document it belongs to.
8. **Data Import cannot submit what needs approval** (owner, 1 December 2026). For a kind of document with an
   approval, the Data Import box **"Submit after import" is refused** when the import is saved or started; the
   person sees '"Submit after import" is off for <document type>: its documents are submitted through their
   approval. Untick it; the imported documents stay drafts.' A **"Document Status" column of 1** is refused the
   same way: each such row fails with "<document type> is submitted through its approval: the import cannot submit
   it. Import it as a draft", and the other rows are imported. The imported documents are drafts and go through
   their approval one by one, or by the workflow's bulk approval.
9. The app decides only the business apps' document types (ERPNext, Frappe HR, India Compliance, India Payroll, the
   payment apps). A workflow on one of our own modules' documents (attendance, face registrations, team assignments,
   tasks) is not decided in the app and does not change their own rules.

10. **Amounts and amending from the phone** (P238). The phone shows the amount of every money document type (payments,
    journal entries, purchases, sales, stock entries, expense claims, employee advances). For a money document type
    of your own (a custom petty cash form, for example), add a line in **Notification Service Settings**, "More money
    document types": `Petty Cash Voucher: total, currency` (the currency field, a link to Currency, may be left out). A line for Expense Claim is refused: its amount is what people sign for. The approver roles
    must be able to read that field (on the web too): a person who cannot read the amount cannot judge it, and the
    phone does not let them decide. A **mistaken decision is put right** by cancelling the document through its
    workflow and then amending it (the phone's "Amend", or the Desk's): the amended copy is a new draft that goes
    through the approval again. Give the **Amend** permission only to the roles that should put mistakes right; list
    in "Amended from the phone" the document types the phone may amend (one per line; `none` turns it off). **Who
    amends** (owner, 14 December 2026): the person who made it, or a colleague in their department (Employee record)
    and in the document's project (the project's Users table; no project: the department alone); never anyone who
    approved or would approve it. Keep each person's department and each project's Users table current, and tick
    **Sends for approval** on every sending step: otherwise the makers' own role counts as an approving one and every
    colleague is refused (`amend_approver`). Keep a **Rejected** state a draft state (document status 0), never a
    submitted one: a move into a submitted state counts as an approval, so the phone refuses it without the amount. Payments
    (Payment Entry, Payment Order, Payroll Entry, Salary Slip, Journal Entry, Payment Request) cannot be listed: payments are amended on the Desk only for now (owner, 16 December 2026).

## The three routes made for you: leave, expense claims, shift requests (P118)

Who: the operator, on the server, with the admin. What they do is in the guide [approval routes](../guides/approval-routes.md). Each command is
`bench --site <site> execute erpnext_drive_integrations.custom_hr.approval_routes.<command>`.

1. **`make`**: makes the three routes, switched off. Run it again at any time: "there already", "LEFT ALONE, somebody changed it" with the
   difference, "brought up to date" (a newer release, and nobody changed the old route; an update does this by itself), or "NOT MADE, another route is on" with its name. It changes no
   route that somebody changed.
2. **`check`**: numbers only. Put right before switching on:
   - people without an approver: set the approver in the Employee record or the Department (without one, an HR Manager decides; work from home cannot be asked);
   - approvers without the role: give the role the line names in the User record (Leave Approver, Expense Approver; for shift requests Employee). Without it a
     request that names them is not saved;
   - approvers without a phone key, or whose account is off: they cannot decide; onboard them or name another approver;
   - HR Managers who see only some employees: a User Permission on Employee holds them to those, so they get and decide nothing
     of the others; take it off where HR should help (Employee, "Create User Permission");
   - "to put right": older documents whose state will be set when the route is switched on.
3. **`switch_on --args '["Leave Application"]'`** prints the same numbers and stops. **`switch_on --args '["Leave Application", "yes"]'`** switches on, puts the
   older documents right and alerts the approvers of what already waits (then "Expense Claim", "Shift Request", one at a time). Open claims from before are drafts
   then: their people are told in the Inbox to press "Send for approval". If one document breaks it, the command names it, everything goes back and nobody is alerted.
4. Try one of each: ask, approve on the phone, look at the computer.
5. **The way back: `switch_off --args '["Leave Application"]'`.** The documents stay as they are; Frappe HR's own way holds again, and the approver has
   Frappe HR's own share of each open document, so a shift approver can submit it.

**The alert "The approval steps of ... were changed":** somebody changed the route in the Workflow page, and nothing of that type is decided until it is right. Run `make`: it
prints the difference. Change it back in the Workflow page; or `switch_off`, delete the Workflow, `make`, `switch_on`. The alert closes by itself. Find out in the
Workflow's version history who changed it, and why.

**The alert "The approval steps of ... are off":** they were switched on with the command, and then the workflow was switched off, replaced or deleted in the Workflow page.
Find out who did it, and why. To have them again: switch the other workflow off, `make`, `switch_on`. To leave them off: `switch_off`. The alert closes by itself.

**"The amounts of this claim are out of date":** open the claim on a computer and save it once, then approve it.

**What HR still can do.** The route decides who approves a request. HR can still edit employee records and the departments' lists of approvers, and can reach the same
result with other documents (a Shift Assignment, attendance, a journal entry with Accounts' rights). Administrator skips the checks: Frappe exempts it. Use it on the server only.

**The alert "An approver cannot see every amount of ...":** a field of the document is on a permission level their role may not read. Let the role read that level (Role
Permissions Manager), or name another approver. Then close the alert.

**An approver left:** an HR Manager opens the waiting request and names another approver, never themselves: another HR Manager enters that name. The field is not emptied; it always gets another name. **A claim marked "Is Paid":** the tick comes off first, by
somebody who may write the claim (the person after taking it back, HR, or Accounts where the site gives them that right); the payment is made separately.

## What is recorded, and where

- The workflow and its marks are in ERPNext (Workflow, Workflow Transition); changes are in the document's version
  history. Each decision is in the document's timeline (the workflow's comment, with who acted).
- An amendment from the phone is in the Activity Log (who, which document, the new draft, the reason) and as a
  comment on the new draft (P238).
- Refusals are not recorded as documents: the person sees the sentence. A pattern of refusals is a sign of a missing
  or wrong mark: check the workflow.

## When it goes wrong

- **"You cannot approve your own document" when sending:** the sending transition lacks **Sends for approval**. Tick
  it (step 1), after checking that it does not decide anything.
- **"Submit or cancel this document through its approval":** someone submitted or cancelled beside the workflow.
  Use the workflow's action. If the workflow has no action for it, add the transition (step 5).
- **A workflow cannot be saved, with a sentence about a mark:** the mark is on a step that decides. Remove it, or
  put it on the sending or withdrawing step instead.
- **A bank transaction stays unmatched:** its entry was made as a draft for approval (step 7). Approve it through
  its workflow, then match the transaction in the Bank Reconciliation Tool.
- **Another program is refused with "Use the button in the Desk"** when it asks a Production Plan to make material
  requests, or a Job Card to make its stock entry, with "Submit" on through the programming interface (any of its
  routes): do it with the button in the Desk, where what it makes is saved as a draft for its approval.
- **An import with "Submit after import" is refused:** untick the box and import again; approve the drafts
  (step 8).
- **A person approved their own document:** a deciding transition has a mark. Untick it (step 3), tell the owner,
  and have another approver review the document. Record it as an incident.
- **An approver sees "Someone else is deciding this right now. Try again in a minute."** (payments, and any kind set to
  0 hours): their decision was not taken and is not kept. After a minute they look at the document again and decide
  again, on the same page or from the list (P319).
- **An approver sees "Someone else is deciding this right now ... Keep this page open":** they leave the page open; the
  app sends the same decision again by itself. If they close it, nothing was decided: they open it and decide again
  (P319).
- **An approver sees "Approval saved on the phone":** nothing to do. The app sends it by itself while it is open; if
  another approver decided first, it says "Not accepted: <document> was already decided by someone else" (P319).
- **An approver's phone says "1 decision ran out of time":** they open the app where there is signal (without
  signal it cannot check yet). It checks and says "Approval sent." or "This approval could not be sent in time. Please
  approve again."; only after the second do they open the document and decide again. A whole attendance sheet
  is never counted here; the app itself says what became of it: see the next lines (P319, P315).
- **An approver sees "Sent. 1 worker was not changed. Read the sheet again."** (or "2 workers were not changed"): the
  kept sheet went through, but the company system left some entries out (for example one with a warning). They open the
  sheet again and look at what is left (P319, P315). The same for "Attendance sheet sent, but the app cannot tell
  whether every entry was approved" (with a rejection in it: "was decided as you chose"): what the sheet still lists is
  not decided. All done with a rejection in it, it says "Done: 11 approved, 1 rejected." (P315).
- **An approver's phone says "1 decision is waiting to send":** the decision is kept on the phone. Open the app with
  signal; it sends by itself. Past its kind's window it says "Please approve again" (P311, P319).
- **An approver without signal decided a whole attendance sheet:** the app says "No answer yet. This must reach the
  company system within 2 minutes. ..." (`decision_signature_seconds`, 120 by default), not hours. Later it says "Your
  change was not made: ...": nothing was decided; with signal they open the sheet and decide again. When it says "It
  could not be checked whether this was done: ...", they open the sheet and look: who is still listed is not decided
  (P315). A decision on one worker's own page keeps its hours.
- **Someone needs to approve their own request in an emergency:** not possible by design; another approver of the role
  decides. Delegation (P110) is the planned way to name a stand-in.
