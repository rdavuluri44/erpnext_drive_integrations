# ERP portal, SSO session and mobile (`portal-sso`)

Portal home, authentik SSO sign-in and global logout, shared-browser logout guard, idle proxy-session recovery (P01), native mobile login binding, web push, module header and placeholder/signed-out pages.

## Purpose

Turns ERPNext into the office portal behind authentik SSO: sign-in and global logout across apps, a shared-browser logout guard, recovery of menus after the SSO proxy session lapses while idle (P01), native mobile login binding, web push and the portal module header.

## Contents

- `erpnext_drive_integrations/portal/*`
- `erpnext_drive_integrations/public/session.js`
- `erpnext_drive_integrations/public/push-client.js`
- `erpnext_drive_integrations/public/push-worker.js`
- `erpnext_drive_integrations/public/two-level-menu-*.js`
- `erpnext_drive_integrations/public/module-header-*.js`
- `erpnext_drive_integrations/public/slash-search-*.js`
- `erpnext_drive_integrations/www/signed_out.*`
- `erpnext_drive_integrations/www/place_holder.*`
- `erpnext_drive_integrations/www/__init__.py`
- `tests/portal/**`

Excluded (owned by another module): `erpnext_drive_integrations/portal/test_refresh.py`

## Requirements

Modules: `erp-addon-shell`, `authentik-identity`.

authentik with an ERP proxy provider (forward auth) and an OIDC provider; Frappe Social Login Key for authentik.

## Reuse

Reusable for any Frappe 16 site behind an authentik forward-auth proxy: keep `portal/` plus `public/session.js` and `public/module-header-*.js`, and enable the `portal` feature.

## Configuration

On a new site run Frappe's setup wizard before `cloud_sso_enforced` is on: its last step signs in without the sign-in
service, which this setting refuses (the order: [custom_hr](../custom_hr/README.md), "The owner and the administrators").

Site config keys: `cloud_sso_enforced`, `cloud_sso_auto_provision`, `cloud_oidc_issuer`, `cloud_combined_site`, `cloud_dashboard_host`, `cloud_default_app`, `cloud_cookie_host_only`, `cloud_native_mobile_clients`, `cloud_native_app` (our native app's client and link file, P134; below), `cloud_native_mobile_enabled` (the old name `cloud_raven_mobile_enabled` is still read when the new one is absent), `cloud_push_enabled`, `push_relay_server_url`, `host_name`. A site's own portal look (unset = production's page): `cloud_portal_hide_entity_name` (no company name beside the logo), `cloud_portal_logo_height` (40 to 100 px), `cloud_portal_logo_position` (`{"top": px, "left": px}`, 0 to 80), `cloud_portal_clean_root_address` (show `/` instead of `/place_holder` where the host serves the portal at its root). Asset URLs are versioned by the runtime renderer.

### One computer session per person (P172)

A newer sign-in on a computer (no device claim, or `qr`) ends the person's older computer browsers on the site; the
phone app, a tablet and an Apple sign-in are never counted or ended, nor a browser a signed-in phone app hangs on
(`sso.app_browsers`: only while the app's token lives, and never a browser signed in as a computer).
The ended computer shows `/login` with "You signed in on another computer, so you were signed out here." until its
next sign-in (cookie `cloud_signed_out_elsewhere`). The registry gets `browsers.ended` at the migrate. No setting; the
guide is [sign-in](../../docs/guides/sign-in.md), "One computer session per person".

### Our native app's sign-in (P134)

The native Android app signs in in the phone's browser with Frappe's own OAuth (`frappe.integrations.oauth2.authorize`,
`get_token`, `revoke_token`; PKCE S256, required by our own hook `mobile.code_created` because Frappe alone does not require it; a public client without a secret) and comes back through the https App Link
`https://<this site's host><link_path>`. `portal/native_app.py` does the server's part from the site config key
**`cloud_native_app`** (set from the private deployment profile; on the test site the profile's `native_app`):

| Key | Needed | Meaning |
|---|---|---|
| `client_id` | yes | The OAuth client's ID, 8 to 40 small letters or digits. Not a secret; the app build carries the same (`erpClientId`) |
| `package` | for the link file | The Android app ID (`erpAppId`) |
| `fingerprints` | for the link file | SHA-256 fingerprint(s) of the app's signing certificate(s), `AA:BB:...` (32 pairs). Never in this repository; see `docs/sop/native-app-link.md` |
| `link_path` | no | The return link's path (`erpAppLinkPath`), default `/signed-in` (since 1 December 2026; before, `/app/signed-in`). Only `/signed-in` is accepted: Frappe 16 redirects `/app/*` to `/desk/*` with the query, so a return link opened in a browser would carry the sign-in code into the Desk. `/signed-in` is a plain page (`www/signed_in`) that drops the code from the address bar and says "Open the app"; the sign-in gate lets exactly that path through. Its host is always the site's own `host_name` |
| `app_name` | no | The client's name in the Desk, default `Unformat app` |
| `under_test` | no | `true` on production while the app is under test (P38): the client stays blocked there; a marked test copy opens it |

- **The OAuth client is made by code**, after every migrate and every test-copy bootstrap (`ensure_client`): named
  `client_id`, public (`token_endpoint_auth_method` None), Authorization Code, scopes `all openid`, marked
  `software_id` `erpnext_drive_integrations.native_app`. A client changed by hand is put back at the next migrate.
  A wrong value stops the migrate with the reason; without the key nothing is made.
- **Usable only when its tokens are accepted** (review of #217): the working redirect URI and "Skip Authorization"
  only while `cloud_native_mobile_enabled` is on and P38 does not block the app. Otherwise the client is put into
  P38's blocked state: only an `urn:blocked:` redirect URI (no browser can be sent there) and the consent page on
  (`urn:blocked:native-sign-in-off`, or `urn:blocked:production-test-only-app` for `under_test`). P38 never blocks on
  a marked test copy (`CLOUD_DEPLOYMENT_TIER` test and `cloud_test_copy`), so a refresh from production opens it
  there. A block made by hand with any other `urn:blocked:` URI is kept, not undone. A client this module made that
  the profile no longer names (the key removed, or another `client_id`) is blocked the same way: no usable client is
  left outside `mobile.clients()`.
- **Its tokens are accepted** by `portal/mobile.py` like those of `cloud_native_mobile_clients` (the master switch
  `cloud_native_mobile_enabled` stays needed), bound to the browser's sign-in session and PKCE S256.
- **`/.well-known/assetlinks.json`** answers the Digital Asset Links statement (`handle_all_urls` for `package` and
  `fingerprints`) to anyone, GET only; without a package and a fingerprint it answers 404. Frappe answers every
  `/.well-known/` path itself, so the proxy route `cloud-native-app-links` (`cloud-native-clients.yaml`) takes exactly
  that path and method past the sign-in gate, removes the identity headers and rewrites it to
  `/api/method/erpnext_drive_integrations.portal.native_app.assetlinks`. Nothing broader is opened.
- **The app's calls with its token** reach `/api/method/...` by GET and POST through the existing Bearer route: the
  route needs the Bearer header, and every request is checked first by `portal.mobile.check_access` (forward auth).
  There is no open `/api/`. The app's sign-out (`revoke_token`) carries its token, so it takes the same route.
- **How long a sign-in lasts.** Frappe 16.60.2 has no setting for it: its OAuth server is oauthlib's
  `WebApplicationServer` made without `token_expires_in`, so every access token lasts one hour (3600 s), and a
  refresh token is kept until it is revoked; we do not patch Frappe. Ours ends a native sign-in (any approved
  native client) at the first of:
  - **its maximum age** (owner, 1 December 2026): counted from the **passkey sign-in of the browser session** the
    app was authorized from (`sessions.created` in the registry; never later than the authorization), carried from
    token to token, restarted neither by a refresh nor by a new authorization from the same browser session (with
    "Skip Authorization" that would be silent). Past it, `mobile.refuse_expired_refresh` (before_request on the token
    endpoint, in every form Frappe accepts: `/api/method/`, `/api/v1/method/`, `/api/v2/method/`) refuses the refresh
    with **401 and the code `sign_in_expired`** and revokes that token pair at once; the app's calls with a token of
    that sign-in are refused, and the minutely cleanup revokes every other token of it. A browser session that is
    itself older than the maximum age gives no code: `mobile.renew_stale_browser_sign_in` ends it on this site and
    opens the authorization again, so authentik asks for the passkey first (and `code_created` refuses with
    `sign_in_expired` if that step is skipped). The registry's `signed_in` columns are added at the migrate;
    two workers adding one at once is not an error;
  - sign-out of the browser sign-in it came from (the ERP's sign-out, or authentik's back-channel logout);
  - the account being disabled.

  An authentik session that only runs out is not reported to the ERP; the maximum age is the backstop for that.
- **A renewal token is used once; a lost answer is retried by itself (RT-1, P216; the MD's rule "automatic, no
  human retry").** Frappe 16 never revokes the old pair at a renewal, so `mobile.guard_refresh` (before_request on
  the token endpoint, after the age check) and `mobile.token_created` do (registry columns `parent`, `replaced`,
  `used`, `reuses`). The old renewal token sent again gets a fresh pair, and the pair of the lost answer is revoked
  (`refresh_grace`), while that pair was never used (neither its access nor its renewal token) and within its access
  token's lifetime (Frappe's `expires_in`, one hour by default). There is no setting: a fixed short window would end
  sign-ins in a long tunnel. Any other reuse revokes every pair of that native sign-in (the same browser sign-in and
  app client; committed before the refusal) and answers **401 `refresh_reused`**; an ended sign-in answers
  `sign_in_ended`, revoked too. An app client left out of the configuration answers `client_revoked` and nothing is
  revoked (put back, the phones go on); only a deleted OAuth Client record ends its sign-ins. Racing renewals never
  leave two live pairs (a first use whose old token got a grace meanwhile fails at its insert with `refresh_raced`,
  which the app ignores when its other request holds the new pair; a grace's insert revokes the other pairs that
  token gave). A pair a grace revoked that calls again, renewal or any other call, ends the whole sign-in at once
  (`checked_token`, `refresh_reused`). The patch `mobile_push.patches.native_sign_in_chains` closes the renewal
  tokens from before the rule (each sign-in keeps its newest pair). Other OAuth clients are not touched.
- **The admin's request trace (TR-1, P216).** `trace.after_request` keeps one row per phone app request in App Request
  Trace (time, person, device kind, call name, outcome code, HTTP status, request ID, app version
  and, since P336, the server's own time in whole ms, `server_ms`; no values, places, record names or tokens); the gateway's passing `check_access` is not kept. Swept daily after
  `trace_keep_days`. Read by the admin's phone (`custom_hr.api.admin_request_trace`) and the Desk report "App
  Request Trace" (System Manager).
- **For the app's developer: do not rely on the id_token.** Frappe signs the `id_token` with HS256 using the
  client's secret, which Frappe generates for every client and a public app never has. The app cannot verify it, so
  it must not trust anything in it; it reads who is signed in from `bootstrap` (or `openid_profile`) with its
  access token.

### Settings (Desk, System Manager only)

| Setting | Where | Default | Range | What it does |
|---|---|---|---|---|
| Keep the app request trace (days) (`trace_keep_days`) | Native Sign-in Settings | 14 | 1 to 30, refused on save | TR-1: how long App Request Trace rows are kept; older rows are removed daily. Why 14: enough for a fault reported a week later, little kept |
| Maximum age of a phone sign-in (days) (`max_sign_in_days`) | Native Sign-in Settings | 30 | 1 to 90, refused on save | How long a native app sign-in lasts at most, from the sign-in itself. A change applies at once to the phones already signed in. Every change is kept in the record's versions (who, what, when). Why 30: the app asks for the fingerprint at every opening and an unused phone key is removed after 7 days, so this is only a backstop; 30 days means a field person signs in through the browser about once a month, which suits sites without signal |

The record type lives in the Mobile Push module (`mobile_push/doctype/native_sign_in_settings`, a Frappe module
folder); its default and range are kept in one place, `portal/mobile.py`, which also uses the default before the
record is first saved and logs and ignores a stored value outside the range.

## Tests

- `tests/portal/test_mobile.py`
- `tests/test_slash_search.py`
- `tests/test_two_level_menu.py`
- `tests/portal/test_native_app.py` (P134: the client, the link file, the token list, the proxy route)

Run all suites offline with `python tools/run_unit_tests.py` in the matching ERP Python environment.

## Licenses

- Frappe Framework — MIT — https://github.com/frappe/frappe
- authentik — MIT (core) — https://github.com/goauthentik/authentik

Upstream licenses are as published by each project; verify them at the pinned version before redistributing (LICENSES.md). This module's own code: AGPL-3.0-or-later (`LICENSE`; owner, 19 November 2026).

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude); changes follow the repository → permanent test → production workflow and are accepted by the owner (see AGENTS.md).

Test-site marker: on hostnames starting with `test.` or `test-` (enforced by the renderer) this module shows the shared TEST SITE marker, a 3px striped top line with a small tab, top window only, no layout space. Portal and Frappe apps: `session.js` (Desk, Raven, Insights) and `www/place_holder.html`.

## Branding

The portal page keeps its name (title and the company name beside the logo). The logo and favicons come from the tenant's private runtime profile (`company_logo`, `company_favicon_dir`); the repository ships neutral placeholders. The same logo is used in the menu's home button. With more than five apps the left-edge menu shows two balanced vertical columns (the home button is not counted); with five or fewer it stays one column (P58).

## Logout and sign-in

Every logout ends on the company website: `sso.LANDING`, rendered from the private profile's `landing_url` (default `https://www.<domain>/`). Apps hand over to the ERP's `/login?logged_out=1` or `/signed-out`. Sign-in asks for the passkey once: `max_age=600` instead of `prompt=login` with `max_age=0`; the callback accepts an authentication from the last ten minutes. `tests/test_logout_and_signin.py` pins both.

Signed-out hand-over (P56 follow-up): `/login?logged_out=1` and `/signed-out` forward to the landing page for top-level navigations only. A request made from an iframe (`Sec-Fetch-Dest: iframe`, for example a portal app frame that discovers the sign-out) gets the ERP's own frameable sign-out page, whose Sign in button opens in the whole tab, because the landing page refuses to be framed.


### The Desk's top bar (P111, P112)

The Desk has one always-visible bar. From the left: the brand icon (full screen), the applications (a strip that
scrolls inside its own space; Home first), on the test site the refresh button, and the person's button with
About, font size, mode and Sign out. There is no search box and no bell.

- **Search is each application's own** (owner, 30 November 2026: "its bad to generalize the search"; this replaced
  the Desk's universal search of 28 and 29 November). In the business applications it is a Search row above My
  Settings (P138).
- **Notifications are collected for the Inbox** (the bell is gone, owner, 29 November 2026; the Inbox becomes the
  Desk's home, P121). The Desk asks the business system itself (`portal.desk.notifications`) and sends every other
  application `type:'notifications?'`; the application answers from its own page with
  `{source:'cloud-session', type:'notifications', items}`, where an item is a title, a detail and a path. The Desk
  opens a path only inside the application that named it (`type:'open'`). Other messages: `look` (font size and
  mode), and the sign-out ones below.
- **About** (`portal.desk.about`): our application's name, version and repository; the installed Frappe
  applications; the other applications from `portal/components.json`, written by `tools/about_components.py`.
  Run that tool after a pinned image changes; a test fails otherwise.
- **Addresses:** `/place_holder#drive` shows an application, `/place_holder#drive:/files/...` a place inside it,
  `/place_holder#open:/desk/...` a page of the business system. The proxy sends a person's page visit to an
  application's own address there (P112, register PROXY-7).

### The Desk's tab row for every application (P369 step 1)

One tab row under the Desk bar for every application that has tabs, its own page the fixed first tab (owner,
22 December 2026: "editor tabbed view we built for TC / pl make it default on pc too"; screens agreed 23 December
2026). Step 1: Drive with its files, now on every computer, and on a PC "Open in its own window" on a file's tab (a new
window of the same browser, Drive's page without the Desk bar: `/place_holder?own_window=1#drive:<file>`); Admin with
the tabs Admin, Alerts, Devices and Thin clients (`/thin-clients`: Thin clients, Sessions, LocalSend transfers), each
for those its page lets in, with badges. Ctrl+Tab moves between the tabs (see "The Desk's keys" below). Workflow, texts, rules
and code: `docs/guides/desk-portal.md`, "The Desk's tab row for every application"; tests `tests/test_desk_tabs.py`.

### Files open at once: the file tabs (P277)

~~On thin clients only (owner, 18 December 2026: "tabbed editor i asked only in thinstation. looks like miscommunication. on OS browser dont need it"; P219's thin-client mark decides). On a PC each file Drive
opens goes to a new browser tab and Drive's page in the Desk stays where it was; no tab row, no ▦, and
Alt+PageUp / Alt+PageDown do nothing in the Desk.~~ Replaced 22 December 2026 by P369 step 1: the same tabs on every
computer. On a thin client: with two or more files open in the editor, a row of file tabs under the Desk bar: ▦ (every open file as a tile),
then one tab per file; a click switches, × closes that file (after its changes are saved:
"Saving… the file closes when it's saved."); Ctrl+Tab moves between the tabs (~~Ctrl+PageUp / Ctrl+PageDown~~ until 25 December 2026, P198). Each open file keeps
its own Drive page and editor alive. At most `files_open_max` files are open at once (default 4); one more is refused
with "Close a file first: up to 4 files can be open at once." (the number is the setting's). Workflow, rules, messages
and code: `docs/guides/desk-portal.md`, "Files open at once"; tests `tests/test_desk_file_tabs.py`.

Settings (Single doctype **Desk File Tab Settings**, System Manager, every change kept in the record's versions: who,
what, when; checked on save, refusals `file_tabs_setting_out_of_range` and `file_tabs_setting_not_a_number`; a stored
value out of range falls back to the default; rules in `portal/file_tabs.py`):

| Setting | Default | Range | Meaning |
|---|---|---|---|
| Files open at once (at most) (`files_open_max`) | 4 | 2 to 12, refused on save | How many files a person can have open at once in the Desk. One more is refused: the tab row says "Close a file first: up to <n> files can be open at once." and the file does not open. Why 4: every open file keeps its own Drive page and editor in the browser, and a 4 GB thin client is the tight case (owner, 16 December 2026) |


### The Desk's own search, focused with "/" (P31)

The earlier custom "Command" field was removed (owner, 2 December 2026: "lets live with default search as it was
already"). ERPNext's own search bar (the awesomebar) is unchanged. `public/slash-search-*.js` only lets **/** focus
that bar, as in many web apps: it does nothing while the person is typing in a field, with a modifier held, or with a
dialog or menu open, and it does nothing if a newer Frappe already handles "/" itself. It never changes what the
search does.

### The module switcher as one 2-level dropdown (P170)

The "choose module" button at the top of every Frappe app (ERPNext, Frappe HR, India Compliance) opens one proper
dropdown instead of Frappe's cascading pop-up (owner, 2 December 2026: "make it a single proper dropdown, not a
popup ... 2-level drop down with a little indent for 2nd level"). `public/two-level-menu-*.js` is a shared helper
(`window.ufTwoLevelMenu`) that draws a single scrollable panel: level 1 is each module of the current app; level 2
is that module's own screens, indented. It is an **accordion** — one module's screens are open at a time, and
opening a module collapses the previously open one (owner, 2 December 2026: "when one dropdown is clicked, close
earlier. it saves space & clutter"). The current module opens by default. Keyboard: Up/Down move, Enter opens,
Escape closes; it closes on an outside click. Everything shown is already permission-filtered by Frappe
(`module_sidebars`). The helper is reusable, so Insights and, later, Builder (P171) use the same dropdown. Non-Frappe
apps (Drive, Mail, Documents, Chat) are separate and keep their own menus.

### Sign-out on the Desk (P53)

Sign out is the last item of the menu of the person's button in the top bar. The bar is always visible (P111;
this replaced the first step of P53, where it showed on the Desk home only). Sign out asks every open
application for unsaved work (`{source:'cloud-desk', type:'unsaved?'}`), warns the person, tells each application to
end its own session (`type:'signout'`), waits at most 2.5 seconds for their `{source:'cloud-session', type:'logout'}`
answers, then calls `finish_logout`. Inside the Desk each application's own sign-out item is hidden by that
application's script (`session.js` here; Drive, DMS and webmail in their modules). Opened on its own, an application
shows "Back to home" instead. Messages are accepted only between the Desk's address and its own frames.
`tests/test_desk_signout.py` pins both sides.

### The Web app on thin clients (P219)

On a thin client (the Desk opened with `?thinclient=1`; kept in `localStorage['thinclient']` and the cookie
`cloud_thinclient`, because each sign-out clears the site's storage) the bar shows a **Web** button for people Desk App
Access allows (application `Web`). It opens the thin client's sandboxed web window through the thin client's helper
(`http://127.0.0.1:8768`), adds files from Drive to it, saves its downloads into the person's Drive (Personal,
Downloads) through the Drive page with the person's own sign-in, and at sign-out offers the downloads not saved yet
before anything else (`signoutChecks`), then ends the web session as the sign-out goes ahead (`signoutEnds`). The
rules are in `portal/web_app.py`; the workflow, the helper's calls and the refusal codes in
`docs/guides/thin-client-web.md`.

Settings (Single doctype **Desk Web Settings**, System Manager; checked on save, refusals `web_setting_out_of_range` and
`web_setting_not_a_number`; a stored value out of range falls back to its default):

| Setting | Default | Range | Meaning |
|---|---|---|---|
| `downloads_check_seconds` | 4 | 2 to 60 | How often the Desk looks for new downloads while the web window is open (also on every return to the front) |
| `handover_max_mb` | 100 | 1 to 100 | The largest Drive file a person may add to the web browser |
| `locale` | India | India, United Kingdom (refusal `locale_not_offered`) | The site's locale (owner, 22 December 2026): System Settings' date format, number format (India `#,##,###.##`) and first day of the week while untouched, and the office editor's region (India en-IN); `site_locale.py`, `tests/test_site_locale.py`, guide `docs/guides/office-editor.md` |

`tests/test_desk_web_app.py`.

### The Desk in the Windows client (P198, step 1)

The Desk recognises the Windows client only by `window.desktopClient`, which that program sets in the Desk's top page
before any script (`integrations/desktop-client/CONTRACT.md`, section 3). Elsewhere it is missing and nothing changes.
The code is the marked block `P198-WC` at the end of `www/place_holder.html`, with small conditions at the shared parts:

- **As on a thin client:** the tab row and the Desk's keys ("The Desk's keys" below), also from inside an
  application's page and the office editor; no "Open in its own window". **Left out:** the calculator, clock, calendar,
  volume, the Web app and the "Thin client v1.N" line; none of the thin client's helpers is called, also when the
  address says `?thinclient=1`.
- **LocalSend:** the same screens over `helper()` (`<base>/localsend/...`, the token in `X-Thinclient-Web-Token`), read again
  at the event `helper`. An entry under `received` means that the helper has put the file in the PC's Downloads: the Desk
  says "The file is in your downloads." once and answers `saved` with `{"result": "accepted"}`; an entry with
  `"failed": true` shows "Could not save the file. Nothing was saved." and answers `failed`. No bytes are read here.
- **The transfer record:** the page asks the server for a ticket (`thinclient_sessions.localsend_api.windows_ticket`) and
  hands it to the helper (`/session/status`, `/session/begin`), when the helper comes and every 30 minutes; LocalSend
  works only after that. See `thinclient_sessions/README.md`.
- **Who sends or receives:** while the helper has a person and an address, the page hands it a statement of the ERP every 5
  minutes (`/localsend/statement`). For a peer or an offer with a statement it asks `check_statement` with the address the
  helper gives; only a yes shows the full name and the green tick, for 2 minutes, then it asks again. Until the answer is
  there, on a no and on an error: the question mark. The question of an offer is shown at once and changes when the answer
  comes.
- **The approval's renewal:** at the sign-in and every 6 hours the page takes a challenge from the ERP to the helper
  (`/renewal/proof`) and the proof back; it shows nothing. See `private_network/README.md`.
- **File and sign-in notifications:** `notify('file', n)` when the number of waiting offers changes (0 first when another offer
  took the place of one gone); `notify('signin', 1)` once from `session.js` when the sign-in ended while the window was put
  away, not after the person's own sign-out. `open` with `file` shows the Accept / Decline question, with `signin` a page whose
  sign-in ended goes to the sign-in.
- **Counts:** `notify(kind, count)` for `approval`, `mail`, `chat` and `task` (overdue only), each time the Desk reads them;
  while the window is put away too, once a minute as in front. `open` brings the place to the front.
- **Unsaved work:** the open pages are asked every 5 seconds, between pages only, and `unsaved(names)` is called when the
  answer changed. **Sign-out:** `signedOut()` from the Desk's sign-out, an application's, and `session.js` for a session
  that ended elsewhere (also by a sign-in on another computer, P172), which it checks once a minute while put away.
- **Without a connection:** `keepOffline(inbox, tasks)` after each reading of the Inbox; see `team_tasks/README.md`.
- **Update:** the event `update` shows "An update is ready. Restart to finish it." with "Restart now"
  (`restartForUpdate()`) and "Later" (hidden for 4 hours, the thin client's default).

One computer session per person (P172) counts the Windows client without anything added: its sign-in carries no device
claim, or `qr`, as any browser on a computer. No mark is sent or read, so none can be copied to get round a rule; a person
in the "thin client only" group is refused by the sign-in service, as in any browser. No setting.

`tests/test_desk_windows_client.py`.

### The Desk's keys, the menu, the command box and links (P198, third build, 25 December 2026)

The same on a thin client and in the Windows client; a plain browser keeps all its own keys. Interface with the two
programs: `integrations/desktop-client/CONTRACT.md`, sections 9 and 10.

| Keys | What they do | Replaced |
|---|---|---|
| Ctrl + the key above Tab, by its place (Shift: back) | the applications in rotation, most recent first; "User", the person's menu, is the last stop | ~~Ctrl+Tab~~ (24 December 2026) |
| Ctrl+Tab (Shift: back) | the tabs of the application in front | ~~Ctrl+PageUp / Ctrl+PageDown~~ (20 December 2026) |
| Alt+Space | the command box | new |
| Alt+Home | the Desk's Home | new |
| F5, Ctrl+R, Ctrl+F5, Ctrl+Shift+R, Ctrl+N, Alt+F4 | nothing | new |
| Ctrl+PageUp / PageDown, Alt+PageUp / PageDown | not ours: the editor's own | |

- **Wherever the focus is.** One function, `deskKey(event)`, stands in the same words in the Desk and in every page it
  shows (between `DESK-KEYS-BEGIN` and `DESK-KEYS-END`; a test compares them). Our own pages read
  `window.top.__cloudDeskKeys` (`session.js`), or the Desk listens in them itself; another site's page is told
  `{source:'cloud-desk', type:'keys', on:true}` together with the look; Drive tells the office editor
  `{source:'cloud-desk-tabs', keys:true}`. A page answers `window.top` with `{source:'cloud-desk-keys', type:'key', key}`,
  `key` one of `app-next`, `app-previous`, `tab-next`, `tab-previous`, `commands`, `home`, or `ctrl-up`.
- **Never twice.** The Windows client sends the same names as its event `key`. A press reported by both within 400 ms counts once
  (`keyGate`). It may tell of a quick press after Ctrl was let go: the strip then switches at once; if the release is never
  seen, after 5 seconds.
- **Menu:** Commands; Lock (`desktopClient.lock()`, on a thin client the message `lock`); Sign out; Switch off (thin client,
  message `switch-off`). Lock and Switch off show only when the program's list `can` names them. The
  Desk posts `{type:'thinclient-lock-ask' | 'thinclient-switch-off-ask', id}` to its own window, as for the volume, and takes
  `{type:'thinclient-lock' | 'thinclient-switch-off', id, ok, error?}` only from that window, its own origin and with that
  `id`; no answer in 20 seconds is a failure. Switch off asks first when there is unsaved work, a file is saving, or a download of the Web browser could
  not be saved; after the thin client's yes the Desk signs out as always, without a second question, and the PC powers off
  once nobody is signed in.
- **Command box:** every application and tab, the administrators' commands, Lock, Sign out, Switch off, light and dark
  mode. It finds commands, not content. Arrows, Enter, Escape; for a screen reader a combobox with its list.
- **Administrators' page "Commands"** (doctype `Commands`, rows `Desk Command`; only System Manager reads and writes it;
  changes are in its history): Name, Page it opens, Who sees it (a role; "All" is everyone; a second role is a second row).
  `portal/commands.py` accepts an address of the business system (`/desk/…`, `/insights`), Drive, Mail, DMS, Chat, Admin
  and Cameras, written as the browser shows it. Refusal: `NotOurPage`, "Only pages of our own apps can be opened. Nothing
  was saved." It is checked at saving, each time the Desk opens, and by the Desk. No scripts, and a command gives no right.
- **Links to our own pages** open in the running Desk: the Windows client's event `open-link`, the thin client's message
  `open-link`, a new address after the `#`. One rule for all of them (`deskLink`), also for `#open:`, `?open=` and the commands:
  `/desk/../api` and the like are refused. An open page of the business system goes there through its own router, without
  loading again. The thin client is answered at once, before unsaved work
  is asked about: without an answer in 2 seconds it loads the Desk again. After the thin client's message `blocked` (it closed a window
  whose page is not allowed) the Desk says "That page is not allowed on this thin client."
- **`site` in `open-link`** is an application's id or the origin of one of our sites (`https://files.example.com`), as the
  Windows app sends it. An origin counts only when it is exactly the origin of an application this person has; with several
  on one origin, the one whose address or tab is the longest beginning of the path, else the first. A bare address (`/`)
  brings the application to the front as it is. No match: nothing opens and nothing loads again.
- **A link to the Desk's own address** (`/`, `/place_holder`) never loads it again: the Desk comes to the front as it is and
  opens the place the address names (`#open:`, `?open=`, `#drive:…`) if that is one of ours.
- **Only the person moves the keyboard.** The Desk gives an application's page the keyboard once that page can hand the Desk's
  keys over, so Alt+Space works while a page is still loading. While a question, the command box, a menu or the strip of
  applications is open, a page that takes the keyboard (as it finishes loading, for example) loses it again at once: nothing
  typed lands in the page behind. After Alt+Space in an application's page the Desk hears of the key a moment later: until the
  command box has the keyboard, the page sends the letters on to it (`type:` and the letter, `deskTyped` in the shared block of
  the Desk's keys) and does nothing with any other key, for at most 1.5 seconds. When the last of them closes, or the
  calculator, the page that had the keyboard before has it again. A click beside an open menu closes the menu and does nothing else.
- **What counts as unsaved** at Sign out, Switch off and for the Windows client's `unsaved(names)`, each under its
  application's name: the open form of the business system; a mail being written; a chat draft; a Drive file, in a tab or not,
  whose changes ONLYOFFICE has not saved yet, with a cell still being typed in, or with text not saved; a file that is open
  but does not answer in 1.5 seconds; and, in Admin's tabs, something typed or chosen and not saved. A page of ours says the
  last one with `window.cloudUnsaved()` (asked by `session.js`; an error counts as unsaved). A page with something to type
  must have it; a test checks that.
- **Nothing unsaved is replaced.** A file opens in a tab of its own. An application with one place is asked first; with
  unsaved work the link waits and opens once the work is saved (looked at every 2 seconds; the newest link counts). A
  file for which there is no room waits until one is closed.

`tests/test_desk_keys.py` (real key presses in a headless browser), `tests/test_desk_commands.py`.

### Isolated test identity

A marked test copy can set `cloud_test_identity_origin` to its dedicated Authentik HTTPS origin. Its
`cloud_oidc_issuer` and Authentik Social Login Key must use the same origin. The ERP logout then ends the
session at that test issuer. The test provider can use Authentik’s session invalidation flow for account switching,
and send back-channel logout tokens to the ERP test site. Test providers sign out through `test-app-logout`, made by
`integrations/authentik/configure_test_clients.py`: it ends the session, then goes to the test ERP's `/signed-out`,
which forwards to the landing page, as production's `cloud-app-logout` does (P133, 1 December 2026).
