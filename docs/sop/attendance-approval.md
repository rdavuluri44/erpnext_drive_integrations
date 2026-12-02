# Approve field attendance

**Status:** in use · **Owner of this SOP:** HR · **Last reviewed:** 30 November 2026

## Purpose

Official HR attendance (and so pay) is created only when a site's approver accepts an attendance entry. The system
checks the place, the time and who may approve, but only a person can judge whether the photograph shows the named
worker at the site. Approving without looking turns every other check into paperwork.

## Who

- **Project manager** (approver of the site): approves or rejects; returns only where the site allows it.
- **Supervisor or engineer:** corrects returned entries (only at sites that send entries back).
- **Admin:** sets the two site settings below, as the owner decides for each site.
- **HR:** follows up on patterns (repeated returns, offline captures).

Nobody approves their own attendance or their own submission; the system refuses it, and another approver of the
site must do it.

## When

Every working day, for each site: after the shift's check-ins, and again before the day's attendance is needed for
reports. Entries from earlier shifts stay in the list until decided.

## Steps

1. Open the field team page and choose **Approvals**, then the site.
2. For each entry, open **Review evidence** and check:
   - the **photograph** shows the named worker, live at the site (not a picture of a picture, not another person);
   - the **shift date and shift** are right;
   - the **work allocation** (operating with which machine, or standby) is right for machine workers;
   - an entry marked **Captured offline** carries the phone's clock, not the server's: look at it more carefully,
     and compare the time with what you know of the day;
   - an entry recorded by an engineer shows **Verified by** and the method.
3. If it is right, **Approve**. This creates the HR attendance.
4. If it is wrong, write the reason in **Review remarks** and choose **Reject**. **A rejection is final** (owner,
   30 November 2026): no HR attendance is made, the entry cannot be recorded or corrected again, and the person who
   recorded it is told that the day is not counted. Reject only when you are sure; when you are unsure, ask the
   supervisor first and decide afterwards. Do not approve "to fix later".
   - **Return for correction** appears only at a site where the admin ticked **"Approvers may send attendance back
     to correct"** (off by default). There, for something the supervisor can put right, write what to correct and
     choose Return; the supervisor is told and corrects it.
   - An entry marked **"Second face registration not yet confirmed"** was recorded while a new face registration of
     the worker waited for confirmation: check the photograph against the worker with extra care.
   - **Worker chosen by** shows how the supervisor chose the worker: matched by the face check, picked from the
     workers it offered, or by hand; with the face score. Look more carefully at "by hand" and low scores.
5. Use **Approve selected** only for entries whose evidence you have opened. Bulk approval is for speed, not for
   skipping the look.
6. **Self check-ins** by staff with the app appear in the same list; check them the same way.
   - At a site where the admin ticked **"Own check-in without a selfie"**, an own check-in has no photograph: check
     the place and the time instead, and whether the person was expected at the site.
   - An entry marked **"Checked in without a location"** came from a phone that had no location at all (for
     example deep in a tunnel). It never approves itself. Approve it only when you know the person was at the site
     (you saw them, the supervisor confirms, the work log shows it); otherwise return it and ask them to correct it
     with a place from the site's edge.
   - A **returned** own check-in comes back corrected on the same entry, with a word from the person on what was
     corrected; the earlier place and your remark are in its comments.
   - A note **"Check-in refused: the phone reported a made-up location"** means someone tried to check in with a
     faked place. Nothing was recorded. Talk to the person; tell the admin if it happens again.
   - A note **"Team attendance refused: the phone of ... reported a made-up location"** (P136) means a supervisor or
     engineer tried to mark a worker with a faked place. Nothing was recorded for that worker. Talk to the person
     whose phone it was, check that the worker was really there, and tell the admin if it happens again.
7. When face attendance is in use (P95): first clear the **Face queue** tab. There, pick the worker in each
   photograph the system could not settle, or reject it with a reason; recorded captures then appear in Approvals.
   A rejected capture keeps its photograph for 30 days, then only the record and your reason remain.

## Checks

- No entry of the day is left waiting without a reason.
- Every rejected entry has a reason; every returned entry has a reason the supervisor can act on.
- Engineer's check: only at a site where the admin ticked **"Engineer checks attendance before the project
  manager"** (off by default) does a sent entry wait for the engineer (Pending Verification) first.

## Record

The system records who approved, rejected or returned each entry, when, and the remarks, and links the HR attendance to its
evidence. Nothing else needs to be written down.

## When it goes wrong

- **An entry was rejected by mistake:** it cannot be reopened in the app. Tell HR; how a mistaken rejection is
  put right is not agreed yet (inventory C6, P24).
- **An approved entry turns out to be wrong:** do not delete or edit the HR attendance directly. Tell HR; the
  correction and cancellation rules are not agreed yet (inventory C6, P24).
- **You are the only approver and the entry is your own submission:** another approver must be added to the site
  by the admin; do not ask someone to use your account.
- **A site shows no entries although people worked:** ask the supervisor whether captures are still on the phone
  (offline) and have them open the app with a connection.
- **The same worker is photographed by two supervisors:** the second capture is refused by the system; settle with
  the supervisors who records the worker (worker assignments, inventory C2).

## Private companion

Site names, who approves where, and HR's contact are in the private operations repository.
