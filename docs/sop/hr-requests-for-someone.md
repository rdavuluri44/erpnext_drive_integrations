# HR's requests for other people

**Status:** decided (owner, 16 December 2026; #391, P283); the texts added after 16 December wait for the owner's
agreement · **Owner of this SOP:** HR · **Last reviewed:** 19 December 2026

The workflow and its rules are in the guide [HR's requests for other people](../guides/hr-requests.md); every text is in
[the texts](../guides/hr-requests-texts.md). The computer-side rules (kept on every path) are decided by the owner,
16 December 2026. Who approves (the person's approver on record, never the maker; HR when they have none) is decided by the owner,
16 December 2026, option (a) (P283).

## Purpose

Ask, for a person who cannot, for a day off for holiday work, on-duty or work-from-home days or a shift, so that
the person's approver on record decides it and the reason is kept.

## Who

- **HR** (HR Manager, HR User): asks, on the key phone. Every HR person needs an Employee record linked to their
  user (with their mail and mobile); without one the phone answers "Your user has no employee record. Ask HR."
  The link must be set by the HR Head or the admin: if the phone says "Your employee record's link must be set by the
  HR Head or the admin", the HR Head opens the person on the phone, taps "Link to this user again", checks the user,
  writes a reason and signs (or sets "User ID" again on the computer). Nobody's own link counts.
- **Before release and on the first day (owner's condition; guide section 4, "The first day after release"):**
  1. The owner names the HR Head's account in Phone App Settings.
  2. The owner's agent runs
     `bench --site <site> execute erpnext_drive_integrations.custom_hr.hr_requests.release_report` and gives the HR
     Head the lists.
  3. The admin, working as the Administrator, links the HR Head's own record (nobody's own link counts, so the HR Head
     cannot do their own).
  4. The HR Head links again on the phone, one signed action per record: first every approver in
     `approvers_refused`; then the HR people and admins in `untrusted_links` and `without_employee` (an account with no
     record first gets an Employee record whose User ID the HR Head or the admin sets); then the rest of
     `untrusted_links` and `unstamped_links`. `staff_untrusted_count` says how big the job is.
  5. The report is run again until those lists are empty, or each id left has a reason.
- **New joiners:** the HR Head or the admin sets a new joiner's User ID on their staff record (SOP
  [onboarding](onboarding-identity-and-biometrics.md)). If an ordinary HR user set it, the HR Head links it again on
  the phone; until then the joiner is refused on their own requests.
- **Linking again on the phone needs both** an account the owner named and an HR role (HR Manager or HR User). A named
  account without an HR role links on the computer: clear the User ID, save, set it again and save.
- **The owner names the trusted accounts** (Phone App Settings, "Accounts whose link of an Employee record to a user
  counts": the HR Head's account by name; the Administrator always counts). Roles do not make anyone trusted.
- **On the link page** the HR Head reads the linked account, "Counts now: yes/no", "Linked by", whether the account is
  enabled and its other staff records before signing; if
  the account is not the person's, they do not link it and ask the admin to correct the record's user.
- **Trust follows the owner's list and the account now:** when an HR Head leaves (account disabled) or the owner takes
  them off the list, the links they set stop counting. The owner names the new HR Head; the new HR Head runs the
  report (or asks the owner's agent) and links them again. Whether System Managers count as fully trusted is not
  decided (the owner has been asked); until then keep that role to the owner and the admin. Only the admin and the HR
  Head hold the Administrator login and the HR Head's API key. An account on the owner's list is neither renamed nor
  deleted until the owner takes it off the list.
- **The person's approver on record:** approves or rejects (leave approver for a day off for holiday work, shift
  request approver for on-duty or work-from-home days). Never the one who asked.
- **Another HR person:** approves or rejects a shift, or a request of a person with no approver on record. Their own
  staff record's link must count, for a shift too.
- **Withdraw and cancel:** only the HR person who asked withdraws a waiting request; only the one who decides it
  cancels an approved one. An HR Manager has no extra right here.

## When

A person asks HR (in person, by phone, in writing) to ask for one of these for them, or HR finds a waiting request.

## Steps

1. Open the person on the phone. If it says "This is your own record" or "This is the owner's record", stop: another HR
   person does it.
2. Under their requests tap "Ask for a day off for holiday work", "Ask for on-duty or work-from-home days" or "Give a
   shift". Choose the kind, the days (and a half day if needed) and write the reason, with where it came from (for
   example "Asked at the office, 16 Dec").
3. Sign with the fingerprint. Read the answer: "Request made. It waits for a decision."
4. Tell the person's approver (or, for a shift or when they have none, another HR person) it is waiting. They open "Requests waiting for a decision", read it and approve or reject it
   with a reason, signed.
5. To take one back: open it from the person's page, "Withdraw this request" (waiting: only if you asked for it) or
   "Cancel this request" (approved: only the one who decides it), with a reason.
6. A field worker gets no on-duty or work-from-home request here; use Attendance exceptions.

## Checks

- The answer says done (not "kept on this phone").
- A request that was rejected, withdrawn or cancelled shows that on its page with the reason.

## Record

The server writes each act with the reason in the Activity Log (`hr-phone: request ...`), and a rejected, withdrawn or
cancelled request keeps its reason as a Comment. Nothing else to write.

## When it goes wrong

- **"You may not act for this person."** HR cannot read that record in the company system; check the person exists and
  that HR has no "own Employee only" User Permission (guide, setup checklist 1).
- **"You asked for this, so another person decides it."** Ask their approver (or another HR person).
- **"This person's approver on record decides this request."** Tell their approver it is waiting. The phone shows this
  on the request's page before any fingerprint.
- **Their approver has no HR role** (for example a project manager): the app gives them the role Request Approver by
  itself (P291, guide section 4a), within a minute of the approver being set. If they are still refused, check that
  their user is enabled and has no HR role, then save the person's Employee record once (that starts the sync again);
  the Activity Log shows "approver role given: <user>".
- **"You are this person's only approver on record..."** Ask another HR person to make the request.
- **"Payroll for these days is done"**: the days are paid; the owner decides.
- **"This person already has such a request for these days"**: open their requests and use that one.
- **"This changed meanwhile"**: read the person again, then act on what is there.
- **"One of these days has no approved work-from-home request"**: the leave with work from home is approved first.
- **The person says they did not ask:** withdraw or cancel it with the reason, and tell the owner.
