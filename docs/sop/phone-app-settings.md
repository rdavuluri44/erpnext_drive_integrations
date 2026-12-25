# Change the phone app's settings

**Status:** draft, applies when built (P141) · **Owner of this SOP:** admin · **Last reviewed:** 1 December 2026

## Purpose

The phone app takes every operational number and choice from the server: which modules people see, lock times,
how dates and times are written, chat and mail choices, the automatic check-out, how old a location may be, and the
face numbers. A change reaches every phone at its next start, so a person decides it on purpose and checks it.

## Who

- **Admin** (System Manager): changes the settings.
- **Owner:** the security settings (marked "the owner only": the lock numbers, the photo size, the days a phone key
  may stay unused, the release's SHA-256, and the face numbers on Field Face Settings). The owner is named in the
  server's private site config `custom_hr_owners` (set on the server, never from the Desk) as
  `{"user": <ERP user>, "sub": <the sign-in service's subject>}`, holds the System Manager role, and must be signed in
  through the sign-in service (a password session is not the owner). Whoever administers the sign-in service can
  sign in as anyone, so is in effect the owner too: keep that role to the owner.
- **HR managers** can read the settings.

## When

When the organisation decides to work differently (a module for a role, a longer automatic check-out), never to get
around a refusal for one person.

## Steps

1. Open **Phone App Settings** in the Desk (`/app/phone-app-settings`). Every field says its default and its allowed
   range. The face numbers are on **Field Face Settings** (`/app/field-face-settings`).
2. Change the value. To give a role its own modules, add a row under **Modules by role** (the role and its modules,
   one per line). A person with several listed roles sees all their rows' modules together; a person with none of
   them sees the company-wide list.
3. Save. The page refuses a value outside its range and names the setting.
4. Open **Phone App Settings Version** and check that a new version was written with your change.
5. **Crash reports and Cockpit** (P150) have their own admin pages. **App Crash Settings:** days a report is kept
   (30; 7 to 180), largest report (64 KB; 8 to 256), reports one person may send in an hour (20; 1 to 120), the
   hourly number that raises "crashes are rising" (20; 5 to 1000), new kinds of crash alerted in an hour (5; 1 to 50).
   **Cockpit Settings:** which ERPNext Number Cards each role sees on the phone (defaults per role; untick the
   defaults to use your own table), and the short list of methods a Custom card may call (empty by default; only
   whitelisted GET methods outside `frappe.client`). Both pages log every change.

6. **The own-face hint** (`own_face_hint`, the owner only, default no; P349): yes offers "Looks like you" at one's own
   check-in. Each person is asked once on their phone; a yes downloads the face model and a sealed copy of their own
   face to that phone (never into backups). Turning it back to no stops new copies; each phone deletes its copy
   at the next start (the offer is gone). A new consent sentence is a code change (`own_face.CONSENT_VERSION`), and
   every phone asks again.

## Checks

- A new settings version exists, with the time and your name.
- On a phone: after the app's next start, the change shows (for example the module appears or disappears).
- The automatic check-out and the location's age apply to new check-ins and captures only: an open entry keeps the
  check-out time it got at its check-in.

## After an update of the server

An update may bring a new setting. Its box on a settings page that was saved before gets a value by itself, the one that
applies already, so nobody fills it by hand and nothing works differently. Two exceptions: in Outside Chat Settings an empty
start of the working hours gets 9 and an empty number of messages that go along with a move gets 10 (both counted as 0
before; if the saved working hours end at 9 or before, the start stays 0); and, rarely, if a number of Notification
Service Settings was stored as an empty text, the values saved on that page count again, not its defaults. This holds
for this page and eleven more of ours (which: `docs/decisions.md`, "An update leaves no settings box empty").

1. A settings page left open in the browser during the update: load it again before you save.
2. What was filled stands in the page's own history, below the form: Administrator changed the value of ... **by an
   update**. It shows the first three settings; click the line for all of them. If it names some as **not the default**,
   look at those: nobody may ever have chosen that 0. The history below the form holds the last ten changes; older ones are
   in the list **Version** (System Manager).
3. An entry "...: empty boxes not filled" in the **Error Log** is a fault: that page was left as it was. Tell whoever
   maintains the server.

## Record

Frappe's version history (who, what, when) and the numbered settings versions, which are never changed or deleted.
Note why a security setting was changed in the private records.

## When it goes wrong

- Set the value back to the earlier one (the settings version shows what it was) and save. The phones take it at
  their next start.
- **A critical admin alert "A security setting was changed outside its page"** (raised by the hourly check; the
  owner gets a notice and a mail too): someone wrote a security value without the page. It is not used, and the page
  refuses other saves ("a security setting was changed outside this page; only the owner can confirm or restore it")
  until it is back to the newest version's value. Find out who (the database and server logs), tell the owner, and have the owner save the page with
  the right value. The alert closes by itself at the next hourly check.
- **An admin alert "Server scripts are switched on"** (hourly): scripts can change records around their pages.
  Switch them off (`server_script_enabled`) unless the owner decided otherwise.
- **An admin alert "A phone app setting is out of range":** a stored value is outside its range, so its default
  applies. Open the page, correct it and save.

## Private companion

Who is listed in `custom_hr_owners` on each server.
