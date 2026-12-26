# Lost phone: ending every session

**Status:** draft, applies when built (P183) · **Owner of this SOP:** admin · **Last reviewed:** 25 December 2026

## Purpose

The kill switch is on the phone, so a lost phone needs another way.

## Who

Employee, project manager, admin.

## When

As soon as a phone is lost or stolen.

## Steps

1. Report to the admin or project manager at once.
2. The admin ends all sessions including the phone ([block the person](block-a-person-now.md)) and removes its key. This ends Drive, mail and chat everywhere too, on a tablet as well. Where phones join the private network
   (P241, once switched on), the admin also opens **Devices** and removes the phone's node (the row names the person).
3. **The person's computers go with the phone** (owner, 25 December 2026, P198; built, not released): when the phone's sign-in ends, by the person, the admin or the
   server, every thin client, Windows client and browser of that person is signed out at once. Tell them to expect it: what is not saved there is
   lost. Chat follows within seconds, Drive and mail within minutes, the documents when the Desk there shows its sign-in page. **An empty battery or no network ends nothing,** so never wait for the phone to "go off".
4. **The phone of an administrator or of the owner:** take it off the phones that approve updates the same hour ([SOP](update-approval-phones.md), C); an
   administrator in doubt is [paused](administrator-emergency-pause.md); the owner comes back by [getting ownership back](ownership-recovery.md).
5. Re-onboard (P82, P172).

## Checks

No session or key is left, on the person's computers either, and no phone node in Devices names the person (P241); tablets stay blocked until allowed.

## Record

Who reported, when, what was ended.

## When it goes wrong

If an app does not close, disable the account and escalate.

- **A computer is still signed in to Drive or mail after ten minutes, or to chat after two:** the sign-in service or chat did not answer. The business system asks again every minute for an
  hour, then every hour for a day. If it cannot wait: block the person, or let the operator end the person's sessions **and refresh tokens** at the sign-in service and their sessions in chat.
- **The error log says that the sign-in service has no application `browser-block-commands`:** only the sessions ended. The operator does the same by hand and sets that part up
  (`integrations/authentik/browser-block/README.md`).
- **The documents stay open** in a browser without the Desk: sign out there, or let the operator end the person's sessions in the documents.
- **The person has only a tablet or a second device signed out:** that is not the phone; their computers stay signed in. End them by hand.
- **The phone's own question at the sign-out, and what a phone without signal does:** the phone app's side, to be agreed there (P198).

## Private companion

Names, numbers, addresses and lists of people are in the private companion.

AI-assisted by Claude Code.
