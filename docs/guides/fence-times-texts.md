# Site entry and exit times: every text, for the owner to agree

**Status:** proposed (P288, 17 December 2026); not yet agreed by the owner · **Last reviewed:** 17 December 2026

Every sentence a person sees for [site entry and exit times](fence-times.md), as it is in the code (`core/FenceTimes.kt`,
`app/.../fence/FenceScreens.kt`, the HR page). `{...}` is filled in at the time from the server's settings.

## 1. This phone (More → This phone)

| Situation | Exact text | Mark | Choices (buttons) |
|:--|:--|:--|:--|
| Title of the row | Site entry and exit times | | |
| On | Your phone notes only when it enters or leaves your own site, during your shift. Used only if you forget to check in. | ✓ On | none |
| Location not allowed all the time | Off: location is not allowed all the time on this phone, so nothing is noted. | ! Off | Allow all the time · Open the phone's settings |
| The phone cannot keep them safely | Off: this phone cannot keep them safely for sending, so nothing is noted. | ! Off | none |
| No Google Play services | Off: this phone has no Google Play services, so nothing is noted. | Off | none |
| Shown under "not allowed" (the page before Android's question) | If you forget to check in, your approver can see when your phone entered and left your site that day. | | |
| | What is noted: only the time your phone enters or leaves your own site, during your shift and {margin} minutes before and after it. | | |
| | What is never noted: your route, where you go outside the site, or anything outside your shift. | | |
| | Your approver sees the times only for a day you claim. They are kept for {keep days} days, then deleted. | | |
| | For this, Android needs location "Allow all the time" for this app. Without it nothing is noted, and you can still check in as before. | | |

The row is drawn only for a person it applies to (the switch on, own check-in sites with a circle and a shift).

## 2. HR → My attendance

| Situation | Exact text | Choices |
|:--|:--|:--|
| The row (switch on, connected) | I was at the site but missed my check-in · Send a reason. Your approver sees your site entry and exit times for that day and decides. | opens the page |
| Page title | Missed check-in | Back |
| Page lines | I was at the site but missed my check-in. · Your approver sees when your phone entered and left your site on that day, and decides. | |
| Each day | {date} · Tap to choose / Chosen | choose |
| No day to claim | You have a check-in on each of the last days, so there is nothing to claim here. | |
| The reason box | Why you missed the check-in | Send |
| Reason too short | Write why you missed the check-in (at least 5 letters). | |
| Reason too long | The reason is too long (at most 1,000 letters). | |
| Sent | Sent. Your approver decides. | Back to HR |
| Times of that day | Your phone noted on that day: · Entered {site} at {time}. · Left {site} at {time}. | |
| No times that day | Your phone noted no entry or exit at your site on that day. | |

## 3. Refusals of the claim (server code → the phone's sentence)

| Code | Sentence |
|:--|:--|
| `checked_in_that_day` | You checked in on that day. Ask your approver to correct it instead. |
| `duplicate` | A request for that day already exists. |
| `day_too_old` | That day is too long ago to claim here. Ask HR. |
| `day_invalid` | Choose the day you missed the check-in. |
| `fence_times_off` | The company has switched this off. |
| `reason_needed` | Write why you missed the check-in (at least 5 letters). |
| `reason_too_long` | The reason is too long (at most 1,000 letters). |
| `not_allowed` | Only people who check themselves in can claim a missed check-in here. |
| any other | the server's sentence |

## 4. The agreement (version 6, proposed)

The paragraph is in the [face and attendance agreement](../sop/face-attendance-agreement.md), "Proposed for version 6".
In one plain line: these entry and exit times are recorded only to support a missed-attendance claim, and kept 45 days.
