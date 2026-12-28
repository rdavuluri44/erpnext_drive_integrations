# Work and Personal on thin clients, and the session log (P236)

**State:** built on its branch (13 December 2026) for the single update; the thin client's side tried in the virtual
PC (section 7), not yet on a real office PC or on the test site's ERP. Development is assisted by AI agents (Claude
Code).

## 1. What it is for, and who uses it

The owner decided (13 December 2026) that a thin client may offer, next to the usual **Work** kiosk, a **Personal**
profile: a full Chromium for the person's own use, with tabs, the address bar, windows, Chrome Web Store extensions and
their own Google sign-in. It is sealed from the company (the internet only) and kept in memory only. The owner then
asked that the admin knows who is on Personal and that a log keeps how long each person spent on Personal and Work
("admin should be able to know whos on private profile. a log should be kept how lona a user spent on private and work
profiles"). The final design of who may use it and when was given the go the same day ("ya go"): a role everyone has
by default, a per-site switch that is on by default, restricted hours, and short sessions during them.

| Role | Uses it for |
|:--|:--|
| Office staff | Work, as always; Personal where it is offered, after signing in with their company account |
| Admin (System Manager) | takes the role away from a person; switches a site off; sets restricted hours and short sessions; idle time, extension lists, retention; names who may read the log |
| Log readers (roles the admin names) | who is on Personal now; time per person per day and week; the latest sessions |
| Operator | the machine settings of Personal (memory, ports, extension sources) in the thin clients' signed settings; builds the image with the block list |
| Owner | which sites and hours; how a misuse report is handled |

**What is recorded, for both profiles:** who, which thin client, which site, which profile, the start, the end, the
duration and how it ended. **Never** the sites visited, page titles, searches, downloads or anything typed. The thin
client has no record of them to send: the DNS filter counts refusals but keeps no names, and the profile is wiped. The
start screen said under each button: "Your time here is recorded under your name."; Personal adds "Nothing is saved".
**Replaced on 15 December 2026** (owner: the notices go into one user agreement, accepted at registration and once a
month, which is not built yet; until then they are not shown, a known exception on the private record): the start
screen, the Personal bar, the Personal start page and the Desk's note on a thin client no longer say that time or use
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
5. **Where it is not wanted:** table **Sites**, the site with **Offer Personal here** off (a weak connection, for
   example). Every site not listed offers it.
6. **When it is not wanted:** table **Restricted hours** (SOP). None by default.
7. Check on a thin client: the start screen shows **Work** and **Personal** within a minute.

## 3. The workflow

### Starting

1. The thin client starts on its start screen. Every minute, and at every start of the kiosk, it asks the ERP whether
   Personal is offered here and now: its site is on, and either it is outside restricted hours, or short sessions are
   allowed. If not, the start screen goes straight to the Desk's sign-in, as before. If the offer ends while the choice
   is on screen (the hours begin, the site is switched off), the start screen goes on to the Desk's sign-in within five
   seconds.
   A stick that has just been approved by an administrator (its approval page opens the Desk itself) is sent back to the
   start screen once when Personal is offered, so the choice is shown there too (`thinclient-tailnet`; found in the
   single update's test, 13 December 2026).
   **A slow answer** (single update, 13 December 2026): once the Desk answers, the start screen waits for the ERP's
   answer on Personal, showing "Getting your options", at most `personal.offer_wait_seconds` (20 s by default). Without
   an answer by then it goes on to the Desk's sign-in (Work), and the thin client keeps asking every five seconds. When
   the answer then offers Personal and nobody has signed in to Work yet, the start screen comes back with the choice.
   A Work session that has begun is never interrupted. An ERP without the offer call (an HTTP error) counts as an
   answer: "not offered", so such a site never waits.
2. If it is, the start screen shows **Work** and **Personal**, each with its notice.
3. Either way the person signs in to the Desk with their company account. The Desk asks the ERP for a **ticket** for
   this session and hands it to the thin client; the thin client logs the start.
4. **Work:** the Desk, as always.
5. **Personal:** the ERP checks, in this order, the site, the person's role, and the hours: outside restricted hours a
   normal session; during them a **short session**, if short sessions are on, the person has not had the day's number
   of them, and the last one ended long enough ago. If they may, the Desk signs itself out at once (the personal
   browser gets nothing from that sign-in: no cookies, no tokens; it is another Linux user with its own empty profile)
   and the personal browser opens on its own screen with the **Personal** bar: "Personal", the notice, the time left
   near a planned end, and **End Personal**. If they may not, the Desk says why and offers to continue to Work.

### During

- Every five minutes the thin client tells the ERP the session is still open (a "beat"). The answer can move or remove
  a planned end, or end Personal at once when the admin has switched the site off or taken the person's role away.
- Before a planned end the bar shows "Personal ends in N min": five minutes before restricted hours begin, one minute
  before a short session ends.
- Downloads go to the session's own Downloads folder, in memory, and go with it.

### Ending

| How it ends | Reason in the log | What happens |
|:--|:--|:--|
| Work: Sign out on the Desk | `sign-out` | the start screen again when Personal is offered here; else the sign-in page, as before |
| Personal: **End Personal**, or its last window closed | `sign-out` | wiped; the start screen |
| Personal: no key or mouse for the idle time | `idle` | wiped; the start screen |
| Personal: restricted hours begin | `restricted-hours` ("restricted hours") | warning five minutes before; wiped at their start |
| Personal: a short session's time is up | `short-session` ("short session ended") | warning one minute before; wiped |
| Personal: the site switched off or the person's role taken away | `sign-out` | at the next beat (five minutes at most); wiped |
| The kiosk restarts, the PC shuts down or restarts | `restart` | wiped (a restart wipes everything anyway: it lives in memory) |
| Power lost, network gone, a crash | `unknown` | the thin client closes it at its next start at the last beat; the ERP closes a session it has not heard from for 30 minutes |

**The wipe:** the personal browser and its DNS filter are stopped, every process of the personal user is killed, its
memory folder (profile, extensions, cache, downloads) is unmounted and removed, its firewall rule is dropped.

## 4. The rules (logic)

| Rule | Decided | Why |
|:--|:--|:--|
| A role, "Personal profile on thin clients", given to everyone by default (new users as they are created, existing users once at the migrate); the admin removes it from anyone | owner, 13 December 2026 ("ya go") | default to allow; one place to keep a person out |
| A per-site switch, on by default | owner, 13 December 2026 | turn it off at a site with a weak connection |
| Restricted hours per company or site, several windows and days, none by default; the site's own rows win over the company's; the thin client's local time from its settings; overnight allowed | owner, 13 December 2026; "site's rows win" is the design's reading of "per company or site" | |
| Short sessions during restricted hours: on, 5 minutes (1 to 30), at most 3 a day (1 to 20), 30 minutes between them (0 to 240); a 1-minute warning, then wiped ("short session ended") | owner, 13 December 2026 | a quick personal errand without opening the hours |
| A normal session when restricted hours begin: a 5-minute warning, then wiped ("restricted hours"). The warning comes before they begin, so Personal never runs inside them; hours added while a session runs give it 5 minutes from then | owner, 13 December 2026; the timing is the design's reading | |
| This replaces the earlier per-person and per-role allow rules and the company switch that was off by default | owner, 13 December 2026 ("ya go"; replaced the same day, before anything was built on the test site) | |
| A company sign-in before Personal, only to record who and when; nothing of it carried into Personal | owner, 13 December 2026 | the company knows who used its connection |
| Sealed: the internet only (no office network, no private network, no company hosts) | owner, 13 December 2026 | a personal browser must never reach the company's systems |
| Nothing saved: memory only, wiped at sign-out, idle (default 10 minutes, 2 to 60), a planned end, every restart | owner, 13 December 2026 | the next person finds nothing |
| A public block list (adult, gambling, malware) in a DNS filter | owner, 13 December 2026; DNS filter and list chosen in the decision log | the company's connection and name |
| Extensions: every Web Store extension by default; the admin may allow only some or block some | owner, 13 December 2026 | "a full Chromium" |
| One log for both profiles; never what the person does; kept 90 days by default (30 to 365) | owner, 13 December 2026 | time spent, not surveillance |
| The ERP decides; the thin client only carries out | design, 13 December 2026 | roles, sites and hours are kept where the people are |
| A session ticket lasts 24 hours (admin setting `ticket_max_hours`, 1 to 24: shorter, never longer), counted from the time signed inside it (the session's start), with 5 minutes' allowance for a clock ahead; older, too far ahead or without a signed time: refused (`tc_old_ticket`, `tc_bad_ticket`), no grace for an older format. A Work session still open after 24 hours is no longer heard from and is closed as `unknown` at the first run of the hourly job once it has been silent for 30 minutes; its LocalSend reports after that are refused. The next sign-in gets a fresh ticket | MD, 21 December 2026 ("ok go with private network and 24 hours"); owner agreed (P350) | an old ticket can no longer add sessions or LocalSend records for its person |

## 5. In the code

### The ERP (module `thinclient_sessions`, `erpnext_drive_integrations/thinclient_sessions/README.md`)

**Thin Client Profile Settings** (System Manager; defaults in one place, `rules.py`; checked on save; Frappe's version
history records who changed what and when):

| Setting | Default | Range |
|:--|:--|:--|
| `sites` (site, Offer Personal here) | none: every site on | each site once, 1 to 80 characters |
| `devices` (thin client, site, company) | none | thin client names as on the Devices page |
| `restricted_hours` (Company or Site, name, days, from, to) | none | days empty or Mon..Sun; both times, not equal; overnight allowed; several rows |
| `short_sessions` | on | on or off |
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
beat, end; for Personal the answer is the policy: `allowed`, `idle_minutes`, `ends_at`, `end_reason`, `warn_seconds`,
the extension lists), `live`, `totals`, `sessions` (log readers). Refusal codes: `tc_not_signed_in`, `tc_bad_request`,
`tc_session_taken`, `tc_personal_off`, `tc_personal_not_for_you`, `tc_personal_outside_hours`, `tc_short_limit`,
`tc_short_gap`, `tc_bad_ticket`, `tc_old_ticket` (P350: the ticket is older than `ticket_max_hours`), `tc_not_allowed`. Jobs: hourly `close_stale` (30 minutes unheard: `unknown`), daily
`purge` (retention).

The admin page `/thin-client-sessions` (log readers; since P369 step 1 also under Admin, tab **Thin clients**, section
**Sessions**, the same cards; desk-portal.md, "The Desk's tab row for every application"): who is on Personal now (person, thin client, site, since when);
time per person for Work and Personal, today and this week; the latest sessions with how they ended.

The Desk page on a thin client (`www/place_holder.html`, block "P236"): asks the helper for the session's id, gets the
ticket, hands it over; for Personal signs itself out; shows the `tc_personal_*` and `tc_short_*` refusals in words.

### The thin client (`integrations/thinclient/README.md`, "Work and Personal")

Machine settings in the signed thin-client settings (operator):

| Setting | Default | Range |
|:--|:--|:--|
| `personal.memory_max_mb` | 1500 | 400 to 4000 |
| `personal.session_mb` | 1024 | 256 to 4096 |
| `personal.ports` | `[80, 443]` | 1 to 10 different ports |
| `personal.extension_sources` | `[]` | at most 10 `https://` patterns |
| `personal.offer_wait_seconds` | 20 | 0 to 60: how long the start page waits for the ERP's answer on Personal (0: no wait; a later offer still brings the choice before sign-in) |

- The start page's signs, written by `thinclient-profile-ctl` next to the page: `personal-offered.js` (Personal is
  offered now) and `personal-checked.js` (the ERP's answer is in since this kiosk start, yes or no). `tcsession.get_offer`
  returns `answered` (False only when the ERP could not be reached). The page goes on to Work without the answer through
  the helper's `/choose?profile=work&late=1`; the helper opens the Desk even when `thinclient-profile-ctl` is down.
- `thinclient-profile-ctl` (root): the offer, the choice, the session log, the personal session, its planned end and
  warning (`tcpersonal.plan`: the ERP's `ends_at`, `end_reason` and `warn_seconds`, kept within 30 to 600 seconds),
  and its wipe.
- `tcsession.py`: the queue. Events wait on TC_DATA (memory when there is none) until the ERP answers; a session id
  makes a resend harmless; sessions left open are ended as `unknown` at the next start.
- `tcpersonal.py`, `thinclient-personal-dns`, `thinclient-personal.service`: the firewall rule (lookups to the DNS
  filter; only `personal.ports` to the internet; never this machine, RFC 1918, link-local, CGNAT and the tailnet range,
  the company's own addresses), the DNS filter (the block list and the company's names, by suffix), the Chromium
  policy (the company's names blocked, `DnsOverHttpsMode` off so the filter is not bypassed, extensions, no printing),
  the sandbox (user `tcpersonal`, no kiosk, Web, settings, vault or printer files).
- Helper refusals of `/session/begin` (Personal): `not-offered`, `busy`, `not-available`, `no-answer` (the ERP did not
  take the start; Personal never opens without it), `not-allowed`, `failed`, `bad-request`.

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
- [ ] Restricted hours and short sessions as the owner decided (SOP).
- [ ] The role taken from people the owner named (SOP).
- [ ] Checked on one thin client: Work and Personal shown; Personal opens with its bar and notice; the office
      network and the Desk do not open in Personal; End Personal returns to the start screen; the session shows on the
      admin page.

## 7. Tests

- `tests/test_thinclient_sessions.py` (ERP): the settings and refusals; the role (given at creation and once at the
  migrate, never given back, removing it hides Personal); the site switch; restricted hours (several windows and days,
  overnight, the site over the company); short sessions (end and warning, the daily limit, the gap); a session crossing
  into restricted hours; the ticket, the log, the jobs, the live view, totals, readers only.
- `tests/test_thinclient_personal.py` (thin client): the machine settings, the start page's choice shown only when
  offered, the session log (resend without duplicates, every end reason, sessions left open), the personal session's
  start, idle, restricted hours (five-minute warning then wipe), a short session (one-minute warning then wipe), the
  site switched off or the role taken away while open, restart, the firewall rule, the policy, the block list, the DNS
  filter, the helper's routes, the bar.
- The virtual PC (on the test VM, with stand-ins for "the internet" and for the Desk and ERP running the branch's own
  `rules.py`): results in the pull request.

## 8. SOPs and related guides

- SOP [Personal on thin clients](../sop/thin-client-personal.md): a site off or on; restricted hours and short
  sessions; taking the role from a person; a misuse report.
- [Thin clients](thin-clients.md), [The Web app on thin clients](thin-client-web.md).

## 9. The open room and Guest's locked boxes (item 203; design of 28 December 2026)

**State:** design and first build on the branch `tc/next-1226-room` (the owner's "build" of 29 December 2026 for the
plan "a bigger thin client that remembers"), built to the box-key contract's version 4 (final, 28 December 2026):
the key is asked from the company's server for each Guest session (9.9). Until the server's side and its test values
exist, the tests use a clearly marked **test stand-in** of the server. Development is assisted by AI agents (Claude
Code).

Guest is the name the screens give the Personal profile (item 203). Internal names stay: `profile=personal`, the role
"Personal profile on thin clients", the codes.

### 9.1 The layout, per medium

| | Stick (new, at least 16 GB) | PC's own disk, new ("Erase this PC and install the thin client only") | Stick of today (8 GB layout) | Installed PC of today |
|:--|:--|:--|:--|:--|
| TC_EFI | 200 MB | 200 MB | 200 MB | as it is |
| TC_A, TC_B | 3 GB each | 4 GB each | 2.5 GB each | as they are |
| TC_DATA (settings, update log, logs) | 512 MB | 512 MB | 64 MB | as it is |
| TC_VAULT | 64 MB | 64 MB | 64 MB | as it is |
| TC_INSTALL | the bundle plus a quarter, at least 1792 MB (TC_EFI and TC_INSTALL together about 2 GB) | the same | the bundle plus a quarter | as it is |
| TC_BIOS | the gap before partition 1 | the same | the same | as it is |
| **TC_ROOM** (the open room) | the rest of the stick: about 6 GB on a 16 GB stick, about 21 GB on 32 GB | the rest of the disk, after what the build VM and the desks still need (9.2) | **none**: Guest keeps nothing | the free space after the thin client's partitions, made by the update (9.2), only on a PC with no other system |

- The image written to a stick (`build_stick.sh`) is about 8.5 GiB and holds everything but TC_ROOM; it needs a stick
  of at least 14,000,000,000 bytes (what a stick sold as 16 GB holds at the least). "Make a new stick" writes the same
  layout and refuses a smaller stick with the agreed texts (9.10).
- A stick of today goes on working and takes updates as long as a version fits its 2.5 GB slots. It never gets a room,
  even on a 16 GB stick written with the 8 GB image: "An old stick has to be written again to get the open room" (the
  plan, section 4). The thin client tells the two apart by TC_DATA: 448 MB or more is the new layout.
- Our system's own partitions are never moved or resized. TC_ROOM is the only partition the thin client adds itself.

### 9.2 Making the room at the start (`thinclient-room start`, `thinclient-room.service`)

Every start, before the start screen, the build VM's and the desks' checks and the stick's "good" mark (they change
the partition table too):

1. **Which device:** the one this start came from (P274, `tcown.own_disk`); an office desktop's by its TC_DATA ID.
2. **Whether it may have a room:**
   - a stick (removable or USB): only the new layout (TC_DATA of 448 MB or more);
   - a PC's own disk with the stick layout (erase-installed): yes;
   - an office desktop (`tc_route=desktop`): only when no other system is on the PC (`tcothers.find` finds none).
     Next to Windows nothing new (owner, 23 December 2026: "its either a lone_TC or a windows client (WC)");
   - a desk VM, the start menu's tools, an MBR disk: never.

   The room is made on every device that may have one. Whether a **box** may be opened in it is decided at each Guest
   start, in one place (`tcroom.box_allowed`): only with an open vault (`/run/thinclient/vault-status` says `open`).
   A stick from before the vault keeps its session key in the clear on TC_DATA: it gets no box, and Guest there opens
   and keeps nothing (coordinator, 28 December 2026). An open vault without a TPM still may (the server decides by how
   the key is kept, 9.9).
3. **A TC_ROOM is there:** its file system is checked (`e2fsck -p`) and mounted at `/run/thinclient-room` (root only;
   `nosuid,nodev,noexec,noatime`). Its file-system label says whether it was finished:
   - `TC_ROOM`: finished; it is never formatted again, whatever happens. If it cannot be repaired or mounted, Guest
     keeps nothing at this start and the reason goes to the log and the support report;
   - `TC_ROOM_NEW` or no file system: an earlier start was cut off while making it; it is made again from step 5.
4. **No TC_ROOM:** the free space after the last partition is measured from the disk itself. On a stick the backup
   copy of the partition table is first moved to the end of the stick (`sgdisk -e`; the image is smaller than the
   stick). On a PC's own disk the space the build VM (`builds.disk_gb`, 60 GB) and the desks (`TC_DESKS`, 1 GB) still
   need is left free in front of the room when they are switched on and not made yet ("On a PC that also builds, its
   60 GB comes first"). Less than 1 GB left: no room, said in the log.
5. **Made:** one new entry in the free space (`sgdisk`, every other entry unchanged), the kernel told of that one
   partition (`partx --add`, as the build VM's TC_BUILD), `mkfs.ext4 -L TC_ROOM_NEW`, mounted, its folders made, the
   room's own random number written (`room.json`: `room`, `made`; the server's address `origin` is added at the first
   use, contract section 1), everything synced, and only then the label set to `TC_ROOM` (one write).
6. **A power cut** at any step: at the next start steps 3 to 5 find what is missing and finish it. The partition entry
   is the one write that could hit both copies of the table; sgdisk writes them one after the other, so one copy stays
   whole and the firmware and Linux use it.

Unfinished boxes (`*.new`, a box being made when the power went) are deleted at every start; finished ones never.

### 9.3 Inside the room

```
/run/thinclient-room/            TC_ROOM (root 0700)
  room.json                      {"room": <32 hex>, "made": <unix>, "origin": "https://..."}
  guest/                         Guest's share (root 0700)
    <box>.box                    one locked box: a LUKS2 file, its name the server's random number
    unknown.json                 the server's time each box was first seen as `unknown` (contract sections 5, 6)
    used.json                    each box's last use, in the server's time (contract section 5)
```

Each later use of the room gets its own folder beside `guest/` and its own limit. **Guest's share** is the room less
1 GB kept for those later uses: about 5 GB on a 16 GB stick. When the room fills, Guest gives way first: updates and
logs are on their own partitions and never share it.

### 9.4 The box format: a LUKS2 file per person (recommended and built)

| | LUKS2 file in the room (chosen) | fscrypt folders in the room | A partition per person |
|:--|:--|:--|:--|
| What a stick thief sees | one file of fixed size per box, nothing inside | file sizes, numbers of files, times, folder shape | partitions |
| The limit per person | the file's size: the box is full, nothing else is touched | needs project quotas and the quota tools (not in the image) | the partition's size |
| First come, first served, never over-promised | yes: a box's whole size is taken when it is made (`fallocate`) | quotas can over-promise the room | yes, but the table changes for each person |
| Tools in the image already | `cryptsetup` (the vault uses LUKS2 the same way) | new tools | sgdisk at run time, risky |
| Start fresh, deletion | the header is erased first (`cryptsetup erase`): unreadable at once, then the file goes | remove the key and the files | wipe and remove an entry |
| Cost | two file systems (the room's and the box's), a few seconds to open and close | one file system | many table changes |

A box: `fallocate` to its size (500 MB on a stick, 5 GB on a disk, or the server's `space_mb` within the share),
`cryptsetup luksFormat --type luks2 --pbkdf pbkdf2 --pbkdf-force-iterations 1000` (the key is 32 random bytes from the
server, so a slow key function adds nothing and would cost memory), the key only through a pipe (`--key-file -`), an
ext4 file system inside, then renamed from `<box>.new` to `<box>.box` (one step: a box is either whole or not there).

### 9.5 Space: first come, first served

- Nothing is set aside for anybody. A new box is made when Guest's share still holds a whole box: the sizes of the
  boxes there now are counted, not their use. On a 16 GB stick: 5 GB / 500 MB = at least 10 people.
- **No room left:** the newcomer's Guest keeps nothing ("Nothing is saved on this PC.") until a box is given back.
  Nobody's box is deleted for it, except what nobody can open any more (contract section 6): boxes the server named
  as deleted, then boxes the server has not known for 30 days or more without a break, the one unused longest first,
  only as many as needed; only with a `boxes` answer at most an hour old (asked first when there is none), and only
  after the server answered `new: true`. `free` in the request says whether such room exists.
- **A full box:** the box's own file system is full; the browser cannot save more ("Your space is full. Delete
  something first." is shown by the Guest screens, item 203). Nothing outside the box is touched.

### 9.6 When boxes go (wipe rules)

| When | What the thin client does |
|:--|:--|
| "Start fresh" (Delete) | after the server answers that it deleted the key: Guest ends, the box closes, its header is erased, the file is deleted |
| The server names the box in `delete` (started fresh elsewhere, the person left, 90 days unused at the server, an administrator's "empty") | deleted at once; an open box when it closes |
| The server names it in `unknown` | kept; deleted only when unused for the server's `days` (90), or, when room is needed, after 30 days unknown without a break; both counted only in the server's time (`now` of its answers), never by the PC's clock |
| A box with no last use in the server's time yet | never deleted for its days |
| A new passkey (`new_passkey`) | nothing kept this time, nothing deleted; what happens later is open with the owner |
| The box is in neither list | kept |
| No answer, a refusal, an answer without both lists, a room of another server's address | nothing is deleted |
| A box that does not open with its key (damaged) | kept nothing this time; never deleted for it |

### 9.7 What each session mounts where

| Session | Mounted | Where |
|:--|:--|:--|
| Work (the Desk) | nothing of the room | the room is not reachable from the kiosk, the Web app or the personal browser (`InaccessiblePaths=/run/thinclient-room`) |
| Guest with a box | the box's file system (opened by root, never the browser) | `/run/thinclient-personal/session/home`, which the personal browser sees as its home (`/home/tcpersonal`): its profile (history, logins, bookmarks, extensions) and `Downloads` |
| Guest with a box: what is temporary | memory (tmpfs) | `home/.cache` (the browser's cache), the browser's `/tmp` (`PrivateTmp`), `home/.run`, `home/.wayland` |
| Guest without a box | memory, as today | the whole home in the session's tmpfs |
| A desk (VM) on a PC with desks | nothing of the room yet (9.11) | |

Only one box is open on a PC at a time (one personal session); the box is marked open in memory (`/run`).

### 9.8 Each failure

| What happens | What the person sees | What the thin client does |
|:--|:--|:--|
| No room (old stick, next to Windows, too little space, the room unreadable) | Guest, "Nothing is saved on this PC." | the reason in the log and the support report |
| No key: any reason of the server (`off`, `not_passkey`, `new_passkey`, `key_in_clear`, `no_tpm`, `no_room`, `in_use`), a refusal, no answer twice, an answer whose tag does not match, an older server (404, 417) | the same, word for word, whatever the reason | the box stays closed; the reason in the log only. After no answer at all the very same request is sent once more; never after a refusal |
| The server says `new: true` but the file is there | the same | never overwritten; nothing kept this time |
| The server says `new: false` but there is no file (the server was put back from a backup) | Guest with a box | a new box with that key |
| "Start fresh" without an answer | the person stays in Guest | nothing deleted; the same request may be sent again |
| The box does not open with the key, or its file system cannot be repaired | the same | kept, never deleted for it; in the log |
| No room for a new box | the same | nothing deleted but what 9.5 allows |
| The browser hangs, End, a planned end, an end by the server | the start screen | the browser and every process of its user are stopped first, then the box is synced, unmounted and closed, then the rest is wiped as today. A box still busy is detached (`umount -l`, `cryptsetup close --deferred`) and goes the moment its last user goes |
| The stick is pulled while Guest runs | the thin client stops (it runs from the stick) | at the next start the room and the box are checked (`e2fsck -p`; both have journals); the last seconds of changes can be lost (accepted in the plan) |
| A power cut | | the same; a box or a room being made is made again (9.2) |

### 9.9 The key (box-key contract, version 4)

| Step | Where | What |
|:--|:--|:--|
| How the session key is kept | `tcguest.kept_word`, sent as `kept` in `waiting.announce` (`thinclient-tailnet`) and in `open_box` | `tpm`: in the TPM's memory folder; `vault`: in the open vault; `memory`: on a file system in memory only; `clear`: written anywhere else, TC_DATA included, also with a TPM |
| Guest chosen | `thinclient-profile-ctl` `choose` | the kiosk goes to `/api/method/erpnext_drive_integrations.portal.sso.start_signin?guest=1`, not the Desk (the passkey is asked anew) |
| The ticket's proof | `/session/proof` | answered for every session whatever `ticket_proof` says; `open_box` signs with the same key |
| The key | `tcguest.open_box`, from `thinclient-profile-ctl` `Boxes.open` before the browser starts | a new X25519 key for this one request (`openssl genpkey`, the private half only in this process's memory and through pipes); the signed text `tc-guest-open-v2`; the answer's tag checked first (`hmac.compare_digest`), then the key = data XOR pad (HKDF-SHA256 with Python's `hmac` and `hashlib`; openssl only for X25519) |
| The box | `tcroom.open_for` | `new: true` never overwrites; `new: false` without a file makes one; the key to `cryptsetup` through a pipe, then dropped |
| Start fresh | `thinclient-profile-ctl` `start-fresh`, `tcguest.start_fresh` | only in a session that was given a box; only after `{"ok": true}` Guest ends and the file goes |
| The report | `thinclient-room report` (at the start, after each Guest session, every hour) | `boxes` signed `tc-guest-boxes-v2`; `clock` answers are asked again with the server's time |

The key is never written on the PC: no file, no command line, no environment, no log. Every reason the server gives
looks the same to the person: "Nothing is saved on this PC." A desk (VM) sends nothing of this yet (9.11).

**Test stand-in:** `integrations/thinclient/testing/guest_box_standin.py` plays the server for the tests (X25519 in
plain Python, against RFC 7748). For a trial in a virtual PC without the server's side, root may put a seed into memory
(`/run/thinclient-room-state/test-stand-in-seed`, never on a disk): `tcroom.stand_in_answer` then gives a box and key
from it and the server is not asked. Both go when the server's side and its test values
(`tests/guest_box_example.json`) come.

### 9.10 Screen texts this uses (the agreed texts of 28 December 2026 only)

- "Make a new stick": "Plug in a USB stick of at least 16 GB." (start) and "This stick is too small. Use 16 GB or more."
  (too small), with the choices as before.
- Guest's own texts (start screen, first page, nothing kept, box full, Start fresh) are shown by the Guest screens,
  item 203. This part gives them: `keeps` in the status (the start screen's "Kept on this PC, only for you." or
  "Nothing is saved on this PC.": the site's `keep` in `offer` and an open room and vault here), `personal.keep` (a box
  is open in this session) and the `start-fresh` request (Delete under "Delete everything you kept on this PC?").

### 9.11 Open, with the owner

- Desks: a desk VM has no room of its own; the plan wants all desks of a PC to share one room. Not built.
- An erase-install on a disk under about 11.5 GB is refused now (was 7.3 GB).
- "Install on this PC" on a blank disk still makes a 4 GB TC_DATA (the old office-desktop layout); the plan's "8 GB on
  a new install" is built for "Erase this PC" only.
- A new passkey (`new_passkey`): for now nothing kept, nothing deleted; what a box does after it is not decided.
- A desk's `pc_key` and `pc_signature` (contract sections 3 and 4) are not built: desks have no room yet.
