# Browser block: the list, a pass, and the way off

**Status:** draft, applies when P198 is released and `browser_signin_block` is on · **Owner of this SOP:** admin · **Last reviewed:** 26 December 2026

## Purpose

A person on the list "PC Browser Block" signs in only with ERP Desktop, a thin client or our phone app (guide [sign-in](../guides/sign-in.md)).
Listing somebody too early locks them out; a pass given to the wrong person opens what the list closes.

## Who

The administrator. The owner switches the block on and off, and is told of every pass and every removal.

## When

A person has ERP Desktop and has used it; somebody on the list has no PC for a day; somebody no longer belongs on the list.

## Steps

1. **List a person:** look at `report` first: they use ERP Desktop, and nothing they need is under `browser`. Tell them that ordinary browsers, a phone's too, and Drive's own
   programs stop, and that chat, and perhaps mail, on their phone will ask for a sign-in once. Then add them to the list "PC Browser Block". Open browser sign-ins end: chat within
   about a minute, Drive and mail within minutes; the documents end with the Desk; opened without it they may stay open, so ask them to sign out there.
2. **Give a pass:** make sure it is really that person who asks (see or call them; a mail or a chat message is not enough). In their row write until when (at most 24 hours) and why.
   A longer pass needs a new reason. It ends by itself; at its end the phone's chat, and perhaps its mail, ask for a sign-in once more: tell the person.
3. **Take a person off:** write why in "Why off the list", save, then delete the row within the hour (later, write it again).

## Checks

`report` shows `told` for the person. `refused` or `not_told` for more than a few minutes: see below.

## Record

The row's versions keep who, when and why. The owner has the notice.

## When it goes wrong

- **`owner_not_told` appears:** the change counts, but the owner has not heard of it (no owner is named, or the notice failed). Tell the owner yourself.
- **`report` shows `chat_open`:** chat did not answer; it is asked every minute. If it stays, the operator looks at chat's sign-in service.
- **The list refuses the person:** its text says what is missing. Do not work round it.
- **"This PC could not be confirmed":** ERP Desktop closed and opened again; then the PC's approval in the waiting list.
- **Everybody is locked out:** the operator, on the server (guide, step 5 of the browser block).
- **`report` shows `refused` or `unavailable`:** the operator runs `check` at the sign-in service (`integrations/authentik/browser-block/README.md`). The business system's own check holds meanwhile.

## Private companion

The addresses of the gates and the profile's place.
