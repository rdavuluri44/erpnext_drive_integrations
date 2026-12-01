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

## Rules that keep a chat name safe
- **People who leave are deactivated in the sign-in service, never deleted.** A deleted account's chat name can no
  longer be seen there, and the chat server still has that person's chat account; a new person given the same name
  could not sign in to chat (or, worse, be linked to the old account). The leavers' SOP gets this line when the
  attendance work is joined (#218's line edits `leaver-offboarding.md`).
- **People cannot change their own mail address** in the sign-in service: the tenant setting "users may change
  their mail" is off (checked on the test site on 1 December 2026: off, and no group or person is allowed it), and
  stays off. The list of names is matched to people by mail address.
- A mail address that two accounts share is left out of the list (`duplicate_mail`); fix the accounts, then run
  again.

## Steps
1. **Look first.** In the sign-in service's container, run `integrations/chat/chat_names.py` without
   `CHAT_NAMES_APPLY` (see the script's header for the exact command). It prints counts only: `people`, `had_name`,
   `made` (would be made), `needs_name`, `invalid`, `no_free_number`, `duplicate_mail`.
2. **People the script cannot name** (`needs_name`: one word, or no Latin letters; `invalid`: a name set by hand
   that breaks the rule): give each a name by hand in the sign-in service (the person's `chat_name` attribute),
   following the rule: first name, a dot, the first letter of the last name, a number on a clash. Never reuse a name
   that belonged to someone who left.
3. **Make the names.** Run the script again with `CHAT_NAMES_APPLY=1` and `CHAT_NAMES_OUT=/tmp/chat-names.json`.
   The file must not exist yet (the script never overwrites a file or writes through a link; delete a leftover
   first). Check that `made` is what step 1 said and that `written` is the number of active people, less
   `duplicate_mail`.
4. **Copy the list to the business system, on the server only:** copy the file out of the sign-in service's
   container and into the ERP's backend container as `/home/frappe/chat-names.json`, owned by the `frappe` user and
   readable by it only (mode 600). Never copy it to a laptop, a chat or a ticket: it is a list of people.
5. **Look, then write in the business system:** `bench --site <site> execute
   erpnext_drive_integrations.chat_rooms.names.apply_chat_names --kwargs '{"path": "/home/frappe/chat-names.json"}'`,
   then the same with `"apply": 1` (writing needs the chat server to be set up: it checks that nobody has the name
   yet). `set` people get their name, each with a comment on their User record. Checked by hand, never written:
   `conflict` (a different name already on the record, or the name is another person's), `duplicate_name` (the list
   gives one name to two addresses), `chat_account_exists` (the chat server already has that name, also when that
   account was deactivated: perhaps a person whose sign-in account was deleted; ask the operator to look in the chat
   sign-in service's admin before anything else), `no_user`. A name the chat server already has can never be linked
   to the new person (the chat sign-in fails instead), so give that person another name in the sign-in service.
6. **Delete the list** from both containers and from the host.
7. **Test site, once: close the old Notices rooms.** `bench --site <site> execute
   erpnext_drive_integrations.chat_rooms.names.close_notices_rooms` (counts), then with `--kwargs '{"apply": 1}'`.
   It refuses to run anywhere but the test site. Run again after a failure: what was done counts as done.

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
