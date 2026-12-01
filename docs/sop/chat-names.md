# Chat names for everyone before a release

**Status:** draft, applies when built (P146) · **Owner of this SOP:** admin · **Last reviewed:** 1 December 2026

## Purpose
A person can sign in to chat only with a chat name (`firstname.initial`, such as `asha.d`): it becomes their chat
address, which can never be renamed. Until the sign-up service makes it at onboarding (P82), the admin makes the
missing ones with a script before each release that brings chat to more people (owner, 1 December 2026). If this is
skipped, those people see "No chat name assigned" when they open chat, and they are left out of their site and team
rooms.

The same round closes, once, on the test site, the per-person Notices rooms made before 29 November 2026, when
notices moved to the Inbox (C8, part of the launch round P144).

## Who
Admin (operator on the server). The owner gives the "go" for production, as for every production step.

## When
- On the test site, before the app's test round; on production, in the release's quiet moment, before the
  release is announced.
- Again whenever many people joined at once without a chat name (the hourly room run counts them as
  `without_chat_name`).

## Steps
1. **Look first.** In the sign-in service's container, run `integrations/chat/chat_names.py` without
   `CHAT_NAMES_APPLY` (see the script's header for the exact command). It prints counts only: `people`, `had_name`,
   `made` (would be made), `needs_name`, `invalid`, `no_free_number`.
2. **People the script cannot name** (`needs_name`: one word, or no Latin letters; `invalid`: a name set by hand
   that breaks the rule): give each a name by hand in the sign-in service (the person's `chat_name` attribute),
   following the rule: first name, a dot, the first letter of the last name, a number on a clash. Never reuse a name
   that belonged to someone who left.
3. **Make the names.** Run the script again with `CHAT_NAMES_APPLY=1` and `CHAT_NAMES_OUT=/tmp/chat-names.json`.
   Check that `made` is what step 1 said and that `written` is the number of active people.
4. **Copy the list to the business system, on the server only:** copy the file out of the sign-in service's
   container and into the ERP's backend container, readable by root only. Never copy it to a laptop, a chat or a
   ticket: it is a list of people.
5. **Look, then write in the business system:** `bench --site <site> execute
   erpnext_drive_integrations.chat_rooms.names.apply_chat_names --kwargs '{"path": "/tmp/chat-names.json"}'`,
   then the same with `"apply": 1`. `set` people get their name; `conflict` and `no_user` are checked by hand (a
   different name already on the User record is never changed).
6. **Delete the list** from both containers and from the host.
7. **Test site, once: close the old Notices rooms.** `bench --site <site> execute
   erpnext_drive_integrations.chat_rooms.names.close_notices_rooms` (counts), then with `--kwargs '{"apply": 1}'`.

## Checks
- A second look (step 1) shows `made: 0`.
- A person who had no name before signs in to chat on a test phone and finds their site room within the hour.
- The ERP's hourly room run reports no rise in `without_chat_name`.
- On the test site, `close_notices_rooms` shows `rooms: 0` afterwards.

## Record
In the release record: the date, the counts of steps 1, 3 and 5 (never names), who ran it, and that the list was
deleted. Names given by hand (step 2) are recorded by count only.

## When it goes wrong
- The script stops with an error: nothing was written (it writes in one transaction); send the error text, without
  names, to the operator.
- A wrong name was made: it cannot be renamed once the person has signed in to chat. Before their first sign-in,
  change it in the sign-in service and on the User record together; afterwards, tell the owner (a new chat account
  is the only way).
- `close_notices_rooms` reports `failed`: the Error Log has "Chat Notices room not closed"; run it again.

## Private companion
The container names and the site name are in the private operations repository's runbook for chat.
