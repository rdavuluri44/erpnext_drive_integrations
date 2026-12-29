# Approvals on the phone and the kill switch

**Built** (owner, 4 and 5 December 2026; the state on each site stands in the release records). What happens when approval starts elsewhere, and how every other session is ended (P183, with P172).

## 1. What it is for, and who uses it

Approvers and every app user; the admin allows tablets.

## 2. Setting it up from scratch

1. Each approver has the phone app with its key (P82).
2. The admin allows tablets case by case (P172).
3. Check on the test site: approve from a computer, and the kill switch.

## 3. The workflow

1. The person presses Approve on a computer: it shows "Sent to your phone". For a business document this is said only when it has an approval route
   and a step this person may take now (owner, 29 December 2026); otherwise "Approve this on your phone. It cannot be done on this device."; for a type without any route
   "This needs approval steps, and there are none yet. Ask an administrator."
2. A push opens exactly that item (or the selected list); fingerprint; the computer updates.
3. Kill switch: More, "End all other sessions", confirm. Every other session ends, pending requests are cancelled,
   tablets are blocked until the admin allows them, the phone stays signed in, the admin is alerted.

Exceptions: no signal: the approval waits and the kill switch says "Not done yet"; a lost phone: SOP.

## 4. The rules (logic)

| Rule | Decided |
|:--|:--|
| Verify, approve and pay only on the phone | P172, owner, 2 December; restated 4 December |
| A computer's approve pushes the item to the phone | owner, 4 December |
| No computer approvals for administrators | owner "i agree" |
| Kill switch ends all other sessions; tablet blocked until the admin allows | owner |
| It also ends what those sessions opened (Drive, mail, chat); the phone keeps its own (`custom_hr/kill_switch.py`, `portal/phone_signout.py` `end_others`) | owner, 27 December 2026 |

## 5. In the code

- `custom_hr/phone_requests.py`: `offer` (asked by `presence.require_phone` just before a computer is refused), `pending` (the phone's list), `status`, `resend`, `cancel`; `done` closes a request when the decision passes on the phone; `closed` closes every request for a document whose route moved on, whoever decided it, so the computer stops waiting (all types with a route).
- Record: `Phone Approval Request`, one waiting for each person and document. It ends after `phone_request_keep_hours`.
- Refusals: `sent_to_phone` (not done here, it waits on the phone), `phone_only`, `no_request`, `too_soon`.
- The Desk's panel: `public/custom_hr/phone-request-20261205.js`. The kill switch: `custom_hr/kill_switch.py`.
- **Limit:** the phone app must have a page for that kind of document. For Vendor Onboarding and KYC Amendment none was found (read on 29 December 2026).
- Decisions: `docs/decisions.md`, "Approve pressed on a computer goes to the person's phone (P183, second part)" and the parts after it.

## 6. SOPs and related guides

SOP [lost phone](../sop/lost-phone-end-all-sessions.md). Guides [sign-in](sign-in.md), [leave, expense claims and shift requests](approval-routes.md).

AI-assisted by Claude Code.
