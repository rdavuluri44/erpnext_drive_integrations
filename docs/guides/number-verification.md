# Checking a mobile number

**Planned, not built** (owner, 4 December 2026). Reverse SMS to a company SIM for staff and vendors, and vendor onboarding from a QR (P184).

## 1. What it is for, and who uses it

Joiners, vendors, project managers, the purchase team and the admin.

## 2. Setting it up from scratch

1. Put the spare company SIM in the receiving device; set monitoring and the silence alert.
2. Set the code life (10 minutes) and tries (5).
3. Put the public vendor QR on the website; test on Android and iPhone.

## 3. The workflow

1. "Verify my number" opens the person's SMS app with our number and code; they press Send.
2. The server matches code and sender: "Number verified".
3. Vendors: public QR leads to a number check and a short request that purchase must accept; a personal link leads to
   the full onboarding form.

Exceptions: staff: an in-person or video call check; vendors: Telegram sharing (P178), or a recorded call.

## 4. The rules (logic)

| Rule | Decided |
|:--|:--|
| Reverse SMS to the spare company SIM | owner, 4 December |
| Staff fallback is an in-person call, not Telegram | agent proposal, owner "go" |
| No vendor record from the public QR until accepted | agent proposal, owner "go" |
| It proves control of the number only | agent |
| A message the receiver phone hands over late still counts for `number_check_late_hours` (owner only, default 24, from 1 to 72); the receiver phone keeps a waiting message as long (P310) | owner and MD, 20 December 2026 |
| The phone app declares no SMS permission, because Play Protect then blocks its install from the download page. This version cannot receive number checks: a receiver phone says so and does not check in. A way without the permission is being looked at | owner, 23 December 2026 (#225, comment 7988372028) |

## 5. In the code

Nothing is built yet; calls, refusal codes and doctypes are written here by the pull request that builds them. The existing `onboarding` module holds the vendor forms and single-use links.

Open: the receiving device and software, telecom rules (P184).

## 6. SOPs and related guides

SOP [number check and SMS receiver](../sop/number-check-and-sms-receiver.md). Guides [inviting and onboarding](invite-and-onboard.md), [sign-in](sign-in.md).

AI-assisted by Claude Code.
