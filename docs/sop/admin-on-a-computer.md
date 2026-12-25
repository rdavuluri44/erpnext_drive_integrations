# Admin work on a computer

*Draft, applies when built (P364): the server part, the computer's page and the phone's part are there (see "On the phone"
below).*

**Purpose:** let an admin read the admin lists and prepare a settings change at a desk, while every change is still
confirmed on the admin's own key phone.

**Who:** the admin; the owner (the minutes a code works, and every "Not me").

**When:** a setting is easier to look up or type at a desk; the phone alone works as before.

## Changing a setting
1. Sign in on your own computer and open `/admin-computer` on the ERP's address.
2. Pick the setting (in the [admin console](../guides/admin-board.md) "Change it with your key phone" opens this page with the
   new value filled in), press Change, type the new value and the reason, and press Show the code. A QR code appears. Nothing
   is changed yet. One change at a time: Cancel stops it.
3. On your key phone, open the app and scan the code.
4. Read the phone, not the computer: the setting, "now", "after", the reason and when the computer was signed in.
5. Right? Confirm with your fingerprint. Not right, or you did not start it? Tap "Not me".
6. The computer says that the change is saved.

The code works for a few minutes (`computer_change_minutes`, 5 by default, 2 to 10, set by the owner) and once. You must
have checked in today, as for every approval.

## On the phone
1. More, Admin, "Confirm a change from the computer" (also on the admin's start page, under Settings). The row is there only
   on your key phone.
2. Point the camera at the code on the computer.
3. Read "Change this setting?": the setting, Now, After, the reason typed on the computer, and when it was started on which
   computer sign-in.
4. "Confirm with fingerprint", or "Not me". After "Not me" tap "End all other sign-ins" if you do not know who was at the
   computer.
5. It needs signal the whole time. Stay on the page until it is answered ("Saved.", or "Stopped." after "Not me"): after
   "No answer yet" it asks again by itself, but only while the page is open. For a change it stops asking when the code's
   time is over and says "No answer yet. Look on the computer if it was saved, or tap Try again.": do one of the two, "Try
   again" once there is signal.

## Rules
- The values leave the screen after 5 minutes without use; Show again brings them back. Sign out all the same.
- Never scan a code somebody sends you or shows you on another computer. A code from another person's account is refused
  on your phone, and the try is written down.
- Sign out when you leave the computer. Somebody at an open computer can read the lists and start a change; a change
  started this way is saved only with your fingerprint on your phone. **But the ordinary settings pages of the ERP (the
  Desk) can still be opened and saved from that computer without the phone, until the last part of P364 closes them.**
- Security settings are only shown. The owner changes them where they are changed today.

## What is recorded
Each saved change: who, what, when, the computer sign-in it was started from and the phone sign-in that confirmed it
(Activity Log, subject `admin-phone: setting ...`, and the list Computer Change Request). Each "Not me" and each try with
another person's phone: Activity Log, subject `computer-change: ...` (the same person trying the same code again is
written once an hour).

## When it goes wrong
- **"No answer. Nothing was changed. Try again.":** the list was not read or the change was not started. Press the button again.
- **"The company system could not answer just now. Try again later.":** a change was waiting or just saved. Look on your phone,
  or read the setting again, before you start it once more.
- **"This page needs JavaScript. Switch it on in the browser.":** switch it on in the browser's settings and open the page again.
- **"This code does not work any more":** it was used, cancelled or too old. Show a new code on the computer.
- **"The computer was signed out":** sign in there again and start again.
- **"This is not a code for a change":** you scanned another code, for example a sign-in code. On the computer, open the
  settings page and press Show the code.
- **"Another person's account started this change":** nothing was changed. Do not confirm for others; ask who showed you the
  code.
- **"This needs signal":** nothing was signed or changed. Do it again where there is signal, while the code still works.
- **"It was changed by someone else since you opened it":** nothing was saved. Look at the new value first.
- **"The setting was not saved the way you saw it":** nothing was changed. Scan the code again; if it comes back, tell the
  owner which setting it was.
- **"This security setting was changed outside its page":** nothing was saved. Tell the owner: somebody changed the named
  setting directly in the database. The owner looks at it on the settings page in the ERP and confirms or restores it.
- **"This text has hidden characters or a line break":** type the text again by hand instead of pasting it.
- **The owner or an admin gets "A settings change from a computer was stopped with "Not me"":**
  1. Open the Activity Log, subject `computer-change: stopped with "Not me"`: it names the person and the time.
  2. Ask that person by phone or in person. A mistake: nothing more to do.
  3. Not a mistake: the person ends their other sign-ins in the app ("End all other sign-ins"), or an admin follows
     [block a person now](block-a-person-now.md). Then check who could use that computer.
  4. Look at the person's other saved changes since that computer sign-in (Computer Change Request) and close the alert.

## To be read once on the test site
The server takes only a computer sign-in with a known device mark. Which mark a computer sign-in with the passkey gets
is not known yet, so such a sign-in is refused (`computer_only`) until this is done:
1. On the test site, sign in to the Desk on a computer with the passkey, once.
2. The operator reads that sign-in's row in the sign-in registry (`sessions`: `device`, `amr`, `auth_time`) and the
   sign-in service's own login event for it (`amr`, the authenticator used).
3. Post both on the P364 pull request. If the mark is empty, compare with a password sign-in and an Apple sign-in: only a
   mark that tells the passkey apart may be added to `COMPUTER_DEVICES`.
4. Check that "sign in again" after `second_device_max_hours` really asks for the passkey again.

Related: [second devices](second-devices.md), [phone app settings](phone-app-settings.md),
[lost phone](lost-phone-end-all-sessions.md). Guide:
[admin work on a computer](../guides/device-and-presence.md#admin-work-on-a-computer-confirmed-on-the-key-phone-p364).
AI-assisted by Claude Code.
