# How we use the system: sign-in, UNformat ERP and attendance

**Status:** the agreed way of working, written from the owner's decisions of 25 and 26 November 2026 (P82, P95,
P96) and of 1 December 2026 for field attendance (P155, P156, P159). Each part says whether it is **live** today or
**decided, not built yet** · **Owner of this SOP:** HR · **Last reviewed:** 1 December 2026

## Purpose

The decisions taken while designing the app describe how people are meant to use it. This page puts that picture
in one place, by role, so that staff, project managers and admins know what to expect and what is expected of
them. The step-by-step procedures are linked; the reasons are in `docs/decisions.md`.

## The idea in five lines

- Your **phone is your key.** The key lives in your phone only, opens only with your own fingerprint, and cannot be
  copied or shared.
- A **computer** is opened with the phone: scan the QR code, with the phone next to the computer.
- **Attendance** needs you there: your fingerprint and the site's location for your own check-in; your face in the
  supervisor's photograph for field teams.
- **People confirm what software cannot:** the project manager confirms who you are and whose fingerprints are on
  the phone, and approves attendance.
- **Anything unusual is shown to the admin**, and a key that is not used, or is misused, removes itself.

## The Inbox (decided 29 November 2026; being built)

One place, with one name on the Desk and in the app. **The Inbox collects all alerts and notifications, from the
workflows and from the applications themselves.** On the Desk it is the first thing a person sees: the Desk opens
into it. The phone app shows the same content in three places (see the end of this section) and opens on Cockpit.

- **On top, three cards:** approvals waiting for you; the gist of your unread mail; chat mentions of you.
- **Below, one list in three groups:**
  1. **Needs my decision:** approvals; finished work that waits for your confirmation; for managers, work that has
     no person yet.
  2. **My work:** what a manager gave you or the system picked up for you (a service that is due, a document that
     runs out, a filing), overdue first.
  3. **For my information:** notices. They clear when read. The admin also finds the system's alerts here.
- **A click on anything opens the application it belongs to.**
- **Managers** (supervisors and above) switch between **Mine** and **Team**. Team shows the pending work of their
  people: by project and department, per person, with turnaround times, and lets them give work, pass it on and
  follow up. Who sees which team is in [Team tasks](team-tasks.md).
- There is no separate alerts button, notification bell or task screen to check on the Desk.
- **What is real and what is an example (from 29 November 2026):** approvals, your work, notices and the system's
  alerts are real. The mail and chat cards and the dashboards show examples, marked "Example", until they are
  connected. Do not act on an example.
- **Clearing notices:** opening a notice marks it read and it leaves the Inbox; "Mark all as read" clears them all.
  An alert leaves when the problem is resolved, not when it is read. Work that waits for your confirmation and,
  for managers, work with no person yet are under "Needs my decision"; they leave when you confirm or assign
  them.
- **In the phone app the same content is in three places** of the bottom bar, which reads Cockpit, Tasks, Inbox,
  Chat, More:
  - **Cockpit** (the app opens here): your attendance with its check-in button, your own numbers, and for managers
    the dashboards;
  - **Tasks:** "my work", and Mine | Team for managers;
  - **Inbox:** approvals, the mail and chat cards, and "for my information".
- **Notices addressed to you are read in the Inbox only.** You have no personal Notices room in chat; group rooms
  for announcements stay.
- **Only an approval rings on the phone.** New or overdue work arrives with the normal sound; notices are silent.
- **Company chat is not private:** messages are kept by the company and can be read by its administrators.

## Every employee with the app (decided, not built yet; today people sign in with an invited passkey)

| Situation | What you do | What the system does |
|---|---|---|
| First time | Install UNformat ERP, tap **Request access**, give your work mail, mobile number and a face photo. Meet your project manager with your phone and ID. | After the project manager and then the admin approve, the key is made in your phone and you are signed in. The photo is not kept. |
| Before onboarding | Remove any fingerprint or face on the phone that is not yours, and confirm it in the app. | Every fingerprint on the phone at that moment can open the key, so this check matters. |
| Every sign-in | Fingerprint (or a strong face unlock). No PIN. | One match, one sign-in. Needs internet; without it the app opens for a limited time and keeps your captures until you are back online. |
| On a computer | Open the sign-in page, scan its QR code in the app, Bluetooth on, phone next to the computer. | Signs you in on that computer. Works on every supported Android phone. |
| How many sessions | One phone and one computer at a time. | A new sign-in ends the older one of the same kind. On computers (thin clients and PC browsers, by passkey or QR code) this is built (P172, next ERP release): the computer you left shows the sign-in page with "You signed in on another computer, so you were signed out here." The phone app is not counted. |
| Leaving your desk | Sign out, or close the browser. | You are signed out after 30 minutes without activity anyway. |
| Signing out in the app | One tap. | Signs you out everywhere: the Desk and every app. |
| Wrong finger | Dry the finger and the sensor; the app shows how many tries are left. | After 5 misses in a row the key is erased and you onboard again. A successful sign-in resets the count. |
| Adding a fingerprint or face later | Do not, unless you accept onboarding again. | Adding one destroys the key (removing one does not). |
| Away for a while | Nothing; onboard again when you are back. | A key not used for 7 days is removed by the server (the admin can set other periods per group). |
| New, lost or replaced phone | Meet your project manager with the phone. | The project manager checks it in person and confirms in their app; nothing is re-issued on a message or a call. A lost phone: tell the admin at once. |
| Your own attendance | Check in and out in the app at the site, with your fingerprint. | Checks you are inside the site's fence. Where the site's "Face check at own check-in" is Required, your selfie is checked against your registered face. Goes to the project manager for approval. A project manager's own check-in or check-out away from the site goes to the HR Head. |
| Your personal work files | Keep them in the app. | They stay in place if you leave; nothing is deleted. |

Procedures: [onboarding and re-onboarding](onboarding-identity-and-biometrics.md); today's
[invitation](invite-a-user.md).

## Field attendance: the roles (decided 1 December 2026; being built)

There are seven roles: the **admin**, the **HR Head**, the **HR Exec**, the **project manager**, the **engineer**,
the **supervisor** and the **worker**. There is no "Field Attendance Manager" any more: the admin is the System
Manager. The owner's rule behind them: **the approving authority never does transactional work.** What each role
does, approves and never does is in [field roles](field-roles.md).

- **Face attendance is always on.** There is no switch that turns it off. The only face setting a site has is
  "Face check at own check-in".
- **Day one:** there is no attendance system before this one, so the day the workers are registered is day one.
- **Teams are by department, and nobody moves workers.** The HR Exec asks for a worker's first team and every
  change; the approver named on the admin's approval screen decides. Until then the worker stays where they are
  ([teams](field-teams.md)).
- **A worker is marked only once their team is approved and their face is confirmed.**

## Supervisor of a field team (photograph and location: live; recognition by face: decided, partly built)

An **engineer may lead a team** too, like a supervisor; that team's marks go straight to the project manager.

| Situation | What you do | What the system does |
|---|---|---|
| Marking the team | Photograph each worker, one at a time. No need to choose the worker first. | Recognises the worker among your site's workers and records the attendance in your name. |
| A worker of another team of your own department | Photograph them as usual. | Records a normal face mark, flagged for the project manager. A worker of another department is refused. |
| A worker should be in another team | Tell the HR Exec. You never move a worker, not even for one shift. | The HR Exec asks; the approver on the admin's approval screen decides. |
| The phone asks the worker to turn the head or blink | Let them; it takes seconds. | Checks on the phone that it is a live person, not a picture or a screen. |
| No connection (most sites) | Keep photographing as usual. | Recognises the worker on your phone, without signal. When you are online again it sends everything, and the server checks every photo again; only what the phone and the server disagree on goes to the project manager. |
| The name is wrong or the face is not recognised | Retake with the app's tips. Only after the failed face checks of one capture session may you mark by hand or pick the worker's name. | The phone checks the photo against that worker's face. A hand mark always waits for the project manager, and the weekly limits apply. Too many hand marks open a supervisor review. ([procedure](field-face-enrolment-and-consent.md), step 8) |
| A worker whose face is not confirmed yet | Do not mark them; they start work once their team is approved and their face confirmed. | Refuses to mark them. |
| A worker whose face keeps failing | Ask for re-registration when the app offers it. | The HR Exec registers the worker again and the project manager confirms; the new face replaces the old one by itself. |
| Machine workers | Give the machine or standby as today. | A recognised operator without it waits for the project manager. |

**You hold your workers' face data.** So that attendance works without signal, your phone keeps the face numbers
(face templates, never photographs) of the registered workers of your own sites only, and the photos waiting to be
sent. Your worker list shows a face that was replaced or removed, with the date. They are personal data of your
workers:
- they are locked with your phone's fingerprint key and can be opened only by the app, with your fingerprint;
- your phone must pass the hardware check (no rooted, unlocked or custom-system phone); otherwise it gets no face data;
- they are wiped when you sign out, when your role is removed, and after some days without contact with the server
  (an admin setting); face marking stops after some days without a sync (an admin setting);
- never copy, photograph or share them, and never let anyone else use your phone for attendance;
- a lost or stolen phone: tell HR and the admin at once.

Every worker accepted this when their face was registered: face attendance is part of their employment, and the
[agreement](face-attendance-agreement.md) tells them their face numbers are kept, locked, on the field attendance
phones. ([procedure](field-face-enrolment-and-consent.md))

## Project manager (approval: live; the rest decided, partly built)

- **Onboarding and recovery:** meet the person, check their ID and their phone, see that only their own fingerprints
  and face are enrolled, and confirm in your app. You are the check that software cannot do.
  ([procedure](onboarding-identity-and-biometrics.md))
- **Approvals:** you alone approve attendance. Open the evidence, then approve or reject; there is no return, and a
  rejection needs no reason. Official attendance exists only after your approval. Look at the flagged marks (a
  hand mark, or a worker marked by another team's supervisor of the department) with extra care.
  ([procedure](attendance-approval.md))
- **Face queue:** each day, clear the photographs the server could not settle: approve the worker the server
  suggests, or reject. You never choose a worker by name.
- **Face registrations:** confirm every registration of your site's workers, the first included, and every
  re-registration.
- **Exceptions:** review every rejection's exception: the cause, the action and the outcome.
- **Teams and supervisor reviews:** decide them where the admin's approval screen names you.
- **Never:** you mark nobody's attendance, register no face and move no worker, at any site, whatever other roles
  you hold.
- **Your own check-in or check-out away from the site** (official work) is accepted, and the HR Head confirms it,
  never you.
- **Leavers:** before a leaving supervisor's account closes, the HR Exec asks for their workers' new teams.
  ([procedure](leaver-offboarding.md))

## HR Head and HR Exec

The **HR Head** works across every project; an **HR Exec** works for one project.

- **Teams:** the HR Exec asks for every worker's first team and every team change; the HR Head and the admin may ask
  too. Nobody decides their own request. ([procedure](field-teams.md))
- **Field workers' faces:** the HR Exec of the worker's project, the HR Head or the admin registers each face with
  one good phone, against their ID, with a connection to the server, after telling the worker what is kept and why
  in a language they understand. Nobody registers their own face: an HR Exec's face is registered by the HR Head or
  the admin. The project manager of the worker's site confirms every registration. Face attendance is part of the
  employment: there is no removal by hand and no withdrawal; the face goes only when the employee is set to Left.
  ([procedure](field-face-enrolment-and-consent.md))
- **A rejected day:** while its exception is open, the HR Exec or the HR Head may record the corrected attendance in
  HR's own screen with the reason.
- **The HR Head** confirms a project manager's own check-in or check-out away from the site (or whom the approval
  screen names).
- **Exits:** set the employee to Left in Frappe HR (the HR Exec of the project, the HR Head or the admin). That is
  what closes the person's access: by the admin's checklist today, automatically once built (keys, devices and
  sessions removed, app data purged, face data deleted).

## Admin (sign-in administrator)

- **Approve** access after the project manager's identity check; remove keys and devices when asked or needed.
- **Groups:** add every Apple user to the Apple exception group (its members may use Apple Passwords on their own
  Apple devices and get one extra tablet session) until the Apple version of the app exists, and take each person out
  once they have set up that app. Also set how many unused days each group's keys are allowed.
- **Computers:** only company computers with a certificate can sign in; you list and remove them. (decided, not
  built)
- **Alerts:** you receive the system's alerts and exceptions, on a widget on your Desk and by mail when built, by
  the daily look until then: unusual sign-in places, erased or expired keys, waiting onboardings, unknown
  computers, backups and monitoring. ([procedure](admin-alerts-and-daily-checks.md))
- **Sign-in locations** of staff are personal data: only you see them, and the history is kept 90 days.
- **Field attendance:** set up each project's site, members, settings and the approval screen
  ([project setup](field-project-setup.md)). You approve nothing in attendance and confirm no face registration.
  Nobody adds themselves to a site's member list: another admin does it.

## Calls in chat (decided 1 December 2026; on the test site first, P140)

Anyone in a chat room or a one-to-one chat can start a voice or video call and share a screen, in the Desk's chat.
The call goes straight to our call server when the device is on the office network or the tailnet (best quality),
and through a relay from anywhere else (works everywhere, lags more on a weak line). When quality matters,
people switch on the tailnet before joining: [calls in chat](chat-calls.md). Calls are not recorded. Calls from
the phone app come later.

## What is temporary or still to come

- **Older phones (below Android 14)** use the app's own QR route for computers. It is retired when no such phone
  is left; nothing changes for the user.
- **iPhones and iPads:** an Apple version of the app follows. Until then every Apple user is in the exception group
  and signs in with Apple Passwords; those keys travel with their Apple ID (an accepted risk until the app). The app
  will make one key on the iPhone and, on request, another on the iPad, each kept on that device only; the admin
  approves each device and then takes the person out of the group.
- **Tablets (Android and iPad):** everyone has two devices, one phone and one computer. A tablet is added only on
  request, approved by the admin, with its own key that signs in that tablet and nothing else (not a computer by
  QR, not the phone). (decided, not built)
- **Before real sign-ins and before production:** the security review of the QR route.

## Keeping this page true

When a design decision changes how people use the system, this page and the procedure it links are updated in the
same change, without waiting to be asked (see the [rules](README.md)).
