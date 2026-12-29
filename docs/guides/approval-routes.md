# Leave, expense claims and shift requests: who approves, and how

**Built** (owner, 29 December 2026, P118). Made switched off; each site's state stands in the release records.

## 1. What it is for, and who uses it

A person asks for leave (also work from home), a shift, or their expenses back. One approver decides it on the phone. HR helps when nobody is named.

## 2. Setting it up from scratch

SOP [approvals under a workflow](../sop/workflow-approvals.md), "The three routes made for you": make, check, put the people right, switch on one type at a
time. Nothing is ticked by hand. There are no settings.

## 3. The workflow

1. **Leave and shift requests** wait for their approver as soon as they are saved. An **expense claim** starts as a draft: the person presses "Send for approval".
2. **Who is named:** the person's approver on record, else their department's. A shift request always names one. The person may pick another one from that list.
3. **The approver, and nobody else, gets the alert,** once. They open it on the phone and approve or reject with the fingerprint. "Approve" pressed on a
   computer sends it to the phone, and the computer shows it when it is decided.
4. **Nobody named:** the HR Managers get it, and any one of them decides. Never for work from home: that needs an approver on record.
5. **Approved:** the document is submitted, and Frappe HR books it as before. An approved expense claim is not paid by that.
6. **Rejected:** it is not submitted. The person may take it back to a draft (a claim), change it and send it again, or ask anew.
7. **Taking it back:** the person withdraws a waiting request in the app or on the computer. HR may too; the approver may not. What was approved is cancelled as before.

| What happens | Then |
|:--|:--|
| The approver left, or the account is off | An HR Manager names another approver; the alert goes to that one |
| The person changes the request before it is decided | The approver must open it again: the decision is on what they saw |
| The leave has no balance left | Frappe HR refuses the approval and says why; it stays waiting |
| Less is granted than claimed | The approver lowers the sanctioned amounts on the computer, then approves on the phone, which says **Claimed** and **Granted**, in the total and on every line. The fingerprint is for the granted amount |
| An amount changes after the approver read it | The decision is refused and the claim is shown again |
| Nothing at all is to be granted | The approver rejects; a claim with 0 granted cannot be approved |

## 4. The rules (logic)

| Rule | Decided |
|:--|:--|
| The approver is the one named in the document. The route holds no rule about who that is; the page "Who decides what" will fill in the name later (P407) | owner, 29 December 2026 |
| Nobody approves their own request: not the employee it is for, and not who made it | owner, 1 December 2026 |
| Work from home: only the approver on record, never HR | owner, 17 December 2026 (#391) |
| The approver decides and changes nothing else of what was asked. On a claim they may grant less | owner, 29 December 2026 |
| Whoever approves a claim reads both amounts, and signs for the granted one | 29 December 2026 |
| Once sent, only an HR Manager changes the approver; for the HR Manager's own request, another HR Manager | owner, 29 December 2026 |
| A claim marked "Is Paid" is not approved: approving never pays | owner, 29 December 2026 |
| Rejected stays unsubmitted | P238 |
| The same rules hold on a computer, on the phone, from a list, through the API and in an import | owner, 29 December 2026 |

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
| `approver_not_offered` | the person named somebody who is not one of their approvers |
| `own_document` | the approver would be the person |
| `claim_is_paid` | the claim is marked "Is Paid" |
| `not_allowed` | not the approver of this document |
| `not_through_workflow` | decided beside the route (Submit, the status field) |

- Tests: `tests/test_approval_routes.py`; on a real site with made-up people `tools/new_site/routes.py` (workflow "New site").
- **Both amounts:** `rules.BOTH_AMOUNTS` and `AMOUNTS` (`notifications/rules.py`): `amount` is the granted total; `approval` and `approvals` carry `facts` (Claimed,
  Granted); `approval_document` names both so in the header and on the lines. The decision carries the `version` that was shown, and any change gives another one (`changed`).
- **Limits:** the computer's form shows both amounts under Frappe HR's own names ("Amount", "Sanctioned Amount"); nothing is decided there. A new department approver needs the role of approver (`check` counts who lacks it).
  Several requests approved at once in a list go one by one, as before.

## 6. SOPs and related guides

SOPs [approvals under a workflow](../sop/workflow-approvals.md), [work from home](../sop/work-from-home.md). Guides [approvals on the phone](phone-approvals.md),
[HR's requests for other people](hr-requests.md).

AI-assisted by Claude Code.
