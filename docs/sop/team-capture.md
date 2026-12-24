# Mark the team's attendance by face

**Status:** in use on the test site; production with the first release · **Owner of this SOP:** the project
manager of each site · **Last reviewed:** 1 December 2026 (P162)

## Purpose

Field attendance is fully by face (owner, 1 December 2026: "my objective is to fully automate field attendance so
manual errors or lapses can be minimized. at the same time a small allowance is given to supervisor to avoid
workers suffering from a genuine issues"). The phone recognises each worker, the server checks every face again,
and the project manager approves. Marking by hand is a small allowance, watched and counted. This SOP is the
supervisor's and the engineer's daily steps; the project manager's are in [attendance approval](attendance-approval.md).

## Who

- **Supervisor**, or an **engineer** who leads a team (owner, 1 December 2026): marks their own team, and a worker
  of another team **of their own department** when that worker is in front of them (flagged for the project
  manager; not a hand mark). Another department's worker is refused (`other_department`).
- **HR Exec** of the project: may mark the few support employees they lead, the same way (owner, 1 December 2026).
- **Project manager:** never marks anyone, at any site (owner, 1 December 2026: "the approving authority never
  transacts"; G1: a project manager anywhere is one everywhere). The app shows them no marking screen.
- **The worker:** stands in front of the phone; nothing else.

## When

At the start of every shift, for every worker present; absent workers are marked absent (nobody is photographed
absent). The server picks the shift from the time (P122). Open the app with a connection at least once a day so
the phone syncs.

## Before the first shift (once)

1. The phone is registered as a **field attendance phone** ([field phones](field-phones.md)): only an attested phone
   of a supervisor, engineer, HR Exec, the HR Head or the admin receives face files.
2. Every worker of the team has a **confirmed** face (registered by the HR Exec, confirmed by the project manager;
   [face registration](field-face-enrolment-and-consent.md)) and an **approved team** ([teams](field-teams.md)). A
   worker without either cannot be marked at all, not even by hand (`face_not_registered`, `no_team`): "new workers
   start after onboarding" (owner, 1 December 2026). There is no attendance system before the first registration
   day, so that day is day one.

## Steps (every shift)

1. Open **Team** for your site. Point the phone at the first worker. The phone checks that it is a live person
   (a random blink or head turn where the site asks for it), recognises the worker and records the mark. It works
   without a signal; the marks wait on the phone and are sent at the next sync.
2. Go on to the next worker. One **capture session** is you and one person; it ends when a face is recognised or you
   move on.
3. **When the face is not recognised:** try again, in better light, straight on. After
   **`failed_checks_mark_by_hand`** failed checks in a row in the same session (default 5, range 1 to 5; owner,
   1 December 2026), the phone opens **Mark by hand** and **Pick a name**. A hand mark or a picked name:
   - takes a photo, which the server compares afterwards with the worker's registered face;
   - **always waits for the project manager**, even at a site that approves automatically;
   - counts: **`hand_marks_before_reregistration`** of them for one worker in the counting days (`face_count_window_days`, owner only; default 7, a rolling window) (default 3, range 3
     to 5) opens re-registration of that worker's face, and when your hand marks reach
     **`hand_mark_review_percent`** of your team marks in the same counting days (default 10 %, range 5 to 15) you are put
     on a supervisor review (HR and the project manager are told; P156).
   - Every picked name counts as a failed attempt, a match included (owner, 1 December 2026).
4. **At the hourly limit of face checks** (`identify_per_hour`, `capture_per_hour`, default 120) the phone waits; the
   limit never opens marking by hand (owner, 1 December 2026).
5. **A worker of another team in your department** is marked by face as usual; the entry is flagged "marked by
   another team's supervisor" for the project manager until the team is matched again. The first mark of a worker
   and shift wins (`already_marked`).
6. **Sync:** open the app with a connection before the end of the day. **A phone that has not synced for
   `days_without_sync_stop` days marks nobody** (default 2, range 1 to 3, owner-only), by face or by hand, and the
   server refuses what it marked later (`phone_sync_too_old`). After `days_without_contact_wipe` days (default 7)
   without contact the phone wipes its face data.
7. The server re-checks every synced face. A face it agrees with is recorded in your name; one it doubts goes to the
   project manager's face queue. The project manager approves only the server's own suggestion or rejects; a
   rejected capture tells you to mark the worker again.

## Checks

- Every present worker is marked once; nobody marked who was not there.
- No hand mark without the failed checks first; never a hand mark "to save time".
- The phone synced today.

## Record

The system records each mark, how the worker was chosen (matched, picked, by hand) and its score, your name, the
phone's clock and its difference to the server's, the app version and, for a hand mark, the photo check. Nothing else
needs to be written down.

## When it goes wrong

- **A worker's face keeps failing:** after the hand-mark limit the system opens re-registration; tell the HR Exec,
  who registers the face again (the project manager confirms).
- **The phone says the location is made up:** the mark is refused (`mock_location`) and the project manager and the
  admin are told (P136). Switch off any location app; never fake a place.
- **The phone reports it cannot mark (sync too old, phone removed, no face part):** connect and sync; if it is still
  refused, tell the admin ([field phones](field-phones.md)).
- **You are moved away from the site** while marks wait on the phone: they still go to the project manager when the
  phone syncs, marked as made by someone no longer marking at the site (owner, 1 December 2026, G4).
- **Two supervisors mark the same worker:** the second is refused; if it keeps happening the worker's team is wrong:
  tell the HR Exec.

## Private companion

Sites, supervisors and the phones in use are in the private operations repository.
