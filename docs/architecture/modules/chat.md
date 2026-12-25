# Chat (`chat`)

Guide: [chat](../../guides/chat.md). SOPs: [spaces and rooms](../../sop/chat-spaces-and-rooms.md),
[calls](../../sop/chat-calls.md). README: `integrations/chat/README.md`.

## What it does for a person

They talk with their site and department, in the phone app and in the Desk, with the sign-in they already have. In the app, Chat
is in test builds and the phone test's release; a production release does not show it yet (P387).

## Entry files

`integrations/chat/configure.py` writes both services' settings, `integrations/chat/alerts_filter.py` cuts what an alert
may carry, `deployment/stacks/chat.compose.json`; in the app `ChatConnect.kt` and `Chat.kt` (core), `ChatLink.kt`,
`MatrixChat.kt`, `ChatScreen.kt`, `ServerChatScreen.kt`.

## Server functions

The app speaks the Matrix protocol with the chat server, through the Matrix library. Files go through
[file links](file-links.md).

## Records

None in the business system; rooms and messages are the chat server's.

## Kept on the phone

The library's store, encrypted, in the app's own folder, and the chat's session in the sealed file. Hidden past the
offline hours, deleted with the wipe.

## Roles

Who is in which room follows sites, teams and departments ([chat rooms](chat-rooms.md)).

## Rules that must not be broken

- Sign-in only through the sign-in service, and only our two clients (P73, P18).
- No room is encrypted end to end, and staff are told that company chat is not private (P73).
- An alert carries IDs only; the app writes the words (P73).
- A file sent in chat is kept in Drive; the message holds a link (P181).
- The app trusts only the certificate roots it names; a change of authority ships in an app update first (P73, P146).

## Tests

`tests/test_chat_stack.py`, `tests/test_chat_web_module.py`, `tests/test_chat_mas_templates.py`; in the app
`ChatConnectTest.kt`, `ChatTest.kt`, `ChatLinkTest.kt`, `MatrixChatTest.kt`, `ChatScreensTest.kt`.

## What breaks if you change it

- **The server name** is permanent: every account and room address holds it.
- **The clients or their return addresses in `configure.py`:** the phone or the Desk can no longer sign in.
- **The library's version:** its store on installed phones must still open; else the person signs in to chat again.
