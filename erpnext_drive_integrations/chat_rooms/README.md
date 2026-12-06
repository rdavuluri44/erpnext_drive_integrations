# Chat rooms from sites and teams (`chat-rooms`)

The business system's bot keeps the chat rooms in step with the field sites: a room per site and a room per supervisor's team. (The read-only Notices room per person is no longer made: since 29 November 2026 notices are in the Desk's Inbox and the phone's Inbox only. Rooms made earlier are left as they are.)

## Purpose

People should find themselves in the right chat rooms without anyone managing rooms by hand (P73; owner, 27 November 2026). When someone is assigned to a site they are in its room; when the assignment ends they leave it. Nothing about rooms is stored in the business system: a room is found by its fixed address, and its members are read from the chat server every time, so this module can be replaced without moving data.

| Room | Address | Who is in it | Who may write |
|---|---|---|---|
| Site | `#site-<site record>` | every enabled member of an enabled Field Site | members |
| Team | `#team-<site record>-<lead's chat name>` | the team's lead (a supervisor, or since P159 an engineer who leads a team), the engineer assigned to a supervisor (while an active engineer of the site), the site's approvers and, since P159, the team's workers who have a login | members |
| Department (P159) | `#dept-<site record>-<department>` | the site's supervisors and engineers of that department and its workers there who have a login | members |

Rules that follow from this:

- Only the bot invites, removes, renames or changes a room's rules.
- A person takes part only when their User record has a **chat name** (`firstname.initial`, as held by the sign-in service). People without one are counted and left out, never guessed.
- A person is put into rooms only once they have **signed in to chat once**: their chat account is made at the first sign-in, and an invitation is accepted automatically only at the moment it is made. The hourly run adds them afterwards (within the hour), and makes any invitation that is still pending again.
- A disabled site keeps its rooms, with nobody in them. A disabled person leaves their site and team rooms.
- An empty room is not created.
- The rooms follow the approved teams (owner, 1 December 2026, P159): a new, changed or ended team (Field Worker
  Assignment) starts the site's room sync, as a change of the site does. Department names come from the business
  system's records, never from this code.

**Spaces (owner, 29 November 2026).** The company's chat is laid out as a **space** per office or site, a
**room** per department inside it, and each conversation as a **thread** inside a room. Incidents are posted in
the room of the department they concern; there is no incidents room or button. Which spaces and rooms exist is the
company's own list, in the private site setting `chat_spaces` (below), never in this code. The bot makes each
space (`#space-<name>`) and each of its rooms (`#room-<space>-<room>`), lists the room in its space, and lets only
members of the space join the room (Matrix's "restricted" rule). A space or room taken out of the list is not
deleted.

**Who is in which space and room (owner, 29 November 2026):**

| Person | Spaces and rooms |
|---|---|
| Everyone with a login | their own place: the field sites they are an enabled member of, or the head-office space when on none; there, the room of their own department (employee record); and every room marked "everyone" |
| Top management | every room of every space |
| Department head | the rooms of their departments in every space |
| Project manager | every room of the spaces of their projects (a space's projects are its sites' projects) |
| Site supervisor or engineer, team member | their own place only |
| A designation without a login | nothing |

The level is the one P121 gives the designation (`Team Task Level`), and a manager's projects and departments are
the rows of their `Team Task Scope`; without the team tasks module everyone counts as a team member. People are
put in and taken out by the same hourly run; someone who has never signed in to chat is added after their first
sign-in.

## Contents

- `erpnext_drive_integrations/chat_rooms/**`
- `tests/test_chat_rooms.py`

`rules.py` (which rooms, who belongs: no Frappe, no network), `matrix.py` (the bot's few calls to the chat server), `sync.py` (reads the sites and applies the rules), `names.py` (two one-off steps before a release, below), `hooks.py`.

**Before a release** (P146; owner, 1 December 2026), both look only unless `apply=1`, and answer counts only:

- `names.apply_chat_names(path)` puts the chat names the sign-in service holds (the list `integrations/chat/chat_names.py`
  writes) onto the User records, found by mail address. A User that has a chat name keeps it. Never written, only
  counted: a different name or one already someone else's (`conflict`), a name the list gives to two addresses
  (`duplicate_name`), and a name the chat server already has an account for (`chat_account_exists`, checked with the
  bot before writing, so writing needs the chat server). Each name written leaves a comment on the User record. The
  rooms follow in the next run.
- `names.close_notices_rooms()` closes the per-person Notices rooms made before 29 November 2026: everyone is taken
  out, the bot leaves, and the room's address is removed last; someone already gone counts as done. It refuses to
  run anywhere but the test site (`CLOUD_DEPLOYMENT_TIER`), in the launch round (C8, P144).

The steps are in the SOP [Chat names for everyone before a release](../../docs/sop/chat-names.md).

Since P181 (5 December 2026) the bot also answers two questions for files sent in chat (`file_links/inside.py`):
whether one person is in a room now (`Bot.membership`) and the room's fixed address (`Bot.alias`). Both are reads
of a room the bot is in; they are tested in `tests/test_chat_files.py`.

## Requirements

Modules: `erp-addon-shell`, `custom-hr`, `chat`.

A Matrix server on which this business system has a bot registered as an application service, with invitations from the same server accepted automatically (module `chat` sets both up). The bot needs no admin right.

## Reuse

Install with the add-on. `bench migrate` adds the field **Chat name** to User. Give the site the private setting below. Rooms then follow every saved change of a Field Site or of a person's chat name, and an hourly run repairs anything missed. `sync.notify(user, key, text)` posts one informing message into a person's Notices room; a repeat with the same key posts nothing new.

## Configuration

Site config, private, never in Git:

```json
"chat_rooms": {"url": "http://chat-synapse:8008", "server_name": "chat.example.com", "token": "<the bot's token>"}
```

- `url`: the chat server inside the private network, not its public address.
- `token`: the chat stack's `CI_CHAT_CONFIGURE_BRIDGE_AS_TOKEN`.
- Without all three, the module does nothing.
- `chat_spaces` (optional, private): `[{"space": "Head Office", "head_office": true, "rooms": ["Accounts",
  {"name": "HR & Payroll", "departments": ["Human Resources"]}, {"name": "Notices", "everyone": true}]},
  {"space": "North", "sites": ["North Yard"], "rooms": ["Plan", "Stores"]}]`.
  - A room without `departments` is fed by the department of the same name (ERPNext's name without the company's
    abbreviation); a space without `sites` is the field site of the same name.
  - `head_office`: the space of everyone who is on no field site.
  - Space names must differ from each other, and room names within a space; each needs a letter or digit.
  - A wrong list is refused as a whole and logged as "Chat spaces not updated". Run once by hand with
  `bench --site <site> execute erpnext_drive_integrations.chat_rooms.sync.sync_spaces`; the hourly run keeps it.
- Switch the whole feature off with `cloud_features` -> `"chat_rooms": false`.

A problem with the chat server never stops a save in the business system: it is written to the Error Log as "Chat room not updated", without any credential, and tried again at the next run.

The chat name on a User cannot be changed once set, because a chat address cannot be renamed. Until the sign-up service makes chat names (P82), an administrator enters the one the sign-in service holds.

## Tests

- `tests/test_chat_rooms.py` (offline: the rules, the bot's calls against recorded answers, the applying run against a chat server kept in memory)
- `tests/test_chat_names.py` (offline: the naming rule, the two steps against a chat server kept in memory)

Run all suites offline with `python tools/run_unit_tests.py` in the matching ERP Python environment.

## Licenses

- Synapse — AGPL-3.0 — https://github.com/element-hq/synapse (the server this module talks to; no code of it is included)

Upstream licenses are as published by each project; verify them at the pinned version before redistributing (LICENSES.md).

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude); changes follow the repository → permanent test → production workflow and are accepted by the owner (see AGENTS.md).
