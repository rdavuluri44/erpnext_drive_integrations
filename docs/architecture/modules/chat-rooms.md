# Rooms that follow the sites (`chat-rooms`)

Guide: [chat](../../guides/chat.md). SOPs: [spaces and rooms](../../sop/chat-spaces-and-rooms.md),
[chat names](../../sop/chat-names.md).

## What it does for a person

They are in the right rooms without asking: assigned to a site, they are in; when it ends, they are out.

## Entry files

`chat_rooms/rules.py` (which rooms, who belongs; no Frappe), `chat_rooms/matrix.py` (the bot's calls),
`chat_rooms/sync.py` (reads the records and applies the rules), `chat_rooms/names.py`.

## Server functions

None for the app: it runs when a site, a team or a chat name changes, and every hour.

## Records

None of its own; it reads `Field Site`, `Field Worker Assignment`, `Team Task Level` and `Team Task Scope`.

## Kept on the phone

Nothing.

## Roles

A site's members, a team's lead and workers, a department's people; levels come from the designation.

## Rules that must not be broken

- Only the bot invites, removes and changes rooms; nothing holds an admin token (P73).
- The business system stores nothing about rooms: a room is found by its fixed address (P73).
- People without a chat name are counted and left out, never guessed.
- Which spaces exist is a private site setting, never in the code.

## Tests

`tests/test_chat_rooms.py`, `tests/test_chat_names.py`.

## What breaks if you change it

- **A room's address:** the next run makes a new room and the old one is left behind.
- **`rules.py`:** a mistake takes people out of rooms at the next run, everywhere at once.
- **The bot's class:** outside communication and files in chat use it too.
