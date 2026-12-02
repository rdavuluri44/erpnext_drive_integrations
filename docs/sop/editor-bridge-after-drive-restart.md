# The office editor after a Drive restart

**Status:** in use (automatic, with a manual check) · **Owner of this SOP:** operator · **Last reviewed:**
1 December 2026 (P162)

## Purpose

Drive learns which editors exist only when its editor bridge starts. Restarting Drive alone empties that list without
any error, and office files then only download. On 25 November 2026 editing was down for about six and a half hours
this way. Since P80 the restart and a five-minute check fix it by themselves; this SOP says what a person checks and
does when they don't.

## Who

- **Operator:** restarts Drive and checks the editor afterwards; acts on the alert.
- **Admin:** reads the alert and calls the operator.

## When

- After every Drive recreate, restart or upgrade (releases, reboots, the nightly backup's restart).
- When the admin inbox or the journal shows the editor check failed or repaired the bridge.

## Steps

1. Restart Drive only through the repository's scripts. Every script that recreates, restarts or starts Drive runs
   `host_check.py editor-restart` afterwards: it waits until Drive is healthy, restarts the bridge and confirms the
   editor is registered. Do not restart Drive by hand with Docker alone.
2. After the restart, open one spreadsheet from Drive in the browser: it must open in the editor, not download.
3. If it downloads: run `host_check.py editor-restart` yourself and try again.
4. The five-minute check also repairs this by itself (at most once every 30 minutes) and records every repair as a
   failed run. A repair means something restarted Drive the wrong way: find what, and fix the script.

## Checks

- An office file opens in the editor.
- The journal of the check shows no failed run since the restart.

## Record

A repair or a manual restart of the bridge is a live change: one event receipt ([event receipts](event-receipts.md)).

## When it goes wrong

- **The bridge restarts but the editor stays missing:** check that Drive is healthy and that the editor container
  runs; follow [planned reboot](planned-reboot.md) for the order of restarts.
- **Never fix it by editing Drive's app list by hand**: the next restart loses it.

## Decisions behind this SOP

- 25 November 2026 (P80): every Drive restart is followed by the shared editor step; the nightly backup starts its
  containers in order; a signed-in check every five minutes repairs and reports.
- 30 November 2026 (P126): the registration workarounds stay through the move to oCIS 9.0.

## Private companion

The check's own Drive account and where its token lives are in the private operations repository.
