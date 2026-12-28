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
- **Bitwarden** is ready in the toolbar (section 4a): the person opens it, keeps its server (set by the operator) or
  picks another, and logs in with **Log in with passkey** by scanning the code with their phone; the master password
  is only the fallback. Everything of it goes with the wipe.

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

## 4a. Bitwarden in Personal (owner, 28 December 2026)

The owner's order of 28 December 2026 ("build"): Bitwarden ready in Personal by default (Personal only; Work stays
without it), its server set to the hosted Vaultwarden (`https://vault.vaultwarden.com`, which answered version 1.38.0
with passkey login), each person free to pick another server, opened with "Log in with passkey" by a second scan of the
phone, the master password only the fallback, everything wiped at the end as before, and an admin's lists of allowed
or blocked extensions still winning. **This replaces, for Personal, the owner's "remove bitwarden extension" of
20 December 2026.**

| Rule | Decided | How |
|:--|:--|:--|
| Bitwarden is in every Personal session, at once, without the Web Store | owner, 28 December 2026 | The image carries Bitwarden's open-source build (GPL-3.0-only, unchanged) as a CRX; the policy installs it from the image's folder (`ExtensionSettings`, `force_installed`, a `file://` update manifest). An administrator's install: Bitwarden opens no welcome page, the person cannot remove it for the session |
| Its server: the hosted Vaultwarden by default; the person may pick another | owner, 28 December 2026 | `personal.bitwarden_server` (operator, signed settings) through the extension's managed storage (Chromium's `3rdparty` policy); Bitwarden applies it once, when it is installed, and its own server choice stays free. The person's choice lasts for the session |
| "Log in with passkey" by the phone's scan | owner, 28 December 2026 | Bitwarden's own button; Chromium finds the phone over Bluetooth (BlueZ on the system bus). The personal sandbox sees the system bus, where its user may call BlueZ and the bus only (`thinclient-personal.conf`) |
| One password manager | owner, 28 December 2026 ("so there aren't two") | Chromium's own password saving is off whenever Bitwarden is there (`PasswordManagerEnabled` false) |
| The admin's extension lists win | owner, 28 December 2026 | A block list naming Bitwarden (its Web Store ID `nngceckbapebfimnlniiiahkandclblb`, or our copy's `albhgegaefdkjkplcfadmglgdpeidmcj`), or an allow list naming neither, leaves Bitwarden out, and Chromium's own password saving keeps its default. Done by `tcpersonal.policy`, because Chromium installs a policy-installed extension even when the lists block it |
| Nothing of it kept | P236 (13 December 2026) | Its data lives in the personal profile in memory and goes with the wipe |

No words of ours are added to any screen: what the person sees is Bitwarden's own.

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
| `personal.bitwarden_server` | `https://vault.vaultwarden.com` | `""` (Bitwarden's own default) or an `https://` address, at most 200 characters: the server Bitwarden starts on (section 4a) |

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
- Bitwarden (section 4a): `bitwarden.py` and `bitwarden-lock.json` (the build: the pinned release's `oss-dist-chrome`
  zip and its `oss-browser-source` archive, each checked by SHA-256, packed as a CRX with a fixed key made from a seed,
  so every build gives the same ID and file and there is no private key to keep; the image's folder
  `/usr/share/thinclient/personal/bitwarden` holds the CRX, `updates.xml`, `id`, the licence and a notice with the
  source's address); `tcpersonal.bitwarden_id` and `bitwarden_wanted` (the admin's lists); `tcpersonal.policy` (the
  install, the server, password saving off); `rootfs/etc/dbus-1/system.d/thinclient-personal.conf` (BlueZ and the bus
  only). A new release: `python3 bitwarden.py pin --tag browser-vX.Y.Z` in a pull request (it also writes
  `deployment/thinclient-bitwarden/build-files.json`, which our own copy of every upstream and the upstream watch
  read; the watch follows only the `browser-v` releases of bitwarden/clients). Register: THINCLIENT-26.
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
- [ ] Bitwarden (section 4a): in Personal its icon is in the toolbar at once; its log-in page says "Accessing:
      self-hosted" (the server of `personal.bitwarden_server`) and offers "Log in with passkey"; on a PC with
      Bluetooth the passkey step offers the phone's code. Not in Work.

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
- Bitwarden (section 4a): `tests/test_thinclient_bitwarden.py` (the lock, the fixed key and its ID, the CRX, the build
  and its refusals) and `tests/test_thinclient_personal.py` (the policy with and without the admin's lists, the server
  setting, the sandbox's bus and its policy). Tried on 28 December 2026 with the 20261224-39b87bb image's own Chromium
  156 (headless, run from the image as `tcpersonal`, with the policy the branch's `tcpersonal.policy` writes): installed
  from the image in about 3 seconds with no Web Store fetch and no welcome page; its server set to the hosted
  Vaultwarden ("Accessing: self-hosted"); the person could switch to bitwarden.com and it stayed; "Log in with passkey"
  shown; a block list naming its Web Store ID left it out; WebAuthn from the extension's page for the vault's name, with
  PRF, worked against a virtual authenticator (create and get, PRF result 32 bytes). The bus policy, with the image's
  own dbus-daemon 1.16 and BlueZ: `tcpersonal` reached BlueZ and the bus, and was refused systemd-resolved, the bus's
  other interfaces and owning a name; the kiosk user unchanged. **Not tried:** the phone's scan itself and PRF over it
  (a real phone and Bluetooth: on a thin client), Bitwarden's log-in against a real account.

## 8. SOPs and related guides

- SOP [Personal on thin clients](../sop/thin-client-personal.md): a site off or on; restricted hours and short
  sessions; taking the role from a person; a misuse report.
- [Thin clients](thin-clients.md), [The Web app on thin clients](thin-client-web.md).
