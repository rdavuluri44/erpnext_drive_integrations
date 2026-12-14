# Review a rejected attendance (attendance exception)

**Status:** draft, applies when built (P156, P159) · **Owner of this SOP:** HR · **Last reviewed:** 1 December 2026

## Purpose

A rejected attendance means something went wrong somewhere: the supervisor marked the wrong person or the wrong
day, the process let it happen (an unclear shift list, a worker on two sites), or something technical failed (a
phone clock, a location, a face check). When the project manager rejects, the system opens one **attendance
exception** for the entry (owner, 1 December 2026). Since P159 the **project manager** reviews it (in matters of
attendance the project manager is the only authority), finds the cause and records what was done, so the same lapse
does not repeat. Without this review a rejection only takes a day's pay away and teaches nobody
anything.

The system also opens a **supervisor review** exception when a supervisor marked many workers by hand in a rolling
seven days (at most one per supervisor in seven days). It names the supervisor, the site, the seven days and the
counts, and is reviewed the same way.

Since 2 December 2026 (owner) it also opens a **no-location review** when a person's days with an own check-in or check-out without a location (a day once)
reach the admin's number in a rolling seven days (Field Attendance Exception Settings, default 3; at most one per
person in seven days). It names the person, the site, the seven days and the count. The reviewer looks at those
check-ins (their selfies were checked against the person's face) and asks why there was no location: a site that
really gets no fix, a phone setting, or a person avoiding the fence. It is reviewed and closed the same way.

## Who

- **Project manager** of the site: reviews and closes a **rejection's** exception, the one who rejected included
  (owner, 1 December 2026: "in the matters of attendance, PM is the only authority"; P159).
- **A supervisor review:** whom the approval screen (Field Approval Settings) names; by default **either** the
  project manager or the **HR Head** (HR Manager).
- **A no-location review:** the same way, by whom the approval screen names for it (default either); never the
  person it is about. When that leaves nobody (the site's only project manager under review, the item set to
  "Project manager"), the **HR Head** reviews it; the same for a supervisor review.
- **HR Exec** of the project, or the **HR Head:** record the corrected day's attendance by hand when the worker did
  work (step 6); a project manager never records it, they link it. They see the exceptions of their projects.
- **Admin:** sees every exception, reviews none.
- **Supervisor or engineer** who marked the entry, or the supervisor under review: answers questions; cannot review
  it.
- Nobody reviews an exception about their own attendance or their own marking. Who reviews is no setting any more
  (the former review roles are gone).

## When

- As soon as one appears: the reviewers (a rejection: the site's project managers, and its HR Exec, who may have
  to record a day; a supervisor review: whom the approval screen names) get a notice in the bell and an item in
  their Inbox ("Attendance waiting"); the admin's alert inbox carries it too.
- An exception still open after the days set in **Field Attendance Exception Settings** (3 by default) is reminded
  of, and again every so many days until it is closed.
- Aim to close each exception within that time.

## Steps

1. Open it: Desk, **Field Attendance Exception** (filter by kind, site, cause or state), or the Inbox item, or the
   app.
2. Set **State** to **Under review** when you start (saving a cause or a note does this by itself).
3. For a **rejection**, look at the rejected entry (the link on the exception; for a rejected face capture, the
   capture's photo on the exception page in the app, on the key phone, while the exception is open): the photograph, the place and its
   accuracy, the times, whether it was captured offline, how the worker was chosen (face match, picked, by hand)
   and the face score, the engineer's flag if any, and the project manager's remark if they wrote one (a rejection
   needs no reason). For a **supervisor review**, look at the supervisor's team marks in those seven days: which
   workers were marked by hand, and why (no registered face, a phone problem, a face that does not match).
4. For a supervisor review, ask the project manager what they saw; for a rejection, ask the person who marked it
   what happened. Keep it factual.
5. Decide the **Cause**:
   - **Supervisor**: the person who marked it made the mistake (wrong worker, worker not there, wrong shift);
   - **Process**: the way we work allowed it (assignment lists, shift plans, unclear instructions);
   - **Technical**: the phone, the app, the location or the face check failed;
   - **Other**: none of these; say what in the action taken.
6. Write the **Action taken**: what was done so it does not repeat (a talk with the supervisor, training, a change
   to the assignment, a bug report with its number, a phone replaced). At most 2,000 characters.
   - **If the worker did work** (a rejection only): a rejected day is not counted by the system. The project
     manager asks the **HR Exec** (or the HR Head) to record the attendance in HR's own **Attendance** screen
     (employee, the same date, status, and the reason in its remarks), while the exception is still open; a project
     manager never records it. The project manager then links it on the exception (**Attendance recorded by HR**)
     and writes **Why it was recorded** (at most 500 characters). The system checks that it is the same employee and
     date and not cancelled; it never creates attendance itself. **On the phone** (P243, only while the owner's
     setting `exception_record_day_on_phone` is yes; no by default): the HR Exec or HR Head may instead record the
     day (Present or Half Day) or link one already recorded on the exception page in the app, with the reason, on the
     key phone; it is linked at once and the project manager still reviews and closes.
   - **If an approved day was wrong** (the worker was not there, or the hours were wrong; owner, 1 December 2026,
     "as recommended"; to be in place before the pilot, P24): **HR cancels** the day's HR attendance in HR's own
     **Attendance** screen, with the reason in its remarks, and records it through an attendance exception for that
     entry (cause, action taken, the cancelled attendance linked), so every correction of an approved day has a
     record. A project manager never cancels or edits attendance; they open the exception.
7. Set **State** to **Closed** and save. Closing needs a cause and the action taken; **a closed exception is final**.

## Checks

- No exception stays open past the reminder without a note in "Action taken" on what is being done.
- The same supervisor, site or cause coming back is raised with the project manager and the admin (look at the
  list grouped by cause and site once a month).
- Nothing in the action taken that belongs in a personnel file only (health, private matters).

## Record

The exception keeps who rejected, when, the remark, the cause, the action taken, who reviewed it and when; every
change is in its version history. The admin alert is resolved and the Inbox items close when it is closed.

## When it goes wrong

- **You marked the entry yourself, or it is your own attendance, or the supervisor review is about you:** the
  system will not let you review it; another project manager of the site (for a rejection) or the other approver the
  approval screen allows (for a supervisor review) does.
- **The rejection itself was a mistake:** record it (cause "Process" or "Other", and what happened), have HR record
  the day in the Attendance screen and link it as in step 6, before closing the exception.
- **The Attendance screen refuses the day:** the exception is closed, or it is for another employee or date, or the
  person recording it is no HR Exec of the project nor the HR Head, or marked it, or is a project manager. The HR
  Exec or the HR Head records it while the exception is open.
- **An exception was closed with the wrong cause:** it cannot be reopened. Write to the admin; they note the
  correction in the private records.
- **Nobody receives the notices:** check that the site has an enabled project manager (a rejection) and, for a
  supervisor review, what **Field Approval Settings** names and that an enabled HR Head exists if it names the HR
  Head.

## Private companion

Who is the project manager, HR Exec and HR Head at each project is in the private operations repository.
