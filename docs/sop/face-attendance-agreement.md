# Face attendance agreement

**Status:** **version 5, APPROVED by the owner on 7 December 2026, in force from its release** (P172). Version 5
changes who holds a locked copy and who registers faces, what happens to a copy on a phone that is out of contact, how
a wrong face is put right, and that the registered template is not replaced by the self-update photos; it is marked
"new in version 5" below. Version 4 (2 December 2026) applies until version 5 is released. Version 4 added the face's use
for re-keying the phone app and for photo self check-in from the person's own key phone, and the person's
accountability for what is done with their key ("new in version 4"). Version 3 (30 November 2026, P95, P135) was
superseded on 2 December 2026. `<Company>` and the contact details are filled in from the private companion;
translations are listed there.

**Version:** 2026-12-5 (in force from its release; approved 7 December 2026). Version 4 was 2026-12-4, in force from 2 December 2026. Version 3 was 2026-11-3, superseded on 2 December 2026. The version and the language shown are recorded with every
acceptance; every translation of a version carries the same version.

---

## Face attendance at <Company> sites

This agreement is shown in English. If you prefer, choose another language and read it in that language, or ask
someone to read it to you, before you accept it. If a translation and the English differ, the English version
applies.

**What face attendance is.** At your sites, your supervisor marks your attendance by taking a photograph of your
face. To recognise you, we record your face once, from several sides (front, left, right, up, down).

**It is part of your employment.** Face attendance is how attendance is taken at <Company> sites. It is part of your
employment contract and a condition of working at these sites. It ends when your employment ends.

**What we keep, and where.**
- We do **not** keep the photographs taken to register your face. The system turns them into a set of numbers (a
  "face template") that describes your face. No person, not even an administrator, can see your face from it.
- The template is kept locked (encrypted) on <Company>'s own server.
- Most sites have no signal, so a locked copy is also kept on the phones of the people who take field attendance
  or register faces at your sites (supervisors, engineers, HR and the admin; new in version 5). It can only be opened
  by the app on that phone, with that person's fingerprint. Those phones must pass a hardware check; a phone that fails
  it gets no face data. The copy is wiped when the person signs out or loses that role. If the phone has had no contact
  with the server for some days, the copy is hidden and locked until the phone is in contact again (new in version 5).
- When your supervisor takes your attendance photo, the phone compares it with the registered faces and shows your
  name. When the phone is back online, the server checks every photo again.
- The attendance photo itself is kept with your attendance record, as it is today.
- Your face template may be kept up to date from your own attendance photos that the server is sure are you (for
  example as your beard or hair changes). The template made when you registered is never replaced by these photos (new in version 5).

**Your own check-in and your app key (new in version 4).**
- You check in each working day with your own phone, by taking a photo of your face in the app. The photo is
  compared with your registered face on the server.
- Your phone holds your personal sign-in key for the company's app, used with your fingerprint. If a new
  fingerprint is added to your phone, the key stops working, and a new key is made only after a live check of
  your face against your registered face and your project manager's confirmation.
- Everything done in the company's systems with your key is treated as done by you. Do not let anyone else use
  your phone, your fingerprint or your sign-in; sharing them is a disciplinary matter.

**Why.** To record attendance quickly and correctly at sites, also without signal, and to stop attendance being
marked for someone who is not there.

**How long.** Until your employment ends. Then your face template is deleted permanently, on the server and on every
phone. If your registered face turns out to be wrong, you are registered again and the new face replaces it (new in
version 5). We keep a record that you accepted this, and
when the face was deleted and why.

**Your rights.**
- You can ask HR what we hold about you, and ask us to correct it.
- If your face is not recognised well, your supervisor can ask for your face to be registered again; the project
  manager approves it.
- Questions or complaints: <Company>'s contact for personal data, `<contact>`. You may also complain to the Data
  Protection Board of India.

**Your acceptance.** By ticking "I accept", I confirm that:
- the person registering me (HR or the admin; new in version 5) explained these terms to me in
  a language I understand, and I could ask questions and they were answered;
- I understand that face attendance is part of my employment, and I accept that my face is recorded and kept for
  attendance as described above.

[ ] I accept (ticked by the worker)  ·  Language I read it in (chosen by the worker; English unless they chose
another)  ·  Date and time (recorded by the system)  ·  Registered by (HR or the admin; recorded by the
system)  ·  Identity document checked (recorded by the system)

---

## Proposed for version 6 (P288; not in force; for the owner and the lawyer)

The owner chose site fence entry and exit times as evidence for a missed check-in on 17 December 2026 ("fence crossing
is better. go!"). Version 6 is version 5 with one more paragraph under "Your own check-in and your app key". The owner
approves the text and sets the version on the server (site config `custom_hr_face` -> `agreement` -> `version`, written
YYYY-MM-N, N = the version number, for example 2026-12-6; the fence times need N of 6 or more); the owner's switch
`fence_times` (Phone App Settings) stays no until then.

> **Site entry and exit times (new in version 6).** If you check yourself in, the app on your own phone records only
> the times your phone enters and leaves the area of your own site, during your shift. These times are recorded only
> to support your claim if you forget to check in, and they are kept for 45 days. Your route and where you go
> outside the site are never recorded. You can switch this off by not allowing location "all the time" on your phone;
> then nothing is recorded.

Points for the lawyer: the times are personal data used only for the person's own missed-attendance claim (the
employment purposes as for the rest of the agreement); the approver sees them only for a claimed day; "45 days" is the
default of the admin setting `fence_keep_days` (at most 90), so the text must change if the owner sets another value.

## Notes (not part of the text)

- Legal basis (owner, 30 November 2026): face attendance is part of attendance and a precondition of the employment
  (the employment purposes in section 7 of the DPDP Act). The worker is still told in full and accepts the text at
  registration, and the acceptance is recorded. There is no withdrawal by the worker and no removal of a face by
  hand: a face is deleted only when the employee is set to Left ("Employment ended"). A wrong face is put right by
  re-registration, and the new face replaces it (owner, 1 December 2026, P159; version 5).
- Corrected 2 December 2026, the day of approval, by the owner (D3: ordinary staff phones hold no face data): "is
  compared with your registered face, here and again on the server" became "is compared with your registered face on
  the server". The version (then 2026-12-4) and its approval were unchanged.
- Version 5 (approved by the owner on 7 December 2026, P172; in force from its release, version 4 until then): the five
  sentences of the developer's pull request on the registration (who holds a copy and who registers; the template not
  replaced by the self-update photos; a wrong face put right by re-registration; no removal by hand), and the P158
  rule that a phone out of contact for some days hides and locks its copy and does not wipe it (owner, 6 December 2026).
  A person who accepted version 4 accepts version 5 at their next registration or re-registration, or when HR asks;
  the server checks the version only when an acceptance is recorded.
- Version 4 (approved by the owner and in force from 2 December 2026, P172; version 3 superseded that day): adds the face for self check-in and re-keying, and accountability for
  the key. A person who accepted version 3 accepts version 4 at their next re-key, re-registration, or when HR asks.
- Earlier versions: draft 1 (26 November) and draft 2 (27 November) asked for consent that could be withdrawn and
  kept the template on the server only. Version 3 replaces them. A worker registered under draft 2 accepts version 3
  at their next registration or re-registration, or when HR asks them to; the app shows the version the server
  gives (site config `custom_hr_face` -> `agreement`).
- Languages (owner, 27 November 2026): **English by default**; the worker may choose to read a translation in the
  language of their choice, and the language they read is recorded. This fits DPDP's choice of English or a
  language of the Eighth Schedule. The proposed list and the translator are in the private companion; each
  translation is checked by translating it back. **If a translation and the English differ, the English version
  governs** (owner, 27 November 2026); the text says so to the worker.
- Explanation in the worker's language (owner, 27 November 2026): ticking "I accept" also confirms that the person
  registering them explained the terms in a language they understand. The system records who registered and the
  language, which backs the statement up.
- Retention of the acceptance record after the face is deleted: proposed **3 years** (to answer a later dispute).
- Attendance photographs are already kept today with each attendance entry; their retention is a separate
  point.
