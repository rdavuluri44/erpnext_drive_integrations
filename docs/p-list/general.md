# General: P items

> **Generated file: do not edit by hand.** Published from the maintainers' private list on 2 December 2026
> with every line kept; only identifying names, addresses, paths and links to private records are
> replaced by placeholders (see the [P list index](../p-list.md) for the rules).

# General: P items

Platform, infrastructure, release process, backups, network and security items that do not belong to a single app.

Part of the P list: back to the [index and priority order](../p-list.md). Items are numbered across the whole project; a new item goes into the list of the app it belongs to (or `general`), and `python3 tools/p_index.py` refreshes the index.

### P123 — No pull request carries another author's unaccepted work into main

**App:** general · **Also touches:** none · **State:** open

**Why (incident, 29 November 2026):** a colleague's pull request (#82) reached main without its own review or the
owner's acceptance. On 28 November an agent session took the owner's "ya all good" as agreement to build the
notification service (#151) on top of #82, updated #82's branch with main and started #151 from it; #151 said so in its
description, but no review of #82 and no acceptance was recorded. On 29 November #151 was merged under the owner's go
for that session's own pull requests, which carried #82's code into main; GitHub marked #82 merged. No session flagged
it before the merge (this session answered "the order is fine" without checking what #151 contained). Main is not on
production. Owner, 29 November: "how did this happen? how do avoid it in future? what will you do to address?", then
"yes, all three" to: the incident record, the rule change, the merge check.

**What:**
1. **The rule** (working agreements, all projects): no branch of ours is built on another author's pull request until
   the owner has accepted that pull request, recorded in the private records; if our work needs part of it first, the
   reviewed part is taken as our own commit, crediting the author. A general approval ("looks good") is not the
   acceptance of someone else's code.
2. **The check** (public repository): every pull request lists commits that belong to another open or closed pull
   request, or whose author is not ours, and the check fails until the owner's acceptance is named; before any merge
   the agent runs the same list.
3. **The review of #82's code** as it is now in main, with one recommendation to the owner (keep, keep with fixes, or
   take it out of main before the release).

**How it is tested:** the check on a branch built on another pull request fails, and passes on a branch of our own;
the merge procedure's list shows the same.

**Review of #82 (29 November 2026, an independent reviewer, read only, on main 23df463):** keep, with fixes before
the release. No security hole: a person can only register or remove their own phone, Guest can call neither
endpoint, the Google key file is never logged or returned, the message carries no names, document IDs or sites.
Nothing calls the registration yet (dormant until the native app does). Tests pass (10 and 35). Findings:
1. (high) a failure at Google (outage, rotated key, timeout) raises inside the notification service's job: the batch
   stays unsent with no mail fallback and no retry; catch, log, return the count, test it;
2. (medium) any 404 switches a phone off: a wrong key or project would switch off every phone in one run; only
   Google's "UNREGISTERED" should;
3. (medium-low, to verify) deleted device records probably keep their tokens in Deleted Document; delete
   permanently and limit the rate of the two calls;
4. the message's extra fields are filtered by a deny-list: make it an allow-list with a length cap;
5. no clean-up of old device rows; re-registering re-enables a phone an admin switched off; a leaver SOP line;
6. the calls answer while the feature is switched off;
7. a phone's token moved to another person by someone who has it (accepted by design, to write down);
8. the tests are mostly text searches: behaviour tests needed;
9. no register entry for the module's reliance on Google's rules and the User hook.
Also found: our merge commits carry the personal surname as author name (known, open with the owner).

**State:** rule change (working-agreements #14) and check (public draft #182) waiting for the owner's merge. Fixes
1 to 4 (owner: "do now") in public draft #183, on the test site in ERP 04fd3d9 (receipt
`p123-test-erp-mobile-push-fixes-04fd3d9`); the smaller findings 4 to 9 are left for later.
On 30 November (owner: "review and rectify") the check's first contributor pull request (#200) showed three faults:
it counted GitHub's per-run merge commit (a new id every run, so only "all" could pass), it trusted the pull request's
description (the contributor can edit it), and a red P123 skipped the unit tests. Fixed in public #207 (branch
`p123/check-merge-ref`, `7b01431`, both checks passed, P123 step clean on its own run): head commit only, acceptance
read only from a maintainer's review or comment (`.github/maintainers.txt`), step last and after failures. Waiting
for the owner's merge; no stack is reached. **Merged** (owner's go) at `3ec5b7b`, 30 November 14:30 UTC; main's CI
passed on it. CI only: nothing to deploy.

### P128 — Every server checks that it still reaches the internet

**App:** general · **Also touches:** test-site · **State:** in progress

**Why (owner, 30 November 2026, "yes, go"):** on 29 November at 19:33 IST the test server lost its IPv4 address under
heavy build load (systemd-networkd timed out setting the route and marked ens3 failed); the tailnet still worked, so
nobody noticed for about 15 hours, until a build could not reach GitHub (receipt
`test-vm-network-reconfigured-20261130`).

**What:** `host_check.py network` every two minutes on every host (IPv4 default route, a name lookup, a connection
out to the deployment's own public name); one mail when it breaks, one when it is back; changes nothing. SOP for
the administrator. Public draft #190 (`p128/network-check`).

**State:** installed and running on the test server (first run passed; backup of the tool and config in
`<server path>`). The test server has no host-check mail sender, so there it only
logs. Production: with the next release, after the owner's go.
- **Open, to do with the next production release (owner, 30 November 2026: "leave it for now but remember to have
  a check on this again properly"):** the owner said yes to a mail sender for the test server's checks. It needs a
  separate SMTP-only account on production mail (like `smtp-host-alerts`, allowed only from the test server's
  tailnet address), its password written by the server straight into a root-only file on the test server, then the
  `alert` section in the test host-check config and one test alert. A first read-only look on production was stopped
  (too slow: it searched whole folders); next time look only where the mail admin profile is known to be.

**How it is tested:** 4 offline tests (35 in the file); on the test server the timer and a first run.

### P139 — After a sign-out, Mail and chat sign in again by themselves inside the Desk

**App:** general · **Also touches:** mail, chat, test-site · **State:** in progress

**Why (owner, 1 December 2026, screenshots):** "mail stops here until i press that blue button"; "chat error"
(Element's "Confirm your digital identity" after every sign-in); "go" for both.

**Causes:** Mail's login page skips its automatic SSO after a sign-out (upstream #905, `consumeSignedOut`; the Desk's
sign-out sets that flag for the tab), and its loop guard `sso_attempted` stayed set once the page had left for the
sign-in service. Chat: an account with device-identity keys (only the owner's on test, made by an older device) gets
Element's identity step after every new sign-in, even with encryption force-disabled.

**What:** public #221 (`p139/signin-after-signout`, `db74ee7`): Mail keeps the #905 rule only outside the Desk, and its
guard counts 30 s; chat finishes the identity step through `window.matrixChat.onCompleteSecurityE2eSetupFinished`.

**How it is tested:** on test (receipts `p139-test-webmail-signin-e8100cb`, `p139-test-chat-identity-step-db74ee7`),
headless as fake-engineer (mailbox; device-identity keys made for the check): Mail and chat open, the Desk's Sign out,
sign in again in the same tab: Mail signs in by itself and opens the inbox inside the Desk; chat, a new device, goes
straight to home.

**State:** merged, not deployed: #221 merged on the owner's "go" (1 December 2026, merge commit `f1cae49`, head
`6fee8d6`, checks green after one re-run of a Maven download failure); waits for the production batch (chat has no
production stack yet, P70). Upstream post to make: the `sso_attempted` flag that never clears (Bulwark).

**Depends on / with:** P133 (sign-out ends the sign-in session), P116 (Mail in the Desk), CHAT-2, CHAT-8.

### P138 — Search in every business application; Drive's search stays and its pages never fail

**App:** general · **Also touches:** erp, drive, test-site · **State:** in progress

**Why (owner, 1 December 2026, with screenshots and a short video):** "search in all frappe apps is not added back.
lets add this on all apps above 'my settings'"; "search is showing in drive only when it loads first time. once we
start clicking on other left menu items, its disappears randomly. and at one point the page stops loading and shows
error 'test-drive.example.undefined'"; "push this to production once we sort out these quirks"; "go".

**Causes (reproduced in a headless browser on the test site, 1 December):**
1. Frappe's own Search row was still hidden by `session.js` (the rule from the Desk's search box, withdrawn on 30
   November).
2. Drive's search element was moved into the left pane; the pane is dropped on Preferences and the element with
   it; Drive never draws it again.
3. The Preferences copy of the pane changed the page with an empty history record; vue-router's next change then
   built "<Drive origin>" + "undefined" and loaded that address (Preferences, Deleted files, Spaces).
4. The browser's "Sign in" box over Drive and Mail: our search and notification requests to Drive went without
   `X-Requested-With`; with an expired token oCIS answers with a Basic challenge.

**What:** public `p138/desk-search-drive` `f332a72`: a Search row first above My Settings that opens Frappe's own
search; Drive's search shown over the pane, never moved; the copy keeps vue-router's record; requests say
`X-Requested-With` and skip an expired token. Script `workspace-20261201-desk8.js`, module header v=7.

**How it is tested:** unit tests; on the test site the owner's clicks repeated (14 changes, Preferences between them):
search stays, no "undefined" address; the Search row in each business application opens Frappe's search, light
and dark.

**State:** public #220 (`f332a72`, `eea9f38`: desk8 showed the search was no longer lost but invisible, because its
band was `display:none`; the band is now flattened, script desk9). On test: ERP `0d637e2` (receipt
`p138-test-erp-search-row-0d637e2`), Drive script desk9 from `test/p138-desk` `7b794bd` (receipt
`p138-test-drive-search-desk9-7b794bd`); Drive keeps oCIS 9.0.0-rc.3 (#192). Checked: the owner's clicks 14 times, search
shown each time, no "undefined"; Search row in four business apps. Then the owner's look and merge; then the
production batch the owner asked for.

**Found along the way:** Mail stopping at "Sign in with SSO" after a sign-out became P139 (owner's "go").

**Merged:** public #220 at `2d3098f` (owner: "merge #220 and #141", 1 December 2026; checks green; the tested files
are identical to the head: ERP files to `0d637e2`, Drive files to `7b794bd`). Private #141 at `eec8ac6`. **Merged, not
deployed:** reaches the ERP and Drive stacks with the production batch. **Open point for that batch:** the Drive part
(desk9) was tested only on oCIS 9.0.0-rc.3; production Drive still runs the old oCIS that main pins. Either the Drive
part waits for the 9.0 release (#192, after the final 9.0.0, from 4 December), or it is checked on the old oCIS first.

**Depends on / with:** P53, P111 (the Desk), P126 (#192, Drive 9.0 on test), P133 (#211, in the same batch).

### P129 — The chat's sign-in and sign-out page is plain, not Element's photo

**App:** general · **Also touches:** erp · **State:** in progress

**Why (owner, 30 November 2026):** on the lake photo behind Element's sign-in box in the Desk's chat screen, seen at
sign-in and sign-out: "make this white background"; then "go" on the agent's proposal.

**What:** our chat module's style (register CHAT-8) gives Element's sign-in page the page colour (white in light
mode, the dark canvas in dark mode), removes the blurred copy of the photo and the footer's dark band, and shows the
footer in grey; Element's Blog, Mastodon and GitHub links are emptied (`branding.auth_footer_links`), its own
"Powered by Matrix" stays. Public #203 (`p129/chat-white-signin`, tested `3cfed38`, head `0180998`).

**How it is tested:** chat suites offline; on the test chat (receipt `p129-test-chat-white-signin-3cfed38`): the
settings and module are served with the change; inside the Desk as a made-up person, the sign-in and sign-out steps
are white, and a copy of Element's sign-in page with the photo set as Element sets it is white in light mode and the
dark canvas in dark mode. Not seen: Element's real "Confirm your digital identity" box (needs an account with an
older device).

**State:** merged, not deployed: the owner said "go" on 30 November 2026 and #203 was merged at 14:06 UTC (merge
commit `4b71692`). The test chat runs the same chat files (`3cfed38`). Production has no chat stack yet (P70); this
goes with the chat stack's first production release.

**Noticed, not part of this item (for the owner):** the "Confirm your digital identity" box itself still shows for
an account that has an older device, although CHAT-8 says prompts are hidden; and a fresh browser saw MAS's consent
page ("Continue to Chat in the Desk?") for several seconds before it went on by itself (CHAT-10).

**Depends on / with:** P73 (chat), P111 (the Desk's look).

### P133 — The Desk's sign-out ends the sign-in service's session again

**App:** general · **Also touches:** erp, signin · **State:** in progress

**Why (owner, 30 November 2026):** "logout landed me on example.com" and "signin again didn't chk for passkey"; then
"go" on finding and fixing why the sign-in session survived. The example.com part was a test image built without
the render step (acts-d1 rebuilt it, receipt `p108-test-erp-rendered-rebuild-e5f7e34`).

**Cause:** `finish_logout`'s response changes the `cloud_logout_epoch` cookie while the Desk page is still on screen;
the page's own guard (`session.js`, every 500 ms) sent it to `/signed-out`, which cancelled the sign-in service's
sign-out page (`default-invalidation-flow`, user-logout stage) before it ran. The session stayed, so the next sign-in
went straight in. Older than today's builds (8ffbd26 behaves the same).

**What:** the Desk marks itself as leaving before it navigates to `finish_logout`; the guard waits and a second start
does nothing (cleared after 20 s). Public #211 (`p133/signout-race`, `0b8d092`).

**How it is tested:** on the test ERP (receipt `p133-test-erp-signout-daa2aa2`), the Desk's own Sign out button as a
made-up person: the sign-in service's sign-out page runs, the session ends, the next visit to the Desk asks for the
passkey sign-in.

**Landing page (owner, 1 December 2026, "on the landing page", then "go"):** the test sign-in service had only the
logout stage, so the browser stayed on its sign-in page, and signing in there opened its own app list. #211 `93e8259`:
`configure_test_clients.py` makes `test-app-logout` (end the session, then the test ERP's `/signed-out`), production's
two steps; applied on test (receipt `p133-test-identity-landing-93e8259`). Checked: sign-out ends on the test landing
page, session ended, next visit asks for the passkey.

**State:** merged, not deployed: #211 merged on the owner's "go" (1 December 2026, merge commit `c7f647b`, head
`9d6fe07`); waits for the next production ERP batch. Production signs out through the proxy's `sign_out` path; check
right after its release that the next sign-in asks for the passkey.

**Depends on / with:** P53 (sign-out on the Desk), P108 batch (e5f7e34).

### P11 — Certificate issuance and renewal acceptance

**App:** general · **Also touches:** none · **State:** in progress

**Status (27 November 2026):** **issuance done on production.** Every public name has its own Let's Encrypt certificate
from Traefik (to 25 February 2027). Production names use the HTTP challenge, with challenge routes above every port-80
route. The relayed test names use the `letsencrypt-tls` resolver (TLS-ALPN), so the test host keeps renewing its own
certificates through the port-80 relay. The copied wildcard is no longer loaded. Records: release log 27 November,
receipts `p11-production-challenge-routes-662aaf9` and `p11-production-own-certificates-662aaf9`; public #126 and #128.

- **Left to accept:**
  - the first automatic renewal, due about 26 January 2027 (check the dates in the HTTPS probe);
  - Stalwart's own `mx` certificate renewing before 11 February;
  - the test host's own certificates renewing (from 9 February).
- **Clean-up:** remove the copied certificate files from the proxy folder after a week (the rollback set keeps a copy);
  then delete register PROXY-P5.
- **Notes:** the HTTPS probe's failures still reach nobody (P72, separate decision). `docs` has no DNS record (its
  certificate will lapse; harmless if unused). mx on 443 serves Traefik's default certificate (no HTTPS route asks for
  it).

### P13 — Remaining users, app permissions and worker enrollment

**App:** general · **Also touches:** signin, mail, dms · **State:** in progress

**Status:** ten users are in the shared sign-in group; the intended twenty-user rollout is incomplete.

- Enroll the remaining intended users and verify ordinary-user access in each app.
- Complete first Drive/DMS sign-ins and per-owner document-worker enrollment; only the previously enrolled user/shared Space is verified.
- Assign mailbox membership/read/send access separately. The current personal/shared mailbox mapping is for the existing account, not every group member.
- Verify ordinary users can access shared business files while other users' personal files and private Paperless documents stay private.

### P29 — Self-hosted mesh VPN with Headscale and Headplane

**App:** general · **Also touches:** none · **State:** open

**Status:** planned; replace hosted Tailscale coordination for business scale.
Assume the requested UI is Headplane (confirm if a different project was meant).
Deploy pinned Headscale and compatible Headplane as versioned VPS/Coolify
services. Assess authentik OIDC, ordinary users, administrator isolation, ACLs,
server tags, branch/subnet routing, device approval/expiry/revocation, supported
Windows/iOS/router clients and DERP/STUN requirements. Headscale replaces the
coordination server; compatible Tailscale clients may still be used. Do not
assume hosted-service feature parity or subscription seat limits apply unchanged.

Design administrative recovery independent of the mesh being migrated. Test on
isolated clients first, preserve existing management connectivity during staged
migration, and explicitly verify both Coolify controllers, SSH, inter-server
refresh and application access before retiring the old control plane. Avoid
DNS/SSO bootstrap dependencies that require an already-working new mesh.
Choose VPS placement and recovery/backup arrangements before rollout; do not
expose the administration UI publicly by default. Repo → test → production applies.
References: https://github.com/juanfont/headscale and https://github.com/tale/headplane

### P30 — Technitium filtered DNS for mesh devices and branch routers

**App:** general · **Also touches:** none · **State:** open

**Status:** planned; depends on P29's tested connectivity and routing design.
Deploy a pinned Technitium DNS service on VPS as a versioned Coolify project.
Provide caching/recursive or forwarded DNS with agreed ad/tracker blocklists,
allowlisting and internal split DNS to approved mesh devices. Branch routers
will forward client DNS over the mesh to this resolver; assess native router
client support or a branch gateway where required. Agree whether branches use
router DNS proxying or routed client subnets, including IPv6 and source ACLs.

Keep DNS UDP/TCP 53 and administration restricted to approved mesh/branch
sources; no public recursive resolver. Preserve public authoritative DNS and
mail records at the existing DNS provider unless separately decided. Coordinate
Headscale/MagicDNS internal zones and conditional forwarding without loops.
DNS filtering cannot remove every advertisement, especially first-party content.

Decide upstream resolver/privacy policy, query-log retention/access, blocklist
updates, branch caches and resolver redundancy/failover. A public fallback may
bypass filtering; explicitly select behavior during VPS/mesh outages. Verify
branch latency, resolution after reboot, DNSSEC behavior, internal/public names,
allowlisting, outage recovery and bootstrap without a working mesh resolver.
Reference: https://technitium.com/dns/help.html

### P35 — Public release and upstream sharing

**App:** general · **Also touches:** none · **State:** in progress

**Status:** **published 19 November 2026.** Public repository
`rdavuluri44/erpnext_drive_integrations` (AGPL-3.0-or-later,
copyright "Unformat and contributors", fresh history: one commit `eb887b7`,
authored with the owner's GitHub no-reply address; tree identical to the
tested private release `bd78277`). `main` protected (pull requests, no force
push or deletion). Operations records (this file, release log, runbooks)
kept in the private operations repository (full history kept; deploy keys
removed). Artwork audit: company logo not published (placeholder), app icons
from frappe/suite (AGPL-3.0) attributed. Test and production fetch the public
repository. Still open: (a)–(d) presentation polish per module, upstream
sharing (bug reports, forum posts). Owner, 19
November 2026: before publishing, the repository must present itself as
(a) modular, each module explaining what it set out to achieve, (b) the open
source tools that made it possible, (c) the decisions taken and the
integrations built, and (d) how it was done (process, tests, rehearsals).
Builds on P36 (`modules.json`, module READMEs) and `docs/decisions.md`.

Share what we build and fix (AGENTS.md principles 3-5): choose an open-source
license for this repository (owner decision), complete the artwork/branding
and third-party license audit noted in LICENSES.md, remove private
deployment-specific values, then publish. Keep upstream bug reports and fixes
flowing (for example the Collabora AutoFilter search findings, issue
CollaboraOnline/online#16276) with an AI-assistance disclosure.

Shared 17 November 2026: findings and the workaround posted upstream
(https://github.com/CollaboraOnline/online/issues/16276#issuecomment-6947112394),
including that the search field only appears for lists longer than 25
entries, with an AI-assistance credit.

**Upstream posts list and reply check (owner, 26 November 2026, go):** every post we make upstream is listed with
why, the P item, the register entry and a log of every check and follow-up, and checked for replies until we stop
using that project (also a working-agreements rule for all projects). Built on public branch `p35/upstream-posts`:
`docs/upstream-posts.json` and `.md` (11 public posts), `tools/upstream_posts.py` (read-only check; finds replies,
state changes and posts the list lacks; `check --gh --record` at every session start), the daily upstream watch
reports new replies once (`YYYY-MM-DD-posts.md`), tests, `AGENTS.md` rule. The private report (frappe_docker
advisory) is in `docs/upstream-posts-private.md` here. First check, 26 November: Collabora's maintainer had replied on
24 November (confirmed our analysis, passed to the Calc developers); Coolify fixed our bug the same day (commit
`8dbaecc`; remove the COOLIFY-1 workaround once a release we run carries it, then say so on the issue); the rest
waiting. **Open (owner):** Collabora, which we no longer use (P42): a one-line thank-you and stop watching, or stop
watching without a post.

**Open-source list (owner, 26 November 2026, go):** every open-source project we use, borrow from or evaluate is in
public `docs/open-source.json` (62: 47 in use, 14 being evaluated, 1 retired; licences read from GitHub the same day).
The README acknowledgements are generated from it, and a test keeps it in step with the upstream watch and
`modules.json` (public PR #97, branch `p35/open-source-list`; working-agreements rule on PR #3). Found: the README
thanks had fallen behind (the monitoring stack, backup tools, CoreDNS, frappe_docker, the hosts' software were
missing); `owncloud/web` was archived upstream on 23 November 2026 (ocis carries the web client; where development
continues: to verify); `ocis-konnectd` archived since 2020. Gap kept visible: the mobile app's dependencies are
credited but not in the daily watch.

### P40 — Backup hardening against ransomware

**App:** general · **Also touches:** none · **State:** in progress

**Status:** owner approved ZFS snapshots on 18 November 2026. See
[disaster recovery](../disaster-recovery.md).

- Daily ZFS snapshots of the backup storage on TrueNAS, kept 60 days, by a
  root cron job (`integrations/backup/zfs-snapshot-guard.sh`), because
  TrueNAS snapshot tasks refuse internal app storage. TrueNAS time zone set
  to India. Done 18 November 2026; first production backup and restore drill
  passed the same day (ERP 1,055, DMS 75, identity 230 tables; 54,025 files).
- Tamper resistance for production's key: versioned bucket (hidden versions
  kept 30 days) and a key policy without version deletes or versioning,
  lifecycle and policy changes. Tool `integrations/backup/harden_storage.py`
  added 19 November 2026. **Done 19 November:** owner applied versioning
  with the admin key and attached the policy to `backup-production`;
  `harden_storage.py verify` from production: writes versioned, a delete only
  hides, old versions survive and cannot be deleted, versioning cannot be
  switched off; restic check with the restricted key clean. Lifecycle rule
  set (hidden versions expire after 30 days, so pruning still frees space).
- Periodic offline copy to a USB disk kept away from the servers.
- Back up the test VM's own settings (`<test host secrets folder>`, profiles).
- Tailnet access rule: production may reach only the backup storage port on
  TrueNAS.

### P41 — Owner recovery essentials (recurring)

**App:** general · **Also touches:** none · **State:** recurring

**Status:** guideline added 18 November 2026 (`AGENTS.md`,
[disaster recovery](../disaster-recovery.md)). Every three months the owner
checks that the encryption password, TrueNAS admin access, SSH keys and the
provider, registrar, GitHub, Tailscale, Meta and authentik logins with
recovery codes are in the password manager, with an offline copy of the
first three.

### P43 — Tablet layout and touch check (all apps)

**App:** general · **Also touches:** portal, drive, editor, mail, dms · **State:** open

**Status:** open, added by the owner on 18 November 2026. The apps will be used
on tablets, so every app must work well there, in portrait and landscape.
Check the ONLYOFFICE part on the test site **before** the P42 production
switch; the rest can follow.

Scope (test site, owner's tablets plus browser emulation of common sizes,
e.g. iPad 768 to 1024 px and 10 to 11 inch Android, both orientations):
- **Portal:** login, home, left-edge app menu (it opens by hover on desktop;
  on touch it must open by swipe or tap), deep links, opening apps in tabs.
- **ERP desk, Raven, Insights:** layout, menus, tables and forms usable by
  touch, on-screen keyboard not covering inputs.
- **Drive and ONLYOFFICE:** the P42 layout at tablet widths. Our phone rules
  start at 768 px and below, so an iPad in portrait sits on the edge: decide
  per width whether tablets get the desktop or phone status bar (sheet tabs,
  zoom). Also check: the ✕ ⋮ buttons, the side-menu hamburger, the About
  card, the private sheet views, the filter drop-downs and the pivot field
  list by touch, and the on-screen keyboard while editing cells. Tablets use
  the desktop editor (ONLYOFFICE's touch editor is view-only in the free
  edition).
- **Mail and DMS:** reading, composing, attachments, document viewing.

Done when each app passes on at least one iPad-size and one Android tablet in
both orientations, defects are fixed in the repository through the normal
test-first flow, and the tablet rules are recorded in the module READMEs.

### P45 — Production Drive, DMS, Mail and sign-in on the repository build

**App:** general · **Also touches:** drive, dms, mail, signin · **State:** in progress

**Status:** started 19 November 2026 (owner). Plan, order and the Drive
comparison: P45 runbook (private record). Renderer gained
`existing_mounts` to reuse production data folders; Drive route file added.
Each app switches in a short planned pause with a rollback point.
**Drive done 19 November 2026** (13 s pause; release `0cfa9c1`; owner
confirmed opening and editing a spreadsheet on production). **DMS and
document processing done 19 November 2026** (2 min 17 s pause; release
`24eb5dd`). **Private DNS and Mail done 19 November 2026** (seconds and 10 s;
release `593d8c8`). Remaining: sign-in and its support service, after P49. Next: DMS, then Mail, then
sign-in.

### P46 — TrueNAS as network video recorder (NVR)

**App:** general · **Also touches:** none · **State:** in progress

**Status:** planned, owner request 19 November 2026. Besides the test VM and
the backup storage, the TrueNAS server records IP cameras that stream over
the internet. Scope: choose the recorder (Frigate is the first candidate:
open source under the MIT licence, so commercial use is allowed; its paid
Frigate+ model service is optional; to be re-verified at selection), object
detection on a Coral TPU, secure ingest of remote camera streams (no camera
exposed publicly; over the tailnet or an authenticated relay), retention and
storage sizing, and the hardware: larger disks, more RAM, Coral. Keep it
isolated from the backup storage and the test VM (separate dataset, quotas,
no access from production), and include the recorder configuration in this
repository as its own module.

**Trial (owner, 26 November 2026):** a proof of concept with one camera on the
local network; capacity and remote sites are not in scope yet. Frigate 0.18.3
(MIT, re-verified) from the TrueNAS catalogue, detection with OpenVINO on the
processor (the host has no graphics chip), recordings in their own dataset with a
100 GiB quota, the web page with its login on the local and private networks only.
Coral is dropped: Frigate no longer recommends it for new installations. Settings
in the `integrations/frigate/` module; Frigate is in the daily upstream watch. The
owner installs the camera (an Annke I51DS) later.

**Trial installed (27 November 2026, owner go):** the camera is activated, with a view-only user for Frigate. Frigate
0.18.3 runs as the TrueNAS app `frigate` from PR #81 commit `b33837c` (not merged) and records the camera. The owner still
has to change the first admin password; a detection check and the upstream-watch profile entry are still to do. See
the handover of 27 November and receipt `p46-truenas-frigate-trial-b33837c`.

**Long-term placement and hardware (owner, 26 November 2026):** backups and the Frigate NVR stay on a local server
(the TrueNAS host), because video processing (detection on an accelerator) cannot run on the VPS; the test VM may
move to the VPS if required. Long-term TrueNAS upgrade: (i) more RAM; (ii) four 8 TB hard disks; (iii) a detection
accelerator, which the owner named as Coral. Note for the hardware choice: the trial above dropped Coral because
Frigate no longer recommends it for new installations; choose the accelerator Frigate recommends at purchase time
(for example an Intel graphics chip with OpenVINO, or a Hailo card) and record the choice. Disk layout, redundancy
and the split between backup and recordings are decided with the purchase.

**Advisories rechecked and accepted for the trial (27 November 2026).** Of the five Frigate advisories without a
listed fix, the two high ones (GHSA-c4qf-xxq4-vf55, GHSA-mgh5-cr9h-g6hr) are closed in 0.18.3 in the code; three
medium ones remain (GHSA-74x4-gw64-2mq5, GHSA-w3c4-957q-2jw4, GHSA-4xp7-86rr-9758). The code was read; no attack was
tried. **Owner: the trial runs with these open**, on the private network, with administrator accounts only and our
own camera; no camera-limited or view-only accounts until GHSA-74x4-gw64-2mq5 is fixed. Production is decided after
the trial, including whether detection is needed at all (a recording-only tool has far less exposed code). Public
draft #81 was brought up to date with main (`aac5887`, CI passed); Frigate and its bundled detection model are in the
open-source list. Still open: a detection check and the first admin password change.

**First admin password changed (owner, 29 November 2026):** the owner read the starting password in the TrueNAS app
log, signed in and changed it; the new one is in the owner's password manager. Reported by the owner, not checked by
the agent (it has no Frigate login). Still open: a detection check, merging #81 and the upstream-watch entry, the
camera passwords from the Mac's Keychain into the password manager, and the SOP for preparing a camera.

**#81 merged; Frigate in the upstream watch (29 November 2026, owner: "lets do it now"):** public #81 brought up to
date with main (README credits regenerated with `tools/open_source.py`, both sides kept), CI passed on `bd58162`,
merged at `cac4798`. Nothing deployed: the trial already runs `config.yml` unchanged since `b33837c`. `"frigate":
"0.18.3"` added to `<server path>` on the test VM (backup `profile.json.bak-20261129`). **The
watch itself has failed every run since 27 November** (see the handover of 29 November), so Frigate is not watched
until that is fixed. Still open: a detection check (needs a Frigate login), the camera passwords into the password
manager (owner), the camera SOP.

### P48 — Remote branch router and gateway firewall

**App:** general · **Also touches:** none · **State:** blocked

**Status:** planned, owner request 19 November 2026; depends on P29
(Headscale) and P30 (Technitium DNS). Find or build a branch router that joins
the mesh, sends local DNS to the Technitium server over Headscale, and acts
as the branch gateway firewall: user-activity logging (kept for legal
reasons) and restriction of streaming to save bandwidth. Compare hardware and
operating systems (for example OpenWrt, OPNsense, pfSense) on mesh support,
logging, filtering, licence and cost. Activity logging must follow the
applicable law (for example India's IT Act and the Digital Personal Data
Protection Act: notice to users, purpose, retention, access control); define
that policy with the owner before enabling it.

**Hardware choice (owner discussion, 26 November 2026; prices from Indian listings that day, agent estimates):**
- **Box:** a fanless mini PC with an Intel N150 (or N100) processor, 4 Intel i226-V network ports (not Realtek:
  FreeBSD's drivers are less reliable), 8 GB RAM and a 256 GB NVMe SSD; about ₹18,000–22,000 per site; a seller
  with an Indian warranty. Many units are sold without RAM and SSD.
- **System:** OPNsense (needs an x86 processor) for DHCP, DNS, firewall and the mesh gateway; spare ports for a
  separate camera network or a second internet line.
- **Wipe on arrival:** install OPNsense fresh; never use a preinstalled system.
- **Addresses:** every branch and the NVR site get their own LAN range; the mesh cannot route between sites that use
  the same range.
- **To check before buying:** the OPNsense Tailscale plugin (`os-tailscale`, community-supported) must sign in to our
  own Headscale (P29), not only hosted Tailscale; it creates no firewall rules (interface and rules added by hand);
  licence, maintenance and security review per the adoption rule.
- **Owner decision:** trial the box on hosted Tailscale now and move it to Headscale later, or wait for P29.
- The box also carries the project's cameras that can be wired back to it (P88).

**A boot server at every branch, on this box (owner, 2 December 2026):** "we'll go with the option of having a tftp
server at branch level … include this in that item". It replaces the earlier proposal of a separate always-on helper
box per site (P166). The router box serves, on the branch network only:
- **DHCP boot answers:** OPNsense's own DHCP (dnsmasq) tells a booting thin client where its boot loader is; the
  answer differs by device type (PC firmware, UEFI HTTP boot, desk phones).
- **TFTP for small files only:** the iPXE boot loader for thin clients (about 1 MB), and firmware for devices that
  can fetch nothing else. TFTP has no password and no encryption, so it is never reachable from the internet or the
  tailnet, and never carries a file with a password in it.
- **HTTP for the thin-client system image** (P166), kept as a local copy on the box's SSD, so a morning of boots never
  crosses the branch's internet line. New versions arrive over the tailnet from the master copy, signed, and the box
  keeps the previous version for rollback.
- **To check on the trial box before buying in bulk:** OPNsense's dnsmasq boot fields; TFTP through the community
  `os-tftp` plugin or dnsmasq's own TFTP (and that it starts at boot); a small web server on the LAN interface only
  (the `os-nginx` plugin); the third-party `os-netboot` plugin does all three but is a one-person project with no
  release history (fails "actively maintained" today). Each one goes through "Choosing a tool" and our changes to
  OPNsense go in the register.
- **Desk phones (the office phone system, P167):** the same DHCP answers point IP desk phones to their provisioning
  address, on a separate voice network. Phones that can fetch their settings over HTTPS take them from the phone
  system itself, with a password; their settings hold the line's passwords, so they never go over TFTP. TFTP serves
  phones only for firmware, or for a model that can do nothing else, with an encrypted settings file.
- **Master copy and test:** the images are built from the public repository (P166) and kept on TrueNAS, with the test
  copy. A TrueNAS app (a container) serves a test thin client on the home network, so a new image is tried there
  before branches get it. TrueNAS's own TFTP service was removed in SCALE 23.10, so any TFTP there is an app. Nothing
  boot-related runs on the VPS: a network boot starts with a local broadcast that cannot cross the internet.

### P57 — The platform survives restarts and reboots without an outage

**App:** general · **Also touches:** drive, mail, editor · **State:** in progress

**Status:** approved by the owner 20 November 2026 ("take precautions that all
systems come up without the outage we faced today"); in progress. Background:
production rebooted unexpectedly at 10:34 IST (provider question open); 33
containers returned by themselves, tailnet ports came back, but the Drive
editor bridge (collaboration) crash-looped because Drive's oCIS advertises one
of its five internal addresses at random after each start (emergency fix: the
bridge was attached to the `coolify` network, a runtime patch).
**Precautions to build (all in the repository, test first):**
1. **Bridge on every oCIS network** in the Drive stack and production profile
   (`extra_networks`), so any advertised address is reachable; start it after
   oCIS is healthy (depends_on healthy, retry on failure).
2. **Docker after Tailscale** on the hosts (systemd drop-in for docker.service:
   After/Wants tailscaled), so containers bound to tailnet addresses (private
   DNS, Mail 465/587/993/8020/8030) never start before the address exists.
3. **Post-boot check with self-repair** (a systemd unit after docker): waits for
   the containers, checks the editor bridge is stable and registered (restarts
   it once if not), checks ERP, sign-in, Drive, Mail, DMS and the editor host,
   checks the tailnet ports, writes a status file/log and fails loudly if
   anything stays wrong; alert for "container restarting".
4. **Longer shutdown time for databases** (stop grace period) so a reboot never
   cuts a database off mid-write.
5. **Reboot drill on the test VM** (planned, night or when the VM is free):
   reboot it and prove that every test host comes back, the Drive editor opens
   an .xlsx, sign-in and Mail work, and the backup timer is intact; repeat after
   restarting oCIS several times.
6. **Checklist and planned reboots:** a post-reboot checklist in
   `docs/production-moves.md`; kernel-update reboots planned for the night
   window, announced, followed by the check; ask the provider (owner raised the
   10:34 IST reboot with them, answer awaited) to give notice of maintenance.
7. **Stalwart after a reboot (found 21 November 2026):** after the 20 November
   reboot production Mail sign-in returned a Stalwart 500 until its settings were
   reloaded (see the 21 November release entry). The post-boot check must run
   `ReloadSettings` through the admin API and then a real sign-in check; Stalwart's
   tracer must also write somewhere that exists (stdout or a mounted folder).
8. Do NOT reboot production as a test; after the drill on test passes and the
   provider answers, the owner decides whether to schedule a planned production
   reboot.
Order (owner's rule): branch, test (drill), merge, production with a rollback
point (the production changes are small: recreate the editor bridge with the
extra network, install the drop-in and the check unit; none restarts Docker).
Coordination: the test VM must be free of the first crippled refresh before the
drill.

**Tested on test (21 November 2026, owner go "2": drill today on the current test host):** PR #7 brought up to date with
`main` (`58585ab`), deployed to test, host checks installed. Editor bridge on all of oCIS's networks; five oCIS restarts
in a row: bridge never restarted, boot check passed each time. **Reboot drill 16:53:50 UTC:** back in about half a minute;
boot check "passed after 4 attempt(s)" 54 s after Docker started, no repair needed; Docker started after Tailscale; same 26
containers and images; the bridge retried 6 times in the first 20 s (oCIS NATS and the editor address not yet up), then
stable with no errors. **Learned for the production promotion:** the new shutdown grace reaches database and Redis
containers only when they are recreated (test: ERP `db`, `redis-cache`, `redis-queue`, 11 s), so the release must recreate
them at a quiet moment. Test record on PR #7. **Remaining:** owner opens a document in Drive on test after the reboot;
then merge and production promotion on the owner's go; repeat the drill on the VPS after the move (P33 successor).

**Released (21 November 2026, PR #7, `d2acab5`):** shutdown grace live on ERP and DMS databases and Redis; host checks
installed on production and passing; Drive's bridge already on all oCIS networks. **Open follow-ups:** (1) ~~enable the
editor-bridge check on production~~ done 22 Nov (PR #23, `85c3f01`);
(2) ~~port 587~~ removed 22 Nov; (3) ~~worker settings drift~~ not drift (the file is written once and kept by design;
release log 22 Nov); (4) repeat the reboot drill on the VPS after the test move; (5) ~~a planned production reboot~~ done 22 Nov 00:55 UTC: everything came back by itself (release log).

**Reboot of 26 November 2026, 15:30 UTC: one container did not come back (owner: record it here).** After an
operator's reboot of production (new kernel), `p72-observability-prometheus-1` stayed down: clean exit 0 at
15:30:05 UTC, not out of memory, restart policy `unless-stopped`. Its five siblings in the monitoring stack (same
policy) and the other 33 containers came back. Found 16 minutes later by chance (P97 session); started by hand at
15:56:02 UTC on the owner's yes (receipt `production-prometheus-started-after-reboot-20261126`); metrics from 15:30
to 15:56 UTC are missing and no metric alert could fire in that time. The monitoring stack (P72) was added on
24 November, after the reboot drills, so it has never been through one.
**Likely cause, not proven:** Prometheus stops within half a second of the stop signal, so Docker recorded it as
exited before the Docker service itself stopped, and `unless-stopped` does not start a container recorded as
stopped when Docker starts again.
**Open follow-ups (nothing started; owner's go needed):**
(6) lasting fix through the repository and the test site: restart policy `always` for the monitoring stack (or
another start-at-boot guarantee), then reproduce with a reboot of the test VM to prove the cause and the fix;
(7) the boot check counts the containers that were running before the reboot and reports any that did not come
back, on test and production, with an alert that does not depend on Prometheus;
(8) check the other stacks for services that stop as fast (same risk); (9) the reboot drill list names the
monitoring stack.

**Follow-ups 6 to 9 built and tested on the test VM (owner's go, 26 November 2026, night; public PR #112, receipt
`p57-test-boot-counts-containers-f971f54`):**
- **Cause:** not reproduced. A reboot of the test VM brought back throwaway copies of Prometheus with
  `unless-stopped`, `always`, and `unless-stopped` with a slow stop. Production could not be read from this session.
  So the fix does not depend on the cause.
- **Fix:**
  - The watch saves the running containers. After a reboot the boot check starts each one that ran before
    (`always` or `unless-stopped`) and is still down after a minute, once, and fails on anything still down.
  - It mails the admin through a dedicated sender when it repaired or failed something.
  - The monitoring stack uses `restart: always`.
  - Exporter-only hosts remove the central containers instead of keeping them stopped. On the test VM the four
    pilot leftovers were removed; their volumes are kept.
- **Second reboot with the fix:** the boot check started a deliberately lost container once (76 s after boot) and
  passed.
- **Follow-up 8 (other stacks):** on test every container with a restart policy came back. The boot check's start
  now covers any stack that does not.
- **Follow-up 9:** the reboot checklist names the monitoring stack.
- **Open:**
  - Production promotion (host check, monitoring policy) and the dedicated SMTP-only alert sender on production
    mail with the admin as recipient. Both need production access and the owner's go.
  - The restart watch reports the editor bridge's normal start-up retries after every boot (small follow-up).
- **Merged** as `f5ac9ec` (PR #112, 26 November 2026, 18:30 UTC). **On production** since 26 November 19:07 UTC (owner's go, 27 November IST).

**Production (owner's go, 27 November 2026, IST; release log of that night):**
- Boot check from `f5ac9ec` installed; monitoring stack on `restart: always` without a restart; boot check by hand passed.
- Dedicated SMTP-only alert sender `smtp-host-alerts` created on production mail (send-as `noreply`, allowed only from
  the VPS's tailnet address); recipient: the owner's mailbox (owner's choice). No mail sent yet.
- **Follow-up 10 (found during the promotion; owner chose the repository fix):** the VPS cannot reach its own mail
  server under the certificate's name. Public PR **#117** adds `host_checks.alert.address` (connect to the tailnet
  address, certificate still verified for the name); on the test VM at `84c578e`, CI passed. **Done:** merged as
  `e82f0f2`; on production from main `b4fdae5` (26 November 19:19 UTC): alert section and Prometheus (owner: yes) in
  the boot check, one test alert mailed to the owner; **the owner confirmed it arrived** (27 November).
- Not covered: a production reboot with the new check (proven on the test VM).

### P62 — Daily upstream watch: new releases, security flaws, patches, upgrade decisions

**App:** general · **Also touches:** none · **State:** in progress

**Installed on the test VM (26 November 2026, owner go):** read-only clone of public `main` in
`<server path>` (`47da25e`), profile `<server path>` (coolify 4.7.5 and rustfs 1.0.4
as recorded for production; docker 29.10.0, tailscale 1.104.7, ubuntu 24.04, linux 6.8.0 and traefik 3.7.19 read on the
test VM; **truenas, restic and production's own traefik version not yet entered**: this PC has no production key and
the TrueNAS host key did not match, so the connection was refused and not overridden), service and timer from the
examples without the GitHub token lines, timer daily 06:30 IST. First run with a guessed traefik 3.7.0 reported 4
urgent Traefik advisories; the test VM actually runs 3.7.19, which fixes them, so the profile was corrected and the
output reset. The second run had no urgent finding but 53 source errors: GitHub's limit for requests without a token
(60 an hour). **Remaining:** a read-only GitHub token on the test VM (owner creates it; the service lines are then
restored); production's traefik, TrueNAS and restic versions in the profile; confirm production traefik is at or above
3.7.15; digests into this repository (`docs/upstream-watch/`); one week of digests reviewed and the false-positive list;
then close.
**Token in place (26 November 2026):** the owner installed a fine-grained read-only token (root-only file on the test
VM); the service uses it. Full run: 0 source errors, 56 open findings, none urgent; baseline saved as
`docs/upstream-watch/2026-11-26-baseline.md`. **One "upgrade now":** Traefik 3.7.19 (Coolify proxy, public),
GHSA-3rh5-223h-cpwr (unauthenticated memory exhaustion in the Brotli compression), fixed in 3.7.20; the 3.7 line reached
end of life on 23 November. Raised to the owner; production's Traefik version still to be read. **Exposure:** part of
the token's text appeared in a screenshot in the agent conversation; rotation recommended to the owner. **Closed (owner,
26 November 2026):** the owner had already replaced the key; the exposure is closed. Check without reading the key:
the last run (26 November, 14:04 IST) had 0 source errors; whether it already used the new key is not recorded. The
next scheduled run (27 November, 06:40 IST) is the first known to use it.

**Status:** open, owner request 21 November 2026; not started. **Why:** the whole stack is
open source and pinned (ERP core and apps, authentik, Drive, ONLYOFFICE, Stalwart, Bulwark
webmail, Paperless, Coolify, Traefik, databases, backup tools, the host operating systems).
New releases, security advisories and upstream fixes reach us only by chance; the ONLYOFFICE
sheet-view crash of 20 to 21 November is an example of a defect that a watch would have
connected to a fix or a workaround.

**Build:** a daily job that (1) reads the inventory of pinned versions and image digests from
the repository (`deployment/` locks, stack definitions and `inputs.json`, each module's
`upstream.json`) plus the components that are not in it (Coolify, Docker, Tailscale,
TrueNAS, the Ubuntu hosts and kernels, restic, RustFS); (2) asks the public sources for
what is new: releases and changelogs, security advisories (GitHub advisories, OSV.dev,
NVD, vendor notices) and open upstream issues that match our versions; (3) writes a short
**daily digest** to the private repository (`docs/upstream-watch/YYYY-MM-DD.md`, only when
something changed, plus a weekly roll-up) and sends the owner a message; a critical,
actively exploited flaw on an internet-facing component is flagged the same day.

**For each finding:** component and our pinned version; what changed; severity and whether
our version is affected; exposure here (public, tailnet only, test only); whether a fixed
version or a workaround exists; compatibility and breaking-change notes; licence changes
(P35 principle 2); and a recommendation: ignore, schedule, or upgrade now, with the reason.
Findings that retire one of our own workarounds are linked (for example the ONLYOFFICE sheet-view
guard, to be removed once the pinned build no longer needs it).

**Rules:** the watch never upgrades anything. Every upgrade is a normal branch, test,
merge, production change with a rollback point, taken up by the owner, ideally together
with related P items. The recommendations are written by an AI agent and are advice: the owner
decides. Run it where it holds no production credentials (for example the test VM or a
scheduled agent), reading only public sources and this repository's pins. First run is
a baseline report of everything that is behind its latest stable release; dry-run for a
week before any message is sent; keep a short false-positive list. Related: P59 (drift
check), P57, P61, P42.

**First run and finding (22 November 2026):** the colleague's tool (PR #30, branch `p62-upstream-watch`, `a33dd47`, checks
green; review and test-site run pending) found, and our session confirmed at the source, that production's **Frappe
v16.56.0 is affected by GHSA-vwqr-4mjv-ffrm** (high, "Unauthorised sending of email in email communication due to
missing validation", published 19 November, affects >= 16.0.0 < 16.60.1, fix 16.60.1). All other recent Frappe
advisories were fixed before 16.56.0. **How it slipped through:** releases on 21 November were promoted without an
advisory check (the watch was still a plan); the owner's rule "security before features and deployments" now requires
that check for every promotion (working agreements, `AGENTS.md`, decision log). **Upgrade:** the colleague's agent was
asked to prepare the Frappe upgrade on a branch (release notes and advisories reviewed, compatible app versions,
tests); building the ERP image, the test site and production stay with the maintainers, each on the owner's go.

### P67 — Test deployments: one complete step, no hand-run pieces or drifting profiles

**App:** general · **Also touches:** test-site · **State:** open

**Status:** open (found 21 November 2026 installing PR #15). The test deploy script (also behind "Refresh code")
renders the stacks and rebuilds images, but not the test gateway file (`prepare_ingress.py`), the test profiles
(`prepare_test_profiles.py`) or the ERP setup (bootstrap); those were run by hand. The regenerated refresh profile
also differs from the installed one (code-refresh settings), so the installed profile has drifted from what the
repository produces. **Fix:** the deploy step renders and installs the gateway file and profiles and applies the ERP
setup when their inputs changed, shows a diff, keeps a rollback copy; reconcile the refresh profile. Belongs with P54
(branch deploy button) and P59 (drift check). Note: a "Refresh code" to `main` before PR #15 is merged would leave the
test gateway with PR #15's routes but `main`'s code.

### P68 — A repository check for imports of names that do not exist

**App:** general · **Also touches:** none · **State:** open

**Status:** open (lesson of P64, 21 November 2026). A lazy import inside a function (`from .combined import
before_request`) of a name that does not exist passes every unit test that fakes the module, and fails only at run
time. Add a static check to `tools/check_repository.py` (or CI) that resolves imports of the project's own modules
(for example pylint's `no-name-in-module` / `import-error` for `erpnext_drive_integrations`), and the rule that tests
import the real module under test rather than a fake copy of it.

### P70 — Mail and WhatsApp domain split: `tenant.example` for production, `example.com` for the demo

**App:** general · **Also touches:** mail, test-site, erp, signin · **State:** open

**3 December 2026 (owner): no second WhatsApp number** (P178 replaces WhatsApp). The demo and test get their own Telegram bot.
Chat on production is needed before the trial run.

**Status:** owner decision 21 November 2026 ("tomorrow we'll have separate email domain for prod and separate email
for unformat; separate WhatsApp also"); not started, waits for the owner to take it up. Shared foundation of **P19**
and **P63**: the three are planned, tested and released together, each keeping its own status.

**Started 27 November 2026** (owner: "we'll keep test.unformat exclusively to test and migrate 3 mailboxes to prod
tenant.example"; go on the step-by-step plan).
- **Step 0 done**, read-only (see P19 and P12): production mail has only `example.com`, and outside delivery
  passed.
- **Plan:**
  1. The owner's Google admin console details.
  2. `tenant.example` on production mail, rehearsed on test with a neutral domain.
  3. DNS records added at Google, MX unchanged.
  4. A pilot copy of one mailbox, then the other two.
  5. MX switch in a window the owner picks, then a final catch-up copy and about 7 days of watching both services.
     Rollback: put MX back to Google.
  6. Move the other places that use the old addresses (scope point 1), and write the SOP for moving a user's mail.
- Every step that changes something waits for the owner's go.
- **Steps 0 and 1 done; paused before Step 2 (owner, 27 November 2026):** to be taken up in a couple of days, when
  the app sign-up is ready, so users are enrolled and given their mail together (details in P19). Nothing set up on
  any server.
**Decided:** production mail uses the company domain `tenant.example`; `example.com` becomes the demo's own mail
identity; a second WhatsApp number is the demo's channel. Demo users send evaluation mail and messages from
`example.com` and the Unformat WhatsApp number (with the P63 allow list and test/demo marker).

**Scope**
1. **Production on `tenant.example`:** add the domain to the production mail server (DKIM, SPF, DMARC, MX, autoconfig),
   create or move the production mailboxes to it; the three Google mailboxes move under P19 (blocked by P12, PTR).
   Today `tenant.example` MX points at Google and `example.com` at our server; in the production ERP 9 of 10 active users
   sign in with personal addresses of a public mail provider and 1 with `example.com`, so few accounts change. List every place the old address is
   used (authentik, ERP users and Email Accounts, Drive, DMS mail import, sender addresses, invitations) and move each.
2. **`example.com` for the demo:** where its mail runs (recommended: production mail server as a separate domain,
   because the test site sits on a home connection with poor outgoing delivery; alternative: the test site's own mail
   server), the demo sending accounts, DNS records; production keeps nothing on it afterwards.
3. **Second WhatsApp number** for the demo (Meta business number), linked to P04; production WhatsApp stays separate.
4. **Web addresses:** production websites stay on `example.com` host names unless the owner decides otherwise; only
   the mail and messaging identities split.
5. **Order and rollback:** DNS changes, mailbox moves and client reconfiguration in an agreed order with a rollback
   point; nothing changes until the owner says so.

### P71 — GitHub CI/CD and central secrets management: Actions deploy test and production; "Refresh code" button removed

**App:** general · **Also touches:** test-site, erp, mail, drive, dms, signin · **State:** open

**Status:** owner decision 21 November 2026 ("lets go with this github ci/cd"); plan **settled** the same day;
**scheduled for later, nothing built**. Starts only when the owner says go (standing rule). Priority: rank 6 (tier 1). Replaces the hand-run deploy steps; takes over
the deploy parts of **P67** (one complete test deploy), **P54** (branch deploy button) and much of **P59** (promotion
plan and drift check); those items are reviewed and closed or narrowed when P71 is planned.

**Target flow (GitHub's standard practice):**
1. **Pull request opened or updated** (branches of this repository only): a GitHub Actions job deploys the branch to
   the test site and records a deployment (commit, time, result) on the pull request; merging can require it to have
   passed, so "tested on test" is enforced by GitHub instead of a written note.
2. **Pull request closed without merging:** a job deploys production's revision (`main`) to test, so test never keeps
   rejected code. **Merged:** nothing to reset.
3. **Merge to `main`:** a job promotes the **same tested build** (build once, promote that image) to production; it
   waits in a protected GitHub "production" environment for the **owner's approval**. Rollback = approve the previous
   version again.
4. **Runners:** GitHub's standard self-hosted runner on the test host and on production; they connect out to GitHub, so
   the design does not depend on where test runs (home host today, a VPS from 22 November 2026).

**"Refresh code" button removal (plan):** the button's job (put test back on production's code) is taken over by
step 2. Remove it only after the pipeline has run that reset successfully on test: (a) the pipeline's reset works and
is visible on the pull request; (b) remove the button, its endpoint and its worker path from the portal and the test
refresh module (keep "Refresh data", which is separate); (c) update the test-refresh module README, the runbook and
`docs/decisions.md`; (d) tests prove the button and its endpoint are gone and "Refresh data" still works.

**Design points to agree:**
- **Public logs:** job logs of a public repository are visible to anyone, while today's deploy scripts print host
  names, addresses, server paths and names; jobs print neutral output only, with a leak check that fails the job.
- **Secrets stay on the servers** (AGENTS.md): runners read the servers' own secret files; nothing in GitHub secrets
  beyond what GitHub itself needs.
- **The GitHub account becomes a key to production:** two-factor login and recovery codes (P41), `main` protected
  (no direct pushes), production approval by the owner (alone or with a second person: to decide), the production
  runner limited to deploying.
- **Fork pull requests** (outside contributors, for example the mobile app) never run on our runners automatically
  and never see secrets; their code is deployed to test only after a maintainer brings it into a branch here or
  approves the run.
- **Break-glass:** a written manual deploy and rollback for when GitHub is unavailable.
- **Production-only parts** (route files, DNS, proxy settings) keep the post-release browser and protocol check
  unless the pipeline is taught to check them.
- **Runner upkeep:** runners are updated like any other component (P62 watch).

**Discussion record (owner, 21 November 2026):**
- *Why "Refresh code" at all if releases go main, test, production?* In the normal flow it adds little: after a merge,
  test already runs what `main` has. It matters only when a branch is not merged (rejected, abandoned, or replaced by
  another branch), when test would keep code production will never get. Decision: replace the manual button by the
  pipeline's automatic reset on "pull request closed without merging", then remove the button.
- *Design must not rest on assumptions about where test runs* (owner): test moves to a VPS on 22 November 2026. The
  standard GitHub runner connects out to GitHub, so the design works on any host; a direct GitHub call (webhook) may be
  added on a public host as an extra trigger, never the only one.
- *Owner found the first sketch (polling and scripts of our own) a workaround with too many failure points* and asked
  for standard practice: GitHub Actions with self-hosted runners, deployments recorded on pull requests, a protected
  "production" environment with owner approval, build once and promote that build.
- *What we lose:* nothing functional; trade-offs accepted with mitigations: dependence on GitHub (break-glass manual
  procedure), the GitHub account as a key to production (two-factor, protected `main`, owner approval, limited
  runner), **public job logs** (neutral output plus a leak check), secrets stay on the servers, slower hands-on fixes
  in incidents (break-glass covers emergencies), production-only parts still checked after release, runner upkeep.
- *No reason to wait for the VPS move* to start: only the test runner is host-specific (minutes to reinstall).

**Agreed order of work (when the owner says go):**
1. Pipeline for test: pull request opened or updated deploys the branch to test, deployment recorded on the PR.
2. Reset on close: pull request closed without merging puts test back on `main`.
3. Remove the "Refresh code" button (after step 2 has worked on test), with docs and tests.
4. Central secrets management (scope added 22 November 2026, below): choose the tool, move the secrets, deploys
   read them from it.
5. Production: merge to `main`, same tested build promoted after the owner's approval; rollback by approving the
   previous version; break-glass procedure written.
6. Then review P67, P54 and P59: close or narrow what P71 has taken over.

**Still to confirm at the start:** who approves production (owner alone, or owner plus a second person).

**Scope added (owner, 22 November 2026): central secrets management.** Reason: secrets live as plain JSON in several
places on the servers (private profiles, rendered inputs files, Coolify definitions), the same value in several copies
(the ERP root password was in three inputs files plus the profile, and the profile silently overrides the inputs file),
and four credentials had to be rotated on 21 and 22 November after the agent printed them in a session terminal.
Note: a secrets manager does not stop someone with root on a server from reading secrets; the printing itself is
fixed by a working rule (never print values; recursive redaction; key names or same/different only).
- **Goal:** one place per secret; deploys (and the GitHub pipeline) read secrets from it at deploy time; no secret in
  GitHub, in job logs or in rendered files that are kept; rotation is one documented step per secret; an access log.
- **Options to compare:** (a) **Infisical** (self-hosted: a service with its own database and master key to run, back
  up and secure; access log, rotation, machine identities); (b) **sops with age** (secrets encrypted in the private
  repository, decrypted only on the server at deploy time; no new service; keys on the servers and in the password
  manager); (c) **Bitwarden Secrets Manager** (fits the owner's password manager; hosted). Criteria: what must run
  and be backed up, recovery if the key is lost (P41 recovery essentials), how the pipeline and the existing renderer
  read secrets, cost, audit.
- **Inventory first:** list every secret (ERP database, authentik, Stalwart, Drive, DMS, editor JWT, worker tokens,
  backup password, Coolify, mail relay, test copies) and where each copy lives today; remove duplicate copies.
- **Owner decides** the tool after the comparison; nothing is installed before that.

### P72 — Monitoring and alerting: know when something breaks (on the TrueNAS, watched from outside)

**App:** general · **Also touches:** erp, drive, mail, dms, signin, editor, test-site · **State:** open

**30 November 2026 (session acts-78): public #134 (stages 1 and 2) ready for the owner.**
- Main was merged in, and the office editor check (P80) and both upstream-copies steps (P124) now report too.
- On the test site: the sender, the test route and the test ERP's source (receipt `p72-test-alert-sender-d5979c3`).
  Alerts open, repeat, resolve and reopen through the route. The public address is refused. The real restore-drill
  check opened a real alert.
- The unit files go onto the servers from main after the merge.
- Not covered by P72: a check that never runs (missed check-in, heartbeat). Owner to decide on a follow-up.

**Status as of 24 November 2026:** production and the TrueNAS test VM check each other every minute.
The test VM checks the production Grafana HTTPS endpoint independently, and the VPS checks the
TrueNAS management port. The HTTPS probes report certificates with fewer than 14 days remaining.
Backup and restore-drill monitors check reports immediately after service failure and check freshness
every five minutes (26 hours and eight days). Phone delivery remains deferred by the owner.

Grafana, Prometheus, Loki and Alloy run on the VPS. The TrueNAS VM runs only the two exporters to
leave RAM available on the appliance. Prometheus collects host and container data from both Linux
hosts. Grafana uses tailnet-only HTTPS and a local administrator. Loki retains the VPS probe
journals for seven days. Test restore probe logs remain on the test VM. The production audit runs
weekly and checks Restic metadata, snapshot age and count, configured snapshot paths, processed-byte
changes and app downtime. First run passed with 16 of 16 parts, eight snapshots, and 23.9 seconds
maximum application stop time. Thresholds are 20% for a processed-byte drop and 120 seconds for
app downtime. TrueNAS direct ZFS inspection found seven recent backup-guard snapshots and enabled
cron, two healthy pools and two existing alert destinations.

**Still open:** a separate TrueNAS replication destination and scheduled ZFS freshness checks,
the bucket policy canary and retention/cost trend validation, offline-copy reminders and a combined
weekly report, and centralized test and application logs. P41 already records the quarterly recovery
check due 18 February 2027. Phone delivery stays pending. See the dated handoff and the private
deployment receipts before changing the service. Links: P57, P61, P15, P02/P40, P11.

**Why:** today every check (boot check, restart watch, backup result, hourly mail health, ERP error logs) writes only to
the server's own logs; nobody is told when something breaks at night. Container logs vanish when a container is
recreated (this slowed the 20 November workbook diagnosis).

**Phases (owner agreed the approach):**
1. **Alerts first:** an uptime monitor checking every public site every minute, and the existing boot-check,
   restart-watch, backup and mail-health failures sent to the owner's phone (mail, Telegram or a push app such as ntfy;
   to choose).
2. **Metrics:** Prometheus (node exporter, cAdvisor) and Grafana for disk, memory, CPU and per-container health on
   production, the test VPS and the TrueNAS; alerts for a filling disk, memory pressure, crash loops, certificate
   expiry.
3. **Logs:** Loki with Alloy, so logs outlive container recreation, with a set retention and access limited like the
   servers.
4. **Not Tempo:** the apps produce no traces; it would add load for no gain.

**Backup alerting in detail (owner, 22 November 2026: "do I get alerts if backups are not running as planned?").**
Today: no. The nightly backup (`cloud-backup`, Restic to off-server storage) and the weekly restore drill on the test
host (`restore-drill`, Sunday 05:00) write their results only to their server's log; nothing is sent. Alert on all of:
1. **Missed run, not only a failed run:** each successful backup sends a heartbeat; no success within 26 hours raises an
   alert (catches a timer that did not fire, a server that was down, a job that hung).
2. **Failed run:** an immediate alert with the reason (systemd `OnFailure`), separate from the heartbeat.
3. **Partial backup:** every expected part present in the snapshot (ERP database, Drive data, Mail, DMS database and
   media, sign-in database and media, configuration); a missing part or a size change beyond a set limit (for example
   a sudden drop of more than 20 %) is an alert, even if the job "succeeded".
4. **Downtime during backup:** the time each app was stopped (`stopped_seconds`) above a set limit is a warning.
5. **Restore drill:** a failed drill, or no drill for more than 8 days, is an alert (the drill moves with the test host
   to its VPS); the drill's own checks (every database imports, table counts) stay the proof that backups restore.
6. **Off-server storage health:** a weekly repository check (`restic check`); the bucket's versioning and the rule that
   production cannot delete protected versions verified on a schedule (`harden_storage.py verify` canary, P40); storage
   reachable; space and cost growth tracked.
7. **Retention:** the number and age of snapshots as planned (newest under 26 hours, oldest about 30 days per the
   lifecycle rule); anything outside is an alert.
8. **TrueNAS copies:** ZFS snapshots and replication on the TrueNAS (`zfs-snapshot-guard.sh`) and pool health, through
   TrueNAS's own alerts (see below).
9. **Human reminders:** the offline USB copy (P40) and the quarterly recovery check of the encryption password and logins
   (P41, next due 18 February 2027) as dated reminders.
10. **A weekly summary** ("all backups and the drill passed this week", or what did not), so silence is never mistaken
   for success.

**Watching the watcher (owner question: how can it monitor the TrueNAS it runs on?):** it cannot alone, so
(a) **TrueNAS's own alerts** (SMART, pool health, scrub failures, capacity) are configured to reach the owner
directly, independent of the monitoring stack; (b) a **heartbeat** ("dead man's switch"): the stack checks in with an
outside service or a small check on the production VPS every few minutes, and missing check-ins raise an alert;
(c) **mutual checks over the tailnet:** the TrueNAS watches both VPSs, and the production VPS runs a tiny check that the
TrueNAS answers.

**Constraints:** monitoring never runs only on the machine it watches; Prometheus, Loki and Grafana need roughly
1 to 2 GB of memory plus storage on the TrueNAS; dashboards and alert channels are reachable only over the tailnet;
no secrets in dashboards or alert texts; licences of Grafana, Loki (AGPL) and Prometheus (Apache) recorded; set up from
this repository as a module (stack files, config, README), branch, test, owner go, like every other stack.

**Alert delivery (owner, 26 November 2026, late evening):** the **admin** receives the alerts (no longer only the
owner; phone delivery as decided above), and the person with authentik admin rights also sees alerts and exceptions
in a widget on their Desk (scope added to P53). Who watches daily: the admin (P96, SOP F5). Sign-ins from unusual
places or networks (P82) reach the admin the same way: on the widget, by mail, or both.

**Taken up (owner's go, 27 November 2026), with the admin part of P53: one alert inbox for the admin.**
- **Inbox:** one alert inbox in ERP. Each alert records its source, server, severity, title and detail (no secrets),
  first and last seen, and a repeat count. A repeat updates the same alert. When the problem clears, the alert
  resolves itself.
- **Sources:** every check sends to it through one shared sender, with a separate key per server that can only
  create alerts:
  - boot check and restart watch;
  - HTTPS and certificate probes;
  - backup monitor and audit, and the restore drill;
  - drift check;
  - editor file safety;
  - the upstream watch's "upgrade now";
  - later, P82's unusual sign-ins.
- **Who:** people with the admin role (from the sign-in admin group). Set in the deployment profile, not in code.
- **Desk:** the alerts widget and the monitoring links panel are in P53.
- **Mail (owner: "yes, mail as well as desk"):** at once for serious alerts (a site down, a failed backup, a
  certificate under 14 days), and one daily summary for the rest. It uses P57's alert sender.
- **Fallback:** when ERP is down, the servers mail the admin directly. Production and the test VM keep watching each
  other.
- **Order:** test site first, then production. Follows the working-agreements rule "What every project's system
  has" (4).

**Public draft #134 brought up to date with main (27 November 2026): `ffd4d96`, CI passed, no conflicts.** Its
first test-site run shares one build with #142 (P53), because both change the Desk; it waits for the test host.

**Stage 1 on test (28 November 2026):** in the combined test build `70636f4`. The report endpoint, the mail logic (captured;
the test site sends no mail), the Desk entry and the page pass their server-side checks (receipt
`p53-p72-p69-test-combined-70636f4`). Open: the owner's look at the Alerts page; stage 2 (route, tokens, wiring the checks).

### P73 — Federated chat (Matrix or XMPP) in the mobile app, replacing Raven

**App:** general · **Also touches:** mobile, raven, erp, signin · **State:** in progress · **Category:** long-term plan

**Owner, 4 December 2026:** files in chat are saved to Drive and only a link is posted (P181); first release.

**3 December 2026 (owner): before the trial run** (P178): each head-office department that deals with outsiders gets a second,
outside room with selected members (not filled from designations), with permanent threads that are never archived.

**Owner, 29 November 2026: the chat's layout and rules** (answers to the agent's four questions, and three
instructions):
1. **Layout: yes.** A space per office or site, a room per department inside it, each conversation a thread.
2. **Incidents go in the department rooms;** no "Events & incidents" room, and no incidents button in the app.
3. **A thread is archived 72 hours after its last message** (owner, 29 November 2026, later: "72 hrs after the
   last msg"). Matrix has no archived state; the phone app shows them apart and brings a thread back on a reply.
4. **Cameras are kept separate from chat:** no camera events in chat (P87).
5. **No encryption at all.** Built: the chat server refuses it (public #171, register CHAT-2).
6. **Other Matrix servers: the administrator may allow or stop it; off for now.** Built as the deployment setting
   `CI_CHAT_CONFIGURE_FEDERATION` (the agent chose a setting over a screen: it needs a redeploy of the chat stack
   either way). Company rooms are made unfederated, so they stay on our server even when it is on.
7. **Spaces and rooms, as given by the owner** (private; site setting `chat_spaces` on the test ERP):
   - HO: Acts-Taxes, Assets, Fin-AP-AR, HR-PR, Proc-Inv, Prod-Sales, Notices-Announcements
   - KHAM, KNBT, MDPL, NAND, PLVM: Plan, Assets, Prod, HR-PR, Stores each

   Made on the test chat on 29 November 2026 (6 spaces, 32 rooms; receipt `p73-test-chat-spaces-20261129`).
   Room names are exactly the owner's; the room's topic names its space, because the same name ("Plan") is in
   five spaces. **Who is in which space and room** (owner, later on 29 November: "YES pl refer to our yesterday's
   decision about grouping designations"): a site's people from the field sites they are assigned to, head-office
   people from their employee record, rooms by department, widened by P121's designation levels (top management
   everywhere; department head: their departments' rooms in every space; project manager: every room of their
   projects' spaces; no login: nothing). Built in #171 356d533.
   - **Agent's choices:** "Notices-Announcements" holds everyone with a login, from every space, and everyone may
     post there; a room is fed by the ERPNext department of the same name unless the setting names others.
   - **Open: which ERPNext departments feed which room, and which field sites are KHAM, KNBT, MDPL, NAND and
     PLVM.** The owner's room names (Acts-Taxes, Fin-AP-AR, HR-PR, Proc-Inv, Prod-Sales, Plan, Assets, Prod, Stores)
     are not ERPNext's standard departments. The test site uses a test-only mapping (receipt
     `p73-test-chat-members-9b6cc96`); production needs the company's own.
- **Done on test (29 November 2026):** the chat stack from `p73/chat-spaces` 23d7406 (receipt
  `p73-test-chat-no-encryption-23d7406`); the room bot's spaces in the test ERP 644abee (receipt
  `p111-test-home-chat-spaces-644abee`). Production has no chat stack (P70).
- **Told the app developer** on public #114 (issuecomment-7251079600): no incidents button, the four places at the
  bottom, start the chat integration, no encryption, our server only, the thread archiving.


**Owner, 27 November 2026, evening: all at once and now.** Production is not in real use yet, so there are no live
chats to move. Raven's removal with the notification service (P108), Matrix chat (P73) and the light mail client
(P109) start now, in parallel. The agent had recommended deciding all together but building the app parts after
attendance and approvals, because the same app developer builds Phase 1 to 3; the owner chose parallel work and
accepts that risk.

**Matrix now (owner, 27 November 2026, evening):**
- **Server: Synapse** with the **Matrix Authentication Service** (MAS) signing in through authentik: the proven
  route for an outside sign-in service (MAS works only with Synapse today). Lighter servers (Tuwunel, continuwuity)
  stay on record as alternatives. Synapse needs about 1 to 2 GB of memory at minimum: check room on the test VM and
  the production server first.
- **App library:** Matrix's Rust SDK through its Kotlin bindings (Apache-2.0). Element X Android's screens may be
  reused (AGPL-3.0-only, compatible with this repository's AGPL; reused files keep their notices).
- **Company rooms unencrypted** so the company can keep, search and export them (record keeping); direct messages
  the same unless the owner decides otherwise.
- **ERPNext bot:** posts document events and approvals into the right rooms, rooms per project or site, people and
  groups from ERPNext and authentik.
- **Server name (owner, 27 November 2026, evening): `chat.<company domain>`**, so addresses are
  `@name:chat.<company domain>`. Chosen over the bare domain (which would tie chat to the website serving two
  well-known files for ever): the chat server stands on its own address, separate and replaceable. The name can
  never be changed afterwards, so production starts on the company domain people keep (P70's split), not the demo
  domain. The test server has its own throwaway name.
- **Chat name (owner, 27 November 2026, night): `firstname.initial`**, with a number on a clash (`asha.d`, then
  `asha.d2`); made once at onboarding, never changed and never reused; addresses are `@asha.d:chat.<domain>`.
  The sign-in user name stays the full mail address (which Matrix does not accept as a name). The sign-in service
  holds the chat name as a user attribute `chat_name` and gives it to the chat sign-in as a claim; without it a
  person cannot sign in to chat. The sign-up service (P82) generates it; until P82 is built it is set by hand.
- **Every new server part gets** monitoring, backups and a test copy from the first deployment (working agreements).
- **Progress (27 November 2026, night):** the stack is public PR #139 (`p73/matrix-stack`, `9890da2`) and runs on the
  test VM since 14:41 UTC (receipt `p73-test-chat-stack-9890da2`), with sign-in set up in the test sign-in service.
  #139 merged at `5f3a897` (14:45 UTC); the production relay carries the two test names since 14:46 UTC (receipt
  `p73-production-test-relay-chat-names-735b117`), so the test chat answers from outside with valid certificates.
  13 test people have a chat name. **Merged, on test only:** production gets a chat stack only on the company domain
  people keep (P70). The owner signed in on test (`@asha.d`). **The business system's bot** (`@erp`, no admin
  token; people join by automatic acceptance of its invitations) is public PR #143, on test since 17:57 UTC
  (receipt `p73-test-chat-bot-92b77c4`), merged as #143 (`2f296e2`). **The room module** (site, team and Notices
  rooms from Field Sites, nothing stored in ERPNext; a team is the supervisor's team at a site) is public draft PR
  #144, merged at `f30c4e2` (18:23 UTC, 27 November; tested commit `3c8aff5`): tried live against the test chat
  server and for four minutes on the test ERP (receipt `p73-test-erp-chat-rooms-3c8aff5`). **Merged, not deployed:**
  the test ERP is back on another session's build (#142) and gets the module with its next build from main;
  production has no chat stack yet (P70). The Firebase project `unformat-erp` exists since 28 November 2026 (app `in.unformat.erp`); its server key is on
  the test VM and Google accepts it. **The chat alert gateway** (Sygnal, optional, private, content-free) is public PR #148 (`043955e`), on the test chat
  stack since 27 November 19:06 UTC (receipt `p73-test-chat-alert-gateway-043955e`): it reaches Google; an alert on a
  real phone waits for the app. Approvals alerts wait for #82. Not built:
  the push gateway, the ERPNext bot and rooms, monitoring, backups and the drift check for the stack, the production
  route file.
- **First step:** the adoption check (licence, maintenance, security history, how fixes are published) for Synapse,
  MAS, the Rust SDK and the push gateway, recorded in the decision log; then Synapse and MAS on the test site.

**Owner, 27 November 2026 (amends the plan below):** **Matrix**, not XMPP, as the internal chat, built into the
native app (P50) later. Raven is removed from ERPNext **before** this chat exists (P108), so step 4 below becomes "use
the Raven export from P108", and "run both for a period" no longer applies. The app is now native Kotlin, so the
client library to check is Matrix's Rust SDK through its Kotlin bindings (as Element X Android uses it; licence and
maturity to verify), not the React Native packages in the first findings.

**Plan (owner, 26 November 2026; replaces the "idea" below as the goal):** replace Raven with a federated chat
(Matrix or XMPP), built into ERP Mobile as its Chat tab (P50), and retire Raven once the new chat carries the work.
It must keep what Raven gives today inside ERPNext: the same users and roles (authentik sign-in), sharing ERP
documents, document-change and approval messages, and company record keeping.

**What:**
1. **Choose the protocol and server** on the test site: Matrix (servers Synapse, continuwuity or Tuwunel; sign-in with
   authentik through the Matrix Authentication Service) or XMPP (servers Prosody or ejabberd; lighter to run). Compare:
   a usable client library for the app (React Native) under a licence that allows commercial use, sign-in with
   authentik, push to phones (P14), federation, encryption against company record keeping (encrypted rooms cannot be
   archived or searched by the company), retention and export, running cost, security history.
2. **ERPNext integration:** messages for document changes and approvals, sharing a document into a chat, the people
   and groups from ERPNext.
3. **Chat in the app:** the Chat tab, chats per project or site, files through Drive (not stored twice; see P16),
   push.
4. **Move from Raven:** decide whether old Raven messages are moved, archived or kept read-only; run both for a
   period; then retire Raven and close the Raven items it makes redundant (owner decides each).

**First findings (26 November 2026, public sources, not verified):** the community package `react-native-matrix-sdk`
is unfinished and limited to non-commercial use, so it is not usable; the app would use Matrix's official libraries
(JavaScript, or the Rust SDK through native bindings: maturity to check). For XMPP, React Native libraries exist but
are small; check maintenance. **Agent recommendation:** compare both on the test site with the checks in step 1, with
Matrix as the first candidate for its apps, bridges and federation, and XMPP if running cost and simplicity weigh more.

**Owner decisions needed:** federation from the start or later; encryption policy for company rooms; what happens to the
Raven history; priority (the item stays a long-term plan until the owner ranks it).

**Earlier idea (22 November 2026):**

**Status:** owner idea, 22 November 2026; recorded as a long-term plan, not scheduled. Nothing starts until the owner
decides.

**Idea:** Matrix is a federated, open messaging standard: users on different organisations' servers can share rooms.
One day, separate tenants of this platform could talk to each other directly, which the current chat (Raven, inside
one ERP site) cannot do.

**Comparison made on 22 November 2026 (summary):**
- **Raven:** AGPL-3.0, now maintained by Frappe; deep ERPNext integration (same users and roles, share any ERP document,
  document-change messages, AI agents on ERP data); no federation; no end-to-end encryption (company can keep and
  search messages); mobile app younger (iPhone app, Android via app or the v3 PWA); almost no running cost here.
- **Matrix:** open standard (Matrix Foundation) with several servers (Synapse; lighter continuwuity and Tuwunel) and
  very polished apps (Element X, FluffyChat); federation built in; end-to-end encryption by default (privacy, but
  company records cannot be kept or searched in encrypted rooms unless configured); single sign-on with authentik
  needs the Matrix Authentication Service for Element X; group calls need a call server (LiveKit); bridges to other
  networks exist (WhatsApp bridging uses personal accounts: terms-of-service risk); no ready-made ERPNext integration
  (one-way notifications through a webhook bot or n8n); a full new stack to run, secure and back up; federation is an
  internet-facing service; the server software cannot be switched after installation.
- **Recommendation at the time:** keep Raven as the office chat; when federation between tenants becomes a real goal,
  pilot Matrix on the test site (light server, Element X, authentik sign-in) and decide its role (between companies
  only, or replacing Raven); a Raven-Matrix bridge would be custom work.

**To decide when taken up:** the goal (between tenants only, or the default chat), the server software, encryption
policy for company rooms, calls, bridges, where it runs, and the effect on mobile plans.

**Owner's look at the chat screen in the Desk (29 November 2026, about 18:10 IST, screenshot of the KHAM space):**
"i need a neat simple layout in chat / how can you merge 2 panes on left into one? / search in 2 places can be
removed / i prefer the drop down menu system we deployed in erpnext clicking a space (project) will give a drop
down of rooms (departments)". Accepted, not started.
- **Today:** Element Web as published (only its settings file is ours): a narrow strip of spaces, a second pane
  with a search box, filter chips (Unread, People, Rooms, Mentions) and the space's room list, and a space home page
  with its own search.
- **Agent's proposal: our overlay on Element Web**, built into our own image like the webmail's (P116), with a
  register entry (re-apply at every Element upgrade):
  - **one left pane:** every space the person is in, as a heading; clicking it opens a drop-down of its rooms, as
    in the ERP's sidebar; the open room is marked; unread counts on the room and, closed, on the space;
  - direct chats with people under a last heading, "People";
  - **no search boxes** (the room list's and the space page's): the Desk's search with Chat chosen runs Element's
    own message search (P53);
  - no filter chips, no "+" to make spaces or rooms (the bot makes them, P73), no space home page: a space opens
    its drop-down, a room opens its messages on the right;
  - threads, files, reactions and the rest of the message screen stay Element's.
- **Considered and set aside:** settings and styles only (cannot make the drop-down); our own chat screen for the
  browser (a whole chat program to build and keep, while the phone app is building its own); another client such
  as Cinny (also two panes; a second program to learn).
- The phone app (P50) shows the same structure natively; the developer is told when this is decided.
- **Tested** on the test site as a made-up account in two spaces: every room reachable from its drop-down,
  unread counts right, a room message and a thread, no search boxes; narrow and wide windows, light and dark.
**Owner (29 November 2026, about 18:40 IST, screenshot of Element's settings): "our users need access to all these
settings?"** and the rule for chat and mail: "we dont allow using chat and email on other devices. its only our mobile app and desktop portal both access is controlled by passkeys" ... "if you're not sure, now is the time to change the rules everywhere to enforce this policy". Accepted, not started.
- **Settings:** people get no Settings screen in the Desk's chat. Each page is covered elsewhere:
  - Account (name, picture, "Manage account", "Remove this device"): the name comes from the employee record through
    the sign-in service; signing out is the Desk's;
  - Appearance: the Desk's mode and font size (P111);
  - Notifications: the Desk's Inbox and the phone (P108); muting a room stays in the room's own menu;
  - Devices, Security & Privacy, Encryption (nothing is encrypted), Keyboard, Sidebar, Labs, Help & About: hidden.
  - Administrators manage chat on the server and through the bot, not in this screen.
- **Only the Desk and our phone app may use chat, enforced on the server:** the chat sign-in service (MAS) accepts
  exactly two registered clients, the Desk's chat screen and our app; other Matrix apps (Element X, FluffyChat and
  the like) register themselves when they sign in, and that is switched off; there is no password sign-in; both
  clients sign in through the sign-in service with a passkey (CHAT-1, P82). Tested on the test site: another
  Matrix app's sign-in is refused, the Desk's chat and the app's sign-in work.
- **Agent's addition, for the owner to keep or drop:** the message box says "Send a message…" instead of Element's
  "Send an unencrypted message…" (no room is encrypted, P73), and Chat follows the Desk's dark mode (P111).


### P85 — Unformat brand public as the default; client brands supplied privately

**App:** general · **Also touches:** portal, mobile, erp, signin · **State:** in progress

**Progress (26 November 2026):** trademark owner: example.com (owner). Public PR #87 (`p85/unformat-brand`, head
`afd74c4`): `branding/unformat/` (logo, favicons with metadata stripped, `brand.json`), guide and trademark note, the
build's default logo and favicons and the front page's default title and name are Unformat, copyright "Copyright ©
2026 example.com". CI passed (55 suites, client identity clean). Not deployed to test: both sites supply their own
branding (no visible change) and the test ERP runs #77 for the colleague's phone test. **Remaining:** owner merges
#87; then the mobile step (app name, app ID `in.unformat.erp`, icons from `brand.json`), agreed with the colleague
because it touches the mobile module and the test sign-in link scheme.

**Why (owner, 26 November 2026):** about 95% of the work is public and only what licences, copyrights and clients
require stays private. Our own brand, Unformat (name, "UN" logo, favicons, app icon, colours), is published as the
default look; users can always replace it. Clients' brands stay private and are supplied when deploying or building.

**What (owner go 26 November 2026):**
- A `branding/unformat/` folder in the public repository with the logo, favicons, app icon and a brand file (name,
  colours, app ID such as `in.unformat.erp`); builds use it unless a deployment supplies its own (deployment
  profile for the portal logo and favicons, build settings for the app's name and ID, as `mobile/app.config.ts`
  already allows).
- A "Replace the branding" guide in the README.
- A trademark note: the code is AGPL-3.0; anyone shipping it as their own product replaces the name and logo.
- Copyright notice in `README.md` and `LICENSES.md`: "Copyright © 2026 example.com", nothing else (owner,
  26 November 2026), instead of "Unformat and contributors". The public P list rules replace this domain with a
  placeholder, so the public copy of this line shows the placeholder until the rules separate the brand domain from
  host names. Note: outside contributors keep the copyright in their
  own contributions unless they assign it; a contributor agreement would settle that (owner decision).
- Production details that are not branding (host names, addresses, the live sign-in policy and group names) stay
  replaced by placeholders in the public P list.

**Owner input needed:** who owns the name "Unformat" (the owner personally or a company) for the trademark note.

**Acceptance:** a build without private brand settings shows the Unformat brand; a build with a client's profile shows
only the client's brand; the guide's steps work on the test site; the copyright and trademark notes are in place.

**Related:** P84 (client identity), P50 (per-brand app builds), P63 (demo brand), P55 (tenant logo through the
private profile).

**Merged (27 November 2026): public #87 as `f02bf30`** (branch head `486c6d3`, brought up to date with main the
same evening; CI passed). **Merged, not deployed.** It reaches the ERP image (the default logo and favicons in the
build) and the renderer, so the promotion plan asks for a render check of every stack. Both sites supply their own
branding, so no visible change is expected. It goes out with the next ERP release; the mobile app's name and icons
are still a later step.

### P88 — Project camera sites connected to the NVR over the mesh

**App:** general · **Also touches:** mobile · **State:** open

**Why (owner, 26 November 2026):** every project has cameras (outdoor PTZ, at security and elsewhere) that must reach
the remote NVR (P46) over the mesh, so they can be recorded and watched in the app (P87). The test starts with the
Annke camera of the P46 trial.

**Design:**
- **Default:** cameras are wired back to the project's indoor switch; the P48 gateway box carries them to the NVR.
- **Only where a camera cannot be wired back:** an outdoor kit at the camera, powered from the camera's own PoE line:
  Raspberry Pi Zero 2 W with the Waveshare PoE Ethernet / USB HUB BOX (with case; 802.3af, 100 Mbit/s, enough for
  camera streams), a high-endurance microSD card, an outdoor 1-in-2-out PoE extender (IP66, 802.3at on both outputs)
  and an IP65/66 junction box in the shade (heat is the main risk). About ₹5,000–6,500 per camera (Indian listings,
  26 November 2026: Robocraze, Rees52, ThinkRobotics, IndiaMART; agent estimate).
- **PoE power budget:** PTZ cameras usually need 802.3at (about 25 W) or more with heaters or IR; the switch port must
  supply the camera, about 2–3 W for the Pi and the extender's loss; otherwise an 802.3bt port or a separate feed.
- The NVR site is on the mesh itself (P46).

**Not known yet (owner, 26 November 2026):** the number of cameras per project and how many can be wired back; counted
per project at each site survey, which then gives that project's parts list.

**Order:** the Annke test with P46; then one outdoor kit with one camera and the NVR; then per-project rollout.

**Acceptance:** a camera behind the gateway box and one behind an outdoor kit record on the NVR and play in the app;
the kit survives a hot day in its box (temperature logged).

**Related:** P46 (NVR), P48 (gateway box), P29 (Headscale), P87 (videos in the app), P72 (monitoring).

### P90 — Traefik security upgrade: pin Coolify's proxy to 3.7.20

**App:** general · **Also touches:** none · **State:** in progress

**Why (upstream watch, P62; owner "sort out traefik", 26 November 2026):** GHSA-3rh5-223h-cpwr (high, unauthenticated
memory exhaustion in the Compress middleware) plus two medium advisories affect Traefik 3.7.19, the public proxy in
front of every site; 3.7.20 fixes them. Coolify's moving `traefik:v3.7` tag made the running version depend on the last
pull.

**Done:** public PR #91 (`p90/traefik-3.7.20`, head `6ee9201`): pin file, `tools/coolify_proxy_image.py`, tests; CI
passed. Test VM pinned and restarted 26 November 14:09 IST: 3.7.20 running, networks kept, 7 hosts unchanged
(receipt `p90-test-traefik-3-7-20-6ee9201`); upstream watch profile set to 3.7.20.

**Production (26 November 14:22 IST, from the owner's Mac):** #91 merged (`45c2ec0`); production was on 3.7.19 (moving
tag); `--restart` from main `45c2ec0`: 3.7.20 running, network kept, 18 hosts unchanged on the server and from outside,
compose differs only in the image line (receipt `p90-production-traefik-3-7-20-45c2ec0`; rollback
`<rollback folder>`; production releases, 26 November).

**Remaining:** owner's browser check of the main sites; then move to the 3.8 line once it has a patch release (3.7
reached end of life 23 November).

### P89 — Register of our changes to upstream apps, and an upgrade checklist

**App:** general · **Also touches:** erp, portal, signin, drive, editor, mail, dms, raven, mobile · **State:** in progress

**Why (owner, 26 November 2026):** we customise many upstream apps (build-time patches, hook overrides, menu and
style overlays on their screens, proxy rules, objects created in admin screens, workarounds for their bugs). The
records are spread over the decision log, the retained record, handovers and the code, so nobody can see in one place
what must be re-applied or re-checked when an app is upgraded. Changes easily get lost, especially settings made by
hand that no code reproduces.

**What (owner go 26 November 2026):**
- Public `docs/upstream-customizations.md`: an upgrade checklist, then one entry per change grouped by upstream app:
  what and why, how it is applied, files, the version it was made against, the upgrade action (**re-apply**,
  **re-check** or **none**), how to test it, the upstream issue link and whether it is a workaround to retire.
- Private companion `docs/upstream-customizations-private.md` here: the parts that need host names, server paths,
  client identity or live object names (manual live settings, the client brand). It links to the public entries and
  does not repeat them.
- Rule in the public `AGENTS.md`: a pull request that changes or starts depending on upstream behaviour updates the
  register in the same pull request; an upgrade (a version change in `deployment/upstream-lock.json` or an image pin
  in `deployment/upstream-watch.json`) walks that app's entries and records the result in the pull request.
- Same rule for every project in the working agreements.
- First version built from the code, the decision log, the retained record and the private records; anything not
  confirmed from them is marked "to verify", not guessed.
- Not now (owner agreed with the recommendation): a CI check that warns when a pull request touches the patch or
  override files without the register; take it up once the register has settled.

**Acceptance:** every build-time patch, hook override, screen overlay and known manual live setting has an entry with
an upgrade action; the next upgrade pull request uses the checklist; the rule is in both instruction files.

**Related:** P62 (upstream watch: its `workaround` fields point to register entries), P59 (promotion plan and drift
check), P84 (no client identity in the public register).

**Upstream posts (26 November 2026, owner go; account rdavuluri44; now tracked in the public list, P35):**
- owncloud/ocis#3832 comment: https://github.com/owncloud/ocis/issues/3832#issuecomment-7186892628
- ONLYOFFICE/DocumentServer#3954: https://github.com/ONLYOFFICE/DocumentServer/issues/3954
- coollabsio/coolify#12667: https://github.com/coollabsio/coolify/issues/12667
- frappe/frappe#48437 comment (`?cmd=` on any path; not a Frappe vulnerability, hardening): https://github.com/frappe/frappe/pull/48437#issuecomment-7186893154
- shridarpatil/frappe_whatsapp#257 comment (already public with an open fix): https://github.com/shridarpatil/frappe_whatsapp/pull/257#issuecomment-7186893657
- goauthentik/authentik#16049 comment: https://github.com/goauthentik/authentik/issues/16049#issuecomment-7186894135
- goauthentik/authentik#14304 comment: https://github.com/goauthentik/authentik/issues/14304#issuecomment-7186894885
- goauthentik/authentik#28187 (authenticatorAttachment to policies): https://github.com/goauthentik/authentik/issues/28187
- goauthentik/authentik#28188 (per-user session limit): https://github.com/goauthentik/authentik/issues/28188
- **Private** frappe_docker advisory report GHSA-2qf7-29hw-ch4q (Origin overwrite disables Frappe's realtime Origin
  check; severity low; state triage): https://github.com/frappe/frappe_docker/security/advisories/GHSA-2qf7-29hw-ch4q
  (do not link from public files).

**Progress (26 November 2026):** first version written, 102 public entries and the private companion; rule added to
both instruction files. Public PR #86 (branch `p89/upstream-customizations`), private PR on the branch of the same name,
working-agreements PR on `upstream-customization-register`. Open questions found are listed at the end of the public
register and in the handover; none of them is changed by P89.

### P91 — Upgrade checks that cannot miss a changed upstream file; upstream watch gaps

**App:** general · **Also touches:** erp, editor, mail, signin, drive, dms · **State:** in progress

**Why (found 26 November 2026, P89):** some of our patches are applied in a way that an upgrade can silently
undo: six of the seven text replacements on frappe_docker's Containerfile and two replacements in the Insights
patch do nothing when the upstream text changes; the ONLYOFFICE patched start page is checked only against our stored
copy of the original, not against the file in a newly pinned image, so an image bump alone passes CI; the webmail
overlay is not tied to its base commit. The upstream watch has `workaround` notes only for Insights, Bulwark and
ONLYOFFICE, and does not watch the six monitoring images.

**What (owner go 26 November 2026):**
- Every Containerfile replacement and every Insights replacement must find its target or stop the build.
- ONLYOFFICE: a record ties the stored original start page to the image digest; CI fails when the digest changes
  without the record; a tool extracts the original from a new image during an upgrade.
- Webmail: the upstream checksum of every file we replace is recorded against the pinned commit; CI fails when the
  commit changes without the record; a tool refreshes it from a clone.
- Upstream watch: `workaround` notes for authentik, oCIS, Stalwart, Paperless, Coolify, Traefik and Tailscale
  pointing at register IDs; the monitoring images added.
- Register entries updated in the same pull request.

**Release (owner, 26 November 2026):** the generated build files are shown byte-identical before and after, instead
of a test-site rebuild; nothing that runs changes.

**Acceptance:** each check fails on a deliberately changed upstream text, digest or commit and passes on the pinned
one; build output byte-identical; watch tests pass.

**Related:** P89 (register: BUILD-1, INSIGHTS-1, OFFICE-1, WEBMAIL-1), P62 (upstream watch).

**Progress (26 November 2026):** built in public PR #88 (`p91/upgrade-checks`, `78e0142`), CI passed. Byte-identical
proof: generated Containerfile sha256 `8c97d70cdb34` before and after; patched Insights 3.50.3 sources identical; the
ONLYOFFICE original equals the start page extracted from the pinned image on the test VM (stopped container, removed);
the webmail base check passes on a clone of the pinned commit. The ONLYOFFICE version (P92's item) was corrected here.
Waiting for the owner's merge (after #86).

### P92 — Out-of-date Collabora material, ONLYOFFICE version, WhatsApp entry, hosting provider's name

**App:** general · **Also touches:** editor, drive · **State:** in progress

**3 December 2026 (owner): the planned WhatsApp wrapper is not going to be built** (P04 superseded by P178).

**Why (found 26 November 2026, P89):** Collabora was retired with P42, but the Drive and deployment READMEs still
tell readers to deploy it and the office ingress still guards Collabora admin paths; the ONLYOFFICE version is
written three ways; the decision log describes a WhatsApp wrapper that was never built; public `docs/retained.md`
names the hosting provider, which the P list rules treat as private.

**What (owner go 26 November 2026):** remove the Collabora instructions; guard ONLYOFFICE's own admin paths if
version 10 has any, otherwise remove the old rule (ingress change: through the test site); one verified ONLYOFFICE
version everywhere; a correction note in the decision log (the wrapper is planned under P04, not built); replace the
provider's name in `docs/retained.md` and add it to the automatic identity check. Git history left as it is (owner).

**Acceptance:** no Collabora deployment instructions remain; office admin paths refused on test; one version string;
the identity check fails on the provider's name.

**Related:** P89, P84 (identity check), P42 (editor change), P04 (WhatsApp).

**Progress (26 November 2026):** public PR #90 (`p92/stale-material`), CI passed. On the test VM (read-only): ONLYOFFICE 10
has no admin panel; `/info` and `/internal` return 403 through the test proxy (ONLYOFFICE's own localhost rule; no
real-IP trust), `/welcome/` returns 200. The provider's name is in `tools/client-identity-terms.private.txt` and its
fingerprint in the public `.client-identity-fingerprints`. Still to do: deploy the test ingress from the branch and run
the checks in the PR (needs a test-site slot, owner).

### P94 — Bring production stacks back in line with main

**App:** general · **Also touches:** editor, signin, portal, test-site · **State:** open

**Why (owner, 26 November 2026, splitting the stack releases off P59):** after today's drift check, four stacks are
behind main: merged changes were never released for them. The same check found dms, processing and private-dns on
revisions from the pre-publication repository; a read-only comparison showed them identical to main in substance, and
their recorded revision was re-linked to `33499fd` (receipt `p94-production-relink-dms-processing-dns-33499fd`; the
unrecorded dms render is incident `incident-dms-unrecorded-render-fdf4a43`).

**Per stack (each a normal release: promotion plan, test, rollback point, quiet moment, drift check clean after):**
- **editor:** behind main (5 files, e.g. `deployment/stacks/editor-onlyoffice.compose.json`); release together with
  P61's editor fixes (PR #34, #42) and safety tool.
- **identity:** behind main (8 files, e.g. `deployment/stacks/identity.compose.json`).
- **identity-support:** behind main (18 files, e.g. `deployment/stacks/inputs.json`).
- **website:** behind main (3 files); with the P85 brand defaults once #87 is merged (production supplies its own
  branding, so no visible change).

- **mail (found 26 November 2026, night):** behind main by 2 files plus the three rendering tools: P91's build-time
  webmail check (`tools/prepare_mail.py`, `integrations/mail/upstream.json`). It changes no running file: same
  webmail commit and customisations, and the check passes against the pinned commit. Main's
  `deployment/stacks/mail.compose.json` equals the released `bb546d7` (Stalwart 1.1.1). A render from `bb546d7`
  and from main with neutral sample values gave the same mail definition (only the per-render generated values and
  the output path differ) and the same mail policy file. **Owner's go for a re-link:** script
  `deployment/promotion/p94/relink-mail.sh <main sha>`. It reads the recorded commit, stops unless only those six
  files changed, saves the note, updates it guarded by the old value and reruns the drift check. **Done** (27 November
  2026, 01:07 IST, from the Mac session with production access, owner's go): note set from `bb546d7` to main `9f1116a`
  (main had moved on from `915228c` by P57 merges that touch no mail file); exactly the six expected files; nothing
  restarted. Drift check: **mail clean**. Receipt `p94-production-relink-mail-9f1116a`.

**First step for each:** run the promotion plan from the stack's recorded revision to main and list what users would
notice. **Order:** owner decides. **Acceptance:** the nightly drift check is clean for every stack.

**Rule (working agreements, 26 November 2026):** a merge is not a release; merged changes stay listed as "merged, not
deployed" until released.

**Progress (26 November 2026, afternoon):** website re-linked after a render comparison showed it identical (receipt
`p94-production-relink-website-33499fd`). Evaluation of the rest (file checksums against the running containers):
**identity** already runs main's authentik 2026.8.7 pin (the P83 image change left the Coolify note at `288993c`);
still pending from PR #72 are the email wording and the first-administrator tool. **identity-support:** the invitation
page differs from main (PR #72). **editor:** the editor page differs from main (P61, PR #33, #34, #42). The identity
stacks have no copy on the test site (it signs in through production's authentik), so their release is tested on a
throwaway authentik first, then applied to production at a quiet moment (authentik restart, install scripts).
Follow-up: release steps must update the Coolify "Source commit" note automatically (the P83 slip).
**Related:** P59 (tools, closed), P61, P85, P90.

### P96 — SOPs for every manual procedure, written alongside the build

**App:** general · **Also touches:** signin, mobile, erp, portal, drive, editor, mail, dms, raven, test-site · **State:** in progress

**Why (owner, 26 November 2026):** the systems we are designing rely on people doing checks that no code enforces
(for example removing a family member's fingerprint from a phone, or bulk onboarding a field team with one good
phone). These need written standard operating procedures, kept up to date as the design changes. The SOP work runs
in parallel with the build, not after it. The rule is also in the working agreements (all projects).

**What:**
- **Study first:** go through the decision log, the P list, the handovers and the runbooks, and list every step
  that needs a person to act or check.
- **One SOP per procedure:** purpose, who does it (by role: project manager, admin, HR, supervisor, owner), when,
  what they check, what they record and where, and what to do when it goes wrong.
- **Where:** the public repository holds the SOPs in `docs/sop/`, written for roles, not named people; the private
  repository holds the client-specific parts (names, contacts, sites).
- **Kept current:** every change that adds or alters a manual step updates its SOP in the same pull request.

**First SOPs already known:** project manager's identity check at onboarding; confirming the phone holds only the
person's own fingerprints and face, and removing family members'; re-onboarding after a lockout or erase; new, lost
or replacement phone; bulk onboarding of a field team with one good phone (P95); the consent agreement and its
withdrawal; leavers (remove the key, delete face data); exception group membership (Apple); the project manager
clearing offline queues and uncertain matches; attendance approval; the owner's emergency sign-in link; admin
approvals in authentik.

**Acceptance:** every manual step found in the study has an SOP or is listed as deliberately left out with a reason;
the owner reviews the first set.

**Related:** P82, P95, P24, P50.

**Progress (26 November 2026):** study done (decision log, P list, READMEs, runbooks, private records): 69
procedures in ten areas and 18 gaps, published as the inventory in public `docs/sop/README.md` (PR on branch
`p96/sop-first-set`), with the template and the first two SOPs (ERP Mobile onboarding; face enrolment and consent),
both drafts that apply when built. Next: the gaps that need owner decisions, then the in-use procedures.

**Second set (26 November 2026, night; public PR on `p96/sop-second-set`):** three SOPs for procedures in use
today (invite a user; approve field attendance; release a change to production) and two for the settled gaps (when
someone leaves, as a draft manual checklist until the automatic part of P82 is built; alerts and daily checks for
the admin). Seven inventory rows now link to an SOP. Open points for the owner are listed in the leaver SOP (personal
files, the leaver's mailbox, where the checklist lives) and in the invitation SOP (the identity check before a
recovery invitation). Still to write: the remaining in-use procedures (inventory rows without a link).

**Owner decisions of 26 November 2026, night (in the SOPs and the decision log):** recovery of a lost passkey only
after the project manager checked the phone in person and confirmed in their app (until built: confirmed to the
admin); leavers' personal files stay, and mailboxes are shared so nothing is redirected; rejected face captures
keep their photograph for 30 days. Still open: who may open a leaver's files and for how long; where the leaver
checklist and the admin's daily line are recorded.

**Owner decisions on the gaps (26 November 2026, late evening):**
- **Leavers:** the exit procedure in Frappe HR triggers removal of keys and purges all the person's data in the app
  (P82, P95); SOP A14 to write.
- **Where the biometric confirmation is kept, and the consent text and languages:** the agent prepares a proposal.
  Prepared 26 November: the confirmation is given in the app with the employee's fingerprint and the project
  manager's tick, stored by the sign-up service with the access request, kept while employed plus 3 years
  (onboarding SOP); the face attendance agreement draft 1 is in public `docs/sop/face-attendance-agreement.md`,
  for the lawyer. **Languages:** a proposal is in the private handover of 26 November (it names the region);
  translations by a qualified translator, each checked by translating back. Owner to confirm.
- **Monitoring:** the admin receives the alerts; the person with authentik admin rights also sees alerts and
  exceptions in a Desk widget (scope added to P53).

**Status:** in progress.

### P102 — Admin tools: single sign-on by default, the tailnet as the backup door

**App:** general · **Also touches:** signin, test-site · **State:** open

**Why (owner, 27 November 2026):** easy everyday access to the admin tools, and a way in when the sign-in service
(authentik) is down. This follows the working-agreements rule "What every project's system has" (3).

- **Two doors per tool:**
  - single sign-on for the admin group;
  - one local administrator account, reachable only over the tailnet, with its password in the owner's password
    manager.
- **Tools:**
  - Grafana (built-in SSO);
  - Coolify on production and on the test VM (its own sign-in options; otherwise an SSO gate in front);
  - TrueNAS (if it has no SSO for its screens: an SSO gate on one address, the direct tailnet address with its local
    admin as the backup);
  - Frigate (an SSO gate in front; the direct tailnet address as the backup).
  - The test VM's SSH keys stay as they are.
  - Check each tool's current SSO support before building.
- **Rules:**
  - admin tools are never published on the internet, even with SSO;
  - the tailnet's own login never depends on authentik (also when Headscale replaces hosted Tailscale, P29);
  - the backup door is tried at every quarterly recovery check (P41), with an SOP.
- **Order:** after the admin alerts (P72 with P53); one tool at a time, test first.


### P107 — User support: "Report a problem" in the apps, and an admin support desk

**App:** general · **Also touches:** erp, mobile, portal, signin · **State:** parked

**Status:** parked by the owner, 27 November 2026 ("we'll take this up later"). Nothing is built or decided beyond the
owner's decisions below. Do not start until the owner says.

**Why (owner, 27 November 2026):** support users without a remote-control tool. The owner first asked whether
RustDesk (a free server with single sign-on) would help, then chose help built into the apps. Admin work has grown
beyond a few Desk widgets: the admin needs one place to receive user problems, organise and track cases, keep a
record of finished ones, and reach server alerts and logs.

**Owner decisions (27 November 2026):**
- **No RustDesk.** No paid tool ("paying is not an option").
- **Not every user can be on the tailnet.** Field phones and some users stay off it.
- **Help built into the apps is the way forward**, on the phone app and on the web app (desktops).
- **An admin app is needed** for user complaints as well as server logs and alerts, "instead of just a few widgets
  over the Desk".

**What was found (research of 27 November 2026; re-check before taking this up):**
- **RustDesk** (rejected by the owner):
  - the free server (`hbbs`/`hbbr`, AGPL-3.0, version 1.1.16) only connects and relays devices: no user accounts, no
    web console, no single sign-on, no audit log, and no documented browser client;
  - single sign-on (OIDC) needs Server Pro "Basic", USD 23.88 a month billed yearly (10 staff, 100 devices);
  - the browser client needs a plan with (staff × 10) + devices of 400 or more ("Customized", about USD 48 a month,
    our own sum);
  - commercial use is allowed (AGPL-3.0; Pro is licensed for internal business use);
  - Android can be controlled (screen-capture and input permissions, granted again at every start); iPhones can only
    control;
  - 2026 security record: a batch of client CVEs in March (CVE-2026-30797 rated 9.3, some later lowered or
    withdrawn), CVE-2026-57850 (fixed in 1.4.9), CVE-2026-58056 (fix not confirmed), CVE-2026-131827 (Windows local
    privilege escalation, November, fixed);
  - its server ports (21115 to 21119) would have to be public for users off the tailnet.
- **Alternatives looked at** (not chosen):
  - MeshCentral: Apache-2.0, free, OIDC with authentik, browser-based for the helper. 1.3.1 (October 2026) was an
    urgent security update, released while servers were being actively attacked. Its server would have to be public
    for users off the tailnet. Android agent abilities not confirmed.
  - Apache Guacamole: Apache-2.0, browser-based RDP, VNC and SSH, OIDC (implicit flow). Suited to reaching servers,
    not to helping users; no phones; last release 1.6.0 on 22 June 2025.
- **Phones:** no remote-control app on workers' phones. Remote input on a phone that holds the ERP Mobile passkeys
  (P82) could approve things in the app, and the phones may be personal.

**What (proposal, to settle when taken up):**
1. **"Report a problem" in the native Android app (P50):**
   - a screenshot of the app's own screen (no special permission; other apps are never captured); the user sees it
     and can blur parts before sending;
   - diagnostics, shown to the user before sending:
     - app version, Android version, phone model, network type, offline or not;
     - the current screen;
     - the last request IDs and their results (P103);
     - the data-flow tracker state (P50 Phase 0);
     - saves waiting to upload;
     - a short app log with personal values removed;
   - never sent: passkeys, sign-in tokens, passwords, face images or location history;
   - sent with the user's own sign-in; queued when offline; a crash report offered at the next start.
2. **"Report a problem" in the ERP web app (desktops):**
   - in the Desk help menu: page, record, browser, user, recent browser errors, request IDs;
   - the server adds its own error log entries for that user and time;
   - screenshot: the browser's own "share this tab" prompt (recommended; accurate, no new library), with paste or
     attach as a fallback; a page-redrawing library is not recommended (inaccurate, a new dependency);
   - apps we did not write (Drive, the editor, webmail, DMS): no button inside them; the same form in ERP with a
     choice of app, and a support mail address that opens a case; their server logs come from Loki.
3. **The admin support desk: Frappe Helpdesk** (recommended over building our own):
   - free and open source (AGPL-3.0 on the repository page; licence file not yet read), no paid self-hosted edition,
     same framework as the ERP; a version-16 branch, v16.2.2 released 25 November 2026;
   - an agent screen, a portal where users follow and reply to their case, statuses, assignment rules, response and
     resolution targets, saved replies, a knowledge base, analytics;
   - advisories: GHSA-xf93-jjcj-44vm (moderate, fixed in 1.26.0, September 2026); a breaking change in 1.31.1 fixed
     agent-only fields set through the REST API; the install page still names the old `main` branch, so install the
     version-16 branch;
   - alternative on record: ERPNext's built-in Issue (statuses and response targets, a weaker agent screen, no user
     portal).
4. **Case flow:**
   - a report becomes a ticket, with the screenshot as a private attachment and the diagnostics stored with it;
   - the server adds its error log entries for the request IDs and a Grafana or Loki link filtered to that user,
     time and request;
   - assignment by app or type, with repeats grouped;
   - the admin replies inside the ticket, and the user is told in the app and by mail;
   - a bug is linked to a P item or a public issue with personal details removed;
   - resolved, then closed, and kept as the record; analytics show what keeps going wrong.
5. **One admin home: an "Operations" workspace in the ERP Desk for the admin role:**
   - user cases (Helpdesk);
   - system alerts (P72, public #134); critical alerts can also open a case;
   - links to Grafana, Loki, TrueNAS, Coolify and Frigate;
   - logs and metrics stay in Grafana and Loki, tailnet-only (P102), and are not copied into the public ERP;
   - later, an admin section in the native app for alerts and cases.

**Decisions for the owner when taken up:**
1. Case system: Frappe Helpdesk (recommended), ERPNext Issue, or our own.
2. Whether critical system alerts also open a case (recommended: yes).
3. The web screenshot method (recommended: "share this tab", with attach as a fallback).
4. How long screenshots and diagnostics are kept after a case closes (suggested: 90 days for attachments, case text
   kept).
5. Who handles cases: admin only, or also first-line helpers (HR for HR questions, supervisors for field problems).

**How it is tested (when built):**
- on the test site, report from a phone and from a desktop browser;
- check that the ticket holds the screenshot and diagnostics and that nothing listed as "never sent" appears;
- check that the server's evidence and the filtered log link are added;
- reply, resolve and close, and check what the user sees;
- check that a non-admin cannot see other people's cases.

**Depends on / with:**
- P103 (request IDs) first; P50 (native app);
- P72 and public #134 (alert inbox); P53's admin part (becomes the Operations workspace); P102 (admin tools
  tailnet-only).

**When taken up:**
- the adoption check for Frappe Helpdesk (licence file, maintenance, security history) in the decision log and the
  open-source list;
- a row in the working-agreements stack table (support desk);
- SOPs for handling a support case and for screenshot privacy (`docs/sop/`).

### P108 — Remove Raven from ERPNext; all messages through our own channels

**App:** erp · **Also touches:** raven, mail, mobile, portal, signin, general · **State:** open

**3 December 2026 (owner): WhatsApp is replaced by the Telegram bot as the outside channel** (P178). Where this item says WhatsApp,
read the bot; mail is the fallback, and for people who have not started the bot.

**30 November 2026, evening (session acts-d1, owner "pr#181"): #181 merged at `48c4330`; merged, not deployed.**
- Its settings commit `2774a1a` named the page Notification Settings, which is Frappe's own DocType: on the test
  site the migrate replaced Frappe's and broke clearing the cache. Rolled back and the database restored at once.
- Fixed in `1b2b2d3`: the page is **Notification Service Settings**. Retested on the test ERP (`e5f7e34`, the
  batch plus the fix): migrate passed, live checks 11 of 11 (receipt `p108-test-erp-settings-name-e5f7e34`).
- Waits for the batch: the owner's look at the test site, then production with `bench migrate`.

**30 November 2026 (session acts-78): public #181 (notice mail) ready for the owner.**
- Main was merged in (`f365f93`).
- On the test ERP build `9c1b0aa` (with migrate), the real hourly job, run by hand in a transaction that was rolled
  back, passed 7 of 7 with made-up notices.
- Not covered on test: the scheduler (off on test) and real mail (muted).

**Owner, 27 November 2026, evening: all at once and now.** Production is not in real use yet, so there are no live
chats to move. Raven's removal with the notification service (P108), Matrix chat (P73) and the light mail client
(P109) start now, in parallel. The agent had recommended deciding all together but building the app parts after
attendance and approvals, because the same app developer builds Phase 1 to 3; the owner chose parallel work and
accepts that risk.

**Why (owner, 27 November 2026):** the phone app holds the person's key, and sharing it with Raven's and a mail app's
own phone apps is not possible. The owner's plan: (1) no Raven and no mail in the phone app for now; (2) remove Raven
from ERPNext and send every message through our own channels: mail, WhatsApp (P04) and an SMS gateway; (3) later,
Matrix chat (P73) and a light mail client (P109) inside the app.

**What:**
1. **One notification service in our ERP add-on:** every message the system sends to a person (approvals, document
   changes, attendance, incidents, alerts) goes through one function that picks the channel by the person's
   preference and the message's urgency (in the app and phone alert, mail, WhatsApp, SMS), sends each event once,
   records what was sent and delivered, and follows the test-site safeguards (allow list, test marker). P72's alert
   inbox and P22's notifications use it rather than their own senders.
2. **Replace what Raven does today:** Raven document notifications (P22 step 1) become ERPNext notifications through
   the service; incident reports that were to go to Raven threads (decision of 22 November) go to Matrix rooms
   (owner, 27 November; see below).
3. **Remove Raven:** from the ERP image and app list, the portal's app frames, onboarding's app rules, the phone menu,
   the Raven proxy route, tests and documents. **Keep the phone sign-in check** (`portal/mobile.py`): it was written for
   Raven but now signs in every phone app, ours included; rename its settings (`cloud_raven_mobile_enabled`,
   `cloud_raven_mobile_client`) on test and production in the same release.
4. **Raven's data:** uninstalling Raven deletes every message, channel and attachment record for good. Count them on
   production first (read-only, with the owner's OK), then export to Drive as a read-only archive or let them go
   (owner decides). Keep the export until P73's retention rule is set.
5. **Test site first** (uninstall, all checks, the phone app still signs in), then production at a quiet moment with a
   backup.
6. **SMS gateway:** sending SMS to Indian numbers needs DLT registration (the company, a sender name and every message
   template) with a telecom operator, and costs per message. Choose a provider after the licence and adoption checks;
   use SMS only where WhatsApp and mail do not reach.
8. **How the service is built (owner, 28 November 2026: "take up as much work as you can", taken as agreement to
   the agent's three recommendations):** public #82 (`mobile_push`, the colleague's) is brought up to date with main,
   tested and merged first, and the service uses it as its phone channel; public #134 (admin alerts) keeps its own
   sender until both are merged, then switches to the service; what was sent is kept in a small table for 90 days
   (who, kind, reference, channel, sent or failed, time; no message text).
7. **For the phone app (owner, 27 November 2026, night; public #114):** every message carries its kind ("needs a
   decision" or "informs"); a "what waits for me" call (per kind: count, longest wait, nearest deadline); a
   content-free "remove this alert" signal when something is decided anywhere; a reminder for a waiting decision
   every 4 hours between 07:00 and 21:00 only, counted by the server; approvals themselves alert round the clock; a
   per-site summary.

**Settled (owner, 27 November 2026, evening):** no gap to manage and no history to export, because production is not
in real use (count Raven's messages on production before uninstalling all the same, read-only). **External messages:**
mail, forms (the Respond app and ERPNext web forms) and WhatsApp (P04); SMS only where those do not reach.

**Progress (27 November 2026):** part 1, the removal, is public PR #138, merged at `86d5cd9` (13:59 UTC; tested commit
`5cc6d1a`, later commits documents only). On the test ERP since 13:52 UTC on a new core image without Raven (receipt
`p108-test-erp-remove-raven-5cc6d1a`). **Merged, not deployed** to production: it needs a new core image there, the
uninstall with the old image first, the config keys and the proxy files, at a quiet moment (decision log, 27 November).
Not yet built: the notification service (part 2); the SMS gateway choice.

**Incident reports go to Matrix (owner, 27 November 2026, evening):** the person picks one or more rooms, as the
22 November design did with Raven threads; the photos (and later clips, P106) still go to the project's Drive
through ERPNext (P74) and the room message links to them. Reason: the long-term plan is not to use ERPNext for
everything; modules stay separate and replaceable. The agent had proposed ERPNext records; it noted that chat
does not track whether an incident is open or closed, so a small separate incident tracker can be added later
if that is needed.

**Closes when done (owner decides each):** P16 (Raven attachments); the Raven parts of P14; the "Raven Mobile" client
question in P64; P22's "Raven inside the company" channel.

**Changed by the owner (29 November 2026; P50, public draft #172): notices are read in the Inbox only, and only
approvals ring.** For the notification service (public draft #151), not built:
- information no longer goes to a person's Notices room in chat; it is a line under "for my information" in the
  Inbox. To be changed together with the Inbox's call (P121 step 2), so notices are never nowhere; the mail
  fallback is to be decided then. **Built (29 November 2026, evening): #151 `fbcdab8`**, together with the Inbox
  call (public draft #176, `29d44c0`, system32-7c) and #171 `8596e18` (no new per-person Notices room). An
  `inform` record is the notice: it keeps its sentence (`subject`) and gets `read_at` when the Inbox marks it
  read; nothing goes to chat, mail or a phone. **The mail fallback:** the agent read the decision ("in the Inbox
  and nowhere else") as no mail; the owner is told and may want a mail for people who do not open the Inbox (a
  small change). On the test ERP in `test/desk-top-bar` `23f641c` (deployed and migrated by system32-7c, receipt
  with its batch): the agent's rolled-back check, 9 of 10: record, shown to its person only, read by its person
  only, `read_at` set, leaves the Inbox; **failed:** the Inbox line shows the document's title, not the sentence,
  because `29d44c0` does not read `subject` (told to system32-7c, its fix). **Fixed in #176 `a5aafe3`; on
  `471d527` the same check passed 10 of 10** (fake-supervisor and fake-hr, rolled back, nothing left);
- the phone messages get their own kind for work (given to me, overdue: normal sound) and for notices (silent),
  beside the decision that rings. **Built on the owner's "ya, go" (29 November 2026): #151 `e47f15b`:** a third
  kind `work`; every phone message carries `needs` (`decide`, `work`, `inform`) and `sound` (`ring`, `normal`,
  `silent`); `about` gains `task`; the record's Kind field gains `work` (a migrate). Work stays open until its
  module closes it, has no 4-hour reminder and is not in "what waits for me". Offline tests and CI passed; not on
  the test site; nothing sends `work` yet;
- the chat rooms module no longer needs to make the Notices rooms; what happens to rooms already made on the test
  chat is to be decided when this is built. **#171 `8596e18`:** no new ones are made and nothing posts to them;
  the rooms already made are left as they are (owner to decide whether they are removed).

**Merged, not deployed (29 November 2026, owner's "go"):** public #151 at `6da424a` (16:05 UTC; tested head `aa5eb1d`, both checks passed). Waits for the evening batch: the test ERP already runs this content (`test/desk-top-bar`, last checked build `471d527`); production gets it in one release after the owner's look.

**Related:** P73 (Matrix), P04 (WhatsApp), P109 (mail in the app), P22, P72, P107, P50.


### P113 — The public repository takes the application's internal name

**App:** general · **Also touches:** erp, portal · **State:** in progress

**Status:** decided by the owner on 28 November 2026 ("rename repo to the internal app name"). The public
repository `ERPNext_Owncloud_Stalwart_Integrations` becomes `erpnext_drive_integrations`, the name the ERP installs
the application under, so one name is used everywhere. The internal name itself does not change (no migration).

**Scope, done together:** the GitHub rename (the old address keeps redirecting); the remote address and folder
name on both laptops; the checkouts on the test host and on production; the private workflow that records merged
public pull requests; links and names in the current documents and in the working agreements. Past handovers and
release records keep the old name. Links posted on other projects redirect.

**Follows in P111:** About shows this name with the version we carry, in place of the display title
`ERPNext_drive_integrations` and `0.1.0`.

### P124 — Our own copies of every upstream app we run

**App:** general · **Also touches:** test-site, erp, mail, drive, editor, dms, signin · **State:** in progress

**Decided (owner, 30 November 2026):** option C ("go with c"). And: "also keep monitoring the licensing. if the
upstream ever changes license in a way that effect us, we go with the last known suitable license and we part ways
with them." Both are also proposed as rules for every project (working-agreements PR #15).

**Built (30 November 2026, not merged):** public branch `p124/upstream-copies`: `tools/upstream_copies.py` (copies
from the watch's inventory: images by digest, sources at the pinned commit with licence files, frappe-bench, Node.js
and Yarn; every byte checked; standard library only), the licence guard in `tools/upstream_watch.py` with
`deployment/licence-policy.json` (a licence we do not accept is an urgent hold; a stronger copyleft goes to the owner;
a recorded hold fails the tests if the pin moves past it), the test VM service and timer examples, SOPs
`upstream-copies-restore.md` and `upstream-licence-change.md`, decision log. Private PR #117: the daily Actions run
that pushes the copies to `ghcr.io/<owner>/upstream-copies/...` with the run's own token. Live trial from the laptop
(7 components, 1 minute, no failures). Actions run: 43 copied and pushed, 0 failed; re-run 43 already kept. Test VM
trial from the branch: 43 copied, 0 failed, 6.49 GB; second run 43 already kept. Public PR #186 (checks pass on
`3d9dbdd`, merged with main after P95's second engine). The face models are copied too, file by file against
their sha256; after #185 both places picked up the new pins by themselves (47 components, 4 copied, 0 failed).

**Second place outside GitHub, done (30 November 2026):** the owner created bucket `upstream-copies` (versioning
on), the policy `upstream-copies-writer` and the key `upstream-copies-test-vm`, and stored the key on the test VM
with `upstream-copies-set-key`. `harden_storage.py verify`: write, versioned, delete only hides, version delete
and versioning change refused, old version survives: protected. First sync by the service (40 minutes): bucket
and store both 366 files, 6 757 510 040 bytes; three files downloaded back (16 bytes, 9.7 kB, 1.18 GB) match their
sha256. From now on the daily run syncs new copies.

**Was waiting on the owner (cannot be done by an agent):** the RustFS bucket and its key, because the RustFS admin key
is never put on a server or given to an agent (P40). Steps: in the RustFS console create bucket `upstream-copies`
with versioning on; create an access key for it with the policy from `harden_storage.py policy --bucket
upstream-copies`; then on the test VM run `sudo upstream-copies-set-key` (asks for the key, never shows it). The
endpoint file is already there. Then the agent runs `harden_storage.py verify` and the first sync.

**Merged and running (30 November 2026, owner's go):** public #186 (`b600943`), private #117 (`dcda2a2`), working
agreements #15 (`bfa661d`). On the test VM from main `3b806dd`: `upstream-copies.service` and `.timer` installed
(daily about 07:15 to 07:30 IST); first run 47 components, 0 copied, 47 already kept, 0 failed; the RustFS step
says the key is not set up. The trial checkout is removed. The Actions copy runs daily at 02:40 UTC from main.
**Fix found on test, PR #194 (merged `ad8281e`, on the test VM's watch checkout the same day):** a preview of the watch's licence check against the real repositories
showed one false urgent hold (Element Web: a sub-module's tag was taken as the newest release); with the fix, 37
components, 0 licence findings. First quarterly drill with P41.

**Not covered yet (next steps of this item):** our own built images (ERP, Mail; today kept only by the rule to save a
rollback image to a file), and the other packages the ERP and Mail builds download from PyPI and npm (only
frappe-bench, Node.js and Yarn are copied); the copy job's `status.json` into the alert inbox (with P72).

**Why (owner, 26 November 2026, recorded 29 November 2026):** we run many upstream projects (56 adopted in
`docs/open-source.json`) and carry our own changes to several of them (`docs/upstream-customizations.md`). Today
every rebuild downloads them from their publishers. If a project is deleted, archived, taken down, its account
suspended, its licence changed, a release tag moved or its image removed (Bitnami removed most of its free images
from Docker Hub in 2025), the running services keep working. But the next fresh server, disaster recovery, test
rebuild or re-application of our register changes fails. A plain GitHub "Fork" now and then is not enough: it is
manual, it sits on the same platform (a takedown or a problem with our account hits both), and it copies only the
source, not the images and release files we actually deploy.

**What (option C, recommended 26 November 2026):** an automatic copy of exactly what we pin, kept where we control
it.
1. For every adopted upstream, keep:
   - the source at the exact tag or commit we run, with its licence and notices;
   - the container image saved by its digest (on 29 November 2026 every image in our stack files was pinned by
     digest except ERP and Mail, which we build ourselves, so their build inputs and the built images are kept);
   - every release file we download during a build.
2. **Refresh at every upgrade, not on a calendar:** the upgrade pull request also stores the new version's copy,
   and the old copy is kept as long as it is a rollback point. A light weekly sync may keep the full history.
3. **Two places:** one private copy on GitHub, plus one outside GitHub (default: RustFS on TrueNAS, already used
   for backups), so a GitHub problem cannot take both.
4. **The upstream watch (P62) also reports** an upstream that is archived, deleted, moved or relicensed, and any of
   our pinned images that can no longer be downloaded.
5. **Prove the copies work:** at the quarterly recovery check (P41), build the test environment from our copies
   only, with the publishers' addresses blocked.

**Option D (later, owner decides per app):** the servers always download from our copies, and the publishers are
used only when we refresh a copy at an upgrade. It also covers a publisher being briefly down or rate-limiting us
during a deploy, and every deploy proves the copy works. The cost: the copy store becomes part of production (if it
is down, deploys fail), so it needs its own monitoring, backups and private-network access from production. A middle
step: the test site uses option D while production stays on option C.

**Size and cost (measured 30 November 2026):** the 20 digest-pinned images in our stack files are 4.2 GB to
download (linux/amd64; largest ONLYOFFICE 0.94 GB, Paperless 0.82 GB, Gotenberg 0.70 GB). With our own ERP and Mail
images, source and release files, and one previous version kept for rollback, about 15 to 25 GB (estimate, not
measured). Neither option keeps the copy on the production VPS: it must survive the loss of that server. For C,
private GitHub repositories cost nothing, GitHub's container registry is "currently free" (GitHub promises a month's
notice before charging; its listed package rate is USD 0.008 per GB per day, about 0.25 per GB a month), and RustFS
uses disk the TrueNAS already has. D adds a registry the servers download from: either GitHub's (production then
depends on GitHub at every deploy) or our own on TrueNAS over the private network (production deploys then depend
on the office link and the NAS being up), plus its monitoring and backups.

**Open decisions (owner):** C for all adopted upstreams now; whether and when D is used, for the test site or for
the most critical apps (ERP, sign-in, mail). The store for images (for example a registry, or image archives in
RustFS) goes through "Choosing a tool" before it is adopted.

**How it is tested:** delete-and-rebuild drill on the test site from our copies only (publishers blocked), with the
register's changes re-applied; the watch flags a test repository we archive on purpose; each copy's checksum matches
the pinned digest or tag.

**Depends on / with:** P62 (upstream watch), P41 (quarterly recovery check), P40 (backups), the register of our
changes to upstream apps, and `docs/open-source.json` as the list of what to copy.

### P130 — Every upstream finding gets a decision; the watch reads what the NAS really runs

**App:** general · **Also touches:** test-site · **State:** in progress

**Why (owner, 30 November 2026, with a screenshot of the NAS's apps):** "why aren't we tracking these updates? we've a
policy for this to track and evaluate all the updates". The NAS showed updates for RustFS and Tailscale. The watch
had listed RustFS 1.0.7 and seven advisories since 26 November under "Schedule", and nobody decided them; it was silent
on Tailscale because its profile said 1.104.7 while the NAS ran v1.104.2 (before the fixes of TS-2026-014 to 017).
Only "upgrade now" was raised at session start; 68 findings were open. TrueNAS itself and restic were not checked.

**What (owner's "go", 30 November 2026, on a to d):**
- a. The watch reads the NAS's own version, update state and apps over TrueNAS's API (read-only key, pinned
  certificate) instead of hand-typed versions; TrueNAS's offered updates become findings.
- b. Every finding that asks for action gets a written decision in the public `docs/upstream-findings.json` within
  `decide_within_days` (profile setting, 7 by default); overdue ones alert. Also proposed for every project (working
  agreements).
- c. Advisories with bare pre-release labels ("alpha.79") are read correctly.
- d. Evaluate now: RustFS, Tailscale, Frigate, TrueNAS (decisions recorded; upgrades in P131).

**Built:** public branch `p130/findings-decisions` (`fb9496c`), PR to follow; 45 unit tests. Live: from the test
VM, the client reached the NAS's websocket API over TLS with the certificate pinned (fingerprint recorded on the test
VM); a made-up key and a wrong pin are refused. Dry run of the branch against the real watch state: 62 open (the six
old RustFS advisories now read as not affected), 40 without a decision, 0 overdue; decisions shown beside their
findings.

**Open:**
- **The read-only TrueNAS key.** Creating the NAS user (Read-Only Administrator role, password login off) was refused
  by this session's permission check; the owner creates it, or allows the agent to: user `upstream-watch`, role
  Read-Only Administrator, then an API key for it, stored on the test VM as
  `<server path>` (root-only). Then the profile gets the `truenas` block.
- After merge: install the watch's unit from main (`ImportCredential`), add the profile block, run once.
- The 40 findings without a decision need one by 7 December 2026 (the week started on 30 November).
- restic's version is still not checked (it runs on the production and test hosts, not on the NAS).


### P131 — The NAS apps upgraded as one batch: RustFS 1.0.7, Tailscale v1.104.7; TrueNAS 27.0 when released

**App:** general · **Also touches:** test-site · **State:** open

**Why (P130's decisions of 30 November 2026):** RustFS 1.0.4 to 1.0.7 (stability fixes in the store that holds the
backups and the upstream copies; its old advisories do not affect 1.0.4); Tailscale on the NAS v1.104.2 to v1.104.7
(security fixes TS-2026-014 to 017, fixed in 1.104.4; not reachable as configured, since the app has no SSH or serve
switch on); the NAS runs TrueNAS 27.0.0-RC.1 (early-adopter train) while 27.0 is announced for early December.

**Plan (owner's go needed for the upgrade itself):** one quiet moment outside the nightly backup (01:35 UTC) and the
copy run (about 07:15 IST); ZFS snapshots of the apps' datasets first; RustFS then Tailscale through the TrueNAS app
update; checks after: the RustFS console, `harden_storage.py verify` on both buckets, a restic `check` from the test
VM, the upstream-copies sync, the NAS reachable over the tailnet. TrueNAS 27.0, when released: a separate step with a
boot environment as the way back, decided by the owner.

### P132 — The restore drill waits for the real database server, keeps its errors, retries once

**App:** general · **Also touches:** test-site · **State:** in progress (public #209 open)

**Why (owner's go, 30 November 2026):** the weekly drill failed on 29 November. The identity import lost its connection after 3 seconds. The backups are fine: the same dumps restore cleanly by hand. The cause is the official Postgres and MariaDB images' setup server, which answers the socket-only readiness probe and then stops.

**What:** readiness is probed over TCP on the container's loopback; a cut-off import is retried once in a fresh container; up to 20 masked error lines are kept; a failed import is recorded instead of a traceback.

**Tested:**
- unit tests: 17 pass on the test VM;
- a live readiness check with the drill's images: Postgres about 2 s, MariaDB about 10 s, ready only after setup;
- the full drill from the branch (30 November, 14:53 to 15:50 UTC): passed, with every database on the first attempt and no errors (identity 230, ERP 1,092, DMS 75 tables; 82,098 files).

**Next:**
- remove a stray test file from the branch;
- the owner merges;
- copy `restore_drill.py` from main to the test VM's installed copy and remove the test files there.

**Related:** P58, P124.

### P160 — A leaver's personal files: kept 90 days, then deleted; the checklist on the separation record

**App:** general · **Also touches:** drive, erp, mail · **State:** open

**Why (owner, 1 December 2026, "both as recommended"):** the leaver SOP had two open points: how long a leaver's personal files are kept, and where the checklist lives. Until it is built, the admin does both by hand from the SOP.

**What:**
- **Retention:** a leaver's personal files are kept 90 days after they leave, then deleted. The number is an admin setting (default 90, a range checked on save, changes logged).
  - Before deletion, the manager is reminded to move any work file they want kept into the team's space.
  - A legal hold (a flag on the employee's separation record) keeps everything until the hold is lifted.
- **After leaving, who may open what:** only the manager opens work files, only HR opens HR records, only the owner opens mail. Each access is recorded (who, when, what).
- **The checklist** sits on ERPNext's own Employee Separation record, from a separation template with these activities:
  - sign-in account deactivated (never deleted);
  - phone;
  - shared mailboxes and send-as rights;
  - face (removed automatically on Left);
  - files.

  Each activity is ticked with who and when.

**Tested by:** offline tests of the setting and the job; on the test site, a made-up leaver: the template, the reminder, the hold, and deletion on day N.

**Related:** P159 (face removed on Left), the leaver SOP and guide (`docs/sop/leaver-offboarding.md`, `docs/guides/leavers.md`); public #230.

### P161 — A check that fails when a decision is not written down

**App:** general · **State:** in progress

**Why (owner, 1 December 2026, "build the check"):** decisions reached the SOPs only when someone remembered. The owner: "i don't need to ask you repeatedly … make sure you're doing it for all of our work." The working-agreements rule "Every decision written down" (working-agreements #23) needs a control that does not rely on memory.

**What:** a repository check, run on every pull request (and on forks), that fails when:
- a decision-log entry has no "Where:" line naming the SOP or guide that carries it (or "no manual step: <reason>");
- a named SOP or guide file does not exist;
- an SOP or guide still holds an "Open:" point without a P item;
- a pull request changes a module's behaviour (code, doctypes, settings, hooks) without changing that module's guide or SOP and without a "no doc change: <reason>" line in its description.

Older entries are brought in by P162, so the check starts strict for new entries and is switched to all entries when P162 is done.

**Tested by:** offline tests of each rule; a deliberate failing pull request.

**Related:** P162; public #230; working-agreements #23.

### P162 — Every decision since day one reflected in its SOP

**App:** general · **Also touches:** every app · **State:** in progress

**Why (owner, 1 December 2026):** "not from today … you need to go back and do it for all the work we're doing for this entire project. We need to reflect all decisions in the SOP. Make it a P item if required and work on it. I'll not remind you on this."

**What:**
- Go through every decision since the project began: the public decision log, the private work items (open and closed), handovers, deliberations, and pull request and issue discussions.
- For each decision, the SOP that a person follows says it, and the workflow guide's rules part lists it with who decided, when and why. A replaced decision stays visible as replaced.
- Each decision-log entry gets its "Where:" line (P161).
- A decision with no manual step says so ("no manual step: <reason>").
- Decisions that were never written into a work item or the log get an entry.
- Conflicts between records go to the owner as one list.
- Done by area:
  - people and access;
  - the workspace apps;
  - operations;
  - field attendance and the phone app, after P159 settles on #218.

**Tested by:** P161's check passing on all entries; a person setting up from the SOPs alone without needing to ask.

**Related:** P161; public #230, #218; working-agreements #23.

### P166 — Diskless thin clients that boot from the branch network into a browser

**App:** general · **Also touches:** signin, portal · **State:** open (system chosen: Debian 13)

**Why (owner, 2 December 2026):** "the browser based erpnext along with mail, drive and chat we're using. does it work
on a light weight linux based thinstation without hard disk probably booting off a tftp server?" … "make it a P item
… compare all choices and lets decide on a light weight build". Office and branch desks need only a browser; a
machine with no disk holds no company data, cannot be infected for longer than one boot, and is replaced in minutes.

**What:**
- **Boot:** the firmware's network boot (or UEFI HTTP boot) → the branch router's boot answers and TFTP for iPXE only
  (P48) → iPXE fetches the signed system image over HTTP from the router's local copy → the whole system runs in
  memory. Each boot is a clean machine.
- **The system:** a minimal Linux built by a script in the public repository, pinned and tracked like every
  upstream; a kiosk compositor (`cage`) that opens one full-screen Chromium on the Desk; printing; nothing else to
  touch. Chromium, not Firefox: Firefox on Linux still cannot use a phone as the passkey (Mozilla bug 1543674 open).
- **Sign-in:** passkeys through our single sign-on as on any computer. The thin client keeps nothing, so the passkey
  is on a **USB security key (FIDO2) per person**, or on the person's phone over Bluetooth (works in Chrome on Linux,
  with mixed reports, to be measured on the trial hardware). The browser starts empty at every boot.
- **Updates:** a new image when Chromium or the system has a security fix; built, tried on the test thin client
  (TrueNAS), then pushed to the branch routers, which keep the previous image for rollback.
- **Hardware:** 8 GB memory (4 GB minimum); network boot or UEFI HTTP boot in the firmware; Bluetooth if phones are
  used for sign-in. When buying a fleet, prefer a model with coreboot or Dasharo, which can carry our own iPXE in
  the firmware and remove the TFTP step.
- **System chosen: Debian 13, minimal, our own build (owner, 2 December 2026: "debian as recommended"); Alpine stays the
  alternative on record. The comparison, with the checks of that day:**

  | Option | Licence | Maintained | Size in memory | Browser updates | Verdict |
  |:--|:--|:--|:--|:--|:--|
  | **Debian 13, minimal, our own build** (`mkosi` or `live-build`) | free software | Debian releases, security team; stable until 2028, then LTS | about 400 MB image | Chromium in Debian's security updates | **Recommended:** long support, Chromium security fixes from the security team, one well-known system |
  | **Alpine Linux, diskless mode, our own build** | free software | releases every 6 months; signed netboot | about 200 MB image | Chromium in the "community" repository: fixes only for about 6 months per release | **Alternative:** lightest, but a move to the next Alpine release twice a year, and Chromium on Alpine's C library carries extra patches |
  | LTSP | GPL | last release 23.02 (February 2023), packaged in Debian and Ubuntu 26.04 | a full desktop image over NFS | from the base system | Out: no release in the last 3 months; needs a Linux server at each branch for the root file system |
  | ThinStation | GPL | last tagged release 6.3.0 (kernel 6.6.56, late 2024), one maintainer | small | lags behind | Out: one maintainer, no recent release, old browser |
  | Porteus Kiosk | free to use; automatic updates and custom builds are paid services | one company | small | through the paid update service | Out: security updates behind a paid service (licence file not fully read) |

  Not checked yet: the image sizes above are estimates, to be measured on the trial build; memory use with the Desk,
  mail, Drive with a document in the editor, and chat open together; Bluetooth phone sign-in on the trial hardware.

**The trial (owner, 2 December 2026, "all is go"):**
- **Boot at the office:** "freeswitch tftp will serve debian thin os also": the phone system's server (P167, a VM on
  TrueNAS on the office network) serves the iPXE file from the same TFTP folder as the phones' firmware; a
  proxy-DHCP service there answers only the PCs' boot request, so the ISP's router stays untouched; the image comes
  over HTTP from the same server. Branches keep the router's boot server (P48).
- **The trial machine:** an x86 PC about 10 years old, 64-bit, 4 GB memory (the minimum: measured on the trial),
  legacy network boot (iPXE `undionly.kpxe`) or UEFI.
- **Kiosk only:** "it should run browser in kiosk mode, nothing else".
- **Passkey by QR:** Chromium's own phone sign-in (QR code, then Bluetooth nearness); the machine needs a Bluetooth
  adapter (a USB dongle on an old PC). A USB security key stays the fallback.
- **Printing:** CUPS with the office's two printers, an HP Laser MFP 136w and an HP LaserJet Pro M126nw, set up by
  fixed address (a DHCP reservation each), not by discovery, since a sleeping printer may not answer it. Driverless
  IPP first; HP's own drivers only if needed, after a licence check. The addresses come from the private deployment
  profile, never the public repository.

**Tested by:** one trial thin client booting from the test copy on TrueNAS, then from the trial branch router (P48):
boot time, memory with every app open, sign-in by USB key and by phone, printing, a reboot leaving nothing behind, a
rollback to the previous image.

**Depends on:** P48 (the branch router and its boot server).

**Related:** P48, P82 (computer sign-in), P29 (Headscale).
