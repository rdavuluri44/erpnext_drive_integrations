# Check in and out yourself

**Status:** in use on the test site; production with the first release · **Owner of this SOP:** HR · **Last
reviewed:** 2 December 2026 (check-in without a location)

## Purpose

Staff with a login check themselves in and out with the phone app at their own site. The server checks the place,
the time and the person; the site's project manager approves, as for team attendance (owner, 22 November 2026: one
attendance path, every attendance approved). Frappe HR's own check-in is kept off for our sites, so there is one way
to record a day.

## Who

- **Every employee with a login** who belongs to a site (as a worker, supervisor, engineer, HR Exec or project
  manager). HR and the admin may use the app without an Employee record; they have no own check-in (P158).
- **Project manager** of the site: approves the others' check-ins.
- **HR Head** (or whom the approval screen names): confirms a **project manager's own** check-in or check-out away from
  the site.
- **The project manager or the HR Head** (as the approval screen names, `no_location_review_approver`): reviews a
  **no-location review** (below). Never the person it is about.
- **Admin:** marks a site **Poor GPS site** ([project setup](field-project-setup.md), step 9).

## When

At the start and at the end of each working day.

## Steps

1. Open the app at the site and tap **Check in**. The server chooses the shift from the time: the running shift, from
   two hours before a shift starts that shift, and between shifts the next one (owner, 29 November 2026). You do not
   choose it.
2. The phone sends your location and, where the site asks for it, a **selfie**:
   - **"Own check-in without a selfie"** is a site setting, off by default, so every site keeps the selfie until the
     admin ticks it (owner, 29 November 2026). **The selfie stays, as this site setting, until the phone's
     fingerprint sign-in (P82) is built** (owner, 1 December 2026, "as recommended"); only then does the plan of
     26 November 2026 to replace it by the fingerprint apply.
   - **"Face check at own check-in"** (`own_checkin_face`: Not required, the default; or Required): where it is
     required, the selfie must match your own registered face on the server (owner, 1 December 2026). It is the only
     face switch an admin sets; team marking is always by face.
3. **Inside the site's fence**, the check-in is recorded and goes to the project manager. At a site set to need no
   approval (for example head office), an online check-in inside the fence becomes HR attendance at once; an offline
   one still goes to the project manager.
4. **No location at all** (owner, 2 December 2026):
   - **Only at a site the admin marked "Poor GPS site"** (a tunnel, a deep basement). At every other site the app
     says **"Turn on location to check in"** and the server refuses it (`location_needed`), for everyone, a project
     manager included; the same for the check-out. Why: anyone can switch location off or deny it to the app, so a
     check-in without a location would let a person check in from home; the fence would rest on the phone.
   - **At a Poor GPS site** the selfie is always taken and checked against your own registered face, with the live
     check, whatever the site's selfie and face settings say. Without a registered face it is refused: ask the HR
     Exec. The check-in is marked "Checked in without a location", no coordinates are kept, and it always goes to an
     approver, even at a site that needs no approval.
   - **Counted over a rolling 7 days.** When a person's days with an own check-in or check-out without a location (a day once) reach the admin's number
     (Field Attendance Exception Settings, default 3), a **no-location review** opens for the project manager or the
     HR Head (as the approval screen says), at most once per person in 7 days, so a pattern is seen, not only one
     day at a time. The reviewer finds the cause and records what was done, as for any
     [attendance exception](attendance-exception-review.md).
5. **Outside the fence** you are refused (`outside_fence`), except a project manager at their own site (below).
6. **A location the phone marks as made up** is refused (`mock_location`), for check-in and check-out, and the
   project manager and the admin are told. Never use a location app.
7. **Offline:** a check-in made without a signal carries the phone's clock and its difference to the server's; it
   is accepted for at most one day and is marked for the approver.
8. At the end of the day tap **Check out** (inside the fence, the same rules; without a location only at a Poor GPS
   site, with no selfie, and it counts towards the 7-day no-location review like a check-in without a location:
   owner, 2 December 2026, so the check-out stays quick and a pattern still shows). A day left open is closed automatically at the set time.

## A project manager's own check-in and check-out

Owner, 1 December 2026: a project manager goes out on official work.
- **Inside the fence, online, with no clash** with HR attendance made elsewhere: it becomes HR attendance at once,
  approved by nobody else (owner, 25 November 2026).
- **Outside the fence, or without a location** (without a location only at a Poor GPS site, with the face check, as
  in step 4; the owner confirmed on 2 December 2026 that this rule holds for a project manager too: away from the
  site they keep their location on): accepted, marked **Needs HR's confirmation**, never approved
  automatically and never sent to the site's other approvers. The **HR Head** (or whom Field Approval Settings names)
  confirms or rejects it ([attendance approval](attendance-approval.md)). The check-out away from the site is treated
  the same way (owner, 1 December 2026). A project manager never confirms their own.

## Checks

- The app said "Checked in" with the right site and shift.
- At the end of the day, "Checked out".

## Record

The system keeps the place (or "no location"), the times, the selfie where the site asks for one, the app version,
who approved or confirmed it and when.

## When it goes wrong

- **"Outside the site's area":** move inside the site and try again; if the fence is wrong, tell the admin.
- **"Turn on location to check in"** (`location_needed`): switch location on and allow the app to use it. If the site
  really gets no location fix anywhere, the project manager asks the admin to mark it a Poor GPS site.
- **"Location not accurate" or "too old":** wait in the open for the phone to find its place and try again.
- **"Already checked in":** you are; check **My attendance**.
- **A check-in returned before 1 December 2026** can still be corrected on the same entry (`self_correct`); nothing is
  returned any more. A rejected check-in is final.
- **Your face is not recognised** where the site requires it: tell the HR Exec, who registers it again.

## Private companion

Sites and their fences are in the private operations repository.
