# Support: viewing a person's Windows client window

**Status:** draft, applies when built (P198; the UltraVNC viewer has not been tried against a Windows client yet) ·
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
addition, for Windows clients: the operator puts your sign-in name, exactly as the control server shows it, into
`support_admins` in the Windows client's settings, and releases a version with it. Without that, the Windows client refuses
you, unless your computer is a device tagged `tag:admin`.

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
6. While you look, the person sees "Support (<name>) is seeing this window." with **End now**, above every window of ours.
   Another program's window can cover it. When they put the window away,
   you see nothing until it is back.
7. Close the viewer when you are done. It also ends by itself: End now, sign-out, Quit, after 60 minutes, or after 5 minutes
   without a sign of life from the viewer.

## Checks

- The name the person reads out is yours. If somebody else's name appears, they press Decline and tell the owner.

## Record

The PC keeps each request, answer and end by itself (`support-record.jsonl` in the program's `data\node` folder, the last 1000
lines): your device and sign-in name, the time and the result. A device that is refused again and again is written down once a
minute, and refused ones give way first, so they cannot push out who did look. It is sent nowhere, and removing the program deletes it. When a
session matters for a complaint or an incident, copy the lines into the incident record the same day.

## When it goes wrong

- **Refused at once:** your sign-in name is not in `support_admins`, or the name differs from the control server's; or another
  administrator is viewing.
- **Nothing answers:** the program is not running, or the PC is off the private network (Devices shows it offline). Ask the
  person to open it.
- **A black or empty picture:** the window is put away. Ask the person to open it.
- **Somebody asks to view and nobody called:** Decline. Tell the admin; treat it as an incident.

## Private companion

The administrators' sign-in names, the port if it was changed, the incident record.
