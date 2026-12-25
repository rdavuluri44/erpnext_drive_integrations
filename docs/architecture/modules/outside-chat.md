# Outside communication (`outside-chat`)

Guide: [outside communication](../../guides/outside-communication.md). SOP:
[outside communication](../../sop/outside-communication.md).

## What it does for a person

Someone outside writes to the company's Telegram bot; selected staff answer from their own chat, and the business
system keeps the record.

## Entry files

`outside_chat/service.py`, `outside_chat/rules.py` (without Frappe), `outside_chat/rooms.py` (the outside rooms),
`outside_chat/telegram.py` (the connection).

## Server functions

`outside_chat.api.telegram` (Telegram delivers here), `outside_chat.api.send_from_record` (a message from a record).

## Records

`Outside Chat Contact`, `Outside Chat Thread`, `Outside Chat Message`, `Outside Chat Consent`, `Outside Chat Room`,
`Outside Chat Member`, `Outside Chat Route`, `Outside Chat Settings`.

## Kept on the phone

Nothing of its own; staff read the rooms in chat.

## Roles

Only the staff on a room's member list; the front desk assigns what has no department.

## Rules that must not be broken

- Only the bot speaks with outsiders; no private numbers (P178).
- A number counts only when Telegram says it is the sender's own (P178).
- The outsider sees the department's name; inside, the sender is shown (P178).
- The log keeps edits and deletions (P178).
- It loads only where `cloud_features` switches it on.
- A number of the settings that was never saved counts as its default, a saved 0 as 0 (24 December 2026).

## Tests

`tests/test_outside_chat.py`, `tests/test_outside_chat_second.py`.

## What breaks if you change it

- **The address Telegram calls:** it is registered with Telegram and named in the proxy; all three change together.
- **`chat_rooms/matrix.py`:** the same bot and token.
- **Consent texts or steps:** messages already allowed rest on the consent as it was given.
