# Thin clients: Work and Guest, and the session log (P236)

## Purpose

A thin client offers two profiles at its start screen: **Work** (the Desk, as always) and **Guest**, a separate
browser for the person's own use that reaches only the internet. What they do there is kept in their own locked box on that thin client, or
nothing is saved (below, "What Guest keeps"). On screens it is **Guest** since 28 December 2026 (owner: "lets call this 'guest' instead of
'personal'"); the code, the record and the role still say Personal.

Either way the person signs in with their company account first, only so the company knows who used its connection
and when. This module is the server's side: who may open Guest, where and when (the admin's settings; the final
design, owner, 13 December 2026: "ya go"), and one
session log for both profiles, with a page for the admin. The thin client's side (the start screen, the Guest
browser, its firewall and wipe, the events it sends) is in `integrations/thinclient/`. Development is assisted by AI
agents (Claude Code).

**What is recorded:** who, which thin client, which site, which profile, the start, the end, the duration and how it
ended. **Never** the sites visited, page titles or anything typed (owner, 13 December 2026).

## Contents

- `rules.py`: the settings with their defaults and ranges, the checks of a save, who may open Guest where and when
  (`offer`, `decide`, `policy`), the ticket, and the session log's arithmetic (events, stale sessions, totals,
  retention). No Frappe; unit-tested.
- `api.py`: the calls (below) and the two jobs.
- `desk.py`: the Desk menu entry "Websites" (P374). ~~"Thin client sessions", only for the log's
  readers; P329: "LocalSend transfers" (`/app/localsend-transfer`), only for System Manager.~~ Since P369 step 1 both
  are sections of Admin's tab "Thin clients" (`/thin-clients`, `admin_board/desk.py`), each with the same rule;
  `localsend_api.transfers` (GET, System Manager, newest first, at most 200) fills the LocalSend section.
- `desktop_client_api.py`: what our Windows client asks for itself (P198): `settings` (GET, signed in) answers
  `{screen_copies_blocked: true|false}` from Phone App Settings; only the owner changes it.
- `localsend.py` (no Frappe) and `localsend_api.py`: P329, the LocalSend transfer record (below).
- `guest_box.py`: the keys of what Guest keeps (below).
- `setup.py`: the role "Personal profile on thin clients": given to each new user (User `before_insert`) and, once, to
  everyone at the first migrate (`install`).
- `hooks.py`: the role's two hooks, the daily retention job and the hourly job for sessions no longer heard from.
- Doctypes (in `cloud_integrations/doctype/`): **Thin Client Profile Settings** (single, System Manager; Frappe's
  version history records who changed what and when), its tables **Thin Client Site**, **Thin Client Device** and
  **Thin Client Restricted Hours**, **Thin Client Office Hours**, **Thin Client Session** (read only; written by the calls), and P329's **LocalSend
  Transfer** (read only, System Manager only; written by the thin clients' reports).
- `../www/thin-client-sessions.html`, `../www/thin_client_sessions.py`, `../public/thin_client_sessions/sessions.js`: the
  admin page `/thin-client-sessions`.
- `../www/place_holder.html` (block "P236") and `place_holder.py`: the Desk page's half on a thin client.

## Requirements

- Thin clients with the P236 image (`integrations/thinclient/`: `thinclient-profile-ctl` and the helper's `/session/*`
  calls); an older image never asks for a ticket, and its sessions are not logged.
- The Desk page on thin clients (`?thinclient=1`, P219).
- The ERP reachable from the thin clients at the Desk's own address (the `offer` and `event` calls carry no sign-in).

## Configuration

Everything is in the admin screen below; the one site_config key is P374's `cloud_thinclient_settings_publisher`
(below). The feature can be switched off with `cloud_features.thinclient_sessions: false`.

## Who may use Guest: the role

**Personal profile on thin clients** (no Desk access, so a website user stays one). Everyone has it by default:

- a new user gets it as they are created (`before_insert` puts it in their own roles, so it is saved with them);
- everyone who existed before the feature gets it once, at the first migrate after installing (`setup.install`, all
  users except Guest and Administrator, disabled ones too so a re-enabled person has it as everyone else does). The
  settings then remember `role_backfill_done`, so a later migrate never gives it back to someone the admin took it
  from;
- the admin removes it from a person (their user's roles) to keep them out of Guest: their next ticket is refused
  (`tc_personal_not_for_you`) and a running session ends at its next beat (`allowed: false`).

## Settings (Thin Client Profile Settings; System Manager)

All defaults are in `rules.py` (`SETTINGS`, `SWITCHES`, `SITE_PERSONAL_DEFAULT`); a save is checked against them and
Frappe's version history records who changed what and when.

| Setting | Default | Allowed | What it does |
|:--|:--|:--|:--|
| `idle_minutes` | 10 | 2 to 60 | No key or mouse input in Guest for this long ends it. |
| `sites` (table: site, Offer Guest here, `keep`: Keep Guest here) | none (every site on, and keeping) | a site name of 1 to 80 characters, each once; on or off | Turn Guest off at a site (a weak connection, for example), or let it save nothing there. |
| `guest_stick_mb` | 500 | 100 to 5000 | The most a person can keep on a thin client that starts from a stick, in MB. |
| `guest_disk_mb` | 5000 | 500 to 50000 | The same on a hard disk. |
| `guest_keep_days` | 90 | 7 to 365 | What nobody opened for this long is deleted. |
| `guest_only_tpm` | off | on or off | Keep things only on a thin client with a TPM. |
| `devices` (table) | none | a thin client's name (`thinclient-…`, as the Devices page shows it), a site of 1 to 80 characters, a company (optional); each thin client once | Which site and company each thin client is at. A thin client not listed has no site (on) and no company. |
| `restricted_hours` (table: applies to, value, days, from, to) | none | Company or Site; a name; days empty (every day) or a comma list of Mon..Sun (the day a window starts); from and to both times, not equal; to before from runs overnight; several rows per company or site | During these hours Guest is not offered, except short sessions. A thin client follows its site's rows when its site has any, else its company's (the most specific wins). The thin client's own local time. |
| `office_hours` (table: applies to, company or site, `free_time_only`, from, to, `mon` to `sun`, `holidays`) | none (open all day); a new row: limit off, 09:00 to 18:00, Sunday open, holidays on | Company or Site; a company that exists, or a site of `devices` or `sites` (the page offers only these), once each; both times, not equal; to before from runs overnight | "Limit Guest to free time" (owner, 28 December 2026). While it is on, the office hours are restricted hours on every day that is not ticked under "Open all day on" and is no company holiday. See "Free time" below. |
| `short_sessions` | on | on or off | Short sessions during office hours, and during the older `restricted_hours`. |
| `short_minutes` | 5 | 1 to 30 | How long a short session lasts; the thin client warns one minute before its end, then wipes it ("short-session"). |
| `short_per_day` | 3 | 1 to 20 | Short sessions a person may open a day (the thin client's own day, on any thin client). |
| `short_gap_minutes` | 30 | 0 to 240 | The least time from the end of one short session (or now, while one is open) to the start of the next. |
| `extensions_allowed` | empty (every extension) | at most 200 extension IDs (32 letters a to p) | Only these extensions in Guest. |
| `extensions_blocked` | empty | at most 200 extension IDs; none also in the allowed list | Never these extensions in Guest. |
| `retention_days` | 90 | 30 to 365 | Session rows that started earlier are deleted every day. |
| `log_reader_roles` | empty | existing role names, one per line | Who may read the session log, besides System Manager. |
| `localsend_retention_days` | 365 | 30 to 3650 | P329: LocalSend transfer records older than this are deleted every day. |
| `ticket_max_hours` | 24 | 1 to 24 (never longer) | A session ticket older than this, counted from the time signed inside it (the session's start), is refused (`tc_old_ticket`): that session's events and LocalSend reports are no longer taken; the next sign-in gets a new ticket (MD, 21 December 2026). |
| `role_backfill_done` | off (hidden, read only) | set by the migrate | The role was given to existing users once. |

Every migrate stores the default of each setting not stored yet (`setup.store_defaults`; never changes a saved value):
the settings form loads a single from the database once any value of it is stored, and Frappe showed a number never
stored as 0 (found on the test site, 20 December 2026). A stored value out of range falls back to its default; a row
that does not pass the checks is left out. Refusals when
saving: `tc_setting_out_of_range`, `tc_setting_not_a_number`, `tc_bad_time`, `tc_bad_days`, `tc_bad_level`,
`tc_bad_site`, `tc_duplicate_site`, `tc_bad_extension_id`, `tc_bad_role`, `tc_bad_device`.

## What Guest keeps (`guest_box.py`)

The box is a locked file on the thin client, its key only here. The rules and the bytes on the wire are in the guide
[Work and Guest](../../docs/guides/thin-client-personal.md), section 5. Calls: `open_box`, `start_fresh`, `boxes` (the thin client, by its
approved key), `kept`, `empty` (System Manager; no screen yet). Refusals: `bad_request`, `bad_ticket`, `not_proven`, `too_late`, `already_given`,
`not_open`, `too_many`, `not_available`, `clock`. Reasons for keeping nothing: `off`, `not_passkey`, `new_passkey`, `key_in_clear`, `no_tpm`,
`no_room`, `in_use`. Daily job: `purge`.

## Who, where, when

- **Offered at a thin client** (its start screen, before anyone signs in, `offer`): when its site is on, and either no
  restricted hours are on now or short sessions are allowed. `until`: when the offer next goes away (the start of the
  next restricted hours, when short sessions are off), else none.
- **For a person** (after the company sign-in, `ticket`), in this order: the site off (`tc_personal_off`); the role
  missing (`tc_personal_not_for_you`); outside restricted hours: a normal session. During restricted hours: short
  sessions off (`tc_personal_outside_hours`); the person's short sessions today reach `short_per_day`
  (`tc_short_limit`); the last one ended (or is still open) less than `short_gap_minutes` ago (`tc_short_gap`, with the
  time the next may start); otherwise a **short** session (the row's `short` is set, and the ticket carries it).
- **A running Guest session** learns at its ticket, its start and every beat (5 minutes) its `policy`:
  - `now`: this server's clock in whole seconds, the one `ends_at` was worked out with, so the thin client counts what is left on its own steady clock;
  - the role removed or the site switched off: `allowed: false`, `ends_at: null`; the thin client ends it now;
  - a short session: `ends_at` = its start (the ticket's signed time: when this server wrote the session, in a second ticket too, never the PC's clock) + `short_minutes`, `end_reason` `short-session`, `warn_seconds` 60;
  - a normal session: `ends_at` = when restricted hours next begin (searched 8 days ahead; `null` when none),
    `end_reason` `restricted-hours`, `warn_seconds` 300: the thin client warns five minutes before and wipes it at
    their start. **Restricted hours already on** (the admin added them while it ran): the server stores, once, the
    row's `planned_end` = then + 5 minutes, and every later answer gives that same end, so the five-minute warning
    still comes and beats do not push the end later.

## Calls (`erpnext_drive_integrations.thinclient_sessions.api`)

| Call | Who | Answer |
|:--|:--|:--|
| `offer` GET `device`, `tz` | anyone (the thin client, before sign-in) | `{personal, until}` and nothing else |
| `ticket` POST `profile` (`work`, `personal`), `session_id` (32 hex), `device`, `tz` | the person signed in (the Desk page on a thin client) | `{ok, ticket, user, full_name, profile}`, and for Guest also `short` and `policy`; the session's row is written now; any other open session on that thin client is closed as `unknown` |
| `ticket_proof.challenge` POST `session_id`, `device`, `profile` | the person signed in | P394: `{ok, challenge}`, or `not_needed` while the setting is off |
| `event` POST `ticket`, `kind` (`start`, `beat`, `end`), `at` (unix seconds), `reason` (for `end`: `sign-out`, `idle`, `restart`, `short-session`, `restricted-hours`, `unknown`) | the thin client, with the ticket | `{ok, policy}`: `{}` for Work; for Guest `{allowed, idle_minutes, now, ends_at, end_reason, warn_seconds, extensions_allowed, extensions_blocked}` |
| `live` GET | readers | open Guest sessions heard from in the last 15 minutes |
| `totals` GET `period` (`day`, `week`) | readers | seconds per person, Work and Guest, today or this week (Monday first, the site's time zone) |
| `sessions` GET `limit` (1 to 500), `offset`, `user` | readers | the latest sessions; each with `reason` and `reason_name` ("sign-out", "idle", "restart", "short session ended", "restricted hours", "unknown") and `short` |

Refusals: `tc_not_signed_in` (403), `tc_bad_request` (400), `tc_session_taken` (409, the session id is another
person's), `tc_personal_off`, `tc_personal_not_for_you`, `tc_personal_outside_hours`, `tc_short_limit`,
`tc_short_gap` (403), `tc_bad_ticket` (403, not
signed by this site, without a signed time, or not for this session), `tc_old_ticket` (403, its signed time is more
than `ticket_max_hours` before the server's clock or more than 5 minutes after it), `tc_not_allowed` (the reads, for anyone but System Manager and the
roles named), `tc_not_proven` (403, P394, below).

**A thin client's two names (P394).** Until the image that proves itself, `device` came from the first network card; from
then on it is the node's name, as the Devices page shows it (a desk: `<PC>-d<N>`). Such an image also sends the old name as
`was` (`/session/status`, `offer`, `ticket`). The settings are looked up by the first of these that is listed: its own name, the
old one, for a desk its PC's (`rules.known_as`); so a site or hours set under the old name stay in force. The session log
keeps each session under the name it was started with. Leave a listed old name until that PC runs the new image.

**Only an approved thin client gets a ticket (P394)**: the setting `thinclient_ticket_proof` (Phone App Settings; owner;
`off` by default, `watch`, `on`), in `ticket_proof.py`. When it is not off, the Desk asks `ticket_proof.challenge` for a random
word (this sign-in, session, thin client and profile only; two minutes; once), the thin client's helper signs it
(`POST /session/proof` `{challenge, session_id, device, profile}` answers `{key, signature}`), and `ticket` takes
`challenge`, `key` and `signature` with it. Signed, Ed25519 in hex, lines joined by a newline: `tc-session-v2`, the site's
address (`https://<host>`), the challenge, the session id, the device, the profile,
the helper's older name (`was`; an empty last line without one), so nobody gets another PC's rules by naming it. The key must be in "Thin Client Key"
(`private_network/thinclient_keys.py`) for the same PC: put there by a start that proved an approved TPM (good for
`thinclient_key_days`, 7; 1 to 30), or, without a TPM or when its
proof failed, by the administrator's approval of the code after that (until that approval ends).
`watch` refuses nobody and writes `TPM`, `Approval` or `none` in the session's `proof`; `on` refuses `tc_not_proven`. When the server refuses a
proof the Desk sent, the Desk tells the helper once (`POST /session/proof-refused` `{session_id}`; any error is ignored).
An image without the helper's call shows as `none`: switch on when each remaining `none` is a known
PC, with an administrator there to approve its code. Sessions that already
have their ticket go on. A refused ticket leaves the person signed in to the Desk; it gives no session and no record.

**The ticket** is `v1.<contents>.<signature>`: the session id, the person, the profile, the thin client, its time zone,
when it was issued and whether it is a short session, signed (HMAC-SHA256) with a key derived from the site's own encryption key, used for nothing
else. Only this server can make or check one; the thin client keeps it for the session's events.
**A ticket lasts `ticket_max_hours`** (24 by default; MD, 21 December 2026), counted from the issue time signed inside it,
which is the session's start (a ticket asked again for the same session carries the same time). The caller never
supplies the time. A ticket without a signed time is refused; there is no grace for an older format. So an old ticket
cannot add events or LocalSend records for its person later; a Work session still open after 24 hours is no longer
heard from, and it is closed as `unknown` at the first run of the hourly job once it has been silent for 30 minutes. The next sign-in gets a fresh ticket.

**A session closed for silence goes on at its own next beat** (P198, 27 December 2026; a network break is over): the beat
carries the session's own ticket, which may be as old as any ticket (`ticket_max_hours`, 24 by default), and only its time `at`
must be less than 30 minutes old: the break itself may have been longer. Only when the server itself closed it, the
account is active, no newer session was opened on that thin client or by that person anywhere (by the server's own time), and
the sign-in it was opened with still stands and is the person's newest on a computer (`sso.computer_session_current`; the row
keeps that sign-in's hash in `signin`, unseen). A sign-out, any end the thin client named, a sign-in ended by the phone, an
administrator or the sign-in service, an account switched off and a newer session stay final; so does anything that cannot be
read. It opens once, behind a lock on the row, where all of this is asked again; the beat's answer is unchanged. A new session's
`ticket` is committed first and only then closes the older ones on that thin client, so it holds nobody else's rows; when the
database stops it against a beat (a deadlock), it is written once more. An older session that could not be closed then costs no
ticket: the next session there closes it, or the hourly job, which closes every open session with a newer one on its thin client
also while it is still heard from. Every event reads its row behind a lock, so a beat never writes `open` over a sign-out. In the log it is one session, and its time
counts from its start to its last word with the silence in it, as for a break the hourly job did not meet and for an end that
arrives late. While it is closed, it shows as `unknown` at its last word. No attendance record reads this log.

**Every event may come more than once** (the thin client keeps it until it gets an answer, also across a lost network
and a restart): a start keeps the earliest time, a beat the latest, an end only the first; a session the server closed
as `unknown` gets the thin client's own end when it arrives. A time more than two minutes ahead of the server's clock is
held back. A row missing (deleted) is written again from the ticket.

## The LocalSend transfer record (P329)

Owner, 20 December 2026: "LS: server need to keep a track of who sent whom and what"; on the record: "copy not
requried", "only admin", then "go, add it to this build". Each thin client's LocalSend service (P326,
`integrations/thinclient/`, `thinclient-localsend`) reports every send and receive of the person signed in there, as it
happens; it keeps a report on its data partition while the ERP cannot be reached and sends it later.

**What a record holds** (doctype **LocalSend Transfer**, list `/app/localsend-transfer`, newest first; filters: person,
thin client, file name, result, direction, and the time; search by file name, name or LocalSend name):

| Field | Example |
|:--|:--|
| Time | 20 Dec 2026, 16:05 (the thin client's time, held back to the server's clock plus two minutes) |
| From | `Ravi Kumar ✓ (thinclient-a1b2c3)` (ours: the full name and the thin client), or `LS_john ? (192.168.1.20)` |
| To | `Priya Shah ✓ (100.64.0.7)` (a colleague on one of our thin clients, over the private network) or `LS_xyz ? (address)` |
| File | name, size in bytes, SHA-256 fingerprint |
| Result | `sent`, `accepted`, `declined`, `cancelled`, `failed`, `virus found`, with a short detail (for example "no answer in 60 seconds"); and for an offer refused before the person is asked (no fingerprint: no file arrived): `refused: type not allowed`, `refused: too large`, `refused: busy`, `refused: receiving off`, `refused: outside the organization`, `refused: nobody signed in` (at most 20 a minute per sender address; the thin client counts the rest and puts the count in that address's next record) |
| Saved in Drive | for an accepted file received by one of ours: `Guest/Downloads/<name>` of the receiver, and Drive's link when Drive gave the file's id |

**Never** a copy of the file. Transfers between two devices that are not ours are not seen. A transfer between two of
our thin clients is two records (the sender's "Sent" and the receiver's "Received").

**Who:** System Manager only, read only (no edit, no delete; the list's report and export are allowed). Only the
daily job deletes. The doctype is not marked "read only" in Frappe (Frappe then gives it no list page: "Page
localsend-transfer not found", found on the test site on 20 December 2026); its permissions give System Manager read,
report and export only, and its controller refuses (`ls_read_only`) any insert but the report's, any change, and any
delete but the daily job's.

**The call** `erpnext_drive_integrations.thinclient_sessions.localsend_api.report` POST (JSON): `ticket` (the Work
session's ticket the thin client already holds for the session log), `id` (32 hex, made by the thin client), `at`
(unix seconds), `direction` (`sent`, `received`), `result` (sent: `sent`, `declined`, `cancelled`, `failed`;
received: `accepted`, `declined`, `cancelled`, `failed`, `virus`, `refused-type`, `refused-size`, `refused-busy`,
`refused-off`, `refused-outside`, `refused-signed-out`), `file_name`, `file_size`, `sha256`, `detail`,
`peer_alias`, `peer_address`, `peer_fingerprint`, `peer_verified`, `peer_full_name` (kept only when verified),
`drive_path`, `drive_link` (https only; kept only for a received, accepted file), and optionally `user` and `device`.
Answers `{ok}`, or `{ok, duplicate}` for an id already recorded. The person and the thin client come from the ticket
alone (signed by this site, P236); the report cannot choose them.

Refusals: `tc_bad_ticket` (403, not a ticket from this site), `tc_old_ticket` (403, the ticket is older than
`ticket_max_hours`), `ls_not_work` (403, a Guest session's ticket),
`ls_other_user` (403, the report names someone other than the ticket's person), `ls_other_device` (403, another thin
client), `ls_id_taken` (409, the id is another thin client's or person's report), `ls_outside_session` (403, a time
more than 30 minutes after the session's recorded end or more than a day before its start: an old ticket cannot add
transfers later), `ls_bad_request` (400).

### Transfers from and to a Windows client (P198)

The same record, the same section on Admin's tab "Thin clients". The Desk in the Windows client
(`integrations/desktop-client/`) asks for a ticket and hands it to that program's helper with `/session/begin`, as on a thin
client, again every 30 minutes; the helper sends the same `report`.

`localsend_api.windows_ticket` POST `device` (the PC's name: letters, digits and `-`, at most 63): answers `{ok, ticket}`.
Refusals: `ls_signed_out` (403: not signed in, or not a sign-in on a computer in P172's sense, or ended),
`ls_bad_request` (400). In `report`, a Windows client's ticket is refused with `ls_signed_out` (403) once its sign-in has
ended and `tc_old_ticket` (403) after an hour: the helper keeps the report and sends it with the same person's next ticket.

| Someone could try to | What stops it |
|:--|:--|
| use the ticket for more: a Work session, Guest, the blocked web addresses | it is signed with a key of its own; the thin clients' calls answer `tc_bad_ticket`. No row in the session log |
| report as another person, or choose the time | the person comes from the server's session at the ticket, the time is the server's own when the report arrives (a report sent late carries the later time) |
| pass a PC off as a thin client | the device is recorded as `Windows client <name>`, which no thin client can be called; the name itself is only what the PC says |
| use an old or copied ticket | an hour at most, and every report checks that the sign-in still stands: a sign-out, a newer computer sign-in (P172) and an end at the sign-in service stop it at once |
| name a colleague as a verified other side by its own word, or put a link before an administrator | the PC is in the person's hands, so the other side is never marked ✓ and its full name is not kept (the LocalSend name and address are); a Drive path or link is dropped |
| put a tick into a device's own LocalSend name | symbols and invisible characters are taken out of it here, in the Desk and in the helper |

What is left: a signed-in person can write untrue reports about their own transfers, under their own name, also from a PC
browser. The number of reports is not limited, as for a thin client. No setting: the hour and the 30 minutes are fixed in
code. `tests/test_localsend_windows_client.py`.

**The tick for Windows clients: the ERP vouches** (contract, section 2). A PC's own word about its person is never shown as
proved. Its Desk asks for a statement, its helper sends that to the others, and their Desk asks the ERP about it.

- `localsend_api.peer_statement` POST `address` (a private-network address: `100.64.0.0/10` or `fd7a:115c:a1e0::/48`, in its
  one written form): `{ok, statement, expires_in: 600}`. Refusals: `ls_signed_out` (403: no live sign-in on a computer),
  `ls_bad_request` (400), `ls_too_many` (429: more than 60 in an hour by one person).
- `localsend_api.check_statement` POST `statement`, `address`: `{ok: true, full_name}` or, for every other case, the same
  `{ok: false}`: unknown, 10 minutes old, another address, the sign-in ended, the account switched off, not signed in, or more
  than 1200 questions in an hour by one person. The name is the ERP's own.
- `report` takes `peer_statement` (optional). When it was made for exactly `peer_address`, and the transfer's `at` lies within
  its 10 minutes (2 minutes either way for the PC's clock), the other side is recorded with ✓ and the ERP's name. Anything else
  is recorded as before, never refused for it. `peer_verified` from a Windows client still counts for nothing.

A statement is 256 random bits; the ERP keeps only its SHA-256 (the Redis cache) with the person, the sign-in, the address and
the time, for 2 hours: 10 minutes for the check, the rest for reports that arrive late. Used from another device it fails on
the address, which the receiver takes from the private network. When an address passes to another PC, a statement of the PC
before is good there for what is left of its 10 minutes, and only if that sign-in still stands. What is left: whoever
received someone's statement can, in their own report, name a transfer with that person that never happened, with its time in
the statement's 10 minutes (2 more either way) and within 2 hours. It is recorded under the reporter's own name and device,
with the other person marked ✓. The other person's own report of the same file (same SHA-256) is then missing: compare the two
before relying on such a line. All fixed in code.

## The web sites list (P374)

Since 26 December 2026 this is one list for the thin client and the Windows client: requests, the three questions, the ticks "Upload files" and
"Download files", the never list (`web_never.json`), the log, all settings and codes are in the guide
[The Web app](../../docs/guides/thin-client-web.md), section 6.

The page **Websites** (`/thin-client-web-sites`, System Manager; a tab of Admin) keeps the thin
clients' Web window sites: each site (name, address), its other addresses (indented beneath it), the "Camera and
microphone" tick, and the addresses a listed site's own page asked for and the thin client refused ("blocked", with
Add and Ignore). Guide: [Thin clients](../../docs/guides/thin-clients.md), section 23a.

| Setting | Default | Range | Who |
|:--|:--|:--|:--|
| sites | none (read once from the settings in force) | 0 to 20 (100 with `all_thin_clients_new`); a name of up to 40 letters, digits, spaces and `.,()&/-`; a plain `https://` address with a host name | System Manager, on the page |
| addresses per site | the site's own host | 1 to 20 host names (with their subdomains), at most 100 together (400 with `all_thin_clients_new`); no IP addresses, no private names | same |
| Camera and microphone | off | per site | same |
| blocked addresses kept | | 50 per site (more are not recorded); 200 in one report from a thin client | fixed in code |
| site config `cloud_thinclient_settings_publisher` | not set: Save answers "Not saved" | `url` `http://` to a private address or `https://`, no path; `token` 32 to 200 of `A-Za-z0-9._~-` | the deployment profile |

**Calls** (`thinclient_sessions.web_sites_api`): `get` (GET), `save` (POST `{version, sites: [{id, name, address, media,
upload, download, addresses}]}`; answers `{ok, message, sites}` or `{ok: false, error, message}`: `needs_confirm` (`hosts`) for an address
that would get uploads (new
beneath a site with the upload tick, or there when the tick comes) and that the entry's `confirmed` list does not name, `not_address` for an address that is not one,
`not_saved` for anything else, a limit included, and when the publisher did not take it), `ignore` (POST `{site, host}`), and the thin client's `blocked` (guest, POST `{ticket, items: [{site,
host, count, last}]}`, at most 600 calls a minute per address, refused (`ws_unavailable`, 503) on a Frappe without its rate limiter; answers `{ok, new}`; `tc_bad_ticket`, `tc_old_ticket`, `tc_session_ended` and
`ws_not_work`, all 403), and with the same ticket and limit `ask_from_pc` (POST `{ticket, url, from_url, reason}`) and `mark_for_pc` (POST `{ticket}`; answers `{ok, name, strength, now}`): guide
`docs/guides/thin-client-web.md`, section 6. The texts are the agreed ones: "Saved. Thin clients use it within a minute.", "Not saved.
Nothing was changed. Try again.", "This is not a web address: {text}.", and the alert line "{site} needed an address
that is not allowed: {host}." (source `thinclient-web`, linked to the page; one per site and address). No person is
stored with a blocked address. Changes to the list are in the doctype's version history (who, what, when).

## Jobs

- **Hourly** `close_stale`: an open session not heard from for 30 minutes is closed as `unknown` at its last beat
  (a power cut, a lost network); its next beat may open it again ("goes on", above).
- **Daily** `purge`: sessions that started more than `retention_days` ago are deleted.
- **Daily** `localsend_api.purge` (P329): LocalSend transfer records older than `localsend_retention_days` (365 by
  default) are deleted.

## Free time (`office_hours`; owner, 28 December 2026)

- A row makes the same windows as `restricted_hours` (`rules.office_windows`), so everything after `windows_for` is one
  rule and the thin client's answers keep their form. Rows of both kinds for the same name add up. A site with any row of
  its own ignores its company's; a site's row with the limit off means open all day there.
- A day open all day, or a holiday, is open from midnight to midnight. Overnight hours are two windows, one on each day.
- **Holidays** (`free_time.py`): the list assigned to the company in Frappe HR for that day (Holiday List Assignment), else
  the Company's default list. Full days count, weekly days off too; a half day is an ordinary day. A site uses the company
  of each thin client; one without a company uses the only company there is, when there is just one.
- No list, or one that ended: ordinary days, and the settings page says so (`holiday_notes`, shown by the page's script).
  What cannot be read never stops an answer or the settings page: one line an hour in the Error Log, ordinary days.
- The page's words are in `rules.TEXTS`, the labels in the doctype Thin Client Office Hours.

## Tests

`tests/test_thinclient_sessions.py`: the settings, their defaults and ranges, every refusal code; the role (given at
creation and once at the migrate, never given back after removal; removing it refuses Guest and ends a running
session at its next beat); the site switch; restricted hours (several windows and days, the site over the company,
overnight, the thin client's time zone); short sessions (their end and warning, the gap, the daily limit on the thin
client's own day); a session crossing into restricted hours (its end at their start, the five-minute warning, a stable
end when they were added while it ran); the ticket (a changed or foreign one refused); Work and Guest sessions
logged, every end reason, resends without duplicates, a cut connection, the stale and retention jobs, the live view,
totals per day and week, readers only; the Desk page's calls in order (run with node). P329: the LocalSend record
(the ticket's person and thin client, another person or thin client refused, a Guest ticket refused, the same id
twice, another's id, an old ticket after its session, bad values, an unverified full name never kept, the retention
job and its setting, System Manager only, read only, the menu entry).

## Reuse

Independent of the rest of the add-on apart from the Desk menu entry and the Desk page's block. `rules.py` can be used
by another Frappe app as it is.

## Licenses

Our own code, under the repository's licence (AGPL-3.0-or-later). The thin client's block list and its sources' licences
are in `integrations/thinclient/blocklist-lock.json`.
