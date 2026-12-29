# Leave, expense claims and shift requests: who approves, and how

**Built** (owner, 29 December 2026, P118). Made switched off; each site's state stands in the release records.

## 1. What it is for, and who uses it

A person asks for leave (also work from home), a shift, or their expenses back. One approver decides it on the phone. HR helps when nobody is named.

## 2. Setting it up from scratch

SOP [approvals under a workflow](../sop/workflow-approvals.md), "The three routes made for you": make, check, put the people right, switch on one type at a
time. Nothing is ticked by hand. There are no settings: `switch_on` prints numbers and changes nothing until it is called with "yes".

## 3. The workflow

1. **Leave and shift requests** wait for their approver as soon as they are saved. An **expense claim** starts as a draft: the person presses "Send for approval".
2. **Who is named:** the person's approver on record, else their department's. A shift request always names one. The person may pick another one from that list.
3. **The approver, and nobody else, gets the alert,** once. They open it on the phone and approve or reject with the fingerprint. "Approve" pressed on a
   computer sends it to the phone, and the computer shows it when it is decided.
4. **Nobody named:** the HR Managers who may open it get it, and any one of them decides. Never for work from home: that needs an approver on record.
5. **Approved:** the document is submitted, and Frappe HR books it as before. An approved expense claim is not paid by that.
6. **Rejected:** it is not submitted, and it stays that way. The person asks anew.
7. **Taking it back:** the person withdraws a waiting request in the app or on the computer. HR may too; the approver may not. What was approved is cancelled as before.

| What happens | Then |
|:--|:--|
| The approver left, or the account is off | An HR Manager names another approver; the alert goes to that one |
| The person changes the request before it is decided | The approver must open it again: the decision is on what they saw |
| The leave has no balance left | Frappe HR refuses the approval and says why; it stays waiting |
| Less is granted than claimed | The approver lowers the sanctioned amounts on the computer, then approves on the phone, which says **Claimed** and **Granted**, in the total and on every line |
| The claim has taxes, or an advance is taken off | The phone also says **Taxes**, **From advance** and **To be paid**. The fingerprint is for the amount to be paid; where an advance covers all of it, for what is taken from the advance |
| Less is granted than the advance on the claim | Frappe HR refuses it. HR or Accounts lowers what is taken from the advance first, or the approver rejects: a claim with an advance can be rejected, nothing is booked |
| A claim was rejected | It shows only **Claimed** |
| An HR Manager wants to decide somebody's request themselves | Another HR Manager enters their name |
| The approver lacks the role of approver | The request is not saved, and it says that an administrator gives the role |
| The approver may not read one of the amounts | Approve is not offered and is refused, on the phone and on a computer; Reject stays. The administrators are alerted |
| Somebody switches the approval steps off in the Workflow page, puts others in their place or deletes them | The administrators are alerted, at once or within the hour. Until then Frappe HR's own way holds |
| A release brings other approval steps | The update writes them, when nobody changed the old ones by hand; steps changed by hand stay, and the administrators are alerted |
| Somebody changes the approval steps in the Workflow page | Nothing of that type is decided until they are right again, and the administrators are alerted |
| A claim was open before the route was switched on | It is a draft now. Its person gets a line in the Inbox: press "Send for approval" |
| An amount changes after the approver read it | The decision is refused and the claim is shown again |
| Nothing at all is to be granted | The approver rejects; a claim with 0 granted cannot be approved |

## 4. The rules (logic)

| Rule | Decided |
|:--|:--|
| The approver is the one named in the document. The route holds no rule about who that is; the page "Who decides what" will fill in the name later (P407) | owner, 29 December 2026 |
| Nobody approves their own request: not the employee it is for, and not who made it | owner, 1 December 2026 |
| Work from home: only the approver on record, never HR | owner, 17 December 2026 (#391) |
| The approver decides and changes nothing else of what was asked. On a claim they may grant less | owner, 29 December 2026 |
| Whoever approves a claim reads what was claimed and granted, the taxes and the advance if there are any, and signs for the amount to be paid: that is what is booked as owed | 29 December 2026; replaces, the same day, signing for the granted amount |
| What a person is not shown they cannot sign for: every type with an amount | 29 December 2026 |
| The approver changes no tax, no advance, no account, no cost centre | 29 December 2026 |
| An HR Manager does not enter their own name as approver on somebody else's request; another HR Manager does. Where nobody is named, the HR Managers decide as before | 29 December 2026 |
| Nobody empties the approver of a sent request: another name is entered | 29 December 2026 |
| Where nobody is named, an HR Manager who could decide a request changes nothing of what was asked either | 29 December 2026 |
| What is approved is what was stored and shown: amounts worked out anew by the approval itself are refused | 29 December 2026 |
| A route that somebody changed decides nothing | 29 December 2026 |
| Once sent, only an HR Manager changes the approver; for the HR Manager's own request, another HR Manager | owner, 29 December 2026 |
| A claim marked "Is Paid" is not approved: approving never pays | owner, 29 December 2026 |
| Rejected stays unsubmitted | P238 |
| The same rules hold on a computer, on the phone, from a list, through the API and in an import | owner, 29 December 2026 |

**What the route does not close.** It decides who approves a request, not who may work in the system:

- HR can edit employee records and the departments' lists of approvers, and so who is named on the next request.
- The user Administrator is exempt from Frappe's own checks. It is for the operator on the server, not for daily work.
- HR can reach the same result with other documents, as before: a Shift Assignment, an attendance record, a leave allocation, or, with Accounts' rights, a
  journal entry. Those are in their own version history.

## 5. In the code

- The three routes in one file: `custom_hr/approval_route_rules.py` (pure). Commands and checks: `custom_hr/approval_routes.py` (`make`, `check`, `switch_on`,
  `switch_off`; every save through `fill`, `hold`, `after_save`). Hooks: `custom_hr/approval_route_hooks.py`. While a route is off they do nothing.
- States: Waiting for approval, Approved, Rejected, Cancelled; for a claim also Draft. The field is Frappe's `workflow_state`; Frappe HR's own field follows it.
- **The approver's right** to this one document (read, write, submit) comes with a share while it waits. After the decision it is reading only; when another
  approver is named it is taken away.
- The phone uses its existing pages and calls (`approval`, `approval_decide`), with the version it showed and the signature (P217).
- Frappe HR's own mail and bell message to the approver stay out while the route is on: ours is the one alert.

| Refusal | Said when |
|:--|:--|
| `only_the_decision` | the approver changed something of what was asked |
| `approver_fixed` | somebody else than an HR Manager changed the approver, or the person, of a sent request |
| `own_name` | an HR Manager entered their own name on somebody else's request |
| `approver_emptied` | an HR Manager took the approver out of a sent request |
| `amounts_moved` | the claim's amounts, worked out again at the approval, differ from the stored ones |
| `approver_without_role` | the approver named lacks the role that decides this type |
| `route_changed` | the stored route differs from the one in the file (`differences`) |
| `amount_missing` | the approver is not shown every amount they would sign for |
| `approver_not_offered` | the person named somebody who is not one of their approvers |
| `own_document` | the approver would be the person |
| `claim_is_paid` | the claim is marked "Is Paid" |
| `not_allowed` | not the approver of this document |
| `not_through_workflow` | decided beside the route (Submit, the status field) |

- Tests: `tests/test_approval_routes.py`; on a real site with made-up people `tools/new_site/routes.py` (workflow "New site").
- **The amounts:** `rules.BOTH_AMOUNTS` and `AMOUNTS` (`notifications/rules.py`): `amount` is `grand_total`, the amount to be paid, which the fingerprint question
  shows (`total_advance_amount` when an advance covers all of it); `approval` and `approvals` carry `facts` (Claimed, Granted; Taxes, From advance and To be paid where
  there are any, `amounts_shown`); the setting "More money document types" cannot change it (`fixed_lines`). `approval_document` names them so in the header and on the lines. The decision carries the `version` that was shown, and any change gives another one (`changed`).
- **A changed route:** `route_saved` (on every save of a Workflow) opens and closes the alert `approval-route-changed-<type>`; `_hold_route` refuses.
- **A route that should be on:** `switch_on` keeps a mark for the type (`SHOULD_BE_ON`), `switch_off` removes it. `look` (at every save or deletion of a Workflow, every
  hour, and after a migrate) opens and closes `approval-route-off-<type>`.
- **A later release:** `make` keeps the fingerprint of what it wrote (`WRITTEN`); `bring_up_to_date` (after every migrate) writes the new route over one that still has it, and
  gives a route without one its fingerprint when it is the route of the file. An error there goes to the Error Log and never stops the migrate.
- **Rejecting a claim with an advance:** Frappe HR sets what is granted to 0 and then refuses the advance above it; `OneNotice.validate_total_advance_amount` skips that
  check for a rejected draft.
- **Switching:** `_whole`: all or nothing, the caches are emptied after the commit and after a rollback, and alerts leave only with the commit.
- **Limits:** the computer's form shows both amounts under Frappe HR's own names ("Amount", "Sanctioned Amount"); nothing is decided there. A new department approver needs the role of approver (`check` counts who lacks it).
  Several requests approved at once in a list go one by one, as before.

## 6. SOPs and related guides

SOPs [approvals under a workflow](../sop/workflow-approvals.md), [work from home](../sop/work-from-home.md). Guides [approvals on the phone](phone-approvals.md),
[HR's requests for other people](hr-requests.md).

AI-assisted by Claude Code.
