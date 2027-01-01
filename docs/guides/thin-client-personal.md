# Work and Guest on thin clients, and the session log (P236)

**State:** built on its branch (13 December 2026) for the single update; the thin client's side tried in the virtual
PC (section 7), not yet on a real office PC or on the test site's ERP. Development is assisted by AI agents (Claude
Code).

**The name:** since 28 December 2026 every screen says **Guest** (owner: "ok, lets call this 'guest' instead of 'personal'"), and so does this guide,
also where it tells of earlier days. The code, the session record, the refusal codes and the role "Personal profile on thin clients" keep the
old word. A thin client shows the new name with its next update.

## 1. What it is for, and who uses it

The owner decided (13 December 2026) that a thin client may offer, next to the usual **Work** kiosk, a **Guest**
profile: a full Chromium for the person's own use, with tabs, the address bar, windows, Chrome Web Store extensions and
their own Google sign-in. It is sealed from the company (the internet only). It was kept in memory only; since 28 December 2026 what a person
does there can stay on that thin client, only for them (section 4). The owner then
asked that the admin knows who is on Guest and that a log keeps how long each person spent on Guest and Work
("admin should be able to know whos on private profile. a log should be kept how lona a user spent on private and work
profiles"). The final design of who may use it and when was given the go the same day ("ya go"): a role everyone has
by default, a per-site switch that is on by default, restricted hours, and short sessions during them.

| Role | Uses it for |
|:--|:--|
| Office staff | Work, as always; Guest where it is offered, after signing in with their company account |
| Admin (System Manager) | takes the role away from a person; switches a site off; sets restricted hours and short sessions; idle time, extension lists, retention; names who may read the log |
| Log readers (roles the admin names) | who is on Guest now; time per person per day and week; the latest sessions |
| Operator | the machine settings of Guest (memory, ports, extension sources) in the thin clients' signed settings; builds the image with the block list |
| Owner | which sites and hours; how a misuse report is handled |

**What is recorded, for both profiles:** who, which thin client, which site, which profile, the start, the end, the
duration and how it ended. **Never** the sites visited, page titles, searches, downloads or anything typed. The thin
client has no record of them to send: the DNS filter counts refusals but keeps no names, and the profile is wiped. The
start screen said under each button: "Your time here is recorded under your name."; Guest adds "Nothing is saved".
**Replaced on 15 December 2026** (owner: the notices go into one user agreement, accepted at registration and once a
month, which is not built yet; until then they are not shown, a known exception on the private record): the start
screen, the Guest bar, the Guest start page and the Desk's note on a thin client no longer say that time or use
is recorded. Personal still says "Nothing is saved". The record itself is unchanged. The Desk's part reaches the
screen with the next ERP release; the thin client's part with the next thin-client update.

## 2. Setting it up from scratch

1. **The ERP side** comes with this application: `bench migrate` creates **Thin Client Profile Settings** and
   **Thin Client Session**, creates the role **Personal profile on thin clients** and gives it, once, to every
   existing user. Every user created later gets it as they are created. Work sessions are logged from the first thin
   client with the P236 image.
2. **The thin clients** run an image with P236 (`thinclient-profile-ctl`). The machine settings (section 5) have
   defaults that suit most PCs.
3. **Name the thin clients' sites** (needed for the site switch, site hours and the site column): **Thin Client
   Profile Settings**, table **Devices**: each thin client's name as the Devices page shows it (`thinclient-xxxxxx`), its
   site, and its company if there are several.
4. **Who may read the log:** **Log reader roles** (System Manager always may).
5. **Where it is not wanted:** table **Sites**, the site with **Offer Guest here** off (a weak connection, for
   example). Every site not listed offers it.
   **Where it must save nothing:** the same row with **Keep Guest here** off.
6. **When it is not wanted:** a row per company or site with **Limit Guest to free time** on (SOP). Off at the start: open
   all day. The older table **Restricted hours** goes on working for other hours.
7. Check on a thin client: the start screen shows **Work** and **Guest** within a minute.

## 3. The workflow

### Starting

1. The thin client starts on its start screen. Every minute, and at every start of the kiosk, it asks the ERP whether
   Guest is offered here and now: its site is on, and either it is outside restricted hours, or short sessions are
   allowed. If not, the start screen goes straight to the Desk's sign-in, as before. If the offer ends while the choice
   is on screen (the hours begin, the site is switched off), the start screen goes on to the Desk's sign-in within five
   seconds.
   A stick that has just been approved by an administrator (its approval page opens the Desk itself) is sent back to the
   start screen once when Guest is offered, so the choice is shown there too (`thinclient-tailnet`; found in the
   single update's test, 13 December 2026).
   **A slow answer** (single update, 13 December 2026): once the Desk answers, the start screen waits for the ERP's
   answer on Guest, showing "Getting your options", at most `personal.offer_wait_seconds` (20 s by default). Without
   an answer by then it goes on to the Desk's sign-in (Work), and the thin client keeps asking every five seconds. When
   the answer then offers Guest and nobody has signed in to Work yet, the start screen comes back with the choice.
   A Work session that has begun is never interrupted. An ERP without the offer call (an HTTP error) counts as an
   answer: "not offered", so such a site never waits.
2. If it is, the start screen shows **Work** and **Guest**, each with its notice.
3. Either way the person signs in to the Desk with their company account. For Guest the passkey is asked for anew, also when the sign-in
   service still holds a login (`start_signin?guest=1`). The Desk asks the ERP for a **ticket** for
   this session and hands it to the thin client; the thin client logs the start.
4. **Work:** the Desk, as always.
5. **Guest:** the ERP checks, in this order, the site, the person's role, and the hours: outside restricted hours a
   normal session; during them a **short session**, if short sessions are on, the person has not had the day's number
   of them, and the last one ended long enough ago. If they may, the Desk signs itself out at once (the personal
   browser gets nothing from that sign-in: no cookies, no tokens; it is another Linux user with its own empty profile)
   and the personal browser opens on its own screen: one row only, the browser's own tab row, with a red **End** at
   its right end (section 3a). If they may not, the Desk says why and offers to continue to Work.

### During

- Every five minutes the thin client tells the ERP the session is still open (a "beat"). The answer can move or remove
  a planned end, or end Guest at once when the admin has switched the site off or taken the person's role away.
- Before a planned end End counts down: "End (5 min)", "End (4 min)" ... five minutes before restricted hours begin,
  "End (1 min)" one minute before a short session ends (177c, replacing the bar's "Guest ends in N min").
- Downloads go to the session's own Downloads folder, in memory, and go with it.
- No sound: Personal has no sound device, no microphone and no camera, so a video in it is silent. Whether it gets
  sound is the owner's choice, still open (28 December 2026); until then it stays so.

### 3a. What the person sees (items 177-177c; owner, 28 December 2026)

The owner's order of 28 December 2026 ("go, build" for items 177-177c; then "lets just keep End only", all other rows
gone) replaces the purple **Personal** bar of 13 December 2026 (P236), its notice, sway's title row and the browser's
own minimise, maximise and close buttons. The person sees **Guest** wherever the screens used to say Personal (the
texts agreed with the owner on 28 December 2026, word for word); the internal names stay (`profile=personal`, the role
"Personal profile on thin clients", the codes, the log's "Personal").

| Situation | What the person sees | What they can do |
|:--|:--|:--|
| The start screen, Guest offered | **Guest** / "Your own browsing. Sign in first. Nothing is saved on this PC." | pick it, or Work |
| The browser's first page | **Guest** / "Nothing is saved on this PC." / "Press **End** when you finish." | browse; press End |
| During the session | one row: the tabs, "+", and a red **End** at the right end | press End: it ends at once |
| Five minutes before restricted hours begin | **End (5 min)**, counting down a minute at a time | press End, or let it end |
| One minute before a short session ends | **End (1 min)** | press End, or let it end |
| Many tabs | the tabs get narrower; never under End | |
| A page opens a sign-in or payment window, or a link opens in a new window | a new tab in the same window, still linked to the page that opened it | finish there; it may close itself |
| A website asks for full screen | nothing happens (refused, as since 13 December 2026) | |
| A site's upload button, Save as | the file chooser over the browser, in the middle, below End | pick a file or Cancel; a click on the browser behind brings the chooser back in front |
| The screen is locked | the lock screen; End is not shown over it | unlock |

How it holds:

- **End is not part of the browser.** It is its own small program (`tcpersonal-end`, the kiosk user, started by sway
  and started again whenever it ends) drawing a layer surface at the screen's top right corner. It is drawn and pressed
  while the browser hangs (tried with every browser process stopped, 28 December 2026). It asks
  `thinclient-profile-ctl` for `personal-end`, the kiosk user's right the bar had; the personal browser gets no new
  right. It asks for the status every second beside its drawing; an answer that does not come is no answer, not "no
  session": End stays as it was, its countdown going on by itself, and goes only on the answer that no session runs
  (review of 29 December 2026: End must not go away while the company's server is slow).
- **No page can cover it or take its press:** the personal browser's own Wayland socket has no layer shell, and its
  full screen stays refused (the policy `FullscreenAllowed` false and `tcwindow`), so End always lies over the
  browser's own tab row, which no page can draw on. A page can draw a red box inside its own area, never in that row.
- **Where exactly:** Chromium keeps the right end of its tab row free for the window's three buttons; End lies over
  them (104 x 40 at display scale 1, times the browser's display scale; wider when "End (5 min)" needs it). Their order
  is written into the profile (`gtk-decoration-layout=:minimize,maximize,close`), so the free width never depends on a
  default.
- **On the press:** End acts when the button goes down (the trial of 28 December 2026: sway's first press on a new
  surface could lose its release).
- **One window:** our extension in the personal browser (`personal-extension`) opens a page's sign-in or payment
  window as a tab (window.open without the size words; "noopener" and "noreferrer" kept), and moves any tab that lands
  in another window into the first. The page keeps its link to the page that opened it (`window.opener`,
  `postMessage`, closing itself). A window it cannot make a tab floats over the first, the whole screen, so End lies
  over its buttons too; closing it shows the first again.
- **Dialogs:** a dialog window (the file chooser, Save as) floats over the browser, centred, with the keyboard, and
  comes back in front when the browser behind it is clicked (guide [thin clients](thin-clients.md), "Dialog windows
  stay above their window"). It stands below End (its box starts End's height down, at the browser's display scale),
  so a click on the dialog's corner or its close button never lands on End.
- **The lock screen lies above End:** End is on sway's "top" layer and the lock window is full screen on every monitor
  (drawn above that layer); while the screen is locked End is taken away as well.

### Ending

| How it ends | Reason in the log | What happens |
|:--|:--|:--|
| Work: Sign out on the Desk | `sign-out` | the start screen again when Guest is offered here; else the sign-in page, as before |
| Guest: **End** (on its press), or its last window closed | `sign-out` | wiped; the start screen |
| Guest: no key or mouse for the idle time | `idle` | wiped; the start screen |
| Guest: restricted hours begin | `restricted-hours` ("restricted hours") | warning five minutes before; wiped at their start |
| Guest: a short session's time is up | `short-session` ("short session ended") | warning one minute before; wiped |
| Guest: the site switched off or the person's role taken away | `sign-out` | at the next beat (five minutes at most); wiped |
| The kiosk restarts, the PC shuts down or restarts | `restart` | wiped (a restart wipes everything anyway: it lives in memory) |
| Power lost, network gone, a crash | `unknown` | the thin client closes it at its next start at the last beat; the ERP closes a session it has not heard from for 30 minutes, and opens it again at its next beat when nothing newer began and its sign-in still stands |

**The wipe:** the personal browser and its DNS filter are stopped, every process of the personal user is killed, its
memory folder (profile, extensions, cache, downloads) is unmounted and removed, its firewall rule is dropped.

## 4. The rules (logic)

| Rule | Decided | Why |
|:--|:--|:--|
| A role, "Personal profile on thin clients", given to everyone by default (new users as they are created, existing users once at the migrate); the admin removes it from anyone | owner, 13 December 2026 ("ya go") | default to allow; one place to keep a person out |
| A per-site switch, on by default | owner, 13 December 2026 | turn it off at a site with a weak connection |
| Restricted hours per company or site, several windows and days, none by default; the site's own rows win over the company's; the thin client's local time from its settings; overnight allowed | owner, 13 December 2026; "site's rows win" is the design's reading of "per company or site" | |
| **Limit Guest to free time**, per company or site, off at the start: office hours (9:00 to 18:00), "Open all day on" (Sunday), "Also on company holidays" (on). In office hours only short sessions, outside them no time limit; the block list, the sealed network and the wipe when idle stay | owner, 28 December 2026 ("let admin give unrestricted usage of personal session during sundays and evening hours after office / build it as a configurable choices") | adds to the restricted hours of 13 December 2026, replaces nothing |
| It makes the same rule underneath as restricted hours: the same warning and wipe when office hours begin, the same answer to the thin client, so no new stick. Older rows go on unchanged; both kinds for one name add up | design, 28 December 2026 | one rule, two ways to fill it in |
| The site before the company: a site with any row of its own ignores its company's. A site's row with the limit off means open all day there, even where its company has the limit | owner, 13 December 2026 (site before company); the row that is off: design, 28 December 2026 | |
| "Open all day" is the calendar day, midnight to midnight, also with overnight office hours | design, 28 December 2026 | |
| Every full day in the company's holiday list counts, weekly days off too; a half day is an ordinary day. The list assigned in Frappe HR for that day comes first, then the Company's default list | design, 28 December 2026 | the same list as for leave |
| No holiday list, one that ended, or no company known: holidays are ordinary days, and the settings page says so; no alert | design, 28 December 2026 | |
| Short sessions during restricted hours: on, 5 minutes (1 to 30), at most 3 a day (1 to 20), 30 minutes between them (0 to 240); a 1-minute warning, then wiped ("short session ended") | owner, 13 December 2026 | a quick personal errand without opening the hours |
| A normal session when restricted hours begin: a 5-minute warning, then wiped ("restricted hours"). The warning comes before they begin, so Guest never runs inside them; hours added while a session runs give it 5 minutes from then | owner, 13 December 2026; the timing is the design's reading | |
| This replaces the earlier per-person and per-role allow rules and the company switch that was off by default | owner, 13 December 2026 ("ya go"; replaced the same day, before anything was built on the test site) | |
| A company sign-in before Guest, only to record who and when; nothing of it carried into Guest | owner, 13 December 2026 | the company knows who used its connection |
| Sealed: the internet only (no office network, no private network, no company hosts) | owner, 13 December 2026 | a personal browser must never reach the company's systems |
| ~~Nothing saved: memory only, wiped at sign-out, idle (default 10 minutes, 2 to 60), a planned end, every restart~~ | owner, 13 December 2026; replaced by the next row, 28 December 2026 | the next person finds nothing |
| What a person does in Guest stays on that thin client, in a locked box only their own passkey opens. The next person finds nothing. Nothing is kept beside Windows, on a stick without room, or where it is switched off; then all is wiped as before. Guest still ends when idle | owner, 28 December 2026 | people had to sign in to their own sites every time |
| The key of the box is only at the server and given for one session: after a new passkey sign-in, to a thin client that proved itself. One sign-in gives one key | design, 28 December 2026 | a stolen stick, a login that is still open or a false device name opens nothing |
| Deleted: at "Start fresh"; when the person has left (the staff record says Left) or their account is deleted; after 90 days without use; by an administrator. An account that is only switched off loses nothing | owner (90 days), design, 28 December 2026 | a lost phone or a suspension lasts days |
| A passkey the box does not know gets no key and deletes nothing. What happens later is **not decided yet** (`guest_box.new_passkey`) | open | it may be the person's new phone, or somebody who had the account recovered |
| A thin client that keeps its own key in the clear keeps no box; "Keep only on PCs with a TPM" is off | design, 28 December 2026 | see the limits in section 5 |
| A public block list (adult, gambling, malware) in a DNS filter | owner, 13 December 2026; DNS filter and list chosen in the decision log | the company's connection and name |
| Extensions: every Web Store extension by default; the admin may allow only some or block some | owner, 13 December 2026 | "a full Chromium" |
| One log for both profiles; never what the person does; kept 90 days by default (30 to 365) | owner, 13 December 2026 | time spent, not surveillance |
| No sound device, no microphone, no camera (its unit lists the screen only) | "no camera, no microphone" from 22 December 2026; sound: the owner's choice open, kept silent as today (review of 28 December 2026, choice B) | a personal browser never listens; sound waits for the owner |
| The ERP decides; the thin client only carries out | design, 13 December 2026 | roles, sites and hours are kept where the people are |
| A session ticket lasts 24 hours (admin setting `ticket_max_hours`, 1 to 24: shorter, never longer), counted from the time signed inside it (when the server wrote the session), with 5 minutes' allowance for a clock ahead; older, too far ahead or without a signed time: refused (`tc_old_ticket`, `tc_bad_ticket`), no grace for an older format. A Work session still open after 24 hours is no longer heard from and is closed as `unknown` at the first run of the hourly job once it has been silent for 30 minutes; its LocalSend reports after that are refused. The next sign-in gets a fresh ticket | MD, 21 December 2026 ("ok go with private network and 24 hours"); owner agreed (P350) | an old ticket can no longer add sessions or LocalSend records for its person |

## 5. In the code

### The ERP (module `thinclient_sessions`, `erpnext_drive_integrations/thinclient_sessions/README.md`)

**Thin Client Profile Settings** (System Manager; defaults in one place, `rules.py`; checked on save; Frappe's version
history records who changed what and when):

| Setting | Default | Range |
|:--|:--|:--|
| `sites` (site, Offer Guest here, Keep Guest here) | none: every site on, and keeping | each site once, 1 to 80 characters |
| `guest_stick_mb`, `guest_disk_mb` (space per person) | 500, 5000 | 100 to 5000, 500 to 50000 |
| `guest_keep_days` (days without use) | 90 | 7 to 365 |
| `guest_only_tpm` | off | on or off |
| `devices` (thin client, site, company) | none | thin client names as on the Devices page |
| `restricted_hours` (Company or Site, name, days, from, to) | none | days empty or Mon..Sun; both times, not equal; overnight allowed; several rows |
| `office_hours` (Company or Site, name, limit to free time, from, to, Mon to Sun, holidays) | none; a new row: off, 09:00 to 18:00, Sunday, holidays on | each name once per level; both times, not equal; overnight allowed |
| `short_sessions` ("Short sessions during office hours"; the older rows too) | on | on or off |
| `short_minutes` | 5 | 1 to 30 |
| `short_per_day` | 3 | 1 to 20 |
| `short_gap_minutes` | 30 | 0 to 240 |
| `idle_minutes` | 10 | 2 to 60 |
| `extensions_allowed`, `extensions_blocked` | empty | at most 200 IDs each; none in both |
| `retention_days` | 90 | 30 to 365 |
| `log_reader_roles` | empty | existing roles |
| `ticket_max_hours` (P350) | 24 | 1 to 24: shorter, never longer |

The role: **Personal profile on thin clients** (no Desk access). Refusal codes when saving: `tc_setting_out_of_range`,
`tc_setting_not_a_number`, `tc_bad_time`, `tc_bad_days`, `tc_bad_level`, `tc_bad_site`, `tc_duplicate_site`,
`tc_bad_extension_id`, `tc_bad_role`, `tc_bad_device`.

Calls (`erpnext_drive_integrations.thinclient_sessions.api`): `offer` (anyone, the thin client before sign-in: only
offered or not, and until when), `ticket` (the person signed in), `event` (the thin client, with the ticket: start,
beat, end; for Guest the answer is the policy: `allowed`, `idle_minutes`, `now` (the server's clock, the one `ends_at` was worked
out with), `ends_at`, `end_reason`, `warn_seconds`, the extension lists), `live`, `totals`, `sessions` (log readers). Refusal codes: `tc_not_signed_in`, `tc_bad_request`,
`tc_session_taken`, `tc_personal_off`, `tc_personal_not_for_you`, `tc_personal_outside_hours`, `tc_short_limit`,
`tc_short_gap`, `tc_bad_ticket`, `tc_old_ticket` (P350: the ticket is older than `ticket_max_hours`), `tc_not_allowed`. Jobs: hourly `close_stale` (30 minutes unheard: `unknown`), daily
`purge` (retention).

The admin page `/thin-client-sessions` (log readers; since P369 step 1 also under Admin, tab **Thin clients**, section
**Sessions**, the same cards; desk-portal.md, "The Desk's tab row for every application"): who is on Guest now (person, thin client, site, since when);
time per person for Work and Guest, today and this week; the latest sessions with how they ended.

The Desk page on a thin client (`www/place_holder.html`, block "P236"): asks the helper for the session's id, gets the
ticket, hands it over; for Guest signs itself out; shows the `tc_personal_*` and `tc_short_*` refusals in words.

### What Guest keeps: the box and its key (`thinclient_sessions/guest_box.py`)

Version 4 of what the server and the thin client agreed on. The thin client's half comes with its next update; until then nothing is kept.

**The rule behind everything: whatever goes wrong, Guest opens and keeps nothing.** No answer, an answer that is not understood, `keep: false`, `ok: false`:
the box stays closed and the page says "Nothing is saved on this PC."

#### Words
- **Machine**: the approved PC itself, not its name. The server knows it by its TPM where it proved one, else by the machine key of the private network that was approved.
  A machine approved under another PC's name has other boxes; a PC that is renamed keeps its own.
- **PC**: the thin client's name without its desk's ending (`office-7-d2` is desk 2 of `office-7`). Only for people to read, and to find the PC's key.
- **Desk**: shares its PC's room, but only when the PC itself signs too ("the key for this session").
- **Room**: 32 lower-case hex digits, random, made by the thin client when it makes the open room, kept in it. A new room (a stick written again) is a new number.
- **Box**: 32 lower-case hex digits, random, made by the server. It is the name of the box's file: no person's name on the disk.
- One box, one key for each person + machine + room. The key: 32 random bytes, made by the server at the first use.
- **Session key**: the thin client's Ed25519 key (section 14 of `integrations/desktop-client/CONTRACT.md`, `Thin Client Key` at the server). Nothing here works without it, whatever the setting
  `thinclient_ticket_proof` says: a name alone proves nothing.
- **The room belongs to one server.** Beside the room's number the thin client keeps the server's address (origin). It neither reports nor deletes boxes of another address, and asks no key for them.

#### Before the key
**a. How the session key is kept.** One new field in the waiting message (`waiting.announce`): `kept` = `vault`, `clear` or `memory`. The administrator's approval records it with the key.
A key that came with a TPM proof counts as `tpm`, and only because such a key is never written to a stick or disk. **That is a rule: a key that is written anywhere outside a vault says `clear` in the request, also when a TPM proved it.**
The word is the thin client's own statement, not a proof; a PC that lies harms only its own users. Without the field, or with another word: `clear`. So a thin client without a TPM that was approved before this has no box until it is approved again.

**b. The start screen: `offer` gets one more field,** `"keep": true | false`: whether this site keeps things in Guest. Missing (an older server) = false.
"Kept on this PC, only for you." only when `keep` is true and the thin client has an open room. Otherwise "Nothing is saved on this PC."

**c. Guest always signs in anew.** When Guest was chosen, the thin client does not open the Desk's address but
`/api/method/erpnext_drive_integrations.portal.sso.start_signin?guest=1`. The server notes the time, and the sign-in service asks for the passkey even when it still holds a login.
The start time travels with that one sign-in's own `state` and is compared with the `auth_time` of the verified token, without any tolerance. It does not depend on how the person is named at the sign-in page (typed or not).
When the browser still held another person's login, the server ends that one first and the next round may begin without this mark: safe, but that Guest keeps nothing.
A sign-in that is older than this start, or that began in another way, opens Guest as today, but gives no key. An older server ignores the parameter.

**d. The ticket.** The Desk page now asks the thin client's helper for its proof (`/session/proof`) for every Guest session, whatever `offer` says about `ticket_proof`.
The passkey is noted in the ticket only when all of this holds as the ticket is made: the thin client proved itself; the sign-in came through the thin clients' gate; it was made with the
person's own passkey at most 10 minutes ago and after c. The ticket then names the passkey (as a fingerprint of its credential id), this one sign-in and the thin client's proven key.

#### `open_box` (POST, no sign-in): the key for this session
When: right after the session's ticket, at most **120 seconds** after the time signed in it, before the browser starts.

| Field | What |
|:--|:--|
| `ticket` | this Guest session's ticket, as `event` takes it |
| `device` | the thin client's name; the same as in the ticket |
| `room` | the room's number |
| `medium` | `stick` or `disk` |
| `free` | `1` when a new box still has room here, else `0` |
| `kept` | how this session key is kept now: `tpm`, `vault`, `clear`, `memory`; from a desk the worse of the desk's and the PC's |
| `seal` | 64 hex: the public half of an X25519 key made for this one request |
| `key`, `signature` | the session key that proved the ticket (64 hex), and its Ed25519 signature over the text below (128 hex) |
| `pc_key`, `pc_signature` | only from a desk: the PC's own session key and its signature over the same text |

Signed text, UTF-8, lines joined with `\n`, none at the end:
`tc-guest-open-v2`, origin, device, session id, room, medium, free, kept, seal, SHA-256 of the ticket (64 hex).

The PC signs for a desk only when the desk runs on it: it makes the text itself from what the desk's session gave it, and signs nothing it was only handed.

Answer with a key:
`{"ok": true, "keep": true, "box": "<32 hex>", "new": true|false, "space_mb": 500, "sealed": {"key": "<64 hex>", "data": "<64 hex>", "tag": "<64 hex>"}}`
- `new: true`: make the file. **It never overwrites a file that is there;** then keep nothing.
- `new: false` and no such file (for example the server was put back from an older backup): make a new file with this key.
- `new: false` may also come when `free` was 0 (an answer was lost earlier). No file here and no room: keep nothing.

Answer without one: `{"ok": true, "keep": false, "reason": "..."}`. These come only after the proof.
- `off`: switched off for this site
- `not_passkey`: c or d above does not hold
- `new_passkey`: this passkey is not one the server knew for this box. No key, nothing kept this time, **nothing deleted**. What happens later is not decided yet.
- `key_in_clear`: the thin client's key is kept in the clear (or in memory only, with no TPM behind it): no box on this PC. Decided by what the approvals recorded, for a desk by the worse of the desk's and the PC's; the word in the request can only make it worse.
- `no_tpm`: the server's switch "only with TPM" is on (off by default) and this PC has none
- `no_room`: this person has no box here and `free` was 0. Nothing is made at the server.
- `in_use`: the box is open at another desk of this PC

Refused: `{"ok": false, "code": "..."}` with 400, 403 or 429: `bad_request`, `bad_ticket`, `not_proven`, `too_late`, `already_given`, `not_open`, `too_many`, `not_available`.
Do not ask again after a refusal, except after no answer at all: then send **the very same request** again within the 120 seconds. It gets the same box and key, sealed anew.
Another `seal` in the same session, or another session of the same sign-in: `already_given`. One passkey sign-in gives one key, once.

##### Checked before any key is given
The ticket is ours and a Guest session's (`personal`); its session is open, belongs to the ticket's person and has the same device; the person may use Guest, is not switched off and has not left;
`key` is valid for exactly this device, is the one named in the ticket and signed this text; for a desk also the PC's key for exactly its PC; 120 seconds from the time signed in the ticket.

##### Opening `sealed`
Only the holder of the private half of `seal` can read it, so no log or reading proxy on the way can. It does not prove the server: that rests on TLS.
1. `shared` = X25519(private half of `seal`, `sealed.key`). openssl only for this, keys through pipes, never on a command line. All zeros: refuse.
2. 64 bytes = HKDF-SHA256(ikm `shared`, salt = `seal` + `sealed.key` as 64 raw bytes, info = `tc-guest-box-v2\n<session id>\n<box>`), with Python's `hmac` and `hashlib`
3. the first 32 bytes are the pad, the last 32 the tag key.
4. Check first, with `hmac.compare_digest`: `tag` = HMAC-SHA256(tag key, `data` as 32 raw bytes + the text below). The text, UTF-8, lines joined with `\n`:
   `tc-guest-answer-v2`, session id, device, room, box, `1` or `0` for `new`, `space_mb` in decimal digits without zeros in front
5. The box's key = `data` XOR pad.

#### `start_fresh` (POST): the person deletes everything
Fields: `ticket`, `device`, `room`, `key`, `signature`; from a desk also `pc_key`, `pc_signature`.
Signed text: `tc-guest-fresh-v2`, origin, device, session id, room, SHA-256 of the ticket.
Answer `{"ok": true}`: the server's key is gone. **Only then** the thin client ends Guest and deletes the file. No answer: nothing was deleted on the PC; the same request may be sent again.
**It reaches only the box this session was given by `open_box`.** A repeat, however late, deletes that box and never one made later. A session that was given none: `not_open`.
Checked as above: the ticket is ours, `personal`, its session open, its person allowed, the same device, `key` the one that proved the ticket and signed this text, for a desk the PC's key too. The 120 seconds do not count here.
The next Guest gets a new box with a new key.

#### `boxes` (POST): what is there, and what has to go
When: at the thin client's start, after each Guest session, and every hour. Only the PC itself asks, never a desk.
Fields: `device` (the PC), `room`, `at` (unix seconds), `boxes` (JSON list, at most 200: `[{"box": "<32 hex>", "mb": 120, "used": <unix seconds>}]`), `key`, `signature`.
Signed text: `tc-guest-boxes-v2`, origin, device, room, at, SHA-256 of the text of `boxes` exactly as sent.
Never names of files, sites or people; nothing else may be added to a line.
Answer: `{"ok": true, "delete": ["<box>", ...], "unknown": ["<box>", ...], "days": 90, "now": <unix seconds>}`. A box in neither list has a living key: keep it.
- `delete`: the server has this deletion on record (started fresh, the person left, unused too long, emptied by an administrator). Delete it now; a box that is open, when it closes.
- `unknown`: the server knows neither the box nor its deletion, for example after it was put back from an older backup. **Keep the file.** Delete it only when it was not used for `days` days, counted by the
  thin client itself from the box's last use, or for room ("A full room"). Asked again every time: a box that is no longer in the list is kept as before.
- **Only the server's time counts** (`now` in every good answer): the thin client keeps "last use" and "first seen as `unknown`" in that time and counts days from one good answer to another, never by its own clock.
- Never delete anything on a refusal, without an answer, or when an answer has not both lists.
- **The server never deletes or changes a key because a box is missing from a list.** A false list reaches nothing but the size and last use shown for the boxes it names.
`{"ok": false, "code": "clock", "now": <unix seconds>}` (after the proof): `at` is more than 10 minutes off; ask again with that time.

#### A full room
When a new box needs room, the thin client asks `boxes` first (an answer at most an hour old will do) and then deletes, until there is enough:
1. every box in `delete`;
2. boxes in `unknown` that have been `unknown` for at least 30 days without a break, the one unused for longest first, and only as many as are needed. The thin client keeps the day it first saw each as `unknown`.
Never a box that is in neither list, never one that is open, and nothing without such an answer: then the newcomer's Guest keeps nothing (`free` = 0).
`free` is `1` when there is room, or when there would be after 1 and 2. The thin client deletes only after the answer says `new: true`.

#### The server's side
- **Where the key is:** encrypted, bound to its person, machine and room, in the sign-in registry, not in the business system's database. So it is in no list, report, export or version, and Frappe's own
  call for reading passwords does not reach it. No screen or call shows it to an administrator.
- **Recorded:** person, PC and time of each key given, in the Activity Log, without the key.
- **The key goes** at "Start fresh"; when the person has left (every staff record of theirs says Left; a leaving date alone gives no key and deletes nothing) or their account is deleted, each only once
  that is saved for good; after the days without use (90 by default, the server's own time); at an administrator's "empty".
  Each deletion stays on record for 400 days: the box's number and the day, no person.
- **A renamed account** keeps its boxes: each key is locked up again under the new name. Of two accounts made into one, the box the new name already has on that PC counts, the other goes.
- **Not a reason to delete:** an account whose name is only missing, without a deletion on record; an account that is switched off, an approval that ended, a site where keeping was switched off, a new passkey, a key the server cannot read at the moment. No key is given then.

#### Limits to know
- **Without a TPM:** somebody who copied the stick and knows the PC's own numbers can open the copied box, but only if its owner signs in to Guest on that copy with their own passkey.
- **Without a TPM:** somebody can take the stick for ten minutes, change the program on it and put it back. The person then signs in at their usual PC and the changed program gets the key. Only a TPM's proof of the start stops that;
  the switch "only with TPM" is for this.
- A stolen `vault` key alone gets no box and no box's key. It can pass as that PC in the ticket's proof and in reports, and, when the room's number is known too, see which of the boxes it names are alive and give a false size or last use.
- An administrator who controls the server and has the stick can in theory open a box (accepted, 28 December 2026).
- A backup of the server from before a deletion holds the encrypted key until that backup is deleted. Putting it back brings the key back and loses the record of the deletion. The file on the PC is gone by then, if the PC was on since.
- Somebody who controls one thin client and also has a script in the person's session at another one is not stopped by the ticket.
- A PC that never comes on again keeps an unreadable file.
- A thin client whose proof changes from its TPM to an approval (or back) is another machine to the server: a new box; the old one becomes `unknown`.
- The two servers' clocks count: when the sign-in service's is behind the ERP's, Guest keeps nothing, and the Error Log says so ("the sign-in service's clock may be behind the ERP's").
- The passkey's fingerprint comes from the sign-in service. Tried on a throwaway authentik of the pinned release on 28 December 2026 (`login-claim/test_native.py`), not on ours.

#### Old with new
Old thin client, new server: it never asks; nothing is kept, all as today. New thin client, old server: `keep` is missing and `open_box` answers 404 or 417; nothing is kept.

Test values (one full example with fixed keys) come with the server's code, `tests/guest_box_example.json`; both sides also test X25519 against RFC 7748 and HKDF against RFC 5869.

**The administrator** (System Manager) has two calls, no screen yet: `kept` (whose boxes, on which PC, size and last use) and `empty` (deletes one).

### The thin client (`integrations/thinclient/README.md`, "Work and Guest")

Machine settings in the signed thin-client settings (operator):

| Setting | Default | Range |
|:--|:--|:--|
| `personal.memory_max_mb` | 1500 | 400 to 4000 |
| `personal.session_mb` | 1024 | 256 to 4096 |
| `personal.ports` | `[80, 443]` | 1 to 10 different ports |
| `personal.extension_sources` | `[]` | at most 10 `https://` patterns |
| `personal.offer_wait_seconds` | 20 | 0 to 60: how long the start page waits for the ERP's answer on Guest (0: no wait; a later offer still brings the choice before sign-in) |

- The start page's signs, written by `thinclient-profile-ctl` next to the page: `personal-offered.js` (Guest is
  offered now) and `personal-checked.js` (the ERP's answer is in since this kiosk start, yes or no). `tcsession.get_offer`
  returns `answered` (False only when the ERP could not be reached). The page goes on to Work without the answer through
  the helper's `/choose?profile=work&late=1`; the helper opens the Desk even when `thinclient-profile-ctl` is down.
- `thinclient-profile-ctl` (root): the offer, the choice, the session log, the personal session, its planned end and
  warning (`tcpersonal.plan`: the ERP's `ends_at`, `end_reason` and `warn_seconds`, kept within 30 to 600 seconds),
  and its wipe. The planned end counts on the steady clock from the server's `now` in the same answer, so setting the
  PC's date or time does not move it (an ERP without `now`: the PC's clock). Sending the log, and the start of a Personal
  session, wait for the ERP outside the service's lock: `status` and `personal-end` (End) are answered while the company's server is slow (review of
  29 December 2026).
- `tcsession.py`: the queue. Events wait on TC_DATA (memory when there is none) until the ERP answers; a session id
  makes a resend harmless; sessions left open are ended as `unknown` at the next start.
- `tcpersonal.py`, `thinclient-personal-dns`, `thinclient-personal.service`: the firewall rule (lookups to the DNS
  filter; only `personal.ports` to the internet; never this machine, RFC 1918, link-local, CGNAT and the tailnet range,
  the company's own addresses), the DNS filter (the block list and the company's names, by suffix), the Chromium
  policy (the company's names blocked, `DnsOverHttpsMode` off so the filter is not bypassed, extensions, no printing),
  the sandbox (user `tcpersonal`, no kiosk, Web, settings, vault or printer files, no sound device, shared memory of
  its own: `PrivateIPC=yes`, so the other users' shared sound is out of its reach).
- Helper refusals of `/session/begin` (Guest): `not-offered`, `busy`, `not-available`, `no-answer` (the ERP did not
  take the start; Guest never opens without it), `not-allowed`, `failed`, `bad-request`. Items 177-177c (texts
  agreed 28 December 2026, word for word): `not-offered` says "Guest is closed at this hour." when the offer went at its
  `until`, otherwise "Guest is off on this computer." (the ERP offers none: the site's switch off, or restricted hours
  without short sessions; the thin client cannot tell which); `not-allowed` says "Guest is not open to you. Ask your
  administrator." (the ERP's policy says `allowed: false`: the role removed or the site switched off). The person
  sees the text alone, as agreed. Open on the ERP side: the Desk's page (`www/place_holder.html`) still puts its own
  words in front of it; that prefix goes in the ERP's change, not here.

**The block list:** StevenBlack/hosts at a pinned release (`integrations/thinclient/blocklist-lock.json`), only its
sources whose licence allows commercial use (MIT, CC BY 4.0, CC BY-SA 4.0), each file checked by SHA-256 at the build.
About 77,000 adult, 7,000 gambling and 65,000 malware names. Refreshed by moving the lock (`blocklist.py pin --tag`) in
a pull request with an image update.

## 6. Setup checklist

- [ ] The ERP migrated (Thin Client Profile Settings exists; the role exists and every user has it).
- [ ] The thin clients run the P236 image.
- [ ] Devices table: each thin client's site.
- [ ] Log reader roles named.
- [ ] Sites with a weak connection switched off (SOP).
- [ ] Free time, restricted hours and short sessions as the owner decided (SOP); the company's holiday list reaches past today.
- [ ] The role taken from people the owner named (SOP).
- [ ] Checked on one thin client: Work and Guest shown; Guest opens with one row (its tabs and the red End) and its
      first page; the office network and the Desk do not open in it; End returns to the start screen; the session shows on the
      admin page.

## 7. Tests

- `tests/test_thinclient_sessions.py` (ERP): the settings and refusals; the role (given at creation and once at the
  migrate, never given back, removing it hides Guest); the site switch; restricted hours (several windows and days,
  overnight, the site over the company); free time (the days, holidays, overnight, a site's own row that is off, older and
  new rows together, half-filled rows, a missing or ended holiday list); short sessions (end and warning, the daily limit, the gap); a session crossing
  into restricted hours; the ticket, the log, the jobs, the live view, totals, readers only.
- `tests/test_guest_box.py`: who gets a box's key and who does not, what deletes it, that it is nowhere in the open; the fixed example
  (`tests/guest_box_example.json`), RFC 7748 and RFC 5869. The sign-in's claims on a real sign-in service: `integrations/authentik/login-claim/test_native.py`.
- `tests/test_thinclient_personal.py` (thin client): the machine settings, the start page's choice shown only when
  offered, the session log (resend without duplicates, every end reason, sessions left open), the personal session's
  start, idle, restricted hours (five-minute warning then wipe), a short session (one-minute warning then wipe), the
  site switched off or the role taken away while open, restart, the firewall rule, the policy, the block list, the DNS
  filter, the helper's routes, End's words and size (177-177c).
- The virtual PC (on the test VM, with stand-ins for "the internet" and for the Desk and ERP running the branch's own
  `rules.py`): results in the pull request.

## 8. SOPs and related guides

- SOP [Guest on thin clients](../sop/thin-client-personal.md): a site off or on; restricted hours and short
  sessions; taking the role from a person; a misuse report.
- [Thin clients](thin-clients.md), [The Web app on thin clients](thin-client-web.md).
