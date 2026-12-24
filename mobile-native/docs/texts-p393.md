# Screen texts of PR #393 (P286, b120, Samsung findings)

**Status:** agreed as written (owner, 16 December 2026): the "Open This phone" button on My attendance and the "as
last read" numbers on the bar's Inbox and Tasks; the rest is unchanged wording.

Every text on screen that this PR adds, changes, or shows in a new place, as agreed by the owner. The wording is as
it is in the code at the time of writing; nothing here changes it. Source: `git diff 61897b01..HEAD -- mobile-native`.

## My attendance, phone without the person's sign-in key ("Open This phone": agreed, owner, 16 December 2026)

The screen now says it as soon as it opens (before, only after a tap). The place is not read or shown, and no signed
check-in or check-out button is offered, with or without signal.

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| Opening My attendance, no check-in today, phone has no sign-in key | Red notice (icon + words): "This phone does not hold your sign-in key, so it cannot check you in. Nothing was kept. Sign out, then choose "I had the app before", or ask your admin." | **Open This phone** (outlined) goes to More, This phone (its key row and Sign out). Not shown where This phone is not in the person's More list. |
| Opening My attendance, checked in today and check-out is next, no sign-in key | Red notice: "This phone does not hold your sign-in key, so it cannot check you out. Nothing was kept. Sign out, then choose "I had the app before", or ask your admin." | **Open This phone**, as above |
| An earlier tap was refused for another reason, and the phone has no key | That other refusal stays above, unchanged; then the no-key notice above | **Open This phone** |
| The key is made again under This phone, back on My attendance | The no-key words go; the usual screen (place, check-in or check-out button) comes back | The usual buttons |
| Tapping check-in or check-out on a phone without the key (the tap's own check) | Unchanged: the same two texts as above, not said twice | Unchanged |

## Bottom bar numbers without a connection ("as last read": agreed, owner, 16 December 2026)

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| No connection; Inbox or Tasks had a number from the last live read | The same number stays on the bar, drawn outlined in muted figures (not filled). Visible text: the number only ("3", or "99+") | None (the bar items as before) |
| Same, read aloud (accessibility) | "Inbox: 3, as last read" / "Tasks: 3, as last read" | None |
| Live again (a live read) | Filled badge as before; read aloud "Inbox: 3" / "Tasks: 3" | None |
| Past the offline hours (`offline_lock_hours`) | The kept numbers go from the bar (no badge), checked every 30 s | None |

## Inbox, without a connection

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| Inbox shown from the kept copy, or its list as last read | No longer shown here (the "No connection" line on top already says it): "Which approvals were sent from your computer could not be read. Each one still waits here." The text is unchanged and still shows with a connection | None |

## This phone, Background running (and Alerts, When the app is closed)

The texts are unchanged; the battery setting is now read again each time the note opens or comes back to the front
(before: only at the app's start), so the right line shows after the person changes it.

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| Background running, intro | "Some phones stop a closed app to save battery. Then alerts come late, and unsent work waits until you open the app. Set these on this phone:" | |
| When the app is closed (Alerts), intro | "Some phones stop a closed app to save battery, and its alerts then come late or not at all. Set these on this phone:" | |
| Samsung steps | "1. Settings, Apps, this app, Battery: choose Unrestricted." / "2. Settings, Battery (or Battery and device care), Background usage limits: this app must not be in "Sleeping apps" or "Deep sleeping apps". Remove it there if it is." | |
| Battery optimisation off | Green notice: "Battery: Android's battery optimisation is off for this app." | **Open this app's settings** |
| Battery optimisation on | Amber notice: "Battery: Android's battery optimisation is on for this app. It may hold back alerts while the app is closed." | **Open this app's settings** |
| The phone opened no settings page | "This phone did not open a settings page. Open Settings, then Apps, then this app, by hand." | |

## Not on screen

- Firebase: the automatic start is removed in the manifest (it only logged "Default FirebaseApp failed to initialize");
  no text on screen.
