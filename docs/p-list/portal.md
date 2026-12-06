# Portal (eZone): P items

> **Generated file: do not edit by hand.** Published from the maintainers' private list on 2 December 2026
> with every line kept; only identifying names, addresses, paths and links to private records are
> replaced by placeholders (see the [P list index](../p-list.md) for the rules).

# Portal (eZone): P items

The portal page (eZone, formerly place_holder), its app menu, navigation, and the company landing website.

Part of the P list: back to the [index and priority order](../p-list.md). Items are numbered across the whole project; a new item goes into the list of the app it belongs to (or `general`), and `python3 tools/p_index.py` refreshes the index.

### P07 — Remaining Frappe UI coverage review

**App:** portal · **Also touches:** erp, raven · **State:** open

**Status:** final shared menu is deployed in native Desk apps; Raven/Insights retain their separate native SPA navigation.

Reconcile the user's “all Frappe apps” request against these separate interfaces. Any equivalent shared-action/module layout for those SPAs needs a per-app mapping; it has not been implemented. Do not treat Desk-hook coverage as proof of identical navigation across every installed Frappe-based app.

### P47 — Company website as the front door of the app portal

**App:** portal · **Also touches:** none · **State:** in progress

**Status:** planned; scope widened by the owner on 19 November 2026 (first
version was "a minimal website on the VPS and test"). Desktop and laptop
only; mobile devices are handled separately (P50, and its own portal rules).

**Scope (owner):**
- `www.example.com` is the place everyone opens first. It is **always
  reachable, whether signed in or not**.
- Signed out: the public page, with an **Employee Zone** button. Clicking it
  completes single sign-on and shows the portal's auto-hiding app menu.
- Signing out of any app brings the Employee Zone button back.
- Apps open inside the same site like today's portal: ERPNext at
  `www.example.com/#erp`, then Drive, Mail, DMS and the rest, each on its own
  hash route.
- **First version:** very basic: the company logo, a decent background image
  and a banner saying "Launching soon".
- Same site on the test host first (with the TEST marker), then production
  (code → repository → test → production). Content and code as a module in the
  public repository; the real logo and background image are deployment
  assets kept outside the public repository (as the company logo already is).

**Technical notes (mine, to settle when we build it):**
- The portal shell moves from the ERP host to `www`. Every app's allowed
  frame ancestors and parent origin (Drive, Mail, DMS, the editor, ERP) must
  then name `www.example.com`; the Mail move showed what happens when one is
  missed, so each app is checked in the browser, not just by headers.
- The public page is static (own small pinned web container and route file,
  HTTPS through the existing proxy, no access to business data); the portal
  shell loads only after sign-in.
- **Landing page design (owner, 20 November 2026):** the tunnel photo with a
  faded grey overlay as the background; logo, "Launching soon" banner and the
  Employee Zone button on it. Photos from Unsplash (free licence, not open
  source: kept out of the public repository; credit the photographers in the
  footer: grey texture by Mariola Grobelska, tunnel by Ricardo Gomez Angel).
  Apps connect to the **Desk** (the portal after sign-in, P53), not to the
  landing page.
- **Logo (owner):** keep the current logo (the one on authentik) and frame it
  with two L-shaped corner brackets, each its own colour, with gaps between
  them; one bracket orange, the second colour suggested by me. Style modern and
  minimal, black/white plus accents. Mock-ups made 20 November (orange with
  the logo's blue, with teal, with graphite); my recommendation is orange with
  the logo blue (graphite disappears on dark backgrounds). The current logo
  is a raster picture inside an SVG, so a crisp vector redraw is a separate
  option for later. **Owner decision, 20 November 2026 (final after six changes the same
  day): two complete rounded squares behind the white logo panel, in the
  style of the owner's reference icon: blue up-left and orange down-right,
  each a soft vertical gradient (blue `#4FA0E3` to `#0E4A8C`, orange
  `#EE9234` to `#C45E06`), sticking out about 32 px (8 percent of the logo
  width) on two sides, touching the panel with no gap, logo on top. Mock-up
  `mock_G_blue_orange_thinner` (not in Git). The blue echoes the lettering of
  the logo. Earlier variants (orange/teal, purple/orange, graphite) dropped.** **Name:** the landing page shows **<tenant>**. "Unformat" is the
  repository (the product); <tenant> is the tenant using it. So the tenant's
  name, logo and images are deployment settings kept outside the public
  repository, and the public code stays tenant-neutral.
- **Landing page final design (owner, 20 November 2026, after four rounds the
  same day):** white page with an **original pencil drawing** of a tunnel
  construction site (tunnel lining rings, scaffolding gantries, rails and
  sleepers, lamps, hook and workers with hard hats; vector, with a hand-drawn
  wobble), drawn stroke by stroke in four batches over about 18 seconds so the
  page fills progressively. It replaced the photo-derived line art (unclear and
  fuzzy), so the Unsplash photo and its credit are **no longer used**; the
  drawing is our own artwork and may live in the public repository. The
  approved logo; "Launching soon..." in **bold**, sentence case, logo orange,
  **typed letter by letter** (fast: about 0.13 s per letter, done in about
  4 seconds; smaller than first drafted, clamp 15 to 27 px); the pencil is a
  lighter grey (`#9199a1`); "EMPLOYEE" / "ZONE" in
  **capitals**, two lines, borderless, top-left, the logo's blue (`#1F72C4`),
  with "Employee" condensed to the width of "Zone" (Zone keeps natural
  spacing); reduced-motion fallback. Prototype, screenshots and the generator
  are in `assets/landing-prototype/` (private; `index.html` opens in any
  browser). Build the real page from it.
- **DNS (checked 20 November 2026):** `www.example.com` and the bare
  `example.com` have **no records** and there is no wildcard. The owner adds at
  the registrar's DNS (the registrar): `www` A 203.0.113.10 and, optionally, `@` A
  203.0.113.10 to redirect the bare domain to www; short TTL (300). The proxy
  then issues the HTTPS certificates itself. **No `test-www` (owner, same
  day):** on the test site the landing page is served by `test.example.com`
  itself at the front path `/`, in front of the existing test portal (every
  other path unchanged); "Employee Zone" leads to the portal sign-in. This
  matches the end design where one host is both landing page and portal.
- **Scheduled (owner, 20 November 2026):** P55 then P47 start at 05:40 IST on
  20 November without asking again (session-scheduled; if the session was not
  running, it did not fire). P47 goes to production only if the `www` record
  resolves.
- Tools: nothing to install to manage it. The site is plain files in the
  repository, edited with any text editor and an image editor, and deployed
  like the other modules. A content-management system would only be added if
  non-technical people must edit pages later.
- Owner to supply: logo file and background image (or tell me to pick a
  licence-free one).

### P53 — Desk: day-planning widgets and dashboards from all apps

**App:** portal · **Also touches:** signin, mail, drive, dms · **State:** in progress

**Status:** parked, owner request 20 November 2026; **do not start now**, take up later when the owner says (planning not started). After
sign-in the portal's Desk becomes the user's quick day-planning page:
widgets and dashboards with data from all apps (for example approvals waiting,
today's assignments and tasks, unread mail, chat mentions, recent Drive files,
DMS items to act on, key ERP figures). Apps connect to the Desk rather than to
the public landing page (P47). Rules: each widget calls the app's API with the
person's own session, so the server decides what they may see; widgets differ
by role; the phone's "Today" dashboard (P50) should use the same data sources
so both devices agree. To settle with the owner: which widgets first, layout,
refresh behaviour, and how widgets are added per module.

**Additional scope (owner, 20 November 2026):**
- **Universal alerts:** collect alerts and notifications from all apps (ERP,
  HR, Drive, Mail, DMS, chat, sign-in) into one place on the Desk, per person
  and permission-filtered, with read/unread and a link to the item.
- **Universal search:** one search box that searches across all installed apps
  (ERP records, Drive files, mail, DMS documents, chat) with the person's own
  access, and shows results in one list with the source app.
- **One ecosystem:** instead of going into each app to find something, the
  person sees and acts on the important things from the Desk (dashboard
  widgets, alerts, search), so the apps behave like one system. Same data
  sources for the phone app's Today screen (P50).

**Additional scope (owner, 21 November 2026): one universal sign-out on the ezone
page.** The portal page (now called **eZone**, see P60) gets a single **Sign out**
control that ends the user's single sign-on session everywhere, and the sign-out items are
**removed from every individual app** (ERP Desk user menu, Drive, Mail, DMS, Raven and
Insights menus, and the editor). Design notes to settle at planning:
- The control runs the existing global logout (`finish_logout`, authentik logout flow,
  then the landing page, P56) so it ends the sign-in service session and every app session
  (ERP, Drive, Mail, DMS, ONLYOFFICE); the next sign-in needs a fresh passkey (P08).
- Removing the per-app items hides the UI (overlay scripts and settings, in the repository);
  the apps still obey a sign-out coming from the single sign-on side, so the shared-browser
  guard and the idle logout keep working.
- Apps opened outside the portal (direct links, desktop and phone clients) have no sign-out
  item: show a way back to eZone, keep session expiry, and give the mobile app (P50) its own
  universal sign-out. Decide the behaviour for unsaved work in open frames (warn before
  signing out), for shared computers, and for audit (who signed out, when).
- Sits with the alerts, universal search and widgets of this item; stays **parked** until
  the owner says to start.

**Moved to P82 (owner, 25 November 2026):** the mobile app's universal sign-out (signing out
in the app signs the person out of the Desk and all apps), the limit of one phone and one
computer session per user, and the 30-minute inactivity sign-out. The Desk sign-out control
and removing the per-app sign-out items stay here.

**Additional scope (owner, 26 November 2026): an alerts and exceptions widget for the sign-in admin.** The person
with authentik admin rights has a widget on their Desk showing the system's alerts and exceptions: monitoring and
backup alerts (P72), and the sign-in exceptions of P82 (keys removed for no use, erases after wrong attempts,
pending or refused onboardings, unknown computers, failed certificate checks, and sign-ins from unusual places or
networks). Shown only to that role; each item
links to where it is handled. The admin also receives these alerts directly (owner).

**Taken up (owner's go, 27 November 2026): only the admin alerts widget and a monitoring links panel; everything else
in P53 stays parked.**
- **Alerts widget:** for the admin role only. It shows open alerts from P72's inbox, newest first, read or unread,
  each linked to where it is handled.
- **Links panel** (owner: yes): Grafana (disk, memory, CPU, containers, logs), TrueNAS, Coolify (production and test)
  and Frigate.
  - The panel says these are reachable only over the tailnet and use their own administrator sign-in until P102.
  - The addresses come from the deployment profile, not the code.

**Taken up (owner's go, 27 November 2026): help, notifications, search and sign-out move from the apps to the Desk.**
These four leave every app's own screen and become universal on the Desk; the day-planning widgets stay parked.
- **Owner's decisions (27 November 2026):**
  1. **How the Desk asks each app:** through the app's own script of ours in a background frame, with the person's
     existing session, so each app decides what the person may see. The ERP server gets no per-person keys to the
     other apps.
  2. **DMS notifications:** "documents in your inbox" and "failed imports" (the DMS has no per-person feed).
  3. **Help:** one Desk help page with a short guide per app; "Report a problem" (P107) plugs in later and stays
     parked.
  4. **Apps opened outside the Desk** (direct links, desktop and phone clients): a "back to eZone" link, no
     sign-out or help item.
  5. **Unsaved work:** warn before signing out when an app has an open editor or draft.
- **Build order:** sign-out, help, notifications (grouped by app), search (one box, results show the app).
- **Where the four sit (owner, 27 November 2026):** at the top right of the Desk, sign-out last.
- **Step 1 (sign-out):** public draft #142; not yet on the test site.
- **Read-only check on the test site (27 November 2026, test ERP at `5cc6d1a`; nothing changed):**
  - **ERP** (Frappe 16.60.2): global search answers and is permission-aware (32 record types indexed); the
    notification list has read, unread and mark-as-read calls. The help menu's three items can be hidden in
    Navbar Settings. "Log out" is not listed there in version 16, so our session script hides it.
  - **Insights:** no search or notifications of its own; dashboards, workbooks and queries are ERP records, found
    by name.
  - **Drive** (ownCloud Infinite Scale 8.2.3): the search, notification and live-event services run. **Content
    search is off** (no text extractor configured): search finds names and tags only. Turning it on means pointing
    Drive at the Tika service we already run, and a re-index. **Owner (27 November 2026): turn it on**, as its
    own change, tested first.
  - **Mail** (Stalwart 1.1.1, webmail 1.21.2): the mail interface answers; the webmail has its own search,
    notification centre, help links and shortcuts screen, in source we already build from.
  - **DMS** (Paperless-ngx 3.4.2): a global search call exists; inbox counts and import tasks exist; no
    notification feed (confirmed).
  - **Office editor** (ONLYOFFICE 10.0.0): opens inside Drive; only its help and About entries are affected.
  - **Not checked:** a signed-in person's calls through the frames (needs the bridge first), and the menu items
    in a real browser.
- **Overlap:** public #134 (admin alerts, draft) also changes the Desk page's code file; the two are reconciled
  when the second one is ready.

**Step 1 on the whole test site (28 November 2026):** the combined test build `70636f4` (public #142 with #134 and #69)
puts the Desk bar and sign-out on the test ERP and the matching scripts into test Drive, DMS and webmail; every site
serves the new code (receipt `p53-p72-p69-test-combined-70636f4`). The bar shows on the Desk home only (owner's
correction). Open: the owner's browser check. On test the Desk's sign-out cannot prove Drive, Mail and DMS are signed
out, because they use the production sign-in service; that is checked on production after promotion. Drive content
search (owner: turn it on) is not started.

**Additional scope (owner, 28 November 2026): the dashboards are organised into nine.** Parked with the rest of the
day-planning widgets; not started, nothing designed yet.
- The dashboards are grouped into **nine dashboards**, and **each one is visible to a person according to that
  person's access**: someone without access to an area does not see its dashboard.
- The nine, in the owner's order and with the owner's names:
  1. Acts, Taxes
  2. Fin, AP, AR
  3. HR, PR
  4. Assets
  5. Proc, Inv
  6. Production
  7. Prod, Sales
  8. Budget, Proj
  9. IT Admin
- Six of the names are the same as the head-office spaces in Drive since 28 November 2026 ("Acts, Taxes",
  "Fin, AP, AR", "HR, PR", "Assets", "Proc, Inv", "Prod, Sales"), so a department finds its files and its
  figures under one name. "Production", "Budget, Proj" and "IT Admin" have no Drive space of that name.
- **To settle with the owner at planning:** what each of the nine shows; what "access" is decided by (ERP roles, Drive
  space membership, or groups in the sign-in service); what "Prod" stands for in "Prod, Sales" next to the separate
  "Production"; whether "IT Admin" is the admin alerts widget and links panel already taken up above, or a
  dashboard beside them; and how this fits the existing rule that each widget asks the app with the person's own
  session.

**Amended (owner, 29 November 2026, after looking at Mail on the test site): the search must be reliable in every
app and reach all our data.** Recorded, not started (owner: "dont start until i send last msg and say done").
- **Owner's words:** "i assume the process you explained need to be applied to all other apps if we want search to
  work reliably"; "since all our data is unencrypted, i believe the search should be able to look all the data
  available with us and bring the result"; "if you need a good search engine, lets explore that".
- **Reliable in every app, not only Mail.** What the agent found in Mail (the Desk asks an app the moment it opens
  it, before the app has loaded, so the question is lost; an app still signing in answers "nothing"; a missing
  answer looks like "nothing found") holds for every app answered through a frame. The fix, for each of them:
  1. each app's script tells the Desk when it is ready; the Desk holds a search until then (a few seconds) and
     asks once more when no answer comes;
  2. each app waits for its own sign-in to finish before it searches;
  3. the results carry one line per app: searching, not signed in, nothing found, so silence never looks like
     "nothing found";
  4. a result opens the item in that app's pane.
  - **Tested** in each app with test data in four cases: the app not opened yet, already open, right after the
    page loads, after switching apps; and that each result opens the right item.
- **Reach: the content, not only names.**
  - ERP: records and their text fields, beyond the 32 record types Frappe's global search indexes today.
  - Drive: file contents (the owner's 27 November "turn on content search" becomes part of this).
  - Mail: message bodies; attachments to be checked.
  - DMS: the documents' text (Paperless-ngx already reads it).
  - Chat: messages, now that no room is encrypted (P73), so the chat server can search them.
- **Who sees what does not change.** "Unencrypted" means our servers can read the data, not that everyone may: a
  person finds only what they may open in that app.
- **Owner's requirement, made clear the same day:** "i want universal search no matter if an app is holding that
  piece of info or its sleeping"; "the searching person should be able to find it if he has access to it". Asking
  the apps one by one at search time is too slow ("it'll take ages").
- **So: one search engine in our deployment** (proposed by the agent; the owner's yes is still to come). It is
  filled in the background from every app and answers alone, whether or not an app is open or awake:
  - for each item it keeps the text, a link and **who may open it** (ERP roles and record permissions, Drive space
    members and shares, the mailbox's owner and delegates, DMS owners and permissions, chat room members);
  - a search shows only what the person may open; the app checks again when the item is opened;
  - kept up to date by each app's change events where they exist, otherwise by a sync every few minutes; a lost
    access can show in results until the next update (to be measured);
  - it holds a copy of all text: private network only, on our servers, behind the Desk; it can be rebuilt from the
    apps, so it needs protection, not a backup of its own;
  - it changes the owner's decision 1 of 27 November (each app answers for itself).
  - The tool is chosen through "Choosing a tool": Meilisearch, Typesense and OpenSearch, and first whether
    something we run already does it (PostgreSQL or MariaDB full-text search); size measured on the test server.
- The reliability fix in the frames above is then needed only for opening a result in its app, not for searching.
- **Open for the owner:** yes to a search engine; then the tool, after the comparison.
- **Owner's proposal, the same day, replacing the engine for now:** "can we give a drop down to search box for users
  to select in which app the search should find? user can select only one app in that list and the command
  triggers app's native search app and produce the search result as if the native search app gave the result /
  its just we're moving the search field out of the app to the desk and nothing changes".
  - **Agent's review: it works**, and it is simpler: no new program, no copy of our text, each app keeps deciding
    who sees what (the owner's decision 1 of 27 November stands).
  - The Desk's box gets a list of apps; one is chosen, by default the app that is open. Searching switches to that
    app's pane and runs the app's own search there, so the person sees the app's own results screen.
  - Only the chosen app is woken: the first search in an app not yet opened waits a few seconds while it loads
    (the readiness fix above), later ones are immediate. The apps' own search boxes are hidden (Mail first, P116).
  - Each app finds what its own search finds: Drive only names and tags until its content search is turned on
    (owner, 27 November); the ERP only its indexed record types. Not one list across apps.
  - Per app, to be checked in the design: ERP (global search), Insights (ERP records by name), Drive, Mail, DMS,
    Chat (messages in the person's rooms); an app with no search of its own is not in the list.
  - The search engine stays on record as a later step if one list across all apps is wanted.
- **Owner, the same day: "yes, do it / but wait for my other points".** The drop-down is decided and the engine
  parked; building waits for the owner's "done".
- **Reversed (owner, 30 November 2026), after using it:** "each app uses specialized search parameters ... its bad
  to generalize the search"; then "ya, ok put back the apps's one search / but the company wide intranet search this
  we keep the P item alive and consider in future". So: every app's own search comes back (Mail's box and filters,
  Chat's search; Drive, the DMS and the ERP keep theirs), and the Desk's search box and its app list go. Not
  started (owner: "dont work on them until i say i'm done").
- **Kept alive for the future:** one company-wide search engine across all apps (the comparison of PostgreSQL search
  and Meilisearch on the test server first). Parked until the owner takes it up.

### P111 — Desk: an always-visible top bar instead of the auto-hiding menu

**App:** portal · **Also touches:** erp, drive, dms, mail, editor, raven · **State:** in progress

**Owner, 29 November 2026 (through session acts-07): the brand icon is the Home button** (minimises every
application and shows the Desk's home); **full screen is not required any more**; the bell and the Alerts entry
leave the bar (alerts and notifications go to the Inbox, P121); search stays. Built: public #166 3fb20e2 and #134
2e62b81; on the test site in 644abee (receipt `p111-test-home-chat-spaces-644abee`). Not seen in a browser yet.


**Status:** built on a branch and on the test site (public draft PR, receipt `p111-test-desk-top-bar-f27e9b1`), 28 November 2026; **not checked by a person, not on production**. Not built: font size and mode inside Mail and the editor, mode inside Drive, the chat screen inside the Desk. Earlier status: recorded 28 November 2026 (owner's change of mind, in a series of messages); **nothing built**. Starts
when the owner says go. Not ranked yet.

**What the owner asked for**
- An always-visible top bar on the Desk replaces the auto-hiding menu.
- From right to left: the **user button**, **notifications**, **search**, a **strip of application icons** that
  scrolls inside its own space, and at the far left the **brand icon**, which toggles full screen (P09). On the
  test site a **refresh button** is always shown.
- **Notifications and search are universal:** one of each for all applications (the universal alerts and search
  already described under P53).
- **Help:** where an application's Help is only a link to its online documentation, it is removed.
- **User button:** squarish, with the person's initial. Its menu: About, font size, dark or automatic mode, Sign out.
- **About** is a popup laid out like Frappe's own About (two screenshots from the owner, 28 November):
  - our application's name (the repository's name, P113) with the version we carry;
  - a link to our public GitHub repository, with the Git icon;
  - the Frappe applications (seven) with their versions;
  - all other applications (Drive, the office editor, Mail and webmail, the DMS, sign-in, chat and the rest) with
    their versions;
  - the Unformat brand icon, **hardcoded**: it is not read from the assets folder and stays visible whatever
    customer branding is set elsewhere.
- The bar takes the place of each application's own header band inside the Desk: P114 (DMS), P115 (Drive),
  P116 (Mail).

**What this replaces or changes (to confirm with the owner before building)**
- The Desk bar of public #142 (P53 step 1: a bar at the top right with Sign out last) is folded into this bar.
- The touch-screen plan of 28 November morning (no overlay on phones and tablets, "Back to home" inside each
  application's menu) is superseded; with P112 an application cannot be open on its own, so "Back to home" is not
  needed.
- The Chat entry of public #154 becomes an icon in the strip; under P112 the chat screen lives inside the Desk.
- Our ERP module header (register FRAPPE-5) draws its own Help, Search and Notification rows; they go when the bar
  has them.

**Open points for the owner**
- Where exactly the test site's refresh button sits in the bar.
- Phones and tablets: how the bar and the icon strip behave on a narrow screen.
- "Font size" and "dark or automatic mode": whether they must reach inside every application or only the Desk
  and the applications that support them.

**Records (owner, 28 November 2026):** every change made to another project's screens for this item gets its
entry in the register of our changes to upstream apps in the same pull request (how it is applied, the upstream
version, re-apply or re-check at an upgrade), so it is carried into every image build and re-applied when an
upstream application is updated.

**Owner's look at the test site (29 November 2026, screenshot of Insights in the Desk): "remove collapse button at
bottom".** Accepted, not started (owner: "dont start until i send last msg and say done"). The night list's item 2
(hide it) was built but never seen working, and the screenshot shows it still there. Likely cause, to be checked
in a browser: our session script hides it by its label only when it runs inside Insights' own page, which may not
load the ERP's scripts, or the control is not a button. Fix: hide it from a script that Insights' page does load,
by the control itself rather than its label; check it as an account that has Insights.

**Owner's look (29 November 2026, five screenshots of a narrowed browser): "frappe apps are showing bottom buttons
when browser size is reduced".** Accepted, not started. On a narrow window the ERP's own pages (ERPNext, HR,
onboarding, India Compliance, Frappe's automation) draw Frappe 16's phone bar at the bottom: Home, Search,
Notifications, Profile. Inside the Desk all four are already in the Desk's bar (the logo is Home, the search box,
the Inbox for notifications, the user button). Fix: hide that bar whenever an ERP page is shown inside the Desk,
at every width; opened on its own, outside the Desk, the ERP keeps it. Insights is checked too. Tested by
narrowing and widening the window in each ERP app inside the Desk, and once outside it.

**Owner's look (29 November 2026): "when desktop browser is in reduced size, last two apps are cutting off / but
when viewed on phone browser, they're shown in horizontal scroller / why am i not getting it in desktop browser".**
Accepted, not started. Cause: the app strip does scroll sideways, but its scroll bar is hidden (built that way
for phones, where a finger swipes it); a mouse's wheel scrolls up and down, not sideways, so on a computer the
last apps cannot be reached. Fix: when apps are cut off, a small arrow appears at that end of the strip and
scrolls it; the mouse wheel over the strip scrolls it sideways; a faded edge shows more is there. Phones keep the
swipe. Tested by narrowing the window until apps are cut, then reaching every app with the arrows, the wheel and
a touchpad, and on a phone.

**Owner's look (29 November 2026, screenshot of the DMS's left pane): five changes.** Accepted, not started.
1. Attributes opens with an arrow like Manage and Administration, not the round "+".
2. No icons in the Attributes menu (its entries, and the icon beside "Attributes" itself, since Manage and
   Administration have none: agent's reading).
3. Manage, Attributes and Administration sit together as one group, at the same indent and spacing.
4. "Paperless-ngx v…" sits at the very bottom of the pane.
5. "Remove the url from it": the agent's reading is the round (i) after the version, which opens the "check for
   updates" box with its "How does this work?" link; the line becomes plain text with nothing to click. Update
   checks stay off (our upstream watch does that job).
Tested on the test site, wide and narrow, light and dark, opening and closing each group.

**Owner's look (29 November 2026, two computer and two phone screenshots of Drive): three changes.** Accepted, not
started.
1. **On Preferences, the Preferences entry disappears under the mouse.** It belongs to the left pane we copy next
   to the account page (night list item 3); its hover colours are likely the background's. Fix: the same hover look
   as Drive's own entries; checked in light and dark.
2. **Spaces are still big tiles on a phone.** Fix: on narrow screens the spaces list is shown as compact rows, like
   the folders inside a space (the view Drive already has); the computer keeps its view unless the owner wants rows
   there too.
3. **A narrowed computer window keeps the left pane, a phone hides it.** Seen on the Preferences page, where the
   pane is our copy, which has no narrow-screen rule; Drive's own pane folds by itself. Fix: our copy folds at the
   same width as Drive's own pane and opens from the same button; the other Drive pages are checked at that width.
Tested by narrowing and widening a computer window on each Drive page, and on a phone.

**Owner's look (29 November 2026, about 18:00 IST): three more Desk changes.** Accepted, not started.
1. **The test site's refresh button shows its "Refresh data" box only on the Desk home, not while an app is
   open.** Likely cause: the box is drawn behind the open app's frame. Fix: it opens above every app. Test site
   only; production has no such button.
2. **Chat and DMS have the same colour in the strip.** Fix: Chat gets a colour of its own.
3. **Drive and DMS look alike** (both a page icon, in different colours). Fix: DMS gets a different symbol (a
   folder of documents or a stamp, agent's choice, shown to the owner on the test site).
- **Owner: "make sure you're keeping track of all changes we're making. they should be applied automatically when
  we update upstream app".** Every change on this list gets its entry in the register of our changes to upstream
  apps (`docs/upstream-customizations.md`), in the same pull request. Our changes live in the repository and are
  applied by every build, so a new upstream version gets them without anyone redoing them; where the new version
  changes what we change, the build stops (re-apply entries) or the upgrade's re-check list on the test site names
  it (re-check entries), before production.

**Owner's look (29 November 2026, about 18:35 IST, screenshot of Chat with the Desk in dark mode): "apps are not
respecting dark mode. i'm posting for chat here but you chk other apps too".** Accepted, not started.
- **Cause:** the Desk tells each open app the chosen mode through our script inside that app. Mail, Drive and the
  DMS have one and follow it; the ERP's Desk pages follow it; Chat (Element) has no script of ours, so it stays
  light. Insights and the ERP's other screens built on Frappe UI may not load our script (as with Insights'
  Collapse button). The office editor was left light on purpose earlier; the owner's request now includes it.
- **Fix, per app:** Chat follows the mode through our overlay (P73); the Frappe UI screens get it from a script
  they do load; the editor gets its dark look (the document page itself may stay white, as in the editor's own dark
  look); Cameras (P87) follows it too. Every app gets the mode again when it reports ready (the same handshake as
  the search, P53), so an app opened after the switch is right from the start.
- **Checked in every app of the strip,** inside the Desk: Light, Dark and Auto; switching while the app is open;
  opening the app after switching; a reload.

### P112 — Applications open only inside the Desk

**App:** portal · **Also touches:** erp, drive, dms, mail, editor, signin · **State:** in progress

**Status:** built on a branch and on the test site as a proxy rule (same pull request and receipt as P111), 28 November 2026; **not on production**. The chat screen still opens in its own tab. Earlier status: recorded 28 November 2026 (owner); **nothing built**. Not ranked yet.

**What the owner asked for:** none of our applications may be opened on its own by entering its address in a
browser; a direct address redirects, hard, to the Desk.

**To settle in the design**
- **Only a person's page visit is redirected.** The same addresses must keep answering for the Drive desktop and
  phone clients, mail programs, the phone application, the office editor's saving and callbacks, sign-in
  callbacks, health checks, and public share links sent to outsiders.
- **Deep links:** a link to one document, file or mail opens the Desk with that item, not the Desk's home.
- **Chat screen:** it was built (#154) to open in its own tab, with headers that forbid showing it in a frame;
  under this rule it lives inside the Desk, so those headers and the menu entry change.
- **Administration screens** reached only over the private network stay as they are.
- "Back to home" in the applications (public #142) is no longer needed.

**Records:** proxy rules and settings made for this go into the register of our changes to upstream apps
(owner, 28 November 2026; see P111).

### P180 — Desk top bar: Mail, Chat, Approvals and Tasks icons with counts

**App:** portal · **Also touches:** erp, mail, general · **State:** in progress

**Why (owner, 4 December 2026):** four icons like the five Desk controls, telling the person about mail, chat,
approvals and tasks whatever application they are in. Adds to the Inbox; the bell removed on 29 November stays gone.

**What:** unread inbox mail; unread chat messages and invitations; decisions waiting (the Inbox's list); open tasks,
red with the overdue number when any is late. A click opens Mail, Chat or the Inbox's section. On a computer the
Desk loads Mail and Chat hidden a few seconds after it opens; nothing signs in for a hidden page (unchanged rule), so
an icon shows no number until that app can restore its session or is opened. Counts refresh every minute.

**State:** built (branch `p180/desk-status-icons`, on P179); not yet on the test site.

**Acceptance:** on test: counts match each application; no sign-in prompt appears by itself; an app opened after a
hidden load works; sign-out still ends every session; phone width fits.

**Related:** P111, P121, P170, P73, P109.
