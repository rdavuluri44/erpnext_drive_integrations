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
- `tests/test_desk_web_app.py` (P219).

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

## Files open at once: the file tabs (P277; owner, 16 December 2026)

**Why:** a second file opened in the editor covered the first one, and the only way back was to close it (owner,
16 December 2026). The same on a PC and on a thin client.

**What a person sees** (the agreed table, owner: "agreed, go", 16 December 2026; no other text on the screen):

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
2. From inside that file (the editor's Open dialog and its "Files changed recently", P275, or any other way Drive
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
- At most `files_open_max` files are open at once (default 4, range 2 to 12). One more, from anywhere (inside a file,
  the Open dialog, a Desk link, Drive's list), is refused: the file does not open and the row shows the agreed text
  until a file is closed or another tab is chosen. A file already open is still shown. Counted: every open file,
  also one asked for by a link that Drive is still opening.

**Memory:** every open file holds a Drive page and an editor. Measured on the test site (P277's pull request #405):
about 0.8 GB for the Desk with one file, and 35 to 80 MB for each further empty file; real workbooks hold more. Hence
the limit, default 4 (owner, 16 December 2026), for 4 GB thin clients.

**In the code:**
- Desk: `www/place_holder.html`, block "P277": the model `fileTabsModel()` (between `P277-MODEL-BEGIN` and `-END`:
  which page holds which file, what is shown, what Drive is told) and its glue (`fileTabs`, `paint`, `run`); the
  markup `#ph-filetabs` (the row) and `#ph-filetiles` (the ▦ tiles); `show()` and `openIn()` ask `fileTabs` first.
- Drive: `integrations/drive/workspace.js`, block "P277": reports what the page shows, asks the Desk before a file
  opens (through ownCloud Web's router, `beforeEach`; the first page the router shows is never held back; without an
  answer in two seconds the file opens in place), passes on the keys pressed in Drive and the editor's saving state.
- Editor: `integrations/onlyoffice/editor-wopi.ejs` (`onDocumentStateChange`, always on) tells Drive when changes are
  saving; `cloudFileTabKeys` sends Alt+PageUp / Alt+PageDown to the Desk from text documents, presentations, PDFs and
  diagrams (spreadsheets: the "Visible cells" add-on, P275, `scripts/sheetkeys.js`).
- Messages (all `postMessage`, each side checks the other's origin and that the sender is one of its own frames):

| From → to | Message | Meaning |
| --- | --- | --- |
| Drive → Desk | `{source:'cloud-session', type:'file', open, path, at, saving}` | what the page shows (a file in an editor, or the place `at`) and whether its changes are saving |
| Drive → Desk | `{source:'cloud-session', type:'open-file', path}` | a file is about to open in this page |
| Drive → Desk | `{source:'cloud-session', type:'open-file', path, link:true}` | a file (an editor address or Drive's link `/f/<id>`) asked for in a new window: it gets a tab, never opens in the asking page |
| Desk → Drive | `{source:'cloud-desk', type:'open-here' \| 'open-elsewhere', path}` | the answer: open it here, or not (shown elsewhere) |
| Desk → Drive | `{source:'cloud-desk', type:'file-tabs'}` | the Desk keeps file tabs (sent when Drive says it is ready); until then Drive holds nothing back |
| Desk → Drive | `{source:'cloud-desk', type:'leave-file'}` / `'save-now'` | go back from a file already open elsewhere / save the text editor before closing |
| Editor → Drive | `{source:'cloud-editor-ui', type:'saving', value}` | changes are saving (true) or saved (false) |
| Editor → Desk (to `window.top`; spreadsheets: P275's add-on; other editors: the start page) | `{source:'cloud-editor-keys', type:'file-tab', step: -1 \| 1}` | Alt+PageUp (-1) / Alt+PageDown (1) pressed in the editor; the Desk takes it only from a window inside the Drive page that is shown |
| Drive → Desk | `{source:'cloud-session', type:'file-tab', step}` | the same keys pressed in Drive's own page |

- **Setting** (Single doctype **Desk File Tab Settings**, System Manager, changes kept in the record's versions: who,
  what, when; rules in `portal/file_tabs.py`, read by `www/place_holder.py` into `#ph-filetab-data`; a save out of
  range is refused with `file_tabs_setting_out_of_range`, a value that is not a whole number with
  `file_tabs_setting_not_a_number`; a stored value out of range falls back to the default):

| Setting | Default | Range | Meaning |
|---|---|---|---|
| Files open at once (at most) (`files_open_max`) | 4 | 2 to 12, refused on save | How many files a person can have open at once in the Desk. One more is refused: the tab row says "Close a file first: up to <n> files can be open at once." and the file does not open. Why 4: every open file keeps its own Drive page and editor in the browser, and a 4 GB thin client is the tight case (owner, 16 December 2026) |

- Tests: `tests/test_desk_file_tabs.py` (the model in node, Drive's half in node with a stand-in router, the rest as
  text).

**Setup checklist:** nothing to set up (`bench migrate` creates **Desk File Tab Settings**; 4 files unless the admin
changes it). Deploy the Desk (ERP image), Drive's script (its new file name in
`web-with-picker.json`) and the editor's start page together; any of them alone behaves as before.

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
