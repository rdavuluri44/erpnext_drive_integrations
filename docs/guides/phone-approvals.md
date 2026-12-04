# Approvals on the phone and the kill switch

**Planned, not built** (owner, 4 December 2026). What happens when approval starts elsewhere, and how every other session is ended (P183, with P172).

## 1. What it is for, and who uses it

Approvers and every app user; the admin allows tablets.

## 2. Setting it up from scratch

1. Each approver has the phone app with its key (P82).
2. The admin allows tablets case by case (P172).
3. Check on the test site: approve from a computer, and the kill switch.

## 3. The workflow

1. The person presses Approve on a computer: it shows "Sent to your phone".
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

## 5. In the code

Nothing is built yet; calls, refusal codes and doctypes are written here by the pull request that builds them.

## 6. SOPs and related guides

SOP [lost phone](../sop/lost-phone-end-all-sessions.md). Guide [sign-in](sign-in.md).

AI-assisted by Claude Code.
