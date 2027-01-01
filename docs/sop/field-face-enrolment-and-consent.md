# Face registration of field workers and face attendance

**Status:** draft, applies when built (P95, P155, P159; the server part is on #218's line) · **Owner of this SOP:**
HR · **Last reviewed:** 13 December 2026. This version carries the MD's and the owner's decisions of 30 November,
1 December and 6 December 2026 (#212, #218, P155, P156, P159). They replace the earlier text where it differs:
- face attendance is part of the employment, and it is always on;
- only the HR Exec of the worker's project, the HR Head or the admin registers a face;
- only the project manager of the worker's site confirms a registration, of every kind;
- nobody removes a face by hand: a face goes only when the employee is set to Left;
- recognition runs on the phone as well, because most sites have no signal;
- registration only with a connection.

Who does what in field attendance is in [field roles](field-roles.md); teams are in [teams](field-teams.md); setting
up a site is in [project setup](field-project-setup.md).

## Purpose

Supervisors mark field team attendance by photographing each worker, and the face is recognised. That works only
if each worker was registered correctly: the right person, good photographs, one face per person. Registering the
wrong person makes attendance records wrong and breaks the worker's trust and the law.

## Who

- **Registers a worker's face:** the **HR Exec** of the worker's project, the **HR Head** or the **admin** (owner,
  1 December 2026, P159). The system records who registered each worker and refuses anyone else:
  - supervisors and engineers do not register faces; they mark attendance;
  - a **project manager never registers a face**, at any site, whatever other roles they hold.
- **Nobody registers their own face**, HR and the admin included (the MD, 1 December 2026). An HR Exec's own face is
  registered by the HR Head or the admin.
- **Confirms a registration:** only the **project manager of the worker's site**, for every kind of registration:
  the first, a second, a look-alike and a re-registration (owner, 1 December 2026).
  Never the person who registered it, nor the one who asked for the re-registration, nor the worker. Nobody else
  confirms in the project manager's place. A worker without a site cannot be confirmed: ask for the worker's first
  team first. A new worker whose first team waits is registered at that team's site.
- **A new site's first faces (P290):** a project manager whose own face is not confirmed yet confirms or rejects
  first registrations without checking in that day (nobody could check in before any face is confirmed). The key
  phone and the fingerprint are still needed. Nobody confirms their own face, so the project manager's own first
  registration is confirmed by another project manager of their site. **A site with only one project manager:** the
  HR Head confirms or rejects that project manager's first face, checked in that day, on the key phone, with the
  fingerprint (owner, 17 December 2026; P290). Only that face: any other face stays the project manager's. Once the
  project manager's own face is confirmed, they check in first, as for every approval.
- **The project manager's alert (P290):** a waiting first registration rings on the phone of each project manager who
  may confirm it, like an approval ("New face waiting"), and opens Faces to check. It goes from every phone once
  someone decides it.
- **HR's list of new registrations (P290):** HR (the HR Head every site, an HR Exec their projects' sites) opens
  **People in HR, New face registrations** on the phone: every first registration, newest first, with who registered
  it, when, the closest score against another person's face, and whether it waits, was confirmed (by whom) or was
  rejected. Chase a waiting one with the project manager; look into a high closest score with the person in front
  of you, as for a look-alike (step 6).
- **Worker:** is told what face attendance is and what is kept, and accepts the agreement themselves, before the face
  is registered.
- **Supervisor, or an engineer who leads a team:** marks attendance by face, and by hand only after the failed face
  checks of a capture session (step 8). **A worker is marked only once their team is approved and their face
  confirmed** (owner, 1 December 2026). A phone that has not synced for the days the admin set (default 2 days, from
  1 to 3; owner, P155) marks nobody, by face or by hand.
- **Engineer:** where the site uses the engineer's check (off by default), verifies the supervisor's entries, or
  flags one with a remark. The engineer never sends an entry back; the project manager approves or rejects (owner,
  P156).
- **Project manager:** approves every attendance entry, every hand mark and every registration, decides the face
  queue (the server's suggestion or reject), and reviews every rejection's exception (step 8). **The project manager
  approves and never does the work** (owner, for every department and module, 1 December 2026): registers, marks,
  moves and removes nothing.
- **Admin:** sets up the sites and the settings; the owner decides the numbers. Approves nothing in attendance.
- Why, and who asks for a re-registration: [who does what](field-roles.md).

## When

- A new field worker joins, or a whole team is registered at once (bulk onboarding).
- A worker's face keeps failing at attendance and re-registration opens (step 9).
- The face model changes (the system reports workers who need to register again; step 9).
- The employee is set to Left (step 10).

## Face attendance is part of the employment

Face attendance is part of the worker's employment contract and a condition of the employment (MD and owner, 30
November 2026). There is no consent to withdraw, and no withdrawal by the worker: the face goes only when the
employee is set to Left (owner, 1 December 2026). The worker is still told in full what is kept and why, and accepts
the agreement themselves at registration (step 4). The acceptance is recorded.

**Face attendance is always on** (owner, 1 December 2026, after the legal opinion). There is no switch that turns it
off, at the server or at a site. The only face setting a site has is **"Face check at own check-in"**
([project setup](field-project-setup.md), step 9). There is no attendance system before this one, so **the day the
workers are registered is day one**.

## Steps: registering a face

1. Use **one good phone** for registration (a recent model with a good camera, held steady), in even light, with a
   plain background.
2. **Registration and re-registration need a connection to the server, every time** (MD, 30 November 2026).
   - Most sites have no signal, so plan it: do it at the office, at a site with signal, or with a mobile hotspot.
   - The app checks that the server answers before it starts and again before it sends. Without an answer it
     stops: "Registration needs a connection to the server. Most sites have none: go where there is signal, or use
     a mobile hotspot, then tap Check again."
   - Nothing is registered offline, and nothing is kept on the phone to send later.
   - Attendance itself works offline.
3. **Check the worker's original identity document** against the person and the employee record, the date of birth too:
   nobody under 18 gets a face ([nobody under 18](nobody-under-18.md)).
4. **Tell the worker, yourself, in a language they understand:**
   - what face attendance is;
   - what is kept: encrypted face numbers, no photographs. They are kept on the company's server, and, locked, on
     the field attendance phones of the worker's own site, so that attendance works without signal;
   - why it is kept;
   - that it is part of their employment;
   - that it is deleted when they leave (their record is set to Left).

   Show the agreement text the app gives (in English). If you cannot explain it in their language, do not register
   them: ask someone who speaks it.

   **The worker ticks the acceptance box themselves.** Never tick it for them. The app records the acceptance with the
   agreement's version and the language it was explained in, before any photograph is taken.
5. **Capture the face from every angle the app asks for** (front, left, right, up, down, and the blink). The app
   speaks and shows the guidance in English. Repeat if the app reports that the angles do not look like the same
   person.
   **The registration then waits for the project manager's confirmation.** Until it is confirmed, the worker counts
   as not registered: the worker does not start work and cannot be marked (owner, P156).
6. **One face per person.** If the app says the face is already registered as another employee, stop. The person
   registering (the HR Exec, the HR Head or the admin) may go on only for a genuine look-alike, such as an identical
   twin (P125). They:
   - see both people in person, or the registered one by a video call they arrange;
   - check **both** original identity documents (name, date of birth, photograph) against each person and their
     employee records;
   - confirm the two are different people with different documents. If anything does not fit (the same document,
     one person answering for both, an employee nobody has met), they do not override: they tell the HR Head,
     because it may be a ghost worker;
   - enter the reason in the app in their own words (10 to 300 characters). Never write document numbers in the
     reason.

   The look-alike then waits for the project manager's confirmation, like every registration.
7. **Bulk onboarding:** work through the team list one worker at a time. Never register from photographs brought by
   someone else, from a screen, or from a group photo.

## Steps: attendance by face

8. **The supervisor photographs each worker.** The app works offline. It takes several good frames (light, the face
   in the middle, sharp, a live face) and matches on the best of them.
   - **Recognised:** the app shows the worker's name. The supervisor accepts it, and it is recorded.
   - **Not recognised, or the wrong name:** take the photo again with the app's tips (light, face in the middle, cap
     or mask off). Only after **5 failed face checks in a row** on that worker (admin setting; default 5, from 1 to 5;
     "in a row" means in one **capture session**: one supervisor capturing one worker, ended by a recognition or by
     moving to the next worker; a recognition clears only that run of failed checks, never the pick block or the
     weekly counts; owner, P155)
     may the supervisor pick the worker's name. **A picked name is a hand mark** (owner, P155): it always waits for the
     project manager's approval, the server checks its photo against the worker's registered face again, and it counts
     towards the 3 hand marks a week and the 10 % review below. **The phone first checks the photo against that
     worker's face by itself:**

     | The photo against the picked worker | What happens | To the project manager |
     |:--|:--|:--|
     | Matches (from the match line; owner-only admin setting, default 0.45, the owner's line of 1 December 2026 for phone and server) | Accepted as a hand mark, and counted as a **failed attempt** (step 9) | Yes, for approval (every hand mark) |
     | Resembles them, below the match line (from the floor; owner-only admin setting, default 0.30) | Accepted as a hand mark, and counted as a **failed attempt** (step 9) | Yes, for approval (every hand mark) |
     | Does not resemble them (below the floor) | Not accepted as that worker | **Yes** |
     | The phone recognised **another** registered worker, and the supervisor picked a different name | Not accepted | **Yes, and HR** (possible wrong face or ghost worker) |

   - **Limits on picking by hand:**
     - every picked name counts as a failed attempt, also when the photo matches (MD, 1 December 2026), so 3
       attempts in 7 days (admin settings; defaults 3 and 7 days) open re-registration (step 9), and the worker shows
       "Must re-register" on the supervisor's list;
     - after **5** picks for one worker without re-registration (admin setting; default 5), picking that worker's
       name is blocked, and the worker cannot be marked until registered again;
     - **every hand mark (a picked name) always waits for the project manager's approval**, also at a site that
       approves automatically, and the server compares its photo with the worker's registered face and tells the
       project manager when it is not the same person (owner, P155). Only a registered worker is ever marked by hand;
     - **3 hand marks of one worker in the counting days** (the setting `face_count_window_days`, owner only, default 7 rolling days; admin setting; default 3, from 3 to 5) open
       re-registration;
     - a phone whose date and time are earlier than a recorded pick, hand mark or registration stops picking and
       marking by hand until they are set right, so setting the clock back never undoes these limits (the app's rule, told to the MD on 1 December 2026).
       The server holds the counts as well.
   - **One review of each supervisor:** when a supervisor's hand marks (picked names included) pass **10 %** of their
     marks in the counting days (admin setting; default 10 %, from 5 to 15 %), a **"Supervisor review"** opens. Whom
     the admin's approval screen names (by default the project manager or the HR Head) reviews it and closes it with
     the cause and the action taken (owner, P155, P156, P159).
   - **Approval:** the project manager approves or rejects. There is no return for correction, and a rejection needs
     no reason. Every rejected attendance entry opens an exception: the project manager reviews it and records the
     cause (the supervisor, the process or a technical fault), the action and the outcome, so the lapse does not
     repeat (the MD and the owner, 1 December 2026; P155, P156, P159). The exception's alert carries no names. **A
     rejected day is not counted.** If the review shows the worker did work, the HR Exec or the HR Head records the
     attendance in HR's own screen with the reason while the exception is open, and the project manager links it
     ([attendance approval](attendance-approval.md)). A rejected registration or re-registration opens no exception:
     the person who registered it is told.
   - **The face queue:** a capture the phone or the server could not settle waits for the project manager, who
     approves the worker the server suggests or rejects it; the project manager never chooses a worker by name.
   - **Afterwards:** when the phone has signal again, it sends everything, and the server checks every face again.
     An entry where the server and the phone disagree, and every hand mark (all the rows above), go to the project
     manager.
   - **The face keeps itself up to date:** a capture the server confirms as a strong match (high score, live face)
     is added to that worker's face, up to a small limit per worker (admin setting; default 3). A slowly growing beard or hair is
     then followed. A picked name never changes a face. **The faces taken at registration are never replaced by
     this**, so the face cannot drift towards another person (owner, 30 November 2026).
   - **Limits:** 120 face checks and 120 offline captures an hour per person, 40 registrations an hour (admin
     settings; defaults 120, 120 and 40). At a limit, the app says so and waits; a limit never opens marking by
     hand.

## Steps: re-registration and when a face goes

9. **Re-registration** (MD, 30 November 2026) is possible only when one of these holds:
   - the worker's face failed at attendance in **3 attempts within 7 days** (admin settings; defaults 3 and 7 days),
     the last of those attempts **at least 1 hour after the first** (admin setting; default 1 hour), tries within 10
     minutes counting as one attempt (admin setting; default 10 minutes); or
   - the worker was marked by hand **3 times in the counting days** (admin setting; default 3, from 3 to 5; owner,
     P155); or
   - the system reports that the worker must register again after a face-model change (owner, U8, 7 December 2026).

   How it works:
   - The app tells the supervisor "try again in about N minutes", and shows a greyed "Re-register" button from the
     first failed attempt.
   - The worker's supervisor or engineer asks for it by hand, with a reason. The app never sends the request by
     itself.
   - **The HR Exec registers the worker again**, with a connection (step 2).
   - **The project manager confirms** the re-registration, after seeing the worker in person or by a video call
     against their identity document. Until then the old face stays in use. Once confirmed, **the new face replaces
     the old one by itself**; nobody removes the old face (owner, 1 December 2026).
   - A successful recognition clears the count of failed attempts.
   - **After a face-model upgrade:** a face registered again is used at once only when the server confirms it is the
     same person as the confirmed old face. Otherwise it waits for the project manager, who confirms it like any
     registration (owner, 1 December 2026).
10. **No face is removed by hand** (owner, 1 December 2026: "there's no removing a face. It happens only upon
    resignation or termination"). There is no "wrong face" reason and no withdrawal by the worker; the app's remove
    action is refused for everyone, HR and the admin included.
    - **A face goes only when the employee is set to Left** (by the HR Exec of the worker's project, the HR Head or
      the admin). Inactive or Suspended keep it. The phones delete it at their next face download.
    - **A face found wrong** (registered to the wrong person) is put right by re-registration (step 9): when the
      project manager confirms it, the new face replaces the wrong one. Tell the HR Exec and the project manager.
      Faces blocked before stay blocked.
    - **A rehire** is a new onboarding: a new first team asked for and approved, HR's identity check in person, and a
      new face registered and confirmed by the project manager.
11. **Leavers:** check in the leaver procedure (A14) that the employee is set to Left, so the face is deleted.

## The field attendance phones

- **Who gets the face part** (the add-on and the face files): supervisors, engineers, the HR Execs (for their sites),
  the HR Head and the admin. Never a project manager, nor an HR User who is no project's HR Exec (owner, 1 December
  2026). It is removed from a phone when its person no longer needs it.
- **A phone holds only the faces of its person's own sites** (owner, 1 December 2026). The HR Head and the admin,
  who cover every project, get every site's. When a person is added to or removed from a site, their phone's faces
  follow at its next face download.
- **What supervisors see:** in their worker list, a face **replaced** by a confirmed re-registration, and, for 30
  days, the workers whose face was **removed** because they left, each with the date. No reason beyond that.
- **No rooted, unlocked or custom-system phones.** The server checks each phone's hardware key. A phone that fails
  the check gets no face part.
- **Everything is locked with the phone's fingerprint key:** the face numbers, waiting photos and entries. It is
  wiped:
  - when the person signs out or the key is erased;
  - when the person's sign-in or role is removed, at the next contact with the server.

  After 7 days without server contact (admin setting; default 7 days) it is **hidden and locked**, not wiped (owner,
  6 December 2026): the phone shows and uses none of it until the server answers again. Waiting entries are kept
  and are sent at the next contact. A phone clock that cannot be trusted also locks it; it never deletes it.
- **The phone syncs** at the start of the shift, whenever it has signal, and at the end. Removed and replaced faces
  reach it first. After **2 days** without a sync (admin setting; default 2 days, from 1 to 3; owner, P155) the
  phone marks nobody, by face or by hand, until it syncs again, and the face data on the phone is hidden and locked
  (not wiped) after **7 days** without contact with the server (admin setting; default 7 days).

## Checks

- Every open exception (a rejected attendance entry) is reviewed and closed by the project manager with its cause,
  action and outcome.
- Identity document seen in original.
- The worker was told what is kept and why, in a language they understand, and ticked the acceptance box themselves
  (step 4).
- Every registration was made by the HR Exec of the worker's project, the HR Head or the admin, never by the worker
  themselves.
- Every first registration is confirmed by the project manager of the worker's site before the worker starts work.
- The app confirmed the registration with the number of angles.
- Registrations and re-registrations waiting are cleared by the project manager in each approval round.
- The attendance entries and the face queue sent to the project manager (step 8) are cleared in each approval round.
- Every "Supervisor review" (step 8) is reviewed and closed.
- A look-alike override: the HR Head looks over the overrides of the month and confirms each one was checked as in
  step 6.

## Record

- The system keeps the registration record (the worker's acceptance with the agreement version and language, who registered,
  when, identity checked, who confirmed it and when) and the encrypted face numbers; no photographs and no copy of the identity document. For a re-registration it also keeps
  who asked, the reason, who confirmed or rejected it, and when. For a face removed because the employee left, it
  keeps the date and the code "Employment ended".
- The app shows the agreement version and text the server gives (site config `custom_hr_face` -> `agreement`). The
  admin updates them there when a new version is approved.

## When it goes wrong

- The phone says it has not synced for too long and marks nobody: go where there is signal, let it sync, and tell the
  project manager.
- Picking a worker's name is blocked: ask for re-registration (step 9) and tell the HR Exec.
- The hourly limit is reached: wait; the app says when it can check again.
- The worker does not match their document, or someone else answers for them: stop and tell the HR Head.
- The app keeps refusing the angles: improve the light, remove caps and dark glasses, and try again. If it still
  fails, stop and tell the HR Head: the worker starts work only once registered and confirmed.
- No connection for a registration: do not try to register offline. Arrange a connection (step 2).
- A registration cannot be confirmed because the worker has no site: the HR Exec asks for the worker's first team
  ([teams](field-teams.md)).
- A phone is lost or stolen: tell HR and the admin at once. The admin removes the person's sign-in and the face part
  from that phone at its next contact, and after the days without contact the admin set, the phone hides and locks
  the face data (it is deleted only when the phone next reaches the server and is told to wipe, or at sign-out or key
  erase).

## Private companion

The agreement text, its languages and the company named in it are in the private operations repository (client
identity).
