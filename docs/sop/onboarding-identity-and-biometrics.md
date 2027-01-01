# Onboarding to UNformat ERP: phone sign-up, identity check, biometrics and re-onboarding

**Status:** the server side is built (P82, on test from 2 December 2026; the re-key, P172, built for test on
2 December 2026); it applies to real people when the phone app's key and the sign-in service's enrolment flow are
released with it · **Owner of this SOP:** HR · **Last reviewed:** 19 December 2026

## Purpose

A sign-in key in UNformat ERP cannot be shared or copied, but it accepts **every** fingerprint and strong face
enrolled on the phone, and the system cannot see who the person really is. Two checks therefore stay with people:
that the person is who they say they are, and that only their own fingerprints and face are on the phone. If they
are skipped, a family member, a colleague or an impostor can sign in as the employee. Nothing is ever issued on a
message, a mail or a call: always the person and their phone in front of the project manager.

## Who

- **Employee:** asks for access in the app and keeps their phone with them for the identity check.
- **Project manager** of the employee's site (the site's member list, "Approver"): checks the identity in person.
  When the employee has no project manager (office staff, or the employee is their site's only project manager), the
  **HR Head** does it. Never the employee themselves.
- **Admin** (System Manager): approves, after the identity check. Never the employee, and never the person who
  checked the identity: two different people decide.

## When

- A new employee needs the app.
- **Re-key** (P172, owner, 2 December 2026; it replaces "the same steps again"): an employee who **had** a key and lost
  it: a fingerprint was added to the phone (which destroys the key), the app erased the key (5 wrong fingerprints in a
  row), the sign-in server removed a key not used for 7 days (after leave or illness), or a new, lost or replacement
  phone. The steps are under "Re-key" below; the old key is removed when the new one enrols. The full steps 1 to 7
  stay open to them as the stricter way (for example when their face is not recognised). A re-key is only for an
  employee whose earlier key came through this sign-up (an Enrolled request); a key made any other way (for example by
  a sign-in administrator) needs steps 1 to 7.

## Steps

1. **The employee asks.** They install UNformat ERP, open **Request access** and enter their full name as on their
   identity document (first name required, surname optional), their work mail address (it becomes their user name)
   and mobile number, and take a face photo. The app refuses phones without a strong (Class 3) fingerprint sensor or
   strong face unlock. Before sending, the app shows the confirmation text below; the employee confirms it with their
   own fingerprint. *(The 6-digit codes by mail and over WhatsApp to prove the address and the number, decided on
   27 November 2026, are not built yet; the WhatsApp code waits for P04.)*
2. **The app shows a 6-digit check code.** The employee goes to their project manager with the phone. The request
   reaches the project manager's Inbox ("sign-up waiting"), and the employee gets a mail at their own address on
   record saying that ERP Mobile was asked for on their account.
3. **The project manager meets the employee in person** and compares them with an **original** identity document:
   Aadhaar, PAN card, driving licence, voter ID, passport or company ID card. The name and the face photo in the
   request must match the person and the document. Photocopies, photos of a document and a document of someone else
   are not accepted. Compare the date of birth with the employee record as well: nobody under 18 is approved
   ([nobody under 18](nobody-under-18.md)).
4. **The phone's fingerprints and faces, together.** On the employee's phone, open the phone's own security settings
   and list the enrolled fingerprints and faces. **Remove every one that is not the employee's** (family members, a
   previous owner). If the employee will not remove them, stop: refuse the request.
5. **The project manager confirms** in their own app: they type in the **check code shown on the employee's phone**
   (this proves it is the phone that asked), choose the type of document they checked (never its number), and tick
   that the phone's list was checked. The face photo is deleted at that moment.
6. **The admin approves** (in the Inbox of the app, or in the Desk: Phone Sign-up Request, **Approve**). The admin
   checks that the identity was confirmed by the right project manager and that the account shown is the
   employee's own. The employee gets a mail that a phone was approved. The approval lets that phone, and only that
   phone, fetch a single-use invitation, valid for a day by default; nobody else can see or copy the link.
7. **The app creates the key** in the phone's secure hardware when it next checks (it does so by itself while the
   screen is open) and signs the employee in. The request shows **Enrolled**. What the sign-in service checks, and what to
   do when it refuses a phone: [the phone's key](phone-key.md) (A18).

## Re-key (a fingerprint added, a new phone, a lost key)

Online only and decided by the server; never decided on the phone alone, never offline (P172, owner, 2 December
2026).

1. **The employee asks in the app** ("I need a new key"): their work mail address and mobile number, why (a
   fingerprint was added, a new phone, a lost key), and the confirmation text below with their own fingerprint. The
   app shows "check your face". The employee gets a mail at their own address on record.
2. **The live face check:** the app shows the cue the server sent (turn your head left, or right). The employee
   takes a straight photo and one following the cue, without a helmet or mask, in good light. The server checks both
   are a live face, that the head turned as asked, and that the face matches the one **registered at enrolment**
   (never later self-updates), at a stricter line than everyday attendance.
3. **The project manager confirms** in their app (Inbox, "sign-up waiting", **Confirm re-key**). Before confirming,
   they speak to the employee: for an added fingerprint, **why** it was added; a fingerprint that is not the
   employee's is removed from the phone first. They see the straight photo the employee took (deleted at the
   decision); a photo of a photo or of someone else is refused. When the project manager is not available (the
   employee has none, or no decision within a day, the setting `rekey_fallback_hours`), the employee's **line
   manager** or the **HR Head** is told and confirms instead; the request records who and as what. Nobody confirms
   their own re-key.
4. **The app makes the new key** with the employee's fingerprint when it next checks; the request shows **Enrolled**,
   and the old key is removed ("by the enrolment flow", or "by the ERP").

For a lost or stolen phone, the employee first tells the admin, who removes the key and ends the sessions at once;
then the new phone re-keys as above.

**When the re-key goes wrong:**
- **Face not recognised** (helmet, mask, injury, poor light): try again in good light. After 5 failed checks in a day
  (the setting `rekey_face_tries_day`) the checks stop until tomorrow, the employee gets a mail, the admin is alerted, and the project manager and HR register the
  face again in person, as at enrolment (or the employee goes through steps 1 to 7).
- **"The movement was not followed":** ask for a new cue and turn the head clearly, as shown.
- **The project manager is not available:** after a day without their decision (or at once when the employee has
  none), the line manager or the HR Head is told and confirms; the record says who.
- **Several re-keys** (two within 90 days, the settings `rekeys_before_hr_alert` and `rekey_window_days`): the HR Head
  is told and reviews the record with the employee; sharing a phone or a fingerprint is a disciplinary matter.
- **A re-key the employee did not ask for** (the mail): they tell HR at once; HR tells the project manager and the
  admin, who refuse it.

## Checks

- Original identity document seen, matching the person, the name and the photo in the request.
- No fingerprint or face on the phone other than the employee's.
- The check code typed in is the one on the employee's phone.
- Two different people: the project manager (or HR Head) and the admin; neither is the employee.
- After the approval, the employee can sign in to the app with their fingerprint.

## Record

The system records, on the **Phone Sign-up Request** (read-only in the Desk, never deleted; it is the record of who
approved a phone):
- what the employee entered (name, mail address, mobile number), the employee and user it was matched to, and when;
- the confirmation text version the employee confirmed with their fingerprint (decided 1 December 2026: in the app,
  not on paper);
- who checked the identity and when, the **type** of document, and that the phone's list was checked;
- who approved and when; for a replacement, the old keys and how they were removed; or who refused and why, or why
  it expired;
- for a re-key: why, the cue the server asked for, the face scores against the registered face, the live chance, the
  measured head turn, when the face check passed, and who confirmed it, as what (project manager, line manager or HR
  Head) and when. The straight photo is kept only until the decision (for the one who confirms); the cue photo is
  never kept.

**Not kept:** no copy of the identity document, no document number, and no face photo after the identity check (a
refusal or an expiry deletes it too). Until then the photo is not a file in the business system: nobody, an admin
included, can download it; only the one who confirms sees it, in the app on their key phone, and each view is logged
(P229). The check code is kept only as a keyed fingerprint, so nobody who can read the
request can confirm without the phone.

### Confirmation text (draft 1, 26 November 2026)

> I confirm that the only fingerprints and face enrolled on this phone are my own, that I removed any others before
> this onboarding, and that I will not let anyone else add theirs. I understand that adding another fingerprint or
> face makes the app delete my sign-in key, and that I then have to be onboarded again.

## When it goes wrong

- **Identity doubtful**, or the employee refuses step 4: refuse the request with the reason and tell HR.
- **The check code is wrong:** read it again from the employee's phone. After 5 wrong codes (the setting
  `check_code_tries`) the request is refused; the employee asks again.
- **The request does not reach the project manager:** the employee is not on a site's member list (or has no
  project manager); HR adds them to their site, or the HR Head checks the identity. The admin gets an alert when a
  request has nobody to check it.
- **The admin cannot approve:**
  - "no account in the business system yet" (`no_erp_user`): HR makes the employee's user (the full mail address);
    the **HR Head** links it (an administrator's record: the owner; until 27 December 2026 also the admin, working as the Administrator) to the employee record ("User ID"), then the
    admin approves. An HR Exec cannot set it (`owner_only`). A link an HR user set before that day does not count for HR's requests (#391): that
    person is refused on their own requests until the HR Head links it again (SOP [HR's requests for other people](hr-requests-for-someone.md)).
  - "the sign-in service is not set up" or "did not make the invitation": tell the operator; nothing was approved.
- **An office worker has no account yet** (an HR Exec cannot set "User ID", and an active employee without one counts as a field worker, who needs a
  site and a supervisor):
  1. The HR Exec saves the employee with the status **Inactive**, "User ID" empty and the work mail in "Company Email", and tells the HR Head.
  2. The HR Head opens the employee, sets "User ID" and the status **Active**, and saves once. Many at once: Data Import (update; columns ID, User ID and Status).
  3. Leave, shifts and pay are entered after that; Frappe HR takes none for an inactive employee.
- **The link was lost** (the app never got it, for example the network dropped): the app fetches it once more by
  itself within 10 minutes (the setting `link_refetch_minutes`); after that, the admin approves the same request
  again, which replaces the invitation, and the app gets the new one.
- **The key was made but no answer came** (P395): the app asks again by itself for a short time. If it still says that no
  answer came back, the employee taps **Make my key** when there is signal. If the page then says "This phone made a key
  for ..." with their own mail address, they tap **Sign in with fingerprint**. They do not tap Request access,
  I had the app before or Start again first: each can delete the key, and an admin must then approve again.
- **Too late:** a request not decided within 3 days, or an invitation not used within a day (the settings), expires;
  the employee asks again.
- **The employee left** before the phone enrolled: the request expires by itself and no link is handed.
- **Two requests for one person:** approving one closes the others (one phone per person).
- **The employee gets a mail about a sign-up they did not ask for:** they tell HR at once; HR tells the project
  manager and the admin, who refuse the request. Nobody approves a request the employee did not make in front of the
  project manager.
- **"The account changed"** (`account_changed`): the employee record was linked to another account after the
  identity check, or the new account does not carry the employee's mail address. HR checks the record; the employee
  asks again.
- **A refused request still shows "waiting" in the app:** on purpose (the app does not say "refused" before the
  identity check, so nobody can find out who works here); the project manager tells the employee in person.
- **An old key could not be removed** (an admin alert): the admin removes it in the sign-in service.
- **The phone has no strong sensor:** the employee needs another phone; tell HR.
- **After 5 wrong fingerprints the key is erased:** the employee starts again at step 1 (common with wet, dusty or
  cut fingers; dry the finger and the sensor first).
- **Back after more than 7 days away:** the key was removed by the sign-in server; the app says so. Onboard again
  from step 1; plan it for the first day back.
- **Phone lost or stolen:** the employee tells the admin at once; the admin removes the key and ends the sessions,
  then re-onboarding.

## Private companion

None needed: this procedure names roles only.
