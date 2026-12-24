# Approve field attendance

**Status:** in use · **Owner of this SOP:** HR · **Last reviewed:** 21 December 2026

## Purpose

Official HR attendance (and so pay) is created only when a site's approver accepts an attendance entry. The system
checks the place, the time and who may approve, but only a person can judge whether the photograph shows the named
worker at the site. Approving without looking turns every other check into paperwork.

## Who

- **Project manager** (approver of the site): approves or rejects. **Approving attendance is the project
  manager's alone** (owner, 1 December 2026; P159): not the admin, not HR. There is no sending back to correct
  (owner, 1 December 2026).
- **Supervisor or engineer:** corrects an entry returned before 1 December 2026. Nobody returns an entry any more:
  where the engineer's check is on, the engineer verifies it or flags it with a remark for you.
- **Admin:** sets the site settings below, as the owner decides for each site.
- **Project manager, again:** reviews every rejection's attendance exception
  ([attendance exception review](attendance-exception-review.md)); HR records a corrected day.
- **HR Head** (HR Manager), or whom the admin set on the approval screen: confirms or rejects a **project manager's
  own check-in or check-out away from the site** (below); the project manager never confirms their own.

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
     and compare the time with what you know of the day. A capture synced more than a day after it was taken is never
     recorded alone: it reaches you through the face queue (P135);
   - an entry recorded by an engineer shows **Verified by** and the method;
   - an entry **flagged by the engineer** carries the engineer's remark: check what it points at before deciding.
3. If it is right, **Approve**. This creates the HR attendance.
4. If it is wrong, choose **Reject**. A reason in **Review remarks** helps HR but is not needed (owner, 1 December
   2026). **A rejection is final** (owner, 30 November 2026): no HR attendance is made, the entry cannot be recorded,
   corrected or sent again, and the person who recorded it is told that the day is not counted. Reject only when you are
   sure; when you are unsure, ask the supervisor first and decide afterwards. Do not approve "to fix later".
   - **Every rejection opens an attendance exception** (P156) for HR and the admin, who find out why it happened
     (the supervisor, the process or a technical fault) so it does not repeat. You do not open it yourself, and you
     cannot edit it. HR may ask you what you saw.
   - **Choose why, when you know** (P316; owner and MD, 20 December 2026): with Reject the app asks **Why?** (not
     needed): "The supervisor's mistake", "How we do things on site", "Phone or app problem" or "Something else".
     "The supervisor's mistake" closes the exception at once and nobody is told; any other answer leaves it **Under
     review** until what was done is written ([exception review](attendance-exception-review.md)). Leave it empty
     when you are not sure: the exception opens as before. **Reject all** gives every rejected entry the same
     Why. A Why goes only with Reject: with Approve it is refused and nothing is decided.
   - There is **no Return** (send back to correct) any more, at any site (owner, 1 December 2026). An older app
     that still offers it is refused.
   - An entry marked **"Second face registration not yet confirmed"** was recorded while a new face registration of
     the worker waited for confirmation: check the photograph against the worker with extra care.
   - **Worker chosen by** shows how the supervisor chose the worker: matched by the face check, picked from the
     workers it offered, or by hand; with the face score. Look more carefully at "by hand" and low scores.
   - **"Marked by another team's supervisor of the department"** (P159): a supervisor or engineer marked a worker of
     another team in their own department. It is a normal face mark, not a hand mark, but it always waits for you
     and is flagged so you look at it as you would a hand mark: the entry shows who marked it and the worker's own
     supervisor. When the same worker is flagged day after day, ask the HR Exec to change their team
     ([teams](field-teams.md)).
   - **An engineer's own marks** (verification method "Engineer capture") skip the engineer's check, since nobody
     checks their own marks; they come to you in the same list and in **Approve selected**: look at them as you look
     at any entry.
   - **"Marked by someone no longer marking at this site"**: a capture taken offline by a supervisor or engineer
     before they were removed from the site (or became a project manager), which you decided in the face queue.
     Check the photograph with extra care.
   - At every site (face attendance is always on; owner, 1 December 2026; P155), a worker can be marked by hand,
     or by a picked name, only after several failed face checks in a row; such an entry **always waits for you**, even at a site
     that approves automatically. **"Hand-mark photo does not look like the worker"** means the server compared the
     photo with the worker's registered face and it did not match (you are also told): check in person, or with the
     supervisor, that it was the worker before approving. A note **"Supervisor review: many marks by hand in 7 days"**
     means a supervisor marks too many workers by hand: look at their marks this week with HR.
   - **In the phone app**, the list can be read without a signal (for one day), but **Approve and Reject need a
     connection** (owner, 23 November 2026): a decision is checked against the entry as it is now. Entries waiting more
     than a day turn amber, more than two days red.
5. Use **Approve selected** only for entries whose evidence you have opened. Bulk approval is for speed, not for
   skipping the look.
6. **Self check-ins** by staff with the app appear in the same list; check them the same way.
   - At a site where the admin ticked **"Own check-in without a selfie"**, an own check-in has no photograph: check
     the place and the time instead, and whether the person was expected at the site.
   - An entry marked **"Checked in without a location"** came from a phone that had no location at all (for
     example deep in a tunnel). It never approves itself. Approve it only when you know the person was at the site
     (you saw them, the supervisor confirms, the work log shows it); otherwise reject it.
   - An own check-in **returned before 1 December 2026** may still come back corrected on the same entry, with a
     word from the person on what was corrected; the earlier place and the remark are in its comments.
   - A note **"Check-in refused: the phone reported a made-up location"** means someone tried to check in with a
     faked place. Nothing was recorded. Talk to the person; tell the admin if it happens again.
   - A note **"Team attendance refused: the phone of ... reported a made-up location"** (P136) means a supervisor or
     engineer tried to mark a worker with a faked place. Nothing was recorded for that worker. Talk to the person
     whose phone it was, check that the worker was really there, and tell the admin if it happens again.
7. When face attendance is in use (P95): first clear the **Face queue** tab. For each photograph the system could
   not settle, **approve the worker the server suggests** if the photograph shows that worker, or **reject it**
   with a reason. You never choose a worker by name (owner, 1 December 2026); a capture without a suggestion can
   only be rejected. Approved captures then appear in Approvals. A rejection opens an attendance exception for HR
   and the admin, and the supervisor is told to mark the worker again (by face, or by hand after the failed
   checks). A rejected capture keeps its photograph for 30 days, then only the record and your reason remain.
   - **On the phone** (P217, S10; while the admin setting "approve face captures on the phone" is on): tap the
     capture and **open its photo first**; Approve is refused ("Open the photo first, then approve") until you have.
     The photo is shown on your key phone only, never kept on it, and each view is recorded with who and when.
   - **Decisions only on the app's own screens** (owner, 11 December 2026, O3): approve, reject, verify and pay from
     the app's own screens on your key phone, each with your fingerprint. A web page opened on the phone cannot do
     it; use the app. Signed approvals are on in production only when every decision screen is in the app.

## A project manager's own check-in or check-out away from the site (the HR Head)

Owner, 1 December 2026: a project manager goes out on official work, so their own check-in at their own site has no
fence. Outside the fence, or without a location, it is accepted and marked **Needs HR's confirmation**; it is never
approved automatically.

1. **Who:** whom the approval screen (Field Approval Settings) names: by default the **HR Head** (HR Manager); the
   admin may set the project manager or either (P159). Never the person themselves. The admin does not confirm it.
2. **When:** as soon as the notice arrives (bell and Inbox: "A project manager's check-in away from the site needs
   HR's confirmation"), and at the latest before the day's attendance is needed for reports.
3. **Check:** the place on the entry (or "no location"), the time and the selfie, against what you know of the
   official work that day (the project manager's plan, a call, a travel note). Ask the project manager when it is
   not clear.
4. **Decide:** **Confirm** (this creates the HR attendance) or **Reject** (the day is not counted; it opens an
   attendance exception, reviewed by another HR person or the admin). Add a remark when it helps.
5. **Record:** the system keeps who confirmed or rejected it and when (Confirmed or rejected by, Confirmed or
   rejected at) and tells the project manager.
6. **When it goes wrong:** a pattern of check-ins away from the site without official work: talk to the project
   manager and tell the admin; nothing in the system changes a decision once made.

## Checks

- No entry of the day is left waiting without a reason.
- Every rejected entry has its attendance exception (the system opens it; you review it).
- Every entry flagged as marked by another team's supervisor has been looked at, and a team change asked for where
  the same worker keeps being flagged.
- Every entry **flagged by the engineer** has been looked at with the engineer's remark in mind.
- Engineer's check: only at a site where the admin ticked **"Engineer checks attendance before the project
  manager"** (off by default) does a sent entry wait for the engineer (Pending Verification) first.

## Record

The system records who approved or rejected each entry (and who returned it, for entries from before 1 December
2026), who verified or flagged it, when, and the remarks, and links the HR attendance to its evidence. A rejection's
exception records the review. Nothing else needs to be written down.

## When it goes wrong

- **An entry was rejected by mistake:** it cannot be reopened in the app, and a rejected day is not counted. While
  the entry's attendance exception is open, ask the HR Exec (or the HR Head) to record the day in HR's own Attendance
  screen with the reason; you then link it on the exception when you review it.
- **An approved entry turns out to be wrong:** do not delete or edit the HR attendance directly. Tell HR; the
  correction and cancellation rules are not agreed yet (inventory C6, P24).
- **You are the only approver and the entry is your own submission:** another approver must be added to the site
  by the admin; do not ask someone to use your account.
- **A site shows no entries although people worked:** ask the supervisor whether captures are still on the phone
  (offline) and have them open the app with a connection.
- **The same worker is photographed by two supervisors:** the first mark wins and the second is refused
  (`already_marked`). If it keeps happening, the worker's team is wrong: ask the HR Exec to change it
  ([teams](field-teams.md)).

## Private companion

Site names, who approves where, and HR's contact are in the private operations repository.
