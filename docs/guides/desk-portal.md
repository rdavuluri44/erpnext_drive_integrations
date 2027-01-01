# The Desk: the way in, the top bar, and signing out

**State:** live. The Desk is the business system's page `/place_holder`. Its home becomes the Inbox (P121, P108),
which is described in the Inbox's own guide. Last checked against the code: 1 December 2026 (main `00630bb`).

## 1. What it is for, and who uses it

The Desk is the one place where staff open every application: the business system, HR, Drive, the DMS, mail, chat
and the reports. They sign in once, open each application inside the Desk, and sign out once.

- **Everyone with access** uses it daily.
- **The operator** sets its look and its applications through the profile.
- **The owner** decides what the bar holds.

## 2. Setting it up from scratch

1. **Sign-in is set up** (see [sign-in](sign-in.md)), and `cloud_combined_site` is on for the Desk's site. On that
   site the website's home page is the Desk and sign-up is off.
2. **The company website** (`integrations/website`, its own pinned nginx container):
   - it serves the public front page on `www`, with a link to the staff sign-in ("Employee Zone", or "Apps" on the
     demo site);
   - the bare domain redirects to `www`;
   - names, logo, favicons and the link come from the private profile.
3. **The brand:**
   - the logo and favicon set come from the private profile (`company_logo`, `company_favicon_dir`), never from the
     repository;
   - Unformat is the public default (`branding/`).
4. **The applications on the bar** come from the rendered runtime. After a pinned image changes, run
   `tools/about_components.py` (a test fails otherwise), so About lists the right versions.
5. **The proxy rule** that keeps applications inside the Desk is on by default (`apps_only_inside_desk`). Leave it
   on unless a deployment has a reason to switch it off. On production the same rule is in the route files of Drive,
   the DMS and Mail (`deployment/production/*.traefik.yaml`); a test keeps the two the same (owner, 8 December 2026).
   For Chat the rule is a file of its own, `chat-desk-only.traefik.yaml`: on once it is installed, off until then.
6. **On the test site,** the TEST SITE marker shows automatically: hosts starting with `test.` or `test-`, enforced
   by the renderer. The refresh button shows in the bar.
7. **Check:**
   - sign in from the website and reach the Desk;
   - open each application from the bar;
   - paste an application's own address into a new tab and see it open inside the Desk;
   - sign out and land on the website.

## 3. The workflow

**Coming in:** the website, then "Employee Zone", the sign-in service (passkey) and the Desk.
- A pasted address of the business system or an application opens inside the Desk at the same place:
  - `/place_holder#drive:/files/...` for a place in an application;
  - `/place_holder#open:/desk/...` for a page of the business system.
- On a host that is both website and Desk (the demo test site), `/` shows the website to visitors without a session
  and the Desk to people who are signed in.

**The bar,** always visible, from the left:
- the **brand icon**, which is the Home button: it minimises every application and shows the Desk's home;
- the **applications**, in a strip that scrolls in its own space;
- on the test site, the **refresh** button;
- the **person's button**: About, font size, mode (light, dark, automatic), colour (see "The colour themes") and **Sign out**.

There is no full-screen button, no bell and no search box. Each application keeps its own search (owner,
30 November 2026); in the business applications it is a Search row above My Settings (P138).

**Inside the Desk,** applications give up their own header band and their own sign-out item.
- Opened on its own, an application shows "Back to home" instead (only when the redirect is switched off).

**Signing out:**
1. Sign out from the person's button.
2. The Desk asks every open application for unsaved work, and warns the person if there is any: "Stay signed in"
   or "Sign out anyway".
3. It tells each application to end its own session, waits at most 2.5 seconds for their answers, then ends the
   single sign-on session.
4. The browser lands on the company website.

**Exceptions:**
- **A framed application finds the session ended:** it shows the business system's own sign-out page, whose Sign in
  button opens in the whole tab (the website refuses to be framed).
- **Mail or chat after a sign-out:** they sign in again by themselves inside the Desk (P139).
- **The page is stale after sleep:** the idle recovery message offers a reload after copying unsaved text (P01).
- **An application that is older than the Desk's sign-out** does not answer and is not waited for.

## 4. The rules

| Rule | Who decided, when, why | Decision log |
|:--|:--|:--|
| One always-visible top bar; applications only inside the Desk (a page visit to an application's own address goes to the Desk). | Owner, 28 November 2026 (P111, P112). | "One always-visible top bar on the Desk; applications only inside the Desk…" |
| The brand icon is the Home button; no full screen, no bell. | Owner, 29 November 2026 (P111, P121): "will act as Home button"; full screen "not required anymore". | "The brand icon is the Home button; no full screen, no bell" |
| Each application keeps its own search; the Desk has no search box. | Owner, 30 November 2026 (P53, P111): "its bad to generalize the search". Replaces ~~the Desk's universal search~~ (28 and 29 November 2026). | "Each application's own search again; the Desk keeps no search box (P53, P111)" |
| A Search row above My Settings in every business application. | Owner, 1 December 2026 (P138). | "Search in every business application…" |
| Sign-out is in one place, the Desk: unsaved work first, then every application's session, then single sign-on; at most 2.5 seconds' wait. | Owner, 27 November 2026 (P53): one place is clearer than five, and asking first avoids losing work. | "Sign-out moves from the applications to the Desk (P53, 27 November 2026)" |
| Each page asks the server every 5 seconds whether the sign-in still stands, and when the person comes back to it, then at most once in 3 seconds (`ASK_AGAIN` in `session.js`, fixed). A sign-out seen in the cookies is acted on at once. | Design, 28 December 2026: changing tabs quickly brought several questions a second. |
| Every sign-out ends on the company website. | Owner, 20 November 2026 (P56); the test site too, 1 December 2026 (P133). | "Logout ends on the website…", "Sign-out ends on the landing page on the test site too (P133)" |
| The company front page on `www`, always reachable; the bare domain redirects to it; an original drawing, no photo. | Owner, 20 November 2026. | "Company front page on www; the bare domain redirects to it" |
| The portal page keeps its name; only the logo is new. | Owner, 20 November 2026; replaces ~~the page named "Desk"~~ of the previous release. | "The portal page keeps its name; only the logo changed" |
| Tenant branding is private; Unformat is the public, replaceable default. | Owner, 20 and 26 November 2026 (P85). | "Tenant branding is private", "Unformat is the default brand, public and replaceable (P85)" |
| No "All apps" item in the application sidebars. | Owner, 20 November 2026: a removal made on the server was lost at the next build, so it is in the source. | "No "All apps" item in the app sidebars" |
| A TEST SITE marker in every application on the test site. | Owner, 18 November 2026. | "TEST SITE marker in every app" |
| On the demo test site, `/` is the Desk once signed in. | Owner, 21 November 2026 (P63). | "Demo test site: the portal at `/` once signed in…" |
| ~~App menu in two columns above five apps (P58)~~, replaced by the top bar on 28 November 2026 (P111). | — | "App menu in two columns above five apps" |
| ~~Sign-out bar on the Desk home only, hidden while an application is open (P53 step 1)~~, replaced by the always-visible bar (P111). | — | "One always-visible top bar…" |

## 5. In the code

**Where:**
- `erpnext_drive_integrations/www/place_holder.html` and `.py`: the bar, the frames, sign-out and About;
- `portal/desk.py`: About and notifications;
- `portal/components.json`, written by `tools/about_components.py`;
- `public/session.js`: inside each business application: the sign-out answer, the deep-link check, idle recovery;
- the applications' own scripts: `integrations/drive/workspace.js`, `integrations/dms/cloud_session/`,
  `integrations/mail/overlay/components/cloud-session-guard.tsx`;
- `tools/prepare_ingress.py`: the redirect into the Desk;
- `integrations/website/`.

**Settings:**

| Setting | Default | Allowed | Who changes it |
|:--|:--|:--|:--|
| `cloud_combined_site` | off | on for the Desk's site | operator |
| `cloud_default_app`, `cloud_dashboard_host` | none | an address on the Desk's host | operator |
| `apps_only_inside_desk` (profile) | on | on or off | operator |
| `cloud_portal_hide_entity_name` | off | on or off | operator |
| `cloud_portal_clean_root_address` | off | on where the host serves the Desk at `/` | operator |
| `cloud_portal_logo_height`, `cloud_portal_logo_position` | unset | 40 to 100 px; 0 to 80 px | no effect since the top bar (P111) |
| `landing_url`, `company_logo`, `company_favicon_dir` (profile) | `https://www.<domain>/`; neutral placeholders | — | operator |

**Messages between the Desk and the applications** (accepted only between the Desk's address and its own frames):
- from the Desk: `{source:'cloud-desk', type: 'unsaved?' | 'signout' | 'look' | 'open' | 'notifications?'}`;
- from an application: `{source:'cloud-session', type: 'logout' | 'notifications' | …}`.

**Tests:**
- `tests/test_desk_top_bar.py`;
- `tests/test_desk_signout.py`;
- `tests/test_portal_deep_link.py`;
- `tests/test_logout_and_signin.py`;
- `tests/test_app_menu_link.py`;
- `tests/test_brand_assets.py`;
- `tests/test_desk_web_app.py` (P219);
- `tests/test_desk_localsend.py` (P326);
- `tests/test_desk_colours.py` (the colour themes).

## 6. SOPs and related guides

- **SOPs:** [how we use the system](../sop/how-we-use-the-system.md) (the Inbox and the Desk by role); [the sign-in
  and sign-out check after a deploy](../sop/sign-in-check-after-deploy.md) (A8).
- **Guides:** [sign-in](sign-in.md), [roles and access](roles-and-access.md).
- **Work items:** P01, P53, P56, P58, P63, P85, P111, P112, P121, P133, P138, P139.
- **Register entries:** FRAPPE-4, FRAPPE-5, FRAPPE-7, DRIVE-1, DMS-1, WEBMAIL-1, PROXY-7.

## Only the applications a person may use (P189; owner, 5 December 2026)

- **Rule:** "the person shouldn't see the apps he has no access" (owner), decided by the admin and changed without a
  release: "he keeps changing that".
- **Setting it up:** open **Desk App Access** (System Manager only). Add a row per application (Mail, Chat, Drive, DMS,
  Cameras, Web) and role. An application with **no row** is shown to everyone (the default). An application with rows is shown
  only to people who hold at least one of its roles; System Manager and Administrator always see everything. Give
  people the role in the usual way (User, Role Profile). Example: a role **Mail User**, a row Mail / Mail User, and the
  role on each person who has a mailbox.
- **Why:** a person without a mailbox who opened Mail was taken to the webmail's failed sign-in, which took the whole
  screen. On a thin client there is no Back button.
- **It hides, it does not protect:** each application still decides who may sign in.
- **A way back from the webmail:** its failed sign-in offers **Back to the Desk** and, when the sign-in started from the
  Desk, returns by itself after 8 seconds.
- **Code:** doctypes `Desk App Access` and `Desk App Access Rule` (`cloud_integrations/doctype/`), the filter
  `portal/app_access.py` used by `www/place_holder.py`, and the webmail overlay `auth/callback/page.tsx`.

## Mail for a person without a mailbox (P294; owner, 18 December 2026)

- **Rule:** mailboxes are shared and assigned to people one by one, so being allowed into Mail does not give a
  mailbox, and the sign-in service refuses the mail sign-in of anyone it has no mailbox for (by design). The refusal
  stays; what changes is what the person sees. A person the ERP knows has no mailbox gets a plain message in Mail
  instead of webmail, whose sign-in would end on the sign-in service's error page.
- **What a person sees** (text agreed by the owner, 18 December 2026):

| Situation | What shows | Choices |
| --- | --- | --- |
| Opens Mail (the envelope in the top bar) and has no mailbox | "You don't have a mailbox yet. Ask your administrator." in the Mail area; webmail is not loaded; no unread number | Any other application, or Home |
| Opens Mail and has a mailbox | Webmail, as before | — |
| Opens Mail and the ERP cannot tell (the sign-in service did not answer or does not know the person, and the site has no account-listing login or the mail server did not answer) | Webmail, as before (a person without a mailbox then still meets the sign-in service's refusal) | — |

- **Where "has a mailbox" comes from** (one list, owner, 18 December 2026, option B): the ERP's own answer, the same
  one the phone app gets as `has_mailbox` (`custom_hr/mail_reach.reach`), in this order:
  1. **The person's `office_mailbox` in the sign-in service**, the same attribute its `office_mail` scope mapping
     reads to let them into webmail (`deployment/scope-mappings.example.json`). Read through the sign-in service's
     API with the ERP's issuing account (`cloud_signup_authentik`, which already may view people; nothing new):
     the person is found by the sign-in username the ERP keeps (P284), then by their address as username, then by
     their address. Without the attribute (or empty): **no mailbox**. With it: the mailboxes that login reaches on the
     mail server when the account-listing login (below) is set up and lists it, otherwise the value itself. Kept five
     minutes per person; a sign-in service that did not answer is logged and asked again after a minute.
  2. **When the sign-in service cannot tell** (no `cloud_signup_authentik` on the site, the person is not there, or
     it did not answer): the person's mail login (the private site config `cloud_mail_logins`, else their own
     address) and the group accounts it belongs to, as the mail server lists them through the mail alerts'
     account-listing login (`cloud_mail_alerts`: `jmap_url`, `account_reader_file`), kept for ten minutes. Without
     that login either, the Desk cannot tell and Mail works as before.
- **One list, so the Desk and webmail agree:** the person the message is shown to is the person the sign-in service
  would refuse at webmail. Giving or taking a mailbox is setting or removing the attribute (SOP
  [mailboxes-and-membership](../sop/mailboxes-and-membership.md)); `cloud_mail_logins` is needed only on a site whose
  ERP has no sign-in service account.
- **Setting it up:** nothing new where phone sign-up is set up (`cloud_signup_authentik`); otherwise the
  account-listing login of the mail alerts (P149) and `cloud_mail_logins`.
  Hiding Mail from people without a mailbox altogether is still done in **Desk App Access** (above).
- **Code:** `portal/no_mailbox.py` (the text, `TEXT`, and the Mail entry), used by `www/place_holder.py` after Desk
  App Access; the page `www/no_mailbox.html` / `.py` (it tells the Desk it is ready, `{source:'cloud-session',
  type:'ready'}`); `custom_hr/mail_reach.py` (`reach`: a list, or None when not known; `signin_login`, the attribute; cache times
  `ATTRIBUTE_SECONDS` 300, `ACCOUNTS_SECONDS` 600, `FAILED_SECONDS` 60, fixed in code); tests
  `tests/test_desk_no_mailbox.py`, `tests/test_mailbox_attribute.py`.

## Downloads on a thin client (P190; owner, 5 December 2026)

- **What a person sees:** they download as usual (an Excel report, a PDF, a mail attachment). A few seconds later a
  note says "Saved to Drive → Downloads: <file>". The file is in their own Drive folder `Downloads`; a name
  already there gets " (2)".
- **If it fails:** after three tries the note says it could not be saved and the file stays in the PC's memory until the
  next start. Open Drive once (it signs in) and download again.
- **Not for other computers:** on a normal computer the helper does not exist and the Desk does not call it at all. It
  calls only in a browser the thin client marked (`?thinclient=1`, kept as `localStorage['thinclient']` and the cookie
  `cloud_thinclient`; see the Web app below). Before 11 December 2026 it tried on every computer, and Chrome asked
  people on office PCs whether the site may reach their local network (owner, 11 December 2026: call it only on thin
  clients).
- **Code:** the helper `integrations/thinclient/rootfs/usr/local/sbin/thinclient-downloads`, the Desk's
  `www/place_holder.html` (block "P190"), the Drive page `integrations/drive/workspace.js` (`saveDownload`).

## The Web app on thin clients (P219; owner, 10 December 2026)

- **What a person sees:** on a thin client only, a **Web** button (a globe) at the end of the applications. It shows a
  separate browser window with the allowed government sites below the Desk bar, like any other app (P231; owner,
  12 December 2026); another app hides it with its pages kept. Pressed again while the window is in front, it opens a
  menu with the sites and **Add a file from Drive…**. Downloads from the sites are saved at once into Drive, Personal, Downloads. Signing out with a download not
  saved yet first shows "Your downloads are not saved yet": Save (preselected), Delete (asked twice), Stay signed in.
- **Not for other computers:** only a browser the thin client marked (`?thinclient=1`) shows the button or calls the
  thin client; Desk App Access (application Web) decides who sees it.
- **Settings and code:** the guide [The Web app on thin clients](thin-client-web.md).
- **The button is there at sign-in** (P263; owner, 15 December 2026, after it showed only after a click on some
  icons). The Desk asks the thin client whether the Web app is available only after the thin client's browser
  extension has handed the page its token (it waits at most five seconds), asks again the moment the token arrives,
  and until the first answer asks every five seconds for a minute (then every 30 seconds). Before, the first question
  went without the token, the thin client refused it, and the next one came 30 seconds later or when the Desk got the
  focus back. When the button appears past the right edge of a full bar, the bar's arrow appears with it.
  Code: `www/place_holder.html` (block "P219": `tokenReady`, `tick`; the strip's arrows: `edges`); tests
  `tests/test_desk_web_app.py` (`WebButtonAtSignIn`).

## The Desk's tab row for every application (P369 step 1; owner, 22, 23 and 24 December 2026)

**Why:** the owner, 22 December 2026: "editor tabbed view we built for TC / pl make it default on pc too", and Admin's
pages (Alerts, Devices, the thin clients) gathered under Admin as tabs instead of each being an application of its own.
The screens were agreed on 23 December 2026 (tables A, B, C and E; the keys of table E as changed on 24 December 2026
with P198). Step 1 is Drive and Admin; the other applications (Mail, Chat, Paperless, the Web app) follow in later
steps, each with its own agreed screens. (Mail, Chat and the business system: steps 3 to 5, below.)

**This changes** (marked in "Files open at once" below): the file tabs were on thin clients only (answer "A",
18 December 2026); they are now on every computer, and a PC no longer opens each file in a new browser tab. Devices,
"Thin clients waiting", "Thin client sessions" and "LocalSend transfers" are no longer applications of their own in the
Desk menu; their pages stay where they are, so links and bookmarks still open them.

**What a person sees** (the agreed screens; texts exactly as agreed):

| Situation | What shows | Choices |
| --- | --- | --- |
| An application with tabs in front (Drive or Admin) | A tab row under the Desk bar; the application's own page is the fixed first tab, with the application's name and no × | Click a tab; × closes a file's tab |
| Drive, a file closed while saving | "Saving… the file closes when it's saved." (unchanged) | Wait |
| Drive, one file more than the limit | "Close a file first: up to 8 files can be open at once." (unchanged; 8 is the setting) | Close a tab |
| A file's tab on a PC | A small button after the name, tooltip "Open in its own window. The file reloads there."; the same as "Open in its own window" on a right-click of the tab | Click it |
| The file is still saving | The button greyed, tooltip "Wait until it's saved, then open it in its own window." | Wait |
| Opened in its own window | The tab leaves the row; the file opens in a new window of the same browser: Drive's own page, without the Desk bar, the file reloaded there | Work there |
| The browser blocked the new window | The row says "The window did not open: the browser blocked it. The file stays here. Allow pop-ups for this site, then try again." | Allow pop-ups; try again |
| The file's own window closed | The file is closed; no tab comes back | — |
| A thin client | No "Open in its own window" (P276: one window) | — |
| Admin in front | Tabs Admin · Alerts · Devices · Thin clients, only those this person may open; Admin opens on the first | Click a tab |
| The owner, Admin in front | One more tab, the last: Weekly report ([the record of administrators](admin-record.md)). Nobody else sees it, and their Desk asks nothing about it | Click it |
| Monday, the owner's report is ready | In the fixed place, until closed: "The weekly report on the administrators is ready. Open it in the Desk." It is the bell's own notice (`portal/report_notice.py`): read in one, read in the other | Open the tab |
| One of Admin's pages did not open (no answer in 20 seconds, an error page, or no page) | "This page did not open. Nothing was changed." and a button "Try again" | Try again |
| A page refuses the person (access removed) | The page's own refusal, as before | — |
| A list inside a page did not load (Devices, Sessions, Thin clients, LocalSend transfers) | "The list did not load. Nothing was changed. Press Refresh to try again." (was "The request failed.") | Refresh |
| Badges | The Admin icon and the Alerts tab: open alerts this person has not seen yet; the Thin clients tab: thin clients waiting for approval; 0 or unknown: no badge; over 99: "99+" | — |
| Going Home or to another application, and back | The tabs as they were, the same tab shown | — |
| Sign-out with unsaved work | The existing sign-out dialog | As before |
| Closing the browser while a file is saving | The browser's own "Leave site?" | Stay or leave |
| Signing in again, or reloading | Nothing reopens | — |
| ~~Ctrl+PageUp / Ctrl+PageDown~~ Ctrl+Tab, with Shift back (25 December 2026) | ~~The next / previous tab, round the end~~ From 28 December 2026: the last two tabs change places, or the tabs' popup (see [the two popups](#the-two-popups-about-and-shortcuts-28-december-2026)) (thin client and Windows client; a PC's browser keeps the key) | — |
| ~~Ctrl+Tab~~ Ctrl + the key above Tab (25 December 2026) | The Desk's applications | — |

**The Admin tab "Thin clients"** (`/thin-clients`), up to three sections, each for those the page it replaces let in:

| Section | What shows | Who |
| --- | --- | --- |
| Thin clients | Every thin client and its desks (a desk right under its PC), status "Waiting for approval", "Online" or "Offline, last seen <time>"; each column sorts (click its heading, again for the other way); ticks filter by status; Approve and Refuse on a waiting one, as on "Thin clients waiting" | System Manager, on a site with the approval service (P234) |
| Sessions | The session log, as on `/thin-client-sessions` (P236) | Its readers (P236's setting) |
| LocalSend transfers | Time, From, To, File, Result, the newest first; empty: "No files sent yet." | System Manager (P311) |

**Workflow:**
1. A person opens Drive: the row shows Drive's tab; each file opened from Drive gets a tab after it (P277's rules, now
   on every computer).
2. On a PC, a file can go to its own window: the button on its tab or "Open in its own window" on a right-click. The
   window shows Drive's own page for the file, without the Desk bar; it opens at the Desk's address with
   `?own_window=1` and the file after the `#`, so Drive's address rule (a visit to Drive's pages goes to the Desk,
   P112) still holds. Closing that window closes the file.
3. An administrator opens Admin: the row shows the tabs this person may open, in the agreed order. Each page is made
   the first time its tab is chosen and then kept while the person goes elsewhere.
4. The badges are read every minute and once the Alerts tab has loaded (the Alerts page marks its alerts seen).

**Rules:**
- Each Admin tab keeps its page's own access rule; the server lists only the tabs the person may open
  (`admin_board/desk.py`), and every call behind a page checks the person again. Desk App Access (P189, application
  "Admin") still applies to the icon. The icon shows when the person may open at least one tab.
- **Websites** is the tab after Thin clients (owner, 28 December 2026: "websites will into admin as a tab"; until then an
  application of its own), for a System Manager as before. `#thin-client-web-sites`, a command to that page and a link in
  another Admin tab open it.
- An application with only its own page shows no row, nor do Mail with one mailbox and Chat with one project and nothing to ask. Admin with one tab still shows its row, as Drive does.
- Nothing about the tabs is kept for the next sign-in or a reload.
- A file in its own window no longer counts against the limit of open files in the Desk; it is a separate page.
- The Admin pages are our own pages at the Desk's address: the Desk reads its keys pressed in them itself when a page has
  not the shared session script (`session.js`), which passes them on.
- Sign-out waits only for pages that answer (another application's page, or one of ours with `session.js`).

**Not decided by the screens, done this way** (to be confirmed by the owner): the column heading "Status" in the Thin clients section; when
the ticks hide every row the list is empty without a text, and "No thin client is waiting." shows only when there is
no thin client at all; an unknown time shows "Offline, last seen —"; when the control server does not answer, the
waiting ones are still listed and the line under the list says "The list did not load. Nothing was changed. Press
Refresh to try again."

**In the code:**
- Desk: `www/place_holder.html`. The shared row (`deskTabs`, block "P369 step 1 ... One tab row for every application
  that has tabs"): each application with tabs registers an owner (`deskTabs.add(id, owner)`: its tabs, what is shown,
  its note, how to step and how to open a link inside it); the row, the × and "Open in its own window" (with its
  right-click menu `#ph-tab-menu`) are drawn there. Drive's owner is P277's block, now on every computer; Admin's is
  the block "Admin with tabs". `show()` and `openIn()` ask `deskTabs` first. `?own_window=1` (`www/place_holder.py`:
  `context.own_window`) hides the Desk bar and the row and shows only Drive's page.
- Admin: `admin_board/desk.py` (`tabs()`, `sections()`, `entries()`), `admin_board/api.py` (`badges`, GET: the
  numbers, `None` where the person may not see them).
- Thin clients tab: `www/thin-clients.html`, `www/thin_clients.py`, `public/thin_client_sessions/thin-clients.js`
  (sorting and filtering between `TL-MODEL-BEGIN` and `-END`); `private_network/waiting.py` (`thin_clients`, GET,
  System Manager; `waiting_count` for the badge); `private_network/thinclient_approval.py` (`thin_client_rows`,
  `pc_of`: a desk is `<PC's name>-d<N>`, P281); `thinclient_sessions/localsend_api.py` (`transfers`, GET, System
  Manager, at most 200, newest first).
- No new setting: the limit of open files is P277's `files_open_max`.
- Tests: `tests/test_desk_tabs.py` (the row, the own window, Admin's tabs, the failure text and the badges, in node
  with a stand-in page), `tests/test_desk_file_tabs.py` (P277), `tests/test_admin_board.py`,
  `tests/test_thinclient_approval.py`, `tests/test_thinclient_sessions.py`.

**Needs a real browser or thin client to test:** the own window and a pop-up blocker; whether a PC's browser and the
thin client's kiosk hand Ctrl+PageUp / Ctrl+PageDown to the page; the failure text for an Admin page (it reads the
page's answer from the browser's navigation timing); the browser's "Leave site?" while a file saves; the right-click
menu; the badges.

**Setup checklist:** nothing to set up. Deploy the ERP image; Drive's script and the editor's start page need no change
(Drive's page already understands "file-tabs").

## Tabs in the business system, Chat and Mail (P369 steps 3 to 5; owner, 22 and 28 December 2026)

**Why:** the owner, 22 December 2026: "i need multiple mail boxes to add as tabs under mail / & multiple chat rooms as tabs
under chat", "let different modules open in different tabs under the same app". 28 December 2026: "better we start with tabs as
projects / with a suggestion to the user (who you think is stuck with one project) to spread rooms over tabs", "the changes
should survive multiple logins across TC and WC", "build the tabs". The same on the thin client, the Windows client and in a
browser.

### Workflow

| Situation | What shows | Choices |
| --- | --- | --- |
| Right-click a link of the left pane, a module in the pane's heading or an application on the framework's start page | "Open in a new tab" | Click it. A plain click opens in the same place, as before |
| As many ERP tabs open as the setting allows | The same row, grey | Close a tab |
| × on an ERP tab with unsaved work | "You have unsaved work in <tab>. If you close now, it will be lost." | "Keep working", "Close anyway" |
| Chat | A tab for each project the person is let into; its rooms down the left | Click a tab |
| Chat, a person with one project, never answered | "Show your rooms as tabs?" in the row | "Pick rooms", "No" |
| Chat, rooms as tabs | "Chat" (everything), then the picked rooms, then "+" | Click, drag to another place, × closes; "+" opens "Pick a room" |
| "Pick a room" | Every room the person is in, with its project; the picked ones ticked | Click a room; a click beside the list or Esc closes it |
| The name's menu | "Chat tabs": "Projects", "Rooms" | Changes it at any time |
| Mail, more than one mailbox | A tab for each mailbox, the own one first | Click a tab |
| Mail, one mailbox | No row | |
| Unread | A number on the tab of the project, room or mailbox; the icon in the bar shows the sum | |

Ctrl+Tab and its popup move between these tabs as between all others.

### Logic

- **Projects are the start for everybody** (28 December 2026: replaces "all is in single tab in the beginning" of the same day).
  Head office people get a tab for each project they are let into and one for the office. Only somebody the server knows to be
  restricted to one project is asked about rooms, once; an answer, or a choice in the name's menu, ends the question for good.
- **The choice, the picked rooms, their order and the answer belong to the person** and are kept on the server, never in the
  browser. A change is sent again every 15 seconds until the server has it. Another client reads them when it starts, and when
  Chat comes to the front and the last look is a minute old.
- **A room, project or mailbox that is taken away** leaves the row by itself. A list that is not finished closes nothing.
- **One chat page and one mail page.** A tab only tells the page what to show, so a text or mail being written stays. When
  the page stays where it is (unsaved work there), the tab goes back too.
- **The row stands still under the hand:** a new number is written into it, and it is built anew only when a tab, a name or a
  question changed; the keyboard focus and the scrolled place stay. While a mouse button is down on it or a tab is dragged it waits,
  at most 10 seconds after the last sign of the mouse. The same for the list "Pick a room".
- **Chat is told nothing while another application is in front:** a room that opens there would count as read.
- **ERP tabs** are not kept: a sign-out or a reload closes them. A link from elsewhere opens in the application's own page.
  Only addresses of the business system get the row; every other link keeps the browser's own menu.
- **The question at the ×** is the one the Windows client asks at its own end. Whether there is unsaved work is the form's own
  answer, the one behind the browser's "Leave site?".
- Names come from other servers and are written as text only.

### Code

- `www/place_holder.html`: blocks "P369 step 3" (the business system) and "P369 steps 4 and 5" (`pageTabs`, Mail, Chat), all in the
  shared row `deskTabs`. The module names carry their address from `public/module-header-20261115.js` (`data-uf-path`).
- Kept for the person: `chat_rooms.desk_tabs.get` and `chat_rooms.desk_tabs.save_chat`.
- Setting: `erp_tabs_max` in **Desk File Tab Settings** (see "Files open at once").
- The messages, each only between the Desk and the application's own frame at its own address:

| Direction | Message | Meaning |
| --- | --- | --- |
| Desk → page | `{source:'cloud-desk', type:'tabs?'}` | send your list |
| Desk → page | `{source:'cloud-desk', type:'tab', round, kind, id}` | show this: `project`, `room`, `all` (Chat), `mailbox` (Mail) |
| page → Desk | `{source:'cloud-session', type:'tabs', ready, round, current, projects, rooms}` or `mailboxes` | the whole list, at every change, at most once a second. `round` is the last one carried out; `current` counts only with the Desk's latest round |
| Chat → Desk | `{source:'cloud-session', type:'call', id, room, name, direct, left, window}` | a call waits for this person's answer. `left`: milliseconds until its ringing ends, 1 to 600000; `window`: Chat shows its own window for it |
| Chat → Desk | `{source:'cloud-session', type:'call-end', id}` | it waits no longer |
| Desk → Chat | `{source:'cloud-desk', type:'call-join', id}`, `call-decline` | the button pressed in the Desk's message; an unknown id does nothing |

  Limits at the Desk: 20 calls, a name one line of 80 characters. 200 projects, 1000 rooms, 100 mailboxes, 50 picked rooms; an id 255 characters, a name 200.
- **The hidden Chat keeps its size** (31 December 2026): on computers the Desk loads Chat unseen a few seconds after it opens. Its frame is laid out but invisible, and neither keyboard, mouse nor screen reader reaches it. Chat's page cannot ask for the keyboard itself (our module, `window.focus`); the Desk gives Chat the keyboard when it is opened. The other applications are not laid out while hidden, as before.
- A call: `DESK-CALL` in `place_holder.html`. Chat says when a call begins and ends; the Desk asks nothing. Test: `tests/test_desk_call_notice.py`.
- Tests: `tests/test_desk_page_tabs.py` (the whole page in a headless browser, with stand-ins for Chat, Mail and the ERP).

**Needs the test site:** the real chat page, webmail and ERP together, and a thin client.

### Setup checklist

Nothing to set up. Change `erp_tabs_max` if the computers have little memory.

## Files open at once: the file tabs (P277; owner, 16 December 2026)

**Why:** a second file opened in the editor covered the first one, and the only way back was to close it (owner,
16 December 2026).

**Changed by the owner, 20 December 2026** ("ALL GOES INTO THIS BUILD. I NEED IT TODAY"; thin clients only, as
before). This replaces, from the 16 December 2026 agreement below: "one file open: no tab row", the ▦ tab and its
tiles, the limit's default of 4, and Alt+PageUp / Alt+PageDown ("these both will change with my present request
Ctrl+Pg.up/down"):

| Situation | What shows | Choices |
| --- | --- | --- |
| Drive in front | Tab row under the Desk bar: **Drive** (always first, cannot be closed) · file name · file name… | Click a tab to switch; × closes that file |
| A file opened from Drive | A new tab after Drive (and after the files already open); Drive's tab stays Drive | — |
| Another file opened | Another tab | — |
| Closing a file with changes still saving | "Saving… the file closes when it's saved." (unchanged) | Wait |
| One file more than the limit (default **8**; Drive's tab does not count) | "Close a file first: up to 8 files can be open at once." (only the number changed; it is the setting's) | Close a tab |
| Ctrl+Tab, with Shift back (25 December 2026) | ~~The next / previous tab~~ The tab used before, or the tabs' popup (28 December 2026); Ctrl+PageUp / Ctrl+PageDown are the editor's own again | — |
| ~~Ctrl+PageUp / Ctrl+PageDown~~ (replaced 25 December 2026) | The previous / next tab: Drive, then the files, round the end; from the Desk, from Drive and from the editor (every editor, by its start page; in spreadsheets the tab switch wins over ONLYOFFICE's own Ctrl+PageUp / Ctrl+PageDown) | — |

Alt+PageUp / Alt+PageDown no longer do anything in the Desk or the editor's start page; in spreadsheets they go back to
ONLYOFFICE's own sheet keys with the "Visible cells" add-on's own change (branch p275/sheet-keys-1220; until it ships
the add-on still sends them as a `file-tab` message). The thin client's Web app uses Ctrl+PageUp / Ctrl+PageDown for
its own tabs too. The editor takes Ctrl+PageUp / Ctrl+PageDown only on a thin client: Drive's page tells each
editor frame `{source:'cloud-desk-tabs', on:true}` once the Desk said "file-tabs" (and again when the frame loads); on
a PC the keys stay ONLYOFFICE's and the browser's, as before. The row now shows whenever Drive is the application in front, even with no file
open (Drive's tab alone): "always there" (the owner's words). Drive's own page is never turned into a file's page any
more: a file opened from it always gets a page of its own.
**Replaced on 25 December 2026** (P198): the Desk and the editor take these keys no more; tabs are on Ctrl+Tab, see
["The Desk's keys"](#the-desks-keys-the-menu-the-command-box-and-links-p198-third-build).


**Where:** on every computer since P369 step 1 (owner, 22 December 2026: "editor tabbed view we built for TC / pl make it default on pc too"; see "The Desk's tab row for every application" above). ~~On thin clients only (owner, 18 December 2026, answer "A": "tabbed editor i asked only in thinstation. looks like miscommunication. on OS browser dont need it").~~ *Replaced* 22 December 2026. ~~The same on a PC and on a thin
client.~~ (16 December 2026; *replaced* 18 December 2026 by the owner's correction: the file tabs were meant for the
thin client only.) A thin client is the browser the Desk knows by its mark (P219: opened once with `?thinclient=1`,
kept in that browser), the same mark the Web button uses; no new mark. Everything below, from the table to the
keys, is the thin client's.

~~**On a PC** (any other browser): no tab row, no new text. Each file Drive opens from its page in the
Desk goes to a new browser tab, at Drive's own address for that file; Drive's page in the Desk stays where it was,
and the browser's own tabs do the switching. Ctrl+PageUp / Ctrl+PageDown do nothing in the Desk. A file Drive asks to
open in a new window (the editor's Open dialog, its "Files changed recently", Drive's "Recent" list in its left pane
(P268), a link) opens in a new browser tab, as before P277. If the browser blocks the new tab anyway, the file opens in
Drive's page in the Desk, as before P277.
How: when Drive's page says it is ready, the Desk tells it once "new-tabs"; Drive then opens the new tab itself, in
the router's check that runs on the person's click, so a pop-up blocker lets it through (a tab opened by the Desk
after a round of messages could be blocked). Nothing waits: Drive asks the Desk nothing.~~ *Replaced* by P369 step 1
(22 December 2026): a PC has the same file tabs, and "Open in its own window" on a file's tab. Drive's page still
understands "new-tabs" (an older Desk), but the Desk no longer sends it.

**What a person sees on a thin client** (the agreed table, owner: "agreed, go", 16 December 2026; *replaced in part* on 20 December 2026, see above):

| Situation | What shows | Choices |
| --- | --- | --- |
| One file open | No tab row | — |
| Two or more files open | Tab row under the Desk bar: ▦ · file name · file name… | Click a tab to switch; × closes that file |
| ▦ tab | Every open file as a tile with its name | Click a tile to open that file |
| Closing a file with changes still saving | "Saving… the file closes when it's saved." | Wait |
| Alt+PageUp / Alt+PageDown | Moves between the file tabs | — |

Added by the owner on #405 (16 December 2026, agreed with default 4):

| Situation | What shows | Choices |
| --- | --- | --- |
| Opening one more file while the most files allowed are open (4 unless the admin set another number) | The file does not open; the tab row says "Close a file first: up to 4 files can be open at once." (the number is the setting's) | Close a tab, then open the file again |

Screen readers also hear two labels that are not shown: "Open files" (the ▦ tab and the row) and "Close <file name>"
(the ×); agreed by the owner on #405 (16 December 2026).

**Workflow:**
1. The person opens a file in Drive as before. It opens in Drive's page; no tab row.
2. From inside that file (the editor's Open dialog and its "Files changed recently", P275, Drive's "Recent" list in its
   left pane, P268, or any other way Drive
   opens a file, also where Drive would open it in a new browser window) they open a second file. It opens in a page
   of its own (a file asked for by Drive's link `/f/<id>` gets its tab once Drive has opened it and its name is
   known); the first stays open, with its editor alive. The tab row appears under the
   Desk bar: ▦, then the files in the order they were opened, the shown one marked.
3. A click on a file's tab, or Alt+PageUp / Alt+PageDown (previous / next, round the end), shows that file. The keys
   work with the focus on the Desk itself, in Drive, and in the editor (in spreadsheets sent by the editor add-on of
   P275, in the other editors by the editor's start page).
4. ▦ shows every open file as a tile with its name; a click on a tile shows that file.
5. × closes that file. If its changes are still being saved, the row says "Saving… the file closes when it's saved."
   and the file closes as soon as they are saved; the person can go on working meanwhile. The tab to its right (or
   else its left) is shown in its place. With one file left, the row goes.
6. A file closed from inside its editor (the editor's own ✕) goes back to the place in Drive it came from, as before.
7. Opening a file that is already open shows its tab; it is never opened twice.
8. Links and search results that open a file from the Desk open it as a tab; a link to a folder shows Drive's own
   page for browsing.

**Rules:**
- Each open file keeps its own page (and its own editor) while another is shown, so going back to it is instant and
  loses nothing. Drive's page that opened the first file becomes that file's page; a new page for browsing Drive is
  made only when it is needed (a link to a folder, the thin client's downloads, or after the last file closes in its
  own page, when that page simply becomes the browsing page again).
- A file is closed only when the editor says its changes are saved (ONLYOFFICE's own "document state"; the text editor's
  Save button). For the text editor, × presses its Save first. For ONLYOFFICE "saved" means every change has reached
  the editor's server; the server then writes the file to Drive within seconds, as when any file is closed.
- The tab row exists only while Drive is the application in front.
- Sign-out asks every open file's page for unsaved work and signs each one out, as for every application.
- Drive's notifications reach the Inbox as before: while no page is left for browsing, the first file's page answers.
- At most `files_open_max` files are open at once (default 8 since 20 December 2026, was 4; range 2 to 12; Drive's own tab does not count). One more, from anywhere (inside a file,
  the Open dialog, a Desk link, Drive's list), is refused: the file does not open and the row shows the agreed text
  until a file is closed or another tab is chosen. A file already open is still shown. Counted: every open file,
  also one asked for by a link that Drive is still opening.

**Memory:** every open file holds a Drive page and an editor. Measured on the test site (P277's pull request #405):
about 0.8 GB for the Desk with one file, and 35 to 80 MB for each further empty file; real workbooks hold more. Hence
the limit, default 4 (owner, 16 December 2026), for 4 GB thin clients.

**In the code:**
- Desk: `www/place_holder.html`, block "P277", run only when `thinClient` is set (P219's mark): the model `fileTabsModel()` (between `P277-MODEL-BEGIN` and `-END`:
  which page holds which file, what is shown, what Drive is told) and its glue (`fileTabs`, `paint`, `run`); the
  markup `#ph-filetabs` (the row) and `#ph-filetiles` (the ▦ tiles); `show()` and `openIn()` ask `fileTabs` first.
  ~~On a PC `fileTabs` stays `null` and the block's last part only tells Drive's page "new-tabs" when it is ready.~~
  Since P369 step 1 the block runs on every computer (not in a file's own window) and draws through the shared row.
- Drive: `integrations/drive/workspace.js`, block "P277": reports what the page shows, asks the Desk before a file
  opens (through ownCloud Web's router, `beforeEach`; the first page the router shows is never held back; without an
  answer in two seconds the file opens in place), passes on the keys pressed in Drive and the editor's saving state.
  After "new-tabs" (a PC) the same `beforeEach` opens the file in a new browser tab (`newTab`: `window.open` to
  Drive's address for the file, then the new tab's `opener` is cut) and keeps the page where it was; if the browser
  gives no tab back (blocked), the file opens in place. The keys are left alone. The script's file name changes with
  it (`workspace-20261220-erp.js`, joined with P268 for the build of 20 December 2026).
- Editor: `integrations/onlyoffice/editor-wopi.ejs` (`onDocumentStateChange`, always on) tells Drive when changes are
  saving; `cloudFileTabKeys` sends Ctrl+PageUp / Ctrl+PageDown (Alt+PageUp / Alt+PageDown until 20 December 2026) to
  the Desk from every editor, spreadsheets too (the "Visible cells" add-on's `scripts/sheetkeys.js` no longer takes
  them, P275), on thin clients only, and Ctrl+Tab from every editor (Alt+Tab until 24 December 2026; see "Ctrl+Tab
  between the Desk's applications").
- Messages (all `postMessage`, each side checks the other's origin and that the sender is one of its own frames):

| From → to | Message | Meaning |
| --- | --- | --- |
| Drive → Desk | `{source:'cloud-session', type:'file', open, path, at, saving}` | what the page shows (a file in an editor, or the place `at`) and whether its changes are saving |
| Drive → Desk | `{source:'cloud-session', type:'open-file', path}` | a file is about to open in this page |
| Drive → Desk | `{source:'cloud-session', type:'open-file', path, link:true}` | a file (an editor address or Drive's link `/f/<id>`) asked for in a new window: it gets a tab, never opens in the asking page |
| Drive → Desk | the same with `path` `/f/<id>?details=versions` | a file's versions, asked for in its editor (P61, 31 December 2026): shown in Drive's own tab, no file tab is made and the file stays open. Only exactly this may follow the id; anything else is dropped |
| Desk → Drive | `{source:'cloud-desk', type:'open-here' \| 'open-elsewhere', path}` | the answer: open it here, or not (shown elsewhere) |
| Desk → Drive | `{source:'cloud-desk', type:'file-tabs'}` | the Desk keeps file tabs (every computer since P369 step 1; sent when Drive says it is ready); until then Drive holds nothing back |
| ~~Desk → Drive~~ | ~~`{source:'cloud-desk', type:'new-tabs'}`~~ | ~~a PC: open each file in a new browser tab~~; no longer sent since P369 step 1 (Drive still understands it; ignored after `file-tabs`) |
| Desk → Drive | `{source:'cloud-desk', type:'leave-file'}` / `'save-now'` | go back from a file already open elsewhere / save the text editor before closing |
| Editor → Drive | `{source:'cloud-editor-ui', type:'saving', value}` | changes are saving (true) or saved (false) |
| Editor → Drive | `{source:'cloud-editor-ui', type:'versions'}` | "Version history" was pressed and everything is saved; it names no file, Drive takes that from its own address |
| Editor → Desk (to `window.top`; spreadsheets: P275's add-on; other editors: the start page) | `{source:'cloud-editor-keys', type:'file-tab', step: -1 \| 1}` | Ctrl+PageUp (-1) / Ctrl+PageDown (1) pressed in the editor (Alt+PageUp / Alt+PageDown until 20 December 2026); the Desk takes it only from a window inside the Drive page that is shown |
| Drive → Desk | `{source:'cloud-session', type:'file-tab', step}` | the same keys pressed in Drive's own page |

- **Setting** (Single doctype **Desk File Tab Settings**, System Manager, changes kept in the record's versions: who,
  what, when; rules in `portal/file_tabs.py`, read by `www/place_holder.py` into `#ph-filetab-data`; a save out of
  range is refused with `file_tabs_setting_out_of_range`, a value that is not a whole number with
  `file_tabs_setting_not_a_number`; a stored value out of range falls back to the default):

| Setting | Default | Range | Meaning |
|---|---|---|---|
| Files open at once (at most) (`files_open_max`) | 8 (owner, 20 December 2026; was 4) | 2 to 12, refused on save | How many files a person can have open at once in the Desk. One more is refused: the tab row says "Close a file first: up to <n> files can be open at once." and the file does not open. Why 4: every open file keeps its own Drive page and editor in the browser, and a 4 GB thin client is the tight case (owner, 16 December 2026) |
| ERP tabs open at once (at most) (`erp_tabs_max`) | 8 (as for files) | 2 to 12, refused on save | How many tabs opened with "Open in a new tab" a person can have at once, all applications of the business system together; an application's own page does not count. At the limit the menu row is grey. Each tab is a whole page with its own connection |

- Tests: `tests/test_desk_file_tabs.py` (the model in node, Drive's half in node with a stand-in router, the rest as
  text).

**Setup checklist:** nothing to set up (`bench migrate` creates **Desk File Tab Settings**; 8 files unless the admin
changes it; a value an admin already saved stays as saved). Deploy the Desk (ERP image), Drive's script (its new file name in
`web-with-picker.json`) and the editor's start page together; any of them alone behaves as before.

## Switching between the Desk's applications (P277, P198; thin client and Windows client)

**The key is replaced (owner, 25 December 2026, P198):** Ctrl + the key above Tab, by its place, with Shift one back; Ctrl+Tab is
for tabs now. The strip, its order and the "Web" window below stay; "User", the person's menu, is its last stop. All keys: ["The Desk's keys"](#the-desks-keys-the-menu-the-command-box-and-links-p198-third-build).
Where this section says Ctrl+Tab, read the new key.
**The popups are replaced (owner, 28 December 2026):** see [the two popups](#the-two-popups-about-and-shortcuts-28-december-2026). The order and
the "Web" window (now called "Browser") below stay.

**Why:** on a thin client the Desk is the whole screen, and the person moves between Mail, Chat, Drive, the business
system and the other applications of the Desk bar many times a day.

**Logic:** the switcher came with Alt+Tab (owner, 20 December 2026). From 24 December 2026 it is Ctrl+Tab (owner,
P198: "yes, go" to the keys shared by the Windows client and the thin client, after "three key is clumsy /
ctrl+tab?"): the Windows client leaves Alt+Tab to Windows, and both clients use the same keys. **Replaced:** Alt+Tab
no longer opens the strip on a thin client. The shared keys:

| Keys | Does | Since |
| --- | --- | --- |
| ~~Ctrl+Tab~~ | ~~Switches between the Desk's applications~~ | 24 December 2026; replaced 25 December 2026 |
| ~~Ctrl+PageDown / Ctrl+PageUp~~ | ~~The next / previous tab (Drive and its files; the Web window's tabs)~~ | 20 December 2026; replaced 25 December 2026 |
| Alt+PageDown / Alt+PageUp | The next / previous sheet in the spreadsheet editor (ONLYOFFICE's own; the "Visible cells" add-on's `sheetkeys.js` leaves them to it) | 20 December 2026, unchanged |
| Alt+Home | Back to the Desk | unchanged; since 28 December 2026 also Alt + the key above Tab |

The editor's own use of these keys (checked 24 December 2026 in ONLYOFFICE's keyboard help for the document,
spreadsheet and presentation editors): Ctrl+Tab and Ctrl+Shift+Tab are listed only as "switch to the next / previous
tab" (the browser's tabs online, the file tabs of the desktop app), so taking them costs the editor nothing. Alt+Home
is not used. Alt+PageDown / Alt+PageUp are the next / previous sheet in spreadsheets and the next / previous page (and
the lower / upper header) in documents.

| Situation | What shows | Choices |
| --- | --- | --- |
| Ctrl held, Tab pressed | A strip in the middle of the screen: each application's icon and name, most recently used first, the chosen one marked | Tab: next (round the end); let go of Ctrl: switch to the chosen one; Escape: close without switching |
| A quick Ctrl+Tab (Ctrl let go at once) | No strip (it shows only after 150 ms) | Swaps the two most recent applications |
| From Home | The first Tab picks the most recent application | — |
| With Shift (25 December 2026; ~~there is no step back~~) | One application back | — |
| Alt+Tab | Nothing on a thin client; Windows' own in the Windows client | — |
| On a PC | Nothing: the browser's own Ctrl+Tab, the computer's own Alt+Tab | — |

- The list holds every application of the Desk bar that opens inside the Desk (Mail and Chat included), most recently
  shown first; applications not used yet follow in the bar's order. The Calculator is always in it, after them until
  it is first used (see "The Desk bar's clock, volume and calculator").
- **Web** (P219's window) is in the list while its window is open (`/web/status` `open`). Choosing it shows the window
  as the bar's "Web" button does (`POST /web/show {top}`, the same code). Ctrl+Tab pressed in the Web window (the Web
  extension's `keys.js`): the thin client hides the window, gives the Desk the keyboard with Ctrl still held and raises
  `/web/status` `switched` by one (image of 20 December 2026; the key changes with the thin-client update after
  24 December 2026). The Desk notices on its next status read (at once when it gets the focus) or on the next key that
  reaches it: Web is no longer in front, and the strip opens with Web as the most recent, so letting go of Ctrl lands
  on the application before it. If Ctrl was let go before the Desk noticed, the strip switches by itself after 3
  seconds or at the first mouse move without Ctrl; Escape there shows the Web window again.
- An application in a frame has the keyboard, so its page passes Ctrl+Tab and the release of Ctrl to the Desk:
  `{source:'cloud-desk-keys', type:'app-switch', key:'ctrl-tab' | 'ctrl-up'}` to `window.top`. Sent by
  Drive (`integrations/drive/workspace.js`, after the Desk's "file-tabs", so thin clients only), Mail
  (`overlay/components/cloud-session-guard.tsx`), Chat (`web-module/index.js`), Documents (`cloud_session/session.js`),
  the business system (`public/session.js`) and the editor (`editor-wopi.ejs`, every editor; the release of Ctrl after
  a Ctrl+Tab is kept from ONLYOFFICE). The Desk takes it only from a window inside one of its own frames; the older
  `key:'tab' | 'alt-up'` (Alt+Tab, sent by pages not yet updated) is ignored. Once the strip shows it takes the
  keyboard, so the next keys reach the Desk itself.
- **How it reaches people:** the Desk page and the business system's script with the ERP release (the script's address
  carries `?v=20261224-p198`); Drive's script (`workspace-20261231-erp.js` since 31 December 2026), Mail, Chat, Documents and the editor with
  their own releases; the Web window with the thin-client update. Until an application's release is out, Ctrl+Tab
  pressed inside it does nothing; it works from the Desk bar and the other applications.
- **Needs a real thin client to test:** Chromium in the Desk's kiosk (full screen) hands Ctrl+Tab to the page before
  using it itself, as it does Ctrl+PageDown; in the Web window (`--app`) it keeps no key.
- Code: `www/place_holder.html`, the model `appSwitchModel()` (between `P277-SWITCH-BEGIN` and `-END`) and its glue
  (`stepSwitch`, `finishSwitch`, `#ph-switcher`), run only when `thinClient` is set. Tests:
  `tests/test_desk_app_switch.py`. No setting.

## The name and the time over the Desk (P198, fourth build)

**State:** built 27 December 2026, **on** by default. 28 December 2026: fewer lines, faint (owner, from new pictures); until then at the middle strength; on no server yet. Tried in a headless browser only.

**Why:** a photo of the screen taken with a phone cannot be prevented. It then shows whose screen it was, and when: "Ravi Kumar · 27 Dec 2026 · 14:30".

**Which name.** The one in the person's active Employee record, which only HR changes. For an account without one it is the mail
address and nothing else, 60 characters at most (owner, 28 December 2026). This replaces the name with the sign-in name beside it, "Ravi Kumar (ravi)",
of 27 December. Nobody can type another name into an account ([reading for people from outside](outside-access.md), section 2).

**What it does.** The line is repeated at a slant over the whole Desk: Home, every application, boxes, menus, the command box, a video or a file on
the whole screen, and a file in its own window; on each screen where a Desk is open. It takes no click and no key, is not read out, not found by a
search and not selected, and is never printed. Dark letters with a light edge, so it shows on light and on dark pages. It goes on every minute
without loading anything; the time is the server's, shown in the computer's time zone.

**In a narrow window** (a phone, a PC at 200 percent) one whole name can always be read (28 December 2026): where none stands whole in the window, the picture is
shifted so that a name stands in the middle; a line that does not fit so stands in two lines, the name above the date and time; only when these do not fit
either, the letters get smaller. A usual PC window stays as it is (`nameFit`).

**When it starts:** with the release that carries it, nobody has to switch it on; an open Desk shows it when it is loaded again. **Who can switch
it off or change its strength:** only the owner (owner, 27 December 2026: it protects the owner's data), in **Desk Web Settings**, "Name on the screen".
An administrator's save that would change it is refused whole, with "Only the owner can change this security setting." (`owner_only`); their other
settings on that page save as before. Changes are in the page's history (who, when, from what to what) and take a reload of the Desk.

| Setting | Default | Allowed |
| --- | --- | --- |
| `name_on_screen` | on | off, on |
| `name_on_screen_strength` | 1 (2 until 28 December 2026; a stored 2 that nobody chose, also one that an update filled in, becomes 1 at the update, `portal/patches/name_strength.py`) | 1 faint, 2 middle, 3 strong; else `web_setting_out_of_range`, `web_setting_not_a_number` |

Both: the owner only, else `owner_only`.

**Over the outside window.** It lies above the Desk, so the client draws the same line over it, in a layer of its own above the pages: a website can neither read nor
remove it, and no click goes to it. It stands over the client's own pages in that window too, and not on printouts. The **Windows client** gets the values from the Desk
when it opens (`desktopClient.web.mark({name, strength, now})`, `null` while it is off; an older client without that call shows nothing there). The **thin client** asks the ERP with the Work
session's ticket (`web_sites_api.mark_for_pc`) and gets the name of the ticket's own person only; nothing is written down. For somebody without an Employee record it takes the sign-in name of their newest sign-in,
so both windows show the same.

**What it does not cover:**
- ~~The Web window with the outside websites~~: covered since 27 December 2026 (owner), see below. The Windows client's own boxes (the find bar, "Choose what to share") are not.
- **Windows of their own** that an application opens (a print view, a sign-in), the browser's print preview and file box, an open choice list.
- **Our applications opened without the Desk**, in a browser of any computer.
- **An ordinary browser:** a person who knows the developer tools can take it away there. The two clients have none.
- It names who was signed in, not who held the phone.

**Code:** `www/place_holder.html` (`NAME-ON-SCREEN`), `portal/web_app.py` (`NAME_SETTINGS`, `name_for_desk`, `check_owner`). **Tests:** `tests/test_desk_notices_name.py`, `tests/test_desk_web_app.py`.

## The last copy without a connection (29 December 2026)

The home page gives the client the last-read Inbox and tasks, to be read when the connection is gone. The client shows them; the Desk only hands them over.

| Where the Desk runs | What happens |
|---|---|
| Windows client | `desktopClient.keepOffline(inbox, tasks)` after each reading of the Inbox (24 December 2026) |
| Thin client that names `offline-1229` in `can` | The same lines as a message of the Desk's window: `{source: "desk", type: "keep-offline", inbox, tasks}` (owner, 29 December 2026: "whatever is done at one place, also changes in the other") |
| An older thin client, a plain browser | Nothing is asked and nothing is sent |

- **Which lines:** the server names them (`team_tasks/offline_copy.py`: no pay, no amounts); each is `{title, detail}`, the words of the home page, at most 200 characters.
- **Two empty lists clear the copy:** when the Desk opens on a thin client, and at the sign-out. An answer that comes after the sign-out is not sent. A session that ends elsewhere: the thin client clears it itself with the Work session.
- **The word comes after the first reading:** the Inbox is read once more, once.
- **Code:** `public/team_tasks/inbox.js`: `keeps`, `hand`, `keepCopy`, `thinWord`. **Test:** `tests/test_desk_last_copy.py`. No setting, nothing to set up.

## The two popups, About and Shortcuts (28 December 2026)

**State:** built 28 December 2026, on no server yet. Tried in a headless browser with stand-ins for both programs, not in the real ones.

| Situation (thin client and Windows client) | What happens |
| --- | --- |
| Ctrl + the key above Tab, let go at once | The last two applications change places at once, no popup |
| The same with Ctrl held | The applications' popup, above the middle of the screen |
| Ctrl+Tab, quick or held | The same with the tabs of the application in front, the most recently used first; the popup below the middle, its tabs side by side as tiles like the applications (the application's picture, the name beneath in up to two lines). In the Windows client's Browser: its tabs |
| In a popup, Ctrl held | The same key or the arrows move; Enter or a click opens; letting go of Ctrl opens the marked one; Escape or a click beside it closes it |
| Enter or Escape held down | The page that comes in front gets nothing of it: it has the keyboard when the key is let go, however long that takes. Where the release may never be seen (the key was pressed in the small window over a thin client's Browser, or a program told it), 1.2 seconds without a repeat end it; a new press in a box or menu of the Desk ends it at once and counts. Our own pages also do nothing at an Enter that was pressed elsewhere and is still down (`deskPopped` in the shared block of keys) |
| An arrow, Enter, Tab or Escape right after the popup's key, before the Desk has the keyboard | Never for the page behind: the arrows and Escape are for the popup, Enter and Tab do nothing. The page has them again when nothing opened (`keys-free`), or after 1.5 seconds |
| Command box, menu, About, Shortcuts or a popup while the Browser is in front | Windows client that names `over-web`: they lie over the website, which stays drawn. A thin client that names `over-1228`: the two popups, the command box and the menu stand in one small window above its Browser, which stays drawn; About and Shortcuts not. Any older one: the website goes away meanwhile, as before |

- Never both popups at once. "Web" is called **"Browser"** wherever a person reads it.
- **The menu under the name:** "About", "Shortcuts", "Minimise" (only a Windows client that names `put-away`), "Lock", "Sign out", on a thin client "Switch off". ~~"Commands"~~ is gone
  (owner); the command box stays on Alt+Space. **In a plain browser nothing opens the command box any more:** that key belongs to the computer there.
- **About** in two parts: "Frappe applications" with ERPNext first; "Other applications" with six of them, and the rest behind "More", in a column to the
  right that never makes the box higher. Below stand our own name, version and the link to the source, which the licences ask for. Beneath our name: "Thin client v1.14" or "Windows client 0.9.3",
  whichever the Desk runs in; in an ordinary browser nothing. No Close button: a click anywhere or Escape closes it.
- **Shortcuts** lists the keys by application, only those that work on this computer. **One list:** `portal/shortcuts.json` (its form: `portal/shortcuts.py`). A key is added there with the code that
  handles it: `tests/test_desk_shortcuts.py` reads the sources it names and fails for a key in neither part of the list. Not read by it: ONLYOFFICE's own keys and those of Mail, Chat and Drive.
  The agreed lines for those (29 December 2026) stand under `waiting` in the list and are not shown: each moves to its application once its key was pressed there, on that client, and worked.
  `needs` holds a word for one client: Find, Print, larger, smaller and usual size show on a thin client only when it names `keys-1229` (an older stick does not do them), on Windows always (owner, 29 December 2026).
  "Print" stands under "Desk", because websites in the Browser do not print. Every line of the Windows client is pressed in its own checks (`app_keys` and others in `integrations/desktop-client/app/tests/e2e/check.py`)

| Rule | Who decided, why |
| --- | --- |
| A quick press swaps without a popup; arrows and Enter; Ctrl+Tab the same; two places on the screen | Owner, 28 December 2026: "its taking so much time and its failing its purpose" |
| The tabs side by side, like the applications | Owner, 29 December 2026: "make it look like how ctrl+` shows"; replaces the list of 28 December |
| No flip to the Desk over the Browser | Owner, 28 December 2026: "a bit surprising and unpolished" |
| ~~About in three parts~~, no Close button, "Commands" goes, "Shortcuts" comes | Owner, 28 December 2026 |
| About: ERPNext stands under "Frappe applications", the client's version beneath our own name; the part at the top is gone | Owner, 29 December 2026; replaces "1st will show erpnext ver & wc ver" of 28 December |
| A release is told by the program ("ctrl-up"); once told, none is guessed by the time. Without it for 5 seconds the marked one opens | Design |

**Code:** `www/place_holder.html`: `deskKeys.press`, `up`, `host` (the Windows client's words) and `thin` (the thin client's), `takeKeys`, `holdOn`, `stepSwitch`, `stepTabs`, `lay`, `shortcutsHere`.
**Tests:** `tests/test_desk_popups.py`, `test_desk_over_web.py`, `test_desk_shortcuts.py`. **Setting it up:** nothing. The server's Desk page goes out before the two programs; each new part shows
only when the program names it (`over-web`, `put-away`, `keys-1228`, `over-1228`, `keys-1229`).

**The small window on a thin client.** The Desk asks with `{type:'thinclient-over-ask', id, on:true, box}` (the box in the page's pixels) and opens one empty window only after
`{type:'thinclient-over', id, ok:true}`; no answer within 2.5 seconds or another one, no window, or one without the keyboard a second later: the Browser goes away meanwhile. All of it is decided about 3.75 seconds after
the key at the latest: the thin client keeps typed keys from the website for 4 seconds. What was typed between Alt+Space and the command box comes as `{source:'thinclient', type:'typed', text}`
and is put before what stands in the box by then: plain text, 100 characters at most, it only searches; without the box it is dropped and kept nowhere (`deskKeys.typed`).
The thin client sends it once for each box its `commands` opened, also empty; a second one is ignored. Until it has come, an Enter waits for it and then runs the first
hit for the whole text. That wait ends once, 500 ms after the first Enter: the Enter that waited does nothing, the box stays open, and the next Enter counts at once, because the text may
never come. If the choice was moved before the text came, the search starts anew on the first line and an Enter
pressed before is dropped; Enter then does nothing for another 500 ms, unless an arrow or a letter comes first. A click does not wait. The window holds a picture of the box, names as text, and
no script; it is given no way back to the Desk. A key or a click there is done to the same line of the box in the page, and to nothing else. It ends with the box (`on:false`),
and when the thin client closes it, that is cancel. A quick press opens none. While a helper sees the screen it is not used. Code: `layThin`, `smallDraw`; test: `SmallWindow` in
`tests/test_desk_over_web.py`, with a stand-in for the thin client.

## When a new sign-in is needed (P198, 29 December 2026)

Mail, Chat, Drive and the documents rely on the sign-in service's session. The business system has a session of its own, which can go on after that one.

**Workflow:**
1. The person opens Mail, Chat, Drive or the documents. The Desk asks the sign-in service silently and opens it. Nothing is seen of the question.
2. Nobody is signed in there any more: the application is not opened. The bar at the bottom says "Your sign-in expired while this page was idle. Copy any
   unsaved text, then reload to continue." The business system and what is already open stay as they are.
3. **Reload** leads through the sign-in and back to the application that was wanted.

**Logic:**
- Asked before one of the four is opened, and when the person comes back to one; not again for ten minutes after a yes. No clock asks.
- Signed out is: the sign-in service's own `login_required`, or a page of its own instead of an answer while it can be reached. That page means that it
  refuses this person (a block, a pass that ended); Reload then shows its sentence in the whole window. The question is Mail's, so the second kind
  counts only for a person who has Mail, and not after a Reload that came back.
- No network, no answer in four seconds or any other error: the application opens as always, no bar, and nobody is asked again for a minute.
- **Reload** asks the applications about unsaved work first. With some, the question of the sign-out shows, and its "Sign out anyway" signs out.
- **Another person's account:** Mail, Chat, Drive and the documents tell the Desk who is signed in there. If that is not the person of the Desk, the same bar
  shows when the application is in front, and Reload signs out of everything: only that ends the other person's session. A name that is not known is
  not compared.
- Mail and Chat, loaded behind the others for their numbers, wait for the same answer; nobody is told there.
- An application that is open comes to the front also with the bar shown.
- Mail says it too, when its own attempt gets `login_required` while it is in front.
- A file's own window (`own_window=1`) does not ask.

**Code:** `www/place_holder.html` (`askSignIn`, `heldBySignIn`, `signedOut`), `public/session.js` (the bar, `__cloudSignedOut`). The question is the sign-in
service's ordinary address with `prompt=none`, a state, a nonce and a PKCE challenge nobody has the word for, in a hidden frame. It comes back to
`/mail-signed-in` on the Desk's own address (client `office-mail`, already registered for the phone app); that page keeps the state, the error and whether there
was a code, never the code. Only the Desk's own address can read it or show it in a frame (`portal/sso.py`, `frame-ancestors 'self'`). The nonce is not
compared: it stands in a token, and the Desk never asks for one.

The names compared come from `portal/own_accounts.py`:

| Application | What it says | What the Desk accepts |
| --- | --- | --- |
| Mail | the login the mail server confirmed, never the address of a sender identity; nothing for an account the person added beside it | the login of the sign-in service's list and the mailboxes it reaches (`mail_reach.login_of`); without that list's answer nothing is compared |
| Drive, the documents | the username there | the sign-in username, or the person's address (the documents name people by it) |
| Chat | the first part of the chat address | the chat name |

After a sign-out through this bar, the same account in the same application within ten minutes, with the person's own not heard there in between, is
theirs under a name the Desk does not know: this browser does not tell it to this person for 30 days, and writes one line without names into the
browser's console. Any other sign-out counts for nothing. Nor does one the business system did not take (whether the sign-in service ended its session
too is not proved), nor one after which somebody else had the Desk. So the next person's session left behind on a shared PC is told every time. The marks
are short numbers in the cookie `cloud_accounts_known` (20 at most). A thin client forgets them when the session ends.

**No page takes the whole window away.** The frames have no right to it (`SANDBOX`), but for Admin's own pages, whose "Sign in" does.

**Settings:** none. **Setup:** nothing beside the return address of the phone app's mail sign-in; without it the Desk gets no answer and opens
everything as before. **Tests:** `tests/test_desk_sign_in_ended.py`.

### When the Desk leaves although nobody clicked

The business system's session can end by itself, by a newer sign-in on another computer, or by a sign-out in another window. The whole window then leaves.
Until 29 December 2026 a page with unsaved work raised the browser's own "Leave site?" box at that moment. Nobody had clicked, the box could stand where nobody
saw it, everything waited for it, and after "Stay" the Desk never looked again.

1. The Desk hides its content and asks Mail to save the message being written (at most 1.5 seconds).
2. The applications are taken out of the page. That asks nothing.
3. The window goes to the signed-out page. If it is still there after 30 seconds (no network), the page is loaded again; a sign-out that was begun
   is asked for again instead, so that it is never skipped.
4. On `/signed-out` the server lets the browser clear what it kept for the site, as after every sign-out. The thin client's mark stays, in its cookie.

| Unsaved work | What happens to it |
| --- | --- |
| A message being written in Mail | Kept in Drafts. Mail saves two seconds after each pause anyway. Lost: what was typed last, if Mail's server does not answer in time or Mail's own sign-in is over too; an attachment still uploading |
| A form of the business system that was not saved | Asked about after the next sign-in, as it was at most about 30 seconds before ([below](#a-form-that-was-not-saved-comes-back)). ~~**Lost.** Its session is over, so the server takes nothing more, and a copy in the browser would stay for the next person~~ (*replaced* 31 December 2026) |
| A document in the office editor | Kept up to the last change that reached the document server, normally within a second |
| A file in Drive's own text editor, a contact or calendar entry in Mail, details of a document in the documents, not saved | **Lost** |
| A chat message not sent | Kept by the chat screen in this browser until the chat itself is signed out |
| A file still uploading to Drive or Chat | **Lost**, as when the tab is closed |

**Code:** `public/session.js` (`leaveAlone`, `endFrames`), `portal/sso.py` (`/signed-out`), `www/place_holder.html` (`__cloudKeep`, `finish`); Mail: `lib/cloud-session.ts` (`keepDrafts`); Drive and
the documents: their own scripts ask nothing when they leave because of a sign-out elsewhere.

### A form that was not saved comes back

**Why:** the sign-in can end by itself or in another window while a purchase order is half typed. Owner, 31 December 2026: "build the private copy of unsaved forms
into the current build". It replaces the cost accepted on 29 December 2026. **State:** built 31 December 2026, not on the test site yet. **To try there with the real phone sign-in:** a PC
is shut down with an unsaved form, the person signs in on another PC, and the question comes.

| Situation | What shows | What the person can do |
| --- | --- | --- |
| Signs in again after losing a form | "Purchase Order not saved. Open it again?" in the Desk's place for messages | Open, Delete |
| Open | the form as it was left, still unsaved | check it and save |
| Saved normally | nothing; the copy is deleted | |
| Never comes back | nothing; deleted after 7 days | |
| Open did not work | "It did not open. Try again later." (31 December 2026, proposal) | "OK"; the copy is kept, asked again at the next start |
| Nothing to open any more: the copy or the right is gone | "It can't be opened any more." (31 December 2026, proposal) | "OK" |

Several lost forms are asked about one after another, the newest first. The business system in a window of its own, without the Desk, asks at the top of its page.

**Which form counts as lost:** one the person had changed and not saved, whose window is gone without their choice: the sign-in ended (by itself, by a newer one, by a
sign-out in another window), or the browser or the PC stopped, also in good order: a shutdown, an update of the client, a browser that is closed. **A page that goes deletes
nothing.** Not lost, so its copy is deleted: saved; given up by the person's own press on a question of the Desk ("Close anyway", the sign-out, "Switch off"). After a reload
the browser itself had asked about, the form is offered once more: the page cannot tell that press from a shutdown. A form still open in another window is not offered: a window of the same
browser, or of another sign-in that still stands. An older computer that a newer sign-in has ended counts as gone at once, also when it is switched off. (Only for a sign-in with
a password, without our sign-in service: a form left on another computer is offered when that session has ended.) The
questions of the Desk count every changed form of the page now, also one behind the form that shows.

**What a copy is**

- It is no document: no number, no approval, no report. Making, opening and deleting one saves nothing, submits nothing and runs none of ERPNext's checks.
- Sent in the background five seconds after the last change, at most every 30 seconds, and only when something differs. **So what was typed in the last half minute can be
  missing.** A price or tax that is still being fetched is waited for.
- **Only what the person may both read and write** at that moment: no field of a level they have no right to, none that is shown masked, never a password, never a
  signature, not the workflow's state. Such a field is left out by name: when the form is opened again it has the saved document's own value, never an empty one; on a new
  form it is empty.
- **Today's rights count again at Open.** Who may no longer make or change the document is not asked. A field whose right is gone is left out.
- **No copy** of: the set-up of the system (accounts, roles, scripts, connections, workflows, settings pages), every type with a password field, a form of more than
  2,000,000 characters or 5,000 rows. More types: the hook `form_copy_left_out`, a list of type names in any app's `hooks.py`. At most 20 copies for a person, and
  `unsaved_form_person_mb` together; the oldest go, never the newest. A form whose copy went that way has one again at its next change.
- **Salary forms are kept too:** encrypted, and only for the person who typed them.
- Small windows that open over a form ("quick entry", a dialog) are no forms: what is typed there is not kept.

**Who can open one:** only the person, in their own sign-in in a browser. Not HR, not an administrator, not through a list, a report, an export, the search or the REST
address (the built-in Administrator can fetch a row by its key there: the person, the times, the size and the encrypted text, never the content), not with an API key, and not somebody who works as that person through Frappe's "Impersonate". The next person on the same computer sees nothing and no hint, and
the page of the person before cannot send anything under the new sign-in. Nothing is kept in the browser.

**What stays possible:** the form's type, name and content are encrypted with the site's own key. Whoever has the server itself, or both a backup of the database and the
site's configuration file, can still read them. A report on the table shows who had an unsaved form, when, and its size. A backup keeps a copy as long as the backup itself is kept.

**Open**

- The form's own scripts run when a form shows, and could set today's price or tax. The page waits until they are done and puts back what the person left: rows and
  sums together. Saving calculates as always, with today's price rules, as for any
  form. A form that cannot be shown as it was left does not stay on the screen; the copy is kept.
- **Nothing is waited for longer than 30 seconds,** and an Open not longer than about a minute. Then the message comes, and screen and keys are free again.
- **The old copy stays until there is something newer:** it goes in one step with the first new copy that arrives, with the save, or when the person gives the form up.
  While the page that opened it is open, nobody is asked about it. An Open that failed changes nothing.
- **Into a saved document goes only what the person had changed,** a table's rows by their names. What somebody else changed there meanwhile stays.
- **A saved document that somebody changed meanwhile:** the copy opens over the document as it is now, and Frappe's own message comes at saving ("... has been modified
  after you have opened it"). Nothing is written over.
- **The save arrived but its answer was lost:** the page names its copy with every save, and the server drops the copy right after the save is stored. So nobody is asked
  about a form that is there already. For a copy that is locked the save's answer waits at most three
  seconds, then the copy is left. Only where several locks end one after another, each just in time, is it longer.
- **Files:** a file in a field of a new form is on the server already (Frappe attaches it to the form's temporary name) and joins the document when the opened form is
  saved, because the form keeps that name. Other attachments need a saved form in Frappe, so there are none to lose. A file nobody ever saves a form for stays on the server, as before.

**The end of a copy:** the save, Delete, the person's choice to lose it, a block, an account that is switched off, deleted or renamed, an employee who left, and the daily job.
A test site refreshed from the real one keeps none.

| Setting (Phone App Settings, administrators) | Default | Range |
| --- | --- | --- |
| `unsaved_form_days` | 7 | 1 to 30 days |
| `unsaved_form_person_mb` | 10 | 1 to 100 MB |

Switch: `cloud_features.form_copy` in the site configuration (on unless `false`); the deletion runs also while it is off.

**Code:** `form_copy/` (`rules.py` what a copy may hold, `service.py`, `api.py`, the record Unsaved Form), `public/form-copy.js`, `www/place_holder.html` (block
"P198-FORMS", `giveUpForms`). Calls, each `POST` with the person's own session: `form_copy.api.keep`, `newest`, `show`, `drop`.

| Code | Meaning |
| --- | --- |
| `off` | the switch is off |
| `not_own_sign_in` | not the person's own sign-in in a browser |
| `other_person` | the page belongs to somebody else than who is signed in |
| `left_out` | this type has no copy |
| `no_right` | the person may not make or change this document |
| `too_big` | more than a copy may hold |
| `too_many` | too many calls in a minute |
| `busy` | the form is being saved at this moment |
| `saved` | the form was saved already |
| `gone` | nothing to open any more |
| `bad_request` | not what the page sends |
| `not_available` | a fault of ours; the error log has its kind and place, never a value |

**Tests:** `tests/test_form_copy.py`; `tools/form_copy_trial/` with the real Frappe and ERPNext in a browser (GitHub, "Unsaved forms").

**Setup checklist:** nothing to set up. On the test site: type a purchase order, wait a minute, sign out in another window, sign in, Open, save; the same with another person in between.

## The Desk's keys, the menu, the command box and links (P198, third build)

**State:** built 25 December 2026, not released. Tried with real key presses in a headless browser; not on a thin client. The Windows
client's side is built and was tried with a stand-in Desk; the thin client's side (Lock, Switch off, `open-link`) comes with its next image.

### Workflow

| Keys (thin client and Windows client; a plain browser keeps its own) | What they do |
| --- | --- |
| Ctrl + the key above Tab, by its place on the keyboard (Shift: back) | The applications in rotation; "User", the person's menu, is a stop. On a Desk that hangs the client asks after 6 seconds whether to wait or to load it again (owner, 1 January 2027; [texts and rules](desktop-client.md)) |
| Ctrl+Tab (Shift: back) | The tabs of the application in front (both: [the two popups](#the-two-popups-about-and-shortcuts-28-december-2026)) |
| Alt+Space | The command box; in the Windows client only while it is in front |
| ~~Alt+Home~~ Alt + the key above Tab, by its place (28 December 2026, owner: everything with the left hand) | The Desk's Home. Alt+Home, the key before, still works and is no longer listed. With Shift or Ctrl held too: nothing |
| Ctrl+PageUp / PageDown, Alt+PageUp / PageDown | Not ours: the editor's own |
| Alt+F4, F5, Ctrl+R, Ctrl+F5, Ctrl+Shift+R, Ctrl+N | Nothing, in every frame |

| Situation | Text | Choices |
| --- | --- | --- |
| The person's menu, at the bottom | ~~"Commands"~~ "Shortcuts", "Minimise" (28 December 2026), "Lock", "Sign out"; on a thin client also "Switch off" | |
| The command box | "Type a command"; nothing fits: "No command found." | Arrows, Enter, Escape |
| Lock did not work | "It did not work. The screen is not locked. Try again." | "OK" |
| Switch off with unsaved work | "You have unsaved work in Mail. If you switch off now, it will be lost." | "Keep working", "Switch off anyway" |
| Switch off, another desk is in use | "Someone else is still signed in on this thin client. It was not switched off." | "OK" |
| Switch off during an installation | "The thin client is installing something. Try again in a few minutes." | "OK" |
| Switch off did not work | "It did not work. The thin client is still on. Try again." | "OK" |
| Administrator's page "Commands", a wrong address | "Only pages of our own apps can be opened. Nothing was saved." | Correct it |

- ~~A web address in the command box, "Open ..." or "Ask for ..."~~ (27 December 2026): replaced the same day. Alt+Space is for commands only (owner: "alt+space button is for command
  task"); an address is typed in a new tab of the outside window ([outside websites](thin-client-web.md)).
- **A link to another website, clicked in Mail (also in a mail's own text), Chat, Drive or the editor on a thin client** (27 December 2026). The thin client
  refuses the page and tells the Desk so, without an address. So the application's page tells the Desk the host at the click, and only the host, never the
  path or anything else of the address. The Desk asks for the site ("This site is not on our list. ...") or opens it when it is on the list, by the one rule for blocked pages, and only when
  the thin client's "refused" follows within 10 seconds; each host is used once. It listens only to the applications' own frames, each at its own address,
  and only while that application is on the screen, from the click to the refusal; the thin client does not say which page its "refused" came from.
  Only a person's own click is told; an address that a program opens (the editor) only in the five seconds after a click or a key. **At most three
  questions in a row** that nobody typed for, whatever the hosts, on every client: then "This site is not allowed." until a request is sent or ten
  minutes have passed.
  The pages tell it only after the Desk asked them to (`links`), which it does on a thin client only: the Windows client's program knows the address itself.
  Not covered: links on the business system's own pages, in the documents app and in ONLYOFFICE's plug-ins: there it says "This site is not allowed.", as before.
  Code: `deskLinks`, the same text in the four pages; `clickedHost` in `place_holder.html`. Tests: `tests/test_desk_outside_links.py`.
- **Adding a command** (administrator): the page "Commands", with "Name", "Page it opens" and "Who sees it" (a role; "All" is everyone; a second role is a second row).
  It shows in the box the next time a person's Desk opens.
- **A link to one of our own pages** opens in the running Desk, in its application, without a reload and without a question. On a thin client the Desk opens no other
  website; the Windows client gives those to the PC's own browser.
- **What counts as unsaved** at Sign out, at Switch off and for the Windows client, each named by its application: an open form of the business system, a mail being written, a chat
  draft, a Drive file whose changes are not saved yet or with a cell still being typed in, a file that is open but does not answer in 1.5 seconds, and in Admin something typed or chosen and
  not saved. **Not named:** an upload that still runs, a form of the business system behind another form, and a file in a browser window of its own on a PC. Look at these yourself.
- **A link to another of our sites** (Drive, Mail, Chat) opens in the running Desk too, in the application at that address, if this person has it; else nothing opens.
- **The keyboard stays with an open box:** while a question, the command box, a menu or the strip is open, a page behind it that takes the keyboard loses it again. **A click beside an open menu only closes
  the menu.** **What is typed right after Alt+Space goes to the command box:** until
  the box has the keyboard, the page behind passes the letters on and does nothing with any other key, Enter included, for at most 1.5 seconds. The Windows client does the same for its own keys (guide [the Windows client](desktop-client.md), section 4).
- **A link to the Desk's own address** does not load the Desk again: it comes to the front as it is.
- **With unsaved work in the way,** the link waits and opens once that is saved. **Nothing shows while it waits: text to be agreed.** Also to be agreed: the names
  "Light mode" and "Dark mode" in the box, and the words when a thin client answers that it was not switched off for another reason (today "It did not work ...").
  "That page is not allowed on this thin client." is built, but its agreement is not in the written record of 25 December 2026.

### Logic

| Rule | Who decided, why |
| --- | --- |
| The same keys on both programs | Owner, 24 and 25 December 2026 |
| Reload keys and Alt+F4 do nothing | Owner, 25 December 2026: "we dont need this anywhere"; a reload loses what is not saved |
| The tab shown last stays when applications are switched | Owner, 25 December 2026 |
| One window: "users never need 2nd window of the WC" | Owner, 25 December 2026. Only the print view and Windows' phone sign-in are their own |
| Lock stands just above Sign out | Owner, 25 December 2026 |
| Commands open pages of our own apps; no scripts; a command gives no right | Owner, 25 December 2026; the page itself still checks who may see it |
| The quick jump outside the program (Ctrl+Shift+Space) is on record only | Owner, 25 December 2026 |
| Lock and Switch off show only when the program says it can do them | Design: an older thin client shows neither |
| An open file that does not answer counts as unsaved | Design: it cannot say that it is saved |
| A press reported twice within 400 ms counts once; a strip whose release is never seen switches after 5 seconds; no answer from the thin client in 20 seconds is a failure | Design |

### Code

- `www/place_holder.html`: `deskKey` (the same words in every page it shows, between `DESK-KEYS-BEGIN` and `DESK-KEYS-END`; a test compares them), `keyGate`, `lockNow`,
  `switchOff`, `commandMatches`, `deskLink` and `openLink` (one rule for every way a link comes in; `/desk/../api` and the like are refused).
- Unsaved work: `askUnsaved` in `place_holder.html`; our own pages answer with `window.cloudUnsaved()` through `session.js`; Drive with `window.__ufUnsaved` (`integrations/drive/workspace.js`); the
  sheet editor's start page says when a cell is being typed in (`cloudCellTyping`, register ONLYOFFICE entry). A page with something to type must answer; a test checks that.
- The keyboard: `deskBoxAsked` and `deskTyped` in the shared block of keys; the part between `DESK-FOCUS-BEGIN` and `DESK-FOCUS-END`; `siteApp` finds the application by its origin.
- `portal/commands.py`, doctypes **Commands** and **Desk Command** (at most 200 rows; only the administrators' role reads and writes; changes are kept in its history). Refusal:
  `NotOurPage`. Checked at saving, each time the Desk opens, and by the Desk.
- Between the Desk and the two programs: `integrations/desktop-client/CONTRACT.md`, sections 9 and 10; `portal/README.md`.
- Tests: `tests/test_desk_keys.py`, `tests/test_desk_keys_links.py`, `tests/test_desk_commands.py`.

### Setup checklist

1. Release the ERP, Drive's script, Mail, Chat, Documents and the editor's start page together: until an application's release is out, the keys do nothing inside it.
2. The Windows client's version with these keys, and the thin client's next image. An older one keeps its own keys and shows no Lock or Switch off.
3. The administrator fills the page "Commands", if any are wanted.

## Messages, help, outside websites and the archive in the Desk (P198, P347, P374, P397; owner, 26 December 2026)

One page serves three places: the thin client, the Windows client and a plain browser. Each part below shows only where the
client says it can do it. The interfaces are sections 16, 17, 18 and 20 of `integrations/desktop-client/CONTRACT.md`.

### Workflow

**The fixed place for messages.** Beside the four waiting icons in the top bar. The newest message shows with its buttons, "+1" says
how many more there are, a click opens the list. Nobody can switch it off. Where the bar has no room (a narrow window, a phone)
the message gets a second line of the bar and the applications start below it. It replaces the messages at the bottom right.

| Message | How long it stays |
|---|---|
| A call in Chat, while another application is in front, before every other message (owner, 31 December 2026): "Ravi is calling." with Join and Decline, or "Call started in Accounts." with Join and × | until answered, here or on another device, over, or its ringing time is up |
| A request for help, a file somebody offers with LocalSend | until answered, cancelled or ended |
| A website approved or refused; a file not saved; a file back from the archive; a sender who will not send a file; a problem with a number; for the owner, a phone that may or may no longer approve updates | until opened in the list, answered or closed (×) |
| A file saved | 6 seconds |

**Help, for the person.** "Get help" is first in the person's menu. It shows only where the screen can be viewed: on a thin client whose
image says `support`, and in the Windows client when its `can` has `support`. Not in a plain browser, not with an older image.
1. The person chooses "Help with my work" or "Problem with the computer".
2. The fixed place says "You asked for help. Waiting for someone to answer." with "Cancel request", and after the time set in the ERP
   "Nobody has answered yet." with "Keep waiting".
3. The question Allow / Decline and the strip while somebody looks are drawn by the thin client or the Windows client, never by the
   Desk's page. The page never says that somebody sees the screen.
4. At the end: "The help has ended. Your screen is no longer shown." or "The connection was lost. Your screen is no longer shown." Only
   when the screen was really shown; after a decline nothing is said.

**Help, for the helper.** In every Desk, a plain browser too: "<name> is seeking help with their work." with "Help"; then "Waiting for
<name> to allow it."; then the picture inside the Desk, view only, with "End". Another application may be opened meanwhile: the fixed
place keeps "You are seeing <name>'s window…", and a click on it in the list goes back.

**Outside websites.** A link to a listed site opens in Web, after the ERP was asked: a part of a listed site may be one that is never allowed. When the ERP does not answer, the list the Desk has stands. For another site the Desk asks "This site is not on our list. Why do you
need it?", or says "This site is not allowed." The answer comes in the fixed place. In the Windows client a tab asks on a page of its own, and the Desk only passes the question on. An older thin client does not name
the address: then the Desk only says "This site is not allowed." The same site never fills the place: its message is replaced, and the
question opens by itself once in ten minutes, after that it waits in the fixed place with "Ask" (a page may be refused without a click).

**Files.** A download of our own applications, a file from a website and a file received with LocalSend go into the person's Drive, folder
Downloads, on both clients: "Saved to Drive → Downloads: <file>". A file already in Drive is not saved twice; in the Windows client "This file is already in Drive." says so. One text for every saved file since
27 December 2026 (before, the thin client's own downloads said "Saved to Drive, Personal, Downloads: …"). Only a file whose virus scan is not
finished has "(still being checked for viruses)" after it. (Replaced on 26 December
2026: on the Windows client a received file went to the PC's own Downloads folder.)

**The archive.** In "Add a file from Drive" a file in the archive says "In the archive" with "Ask for it", then "Coming from the archive".
"Open" beside "… is back from the archive" fetches the file from the address the ERP gives (`open`, only `/received-file?id=…` on our own host); without one there is no "Open". The link in the mail "The file you were sent is ready" does the
same, on both clients: a file goes to Drive and the person stays where they are; the page of an archived file ("Ask for it") opens in the
business system's place, after the work there is saved. On a thin client the page first goes to the Desk's own address (`session.js`).

**File requests in mail.** The Desk hands Mail's question about a file link to the ERP and the answer back
([file requests](file-requests.md)); without an answer the mail looks as before. When the sender will not send the file, the fixed place says
"Kumar will not send the file you were waiting for: Drawings for gate 4." (sender and subject of the mail, words from outside: shown as plain text, at most
80 and 100 characters, without signs that hide or turn text), once for each request, until the person has seen it (`file_requests.news`, asked 10 seconds after the start and every 5 minutes; `seen`). While
file requests are switched off (`ok: false`) the page does not ask again until it is loaded again.

**Links.** "This link opens when your work in Mail is saved." and "You do not have the app for this link. Nothing was opened."

### Logic

| Rule | Why |
|---|---|
| A view starts covered. Before anything new is painted the client covers the whole picture and says ok; then the ERP is asked `may_show`; only then the page is uncovered | the helper sees only what they could open themselves; not sure is covered |
| No ok in 2 seconds: the view ends and the page is painted | the person's work never waits for a view |
| A page of the business system counts only once Frappe has drawn it: the route, the page on the screen, and for a form, a report and a workspace what is in it belong to the address; nothing is loading; it was quiet for 0.3 seconds. Until then, and when Frappe's parts cannot be read, it is covered (`helpDrawn`, `erpStands`) | Frappe changes the address first and keeps the page before on the screen until the new record has come |
| Never shown for now: pages of the business system whose content hangs on more than their name (the print page, dashboards, a user's profile), the bare address `/desk`, and pages outside `/desk/` (Insights) | the Desk cannot tell whose content is on the screen |
| While a box, a list under a field, a menu, a note, a side panel or anything else stands over the business system's page, the whole page is covered (`openOver`) | it may name anything; it is covered before it is painted |
| While the Desk is made bigger with two fingers everything is covered | the boxes would stand in the wrong place |
| At every end the view is closed on the device first and the page is released after that, also when only the ERP knows that it ended | nothing is shown uncovered |
| After no answer or a lost connection the Desk asks the ERP every 3.5 seconds for 10 minutes, otherwise every 60 seconds | "Ask again" reaches the person within seconds |
| Always covered without asking: Home, Mail, Chat, Drive, the editor, the Web window, a page still loading, another site's page, the page with somebody else's screen | none of them is a page of the business system the helper could open |
| Also covered: the tab row, the fixed place unless it holds only the help's own messages, and every menu or box that could name something | names of files and people |
| More than 32 boxes: everything stays covered | the contract's limit |
| After a reload a running view is ended | the new page did not cover it from its start |
| The id in the helper's list is used for `take` only, also for "Ask again"; `drop`, `viewer` and `end` use the one `take` answers, after a reload the `view` in the helper's own line | the view's id is known to those concerned only |
| "Ask again" after a lost connection first reads the list until the ERP knows of the loss (at most a minute and a half; "Waiting for <name> to allow it." stands meanwhile), then sends one `take` | the ERP counts every `take`: 5 in 10 minutes |
| The relay's address must be this site's own, `/support-relay/<id>` | an answer from elsewhere opens nothing |
| A file from a website is kept only when the ERP's list, read again when in doubt, lets that site hand files out | the tick may have been taken away meanwhile |
| A site is opened by its message or link at most once a minute after a refusal | no going round in circles |
| An upload is written down as put into the page's file box, without a fingerprint, and never told as received | the Desk cannot know what the site did with it |
| A file request is taken only from Mail's own frame and address, only `state` and `ask` with their own fields, at most 10 at a time; the answer goes to that frame only | no other page may ask in the person's name |
| At sign-out, files not yet in Drive are asked about first, also in the Windows client | nothing is lost unseen |

### Code

`erpnext_drive_integrations/www/place_holder.html`: `P198-NOTICES` (`notices.put`, `notices.drop`), `P374-MODEL` and the block P219 (websites
and downloads), `P198-ARCHIVE`, `P347-MODEL` (boxes, the covering, texts) and the block P347 (both sides of the help). The helper's
picture is `public/support_help/viewer.js`, loaded only when a view opens.

Calls to the ERP: `support_help.api` (`ask`, `cancel`, `keep_waiting`, `mine`, `end`, `list`, `take`, `drop`, `viewer`, `may_show`),
`file_links.file_requests` (`state`, `ask`, for Mail; `news`, `seen`), `desktop_updates.api` and `portal.same_person` (`news`, `seen`: the ERP's own texts for the owner, asked as
rarely as the file requests' news and stopped the same way), `thinclient_sessions.web_sites_api` (`sites`, `ask`, `answers`, `seen`, `record`), `file_archive.api` (`state`, `ask`, `news`, `seen`).

| Refusal | What the person reads |
|---|---|
| `device_unknown` | "This PC could not be confirmed. …" or "This thin client could not be confirmed. …" |
| `tc_not_proven` (sign-in on a thin client) | "This thin client could not be confirmed. …" with "Try again" |
| `already` | nothing: the open request shows |
| `nobody` (help) | "There is nobody here who can help you. Please call a colleague." |
| `too_many` (help) | "You have asked for help many times. Please call a colleague, or try again in an hour." |
| `not_signed_in`, `bad_request`, no answer (help); `not_available`, `not_found` (the archive) | "Could not send. Nothing was sent." |
| `too_many` (the archive) | "You have asked for many files today. Try again tomorrow, or talk to your administrator." |
| `not_reached`, no answer (the archive) | "The archive cannot be reached now. Try again later." |
| `taken_by_other` | "Someone else is already helping <name>." |
| `not_allowed`, `too_many` for a helper | "The help has ended."; after `too_many` this request is not offered to this helper for 10 minutes; with a `problem` in the answer the sentence below, and it is not offered to them again |
| `too_many` (a website) | "You have asked for many sites today. Try again tomorrow, or talk to your administrator." |
| `never`, `not_address` (a website) | "This site is not allowed." |

**Problems with a number** (owner, 27 December 2026). A fault of ours is reported to the administrators' alert inbox, and the person reads
"Something went wrong. We reported it as problem DRIVE-12. You do not need to do anything." with "OK", until seen. The number always comes from the
ERP (`problem`, like `HELP-4`); without one the text is the one from before. Two places:
- a helper is refused by `support_help.api.take` and the answer has a `problem`;
- a file could not be saved into Drive three times in a row: `admin_alerts.problems.report` with `kind: "drive_not_saved"` and Drive's code, never the
  file's name; at most 10 seconds are waited for the number. **Not reported,** because the person can do something about it or it passes:
  `too-large`, `signed-out` (Drive is still signing in), `infected`, `upload-507` (their Drive is full). The Desk goes on trying to save, and the question before the sign-out stays.

The Desk has no setting of its own here. How long until "Nobody has answered yet.", how long a view lasts and how many requests are
allowed are the ERP's settings (`support_help/README.md`); the websites and their ticks are on the administrators' page.

### Setup checklist

1. The ERP with `support_help`, the websites' page and the support relay; then this page.
2. A thin client image or Windows client that says `support` and `web`. An older one keeps working without the new parts.
3. Try it: ask for help on one computer and answer on another; open Mail while the helper looks: the helper sees grey.
4. Tests: `tests/test_desk_notices.py` and its parts `_web`, `_help`, `_helper`, `_files`, `_mail`, `_news` and `_name`, `tests/test_desk_help_server.py`
   (the helper's side against the ERP's own `support_help.api`), `tests/test_desk_keys.py`,
   `tests/test_desk_keys_links.py` and `tests/test_desk_windows_client.py`: each file on its own (`python -m unittest tests.test_desk_notices_web`), so
   several can run side by side. The browser tests need Playwright and Chrome, headless.

## The colour themes (P198; owner, 27 December 2026)

**Workflow.** A person opens their own menu in the Desk's bar. Under Mode stands "Colour" with the name of the colour and six
dots: Unformat (the default), Ocean, Forest, Plum, Brick, Graphite. One click changes the bar, links, buttons and plain areas of
the Desk and of every open application at once, in light and in dark. The choice is kept with the person on the server, so it is
there on another computer too. If the server does not answer, the colour stays until the Desk is opened again.

**Logic.**

| Rule | Who decided, when, why |
|:--|:--|
| Six colours; each person chooses; kept with the person. | Owner, 27 December 2026, from a picture: the app should look like an app of its own. |
| Text has a contrast of at least 4.5 and controls 3, in all twelve combinations; our administration pages keep 7. | Owner's condition, checked by the test. Where the picture could not be read (buttons in dark), the colour is as much lighter as needed. |
| Red, amber and green keep their meaning: no theme changes them. Numbers on the coloured bar get a white ring. | Same day. |
| Red is never the only difference. An error or a warning has a drawn warning sign beside its text (screen readers say "Warning"). A deleting button has the page's own ground, a red border, red text and the sign; it never looks like a main button. A status with its word in a pill stays as it is. | Same day: in Brick the red of an error is nearly the colour of a link, and some people cannot tell red from green. |
| Printouts, mails and the name over the screen do not change. | Same day. The colours are set for the screen only; a mail's text stands in its own frame. |
| A client's own colours in webmail (upstream's brand palette) stay the default; only another colour that the person chose replaces them. | Same day. |

**Code.**
- The one list: `portal/colours.json` (name, the colour, the link's colour in light and dark). `portal/colours.py` works out every
  other value. `python tools/desk_colours.py` writes the values into the six files that use them, between `DESK-COLOURS-BEGIN` and
  `DESK-COLOURS-END`; run it after every change of the list. The test fails when a copy is not current.
- The sign is one CSS rule (`content:"" / "Warning"` with a drawn shape), written the same in every page that has red or amber text.
  A new page with such text copies it; `tests/test_desk_colours.py` fails when it is missing or differs. In the Desk, `signed(box, text, bad)`
  and a notice's `bad` set it; `sayIt` always shows it, unless the text says that nothing went wrong. Deleting buttons:
  `ph-danger` in the Desk, `pn-danger` and `ac-danger` in our administration pages.
- The Desk's `look` message carries `colour`, only the name. Each application looks the name up in its own copy; a name that is not
  there gives the default. Nothing of a message reaches a style.
- Kept by `portal.desk.keep_colour` (POST, the person signed in, for themselves only) as the user default `cloud_desk_colour`.
  Refused with `DESK_COLOUR_UNKNOWN` when the name is not in the list. There is no other setting: who changes it is each person.
- Our own pages use `--desk-*`, which `public/session.js` sets. A page opened outside the Desk keeps its own colours, and so does an
  administration page on which the person chose a look of its own (light, dark, outdoor).
- The Windows client: the Desk calls `window.desktopClient.look(name, dark)` when the client has it.
- Upgrades: the variables of the applications are in the register (FRAPPE-47, DRIVE-1, DMS-1, CHAT-8, WEBMAIL-1).

**Setup checklist.** Nothing to set. To change a colour: edit the list, run the tool, run `tests/test_desk_colours.py`.

## The person's menu on a thin client: desk and version (P277; owner, 20 December 2026)

| Situation | What shows (one line at the top of the person's menu) |
| --- | --- |
| Thin client, two or more desks, version known | "Desk 2 · Thin client v1.13" |
| Thin client, one desk, version known | "Thin client v1.13" |
| Thin client, version not known | "Desk 2 · Thin client" or "Thin client" |
| A test version | "Desk 2 · Thin client v1.14 test" |
| A PC | no line |

- **How the values reach the page** (matching the thin client's image of 20 December 2026): the same route as P219's
  Web-app token. The thin client's consent extension (`web-token.js`) sets `window.thinclientInfo = {tc_desk,
  tc_version}` in the Desk's page and fires the event `thinclient-info`. `tc_desk` is "1" to "9" only when the PC runs
  two or more desks, else ""; `tc_version` is like "v1.13" or "v1.14 test", else "". The page reads them at load and
  again on the event, checks their form, and leaves out a part that is empty.
- Code: `www/place_holder.html` (`tcLine`, `#ph-tc-line`). Tests: `tests/test_desk_app_switch.py` (`ThinClientLine`).

## The Desk bar's clock, volume and calculator (owner, 22 December 2026; thin clients only)

The owner's words, 22 December 2026: "1st line: Thu, 14:05 / 2nd line: 12-Dec-26 / clicking will open small calendar /
... give speaker icon to left of time / with dropdown volume ctrl with zero as mute / give calculator to the left of
speaker / bring it in Alt+tab rotation along with other apps".

Before the person's icon, from the left: the calculator, the speaker, the date and time.

| Situation | What shows | What the person can do |
| --- | --- | --- |
| A thin client (its extension set `window.thinclientInfo`) | Calculator icon, speaker icon, and two lines: "Thu, 14:05" over "12-Dec-26" (the PC's own time, painted again at every new minute) | Click any of them |
| A PC, or a thin client whose image does not hand over `thinclientInfo` | Nothing new | — |
| A thin client without a sound card, or an older image without the volume service | No speaker icon | — |
| Click on the date and time | A small calendar of this month, titled with the full month and year between two arrows ("‹ December 2026 ›"), weeks from Monday (day letters M T W T F S S), today marked; the calendar has the keyboard | Read it; ‹ or ›, or ← / →: the month before / after; Esc, a click anywhere else or on the clock again closes it |
| Another month than today's | That month, no day marked (today is marked only in its own month) | ‹ › ← → again; opening it again shows this month |
| Click on the speaker | A slider 0 to 100 and the number | Move it: the level applies at once; at 0 the icon shows muted |
| Click on the calculator | Its window over the application in front | Type or click; a click on the result (or Ctrl+C) copies it; × closes it; a click on the icon while it is in front puts it behind |
| Switching applications (now Ctrl + the key above Tab), the Calculator never opened yet | "Calculator" in the strip, after the other applications | Choose it: it opens, in front |
| Ctrl+Tab, the Calculator open or closed with × | "Calculator" in the strip with the applications | Choose it or another application; choosing another puts the Calculator behind |
| Calculator closed with × | It stays in the Ctrl+Tab strip; its numbers are cleared | — |
| Division by 0 | "Cannot divide by 0" in the calculator | Any digit or C starts again |
| A result too large to show (beyond what a number holds, about 1.8 × 10^308) | "Too large" in the calculator | Any digit or C starts again |

- **Tooltips:** "Calculator", "Volume" and "Copy" only. The date and time has none (it says itself). The copy button's
  label is "Copy" (its tooltip and its name for screen readers; owner, 22 December 2026, replacing `TEXT_PENDING_OWNER`). The
  calendar's weeks start on Monday, with the day letters M T W T F S S (owner, 22 December 2026, replacing the
  proposed Sunday start and Su Mo Tu We Th Fr Sa). The speaker starts at 70 on a PC that has no stored level yet
  (owner, 22 December 2026). After a division by 0 the calculator says "Cannot divide by 0", and for a result too large
  to show "Too large"; the calendar's title is the full month and year, "December 2026" (owner, 22 December 2026,
  replacing the proposed "E" for both errors). Neither message is copied; it shows in a smaller size so it fits.
- **The calculator** works as a pocket one: each key at once (2 + 3 × 4 = 20), % of the first number with + and −
  (200 + 10 % = 220) and of one with × and ÷ (50 × 10 % = 5), = again repeats the last step, C clears, CE clears the
  entry, ⌫ takes the last digit. Keys: digits, `.` or `,`, `+ - * x /`, `%`, Enter or `=`, Backspace, Escape (C),
  Delete (CE). Up to 16 digits; results to 12 significant digits. Its window can be moved by its top strip. It is the
  Desk's own window (a `<dialog>` in the page), not a second browser window: the Desk's Ctrl+Tab (P277, P198) lists it
  beside the applications and the Web window, and while it shows, the Web window steps back as it does for the Desk's
  other pop-ups. Closing it clears it. It is always in the Ctrl+Tab strip once the tray shows, after the other
  applications until it is first used, also before it was ever opened and after it was closed with × (owner,
  24 December 2026: "i asked calculator included in alt+tab rotation", then "go, both"; **replaced:** until then it
  joined only once opened from the Desk bar and left when closed with ×).
- **The calendar** opens on this month each time, with the keyboard (so ← and → work at once). ‹ and › on either side
  of the month name, and ← / →, go to the month before / after (owner, 24 December 2026: "give arrows on either side to
  the months and let users change months to view", "let arrow keys work when calendar is highlighted", then "go,
  both"); today is marked only in its own month. The arrows carry only ‹ and ›: no tooltip and no other name (none was
  agreed in the screens table). Esc closes it and gives the keyboard back to the clock. Read only: no day can be
  chosen.
- **The speaker:** the page posts `{type:'thinclient-volume-ask', id, level?}` to itself; the thin client's consent
  extension (`content.js`) passes it to its background, which answers the Desk's origin only, through its helper and
  `thinclient-sound` (see `docs/guides/thin-clients.md`, section 23), and posts back `{type:'thinclient-volume', id, ok,
  available, level}`. The level is kept on the PC across restarts; a desk keeps its own.
- **The time** is the PC's own (the browser's local time zone is the PC's). The formats are fixed (the owner's), not the
  browser's language.
- Code: `www/place_holder.html`: `#ph-tray`, `#ph-vol-menu`, `#ph-cal` (`#ph-cal-prev`, `#ph-cal-month`,
  `#ph-cal-next`; `paintCal`, `calMove`), `dialog#ph-calc`; the model `trayModel()`
  (between `TRAY-MODEL-BEGIN` and `-END`: `clock`, `month(d, shift)`, `speaker`, `calc`, `key`) and its glue at the end of the
  script, run only when `thinClient` is set; the switcher's `calcForSwitch` (`listed`, `front`, `show`, `hide`; `ids`,
  `nameOf`, `iconOf`, `finishSwitch`); `webForSwitch.hide`. No setting. Tests: `tests/test_desk_tray.py`, `tests/test_desk_app_switch.py`.
- Reaches people with an ERP release (the page) and the thin-client image that carries `thinclient-sound` and the
  extension's volume messages; with an older image the clock and the calculator show and the speaker does not.

## Sending and taking files with LocalSend (P326; owner, 20 December 2026; thin clients only)

**Why:** people on a thin client pass files to someone on a phone or a laptop on the same network (owner, 20 December
2026: "you're building context menu for sending a file. give a small lookup there for the sender to find recipient
with name ... get this in the current build"). The thin client's side (the LocalSend service, its settings and its
local API) is in [Sharing files with LocalSend on thin clients](thin-client-localsend.md).

**What a person sees** (the owner's table, 20 December 2026; rows marked "added" came the same day):

| Situation | Text | Next |
| --- | --- | --- |
| Someone sends you a file | "LS_<name> wants to send you <file> (<size>)." with a yellow question mark after the name (hover "unverified") | Accept / Decline |
| Someone sends you a file, a verified colleague (added: owner, 20 December 2026, "go, both as recommended") | "<full name> ✓ wants to send you <file> (<size>).", e.g. "Ravi Kumar ✓ wants to send you report.xlsx (2.1 MB).": the green tick, hover "verified", as in the list (the offer's `verified` and `full_name` from the thin client's status) | Accept / Decline |
| Accepted | "Saved to Drive → Downloads: <file>" (shown once Drive's virus scan passed; owner, 20 December 2026, replaces "Saved to Drive › Received: <file>") | — |
| Accepted, scan not finished after about 30 s (added: "go, both into this build") | "Saved to Drive → Downloads: <file> (still being checked for viruses)" | — |
| Accepted, the file had a virus (added: "go, both into this build") | "This file had a virus and was not saved." | — |
| Accepted, Drive could not save it | "Could not save the file. Nothing was saved." | — |
| Drive right-click on a file | "Send to…", then a box "Type a name" listing matching names | pick one |
| In the list: a verified person (added: owner, 20 December 2026) | their full name with a green tick; hover text and screen-reader label "verified" | pick |
| In the list: anyone else (added: owner, 20 December 2026) | their LocalSend name ("LS_ravi") with a yellow question mark; hover text and screen-reader label "unverified" | pick (no extra question before sending) |
| No match | "No one found with that name." (owner, 20 December 2026; replaces "No one found. They need LocalSend open on the same network.") | — |
| Waiting | "Waiting for LS_<name> to accept…" | Cancel |
| Sent | "Sent to LS_<name>." | — |
| Declined | "LS_<name> declined the file." | — |
| Too large | "This file is larger than <N> MB and can't be sent." (N: `localsend.max_mb`, 10 by default) | — |
| Failed | "Could not send. Nothing was sent." | Try again |
| Someone sends a file of a type that is not allowed | **TODO, text to agree** with the owner. Today the thin client refuses it and the Desk shows nothing. | — |

- The box closes by itself 5 seconds after "Sent", "Declined" and "Too large"; Escape closes it at any step (a
  transfer still waiting is cancelled). The Accept / Decline question stays until it is answered or the sender's
  offer ends (60 seconds); one question at a time, oldest first.
- A thin client is in the list only while someone is signed in on it (the thin client's design).
- Names are always shown as "LS_<name>": a thin client already calls itself so; another device's own name gets
  "LS_" in front.
- **The lookup:** every word typed must be part of the full name (verified people only) or of the LocalSend name (any
  case, accents ignored, "LS_" not needed); names that start with what was typed come first, then A to Z. A peer is
  verified when the service says `verified: true`; only then is its `full_name` shown and searched. The texts while
  sending ("Waiting for LS_<name> to accept…", "Sent to …", "… declined the file.") keep the LocalSend name, as in
  the owner's table. One row per row of `GET /localsend/peers` (a device on two networks is two rows); a pick sends the
  row's `to` (`fingerprint@address`) to `POST /localsend/send?to=…`.
- **The person's full name for our other thin clients:** once after sign-in the Desk sends `POST /localsend/me
  {"full_name"}` with the name the Desk shows for the person (the ERP's full name); a name with "@" (a person without a
  full name, whose sign-in is shown) is never sent. Sent again only if the service's status no longer has it, at most
  once a minute. The list is the thin client's `GET /localsend/peers`, asked again
  every 3 seconds while the box is open (and `POST /localsend/peers/refresh` once when it opens). Enter picks the
  only name left.

**Rules:**
- **Thin clients only** (P219's mark). On a PC the Desk never calls the service and Drive never shows "Send to…".
- **"Send to…" appears on any file the person can open in Drive, in any folder and space** (owner, 20 December 2026:
  no send-folder limit), **only of an allowed type** (owner, 20 December 2026: "the file-type limit stays";
  `localsend.allowed_types`, documents and images by default; a file's type is its name's ending, as on the thin
  client), and only while the service says it is available, signed in and `send` is on. There is no setting for the
  folders a file comes from.
- The file is read from Drive by Drive's own page with the person's sign-in, never a server account, and handed to the
  service in memory; it never touches the PC's disk. A file over `max_mb` is refused before it is read.
- An accepted file is saved by Drive's page into the person's Personal space, folder **Downloads**, with the same code
  as the Web app's downloads (P190's `saveDownload`: made when missing; a name already there gets " (2)", never
  overwritten; owner, 20 December 2026: "we already have 'Downloads' lets use it rather than creating another folder";
  replaces a folder "Received"), then the service is told (`POST /localsend/received/<id>/saved`) and drops it.
- **Virus scan** (owner, 20 December 2026, "go, both into this build"): Drive scans every upload (P273,
  [Virus scanning](virus-scanning.md)): the upload is held "processing" until the scan has run, an infected one is
  deleted. After the upload Drive's page asks for the file every 2 seconds for 30 seconds: 425 (still processing) →
  wait; 200 → clean; 404 → deleted as infected. An infected file is also reported as handled to the service, so its
  bytes go at once. A failed save is tried again a minute later, three tries in all; after the last the service is told
  (`POST /localsend/received/<id>/failed` with `{reason}`, Drive's short reason) and drops the file, and the person
  sees "Could not save the file. Nothing was saved." once.
- The Desk's sign-out ends LocalSend (`POST /localsend/end`): everything held is wiped and sending stops.

**Workflow:**
1. Sending: right-click a file in Drive → **Send to…** → type part of the name → pick it → "Waiting…" until the other
   person accepts → "Sent to …". Declined, failed (Try again) or Cancel otherwise.
2. Receiving: the question comes over whatever application is in front (the Web window is hidden while it shows) →
   **Accept** → the file is in Drive, Personal, **Downloads**.

**In the code:**
- Desk: `www/place_holder.html`, block "P308": the model `localSendModel()` between `P308-MODEL-BEGIN` and `-END`
  (`filter`, `settings`, the texts `T`, `sendView`, `pick`, `sendStep`, `inbox`, `saveText`), the local API's calls in
  `lsApi` only, the dialogs `#ph-ls-send` and `#ph-ls-ask`. The service is asked for `GET /localsend/status` every 2
  seconds while it answers (every 30 seconds otherwise), after the thin client's extension handed over the token.
- Drive: `integrations/drive/workspace.js`, block "P308" (`look`, `paint`, `bytes`, `lsTypeOk`) and P190's
  `saveDownload` (Downloads, with the scan wait `scanned`).
- Messages (`postMessage`; each side checks the other's origin and that the sender is one of its own frames):

| From → to | Message | Meaning |
| --- | --- | --- |
| Desk → Drive | `{source:'cloud-desk', type:'localsend', on, types}` | "Send to…" on or off, and the allowed name endings (`*`: any); sent when Drive says it is ready and when the service's answer changes |
| Drive → Desk | `{source:'cloud-session', type:'ls-send', file:{id, name, size}}` | "Send to…" pressed on that file |
| Desk → Drive | `{source:'cloud-desk', type:'ls-file', id, file, max}` → `{type:'ls-file', id, ok, name, size, buffer \| reason}` | the file's bytes (moved, not copied); `too-large` over `max` |
| Desk → Drive | `{source:'cloud-desk', type:'ls-save', id, name, buffer}` → `{type:'ls-saved', id, ok, name, scan \| reason, fileId}` | save into Downloads; `scan` `clean` or `pending`; `reason` `infected` when Drive deleted it; `fileId` (P329): Drive's id for the upload (its `OC-FileId` answer), when Drive gives one |

- **Settings:** none on the Desk. The thin client's `localsend.receive`, `send`, `max_mb` (default 10, 1 to 100),
  `allowed_types` (documents and images) and `peers` decide; the Desk takes `max_mb` out of range as 10 and no types as
  documents and images.
- Tests: `tests/test_desk_localsend.py` (the model and Drive's checks and scan wait in node, the rest as text).
- **Not checked yet:** nothing was tried on the test site or on a thin client: the right-click menu's markup in
  Drive (`#oc-files-context-menu`, rows `[data-item-id]`), Drive's answers by file id (`/remote.php/dav/meta/<id>`,
  `oc:meta-path-for-user`) also for shared files, and Drive's 425 for a file still being scanned.

**Setup checklist:** a thin-client image with LocalSend (P326) and the Desk and Drive script of the same build. Nothing
to set on the Desk.

### The transfer record (P329; owner, 20 December 2026)

Owner, 20 December 2026: "LS: server need to keep a track of who sent whom and what"; on the record: "copy not
requried", "only admin", then "go, add it to this build".

- **Workflow:** nothing changes for the person. The thin client reports every send and receive to the ERP itself
  (see [Thin clients' sessions](../../erpnext_drive_integrations/thinclient_sessions/README.md), "The LocalSend
  transfer record", and [LocalSend on thin clients](thin-client-localsend.md), section 5). The Desk's only part: when
  Drive has saved a received file, the Desk tells the service where (`POST /localsend/received/<id>/saved` with
  `{"result": "accepted", "drive_path": "Personal/Downloads/<name>", "drive_link": "<Drive>/f/<id>"}`; the link only
  when Drive gave the file's id), or that Drive found a virus (`{"result": "virus"}`). The service puts that into the
  record of that file.
- **Admins** (System Manager only) read the record under Admin, tab **Thin clients**, section **LocalSend transfers**
  (P369 step 1; before, an application of its own in the Desk's menu), and in full in the list `/app/localsend-transfer`:
  time, from, to, file (name, size, SHA-256 fingerprint), result, and the receiver's copy in Drive; filters by person,
  thin client, file name, result and time. Read only; never a copy of the file. SOP:
  [Looking up a LocalSend transfer](../sop/localsend-transfer-lookup.md).
- **Setting** (Thin Client Profile Settings, System Manager): `localsend_retention_days`, default 365, 30 to 3650;
  older records are deleted by a daily job.
- **Ticket age (P350):** a report is taken only with a Work ticket younger than `ticket_max_hours` (24 by default),
  counted from the session's start; a report the thin client could not send within that time is refused
  (`tc_old_ticket`) and dropped by the thin client.
- **In the code:** `www/place_holder.html` (`savedNote` in the P326 model; `lsApi.saved(fid, note)`);
  `integrations/drive/workspace.js` (`saveDownload` adds `fileId`). Tests: `tests/test_desk_localsend.py`
  (`savedNote`, Drive's `fileId`), `tests/test_thinclient_sessions.py` (`LocalSendRecord`).
- **Not checked yet:** that our oCIS answers an upload with `OC-FileId`, and that `<Drive>/f/<id>` opens the file for
  its owner; without the id the record keeps the path only.

## The four waiting icons and the Frappe menu (P179, P180; owner, 4 December 2026)

| Icon | Number | Click |
|:--|:--|:--|
| Mail | unread in the inbox | opens Mail |
| Chat | unread messages and invitations | opens Chat |
| The logo | approvals and open tasks together; grey, red as soon as a task is overdue | the page under it |

**From 28 December 2026** (owner: "approvals & tasks will go under cockpit (logo) as tabs"; replaces their two icons of
4 December) the page under the logo has three tabs: **Home**, the page as it was; **Approvals**, only "Needs my decision",
with the number of decisions; **Tasks**, only "My work" (Mine | Team), with the number of open tasks, or in red the overdue
ones. It is one page: a tab hides the other parts (`homeTabs` in `www/place_holder.html`, `data-tab` in
`public/team_tasks/inbox.css`). The same in a phone's browser, on the thin client and in the Windows client, whose notices
about an approval or a task open the tab. The logo comes back to the tab that was left; clicked again, with that page in front, it opens Home. Alt + the key above Tab always opens Home
(owner, 28 December 2026: "ok build c"). The numbers are read every
minute, when the page under the logo comes to the front, with its list, and after a document was saved or decided in the Desk
(at most every 5 seconds); without an answer in 15 seconds they go. Test: `tests/test_desk_home_tabs.py`.

No number means not known yet (Mail or Chat not signed in) or nothing waiting. Counts refresh every minute
(`portal.desk.counts` for approvals and tasks). Inside the Desk on a computer the Frappe left pane stays on every
page, and one foldable menu section is open at a time. No settings, and no step a person does by hand.

### Added the same day (owner, 4 December 2026)

- **Top bar:** Mail and Chat (until 28 December 2026 Approvals and Tasks too) stand beside the brand icon in place of the coloured Mail and Chat; the
  other applications have plain single-colour outlines; the person's button is the initial in a thin ring.
- **Phone menu:** on phones one list: the app's modules, the one on screen unfolded, screens indented, a module's own
  headers one step further; unfolding changes no page, one at a time; a page without the framework's header gets a slim
  one that opens the menu. Computers keep the left pane and the flat module list.
- **Phone title arrow** (owner, 4 December 2026): the arrow beside a module's title opens the menu, as the title does.
- **Editor (P61):** the header is ours while a file loads; the logo's centre is above Save; About opens at the top left
  in grey; Drive's file menu button takes the file name's colour and appears only in its place.
