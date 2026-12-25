# Support: viewing a person's Windows client window

**Status:** draft, applies when built (P198; the UltraVNC viewer has not been tried against a Windows client yet, nor the list with a real one) ·
**Owner of this SOP:** admin · **Last reviewed:** 25 December 2026

## Purpose

An administrator sees what the person sees in the Windows client, to help them. The person allows it each time. Only our
own window is shown, never the rest of the PC, and the administrator cannot type or click.

## Who

A signed-in administrator, on their own Windows computer with the viewer; the person at the PC.

## When

A person asks for help and describing the screen is not enough. Never without having spoken to them first.

## Steps

**Once per administrator and computer:** join the private network as yourself and install the UltraVNC viewer, checked against
its SHA-256 and signature: [thin-client image](thin-client-image.md), "Support with the person's consent", steps 1 and 2. In
addition:

1. **The owner** puts you on the list "Who may view screens for support" (Phone App Settings). You must be an administrator. It counts from the next question on; no
   new version is needed. ~~`support_admins` in the Windows client's settings, changed with a release.~~ *Replaced* (owner, 25 December 2026).
2. **The control server's administrator** puts you into `group:admins` of the network's policy. The list alone does not let you reach a PC.
3. **Join as yourself.** A computer that joined with a tag, `tag:admin` too, names no person and is refused.
4. Try it once with a colleague. Is the answer no: the control server must show exactly the account name you have in the business system.

**Each session:**

1. Call the person. Ask them to open what they need help with, and to close or hide anything you should not see. Say that you
   see only this window.
2. In **Devices**, find the PC: `wc-` and eight characters, `tag:desktopclient`, with its address. The person's PC name was
   shown when it was approved (the install record has both).
3. Start the viewer: `vncviewer.exe /viewonly <address>::5900`.
4. The viewer asks whether to trust a server without a password. Answer yes: the person's Allow is the lock, and the private
   network encrypts the session.
5. The person's window comes to the front and asks: "Support wants to see your screen", with your name. They press **Allow**.
   Allow can be pressed only after the question has been in front for one second, so a click meant for something else allows
   nothing; Decline works at once. No answer in 30 seconds counts as no.
6. You get a picture only once the strip is on the person's screen. While you look, the person sees "Support (<name>) is seeing this window." with **End now**, above every window of ours.
   Another program's window can cover it. When they put the window away,
   you see nothing until it is back.
7. Close the viewer when you are done. It also ends by itself: End now, sign-out, Quit, a no from the owner's list, after 60 minutes, or after 5 minutes
   without a sign of life from the viewer.

**Taking somebody off:** the owner takes the name off the list. A view that runs ends within about 20 seconds. Somebody who is paused, switched off or no
longer an administrator does not count from that moment, also while the name is still on the list. Take the name off all the same.

**A thin client** asks the same list from its next image on; an older image does not ask it.

## Checks

- The name the person reads out is yours. If somebody else's name appears, they press Decline and tell the owner.

## Record

The PC keeps each request, answer and end by itself (`support-record.jsonl` in the program's `data\node` folder, the last 1000
lines): your device and sign-in name, the time and the result. A device that is refused again and again is written down once a
minute, and refused ones give way first, so they cannot push out who did look. It is sent nowhere, and removing the program deletes it. When a
session matters for a complaint or an incident, copy the lines into the incident record the same day.

## When it goes wrong

- **Refused at once, and the person saw nothing:** you are not on the owner's list; you are not (any more) an administrator; your computer joined with a tag; the
  name on the control server differs from your account; the PC could not ask the business system; or another administrator is viewing. The PC's record says
  which. Never loosen the comparison of names: correct the name at the sign-in service and join again.
- **It ends by itself after a while:** the PC asks again every 20 seconds. Without an answer for 50 seconds the view ends. Look at the network.
- **Nothing answers:** the program is not running, or the PC is off the private network (Devices shows it offline). Ask the
  person to open it.
- **A black or empty picture:** the window is put away, or the PC is locked, or Windows did not say whether it is. Ask the person to open the window.
- **It ends within 5 seconds of Allow** (record: `bar not shown`): the strip with "End now" was not on the person's screen, and without it nothing is shown. Ask the person to restart the program, then try again. Tell the operator
  when it happens twice.
- **Somebody asks to view and nobody called:** Decline. Tell the admin; treat it as an incident.

## Private companion

The administrators' sign-in names, the port if it was changed, the incident record.
