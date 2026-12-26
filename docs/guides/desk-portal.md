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
- the **person's button**: About, font size, mode (light, dark, automatic) and **Sign out**.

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
- `tests/test_desk_localsend.py` (P326).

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
  note says "Saved to Drive, Personal, Downloads: <file>". The file is in their own Drive folder `Downloads`; a name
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
steps, each with its own agreed screens.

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
| One of Admin's pages did not open (no answer in 20 seconds, an error page, or no page) | "This page did not open. Nothing was changed." and a button "Try again" | Try again |
| A page refuses the person (access removed) | The page's own refusal, as before | — |
| A list inside a page did not load (Devices, Sessions, Thin clients, LocalSend transfers) | "The list did not load. Nothing was changed. Press Refresh to try again." (was "The request failed.") | Refresh |
| Badges | The Admin icon and the Alerts tab: open alerts this person has not seen yet; the Thin clients tab: thin clients waiting for approval; 0 or unknown: no badge; over 99: "99+" | — |
| Going Home or to another application, and back | The tabs as they were, the same tab shown | — |
| Sign-out with unsaved work | The existing sign-out dialog | As before |
| Closing the browser while a file is saving | The browser's own "Leave site?" | Stay or leave |
| Signing in again, or reloading | Nothing reopens | — |
| ~~Ctrl+PageUp / Ctrl+PageDown~~ Ctrl+Tab, with Shift back (25 December 2026) | The next / previous tab of the application in front, round the end (thin client and Windows client; a PC's browser keeps the key) | — |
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
- An application with only its own page shows no row. Admin with one tab still shows its row, as Drive does.
- Nothing about the tabs is kept for the next sign-in or a reload.
- A file in its own window no longer counts against the limit of open files in the Desk; it is a separate page.
- The Admin pages are our own pages at the Desk's address: the Desk reads its keys pressed in them itself when a page has
  not the shared session script (`session.js`), which passes them on.
- Sign-out waits only for pages that answer (another application's page, or one of ours with `session.js`).

**Not decided by the screens, done this way** (to be confirmed by the owner): "Websites" (P374; "Web sites on thin clients" until 26 December 2026) stays
an application of its own (table C does not list it); the column heading "Status" in the Thin clients section; when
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
| Ctrl+Tab, with Shift back (25 December 2026) | The next / previous tab; Ctrl+PageUp / Ctrl+PageDown are the editor's own again | — |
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
| Desk → Drive | `{source:'cloud-desk', type:'open-here' \| 'open-elsewhere', path}` | the answer: open it here, or not (shown elsewhere) |
| Desk → Drive | `{source:'cloud-desk', type:'file-tabs'}` | the Desk keeps file tabs (every computer since P369 step 1; sent when Drive says it is ready); until then Drive holds nothing back |
| ~~Desk → Drive~~ | ~~`{source:'cloud-desk', type:'new-tabs'}`~~ | ~~a PC: open each file in a new browser tab~~; no longer sent since P369 step 1 (Drive still understands it; ignored after `file-tabs`) |
| Desk → Drive | `{source:'cloud-desk', type:'leave-file'}` / `'save-now'` | go back from a file already open elsewhere / save the text editor before closing |
| Editor → Drive | `{source:'cloud-editor-ui', type:'saving', value}` | changes are saving (true) or saved (false) |
| Editor → Desk (to `window.top`; spreadsheets: P275's add-on; other editors: the start page) | `{source:'cloud-editor-keys', type:'file-tab', step: -1 \| 1}` | Ctrl+PageUp (-1) / Ctrl+PageDown (1) pressed in the editor (Alt+PageUp / Alt+PageDown until 20 December 2026); the Desk takes it only from a window inside the Drive page that is shown |
| Drive → Desk | `{source:'cloud-session', type:'file-tab', step}` | the same keys pressed in Drive's own page |

- **Setting** (Single doctype **Desk File Tab Settings**, System Manager, changes kept in the record's versions: who,
  what, when; rules in `portal/file_tabs.py`, read by `www/place_holder.py` into `#ph-filetab-data`; a save out of
  range is refused with `file_tabs_setting_out_of_range`, a value that is not a whole number with
  `file_tabs_setting_not_a_number`; a stored value out of range falls back to the default):

| Setting | Default | Range | Meaning |
|---|---|---|---|
| Files open at once (at most) (`files_open_max`) | 8 (owner, 20 December 2026; was 4) | 2 to 12, refused on save | How many files a person can have open at once in the Desk. One more is refused: the tab row says "Close a file first: up to <n> files can be open at once." and the file does not open. Why 4: every open file keeps its own Drive page and editor in the browser, and a 4 GB thin client is the tight case (owner, 16 December 2026) |

- Tests: `tests/test_desk_file_tabs.py` (the model in node, Drive's half in node with a stand-in router, the rest as
  text).

**Setup checklist:** nothing to set up (`bench migrate` creates **Desk File Tab Settings**; 8 files unless the admin
changes it; a value an admin already saved stays as saved). Deploy the Desk (ERP image), Drive's script (its new file name in
`web-with-picker.json`) and the editor's start page together; any of them alone behaves as before.

## Switching between the Desk's applications (P277, P198; thin client and Windows client)

**The key is replaced (owner, 25 December 2026, P198):** Ctrl + the key above Tab, by its place, with Shift one back; Ctrl+Tab is
for tabs now. The strip, its order and the "Web" window below stay; "User", the person's menu, is its last stop. All keys: ["The Desk's keys"](#the-desks-keys-the-menu-the-command-box-and-links-p198-third-build).
Where this section says Ctrl+Tab, read the new key.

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
| Alt+Home | Back to the Desk | unchanged |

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
  carries `?v=20261224-p198`); Drive's script (`workspace-20261224-erp.js`), Mail, Chat, Documents and the editor with
  their own releases; the Web window with the thin-client update. Until an application's release is out, Ctrl+Tab
  pressed inside it does nothing; it works from the Desk bar and the other applications.
- **Needs a real thin client to test:** Chromium in the Desk's kiosk (full screen) hands Ctrl+Tab to the page before
  using it itself, as it does Ctrl+PageDown; in the Web window (`--app`) it keeps no key.
- Code: `www/place_holder.html`, the model `appSwitchModel()` (between `P277-SWITCH-BEGIN` and `-END`) and its glue
  (`stepSwitch`, `finishSwitch`, `#ph-switcher`), run only when `thinClient` is set. Tests:
  `tests/test_desk_app_switch.py`. No setting.

## The Desk's keys, the menu, the command box and links (P198, third build)

**State:** built 25 December 2026, not released. Tried with real key presses in a headless browser; not on a thin client. The Windows
client's side is built and was tried with a stand-in Desk; the thin client's side (Lock, Switch off, `open-link`) comes with its next image.

### Workflow

| Keys (thin client and Windows client; a plain browser keeps its own) | What they do |
| --- | --- |
| Ctrl + the key above Tab, by its place on the keyboard (Shift: back) | The applications in rotation; "User", the person's menu, is a stop |
| Ctrl+Tab (Shift: back) | The tabs of the application in front |
| Alt+Space | The command box; in the Windows client only while it is in front |
| Alt+Home | The Desk's Home |
| Ctrl+PageUp / PageDown, Alt+PageUp / PageDown | Not ours: the editor's own |
| Alt+F4, F5, Ctrl+R, Ctrl+F5, Ctrl+Shift+R, Ctrl+N | Nothing, in every frame |

| Situation | Text | Choices |
| --- | --- | --- |
| The person's menu, at the bottom | "Commands", "Lock", "Sign out"; on a thin client also "Switch off" | |
| The command box | "Type a command"; nothing fits: "No command found." | Arrows, Enter, Escape |
| Lock did not work | "It did not work. The screen is not locked. Try again." | "OK" |
| Switch off with unsaved work | "You have unsaved work in Mail. If you switch off now, it will be lost." | "Keep working", "Switch off anyway" |
| Switch off, another desk is in use | "Someone else is still signed in on this thin client. It was not switched off." | "OK" |
| Switch off during an installation | "The thin client is installing something. Try again in a few minutes." | "OK" |
| Switch off did not work | "It did not work. The thin client is still on. Try again." | "OK" |
| Administrator's page "Commands", a wrong address | "Only pages of our own apps can be opened. Nothing was saved." | Correct it |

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
- Tests: `tests/test_desk_keys.py`, `tests/test_desk_commands.py`.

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
| A request for help, a file somebody offers with LocalSend | until answered, cancelled or ended |
| A website approved or refused; a file not saved; a file back from the archive | until opened in the list, answered or closed (×) |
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
need it?", or says "This site is not allowed." The answer comes in the fixed place. An older thin client does not name
the address: then the Desk only says "This site is not allowed." The same site never fills the place: its message is replaced, and the
question opens by itself once in ten minutes, after that it waits in the fixed place with "Ask" (a page may be refused without a click).

**Files.** A download of our own applications, a file from a website and a file received with LocalSend go into the person's Drive, folder
Downloads, on both clients: "Saved to Drive → Downloads: <file>". A file already in Drive is not saved twice. (Replaced on 26 December
2026: on the Windows client a received file went to the PC's own Downloads folder.)

**The archive.** In "Add a file from Drive" a file in the archive says "In the archive" with "Ask for it", then "Coming from the archive".
"Open" beside "… is back from the archive" fetches the file from the address the ERP gives (`open`, only `/received-file?id=…` on our own host); without one there is no "Open". The link in the mail "The file you were sent is ready" does the
same, on both clients: a file goes to Drive and the person stays where they are; the page of an archived file ("Ask for it") opens in the
business system's place, after the work there is saved. On a thin client the page first goes to the Desk's own address (`session.js`).

**File requests in mail.** The Desk shows nothing itself. It hands Mail's question about a file link to the ERP and the answer back
([file requests](file-requests.md)); without an answer the mail looks as before.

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
`file_links.file_requests` (`state`, `ask`, for Mail), `thinclient_sessions.web_sites_api` (`sites`, `ask`, `answers`, `seen`, `record`), `file_archive.api` (`state`, `ask`, `news`, `seen`).

| Refusal | What the person reads |
|---|---|
| `device_unknown` | "This PC could not be confirmed. …" or "This thin client could not be confirmed. …" |
| `tc_not_proven` (sign-in on a thin client) | "This thin client could not be confirmed. …" with "Try again" |
| `already` | nothing: the open request shows |
| `nobody`, `too_many`, `not_signed_in`, `bad_request`, no answer | "Could not send. Nothing was sent." |
| `taken_by_other` | "Someone else is already helping <name>." |
| `not_allowed` for a helper | "The help has ended." |
| `never`, `not_address` (a website) | "This site is not allowed." |

The Desk has no setting of its own here. How long until "Nobody has answered yet.", how long a view lasts and how many requests are
allowed are the ERP's settings (`support_help/README.md`); the websites and their ticks are on the administrators' page.

### Setup checklist

1. The ERP with `support_help`, the websites' page and the support relay; then this page.
2. A thin client image or Windows client that says `support` and `web`. An older one keeps working without the new parts.
3. Try it: ask for help on one computer and answer on another; open Mail while the helper looks: the helper sees grey.
4. Tests: `python -m unittest tests.test_desk_notices tests.test_desk_windows_client tests.test_desk_keys` (the browser tests need
   Playwright and Chrome, headless).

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
| Approvals | decisions waiting, as in the Inbox | the Inbox's decisions |
| Tasks | open tasks; red with the overdue number when any is late | the Inbox's work list |

No number means not known yet (Mail or Chat not signed in) or nothing waiting. Counts refresh every minute
(`portal.desk.counts` for approvals and tasks). Inside the Desk on a computer the Frappe left pane stays on every
page, and one foldable menu section is open at a time. No settings, and no step a person does by hand.

### Added the same day (owner, 4 December 2026)

- **Top bar:** Mail, Chat, Approvals and Tasks stand beside the brand icon in place of the coloured Mail and Chat; the
  other applications have plain single-colour outlines; the person's button is the initial in a thin ring.
- **Phone menu:** on phones one list: the app's modules, the one on screen unfolded, screens indented, a module's own
  headers one step further; unfolding changes no page, one at a time; a page without the framework's header gets a slim
  one that opens the menu. Computers keep the left pane and the flat module list.
- **Phone title arrow** (owner, 4 December 2026): the arrow beside a module's title opens the menu, as the title does.
- **Editor (P61):** the header is ours while a file loads; the logo's centre is above Save; About opens at the top left
  in grey; Drive's file menu button takes the file name's colour and appears only in its place.
