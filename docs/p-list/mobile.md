# Mobile: P items

> **Generated file: do not edit by hand.** Published from the maintainers' private list on 2 December 2026
> with every line kept; only identifying names, addresses, paths and links to private records are
> replaced by placeholders (see the [P list index](../p-list.md) for the rules).

# Mobile: P items

The native mobile app, push notifications, offline behaviour and phone clients.

Part of the P list: back to the [index and priority order](../p-list.md). Items are numbered across the whole project; a new item goes into the list of the app it belongs to (or `general`), and `python3 tools/p_index.py` refreshes the index.

### P14 — Retained mobile/browser push acceptance

**App:** mobile · **Also touches:** erp, raven · **State:** open

**Status:** approved-session OAuth/PKCE binding, refresh/revocation and push modules are retained; current-stack native Raven and fresh-device acceptance remain incomplete. Earlier ERP/HR notification receipt is recorded at its earlier deployment checkpoint, not re-certified on the current portal.

Verify the new portal's per-device opt-in controls, ERP/HR notification receipt and tapping, and Raven background delivery from another user on actual devices. (Owner, 27 November 2026: the Raven parts fall away with P108.) Native relay credentials and registrations stay private. Mocked tests and a provider HTTP success do not prove device delivery. No notification test or business approval message was sent during consolidation.

Recheck native Raven login/chat/refresh and revoked-token refusal, and coordinate realtime recovery with P01. Preserve exact validated callbacks and existing workers/drafts. See [push and Raven scope](../roadmap.md#1-push-and-session-bound-native-raven).

### P50 — Native mobile app for phones and tablets (modules `mobile-app` and `mobile-native`)

**Name (owner, 28 November 2026): the app is "UNformat ERP"**, app ID `in.unformat.erp` (also for test builds); it
was "ERP Mobile" until then, and older notes below keep that name. Public PR #149; the native app's own texts change
in #114.

**App:** mobile · **Also touches:** none · **State:** open

**Release scope added (owner, 4 December 2026):** besides what the developer's first release already holds, the
first release now also carries steps 1 to 4 of the plan of 4 December: phone approvals from the computer and the kill
switch (P183), reverse SMS number check (P184), files in Drive with our link page (P181, P182), chat files and **Drive
under More** (P73, P74, P86, P106), then mail and ERP attachments as links (P17, P20). The vendor page (P185), letters
(P21) and the combined view by contact (P186) follow in the next release.

**Owner, 29 November 2026, last word of the day (recorded by acts-21, public branch p50/app-five-places
fc7d7c7): five places at the bottom: Cockpit, Tasks, Inbox, Chat, More; the app opens on Cockpit.** Cockpit holds
dashboards and analytics, Tasks the `team_tasks` work, Inbox approvals and the rest; Work, Mail and everything else
go under More; Cameras stays under More. Notices are in the Inbox only; the per-person Notices room in chat is
dropped (the head office's "Notices-Announcements" room is a separate room the owner asked for and stays). This
replaces "Inbox, Cockpit, Chat, More" (#114 issuecomment-7251619706) and the morning's "Inbox, Chat, Mail,
Others". Told on public #114 (issuecomment-7252756457). **No incidents button:** an incident is an ordinary chat message in the department's room (P73).
The developer was told on public #114 (issuecomment-7251079600) and asked to start the chat integration now.


**Status:** opened 19 November 2026. The Expo app (module `mobile-app`) is the app in use on test. The native
Android rebuild (module `mobile-native`, Kotlin with Jetpack Compose) is under way: Phase 0 (foundation, no
sign-in, no server calls) in the colleague's draft PR #114, review fixes added 27 November 2026.
**Test-site request (27 November 2026):** the developer asked for the five-phone test preparation (PR #114,
issuecomment-7214300268). The owner said "go for rest of all"; the answers were posted (issuecomment-7214761500): Part D
decided (P95, PR #131); A5 and B4 answered from the code; B1 not needed (two bootstrap calls exist); B2 and B3 opened as
P103 and P104; the test-site preparation as P105 (blocked on the testers' mail addresses and the test build's signing
fingerprint).
Own app (not the colleague's P38 app), native on Android and iOS, one codebase
for phones and tablets, in this repository as a self-contained module. No
Supabase: ERPNext is the data backend, authentik the sign-in (native-client
login already exists).

**Decided so far (owner):**
- Users: office staff, field workers, management; menus from each person's
  ERPNext roles and project access, enforced by the server (the app never
  decides permissions).
- Data capture happens mainly on the app; the experience must be intuitive,
  fast and engaging. Same work possible on phone and tablet (parity); no
  special desktop-handoff feature.
- Version 1 scope: attendance and checkout, site reports and photos, vendor
  onboarding and KYC capture, approvals and requests; Drive, Mail and DMS
  access; chat and alerts.
- Screens: hybrid. Hand-designed screens for the top daily tasks per module,
  automatic forms generated from ERPNext's definitions for everything else.
- Offline: capture works without a signal and syncs later, with a visible
  "waiting to send" state. This replaces the web-app (PWA) offline work: P23
  closed as superseded (owner, 26 November 2026).
- Layout: four bottom tabs on the phone (Work = the person's own module,
  opening with a Today dashboard; Chat; Mail; Drive); floating "+" for quick
  capture; module switcher only for the few multi-module users; project
  selector limited to assigned projects. Tablet: permanent side rail with the
  same four areas and list/detail panes. Separate layout per ERP module.
- Pilot module: HR attendance and checkout (sets the shared look and
  components).
- Distribution: Android signed APK hosted by us; iOS needs an Apple Developer
  account (TestFlight or Ad Hoc); no store listing.
- Framework (owner, 27 November 2026, confirming the agreement with the
  colleague on 26 November; replaces the earlier Expo recommendation): the
  Android app is rebuilt natively in Kotlin with Jetpack Compose (module
  `mobile-native`), because the P82 trial showed the sign-in key, the
  fingerprint lock and the computer sign-in need native code anyway. The Expo
  app stays in use until the native one does everything it does and passes
  the same checks. The rules live in a plain Kotlin module so an iPhone app,
  which follows after Android, can share them.

**Still to decide:** look and feel (logo, colours, languages, light/dark),
sign-in and security details (biometrics, session length, lost-device wipe),
notifications, the module list and each module's layout, delivery and update
method, build order after the pilot.

**Update (21 November 2026): native sign-in on the test site.** PR #15 (module `mobile-app`, from the
colleague's fork) was reviewed and deployed to the test site: the test gateway has production's native app
routes, the app's OAuth client is created on test from the private profile ("ERP Mobile", public PKCE client),
native sign-in is on for that client only. The colleague tests on a real phone. **Open (owner decision):** the first
sign-in via the relayed test host returns to the front page because the production proxy's private entry point
drops `X-Forwarded-Uri`; fix = trust forwarded headers on that entry point for the bridge sources only (a production
proxy setting). His own SSH access (forced-command deploy key plus a tailnet share) follows P54. **Later the same day:** the app's 500 after sign-in was a server
bug (`portal/mobile.py` imported a non-existent `before_request`); fixed in PR #15 (`4d28354`), installed on test,
app requests now succeed. The same line is latent on production: promote it with PR #15 (ERP release). **Naming (owner, 21 November 2026):** one universal app name with no company name, **"ERP Mobile"**,
for the app title, its sign-in record and its link scheme (`erpmobile`); on test the client id is `erpmobiletest1`.

**Branding per server (owner, 25 November 2026; replaces the single universal name above):**
one build per brand, same code, built automatically from a small brand file (name, icon,
colours, server address). The home-screen name and icon come from the build, because phones
cannot reliably rename an app or swap its icon while it runs; inside the app the logo and
colours also come from the server it connects to. For now there is one brand, **unformat**
with the **UN** icon, for the test site, demo sites and production. The first client
(<tenant company>; production holds its assets) gets its own build from the same
script when it goes live. Demo sites use the unformat build. Record the change in the decision
log with the first pull request.

**Passkeys in the app (owner, 25 November 2026):** ERP Mobile becomes the phone's passkey
provider and holds each person's sign-in key; Android first. Scope, decisions and the decision
path are in **P82** (sign-in list).

**Update (27 November 2026): native rebuild, Phase 0 review.** Draft PR #114 (colleague's fork, branch
`native/phase-0`) reviewed; the owner confirmed the native rebuild (above) and gave the go to fix the review
points on the colleague's branch: CI now runs the app's own checks (`gradle checkAll`, P100) with Gradle 9.9.2
(older Gradle has one critical and seven high advisories), the checksum list gained the Linux and Mac copies of
the Android build tool, and the calling layer treats a redirect as signed out, shows only readable server
sentences and no longer crashes on sign-out during a save. Still open in Phase 0 (the colleague's list): picture
comparison, texts in one file, a real tablet, vibration, icon and start screen, detekt, crash reports. Not for
merging yet; nothing to deploy (no server stack).

**Incident reports go to Matrix (owner, 27 November 2026, evening):** the person picks one or more rooms, as the
22 November design did with Raven threads; the photos (and later clips, P106) still go to the project's Drive
through ERPNext (P74) and the room message links to them. Reason: the long-term plan is not to use ERPNext for
everything; modules stay separate and replaceable. The agent had proposed ERPNext records; it noted that chat
does not track whether an incident is open or closed, so a small separate incident tracker can be added later
if that is needed.

**Today, Inbox and alerts: the developer's plan and the owner's answers (27 November 2026, night; public #114,
issuecomment-7220894102):**
- **Every approval rings, round the clock** (owner; the agent had recommended 07:00 to 21:00 only).
- **Reminders every 4 hours, only between 07:00 and 21:00** (owner); the server applies the hours.
- Agreed as proposed: no decision without a connection; no amounts on Today; every thing has one home (Today,
  Inbox, Notices, Chat, Mail); alerts carry no content; the numbers on the places come from the server.
- **Server side owes the app (P108 part 2 unless noted):** one "what waits for me" call for everything ERPNext
  knows (count, longest wait, nearest deadline per kind); a content-free "remove this alert" signal; the reminder;
  a per-site summary for people who look after sites. Chat and mail unread are asked from their own servers, not
  through ERPNext.
- **Open for the owner, later:** who decides while someone is on leave.

**Site reminder (owner, 28 November 2026: agreed):** when a person with own check-in enters or leaves their site's
area, the phone reminds them to check in or out.
- The app gives the site's place and radius (already in `custom_hr.api.bootstrap`, `check_in_sites`) to Android's
  own area watching; the phone raises its own reminder; **no position leaves the phone** and the server is not
  involved.
- **A reminder only, never an automatic check-in:** check-in keeps the fingerprint.
- Needs the "location all the time" permission (some will refuse; the Play Store asks for a justification); best
  effort only (delays, phone makers that stop background apps); the consent text must say that the app notices the
  site area in the background.
- App work for the colleague, with the attendance phase. Server side: nothing new.

**The bottom bar now (owner with the developer, 29 November 2026; replaces every bar named below and the four places
of the same morning): Cockpit, Tasks, Inbox, Chat, More; the app opens on Cockpit.**
- Owner: "one inbox (home or desk) on desktop will now become 3 tabs in mobile app: cockpit = dashboards &
  analytics; tasks = tasks (no change here); inbox = approvals, etc. (as already built in native app); chat will be
  4th; more will be 5th and it will have work, mail, all others"; then "1st tab cockpit will open".
- **Agreed by the owner's "go" on the agent's proposals** (several first proposed by the developer on public #114,
  issuecomment-7252371893): check-in on Cockpit's first card and a long-press shortcut; Cockpit shows "my numbers"
  to everyone, the site's day to supervisors, the dashboards to managers; a task appears in Tasks only, with a
  count on the tab, and Mine | Team is in Tasks; notices and alerts in the Inbox only, **the Notices room is
  dropped**; the mail card stays in the Inbox and More shows unread mail; only approvals ring; "Make a task" on a
  chat message for managers; one line that company chat is not private, also in the consent texts; More in three
  groups; a short Inbox for managers.
- **The agent's own reading, not the owner's words:** the phone shows the word "Tasks" as a tab name (the morning's
  rule "shown nowhere" now holds for the Desk only); Mine | Team leaves the phone's Inbox.
- **Recorded:** public draft #172 (`p50/app-five-places`, `fc7d7c7`, on top of #169). **Told:** the developer on
  public #114 (issuecomment-7252756457); session system32-7c, which holds P121.
- **Server work this needs, none built:** see P108 (kinds for work and notices in the phone messages; notices
  leave the Notices room) and P121 (notices in the Inbox's call; the chat message as a task's source).
- **Open:** the developer's 13 questions to the owner in issuecomment-7252371893, section 5; the consent texts get
  the chat line when they are written (they go to the lawyer with the face agreement).

**The developer's screen plan and the owner's answers (27 November 2026; public #114, issuecomment-7219041831 and
issuecomment-7219386949):**
- **Bottom bar: Today, Inbox, Chat, Mail, More** (owner; replaces Today, Inbox, My HR, Menu of 22 November; "Inbox"
  stays the approvals place, not renamed "To do").
- **Chat kept on the phone for 7 days** (the developer proposed 14), locked with the fingerprint key.
- **"Save to phone" for mail attachments is a setting, off by default** (the developer proposed it for everyone): a
  saved file leaves the app's locked store.
- Agreed as proposed: the "Outside" pill on mail from outside, remote pictures only after a tap, links show their
  address first; alerts say only "New message" or "New mail"; separate badges for Inbox, Chat and Mail.
- **Server side owes the app:** rooms made by the server per site and team (P73); a read-only "Notices" room, and
  every message marked "inform" or "needs a decision" by the notification service (P108); a yes/no "has a mailbox"
  in the bootstrap answer (P109); client IDs, return paths and addresses for three token issuers (ERPNext, the
  sign-in service for mail, Matrix's authentication service for chat); the design of mail alerts.
- The developer posted the test build's signing fingerprint on #114 (issuecomment-7216179275), for P105.

**Chat and mail in the app now (owner, 27 November 2026, evening; replaces "for now" below):** Matrix chat (P73) and
the light mail client (P109) are built now, in parallel with Phase 1. **Sign-in design for Phase 1 part 4:** one
passkey sign-in in the browser gives the app every token it needs: ERPNext's now, and later the sign-in service's
tokens for mail and for Matrix (through the same browser session, so no second passkey). Build the safe and the
connection layer to hold several tokens from the start.

**No chat and no mail in the app for now (owner, 27 November 2026, afternoon; replaced above):** the key the app holds cannot be shared with
Raven's or a mail app's own phone apps, and Raven is being removed (P108). Later the app gets Matrix chat (P73) and a
light mail client (P109). This replaces "Chat, Mail and Drive stay separate apps" of 22 November for chat and mail.

**Phase 1 plan and owner decisions (27 November 2026; the colleague's plan of five parts: the lock, the safe, the
connection, sign-in, home):**
- Parts 4 (sign-in: browser, passkey, tokens straight into the encrypted store) and 5 (home: name, roles, sign out):
  agreed. Part 4 waits for P105's sign-in client on the test site.
- **Fingerprint again after 3 minutes away** (another app opened or the screen off).
- **Without a connection the app still opens for 12 hours** (one site shift, 07:00 to 19:00 or 19:00 to 07:00), then
  it needs a connection. The owner first said 5 hours; the agent pointed out that a supervisor without signal could
  not mark the afternoon's attendance, and the owner accepted 12 hours. A switched-off person is refused at the
  next connection; the 3-minute fingerprint lock covers a lost phone meanwhile.
- **Photos offline:** see P74 (cache decision of 27 November).

**Phase 0 merged, not deployed (owner, 29 November 2026: "clear pr#114"):** public #114 at `23df463` (16:23 UTC; head `3d9bbd7`, the developer's fork; checks `check` and `native-app` passed; main's checks passed on the merge). Checked by the agent first: no conflicts with main; repository, open-source and mobile-native tests on the merged tree; client identity clean; no secrets (keys and app ID from Gradle properties). **Advisories (OSV, 29 November 2026, all 587 components of the checksum list):** none open in the declared libraries; open ones, several high, only in build and test tools (netty, Bouncy Castle, jose4j, jdom2, httpclient, commons-lang3, Guava -jre, kotlin-gradle-plugin 2.2.10 moderate; play-services-basement 17.0.0 only as a .pom) — inferred from the build files, not from a report of the built app; the developer is asked to confirm with the release runtime classpath before the first release build (#114, issuecomment-7258940425). The app reaches phones only by a build the developer distributes. Phase 1 goes in a new pull request.

**Distribution and keys per platform (decided 30 November 2026)** (owner, 30 November 2026: "for android we will continue with apk install route and key will be installed within the app"; "for iOS we decided to let apple keychain to handle the keys for now"; "we're putting all apple users in a group today"; "can we let him generate multiple keys on iphone and ipad if he doesn't like to use the phone and scan for a quick look on the ipad?"; "go"): Android stays a signed APK we host, with
the sign-in key inside the app (P82). On Apple devices, Apple Passwords holds the keys for now: every Apple user is in
P82's Apple exception group until the Apple app exists. The Apple app, when built, creates one key per device (iPhone
and iPad each their own, this-device-only, admin-approved), so an iPad can sign in by itself; details and the move out
of the group in P82. Tablets (Android and iPad): enrolled on request only, with a key of their own that signs in
that tablet and nothing else (owner, 30 November 2026; P82); the phone-and-computer policy stays two devices.

### P64 — Native app sign-in on production: latent auth-hook crash and a stale client list

**App:** mobile · **Also touches:** signin, erp · **State:** in progress

**Status:** open, found 21 November 2026 while connecting the mobile app (PR #15) to the test site.
- **Flaw:** `portal/mobile.py` (the `auth_hooks` entry) imported `before_request` from `portal/combined.py`, a
  function that never existed in this repository (a leftover of the retired pre-repository Suite role guard). Every
  Bearer request from an approved native client failed with ImportError (HTTP 500) before reaching the app's API.
  The existing test replaced `combined` with a fake module that still had the function, so it could not catch this.
- **Fixed on test:** colleague's commit `4d28354` (PR #15) removes the call and makes the test import the real module;
  installed on the test site 21 November 10:19 UTC; app requests succeed since (check_access and the app's bootstrap 200).
- **Production:** the same line is live, native sign-in is on (`cloud_raven_mobile_enabled`), but the native client
  list (`cloud_native_mobile_clients` and the legacy `unformat_native_mobile_clients`) names `psvrvmandb`, the
  colleague's old client that was deleted from production on 20 November (P38). So nothing can trigger it today, and
  the setting is stale. Only "Raven Mobile" exists as an OAuth client on production, and it is not in the native list.
- **To do (normal order):** merge PR #15, ERP release with a rollback point; when the app goes to production (P50),
  create its client and set the native list to it (drop the stale id and the legacy key); browser and phone check after
  promotion. Decide whether Raven Mobile should be a native client.

**Progress (21 November 2026):** the fix is **live on production** (ERP `4a5151f`, merged via PR #15 and #18): a Bearer request
no longer raises the ImportError. **Remaining:** the stale native client list on production (`psvrvmandb`) is corrected
when the app goes to production (P50), and whether Raven Mobile should be a native client is decided then.

### P74 — Document and photo store in the mobile app (Drive / oCIS)

**App:** mobile · **Also touches:** drive, erp, signin · **State:** in progress

**Owner, 4 December 2026:** photos and videos shared in chat are stored **only in Drive**, chat keeps a preview and
the link (P181). This replaces the 29 November line "photos sent in chat are kept by the chat server". No separate
photo section; Immich not adopted for now. **Drive is in the app's first release, under More:** own files and own
spaces: browse, search, open (images, PDF, office files view-only, videos), upload, share into chat; `drive` is on by
default in the app's `modules` setting. Delete, rename and direct sharing of personal files come later.

**Owner, 29 November 2026: no incidents button.** Incidents are posted as chat messages in the department's room
(P73), so the app's incident screen and its "pick one or more rooms" step are dropped. Photos sent in chat are kept
by the chat server, not Drive; the chat server's upload size, keeping and backups cover them. To revisit: whether
incident photos still go to Drive at all.


**Status:** proposed in public issue #53 (owner decisions 23 November 2026), design revised by the owner on
24 November 2026. Server part public PR #65, app part PR #66 (builds on #64).
- **Owner decisions (23 and 24 November 2026):** no Drive app on phones; no separate photo server (Immich and
  PhotoPrism compared and set aside); site photos go straight to the project's Drive space, tagged (project, site,
  type, time, GPS, who, "From gallery", "Captured offline"); nobody deletes a work photo; phone storage only for the
  encrypted offline queue (at most 1 day); receipts, bills and scans stay with the DMS; phone scanning to Paperless
  later. **Everything through ERPNext with one sign-in:** the phone talks only to ERPNext, which checks site
  membership (the attendance rule); a dedicated Drive account (`erp-photo-service`, Space Admin) owned by the server
  writes and reads one project space per ERPNext Project; no member sync, no TUS.
- **Review fixes (24 November 2026, on #65):** full photo id in the Drive path (no upload can replace a photo);
  project browsing limited to the person's own site folders; Drive thumbnail sizes gain `256x256` (owner chose
  option A; oCIS served 1080 px for the 256 px preview).
- **Test site (24 November 2026):** #65 head `db3969c` deployed; 30 of 31 live API checks passed, the failed one
  (preview size) fixed by the Drive setting. Receipts `p74-test-*`.
- **Merged 24 November 2026:** #65 at `059f8bf` (tree identical to tested `db3969c`). Production held: it needs the
  main ERP release with PR #40 and #51 (owner decision).
- **Production 25 November 2026:** Drive preview size, ERP main `059f8bf` (with #40 and #51), the
  `erp-photo-service` account and `drive_store` config are live (release log, receipts `p74-production-*`). No
  production test photo (owner).
- **26 November 2026:** owner browser checks on production working; first nightly renewal run without failure.
  Phone test started on the test site (owner: colleague's Android development build of #66 head `f195a2d`, which
  contains #64 head `5c7c3b5`; the owner's test administrator; site Mobile Attendance QA, project PROJ-0002, no
  new test data: the account is a System Manager, so it counts as a member of every enabled site).
- **Phone test, first part (25 November, found 26 November):** two camera photos from the app on test passed the
  server checks (folder, tags, no EXIF, 256 px preview, no duplicate). Gallery, offline, list, project files and
  sign-out still to test.
- **Open:** the rest of the phone test with #64 and #66 (checklist on #66); backups and disk growth with P72 (about 1 MB per photo
  before compression; the app sends about 200 KB); privacy (photos show workers and the public: project access only,
  no public links); the daily token renewal needs the scheduler (test has none).
- **Viewing photos without a connection (owner, 27 November 2026; amends "phone storage only for the encrypted offline
  queue" of 24 November):** the app also keeps previews and the photos the person has opened, of their own sites
  only, inside the app's encrypted store; at most **200 MB** and **7 days**; wiped at sign-out, when the key is lost,
  and for a site the person no longer belongs to. The send queue stays as before (at most 1 day).
- **Short videos for incidents:** P106.

### P86 — Personal business files in the app, with a quota per user

**App:** mobile · **Also touches:** drive, erp, signin · **State:** open

**Owner, 4 December 2026:** moved into the first release as part of Drive under More (P74). Default personal quota
5 GB, an admin setting for everyone and per person (agent proposal, owner "go").

**Why (owner, 26 November 2026):** besides the project files of P74, each person needs a place for their own work
files: business documents they are not ready to share in a project folder yet. Every person has a storage quota
and cannot use more than it.

**What:**
- **Personal files in the app:** browse, open, upload from the camera or the phone's files, rename, delete, and
  **move or copy a file into a project folder** when the person is ready to share it (the step this feature is for).
  Viewing PDFs and office files on the phone is part of this item (P74 shows "opens in Drive on a computer" for
  everything except images).
- **Same files on the computer:** they are the person's personal space in Drive (oCIS gives every user one), so
  they also appear in Drive on the web.
- **Quota per user:** a default for everyone and a different amount per person where needed, set by an
  administrator; the app shows used and free space and refuses an upload over the quota with a clear message
  (also for uploads waiting in the offline queue). Where the quota is managed (in ERPNext, synced to Drive, or in
  Drive only) is decided at design.
- **Privacy:** only the person sees their personal files. The server's photo account of P74 (`erp-photo-service`)
  must not get access; the app reaches the personal space with the person's own sign-in. Whether the phone talks
  to Drive directly or through ERPNext (the P74 rule) is decided at design.

**To check at design (26 November 2026, from public sources, not yet verified on our version):** oCIS sets a default
quota for new spaces (`GRAPH_SPACES_DEFAULT_QUOTA`) and a maximum (`OCIS_SPACES_MAX_QUOTA`); a forum report says a
personal quota can only be set after the user's first sign-in; check against the oCIS release we pin.

**Owner (26 November 2026): a leaver's personal files stay in place; nothing is deleted.** Still open: who may open
them afterwards and for how long they are kept.
**Owner decisions needed:** the default quota and who may change it; whether
sharing from the personal space to other people (not only to a project folder) is allowed.

**Acceptance (test site):** two test users, each sees only their own files; upload, open (image, PDF, office file),
move to a project folder; an upload over the quota is refused in the app and in Drive on the web; backup and disk
growth counted with P72.

**Related:** P74 (project files and photos, same screens), P50 (Drive tab), P72 (backups and disk growth), P10.

### P87 — Camera videos in the mobile app (Frigate)

**App:** mobile · **Also touches:** general, signin · **State:** open (stage 1, the Desk: merged, not deployed)

**Stage 1, the Desk (29 November 2026): merged, not deployed.** Public #175, merge `c5c6df9` on main. Cameras in
the Desk menu for administrators, play only, the ERP checks every video request (decision log 29 November 2026).
Tested on the test site (ERP `471d527`, owner's look "ok"). Waits for the evening's batch to production; that
release needs a production recorder account, production `cloud_cameras` and a route from the production ERP to
the recorder (SOP `docs/sop/cameras.md`). Still open: the phone app's screens (stage 2), more cameras, per-site
access instead of administrators only, and the alert list seen filled (P46 detection check).

**Owner, 29 November 2026: Cameras stay separate from chat.** No camera events are posted into chat rooms (the agent
had proposed a "Cameras" space with events); Cameras is its own application on the Desk and under Others in the
phone app.


**Why (owner, 26 November 2026):** Frigate on the TrueNAS server records the cameras (P46); people need to watch live
views, alerts and recordings on their phones, inside ERP Mobile.

**Where P46 stands (record, 26 November 2026):** a one-camera trial on the local network; Frigate 0.18.3, web page
with its own login on the local and private networks only; the camera is installed later; remote sites are not in
the trial. This item builds on the trial's result.

**Recommendation (agent, 26 November 2026), in two steps:**
1. **First, Frigate's own web page inside the app.** A "Cameras" entry opens Frigate's mobile web page (live, review,
   recordings) in the in-app browser, signed in through authentik: Frigate does not do single sign-on itself but
   accepts the user and role from an authenticating proxy (`role_map`). Since 0.17 a viewer role can be limited to
   chosen cameras, so each person sees only their sites' cameras. Quick, and the full Frigate feature set.
2. **Then native screens in the app, through our gateway:** an alerts list with thumbnails (Frigate review items),
   clip and timeline playback (Frigate's recordings API as HLS, played with the app's video player), live view
   through Frigate's go2rtc (HLS first; low-latency WebRTC needs a native module), and alerts as push messages
   (Frigate events to our notification service, P14; tapping opens the clip). Who may see which camera comes from
   ERPNext (site membership, the P74 rule), mapped to Frigate's camera roles.
- **Not recommended:** the Home Assistant app with a Frigate add-on (a whole extra system to run), or Frigate open to
  the internet.

**Security (checked 26 November 2026, public sources):** Frigate 0.17.2 fixed ways to reach other cameras' recordings
despite camera limits; CVE-2026-75608 (a viewer reaching the internal go2rtc API) is fixed in 0.18.0. Keep Frigate
behind the gateway, the viewer roles camera-limited, and Frigate in the daily upstream watch.

**Where it goes (owner, 28 November 2026: agreed):**
- **On the Desk:** a Cameras application in the auto-hiding menu, like the other applications; people see only the
  cameras of their own sites.
- **In the phone app:** under **More**, as **Cameras**, shown only to people with camera access; not a place in the
  bottom bar (Today, Inbox, Chat, Mail, More stay). A Today card with a count only for those people. A camera alert
  opens its clip directly, after the fingerprint.
- **Split of work (owner):** the owner's agent takes the server side (who sees which camera from site membership,
  the gateway to Frigate, the Desk application, alerts through the notification service); the colleague takes the
  app's screens.

**Decided (owner, 29 November 2026):**
- **Who sees which cameras:** "admin for now". Only administrators see the Cameras application and every camera; access
  by site comes later.
- **How long clips stay:** "as long as its allocated storage allows". Recordings are kept until the recorder's own
  storage allocation (today the trial's 100 GiB quota) is full; then the oldest go first. Agent's reading: Frigate's
  fixed day limits (3 days continuous, 14 days alerts and detections in `integrations/frigate/config.yml`) are
  raised so the space limit is what deletes, not the calendar.
- **Download or play only:** "play only". No download button and no download through our gateway.

**Still to decide:** mobile data use (live in low resolution, recordings on request).

**Acceptance (test site, after P46):** a viewer sees only their cameras in the app (and is refused another camera's
recording through the API); live view, an alert, and a recording play on Android and iPhone over mobile data.

**Related:** P46 (recorder), P14 (push), P50 (app), P82 (sign-in), P72 (monitoring).

### P100 — Mobile app checks in CI, and the app's dependencies in the daily watch

**App:** mobile · **Also touches:** general · **State:** open

**Why (found 26 November 2026; owner go to open it):** the developers' build loop for every screen (adopted the
same day, `mobile/BUILD-GUIDE.md` section 3) relies on automatic checks: build, all tests, code scanners, security
advisories, secret scan. The repository's CI (`.github/workflows/check.yml`) checks only the Python and server
parts. For `mobile/` it runs no install, typecheck, lint or tests, and there is no secret scan or code scanner for
any part. The app's npm dependencies are not in the daily upstream watch (found by P35 on 26 November). So a pull
request cannot prove the checks ran; today they run only on the developer's own computer.

**What (proposal, owner to confirm before work):**
1. A CI job for `mobile/`, on every push and pull request that touches it: `pnpm install --frozen-lockfile` (install
   scripts stay blocked), `pnpm typecheck`, `pnpm lint`, `pnpm test`, `npx expo-doctor` (pinned), and an export
   build (`expo export`) so a broken bundle fails. Pinned action versions by commit.
2. A secret scan for the whole repository on every pull request (including forks), with the findings kept out of
   public logs.
3. A code scanner for the app's TypeScript (and the repository's Python and JavaScript where it is free for
   public repositories), results visible in the pull request.
4. Dependency advisories: `pnpm audit` (or OSV-Scanner on `pnpm-lock.yaml`) in CI, failing on high and critical;
   and the app's direct dependencies added to the daily upstream watch (P62), so new flaws reach us without a pull
   request.
5. The mobile build guide and the pull request template updated to point at these checks instead of local runs.

**Not decided:** which secret scanner and code scanner (licence, maintenance, how fixes are published, and that
they run on forks without secrets; adoption check before choosing); whether the export build runs on every pull
request or only when `mobile/` changes; whether a failed advisory check blocks a merge or only warns at first.

**Overlap:** PR #75 (Maestro robot tests and a roles table in the pull request template) touches the template;
take both together or rebase. P71 (GitHub Actions deployments) uses the same workflows folder.

**Acceptance:** a pull request that breaks the app's types, lint, tests or bundle fails CI; a committed test
secret is caught; a dependency with a known high advisory fails the check; the daily watch lists the app's
direct dependencies.

**Related:** P50 (native app), P62 (daily watch), P35 (open-source list), P71, P96 (SOPs), the build loop in
`mobile/BUILD-GUIDE.md` section 3.

**Owner (26 November 2026):** ranked in tier 1 (row 5a, next to P62). The second review by a different AI model stays
for sensitive screens only (sign-in, security, payments, personal or biometric data); the guide says so.

### P106 — Short video clips with site incidents

**App:** mobile · **Also touches:** drive, erp · **State:** open

**Owner, 4 December 2026:** the item stays: videos are chat files, stored only in Drive with a link in chat (P181);
the cap of 60 seconds at 720p stands (admin setting); first release.

**Owner, 29 November 2026:** there is no incident screen any more (P74, P73): short clips would be chat messages in
the department's room. **To revisit with the owner** whether this item stays (as clips in chat) or closes.


**Why (owner, 27 November 2026):** people reporting an incident in the app attach photos; a short video often shows
what happened better.

**What:**
- Clips of **at most 60 seconds**, with Incident photos (P74); the same tags, site check and Drive folder.
- **Compressed on the phone** before upload; the server does not re-encode. **Owner, 27 November 2026: HEVC (H.265)
  when the phone can record it, otherwise H.264**, at 720p with mono AAC sound. HEVC is about 40% smaller (about 9
  MB a minute against about 15 MB for H.264 at 2 Mbit/s). Consequence: a browser that cannot play HEVC (older
  computers, some Firefox set-ups) offers the clip as a download instead of playing it in Drive. The app checks
  the phone's hardware encoder before recording. Android's Media3 Transformer does the conversion (licence and
  advisory check before adoption).
- **New upload path:** today's photo upload takes files under 3 MB in one request; clips need an upload that resumes
  after a dropped connection, and a size limit on the server.
- Offline: a clip waits in the encrypted send queue like a photo (at most 1 day); the queue's size limit needs a
  decision.

**Acceptance (test site):** a 60-second clip recorded on a mid-range phone is under 16 MB, uploads over a poor
connection after an interruption, plays in Drive in a browser (H.264 everywhere; HEVC where the browser supports
it, otherwise offered as a download), and is refused for a site the person does not belong to.

**Related:** P74, P50 (Phase 2 or later, not Phase 1), P72 (disk growth and backups).

### P109 — A light mail client in the phone app (JMAP)

**App:** mobile · **Also touches:** mail, signin · **State:** open · **Category:** now

**4 December 2026:** every document in mail goes as a link, whatever its size (P17); the app shows and sends these
links.

**Owner, 27 November 2026, evening: all at once and now.** Production is not in real use yet, so there are no live
chats to move. Raven's removal with the notification service (P108), Matrix chat (P73) and the light mail client
(P109) start now, in parallel. The agent had recommended deciding all together but building the app parts after
attendance and approvals, because the same app developer builds Phase 1 to 3; the owner chose parallel work and
accepts that risk.

**Why (owner, 27 November 2026):** mail on the phone without sharing the app's key with another mail app.

**What (agent's proposal for the owner to confirm when it starts):**
- **Read and reply first:** inbox, open a mail, reply, see attachments; everything else in webmail in the phone's
  browser. More features only when people ask for them.
- **Through JMAP,** the mail server's modern interface that our webmail already uses, signed in with the same sign-in
  service (to prove on the test site first).
- **Mail from strangers is shown safely:** a locked-down view, remote images blocked until the person allows them.
- **Reuse:** **Ltt.rs** (Android JMAP client, Apache-2.0) is the best candidate: borrow its mail-server code (its
  JMAP library), not its screens (older Android style; ours are Compose). It calls itself a proof of concept and its
  last release was March 2026, so check its code and upkeep before copying; copied files keep their notices and go
  into the open-source list as `borrowed`. Thunderbird for Android plans JMAP only for 2027.
- **Sign-in:** the mail server already accepts the sign-in service's tokens (that is how webmail works); add the app
  as an accepted client.
- **With it, decide P18:** whether other mail apps (the external mail provider, Outlook) are refused once mail works in our app (agent
  recommends refusing them).

**Related:** P108, P73, P18, P50, P82.


### P110 — Delegation of approvals (deputy, peers, the higher official)

**App:** mobile · **Also touches:** erp, signin · **State:** open

**Owner, 28 November 2026:** delegation is agreed in principle and gets its own work item; it is designed and built
after sign-in works in the native app. Opened on the owner's word the same day. Nothing is designed or built yet.

**Why:** an approval must not wait because the person who decides is on leave or away. The app's developer has built
the app side (screens and calls against a stand-in) and listed what the server has to provide (public #114, the
list of 28 November 2026, section 6).

**Decided (owner, 28 November 2026): one identifier for a person, the user (the sign-in ID).** The same user names an
item's sender and each person in the list of who may receive a delegation, so "never to the sender" is kept by
comparing the two. The Employee ID stays the name of the person whose attendance or leave it is. In today's
attendance calls the sender is already a user (`captured_by`).

**What the app's developer asks of the server (to be confirmed by the owner at planning; not yet decided):**
- **Who may receive:** for a person, the deputy, peers with the same role and the higher official, each with name,
  role, user and whether they are on leave in given days. "Higher" can come from "reports to". The deputy is not a
  standard field and needs one.
- **Approved leave** of the person (from, until). Only approved leave counts.
- **A delegation record:** from whom, to whom, one document or everything, from when, until when, why, ended when.
  Never deleted.
- **Calls:** delegate one item (with its version and an optional reason); delegate everything (receiver, from,
  until); end it; what is set for me; whose approvals are delegated to me.
- **The check at the decision:** the receiver may decide this document because of that record and only while it runs.
  The receiver is not given the first person's role.
- **The server refuses:** everything without matching approved leave; a period outside the leave; the higher official
  as receiver of everything; the item's sender as receiver; a second step.
- **Two rules only the server can hold:** when everything is delegated, an approval the receiver sent themselves must
  not reach them; and what was delegated to a person must not travel on with that person's own delegation.
- **It ends by itself** at its end, and when the leave is cancelled or cut short.
- **The trail** says who delegated to whom and why, and who approved for whom; the sender sees with whom the item is.
- **"What waits for me"** marks items delegated to me and by me.
- **Alerts:** the receiver's phone rings; the first person's alert goes quiet for a delegated item; during an away
  period the away person's phone stays quiet.
- **On the web:** the same delegation visible and usable there, and the deputy field on the person.

**Questions to settle at planning:**
- Which approvals it covers first: attendance (our own review rules), other ERPNext approvals (workflows), or both.
- How the check at the decision is added to ERPNext workflows without giving the receiver the role, and whether that
  changes upstream behaviour (then it goes into the register of our changes).
- Where the deputy is recorded and who may set it.
- Whether every person who decides has a user and, for leave, an Employee record (not checked on a site).
- The SOP for setting a deputy and for ending a delegation by hand.

**Depends on:** sign-in in the native app (P82); the detailed list of waiting items, with the sender, in the
notification service (P108; `items[]` carries no sender today).

**How it is tested (outline):** offline tests of each refusal and of the two server-only rules; on the test site with
two phones: delegate one item and everything, decide as the receiver, end it early, cut the leave short.

**Related:** P50, P82, P103, P104, P108.

### P134 — The native app's sign-in and attendance on the server

**App:** mobile · **Also touches:** erp, portal, test-site · **State:** in progress

**Why (owner, 30 November 2026):** the colleague's app (#212) signs in with Frappe's OAuth and reads attendance from `custom_hr`. That cannot work until the server has its parts. The owner: "create P items and finish the work"; the server side is ours, and the app stays with the colleague's agent.

**What:**
- a public OAuth client with PKCE (scopes `all openid`, skip authorization, redirect `https://<host>/app/signed-in`), created by code from the profile, and its ID in `cloud_native_mobile_clients`;
- `/.well-known/assetlinks.json` without sign-in: the package and the signing fingerprint come from private config (the MD sends the fingerprint); the gateway lets exactly that path through;
- the bearer token reaches `/api/method/…` for the `custom_hr` calls, GET and POST, and nothing else;
- `bootstrap` answers 403 for an account with no access;
- `team_photo_required` is a Field Site setting (default on);
- a one-shift site no longer breaks `bootstrap` and `check_in_sites`;
- the session length is an admin setting if Frappe allows it.

**Tested by:** unit tests per point, then the joint test with #212 on the test site (sign-in on a test phone, own and team attendance).

**Owner's input needed:** the app's signing certificate SHA-256 (from the MD, privately) for the app-link file.

**Related:** P105, P82, P50, P135, P136; public #212.

### P137 — The native app's release signing key: held by the company, backed up, and named in production's app-link file

**App:** mobile · **Also touches:** portal, signin · **State:** parked (owner, 1 December 2026: "my colleague signs the app and we exchange the keys after the development. dont worry about this now")

**Why:** the test build is signed with the automatic developer test key on the colleague's PC. Whoever holds the signing key controls every future update of the app on every phone. A lost key means every phone must uninstall and reinstall. So the APK shared with all the roles needs a dedicated release key. The test build stays for the five test phones only, and is not shared on WhatsApp with all the roles until this is settled.

**Decided (owner, 1 December 2026):** the colleague signs the app; the keys (the fingerprints for the app-link files) are exchanged after development. **The release key's digest is exchanged before the pilot** (owner, 1 December 2026: "yes"), because production registers no face phone without it (`signing_cert_sha256`, attestation) and `assetlinks.json` needs it too. The two options below were the earlier proposal, kept for the record; not to be asked again.

**Earlier options (30 November 2026):**
- **(recommended)** the company's key, held by the owner: made once on the owner's laptop, its file and passwords in the owner's password manager, a second offline copy; the colleague sends the unsigned release build and it is signed there;
- or the colleague makes and keeps the key, with the same backups.

**What then:**
- make the key and record its SHA-256 fingerprint in the private records (never in the public repository: the app ID and the fingerprints are private);
- production's `assetlinks.json` names only the release fingerprint; the test site names the test key (P134);
- an SOP for signing a release and for the key's backup and recovery check, at the quarterly recovery check;
- decide whether to enable APK Signature Scheme v3 key rotation, so a future key change does not force reinstalls.

**Test key on record (private):** the test build's app ID and fingerprint were given by the colleague on 30 November 2026 and are kept for the test site's settings (P134); read from the test build and the Samsung, both match.

**Related:** P134, P82, P105.

### P141 — The phone app's operational settings: one list from the server, set on an admin page, checked on save

**App:** mobile · **Also touches:** erp · **State:** open

**Why (owner, 1 December 2026):** the colleague's app reads every operational number and choice from the server and keeps a default only for when none comes (#212, the developer's list of 1 December, A3). Nothing on main or in a pull request sends them. The owner: the app's settings list in the shape the developer proposed, our recommendation (one flat list; the server checks the limits).

**What:**
- `bootstrap` answers `settings`: one flat object; a key the server has no value for is left out, so the app uses its own default;
- an admin page in the Desk for these settings, per company and, where it makes sense, per role or site; each setting has its default in one place in the code and its range checked **on save, on the server**; changes logged (who, what, when); owner-only settings (the lock numbers, the photo size, the key's unused days, and the face numbers) can be changed only by the owner role;
- the face numbers on the Field Face Settings page (the match line, the floor, the margin, the same-person line, liveness, re-registration) come in the same list, so there is one place, not two;
- the keys and ranges are the developer's table on #212 (A3), minus the keys that only existed for two apps (`field_app_roles`): the app is **one app** (owner, 1 December 2026);
- **Cockpit's figures come from ERPNext's own Number Cards**, read as the signed-in person; no new call (owner, 1 December 2026: "ok").
- **Money in Cockpit (owner, 1 December 2026: "money yes"):** managers' Cockpit may show amounts, read as the signed-in person, so ERPNext's own permissions apply. Alerts, the locked screen and the phone's stored copy carry no amounts;
- `date_format` (admin): default "22-Dec-26" (P363, 22 December 2026; before, "26 Nov 2026", the MD, 1 December 2026, #225);
- `time_format` (admin): `24h` ("18:04", the default) or `12h` ("6:04 pm"), how the app writes times (the MD, 1 December 2026, #225);
- **who downloads the face files** becomes the setting `face_part_roles` (owner, 1 December 2026): its default is the MD's list, which is supervisors, engineers, HR and the Field Attendance Manager, **without project managers**. Project managers still decide registrations on the server. Since `d57a342` on #218 (owner: "1=a"), project managers no longer register faces (`may_register`) and get no face files (`needs_face_part`);
- the custom-hr README lists every setting with its default and range.

**Tested by:** offline tests for each range (refused out of range, logged on save, owner-only refused for an admin); on the test site, a change on the page reaches the phone at its next start.

**Promotion step (production):** set the private site config `custom_hr_owners` to `[{"user": <the owner's ERP user>, "sub": <the owner's subject from the production sign-in service, as the ERP's sign-in client sends it>}]` before the release that carries P141; the owner then signs in again, so the session records the subject. Without it nobody can change the owner-only settings. (Set on test on 1 December 2026; see that day's handover.)

**Related:** P134, P135, P142; public #212, #218.

### P142 — More in the app's start answer: the person's name, roles, and the newest app version

**App:** mobile · **Also touches:** erp · **State:** open

**Why (owner, 1 December 2026):** the app shows HR's and the admin's screens by role, and tells the person when a new version is ready (#212, A4). One app (owner, 1 December 2026), so no "which app you need".

**What:** `bootstrap` adds `employee_name`; `roles` (as `frappe.get_roles`); `latest_app_version` and the address of the download page (P143), both admin settings in P141's list; `has_mailbox` and `office_mailbox`, so the app asks only people who have a mailbox (#212, M3; first release, owner 1 December 2026). Additive: the contract fingerprint is renewed and an older app keeps working.

**Tested by:** offline tests of the answer per role (supervisor, engineer, PM, HR, admin, an account with no role gets the existing refusal); the joint test with #212.

**Related:** P134, P141, P143.

### P143 — The app's download page, with a QR code, open before the person has a key

**App:** mobile · **Also touches:** erp, portal · **State:** open

**Why (owner, 1 December 2026):** the app is given out from our own server, not through chat apps. The owner: "show QR over there. note that the user wouldn't have generated key when he access this page." So a new person, who has no passkey yet, must be able to open the page and download the app.

**What:**
- one page on the ERP site, open without sign-in, showing the newest release: a QR code for its download address, the version, the SHA-256 checksum, and short install steps; the same QR can be shown from HR's onboarding screen and printed for a site;
- the APK carries no secrets and the app itself needs a sign-in, so the file is safe to serve openly; the page shows only the release the admin marked current (P141), and nothing about people or sites;
- the file is kept on the server in a private folder and served read-only through the gateway path, like the face add-on files (#218); it needs a size allowance at the proxy for a large file;
- a SOP for publishing a new release on the page (upload, checksum compared with the signed build, mark current, old release kept as a rollback).

**Open (ours to choose, recorded in the PR):** whether the QR address is the page itself or the file; the page by default.

**Tested by:** on the test site from a phone with no account: scan the QR, download, compare the checksum, install, sign in for the first time.

**Related:** P134, P137, P141, P142; `docs/sop/invite-a-user.md`.

### P144 — The launch test round on the test site

**App:** test-site · **Also touches:** mobile, erp · **State:** open

**3 December 2026 (owner): the launch test round includes the Telegram bot** (P178): a made-up outsider, outside rooms and the
front desk, with only enrolled test accounts.

**Why (owner, 1 December 2026):** before production, the developer and we test the app's first release together on the test site with realistic people and sites (#212, A10).

**What:**
- six made-up accounts (supervisor, engineer, PM, HR, admin, each with real roles, a linked Employee and the reporting line; one invited with no role); one site with a location fence and face on, a second site none of them belongs to; about ten made-up workers;
- a leave workflow, so leave reaches the Inbox;
- refreshes of the test site from production paused during the round, and resumed after it;
- the old per-person `#notices-…` chat rooms removed on the test site (owner, 1 December 2026; none are made since 29 November);
- chat (C12) and mail (M4): a made-up account with a chat name and a mailbox;
- created by a script, so the round can be rebuilt; no real person's data.

**Tested by:** the round itself; the account list and the script go in the test-site runbook.

**Related:** P134, P135, P136, P141 to P143; public #212.

### P145 — Applying for leave from the phone, through HR's own Leave Application

**App:** mobile · **Also touches:** erp · **State:** open (Release 2)

**Why (owner, 1 December 2026):** our recommendation, accepted: leave uses Frappe HR's own Leave Application, under the person's own permissions, instead of new calls of ours (it already exists; "Choosing a tool", point 1). The leave workflow brings it into the Inbox.

**What:** confirm the person's permissions let them create, read and cancel their own Leave Application and nothing more; the app uses the standard document API; the leave workflow on the site sends it to the approver's Inbox (P108); anything we change in HR's behaviour goes into the register of our changes.

**Tested by:** on the test site (P144): apply, cancel, approve from the Inbox; a person cannot see another's leave.

**Related:** P108, P110, P118 to P120, P144.

### P146 — Chat on production, under its permanent server name

**App:** mobile · **Also touches:** general, signin · **State:** open

**3 December 2026 (owner): needed before the trial run** by P178: the outside rooms live on the chat server.

**Why (owner, 1 December 2026, "go as recommended"):** the MD put chat in the app's first release (#212, C1). Production has no chat stack yet. The server name is part of every chat address and can never change afterwards.

**What:**
- The chat stack (Synapse, MAS, the alert gateway) on production.
- **Server name:** the company's production domain, the one P70 moves mail to (owner's choice). The chat service runs on its own subdomain, reached through `.well-known` delegation. The exact names stay in the private profile.
- **Chat names for every production user before the release (C5):** made by a script from the sign-in service, not by hand. P82 later lets people pick their own.
- **The production room list (C6):** site and team rooms come from the business system automatically. Spaces and department rooms are set by an admin in the chat-spaces settings, never hard-coded.
- Monitoring, backups and the test copy, as for every stack.
- Alerts in the `event_id_only` format. The owner accepted on 1 December 2026 that room and event IDs, which carry no names or text, pass through Google (C7).

**Tested by:** the C12 phone round on the test site first, then a production check after promotion.

**Related:** P70, P73, P82, P108, P147; public #212.

### P147 — Chat sign-in returns to the app through a verified https link

**App:** mobile · **Also touches:** signin · **State:** open

**Why (owner, 1 December 2026):** any app on a phone can claim a private scheme and catch a sign-in. A verified https link can be caught only by our app (#212, C2), which is what we recommended for the ERP sign-in too. Today `integrations/chat/configure.py` refuses an https `APP_REDIRECT`.

**What:**
- `configure.py` accepts an https return address on one fixed path of the chat address.
- `assetlinks.json` on the chat address names the app's test key, and the release key once it is exchanged (P137).
- The private scheme is removed once the app uses the link.
- Tests for the new rule.

**Tested by:** offline tests of the setting check; a test-phone sign-in on the test site.

**Related:** P134, P137, P146.

### P148 — Mail sign-in for the app on the existing mail client, and the client cleaned up

**App:** mail · **Also touches:** signin, mobile · **State:** in progress

**Why (owner, 1 December 2026):** the app needs a mail sign-in (#212, M1). A second client would have its own issuer (`issuer_mode: per_provider`), and Stalwart refuses that (`lenientIssuerMatch: False`), so the app joins the existing `office-mail` client. While reading it we found that `office-mail` lists its grant types twice, `password` among them, and its return address twice. A password grant does not fit "passkeys only".

**What:**
- Remove the duplicate grant types and return addresses from `office-mail`, and remove the `password` grant. Test first, then production.
- Add the app's verified https return link to `office-mail` (test, then production), with the scopes `openid email profile offline_access office_mail`.
- On the test site (M4): a made-up person in the mailbox list, and the app's client in the test profile's `extra_client_ids`.
- Update the register entry for our sign-in-service settings.

**Tested by:** the configuration check; the webmail still signs in on the test site; a password-grant token request is refused; the app's mail sign-in on a test phone.

**Related:** P18, P109, P134, P137; public #212.

### P149 — Mail alerts in the background, without content

**App:** mail · **Also touches:** mobile · **State:** open

**Why (owner, 1 December 2026):** staff expect a "New mail" alert, and without one the app shows new mail only while it is open (#212, M5). In the first release.

**What:**
- A sender that tells the notification service (P108) about new mail and mail read elsewhere, for example through Stalwart's PushSubscription.
- The phone gets only the kinds `mail` and `read`: no sender, no subject, no text.
- The quiet hours and who is told are admin settings.

**Tested by:** offline tests; on the test site, mail to a made-up mailbox rings the test phone, and reading it in the webmail clears the badge.

**Related:** P108, P109, P148.

### P150 — Crash reports, received only on our own server

**App:** mobile · **Also touches:** erp · **State:** open

**Why (owner, 1 December 2026; the MD's decision):** without crash reports, failures are invisible once the app is out (#212, A12). Reports go only to our server, never to an outside company.

**What:**
- Choose a free library through "Choosing a tool", with the table in the decision log.
- A small endpoint on our server that takes a crash report with no personal data, limited in size and rate.
- Who can read the reports, and how long they are kept, are admin settings.
- An alert into the one inbox when crashes rise.

**Tested by:** a forced crash on a test phone reaches the test site, and nothing personal is stored.

**Related:** P72, P108; public #212.

### P151 — The server's own live check on three photos from staff phones

**App:** erp · **Also touches:** mobile · **State:** open (after #218)

**Why (owner, 1 December 2026, the MD's decision):** staff phones carry only a small live check, so the server must be the strong one (#212, L1). It is built as its own item after #218, so #218 is not held up.

**What:**
- `self_check_in` and `face_capture` take up to three photos, each taken at a different moment of the steps. This is optional and additive.
- The server runs the same live check (MiniFASNet, already pinned on main) on them.
- An entry that is not live goes to the project manager, not to attendance.
- The thresholds are admin settings (P141).

**Tested by:** offline tests with recorded photos; a printed photo and a screen photo refused on the test site.

**Related:** P95, P122, P135, P141, P152.

### P152 — Colour flashes from the phone's screen as a further live check (later)

**App:** mobile · **Also touches:** erp · **State:** open (later)

**Why (the MD, 1 December 2026):** a real face reflects coloured light differently from paper or another screen (#212, L2).

**What:** to be planned. Evaluate published methods and their licences through "Choosing a tool", then decide where the check runs.

**Related:** P151.

### P158 — Server points for the phone app's first release

**App:** mobile · **Also touches:** erp · **State:** in progress

**Why (owner, 1 December 2026, "as you recommended"; the developer's S1, S4, S6, S9 to S11 and R5 to R7 on #225):** small server changes that let the app work reliably in the first release. All are additive.

**What:**
- The contract fingerprint also covers Tasks, the Inbox, notifications and push.
- A `code` on every refusal of the attendance decision calls (`changed` included).
- Alerts that show nothing on the phone go at normal priority.
- The app's version (`X-App-Version`) is written on the request log and on saved entries; `bootstrap` reports the real release, plus `server_now_utc` and `time_zone`.
- A `data_epoch` that is raised after every restore.
- Indexes on Field Attendance Entry, and the server's re-check in `face_sync` moved to a background job if it can be done safely.
- HR and Admin can use the app without an Employee record.
- `sites[]` shows real memberships.
- One rule for an engineer's face part.

**Tested by:** offline tests; the launch round on the test site (P144), with a load test.

**Related:** P134, P135, P141, P142, P144, P157; public #218, #225.

### P183 — Verify, approve and pay only on the phone: push from the computer, and a kill switch

**App:** mobile · **Also touches:** erp, signin · **State:** open

**Why (owner, 4 December 2026):** builds on P172 (2 December: verify, approve and pay only on the person's own phone;
its record is pull request #252). The approver must not have to search the app, and needs one button that ends
every other session.

**Release order (owner, 4 December 2026: "lets keep 1 to 4 in first release ... rest in next release", "go"):**
first release: (1) phone approvals, kill switch and number check (P183, P184); (2) file storage in Drive and the
link page (P181, P182); (3) chat files and Drive in the app (P181, P73, P74, P86, P106); (4) mail, then ERPNext
attachments (P17, P20). Next release: (5) vendor page and history (P185); (6) letters (P21); (7) the combined
view by contact (P186). The owner: our server part starts on 5 December 2026.

**What:**
- Pressing Approve on a computer or tablet sends a push to that person's phone; a tap opens exactly that item, then
  fingerprint; the computer updates by itself (owner; flow: agent proposal, owner "i agree").
- Several selected items: one push, one list. "Send again" and Cancel on the computer; no signal: it keeps waiting;
  a changed item is reviewed again; the lock screen shows no names or amounts (agent proposals, owner "go").
- The server refuses verify, approve and pay from any other route (buttons, imports, direct calls, mail or chat
  links); no computer approvals for administrators either (owner "i agree"). The temporary Apple exception of P172
  stays as P172 records it.
- Kill switch in the phone app: "End all other sessions" at the top of More and on a long press of the app icon;
  confirm once; ends laptops, desktops, thin clients and tablets in every app and cancels their pending requests;
  the phone stays signed in; a tablet stays blocked until the admin allows it again (owner); recorded, admin
  alerted; without signal it says "Not done yet" and retries; anything it could not end is shown and alerted.
- A lost phone: an admin action ends everything including the phone (SOP lost-phone-end-all-sessions).

**App side (developer):** the push opening the item, the confirm screens, the kill switch. **Server side (ours):**
the push on a computer's approve, the refusals, ending sessions, blocking tablets.

**How it is tested:** on the test site with a computer, a tablet and a phone: approve from the computer ends on the
phone; direct calls refused; the kill switch closes every app on the other devices, with the time measured.

**Related:** P50, P82, P108, P110, P172.

### P186 — One view per contact: email, chat, Telegram and letters in date order

**App:** mobile · **Also touches:** mail, general, erp · **State:** open (next release)

**Why (owner, 4 December 2026):** "i want to see both type of communication in a single app, organized date wise,
per contact"; letters (P21) are a third channel in it.

**Release order (owner, 4 December 2026: "lets keep 1 to 4 in first release ... rest in next release", "go"):**
first release: (1) phone approvals, kill switch and number check (P183, P184); (2) file storage in Drive and the
link page (P181, P182); (3) chat files and Drive in the app (P181, P73, P74, P86, P106); (4) mail, then ERPNext
attachments (P17, P20). Next release: (5) vendor page and history (P185); (6) letters (P21); (7) the combined
view by contact (P186). The owner: our server part starts on 5 December 2026.

**What:** phone and computer, phone first; outsiders first, colleagues later (owner). A contact card holds mail
addresses, Telegram and chat names (person or firm view); unknown senders wait in a separate list; newsletters and
system mail left out; reply from the view with the channel clearly shown. Nothing is copied: it reads mail (JMAP),
chat (Matrix) and the letter register as the signed-in person. On the computer our own page in the Desk, with
Element and Bulwark kept (agent proposals, owner "go").

**Open:** look for a ready-made open-source product and for extension points in Element and Bulwark before building
(P186).

**Related:** P73, P109, P178, P185, P21.
