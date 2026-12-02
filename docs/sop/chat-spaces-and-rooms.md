# Chat: the list of spaces and rooms

**Status:** in use · **Owner of this SOP:** admin · **Last reviewed:** 1 December 2026 (P162)

## Purpose

The ERP's bot makes and keeps the chat spaces and rooms by itself, from the sites, departments and teams. The one
thing a person keeps by hand is the company's list of spaces and rooms (`chat_spaces`): which offices and sites have
a space, which department rooms they hold, and which rooms are for everyone. This SOP says how that list is changed
and what to check, and what the bot does on its own so nobody does it by hand.

## Who

- **Owner:** decides the spaces and the rooms marked "everyone".
- **Admin:** changes the list on the server and checks the result.

## When

- A new office or site needs its own space, or a department room is added or taken out.
- After a change, and once a quarter: compare who is in each room with who should be.

## What the bot does by itself (no person needed)

- After every saved change of a Field Site, a team or a chat name, and once an hour for everything, it makes the
  spaces and rooms, invites the right people and removes those whose place ended.
- **Rooms per site:** a site room for everyone on the site, a room per team (a supervisor's or an engineer's), and a
  room per department at the site (owner, 1 December 2026); they follow approved teams.
- **A disabled site** keeps its rooms with nobody in them; **a disabled person** leaves their rooms.
- **No room is ever encrypted**; other Matrix servers are off (an admin switch, off by default).
- **Notices are not in chat:** they are in the Inbox; old Notices rooms are left as they were.

## Steps (changing the list)

1. Write the change the owner asked for in the private `chat_spaces` list in the ERP's site config.
2. Wait for the next run (at most an hour) or save any Field Site to start one.
3. Check in the Desk's chat screen that the space and its rooms appear, with the right people.
4. **A wrong list is refused as a whole** and logged ("Chat spaces not updated"): fix it and save again. **A space or
   room taken out of the list is not deleted**: its messages stay.

## Checks

- Each room's members are those who should be there.
- Nobody without a chat name was guessed into a room (they are counted, not added).

## Record

Each change of the list, who asked and when: in the private companion.

## When it goes wrong

- **The chat server is down:** saves in the ERP never stop; the failure is logged ("Chat room not updated") and the
  next run catches up.
- **A person is in a room they should not be:** check their site membership, team and department in the ERP first;
  the bot follows those.

## Decisions behind this SOP

- 27 November 2026 (P73): rooms follow the sites; the ERP stores nothing about them; the bot invites and holds no
  admin token.
- 29 November 2026 (owner): spaces per office or site, rooms per department, conversations as threads, no
  encryption, other servers off, no personal Notices room.
- 1 December 2026 (owner, P159): a room per department at each site, besides the site and team rooms; engineers may
  lead a team and get a team room.
- Chat names: the chat names SOP (`chat-names.md`, added with P146): deactivate a leaver's account, never delete it.

## Private companion

The list of spaces and rooms is in the private operations repository.
