# Decision log

What we decided and why, for anyone building a similar setup from scratch.
Newest first. Each entry: **decision**, **why**, and where it lives. The
discussion that led to a decision is not repeated here.

## 2026-12-05

### Mail starts no sign-in while the Desk keeps it hidden (P180)

- **Owner (5 December 2026):** "go", for the fault found that morning: after a reload of the Desk, opening Mail could
  show its sign-in page instead of the mailbox.
- **Why:** the Desk loads Mail hidden for the unread number. The hidden page asked to sign in and the Desk held the
  request; a reload lost it, while the webmail's 30 s guard against sign-in loops refused another. Reproduced on the
  test site with webmail 1.21.2 and 1.22.1.
- **What:** inside the Desk a webmail page that loads hidden starts no automatic sign-in and does not start one when shown
  (the Desk reloads it when opened, and that page signs in; a first version that woke on being shown raced the
  reload and the loop guard refused the second page). The loop guard itself is unchanged.
- **Where (SOP, guide):** `docs/guides/mail.md`; register WEBMAIL-1; no manual step: nothing to operate.

### The mail server waits for the sign-in service when it starts (P57)

- **Owner (5 December 2026):** "go for mail server start-up fix".
- **Why:** after a restart of the test host the mail server asked the sign-in service two seconds before it was up, and
  no one could sign in to mail until it was restarted by hand.
- **Decision:** wait up to five minutes, then start anyway (mail must keep arriving) and restart once the sign-in
  service answers. Container start order cannot say this: the two run as separate stacks.
- **Where:** `deployment/stacks/mail.compose.json`; register MAIL-4a; no manual step: it happens at every start.

## 2026-12-04

### Phone title arrow, editor corner and file name, Insights upgrade tour (P179, P180)

- **Owner (4 December 2026):** "go, both", on: the editor's right ✕ missing on phones; the file name to move to the
  bottom, left of "Filter mode", on desktop and phone; ERPNext's title arrow on phones showing a hand but doing
  nothing; Insights.
- **What:** the editor's right corner keeps room for both Drive's ⋮ and the ✕; the editor's own file name element is
  moved (not copied) into the bottom bar, left of the filter box in spreadsheets and left of the language and zoom
  group in text documents and presentations, shortened with "…"; renaming stays the editor's own. On phones a tap on
  the title's arrow presses the title. Insights' upgrade tour no longer opens by itself; its sidebar card still
  opens it.
- **Insights phone menu:** asked for the single indented list; Insights' phone menu has one level already (every
  screen is one tap), so nothing was built.
- **Where (SOP, guide):** `docs/guides/desk-portal.md`, `docs/guides/office-editor.md`,
  `docs/guides/insights-and-website.md`; registers OFFICE-1, INSIGHTS-4; no manual step: nothing to operate.

## 2026-12-02

### The mail server takes a password only from the private networks (P168)

- **Owner (2 December 2026):** "go" for the fix, after the test site showed that the mail server's local
  administrator could sign in through the public mail host.
- **What:** the proxy refuses any request to the mail server's paths (`/jmap`, `/dav`, `/.well-known/…`) that carries
  a password (HTTP Basic), unless it comes from the private networks (the tailnet; on production, the private entry
  point). Requests with a token from the sign-in service (Bearer), and requests without credentials, pass as before.
  On the test host the rule is built by `tools/prepare_ingress.py`; on production it is in
  `deployment/production/mail.traefik.yaml`. The tests keep the two the same.
- **Why:** Stalwart is administered through the same JMAP endpoint that people use, so blocking admin pages
  (`/admin`, `/api/admin`) did not keep the administrator off the internet. People never hold a mail password (P18:
  webmail and the phone app sign in through the sign-in service), and our set-up and retention tools reach the
  server on its loopback port. So nothing legitimate sends a password through the public host. Our rule is that admin
  tools are reached over the private network only, with the local administrator as the backup door there.
- **Not covered by this rule:** the mail protocols themselves (SMTP on port 25 has no sign-in; the senders' port
  465 is bound to private addresses only, `docs/mail-smtp.md`).
- **Where (SOP, guide):** `docs/guides/mail.md`; no manual step: the route file is installed with the release (P162).

## 2026-12-04 (mail)

### Stalwart 1.1.1 to 1.2.3: two high-severity flaws on a public component (P163)

- **Decision (owner, 4 December 2026, "do this"):** take up the mail server's security fixes next. The pin moves to
  `v1.2.3` by digest, on top of the prepared 1.2.2 change (same role-permission step, Exchange kept off).
- **Why:** the daily watch: GHSA-3v65-6jq9-v3hw (memory exhaustion through PDF attachment text extraction) and
  GHSA-7hw7-gq2q-796x (through inbound DMARC and TLS reports), both unauthenticated and high, with two medium ones;
  all fixed only in 1.2.3.
- **Checked:** 1.2.3 release notes: no new upgrade step; `archiveDeletedItemsFor` is renamed
  `archiveDeletedEmailsFor` (we set neither); licence unchanged (AGPL-3.0-only or the vendor's SEL).
- **Where:** `deployment/stacks/mail.compose.json`, `deployment/upstream-watch.json`, register MAIL-1; no manual
  step beyond the release's own (see P163). AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/mail.md`; no manual step: the upgrade steps are the release's own (P162).

## 2026-12-04 (later)

### Accounts, CRM and Setup open their own home page, headed with the menu name (P179)

- **Decision (owner, 4 December 2026):** "lets change the home page name from 'Accounting' to 'Accounts'", with the
  reason on record, and the same pattern for CRM and Setup ("go").
- **Why:** to look consistent. Assets, Buying, Manufacturing, Projects, Quality, Selling, Stock and Support open a home
  page carrying the module's name. Accounts alone showed another name ("Accounting"), which is not in its menu; why
  ERPNext named it so is not known. Setup's home was named "Home" (replaced the same day by a jump to Company, now
  undone), and CRM opened straight on Lead although ERPNext ships a CRM home.
- **How:** in our add-on only (register FRAPPE-5).
- **Where (SOP, guide):** `docs/guides/desk-portal.md`; no manual step: nothing here is done by hand (P162).

## 2026-12-03

### A company Telegram bot is the channel for short communication with outsiders (P178; replaces WhatsApp)

- **Decision (owner, 3 December 2026), a priority before the trial run:**
  1. Only a company Telegram bot; outsiders use Telegram. It is the default channel for short communication with
     all outsiders, built into the ERP workflow: alerts, consents and notifications go through it, and the room
     members of the department are alerted and can respond.
  2. Matrix stays the internal chat. Employees use no personal numbers for outside communication, and project
     people do not engage outsiders.
  3. Each head-office department that deals with outsiders has two rooms: internal, and an outside room with a few
     selected employees.
  4. An outsider's phone number is authenticated at first contact, and the conversation is one permanent thread.
  5. Who gets into which room is properly controlled. The outsider does not see which employee wrote; inside the
     company everyone in the room does.
- **Accepted from the agent's proposals (owner "go"):** routing by the ERP record with a front desk room for unknown
  or doubtful contacts; one membership list in the ERP; outside rooms not filled from designations; edit and delete
  by employees for 15 minutes; an ERP log nobody can edit; consent by button; mail as the fallback. Details and
  settings: [the guide](guides/outside-communication.md).
- **Why:** one place for outside messages that the company keeps and answers as a team, with a verified number, no
  charge per message from Telegram's bots, and no staff phones involved.
- **Accepted with the choice:** people without Telegram must install it; the bot cannot write to someone who has not
  started it; Telegram's servers can read bot chats; Telegram was blocked in India for some days in June 2026, so
  mail remains the fallback.
- **Considered and set aside:** WhatsApp through Meta's API; `mautrix-telegram` with employees' own accounts or one
  shared business account (one chat room per outsider, not one department room with threads); a website chat with
  Telegram login; SMS or mail ways in for people without Telegram.
- **Replaces:** WhatsApp as the outside channel (22 and 27 November 2026), including the WhatsApp sign-up code
  (P82; its replacement is open) and the planned `frappe_whatsapp` wrapper, which was never built. P04 is closed as
  superseded.
- **Not built.** The software for the bot and connector is not chosen.
- **Where:** `docs/guides/outside-communication.md`, `docs/sop/outside-communication.md`, P178. AI-assisted by
  Claude Code.

### The ONLYOFFICE logo sits at the left and opens the notices (P61)

- **Owner (3 December 2026):** "we keep onlyoffice logo on left on top bar just above save icon and link the notices
  to that logo", then "go logo". Replaces the logo at the far right with no action (P42).
- **Licence:** the 10.0.0 source's terms no longer contain the older clause to retain the product logo; earlier
  entries that say the licence requires the logo describe older terms. They require notices, a dated modification
  notice and a clearly accessible, prominently visible way to them; no trademark rights are granted. The logo is
  kept as that way in. Not legal advice.

*Where:* `docs/guides/office-editor.md`, `integrations/onlyoffice/editor-wopi.ejs`. AI-assisted by Claude Code.

### ONLYOFFICE's date-filter fault is corrected in the editor, not left to people's habits (P61)

- **Owner (3 December 2026):** relying on people to clear filters or to make views correctly is a "deal breaker";
  "go" for correcting the fault itself.
- **What:** one statement of ONLYOFFICE's built spreadsheet script is corrected when the editor starts
  (`integrations/onlyoffice/patch_sdkjs.py`, register OFFICE-8). Automatic private views stay. Replaces, once
  released, the practice of clearing filters before upload (entry below).
- **Measured on the test host:** with the correction, uploaded date filters (table and sheet; by year, month, day,
  hour, minute, second), automatic and hand-made views, date filtering in the shared and in a private view, reopening,
  and two people at once all saved with no server error; the files' own filters were unchanged. A second correction
  (owner, same day) keeps the time of day in view copies of filters by hour or finer; measured the same way.
- **Same release, owner's layout points:** the tabs start at the left edge; the editor's own ✕ closes the file (it
  did nothing before) Drive's ✕ is no longer shown on the editor
  screen (a file that never loads is left with the browser's Back); Drive's ⋮, larger, sits between
  the file name and that ✕. All editors.

*Where:* `docs/guides/office-editor.md`, `docs/sop/spreadsheet-upload.md`, `integrations/onlyoffice/patch_sdkjs.py`,
`integrations/onlyoffice/editor-wopi.ejs`, `integrations/drive/workspace.js`,
`deployment/stacks/editor-onlyoffice.compose.json`. AI-assisted by Claude Code.

### Spreadsheets are uploaded with their filters cleared, and the need is re-checked at every editor update (P61)

- **Owner (3 December 2026):** "the problem is coming only when upload an excel file with filters on. so we make it a
  practise to remove filters before uploading", and a watch on whether this still holds after an ONLYOFFICE update.
- **What was found:** on the test host, a copy of a failing workbook and made-up files reproduced it. The trigger is
  an active **date** filter on a sheet, plus a new sheet view on that sheet: the server cannot save. Our automatic
  private views create that view. Number and text-value filters saved normally. A date filter set in the shared view
  inside the editor has the same effect as one that arrived with the file.
- **Decision:** clear all filters before uploading ([SOP](sop/spreadsheet-upload.md)). The private views stay as
  they are for now. A new editor image fails the tests until `tools/onlyoffice_filter_check.py` has been run and its
  result recorded (register OFFICE-8).
- **Not done:** no change to the editor page or to production. Not creating a view automatically on a date-filtered
  sheet is a possible next step, for the owner to decide.

*Where:* `docs/sop/spreadsheet-upload.md`, `docs/upstream-customizations.md` (OFFICE-8),
`docs/guides/office-editor.md`, `tools/onlyoffice_filter_check.py`,
`integrations/onlyoffice/filter-view-check.json`, `tests/test_onlyoffice_filter_check.py`. AI-assisted by Claude Code.

## 2026-12-04

### The Desk keeps the Frappe left pane, one menu section is open, and four icons show what waits (P179, P180)

- **Decision (owner, 4 December 2026):** the left pane must not disappear inside the Desk; opening one section of the
  Frappe menu closes the others; Mail, Chat, Approvals and Tasks get icons on the top bar, seen from every
  application.
- **How:** the pane is kept on computers only (phones keep the framework's drawer). Mail and Chat count in their own
  pages with the person's session; the Desk loads them hidden on computers, and still never signs in for a hidden
  page.
- **Also fixed:** the module list's entries did not respond: our script rebuilt the open list on every frame.
- **Where:** `public/module-header-*.js`, `www/place_holder.html`, `portal/desk.py` (`counts`),
  `integrations/chat/web-module/index.js`; guide `docs/guides/desk-portal.md` (added with the work items). AI-assisted by Claude Code.



## 2026-12-02

### Adopt Frappe Builder as the visual page builder (P171)

- **Owner (2 December 2026):** asked for the new 2-level navigation dropdown to cover Builder as well. Builder was not
  installed, so adopting it is a tool choice; the owner chose "Add Builder, then style it".
- **What:** add Frappe Builder (a drag-and-drop web page builder, a Frappe app with a Vue frontend) to the ERP
  **core** image, pinned at `v1.40.1` (commit `1ecc0a51c50efa68fd5d5c8a2cba5d903f927d30`). It installs as a bench app
  alongside ERPNext, HR, India Compliance and Insights, and signs in through our existing Frappe/authentik SSO inside
  the Desk; one local Administrator stays the backup door.
- **Why / "Choosing a tool" (checked 2 December 2026):**

  | # | Check | Frappe Builder | Alternative on record |
  |---|---|---|---|
  | 1 | Already covered? | No visual page builder today; portal pages are hand-built | Keep hand-building pages / Frappe Web Page doctype (no visual editor) |
  | 2 | Open source, recognised licence | **MIT** — read `LICENSE` (Frappe Technologies, 2023–2026) | — |
  | 3 | Commercial use + our branding | Allowed (MIT); keep the MIT copyright notice | — |
  | 4 | SSO in the free edition | Frappe app in the Desk → our authentik SSO; local admin backup door; no paid edition | — |
  | 5 | Actively maintained | `v1.40.1` 2026-11-23 (releases most weeks), pushed daily, not archived | — |
  | 6 | Current stack we already run | Frappe framework + Vue (frappe-ui) + MariaDB/Redis — all ours; `frappe >=15.121.3,<18` covers our v16.60.2; Python ≥3.10 | — |
  | 7 | Security history | 3 GHSAs in 12 months, all **medium**, all fixed by 1.36.1 (`GHSA-58mj-c563-p78w` 1.36.0; `GHSA-5qcg-q3jf-fjcg`, `GHSA-hvrf-fhv3-3v7p` 1.36.1). **None open at v1.40.1.** OSV: no entries | — |
  | 8 | Fits our system | Installs into the core image from `upstream-lock.json`; health/metrics/backup/test-copy via the ERP stack; needs a frontend build at image-build time (confirm it mirrors Insights' yarn build / RAM cap on the test core build) | — |
  | 9 | Connects | Frappe REST API; Builder Page doctypes export with the site | — |
  | 10 | Size | Vue builder UI; runtime modest; frontend build RAM to be measured on the test build | — |
  | 11 | Upkeep | First-party Frappe; carry our 2-level-dropdown overlay at upgrades (P170 follow-on); the frontend build step | — |

  Sources (2026-12-02): https://github.com/frappe/builder/blob/v1.40.1/LICENSE ,
  https://github.com/frappe/builder/releases/tag/v1.40.1 , https://github.com/frappe/builder/security/advisories ,
  pyproject `[tool.bench.frappe-dependencies] frappe = ">=15.121.3,<18.0.0"`.
  - **Alternative on record:** none needed — a first-party Frappe app; the fallback is hand-built pages / the Web Page
    doctype without a visual editor.
  - **Not checked (needs the test core build):** the frontend build command and its RAM use on the 8 GB host, and
    runtime memory with Builder alongside the other apps.
- **Adds to the ERP core image,** so it needs a core rebuild and goes with the next core batch, after today's trial
  release. The 2-level dropdown for Builder's own UI is a follow-on under P170 that reuses the Insights overlay.

### Thin clients run Debian 13, cut down and built by us, with one full-screen Chromium (P166)

- **Owner (2 December 2026):** "debian as recommended".
- **What:** a minimal Debian 13 built by a script in this repository, pinned and tracked like every upstream, loaded
  whole into memory at boot; the `cage` kiosk compositor shows one full-screen Chromium on the Desk; printing; nothing
  else. Sign-in by passkey on a USB security key per person, or on the phone over Bluetooth (to be measured).
- **Why:** Chromium's security fixes come from Debian's security team, and Debian 13 is supported until 2028 and then
  by LTS. The image (about 400 MB, to be measured) is served from the branch router's local copy, so its size does
  not reach the internet line. Chromium, not Firefox: Firefox on Linux cannot use a phone as the passkey (Mozilla bug
  1543674).
- **Alternative on record:** Alpine Linux in diskless mode (about 200 MB), set aside because Chromium sits in its
  community repository with fixes for about six months per release, which means moving to a new Alpine release
  twice a year. LTSP (no release since 23.02, a Linux server per branch), ThinStation (one maintainer, no recent
  release) and Porteus Kiosk (security updates are a paid service) are out. The comparison is in P166 and the
  open-source list.

- **The trial (owner, 2 December 2026, "all is go"):** at the office the phone system's server serves the boot file
  from the same TFTP folder as the phones' firmware ("freeswitch tftp will serve debian thin os also"), with a
  proxy-DHCP service answering only the PCs' boot request, so the ISP's router stays untouched; branches keep the
  router's boot server (previous entry). Kiosk only ("browser in kiosk mode, nothing else"); passkey sign-in by the
  phone's QR code (Bluetooth on the machine) or a USB security key; printing to the office's two printers by fixed
  address, driverless first. The trial machine is a 64-bit PC about ten years old with 4 GB of memory.

*Where:* no manual step: nothing is built yet; the SOP for building, trying and rolling out an image is written with
P166.

### Thin clients boot from a boot server on each branch's router (P48, P166)

- **Owner (2 December 2026):** "we'll go with the option of having a tftp server at branch level. we already have a
  p item for opensense router. include this in that item"; and for the thin clients themselves, "make it a P item …
  compare all choices and lets decide on a light weight build".
- **What:** diskless thin clients (P166) start from the network: the branch router (OPNsense, P48) gives the boot
  answer in its DHCP, serves only the small iPXE boot loader over TFTP, and serves the signed system image over HTTP
  from its own local copy. The system runs in memory and opens one full-screen browser on the Desk. This replaces the
  earlier proposal of a separate always-on helper box at each site.
- **Why:** a network boot starts with a local broadcast, so the answer must come from the branch network; the router
  is already there, always on and on the tailnet, so no second box per branch. The local copy keeps the morning's
  boots off the branch's internet line.
- **Rules:**
  - TFTP has no password and no encryption: it is reachable only on the branch network, never from the internet or
    the tailnet, and never carries a file that holds a password.
  - Nothing boot-related runs on the internet-facing server (VPS).
  - The image is built from this repository, tried on a test thin client at home (a TrueNAS app) before branches get
    it, and each router keeps the previous image for rollback.
  - IP desk phones (the office phone system, P167) get their provisioning address from the same DHCP, on their own
    network; their settings come over HTTPS with a password, because they hold line passwords; TFTP serves phones
    only firmware.
- **The system:** Debian 13 (next entry).

*Where:* no manual step: nothing is built yet; the SOPs for setting up a branch boot server and a thin client are
written with P48 and P166.

## 2026-12-01

### Calls in chat: Element Call with our own call server, over the tailnet or through a relay (P140)

- **Owner (1 December 2026):** "add voice to our existing setup"; voice comes with video and screen sharing in
  Element (one switch). For people outside: "let people have both options. tailnet and relayed internet / record
  this in SOP so users can switch to vpn when quality matters".
- **What:** Element Call (inside Element Web 1.12.36, 0.28.2) for every call, one-to-one included, on our own call
  server (LiveKit 1.13.11) with Element's token service (lk-jwt-service 0.10.0), two optional services of the chat
  stack. Synapse names the call server to apps. A switch for the administrator, off by default (register CHAT-11;
  `integrations/chat/README.md`).
- **How people reach it:** directly over the office network or the tailnet (UDP, best quality), or from anywhere
  through the call server's relay (TURN over TLS on port 443, slower). The test VM has no public address; its
  relay name goes through the production relay host, which ends its TLS and passes the stream over the tailnet.
  People switch to the tailnet when quality matters (SOP [calls in chat](sop/chat-calls.md)). Staff devices on
  the tailnet wait for P29 (our own VPN server) or a Tailscale plan with more seats; until then that part of the
  SOP is a draft.
- **Choices made here:**
  - the call server on the host's own network (LiveKit's own advice), so it can offer both the office network's
    and the tailnet's address;
  - only the `livekit` kind with its token service: the Element Call inside our apps cannot yet use Synapse's
    newer `m.livekit` way in a chat app (element-call#4331); move when it can (register CHAT-11);
  - Synapse answers the token service's OpenID check and serves `/.well-known/matrix/server`; other servers stay
    refused;
  - Element's widgets switched on, because Element hides the call buttons in rooms of more than two people
    without them; still no integration manager;
  - the company's rooms let members take part in calls (`org.matrix.msc3401.call.member` at the members' level);
    the bot adds it to older rooms; read-only rooms have no calls;
  - the Desk's chat frame, and only it, may use the camera, the microphone and screen sharing.
- **Where:** the calls SOP [calls in chat](sop/chat-calls.md); the administrator switch and settings in the chat README (register CHAT-11).
- **Choosing a tool (1 December 2026):**

  | | LiveKit server + lk-jwt-service (chosen) | Jitsi Meet | Element's older one-to-one calls (with coturn) |
  |---|---|---|---|
  | Already covered | no call server today | no | no |
  | Licence | Apache-2.0; AGPL-3.0 (lk-jwt-service, as Synapse and Element Web) | Apache-2.0 | AGPL-3.0 (Element), BSD (coturn) |
  | Single sign-on | people sign in to chat (MAS, authentik); the token service checks them | own sign-in (JWT or none) | as chat |
  | Maintained | LiveKit: six releases August to October 2026, many maintainers; lk-jwt-service: six releases June to November 2026, mostly one maintainer | active | being phased out by Element |
  | Inside our chat rooms | yes, and in Element X and the phone app's Matrix library | a separate meeting app | one-to-one only, not in Element X |
  | Group calls, screen sharing | yes | yes | no group calls |
  | Image pinned by digest | yes | yes | yes |

  Sources: https://github.com/livekit/livekit/releases/tag/v1.13.11,
  https://github.com/element-hq/lk-jwt-service/releases/tag/0.10.0,
  https://github.com/element-hq/element-call/blob/main/docs/self_hosting.md. Not checked: Jitsi's and coturn's
  security history (set aside on fit). Room on the test VM to be measured in the trial.
- **Advisories checked 1 December 2026:** LiveKit server: none (GitHub advisories, OSV Go
  `github.com/livekit/livekit-server`). lk-jwt-service: GHSA-rq24-fh66-rq7x (medium, fixed in 0.8.0) and
  GHSA-hgg4-fhqx-cj2p (medium, fixed in 0.5.0); none open at 0.10.0. Element Web 1.12.36 and Synapse 1.166.0
  unchanged.
- **Known limit:** in this mode lk-jwt-service gives a ticket to an existing call to people of any Matrix server
  whose own server vouches for them; only our people can start a call, our server talks to no other server, and
  call rooms have names nobody outside sees. Closed by the application-service mode above.
- **Not yet:** the phone app's calls (its Matrix library is ready for Element Call; building it is separate work);
  production (no chat stack there yet, P70).
### A check that fails when a decision is not written down (P161)

- **Owner (1 December 2026):** "build the check". Decisions reached the SOPs only when someone remembered; the
  owner had to ask several times. The owner's working agreements now say every decision is written down as
  workflow, logic and code, and a decision that lives only in a chat, a comment or an agent's memory counts as
  not recorded.
- **What:** `tools/check_decisions_documented.py` runs in CI on every push and pull request, forks included.
  - **Every decision entry a pull request adds or changes** names its SOP or guide in a Where line, or says
    "no manual step: <reason>". Every SOP or guide it names must exist.
  - **The SOPs and guides a pull request changes** hold no open point without a P item.
  - **A pull request that changes behaviour** also changes the SOP or guide that describes it, or its
    description says "No doc change: <reason>".
- **Why it starts with what a pull request adds:** about 143 of the 160 entries on main are older than the rule
  and name no SOP or guide yet. P162 works through them, using `--all` as its list. Then `START_DATE` moves to the
  project's first day, so the whole log is checked on every push.
- **Alternative considered:** a review checklist in the pull request template. Set aside, because it depends on
  someone remembering it, which is the gap this closes.
- **Where:** no manual step: a repository check that runs by itself; what a writer does is in the tools README
  (`tools/README.md`) and in the work-list guide (`docs/guides/operations-work-list-and-records.md`).

### Secret rotation and the review before the first client (P162)

The owner, 1 December 2026, "all as recommended":
- **Secrets are rotated** on any exposure, when a person with access leaves, and once a year for every long-lived
  service token.
- **The owner schedules the licence and contract review** before the first client signs (SOP J5, written now).
- **The test document worker's refused access token:** checked on the test site instead of renewed. The DMS token
  was accepted; the refusals of 26 to 30 November came from the Drive side and stopped after the worker's restart. A
  full round trip passed (a made-up PDF became a DMS document and was tagged and linked back in Drive). The SOP now
  says how to tell which side refuses.

*Where:* docs/sop/secret-exposure-and-rotation.md, docs/sop/licence-and-contract-review.md, docs/sop/document-worker-enrolment.md, docs/guides/operations-work-list-and-records.md

### Eight more of the owner's answers to points found by the workflow guides (P162)

The owner, 1 December 2026, "all as recommended":
- **The onboarding confirmation** that only the person's own fingerprints and face are on the phone is given in the
  app and kept while the person is employed and for 3 years after (no longer a proposal).
- **The second agent's review of the computer QR sign-in** is the first step of building it, before any code ships
  (P82).
- **Personal and shared mailboxes are both kept.** A leaver's personal mailbox is kept under the retention rule; its
  sign-in is closed and only the owner opens it.
- **No Drive storage quota per person.** The disk-use alarm guards it; past 80 percent of a space's share the quota is
  decided again.
- **Staff are told once, 30 days before the mail purge is first turned on,** in the Inbox and by mail.
- **The mail archive reader's sign-ins are reviewed once a quarter,** at the quarterly recovery check.
- **The empty duplicate heading** "A person is named by the user in approvals and delegation" is removed; the entry of
  28 November stands.

*Where:* docs/sop/onboarding-identity-and-biometrics.md, docs/guides/sign-in.md, docs/sop/mailboxes-and-membership.md,
docs/sop/leaver-offboarding.md, docs/sop/drive-spaces-and-access.md, docs/sop/mail-retention-and-purge.md,
docs/sop/mail-archive-access.md, docs/sop/quarterly-recovery-check.md

### The owner's answers to the open points of the SOPs (P28, P71, P96)

- **Decision (owner, 1 December 2026, "all as recommended"):**
  - **Offline copy of the backups:** monthly, on two disks used in turn, one always away from the office, checked
    at the quarterly recovery check (SOP F2).
  - **Restoring one item for someone other than its owner:** the person's manager approves work files, HR approves
    HR records, the owner approves mail; nobody approves a restore they asked for (SOP F6).
  - **An emergency production change (break glass):** only the owner approves; the operator acts on the owner's
    word; it is recorded as an incident the same day. The same holds for the GitHub approval once P71 is built
    (SOP G10).
  - **Certificates:** no separate reminder. The HTTPS probe warns 21 days ahead for the public names (it was 14),
    and a target without its own `minimum_certificate_days` is now checked too, with that default (SOP H2).
  - **Top-level admin rights** are given for one short session (about an hour), approved by a second person the
    owner names, never self-approved. Signing in as another user follows the same rule, and it covers the server,
    deployment-tool and database administrators too. Until it is built (P28), the owner is told every time (SOPs A6,
    A13).
  - **A leaver's files afterwards:** only the person's manager opens their work files, only HR their HR records, and
    only the owner their mail; each access is recorded (who, when, what).
  - **A leaver's personal files** are kept 90 days after they leave, then deleted; any work file the manager wants
    kept is first moved into the team's space; anything under a legal hold is kept until the hold ends. The 90 days
    become an admin setting (default 90) when it is built (P160).
  - **The leaver checklist** lives on ERPNext's own Employee Separation record, from an Employee Separation
    Template whose activities are: sign-in account deactivated, phone, shared mailboxes, face, files; each is
    ticked with who and when.
- **Why:** the SOPs written from the inventory on 1 December 2026 had these steps without a decision; a step without
  a decision makes the person doing it guess. The 21 days give three weeks to fix a failed renewal; before this, a
  target that did not set the value was not checked at all.
- **Where:** `docs/sop/` (the six SOPs; the leaver SOP follows on its own branch), `docs/guides/` (the rules of the
  backup, release, monitoring, sign-in, roles and leavers guides), `integrations/monitoring/https_probe.py` (`CERTIFICATE_DAYS`) and `tests/test_https_monitor.py`;
  P28 in the work list for the admin-rights rule, P160 for the 90-day deletion.

*Where:* `docs/sop/offline-usb-copy.md`, `docs/sop/restore-one-item.md`, `docs/sop/production-approval-and-break-glass.md`, `docs/sop/certificate-expiry.md`, `docs/sop/admin-impersonation.md`, `docs/sop/super-admin-dual-approval.md`, `docs/guides/operations-backups-and-recovery.md`, `docs/guides/operations-release-and-promotion.md`, `docs/guides/operations-monitoring-and-alerts.md`

### Production Drive moves to oCIS 9.0.0-rc.3 now, with the batch; the final 9.0.0 follows test first (P126, P127)

- **Owner (1 December 2026):** "rc9 is running on test now. we move this to production. when 9 arrives, we install
  first on test and then prod".
- **What:** the production Drive gets the same 9.0.0-rc.3 image (pinned by digest) that the test site runs, in the
  1 December batch, instead of waiting for the final 9.0.0. The final 9.0.0 then goes to the test site and, once
  checked there, to production. This replaces the 30 November plan (rc.3 on the test site only).
- **Why:** the batch's Drive changes (Drive inside the Desk, Drive search, Mail's Files picker) were tested on 9.0
  only; releasing them on 9.0 keeps the Desk and Drive in step. rc.3 also carries the three security fixes no
  8.2 release has (P127). rc.3 lacks one dependency fix (GO-2026-6940, gobwas/ws) that the production 8.2.3 lacks
  too; the final 9.0.0 has it.
- **Way back:** 8.2 to 9.0 only goes forward; going back means restoring Drive's data from the backup taken just
  before the switch, so the release takes that backup first.
- **Where (SOP, guide):** `docs/sop/upgrade-checklist.md`, `docs/sop/production-release.md`, `docs/guides/drive-and-work-photos.md` (P162).

### After a sign-out, Mail and chat sign in again by themselves inside the Desk (P139)

- **Owner (1 December 2026):** "mail stops here until i press that blue button"; "chat error" (Element's "Confirm your
  digital identity"); "go".
- **What:** inside the Desk, Mail skips upstream's "show the login page after a sign-out" rule, and its loop guard
  counts 30 seconds instead of staying set; chat finishes Element's identity step as its close button does.
- **Why:** the Desk's sign-out now ends the sign-in service's session (P133), so the reason for Mail's rule does not
  apply there; no chat room is encrypted (CHAT-2), so the identity step protects nothing.
- **Where:** SOP `docs/sop/sign-in-check-after-deploy.md`; guides `docs/guides/sign-in.md`, `docs/guides/mail.md`,
  `docs/guides/chat.md` (the Desk signs Mail and chat in again by itself; the SOP checks it after a deploy).

### Search in every business application; Drive's search and page changes that stay (P138)

- **Owner (1 December 2026):** "search in all frappe apps is not added back. lets add this on all apps above 'my
  settings'"; and in Drive the search went away after a few clicks, then the page failed with
  an address made of Drive's name followed by "undefined".
- **What:** a Search row first in the business applications' rows (above My Settings) opens Frappe's own search.
  Drive's search is shown over the pane instead of being moved into it; the Preferences copy of the pane changes the
  page with the record Drive's router expects; Drive is asked as a script, so an expired sign-in brings no password
  prompt.
- **Why:** moving an element that Drive draws let Drive lose it; an empty page record made Drive build an address
  ending in "undefined".
- **Where (SOP, guide):** `docs/guides/drive-and-work-photos.md`; no manual step: a screen behaviour of the Desk and Drive (P162).

### Sign-out ends on the landing page on the test site too (P133)

- **Owner (1 December 2026):** after the sign-out fix the browser stayed on the sign-in service's login page; "on the
  landing page". Signing in there opened the sign-in service's own app list instead of the Desk.
- **What:** test providers sign out through a test flow with production's two steps (end the session, then the ERP's
  `/signed-out`, which forwards to the landing page), made by `configure_test_clients.py`. Production is unchanged.
- **Why:** the isolated test sign-in service had only the first step, so it had nowhere to send the browser.
- **Where:** SOP `docs/sop/sign-in-check-after-deploy.md`; guide `docs/guides/sign-in.md`, `docs/guides/desk-portal.md`.

## 2026-11-30

### The outside-work check reads only a maintainer's acceptance, on the pull request's own commits (P123)

- **Decision (owner, 30 November 2026, "review and rectify", on the first contributor pull request the check met):**
  1. The check looks at the pull request's own head commit, not at the merge commit GitHub makes for each run. That
     merge commit carries the contributor's name and a new id on every run, so no acceptance line could name it and
     the check could only turn green with "all", which would also accept anything pushed later.
  2. An "Accepted outside work" line counts only from a maintainer (`.github/maintainers.txt`, GitHub logins): in their
     review or comment, or in the pull request's own text when a maintainer opened it. A contributor can edit the text of
     their own pull request, so a line there proved nothing.
  3. The check reads the reviews and comments from GitHub when it runs, so re-running the failed job after the line is
     added turns it green; the text in the event (which a re-run does not refresh) is no longer used.
  4. It is the job's last step and also runs after a failed step, so the repository checks and unit tests still run
     and report while outside work waits for its acceptance (before, a red P123 skipped them).
- **Limit:** a pull request's checks run that pull request's own copy of the workflow and the script, so a contributor
  could change them. That is caught by the review of the diff (`.github/` and `tools/check_foreign_commits.py`), not
  by the check itself.
- **Where:** `tools/check_foreign_commits.py`, `.github/maintainers.txt`, `.github/workflows/check.yml`,
  `CONTRIBUTING.md`, `tests/test_foreign_commits.py`. AI-assisted by Claude Code.

*Where:* `docs/sop/pull-request-review.md`, `docs/guides/operations-release-and-promotion.md`

### The chat's sign-in and sign-out page is plain, not Element's photo (P129)

- **Owner (30 November 2026), on the photo behind Element's sign-in box in the Desk's chat screen:** "make this
  white background".
- **What:** our chat module's style gives that page the page colour (white in light mode, the dark canvas in dark
  mode, so a dark Desk is not lit up white), removes the blurred copy of the photo and the dark band under the
  footer, and shows the footer in grey. Element's Blog, Mastodon and GitHub links are emptied in its configuration;
  Element always adds "Powered by Matrix", which stays.
- **Why the module and not only Element's setting:** Element 1.12.36 takes one image for the page
  (`branding.welcome_background_url`), but its footer keeps a dark band and white links, which a white image would
  leave behind. The module's style covers both, needs no new file and is checked with the module at every Element
  upgrade (register CHAT-8).
- **Where (SOP, guide):** `docs/guides/chat.md`; no manual step: the page is built into the chat stack (P162).

### Team tasks: a request ID on adding and acting (P121)

- **Why:** acts-21's review of the developer's app (#200): `add` had no request ID, so a retry after a lost answer
  made a second task.
- **What:** `add` and `act` take the app's `request_id` through the attendance calls' `request_log.once` (P103):
  a repeat answers the first answer; the same ID with other content is refused; a refused call keeps nothing.
  Optional, so older apps keep working.
- **Where (SOP, guide):** `docs/guides/team-tasks-and-inbox.md`; no manual step: the server keeps the request ID by itself (P162).

### Each application's own search again; the Desk keeps no search box (P53, P111)

- **Owner (30 November 2026), after using the Desk's one-application search:** "each app uses specialized search
  parameters ... its bad to generalize the search"; then "put back the apps's one search", and the company-wide
  search engine stays a work item for later.
- **What:** the Desk's search box and its list of applications go; Mail's and Chat's own search come back; Drive's
  search moves into its left pane; the DMS and the business system keep theirs. The 29 November entry on the Desk's
  search is replaced by this one.
- **Also:** the rule that keeps Drive inside the Desk leaves Drive's embed mode alone, so Mail's "Files" button opens
  Drive's file picker in its own window again (found by acts-d1).
- **Where:** no manual step: Desk behaviour in code; guide `docs/guides/desk-portal.md`.

## 2026-11-29

### The Desk's search runs the chosen application's own search; the strip, the phone bar and colours (P53, P111)

- **Owner, after looking at the test site:** "can we give a drop down to search box for users to select in which app
  the search should find? user can select only one app in that list and the command triggers app's native search
  app and produce the search result as if the native search app gave the result ... its just we're moving the
  search field out of the app to the desk and nothing changes"; then "yes, do it".
- **What changes:** a list beside the Desk's search box names the application (by default the open one; the
  business system is one entry for all its applications). Enter shows that application and runs its own search
  there: the business system opens Frappe's own search screen, Drive, Mail, the DMS and Chat their own results.
  Only that application is woken. Each application tells the Desk when it is ready (after its own sign-in); the
  search waits for that and is sent once anyway if no word comes; the Desk says when an application did not
  answer or the person is not signed in to it. The applications' own search boxes are hidden.
- **Why:** the earlier design asked every application in the background and merged titles into one list; an
  application not loaded yet lost the question and an empty answer looked like "nothing found". A search engine
  holding a copy of all our text was considered (one list across applications) and set aside for now: one more
  program and a copy of every document's text and permissions to keep in step. Each application keeps deciding
  who sees what (the decision of 27 November 2026 stands).
- **Also (owner, the same look):** arrows at the ends of the application strip when applications are cut off on a
  narrow computer window (phones keep the swipe); Frappe 16's phone bar is not drawn inside the Desk; Insights'
  Collapse control goes (it was not a button, so the earlier fix missed it); the test site's refresh box opens over
  an open application; Chat gets its own colour and the DMS its own symbol (an archive box), so no two
  applications look alike.
- **Not covered:** one ranked list across applications (the search engine stays on record as a later step).
- **Replaced in part on 30 November 2026** by "Each application's own search again; the Desk keeps no search box" (P53, P111): the Desk has no search box. The rest of this entry stands.
- **Where:** no manual step: Desk behaviour in code, replaced by "Each application's own search again"; guide `docs/guides/desk-portal.md`.

### What the app's attendance and face screens need from the server (P122)

- **Owner (30 November 2026, "yes" to the developer's request on #193):**
  - **A rejection is final.** `review` and `review_many` take `Reject` beside `Return`, a reason on every reject; a
    rejected entry (state `Rejected`) makes no HR attendance, cannot be captured or corrected again (own check-ins
    too: `self_correct` refuses it with `rejected_final`; a `Returned` one can still be corrected), and the person
    who recorded it is told "the day is not counted" (the existing Notification Log path).
  - **Send back to correct is a site setting, off by default:** Field Site `return_for_correction`. **This changes
    behaviour:** after the migrate, `Return` is refused (`return_off`) at every site until the admin ticks it.
  - **The engineer's check is a site setting, off by default:** Field Site `engineer_verification`. **This changes
    behaviour:** after the migrate, a sent entry goes straight to the project manager at every site until the
    admin ticks it; an engineer's own capture is still marked Verified, and entries already in Pending Verification
    stay there.
  - `bootstrap`'s `sites[]` carry `shift_now` and `face_on` (from the site config's face switch).
  - `save_capture` takes optional `chosen_by` (`matched`, `picked`, `by_hand`) and `score`, kept read-only on the
    entry (`face_chosen_by`, `face_score`) and shown in `entry` and `approvals`; the face queue fills them itself.
  - **A second face registration** (the face is already enrolled with the current model, or the look-alike
    override) is kept apart and not used for matching until the site's project manager or an HR manager, not the
    person who registered it, confirms it; meanwhile the worker's team entries are marked
    `face_registration_unconfirmed` and never approve themselves. Enrolling again after a model change is not a
    second registration (its old templates cannot be matched anyway).
  - **The agreement** from the server: `face_agreement` answers the version and the text per language from site
    config `custom_hr_face.agreement` (the text names the company, so it stays in the deployment profile); without
    it, the draft's version and no text.
- **Why:** the project manager's authority is final and every rule is read from the server, so a change of mind is a
  setting, not an app change. Older apps keep working: every new argument is optional; an older app that offers
  Return gets a clear refusal where the site does not allow it.
- **Where:** `custom_hr/domain.py` (`review_decision`, `verification_needed`, `face_choice`, `may_correct`),
  `face.py` (`agreement`, `second_registration`, `validate_confirmation`), `service.py`, `face_service.py`,
  `face_queue.py`, `api.py`, the Field Site, Field Attendance Entry and Field Face Enrolment definitions (a migrate
  adds the fields), `public/custom_hr/field.js` (Reject; Return only where allowed), `contract.py` (fingerprint
  renewed), `docs/sop/attendance-approval.md`, `docs/sop/field-face-enrolment-and-consent.md`, the module README and
  API.md, `tests/test_app_screens.py`, `custom_hr/integration_tests.py`.

### A live-person step, rate limits and a look-alike override for face attendance (P125)

- **Owner (30 November 2026, "go"):**
  - **Live-person step:** the phone app asks for a random blink or head turn and checks it on the phone (MediaPipe)
    before it sends a face; the server takes the app's report as `live_step` on identification, team captures and
    enrolment, validates it strictly and records `live_step_passed`. A Field Site setting
    (`face_live_step_required`) makes it required; **off by default** so older apps keep working. No video is sent.
  - **Rate limits** per person on identification and captures (120 an hour) and enrolment (40 an hour): the owner said up to 30 workers under one supervisor and up to 30 people enrolled in one go; the app waits and tries again on a 429.
  - **Look-alikes:** HR or the Field Attendance Manager may enrol a face that matches another employee with a
    reason (10 to 300 characters), recorded with who and when; everyone else keeps the nameless refusal.
- **Why:** MiniFASNet is accepted with a recorded exception (entry below); a second, independent check on the phone
  makes a photo of a screen harder. The server cannot verify the phone's step, so it is a report, not proof: the
  live-face check stays. Rate limits stop anyone from testing photographs against the project without bound. Twins
  exist; refusing them for ever would leave a real worker without face attendance, and the identity documents, not
  the face, tell them apart (SOP step 5a).
- **Where:** `custom_hr/face.py` (`validate_live_step`, `live_step_outcome`, `validate_override_reason`),
  `face_service.py`, `face_queue.py`, `api.py`, the Field Site, Field Face Capture and Biometric Consent
  definitions (a migrate adds the fields), `contract.py` (fingerprint renewed, additive), register FRAPPE-30,
  `docs/sop/field-face-enrolment-and-consent.md`, the module README, `tests/test_custom_hr_face.py`,
  `tests/test_custom_hr_face_privacy.py`.

### AuraFace and MiniFASNet accepted with a recorded exception; four follow-ups (P95, P125)

- **Owner (30 November 2026):** #185 merged after its review, a licence test and a run on the test site; an
  exception to "Choosing a tool", point 5 (actively maintained), recorded for three components: AuraFace v1 (no
  change since August 2024), the MiniFASNet ONNX files (one maintainer) and Silent-Face (inactive since October 2023).
- **Why the exception:** no maintained alternative that may be used commercially was found. SFace (OpenCV Zoo) has an
  open question on its weights' licence and recognised worse in the phone trial; LibreFaceRec carries AuraFace's
  weights; InsightFace's models need a paid licence (price on request); the free liveness models found reuse
  MiniFASNet or are no longer maintained.
- **Licence test (30 November 2026):** InsightFace's own `glintr100.onnx` (antelopev2, release v0.7) and AuraFace's,
  compared layer by layer in network order: the same architecture, unrelated learned filters (cosine median 0.000,
  maximum 0.016 over the 103 filters of 4096 values or more). The comparison found no sign that AuraFace was
  derived from InsightFace's non-commercial model; a comparison of weights cannot prove it, so the decision rests on
  that evidence and on fal's statement of its training data.
- **Conditions:** reviewed before face attendance is switched on for real on production, or by 28 February 2027,
  whichever comes first; the pins stay fixed by checksum; P125 adds a live-person step in the app (a random blink or
  head turn, checked on the phone) that does not rely on MiniFASNet.
- **Follow-ups (this change):** a failed live reading at enrolment is never taken as live; `hr_may_capture` and
  `test_crowd` work only on the test deployment (`CLOUD_DEPLOYMENT_TIER=test`); the engine's Error Log row is kept;
  `/face-trial` exists only where face attendance is on. Later: a rate limit on identification and enrolment, an HR
  override for genuine look-alikes, floors for the live thresholds.

### Team tasks for the phone app: names, finished tasks, a photo as proof, due dates (P121)

- **Owner (30 November 2026):** "go" for people's names on tasks, a list of finished tasks and a photo as proof
  when finishing; and yes to "a new task must always have a due date, not in the past".
- **What:** every user id the task calls return (`responsible`, `assigned_by`, `completed_by`, `checked_by`, and
  each trail step's `by`) has a display name next to it (`*_name`, `by_name`: the User's full name, else the id),
  only on tasks the caller already sees. `team_tasks.api.finished(scope, days, start, limit)` lists finished tasks,
  newest first, with the same slices as `mine` (`scope='mine'`: own or given) and `board` (`scope='team'`). `act`
  with `done` takes an optional `photo` (a base64 data URL), re-encoded like the attendance photographs and kept as
  a private File on the task; it counts as the file a task with `needs_proof = File` asks for. `add` refuses a task
  without a due date or with one in the past (`date_needed`); tasks the module makes itself are unchanged.
- **Why:** the phone app shows names, not addresses, and needs a history of finished work; proof photos must
  follow the task's own permission (register FRAPPE-31). All new arguments are optional; no DocType change, so no
  migrate.
- **Where (SOP, guide):** `docs/sop/team-tasks.md`, `docs/guides/team-tasks-and-inbox.md` (P162).

### The Desk's home in two columns (P121)

- **Owner (30 November 2026):** "divide screen in 2 columns. left is for dashboard cards, each stacked vertically ...
  right column for approvals, mail, chat, tasks"; and "font size not changing on home".
- **What:** the dashboards on the left, one card below another; on the right the approvals, mail and chat cards,
  then "Needs my decision", "My work" and "For my information". Below 900 px one column, the right one first. The
  home's text sizes are relative to the Desk's base size, so A-, A and A+ change it too.
- **Where:** no manual step: Desk layout in code; guide `docs/guides/desk-portal.md`.

## 2026-11-29

### The Inbox on the Desk's home page, with headings and examples where nothing feeds it yet (P121 step 2, P53, P108)

- **Decision (owner, 29 November 2026, evening: "we planned to build and bring tasks, notifications, dashboards in
  inbox that shows on home" and "we dont have data now but pl give some place holders and headers to show how it
  looks in future"):** the Desk's home page is the Inbox, drawn as the SOP "The Inbox" describes:
  1. three cards: approvals waiting for me; the gist of my unread mail; my chat mentions;
  2. **Needs my decision:** approvals, checks and returned entries; finished work waiting for my confirmation; for
     managers, work with no person yet;
  3. **My work:** my tasks by date and what I gave to others; supervisors and above switch **Mine | Team** (the four
     numbers, by person, the tasks, and turnaround: in the last 30 days, how many done, the share on time and the
     average days from given to done);
  4. **For my information:** the system's alerts for those who may read them, then the notices; a notice clears when
     it is read, an alert when it is resolved;
  5. **Dashboards:** one tile each.
- **Examples where nothing feeds a part yet:** the mail and chat cards and the dashboards show their headings and
  example content, each marked "Example", with fixed made-up figures. An example goes when its source answers. The
  dashboards' names come from a private site setting; the public default is a neutral list.
- **Why:** the owner wants to see now how the home page will look; examples marked as such cannot be mistaken for
  real figures, and real parts (approvals, tasks, notices, alerts) are real from the start.
- **One call for the Desk, separate calls for the phone:** the Desk asks `team_tasks.inbox.home` once; the phone's
  Inbox tab asks `team_tasks.inbox.items` (no task in it), its Tasks tab `team_tasks.api.mine` and `board`, as the
  five-places entry below requires. A task made from a chat message (`team_tasks.api.add` with `chat_room` and
  `chat_event`) is for managers, once per message, and links back to it.
- **Not built yet:** follow-ups (a manager's nudge on the trail and in the person's Inbox) and "Show all" counts per
  group on the phone; the mail and chat cards' real figures (the Desk will pass the counts its Mail and Chat
  frames already tell it); the dashboards (P53). Pick-up, reminders and escalation stay steps 3 and 4.
- **Where:** `erpnext_drive_integrations/team_tasks/` (`inbox.py`, `inbox_rules.py`, `README.md`),
  `erpnext_drive_integrations/public/team_tasks/`, one line in `www/place_holder.html`; register FRAPPE-28 and
  ERPNEXT-4.
- **Where (SOP, guide):** `docs/sop/how-we-use-the-system.md`, `docs/sop/team-tasks.md`, `docs/guides/team-tasks-and-inbox.md` (P162).

### The phone app has five places: Cockpit, Tasks, Inbox, Chat, More; the Desk keeps one Inbox (P50, P121, P108, P73)

- **Decision (owner, with the app's developer, 29 November 2026):**
  1. **The Desk keeps one Inbox** as its home, as decided in the entry below. **On the phone that one Inbox becomes
     three places:**
     - **Cockpit:** dashboards and analytics;
     - **Tasks:** the work a person was given, and for managers their team's work (the "my work" and "Team" parts
       of the Desk's Inbox, unchanged in content);
     - **Inbox:** approvals and the rest that needs the person or informs them, as already built in the native app.
  2. **The bottom bar, in this order: Cockpit, Tasks, Inbox, Chat, More.** The app opens on **Cockpit**.
  3. **More** holds Work, Mail and everything else.
- **What this replaces:** the four places (Inbox, Cockpit, Chat, More) agreed earlier the same day, and for the
  phone only the rule of the entry below that the word "Tasks" is shown nowhere: the phone has a tab with that
  name. The Desk is not changed.
- **Why:** on a phone, dashboards are for looking and the Inbox is for doing; one long screen holding approvals,
  work and charts would bury an overdue job. On the Desk there is room for all of it in one view.
- **Agreed with it (the agent's proposals, the owner's "go", 29 November 2026; several were first proposed by the
  app's developer):**
  - **Check-in stays one tap from the first screen:** "My attendance" with its button is the first card of
    Cockpit; a long press on the app's icon also offers "Check in".
  - **Cockpit is never empty:** everyone sees their own numbers (attendance this month, leave balance, work done
    on time); a supervisor also the site's day; managers the dashboards.
  - **One thing appears once:** a task is shown in Tasks only, never also as a line in the Inbox. The Tasks tab
    carries a count of new and overdue work. The switch **Mine | Team** for supervisors and above is in Tasks.
  - **Notices and alerts are in the Inbox** ("for my information") **and nowhere else: each person's read-only
    Notices room in chat is dropped.** This replaces the rule of 27 November 2026 that information goes to the
    person's Notices room. Group rooms for announcements (chat spaces, P73) are a different thing and stay.
  - **Mail** keeps its card in the Inbox; More shows the count of unread mail.
  - **Only approvals ring.** Work given to a person, or overdue, arrives with the normal sound; notices and the
    managers' daily summary make no sound. The server gives work and notices their own kind in the phone messages
    so the phone can tell them apart.
  - **"Make a task" on a chat message,** for managers: a person and a due date; the task lands in Tasks and links
    back to the message. An incident is now a chat message, and a quiet thread is archived after 72 hours; this
    keeps an unsolved one alive until it is done.
  - **Staff are told that company chat is not private:** one line when chat first opens ("Company chat: messages
    are kept by the company and can be read by its administrators"), and the same in the consent texts.
  - **More is grouped:** Apps; Me; This phone.
  - **The Inbox stays short for managers:** "needs my decision" first; each group shows its first five items with
    "Show all"; "for my information" is folded when nothing is new; without a connection the last copy opens with
    its age.
- **Not built.** The app's part is the developer's (public pull request #114). On the server it needs: the kinds
  for work and notices in the phone messages and notices leaving the Notices room (notification service, P108);
  notices in the Inbox's call (P121 step 2); the chat message as the source of a task (`team_tasks`, P121).
- **Where:** P50 (the app), P121 (tasks and the Inbox's call), P108 (notification service), P73 (chat);
  `docs/sop/how-we-use-the-system.md` ("The Inbox").
- **Where (SOP, guide):** `docs/sop/how-we-use-the-system.md`, `docs/sop/team-tasks.md`, `docs/guides/team-tasks-and-inbox.md`, `docs/guides/notifications-and-phone-alerts.md` (P162).

### One Inbox is the home of the Desk and the phone; no separate Tasks screen (P121, P53, P111)

- **Decision (owner, 29 November 2026):**
  1. **One name, "Inbox", on the Desk and in the phone app.** The Desk's alerts button and its notifications button
     merge into it. The Inbox collects all alerts and notifications, from the workflows and from the applications
     themselves.
  2. **The Inbox is the home.** The Desk's address opens straight into it; the phone's first screen is the same.
     There is no separate Tasks screen and the word "Tasks" is not shown: the work a person was given is one part
     of the Inbox.
  3. **Three cards on top:** approvals; the gist of unread mail; chat mentions. A click on anything in the Inbox
     opens the application it belongs to.
- **Why (owner):** three names (alerts, notifications, inbox) were confusing, and two screens that both ask for
  the person's attention overlap: people would check both or trust neither.
- **How it is laid out (agreed with the owner the same day):**
  - Below the cards, one list in three groups: **needs my decision** (approvals, finished work waiting for my
    confirmation, and for managers work that has no person yet); **my work** (given by a manager or picked up
    automatically from the business system: overdue, today, this week, later); **for my information** (notices,
    and system alerts for the admin).
  - Each kind leaves the list in its own way: an approval when decided, work when finished with what it asks for,
    a notice when read. One thing appears once: new work is a line under "my work", not also a notice about it.
  - Mail and chat stay cards and never become lines, so unread mail cannot bury an overdue filing.
  - **Managers** (supervisors and above) get a switch **Mine | Team** in the same screen. Team is the department
    view of P121: projects by departments, the bars per person, **turnaround times** (days from given to done, share
    done on time) and **follow-ups** (a manager's nudge, written on the item's trail and sent to the person's
    Inbox). Everyone opens on Mine; a manager's Mine carries one line that leads to Team.
  - The mail and chat cards are asked from the browser with the person's own session, as the Desk's search already
    is; the business system holds no key to anyone's mail or chat.
- **What this replaces:** the Tasks counter beside the notification bell and the separate board (P121 as first
  written on 28 November); the separate bell and admin-alerts entry in the Desk's top bar (P111, P53, P72: their
  content moves into the Inbox); the parked day-planning widgets as the home (P53). The nine dashboards stay
  screens of their own.
- **The top bar (owner, 29 November 2026):** the brand icon is the **Home button**: it minimises every open
  application and shows the Inbox on the Desk. It no longer toggles full screen, and full screen is dropped:
  "full screen not required anymore" (owner; P111, P09). **Search stays in the bar.** The bell and
  the alerts entry leave the bar.
- **Not changed:** the record, levels and rules built in step 1 (`Team Task`, the six levels); they are the "my
  work" and "Team" parts of the Inbox.
- **Where:** P121 (the build), P111 (the bar), P53, P118 to P120 (the phone's Inbox calls);
  `docs/sop/how-we-use-the-system.md` ("The Inbox").
- **Where (SOP, guide):** `docs/sop/how-we-use-the-system.md`, `docs/sop/admin-alerts-and-daily-checks.md`, `docs/guides/team-tasks-and-inbox.md`, `docs/guides/admin-alerts.md` (P162).

### Team tasks: our own record; a person's level comes from the designation, set at onboarding (P121)

- **Decision (owner, 29 November 2026):**
  1. **The task is a record of our own** (`Team Task`), not ERPNext's project Task.
  2. **A person's level is another side of the designation.** There may be many designations; each fits one of the
     pre-defined levels of the escalation matrix, or the last one, people who have no login. It is filled in when
     the person is onboarded, not in a table kept up afterwards.
- **The levels:** top management; department head; project manager; site supervisor or engineer; team member; no
  login. A designation nobody listed counts as team member.
- **Why:** ERPNext's Task is the project's schedule: tasks added to a project change its percentage complete and
  its costing, and only the Projects roles reach it. And who stands where in the escalation is a fact about the
  post, so it belongs with the designation and is settled once, when the person joins.
- **How it is built (step 1):**
  - `Team Task Level` maps a designation to its level; `Team Task Scope` holds a person's projects and departments,
    given at onboarding. A department head without rows heads the department of their employee record. A
    supervisor's team is the people who report to them. Nothing is added to ERPNext's own forms.
  - A task changes only through its actions; each is checked against the rules and written on the trail. A due
    date is never moved by the task's own person. A finished task that asks for a second check is confirmed by
    another person who manages it. A task is cancelled with a reason, never deleted.
  - One set of calls for the Desk and the phone; a refusal is an answer with a code; a task changed since the
    screen showed it is refused.
- **The agent's defaults, taken while the owner was away (each can be changed; listed in P121):** a supervisor or
  engineer sees the tasks of the people who report to them, not a whole site; team members do not see each other's
  tasks; a person without an employee record counts as team member; only `Administrator` is top management
  without a designation; rows of projects or departments count only for the three management levels; child
  departments are not followed.
- **Not built yet:** picking tasks up from other records and tools, reminders and escalation, the Desk board and
  counter, the phone screen (P121, steps 2 to 6).
- **Where:** SOP `docs/sop/joiner-access.md`, `docs/sop/team-tasks.md`; guide `docs/guides/roles-and-access.md`, `docs/guides/team-tasks-and-inbox.md`. Also: `erpnext_drive_integrations/team_tasks/` (`rules.py`, `service.py`, `api.py`, `permissions.py`),
  `tests/test_team_tasks.py`, `docs/sop/team-tasks.md`, register entry ERPNEXT-4.
- **Where (SOP, guide):** `docs/sop/team-tasks.md`, `docs/guides/team-tasks-and-inbox.md` (P162).

## 2026-11-29

### No personal Notices room in chat; notices are in the Inbox (P73, P108, P121)

- **Owner (29 November 2026, agreed with the phone app's developer):** notices ("for my information") are in the
  Inbox only, and the Notices room in chat is dropped.
- **What changes:** the bot no longer makes a read-only Notices room per person, and the chat module's `notify`
  call is gone; the notification service records a notice for the Inbox instead (#151). Rooms made earlier are
  left as they are. A group room for announcements in a space's layout (a room marked "everyone") is not affected.
- **Where (SOP, guide):** `docs/sop/chat-spaces-and-rooms.md`, `docs/guides/chat.md`, `docs/guides/notifications-and-phone-alerts.md` (P162).

### Mail only in our own clients: the server refuses other mail apps (P18)

- **Decision (owner, 29 November 2026):** "we dont allow using chat and email on other devices. its only our
  mobile app and desktop portal both access is controlled by passkeys". People read and send mail only in the
  Desk's webmail and in our phone app. Both sign in through the sign-in service with a passkey. No other mail app,
  on any device, is allowed. This closes P18, which had been open since the move to the new mail server.
- **How it is enforced, on the server rather than only in the screens:**
  - no IMAP, POP3 or ManageSieve service, and none of their ports is published. People's SMTP submission port 587
    is not published either;
  - people's role has no IMAP, POP3 or ManageSieve rights, and people cannot make app passwords, API keys, a
    password or the mail server's own passkeys;
  - people hold no password, app password or API key, so the only way in is a sign-in token issued to our own
    clients;
  - the webmail's "Security" settings page, which offered app passwords and the set-up of other mail apps, is
    hidden.
- **Kept:**
  - mail from other servers (port 25);
  - the ERP's and the sign-in service's sender-only service accounts on port 465, bound to a private address
    only, with their app passwords limited to their source networks;
  - the webmail's calendars and contacts, which it reaches on the server's side.
- **Not covered:** Drive's own desktop and phone apps (the rule names chat and mail). Chat has its own entry
  (P73).
- **Where:** SOP `docs/sop/invite-a-user.md` (and the phone-app mail SOP when #226 merges); guide `docs/guides/sign-in.md`, `docs/guides/mail.md`. Also: `integrations/mail/stalwart_bootstrap.py` (`restrict_people`), `tools/prepare_runtime.py`
  (`check_mail_port`), `integrations/mail/overlay/components/cloud-mail-policy.tsx`; register entry MAIL-6; the
  SOP step in `docs/sop/invite-a-user.md`.
- **Where (SOP, guide):** `docs/sop/mailboxes-and-membership.md`, `docs/sop/invite-a-user.md`, `docs/guides/mail.md` (P162).

## 2026-11-30

### Every server checks that it still reaches the internet (P128)

- **Owner (30 November 2026):** "yes, go" to a monitoring check after the test server lost its IPv4 address on
  29 November under heavy build load (the network service timed out setting the route) and nobody noticed for 15
  hours, because the private network still worked.
- **What:** `host_check.py network`, every two minutes on every host: an IPv4 default route, a name lookup, a
  connection out (the deployment's own public name by default). It mails once when this breaks and once when it is
  back, and changes nothing; the SOP says what the administrator does.
- **Why not repair it automatically:** re-applying a card's settings is safe on the test server, but on production a
  network change waits for a person who sees the whole picture.
- **Where (SOP, guide):** `docs/sop/admin-alerts-and-daily-checks.md`, `docs/sop/host-checks-install.md`, `docs/guides/admin-alerts.md` (P162).

*Where:* `docs/sop/admin-alerts-and-daily-checks.md`, `docs/sop/host-checks-install.md`, `docs/guides/operations-monitoring-and-alerts.md`

### Drive: stays on ownCloud Infinite Scale and moves to 9.0; Stalwart's file storage and OpenCloud set aside (P126, P127)

- **Decision (owner, 30 November 2026):** the Drive stays on ownCloud Infinite Scale (oCIS). The next Drive move is
  the upgrade to **oCIS 9.0** (due 4 December 2026), planned as P126, keeping our registration workarounds (P80,
  DRIVE-5). Neither Stalwart's own file storage nor oCIS's fork OpenCloud replaces it for now. The security fixes
  missing from oCIS 8.2 are P127; 9.0 carries them.
- **Why Stalwart's file storage was set aside** (checked 30 November 2026 at Stalwart 1.2.1, the JMAP FileNode
  draft -22 and Bulwark Webmail 1.22.1):
  - There are no **file versions**. Our recovery rule for damaged documents ("do not delete, restore a version",
    P61) depends on them.
  - There are **no public links** (Stalwart issue #1952, open since July 2025), so P17 has nothing to build on.
  - There is **no sync client**: only a mapped WebDAV drive or rclone.
  - Stalwart has no editor bridge. The only ready one is in Bulwark Webmail. It does not lock files
    (`SupportsLocks: false`), it puts the user's own Stalwart sign-in inside the editor's access token, and no
    proof-key check was found in it.
  - The file standard is still an Internet-Draft, and Bulwark's own documentation calls the storage "still maturing".
  - Our photo store and document worker rely on tags and previews, which Stalwart files do not have.
  - Gains we would give up for now: one system fewer, content search built in, Bulwark's own attach button.
  - **Revisit when** Stalwart files have versions and public links, the draft is a standard, and an editor bridge
    with locks exists.
- **Why oCIS 9.0 rather than OpenCloud:** OpenCloud has no migration that keeps our data as it is. The only
  documented route copies personal files and drops versions, project spaces, shares, links, trash and tags. A move
  would also redo about 80 public and 41 private files that name oCIS: the riskiest are the test-copy scrambler,
  the Drive screen overlays (P111, P115), stored file IDs (ERP photo records, Paperless notes) and the tools that
  use the `ocis` command. oCIS 9.0 is an upgrade in place. None of 9.0's announced breaking changes touch our
  settings or code: the removed `owncloudsql` and `posixfs` drivers, `GRPC_MAX_CONNECTION_AGE`, the LDAP filter for
  several instances, OIDC through the proxy settings, and fetch instead of axios in Web extensions.
- **What we found about OpenCloud, for the record** (alternative on record; revisit if oCIS's maintenance or our
  registration bug gets worse):
  - It is a January 2025 fork of oCIS by the Heinlein Group. 11 of oCIS's 25 most active developers from before
    the fork now commit there.
  - In the last 12 months it had 49 authors and 2,241 commits; oCIS had 40 authors and 1,172 commits.
  - It fixed the editor-registration bug (opencloud#1035) that caused three outages here; on oCIS that bug is still
    open (#3832, our DRIVE-5 and P80).
  - Licences: Apache-2.0 server, AGPL-3.0 web, GPL clients, no CLA. Commercial use and our own branding are
    allowed; its logos need written consent, so the Unformat brand replaces them.
  - Single sign-on, the API, backups and audit are in the open code. Paid plans add support, long-term-support
    backports and production Helm charts.
  - It is Go and TypeScript like oCIS, not PHP.
  - It has no Matrix chat. Its unfinished groupware module is built on Stalwart over JMAP.
  - Modules are chosen as on oCIS (`OC_RUN_SERVICES`, `OC_EXCLUDE_RUN_SERVICES`, `OC_ADD_RUN_SERVICES`), and the
    web apps are chosen with `WEB_UI_CORE_APPS`.
  - A short trial ran on the test VM on 30 November 2026. It ran by the agent's mistake, not the owner's
    decision, and was removed the same day. Its stack is on the unmerged branch `p126/opencloud-trial`.
    OpenCloud 9.1.1 opened a copy of the test Drive's oCIS data in place, with two settings:
    `OC_METADATA_PREFIX=user.ocis.` (decomposed storage) and the ownCloud names of the user directory's
    attributes, which OpenCloud renamed (`OC_LDAP_USER_SCHEMA_ID=ownCloudUUID` and the rest). All of the
    following matched what is on disk:
    - 22 spaces;
    - files, folders and file IDs;
    - every version (444 of 444 on the busiest file);
    - deleted items, tags, members, and file contents by checksum.
  - Its editor bridge registered again about 30 s after a restart of OpenCloud alone; on oCIS that restart leaves
    office files download-only.
  - Not tested: opening and saving in ONLYOFFICE, and sign-in through authentik in a browser.
- **Where:** P126 (the 9.0 upgrade plan) and P127 in the work list; OpenCloud in `docs/open-source.json`
  (considered, set aside for now).
- **Where (SOP, guide):** `docs/sop/upgrade-checklist.md`, `docs/sop/editor-bridge-after-drive-restart.md`, `docs/guides/drive-and-work-photos.md` (P162).
- **Where (SOP, guide):** `docs/guides/mail.md`; no manual step: the build carries the overlay.

## 2026-11-29

### Another author's work reaches main only with its own acceptance (P123)

- **Decision (owner, 29 November 2026):** after a colleague's pull request reached main inside one of ours that had
  been built on it, without its own review, no branch is built on another author's pull request before the owner
  accepts it, a general approval is not acceptance, and every pull request names the outside work it brings.
- **Where:** `tools/check_foreign_commits.py` lists the commits of a branch whose author is not one of ours
  (`.github/our-authors.txt`, GitHub private addresses only) and fails until each is named on an "Accepted outside
  work" line of the pull request; the "Offline checks" run it on every pull request; `CONTRIBUTING.md` says so to
  contributors; `tests/test_foreign_commits.py`.
- **Why a list of authors and not "commits of another pull request":** our own stacked pull requests (a branch on
  another of ours) are fine; what must not slip through is someone else's work.

*Where:* `docs/sop/pull-request-review.md`, `docs/guides/operations-release-and-promotion.md`

### The phone channel: Google's trouble never stops a notice, only "UNREGISTERED" switches a phone off (P123)

- **Decision (owner, 29 November 2026, "do now"):** four fixes to `mobile_push` found by the review of its code after
  it reached main without its own review: trouble with the key file or with Google is logged and never stops the
  notification service (which then mails); a bare 404 no longer switches a phone off, only Google's `UNREGISTERED`
  does; a removed phone is deleted for good, and each person may call registration and removal 30 times an hour;
  behaviour tests on a fake site.
- **Why:** before, one Google outage or a rotated key left a whole batch of decisions unsent with no mail, and one
  wrong key file (a 404 for every phone) would have switched off every phone in one run.
- **Where:** `mobile_push/sender.py`, `rules.py`, `api.py`, `events.py`, `tests/test_mobile_push_behaviour.py`,
  register FRAPPE-29.
- **Also (owner, 30 November 2026, "go"):** only the service's listed extra fields go into a message, each short; a
  daily clean-up deletes phone records switched off or not seen for 90 days; the feature switch also closes the two
  calls.
- **Where (SOP, guide):** `docs/sop/phone-alert-key.md`, `docs/guides/notifications-and-phone-alerts.md` (P162).

### Face engine: AuraFace replaces SFace, with a live-face check, a project-wide search and a test crowd (P95)

- **Decision (owner and MD, 29 November 2026, after the MD's phone trial):**
  - **Who it is: AuraFace v1** (fal, `glintr100.onnx`, 512 numbers per face) replaces OpenCV Zoo's SFace. YuNet
    still finds the face and its five points; the face is lined up to the ArcFace layout by a least-squares fit of
    those points (`custom_hr/face_auraface.py`). The match threshold is 0.40 (site config can change it).
  - **Live face or a print or screen: MiniFASNet** V2 and V1SE (Silent-Face weights as ONNX) run on every
    photograph. At 0.80 or more a match may be decided automatically; between 0.30 and 0.80 a person decides; below
    0.30 nobody is offered and enrolment refuses the photograph.
  - **One person, one employee:** an enrolment whose face matches another enrolled employee (`same_face` line 0.55,
    stricter than the match because it is checked against the whole company) is refused. Only HR and the Field
    Attendance Manager are told which employee, so nobody else can test photographs against the company.
  - **The search covers the project:** a photograph is compared with every active employee deployed on any site of
    the site's project (MD: there is no shift muster to keep the group smaller). Who may then be recorded is still
    decided by the capture rules, and the answer names only workers the caller may record; a face that looks like
    another team's worker is "uncertain", and a team capture of it waits for the approvers.
  - **The live-face score** is shown only on trial sites, so nobody can tune a photograph of a screen against it.
  - **Trials on a test site:** site config `hr_may_capture: true` lets HR try identification by face (it records
    nothing; team captures stay with supervisors and engineers), and `test_crowd: true` adds 3,336 synthetic strangers (ControlFace10K, CC BY 4.0,
    numbers only, `custom_hr/test_crowd/`) to every search. The page `/face-trial` enrols a face and shows whom the
    server recognises, without recording attendance, until the mobile app has these screens.
- **Why:** the trial on an ordinary Android phone (docs/face-trial.md): with an uncovered face AuraFace scored the
  right person mostly 0.42 to 0.86 and other real people at most 0.19; among 3,336 synthetic strangers the closest reached
  0.39. SFace's closest stranger reached 0.50, above its own threshold of 0.363, so it would have taken strangers for
  workers. MiniFASNet turned down all 10 photographs shown on a laptop screen. One face registered under a second
  name was the gap the one-person check closes.
- **Adoption check (AGENTS.md):**
  - *AuraFace:* Apache-2.0 for code and weights; the model card says it was trained on "commercially and publicly
    available data", a commercial dataset it does not name. Its `glintr100.onnx` is not a copy of InsightFace's
    non-commercial antelopev2 file of the same name: all 40 public copies of that file on Hugging Face share one
    checksum, which differs from AuraFace's (`a7933ea5...`); whether fal started from InsightFace's weights is not
    published. Only that file and its licence are fetched; the other files in the AuraFace repository are
    InsightFace's models and are not used. Pinned at commit `af6d057`; Hugging Face has no release feed, so it is
    not in the daily watch: a new version is adopted only through a pull request.
  - *MiniFASNet:* Apache-2.0 (Silent-Face weights by Minivision, converted by yakhyo/face-anti-spoofing, release
    `weights` of 20 December 2025, checksums equal to GitHub's own). The training data is not published.
  - *ControlFace10K:* CC BY 4.0 (credit shown on the trial page and in face_crowd.py); synthetic people made with
    Stable Diffusion. Many of them are near-copies of each other, so the crowd measures the margin between real
    faces and a large crowd, not accuracy among real staff.
  - No new Python package: OpenCV 5.0.0.93 and numpy are already pinned in the image. Advisories (OSV, GHSA) for
    them: none open (as recorded for the first face engine).
- **Still before production:** the legal opinion (P95), now without SFace's training-data question but with
  AuraFace's and MiniFASNet's unnamed training data; tuning the thresholds on consenting staff in the field.
  Earlier SFace templates no longer match (another `model_id`): those workers enrol again.
- **Where:** `custom_hr/face_auraface.py`, `face.py`, `face_service.py`, `face_queue.py`, `face_crowd.py`,
  `custom_hr/test_crowd/`, `www/face_trial.*`, `public/custom_hr/face_trial.*`, `deployment/face-models.json`,
  `tools/fetch_face_models.py`, `tools/make_face_test_crowd.py`, `docs/face-trial.md`, the face tests.

### A notice not read in the Inbox is mailed once, after 4 hours (P108)

- **Decision (owner, 29 November 2026, evening):** notices also go by mail to people who do not open the Inbox. A
  notice still unread 4 hours after it came is mailed once: one mail per person for all of theirs, with each
  notice's sentence and link, only between 07:00 and 21:00. Notices older than 2 days are not mailed. This
  completes the decision of the same day that notices are read in the Inbox (each person's Notices room in chat
  is dropped; the rooms already made are removed, see P73).
- **Why:** a person who does not open the Inbox would otherwise never learn of a notice. Waiting 4 hours (the
  rhythm of the decision reminders) keeps mail away from people who do read the Inbox; one mail per person and
  the 2-day limit keep it from piling up.
- **The agent's numbers:** 4 hours, 07:00 to 21:00, 2 days; the owner may change them.
- **Where:** `erpnext_drive_integrations/notifications/` (`rules.notice_mail_due`, `rules.notices_to_mail`,
  `service.mail_notices`, the record's `mailed_at`), `tests/test_notifications.py`,
  `tests/test_notification_service.py`.

**Settings, not code (30 November 2026).** Under the owner's rule of the same day (operational choices are admin
settings with a default and checked limits), the times of the notification service are now a page on the desk,
**Notification Service Settings**: the day window (07:00 to 21:00), the reminder interval (4 hours), notice mail on
or off, its delay (4 hours) and cut-off (2 days), and how long closed records are kept (90 days). The numbers above
are the defaults. (It was first called "Notification Settings", which is Frappe's own page for each person's
notification choices; on the test site the migrate replaced Frappe's and broke clearing the cache, so it was
renamed before merge.) A stored value outside its limits is refused on save and, if it reaches the service anyway, is logged and
replaced by its default, so the service never stops over a setting.
- **Where (SOP, guide):** `docs/guides/notifications-and-phone-alerts.md`; no manual step: the times are admin settings in Notification Service Settings, with defaults and ranges (P162).

### The person's own check-in: the server picks the shift; a selfie per site; no location and made-up locations; correcting a returned check-in; refusal codes (P122)

- **Decision (owner, 29 November 2026, on the app developer's questions; the agent's recommendations, the owner's
  "go"):**
  1. **The selfie for one's own check-in is a setting per site** ("Own check-in without a selfie"), off by default,
     so every site keeps the selfie until an administrator ticks it. Supervisors still photograph their workers.
  2. **The server chooses the shift** from the time: the shift that is running, and from two hours before a shift
     starts, that shift; between two shifts, the next one. The app shows it (`shift_now` in `bootstrap`) and sends
     none. A shift sent by an older app is still taken.
  3. **A returned own check-in is corrected on the same entry** (`self_correct`): a new place, a word on what was
     corrected, a new selfie when the entry has none and the site wants one. The check-in time stays the first one;
     what the entry said before is kept in a comment and in Frappe's versions. It goes back to the approvers.
  4. **No location at all** (deep in a tunnel): the check-in is accepted with the mark "Checked in without a
     location" and always goes to an approver, even at a site that needs no approval and for the site's own
     approver. No coordinates are kept with it.
  5. **A location the phone marks as made up is refused,** for check-in, correction and check-out, and the site's
     approvers and the attendance managers get a note that someone tried.
  6. **Every refusal of the own check-in carries a `code`** beside the sentence (`outside_fence`,
     `location_inaccurate`, `location_old`, `already_checked_in`, `mock_location`, and the others in `API.md`).
- **Why:** the owner decided twice (26 and 28 November) that place and fingerprint are enough for one's own
  check-in, but not for every site at once; a shift chosen by the person could be the wrong one, and two clocks
  could disagree; a returned check-in had no way back, since a second one for the same shift is refused; refusing a
  check-in without a location punishes people for where they work, but it must not approve itself; an app that
  drops a made-up location silently hides an attempt nobody learns of; an app should not read sentences.
- **The note about a made-up location** is written by a background job queued at once, so it survives the
  refusal while the call itself is undone like any refusal (its request ID too).
- **Two hours** before a shift is the agent's number, not the owner's; it is `domain.SHIFT_LEAD`.
- **Not in this change:** the proof that a fingerprint was used (P82); codes for the supervisors' screens (team
  capture, transfer, review), which still refuse with a sentence and the code `refused`.
- **Where:** `custom_hr/domain.py`, `custom_hr/service.py`, `custom_hr/api.py`, `custom_hr/API.md`, the module
  README, `docs/sop/attendance-approval.md`; P122.

### Cameras on the Desk: the ERP checks every request and forwards it to the recorder; play only (P87)

- **Decision (owner, 29 November 2026):** a **Cameras** application in the Desk menu, for **administrators only for
  now**; **play only** (nothing to download); recordings kept **as long as the recorder's storage allows**. People
  watch from the Desk in an ordinary browser, without the private network or any app ("user will not be using
  tailnet"); only the ERP server talks to the recorder (Frigate), which stays unpublished.
- **How it works:**
  - The page `/cameras` is part of the ERP. Video comes through `/cameras/stream/...` on the ERP's own address.
  - Before each such request (every recording piece, every still and the live socket) the ERP's web server asks
    the ERP (`cameras.api.authorize_stream`, nginx `auth_request`). The ERP checks the signed-in person's role and
    the exact address against an allow list (`cameras/rules.py`), and answers with the one recorder address the
    request may reach and the recorder's sign-in header. Everything else is refused: Frigate's download addresses,
    its settings, users and notifications, any other camera.
  - The ERP signs in to Frigate with its own `viewer` account and keeps the token until shortly before it expires
    (Frigate has no API keys).
  - Video does not pass through the ERP's Python workers: the web server streams it, so a viewer does not hold a
    worker.
  - Live view uses Frigate's restream (go2rtc) over its MSE socket; recordings play as HLS, natively on Safari and
    iPad, with **hls.js** elsewhere (the player Frigate's own interface uses).
- **Why this and not the alternatives:**
  - *Frigate's own page through a proxy:* it would publish its whole interface (settings, exports, users) to
    anyone the proxy lets in, and its camera limits for non-admin roles have an open flaw (GHSA-74x4-gw64-2mq5).
  - *Each person a Frigate account:* a second sign-in to keep in step with ours, and the same flaw.
  - *Video through Python:* each viewer would hold an ERP worker for as long as they watch.
- **Accepted limits:**
  - "Play only" means no download button and no download address; a determined person can still record their
    screen or capture the stream. Nothing in a browser can prevent that.
  - The recorder's certificate is its own, so it is not checked by name. The address must be a private or
    tailnet IP, and the tailnet authenticates the machine.
  - Live video uses the upload of the place where the recorder stands.
  - **The ERP's `viewer` account in Frigate (owner accepted, 29 November 2026).** The Frigate trial (P46) was
    accepted with administrator accounts only while advisories for lower roles stay open. This account is the one
    exception: it is not camera-limited (GHSA-74x4-gw64-2mq5 concerns those), its token never reaches a browser, and
    the ERP forwards only allowed addresses, so `/api/notifications/` (GHSA-w3c4-957q-2jw4) is out of reach.
- **Where:** `erpnext_drive_integrations/cameras/`, `www/cameras.*`, `public/cameras/`, the `/cameras/stream/`
  location in `deployment/erp/frappe.conf.template`, `integrations/frigate/config.yml` (restream, retention),
  register FRIGATE-1 to FRIGATE-3 and BUILD-2, `docs/sop/cameras.md`, `tests/test_cameras.py`.
- **Where (SOP, guide):** `docs/sop/cameras.md`, `docs/guides/cameras.md` (P162).

### Recordings are kept until the space runs out (P87, P46)

- **Decision (owner, 29 November 2026):** "as long as its allocated storage allows". The recorder's day limits are
  only a far ceiling (3650 days); Frigate's own cleanup deletes the oldest recordings when less than about an hour
  of space is left. On the trial that space is the recordings dataset's quota (100 GiB: about three and a half
  days for the trial camera, measured on 29 November 2026 at about 29 GB a day: 2.3 GB an hour by day, 0.15 at
  night). Snapshots are outside that cleanup and keep 30 days.
- **Why:** the owner wants the longest history the disk allows, not a fixed number of days.
- **Where:** `integrations/frigate/config.yml`, register FRIGATE-2.
- **Where (SOP, guide):** `docs/sop/cameras.md`, `docs/guides/cameras.md` (P162).

## 2026-11-28

### Drive's Admin role and who joins a new space (recorded for P162)

- **Decision (owner, 28 November 2026):** the owner's own Drive account holds Drive's **Admin** role, not Space Admin
  ("I'll not sign into administration role for usual work anyway"). Only the owner is a member of a newly made
  shared space until the owner says who else joins it and with which right.
- **Why:** shared spaces show their files to every member, and nothing in code decides membership; the owner decides
  it, and the admin carries it out.
- Recorded on 1 December 2026 from the private handover of 28 November, where it was taken but not logged.
- **Where (SOP, guide):** `docs/sop/drive-spaces-and-access.md`, `docs/guides/drive-and-work-photos.md` (P162).

### Phone alerts carry a sort and a mark, never the document or the site (P108)

- **Decision (owner, 28 November 2026, on the native app's list on public PR #114):**
  - A phone alert carries its reason, whether it needs a decision, a short code for the sort of thing (`about`:
    `attendance`, `payment`, `purchase`, `leave`, `petty_cash`, `store`) and a **mark**. It no longer carries the
    document type, the document ID, the site or the site's name. The removal carries the mark alone.
  - The mark is keyed with the site's own encryption key and is different for every person, so whoever carries the
    message cannot tell what waits, nor that two people wait for the same thing.
  - On a locked phone the app may say the sort ("Payment waiting"), never a name or an amount.
  - "What waits for me" also gives the things themselves, each with its mark, to the signed-in person. The phone
    opens the right thing from that, and sets its own list right when a removal was lost.
- **Why:** the earlier shape let Google see which document waited for whom, and a site's name. The phone needs
  neither from the message: it asks the server as the signed-in person.
- **Where:** `erpnext_drive_integrations/notifications/` (`rules.about`, `rules.mark`, `api.waiting`),
  `erpnext_drive_integrations/mobile_push/rules.py` (`message`).
- **Where (SOP, guide):** `docs/sop/phone-alert-key.md`, `docs/guides/notifications-and-phone-alerts.md` (P162).

### The owner's answers to the native app's list of server needs (P50)

- **Decision (owner, 28 November 2026, public PR #114):**
  - The app offers two decisions, Approve and Reject, and shows a returned attendance entry as "Rejected". The
    server's own words and rules stay (`Return`, with a remark always required). For other ERPNext approvals the
    app shows the actions each workflow has.
  - Delegation of approvals is agreed in principle. It becomes a work item of its own, after sign-in works.
  - Proof that a fingerprint was used is agreed for every decision, built with the phone's key (P82).
  - The server does not pause its 4-hour reminder for a phone that runs a reminder of its own.
  - Who sends mail alerts is decided after mail sign-in works on the test site.
  - "Save to phone" for mail attachments can be switched on only by an admin.
  - The site reminder on a locked phone says "your site", not the site's name.
  - The consent text for the site reminder is written with the face agreement and reviewed with it.
- **Why:** so the app and the server are built on the same rules while both are in progress.
- **Where:** nothing is built by this entry; each point is built under its own work item.

### The notification service: one trigger, one record per person and thing (P108)

- **Decision:**
  - Every message the business system sends to a person goes through `notifications.service.notify`. A message is
    either **decide** (it waits for the person: the phone alerts round the clock, with a reminder every 4 hours
    between 07:00 and 21:00) or **inform** (the read-only Notices room in chat; it never rings). Mail is the
    fallback.
  - One record per person and thing (`Notification Record`), without any text, kept 90 days after it is closed.
    The database refuses a second open record, so a repeated event is sent once.
  - When a thing leaves the state its records were made for, they are closed and the phones get a content-free
    "remove" message. An hourly run closes what the events missed.
  - "What waits for me" (`notifications.api.waiting`) gives numbers only: in total, per kind of thing and per site.
  - The phone channel (`mobile_push`) keeps the phone list and the sending. Its triggers moved into the service, so
    an event has one trigger.
- **Why:** owner, 27 November 2026 (P108, and the answers on the app's plan): one place decides who is told what
  and how, alerts carry no content, and the numbers the app shows come from the server.
- **Choices (owner, 28 November 2026):** a returned attendance entry counts as "decide"; a person without a phone
  gets one mail and no reminders; no second mail where a workflow already mails its approvers; nothing sends
  "inform" yet (admin alerts and document notices will); the portal's older opt-in browser alerts keep their own
  triggers for now.
- **Where:** `erpnext_drive_integrations/notifications/`, `erpnext_drive_integrations/mobile_push/`.
- **Replaced in part on 29 November 2026** by "The phone app has five places" (three kinds of notice, only a decision rings) and "No personal Notices room in chat; notices are in the Inbox": inform no longer goes to a Notices room in chat. The rest of this entry stands.
- **Where (SOP, guide):** `docs/guides/notifications-and-phone-alerts.md`; no manual step: the service runs by itself; its settings are on its admin page (P162).

### Version handshake between the server and the mobile apps (P104)

- **Decision:** `custom_hr.api.bootstrap` tells the apps, next to `version`, a `contract` (a 12-character
  fingerprint of the functions they call and the fields they read) and the site's `minimum_app_version` (site
  setting `mobile_minimum_app_version`). The fingerprint is recorded in the code and a test computes it again, so
  a mobile-facing change cannot go unnoticed. The app shows "update needed" below the minimum; the server does not
  refuse calls by version, and a missing or mistyped setting turns nobody away.
- **Why:** owner, 27 November 2026 (the native app's request on public PR #114): an app that is older than the
  server's functions should say "update needed" instead of showing strange errors.
- **Where:** `erpnext_drive_integrations/custom_hr/contract.py`, `custom_hr/api.py` (`bootstrap`),
  `tests/test_mobile_contract.py`.

### Request IDs on every save, and decisions made on the revision the person saw (P103)

- **Decision:**
  - Every attendance save answers with the request ID the app sent. The calls that only change an entry
    (`submit`, `self_check_out`, `verify`, `review`, `review_many`) are carried out once per ID: a repeat changes
    nothing and gets the first answer. The ID is written down in the same transaction as the change, so a refused
    save does not use its ID up. IDs are kept 90 days in a read-only record (`App Request`).
  - `request_status` tells a person what happened to their own request ID. Someone else's ID and an unknown ID
    answer the same: nothing.
  - `verify`, `review` and `review_many` take the revision the person saw. An entry that changed since is not
    decided; `review_many` says per entry `done`, `changed` (with who decided and when), `not_allowed` or
    `refused` (owner, 28 November 2026, on the native app's list on public PR #114).
  - All of it is optional for the caller, so the web page and older apps are not turned away.
- **Why:** owner, 27 November 2026: a failed save should be pinned to one point without reading server logs, and a
  save sent twice over a poor connection must not be carried out twice. A person must never decide something that
  changed while their screen was open.
- **Not in it:** ERPNext's own `apply_workflow` (other approvals) takes neither yet; that comes with the server's
  list of waiting approvals.
- **Where:** `erpnext_drive_integrations/custom_hr/request_log.py`, `service.py` (`check_revision`, `refusal`),
  `api.py`, `API.md`, `tests/test_request_ids.py`.

### Team tasks are built inside ERPNext; Vikunja and Gameplan considered and set aside for now (P121)

- **Decision (owner, 28 November 2026):** the tool that picks up work (recurring jobs, tax filings, preventive
  maintenance, renewals, alerts from the other tools), gives each task a person and follows it until it is done is
  **a module of our own add-on inside ERPNext**, with one board on the Desk and a Tasks screen in the phone app.
  No separate task application is installed. **Vikunja** and **Frappe Gameplan** were considered and are on record
  as the alternatives; the choice is "for now" and can be looked at again.
- **Why:**
  - Our Frappe version (16.60.2) already has the parts that hand out and repeat work: Assignment Rules (in turn, to
    the person with the fewest open, by a field, by weight), Auto Repeat, asset maintenance schedules, to-dos per
    person, and date-triggered automation. What is missing is small and specific: a view of a department's pending
    work per person, escalation, proof of completion and one place for renewals and filings.
  - The work is caused by ERPNext records, so the task lives next to its cause: no second server, no two-way sync,
    no second set of users and roles, no new security exposure, and the sign-in, backups, monitoring and test site
    are the ones that exist.
  - It must be seen where people already look (owner): beside the notifications on the Desk and in the phone app,
    which can hold only our own screens.
  - The cost: we build and maintain the board, the escalation and the phone screens ourselves.
- **The owner's tests for a tool:** open source; commercial use allowed; works with single sign-on; actively
  maintained; built on a current language, framework and database.
- **Candidates checked (28 November 2026; each project's GitHub repository, licence file, releases and GitHub
  Security Advisories of the last 12 months; the vendors' own edition and pricing pages for sign-in):**

  | Candidate | Licence | Sign-in with our service in the free edition | Latest release | Advisories, 12 months | Result |
  |---|---|---|---|---|---|
  | [Vikunja](https://github.com/go-vikunja/vikunja) | AGPL-3.0 | yes (OpenID Connect, teams from the sign-in service) | v2.8.0, 5 Nov 2026 | 131 (4 critical, 31 high) | the alternative on record: Go and PostgreSQL, light; but one main developer and many fixes to follow |
  | [Frappe Gameplan](https://github.com/frappe/gameplan) | AGPL-3.0 | yes (a Frappe app, the ERP's own sign-in) | v0.1.38, 25 Nov 2026 | 1 (low) | on record: young, mostly one developer, built around discussions more than assigned work |
  | [Leantime](https://github.com/Leantime/leantime) | AGPL-3.0 | yes | v3.17.0, 23 Nov 2026 | 18 (4 high) | passes the tests; made for client projects, PHP; not chosen |
  | [Plane](https://github.com/makeplane/plane) | AGPL-3.0 | no (paid edition only) | v1.5.1, 25 Nov 2026 | 106 (6 critical, 44 high) | out: sign-in |
  | [OpenProject](https://github.com/opf/openproject) | GPL-3.0 | no (Enterprise add-on) | v17.8.3, 19 Nov 2026 | 108 (16 critical, 12 high) | out: sign-in |
  | [Planka](https://github.com/plankanban/planka) | PLANKA Community License ("fair-code", not open source) | no (moved to the paid edition) | v2.3.1, 5 Nov 2026 | 3 (1 high) | out: licence and sign-in |
  | [Kanboard](https://github.com/kanboard/kanboard) | MIT | by plugin | v1.2.58, 21 Nov 2026 | 9 (1 critical, 3 high) | out: its README says it is in maintenance mode |
  | [WeKan](https://github.com/wekan/wekan) | MIT | yes | v13.36, 27 Nov 2026 | 106 (11 critical, 35 high) | out: security history, older stack |
  | Focalboard, Huly, Taiga | | | no release since June 2024 (Focalboard), July 2026 (Huly); Taiga publishes none on GitHub | | out: upkeep stalled or slowing |

  Sign-in sources: [Plane editions](https://developers.plane.so/self-hosting/editions-and-versions),
  [OpenProject OpenID providers](https://www.openproject.org/docs/system-admin-guide/authentication/openid-providers/),
  [Planka issue 1754](https://github.com/plankanban/planka/issues/1754),
  [Vikunja OpenID](https://vikunja.io/docs/openid). Not checked: any candidate installed and tried; the advisories
  open at each latest version one by one (none is adopted, so none is shipped).
- **What it relies on in Frappe and ERPNext** is entered in the register of our changes
  (`docs/upstream-customizations.md`) in the pull requests that build it, with "re-check" at an upgrade.
- **Where:** P121 (scope, the board's three dimensions and levels, build order, the questions still open);
  `docs/open-source.json` (Vikunja and Frappe Gameplan, status `evaluating`, set aside).
- **Where (SOP, guide):** `docs/sop/team-tasks.md`, `docs/guides/team-tasks-and-inbox.md` (P162).

### One header row in every office editor; new sheet views recognised by being new (P117)

- **Decision (owner, 28 November 2026):** Text documents and presentations get the
  header that spreadsheets have: the editor's logo at the far right, the file name
  to its left, the tabs first in line for the space on narrow screens. The
  "Editing" mode button of text documents is hidden.
- **Why it was missing:** The layout addressed the tabs row as `section.box-tabs`.
  That is its markup in spreadsheets and presentations; in text documents (and the
  PDF and diagram editors) it is a `div` with the same class, so none of the rules
  applied there. The rules now name the class only.
- **Private sheet views:** The keeper recognised the view it had just created by
  the name "Temporary View N". The editor now names a new view "ViewN", so nothing
  was renamed and each attempt left another view (seven in one new file on the test
  site). The keeper now takes the active view whose name was not in the list before
  it asked for one; no name is assumed.
- **Consequence:** With the "Editing" button hidden, the Viewing and Reviewing modes
  cannot be chosen from the header; Track changes stays on the Collaboration tab.
  Views already left behind as "ViewN" stay in their files; they are not removed
  automatically, because a person may have made a view with such a name.
- **Where:** `integrations/onlyoffice/editor-wopi.ejs`,
  `tests/test_onlyoffice_editor.py`, `tests/test_onlyoffice_private_views.py`,
  `integrations/onlyoffice/README.md`, register entry OFFICE-1. AI-assisted by
  Claude Code.
- **Where (SOP, guide):** `docs/guides/office-editor.md`; no manual step: a screen behaviour of the editor (P162).

### The repository carries the application's internal name (P113)

- **Decision (owner, 28 November 2026):** The public repository is renamed from
  `ERPNext_Owncloud_Stalwart_Integrations` to `erpnext_drive_integrations`, the
  name under which the ERP installs the application, so one name is used
  everywhere: on GitHub, in the ERP's list of installed applications and in the
  About popup of the Desk.
- **Why:** The other way round (renaming the installed application to the
  repository's name) would need a migration on every site and would touch nearly
  every file and address; renaming the repository touches no running code.
- **Consequence:** GitHub redirects the old address, so existing links, clones
  and posts on other projects keep working; the redirect ends only if a
  repository is ever created under the old name, so none will be. Working copies
  on our computers and servers use the new address. Earlier entries in this log
  and dated records keep the old name. The display title of the application
  (`app_title`) and the version shown in About follow with the Desk's top bar
  (P111).
- **Where:** GitHub repository settings; this entry. AI-assisted by Claude Code.

*Where:* `docs/guides/operations-work-list-and-records.md` (no manual step: a one-time rename; working copies use the new address)

### A person is named by the user in approvals and delegation (P110)

- **Decision (owner, 28 November 2026):** The user (the sign-in ID) is the one
  identifier for a person who acts on an approval: the sender of an item, the
  person who decides it, and each person in the list of who may receive a
  delegation. The Employee ID stays the name of the person whose attendance or
  leave it is. Lists of waiting items and the delegation calls, when they are
  built, give the sender and the possible receivers as users.
- **Why:** The phone app keeps "never delegate to the sender" by comparing the
  sender with the receivers, so both must use the same identifier (asked by the
  app's developer on #114). ERPNext records who sent and who approved by user,
  and the attendance calls already name the sender by user (`captured_by`).
- **Consequence:** Nothing changes in the code today. The list of waiting items
  in the notification service (P108) carries no sender yet; it comes with the
  detailed list and with delegation (P110).
- **Where:** no manual step: the identifier rule lives in the calls; guide `docs/guides/roles-and-access.md`. Also: `erpnext_drive_integrations/custom_hr/API.md` ("Who a person is, in
  these calls"), work item P110. AI-assisted by Claude Code.

### A chat screen for browsers: Element Web, under its own name, from the Desk menu (P73)

- **Decision (owner, 28 November 2026):** chat gets a screen for browsers now, with a "Chat" entry in the Desk's
  menu. The phone app's chat continues separately. The screen is Element Web, unchanged, with our configuration.
  - It has a host name of its own (`chat-web`), not the chat server's, as its makers advise: uploaded files are
    served from the server's name.
  - It names only our server and switches off what would call an outside service.
  - The menu entry opens it in its own tab. The sign-in pages refuse to be shown inside another page, so it is
    not put into the Desk's frame. Signing out of the Desk does not sign out of it yet.
- **Adoption check (28 November 2026; GitHub repository and its Security Advisories):** element-hq/element-web,
  AGPL-3.0 (also offered under GPL-3.0 and a commercial licence). A release about every two weeks (v1.12.36 on
  24 November 2026). 5 advisories in the last 12 months (1 high, of 16 October 2026), each published with its fixed
  version; the newest fix is in 1.12.32, so none is open at 1.12.36. Verdict: adopt, pinned by version and digest,
  in the daily upstream watch (exposure: public).
- **Alternatives on record:** Cinny and FluffyChat (other Matrix web clients; not checked in detail); no browser
  screen at all (chat only in the phone app).
- **Where:** `integrations/chat/element-config.json`, `deployment/stacks/chat.compose.json`,
  `tools/prepare_ingress.py`, `erpnext_drive_integrations/www/place_holder.*`; register entry CHAT-7.
- **Where (SOP, guide):** `docs/guides/chat.md`; no manual step: set once at set-up (`cloud_chat_web_url`, guide part 2) (P162).

### The phone app is named "UNformat ERP" (P85, P50)

- **Decision:** the phone app's name is **UNformat ERP**, replacing "ERP Mobile". It is the default brand's app name
  (`branding/unformat/brand.json`, `mobile_app.name`), with the app ID `in.unformat.erp`, which test builds use
  from now on as well. A deployment that ships the app as its own product replaces both through its brand settings.
- **Why:** owner, 28 November 2026. The earlier rule (22 November) was one universal, neutral app name; since P85 our
  own brand is the public default and is replaceable, so the app carries the brand's name like the rest.
- **Not changed:** earlier entries of this log and of the work list keep "ERP Mobile", the name in use when they
  were written. The Expo app's tests keep their sample name: that app is being replaced by the native one, and
  three open pull requests touch those files. The native app's own texts are changed in its pull request (#114).
- **Where:** `branding/unformat/brand.json`, `docs/sop/` (five procedures), `mobile/BUILD-GUIDE.md`,
  `mobile/README.md`, `deployment/test-runtime.example.json`, `tests/test_test_oauth_clients.py`.

### Chat alerts: the gateway runs inside the chat stack, optional and private (P73)

- **Decision:**
  - The alert gateway (Sygnal v0.17.0) is a service of the chat stack. It starts only where an operator has
    placed Google's service-account key and asked for the `alerts` profile.
  - It has no port on the host and no public route. Synapse reaches it inside the stack's own network, which has
    a fixed range that Synapse is told it may call.
  - It is the only service on a second network of the stack, `outbound`, its way to Google. It is not on the
    workspace network, so a test site's block on outbound connections from that network stays whole.
  - The key lives in a root-only folder on the host. The one-time `configure` service copies it into the
    gateway's own volume and writes the gateway's configuration for one app ID.
  - The app asks for alerts that carry only the event's ID.
- **Why:**
  - Owner, 27 and 28 November 2026: alerts carry no content, and the Firebase project `unformat-erp` with the app
    `in.unformat.erp` exists.
  - A public gateway address would let anyone who learned a phone's address send it alerts; an address inside the
    stack cannot be reached from outside.
  - Without the key nothing is written and nothing starts, so a site without phone alerts is unaffected.
- **Where:** `integrations/chat/configure.py`, `deployment/stacks/chat.compose.json`, register CHAT-5, the chat README.
- **Where (SOP, guide):** `docs/sop/phone-alert-key.md`, `docs/guides/chat.md` (P162).

## 2026-11-27

### Moving the existing mailboxes from the old provider: mail only, as personal mailboxes (P19, recorded for P162)

- **Decision (owner, 27 November 2026):**
  - the move covers **mail only**; contacts and calendars stay out of scope;
  - the three existing mailboxes move as **personal mailboxes**, one of them even though it has not been used for
    over a year;
  - the domain's DNS stays with its current provider for the move; the registrar transfer is a later, separate step,
    done before any cancellation of the old service;
  - the move is **paused** until the app's sign-up and enrolment are ready, so people can be enrolled and use mail
    straight away.
- **Why:** the old provider holds about 11 GB of mail that must not be lost; keeping its DNS during the move keeps the
  way back open.
- **Note:** on 26 November 2026 the owner said mailboxes are shared in the present setup. Both kinds now exist:
  shared mailboxes for roles and offices, and these personal ones. The question of how the leaver steps treat a
  personal mailbox is in P162's list for the owner.
- Recorded on 1 December 2026 from the work item (P19), where it was taken but not logged.
- **Where (SOP, guide):** `docs/sop/mail-domain-cutover.md`, `docs/sop/mailboxes-and-membership.md`,
  `docs/guides/mail.md` (P162).

### Chat rooms follow the sites, and the business system stores nothing about them (P73)

- **Decision:**
  - The bot keeps three kinds of room: one per enabled Field Site (every enabled member), one per supervisor's
    team at a site (the supervisor, the engineer assigned to them, the site's approvers), and a read-only Notices
    room per person.
  - A room is found by a fixed address made from the site's record name (and the supervisor's chat name), and its
    members are read from the chat server at every run. There is no room table in ERPNext.
  - Rooms are brought in step after every saved change of a Field Site or of a person's chat name, and once an
    hour for everything.
  - A person takes part only with a chat name on their User record; people without one are counted and left out.
    The chat name cannot be changed once set.
  - A failure of the chat server never stops a save; it is logged and tried again.
- **Why:** owner, 27 November 2026: rooms are made by the server side, people join and leave with their site
  assignment, and ERPNext is not to hold what another system already holds (modules stay separate and
  replaceable). A team is the supervisor's team because attendance is organised that way. Reading members from
  the chat server each time makes every run a repair, so a missed run or a manual change heals itself.
- **Where:** `erpnext_drive_integrations/chat_rooms/` (`rules.py`, `matrix.py`, `sync.py`, `hooks.py`),
  `tests/test_chat_rooms.py`, `integrations/chat/configure.py` (the bot also owns `#notices-…` addresses).
- **Replaced in part on 29 November 2026** by "No personal Notices room in chat; notices are in the Inbox": the bot makes no read-only Notices room per person. The site and team rooms stand.
- **Where (SOP, guide):** `docs/sop/chat-spaces-and-rooms.md`, `docs/guides/chat.md` (P162).

### Chat: the business system acts through a bot that invites; nothing holds an admin token (P73)

- **Decision:** the business system has one chat identity, the bot `@erp`, with its own token. It creates the site
  and team rooms and each person's read-only Notices room, invites people, posts, and removes people whose
  assignment ended. Synapse accepts invitations from this server automatically, so people are in their rooms
  without a tap. There is no admin client and no admin user for this.
- **Why:** tried on the test site on 27 November 2026: the authentication service gives a client its own admin
  scope but not Synapse's, which needs an admin person's token. Inviting needs no such right, and one credential
  less with full power over every room is safer. With no federation, only people on this server can invite, so
  automatic acceptance cannot be used from outside. Synapse's own "server notices" need the admin interface too,
  so the Notices room is an ordinary room in which only the bot may write.
- **Where:** `integrations/chat/configure.py` (`bridge`, `auto_accept_invites`), register CHAT-4, the chat README.
- **Where (SOP, guide):** `docs/sop/chat-spaces-and-rooms.md`, `docs/guides/chat.md` (P162).

### The chat stack: two settings files written by a one-time service; the server name is `chat.<domain>` (P73)

- **Decision:**
  - The server name is `chat.<domain>`, so addresses are `@name:chat.<domain>`. It can never be changed, so
    production starts on the domain people keep.
  - The stack is Synapse, the Matrix Authentication Service and one PostgreSQL each. A `configure` service runs
    once before them, in the Synapse image, and writes both configuration files from the stack's settings; it makes
    the authentication service's signing key the first time and keeps it afterwards.
  - Fixed in that script: sign-in only through the sign-in service, no federation at first, rooms not encrypted by
    default, and people cannot change the name or mail address the sign-in service gives.
  - The stack is opt-in (`chat` in the profile's `projects`) and needs two host names, `chat` and `chat-auth`.
- **Why:**
  - Owner, 27 November 2026: `chat.<domain>` over the bare domain, which would tie chat to the website serving two
    files for ever. The chat server stands on its own address, separate and replaceable.
  - Neither service reads secrets from environment variables, and the authentication service's image has no shell.
    The renderer only fills values into stack files, so a service that turns its environment into the two files
    keeps every secret where the other stacks keep theirs, with no new mechanism in the renderer.
  - The configuration is written as JSON, which both services read as YAML, so the script needs no YAML library
    and is tested offline.
- **Where:** `deployment/stacks/chat.compose.json`, `integrations/chat/configure.py`, `tools/prepare_ingress.py`
  (test routes), `tools/prepare_runtime.py` (the two host names), `tests/test_chat_stack.py`, register CHAT-1 to -3.
- **Where (SOP, guide):** `docs/guides/chat.md`; no manual step: set once at set-up (guide part 2); the server name can never change (P162).

### Raven leaves ERPNext; Matrix chat and a light mail client in the phone app, all now (P108, P73, P109)

- **3 December 2026:** WhatsApp is replaced by a company Telegram bot (P178; entry of that date).

- **Decision (owner, 27 November 2026), all started now and in parallel:**
  1. **Raven is removed from ERPNext.** System messages to people go through one notification service in our add-on,
     which picks the channel for each person and message: in the app, mail, or WhatsApp. SMS is used only where those
     don't reach. Outside the company: mail, forms (the Respond app and ERPNext web forms) and WhatsApp.
  2. **Matrix is the internal chat, built into the phone app.** The server is Synapse, with the Matrix Authentication
     Service signing in through authentik. The app uses Matrix's Rust SDK through its Kotlin bindings. Company rooms
     are unencrypted so the company can keep and search them.
  3. **A light JMAP mail client in the phone app**, read and reply first. It borrows the mail-server code of Ltt.rs
     (Apache-2.0); the screens are our own.
  4. **The app's sign-in** (Phase 1) is built so one passkey sign-in gives every token: ERPNext's, and the sign-in
     service's for mail and Matrix.

  This replaces three earlier decisions: "Chat, Mail and Drive stay separate apps" (22 November) for chat and mail;
  "incidents go to Raven threads"; and "Raven inside the company" (P22).
- **Why:**
  - The app holds each person's key in the phone's secure hardware, and Android cannot share it with another app. So
    chat and mail must be inside our app, whichever server they use.
  - Matrix over Raven: an open standard, independent of ERPNext's uptime, able to connect separate companies later,
    with a maintained Android library and calls. The costs are a new server (with monitoring, backups and a test
    copy), an ERPNext bot for document messages, and about three months of work.
  - Synapse because the Matrix Authentication Service supports only Synapse today. The lighter Tuwunel and
    continuwuity are on record as alternatives.
  - Production is not in real use, so no live chats need moving.
  - The owner chose parallel work over the agent's suggestion to build the app parts after attendance and approvals.
- **Kept:** the phone sign-in check (`portal/mobile.py`). It was written for Raven's app but signs in every phone app
  now, so its settings are renamed, not removed.
- **Adoption check (27 November 2026; GitHub and Codeberg repositories and GitHub Security Advisories):**
  - **Synapse** (element-hq/synapse): AGPL-3.0, a release every one to two weeks (v1.166.0 on 24 November 2026).
    13 advisories in the last 12 months (7 high), published in two batches with the fixed versions (1.152.1 and
    1.157.2); none open at 1.166.0. Verdict: adopt, pinned by version and digest, in the daily upstream watch.
  - **Matrix Authentication Service** (element-hq/matrix-authentication-service): AGPL-3.0, v1.30.0 on 24 November
    2026, no advisories in the last 12 months. Verdict: adopt.
  - **matrix-rust-sdk** (matrix-org/matrix-rust-sdk): Apache-2.0, v0.20.0 on 25 November 2026. 4 advisories in the
    last 12 months (1 high), all fixed by 0.19.0. Verdict: adopt at 0.20.0 or later.
  - **Sygnal**, the push gateway: the matrix-org repository is archived; it continues at element-hq/sygnal
    (AGPL-3.0, v0.17.0 of 5 November 2025, commits in November 2026, no advisories). Verdict: adopt from element-hq
    when the app's chat alerts are built.
  - **Ltt.rs** and its JMAP library (codeberg.org/iNPUTmice): Apache-2.0. Little upkeep: the library's last commit
    was April 2025, the app's last code change October 2025. Verdict: borrow the JMAP library code with caution and
    maintain our copy ourselves; do not depend on upstream fixes.
  - All stay `evaluating` in the open-source list until each is deployed or copied.
  - **Room on the test VM:** 8 GB memory with about 3.5 GB available, 3 CPUs, 120 GB disk free: enough for Synapse,
    its database and the authentication service on test. Production's room is checked before promotion.
- **Where:** P108, P73, P109, P50, P04.
- **Where (SOP, guide):** `docs/sop/chat-spaces-and-rooms.md`, `docs/guides/chat.md`, `docs/guides/notifications-and-phone-alerts.md`, `docs/guides/mail.md` (P162).

### Removing Raven: the phone sign-in keeps working under a neutral name; uninstall before the new image (P108)

- **Decision:** Raven leaves the ERP build (the app list, the version lock, the daily watch), the portal's app
  frames, onboarding's app rules, the phone menu and the proxy (its discovery route and its preflight route). The
  phone sign-in check stays: its switch is now `cloud_native_mobile_enabled`, the old name
  `cloud_raven_mobile_enabled` is still read when the new one is absent, and the single-client setting
  `cloud_raven_mobile_client` approves nothing any more. The proxy file is `cloud-native-clients.yaml`
  (routers `cloud-native-token` and `cloud-native-bearer`, middleware `cloud-native-auth`).
- **Order on each site (it matters):** (1) with the **old** image still running, `bench --site <site> uninstall-app
  raven` after a database backup (this deletes Raven's messages and channels); (2) deploy the new image, built on a
  core without Raven; (3) set `cloud_native_mobile_enabled` in the site config and remove the two old keys;
  (4) install the renamed proxy file and remove the two old ones. An image without Raven's code on a site that
  still lists Raven as installed does not start.
- **Why:** owner, 27 November 2026 (see the decision on Matrix and the notification service). The sign-in check
  was written for Raven's phone app but signs in every phone app; reading the old switch name keeps a site working
  between the image and the config change.
- **Where:** no manual step: for users; the uninstall is a release step in the promotion plan (P108); guide `docs/guides/sign-in.md`. Also: `portal/mobile.py` (`enabled`, `clients`), `deployment/config/proxy/cloud-native-clients.yaml`,
  `tools/prepare_ingress.py`, `deployment/upstream-lock.json`, `deployment/stacks/erp.compose.json`,
  `tools/initialize_erp.py`, `portal/sso.py`, `public/session.js`, `www/place_holder.html`, `onboarding/access.py`,
  `tests/portal/test_mobile.py`, `tests/test_portal_deep_link.py`, the register (Raven section removed).
- **Where (SOP, guide):** `docs/sop/production-release.md`, `docs/guides/chat.md`; no manual step: a one-time release step (P162).

### Native app Phase 1 and sign-up: lock, offline window, photo cache, user name, verification codes, video (P50, P74, P82, P04, P106)

- **Decision:**
  - The app asks for the fingerprint again after **3 minutes** away (another app opened or the screen off).
  - Without a connection it still opens for **12 hours**, then it needs a connection.
  - **Photos offline:** the app keeps previews and the photos a person has opened, of their own sites only, in its
    encrypted store: at most 200 MB and 7 days. They are wiped at sign-out, when the key is lost, and for a site the
    person no longer belongs to.
  - **Sign-up:** full name (first name required, surname optional). The **user name is the full mail address**. The
    mail address is verified with a **6-digit code from our own mail server**, the mobile number with a **6-digit
    code over WhatsApp** (replaced 3 December 2026, P178; the new check is open). Each code expires after 10 minutes, allows 5 tries, and a new one can be asked after 60
    seconds.
  - **Incident videos:** clips of up to 60 seconds, compressed on the phone at 720p, **HEVC where the phone records
    it, otherwise H.264**.
- **Why:** owner, 27 November 2026.
  - 12 hours covers one site shift. Offline attendance must work for a whole shift without signal, and a switched-off
    person is refused at the next connection.
  - The mail address is already ERPNext's user ID, so one identity runs through every app.
  - Six digits suit a phone's number pad. The expiry and the try limit, not the alphabet, protect the code.
  - Our mail server sends codes for free, while Firebase only sends sign-in links by mail and charges for SMS.
    WhatsApp replaces SMS later as well.
  - HEVC is about 40% smaller than H.264. H.264 remains as the fallback, and a browser without HEVC offers the clip
    as a download.
- **Where:** SOP `docs/sop/onboarding-identity-and-biometrics.md`, `docs/sop/how-we-use-the-system.md`; guide `docs/guides/sign-in.md`. Also: the native app (`mobile-native`, PR #114) for the lock, offline window and cache; P82 sign-up; P04
  (WhatsApp); P106 (video upload, to build).

### Face enrolment: also the worker's own supervisor or engineer; the agreement in English, other languages on choice (P95)

- **Decision:** besides HR, a Field Attendance Manager and the project manager of the worker's site, the worker's own
  supervisor (the responsible supervisor on their Field Worker Assignment) and the engineer assigned to that
  supervisor at that site may enrol a face and record a withdrawal. Another team's supervisor or engineer is refused.
  The face attendance agreement opens in English; the worker may choose to read a translation in the language of
  their choice, and the language they read is recorded with their consent (as before, every acceptance records the
  agreement version and language). If a translation and the English differ, the English version governs, and the
  agreement tells the worker so. By ticking "I agree" the worker also confirms that the person enrolling them
  explained the terms in a language they understand; the consent record names that person and the language.
- **Why:** owner, 27 November 2026, answering the native app's request on PR #114. Supervisors and engineers are the
  ones at the site with the team, so enrolment does not wait for HR or the project manager to visit. Limiting it to
  the worker's own team keeps it to people who know the worker; the consent record names who recorded it, and the
  project manager looks over new enrolments (SOP). English as the default with a free choice of translation keeps one
  reference text and still lets every worker read it in a language they understand.
- **Where:** `custom_hr/face_service.py` (`may_enrol`, `require_enroller`), `tests/test_custom_hr_face_enrolers.py`,
  `custom_hr/face_queue_integration_tests.py` (part 6), the module README, `docs/sop/field-face-enrolment-and-consent.md`,
  `docs/sop/face-attendance-agreement.md` (draft 2), `docs/sop/README.md`.

### Face attendance has an off switch, and it is off unless the site turns it on (P95)

- **Decision:** every face function that takes in or uses a face (enrolment, identification, the capture queue's
  intake, its lists and its decisions) refuses unless the site config has `custom_hr_face` -> `enabled: true`. The
  check is the first line, so nothing is read or stored while off. Withdrawing consent, deleting face data when an
  employee leaves or is deleted, and the daily removal of rejected photographs never depend on it.
- **Why:** owner, 27 November 2026. The ERP ships as one image, so a release of main for other merged changes (P93,
  #77) also ships P95. Without face settings, matching and enrolment already refused, but the capture queue still took
  in photographs for manual review: a working face-photo intake on production before the legal opinion. An
  explicit switch, off by default, lets the code be released while nothing can use it.
- **Where:** `custom_hr/face_service.py` (`enabled`, `require_enabled`), `custom_hr/face_queue.py`,
  `custom_hr/face_queue_integration_tests.py`, `tests/test_custom_hr_face_switch.py`, the module README.

### The boot check's alert mail may connect to the mail server's private address (P57)

- **Decision:** the alert sender's settings take an optional `address` (an IP address). The boot check then connects
  there instead of to `smtp_host`, and still verifies the server certificate for `smtp_host`; certificate checks are
  never switched off. Without `address` nothing changes.
- **Why:** owner, 27 November 2026. On the production server the mail server's public name resolves to the public
  address, where the submission port is closed; it answers only on the server's tailnet address, whose certificate
  carries the public name. The options were a line in the server's hosts file (a hand patch outside the
  repository that also changes the name for everything else on the server) or this setting; the owner chose the
  setting. The onboarding form mail already uses the same pattern (`address` in `test_form_smtp`).
- **Where:** `tools/host_check.py` (`verified_smtp`), `tools/render_host_checks.py`,
  `deployment/host-checks.example.json`, `docs/production-moves.md`, `tests/test_host_checks.py`.
- **Where (SOP, guide):** `docs/sop/mail-sender-accounts.md`, `docs/sop/host-checks-install.md`, `docs/guides/admin-alerts.md`, `docs/guides/mail.md` (P162).

*Where:* `docs/sop/host-checks-install.md`, `docs/guides/operations-monitoring-and-alerts.md`

## 2026-11-26

### Unformat is the default brand, public and replaceable (P85)

- **Decision:** our own brand, Unformat (the "UN / format" logo, favicons, name and colours), is published in
  `branding/unformat/` and is the default look: the ERP's logo and favicons and the front page's title and name.
  A deployment replaces it through its private profile (`company_logo`, `company_favicon_dir`, `website_title`,
  `website_name`), as before. The copyright notice reads "Copyright © 2026 unformat.in"; the name and logo are
  trademarks of unformat.in, free to use to run, test and show the software, replaced by anyone shipping it as
  their own product. The mobile app's name, app ID and icons follow in a later step with the app's maintainers.
- **Why:** the owner aims to keep about 95% of the work public; our brand is part of it, and users always keep the
  choice of replacing it. Clients' brands stay private (P84). Deployments that supply their own branding, such as
  production and the test site, see no change.
- **Where:** `branding/`, `erpnext_drive_integrations/public/company-*`, `tools/prepare_runtime.py`, `README.md`,
  `LICENSES.md`, `tests/test_branding.py`.

*Where:* `docs/sop/replace-branding.md`, `docs/guides/operations-branding-and-client-identity.md`

### After a reboot every container that ran before must run again; the admin is mailed (P57)

- **Decision:** the boot check compares the running containers with the list the five-minute watch saved before
  the reboot. A container with restart policy `always` or `unless-stopped` that is not running a minute after
  Docker started is started once; anything still down fails the check. When the check repaired or failed
  something it mails the admin through a dedicated alert sender, independent of Prometheus. The monitoring stack
  uses `restart: always`; exporter-only hosts remove the central containers instead of keeping them stopped.
- **Why:** owner, 26 November 2026. After a production reboot Prometheus stayed down for 26 minutes (exit 0,
  `unless-stopped`) and nobody knew, because no alert leaves a server yet. A reboot of the test VM did not
  reproduce it: a fast-stopping copy of Prometheus with the same policy came back. So the exact cause is still
  open, and the fix does not depend on it. Starting a missing container once is the same pattern the check
  already uses for the editor bridge; the cost is that a container stopped on purpose in the few minutes before a
  reboot is started again (the list is at most five minutes old, and the start is reported).
- **Where:** `tools/host_check.py`, `tools/render_host_checks.py`, `deployment/host-checks.example.json`,
  `integrations/monitoring/observability/compose.yml` and README, `docs/production-moves.md`,
  `tests/test_host_checks.py`.
- **Where (SOP, guide):** `docs/sop/planned-reboot.md`, `docs/sop/admin-alerts-and-daily-checks.md`, `docs/guides/admin-alerts.md` (P162).

*Where:* `docs/sop/planned-reboot.md`, `docs/sop/admin-alerts-and-daily-checks.md`, `docs/guides/operations-build-and-deploy.md`, `docs/guides/operations-monitoring-and-alerts.md`

### The ERP web server clears two forwarded headers now; trusted forwarding waits for the frappe_docker bump (P98)

- **Decision:** our ERP web server template clears `X-Forwarded-SSL` and `X-Forwarded-Protocol` before requests go
  to the backend and to realtime, as upstream does. Upstream's switch for trusting `X-Forwarded-Proto`
  (`TRUST_UPSTREAM_FORWARDED_PROTO`) is taken at the next frappe_docker bump, set to "on"; until then our existing
  map, which behaves like "on", stays.
- **Why:** a browser's copy of those two headers reached Gunicorn, which trusts the frontend and reads them, so the
  backend could see two protocol indications. The switch needs upstream's newer nginx entrypoint: with our pinned
  image the variable would stay unfilled and every request would look like plain http, which can break sign-in
  redirects. Our current behaviour is safe because the public proxy replaces forwarded headers from outside, the
  frontend is published only on the server's loopback address, and Gunicorn trusts only the frontend (owner,
  26 November 2026: the recommended options).
- **Where:** `deployment/erp/frappe.conf.template`, register entry BUILD-2, `tests/test_realtime_origin.py`.

*Where:* `docs/sop/upgrade-checklist.md`, `docs/guides/operations-build-and-deploy.md` (no manual step today; the switch is taken at the frappe_docker bump through register entry BUILD-2)

### The drift check compares mounted runtime files, and runs its own code from main (P99)

- **Decision:** the drift check also compares every read-only runtime file the containers mount from the
  repository. A mount counts as equal to main when its bytes equal main's file, or when it matches the record
  written at deployment and its source has not changed on main since; it is behind when its source changed, and
  changed by hand when it differs from its record (both drift); with no record it is listed as not compared,
  without failing the run. Records are written by every full render and by a `record` command after a one-file
  promotion. The nightly run first moves its own checkout to `main`.
- **Why:** after P97 the ERP web server template on production equalled main, yet the check reported it as behind
  because it reads only the image tag; a file changed by hand on a server was never noticed at all. The check's
  own code on production was still from 24 November, so improvements to it never ran. Existing production files
  have no record and are listed as not compared until their next release (owner, 26 November 2026: the
  recommended options).
- **Where:** `tools/drift_check.py`, `tools/runtime_mounts.py` (shared with `tools/prepare_runtime.py`),
  `deployment/drift-check.service.example`, `deployment/README.md`, `docs/sop/production-release.md`,
  `tests/test_drift_mounts.py`.

*Where:* `docs/sop/production-release.md`, `docs/guides/operations-release-and-promotion.md`

### The Android app is rebuilt natively; Phase 0 lays the foundation (P50)

- **Decision:** the Android app is rebuilt in Kotlin with Jetpack Compose in `mobile-native/`, beside the Expo app,
  which stays the app in use until the native one does everything it does and passes the same checks; the iPhone
  app follows after Android. The rules live in a pure Kotlin module without Android, so they can be shared with an
  iPhone app later without choosing a cross-platform framework now. Built in from the first day: a data-flow
  tracker (one tracking number per action, a mark at each of eight points, a read-back comparison after every
  save), building blocks that cannot show an action word without an action, no backup or screenshot of app data,
  one command that runs every check, and a pinned checksum for every library.
- **Why:** developer's decision with the owner's agreement, 26 November 2026 (confirmed by the owner on 27 November), after the P82 trial showed the
  sign-in key, the fingerprint lock and the computer sign-in must be native code anyway. Testing the Expo app
  showed taps that led nowhere and failures without a reason; the tracker and the building blocks make those two
  faults visible or impossible. Crash reports will use Google's free service (developer's choice, not added yet).
- **Dependency review:** on 26 November 2026, Kotlin 2.2.10, the Android Gradle plugin 9.2.1, Compose BOM
  2026.09.00 (UI, Material 3, adaptive navigation suite), AndroidX Activity 1.12.4 and Biometric 1.1.0
  (Apache-2.0) and JUnit 4.13.2 (EPL-1.0, tests) were checked in OSV: none open (the two Kotlin standard-library
  entries were fixed before 1.6; JUnit's was fixed in 4.13.1). detekt is not added yet: its stable release does not
  support this Kotlin version; Android lint runs with warnings as errors meanwhile. Added for the screen tests
  (tests only, not in the app): Robolectric 4.18 (MIT, active, released 13 November 2026) and Compose's UI test
  library; OSV, 26 November 2026: none open.
- **Checked in CI (owner's go after review, 27 November 2026; P100):** `gradle checkAll` runs in the `native-app`
  job of `.github/workflows/check.yml` on every push and pull request, so the app's tests, lint and checksum check
  no longer run only on the developer's computer. Gradle is downloaded at 9.9.2 and checked against its published
  SHA-256. GitHub Security Advisories for Gradle, checked 27 November 2026: one critical (GHSA-3cfg-jpcr-gfp3) and
  seven high (GHSA-7f7r-77ff-fr6f, GHSA-99wf-vhq9-wm2x, GHSA-4mf6-7pm2-6wm8, GHSA-35pj-rg5r-8rpv, GHSA-gqrr-4j89-5267,
  GHSA-pcp8-98xm-c6pr, GHSA-j5m7-59rp-24f5) affect versions before 9.9.2 (released 19 November 2026), which fixes them all; the README now asks for 9.9.2 or newer.
  The checksum list gains the Linux and Mac copies of the Android build tool aapt2 (from Google Maven; the Windows
  copy matched the existing entry), which a list made on Windows lacks.
- **Review fixes (27 November 2026):** the calling layer treats a redirect as signed out (the sign-in service in
  front sends an expired session to its login page), shows the server's refusal sentence only when it is readable
  text (no error dump, code or page; the original stays in the test-build detail), and no longer crashes when
  sign-out clears the tracker while a save waits.
- **Where:** `mobile-native/` (README), `tests/test_mobile_native.py`. AI-assisted by Claude Code.


### One build loop for every screen of the mobile app (P100)

- **Decision:** every screen of ERP Mobile goes through one loop: a tap and state list (loading, empty, offline,
  refused, error); a mock-up approved before code; tests for the rules first; screen tests in every state at phone
  and tablet size; automatic checks (build, tests, code scanner, dependency advisories, secret scan); own review
  against a checklist; a second review in a fresh session, by a different AI model for sign-in, security, payments
  and personal data; a tap-through on a real phone; a small pull request saying what was and was not tested; the
  maintainers test on the test site; the owner merges. A fault found late returns to the start with a new test.
  The project rules are added to it: a P item first, advisories and the open-source list for new packages, the
  promotion plan, SOP and register updates in the same pull request. The review by a different model is kept to
  sensitive screens only (owner, 26 November 2026); P100 is ranked in tier 1.
- **Why:** the developers' own loop (26 November 2026) was stricter than the guide: it covers every state of a
  screen, real phones and an independent review, and stops a fixed fault from returning. CI did not check the app
  at all, so the automatic checks become their own item (P100) and are run by hand until then.
- **Where:** `mobile/BUILD-GUIDE.md` sections 3 and 10; P100 in the work list.

### A project manager's own online check-in needs no approval; attendance photos served after our own check (25 November 2026)

- **Decision:** when an Approver member of a site checks in themselves at that site, online and without a clash with
  HR attendance made elsewhere, the entry becomes HR attendance at once (remark "Own check-in of the site approver:
  no approval required"). Offline check-ins and clashes still go to another approver or a Field Attendance Manager,
  and team entries the approver records still need another approver. A new read-only call `entry_photo(name)`
  returns an entry's photograph to anyone the existing `entry` call allows, and only the private file attached to
  that entry.
- **Why:** owner, 25 November 2026: a project manager should not wait for someone else to approve their own day.
  The photo problem: `/private/files` applies ERPNext's user permissions on Employee, so a project manager could not
  open another employee's attendance photograph; answering from our own site rules keeps those permissions as they
  are.
- **Where:** `custom_hr/domain.py` (`skips_approval`), `service.py` (`approve_without_review`, `self_capture`),
  `api.py` (`entry_photo`), the custom_hr README, `tests/test_custom_hr.py`. Public PR #77, tested on the test site on
  25 November 2026 at `2a9f149` (12 of 12 live checks). Decision entry added by the owner's agent at merge.

### Design decisions about use are written into the SOPs in the same change (P96)

- **Decision:** a decision that says how people will use the system goes into the SOPs when it is taken, without
  being asked for: the picture by role in `docs/sop/how-we-use-the-system.md`, the steps in the procedure concerned.
- **Why:** owner, 26 November 2026: our decisions already contain how we plan to use the app; if that stays in the
  decision log and the work list, the people who use the system never read it.
- **Where:** `docs/sop/README.md` (rule), `docs/sop/how-we-use-the-system.md`.

*Where:* `docs/sop/README.md`, `docs/sop/how-we-use-the-system.md`, `docs/guides/operations-work-list-and-records.md`

### Face capture queue: recorded in the supervisor's name, decided by another approver (P95)

- **Decision:** a team photograph sent without choosing the worker is validated once on arrival (place, time,
  photograph) and kept privately in a queue. A confident face match is recorded and submitted at once in the
  capturing supervisor's name, through the same capture rules as before, and then needs the usual approval.
  Everything else waits for the site's approvers, who pick the worker or reject with a reason. An approver cannot
  decide their own capture or record themselves, and the chosen worker must be on the capturing supervisor's team.
  The queue's copy of the photograph is deleted when the capture is recorded; a rejected capture keeps it for 30
  days (confirmed by the owner the same day).
- **Why:** owner, 26 November 2026: the supervisor only takes photographs, also without connection; the project
  manager clears what the server cannot settle. Validating on arrival keeps the one-day limit for offline captures
  meaningful even when the project manager decides later. Recording through the existing capture and submit
  functions, with an explicit actor that no request can set, keeps one set of attendance rules.
- **Where:** `custom_hr/face_queue.py`, `face_queue_rules.py`, the Field Face Capture DocType, `service.capture`
  and `service.submit_entry` (`actor`, `evidence`), `api.py`, the field team page, `tests/test_custom_hr_face_queue.py`.

### Face engine: OpenCV Zoo's YuNet and SFace in the ERP image, pinned by commit and checksum (P95)

- **Superseded on 29 November 2026:** AuraFace replaces SFace; YuNet stays (see "Face engine: AuraFace replaces
  SFace" above).
- **Decision:** the face engine uses YuNet (detection) and SFace fp32 (128 numbers per face) from OpenCV Zoo at
  commit `48b10fa`, fetched into the ERP add-on image with a SHA-256 check per file, and run by the OpenCV already
  in the image (5.0.0.93, pinned). It is switched on per site in site config. A photograph must hold exactly one
  clear face. The daily watch follows the model pin.
- **Why:** owner, 26 November 2026: build on SFace now (adoption check above: Apache-2.0 code and weights, MIT for
  YuNet, no open advisories for OpenCV 5.0.0.93 or numpy 2.5.4, OSV). The engine test on OpenCV's sample photos
  separated the same face (0.93 to 0.97 when mirrored, smaller or darker) from a different person (0.18) at the
  0.363 threshold. Detection confidence is 0.8, not the 0.9 of the samples, because 0.9 refused a smaller copy of a
  clear face; field photos will vary more.
- **Still before production:** the legal opinion and the SFace training-data question (P95); tuning on real
  photos in the trial.
- **Where:** `custom_hr/face_sface.py`, `deployment/face-models.json`, `tools/fetch_face_models.py`,
  `deployment/erp/Dockerfile.addon`, register BUILD-11, `tests/test_custom_hr_face_engine.py`.

### Recovery only after the project manager checks the phone in person; leavers' files stay; 30 days for rejected captures

- **Decision (owner, 26 November 2026):**
  - **Lost passkey or replacement phone:** the project manager verifies the person's phone in person and confirms
    the request in their own app (P82); until the app does this, they confirm it to the admin themselves. Nothing
    is re-issued on a message, mail or call.
  - **Leavers:** their personal business files stay in place and are not deleted. Mailboxes are shared in the
    present setup, so there is no personal mailbox to close or redirect; the person is removed from the shared ones.
  - **Rejected face captures** keep their photograph for 30 days, then only the record and the reason remain (P95).
- **Why:** recovery is the easiest way around a strong sign-in, so it gets the same in-person check as onboarding.
  Files a person made for the business belong to the business. Thirty days is long enough to answer a dispute
  about a rejected capture and short enough not to keep faces without a purpose.
- **Where:** SOP `docs/sop/invite-a-user.md`, `docs/sop/onboarding-identity-and-biometrics.md`, `docs/sop/leaver-offboarding.md`, `docs/sop/attendance-approval.md`; guide `docs/guides/invite-and-onboard.md`, `docs/guides/leavers.md`. Also: `docs/sop/invite-a-user.md`, `onboarding-identity-and-biometrics.md`, `leaver-offboarding.md`,
  `attendance-approval.md`; P82, P86, P95 and P96 in the P list; `custom_hr/face_queue_rules.py` (30 days).

### Trial app for passkeys held by the mobile app (P82, first step)

- **Decision:** Before anything is built into the mobile app, a small throw-away Kotlin test app answers the
  open questions of P82 on real phones: whether a computer's QR sign-in accepts a third-party passkey service's
  keys, what works on Android 9 to 13, and whether the fingerprint lock (strong biometrics only, no PIN, key
  destroyed when a fingerprint or face is added) holds on the phone brands in use. The app reads back what the
  phone really did and refuses a key that is weaker than asked. It is never shipped.
- **Why:** The whole P82 design rests on these three points and none is documented by Google or the phone
  makers; a trial costs days, a wrong assumption costs the design.
- **Dependency review:** On 26 November 2026, `androidx.credentials` 1.6.0 and `androidx.biometric` 1.1.0
  (Apache-2.0, Google, both the latest stable releases) and JUnit 4.13.2 (EPL-1.0, tests only) were checked in
  OSV: none open for the two AndroidX libraries; JUnit's GHSA-269g-pwp5-87pp is fixed since 4.13.1. Built with
  the Android Gradle plugin 9.2.1 and its built-in Kotlin. Library checksums are not pinned in the trial.
  For the own QR route (owner's go, 26 November): OkHttp 4.12.0 (Apache-2.0, Square) and Google's
  `play-services-code-scanner` 16.1.0, both checked in OSV on 26 November 2026: none open. The route's reference
  is the hybrid authenticator in microG GmsCore (Apache-2.0, active); no file was copied.
- **Where:** no manual step: a throw-away trial, never shipped; guide `docs/guides/sign-in.md`. Also: `mobile/trials/passkey-android/` (its README lists the trial-only shortcuts). AI-assisted by Claude Code.

### Correction: removing a fingerprint does not destroy an ERP Mobile key (P82)

- **Correction:** P82 said that adding **or removing** a fingerprint or face destroys the key. The P82 trial (PR #98,
  two phones) found that Android destroys it only when one is **added**; removing one leaves the key working. The
  record now says so (owner's yes, 26 November 2026). This changes nothing in the design: the onboarding check
  that only the person's own fingerprints are enrolled (P96) still covers the fingerprints that were there before.
- **Where:** SOP `docs/sop/onboarding-identity-and-biometrics.md`; guide `docs/guides/invite-and-onboard.md`.

### Sign-ins from unusual places alert the admin (P82)

- **Decision:** the sign-in server learns each person's usual IP addresses, networks and approximate locations
  (city and country from the IP address, not GPS). A sign-in from somewhere unusual, or two sign-ins too far apart
  for the time between them, alerts the admin on the Desk widget and/or by mail. It alerts and does not block at
  first. The admin can mark office and site networks as usual for everyone.
- **Why:** owner, 26 November 2026: a stolen or shared sign-in usually shows up as a new place. authentik already
  records address and location with each sign-in event, and has a free GeoIP policy and notification rules, so no
  paid feature is needed (to verify on test). Sign-in locations of employees are personal data: they go in the
  staff notice, are kept for 90 days (then only the learned usual places remain; owner), and only the sign-in admin
  sees them.
- **Where:** SOP `docs/sop/admin-alerts-and-daily-checks.md`, `docs/sop/device-and-session-review.md`; guide `docs/guides/sign-in.md`. Also: P82 in the P list (also P53, P72); not built.

### Face attendance, first part: templates encrypted on the server, readable by no role, deleted for good (P95)

- **Decision:** a worker's face is kept only as encrypted templates (site encryption key) in **Field Face
  Enrolment**, one record per worker, in a field no role can read and with no version history; photographs taken
  for enrolment are not stored. Consent is a separate **Biometric Consent** record that stays as evidence.
  Identification compares one photograph only with the workers the requesting supervisor may record on that site
  and shift, and decides alone only above a threshold with a clear margin over the next worker. Templates are
  deleted permanently on withdrawal, when a worker leaves, or when the employee record is deleted. The face model
  is a separate slot that stays off until a model passes the adoption check.
- **Why:** owner, 26 November 2026: faces of field workers live on our server, not on supervisors' phones, and the
  owner asked to build now without waiting for the lawyer's opinion. Keeping templates out of every role's view,
  out of version history and out of Deleted Documents limits who and what can ever copy them; the margin rule
  keeps look-alikes for a person to decide.
- **Where:** `erpnext_drive_integrations/custom_hr/face.py`, `face_service.py`, `face_engine.py`, the two DocTypes,
  `api.py` (`face_enrol`, `face_identify`, `face_withdraw`), `tests/test_custom_hr_face.py`, the module README.

### One list of the open-source projects we use, credited and tracked in step (P35)

- **Decision:** every open-source project we use, borrow code from or evaluate is in `docs/open-source.json` with
  its repository, licence, where we use it and how we track it. The README acknowledgements and
  `docs/open-source.md` are generated from it, and a test fails when a component the upstream watch follows, or an
  upstream named in `modules.json`, is missing from the list (or the other way round). Projects under evaluation
  are listed but not credited as used; they are credited and tracked in the pull request that adopts them.
- **Why:** owner, 26 November 2026: we rely on many open-source projects (microG is being evaluated now) and must
  credit them and follow their repositories. The README thanks had fallen behind the daily watch (the monitoring
  stack, backup tools, CoreDNS, frappe_docker, the hosts' software), because the two lists were kept apart. The
  first list also found that ownCloud Web's repository was archived on 23 November 2026 and that ocis-konnectd has
  been archived since 2020.
- **Where:** `docs/open-source.json`, `tools/open_source.py`, `tests/test_open_source.py`, `README.md`, `AGENTS.md`.

*Where:* `docs/sop/security-advisories-and-adoption.md`, `docs/guides/operations-upstream-changes-and-posts.md`

### Every upstream post is listed and checked for replies until we stop using that project (P35)

- **Decision:** our bug reports, feature requests, comments and workarounds on other projects are listed in
  `docs/upstream-posts.json` with a log of every check and follow-up. `tools/upstream_posts.py check` (read-only)
  reports replies, state changes and threads the account posted on that the list lacks; it runs at every session
  start and inside the daily upstream watch. A post stops being watched only when we no longer use the project, with
  the reason. Private reports stay in the private companion.
- **Why:** owner, 26 November 2026: a post is only useful if someone reads the answer; a maintainer replied to our
  Collabora findings two days before anyone noticed, and a Coolify bug we reported was fixed the same day. The rule
  is in the working agreements for every project.
- **Where:** `tools/upstream_posts.py`, `docs/upstream-posts.json` and `.md`, `tools/upstream_watch.py`,
  `AGENTS.md`, `tests/test_upstream_posts.py`.

*Where:* `docs/sop/upstream-posts.md`, `docs/guides/operations-upstream-changes-and-posts.md`

### Computer sign-in by QR runs through our own app on every phone, keeping the Bluetooth check (P82)

- **Decision:** ERP Mobile carries out the standard QR-and-Bluetooth computer sign-in (FIDO hybrid) itself, on
  every Android version, instead of relying on Android 14's passkey-provider service. The Bluetooth nearness check
  and the browser's origin check stay; an approval-only QR without them stays refused (25 November).
- **Why:** owner, 26 November 2026: staff with phones below Android 14 must be able to sign in on a computer too.
  The alternatives were app-only use on older phones, or counting the affected staff first. One route on every phone
  also means one way to test and support. Cost: about 4 to 6 weeks plus the review.
- **Where:** SOP `docs/sop/device-and-session-review.md`; guide `docs/guides/sign-in.md`. Also: P82 in the P list; the Android trial verifies the tunnel service, Bluetooth on our phone brands and
  attestation through this route.
- **Temporary (owner, same day):** few phones below Android 14 remain, and in about a year there will probably be
  none. The app reports each phone's Android version, the admin sees how many active phones are below 14, and when
  none are left the route is retired, after which phones use Android's own provider route. The add-on is kept
  separate and removable so that retiring it is a switch.
- **Relay (owner, same day):** our route uses the public relay the standard names, run by Google, for the trial and
  for real sign-ins until the add-on is retired; no relay of our own is built. The relay sees only encrypted data.
  Accepted: no agreement with Google, which can change or stop the service (fallback: our own relay, or app-only use
  on older phones). Before any real sign-in, the route's encryption code is reviewed by an AI agent in the role of
  a senior security analyst, not by an outside expert (owner, same day): **Codex** (OpenAI), a different model from
  the Claude agent that wrote it. Accepted: no independent human review. The review is done in a separate session
  from the code and the standard, with the standard's test cases and live checks against Chrome, well-reviewed
  libraries for the encryption, and a written report with the owner's acceptance. Codex works under the working
  agreements, with no production keys or secrets. Planned for the week of 30 November 2026; P82 stays open for it.

### Office computers are bound by company certificates, not authentik's paid stage (P82)

- **Decision:** each office computer gets a certificate from our own certificate authority (smallstep step-ca); the
  proxy requires it on the host names computers use and passes it on; a free authentik expression policy checks it
  against an allow-list the admin manages (list and remove computers). The phone app's host names stay without it.
- **Why:** owner, 26 November 2026: only free tools. authentik's client-certificate stage is Enterprise and its
  Endpoint Devices is a preview; the alternatives checked either bind only the network path (Headscale, kept as a
  later complement), rely on self-reported passkey types (Windows Hello), or need paid editions (Pomerium device
  approval, Teleport, NetBird). Certificates bind every request to a key that cannot be copied off a Windows PC.
- **Where:** SOP `docs/sop/office-computer-certificates.md`, `docs/sop/device-and-session-review.md`; guide `docs/guides/sign-in.md`. Also: P82 in the P list; to build and verify on test first.

### Unused-key grace days are set per group by the admin; leavers are removed from the Frappe HR exit (P82, P95)

- **Decision:** the admin sets how many unused days each authentik group allows before the sign-in server removes a
  key (7 when not set), including the Apple exception group. The exit procedure in Frappe HR (separation, status
  Left) triggers removal of the person's keys, devices and sessions and purges their data in the app; face templates
  are deleted with it.
- **Why:** owner, 26 November 2026: one fixed period does not suit every group; leaving must close every way in
  without depending on someone remembering each app.
- **Where:** SOP `docs/sop/device-and-session-review.md`, `docs/sop/leaver-offboarding.md`; guide `docs/guides/leavers.md`, `docs/guides/sign-in.md`. Also: P82 and P95 in the P list; SOP A14 (`docs/sop/README.md`).

### Face model: build on SFace now; the legal opinion and the training-data question are settled before production (P95)

- **Superseded on 29 November 2026:** AuraFace replaces SFace (see "Face engine: AuraFace replaces SFace" above).
- **Decision:** the face engine uses OpenCV Zoo's SFace (fp32) with the YuNet detector, run by OpenCV on the server.
  The unanswered question of which dataset trained the published SFace weights was added to the existing upstream
  issue (opencv/opencv_zoo#313). The residual risk, and the lawyer's opinion, are settled before the app is
  connected to production; development and tests go ahead.
- **Why:** owner, 26 November 2026. SFace's code and weights are Apache-2.0 (rare among face models; InsightFace's
  free models are non-commercial only), but its training data is not documented.
- **Where:** P95 in the P list; `custom_hr/face_engine.py`.

### The admin receives the alerts, and sees alerts and exceptions in a Desk widget (P72, P53)

- **Decision:** monitoring, backup and sign-in exception alerts go to the admin. The person with authentik admin
  rights also gets a Desk widget listing them, each linked to where it is handled (scope added to the parked P53).
- **Why:** owner, 26 November 2026: alerts nobody watches are no alerts; the admin is the one who acts on them.
- **Where:** P72 and P53 in the P list; SOP F5.
- **Replaced:** the widget by an Alerts entry on the Desk (26 November 2026, "One alert inbox for the admin"), and that entry on 29 November 2026 by the Inbox ("One Inbox is the home of the Desk and the phone"). The admin still receives the alerts.
- **Where (SOP, guide):** `docs/sop/admin-alerts-and-daily-checks.md`, `docs/guides/admin-alerts.md` (P162).

*Where:* `docs/sop/admin-alerts-and-daily-checks.md`, `docs/guides/operations-monitoring-and-alerts.md`

### ERP Mobile keys not used for 7 days are removed by the sign-in server (P82)

- **Decision:** the sign-in server removes a person's ERP Mobile passkey when it has not been used for 7 days; the
  person onboards again (project manager, then admin). The app reports the removal and deletes its own copy.
- **Why:** owner, 26 November 2026: a safety net for phones that are lost, left in a drawer or passed on without
  anyone reporting it. It runs on the server because the server knows each key's last use and a switched-off phone
  cannot act. Accepted cost: anyone away for more than 7 days onboards again; the period can be lengthened (14 or 30
  days) if that is too frequent.
- **Where:** SOP `docs/sop/onboarding-identity-and-biometrics.md`, `docs/sop/device-and-session-review.md`; guide `docs/guides/sign-in.md`. Also: P82 in the P list (`docs/p-list/signin.md`); the onboarding SOP (`docs/sop/`); not built yet.

### Onboarding through the project manager and the admin; strong biometrics only; 5 misses erase the key (P82)

- **Decision:** a person requests access in ERP Mobile (mail address, mobile number, a face photo for the identity
  check only, not kept). The project manager approves their identity in person, then the admin approves in
  authentik; the app creates the key in the phone's secure hardware and authentik stores only its public half.
  The key unlocks only with Android's strong (Class 3) biometrics, so weak camera face unlock is never offered and
  a phone without a strong sensor is refused. The app counts misses in a row (reset after a successful sign-in,
  tries left shown, growing waits) and erases the key after 5; the person then onboards again through both
  approvals. The person confirms at onboarding that only their own fingerprints and face are enrolled. Phones on
  Android 9 to 13 stay supported: the trial tests whether the app can run the computer QR sign-in itself there.
- **Why:** owner, 26 November 2026: identity must be checked by someone who knows the person, and the key accepts
  every fingerprint on the phone, so that is a manual check. Counting only misses in a row avoids erasing keys for
  wet or dusty fingers on site. Forcing Face ID would not close the Apple exception's gap (synced passkeys unlock
  with the other person's own Face ID), so the fix there is the Apple version of the app.
- **Where:** SOP `docs/sop/onboarding-identity-and-biometrics.md`; guide `docs/guides/invite-and-onboard.md`. Also: P82 in the P list (`docs/p-list/signin.md`); app code to follow in `mobile/`.

### Self check-in uses the biometric and the location fence, no selfie (P82; amends the 22 November decision)

- **Decision:** employees with the app check in with the fingerprint (or strong face unlock) at each check-in plus
  the site's location fence and the server's time; the selfie is dropped. Approval by the site's approvers is
  unchanged.
- **Why:** owner, 26 November 2026: the biometric already proves who is holding the phone at that moment, so a
  selfie adds face data without adding proof. The location check is our own server code and costs nothing.
- **Where:** P82 in the P list; `custom_hr` and `mobile/` when built.

### Field team attendance by face: liveness on the phone, matching on the server (P95)

- **Decision:** HR enrols field workers with one good phone (several angles, checked against their ID); the server
  keeps encrypted face templates, never the supervisor's phone. The supervisor photographs each worker without
  selecting them first; the phone checks liveness offline (MediaPipe head turn and blink, a photo and screen
  check), the server matches against that site's roster (SFace; since 29 November 2026 AuraFace against the
  project's deployed workers, with a live-face check on the server too). Uncertain matches are picked by the supervisor
  when online; offline captures are queued and the project manager clears what the server cannot match. Consent
  is a separate agreement at onboarding, with a path without a face for those who refuse. A lawyer's opinion
  under India's DPDP Act is obtained before launch; development goes ahead meanwhile with synthetic or consenting
  test data only.
- **Why:** owner, 26 November 2026: field workers often have no phone of their own, and the supervisor should only
  have to take photos. Keeping faces off the supervisor's phone limits what a lost phone exposes; matching against
  one site's roster is more accurate than against the whole company. InsightFace's free models are for
  non-commercial use only, so they are not used; the licences of the chosen tools are checked before adoption.
- **Where:** P95 in the P list (`docs/p-list/erp.md`).

### Standard operating procedures are written alongside the build (P96)

- **Decision:** every step that needs a person to act or check gets a written SOP in `docs/sop/` (by role, not by
  name; client specifics stay private), and every change that adds or alters a manual step updates its SOP in the
  same pull request. The first task is a study of the decisions, the P list and the runbooks for such steps.
- **Why:** owner, 26 November 2026: designs like P82 and P95 rely on people doing checks no code enforces (removing
  a family member's fingerprint, bulk onboarding a field team); without written procedures they are done
  differently by each person or forgotten. The rule also applies to all the owner's projects (working agreements).
- **Where:** SOP `docs/sop/README.md`; guide `docs/guides/invite-and-onboard.md`, `docs/guides/operations-work-list-and-records.md`. Also: P96 in the P list (`docs/p-list/general.md`); `docs/sop/` once the first SOP is written.

*Where:* `docs/sop/README.md`, `docs/guides/operations-work-list-and-records.md`

### Keep logs and images across releases: archive container logs, no forced image cleanup (P59)

- **Decision:** before any stack is recreated, `tools/archive_container_logs.py` saves every container's logs on the
  host (root-only, compressed, 30 days); the promotion plan lists it first. Coolify's forced nightly Docker cleanup
  is off on production (it was on; the test VM already had it off); Coolify still cleans above 80 percent disk use.
- **Why:** a recreate deletes container logs (the 20 November failed save could not be diagnosed), and the forced
  cleanup deleted the unused ERP core and prepared release images three times (each core rebuild about 20 minutes;
  a 25 November release start had to stop). Production disk use is 23 percent of 394 GB; disk space is monitored
  (P72). Switching Docker's log driver was not chosen: it restarts every container.
- **Where:** `tools/archive_container_logs.py`, `tools/promotion_plan.py`, `deployment/README.md`; Coolify server
  setting on production (live change, private record).

*Where:* `docs/sop/production-release.md`, `docs/sop/test-site-deployment.md`, `docs/guides/operations-build-and-deploy.md`

### Coolify's proxy runs a pinned Traefik image: 3.7.20 (P90)

- **Decision:** the proxy image is pinned by tag and digest in `deployment/coolify-proxy.json` and applied with
  `tools/coolify_proxy_image.py`, instead of Coolify's moving `traefik:v3.7` tag. First pin: 3.7.20.
- **Why:** the upstream watch (P62) found GHSA-3rh5-223h-cpwr (high: unauthenticated memory exhaustion in the
  Compress middleware's Brotli writer) and two medium advisories (GHSA-42x2-976f-ph52, GHSA-9657-c2gv-wjpj)
  affecting 3.7.19 on a public component; 3.7.20 fixes all three, is a patch release without breaking changes,
  and has no open advisory (GitHub advisories and OSV checked 26 November 2026). A moving tag made the running
  version depend on the last pull. The 3.7 line reached end of life on 23 November; moving to 3.8 (released the
  same day) is a separate step once it has a patch release.
- **Where:** `deployment/coolify-proxy.json`, `tools/coolify_proxy_image.py`, `tests/test_coolify_proxy_image.py`,
  `deployment/README.md`, `deployment/promotion-map.json`.

*Where:* `docs/sop/upgrade-checklist.md`, `docs/guides/operations-build-and-deploy.md`

### Client identity stays out of the public repository, checked by fingerprints (P84)

- **Decision:** a client's name in every form, logo, domains, mail addresses and people never appear in this
  repository. `tools/check_client_identity.py` fails a push or pull request when one appears in a file, a file
  name, the pull request title or description, or a commit message. Only fingerprints (SHA-256 of each
  identifier with a fixed prefix) are stored here; the plain list stays in the private operations repository.
  Identifiers of 6 or more characters are found inside longer names too; shorter ones only as whole words, so
  hashes in lock files cannot match by chance. The two places that named the client (a front-page test and the
  test-data rehearsal's mail audit) now use the check or read the domains from the private worker profile
  (`audit_mail_domains`). Our own Unformat branding is public (P85). The history keeps the earlier lines; the
  owner chose to clean the current files only.
- **Why:** the owner's norm for all projects (26 November 2026): our brand is public, a client's identity is
  not. A plain list of client names in a public check would itself publish them, and a check that needs a
  secret would not run on pull requests from forks. Fingerprints of short names can be guessed by trying
  words; this is accepted, as the check is a guard against accidents, not a secret store.
- **Where:** `tools/check_client_identity.py`, `.client-identity-fingerprints`, `.github/workflows/check.yml`,
  `tests/test_client_identity.py`, `tools/rehearse_cripple.py`, `AGENTS.md`, `CONTRIBUTING.md`.
- **Two later finds, handled the same way (recorded for P162 from public #145 and #147):** a real person's first
  name in the chat-name examples (owner, 27 November 2026) and a business workbook's short name in the office
  editor module (owner, 28 November 2026) were replaced in the current files by invented ones. Both times the
  owner chose to leave the git history as it is; the registrar's name in the recovery document stays too (owner,
  28 November 2026), as it is a provider, not a client.

*Where:* `docs/sop/client-identity-guard.md` ("When it goes wrong"), `docs/guides/operations-branding-and-client-identity.md`

*Where:* `docs/sop/client-identity-guard.md`, `docs/guides/operations-branding-and-client-identity.md`

### No offline web app: offline work is built in the native mobile app (P23 closed, P50)

- **Decision:** the planned offline and poor-connection behaviour for the web portal (installable web app with
  caches and a send queue, P23) is not built. P23 is closed as superseded. Working without a signal is part of the
  native app ERP Mobile (P50): capture works offline and is sent later, with a visible "waiting to send" state.
- **Why:** the owner decided to develop the native mobile app, so the phone work happens there; a second offline
  layer in the browser would duplicate the queue, the cache isolation and the wipe-on-sign-out design for the same
  people. The related work stays with the app: push notifications (P14), native sign-in on production (P64), the
  photo and document store (P74) and passkeys in the app (P82).
- **Where:** `docs/p-list/mobile.md` (P50), `docs/p-closed.md` (P23).

### Camera recording trial with Frigate on TrueNAS (P46)

- **Decision:** start P46 as a trial with one camera on the local network. Use the
  official TrueNAS catalogue app Frigate 0.18.3 (standard image, pinned by digest),
  detection with OpenVINO on the processor, recordings in their own dataset with a
  100 GiB quota, and only the web port with a login published, on the local and private
  networks. Coral is dropped: Frigate 0.18.3's hardware guide no longer recommends it for
  new installations, and the PCIe version needs a host driver that TrueNAS updates remove.
  Hardware for more cameras and remote sites is decided after the trial.
- **Why:** the owner asked for a proof of concept with one camera, without capacity
  planning. The host's processor has no graphics chip, which is enough for one camera.
- **Adoption review (26 November 2026):** MIT licence (checked at v0.18.3); actively
  maintained (monthly releases, last 19 November 2026); fixes are published as GitHub
  security advisories with releases. The 2026 history is heavy: several critical flaws
  (remote code execution, some without a login, fixed in 0.18.2 and 0.18.3). Hence 0.18.3
  as the minimum, Frigate in the daily upstream watch, no internet exposure, and administrator
  accounts only.
- **Open advisories (checked 27 November 2026 against Frigate's own advisory pages and the
  source of v0.18.3):** five list no fixed version. Two are high and are closed in 0.18.3 in
  the code, although their pages were never updated: GHSA-c4qf-xxq4-vf55 (the logs route is
  administrator-only now) and GHSA-mgh5-cr9h-g6hr (the proxied go2rtc interface is gone).
  Three medium ones remain: GHSA-74x4-gw64-2mq5 (recordings of other cameras for a
  camera-limited user; still in the web server configuration), GHSA-w3c4-957q-2jw4 (a
  signed-in user can make the server call internal addresses; not checked in the code) and
  GHSA-4xp7-86rr-9758 (a hostile camera can crash the bundled go2rtc 1.9.14). The first two
  need a signed-in account with lower rights, the third a hostile camera. The code was read;
  the attacks were not tried.
- **Owner's acceptance (27 November 2026):** the trial runs with these open, on the private
  network, with administrator accounts only and our own camera. No camera-limited or
  view-only accounts until GHSA-74x4-gw64-2mq5 is fixed. Production is decided after the
  trial, including whether detection is needed at all.
- **Where:** `integrations/frigate/`, `deployment/upstream-watch.json`. AI-assisted by Claude.
- **Where (SOP, guide):** `docs/sop/cameras.md`, `docs/guides/cameras.md` (P162).

### The mail archive reader signs in with a passkey, to mail only (P69)

- **Decision:** the archive is read through the dedicated `archive-reader` account in webmail, signing in with a
  passkey. A new group, Mail Archive Readers, passes the passkey sign-in gate and is admitted by the mail
  application only; the reader is in no staff or test group.
- **Why:** the sign-in gate admitted staff only, so the reader could not sign in at all. Adding it to the staff
  group would have given it every staff application; leaving it in the test group would have given it every test
  application. An app password in a desktop mail client would have skipped the passkey. The owner chose a
  passkey sign-in limited to mail.
- **Where:** SOP `docs/sop/sign-in-groups.md`; guide `docs/guides/roles-and-access.md`. Also: `integrations/authentik/archive-reader/`, `configuration.json` (group, gate, mail binding),
  `configure_test_clients.py` (`also_groups`), README "Mail archive reader (P69)".
- **Where (SOP, guide):** `docs/sop/mail-archive-access.md`, `docs/guides/mail.md` (P162).

### Upgrade authentik to 2026.8.7 for its security fixes (P83)

Move the authentik pin (server and worker) from 2026.8.5 to 2026.8.7 by digest, with no configuration change.
2026.8.7 fixes three critical and seven high advisories that affect 2026.8.5. One of them: a stage whose display a
policy decides could be skipped when that policy failed, so anyone knowing a username could sign in without a
passkey while, for example, the database disk was full. The passkey sign-in gate is exactly such a stage. The
others cover the proxy-provider and forward-auth sign-in in front of the ERP and suite gateways, and request
smuggling. Both releases since 2026.8.5 are patch releases with no migration notes. After the upgrade a failing
policy is treated as its binding says (fail closed), not skipped. The image's build provenance was verified
against the upstream release tag. The security fix comes before the mail archive reader's sign-in change (P69).

Release notes: [authentik 2026.8.7](https://docs.goauthentik.io/releases/2026.8#fixed-in-202687);
[advisories](https://github.com/goauthentik/authentik/security/advisories).

*Where:* docs/sop/upgrade-checklist.md, docs/sop/sign-in-check-after-deploy.md, docs/guides/operations-upstream-watch-and-copies.md

### Mobile alerts go directly to Google FCM, data only (owner)

- **Decision:** alerts to the closed app are sent by ERPNext **directly to Google's Firebase Cloud Messaging**
  (HTTP v1), as high-priority **data-only** messages; the app writes the visible text and shows the full-page
  ringing alert for **every approval** (owner), a normal alert when an entry is returned. Alerts only for what
  waits for the person and what was returned to them. iPhone later, directly to Apple (APNs). This replaces the
  earlier plan to relay through Expo's push service.
- **Why:** the way large apps do it, one company less between ERPNext and the phone; the message carries no
  text, names or amounts, so Google sees only a kind, a document type and ID, and a site. FCM costs nothing.
- **How:** the service-account key is a file on each server (`mobile_push_fcm_key_file`), never in the
  repository; one phone per person; dead push addresses are switched off on Google's 404 / `UNREGISTERED`.
- **Where:** `erpnext_drive_integrations/mobile_push/` (server), `mobile/` (app).
- **Replaced in part on 29 November 2026** by "The phone channel: Google's trouble never stops a notice, only "UNREGISTERED" switches a phone off" (P123): a bare 404 no longer switches a phone off; and on 28 November 2026 by "Phone alerts carry a sort and a mark, never the document or the site" (P108): the message no longer carries a document type, ID or site. The rest of this entry stands.
- **Where (SOP, guide):** `docs/sop/phone-alert-key.md`, `docs/guides/notifications-and-phone-alerts.md` (P162).

## 2026-11-25

### ERP Mobile holds the passkeys; computers sign in by QR; one phone and one computer session (P82)
- **Decision (owner, 25 November 2026; recorded in the work item then, written here on 1 December 2026, P162):**
  - **The phone app holds the keys.** Each key is made in the phone's secure hardware, never synced or exported,
    and locked to the fingerprints and face enrolled at sign-up, with no PIN fallback. Adding a fingerprint or face
    destroys the key; removing one does not (corrected after the trial, 26 November 2026).
  - **Computers sign in only by QR from the phone**, with the standard Bluetooth nearness check.
  - **Sign-up from the phone:** "Request access" in the app; the admin approves; the key is made in the app. A new
    or replacement phone needs the admin's approval again.
  - **One phone per person, and at most one phone and one computer session;** the newest sign-in of a kind ends the
    older one, and the person is told.
  - **An Apple exception group** may use Apple Passwords on their own Apple devices, with an extra tablet session.
    Accepted risk: those keys can be shared through the person's Apple account (see "Apple users: Apple Passwords
    until the Apple app…", 30 November 2026).
  - **Everyone else:** only the app's keys are accepted. When this is built, the approved-provider list of P79
    shrinks to the app plus Apple Passwords for the exception group; until then the P79 list stays in force.
  - **Proof of the genuine app:** Android key attestation, checked at sign-up by our own sign-up service.
  - **Sessions** end when the browser closes, on sign-out, or after 30 minutes without activity; the same for the
    business system.
- **Why:** a key that cannot leave the phone and opens only with the person's own biometrics cannot be shared or
  phished; a session limit per kind stops one sign-in being used in several places.
- **State:** decided, not built (P82).
- **Where:** SOP `docs/sop/onboarding-identity-and-biometrics.md`, `docs/sop/device-and-session-review.md`,
  `docs/sop/sign-in-groups.md`, `docs/sop/how-we-use-the-system.md`; guide `docs/guides/sign-in.md`.

### The office editor stays registered with Drive after every Drive restart (P80)

- **Decision:** (1) every script that recreates, restarts or starts Drive (oCIS)
  runs one shared step afterwards, `host_check.py editor-restart`: wait until
  Drive is healthy, restart the editor bridge, confirm the editor is registered;
  (2) the nightly backup starts its stopped containers in order, each after the
  previous one is healthy (Drive before the bridge); (3) a signed-in check every
  five minutes reads Drive's app list with its own low-rights account, restarts
  the bridge once when the editor is missing while Drive is healthy (at most every
  30 minutes) and reports every such run as failed in the journal.
- **Why:** Drive learns which editors exist only when the bridge starts and
  registers; restarting Drive alone empties the list without any error, and
  office files then only download. On 25 November a release recreated Drive
  alone and editing was down for about 6.5 hours; the step was known but lived
  in prose, and no check could see it. The nightly backup's simultaneous start
  made the bridge's first registration fail on 24 and 25 November (only Docker's
  restart policy recovered it). The automatic repair turns a silent outage into
  at most about five minutes; the failed run keeps it visible.
- **Account:** a normal Drive user (no admin or space role), created with a
  10-minute admin app token from Drive's own CLI; its own app token is stored
  root-only and renewed by the check through the same CLI. No new software.
- **Where:** `tools/host_check.py`, `tools/render_host_checks.py`,
  `integrations/backup/backup.py`, `docs/production-moves.md`. Follow-ups:
  a Compose dependency safety net and the release rule (P81). AI-assisted by Claude.
- **Found in the retest (28 November 2026, public #76; recorded for P162):** the test host's installed check
  program had been replaced by an older copy without the editor commands, so the editor timer failed every five
  minutes with a usage error and nobody noticed. So after every install of the host checks the operator confirms that
  the installed program offers every command its units call, and the units' first run succeeds; a failing timer
  reports to the alert inbox (P72).
- **Where (SOP, guide):** `docs/sop/editor-bridge-after-drive-restart.md`, `docs/sop/planned-reboot.md`,
  `docs/sop/host-checks-install.md` (Checks), `docs/guides/office-editor.md`, `docs/guides/drive-and-work-photos.md`,
  `docs/guides/operations-build-and-deploy.md` (P162).

### Invitation links allow 1 to 5 attempts (P78)

- **Decision:** the administrator chooses how many times an invitation link may
  be opened, 1 to 5, default 5, for first-time setup and for recovery. Each
  opening counts as one attempt. The link is removed after the last attempt and
  ends as soon as setup succeeds. One attempt stays a native single-use link.
- **Why:** Authentik consumes a single-use link as soon as it is opened, so one
  failed passkey prompt meant a new invitation.
- **How:** reusable invitations carry `fixed_data.attempts`. The invitation
  policies count openings in a server-side ledger (once per flow) and remove the
  invitation at the limit. A site offers the choice only when its
  `invite-mode.mjs` sets `attemptsAvailable`, after its policies are updated.
- **Where:** SOP `docs/sop/invite-a-user.md`; guide `docs/guides/invite-and-onboard.md`. Also: `integrations/authentik/invite-recovery/` (form and `native_recovery.py`).

### Approved passkey providers are one setting (P79)

- **Decision:** `integrations/authentik/passkey-providers.json` is the only list
  of approved providers: Apple Passwords, Bitwarden (also with Vaultwarden),
  Google Password Manager and Chrome on Mac. Everything else is refused,
  including providers that report no identity.
- **Why:** the list was copied in five places, and phones on Android 13 or
  older cannot use a third-party passkey app, so they need Google Password
  Manager. Chrome on Mac keeps a passkey on that Mac only, so a lost Mac needs a
  recovery invitation.
- **How:** `tools/sync_passkey_providers.py` rewrites the literal copies
  Authentik needs (policies, installer, blueprint), and
  `tests/test_passkey_providers.py` fails on any difference. Setup emails and
  the invitation form name the same providers.
- **Where:** SOP `docs/sop/passkey-providers-change.md`, `docs/sop/invite-a-user.md`; guide `docs/guides/sign-in.md`.

### Choose the first administrator at setup; switch off `akadmin` (P77)

- **Decision:** a fresh authentik asks the person setting it up for the
  administrator's email and name. That administrator has no password and signs
  in with a passkey from an approved provider, registered through a one-time
  24-hour link; rerunning the command issues a new link. The built-in `akadmin`
  is switched off (inactive, unknown password, no groups, roles or tokens), not
  deleted.
- **Why:** nothing chose who administers a new instance, and `akadmin` kept an
  unused generated password. Deleting it would reopen upstream's first-time
  setup page, which opens whenever `akadmin` is missing or has no usable
  password; upstream's bootstrap blueprint only creates the account, so a
  switched-off `akadmin` stays off.
- **Approved passkey providers** are one list in
  `integrations/authentik/first-admin/passkey-providers.json`: Apple Passwords,
  Bitwarden (also with Vaultwarden), Google Password Manager and Chrome on Mac.
  Google Password Manager is included because phones on Android 13 or older
  cannot use a third-party passkey app. Moving every other check onto this list
  is P79.
- **Existing instances** whose administrator is managed elsewhere (for example a
  Google-linked account) use `first-admin.sh --akadmin-only`: `akadmin` is
  recreated switched off when it was deleted, so upstream's bootstrap blueprint
  cannot bring it back active. A lost administrator passkey is replaced through
  upstream's `ak create_recovery_key` from a root shell on the server, or by
  rerunning the setup for an administrator it created.
- **Where:** SOP `docs/sop/first-administrator-and-emergency-sign-in.md`; guide `docs/guides/backup-door.md`, `docs/guides/invite-and-onboard.md`. Also: [`integrations/authentik/first-admin/`](../integrations/authentik/first-admin/README.md).

## 2026-11-24

### Keep company mail with Stalwart Community: journal copy, no permanent deletion (P69)

Every message that passes the SMTP DATA stage is copied by a system Sieve script to an archive account
that cannot sign in. Ordinary users lose the permissions that destroy mail, so a delete only moves mail
to Trash, which no longer empties itself. One reader account has read-only access to the archive, and
its sign-ins form the access log. Mail is kept for at most seven years, then a scheduled purge removes it
everywhere. Mail from before the switch-on is copied into the archive once.

Why: company mail must survive a user deleting it, and the owner chose the free edition. The built-in
deleted-items archive needs an Enterprise licence. An isolated test on Stalwart 1.1.1 confirmed every part
of this. It also showed that the journal starts only after a restart, and that the default log folder does
not exist in the image, so the tool restarts the server and moves the log to the data volume. Webmail texts
that promised a permanent delete are replaced, because the server now refuses it.

Lives in `integrations/mail/retention.py`, `integrations/mail/locale-overrides.json` and the webmail
policy in `tools/prepare_runtime.py`.

**Drafts (owner, 30 November 2026, option A):**
- **Found on the test site:** webmail saves every version of a draft as a new message and destroys the
  old one, and destroys the last draft after sending. With destroy refused, every version stayed in
  Drafts, and people could not remove them.
- **Chosen:** the permanent-delete ban stays. Webmail moves a replaced or sent draft to Trash instead
  (`integrations/mail/source-patches.json`, register WEBMAIL-4). A daily job, `retention.py drafts`, removes
  messages that are still unsent drafts and have been in Trash, and nowhere else, for a day.
- **Why that is safe:** drafts never pass SMTP, so they were never company mail and the journal holds no
  copy of them. A person who marks a received message as a draft and moves it to Trash loses only their
  own copy; the archive keeps the company copy.
- **Set aside:** giving people back permanent delete in webmail (B). It fixes drafts with no patch, but a
  person could clear their own mailbox and restoring their mail would always go through the archive.
  Leaving the pile-up (C) was also set aside.
- **Where (SOP, guide):** `docs/sop/mail-retention-and-purge.md`, `docs/sop/mail-archive-access.md`, `docs/guides/mail.md` (P162).

### Upgrade the mail server to Stalwart 1.1.1 before mail retention (P75)

Move the Stalwart pin from 1.1.0 to 1.1.1 by digest, with no configuration
change. 1.1.1 fixes IMAP requests that could exhaust memory before login, file
downloads that could run an uploaded page's script on the mail server's origin,
and Sieve redirects that were dropped without a trace when they could not be
queued. The last one matters for the mail retention journal (P69), which is a
Sieve redirect. The image's build provenance was verified against the upstream
release tag. Version 1.2.0 is not adopted yet: it is a large feature release with
a manual role-permission step and new Exchange protocols that the retention
policy would also have to cover.

Release notes: [Stalwart 1.1.1](https://github.com/stalwartlabs/stalwart/releases/tag/v1.1.1).
- **Where (SOP, guide):** `docs/sop/mail-server-restart.md`, `docs/sop/upgrade-checklist.md`, `docs/guides/mail.md` (P162).

### Work photos in each project's Drive space, reached only through ERPNext (P74)
- **Decision:** the mobile app's site photos (progress, hindrance, incident) go straight to the project's
  Drive (oCIS) space, one folder per site and date, tagged with project, site, type, time, GPS, who took
  them, "From gallery" and "Captured offline". The phone talks only to ERPNext: ERPNext checks the person's
  site membership (the attendance rule) and a dedicated Drive account writes and reads the space with an
  oCIS app token renewed every 30 days, the document worker's pattern. Nobody deletes a work photo: the
  records cannot be deleted and the store never deletes in Drive. Receipts, bills and scans keep going to the
  DMS first; project photo spaces stay outside the document worker. Immich and PhotoPrism were compared and
  not adopted for now (no user groups / single sign-on only in a paid edition). Scanning documents from the phone
  into the DMS comes later, not in this step (owner, 24 November 2026, issue #53).
  Drive's thumbnail sizes gain `256x256` (upstream defaults kept): oCIS serves only listed sizes and returned
  1080 px for the 256 px preview on test.
- **Why:** one sign-in for staff (no Drive key on the phone, no Drive account needed to see project photos),
  permissions from ERPNext only, no new service to run or back up, and photos next to the project's other
  files in Drive.
- **Where:** `erpnext_drive_integrations/drive_store/`, `tests/test_drive_store.py`, issue #53.
- **Where (SOP, guide):** `docs/sop/photo-store-drive-account.md`, `docs/sop/drive-spaces-and-access.md`, `docs/sop/document-worker-enrolment.md`, `docs/guides/drive-and-work-photos.md`, `docs/guides/documents-dms.md` (P162).

### Patch the production identity images before the P49 cutover

Keep PostgreSQL on major version 16 and move its identity pin to 16.16.
The November PostgreSQL release addresses high-severity advisories affecting
16.15. Use NGINX 1.30.8 for both identity support services so the gateway's
upstream DNS resolver also receives the November fixes. Retain the existing
Authentik version and test the database upgrade and gateway routes in isolation.
Render both identity proxy configurations from their repository templates.
TLS certificate material stays in its existing private mount.

Official notes are in the [PostgreSQL 16.16 release](https://www.postgresql.org/docs/release/16.16/)
and [NGINX advisories](https://nginx.org/en/security_advisories.html).

*Where:* docs/sop/upgrade-checklist.md, docs/guides/operations-build-and-deploy.md

### Invitation controls are part of the Authentik build (P49)

Both **Invite users** and **Invitations** are required in the Authentik admin
console. The deployment stages the companion, CSS and native menu override
from this module at a recorded Git revision. Check both controls after a
rebuild or Authentik upgrade. Their roles are user selection and email
submission in the companion, and status and cancellation in the native console.

The isolated test issuer reuses the companion with its own enrollment flow.
Only active synthetic accounts waiting for their first passkey are listed.
Synthetic addresses do not receive mail, so the test form addresses the
administrator's mailbox. Production enrollment and recovery retain their
own policies, hosts and mail transport.
- **Where:** SOP `docs/sop/sign-in-check-after-deploy.md`, `docs/sop/invite-a-user.md`; guide `docs/guides/invite-and-onboard.md`, `docs/guides/sign-in.md`.

## 2026-11-21

### Deployments move to GitHub Actions: test on every pull request, production after the owner's approval (P71)

- **Decision (owner, 21 November 2026, "lets go with this github ci/cd"; plan settled the same day; scheduled for
  later, built in part):** GitHub's standard practice replaces the hand-run deploy steps.
  1. A pull request opened or updated (branches of this repository only) deploys that branch to the test site and
     records the deployment (commit, time, result) on the pull request, so "tested on test" is enforced by GitHub.
  2. A pull request closed without merging puts the test site back on `main` (built: "Forward the test reset from
     trusted pull-request closure events").
  3. A merge to `main` promotes the same tested build (build once, promote that image) to production, waiting in a
     protected GitHub "production" environment for the owner's approval; rollback is approving the previous version.
  4. Self-hosted GitHub runners on the test host and on production connect out to GitHub, so nothing depends on
     where the test site runs.
- **Conditions agreed with it:** job logs are public, so jobs print neutral output only and a leak check fails the
  job; secrets stay on the servers, never in GitHub beyond what GitHub itself needs; the GitHub account becomes a key
  to production (two-factor, protected `main`, the owner's approval, a production runner that can only deploy); fork
  pull requests never run on our runners and never see secrets; a written break-glass deploy and rollback for when
  GitHub is unavailable; production-only parts keep their post-release check; runners are watched and updated like any
  component. Until it is built, the hand-run steps of the production release SOP apply. Central secrets management
  was added to the same item on 22 November 2026.
- **Why:** the first sketch (polling and our own scripts) had too many failure points; the owner asked for standard
  practice.

*Where:* `docs/sop/production-approval-and-break-glass.md`, `docs/sop/production-release.md`, `docs/guides/operations-release-and-promotion.md`, `docs/guides/operations-test-site.md`

## 2026-11-20

### A reboot must bring everything back by itself (P57)
- **Decision:** the Drive editor bridge is placed on every network Drive's
  oCIS is on and starts after oCIS is healthy; databases get 60 s (Redis 30 s)
  to shut down; Docker starts after Tailscale and waits briefly for the tailnet
  address; a boot check verifies containers, hosts, tailnet ports and the
  editor bridge after every start and restarts the bridge once if it cannot
  register; a five-minute watch flags crash-looping containers; a checklist
  and a planned-reboot procedure are documented, and the test host is
  rebooted as a drill after changes.
- **Why:** an unplanned reboot (20 November 2026, kernel update after six days)
  left Drive offering downloads instead of the editor: oCIS had advertised its
  proxy-network address at random and the bridge was not on that network, so it
  crash-looped 181 times. A single manual network attach fixed it, which is
  exactly the repair a rule and a test should make unnecessary. Everything
  else came back by itself, which this keeps provable.
- **Where:** `tools/prepare_runtime.py` (`NETWORK_PEERS`), the stack files,
  `tools/host_check.py`, `tools/render_host_checks.py`,
  [procedures](production-moves.md), `tests/test_reboot_resilience.py`,
  `tests/test_host_checks.py`.
- **Found in the test drill (21 November 2026, public #7; recorded for P162):** a database's or Redis' shutdown time
  takes effect only when that container is recreated; a plain deploy left the ERP database and both Redis services at
  their old setting. So a promotion that changes these times also recreates the database and Redis containers of the
  stacks whose files changed, at a quiet moment, logs saved first.

*Where:* `docs/sop/planned-reboot.md`, `docs/sop/host-checks-install.md`, `docs/sop/production-release.md` (step 7),
`docs/guides/operations-build-and-deploy.md`

### Logout ends on the website; one passkey prompt per sign-in (P56)
- **Decision:** every logout (ERP, Drive, Mail, DMS, the portal, idle logout)
  ends on the company website. The address is named once, `sso.LANDING`,
  rendered from the private profile (`landing_url`, default
  `https://www.<domain>/`; the test site uses its own front page). Apps keep
  handing over to the ERP's `/login?logged_out=1` (or `/signed-out`, which
  first finishes a still-valid session); the ERP forwards to the landing
  address, and authentik's logout flow redirects there after it ends the
  gateway session. The ERP's sign-in no longer sends `prompt=login` with
  `max_age=0`: it sends `max_age=600` and the callback accepts an
  authentication from the last ten minutes.
- **Why:** with `max_age=0` a passkey login that took a second already counted
  as too old, so authentik asked twice; ten minutes keeps the intent (a recent
  passkey login) without the second prompt. One named landing address avoids
  five copies drifting apart, and changing only the ERP avoids rebuilding Mail
  or restarting Drive and DMS.
- **Also (owner, 21 November 2026, public #11; recorded for P162):** the sign-in card has rounded corners (16 px),
  set in the sign-in service's brand style in `integrations/authentik/configuration.json`, shared by test and
  production; no manual step.
- **Where:** SOP `docs/sop/sign-in-check-after-deploy.md`; guide `docs/guides/sign-in.md`. Also: `erpnext_drive_integrations/portal/sso.py`, `tools/render_runtime.py`,
  `tests/test_logout_and_signin.py`.

### The portal page keeps its name; only the logo changed
- **Decision (owner):** the portal page stays exactly as before (title, and the
  company name beside the logo); only the logo is new, in the top-left brand
  and in the auto-hiding menu's home button. This reverts the "Desk" label of
  the previous release.
- **Where:** no manual step: branding in code; guide `docs/guides/desk-portal.md`. Also: `erpnext_drive_integrations/www/place_holder.*`, `tests/test_brand_assets.py`.

### Company front page on www; the bare domain redirects to it
- **Decision:** the company address (`www`) serves a small static front page
  that is always reachable, signed in or not: an original pencil drawing of a
  tunnel construction site drawn stroke by stroke in four batches, the logo,
  "Launching soon..." typed letter by letter, and a plain "Employee Zone" link
  to the staff sign-in. The bare domain redirects permanently to `www`. The
  page is a module (`integrations/website`) with its own pinned, read-only
  nginx container; it is tenant-neutral and gets its names, logo, favicons and
  link from the private profile. On the test site the same page is served by the
  test host itself at the exact front path `/` (no extra test host name); every
  other path still reaches the portal. The portal shell moving onto `www` is a
  later step.
- **Why:** a public address that is always open while apps stay behind sign-in;
  one host name fewer on test; our own drawing instead of a photo avoids a
  licence and credit question and loads in a few kilobytes.
- **Where:** `integrations/website/`, `deployment/stacks/website.compose.json`,
  `deployment/production/website.traefik.yaml`, `tools/prepare_ingress.py`.
- **Where (SOP, guide):** `docs/sop/website-front-page.md`, `docs/guides/insights-and-website.md` (P162).
### No "All apps" item in the app sidebars
- **Decision:** the sidebar of ERPNext, HRMS, Onboarding, India Compliance and
  every other module-sidebar app has no "All apps" item. The app's logo at the
  top still leads back to the portal page (`/place_holder`, whole tab), and the
  Edit Sidebar and Help actions and the hidden native Home item stay.
- **Why:** the owner removed the item earlier by patching files on the server;
  the repository build replaced those files and brought it back. A removal that
  lives outside the repository is lost at the next build, so it is now in the
  source (`module-header-20261115.js`), a stale copy in an already open tab is
  removed by the script, the script version is bumped so browsers refresh, and
  `tests/test_app_menu_link.py` fails if the item returns.
- **Where:** no manual step: Desk layout in code; guide `docs/guides/desk-portal.md`. Also: `erpnext_drive_integrations/public/module-header-20261115.js`,
  `tests/test_app_menu_link.py`.

### Tenant branding is private
- **Decision:** the company logo and a favicon set (SVG plus PNG 16 to 512) are
  supplied through the private runtime profile (`company_logo`,
  `company_favicon_dir`), never stored in this repository, which ships only
  neutral placeholders. Rendered files keep their names and every reference
  carries `?v=<release commit>` so browsers refresh them. The portal page
  (route `place_holder`) is named **Desk** (browser title and the text beside
  the logo) because dashboards and widgets will live there; its menu's home
  button uses the compact favicon, the top-left brand the full logo. Frappe's
  own desk and website favicon and logo, authentik's branding, the webmail
  favicon and the push-notification icon use the same files.
- **Why:** one repository serves several tenants (the product is the
  repository, the company is the tenant); a 500 KB detailed logo is unreadable
  and wasteful as a 16 to 44 px icon; a fixed file name needs a version
  parameter or browsers keep the old picture.
- **Where:** `tools/render_runtime.py`, `tools/prepare_runtime.py`,
  `erpnext_drive_integrations/www/place_holder.*`, `tests/test_brand_assets.py`.
- **Replaced in part** by "The portal page keeps its name; only the logo changed": the portal page is not named Desk. The rest of this entry stands.

*Where:* `docs/sop/replace-branding.md`, `docs/sop/client-identity-guard.md`, `docs/guides/operations-branding-and-client-identity.md`

### The order of work: branch, test, merge, main, production
- **Decision:** every change follows branch → test → merge → `main` →
  production. The branch itself is deployed to the test site and validated
  before the owner merges it; production receives that same content from
  `main`. Unit tests are a gate before the test deployment, not a replacement.
  Production-only files (route files, port bindings) cannot be tried on test, so
  they get a recorded browser and protocol check right after promotion and are
  named in the release record as not covered by test. The pull request carries
  a required "tested commit and result" line.
- **Why:** merging first and testing afterwards puts untested code on the
  branch that production is built from; and a gap of exactly that kind
  (production-only settings that the tests could not see) broke Mail inside the
  portal once. GitHub cannot verify a test happened, so a written record is the
  control.
- **Where:** `AGENTS.md`, `CONTRIBUTING.md`, the pull request template.

*Where:* `docs/sop/pull-request-review.md`, `docs/sop/production-release.md`, `docs/sop/test-site-deployment.md`, `docs/guides/operations-release-and-promotion.md`

## 2026-11-19

### The document worker keeps each document's owner (recorded for P162)

- **Decision (built with the worker, first public release, 19 November 2026):**
  - a document taken from a person's own Drive belongs to that person alone in the DMS ("ownCloud Personal");
  - the shared office space is read only through one named person's enrolment (the office processor), and its
    documents are visible to the office group ("ownCloud Office");
  - other project spaces are skipped;
  - a duplicate is reused only within the same owner and the same sharing; otherwise it stops for a manual review, so
    a personal document never becomes shared by accident;
  - the worker never deletes in Drive and never changes the original; it leaves the tags `paperless` and `dms-<id>`
    and a `.url` shortcut in a `DMS Links` folder beside the file.
- **Why:** the DMS must not show anyone a document they could not see in Drive.
- Recorded on 1 December 2026: these rules were in the code only (found by the workflow guides, P162).
- **Where (SOP, guide):** `docs/sop/document-worker-enrolment.md`, `docs/guides/documents-dms.md` (P162).

### A data refresh runs between 8 pm and 8 am, and only if it can finish by 8 am (P51; decided, not built)

- **Decision (owner, 19 November 2026; recorded until now only in the private work list):** scrambling the production
  copy is heavy, so "Refresh data" queues its request for the window 8 pm to 8 am (Asia/Kolkata). A request before
  8 pm waits for 8 pm; one inside the window runs at once only if it is expected to finish by 8 am (from earlier runs
  plus a safety margin), otherwise it waits for the next 8 pm. Repeated presses merge into one run; the page shows who
  asked, when it runs and its progress; a queued run can be cancelled. The scheduling is a setting per button: on for
  "Refresh data". A developer's own branch deploys are never scheduled.
- **Why:** a refresh pauses production briefly and loads both servers; it must never run into working hours.

*Where:* `docs/sop/test-data-refresh.md`, `docs/guides/operations-test-site.md`

### Test refresh: separate code and data buttons; crippled 60-day data
- **Decision:** the test site gets two buttons. "Refresh code" resets test to
  the tested release (`main`); "Refresh data" brings a crippled production
  copy and is used rarely. Crippled means: strictly the last 60 days (ERP
  included; balances need not add up), every piece of personal information
  replaced with irreversible fakes, document contents replaced by placeholder
  files, mail not copied (test mailboxes start empty), and outbound e-mail,
  WhatsApp and payments off. Scrambling runs on production, on copies in
  throwaway database containers, before anything leaves the server. Members
  of the authentik group "Testers" keep their login identity (e-mail,
  username, name) and nothing else: their other profile data is scrambled too.
  Full names of accounts that are not kept are swept from free text as well.
- **Why:** a developer may now deploy to test freely, and code they deploy can
  read everything on test; the test copy must therefore hold no real personal
  data (minimisation, as India's DPDP Act also expects). Test data is for
  trying things, not for accuracy, and a smaller copy keeps refreshes
  manageable as production grows. Mail is left out because its store cannot be
  scrambled safely offline.
- **Where:** `tools/cripple_snapshot.py`, `tools/export_snapshot.py`,
  `tools/test_refresh_worker.py`, `tools/rehearse_cripple.py`,
  [test-refresh module](modules/test-refresh.md).
- **Replaced in part** by "Keep only data refresh on the test Desk" (P71): the "Refresh code" button is retired; the code baseline is restored when an unmerged test pull request closes. The data refresh and its rules stand.

*Where:* `docs/sop/test-data-refresh.md`, `docs/guides/operations-test-site.md`

### Test access through one flat "Testers" group
- **Decision:** the test site's applications admit only members of one flat
  authentik group, "Testers", bound directly to each test application. No
  parent/child groups. The owner adds the people who help test new changes;
  production access (the staff group and each person's ERP rights) is
  separate and unaffected.
- **Why:** inherited groups made everyone a tester by default and were hard
  to read. A flat group makes "who can open test" a single visible list, and
  pairs with the scrambled test data (only testers keep real login accounts
  on test).
- **Where:** SOP `docs/sop/sign-in-groups.md`; guide `docs/guides/roles-and-access.md`. Also: authentik application bindings (production sign-in serves both
  sites); operations record in the private repository.

*Where:* `docs/sop/sign-in-groups.md`, `docs/sop/test-data-refresh.md`, `docs/guides/operations-test-site.md`

### Public repository under AGPL-3.0, operations records private (P35)
- **Decision:** publish the code as a new public repository,
  `ERPNext_Owncloud_Stalwart_Integrations`, under AGPL-3.0-or-later, starting
  from a clean snapshot with fresh history. Dated operations records (release
  log, task list, migration runbooks with real addresses and service IDs) stay
  private: the earlier private repository, keeping its full history, becomes
  the internal operations repository and no longer holds code. The company is credited by name; the
  company logo is not published (a neutral placeholder ships, each deployment
  supplies its own). Test and production fetch the public repository.
- **Why:** sharing what we build (owner principle 3) and letting
  contributors work by fork and pull request with branch protection, which a
  free private repository lacks. AGPL keeps changes to network-served
  versions shared, matching the AGPL parts we modify (ONLYOFFICE, Bulwark,
  frappe/suite icons). Fresh history, because the old history contains
  personal e-mail addresses, host names and infrastructure details that a
  scrub of the current files would not remove.
- **Where:** `LICENSE`, `LICENSES.md`, `README.md`, `CONTRIBUTING.md`,
  [method for moving services](production-moves.md).

*Where:* `docs/sop/client-identity-guard.md`, `docs/guides/operations-branding-and-client-identity.md`

## 2026-11-18

### Office editor: ONLYOFFICE replaces Collabora (P42)
- **Decision:** replace Collabora Online with ONLYOFFICE Docs (Community
  Edition) as the Drive editor, completely. Order: switch the test site, back
  up, restore production data onto a stack built with ONLYOFFICE on a spare
  machine (P39), then switch production.
- **Why:** Collabora (LibreOffice) converts Excel workbooks to its own model
  and renders on the server: a real 1 MB register took 20 to 40 seconds to
  open, filled sheets slowly and misbehaved with rows; heavy files hit its
  100-second load limit. ONLYOFFICE edits OOXML natively and renders in the
  browser: the same original register opened in 3 to 5 seconds (Collabora 42).
  Its default saving behaviour (changes written to Drive only after everyone
  closes) is handled by its built-in auto-assembly (interval 2 minutes): on the
  test site Drive received an edit about 3 minutes later while the editor
  stayed open, and the final save 7 seconds after closing. No extra watcher is
  needed. ONLYOFFICE 10 calls only WOPI hosts named in its `ipfilter` rules,
  so Drive's WOPI bridge is named explicitly.
- **Layout (owner, final 18 November 2026, for working space):** one header
  row (logo, tabs, file name) with Drive's ⋮ and ✕ placed in it; avatar,
  header search, Share and open-location removed; one always-visible side
  strip on the right in header grey holding both former strips (the pivot
  field list and object settings exist only there; auto-hide was tried and
  rejected); darker row/column headers (#D9D9D9, selected #A6A6A6) because the
  row-number width cannot be changed; Drive's file menu styled like
  ONLYOFFICE's and closed by a click in the editor; square edges. After the
  phone check: ✕ and ⋮ moved to the top left (reachable with a thumb) and
  ONLYOFFICE's logo to the far right in exchange; always
  the light theme (dark mode hid the strip's icons and clashed with the grey
  headers). Final strip: a status-bar button (bottom right, like the sheet
  list) opens it over the sheet on desktop and phones, replacing the
  always-visible strip and a phone edge handle; phones use the desktop editor
  because the free edition's touch editor is view-only. Tabs take priority
  over file name and logo (both shrink); filtered row numbers blue. The strip
  button is a hamburger at the far right of the status bar; on phones sheet
  tabs and zoom are removed (sheets via ONLYOFFICE's sheet list); the editor
  frame fills the window edge to edge for a native-app look. The owner asked
  to remove About; it stays because it is the only place the licence notices
  appear (additional term 3), but it now always closes (✕, Esc, hamburger). Details and
  exact values: `integrations/onlyoffice/README.md`.
- **Private sheet views by default:** every person works in their own view
  per sheet ("Private - <name>", reused), shown without the green sheet-view
  headers, so filters and sorting do not change what others see.
- **How:** ONLYOFFICE Community ignores layout options, so a patched copy of
  its WOPI start page (Apache-2.0) applies the layout in the editor frame,
  using only official API calls and theme tokens, pinned to the image by
  fingerprint.
- **Licence:** the logo stays (not linked); About keeps ONLYOFFICE's notices
  and states that this is a modified version based on ONLYOFFICE by Ascensio
  System SIA (additional terms 1 to 3).
- **Reliability:** the container removes a stale supervisord PID file before
  starting; otherwise a restart could leave ONLYOFFICE down (502).
- **Trade-offs:** Collabora-specific additions (P27 filter search fix, P34
  private sheet views, header theming) are retired; ONLYOFFICE's native sheet
  views and filter search replace them. Community
  Edition is AGPL v3; connection and mobile-editing limits are verified
  against the pinned version.
- **Production:** switched 18 November 2026 after the owner set the tablet
  check (P43) aside; mapped onto production's pre-repository Drive stack
  ([method](production-moves.md)).
- **Collabora retired (19 November 2026):** removed from production through
  Coolify's own delete (configuration archived in the P42 rollback folder) and
  from the repository (module, stack, tests, build tool, renderer branches);
  ONLYOFFICE is the renderer's only editor and its default.
- **Where:** P42, `integrations/onlyoffice/`, `integrations/drive/workspace.js`.
- **Replaced in part on 29 November 2026** by "Drive, the DMS and the editor after the owner's look": light or dark follows Drive instead of always the light theme. The rest of this entry stands.
- **Where (SOP, guide):** `docs/sop/file-will-not-open.md`, `docs/guides/office-editor.md` (P162).


### TEST SITE marker in every app
- **Decision:** every app on the test site shows the same marker (orange
  striped 3px top line with a small TEST SITE tab, overlaying, top window
  only). Apps decide by hostname; the renderer enforces that test hostnames
  start with `test.` or `test-` and production ones never do.
- **Why:** the owner entered real rows on the test site by mistake (19
  November 2026); test data is overwritten at every refresh and never flows
  back to production, so the two sites must be told apart at a glance.
- **Where:** `session.js`, `place_holder.html`, Drive `workspace.js`, the
  ONLYOFFICE start page, the DMS adapter, the Mail overlay; `prepare_runtime.py`.

*Where:* `docs/guides/operations-test-site.md` (no manual step: the marker comes from the test profile at render)

### Sign-in rebuilt from the repository with production's secret key (P44)
- **Decision:** after a loss, rebuild authentik from the repository
  `identity` stack and reuse production's `AUTHENTIK_SECRET_KEY` and database
  password, read from the backed-up Coolify compose; back up authentik's media
  volume and invitation templates too.
- **Why:** authentik derives users' sign-in identifiers from the secret key;
  a new key would make every app treat each user as new. Proven on the old
  VPS: same users, applications, providers and identifiers as production.
- **Where:** SOP `docs/sop/full-restore.md`; guide `docs/guides/backup-door.md`, `docs/guides/operations-backups-and-recovery.md`. Also: `tools/restore_identity.py`, `deployment/stacks/identity.compose.json`,
  [disaster recovery](disaster-recovery.md), P44.

*Where:* `docs/sop/full-restore.md`, `docs/guides/operations-backups-and-recovery.md`

### Backups: Restic to S3 storage on a home NAS, protected by ZFS snapshots
- **Decision:** nightly Restic backups of production (databases dumped
  online; Drive and Mail stopped for seconds and copied) to RustFS (S3) on the
  owner's TrueNAS, RAID10 pool, over the tailnet. Retention 7 daily, 4 weekly,
  6 monthly. Weekly restore drill on the test VM with a read-only key. Daily
  ZFS snapshots of the backup storage, kept 60 days.
- **Why:** off-server, encrypted and deduplicated, no cloud storage cost;
  Restic runs from a digest-pinned container so nothing is installed on the
  host; a drill that imports every dump proves restorability. ZFS snapshots
  protect the backups from a compromised production server, which has no
  TrueNAS login. TrueNAS's snapshot tasks refuse its internal app storage, so
  a TrueNAS cron job running as root (`integrations/backup/zfs-snapshot-guard.sh`)
  snapshots the RustFS dataset in place daily and removes only its own
  snapshots beyond 60; no data move or RustFS downtime needed.
- **Where:** `integrations/backup/`, [disaster recovery](disaster-recovery.md), P02, P40.

*Where:* `docs/sop/full-restore.md`, `docs/sop/backup-store-rollback.md`, `docs/sop/offline-usb-copy.md`, `docs/guides/operations-backups-and-recovery.md`

### Recovery essentials kept by the owner
- **Decision:** encryption password, TrueNAS admin, SSH keys and the
  provider/registrar/GitHub/Tailscale/Meta/authentik logins with recovery
  codes are kept outside the servers and reviewed quarterly.
- **Why:** everything else is reproducible from Git and the backups; these
  are the only things that are not. **Where:** [disaster recovery](disaster-recovery.md), `AGENTS.md`, P41.

*Where:* `docs/sop/quarterly-recovery-check.md`, `docs/guides/operations-backups-and-recovery.md`

### Full restore rehearsal on a spare machine
- **Decision:** restore production from backup onto the idle old VPS on
  private names, quarantined, and time it.
- **Why:** a database drill proves dumps import; only a full restore proves
  the business can be recovered and how long it takes. **Where:** P39.

*Where:* `docs/sop/full-restore.md`, `docs/guides/operations-backups-and-recovery.md`

### Portal deep links: app pages always open inside the portal
- **Decision:** Desk, Raven and Insights pages opened on their own (new tab,
  pasted link) reopen inside the portal at the same page: a server redirect
  for whole-tab requests (`Sec-Fetch-Dest: document`) plus a client-side
  check in `session.js`.
- **Why:** the left-edge app menu belongs to the portal frame. Raven's service
  worker fetches navigations itself without that header, so the server alone
  cannot tell; the page checks `window.top` instead. Frames and installed app
  windows are never redirected. **Where:** `portal/sso.py`, `public/session.js`, `www/place_holder.html`.
- **Where:** no manual step: the portal does it by itself; guides `docs/guides/desk-portal.md`,
  `docs/guides/insights-and-website.md`.

### Test site on a home server behind the production proxy
- **Decision:** the permanent test site runs in a VM on the owner's TrueNAS.
  Public test hostnames resolve to production, whose proxy terminates TLS for
  them (its wildcard certificate covers them) and forwards each request over
  HTTPS to the test VM through the tailnet, verifying the VM's certificate per
  hostname; the VM trusts the relay's X-Forwarded-For. HTTP/3 is off on both
  proxies. SSO for test is reached over the tailnet through a private entry
  point.
- **Why:** no extra hosting cost and no fixed public address needed at home.
  A plain TCP pass-through by SNI was tried first and failed in browsers:
  with a wildcard certificate on production, browsers reuse ("coalesce") an
  open production connection for any covered hostname, so test requests
  arrived inside connections opened for other names and production answered
  them itself (503). HTTP/3 (UDP) likewise reached production's own 503 page.
- **Also decided with it (16 November 2026, recorded until now only in the private hand-off for the move):** the
  test VM runs its **own Coolify**, installed in the VM with Coolify's standard installer, never shared with
  production's and not as a TrueNAS catalog app (Coolify manages Docker over SSH and would bypass TrueNAS's app
  management); the four-app one-way refresh (ERP, Drive, documents, mail) is kept; the old test server was retired
  after acceptance, its rollback archives discarded (owner).
- **Where:** `tools/prepare_test_relay.py`, `tools/coolify_proxy_hosts.py`,
  `tools/coolify_proxy_http3.py`, `tools/prepare_auth_bridge.py`.

*Where:* `docs/guides/operations-test-site.md` (no manual step in daily use; building the test host is in docs/test-rebuild-runbook.md)

### Production ERP built from the repository (P37)
- **Decision:** production ERP runs the image built from a tested release on
  production itself, reusing the existing data volumes and keeping legacy
  network names as aliases; later updates recreate only app containers.
- **Why:** reproducible from Git, same code as validated on test, about two
  minutes of downtime, data untouched. **Where:** [method](production-moves.md).

*Where:* `docs/sop/production-release.md`, `docs/guides/operations-build-and-deploy.md`

### Short production pause for test refreshes
- **Decision:** the export copies files while production runs, then only the
  changes during a bounded pause; dumps are compressed after resuming.
- **Why:** the store grew and the old exporter exceeded its 100-second
  consistency limit; the pause is now about 45 seconds. **Where:** `tools/export_snapshot.py`.

*Where:* `docs/sop/test-data-refresh.md`, `docs/guides/operations-test-site.md`

### Test-only app access and safe contributions (P38)
- **Decision:** an app under test is blocked on production (unusable OAuth
  redirect URIs) and re-enabled on test after every refresh; the developer
  contributes by fork and pull request, only the owner merges, production
  changes only after test validation and owner confirmation.
- **Why:** forks keep write access with the owner; since the public release
  (P35) the main branch is also protected on GitHub. **Where:** `CONTRIBUTING.md`, P38.

*Where:* `docs/sop/test-site-deployment.md`, `docs/guides/operations-test-site.md`

### WhatsApp through frappe_whatsapp with signature checks

- **Replaced, 3 December 2026:** not built and not going to be; a company Telegram bot replaces WhatsApp (P178).
- **Decision:** use frappe_whatsapp (MIT) with Meta's Cloud API, wrapped to
  verify Meta's webhook signature (fail closed), with test copies limited to
  allowed recipient numbers.
- **Why:** the upstream webhook accepts unsigned posts; refreshed test data
  holds real contacts. **Where:** `erpnext_drive_integrations/whatsapp/`, P04.
- **Correction (26 November 2026, P92):** this is a plan, not built yet. The
  folder does not exist and frappe_whatsapp is not installed; the wrapper will
  be built with P04, and the decision above still applies when it is.
- **Where (SOP, guide):** no manual step: frappe_whatsapp is being evaluated and not in use; an SOP follows if it is adopted (P162).

### App menu in two columns above five apps
- **Decision:** the portal's auto-hiding app menu switches from one to two
  balanced vertical columns when it lists more than five apps; the home button is
  not counted so the layout does not change when it appears.
- **Why:** with seven or more apps a single column no longer fits short
  windows and needs scrolling. **Where:** `erpnext_drive_integrations/www/place_holder.html`,
  `tests/test_portal_menu_columns.py`, P58.
- **Replaced on 28 November 2026** by "One always-visible top bar on the Desk; applications only inside the Desk" (P111): there is no auto-hiding menu any more.
- **Where:** no manual step: Desk layout in code, replaced by the top bar; guide `docs/guides/desk-portal.md`.

### Forwarded headers are trusted on the SSO host's private entry point from the test VM only
- **Decision:** the SSO host's proxy trusts forwarded headers (`X-Forwarded-Uri` and the others) on the private
  tailnet entry point used by the test sign-in bridge, and only from the test VM's exact address. The public entry
  points never trust them. The Docker gateway address that was also on the bridge allow list is not trusted (it carries
  other host and container traffic), and is to be dropped from the allow list.
- **Why:** without it the proxy dropped the requested page, so the first sign-in on the test site (and the mobile app's
  sign-in) landed on the landing page. Trusting only the bridge's real source keeps others from setting those headers.
  Production-only setting: it cannot be exercised on the test site; it is checked in a browser right after it is
  applied. **Where:** `tools/sso_proxy_trust.py`, `tools/prepare_auth_bridge.py`, the test rebuild runbook, P65.

*Where:* `docs/guides/operations-test-site.md` (no manual step: the proxy settings come from the repository)

### A standing session routine, written into CLAUDE.md
- **Decision:** `CLAUDE.md` tells every session (and every contributor's AI agent) to
  read the latest handover and the priority list in the private operations
  repository at the start, to update that repository after every production change,
  and to write a handover when the owner closes the session. The private repository
  holds records and private assets only, never secrets.
- **Why:** continuity between sessions, machines and contributors without the owner
  re-asking, and records that never lag behind production (a stack was missed in one
  promotion and an incident went unrecorded until asked on 21 November 2026).
  **Where:** `CLAUDE.md`, P59.

*Where:* `docs/sop/session-records.md`, `docs/guides/operations-work-list-and-records.md`

### Work is organised in numbered P items, related ones taken up together
- **Decision:** every piece of planned work is a **P item**: a numbered, self-contained
  unit with a scope, a status and its dependencies, kept in the operations repository's
  pending list. Numbers are never changed or reused, and commits, pull requests, release
  records and handovers refer to them (for example P58). Related items (same module,
  same stack, same decision, or one depends on the other) are built on one branch,
  tested together and merged as one release, while each keeps its own status. The owner
  decides what starts and when; every group still follows branch, test, merge, `main`,
  production.
- **Why:** development stays modular, with each module reusable on its own, and
  continuity between working sessions, contributors and AI agents is simple: reading
  the item and its status is enough, with no need to replay earlier conversations.
  Grouping related items means a stack is changed and promoted once instead of several
  times. **Where:** `docs/pending.md` in the operations repository (priority order and
  usage at its top), `AGENTS.md` for the release order.

*Where:* `docs/sop/work-items.md`, `docs/guides/operations-work-list-and-records.md`

### The P list is published in full, with identifiers replaced
- **Decision:** the work list is kept in two forms: the private `docs/pending.md` in the
  operations repository (source of truth) and the public `docs/p-list.md`, generated from
  it. The public copy keeps every line, every reason and every priority; only the categories
  that identify the deploying organisation or its servers are replaced by placeholders (organisation
  name, host names, IP addresses, server paths and rollback folders, mail addresses, names of
  people and of third parties' internal products, business file names, links to private
  records). The generator never deletes or summarises a line, lists every substitution in a report
  and refuses to publish while any sensitive token survives.
- **Why:** the team and outside contributors need the roadmap and the reasons behind it to
  work in modules and take up related items together; detail must not be lost in the
  translation, and nothing identifying may leave the private repository. **Where:**
  `docs/p-list.md`, `CLAUDE.md` (session routine, step 5), the private `tools/publish_p_list.py`.

*Where:* `docs/sop/publish-p-list.md`, `docs/guides/operations-work-list-and-records.md`

### The P list is organised by app
- **Decision:** the work list is split into one list per app (ERP, portal, sign-in, Drive, editor, mail,
  DMS, Raven and Insights, mobile, test site) plus `general` for platform and security items that belong to
  no app; an index holds the usage rules, the priority order across all apps and by-app tables. An item has one
  home and names the other apps it touches, with a state (open, in progress, blocked, parked, recurring,
  done, closed). Numbers stay global. The split kept every line of every item.
- **Why:** changes now land in every app, and one long list made it hard to see what is open for the app
  being worked on; related items are taken up together per app, and the roadmap is easier to read for people
  who work on one app. **Where:** `docs/p-list.md` (index) and `docs/p-list/<app>.md`; the private source is
  `docs/pending.md` and `docs/pending/` in the operations repository.

*Where:* `docs/sop/work-items.md`, `docs/guides/operations-work-list-and-records.md`

### HR additions live in the one app as `custom_hr` (formerly the field-attendance part)
- **Decision:** our customisations stay in the single app `erpnext_drive_integrations`. Everything Frappe HR lacks
  for our HR work, and every HR function the mobile app needs, is built in its `custom_hr` part (the former `field`
  part, module "Cloud Field", renamed "Custom HR"). Frappe HR's own features are used as they are. The part adds no
  desk app icon (no `add_to_apps_screen`, no workspace; tested). DocType, role and page names stay unchanged; a
  migration patch renames the Module Def with Frappe's own rename before the DocTypes are synced, without touching
  records; the former `cloud_features` key `field` is still honoured.
- **Why:** owner, 22 November 2026: more HR functions will be built into this part than field attendance, and one
  app is easier to manage, review and upgrade than several. **Where:** `erpnext_drive_integrations/custom_hr/`,
  `erpnext_drive_integrations/patches.txt`, `tests/test_custom_hr.py`, `modules.json`.

### Self check-in with a selfie, approved by the project manager like team attendance; one attendance path

**Amended 26 November 2026:** the selfie is replaced by the biometric at each check-in (see "Self check-in uses
the biometric and the location fence, no selfie" above).

- **Decision:** employees with a login check in themselves through `custom_hr` (selfie, location inside the site's
  fence, the server's time), and every attendance, team or self, is approved by the site's approvers, singly or in
  bulk; HR attendance is created only on approval. Offline captures (self and team) carry the phone's clock and its
  measured difference to the server, are accepted for at most one day and are marked for the approver; an exact
  native clock follows with a development build. Sites can be set to need no approval (for example head office):
  there an online entry becomes HR attendance at once, while offline entries still go to the approvers. One
  attendance path, left to the administrator: a box in HR Settings (ticked on first install) blocks Frappe HR's own
  check-in on the server for everyone except the roles listed there, and keeps its button and automatic attendance
  on our sites' shifts off; unticked, our app leaves those settings alone.
- **Why:** owner, 22 November 2026: the project manager's approval is required for all attendance; Frappe HR has no
  selfie, no approval step for check-ins, takes the phone's clock and has no offline capture. Head-office staff
  need no approval, and the admin, not the code, decides who may still use Frappe HR's check-in (owner, same
  day). **Where:**
  `erpnext_drive_integrations/custom_hr/` (service, api, domain, setup, the Field Attendance Entry and Field Site
  Member DocTypes), `tests/test_custom_hr.py`, `custom_hr/integration_tests.py`.

### Contributor access to the test site: own key, deploy-only, never the owner's key
- **Decision:** a contributor who needs to install a branch on the test site gets their own SSH key (they send only
  the public half), bound to a dedicated account whose forced command can only deploy a branch of the public
  repository, with every deploy logged, plus access to the test host over the private network for that one port.
  The owner's personal keys are never shared. Until that exists, a maintainer reviews the branch and installs it.
- **Why:** a shared personal key cannot be revoked for one person, leaves no separate audit trail, and the test host
  holds test secrets and a restricted route to the production export. **Where:** P54, P67; asked for on
  21 November 2026 when the mobile app branch could not reach the test site.

*Where:* `docs/sop/test-site-deployment.md`, `docs/guides/operations-test-site.md`

### Tests import the real module under test
- **Decision:** unit tests may fake Frappe and external services, but not the project's own modules that the code
  under test imports; and the repository checks resolve imports of the project's own names.
- **Why:** a test that replaced `portal/combined.py` with a fake copy hid a leftover import of a function that does
  not exist, so every native app request failed with HTTP 500 on the test site (21 November 2026). **Where:**
  `tests/portal/test_mobile.py` (PR #15), P64, P68; the import check is `check_imports` in
  `tools/check_repository.py` (every import of the project's own modules, also inside functions, must name an
  existing module and name; it finds the P64 import when run on the code before its fix), rule in `AGENTS.md`.

*Where:* `docs/guides/operations-build-and-deploy.md` (no manual step: the repository check enforces it)

### The native app: owner decisions, one build guide, and a review workflow for agents (P50)
- **Decision:** the app's tabs are Today, Inbox, My HR and Menu; Chat, Mail and Drive stay separate apps and are
  not linked; every person can do in the app what their roles allow on the web. Incidents go to Raven threads the
  person chooses; approvals and their limits come from ERPNext workflows; English only for now; self check-in
  outside a site fence is refused by the server; remote wipe and at most one day of offline data; TestFlight for
  iPhones. Agents build from `mobile/BUILD-GUIDE.md` with a fixed workflow: explore, design with the data path of
  every feature, owner go, build, review agents and security review, tests, pull request, test site. Only
  vetted official plugins and skills are used (Anthropic, Expo, Callstack), read before installing.
- **Why:** owner, 22 November 2026: the app must be built like a production app, not "vibe-coded", and an
  externally written build guide contradicted the working sign-in, the one-app rule and existing modules.
  **Where:** `mobile/BUILD-GUIDE.md`, `mobile/AGENTS.md`, `mobile/README.md`, `tests/test_mobile_app.py`.

### Only open work stays in the P list
- **Decision:** a P item is removed from its app list as soon as the task is completed, or becomes redundant or
  irrelevant. It leaves one line in the closed log (number, title, app, outcome, date, reason), so numbers are never
  reused; its full text stays in the git history and the work itself in the release log and this file.
- **Why:** the lists are what people work from; finished items made them long and hid what is still open. **Where:**
  `docs/p-closed.md`, `docs/p-list/`, `CLAUDE.md` (session routine, step 6); the private `tools/p_close.py`.

*Where:* `docs/sop/work-items.md`, `docs/guides/operations-work-list-and-records.md`

### Sign-in settings the ERP depends on are one setting each, and tested against authentik (P49)
- **Decision:** the approval claim's name is one setting (`APPROVED_CLAIM` in the ERP, overridable per site), and a
  test fails when the ERP provider's scope mapping, the example mappings or the test clients send another name;
  after every ERP or sign-in deployment someone signs in once in a browser with a passkey. The invitation pages' and
  e-mails' brand name and template file names are profile settings, so an installation keeps the names authentik's
  database refers to. The webmail product name comes from its existing setting. The identity stack carries
  production's tuning: PostgreSQL `jit = off`, 3 GB for the authentik server, an explicit web worker lifetime (the
  pinned default of 1000 requests), and policy caching kept off as production runs it (origin unknown; a change is a
  separate, measured decision).
- **Why:** on 20 November 2026 production's ERP provider sent a legacy claim name while the ERP required
  `cloud_approved`, and new ERP sign-ins failed for days; production's pages, templates and tuning had drifted from
  the repository. Importing production's newer pages and templates follows separately. **Where:**
  `erpnext_drive_integrations/portal/sso.py`, `integrations/authentik/`, `tools/prepare_runtime.py`,
  `deployment/stacks/identity.compose.json`, `deployment/stacks/inputs.json`, `tests/test_signin_settings.py`.
- **Where:** SOP `docs/sop/sign-in-check-after-deploy.md`; guide `docs/guides/sign-in.md`.

### Demo test site: the portal at `/` once signed in, and the landing page options (P63, P60 closed)
- **Decision:** on a host that is both landing page and portal (the test site), `/` shows the landing page only to
  visitors without an ERP session; signed-in people get the portal at `/`, so the address bar is as clean as on a
  production ERP host. The rename of `/place_holder` to `/ezone` (P60) is dropped as redundant. The landing page gets
  profile options for a demo (tagline, entry label, a corner badge and its colour, a flower-and-bee drawing). On the
  test site the portal shows the logo alone (larger, no company name) and the clean address `/`, through that site's
  own settings (see the next entry). The test refresh buttons sit in one row beside the logo with their dates under
  them.
- **Why:** owner, 21 November 2026: the demo site should look like a neutral product, the entry should take one
  click and read "Apps", and the address should not show an internal page name. The landing page options default to
  the production look. **Where:** `tools/prepare_ingress.py`, `tools/prepare_runtime.py`,
  `integrations/website/`, `erpnext_drive_integrations/www/place_holder.*`, `public/test-refresh.*`.
- **Where (SOP, guide):** `docs/sop/website-front-page.md`, `docs/guides/insights-and-website.md` (P162).

### A daily upstream watch reports releases and flaws; it never upgrades (P62)
- **Decision:** once a day a watch compares every pinned component (locks, image digests, host components from a
  private profile) with public sources only (GitHub releases and advisories, OSV.dev, NVD, endoflife.date, the CISA
  list of actively exploited flaws) and writes a digest into a folder on the server: a baseline, a daily digest only
  when something is new, a weekly roll-up. Each finding carries severity, whether our version is affected, exposure,
  the fixed version and a rule-based recommendation (upgrade now, schedule, ignore); the owner decides. It runs on a
  host without production credentials, as an unprivileged user, with an optional read-only GitHub token; it never
  upgrades, commits, pushes or sends messages (alerts come with P72). The version behind each pinned image digest is
  recorded in the repository, because the images carry no reliable version.
- **Why:** owner, 21 November 2026: new releases and advisories reached us only by chance (the ONLYOFFICE sheet-view
  crash of 20 to 21 November had an upstream side). An upgrade stays a normal branch, test, merge and production
  change. **Where:** `tools/upstream_watch.py`, `deployment/upstream-watch.json`, `deployment/upstream-watch.*.example`,
  `deployment/upstream-watch.example.json`, `tests/test_upstream_watch.py`, `deployment/README.md`.

*Where:* `docs/sop/upstream-findings-decisions.md`, `docs/sop/security-advisories-and-adoption.md`, `docs/guides/operations-upstream-watch-and-copies.md`

### Production and test have separate asset sets
- **Decision:** each site's look (logo, favicons, names, landing page options and the portal page's look) comes from
  that site's own private settings and assets; shared code carries no site-specific look. The portal page reads its
  site-specific look from site settings (`cloud_portal_hide_entity_name`, `cloud_portal_logo_height`,
  `cloud_portal_logo_position`, `cloud_portal_clean_root_address`); with none set it is exactly production's page. The test site sets them through an
  allow list (`erp_site_settings` in its private profile); the test-only stylesheet styles only the test refresh row.
- **Why:** owner, 21 November 2026: a change to the test site's look must never change production. A guard test
  renders the page as production sees it and checks that every site-specific part sits inside its setting.
  **Where:** `erpnext_drive_integrations/www/place_holder.*`, `public/test-refresh.css`, `tools/prepare_test_profiles.py`,
  `tests/test_portal_site_look.py`.

*Where:* `docs/sop/replace-branding.md`, `docs/guides/operations-branding-and-client-identity.md`

### Every release lists the stacks it reaches and ends with a clean drift check (P59)
- **Decision:** a map in the repository says which stacks, setup steps, live settings and restarts each file
  reaches; every pull request carries the resulting promotion plan, and a promotion is finished only when the drift
  check on production reports every stack clean for the promoted commit (also run nightly). The drift check only
  reads: each stack's recorded commit against `main`, and served pages against local files. The ERP core image's loss
  to the nightly cleanup is documented; the fix comes with P71 (build once, registry).
- **Why:** owner, 21 November 2026: a production ERP release missed the website stack, and an earlier statement that
  one ERP swap carried the fix was wrong; production stacks are promoted one by one and nothing listed what a merge
  reached. **Where:** `deployment/promotion-map.json`, `tools/promotion_plan.py`, `tools/drift_check.py`,
  `deployment/drift-check.*`, `AGENTS.md`, `.github/pull_request_template.md`, `docs/production-moves.md`,
  `tests/test_promotion_plan.py`.

  **Follow-up:** read promotion rules from the target commit so a long-lived
  checker uses the current ownership map. Treat unmapped changed files as
  unknown. Compare public bytes against the live container asset where the
  deployed stack serves the file from its image.

*Where:* `docs/sop/production-release.md`, `docs/guides/operations-release-and-promotion.md`

### Private sheet views isolate filters; every person is kept in their own view (P61)
- **Decision:** a private sheet view exists only to keep each person's filters and sorting out of everyone
  else's work. Others may see the views, and other people's cursors stay visible (they only show where someone
  is working; data is shared, the last value entered in a cell wins). The editor keeps every person in their own
  view: a create or rename that ONLYOFFICE refuses (another person in View manager) is tried again, and a notice
  with "Back to my view" shows when someone stays in the Default view or another person's view.
- **Why:** owner, 23 November 2026, after filters reached other people. The first keeper (PR #12) tried once and
  gave up, so a refused attempt left the person in the shared Default view. The crash guard of PR #12 was checked
  against the pinned build (its method names are right) and now cleans the list in place. **Where:**
  `integrations/onlyoffice/editor-wopi.ejs`, `tests/test_onlyoffice_private_views.py`,
  `tests/test_onlyoffice_sheetview_filter.py`.
- **Where (SOP, guide):** `docs/sop/file-will-not-open.md`, `docs/guides/office-editor.md` (P162).

### Security before features and deployments
- **Decision:** every production promotion, upgrade or new dependency starts with a check of the official security
  advisories and release notes of what it ships, against the pinned versions; the result is recorded in the pull
  request and the release record, and a known high or critical flaw blocks the release unless the owner accepts it in
  writing. New software is adopted only after a licence, maintenance and security-history check recorded here.
- **Why:** on 21 November 2026 releases were promoted with Frappe v16.56.0 although a high-severity advisory
  (GHSA-vwqr-4mjv-ffrm, unauthorised sending of email, fixed in 16.60.1) had been published on 19 November; it was found
  only on 22 November by the first run of the upstream watch (P62). **Where:** `AGENTS.md`, the release log, P62.

*Where:* `docs/sop/security-advisories-and-adoption.md`, `docs/guides/operations-release-and-promotion.md`

### Editor file safety: see failed saves within minutes, never lose or delete edits (P61)
- **Decision:** a five-minute watch on the editor host raises an alarm on failed saves to Drive, edits the editor
  cannot apply and parked documents, copies every parked document to a root-only recovery folder, and checks disk and
  cache; a stuck document is closed for everyone only on request, after a forced save and a rescue. No tool deletes a
  parked document or a Drive file; people are told not to delete or re-upload a file that will not open. The editor gets
  five minutes to stop, so ONLYOFFICE's own shutdown routine saves every open document; before a host reboot the editor
  is stopped first. The cache is left to ONLYOFFICE's own hourly expiry.
- **Why:** owner, 21 November 2026, after a shared workbook became unusable and edits were parked unsaved on
  20 November: a file must never be left in that state. Nothing guarantees that a save never fails; the aim is that a
  failure is seen within minutes, no edit is lost and a stuck file is recoverable without deleting it. **Where:**
  `tools/editor_safety.py`, `integrations/onlyoffice/` (runbook, systemd and settings examples),
  `deployment/stacks/editor-onlyoffice.compose.json`, `docs/production-moves.md`, `tests/test_editor_safety.py`.
- **Where (SOP, guide):** `docs/sop/file-will-not-open.md`, `docs/sop/admin-alerts-and-daily-checks.md`, `docs/guides/office-editor.md` (P162).



## Engineer verification for field attendance

Configure the reporting relationship on the Field Site. An assigned engineer verifies a supervisor’s submission.
The engineer can also capture for workers assigned to that supervisor for the shift. These submissions are verified
automatically and retain the engineer’s identity and the applicable supervisor. Both paths require final approval by
a separate project manager before creating official HR Attendance. Teams without an engineer and employees who
check themselves in keep their existing workflows.

### Forward the test reset from trusted pull-request closure events (P71)

- **Decision:** An unmerged PR targeting main from a branch in this repository
  can request a test reset. The default-branch workflow passes the PR number
  to the private test workflow with a short-lived, repository-scoped GitHub App
  token. The workflow never checks out a PR or accepts credentials from it.
- **Why:** Test deployment uses a private runner. The private workflow verifies
  the closed PR and the currently deployed revision before it can restore main.
- **Dependency review:** GitHub's official MIT-licensed
  `actions/create-github-app-token` v3.4.0 was checked on 24 November 2026.
  The version is pinned to its commit. The official repository was active and
  no advisory matched in GitHub Security Advisories or OSV.
- **Where:** `.github/workflows/test-pr-close.yml`. Development was assisted by Codex.

*Where:* `docs/guides/operations-test-site.md` (no manual step: GitHub Actions restores the code when an unmerged test pull request closes)

### Keep only data refresh on the test Desk (P71)

- **Decision:** GitHub Actions restores the test code baseline after an unmerged
  test PR closes. Retire the Desk's code refresh button and its worker command.
  The one-way data refresh and its last successful refresh timestamp stay in use.
- **Where:** the test Desk, the test refresh API, and the data refresh worker.

*Where:* `docs/sop/test-data-refresh.md`, `docs/guides/operations-test-site.md`

### Private metrics and monitoring logs (P72)

- **Decision:** Run the workspace dashboard and storage on a host with spare
  memory. Use Grafana and Loki (AGPL-3.0), Prometheus, node_exporter, cAdvisor
  and Alloy (Apache-2.0). Keep the dashboard behind private HTTPS and metric
  and log storage on the monitoring network. Keep phone delivery disabled.
- **Why:** Preserve probe logs through application redeployments and use the
  same dashboard for host and container measurements. Versioned storage
  limits keep this deployment bounded.
- **Dependency review:** On 24 November 2026, official maintainers' releases,
  GitHub advisories and OSV were reviewed for the six pinned images. Grafana
  13.3.1 includes the November security fixes and does not use Elasticsearch
  or the image renderer here. Prometheus 3.16.0 is newer than the listed
  fixes in 3.11.3. No OSV commit match was returned for the six pins.
- **Where:** `integrations/monitoring/observability/`. AI-assisted by Codex.

*Where:* `docs/sop/admin-alerts-and-daily-checks.md`, `docs/guides/operations-monitoring-and-alerts.md`

### One register of our changes to upstream apps, walked on every upgrade (P89)

- **Decision:** Keep every change we make to software we did not write in
  `docs/upstream-customizations.md`: build-time patches, overrides, overlays on
  their screens, proxy rules, objects and settings made in their admin screens,
  and workarounds for their bugs. Each entry names the upgrade action
  (re-apply, re-check or none), how to test it and the upstream issue. A pull
  request that changes or starts relying on upstream behaviour updates the
  register; an upgrade walks the entries for that app on the test site. What
  cannot be public stays in a private companion in the operations repository.
- **Why:** These changes were spread over this log, the retained record, the
  handovers and the code, so an upgrade could silently undo one, above all a
  setting made by hand that no code reproduces. A CI check that the register
  is updated is deferred until the register has settled.
- **Where:** `docs/upstream-customizations.md`, `AGENTS.md`. AI-assisted by Claude Code.

*Where:* `docs/sop/upgrade-checklist.md`, `docs/guides/operations-upstream-changes-and-posts.md`

### Upgrade checks fail loudly on a changed upstream file, image or commit (P91)

- **Decision:** A patch on an upstream file must find every line it changes exactly
  once, or the build stops (frappe_docker's Containerfile, the Insights frontend
  patch). A file we replace whole is tied to the exact upstream version it was made
  from: `integrations/onlyoffice/upstream.json` records the image and the checksum of
  its own start page, and `overlay_base` in `integrations/mail/upstream.json` records
  the upstream checksum of every webmail file the overlay replaces. The tests fail
  when the image or commit changes without the record, and two tools refresh the
  record during an upgrade (`tools/refresh_editor_original.py`,
  `tools/refresh_webmail_overlay_base.py`). The upstream watch points every app
  with a workaround at its register entries and also reads the module compose
  files, so the monitoring images are watched.
- **Why:** Before, an upstream rewording silently dropped our pins, a changed import
  left the Insights sidebar broken at runtime, and an image or commit bump alone
  passed CI while mounting our old copy over the new upstream files (register
  entries BUILD-1, INSIGHTS-1, OFFICE-1, WEBMAIL-1). The generated build files are
  byte-identical before and after this change.
- **No test-site deploy for this change, by the owner's decision (26 November 2026, public #88; recorded for
  P162):** nothing that runs changed, so a byte-identical proof of the generated build files replaced the
  test-site deploy. This was the owner's exception for this change only; skipping the test site is always the
  owner's decision, recorded in the pull request, and never the agent's.
- **Where:** `tools/prepare_erp_image.py`, `integrations/insights/patch_session.py`,
  `tools/prepare_mail.py`, the two refresh tools, `tools/upstream_watch.py`,
  `deployment/upstream-watch.json`, their tests and module READMEs. AI-assisted by
  Claude Code.

*Where:* `docs/sop/upgrade-checklist.md`, `docs/sop/production-release.md`, `docs/guides/operations-upstream-watch-and-copies.md`,
`docs/guides/operations-release-and-promotion.md`

### Retired Collabora material removed; private operational names checked like client identity (P92)

- **Decision:** The Drive and deployment READMEs describe deploying ONLYOFFICE, not
  Collabora. The test ingress rule that guarded Collabora's admin paths now guards
  ONLYOFFICE's own status page and internal interface (`/info`, `/internal`, also
  under a version prefix); ONLYOFFICE 10 has no admin panel. The automatic identity
  check (P84) also fingerprints private operational names such as the hosting
  provider's, which `docs/retained.md` no longer names; git history is left as it
  is (owner). A correction note marks the WhatsApp wrapper as planned, not built.
- **Why:** The old instructions described a retired editor, the old rule guarded
  paths that do not exist, and the public P list already replaces the provider's
  name while one public record still carried it.
- **Where:** `integrations/drive/README.md`, `deployment/README.md`,
  `tools/prepare_ingress.py`, `.client-identity-fingerprints`, `docs/retained.md`,
  register entry OFFICE-7. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/client-identity-guard.md`, `docs/guides/office-editor.md` (P162).

*Where:* `docs/sop/client-identity-guard.md`, `docs/guides/operations-branding-and-client-identity.md`

### Every public name has its own certificate; no copied wildcard (P11)

- **Decision:** The production proxy obtains a Let's Encrypt certificate for every
  public name itself. The production names use the HTTP challenge it already used
  for some of them: a port-80 challenge route with a priority above every other
  port-80 route sends each name's challenge to Traefik
  (`own-certificate-acme-validation`). The relayed test names use a second resolver,
  `letsencrypt-tls`, with the TLS-ALPN challenge on port 443
  (`tools/coolify_proxy_tls_resolver.py`), because their port-80 challenges belong
  to the test host, which renews its own certificates through the relay. The
  wildcard certificate copied onto the proxy at the November migration is removed
  once both are live. A test checks that every name using the HTTP resolver has a
  challenge route that outranks the rest, and that the relay leaves port 80,
  challenges included, to the test host.
- **Why:** The copied wildcard had no renewal: Traefik cannot issue a wildcard with
  the HTTP challenge, and the DNS host has no API it can use. While any loaded
  certificate covers a name, Traefik does not request its own, and it does not look
  at the expiry date (Traefik 3.7.20, `getUncheckedDomains`). So ERP, sign-in, Drive,
  Respond, the website and the test site would all have failed on the wildcard's
  expiry. The wildcard was once needed for the test relay. That reason is gone,
  because the relay ends TLS on production and has its own certificate per name.
  Respond's host-wide port-80 redirect also sent challenges to HTTPS, where they
  fail. Traefik's HTTP challenge handler answers only its own tokens (404
  otherwise), so two hosts cannot share port-80 challenges for one name.
- **Consequence:** Adding the resolver restarts the proxy once (about 16 seconds).
  Removing the wildcard leaves a short gap: Traefik requests the new certificates
  only once nothing covers the names.
- **Where:** `deployment/config/proxy/office-acme.yml`, `tools/prepare_test_relay.py`,
  `tools/coolify_proxy_hosts.py`, `tools/coolify_proxy_tls_resolver.py`,
  `tests/test_rebuild_templates.py`, register entry PROXY-6. AI-assisted by Claude Code.

*Where:* `docs/sop/certificate-expiry.md`, `docs/guides/operations-build-and-deploy.md`, `docs/guides/operations-monitoring-and-alerts.md`

## Sign-out moves from the applications to the Desk (P53, 27 November 2026)

- **Decision:** Help, notifications, search and sign-out leave each application's own screen and
  become one set of controls on the Desk (the portal page), at the top right, with sign-out
  last. The bar shows on the Desk home only: while an application is open it is hidden, so it
  never covers that application's own controls, and the person returns to the Desk home to
  use it. This change is the first step: the bar and sign-out. The Desk asks each open
  application for unsaved work, warns the person, tells each application to end its own
  session, and then ends the single sign-on session. Inside the Desk every application's own
  sign-out item is hidden. An application opened on its own (a direct link) shows "Back to
  home" in its place, which opens the Desk.
- **How the Desk talks to the applications:** browser messages between the Desk and the
  application's frame, answered by our own script inside that application, with the person's
  existing session. Each side checks the other's address. The ERP server gets no per-person
  keys to the other applications; each application keeps deciding what the person may see.
  The later steps (notifications, search) use the same channel.
- **Why:** One place to sign out of everything is clearer than five, and a sign-out item in
  one application suggested it ended only that application. Asking the applications first
  avoids losing an open form, document or draft.
- **Consequence:** An application whose script is older than this change does not answer and
  is not waited for (2.5 seconds at most), so the stacks can be released one at a time. The
  unsaved-work answer covers an edited ERP form, the Drive text editor, an edited DMS document
  and an open mail composer; the office editor saves by itself. The application sessions
  still end on a sign-out from the single sign-on side, the shared-browser guard and the
  idle limit as before. Desktop and phone clients are not affected.
- **Where:** `erpnext_drive_integrations/www/place_holder.html`, `public/session.js`,
  `integrations/drive/workspace.js`, `integrations/dms/cloud_session/`,
  `integrations/mail/overlay/components/cloud-session-guard.tsx`, `tests/test_desk_signout.py`,
  register entries FRAPPE-4, DRIVE-1, DMS-1 and WEBMAIL-1. AI-assisted by Claude Code.

### Chat: one left pane with a drop-down per space; only our two clients may sign in (P73, P18, P111, P53; 29 November 2026)

- **Decision (owner, 29 November 2026):** "i need a neat simple layout in chat … merge 2 panes on left into one …
  search in 2 places can be removed … clicking a space (project) will give a drop down of rooms (departments)";
  people get no settings screen in chat; and "we dont allow using chat and email on other devices. its only our
  mobile app and desktop portal both access is controlled by passkeys".
- **Layout:** a module of Element Web's own plug-in interface, mounted into the unchanged image (no file of
  Element's is replaced, and nothing has to be built): one left pane with the spaces as headings and their rooms in
  drop-downs, "People" for one-to-one chats; Element's space strip, room list (with its search box, filter chips and
  "+"), space page, settings screen and prompts are hidden; the message box says "Send a message…". Inside the
  Desk it follows the Desk's mode and font size, runs Element's own message search for the Desk's search (P53), and
  ends its session on the Desk's sign-out. Register entry CHAT-8.
- **Clients:** MAS knows exactly two clients, the Desk's chat screen and our phone app; the old-style login other
  apps use is not served; registering a new client is refused at the proxy, because MAS 1.30.0 has no setting for
  it; signing in by a code from another device is off. Register entry CHAT-9.
- **No consent page (decided through the main session, 29 November 2026):** MAS 1.30.0 asks for consent at every
  sign-in and has no setting to skip it, so the stack mounts MAS's own templates with a consent page that continues
  by itself for our two clients; the first sign-in's "import your data" page is skipped by MAS's own setting.
  Checked against the pinned image, so an upgrade fails loudly until it is redone. Register entry CHAT-10.
  Considered: a patched MAS image (a source patch to rebuild and publish at every upgrade); accepting the page until
  upstream #6199 lands; not ending the chat session on the Desk's sign-out (breaks the one sign-out).
- **Considered:** our own image of Element with patched files (more to rebuild at every upgrade, for nothing the
  plug-in interface cannot do); only settings and styles (cannot make the drop-down); our own chat screen for the
  browser (a whole chat program to keep while the phone app builds its own); another client such as Cinny (also two
  panes).
- **Where:** `integrations/chat/web-module/`, `integrations/chat/element-config.json`, `integrations/chat/configure.py`,
  `tools/prepare_ingress.py`, `deployment/stacks/chat.compose.json`, `tests/test_chat_web_module.py`,
  `tests/test_chat_stack.py`. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/mailboxes-and-membership.md`, `docs/guides/chat.md`; no manual step: the layout is built in; only our two clients can sign in (P162).

### Chat: spaces and department rooms, no encryption, other servers off; Cameras kept apart (P73, P87, P50; 29 November 2026)

- **Decision (owner, 29 November 2026, answering four questions):**
  - **Layout:** a space per office or site, a room per department inside it, each conversation a thread inside a
    room. The company's list of spaces and rooms is private (site setting `chat_spaces`); the bot makes them.
  - **Incidents are posted in the department's room;** there is no incidents room and no incidents button in the
    phone app.
  - **A thread is archived 72 hours after its last message** (owner, 29 November 2026): shown apart, back on a new
    reply; not closed by a tick. Matrix has no archived thread; the phone app does this.
  - **Cameras stay separate from chat:** no camera events in chat. Cameras is an application of its own (P87).
- **No encryption at all** (owner): no room may be encrypted, enforced by the chat server (register CHAT-2).
  Rooms encrypted before cannot be changed by Matrix; the test chat had none.
- **Other Matrix servers** (owner): the administrator may allow or stop people chatting with people of other
  servers; it is off. A deployment setting, `CI_CHAT_CONFIGURE_FEDERATION`. Company rooms stay on our server
  either way.
- **Phone app** (owner, 29 November 2026): the bottom bar was first **Inbox, Cockpit, Chat, More**, then the
  same day **Cockpit, Tasks, Inbox, Chat, More**, opening on Cockpit. The entry "the phone app has five places"
  (P50, P121) is the record; this entry does not repeat it.
- **Who is in which space and room** (owner, 29 November 2026: "yes", with the designation levels of P121): a
  site's people from the field sites they are assigned to, head-office people from their employee record, rooms
  by department; top management in every room, a department head in their departments' rooms everywhere, a
  project manager in every room of their projects' spaces; designations without a login in nothing. The table is
  in `erpnext_drive_integrations/chat_rooms/README.md`.
- **Where:** `integrations/chat/configure.py`, `erpnext_drive_integrations/chat_rooms/`, `tools/prepare_ingress.py`,
  `tools/prepare_test_profiles.py`. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/chat-spaces-and-rooms.md`, `docs/sop/cameras.md`, `docs/guides/chat.md`, `docs/guides/cameras.md` (P162).

### Alerts in the native app: Google's messaging library, and every word written by the app (P50, P108)

- **Decision:** The native Android app receives alerts through Firebase Cloud Messaging
  (`firebase-messaging` 26.0.2), the messaging part only: no analytics, no crash reports,
  no advertising ID. There is no settings file in the project and no build plug-in for it;
  the four values the library needs are private build properties, as the server address
  is. A signal carries a kind and short fields only. Every word an alert shows is a fixed
  sentence in the app (`core/Alerts.kt`); nothing the app shows is ever taken from a signal, and
  an unknown kind is dropped. The server must send data-only signals: one that carries a
  ready-made notification text is shown by Google's library itself while the app is in
  the background, without asking the app. The phone remembers a short fingerprint of each
  waiting reference (at most 500) so it can count and remove, never the reference. A
  phone without its key shows no alert. An alert decides nothing: a
  tap opens the app, which asks for the fingerprint first. A lost key removes every alert.
  The phone asks Google for a delivery address only when the app asks for one.
- **Why:** An Android app that is closed can only be reached through this service; the
  earlier app used the same service through a packaged library. Writing the words in the
  app means a wrong or forged signal cannot put a name or an amount on a locked phone.
  Leaving out the settings file keeps a deployment's identity out of this repository and
  removes one build tool.
- **Consequence:** The library makes its own connection to Google, the one exception to
  "the app talks to one server". Google learns that the app is installed on a phone,
  when a signal is delivered, and the signal's short fields: its kind, a short code for
  the sort of thing (payment, attendance ...) and the server's mark of the waiting thing:
  32 characters made with a key of the server's own, different for every person, that say
  nothing by themselves (the owner's shapes of 28 November 2026; before that the signal
  carried the document's type and name). The phone finds the thing behind a mark in the
  server's "what waits for me" list.
  A "decided elsewhere" signal that gets lost leaves a count too high until the real
  Inbox sets it right (not built yet). The fingerprint match is known to the phone only;
  the server gets no proof of it (open with the owner). Phones without Google services
  get no alerts this way. The merged app also
  carries the library's own permissions (network state, wake lock, receiving messages).
- **Checked:** version published 11 November 2026 (older than two weeks); all 63 resolved
  library versions asked in OSV on 28 November 2026, none used by the app has an open
  advisory; every one has its checksum in `gradle/verification-metadata.xml`, recorded by Gradle at
  the first download and not compared with a second source.
- **Where:** `mobile-native/core/.../Alerts.kt`, `mobile-native/app/.../AlertCenter.kt`,
  `AlertsScreen.kt`, `tests/test_mobile_native.py`. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/phone-alert-key.md`, `docs/guides/notifications-and-phone-alerts.md` (P162).

### Native app: the approval's full page also while the phone is in use, by the person's own switch (P50, P108)

- **Decision:** The native Android app asks for `SYSTEM_ALERT_WINDOW` ("display over other
  apps"). It is used for one thing: when an approval rings while the phone is unlocked and
  in use, the app opens its own full page (`RingActivity`), the same page a locked phone
  shows. Only where the person switched it on in the phone's settings; the Alerts screen
  says what happens without it and leads to the switch. The app draws no window over any
  other app. Decided by the developer on 28 November 2026: both, according to the phone.
- **Why:** Android shows an app's full page by itself only on a locked or dark phone; on a
  phone in use it shows a banner. People who decide approvals asked for the full page in
  both cases. On current Android an app may open a page from the background only in a few
  cases; this switch is the one a person can give an app.
- **Consequence:** Phones without the setting (phones with little memory) and people who
  leave it off get the banner, which rings and carries Approve, Reject and Remind. The
  page shows fixed words only and decides nothing. It opens only for an approval the phone
  did not know yet or a reminder the person asked for, never during a call, at most once
  a minute, and its buttons answer only after a moment. The store may ask for a reason
  for this permission at release. A repository test holds that nothing is drawn over other apps.
- **Where:** `mobile-native/app/.../AlertCenter.kt` (`onTop`, `inUse`, `show`),
  `AlertsScreen.kt`, `AndroidManifest.xml`, `tests/test_mobile_native.py`. AI-assisted by
  Claude Code.
- **Where (SOP, guide):** `docs/guides/notifications-and-phone-alerts.md`; no manual step: each person sets it in the app (P162).

### One always-visible top bar on the Desk; applications only inside the Desk (P111, P112, P114, P115, P116)

- **Decision (owner, 28 November 2026):** The Desk gets one always-visible top bar in place of the
  auto-hiding menu and of the small bar at the top right (P53 step 1). From the left: the brand icon
  (full screen), the applications in a strip that scrolls inside its own space, on the test site the
  refresh button, then search, notifications and the person's button (a squarish button with the
  initial) whose menu holds About, font size, mode (light, dark, automatic) and Sign out.
- **Universal search and notifications:** one of each for all applications. The Desk asks the business
  system directly and every other application through that application's own page, with the person's
  own session there; an application answers with titles and paths only, and the Desk opens a path only
  inside the application that named it. Applications not opened yet are loaded hidden at the first
  search. A hidden application can never take the person to a sign-in page (found on the test site).
- **About** shows our application under the name the business system installs it
  (`erpnext_drive_integrations`, P113) with its version and the link to this repository, the installed
  Frappe applications with versions, and the other applications with the versions we pin
  (`tools/about_components.py` writes that list from `deployment/upstream-watch.json`; a test fails
  when they differ). The Unformat mark in About is written into the page and not read from the assets
  folder, so it stays whatever branding a deployment sets.
- **Inside the Desk the applications give up their own header band** (the bar takes its place):
  Drive's blue band (P115), the DMS's green band and logo (P114; Paperless-ngx stays named with its
  version in its own left pane and in About; the band's Upload button is not replaced). Drive also:
  Preferences beneath Deleted files, the "open side bar" button left of the view buttons, Spaces as
  the first screen, and a space's top level shown like a folder (the large tile hidden, its
  three-dots menu beside the name). The business system hides its own search, notification and help
  rows. A help entry that is only a link to online documentation is removed.
- **Applications are not opened on their own (P112):** the proxy sends a person's page visit to an
  application's own address (a GET with `Sec-Fetch-Dest: document`) to the Desk, which opens the
  application at the same place (`/place_holder#drive:/files/...`). Only listed page addresses are
  redirected; what programs and outsiders use keeps answering (sync clients, mail programs, the phone
  application, editor and sign-in callbacks, public share links, webmail's pop-out windows). A
  deployment can switch the rule off (`apps_only_inside_desk`).
- **Mail inside the Desk has one left pane (P116):** the narrow first pane is not drawn as a pane; its
  five entries (mail, calendar, contacts, settings, add) sit in one row beneath the account name, its
  notification, keyboard-shortcut and account buttons are hidden (the shortcuts keep working), and the
  folder pane cannot be folded. On the calendar, contacts and settings pages, which have no folder
  pane, the row lies across the top. Wide screens only; on a phone the webmail keeps its own layout.
- **Not in this change:** the chat screen inside the Desk (it still opens in its own tab, because its
  sign-in pages refuse frames); the mode inside Mail, Drive and the editor, and font size inside the
  editor; search and notifications from Mail. "Back to home" in the applications
  (P53) stays in the code for a deployment that switches the redirect off.
- **Consequence:** The site settings for the Desk logo's height and position no longer change
  anything (the logo sits in the bar). The older tests of the two-column menu are replaced by
  `tests/test_desk_top_bar.py`. Font size uses the browser's page zoom inside each application.
- **Where:** no manual step: Desk layout in code; guide `docs/guides/desk-portal.md`. Also: `erpnext_drive_integrations/www/place_holder.*`, `portal/desk.py`,
  `portal/components.json`, `public/session.js`, `integrations/drive/workspace.js`,
  `integrations/dms/cloud_session/`, `integrations/mail/overlay/components/cloud-session-guard.tsx`,
  `tools/prepare_ingress.py`, `tools/about_components.py`, register entries FRAPPE-5, FRAPPE-7,
  DRIVE-1, DMS-1, WEBMAIL-1 and PROXY-7. AI-assisted by Claude Code.
- **Replaced in part:** the universal search by "Each application's own search again; the Desk keeps no search box" (30 November 2026), and the bell by "The brand icon is the Home button; no full screen, no bell" (29 November 2026), notifications moving into the Inbox (P121). The bar itself stands.

### The applications' left panes inside the Desk; chat inside the Desk; one mode for all (P111, P114, P115, P116)

- **Decision (owner, 28 November 2026, after a look at the test site):**
  - **Business system (every Desk application):** My Settings, Manage Dock and Reload leave the user menu at
    the bottom left and sit just above Edit Sidebar in its style; each runs the framework's own action. The
    user button is not drawn when nothing else is left in its menu. Insights' left pane has no Collapse button.
  - **Drive:** the left pane has no fold button; the Preferences page keeps a left pane (Drive draws that page
    without one, so a copy of the pane stands beside it); the three dots of a space's top level are an element
    of the path line itself and open Drive's own menu at that place (placed by coordinates before, they sat
    wrong and stayed behind when the pane changed width).
  - **DMS:** no fold button and a narrower left pane (204 px); "Manage" and "Administration" are drop-downs
    whose entries open beneath them, "Attributes" keeps the drop-down Paperless gives it, Dashboard and
    Documents are untouched; the last line names Paperless-ngx and its version without a link.
- **The chat screen is an application inside the Desk** (asked for on 28 November). This reverses the choice
  made with the chat screen (P73): it opened in its own tab and refused every frame, because its sign-in
  passes through pages of the chat sign-in service that forbid frames. The proxy now lets the chat screen and
  those sign-in pages be shown inside the Desk and inside no other page (`frame-ancestors` names the Desk
  alone), and a page visit to the chat screen's own address goes to the Desk (P112).
- **One mode for all:** the Desk's choice of light, dark or automatic now reaches Mail (its own theme
  setting), Drive (its theme, with one reload of Drive per change and never while a file is open in an
  editor) and the DMS, besides the bar and the business system. The Desk repeats font size and mode shortly
  after an application loads, because some start listening a moment later.
- **Mail answers the Desk:** search (JMAP search with the person's session; a result opens that message) and
  the bell (the number of unread messages in the inbox).
- **Not done then (done on 29 November 2026, see "Drive, the DMS and the editor after the owner's look"):**
  the mode inside the office editor. Its header, strips and sheet headers were built on fixed light greys by
  earlier decisions ("always the light theme"); a dark editor means redoing those colours. The Cameras application is not built.
- **Where:** no manual step: Desk layout in code; guide `docs/guides/desk-portal.md`. Also: `public/module-header-20261115.js`, `public/session.js`, `www/place_holder.*`,
  `integrations/drive/workspace.js`, `integrations/dms/cloud_session/session.js`,
  `integrations/mail/overlay/components/cloud-session-guard.tsx`, `tools/prepare_ingress.py`; register entries
  FRAPPE-5, DRIVE-1, DMS-1, WEBMAIL-1, CHAT-7, PROXY-7. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/drive-and-work-photos.md`, `docs/guides/mail.md`, `docs/guides/chat.md`, `docs/guides/documents-dms.md`; no manual step: screen behaviour inside the Desk (P162).

### Drive, the DMS and the editor after the owner's look (P111, P53; 29 November 2026)

- **Decision (owner, 29 November 2026, after looking at the test site):**
  - **Drive:** on Preferences the open entry keeps Drive's own look under the mouse (its icon disappeared);
    our copy of the left pane folds where Drive's own pane does (below 640 px); on a narrow screen the spaces
    are compact rows (Drive's table view) instead of big tiles, while the computer keeps its view.
  - **DMS:** Manage, Attributes and Administration are one group of three drop-downs with the same indent,
    spacing and arrow (Attributes had a round "+"); no icons in Attributes; "Paperless-ngx v…" is plain text
    at the foot of the pane, without the round (i) and its "check for updates" box (update checks stay off:
    our upstream watch does that job).
  - **The office editor follows the mode** ("apps are not respecting dark mode"). This reverses "always the
    light theme" (P42): light keeps the agreed greys exactly; dark uses ONLYOFFICE's dark theme, with the
    editor's own dark colours where we had fixed greys, so the strip's icons stay visible (the reason dark
    was refused on 18 November). The document page itself may stay white, as in ONLYOFFICE's own dark theme.
  - **Search (P53):** Drive and the DMS tell the Desk when they are ready and run their own search when the
    Desk asks: Drive's results page, the DMS's documents list with the words as its full-text query.
- **Where:** `integrations/drive/workspace.js`, `integrations/dms/cloud_session/session.js` and
  `middleware.py`, `integrations/onlyoffice/editor-wopi.ejs`; register entries DRIVE-1, DMS-1 and OFFICE-1.
- **Where (SOP, guide):** `docs/guides/drive-and-work-photos.md`, `docs/guides/documents-dms.md`, `docs/guides/office-editor.md`; no manual step: screen behaviour inside the Desk (P162).

### The brand icon is the Home button; no full screen, no bell (P111, P121; 29 November 2026)

- **Decision (owner, 29 November 2026):** the brand icon at the left of the Desk's bar "will act as Home button":
  it minimises every application and shows the Desk's home. Full screen is "not required anymore", so the bar
  has no full-screen button and the user menu none either. The house icon at the start of the application strip
  goes, since the brand icon does its job. Search stays in the bar.
- **The bell leaves the bar:** alerts and notifications move into one Inbox, which becomes the Desk's home (P121).
  Until the Inbox is built the Desk still collects every application's notifications, but shows them nowhere.
- **Where:** no manual step: Desk layout in code; guide `docs/guides/desk-portal.md`. Also: `www/place_holder.html`. AI-assisted by Claude Code.

### Our own copies of everything we pin, and a licence hold (P124)

- **Decision (owner, 30 November 2026):** we keep our own copy of exactly what we run from every upstream project,
  so a rebuild does not depend on the publisher still serving it ("option C"). `tools/upstream_copies.py` reads the
  upstream watch's inventory and copies every image pinned by digest (the index and our platform's manifest, config
  and layers), the source of every component pinned by commit with its licence files, and the release files the ERP
  build downloads (frappe-bench, Node.js, Yarn), checking every byte against the publisher's digest or checksum. It
  runs daily on the test VM into a content-addressed store that is synced to a versioned RustFS bucket the job
  cannot purge, and in a GitHub Actions run of the private repository that pushes the same copies to a private
  container registry (images keep their digest). Copies are never removed. The servers keep downloading from the
  publishers; switching them to our copies for every deploy ("option D") is left for later, per app, because it makes
  the copy store part of every production deploy.
- **Decision (owner, 30 November 2026):** if an upstream changes its licence in a way that affects us, we stay on the
  last version under a suitable licence and part ways with them. `deployment/licence-policy.json` lists the licences
  we accept, by strength. The watch compares the licence of the version we pin with the default branch and the newest
  release: a licence not on the list is an urgent **hold**; a stronger copyleft goes to the owner to review. A
  recorded hold makes the tests fail if the pin moves past its last suitable version.
- **Why:** a plain GitHub fork is manual, sits on the same platform as the original, and copies only the source,
  while we deploy images and release files. Deleted projects, takedowns, suspended accounts, removed images (the 2025
  Bitnami removal) and licence changes have all broken other setups. Nothing new is adopted: the copy tool uses only
  Python's standard library and the registries' public API; the bucket upload uses the backups' pinned AWS CLI image
  and storage hardening. Measured on 30 November 2026: the 20 digest-pinned images are 4.2 GB to download.
- **Where:** `tools/upstream_copies.py`, `tools/upstream_watch.py`, `deployment/licence-policy.json`,
  `deployment/upstream-copies.service.example` and `.timer.example`, their tests, `docs/sop/upstream-copies-restore.md`,
  `docs/sop/upstream-licence-change.md`, `docs/disaster-recovery.md`. AI-assisted by Claude Code.

*Where:* `docs/sop/upstream-copies-restore.md`, `docs/sop/upstream-licence-change.md`, `docs/sop/quarterly-recovery-check.md`, `docs/guides/operations-upstream-watch-and-copies.md`

### Apple users: Apple Passwords until the Apple app, then one key per device (P82, P50)

- **Decision (owner, 30 November 2026):** Android keeps the signed APK we host, with the sign-in key created inside
  ERP Mobile. On Apple devices, Apple Passwords holds the keys for now: every Apple user is put in the Apple exception
  group (no longer kept small) until the Apple version of ERP Mobile exists. That app will create one key per device,
  on the iPhone and on the iPad, each in the device's secure hardware and marked this-device-only, locked to the
  biometrics enrolled at sign-up and checked with Apple App Attest; each device is approved by the admin, so an iPad
  can sign in by itself without the phone. When a person has set up the app, the admin takes them out of the group
  and their Apple Passwords key is refused.
- **Decision (owner, 30 November 2026): two devices, tablets on request.** Each person has one phone and one
  computer; the newest sign-in of a kind ends the older one. A tablet, Android or iPad, is enrolled only on request
  and approved by the admin, with a key of its own that signs in that tablet only: it cannot sign in a computer by
  QR, the phone or any other session. Until the Apple app exists, the Apple group keeps its extra tablet session,
  because Apple Passwords keys cannot be tied to one device.
- **Why:** no Apple app exists yet, and an Apple user outside the group could not sign in at all. Apple Passwords
  keys copy to every device on the person's Apple ID and can be shared, so one phone per person cannot be enforced for
  them: this is accepted until the Apple app, which keeps each key in one device as the Android app does. The group is
  the switch that moves people off Apple Passwords one by one.
- **Where:** SOP `docs/sop/sign-in-groups.md`, `docs/sop/device-and-session-review.md`, `docs/sop/how-we-use-the-system.md`; guide `docs/guides/sign-in.md`. Also: `docs/sop/how-we-use-the-system.md`; the work items P82 and P50. Nothing changes in the sign-in
  configuration. AI-assisted by Claude Code.

### One alert inbox for the admin (P72, P53)

- **Decision:** Every check on every server reports to one inbox in ERP (the System Alert record and the
  `/admin-alerts` page) through one sender, `tools/send_alert.py`, with a token per server (source); ERP keeps
  only each token's SHA-256 in site config. Each problem has a key, so a repeat updates one record, a passing
  check resolves it and a new failure reopens it. Who is an admin comes from site config (`cloud_alerts.role`),
  defaulting to System Manager, because ERP roles are not mapped from sign-in groups. The admin reaches the
  inbox through an **Alerts** entry on the Desk with the unread count, not an inline widget, because the Desk is
  an app-frame shell: each entry opens a page in the frame. Critical alerts are mailed at once (and their
  resolve; at most once an hour per alert, so a flapping check cannot flood the mailbox), everything still open is summarised in one mail a day, and when ERP cannot be reached the sender
  mails a critical alert directly through the host-check mail sender. The token travels in `X-Alert-Token`,
  because Frappe refuses any request with an unknown two-part `Authorization` header before a guest method runs.
  Stage 2 wires the existing checks to the sender and opens a narrow proxy route for the report method only.
- **Why:** owner, 26 November 2026: alerts nobody watches are no alerts, and the admin is the one who acts. One
  inbox with one record per problem avoids a mail per check run; the direct fallback covers the case where the
  inbox itself is down.
- **Where:** `erpnext_drive_integrations/admin_alerts/`, `erpnext_drive_integrations/www/admin_alerts.*`,
  `erpnext_drive_integrations/www/place_holder.py`, `tools/send_alert.py`, SOP F5. AI-assisted by Claude Code.
- **Replaced in part on 29 November 2026** by "One Inbox is the home of the Desk and the phone" (P121): there is no Alerts entry on the Desk; alerts move into the Inbox, and until then `/admin-alerts` is opened directly. The rest of this entry stands.
- **Where (SOP, guide):** `docs/sop/admin-alerts-and-daily-checks.md`, `docs/sop/host-checks-install.md`, `docs/guides/admin-alerts.md` (P162).

*Where:* `docs/sop/admin-alerts-and-daily-checks.md`, `docs/guides/operations-monitoring-and-alerts.md`

### Every check reports to the alert inbox (P72, stage 2)

- **Decision:** every existing check runs through the alert sender in its systemd unit, with its own command
  unchanged after `/usr/bin/python3 /opt/cloud-alerts/send_alert.py run --if-configured --key ... --`: boot check
  and restart watch (rendered by `tools/render_host_checks.py`), HTTPS and certificate probe, backup and
  restore-drill monitors, drift check, editor file safety watch and upstream watch; since main was merged in
  (30 November 2026) also the office editor check (P80) and both steps of the upstream copies job (P124). Keys and
  severities are in the
  module README; drift (exit 2) is a warning and a drift check that could not run is critical; an upstream
  "upgrade now" (exit 2) is critical through a new `--critical-exit` option. `--if-configured` makes the sender
  replace itself with the check when `/etc/cloud-alerts/config.json` is absent, so a server without the sender set
  up runs its checks exactly as before; the sender file and the `cloud-alerts` group are still installed on every
  server first, because the units name them. The config is 0644 without secrets; the token file is
  0640 root:cloud-alerts, and the two units that run as a dynamic user get `SupplementaryGroups=cloud-alerts`
  (`ProtectSystem=strict` already leaves `/etc` readable, so no `ReadOnlyPaths` is added). The backup and
  restore-drill monitors drop `PrivateNetwork`, which would cut the sender off, and the three monitors' start
  timeouts grow to leave room for the sender and its fallback mail.
- **Route:** servers reach the report method over the tailnet only. Production: one POST-only router for the report
  path on the private entry point `mailprivate` (the one the mail routes already use, bound to the tailnet
  address), to the ERP service the other ERP exception routes use, identity and Authorization headers removed, no
  sign-in gate, above the other ERP exception routes; the public entry point keeps the ERP behind the gate, and a
  test fails if any route file serves the path elsewhere. Test site: its ingress has only the public entry point,
  so the smallest change consistent with its other private-only routes (the ONLYOFFICE status pages and the mail
  admin) is the same router limited by the existing `private-admin` allow list (tailnet range and localhost).
  Because the test site's public names are relayed from production, the ingress now refuses a profile whose relay
  source lies inside those private networks; otherwise every private-only test route would be public through the
  relay.
- **Why:** owner, 26 November 2026: alerts nobody reads are no alerts. Wrapping each unit keeps every check's own
  behaviour and journal output, adds the inbox in one place, and needs no change to the checks themselves. The
  dynamic-user units cannot read the root-only SMTP password of the fallback mail; giving that dedicated alert
  account's password file to the `cloud-alerts` group is left to the owner per server.
- **Where:** `tools/send_alert.py`, `tools/render_host_checks.py`, `integrations/monitoring/*.service`,
  `deployment/drift-check.service.example`, `deployment/upstream-watch.service.example`,
  `integrations/onlyoffice/editor-safety.service.example`, `deployment/cloud-alerts.example.json`,
  `deployment/config/proxy/cloud-alert-report.yaml`, `tools/prepare_ingress.py`, register entry PROXY-7,
  `erpnext_drive_integrations/admin_alerts/README.md`, SOP F5. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/sop/admin-alerts-and-daily-checks.md`, `docs/sop/host-checks-install.md`, `docs/guides/admin-alerts.md` (P162).

*Where:* `docs/sop/admin-alerts-and-daily-checks.md`, `docs/sop/host-checks-install.md`, `docs/guides/operations-monitoring-and-alerts.md`

### Every upstream finding gets a decision; the watch reads what the NAS really runs (P130)

- **Decision (owner, 30 November 2026):** every finding of the upstream watch that asks for action (hold, upgrade
  now, schedule) gets a written decision in `docs/upstream-findings.json` within `decide_within_days` (a profile
  setting, 7 by default, 1 to 30): not affected, false positive, upgrade (with its P item), wait (with a P item and an
  until date), or a risk accepted by the owner in writing. The digest shows the decision beside the finding; one
  still without a decision after the set days is an `ALERT` line and a warning in the alert inbox. The watch reads the
  TrueNAS server's own version and update state and every app's installed and latest version over its API
  (`tools/truenas_versions.py`, JSON-RPC over a websocket, a read-only key, the certificate pinned), and uses them
  instead of the versions typed into its profile; the updates TrueNAS offers become findings too. Advisories that name
  bare pre-release labels ("alpha.79") are completed from the project's tags before they are compared.
- **Why:** on 30 November 2026 the NAS showed updates for RustFS and Tailscale. The watch had reported RustFS's
  1.0.7 and seven advisories since 26 November, under "Schedule", and nobody had decided them; it was silent on
  Tailscale because its profile said 1.104.7 while the NAS ran 1.104.2 (before the fixes of TS-2026-014 to 017).
  Only "upgrade now" was raised at session start; the rest piled up (68 open). The seven RustFS advisories were
  fixed in 1.0.0 pre-releases: not affected once the labels are read.
- **Where:** `tools/upstream_watch.py`, `tools/truenas_versions.py`, `docs/upstream-findings.json`,
  `deployment/upstream-watch.service.example` and `.example.json`, `tests/test_findings_decisions.py`,
  `docs/sop/upstream-findings-decisions.md`. Nothing new is adopted: Python's standard library and TrueNAS's own
  API. AI-assisted by Claude Code.

*Where:* `docs/sop/upstream-findings-decisions.md`, `docs/guides/operations-upstream-watch-and-copies.md`

### Native app: the five places, Tasks, HR and Chat screens, and settings instead of fixed values (P50, P121, P73)

- **Decision (owner, 29 November 2026; built 30 November 2026):** the native app's bar is Cockpit, Tasks, Inbox,
  Chat, More and opens on Cockpit; Mail and HR are under More, which is in three groups. A mail alert opens More,
  Mail. A real build shows none of the unfinished places and no made-up count.
- **Decision (developer, 30 November 2026): operational choices are settings, not code.** The developer decides
  only the application and business logic; every operational procedure (who signs what with a fingerprint, counts,
  time windows, what is shown as waiting, chat posting and pinning, modules on or off, the lock's numbers within
  hard limits) is a setting the admin configures on the server. The app reads one `settings` object from
  `bootstrap` and keeps the defaults in one place (`core` `AppSettings`); a missing, wrong or out-of-range value
  never crashes it and is never used. Fixed in the app whatever the settings say: every approval and every decision
  for someone else is signed with the fingerprint; the lock stays within 1 to 30 minutes away, 3 to 10 misses and
  1 to 24 hours without a connection (a value outside goes to the nearest limit).
- **Built against stand-ins (test builds only), on the owner's drafts:** Tasks on #169's rules (one test per row of
  its path table), Chat on #171's layout (spaces, department rooms, conversations archived after 72 hours,
  "Make a task" for managers), HR (leave with its rules, my attendance, payslips hidden until asked, holidays).
  Every new save carries a request ID kept across retries; after a lost answer the form is locked to "Try again"
  or "Discard".
- **Why:** a change of mind by the admin must not need a release, and the same app must fit another company. The
  rules module is tested on the computer's Java but runs on the phone's: `LocalDate.EPOCH` passed every check and
  crashed on a phone, so a test now refuses parts of Java that Android lacks.
- **Owner's review (30 November 2026):** the lock's defaults are the owner's numbers of 27 November (3 minutes
  away, 5 misses, 12 hours without a connection), within the hard limits above. A new task's due date is a fixed
  rule (today or later, the server's `check_due_for_new`), not a setting: B52 was removed. "Make a task" from a chat
  message (B40) is `managers` or `nobody`, one task per message.
- **Consequence:** the server parts are still open: `bootstrap.settings`, the calls to apply for and cancel leave,
  the room flags and the manager level for chat, sign-in (P105 part 4). The task calls with `request_id` are on
  main (#202); connecting the screens to them is the next piece. No new library
  was added, so there is no new advisory check.
- **Where:** `mobile-native/` (`core` `AppSettings`, `Tasks`, `MyHr`, `Chat`, `Lock`; `app` `AppFrame.kt`,
  `TasksScreen.kt`, `HrScreen.kt`, `ChatScreen.kt`, `SettingsPreview.kt` and their stand-ins and tests),
  `tests/test_mobile_native.py`. AI-assisted by Claude Code.

### The restore drill waits for the real database server (P132)

- **Decision (owner's go, 30 November 2026):** the drill's throwaway database counts as ready only when it answers
  over TCP on its own loopback, because the official PostgreSQL and MariaDB images first run a setup server that
  answers on the Unix socket only and is then stopped. An import that is cut off anyway is tried once more in a fresh
  container. The report keeps the import tool's error lines (values in quotes or after "=" masked, DETAIL lines with
  row values left out, at most 20) and records a failed import with its exit code, so the drill report says why
  instead of ending in a traceback.
- **Why:** the drill of 29 November 2026 failed: the identity database's throwaway container lived three seconds and
  psql exited 2 (connection lost). The same backup, and the latest, restore cleanly (230 tables, three tries each,
  checked on the test VM with the read-only key on 30 November). The drill had answered "ready" from the setup
  server, and discarded psql's error output, so the cause was not visible.
- **Where:** `integrations/backup/restore_drill.py`, `tests/backup/test_backup.py`, the backup README. AI-assisted by
  Claude Code.

*Where:* `docs/sop/admin-alerts-and-daily-checks.md`, `docs/sop/quarterly-recovery-check.md`, `docs/guides/operations-backups-and-recovery.md`

### Face attendance agreement, version 3, and the supervisor's face data (P135)

- **Decision (owner, 30 November 2026):** the MD's design for offline face attendance stands, and the legal point is
  settled. Face attendance is part of attendance and a precondition of the employment, so the worker cannot withdraw
  it. The worker is still told in full and accepts the agreement themselves at registration, and the acceptance is
  recorded. The agreement (`docs/sop/face-attendance-agreement.md`) becomes version 3:
  - part of the employment;
  - the face numbers kept, encrypted, on the server and on the field attendance phones, which must pass the hardware
    check;
  - the server re-checks every photo;
  - the registered face is never replaced by the self-update;
  - deletion only when the employment ends or a wrong face is found.
- **Decision (owner, 30 November 2026):** the supervisor's guide says plainly that the supervisor now holds the team's
  face numbers, encrypted on the phone. It says how they are protected and wiped, and what the supervisor must never
  do with them. The old "you never hold the team's face data" is gone, and so is the path for a worker who did not
  agree.
- **Why:** most sites have no signal, so recognition also runs on the phone (MD, 30 November 2026). A supervisor
  holding personal data of the team cannot be avoided, so it is admitted and covered by the worker's acceptance.
- **Where:** `docs/sop/face-attendance-agreement.md`, `docs/sop/how-we-use-the-system.md` (supervisor section). The
  face SOP itself (`field-face-enrolment-and-consent.md`) is rewritten in #212, with the owner's review points (the
  acceptance at registration, every limit an admin setting). The server side is P135. AI-assisted by Claude Code.

### Business apps at phone width look like Mail, and follow the window (P153)

- **Decision (owner, 1 December 2026, after a look at the test site with the browser at phone size):** in ERPNext,
  Frappe HR and every other Frappe app inside the Desk, a menu button at the top left opens the app's sidebar as a
  drawer from the left: the logo and module picker, then the module's own menu (the same two levels as on a
  desktop). Tapping the page title opens the same drawer; Frappe 16's bottom panel (the dock row, its section
  headers and the full menu at the bottom) no longer opens. Search, My Settings, Manage Dock, Reload and Edit
  Sidebar sit in a bar along the bottom, as Mail's bar does. Narrowing or widening the window lays the page out for
  the new width without a reload.
- **Why:** owner: Mail's menu at the top left is "convenient and easily reachable"; the business apps showed
  "irrelevant menu headers ... and full clickable menus at the bottom", the five rows were nowhere at phone width,
  and after widening the window the screens stayed in their narrow layout (Frappe decides the drawer or the full
  sidebar only when a page loads).
- **How:** our own script on Frappe's own sidebar (its drawer, its items, its rows), so section breaks, highlighting
  and permissions stay Frappe's; Frappe's phone tab bar stays hidden inside the Desk (owner, 29 November).
- **Where:** `erpnext_drive_integrations/public/narrow-layout-20261201.js`, `portal/hooks.py`,
  `tests/test_narrow_layout.py`, register entry FRAPPE-5 (phone layout). AI-assisted by Claude Code.
- **Changed (owner, 2 December 2026, after a second look at the test site):**
  - **The page title is the menu; no menu button.** "hamburger when clicked is giving just a copy of another dropdown
    menu ... remove hamburger and make the original dropdown functional ... make sure the dropdown menu shows 1st
    level menu headers". Tapping the title opens, under it, the module picker and the module's own entries and
    headers (each header opens its items). It looked dead before because the sidebar closes itself on a click outside
    it, on the same click; it now opens after that click.
  - **Every menu is only as big as its items** ("limit hamburger menu's length and width only to the menu items"):
    the Frappe apps' panel, Documents, Chat in a room, Insights; Drive's details pane is a smaller panel from the
    right.
  - **Documents:** "Attributes" is a header of its own between Manage and Administration (Paperless draws it inside
    Manage's list, so Manage's entries opened under it).
  - **Drive:** the button beside the menu icon ("Personal ▾") is gone, the menu icon alone opens the menu; Search is
    drawn like the entries under it.
  - **Insights:** its own drop-down (Documentation, Join Telegram Group, Switch to Desk, Dark mode) is gone at every
    width ("it serves no purpose"); at phone width the names stand beside the five icons and the black icon is gone.
  - **The app icon of every Frappe app is a plain picture.** It linked to the Desk's start page ("need to remove this
    link"); the Desk's top bar is the way to the other applications.

- **Reversed (owner, 2 December 2026):** "no, remove it. lets live with default search as it was already / pl make
  it possible to invoke it with '/' if its not already." The custom Command field is removed; ERPNext's own search
  bar stays as it was. A small helper (`public/slash-search-20261202.js`) only lets **/** focus that bar, with the
  same guards (it does nothing while typing, with a modifier, with a dialog/menu open, or if a newer Frappe binds
  "/" itself). It changes nothing about what the search does, so it adds no way in.
- **Where (after the reversal):** `erpnext_drive_integrations/public/slash-search-20261202.js`, the include line at
  the end of `portal/hooks.py`, `tests/test_slash_search.py`, the portal README, register FRAPPE-5. The removed
  files (`keyword-search-20261201.js`, `portal/keyword_search.py`, `tests/test_keyword_search.py`) are deleted.
  AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/desk-portal.md`; no manual step: nothing here is done by hand (P162).

### The module switcher as one 2-level dropdown (P170)

- **Decision (owner, 2 December 2026, with screenshots):** "frappe apps drop down menu is weird. its not a
  pulldown, its a popup and it looks ugly ... one menu invokes another and that invokes another. make it a single
  proper dropdown, not a popup. you can give me 2-level drop down with a little indent for 2nd level." Apply to all
  Frappe apps (ERPNext, Frappe HR, India Compliance) and to Insights; non-Frappe apps (Drive, Mail, Documents, Chat)
  are left as they are. Builder is adopted separately first (P171) and then takes the same dropdown.
- **What:** the "choose module" button opens one scrollable panel — level 1 each module of the current app, level 2
  that module's own screens, indented — instead of Frappe's cascading pop-up. It is an **accordion** (owner, same
  day: "when one dropdown is clicked, close earlier. it saves space & clutter"): one module's screens open at a
  time; opening a module collapses the one open before it. The current module opens by default.
- **How it is reusable:** a shared helper, `public/two-level-menu-20261202.js` (`window.ufTwoLevelMenu`), draws the
  panel from a list of groups. The Frappe module header, Insights and (later) Builder all pass their own groups to
  it, so the look and behaviour are one. Everything shown is already permission-filtered by Frappe.
- **The Documents (DMS) menu, same day:** its Manage / Attributes / Administration groups become an accordion too,
  and Paperless's native up/down caret glyph on the group headers is hidden, leaving only our own expand chevron
  (register DMS-1). This ships with the Documents stack, not the ERP image.
- **Where:** `public/two-level-menu-20261202.js`, `public/module-header-20261115.js`, the include line in
  `portal/hooks.py`, `integrations/dms/cloud_session/session.js`, `tests/test_two_level_menu.py`, the portal README,
  register FRAPPE-5 and DMS-1. Insights' own copy of the dropdown is built where its frontend is compiled. AI-assisted
  by Claude Code.
- **Reworked after the owner's review the same day (replaces the 2-level panel above for the Desk):** "i dont like
  how this frappe apps dropdown menu is changed". (1) The five Desk controls (Search, My Settings, Manage Dock,
  Reload, Edit Sidebar) move from the sidebar to the Desk's top bar, as icons the size of the application icons with
  their names on hover, between the applications and the test-refresh button and the person, shown only while a
  Frappe app is open; Reload is first. (2) The module dropdown is a plain anchored list of the app's modules, no app
  logo, no second level; the chosen module's own screens show in the sidebar, as before. (3) The test site's refresh
  button gets a recycle-style icon, so it is not taken for the Desk's Reload. Phones (owner's answer (a)): the
  five controls stay in the P153 bottom bar; the top-bar icons are desktop only. How: the Frappe frame reports its
  controls to the top bar and runs the one asked for (`postMessage`, same origin, names only; the top bar draws only
  the five known icons with DOM calls). The 2-level helper is kept for Insights and Builder. Where:
  `public/module-header-20261115.js` (v=10), `www/place_holder.html`, tests `test_desk_top_bar.ModuleHeaderRework`,
  `test_app_menu_link`, `test_two_level_menu`, register FRAPPE-5. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/desk-portal.md`; no manual step: nothing here is done by hand (P162).

### Stalwart 1.2.2, with the Exchange protocols kept off (P163, reopens P75's question)

- **Decision (owner, 2 December 2026: "stalwart go"):** move the mail server from Stalwart 1.1.1 to 1.2.2 by digest,
  with three upgrade steps:
  - **Exchange stays off.** 1.2 adds Exchange Web Services, MAPI over HTTP, ActiveSync and Autodiscover (off by
    default). The mail set-up (`stalwart_bootstrap.py`, `exchange_off`) sets `x:Exchange` `enable` to false on every
    run, so a changed default or a hand-made switch cannot open them. They are other mail apps (P18), and mail
    retention (P69) has not been proved on them.
  - **The permission step:** one start with `STALWART_UPDATE_ROLE_PERMISSIONS=true`, then a start without it.
    Upstream then adds to the built-in roles only the permissions that came after its first stable release (mail
    rules, junk-mail lists, calendar settings, the administrators' Exchange settings). A permission in a role's
    `disabledPermissions` is never added, so the denials of P18 and P69 stay.
  - **The spam-rule update** (`SpamFilterMaintenance`, `updateRules`) after the upgrade, so 1.2.2's new QR-code tags
    are scored.
- **Why:** 1.2.1 hardens app passwords (an app password can no longer change the account password or remove its
  two-factor login), which concerns our sender accounts (MAIL-2); 1.2.0 to 1.2.2 also fix IMAP and JMAP permission
  checks, stop logging presented credentials on failed sign-ins, and refuse control characters in mailbox names. No
  advisory is open for 1.1.1 or 1.2.2. P75 set 1.2.0 aside for the permission step and the Exchange protocols; both
  are handled above.
- **Image provenance:** `stalwartlabs/stalwart:v1.2.2` = `sha256:7e81ee9912eb3b45eee2e5b75c3c85b316162fdb88257c22a891506d19e4ffa2`,
  verified with `gh attestation verify`: built by upstream's `.github/workflows/ci.yml` at tag `v1.2.2`. Licence
  files unchanged from 1.1.1 (AGPL-3.0 or the commercial SEL).
- **Set aside:** turning Exchange on for Outlook or phone mail apps. That would need the owner's decision against
  P18 and a retention proof on each Exchange protocol.
- **Where:** `deployment/stacks/mail.compose.json`, `deployment/upstream-watch.json`,
  `integrations/mail/stalwart_bootstrap.py`, `tests/test_mail_clients_only.py`, register MAIL-1, MAIL-6 and MAIL-7.
  Release notes: [1.2.0](https://github.com/stalwartlabs/stalwart/releases/tag/v1.2.0),
  [1.2.1](https://github.com/stalwartlabs/stalwart/releases/tag/v1.2.1),
  [1.2.2](https://github.com/stalwartlabs/stalwart/releases/tag/v1.2.2). AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/mail.md`; no manual step: the upgrade steps are the release's own (P162).

### Gotenberg is reachable by Paperless only (P164, 2 December 2026)

- **Found:** GHSA-3v3v-7mvv-p8cw (critical, published 1 December 2026): when Gotenberg's LibreOffice validates a
  signed document, it fetches the certificate issuer's address outside every deny list, and lines can be injected
  into that request. An unauthenticated service that speaks a line protocol can then be given commands. Gotenberg
  8.x gets no fix. 9.11.1 has one, but **Gotenberg 9 breaks Paperless**: tested 2 December 2026 in a throwaway
  container, `/forms/pdfengines/merge` answers 404 and the `pdfa` field 400 (Paperless #14839, closed without
  support; gotenberg-client 1.2.0 still uses the 8.x routes). Documents reach Gotenberg through Paperless uploads
  and mail, and Gotenberg shared the workspace network with every app (21 containers on the test site, including
  the mail server's SMTP).
- **Decision (owner: "go ahead with P164"):** the advisory's own workaround.
  - Gotenberg leaves the workspace network. It stays on its own stack's internal network and joins `documents`, an
    internal network shared with Paperless only. DMS creates it (`internal: true`) and processing joins it as
    external, because DMS is deployed first everywhere.
  - Its name is the workspace network's plus `-documents`, or `documents_network` in the profile.
  - `prepare_runtime.py` refuses a render where anything else joins `documents`, or where Gotenberg is on any
    other network, including the legacy networks a profile adds (P37).
  - The Chromium allow list is anchored (`^file:///tmp/.*`).
- **What Gotenberg can still reach:** Paperless's web port (it needs a signed-in session for anything that changes
  data), Tika and the document worker on the processing network. It cannot reach the mail server, the ERP, Drive or
  the identity service, and it has no way out.
- **Later:** move to Gotenberg 9.11.1 or later once Paperless supports it. Then the isolation stays as defence in
  depth.
- **Where:** `deployment/stacks/processing.compose.json`, `deployment/stacks/dms.compose.json`,
  `tools/prepare_runtime.py`, `tests/test_gotenberg_isolation.py`, register GOTENBERG-1 and -2. AI-assisted by
  Claude Code.
- **Where (SOP, guide):** `docs/guides/documents-dms.md`; no manual step: the render refuses any other network.

### Traefik 3.8.0 for Coolify's proxy: 3.7 reached end of life (P163, 2 December 2026)

- **Found:** Traefik's 3.7 line reached end of life on 23 November 2026 (endoflife.date), and gets no more security
  fixes. We run 3.7.20 (P90 pin) on the test VM and in production. 3.7.20 has the fixes for GHSA-3rh5-223h-cpwr
  (high), GHSA-42x2-976f-ph52 and GHSA-9657-c2gv-wjpj (both medium): patched in 3.7.20 and 3.8.0, published
  24 November. No advisory is open for 3.8.0 (GitHub advisories for traefik/traefik, checked 2 December 2026).
- **Decision:** pin `traefik:v3.8.0@sha256:00c97349…2d17` (the release of 23 November 2026, the newest; index
  digest read from Docker Hub).
- **Migration notes read** (docs/content/migrate/v3.md at v3.8.0): the changes are for the Kubernetes providers
  (Gateway API, CRDs, Ingress-NGINX TLS options), the new `**.` wildcard, BasicAuth passwords over 1024 bytes refused,
  and dot-segments with path parameters resolved. We use the Docker and file providers only, no BasicAuth and no
  `**.` rule, so nothing in our configuration changes.
- **Register re-check:**
  - PROXY-6 relies on `getUncheckedDomains`, which is byte-identical in 3.7.20 and 3.8.0 (pkg/provider/acme).
  - PROXY-1 to -5 and -7 are checked on the test site after the restart: every app opens in the Desk, the sign-in gate
    and its bypass routes, HTTP/3 off for the relayed host, the forwarded headers, the alert route.
- **Where:** `deployment/coolify-proxy.json`, `docs/upstream-customizations.md` (PROXY-6). Applied with
  `tools/coolify_proxy_image.py --restart` on each host. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/operations-release-and-promotion.md`; no manual step: the promotion plan names the step.

### The website's nginx moves to 1.30.8 (P163, 2 December 2026)

- **Found:** the public website ran `nginx:1.28.3-alpine`. The 1.28 line reached end of life on 14 April 2026, and
  1.28.3 is in the vulnerable range of nginx's six newest advisories (CVE-2026-132779, -123634, -123007, -121810,
  -123633, -118899; nginx.org security advisories, checked 2 December 2026). "Not vulnerable" for all six is 1.30.8 and
  later. Behind Traefik the website speaks plain HTTP/1.1, so the TLS 1.3, HTTP/2 and HTTP/3 flaws do not reach it.
  The resolver flaw and the end of life still do.
- **Decision:** `nginx:1.30.8-alpine`, pinned by its index digest (`sha256:8eb04fe3…c0d3`). It is the same Alpine
  variant the website already used, in the supported 1.30 line. `default.conf` is unchanged (register NGINX-1
  re-checked on the test site).
- **Where:** `deployment/stacks/website.compose.json`, `deployment/upstream-watch.json`. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/insights-and-website.md`; no manual step: the stack carries the pin.

### Grafana 13.3.2 and Loki 3.7.11 for monitoring (P163, 2 December 2026)

- **Why:** Grafana 13.3.2 fixes CVE-2026-107561 and CVE-2026-88960 (release notes). Loki 3.7.11 updates containerd in
  its build (high). Both are within the lines we run.
- **Advisories checked (2 December 2026):**
  - GitHub's advisory database: the Grafana advisories of 2026 (GHSA-3w66-95m3-8jxg, -9493-h4f5-633x,
    -9g84-39mm-q4p3, -f74p-cwhp-x2wx, -3q27-7qjq-p9c5) are all fixed by 13.0.2 or earlier, so none is open for 13.3.2.
    OSV lists them against 13.x only because its 13.x ranges have no fixed version.
  - Loki 3.7.11: none (OSV, GitHub).
- **No test copy:** monitoring runs only on the production VPS (central stack). The test VM gets a start-up check of
  the new images with our own `loki.yml`, provisioning and dashboards on a throwaway network: Loki's
  `-verify-config` and `/ready`; Grafana's health, provisioned data sources, dashboards and its Loki data source
  health. Production gets a dashboard check right after promotion.
- **Where:** `integrations/monitoring/observability/compose.yml`, `deployment/upstream-watch.json`, the About list
  (`components.json`). Register MONITORING-1 re-checked. AI-assisted by Claude Code.
- **Where (SOP, guide):** `docs/guides/operations-monitoring-and-alerts.md`; no manual step: the compose file carries the pins.

### Bulwark Webmail 1.22.1 (P163, 2 December 2026)

- **Why:** 1.22.0 moves to Next.js 16.4.6, which fixes seven moderate advisories (GHSA-pc58-hwjq-p385 among them).
  1.22.1 refuses every password sign-in when `OAUTH_ONLY` is on, checks links in Safari like in other browsers, and
  isolates plugin frames. The webmail is public, so these count.
- **Advisories checked (2 December 2026):** bulwarkmail/webmail on GitHub, none open for 1.22.1.
- **Overlay re-applied** (WEBMAIL-1): three-way merges of the five upstream files we replace that changed. Two
  conflicts:
  - **login page:** upstream now does what our P139 loop-guard change did (#1819), so ours is retired. Our Desk rule
    also covers upstream's new Lite sign-in path.
  - **auth store:** our workspace sign-out hook is kept before upstream's new `markSignedOut()`.
  Every other change of ours carried over unchanged: Desk sign-in, session guard, test marker, mail policy, Drive
  attach button, coordinated sign-out and the build arguments.
- **Compatibility:** 1.22 works with Stalwart 1.1.1, which we keep (its 1.2 note only adds app passwords on 1.2).
- **Where (SOP, guide):** `docs/guides/mail.md`; no manual step: the build carries the overlay. Code: `integrations/mail/overlay/`, `integrations/mail/upstream.json`,
  `tests/test_webmail_signin_after_signout.py`, register WEBMAIL-1. AI-assisted by Claude Code.

