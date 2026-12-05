# Our changes to upstream apps, and what to redo on an upgrade

This register lists every place where we change, patch, overlay or rely on the
internals of software we did not write. It is the list to walk before and after
upgrading any of them (P89, `AGENTS.md` "Our changes to upstream apps").

- **Re-apply:** our patch or copy of their file must be redone against the new
  upstream version (rebase, then rebuild).
- **Re-check:** it relies on their internals (function names, fields, page
  structure, routes, settings); confirm on the test site that it still works.
- **None:** nothing to do on an upgrade; listed so nobody wonders.

**Loud** means an upgrade that breaks it fails visibly (build error, migrate
error, crash). **Silent** means it stops working without an error: these are the
ones that need a deliberate check.

Details that cannot be public (host names, live object names, manual settings on
the live servers, the client brand) are in the private companion,
`docs/upstream-customizations-private.md` in the operations repository. It uses
the same entry IDs.

First version 26 November 2026, at `main` `fa4f28e`, built from the code, the
decision log, the retained record and the private records. Items marked
**to verify** were not confirmed from those sources.

## Upgrade checklist

Use this for every pull request that changes a version in
`deployment/upstream-lock.json` or `deployment/build-lock.json`, or an image pin
in `deployment/upstream-watch.json`.

1. **Before:** read the release notes and advisories (the security rule in
   `AGENTS.md`), then read this register's section for the app, plus
   "Several apps" and the private companion's section for it.
2. **Re-apply** every re-apply entry against the new version, in the same pull
   request. A patch whose anchor no longer matches must fail the build; never
   loosen the anchor to make it pass.
3. **Build and deploy the branch to the test site.**
4. **Re-check** every re-check entry, the silent ones first. Use the listed test
   where there is one, and a browser check where there is not.
5. **Record** in the pull request one line per entry: re-applied, checked and
   working, not affected, or broken and fixed. Note the new upstream version on
   each entry you touched in this file.
6. **Retire** workarounds that upstream has fixed: remove our code, update the
   entry and the `workaround` note in `deployment/upstream-watch.json`, and say
   so on the upstream issue.
7. **After promotion:** the release record names the entries checked, and the
   ones the test site could not cover.

Lessons from earlier upgrades and incidents are at the end of this file. Read
them before an upgrade of Frappe, authentik, Drive, Coolify or the host.

## Contents

- [Several apps: build and packaging of the ERP image](#several-apps-build-and-packaging-of-the-erp-image)
- [Frappe](#frappe)
- [ERPNext](#erpnext)
- [HRMS (Frappe HR)](#hrms-frappe-hr)
- [India Compliance](#india-compliance)
- [Chat (Synapse and the Matrix Authentication Service)](#chat-synapse-and-the-matrix-authentication-service)
- [Insights](#insights)
- [Payment apps and India Payroll](#payment-apps-and-india-payroll)
- [authentik](#authentik)
- [ownCloud oCIS and ownCloud Web (Drive)](#owncloud-ocis-and-owncloud-web-drive)
- [ONLYOFFICE Docs (office editor)](#onlyoffice-docs-office-editor)
- [Stalwart mail](#stalwart-mail)
- [Bulwark webmail](#bulwark-webmail)
- [Paperless-ngx (documents)](#paperless-ngx-documents)
- [Processing, databases and small components](#processing-databases-and-small-components)
- [Traefik (Coolify's proxy)](#traefik-coolifys-proxy)
- [Coolify](#coolify)
- [Host: Docker, Tailscale, TrueNAS, RustFS](#host-docker-tailscale-truenas-rustfs)
- [Mobile app (Expo, React Native)](#mobile-app-expo-react-native)
- [Frigate (camera recorder)](#frigate-camera-recorder)
- [Retired](#retired)
- [Lessons from earlier upgrades](#lessons-from-earlier-upgrades)
- [Open questions found while building this register](#open-questions-found-while-building-this-register)

## Several apps: build and packaging of the ERP image

Made against: frappe_docker `0ad1a11`, bench 5.31.1, Node 24.22.1, Yarn 1.22.22
(`deployment/build-lock.json`).

### BUILD-1 We rewrite frappe_docker's official Containerfile

- **What and why:** pins the Python base image by digest, Node, Yarn and bench to
  `deployment/build-lock.json`; adds our app sources, the Python constraints and
  the Node heap; clones Frappe from our pinned local copy. Reason: a
  reproducible build from public pins (`docs/deployment.md`).
- **How:** text replacement on upstream's file in `tools/prepare_erp_image.py`
  (around lines 41-59); `tools/build_erp_core.py`.
- **Upgrade:** **re-check** on every frappe_docker bump. **Loud** since P91: each of
  the seven changes must find its upstream line exactly once, or the build stops
  (`replace_once`), so a reworded line can no longer silently drop our pins. Still
  compare the generated `Dockerfile` with upstream's Containerfile for new lines
  that need a pin.
- **Tests:** `tests/test_prepare_erp_image.py` (each changed line stops the build).

### BUILD-2 Our copy of Frappe's nginx template

- **What and why:** a full copy of the official template with two changes: Origin
  is filled in only when the browser leaves it out, and the socket.io location
  passes it on. Reason: Frappe 16 rejects a realtime socket whose Origin differs
  from Host, and upstream's template forced Origin to the internal site name
  ("Invalid origin", `docs/idle-navigation.md`). (`absolute_redirect off` is
  upstream's own line, added in frappe_docker `eccae39`, not ours: checked
  26 November 2026.)
- **How:** `deployment/erp/frappe.conf.template`, copied over
  `resources/core/nginx/nginx-template.conf` at build and mounted at runtime
  (`deployment/stacks/erp.compose.json`).
- **Upgrade:** **re-apply** on every frappe_docker bump: rebase our two changes onto
  the new upstream template. **Silent:** new upstream directives are lost because
  our copy replaces theirs; upstream `main` has already changed this template
  since our pin, so the next bump must start from upstream's new file. Our fix
  has only static tests; "Invalid origin" is still listed as open in
  `docs/rebuild-verification.md`, so check realtime on test after any change.
- **Upstream security fixes carried by hand:** because our copy replaces theirs,
  a fix upstream makes in this template does not reach us through a
  frappe_docker bump. Carried so far: the forced-download rule for `/files/`
  (advisory GHSA-94mh-qq29-qwrf, high: the old rule matched lower-case
  extensions only, so an uploaded `poc.SVG` or `poc.HTML` opened in the browser
  and could run script in another user's session). Our copy has upstream's
  v4.3.0 rule word for word since 26 November 2026 (P97): any case, 14 file
  types. **Re-check** on every bump and whenever the daily watch reports a
  frappe_docker advisory: compare this rule and the rest of the file with
  upstream's. Also carried (P98, 26 November 2026): upstream's clearing of
  `X-Forwarded-SSL` and `X-Forwarded-Protocol` in the socket.io and backend
  locations, so the backend sees only the `X-Forwarded-Proto` this template sets.
- **Not carried yet, re-apply at the next frappe_docker bump (P98):** upstream's
  trusted-forwarding map (`TRUST_UPSTREAM_FORWARDED_PROTO`, frappe_docker
  `280fc962eb`). The nginx entrypoint in our pinned image does not fill in that
  variable, so the map would stay literal and every request would look like plain
  http. At the bump: take upstream's map together with their newer entrypoint, set
  `TRUST_UPSTREAM_FORWARDED_PROTO=on` for the frontend in `deployment/stacks/`,
  and change the test that guards this
  (`tests/test_realtime_origin.py`, `ForwardedHeaderTests`). Until then our map
  trusts `X-Forwarded-Proto: https` as upstream's "on" does; that is safe here
  because the public proxy trusts no forwarded headers from outside on its https
  entry point, the frontend is published only on the server's loopback address,
  and Gunicorn trusts only the frontend's own address.
- **Our own addition (P87, 29 November 2026):** the `/cameras/stream/` and `/cameras-authorize` locations and the
  `$camera_connection` map (FRIGATE-1). Not upstream's; **re-apply** them with the two changes above at every bump.
- **Tests:** `tests/test_realtime_origin.py` (Origin; forwarded headers, P98), `tests/test_files_forced_download.py`,
  `tests/test_cameras.py` (the camera locations).
- **Upstream:** reported privately to frappe_docker on 26 November 2026 (the Origin
  overwrite also switches off Frappe's own Origin check). Workaround to retire if
  upstream stops overwriting Origin.

### BUILD-3 Python constraints for the whole bench

- **What and why:** about 280 exact pins applied to every pip/uv install, so the
  reviewed environment is reproducible. `sqlglot` was raised to 30.22.0 for
  Insights 3.50.3 (commit `9ec7d2a`).
- **How:** `deployment/python-constraints.txt`, `tools/prepare_erp_image.py`.
- **Upgrade:** **re-check** on every app bump. **Loud:** resolver conflict at build time.
  No single pin has a recorded reason.

### BUILD-4 Node heap for frontend builds

- **What and why:** `NODE_OPTIONS=--max-old-space-size=3072`; the Insights frontend
  build ran out of memory on an 8 GB host with the default.
- **How:** `deployment/erp/Dockerfile.addon`, `tools/prepare_erp_image.py`.
- **Upgrade:** **re-check**. **Loud:** out-of-memory build failure if bundles outgrow it.
- **Tests:** `tests/test_rebuild_templates.py::test_addon_frontend_build_has_explicit_node_heap`.

### BUILD-5 Hand-made asset link for our add-on

- **What and why:** our app's `public` folder is linked into the bench `assets`
  folder instead of being built with `bench build`; our hooks reference those
  unbundled paths.
- **How:** `deployment/erp/Dockerfile.addon` (`ln -s`).
- **Upgrade:** **re-check** with `tools/verify_erp_assets.py`. **Silent:** 404s if bench
  moves the assets folder.

### BUILD-6 Asset manifest check

- **What and why:** fails when a file named in Frappe's `assets.json` or in any
  app's include hooks is missing. Reason: after a core upgrade, manifest entries
  pointed at files from the old image and Desk apps broke (`docs/retained.md`).
- **How:** `tools/verify_erp_assets.py` (reads Frappe's manifest format).
- **Upgrade:** **re-check:** run it after every upgrade; confirm it still finds the
  manifest (a changed format could make it pass falsely).

### BUILD-7 Payment assets manifest merged at backend start

- **What:** if `/opt/cloud-payment-assets.json` exists, it is merged into the
  bench `assets.json` before gunicorn starts.
- **How:** `deployment/erp/backend_start.py`.
- **Upgrade:** **re-check** whether it is still needed. **To verify:** nothing in the
  repository mounts that file and its purpose is not written down; probably a
  remnant of the manifest repair, and a candidate for removal.

### BUILD-8 PYTHONPATH for the payment apps and our app

- **What:** every ERP role puts the two payment apps and our app on PYTHONPATH.
- **How:** `CI_ERP_*_PYTHONPATH` in `deployment/stacks/inputs.json`;
  `deployment/stacks/erp.compose.json`.
- **Upgrade:** **re-check** whether still required. **Loud:** ImportError. The reason is
  not written down (**to verify**).

### BUILD-9 App list and site creation through a private Frappe function

- **What:** the configurator writes `sites/apps.txt`; `tools/initialize_erp.py` calls
  Frappe's private `frappe.installer._new_site(...)`.
- **Upgrade:** **re-check**. **Loud** (TypeError), but only when a fresh site is created.

### BUILD-10 Two apps pinned to commits on `develop`

- **What:** payment_integration_utils and razorpayx_integration publish no release
  tags, so they are pinned by commit (`deployment/upstream-lock.json`).
- **Upgrade:** **re-check:** move to tags when upstream publishes them; review the
  commit range by hand, because no release notes exist.


### BUILD-11 Face models fetched into the ERP add-on image (P95)

- **What (since 29 November 2026):** OpenCV Zoo's YuNet detector (`face_detection_yunet_2023mar.onnx`, commit
  `48b10fa`), AuraFace v1's recogniser (`glintr100.onnx` as `auraface_glintr100.onnx`, Hugging Face commit
  `af6d057`, about 260 MB) and MiniFASNet V2 and V1SE (`MiniFASNetV2.onnx`, `MiniFASNetV1SE.onnx`, release
  `weights` of yakhyo/face-anti-spoofing), with their licence files, each checked against its SHA-256 in
  `deployment/face-models.json`; written to `/opt/face-models` with a `model-id` file. Run by the
  `opencv-python-headless` 5.0.0.93 already in the image (pinned in `deployment/python-constraints.txt` through an
  upstream app). SFace (26 to 29 November 2026) is no longer fetched.
- **How:** `tools/fetch_face_models.py` in `deployment/erp/Dockerfile.addon`; the build stops on any checksum
  difference.
- **Relies on:** with OpenCV 5's graph engine, `FaceDetectorYN.setInputSize` after creation has no effect, so the
  engine creates one detector per photo size (`custom_hr/face_auraface.py`, found in the first engine test).
- **Upgrade:** **re-check**. A new recogniser, detector or line-up changes `model-id`, and every enrolled worker
  must enrol again (the service reports them as "needs re-enrolment"; the test crowd is ignored until it is made
  again with `tools/make_face_test_crowd.py`). An OpenCV upgrade (through an upstream app) re-runs the live engine
  test (`tests/test_custom_hr_face_engine.py`) in the new image. Training data of AuraFace and MiniFASNet is not
  published (P95, legal opinion).
- **Test:** `tests/test_custom_hr_face_engine.py` (pins, fetch refusal, image wiring; live part in the image).
- **Workaround to retire:** the per-size detector, once `setInputSize` works again in OpenCV 5.
## Frappe

Made against: v16.60.2 (`2df0425`).

### FRAPPE-MCP Frappe's MCP endpoint kept off (P187)

- **What and why:** Frappe's own data patch switches `System Settings` > `Enable MCP` on, which lets a desk user, or a
  token acting for one, drive ERP from an AI tool at `/api/v2/mcp`, general method calls included. We do not use it and
  have no rules or monitoring for it (owner, 5 December 2026).
- **How:** `erpnext_drive_integrations/bootstrap.py` sets `enable_mcp` to 0 after install and after every migrate, so an
  administrator who switches it on by hand loses it at the next release.
- **Upgrade:** **re-check:** after migrate, signed in as a desk user, a POST to `/api/v2/mcp` with the page's request
  token answers 404. Look for new switches or new entry points for AI tools (16.63.1 adds extra MCP roles, none unless
  set, and chat for people not signed in, only with a Flow agent marked Public).

### FRAPPE-1 Sign-in callback replaced (high priority)

- **What and why:** overrides `frappe.integrations.oauth2_logins.custom` with our
  callback, which re-implements the login flow with Frappe's internal
  `frappe.utils.oauth` functions and adds ID-token checks, the passkey approval
  claim and a freshness window. Reason: sign-in through authentik with passkey
  approval only. Falls back to upstream when single sign-on is not enforced.
- **How:** `override_whitelisted_methods` in `erpnext_drive_integrations/portal/hooks.py`;
  `erpnext_drive_integrations/portal/sso.py`.
- **Upgrade:** **re-check:** a fresh browser passkey sign-in on the test site (not a
  long-lived session). Loud if signatures change; **silent, and possibly a
  security regression,** if the meaning of the OAuth state changes. Read the diff
  of `frappe/utils/oauth.py` and `frappe/integrations/oauth2_logins.py`.
- **Tests:** `tests/test_logout_and_signin.py`, `tests/test_signin_settings.py`
  (fake Frappe, not real Frappe).

### FRAPPE-2 Request rewriting: portal redirects, logout, injected session script

- **What:** `before_request` sends `/desk`, `/login?logged_out`, `/signed-out` and
  deep Desk and Insights page loads into the portal, and logs out revoked
  sessions; `after_request` injects `session.js` into every HTML page (replacing
  `</head>`) and sets `Clear-Site-Data` and `Cache-Control: no-store`.
- **How:** `erpnext_drive_integrations/portal/sso.py`, `portal/hooks.py`.
- **Upgrade:** **re-check:** **silent** if Desk, login or logout routes change.
- **Tests:** `tests/test_portal_deep_link.py`, `tests/test_logout_and_signin.py`.

### FRAPPE-3 Legacy `?cmd=` calls refused on every path

- **What and why:** Frappe 16 runs `?cmd=<guest method>` on any path (audit AUTH-01,
  11 November 2026); we refuse any request with `cmd`.
- **How:** `erpnext_drive_integrations/portal/guard.py`; the same rule in
  `onboarding/respond.py`.
- **Upgrade:** **re-check** whether upstream still dispatches `cmd`; retire the guard if
  not. Nothing breaks if it stays.
- **Tests:** `tests/test_hook_composition.py`, `tests/onboarding/test_respond.py`.
- **Upstream:** frappe/frappe#48437 drops `cmd` dispatch in v17 (not backported);
  we asked there for an opt-in v16 setting (26 November 2026). Workaround until v17.

### FRAPPE-4 Desk logout replaced and idle sessions recovered in the browser

- **What and why:** replaces `frappe.app.logout` (shared-computer logout), checks
  `frappe.auth.get_logged_user` without following redirects, reconnects
  `frappe.realtime.socket` and renews the proxy session in a hidden frame after
  idle time. Reason: the sign-in proxy session (8 h) ends long before the Frappe
  session (170 h), and expired background requests failed silently
  (`docs/idle-navigation.md`, P01). Also draws the test-site marker.
- **How:** `erpnext_drive_integrations/public/session.js`, included through
  `app_include_js` / `web_include_js` and FRAPPE-2.
- **Upgrade:** **re-check** idle return, logout and realtime in the browser. **Silent** if
  `frappe.app.logout` or `frappe.realtime.socket` is renamed.
- **Tests:** static only (`tests/test_portal_deep_link.py`, `tests/test_logout_and_signin.py`).
- **Upstream:** frappe/frappe#39831 (historical, closed; not proven to be the same
  problem).
- **Sign-out on the Desk (P53):** inside the portal the same script removes the `logout` row
  from `frappe.ui.Sidebar.prototype.user_menu_options()`, hides a row labelled "Logout" or
  "Log out" in menus already drawn (also Insights' user menu), and answers the Desk's
  unsaved-work question from `cur_frm.is_dirty()`. **Upgrade: re-check** that no sign-out
  row shows in the Desk and Insights menus and that an edited form is reported. **Silent** if
  `user_menu_options`, the row's `name` or `cur_frm.is_dirty` changes.
  Test: `tests/test_desk_signout.py` (static).

### FRAPPE-5 Module header and menus drawn over the Desk sidebar

- **What and why:** hides upstream's dock, sidebar header, standard items band and
  Home row, restyles the sidebar, and adds our logo, module picker and fixed
  Edit Sidebar / Help / Search / Notification rows (`docs/retained.md` "Frappe Desk
  menus"). Also removes the "All apps" item: that was once done by editing
  upstream files on the server, and the next build brought it back
  (`docs/decisions.md`). Uses Desk internals such as
  `frappe.app.sidebar.current_module`, `get_sidebar_app()`, `open_module()`,
  `sidebar_header.menu_items()`, `frappe.boot.module_sidebars` and the `page-change`
  and `sidebar-expand` events.
- **How:** `erpnext_drive_integrations/public/module-header-20261115.js`, included
  from `portal/hooks.py`. Affects the ERPNext, HRMS, India Compliance, onboarding
  and Framework Desk screens.
- **Upgrade:** **re-check** visually in every Desk app after every Frappe upgrade.
  **Silent:** it returns early when an internal is missing, leaving a broken or
  duplicated header.
- **Tests:** `tests/test_app_menu_link.py` (static text checks only).

- **Inside the Desk (P111):** `session.js` hides the sidebar's own search, notification and help
  rows (`.standard-items-band`, `.navbar-modal-search-mobile`, `.sidebar-notification`, `.uf-help`)
  and applies the Desk's font size (page zoom) and mode (`data-theme`, `data-theme-mode`).
  **Upgrade: re-check** that the three rows are hidden inside the Desk and present outside it.
- **Phone bar inside the Desk (owner, 29 November 2026; made against Frappe 16.60.2):** `session.js` hides
  Frappe 16's phone tab bar (`frappe-mobile-nav.desk-mobile-nav`, shown under 768 px when the body has
  `has-mobile-nav`) inside the Desk at every width and sets `--desk-mobile-nav-height` to 0 so pages keep no room
  for it. Opened on its own, the business system keeps it. **Upgrade: re-check** a narrow window in each Desk
  application, inside the Desk and outside it; **silent** if the element, the class or the variable is renamed
  (the bar would show again, or a blank strip would stay).
- **The Desk's search** (29 November 2026) **was withdrawn on 30 November 2026** (owner: each application's own
  search, with its own filters, is better): the business system's own search screen and Ctrl+K work as Frappe made
  them; nothing of ours is involved.
- **Search row above My Settings (P138, owner, 1 December 2026; made against Frappe 16.60.2):** inside the Desk
  Frappe's own Search row (`.body-sidebar .navbar-modal-search-mobile`, in `.standard-items-band`) stays hidden, so
  the module header draws a Search row of ours (`.uf-search-row`) first in its rows; it clicks Frappe's hidden row,
  which opens Frappe's own search. It is hidden where that row is missing or already shown (an application opened
  on its own). **Upgrade: re-check** the row and a search in each Desk application; **silent** if Frappe renames
  the class (the row would be hidden).
- **User-menu rows (owner, 28 November 2026):** the module header draws My Settings, Manage Dock and Reload
  above Edit Sidebar and runs the entries of `frappe.ui.Sidebar.prototype.user_menu_options()` named
  `settings`, `workspace-selector` and `reload`; the user button (`.dropdown-navbar-user`,
  `.body-sidebar-bottom`) is hidden when no other entry is left. `session.js` hides Insights' "Collapse" control
  on `/insights`: in Insights 3.5 it is a clickable block (`div.cursor-pointer`, its `SidebarLink`), not a button;
  a pane folded earlier is opened once through its "Expand" before that goes too (29 November 2026). **Upgrade:
  re-check** the three rows in each Desk application and Insights' left pane; **silent** if the framework renames
  those entries or Insights changes the control (a row would do nothing or be hidden, the Collapse would show).

- **Phone layout like Mail (P153, owner, 1 and 2 December 2026; made against Frappe 16.60.2):**
  `public/narrow-layout-20261201.js` (after the module header). Under 768 px the page title is the menu (owner,
  2 December 2026: the menu button of the first version opened a copy of it, and is gone): the title's tap,
  `frappe.ui.mobile_nav.open_navigation` (Frappe's bottom panel with the dock row), is replaced on the instance by
  Frappe's own sidebar shown as a panel under the page head, only as big as its items: our CSS gives
  `.body-sidebar-container.expanded .body-sidebar` a fixed position under the head (`--uf-panel-top`, measured when
  it opens), `width:max-content` and `height:auto`, and hides the logo, the fixed rows and the framework's band in it,
  so it holds the module picker and the module's entries and section headers (`.section-item`, which open their
  items in place). The panel is opened after the title's click has finished: Frappe's sidebar closes itself on a
  click outside it, which closed it again on the same click. A page picked in it, a route change, Escape or a tap
  outside closes it. The module header's rows move to a bar of ours along the bottom (`.uf-bottom-bar`); each
  button clicks its row. On
  crossing 768 px either way it calls `frappe.ui.mobile_nav.close_sheet()`, `Sidebar.load_expanded_state()` and
  `apply_expanded_state()`, because Frappe decides the drawer or the full sidebar only when a page loads. On a
  desktop the folded sidebar (the rail) shows our rows as icons only. **Upgrade: re-check** in each Desk
  application at phone width and full width, widening and narrowing without a reload; **silent** if Frappe renames
  `open_navigation`, `close_sheet`, `load_expanded_state`, `apply_expanded_state`, `.title-area` or the drawer's
  classes, or `.section-item` and `.sidebar-item-label` (the title would do nothing, or the bottom panel would come
  back).

- **Insights at phone width (P153, owner, 1 and 2 December 2026; made against Insights 3.50):** a last block of
  `session.js`, on `/insights` inside the Desk only. Under 768 px the app frame's first child (the left pane, class
  `border-r`) becomes a panel under the page's `<header>`, only as big as its items (`.uf-insights-pane`, fixed,
  `width:max-content`, `height:auto`), opened by a menu button of ours at the start of that header; a backdrop beside
  the pane, a link in it, Escape or a new page closes it. In the panel the names stand beside the icons even when the
  pane is folded (its labels' `w-0 opacity-0` are overridden) and the pane's own Collapse/Expand row is hidden. At
  every width the pane's own drop-down (the menu button `aria-haspopup="menu"` in its first block, with the app's
  logo: Documentation, Join Telegram Group, Switch to Desk, Dark mode) is hidden (owner, 2 December 2026: "it serves
  no purpose"). **Upgrade: re-check** at phone width and full width; **silent** if Insights changes its frame or that
  menu button (no button, the pane stays, or the drop-down comes back).
- **Module homes (P179, 4 December 2026; re-check at every ERPNext upgrade):** ERPNext's modules open a home page of
  the module's own name, except Accounts (its home is the Workspace "Accounting"), Setup (its home is the Workspace
  "Home") and CRM (its menu lists no home first, so it opened on Lead). We show "Accounts" and "Setup" as those pages'
  headers and tab names, and open CRM on its Workspace "CRM" by overriding `Sidebar.module_landing_route` for that one
  module. Display and landing only: no record, address or permission changes. **Check:** the three modules open from
  the menu with matching headers on computer and phone; if upstream names them consistently, remove this.

### FRAPPE-6 Boot information rewritten (menus, dock, apps by role)

- **What:** relabels `bootinfo.module_sidebars[*].app` for our modules; filters
  `module_sidebars`, `dock` and `app_data` by role, rebuilding Desktop entries with
  the internal `frappe.desk.doctype.dock.dock.get_app_entry_set` and re-implementing
  `frappe.boot.get_app_data`; reads `DocPerm`, `Custom DocPerm` and `Has Role`
  directly; drops legacy `app_data` entries. The mobile API uses
  `frappe.boot.get_module_sidebars()`.
- **How:** `boot_session` in `erpnext_drive_integrations/hooks.py`; `bootstrap.py`,
  `onboarding/access.py`, `onboarding/api.py`, `custom_hr/web.py`.
- **Upgrade:** **re-check (high priority):** sign in as a limited role and as an
  administrator and compare the menus. **Silent** if bootinfo shapes change (menus
  show everything or nothing); **loud** (Desk does not load) if an internal moves.
- **Tests:** `tests/onboarding/test_access.py`, `tests/onboarding/test_api.py` (fake
  bootinfo shape).

### FRAPPE-7 Portal home built from Frappe's app list

- **What:** the launcher uses the internal `frappe.boot.get_app_data()` and hard-coded
  fallback routes `/desk/setup/home`, `/desk/hr-setup`, `/desk/build`.
- **How:** `erpnext_drive_integrations/www/place_holder.py`.
- **Upgrade:** **re-check** every tile opens. **Silent** (missing tiles, 404s).

- **The Desk's top bar (P111):** the page asks our `portal.desk.notifications` with the person's session, which
  reads `Notification Log` (unread, for the person). About lists `frappe.get_installed_apps()` with each
  application's `__version__` and its `app_title` hook. Search no longer calls the framework from the Desk: the
  person picks one application and that application's own search runs in its pane (FRAPPE-5's "The Desk's search
  in the business system"). **Upgrade: re-check** the notifications in the Inbox and About.

### FRAPPE-8 Items added to upstream sidebars at migrate

- **What:** "Field Attendance" in HRMS "Shift and Attendance", "Construction
  Schedule" in ERPNext "Projects", "Vendor Onboarding" and "KYC Amendment" in
  ERPNext "Buying", and an edit to the "HR Setup" custom sidebar, through the
  internal `add_site_sidebar_item`.
- **How:** `after_migrate` in `custom_hr/setup.py`, `onboarding/setup.py`.
- **Upgrade:** **re-check** the items appear. **Loud** (migrate fails) if the function
  moves; **silent** if upstream renames a sidebar.
- **Tests:** none.

### FRAPPE-9 Website Settings written on every migrate

- **What:** `home_page=place_holder`, `disable_signup=1`, favicon and app logo, with
  versioned addresses. Any change made in the settings screen is reverted at the
  next migrate (by design).
- **How:** `erpnext_drive_integrations/bootstrap.py`, `portal/combined.py`.
- **Upgrade:** **re-check:** **silent** if field names change.
- **Tests:** `tests/test_brand_assets.py`.

### FRAPPE-10 Sign-in key, site settings and OAuth clients written by the configure step

- **What:** creates the authentik Social Login Key, writes scheduler, mail-mute and
  host-name site settings, and on test copies rewrites OAuth Client redirect
  addresses or creates public clients.
- **How:** `erpnext_drive_integrations/operations/bootstrap.py` (run by bench, not on
  migrate).
- **Upgrade:** **re-check** field names.
- **Tests:** `tests/test_test_oauth_clients.py`.

### FRAPPE-11 Native-app OAuth codes and tokens bound to the browser session

- **What:** `after_insert` on `OAuth Authorization Code` and `OAuth Bearer Token`
  reads their fields and `frappe.form_dict` during the token request; an
  `auth_hooks` validator and a minutely cleanup revoke tokens. Used by our phone
  apps (Raven's phone app, the first client, went with Raven in P108).
- **How:** `erpnext_drive_integrations/portal/mobile.py`, `portal/hooks.py`.
- **Upgrade:** **re-check** a native-app sign-in on test. Loud (sign-in refused) or
  **silent** (binding skipped) if Frappe's OAuth provider changes how it saves these.
- **Tests:** `tests/portal/test_mobile.py` (fake Frappe).

### FRAPPE-12 Approval push uses workflow internals

- **What:** imports `get_workflow_name`, `get_doc_workflow_state`,
  `get_next_possible_transitions` and `get_users_next_action_data` from Frappe's
  workflow action module; `after_insert` on `Notification Log` and `Workflow Action`.
- **How:** `erpnext_drive_integrations/portal/push.py`.
- **Upgrade:** **re-check** an approval push on test. Fails only in the background job,
  so users **silently** get no pushes.
- **Tests:** none.

### FRAPPE-13 Push through the Frappe push relay

- **What:** posts to the relay's `notification_relay.api.*` as project `hrms`, using
  `Push Notification Settings`; the browser loads Firebase SDK 10.8.0.
- **How:** `erpnext_drive_integrations/portal/push.py`, `public/push-client.js`.
- **Upgrade:** **re-check** when Frappe or HRMS change their push setup. **Silent.**

### FRAPPE-14 Proxy routes that name Frappe endpoints

- **What:** routes that bypass or forward-authenticate
  `/api/method/frappe.integrations.oauth2.get_token`,
  `/api/method/frappe.push_notification.auth_webhook`, Bearer `/api/`,
  `/private/files/` and `/socket.io`.
- **How:** `deployment/config/proxy/cloud-native-clients.yaml` (was `cloud-raven-native.yaml` until P108),
  `cloud-push-registration.yaml`.
- **Upgrade:** **re-check:** **silent** if an endpoint is renamed (it falls behind the
  sign-in gate, which breaks mobile sign-in and push registration).
- **Tests:** `tests/test_rebuild_templates.py::test_test_ingress_has_production_native_app_routes`
  (structure only).

### FRAPPE-15 Realtime server: Node preload that wraps Frappe's code (high priority)

- **What and why:** a `--require` preload replaces `Module._load` to wrap
  `frappe/realtime/middlewares/authenticate.js` and `socket.frappe_request`, and
  overrides `fetch` so callbacks to the backend carry the verified ingress
  identity and the public Host ("Frappe 16 realtime adapter").
- **How:** `deployment/erp/netbird_realtime.cjs`, `deployment/stacks/erp.compose.json`.
- **Upgrade:** **re-check** realtime (live list updates, notifications) on test after
  every Frappe upgrade. **Silent** if the middleware path or `frappe_request` changes.
- **Tests:** none. **To verify:** nothing in the repository reads the headers it adds
  or the `netbird_auth_trusted_proxies` site setting; the consumer may be private
  or left over.

### FRAPPE-16 Backend start wrapper

- **What:** writes `netbird_auth_trusted_proxies` into the site config, sets
  `FORWARDED_ALLOW_IPS`, then starts upstream's `/usr/local/bin/start.sh`.
- **How:** `deployment/erp/backend_start.py`.
- **Upgrade:** **re-check** on frappe_docker bumps. **Loud** (no start) if `start.sh` moves.

### FRAPPE-17 Frappe's bundled Gantt library loaded by path

- **What:** the construction schedule page loads
  `assets/frappe/node_modules/frappe-gantt/dist/...` and uses its API.
- **How:** `erpnext_drive_integrations/onboarding/page/construction_schedule/construction_schedule.js`.
- **Upgrade:** **re-check** the page draws. **Silent** (blank page) if Frappe moves or
  upgrades the library.

### FRAPPE-18 Our own permission rows on Project and Task

- **What:** adds Custom DocPerm rows for Project Coordinator and Projects Manager.
  Once such rows exist, Frappe ignores the standard permissions for that
  doctype, so **upstream permission changes to Project and Task stop applying.**
- **How:** `erpnext_drive_integrations/onboarding/setup.py`.
- **Upgrade:** **re-check:** compare upstream's standard permissions for Task and
  Project on each ERPNext upgrade and carry over what is new.
- **Tests:** none.

### FRAPPE-19 Test-copy quarantine relies on Frappe's tables

- **What:** relies on Frappe 16.60 storing only a hash of the session id; deletes
  from `tabSessions` and `__Auth`; switches off `Email Account`, `Webhook`,
  `Notification`, `Auto Email Report` and `Scheduled Job Type` by field name.
- **How:** `erpnext_drive_integrations/operations/quarantine.py` (test copies only).
- **Upgrade:** **re-check:** **silent** if an upgrade adds a new kind of outgoing
  message or job that is not switched off. **To verify:** whether payment payouts
  and Insights alerts are covered.
- **Tests:** `tests/test_logout_and_signin.py`.

### FRAPPE-20 Minimum Frappe version

- **What:** Frappe must stay at 16.60.1 or newer (GHSA-vwqr-4mjv-ffrm, exploited
  mail-sender flaw).
- **Upgrade:** none while versions move forward; a test fails on a downgrade
  (`tests/test_logout_and_signin.py`).

### FRAPPE-21 Mail health check uses an Email Account internal

- **What:** `Email Account.get_smtp_server().session.noop()`, plus queries on `Error
  Log` and `Email Queue`.
- **How:** `erpnext_drive_integrations/onboarding/monitor.py`.
- **Upgrade:** **re-check:** a change turns into a false "mail server does not answer"
  alert.
- **Tests:** `tests/onboarding/test_monitor.py`.

### FRAPPE-22 One-time module rename patches

- **What:** set `Module Def.custom=1` briefly so Frappe allows the rename; rewrite
  the `installed_apps` global. Only our own modules.
- **How:** `custom_hr/patches/rename_module.py`, `migration.py`, `patches.txt`.
- **Upgrade:** none once applied everywhere. Lesson: after Frappe 16.60.2, module
  sync ran before `pre_model_sync` patches (see Lessons).
- **Tests:** `tests/test_custom_hr.py`.

### FRAPPE-23 Our checks on User, File and Contact

- **What:** `User.validate` / `on_trash`, `File.validate` / `on_trash` (evidence
  protection), `Contact.validate` (changing mail or mobile clears verification;
  relies on the Contact controller syncing primary values before our hook).
- **How:** `portal/hooks.py`, `custom_hr/hooks.py`, `onboarding/hooks.py`.
- **Upgrade:** **re-check.**
- **Tests:** `tests/test_hook_composition.py`.

### FRAPPE-24 Test-data scrambler names upstream doctypes

- **What:** lists of Frappe, ERPNext, HRMS and India Payroll doctypes and
  fields to wipe or rename on test copies. The Raven names stay in the lists (harmless
  when the tables are absent) until no production snapshot holds Raven tables (P108).
- **How:** `tools/cripple_snapshot.py`.
- **Upgrade:** **re-check** the schema changes of every upgrade. **Silent:** new personal
  data fields would not be scrubbed on test.
- **Tests:** `tests/test_cripple_snapshot.py`.

### FRAPPE-25 Native settings set by hand

- **What:** the no-reply Email Account, the Social Login Key, `session_expiry` 170 h,
  `deny_multiple_sessions=0` (`docs/mail-smtp.md`, `docs/deployment.md`,
  `docs/idle-navigation.md`). Production also has more custom fields than a fresh
  install and legacy File-field property setters that were never reconciled
  (`docs/rebuild-verification.md`). Live values are in the private companion.
- **Upgrade:** **re-check** these settings survive the migrate.

### FRAPPE-26 Never uninstall our app with bench

- **What:** `bench uninstall-app` drops the doctypes the app owns (`docs/deployment.md`).
- **Upgrade:** none; a standing rule.

### FRAPPE-30 Face calls rely on the rate limiter (P125)

- **What:** `face_identify` and `face_capture` (120 an hour) and `face_enrol` (40 an hour) are limited per person
  with `frappe.rate_limiter.rate_limit(limit=..., seconds=3600, methods=['POST'], ip_based=False, user_based=True)`,
  under `@frappe.whitelist`. Made against Frappe 16.60.2 on 30 November 2026.
- **How:** our code only; nothing of Frappe's is patched.
- **Files:** `erpnext_drive_integrations/custom_hr/api.py`.
- **Upgrade:** **re-check** that `rate_limit` keeps `user_based` and counts per user in the cache; **loud** if
  `rate_limit` moves (the module does not import). Test: `tests/test_custom_hr_face.py` (decorators in place), and
  on the test site the 61st identification within an hour refused.
- **Workaround to retire:** no.

### FRAPPE-29 Phone registrations: permanent deletion and the rate limiter (P123)

- **What:** the phone channel (`mobile_push`) deletes a phone's record with `frappe.delete_doc(...,
  delete_permanently=True)`, so no copy of the phone's push address goes to Deleted Document, and limits its two calls
  with `frappe.rate_limiter.rate_limit(limit=30, seconds=3600, methods=['POST'], ip_based=False, user_based=True)`.
  Made against Frappe 16.60.2 on 29 November 2026.
- **How:** our code only; nothing of Frappe's is patched.
- **Files:** `erpnext_drive_integrations/mobile_push/api.py`, `mobile_push/events.py`.
- **Upgrade:** **re-check** that `delete_permanently` still skips Deleted Document and that `rate_limit` keeps
  `user_based`; **loud** if `rate_limit` moves (the module does not import), **silent** if Deleted Document starts
  keeping copies again. Test: `tests/test_mobile_push_behaviour.py` (fake site), and on the test site one
  registration replaced, then no Mobile Device row in Deleted Document.
- **Also relied on (Google, not an app we change):** FCM HTTP v1 answers `UNREGISTERED` in its error details for a
  dead phone address; only that switches a phone off.

### FRAPPE-27 Face templates rely on Frappe's encryption, field levels and permanent deletion (P95)

- **What:** face templates of field workers are stored encrypted with `frappe.utils.password.encrypt` (the site's
  `encryption_key`), in a field at permission level 1 that no role is granted, with `track_changes` off; they are
  deleted with `frappe.delete_doc(..., delete_permanently=True)` so no copy goes to Deleted Documents.
- **How:** our code and DocType definitions (`custom_hr/face_service.py`, `field_face_enrolment.json`); nothing
  of Frappe's is patched.
- **Files:** `erpnext_drive_integrations/custom_hr/face_service.py`, `custom_hr/doctype/field_face_enrolment/`.
- **Upgrade:** **re-check** that `encrypt`/`decrypt` keep their signature and key, that level-1 fields stay out of
  the form, the list, reports and the REST API for every role, that versions are not written with
  `track_changes` off, and that `delete_permanently` still skips Deleted Documents. Losing the site's
  `encryption_key` makes every template unreadable (workers must enrol again).
- **Test:** `tests/test_custom_hr_face.py` (definitions); on the test site, read a Field Face Enrolment as HR
  Manager through the form and `/api/resource` and confirm `templates` is absent; delete one and confirm no Deleted
  Document row.
- **Workaround to retire:** no.

### FRAPPE-28 The Desk's Inbox reads Workflow Action and Notification Log, and marks notices read (P121)

- **What:** the Inbox on the Desk's home page (and the phone's Inbox tab) lists a person's open approvals from
  Frappe's `Workflow Action` (`status` = `Open`, `reference_doctype`, `reference_name`, `workflow_state`), read with
  `frappe.get_list` so Frappe's own permission condition on that DocType decides whose they are (version 16:
  the person's roles through `Workflow Action Permitted Role`, everything for Administrator). It lists the person's
  notifications from `Notification Log` (`for_user`, `subject`, `document_type`, `document_name`, `read`,
  `creation`), strips markup from the subject, and sets `read` = 1 when the person reads one in the Inbox. A
  thing's title comes from its DocType's title field (`get_meta().get_title_field()`), and everything is shown
  only while `frappe.has_permission(doctype, 'read', name)` allows it. The Inbox's page is not a Desk form, so the
  Inbox call hands it the session's CSRF token (`frappe.sessions.get_csrf_token`) for the one write it makes.
- **How:** `erpnext_drive_integrations/team_tasks/inbox.py`; no hook, no override, no field added.
- **Upgrade:** **re-check** the field names above, that `get_list` on Workflow Action still applies its condition
  for a normal user, and that `get_csrf_token` still exists. **Silent** if Workflow Action's condition changes:
  people would see approvals of others' roles (they still cannot act on them, ERPNext checks on the form), or none.
  Test on the test site: a made-up approver sees their approval and another person does not; a notice read in the
  Inbox is read in Frappe's own list too.
- **Tests:** `tests/test_team_tasks_inbox.py` (offline; Frappe's condition itself only on the test site).

### FRAPPE-31 Team task photos are private Files read through the task's permission (P121)

- **What:** a photo given as proof when finishing a team task is stored with
  `frappe.utils.file_manager.save_file(..., 'Team Task', <name>, is_private=1)` (as the attendance photographs are)
  and its `file_url` is kept in the task's `proof_file`. We rely on Frappe serving a private file only to the
  uploader, a System Manager, or someone who may read the document it is attached to; reading a `Team Task`
  follows our `has_permission` (`team_tasks/permissions.py`, the slice of `rules.can_see`). Display names come from
  `User.full_name`.
- **How:** `erpnext_drive_integrations/team_tasks/service.py` (`act`, `decode_photo`, `names`); no hook added.
- **Upgrade:** **re-check** that `save_file` still exists with these arguments and that a private file's download
  still checks the attached document's read permission. **Silent** if that check changes: a person with the link
  but outside the slice could open the photo. Test on the test site: finish a task with a photo, then open the
  file's link as a person who cannot see the task (refused) and as its manager (shown).
- **Tests:** `tests/test_team_tasks.py` (offline; Frappe's file check itself only on the test site).

## ERPNext

Made against: v16.60.0 (`886ab6a`). See also FRAPPE-5, -7, -8, -18.

### ERPNEXT-1 Custom fields on Task, Supplier and Contact

- **What:** `hov_baseline_*` after Task `exp_end_date`; the KYC and vendor
  onboarding fields after Supplier `pan`; `hov_*` after Contact `designation`.
- **How:** `create_custom_fields(update=True)` on every migrate,
  `erpnext_drive_integrations/onboarding/setup.py`.
- **Upgrade:** **re-check** the anchor fields still exist. **Silent:** fields move to the
  end of the form.

### ERPNEXT-2 Supplier, address, contact and bank records rely on naming rules

- **What:** relies on ERPNext naming a Bank Account "`<account_name> - <bank>`" and on
  the fields `branch_code`, `party_type`, `is_company_account`.
- **How:** `onboarding/vendor.py`, `onboarding/kyc.py`.
- **Upgrade:** **re-check** a vendor approval on test. **Loud** at approval time.
- **Tests:** `tests/onboarding/test_onboarding.py`, `tests/onboarding/test_kyc.py`.

### ERPNEXT-3 "Request response" button on Purchase Order

- **What:** a `doctype_js` script that reads `supplier_name`, `supplier`,
  `contact_email`.
- **How:** `onboarding/hooks.py`, `onboarding/client/request_response.js`.
- **Upgrade:** **re-check** the button works.

### ERPNEXT-4 Team tasks read Employee, Designation, Department and Project (P121)

- **What:** our own task records rely on ERPNext's and Frappe HR's records without changing them: `Employee`
  (`user_id`, `designation`, `department`, `reports_to`, `status` = `Active`) gives a person's level, department and
  team; `Designation`, `Department` and `Project` are linked by name. A person's slice is also given to Frappe's own
  lists through `permission_query_conditions` and `has_permission` on our `Team Task`.
- **How:** `erpnext_drive_integrations/team_tasks/service.py` (`who`, `assignable`), `permissions.py`, `hooks.py`.
  No custom field, no override, nothing added to an upstream form.
- **Upgrade:** **re-check** that the five Employee fields still exist with these names and that `Active` is still
  the status of a working employee. **Silent** if one is renamed: people fall back to "Team member" and managers
  see only their own tasks.
- **Tests:** `tests/test_team_tasks.py` (offline, on a stand-in); the levels on the test site with the made-up
  accounts.
- **The Inbox (P121 step 2):** the turnaround figures read the task's own `creation` and `completed_on`; a task made
  from a chat message keeps the room and the event in `source_key` (`chat:<room>/<event>`). Nothing upstream is
  changed. **Upgrade: none** beyond the line above. Tests: `tests/test_team_tasks_inbox.py`.

## HRMS (Frappe HR)

Made against: v16.60.0 (`1b2d7e0`). See also FRAPPE-5, -7, -8.

### HRMS-1 Custom fields on Employee, HR Settings and Attendance

- **What:** placed after `attendance_device_id`, `allow_geolocation_tracking`, `shift`.
- **How:** `custom_hr/setup.py`, on every migrate.
- **Upgrade:** **re-check** the anchors.
- **Tests:** `tests/test_custom_hr.py`.

### HRMS-2 One attendance path: HRMS check-in switched off

- **What and why:** sets `HR Settings.allow_employee_checkin_from_mobile_app=0` (only
  if the field exists), switches off auto attendance on our field-site shifts,
  and blocks `Employee Checkin` (owner decision 22 November 2026, `docs/decisions.md`).
- **How:** `custom_hr/setup.py`, `custom_hr/guards.py`, `custom_hr/hooks.py`.
- **Upgrade:** **re-check:** **silent** if HRMS renames the field (the setting is then
  skipped) or adds a check-in route that does not create `Employee Checkin`.
- **Tests:** `tests/test_custom_hr.py`.

### HRMS-3 Attendance guards and our own attendance

- **What:** `Attendance.validate` lets HRMS leave attendance through and blocks other
  direct edits; cancelling attendance with evidence is blocked; we create and
  submit Attendance ourselves; Employee hooks.
- **How:** `custom_hr/guards.py`, `custom_hr/service.py`, `custom_hr/hooks.py`.
- **Upgrade:** **re-check** a leave approval on test. **Loud** if HRMS changes how leave
  creates attendance.
- **Tests:** `tests/test_custom_hr.py`, `custom_hr/integration_tests.py` (live site).

### HRMS-4 "Request response" button on Job Offer

- **What:** a `doctype_js` script reading `applicant_name`, `applicant_email`.
- **How:** `onboarding/hooks.py` loads `onboarding/client/request_response.js`, the
  same script as Purchase Order. The button shows only when a response rule for
  Job Offer is enabled.
- **Upgrade:** **re-check** the button on a Job Offer.
- **Tests:** `tests/test_hook_asset_paths.py` (every script a hook names must exist);
  `tests/test_js_call_methods.py` (every browser call uses an HTTP method its function accepts).
- **Fixed in P93:** the hook pointed at `client/request_response.js`, which does not
  exist, and Frappe skips a missing file without an error, so the button never
  loaded.
- **Fixed in P93 (27 November 2026):** the script asked `rule_status` with
  `frappe.xcall`, which sends POST by default; `rule_status` accepts GET only, so
  Frappe answered "Not permitted" and the button never showed, on Job Offer and on
  Purchase Order. The script now asks with GET. **Relies on** Frappe's `xcall`
  default (POST) and its refusal of a method the whitelist does not allow.

### HRMS-5 Script injected into the HRMS mobile pages

- **What:** `after_request` injects `launcher.js` into `/hrms*` pages and sets
  `no-store`; the script now only removes a retired launcher.
- **How:** `custom_hr/web.py`, `public/custom_hr/launcher.js`.
- **Upgrade:** none; a candidate for removal.

## India Compliance

Made against: v16.11.1 (`6898239`).

### INDIA-COMPLIANCE-1 Private GSTIN lookup function (high priority)

- **What:** imports the underscore-private
  `india_compliance.gst_india.utils.gstin_info._get_gstin_info` and reads its result
  keys.
- **How:** `erpnext_drive_integrations/onboarding/vendor.py`.
- **Upgrade:** **re-check.** **Silent:** a change shows only "GST lookup is not
  available". The live lookup has never been accepted (no API secret,
  `docs/retained.md`).
- **Tests:** `tests/onboarding/test_onboarding.py` (faked).

### INDIA-COMPLIANCE-2 India Compliance fields on Supplier and Address

- **What:** records are created with `gstin` and `gst_category`; our fields are
  anchored after Supplier `pan`.
- **How:** `onboarding/kyc.py`, `onboarding/setup.py`.
- **Upgrade:** **re-check.**

## Chat (Synapse and the Matrix Authentication Service)

Made against: Synapse v1.166.0, Matrix Authentication Service v1.30.0. Both run unmodified; everything here is
configuration we write (`integrations/chat/configure.py`).

### CHAT-1 Sign-in delegated to the authentication service, which uses only the sign-in service

- **What and why:** Synapse's `matrix_authentication_service` block; passwords and registration off on both sides;
  one upstream OAuth2 provider; people cannot change name or mail address or deactivate their account. One passkey
  sign-in for everything (P73).
- **How:** `integrations/chat/configure.py` (`homeserver`, `mas`), `deployment/stacks/chat.compose.json`.
- **Upgrade:** **re-check:** **loud** if a key is renamed (the service refuses to start); **silent** if a new
  sign-in or registration path is added upstream with a default of "on". Read both release notes for new
  account, registration and login options.
- **Tests:** `tests/test_chat_stack.py`.

### CHAT-2 Other servers only by the administrator's switch; no room ever encrypted

- **What and why:** by default `federation_domain_whitelist: []`, no trusted key servers, no federation listener;
  the administrator may switch other servers on (`FEDERATION=on`: the federation listener and
  `serve_server_wellknown`) (owner, 29 November 2026). No room is encrypted, so the company can keep and search
  every message: `encryption_enabled_by_default_for_room_type: off`; our module `company_rules.CompanyRules`
  (third-party rules callbacks `on_create_room`, which drops `m.room.encryption` from a new room's
  `initial_state`, and `check_event_allowed`, which refuses an `m.room.encryption` event); and
  `extra_well_known_client_content` with `io.element.e2ee: {default: false, force_disable: true}` so apps do not
  offer it. The bot's rooms are made with `m.federate: false`.
- **How:** `integrations/chat/configure.py` (`homeserver`, `COMPANY_RULES`), `PYTHONPATH=/config` on the
  `synapse` service; the proxy sends `/.well-known/matrix/` on the chat host to Synapse.
- **Made against:** Synapse 1.166.0 (module API: third-party rules callbacks).
- **Upgrade:** **re-check:** on the test chat, a room asked for with encryption is made without it and switching
  a room to encryption is answered 403; **silent** if Synapse renames or retires these callbacks (encryption would
  be possible again) or Element stops reading `io.element.e2ee`.
- **Tests:** `tests/test_chat_stack.py`.

### CHAT-4 The business system's bot; invitations accepted automatically

- **What and why:** an application service registration (`bridge.yaml`) for one user, `@erp`, with the aliases
  `#site-…`, `#team-…` and `#notices-…`, and no call-back address; `auto_accept_invites` for invitations from this server. The
  bot puts people into rooms by inviting them, so nothing holds an admin token. (A client of the authentication
  service cannot get Synapse's admin scope; tried on the test site, 27 November 2026.)
- **How:** `integrations/chat/configure.py` (`bridge`, `homeserver`).
- **Upgrade:** **re-check:** **silent** if `auto_accept_invites` changes its meaning or default (people would
  stop appearing in their rooms); **loud** if the registration format changes (Synapse refuses to start). The room
  rules the bot sets depend on the default room version (12 on the test site: the creator is not listed in the
  power levels).
- **Tests:** `tests/test_chat_stack.py`; live: create, invite, post, remove on the test site.

### CHAT-5 Alert gateway inside the stack; Synapse may call only the stack's own network

- **What and why:** Sygnal as an optional service (`alerts`, compose profile `alerts`) with one Google (FCM v1)
  app; Synapse's `ip_range_whitelist` names the stack's own network, because Synapse refuses alerts to private
  addresses otherwise. The stack's network has a fixed range for this. The gateway alone is on a second
  network, `outbound`, to reach Google.
- **How:** `integrations/chat/configure.py` (`alerts`, `write_alerts`, `homeserver`), `deployment/stacks/chat.compose.json`.
- **Upgrade:** **re-check:** **silent** if Sygnal renames a configuration key (alerts stop; its log says so) or if
  Synapse changes what the whitelist covers.
- **Tests:** `tests/test_chat_stack.py`; live: the gateway asks Google about a made-up phone address.
### CHAT-6 Our own health check for the alert gateway (workaround)

- **What and why:** the Sygnal image (v0.17.0) declares a health check that calls `curl`, but the image does not
  contain `curl`. The container is reported "unhealthy" for ever, although the gateway answers. Our stack file
  replaces the check with one that uses the image's own Python to ask the same address (`/health`).
- **How:** `deployment/stacks/chat.compose.json` (`alerts`, `healthcheck`).
- **Upgrade:** **re-check:** **loud** if the image loses Python on the path or moves the health address (the
  container turns "unhealthy"). **Retire** the override when the image ships a check that works.
- **Tests:** `tests/test_chat_stack.py`; live: the container reports "healthy".
- **Upstream:** element-hq/sygnal#326 (open: the image has neither `curl` nor `wget`); our note is in
  `docs/upstream-posts.md` (issuecomment-7232356852).

### CHAT-7 The chat screen for browsers: Element Web with our configuration

- **What and why:** the unchanged Element Web image with one configuration file that names only our chat
  server and switches off everything that calls an outside service (integration manager, identity server, link
  previews, location sharing, feedback). Calls go only to our own call server (CHAT-11, P140). No file of theirs is replaced; our module is mounted next to
  them (CHAT-8).
- **How:** `integrations/chat/element-config.json` (mounted as `/app/config.json`),
  `deployment/stacks/chat.compose.json` (`web`), `tools/prepare_ingress.py` (its own host, not frameable).
- **Upgrade:** **re-check:** **silent** if a setting is renamed or a new feature that calls an outside service
  is on by default (read the release notes and `docs/config.md` of the new version; watch the browser's
  network list on the test site for addresses other than ours).
- **Tests:** `tests/test_chat_stack.py`; live: sign in, open a room, post, sign out on the test site.
- **Inside the Desk (P111, P112; 28 November 2026):** the proxy sends the chat screen with
  `Content-Security-Policy: frame-ancestors 'self' https://<desk>` and without `X-Frame-Options`, and does the
  same for the chat sign-in service's host, whose pages (Matrix Authentication Service sends
  `X-Frame-Options: DENY` on everything) must be shown inside the Desk during sign-in. A page visit to the
  chat screen's own address is redirected to the Desk. The Desk lists Chat where the site setting
  `cloud_chat_web_url` names the address. **Upgrade: re-check** a first sign-in inside the Desk after an
  upgrade of the sign-in service or the chat screen; **silent** if either starts sending its own
  `Content-Security-Policy` (ours replaces it).

### CHAT-8 Our module inside the chat screen: one left pane and the Desk's look (re-check every upgrade)

- **What and why (owner, 29 November 2026; P73, P111, P53):** a "neat simple layout": one left pane in which each
  space is a heading with a drop-down of its rooms (like the business system's sidebar), one-to-one chats under
  "People" and any other room under "Other rooms"; no filter chips, no "+", no space page, no settings screen, no
  prompts (device verification and the like; P139: Element's "Confirm your digital identity" step after a new
  sign-in, shown when the account has device-identity keys, is finished through `window.matrixChat`'s
  `onCompleteSecurityE2eSetupFinished`, as its own close button does, and hidden meanwhile); the message box says "Send a message…" (no room is encrypted,
  CHAT-2). Element's own search stays (owner, 30 November 2026: "put back the apps's one search"): a "Search" button
  at the top of the pane sends Ctrl+K, which opens Element's search window, and a room's message search is shown.
  The Desk's mode and font size become Element's own settings on the device; the Desk's sign-out ends the chat
  session. The sign-in and sign-out page has the page colour instead of Element's photo, without its blur or the
  footer's dark band; the footer keeps only Element's "Powered by Matrix", in grey (owner, 30 November 2026: "make
  this white background"; P129).
- **How:** `integrations/chat/web-module/index.js` (a module of Element Web's plug-in interface, version 2; the
  image loads every folder mounted under `/modules`), `integrations/chat/web-module/translations.json` (Element's
  `custom_translations_url`), `integrations/chat/element-config.json` (with `branding.auth_footer_links` empty), `deployment/stacks/chat.compose.json`
  (`web`, mount `chat_web_1`). No file of Element's is replaced. The module reads Element's own objects that
  Element publishes for debugging (`window.mxMatrixClientPeg`, `mxSettingsStore`, `mxDispatcher`), Element's
  class names (`mx_SpacePanel`, `mx_LeftPanel_roomListContainer` and the others in the module's style), Element's
  Ctrl+K shortcut for its search window, the settings `baseFontSizeV2`, `theme` and
  `use_system_theme`, and the translation keys `composer|placeholder`, `composer|placeholder_reply`,
  `composer|placeholder_thread`.
- **Made against:** Element Web 1.12.36 (image pinned in `deployment/stacks/chat.compose.json`), plug-in interface
  2.5.0.
- **Upgrade:** **re-check every Element upgrade.** **Loud:** `tests/test_chat_web_module.py` fails when the image
  pin changes until `integrations/chat/web-module-base.json` is updated after the check; Element refuses the module
  if its plug-in interface leaves version 1 or 2. **Silent** if a class name, a published object, the dispatcher
  action, a setting or a translation key changes: Element's own room list, settings or wording come back, or the
  Desk's search answers "unsupported", or Element's photo comes back behind the sign-in box (`mx_AuthPage`,
  `mx_AuthPage_modalBlur`, `mx_AuthFooter`). Check on the test site as a made-up person: the one pane and its
  drop-downs, unread counts, a message and a thread, no search box, no settings, light and dark, the Desk's search,
  and the sign-in and sign-out page plain in light and dark.
- **Tests:** `tests/test_chat_web_module.py`, `tests/test_chat_stack.py`; live: the check above.

- **Phone width (P153, owner, 1 December 2026; made against the Element Web we pin):** under 768 px our module
  hides Element's left panel (`#left-panel` in its resizable panel group) and the strip between the panels
  (`.mx_Separator`, "Click or drag to expand"), so a room keeps the whole width; a menu button of ours
  (`.uf-chat-menu`) starts `.mx_RoomHeader` and opens the room list as a panel under that header, only as big as the
  list (owner, 2 December 2026; `#left-panel` fixed, `width:max-content`, `height:auto`, its inner wrappers' heights
  freed), with a backdrop of ours; picking a room (a new `#/room/` address), the backdrop or Escape closes it; on the
  home page the list fills the screen. The
  member pictures in the room header (`.mx_FacePile`) are hidden there so the room's name fits. **Upgrade: re-check**
  at phone width; **silent** if Element renames `#left-panel`, `.mx_Separator` or `.mx_RoomHeader`.

### CHAT-9 Only our two clients may sign people in to chat

- **What and why (owner, 29 November 2026; P18, P73):** chat is used only in the Desk's chat screen and in our
  phone app, both behind the sign-in service's passkeys. The authentication service (MAS) knows exactly those two
  clients; the old-style login (`/login`, the "compat" part of MAS) that other chat apps use is not served; signing
  in by a code shown on another device is off; and MAS's registration address, through which a chat app registers
  itself, answers 403 at the proxy. MAS has no setting that closes registration itself (its policy, version
  1.30.0, has none), so the proxy does it.
- **How:** `integrations/chat/configure.py` (`mas`: `clients`, the listener's resources without `compat`,
  `oauth.device_code_grant_enabled`), `integrations/chat/element-config.json` (`oidc_static_clients`),
  `tools/prepare_ingress.py` (`chat-auth-registration`).
- **Made against:** Matrix Authentication Service 1.30.0, Element Web 1.12.36.
- **Upgrade:** **re-check:** **silent** if MAS adds another way for a client to appear (a new registration path or
  a setting that turns one on). **Loud for people** if Element stops honouring `oidc_static_clients` (it would try to
  register and be refused) or changes the address it returns to after sign-in (today its own address with
  `?no_universal_links=true`; MAS then answers "redirect_uri is not allowed for this client"). Clients registered before this change stay in MAS's database until
  they are removed.
- **Tests:** `tests/test_chat_stack.py`; live: a registration request is refused, the old-style login is not found,
  the Desk's chat screen signs in.

### CHAT-10 Our copy of MAS's page templates: no consent page for our two clients (workaround; re-apply every upgrade)

- **What and why (owner's decision through the main session, 29 November 2026; P73, P18):** people signing in to
  chat from the Desk or from our phone app see no consent page and no "import your data" page; both clients are
  ours. MAS 1.30.0 sends every browser sign-in to its consent page (`crates/handlers/src/oauth2/authorization`) and
  has no setting to skip it (upstream request element-hq/matrix-authentication-service#6199, open). So the stack
  mounts MAS's own templates with one change: `pages/consent.html` submits its own Continue form when the client
  is one of our two (`DESK_CLIENT_ID`, `APP_CLIENT_ID`); for any other client the page is unchanged. The first
  sign-in's "import your data" page goes through MAS's own setting `claims_imports.skip_confirmation`.
- **How:** `integrations/chat/mas-templates/` (the image's 49 template files, identical to the v1.30.0 release's
  `templates/`, plus our change), `integrations/chat/mas-templates-base.json` (the image, and the checksum of every
  upstream file), `integrations/chat/configure.py` (`templates.path`, `skip_confirmation`),
  `deployment/stacks/chat.compose.json` (`mas`, mount `chat_mas_0` at `/cloud-templates`).
- **Made against:** Matrix Authentication Service 1.30.0 (image pinned in `deployment/stacks/chat.compose.json`).
- **Upgrade:** **re-apply every MAS upgrade.** **Loud:** `tests/test_chat_mas_templates.py` fails when the MAS
  image pin changes, and when any copied file differs from the recorded upstream checksum; MAS refuses to start if
  a template it needs is missing. To redo: copy `/usr/local/share/mas-cli/templates` from the new image, make the
  same change in `pages/consent.html`, update the base record. **Silent** if MAS renames the consent form or the
  client's field in the template. **Retire** when MAS lets trusted clients skip consent (#6199): remove the copy,
  the mount and `templates.path`.
- **Tests:** `tests/test_chat_mas_templates.py`; live: a fresh sign-in inside the Desk frame shows neither page.

### CHAT-11 Calls: Element Call with our own call server (LiveKit) and its token service (P140)

- **What and why (owner, 1 December 2026):** voice and video calls with screen sharing in chat, on our own call
  server, reachable both over the tailnet or the office network (direct, best quality) and from anywhere through a
  relay on port 443 (slower). A switch for the administrator (`CI_CHAT_CONFIGURE_CALLS`, off by default).
- **How:**
  - `integrations/chat/configure.py`: Synapse names the call server (`matrix_rtc`, type `livekit` with
    `livekit_service_url`; the same in the client discovery file as `org.matrix.msc4143.rtc_foci`), turns on
    `msc4143_enabled`, delayed events (`max_event_delay_duration`) and their rate limits, serves the `openid`
    resource and `/.well-known/matrix/server` (lk-jwt-service checks a person's OpenID token there; other servers
    stay refused). It also writes the call server's file (`livekit.yaml`).
  - `deployment/stacks/chat.compose.json`: `call` (LiveKit, **host network**, so it offers the addresses of the
    interfaces in `CI_CHAT_CONFIGURE_CALL_INTERFACES`) and `call-auth` (lk-jwt-service, only our server's people
    may start a call), compose profile `calls`. Its plain signalling port (7880) listens only on the host's address on
    Docker's default bridge (`bind_addresses`, `CI_CHAT_CONFIGURE_CALL_SIGNAL_ADDRESS`), where the proxy reaches it,
    not on the office network or the tailnet (2 December 2026).
  - `integrations/chat/element-config.json`: `UIFeature.voip` and `UIFeature.widgets` on (Element hides the call
    buttons in rooms of more than two people without widgets), `element_call.use_exclusively`.
  - `tools/prepare_ingress.py`: the call host's `/livekit/jwt/` and `/livekit/sfu/`, and the relay name as a TCP
    route whose TLS the proxy ends; `tools/prepare_test_relay.py`: behind the test relay, the relay host ends it and
    sends the plain stream over the tailnet to port 5349.
  - The bot's room rules allow `org.matrix.msc3401.call.member` at the members' level (new rooms, and older rooms
    at the next sync); the Desk's chat frame may use camera, microphone and screen sharing.
- **Against:** Synapse 1.166.0, Element Web 1.12.36 (Element Call 0.28.2 inside), LiveKit 1.13.11,
  lk-jwt-service 0.10.0.
- **Upgrade:** **re-check** at every Element Web, Element X or Synapse upgrade:
  - the transport kind: Element Call 0.29 understands `m.livekit` through Synapse (lk-jwt-service as an
    application service, MSC4502/MSC4512). Once the Element Call inside Element Web and Element X can use it in
    a chat app, move to it and drop the deprecated `livekit` kind and the `openid`/server discovery file;
  - **silent** if `UIFeature.widgets` stops being needed or `feature_*` names change (calls button gone);
  - the `rtc_foci` key may stop being read (Element Call 0.24 already did); keep it while any app reads it.
  - at every LiveKit upgrade: `bind_addresses` still covers only the signalling port (and not the media ports or the
    relay, which have their own listeners); **silent** if it changes, so check with `ss -lntup` on the test host
    that 7880 listens only on the bridge address.
- **Tests:** `tests/test_chat_stack.py` (class `Calls`), `tests/test_chat_rooms.py`, `tests/test_desk_top_bar.py`;
  live: a call of two and of three people in the Desk's chat, over the tailnet and through the relay, with a screen
  shared (SOP [calls in chat](sop/chat-calls.md)).
- **Upstream links:** https://github.com/element-hq/element-call/blob/main/docs/self_hosting.md,
  https://github.com/element-hq/lk-jwt-service, https://github.com/livekit/livekit/blob/v1.13.11/config-sample.yaml.
- **Known limit:** lk-jwt-service in this mode lets any Matrix server's people ask for a ticket to a call that
  already exists (it checks their own server's OpenID answer); only our people can start one. Our server talks to
  no other server, and call rooms have names nobody outside sees. The application-service mode above closes it.

### CHAT-3 Proxy paths that name Matrix endpoints

- **What:** `/_matrix`, `/_synapse/client` and `/_synapse/mas` go to Synapse; `/_matrix/client/*/login`, `logout`
  and `refresh` go to the authentication service, which no longer serves them (CHAT-9: no old-style login), so
  they answer "not found"; `/_synapse/admin` is not routed.
- **How:** `tools/prepare_ingress.py` (test site). Production route file: not written yet.
- **Upgrade:** **re-check:** **silent** if upstream adds a delegated path (sign-in from an app then fails).
- **Tests:** `tests/test_chat_stack.py`.

## Insights

Made against: v3.50.3 (`d733108`).

### INSIGHTS-1 Patch on the Insights frontend source

- **What and why:** `frontend/src2/session.ts` takes identity from Insights' own
  signed-in user API instead of a presentation cookie shared with the parent
  domain (production and test cookies collided); `frontend/src2/router.ts` and
  `components/AppSidebar.vue` keep the sidebar visible in workbooks
  (`integrations/insights/README.md`, `docs/source-review.md`).
- **How:** `integrations/insights/patch_session.py`, run and compiled in
  `deployment/erp/Dockerfile.addon`. No compiled bundle is copied.
- **Upgrade:** **re-apply** on every Insights upgrade; it was rewritten once already for
  3.15.1 to 3.50.3 (commit `edf508c`). Every line it changes must appear exactly
  once upstream, or the build stops (since P91; before, a changed `vue` import line
  left `useRoute` undefined at runtime without a build error). Then open a
  workbook on test.
- **Tests:** `tests/test_insights_patch.py`.
- **Upstream:** not reported. Workaround (`deployment/upstream-watch.json`).

### INSIGHTS-2 Insights opens inside the portal

- **What:** top-level `/insights*` loads are sent into the portal and get `session.js`; the
  browser also checks `window.top`, because a single-page app's service worker can fetch
  navigations without `Sec-Fetch-Dest` (`docs/decisions.md` "Portal deep links").
- **Upgrade:** **re-check.**

### INSIGHTS-3 `sqlglot` pinned to Insights' version

- **What:** `sqlglot==30.22.0` for Insights 3.50.3 (BUILD-3).
- **Upgrade:** **re-check** on every Insights upgrade.

### INSIGHTS-4 The upgrade tour does not open by itself

- **What and why:** Insights 3.50 opens its upgrade tour over the screen on every visit until Finish or Skip; on
  phones it covers the page (owner, 4 December 2026).
- **How:** `integrations/insights/patch_session.py` (`patch_upgrade_tour`) makes `opensByItself()` in
  `frontend/src2/upgrade/upgrade.ts` answer no. The sidebar card still opens the tour while items are left.
- **Upgrade:** **re-check, enforced:** the build stops if the function changed. Retire it if upstream stops opening
  the tour by itself.
- **Tests:** `tests/test_insights_patch.py`.
- **Upstream:** not reported.

## Payment apps and India Payroll

Made against: payment_integration_utils `71ab8cc`, razorpayx_integration `047864d`
(both `develop`), india_payroll v16.1.0 (`495f020`).

- **PAYMENT-1:** PYTHONPATH (BUILD-8), assets manifest (BUILD-7), `develop` pins
  (BUILD-10). **Re-check.**
- **PAYMENT-2:** **to verify:** the test-copy quarantine (FRAPPE-19) names no payout
  or payment doctype, so it is not known whether a restored test copy could
  start outgoing payment actions. **Re-check** before the payment apps are used.
- **INDIA-PAYROLL-1:** only the install list and the test-data scrambler
  (FRAPPE-24). **Re-check** FRAPPE-24.

## authentik

Made against: 2026.8.7. **Production still runs its own sign-in objects made by
hand until P49 is imported: see the private companion (AUTHENTIK-P1 to P11) on
every authentik upgrade.**

### AUTHENTIK-1 Invitation, recovery and sign-in gate inside authentik policies (high priority)

- **What and why:** single-mail invitation; passkey recovery that keeps old keys
  until a fresh approved key is verified; a sign-in gate that admits approved
  passkey providers only (`integrations/authentik/invite-recovery/README.md`);
  P78 multi-attempt links because authentik uses up a single-use link as soon as
  it is opened (`docs/decisions.md`). Works around authentik internals: stage
  re-evaluation gets a copy of the plan context, so we write `flow_plan.context`
  explicitly; the single-use invitation stage clears the invitation's key, so the
  ledger is keyed by name; attempt and recovery ledgers live in
  `Token.description`.
- **How:** objects created through the `ak shell` Django ORM (flow
  `cloud-passkey-recovery-invitation`, its stages, `cloud-invite-*` policies bound
  negated; existing policies rewritten by text replacement; **every** WebAuthn
  setup stage forced to required user verification and resident keys with the
  approved provider list; a gate before login in `cloud-passkey-login`; mail
  stage bindings removed). Relies on `request.context` keys (`flow_plan`,
  `invitation`, `invitation_in_effect`, `pending_user`, `auth_method_args`) and
  model fields of `Invitation`, `Token`, `WebAuthnDevice`, `WebAuthnDeviceType`.
  Files: `integrations/authentik/invite-recovery/` (`native_recovery.py`,
  `install_native.py`, `install_single_email.py`, `provider_policy.py`,
  `recovery_guard.py`, ...), copies in `integrations/authentik/configuration.json`.
- **Upgrade:** **re-check** by running `test_native.py` on a throwaway authentik of the
  new release before touching test. A renamed context key or field **fails closed:
  every passkey sign-in and recovery is refused** (loud, but a lock-out). A
  changed invitation-consumption rule could break attempt counting **silently**.
- **Tests:** `integrations/authentik/invite-recovery/test_native.py` (real authentik,
  rolled back), `test_recovery_guard.py`, `smoke_single_email.py`,
  `tests/test_invitation_configuration.py`.
- **Upstream:** none filed. Partly a workaround (P78 attempts, plan-context copy):
  retire if authentik adds invitation attempt limits.

### AUTHENTIK-2 Admin page template override and "Invite users" entry

- **What and why:** keeps native Invitations and adds an "Invite users" entry beside
  it (`docs/invitation-configuration.md`; the decision says to check both after an
  authentik upgrade).
- **How:** `templates/if/admin.html` extends upstream's template and injects
  `admin-navigation.mjs` in `{% block head %}`; the script walks the admin shadow
  DOM (`ak-sidebar-item`, `#/flow/stages/invitations`, `pf-c-nav__link`). Templates
  mounted at `/templates` (`deployment/stacks/identity.compose.json`).
- **Upgrade:** **re-apply / re-check** in the real admin console. **Silent** if the block,
  route or classes change; loud if upstream removes `if/admin.html`.
- **Tests:** `tests/test_invitation_configuration.py` (static).

### AUTHENTIK-3 Invitation companion app on the sign-in host

- **What:** a router at priority 2000 takes `/admin-invitations/`; nginx
  `auth_request` against `/api/v3/core/users/?page_size=1` is the admin gate; the
  page calls API v3 (`core/users/me/`, `flows/instances/`,
  `authenticators/admin/webauthn/`, `stages/invitation/invitations/` and
  `send_email/`) with the `authentik_csrf` cookie.
- **How:** `integrations/authentik/invite-recovery/` (`nginx.conf`, `traefik.yaml`,
  `public/invitations.mjs`), `deployment/config/proxy/cloud-invitations.yaml`.
- **Upgrade:** **re-check.** API changes show as errors in the form; if authentik ever
  lets non-admins list users, the nginx gate weakens **silently** (authentik's own
  checks stay in force).
- **Tests:** `invite-recovery/test_invitations.mjs`, `tests/test_invitation_page.py`.

### AUTHENTIK-4 Our mail templates

- **What:** `invite-recovery/templates/email/cloud-*.{html,txt}`, chosen by file name,
  using authentik's send-mail context (`url`, `username`); file names can be renamed
  by profile settings. The recovery stage uses upstream's
  `email/account_confirmation.html`.
- **Upgrade:** **re-check** with a test send. **Silent:** a changed context gives broken
  links nobody sees until a mail arrives. Production runs newer pages and templates
  than the repository (`integrations/authentik/README.md`; private AUTHENTIK-P1).
- **Tests:** `test_native.py`, `tests/test_signin_settings.py`.

### AUTHENTIK-5 Brand CSS and look

- **What:** white sign-in background, logo size, rounded card, light theme, through
  `branding_custom_css` with PatternFly 4 classes, `:host(ak-flow-executor)` and
  `[part="locale-select"]` (`integrations/authentik/configuration.json`).
- **Upgrade:** **re-check** on a computer and at phone width. **Silent** (cosmetic) if
  authentik moves to new components.
- **Tests:** `tests/test_authentik_card_corners.py` (static).

### AUTHENTIK-6 Our blueprint carries edited copies of upstream default objects

- **What:** `configuration.json` (rendered by `tools/authentik_blueprint.py`) holds
  edited copies of `default-provider-authorization-implicit-consent`,
  `default-invalidation-flow`, `default-user-settings-flow`, `default-request`,
  `default-user-settings-authorization` and the default OAuth scope mappings, plus
  our own flows, proxy provider (access 5 min, refresh 8 h) and mappings.
- **Upgrade:** **re-check:** authentik's worker re-applies its own default blueprints and
  may **silently** reset those objects; a fresh install from our copy could also
  bring back older defaults. Compare the live objects after the worker restarts.
- **Tests:** `tests/test_rebuild_templates.py`, `tests/test_signin_settings.py`.

### AUTHENTIK-7 Approved passkey providers (AAGUID list)

- **What:** one list, `integrations/authentik/passkey-providers.json`, written into the
  policies, installer and blueprint by `tools/sync_passkey_providers.py`; needs
  authentik's `WebAuthnDeviceType` metadata rows.
- **Upgrade:** **re-check.** Loud if rows disappear (installer asserts); links to deleted
  rows are lost **silently**.
- **Tests:** `tests/test_passkey_providers.py`.

### AUTHENTIK-8 First administrator by passkey; `akadmin` switched off

- **What and why:** upstream's setup page opens when `akadmin` is missing or has no
  usable password, and its bootstrap blueprint recreates `akadmin`
  (`integrations/authentik/first-admin/README.md`, `docs/decisions.md` P77).
- **How:** `integrations/authentik/first-admin/` (`first_admin.py`, `first-admin.sh
  --akadmin-only`).
- **Upgrade:** **re-check** after every upgrade that `akadmin` is inactive and the setup
  page is closed. **Silent** security exposure if upstream changes that logic.
- **Tests:** `tests/test_first_admin.py`.

### AUTHENTIK-9 Mail archive reader access (P69)

- **What:** edits the gate policy expression and binds a group with policy mode "any";
  writes a before-state receipt; refuses a gate edited by hand.
- **How:** `integrations/authentik/archive-reader/archive_reader_access.py`.
- **Upgrade:** **re-check** with its `check` command.
- **Tests:** `tests/test_archive_reader_signin.py`, `archive-reader/test_native.py`.

### AUTHENTIK-10 Test client setup imports authentik internals

- **What:** `integrations/authentik/configure_test_clients.py` imports
  `authentik.blueprints.v1.common.get_attrs`, provider serializers and `Outpost`.
- **Test sign-out flow (P133, 1 December 2026; made against authentik 2026.8.7):** the same script makes
  `test-app-logout` (a user-logout stage, then a static redirect stage to the test ERP's `/signed-out`) through
  `Flow`, `FlowStageBinding`, `UserLogoutStage` and `RedirectStage`, and sets it as every test provider's
  `invalidation_flow`, as production's `cloud-app-logout` is set in `configuration.json`. A rebuilt test sign-in
  service gets it by running the script again.
- **Upgrade:** **re-check.** Loud (ImportError) for the imports; for the sign-out flow, sign out from the Desk on the
  test site and check it ends on the landing page.
- **Tests:** `tests/test_test_oauth_clients.py`, `tests/test_desk_signout.py`.

### AUTHENTIK-11 Settings that pin or override upstream defaults

- **What:** `AUTHENTIK_CACHE__TIMEOUT_POLICIES=0` (origin not written down; the
  recovery code needs policy caching off, **to verify**), `AUTHENTIK_WEB__MAX_REQUESTS=1000`
  (freezes today's default), server memory 3 GB, worker as root (reason **to
  verify**), PostgreSQL `jit=off`.
- **How:** `deployment/stacks/identity.compose.json`, `deployment/stacks/inputs.json`.
- **Upgrade:** **re-check** against the new release's defaults.
- **Tests:** `tests/test_signin_settings.py`.

### AUTHENTIK-12 Forward-auth behaviour the apps rely on

- **What:** forward-auth to `/outpost.goauthentik.io/auth/traefik` and its `X-authentik-*`
  headers; every route that bypasses the gate strips those headers (only the
  onboarding route also strips `X-authentik-name`); the 8 h proxy refresh is why
  FRAPPE-4 exists.
- **How:** `deployment/config/proxy/*.yaml`, `tools/prepare_ingress.py`.
- **Upgrade:** **re-check.** **Silent** if authentik adds new identity headers (the strip
  lists become incomplete).
- **Tests:** `tests/test_rebuild_templates.py`, `tests/test_logout_and_signin.py`.

### AUTHENTIK-13 Root sign-in discovery rewritten to one application

- **What:** the sign-in host's `/.well-known/openid-configuration` is rewritten to the
  `office` application's discovery document, for Drive clients that use the root
  issuer (`integrations/drive/config/web-with-picker.json`). Test uses the
  per-application path.
- **How:** `deployment/config/proxy/office-shared-oidc-discovery.yml`.
- **Upgrade:** **re-check** Drive and desktop-client sign-in. Loud if authentik changes
  its provider address layout.
- **Tests:** none.

### AUTHENTIK-14 Other behaviour relied on

- Back-channel logout to the ERP on every OAuth provider, through the relay gateway
  `integrations/authentik/identity-support/nginx.conf`.
- User identifiers are derived from `AUTHENTIK_SECRET_KEY`, so a rebuild must reuse
  the key (`tools/restore_identity.py`, `tests/test_restore_identity.py`).
- Since 2026.8.7 a policy that errors makes its stage fail closed (`docs/decisions.md`
  P83); our gates rely on that.
- Production logs `property_mapping_exception` once or twice a day; not investigated.
- **Upgrade:** **re-check.**

## ownCloud oCIS and ownCloud Web (Drive)

Made against: oCIS 8.2.3, ownCloud Web 12.5.0. Being moved to 9.0 (P126): checked from the source of
9.0.0-rc.3 on 30 November 2026. Every setting the stack uses exists unchanged. The page parts, embed messages
and token key used by DRIVE-1 and DRIVE-2 are still there. The theme assets of DRIVE-4 are still there. The
configuration file has the same structure. No storage migration is needed. Running on the test site since
30 November 2026, and going to production with the 1 December batch (owner's decision). Every entry below is
re-checked on the test site from main before that release, and again for the final 9.0.0.

### DRIVE-1 Our script inside ownCloud Web (`workspace.js`)

- **What and why:** hides Drive's bar inside the editor and folds it into ONLYOFFICE,
  hides the app switcher, logo and feedback link, and passes logout to the other
  apps and revokes the refresh token; draws the test-site marker.
- **How:** copied into oCIS web assets and loaded by `scripts` in
  `integrations/drive/config/web-with-picker.json`. Relies on element IDs
  (`#oc-topbar`, `#applications-menu`, `#app-top-bar-close`,
  `#oc-topbar-account-logout`, `#external-onlyoffice`, ...), `aria-label` texts,
  tippy internals, the `/external-onlyoffice/` and `/text-editor/` routes and the token
  storage key `oc_oAuth.user:<authority>:<client>`.
- **Upgrade:** **re-apply / re-check** in the browser. **Silent and security-relevant:**
  if the logout element or storage key changes, logout stops passing on and the
  refresh token is not revoked.
- **Tests:** static only (`tests/test_onlyoffice_editor.py`, `tests/test_logout_and_signin.py`).
- **Sign-out on the Desk (P53):** inside the portal the script hides
  `#oc-topbar-account-logout`; opened on its own it relabels that row "Back to home" and sends
  it to the portal. It reports unsaved work from the text editor's `#app-save-action` button.
  **Upgrade: re-check** both views and the text editor answer. **Silent** if either id changes.
  Test: `tests/test_desk_signout.py` (static).

- **Inside the Desk (P111, P115; made against ownCloud Web 12.5.0):** a second block of the same
  script, which does nothing when Drive is not inside the Desk. It flattens `#web-content-header`
  (the blue band) to no height and makes it invisible, except in the editors (P138: not drawn at all, it took
  Drive's search with it); adds a Preferences row (`#uf-nav-preferences`, a copy of
  the "Deleted files" row of `#web-nav-sidebar nav ul`, going to `/account`); adds
  `#uf-toggle-sidebar` before `.viewmode-switch-buttons`, which presses Drive's own
  `#files-toggle-sidebar`; hides `.space-header` and places its `#space-context-btn` beside
  `#files-breadcrumb li:last-child`; answers the Desk's search (WebDAV `REPORT /remote.php/dav/spaces/`
  with `oc:search-files`, results opened as `/f/<file id>`) and notifications (OCS
  `apps/notifications/api/v1/notifications`) with the token ownCloud Web keeps under
  `oc_oAuth.user:*` (none once it has expired), asking as a script (`X-Requested-With`, so a refused request
  brings no password prompt); changes the page by `history.pushState` plus a `popstate` event, with the record
  Drive's router (vue-router 4) keeps for each page (`back`, `current`, `forward`, `position`; an empty record made
  the router's next change go to `<Drive>undefined`, P138). The Desk opens
  Drive at `/files/spaces/projects`. The script's file name carries a date
  (`workspace-20261202-desk10.js` in `web-with-picker.json`); change it whenever the script changes, or
  browsers keep the old one. **Upgrade: re-check** each of the five points on a space's top level, a
  folder and the account page, and a search from the Desk. **Silent** if an ID or class above changes
  (the band would show again, a button would be missing). Test: `tests/test_desk_top_bar.py` (static).
- **Drive's own search in the left pane (owner, 30 November 2026; checked on oCIS 9.0.0-rc.3):** inside the Desk
  the top header (`#web-content-header`) is flattened and invisible, so the script shows Drive's own search element
  (`#files-global-search`) over an empty box at the top of `#web-nav-sidebar` (`#uf-pane-search`), with fixed
  positioning; it is as wide as the pane and widens over the page while it has the focus. It is never moved
  (P138, 1 December 2026: moved into the pane, it left with the pane on Preferences and Drive never drew it
  again); where no pane is shown, it is hidden. The Preferences copy of the pane drops any copy of it. The Preferences row copied from the Deleted files row drops
  that row's open-page classes (`oc-button-primary`, `oc-button-primary-raw-inverse`), so it is never white on white.
  **Upgrade: re-check** a search from the pane and Preferences with every other entry open; **silent** if the
  element's ID or those classes change (the search would stay in the hidden header, Preferences could hide again).

- **Phone width (P153, owner, 1 December 2026; checked on oCIS 9.0.0-rc.3):** under oCIS's phone breakpoint the
  left pane (`#web-nav-sidebar`) is not drawn, only the drop-down `#mobile-nav-button` / `#mobile-nav-drop`
  (Personal, Shares, Spaces, Deleted files), so the search of the pane was nowhere. A last block of `workspace.js`
  puts a menu icon in `#mobile-nav-button`, whose own label and arrow ("Personal ▾") are hidden (owner, 2 December
  2026: they repeated the same menu; the button's `font-size:0` and its `.oc-icon`), and a Search entry first in
  `#mobile-nav-drop` (a copy of an `li` that is not the current place, so it is drawn like the entries under it);
  Search shows `#files-global-search` fixed along the top, its children made visible (oCIS hides them at that
  width), and closes on Escape, when focus leaves it or on navigation. The details pane (`#app-sidebar`, full width
  at that size) becomes a panel from the right under the bar it is opened from, as tall as the panel shown in it
  (measured), with the files still beside it; a tap outside presses its own close button. **Upgrade: re-check** at
  phone width: the icon, the entry, a search, the details panel; **silent** if oCIS renames the ids, `.sidebar-panel`
  or stops hiding by `visibility`.
- **Left pane, Preferences, mode (owner, 28 November 2026):** the same block hides the pane's fold button
  (`#web-nav-sidebar>button:first-child`) and opens a pane folded earlier (`oc-app-navigation-collapsed`); on
  `/account` it shows a copy of the pane (`#uf-account-nav`, kept in `sessionStorage`); the space's menu is
  opened from `#uf-space-menu`, a button of ours inside the path line, which places Drive's hidden
  `#space-context-btn` at its own spot and presses it; the Desk's mode is written to `localStorage`
  `oc_currentThemeName` ("Light Theme", "Dark Theme", or removed for automatic: the names in our
  `theme.json`) followed by one reload. **Upgrade: re-check** all of these; **silent** if the theme key, the
  theme names or the element names change.

- **The owner's look, 29 November 2026 (P111, P53):** the copy of the pane on `/account` gets Drive's own look
  for the open page (classes `oc-button-primary oc-button-primary-raw-inverse active` on Preferences, passive on
  the others, `#nav-highlighter` moved under Preferences; before, the highlight stayed under the page Drive had
  open and Preferences' icon turned white on white under the mouse) and is hidden below 640 px, where Drive
  itself draws no pane. On a narrow screen `/files/spaces/projects` is switched from tiles to Drive's table view
  by pressing the hidden view buttons (`.viewmode-switch-buttons`, labels "…table view" and "…tiles view"),
  and back when the window is wide again (`sessionStorage` `uf-drive-narrow-table`). The script tells the Desk
  `{type: 'ready', signedIn}` and answers `{type: 'find', text, round}` by opening Drive's own results page
  `/files/search/list?term=<text>&provider=files.sdk` (`{type: 'found', round, ok}`). It answers the editor's
  mode question and colours its ✕, ⋮ and file menu over a dark editor (`body.uf-editor-dark`). **Upgrade:
  re-check** the Preferences highlight, the narrow width (640 px), the view buttons and the search route;
  **silent** if any of them changes. Test: `tests/test_desk_top_bar.py` (static).

### DRIVE-2 Mail attachment picker

- **What:** `integrations/drive/mail-picker.js` ("for ownCloud Web 12.5.0"): Web's embed
  messages `owncloud-embed:file-pick` / `owncloud-embed:cancel`, `resource.webDavPath`,
  `/config.json`, downloads over `/dav/`.
- **Workaround for Web's start-up (30 November 2026, P126):** Web's sign-in can drop the address's one-time code
  before the script runs, so the picker never armed. The script also takes the code from the window's name, which
  Mail sets to `office-file-picker-<code>`; a name never restarts the 10-minute limit, and a pick clears it.
  **Re-check** on upgrade whether the address keeps the code through sign-in; if so, the fallback can go.
- **Upgrade:** **re-check** attaching a Drive file in webmail. Loud (error in the picker).
- **Tests:** `tests/test_mail_picker.py` (the script in Node with stand-ins for the browser; skipped without Node).

### DRIVE-3 Our copies of oCIS configuration files

- **What:** `integrations/drive/config/`: `web-with-picker.json`, `csp.yaml` (a full copy
  of upstream's default CSP plus our addresses), `app-registry.yaml` (ONLYOFFICE as
  default, DOCX/XLSX/PPTX creation on, ODF off), `apps.yaml`.
- **Upgrade:** **re-apply:** compare each with the new release's defaults and carry over
  new directives and file types. **Silent:** new upstream entries are missing.
- **Tests:** `tools/verify_test_collaboration.py` checks the creation flags on test.

### DRIVE-4 Our Web theme

- **What:** `integrations/drive/theme/theme.json`, derived from upstream's
  `themes/owncloud/theme.json`, selected by `WEB_UI_THEME_PATH`. The Drive tab icon is
  still ownCloud's (open item).
- **Upgrade:** **re-apply** if the theme format changes (likely **silent** fall-back).

### DRIVE-5 Editor bridge registration workarounds (temporary)

- **What and why:** oCIS advertised one of its network addresses at random, and the
  editor bridge (collaboration) learns which editors exist only when it starts itself
  (`docs/decisions.md` P57; P80 and P81 open). Restarting or recreating oCIS alone
  leaves Drive without an editor until the bridge restarts (outages 19, 20 and 25
  November 2026).
- **How:** the bridge joins every oCIS network (`NETWORK_PEERS` in
  `tools/prepare_runtime.py`); the boot check restarts it once on `AddAppProvider failed`
  / `i/o timeout` (`tools/host_check.py`); restarted after a test restore
  (`tools/verify_test_collaboration.py`); `depends_on: service_healthy`. Manual rule
  until P80/P81 are built: **after any oCIS restart, restart collaboration and open a
  document.**
- **Upgrade:** **re-check** by opening a document after every oCIS upgrade or restart.
  **Silent** (Drive offers download instead of editing) if the log text changes.
- **Tests:** `tests/test_reboot_resilience.py`, `tests/test_host_checks.py`.
- **Upstream:** added to owncloud/ocis#3832 (registration refresh, open) on 26 November
  2026; the OpenCloud fork fixed it with periodic re-registration
  (opencloud-eu/opencloud#1035). Retire when oCIS re-registers itself.

### DRIVE-6 Test-copy scrambler rewrites oCIS storage directly

- **What:** `tools/cripple_snapshot.py` reads and writes decomposedfs node metadata
  (`.mpk`, `user.ocis.*` keys) and walks the spaces, blobs, trash and uploads folders.
- **Upgrade:** **re-check** with a real snapshot on a throwaway host. **Silent:** a format
  change can leave personal data unscrambled or the test copy corrupt.
- **Tests:** `tests/test_cripple_snapshot.py` (synthetic data only).

### DRIVE-7 oCIS APIs our code calls

- **What:** app tokens at `/auth-app/tokens` (needs `OCIS_ADD_RUN_SERVICES=auth-app` and
  `PROXY_ENABLE_APP_AUTH`) in `integrations/document-worker/document-worker.py`,
  `erpnext_drive_integrations/drive_store/drive.py`, `tools/enroll_worker.py`; Graph
  `/graph/v1.0/me`, `/me/drives`, tags; WebDAV; `/app/list`.
- **Upgrade:** **re-check.** Loud (errors in worker logs).
- **Tests:** `tests/test_drive_store.py`, `tests/test_retarget_worker.py` (mocked).

### DRIVE-8 Settings that override oCIS defaults

- **What:** start command `ocis init || true; exec ocis server`;
  `OCIS_EXCLUDE_RUN_SERVICES=idp`, `PROXY_OIDC_REWRITE_WELLKNOWN=true`, the secure-view
  app address tied to `COLLABORATION_APP_NAME`, auto-provisioning and role settings;
  thumbnail sizes = **a copy of upstream's default list** plus 256x256 (P74).
- **How:** `deployment/stacks/drive.compose.json`, `deployment/stacks/inputs.json`.
- **Upgrade:** **re-apply** the thumbnail list from the new release's default; **re-check**
  the rest. **Silent:** our copy hides upstream changes to the default list.
- **Tests:** `tests/test_drive_store.py`.

### DRIVE-9 Desktop and iOS client registration constants

- **What:** the client identifiers compiled into ocis-konnectd, pinned in
  `deployment/native-clients-lock.json` with a checksum and used by
  `tools/prepare_native_drive_clients.py`.
- **Upgrade:** **re-check** when a client release changes them. Loud (client sign-in fails).

## ONLYOFFICE Docs (office editor)

Made against: 10.0.0 build 169 (package `onlyoffice-documentserver` 10.0.0-169, checked
on the pinned image 26 November 2026).

### OFFICE-1 Patched WOPI start page over the image's own file (re-apply every upgrade)

- **What and why:** ONLYOFFICE Community ignores the official layout options. Our
  page carries the agreed layout, the theme that follows Drive's mode (P111, 29 November 2026: it asks the
  parent page with `{source: 'cloud-editor-ui', type: 'mode?'}` and Drive answers `{source: 'cloud-drive',
  type: 'mode', dark}`; a change is applied through the editor frame's `Common.UI.Themes.setTheme`, which is
  not a documented interface: **re-check** it, **silent** if it goes, the mode then changes at the next opening),
  private sheet views, the
  view cap, the retry keeper, the AGPL "modified version" notice and the test marker
  (`integrations/onlyoffice/README.md`, `docs/decisions.md` P42).
- **How:** `integrations/onlyoffice/editor-wopi.ejs` (and the unmodified
  `editor-wopi.original.ejs`), mounted read-only over
  `/var/www/onlyoffice/documentserver/web-apps/apps/api/wopi/editor-wopi.ejs`. Injects
  CSS and DOM changes into the editor frame by element ID and uses `Asc` sheet-view
  APIs.
- **File name at the bottom** (4 December 2026): moves `#box-doc-name` into `#status-filtered-box` (spreadsheets) or
  before the zoom group of `#statusbar` (documents, presentations) and asks the editor to measure again.
- **Relies on (re-check at every upgrade):** the header's class and ID names, which differ between the
  editors: the tabs row is `section.box-tabs` in spreadsheets and presentations and `div.box-tabs` in text
  documents, PDFs and diagrams (our CSS names `.box-tabs`); `#slot-btn-edit-mode` (the "Editing" button of
  text documents, hidden); the name the editor gives a new sheet view is **not** relied on (it changed from
  "Temporary View N" to "ViewN"). Open one text document, one spreadsheet and one presentation after an
  upgrade and compare the header rows (P117).
- **Upgrade:** **re-apply** with the README procedure: `tools/refresh_editor_original.py`
  copies the new image's own start page (without starting the image) and records
  image and checksum in `integrations/onlyoffice/upstream.json`; then re-apply our
  marked parts. **Loud** since P91: the tests fail unless the stored original, that
  record and the image in the stack agree, so a digest bump alone fails CI. The
  record was checked against the pinned image on 26 November 2026.
- **Tests:** `tests/test_onlyoffice_editor.py`, `tests/test_refresh_editor_original.py`,
  `tests/test_onlyoffice_private_views.py` (headless Chrome).

### OFFICE-2 Sheet-view empty-filter crash guard (temporary)

- **What and why:** in 10.0.0 build 169, an empty column filter makes
  `CT_NsvFilter.IU()` throw and the workbook goes blank.
- **How:** in `editor-wopi.ejs`, a patch of **minified** methods (`IU`, `zq`, `Eh`, ...)
  that applies only while the unsafe method is detected; repair tool
  `integrations/onlyoffice/sheetview_sanitize.py`.
- **Upgrade:** **re-check;** minified names change in every build, so the guard switches
  itself off **silently** (safe if upstream fixed it, unsafe if not). Test whether the
  new build still crashes; remove the guard once it does not.
- **Tests:** `tests/test_onlyoffice_sheetview_filter.py`.
- **Upstream:** ONLYOFFICE/DocumentServer#3954 (26 November 2026). The throwing code is
  unchanged in sdkjs `v10.0.0.176` and master.

### OFFICE-3 Start command removes a stale supervisor PID file

- **What and why:** a reused PID made the image skip supervisord and the editor
  returned 502 (`docs/decisions.md`).
- **How:** `deployment/stacks/editor-onlyoffice.compose.json` runs
  `rm -f /var/run/supervisord.pid; exec /app/ds/run-document-server.sh`.
- **Upgrade:** **re-check.** Loud if the script moves. Retire if upstream cleans it up.
- **Tests:** `tests/test_onlyoffice_editor.py::test_stale_supervisor_pid_removed_on_start`.

### OFFICE-4 Our `local-production-linux.json`

- **What:** save every 2 minutes instead of only after everyone closes (P61);
  `request-filtering-agent.allowPrivateIPAddress: true` (overrides an upstream security
  default so the private WOPI host is reachable); `ipfilter` naming the bridge
  (ONLYOFFICE 10 calls only WOPI hosts in its ipfilter); `wopi.enable`. Environment:
  `GENERATE_FONTS=false` (reason **to verify**), JWT and WOPI settings.
- **How:** `deployment/config/onlyoffice-local-production-linux.json`.
- **Upgrade:** **re-check** key names. **Silent** if a key is renamed (saves only on close).

### OFFICE-5 Shutdown, cache and internal command API relied on

- **What:** 5 minutes stop grace so the image's `documentserver-prepare4shutdown` saves
  open documents; upstream cache expiry defaults; `tools/editor_safety.py` uses the
  internal `http://localhost/command` (`getForgottenList`, `getForgotten`, `forcesave`,
  `drop`), the log paths and log line format (`PutFile`, `storeForgotten`,
  `changesError`) and the cache path.
- **Upgrade:** **re-check.** **Silent:** a changed log format makes the safety watch blind.
- **Tests:** `tests/test_editor_safety.py`.

### OFFICE-6 Free edition's touch editor is view-only

- **What:** phones use the desktop editor (`docs/decisions.md` P42).
- **Upgrade:** **re-check** on a phone.

### OFFICE-7 The editor's status page and internal interface stay private at the proxy

- **What and why:** ONLYOFFICE 10 has no admin panel. Its status page (`/info`) and
  cluster interface (`/internal`), also under a `/<version>/` prefix, are allowed to
  localhost only by its own nginx rules, which do not trust forwarded addresses, so
  they are refused through the proxy (checked on test 26 November 2026: 403). The
  test ingress also keeps them private (P92), so they stay closed even if the
  info page is turned on as ONLYOFFICE's documentation describes. This replaced a
  rule for Collabora's admin paths, which ONLYOFFICE does not have. Production has
  no such proxy rule and relies on ONLYOFFICE's own.
- **How:** `office-admin` in `tools/prepare_ingress.py`; ONLYOFFICE's
  `/etc/onlyoffice/documentserver/nginx/includes/ds-docservice.conf`.
- **Upgrade:** **re-check** the paths ONLYOFFICE restricts in that file (new private
  interfaces), and that `/info/` returns 403 through the proxy.
- **Tests:** `tests/test_rebuild_templates.py::test_ingress_references_and_narrow_public_response_routes`.

### OFFICE-8 A date filter copied into a sheet view makes the save fail (one-statement correction, re-check)

- **What and why:** in 10.0.0 build 169, when a sheet has an active date filter (`dateGroupItem`), a new sheet view
  makes the server's save fail (`Cannot read property 'xh' of undefined`, exit 86, callback status 3). It happens in
  a stock editor when a person creates the view; our private view keeper (OFFICE-1) creates one on every sheet
  visited, so with it opening such a file is enough. Our empty-filter guard (OFFICE-2) neither causes nor prevents it.
- **Cause:** `Filters.Read_FromBinary2` (`cell/model/WorkbookElems.js`) stores the return value of
  `AutoFilterDateElem.Read_FromBinary2`, which returns nothing, so a date filter read back from a change record
  becomes an empty entry; writing it again throws. Still so in upstream `master` on 3 December 2026.
- **How:** `integrations/onlyoffice/patch_sdkjs.py`, mounted into the editor and run before it starts: it reads the
  element and then stores it, in the built `sdkjs/cell/sdk-all.js` (browser and server use the same file), only when
  the faulty statement appears exactly once, and rebuilds the script cache. The editor's own start script gives
  browsers a new cache address at every start. The [upload SOP](sop/spreadsheet-upload.md) applies until the
  correction is on the server in question.
- **Second correction, same file:** `AutoFilterDateElem` wrote start and end as whole numbers in the change record,
  so a date filter by hour, minute or second lost its time in a view's copy. Both are now written and read as full
  numbers. It changes the record, so server and browsers must run the same script (they do; a restart gives
  browsers a new cache address; an open tab should be reloaded).
- **Upgrade:** **re-check, enforced:** run `tools/onlyoffice_filter_check.py` (without and with `--corrected`) on the test host and record the result
  in `integrations/onlyoffice/filter-view-check.json`; the tests fail on a new image until then. When it reports
  fixed on the version we run, bring the owner the result to retire the practice.
- **Tests:** `tests/test_onlyoffice_filter_check.py`; the check itself needs a Docker host.
- **Upstream:** reported on ONLYOFFICE/DocumentServer#3954 (comment, 3 December 2026).

## Stalwart mail

Made against: 1.1.1; re-checked on 1.2.2 and moved to 1.2.3 (P163).

### MAIL-1 Set-up through Stalwart's admin JMAP API

- **What:** `integrations/mail/stalwart_bootstrap.py` ("native Stalwart v1.1 JMAP") calls
  `x:Directory`, `x:Bootstrap`, `x:Domain`, `x:Account`, `x:Authentication`,
  `x:SystemSettings`, `x:NetworkListener`. Workarounds: bootstrap mode is detected
  by the error text `'bootstrap mode'`; a container restart activates bootstrap;
  another restart because the running server caches session advertisements.
- **Upgrade:** **re-check** on an isolated server or the test server. Loud. Re-checked on 1.2.2 (P163), which
  needed a one-time role permission step (`STALWART_UPDATE_ROLE_PERMISSIONS=true` for one start) and adds the
  Exchange protocols, kept off by `exchange_off` (`x:Exchange`).
- **Tests:** none (runs during test refresh, `tools/restore_test_data.py`).

### MAIL-2 Sender-only service accounts

- **What:** `integrations/mail/smtp_senders.py`: `x:Account` with a custom role allowing
  only sign-in and sending, and `x:AppPassword` with allowed addresses
  (`docs/mail-smtp.md`).
- **Upgrade:** **re-check.** **Silent** if the permission model changes and the accounts
  get wider rights.

### MAIL-3 Routes and certificates

- **What:** `/jmap`, `/dav`, `/.well-known/{jmap,caldav,carddav}` go to Stalwart and it
  answers the certificate challenge for the mail host
  (`deployment/production/mail.traefik.yaml`, `deployment/config/proxy/office-acme.yml`);
  the set-up turns off Stalwart's own certificate request.
- **P168:** a password (HTTP Basic) sent to those paths is refused on the public host and accepted from the private
  networks only, because Stalwart's administration runs through the same `/jmap` endpoint
  (`tools/prepare_ingress.py` `mail-jmap-password`; production `mail-jmap-password-block`).
- **Upgrade:** **re-check** certificate renewal dates; **re-check** that no new Stalwart path that accepts a password
  is routed publicly without the P168 rule, and that a public admin call is refused (401 from the proxy is wrong,
  403 is right).
- **Tests:** `tests/test_rebuild_templates.py`.

### MAIL-4 Stalwart behaviour to check after restarts

- **What:** after a reboot, settings held in memory went stale (JMAP 500) until
  `ReloadSettings` (P57 item 7, not built); the image's log folder did not exist, so
  Stalwart wrote no logs (fixed by P69, MAIL-7: the tracer writes to the data volume). `dnsZoneFile` regenerates itself;
  ignore it in settings comparisons.
- **Upgrade:** **re-check** sign-in and logs after every restart or upgrade.

### MAIL-5 Mail store backed up as an opaque database

- **What:** stopped and copied for backup and export; not scrambled on test.
- **Upgrade:** **re-check** the restore drill.
- **Tests:** `tests/backup/test_backup.py`.

### MAIL-6 People use mail only through our own clients (P18; made against Stalwart 1.1.1)

- **What:** `restrict_people` in `integrations/mail/stalwart_bootstrap.py` runs at every mail set-up, on both
  tiers.
  - **Listeners:** it destroys every IMAP, POP3 and ManageSieve listener (`x:NetworkListener`, protocol names
    compared without case; Stalwart 1.1 writes `manageSieve`). It also destroys every SMTP listener except
    ports 25 and 465. On test no SMTP listener is kept.
  - **Role:** it adds denials to the `disabledPermissions` of upstream's built-in "User" role (`x:Role`), which
    people hold: every `imap*`, `pop3*` and `sieve*` permission (ManageSieve; the JMAP filter calls `jmapSieve*`
    stay), and `sysAppPasswordCreate`/`Update`, `sysApiKeyCreate`/`Update`, `sysPasskeyCreate`/`Update` and
    `sysAccountPasswordUpdate`. Existing denials are kept, so mail retention's denial of permanent deletion
    (P69, `integrations/mail/retention.py`) and this one keep each other. A first version used a role of its
    own, which would have dropped those retention denials; it ran once on the test server and was undone there.
    It stops when there is not exactly one built-in User role.
  - **Credentials:** it removes every credential, app password and API key of people's accounts (`@type` User
    with the `User` role). Service senders (`Custom` role, MAIL-2) and administrators are left alone.
  - The running server reads listeners and role permissions only when it starts. On the test server a
    closed listener still answered, and a person could still make an app password, until a restart. So the set-up
    restarts Stalwart after any change; test restarts it anyway.
  - The accepted token audiences are the webmail's client and `extra_client_ids` (the phone app's, once it
    exists).
  - The renderer refuses to publish ports 110, 143, 587, 993, 995 and 4190 (`production_mail_ports` and
    `production_bindings`), and binds 465 to a private address only (`check_mail_port` in
    `tools/prepare_runtime.py`).
  - The webmail hides its "Security" settings page (app passwords, API keys, set-up of other mail apps):
    `components/cloud-mail-policy.tsx`, mounted in our `app/(main)/layout.tsx`.
- **Why:** owner, 29 November 2026: chat and mail only in the Desk and our phone app, behind passkeys.
- **Upgrade:** **re-check.** **Silent** in three cases:
  - upstream renames permissions or adds a protocol, so people would gain it. Compare the "User" role's
    permission names after every upgrade;
  - the `settings-tab-security` test id changes, so the page shows again (the server still refuses);
  - credentials move out of `credentials`, `x:AppPassword` or `x:ApiKey`.

  1.2 adds the Exchange protocols: `exchange_off` keeps them off at every set-up, and the "User" role's permission
  names are compared before and after each upgrade (P163, 1.2.2).
  - **Exchange off:** `exchange_off` sets `x:Exchange` `enable` to false and the set-up restarts the server when it
    changed it. Stalwart 1.1 has no such object and is left alone.
- **Tests:** `tests/test_mail_clients_only.py` (fake server; renderer); on the test server, the receipt of the
  first run lists the closed listeners and the refused app password.

### MAIL-7 Mail retention settings (P69)

- **What and why:** company mail is kept on the Community edition
  (`integrations/mail/retention.py`, README "Retention"): a system Sieve script at the
  SMTP DATA stage copies every message to an archive account; the built-in User and
  Group roles lose `imapDelete`, `imapExpunge`, `jmapEmailDestroy`, `jmapMailboxDestroy`
  and `pop3Dele`; `DataRetention.expungeTrashAfter` is switched off; the log tracer moves
  to `/var/lib/stalwart/logs/`. Settings made through the admin JMAP API, recorded in a
  receipt first. P18 adds its own denials to the same User role.
- **Relies on:** the DATA stage seeing inbound, authenticated and JMAP submissions (proved
  on 1.1.0 and 1.1.1); the permission names; `Email/query` with `inMailbox`,
  `hasKeyword` and `before` for the `drafts` clean-up (WEBMAIL-4).
- **Upgrade:** **re-check** on the test site with `retention.py status` and the
  end-to-end checks in PR #69: a journal copy for each path, a refused permanent delete,
  the reader's read-only access, the log on the data volume. **Silent** if a new
  protocol or permission can destroy mail: 1.2 adds the Exchange protocols, kept off (MAIL-6), and its permission
  step never re-adds a permission listed in `disabledPermissions`.
- **Tests:** `tests/test_mail_retention.py` (fake server).

## Bulwark webmail

Made against: commit `c843a4a` (1.22.1, re-applied 2 December 2026, P163), `integrations/mail/upstream.json`.

### WEBMAIL-1 Whole-file overlay on upstream's source (re-apply every upgrade)

- **What:** replaces whole upstream files: login page, sign-in callback, main layout,
  mail composer (Drive attach button), auth store (logout hook) and the `Dockerfile`
  (`SENTRYCLI_SKIP_DOWNLOAD=1`); adds the session guard, test marker, Drive attach
  button and `lib/cloud-session.ts`.
- **Automatic sign-in after a sign-out (P139, owner, 1 December 2026; made against the pinned Bulwark commit):** in
  the login page's automatic SSO, upstream's rule "after a sign-out, show the login page" (#905, `consumeSignedOut`)
  is kept only outside the Desk: inside it the Desk's sign-out also ends the sign-in service's session (P133). Since
  1.22.1 the same rule covers upstream's second automatic path (the Lite sign-in with a login hint, #1860).
  The redirect-loop guard was ours too until 1.22.1: upstream fixed the stuck `sso_attempted` flag itself (#1819,
  `claimAutoSsoAttempt` in `lib/auto-sso-guards.ts`: the attempt's time, refused for 30 s), so that part of our change
  is **retired** (P163, 2 December 2026).
  **Upgrade: re-apply** with the file; **re-check** a Desk sign-out, then sign-in: Mail opens by itself.
- **How:** `integrations/mail/overlay/`, applied by `tools/prepare_mail.py`, which also
  packs the matching source for the AGPL.
- **Upgrade:** **re-apply** by a three-way merge of each file against the new commit:
  `tools/refresh_webmail_overlay_base.py --checkout <clone>` lists the files upstream
  changed, then `--write` records the new base. **Loud** since P91:
  `overlay_base` in `integrations/mail/upstream.json` holds the upstream checksum of
  every file we replace, `tools/prepare_mail.py` stops when the clone differs, and
  the tests fail when the commit changes without it. Checked against a clone of the
  pinned commit on 26 November 2026.
- **Tests:** `tests/test_webmail_overlay_base.py`; constants in
  `tests/test_logout_and_signin.py`, `tests/test_rebuild_templates.py`.
- **Sign-out on the Desk (P53):** our added `components/cloud-session-guard.tsx` hides every
  control whose label is "Sign out", "Sign out of ..." or "Logout" inside the portal (account
  menu, navigation rail, settings row, command palette), and turns it into "Back to home"
  when the webmail is opened on its own. The match is on the English labels
  (`locales/en/common.json`: `sign_out`, `sign_out_of`, `sign_out_all`, `logout`); "Sign out
  now" in the idle-limit dialog is left alone. It reports an open composer
  (`data-testid="email-composer"`) as unsaved work and signs out with the store's
  `logoutAll()`. **Upgrade: re-check** the labels, the test id and each place a sign-out
  control appears. **Silent** if a label changes. No replaced file is added for this.
  Test: `tests/test_desk_signout.py` (static).

- **Inside the Desk (P111, P116; made against Bulwark Webmail 1.21.2):** our own component
  `components/cloud-session-guard.tsx` (not an upstream file) restyles upstream's layout from the
  outside when the webmail is inside the Desk and the window is at least 1024 px wide. It finds the
  navigation rail through `[data-tour="nav-mail"]` and `[data-tour="nav-settings"]`, the folder pane
  through `[data-tour="sidebar"]`, marks them with classes of ours (`uf-rail`, `uf-rail-inner`,
  `uf-pane-row`, `uf-collapse`, `uf-lane-hide`) and lays the rail out as a row beneath the account
  name, or across the top on pages without a folder pane; the fold button is the header row's
  button without a text. It also applies the Desk's font size as page zoom. **Upgrade: re-check**
  the mail, calendar, contacts and settings pages inside the Desk after every webmail upgrade.
  **Silent** if upstream renames the `data-tour` marks or restructures the rail (the two panes
  would simply show as upstream draws them). Test: `tests/test_desk_top_bar.py` (static).
- **Owner's changes inside the Desk (P116, P53; 29 November 2026; made against 1.21.2):**
  - Each run of the layout script decides afresh which elements carry our marks and removes them
    from every other element. Below 1024 px no lane marks are kept, because upstream's compact
    (600 to 1023 px) and phone (under 600 px, `PHONE_BELOW` in `hooks/use-media-query.ts`)
    layouts draw other elements where the rail was. A pane folded while narrow is opened again
    each time the window is wide. A class or variable is written only when it changes.
  - The rail's "add an application" button (`uf-lane-add`) is hidden.
  - The account menu, which upstream portals to `body` and places at the account button's bottom
    (`components/layout/account-switcher.tsx`, found through the button's `aria-controls`), gets a
    44 px top margin so that it opens below our row of entries.
  - Mail's own search, its filters and the "/" shortcut are left as upstream draws them (owner, 30 November 2026;
    they were hidden from 29 November while the Desk had a search box).
  - **Desk messages:** `ready` (on load and after sign-in).
  - **Upgrade: re-check** narrowing and widening and the account menu. **Silent** if upstream renames the
    switcher's `aria-controls` (the menu covers the row again). Test:
    `tests/test_desk_top_bar.py` (static).

### WEBMAIL-2 Admin policy and blocked admin routes

- **What:** `/app/data/admin/policy.json` with `filesEnabled: false`; public `/admin`,
  `/api/admin` and `/setup` blocked except `GET /api/admin/policy`;
  `STALWART_ADMIN_ACCESS=off`, `BULWARK_TELEMETRY=off`, `AUTO_SSO_ENABLED=true`.
- **Upgrade:** **re-check.** **Silent** if the policy format or admin paths change (Files
  could come back on, or admin could be exposed).
- **Tests:** `tests/test_rebuild_templates.py`.

### WEBMAIL-3 Framing settings must come from compose `environment`

- **What:** frame ancestors and the parent origin are set in `environment`, not
  `env_file`; Mail framing was lost once when they were carried over the wrong way.
- **Upgrade:** **re-check** webmail opens inside the portal.

### WEBMAIL-4 Retention: texts replaced and drafts moved to Trash (P69)

- **What and why:** with MAIL-7, people cannot delete mail for good.
  - `integrations/mail/locale-overrides.json`: 16 English texts that promised a
    permanent delete say that company mail is kept.
  - `integrations/mail/source-patches.json`: five exact replacements in
    `lib/jmap/client.ts`. Upstream saves each version of a draft as a new message and
    destroys the old one, and destroys the last draft after sending. Both destroys are
    refused under MAIL-7, so every version stayed in Drafts (3 copies for one email on
    the test site, 30 November 2026). Our helper moves the retired draft to Trash with
    its `$draft` keyword, and `retention.py drafts` (daily timer
    `deployment/mail-retention-drafts.*.example`) removes unsent drafts that sat in Trash
    for a day. A draft saved on the device while offline keeps upstream's destroy.
- **How:** `tools/prepare_mail.py` applies both after the overlay (WEBMAIL-1). Each
  replaced text and code snippet must occur exactly once in the pinned upstream file, or
  the build fails. **Loud.**
- **Upgrade:** **re-apply**: when the build stops, read upstream's change and rewrite the
  entry. Then **re-check** on the test site: the Trash, "Delete forever" and "Empty
  Trash" texts, and that composing and sending an email leaves no copy in Drafts.
- **Retire when:** upstream offers a setting to move drafts to Trash instead of
  destroying them, or Stalwart Community gains a per-folder destroy right (then Drafts
  alone can allow it).
- **Tests:** `tests/test_mail_retention.py`.

## Paperless-ngx (documents)

Made against: 3.4.2.

### DMS-1 Our Django app inside Paperless

- **What and why:** the documents app follows portal sign-in and logout
  (`integrations/dms/README.md`). `cloud_session` is added through `PAPERLESS_APPS` and
  `PYTHONPATH`, appends a middleware in `ready()`, serves `/cloud-session.js`, logs out
  on a session mismatch and **injects a script before `</body>`** of HTML responses.
- **How:** `integrations/dms/cloud_session/`, `deployment/stacks/dms.compose.json`.
- **Upgrade:** **re-check** sign-in and logout. **Silent** if Paperless or Django builds
  the middleware earlier or changes how pages are served.
- **Tests:** static (`tests/test_rebuild_templates.py`, `tests/test_logout_and_signin.py`).
- **Sign-out on the Desk (P53):** inside the portal `session.js` hides the link or form that
  points at `accounts/logout/`; opened on its own it relabels it "Back to home" and sends it
  to the portal. It reports unsaved work from `pngx-document-detail form.ng-dirty`.
  **Upgrade: re-check** both views and the edited-document answer. **Silent** if the logout
  address or the component name changes. Test: `tests/test_desk_signout.py` (static).

- **Inside the Desk (P111, P114; made against Paperless-ngx 3.4.2):** a second block of
  `session.js`, which does nothing when the DMS is not inside the Desk. It hides
  `pngx-app-frame>nav.navbar` (the green band with the logo, search, Upload, the bell and the user
  menu), removes the 64 px the left pane and the page keep free for it, hides the left pane's link
  to `docs.paperless-ngx.com`, adds a small menu button on narrow screens that presses the hidden
  `.navbar-toggler` (at the top left since P153, owner 1 December 2026, as in Mail; the page starts 52 px
  lower there; its menu, `#sidebarMenu.show`, opens as a panel under it, only as big as its items, and a tap outside
  it or a page picked in it closes it, owner 2 December 2026), answers the Desk's search with `GET /api/documents/?query=` (API version 9,
  the person's session) and opens `/documents/<id>/details`; sets `data-bs-theme` for the mode. The
  name "Paperless-ngx" with its version stays in the left pane's footer and is in the Desk's About.
  The script address carries a date (`/cloud-session.js?v=...` in `middleware.py`). **Upgrade:
  re-check** the dashboard, a document and the phone width. **Silent** if the element names change.
  Test: `tests/test_desk_top_bar.py` (static).

- **Left menu (owner, 28 November 2026):** a third block of `session.js` hides `.sidebar-slim-toggler`,
  sets the pane to 204 px (`#sidebarMenu`, `main.col-sidebar-expanded`), turns each `h6.sidebar-heading`
  into a drop-down for the list after it (the row holding `.attributes-row` and the version line always
  stay), removes the link from the "Paperless-ngx v…" line, and puts the Desk's mode back into
  `data-bs-theme` whenever Paperless rewrites it. **Upgrade: re-check** the menu on the dashboard and on an
  administration page, and the mode.

- **The owner's look, 29 November 2026 (P111, P53):** in the same third block, `.attributes-row` is drawn like
  the two headings (its icon and `.attributes-expand-btn` hidden, an arrow of ours, the whole row presses the
  hidden button; the submenu's icons hidden); groups lose their extra margins; the version line
  (`li.uf-version`) is hidden and its text ("Paperless-ngx v…") is written as plain text into `#uf-dms-version`
  at the foot of `.sidebar-sticky`, so `.version-check` (the round (i) and its update box) is gone. The second
  block tells the Desk `{type: 'ready', signedIn}` and answers `{type: 'find', text, round}` by opening
  `/documents?query=<text>`. **Upgrade: re-check** the Attributes row, the foot of the pane and the search;
  **silent** if `.attributes-row`, `.attributes-submenu`, `.attributes-expand-btn` or the query parameter
  change. Test: `tests/test_desk_top_bar.py` (static).
  Owner, 2 December 2026 (P153): Paperless puts the Attributes row first inside Manage's list, so Manage's entries
  opened under it; the list is laid out as a column (`display:flex`) and the Attributes row (`li.uf-keep`) is drawn
  last in it (`order:99`), so it reads as a header of its own between Manage and Administration. **Upgrade:
  re-check** with Manage open. Test: `tests/test_narrow_layout.py`.
  Owner, 2 December 2026 (P153): the version line is not shown at all; `li.uf-version` stays hidden and
  `#uf-dms-version` is no longer written. The Desk's About lists Paperless-ngx with its version
  (`portal/components.json`). **Upgrade: re-check** that no version line or (i) appears in the pane. Test:
  `tests/test_desk_top_bar.py` (static).

### DMS-2 Set-up through the Django shell

- **What:** `integrations/dms/bootstrap.py` uses permission codenames of the `documents`
  models and the DRF token.
- **Upgrade:** **re-check.** **Silent:** a renamed model gives groups narrower or wider rights.

### DMS-3 Test-copy scrambler writes SQL against Paperless tables

- **What:** `tools/cripple_snapshot.py` scrubs documents, correspondents, tags, notes,
  custom fields, mail accounts, social accounts, users, audit log and share links;
  `tools/export_snapshot.py` skips sessions and tokens.
- **Upgrade:** **re-check** the schema changes. **Silent:** new personal-data tables or
  columns stay unscrubbed on test.
- **Tests:** `tests/test_cripple_snapshot.py` (synthetic).

### DMS-4 Paperless API used by the document worker

- **What:** tags, documents (`full_perms`, `set_permissions`), notes, tasks (accepts two
  response shapes) in `integrations/document-worker/document-worker.py`.
- **Upgrade:** **re-check.** Loud.

### DMS-5 Sign-in settings and framing

- **What:** OIDC settings, regular login off, `CONSUMER_DELETE_DUPLICATES=false`; at the
  proxy, X-Frame-Options is removed and the CSP is **replaced** with `frame-ancestors`
  (`deployment/config/proxy/place-holder-frames.yaml`, `deployment/production/dms.traefik.yaml`).
- **Upgrade:** **re-check.** **Silent:** CSP directives Paperless adds are dropped by ours.

## Processing, databases and small components

- **TIKA-1** Apache Tika 3.2.3: plain image. **None.**
- **GOTENBERG-1** Gotenberg 8.40.0: `--chromium-disable-javascript=true`,
  `--chromium-allow-list=^file:///tmp/.*` (hardening; anchored with `^` since P164, which Gotenberg 9 asks for).
  **Re-check** flag names (loud).
- **GOTENBERG-2** Gotenberg reachable by Paperless only (P164, workaround for GHSA-3v3v-7mvv-p8cw, critical, no
  fix in 8.x): Gotenberg is on its own stack's internal network and on `documents`, an internal network shared
  with Paperless only (DMS creates it, processing joins it), not on the shared workspace network. Paperless reaches
  it as `office-gotenberg` on that network. `tools/prepare_runtime.py` refuses any other member and any profile
  network for Gotenberg; `tests/test_gotenberg_isolation.py`. **Re-check** at every Gotenberg or Paperless
  upgrade; **workaround to retire** when we run a Gotenberg with the fix (9.11.1 or later), which needs a Paperless
  that speaks the Gotenberg 9 routes (Paperless #14839). Gotenberg 9 removed `/forms/pdfengines/merge` and
  renamed `pdfa` (tested 2 December 2026).
- **COREDNS-1** CoreDNS 1.15.0: the Corefile is kept by the operator outside the
  repository. **Re-check** it.
- **MARIADB-1** MariaDB 11.8.9: character-set flags, `MARIADB_AUTO_UPGRADE=1`, the image's
  `healthcheck.sh`, tools call `mariadb` / `mariadb-dump`. **Re-check** (loud).
- **POSTGRES-1** PostgreSQL 16.16 / 17.12: identity runs with `jit=off`; a major version
  needs dump and restore; the documents health check hard-codes `-U paperless`.
  **Re-check.**
- **REDIS-1** Redis: broker with `--appendonly yes`; restore runs `FLUSHALL`. **None.**
- **NGINX-1** nginx: our own full `nginx.conf` for the identity gateway and invitation
  companion (Docker DNS `127.0.0.11`) and the website `default.conf` (the website on `1.30.8-alpine` since
  P163, 2 December 2026, re-checked on the test site). **Re-check** (low).
- **MONITORING-1** Prometheus, Grafana, Loki, Alloy, node_exporter, cAdvisor
  (`integrations/monitoring/observability/compose.yml`): pinned and, since P91, in
  `deployment/upstream-watch.json` (the watch now reads the module compose files).
  **Re-check** at upgrade. Grafana 13.3.2 and Loki 3.7.11 (P163, 2 December 2026): a start-up check with our config on
  the test VM (there is no test copy), then a dashboard check on production.

## Traefik (Coolify's proxy)

### PROXY-1 Response headers rewritten so apps open inside the portal

- **What:** X-Frame-Options removed for Drive, ONLYOFFICE and Mail; the DMS CSP replaced
  (DMS-5). `deployment/config/proxy/place-holder-frames.yaml`, `tools/prepare_ingress.py`.
- **Upgrade:** **re-check** each app opens in the portal.

### PROXY-2 Routes that bypass the sign-in gate

- **What:** push, native phone-app, onboarding response and invitation routes at higher
  priority, each stripping identity headers (AUTHENTIK-12, FRAPPE-14).
- **Upgrade:** **re-check.**

### PROXY-3 HTTP/3 off and `Alt-Svc: clear` for the relayed test host (temporary)

- **What and why:** browsers reused an open production connection, and HTTP/3 reached
  production's 503 page (`docs/decisions.md`). `tools/prepare_ingress.py`,
  `tools/coolify_proxy_hosts.py`, `tools/coolify_proxy_http3.py`.
- **Upgrade:** **re-check.** Retire when test is no longer relayed.
- **Tests:** `tests/test_rebuild_templates.py`.

### PROXY-4 Forwarded headers trusted on the private entry point only

- **What and why:** without it the proxy dropped `X-Forwarded-Uri` and sign-in landed on
  the landing page; the auth bridge exists because a second HTTPS proxy replaced
  `X-Forwarded-Host`. `tools/sso_proxy_trust.py`, `tools/prepare_auth_bridge.py`.
- **Upgrade:** **re-apply** if Coolify resets the proxy (private PROXY-P2).
- **Tests:** `tests/test_sso_proxy_trust.py`, `tests/test_rebuild_templates.py`.

### PROXY-5 Traefik v3 syntax and internal services

- **What:** `ipAllowList`, `HeaderRegexp`, `PathRegexp`, `noop@internal`,
  `acme-http@internal`; a HostSNI rule cannot list several host names, and the relay
  router needs an explicit priority (`tools/prepare_test_relay.py`).
- **Upgrade:** **re-check** on a major Traefik upgrade (loud: configuration refused).

### PROXY-6 Own certificate per name; two Let's Encrypt resolvers (P11)

- **What:** every public name gets a Let's Encrypt certificate from Traefik.
  - **Production names:** HTTP challenge (`acme-http@internal`), with challenge routes
    above all other port-80 routes for those names (`own-certificate-acme-validation`
    in `deployment/config/proxy/office-acme.yml`).
  - **Relayed test names:** a second resolver `letsencrypt-tls` with the TLS-ALPN
    challenge (proxy flags from `tools/coolify_proxy_tls_resolver.py`; it shares the
    ACME storage), so their port-80 challenges keep reaching the test host.
  - **Relies on:** Traefik skips any name that a loaded certificate covers, without
    checking its expiry date (`getUncheckedDomains` in 3.7.20, unchanged in 3.8.0). So no copied
    certificate may be loaded for these names. The challenge handler answers only its
    own tokens.
  - The manual live item, removing the copied wildcard from production, is in the
    private companion.
- **Upgrade:** **re-check** on a Traefik upgrade: certificates renew (dates in the
  HTTPS probe), each production name's port-80 challenge path still reaches Traefik,
  and the running proxy still has the second resolver (`--check`). **Re-apply** if
  Coolify resets the proxy configuration.
- **Tests:** `tests/test_rebuild_templates.py::test_every_certificate_name_answers_its_http_challenge`,
  `test_test_relay_terminates_and_forwards_only_test_hosts`,
  `test_tls_resolver_flags_are_added_once_and_keep_the_rest`.

### PROXY-7 Alert report route on the private entry point only (P72 stage 2)

- **What and why:** servers report to the ERP alert inbox over the tailnet. One POST-only router for
  `/api/method/erpnext_drive_integrations.admin_alerts.api.report` on the private entry point (`mailprivate`),
  without the sign-in gate, identity and Authorization headers removed; the method checks its own per-server
  token. The public entry point keeps the ERP behind the gate. The test ingress serves the same router on its one
  entry point limited to `private-admin` (tailnet range and localhost).
  `deployment/config/proxy/cloud-alert-report.yaml`, `tools/prepare_ingress.py`.
- **Relies on:** the private entry point being bound to the tailnet address only, and Traefik's `ipAllowList`
  matching the connection's source address (no `ipStrategy`) on the test host.
- **Upgrade:** **re-check** on a Traefik or Coolify upgrade: a server's report over the tailnet succeeds and the
  same POST on the public address gets the sign-in gate. **Re-apply** (reinstall the file) if Coolify resets the
  proxy's dynamic configuration.
- **Tests:** `tests/test_rebuild_templates.py::test_alert_report_route_is_private_entry_point_only`,
  `test_test_ingress_limits_the_alert_report_route_to_private_networks`.

## Coolify

### COOLIFY-1 Services registered through Coolify's internals

- **What:** `tools/coolify_native.py` runs PHP in the Coolify container with
  `App\Models\Server/Project/Service`, `->parse(isNew:)`, `new_public_id()`,
  `connect_to_docker_network` and `/data/coolify/services/<uuid>`. Workaround:
  Coolify's parser writes an empty `ports` list as null and empty `volumes` as `{}`,
  which Compose rejects, so empty fields are dropped first.
- **Upgrade:** **re-check.** Loud. Retire the workaround when Coolify fixes its parser
  (reported as coollabsio/coolify#12667, 26 November 2026).
- **Tests:** `tests/test_rebuild_templates.py::test_coolify_registration_drops_empty_ports_and_volumes`.

### COOLIFY-2 Direct edits of Coolify's stored proxy configuration

- **What and why:** Coolify rebuilds the proxy from its stored copy at boot, and a
  proxy restart from its dashboard drops service networks. Our tools update
  `servers.proxy` (`last_saved_proxy_configuration`, `last_saved_settings`) in
  `coolify-db` and the proxy compose file (`tools/coolify_proxy_hosts.py`,
  `tools/coolify_proxy_http3.py`, `tools/sso_proxy_trust.py`).
- **Upgrade:** **re-check** after every Coolify upgrade and reboot. **Silent** if Coolify
  regenerates the proxy without our settings.
- **Tests:** `tests/test_rebuild_templates.py`.

### COOLIFY-3 Other reliance on Coolify storage

- **What:** `tools/drift_check.py` reads `services.description`; `tools/restore_identity.py`
  reads the backed-up service compose; production uses route files instead of
  container labels because a Coolify redeploy can silently restore old settings
  (`docs/production-moves.md`). A re-render can bring back an older stored image.
- **Upgrade:** **re-check.**
- **Tests:** `tests/test_promotion_plan.py`, `tests/test_restore_identity.py`.

### COOLIFY-4 Nightly Docker cleanup deletes the ERP core image (temporary)

- **What:** the forced cleanup removes unused images, including the ERP core and
  images built the evening before; about 20 minutes of rebuild per release until P71.
  Switched off by hand on the test VM (private PROXY-P4).
- **Upgrade:** **re-check** which cleanup the new Coolify runs (`docs/production-moves.md`).

## Host: Docker, Tailscale, TrueNAS, RustFS

- **DOCKER-1** `tools/test_egress.py` inserts rules into the `DOCKER-USER` chain and needs
  IPv6 off on that network. **Re-check.**
- **TAILSCALE-1** Docker starts after `tailscaled` and waits for the tailnet address (a
  drop-in from `tools/render_host_checks.py`); the trusted PROXY-protocol source is the
  Docker gateway because Tailscale masquerades forwarded traffic. **Re-check** unit names
  (**silent** if ordering is lost). Tests: `tests/test_host_checks.py`.
- **TRUENAS-1** TrueNAS snapshot tasks refuse internal app storage, so a root cron job
  runs `integrations/backup/zfs-snapshot-guard.sh` (temporary; TrueNAS does not list
  these snapshots). **Re-check** after TrueNAS upgrades. Tests:
  `tests/backup/test_backup.py`.
- **RUSTFS-1** `integrations/backup/harden_storage.py` uses S3 versioning and lifecycle;
  RustFS rejected the `s3:PutLifecycleConfiguration` action name, so the tool was
  changed, and the key policy was attached by hand. **Re-check** with `verify`.
- **HOST-1** systemd units and cron entries installed by hand from rendered templates:
  see private HOST-P1. **Re-check** after OS or Docker upgrades.

## Mobile app (Expo, React Native)

- **MOBILE-1** Windows Android build: short worktree folder (260-character path limit in
  the SQLCipher C++ build), `pnpm install --config.node-linker=hoisted`, undo
  `expo prebuild`'s `package.json` change, CMake 3.31.6, JDK 17, arm64 only
  (`mobile/README.md`). **Re-check** on SDK upgrades.
- **MOBILE-2** Jest maps `lucide-react-native` to its CommonJS bundle
  (`mobile/package.json`; reason **to verify**). **Re-check.**
- **MOBILE-3** `predictiveBackGestureEnabled: false` (reason **to verify**),
  `useSQLCipher: true`, React Compiler experiment (`mobile/app.json`). **Re-check.**
- **MOBILE-4** Planned Android package `in.unformat.erp`: Kotlin files need backticks
  around `in` (expo#26910), and an open SDK 58 bug means always prebuild with
  `--clean` (expo#53158). From P82 research, **to verify** when the trial starts.
- pnpm supply-chain settings (`mobile/pnpm-workspace.yaml`) are our policy, not a
  workaround. **None.**

## Frigate (camera recorder)

Added 29 November 2026 with P87, against Frigate 0.18.3 (source read at tag `v0.18.3`).

### FRIGATE-1 The Cameras application relies on Frigate's sign-in and media addresses

- **What and why:** the ERP shows live view and recordings without publishing the recorder (P87). It relies on:
  `POST /api/login` answering with the cookie `frigate_token` (a signed token whose `exp` we read, accepted as
  `Authorization: Bearer`); `GET /api/<camera>/recordings?after=&before=` (`start_time`, `end_time`) and
  `GET /api/review?severity=alert` (`start_time`, `end_time`, `camera`, `data.objects`); the HLS addresses
  `/vod/<camera>/start/<s>/end/<e>/master.m3u8` with **relative** piece addresses; go2rtc's MSE socket
  `/live/mse/api/ws?src=<stream>`; `/api/<camera>/latest.jpg?height=`. Anything else is refused by
  `erpnext_drive_integrations/cameras/rules.py`, including every download address (`clip.mp4`, exports,
  `/recordings/`, `/clips/`) and `/api/notifications/*` (GHSA-w3c4-957q-2jw4, open in 0.18.3).
- **How:** `erpnext_drive_integrations/cameras/` (rules, recorder client, ERP calls), the `/cameras/stream/`
  location in `deployment/erp/frappe.conf.template` (BUILD-2), `public/cameras/cameras.js` (the MSE message
  `{"type": "mse"}` as Frigate's own player sends it).
- **Upgrade:** **re-check** at every Frigate upgrade on the test site: sign-in, a still, live view, an hour of
  recordings and an alert play; and read the release notes for changes to `/api/login`, `/vod/`, `/live/mse/` and
  the review fields. **Silent:** a renamed field empties the lists without an error; a token without `exp` stops
  the sign-in (the page says the recorder cannot be reached).
- **Known upstream behaviour we work around:** a token stays valid until it expires even after the account's
  password changes (Frigate checks the password only when it refreshes a cookie); so rotating the ERP's recorder
  password also means clearing the ERP's cached token (`docs/sop/cameras.md`).
- **Tests:** `tests/test_cameras.py`.

### FRIGATE-2 Recordings are kept until the space runs out (Frigate's low-space cleanup)

- **What and why:** owner, 29 November 2026: keep recordings as long as the storage allows. Frigate has no such
  setting; its day limits are set to a far ceiling (3650 days) and we rely on its cleanup that deletes the oldest
  recordings when less than about an hour of space is left in `/media/frigate/recordings`
  (`frigate/storage.py` in 0.18.3). Snapshots are outside that cleanup and keep 30 days.
- **How:** `integrations/frigate/config.yml`.
- **Upgrade:** **re-check** that the low-space cleanup still exists and still measures the recordings folder.
  **Silent:** if it is removed, the disk fills and recording stops. Also to check on the trial host: that the
  dataset's quota is what the container sees as free space (`df` inside the app).
- **Tests:** `tests/test_frigate.py`.

### FRIGATE-3 The ERP's recorder account is made by hand in Frigate

- **What and why:** Frigate has no API keys, so the ERP signs in with its own account (role `viewer`). It is
  created in Frigate's user screen, not by code.
- **How:** `docs/sop/cameras.md`; the password is in the ERP's site settings (test: from a root-only file through
  `test_cameras` in the test profile).
- **Upgrade:** **none**; re-check that the account still signs in after an upgrade (FRIGATE-1).

## Retired

- **Collabora** was retired with P42 (the upstream comment was posted on
  CollaboraOnline/online#16276). **None.** Its deployment instructions and ingress
  rule were removed in P92; older records mention it as history.

## Lessons from earlier upgrades

1. Restarting or recreating oCIS alone silently drops the editor until the bridge
   restarts; health checks do not see it. Open a document after every Drive or editor
   change (25 November 2026 outage).
2. Coolify's nightly cleanup deletes unused images, including the ERP core and images
   built the evening before. Keep the core outside Docker and build on the morning of
   the release.
3. Coolify rebuilds the proxy from its stored copy at boot: a change made only to the
   file vanishes after a reboot. Save it through Coolify (COOLIFY-2).
4. Recreating the proxy drops Coolify's service networks; use the tool that re-attaches
   them.
5. Compose `environment` overrides `env_file`; when carrying settings over, compare
   with the running container (Mail framing lost on 19 November 2026).
6. A claim name can move: the ERP required a new claim, the live mapping sent the old
   one, and new sign-ins failed for days while long sessions hid it. Do a fresh
   browser passkey sign-in after every ERP or identity deploy.
7. After the Frappe 16.60.2 upgrade, module sync ran before `pre_model_sync` patches.
   Rehearse migrations on test with real data.
8. Version labels can lie (an app's branch tip differed from the tag in production).
   Compare source trees, not labels.
9. After a core upgrade, asset manifest entries pointed at the old image and broke
   Desk apps. Run `tools/verify_erp_assets.py`.
10. A Stalwart reboot left stale settings and no logs. Reload settings and check
    sign-in after a restart.
11. Files written by root with umask 077 inside the identity and webmail containers
    broke sign-in (HTTP 500) and webmail (crash loop). Make rendered files readable.
12. An advisory check was skipped once and Frappe stayed on a version with a known
    high advisory. Check advisories before every promotion.
13. Rendering from a stale checkout wrote a wrong commit into the profile. Use one
    public checkout per host.
14. Container logs vanish on recreate. Archive them first (P61).
15. The Insights build depends on the host's memory; keep the Node heap pinned.
16. Renders without the live inputs changed live names (public mail client name,
    webmail display name). Seed renders with the live inputs.
17. Database and Redis stop-grace settings apply only when those containers are
    recreated, not on an image-only restart.
18. The reboot drill on test caught ordering problems. Repeat it after host or Docker
    changes.
19. Removing the "All apps" item by editing upstream files on the server lasted only
    until the next build. Change upstream behaviour only in this repository.

## Open questions found while building this register

Found on 26 November 2026 and reported to the owner; none of them is changed by P89.

- **HRMS-4:** fixed in P93.
- **OFFICE-1, WEBMAIL-1, BUILD-1, INSIGHTS-1:** fixed in P91 (each check now fails
  loudly on a changed upstream file, image or commit).
- **Upstream watch:** fixed in P91 (`workaround` notes for every app with entries here;
  monitoring images watched).
- **Collabora leftovers:** fixed in P92 (READMEs; the ingress rule now guards
  ONLYOFFICE's own private paths, OFFICE-7).
- **ONLYOFFICE version:** fixed in P91 (10.0.0 build 169 everywhere).
- **Left-over or unexplained code:** BUILD-7 (payment assets manifest), BUILD-8
  (PYTHONPATH), FRAPPE-15/16 (the NetBird names: nothing reads those headers; NetBird
  is not pinned or watched), HRMS-5 (retired launcher script).
- **WhatsApp:** fixed in P92 (correction note in `docs/decisions.md`: the wrapper is
  planned under P04, not built; WhatsApp is not installed).
- **Upstream reports** (now tracked with every check and follow-up in `docs/upstream-posts.md`): filed 26 November 2026: owncloud/ocis#3832 (comment),
  ONLYOFFICE/DocumentServer#3954, coollabsio/coolify#12667, frappe/frappe#48437
  (comment), shridarpatil/frappe_whatsapp#257 (comment on the open signature-check
  fix), goauthentik/authentik#16049 and #14304 (comments), #28187 and #28188 (new
  requests), and a private report to frappe_docker (Origin overwrite).

### PROXY-7 A person's page visit to an application's own address goes to the Desk (P112)

- **What and why:** applications are used inside the Desk only. For Drive, the DMS, Mail and the
  business system's own pages, a router with a higher priority than the application's matches
  `Method(GET) && Header(Sec-Fetch-Dest, document)` on a list of page addresses and answers with a
  redirect to `https://<desk>/place_holder#<application>:<path>` (`redirectRegex`,
  `noop@internal`). Inside the Desk a browser sends `Sec-Fetch-Dest: iframe`, so the frames are not
  touched; programs send no such header.
- **How:** `tools/prepare_ingress.py` (`desk_only`), profile key `apps_only_inside_desk`
  (default on).
- **Relies on:** Traefik v3's `Header` and `PathRegexp` matchers; browsers sending
  `Sec-Fetch-Dest` (all current ones do); each application's page addresses as listed there
  (ownCloud Web 12.5.0, Paperless-ngx 3.4.2, Bulwark Webmail 1.21.2, Frappe 16).
- **Upgrade:** **re-check** after an upgrade of any of the four applications: a new page address
  that is not listed opens on its own (the rule fails open); an address that became an interface
  for programs must be taken off the list. Check a public share link, a sync client and webmail's
  pop-out window.
- **Tests:** `tests/test_desk_top_bar.py` (`OnlyInsideTheDesk`).

- **The Desk's own search, focused with "/" (P31; owner, 2 December 2026; made against Frappe 16.60.2):** the earlier
  custom "Command" field was removed; ERPNext's own search bar is unchanged. `public/slash-search-20261202.js` adds a
  capturing `keydown` handler so **/** focuses the Desk's search input (`#navbar-search`, `.navbar .search-bar input`
  and similar). It does nothing while the person is typing in a field, with a modifier held, with a dialog or menu
  open, or if the event was already handled (a newer Frappe that binds "/" itself). **Upgrade: re-check** that "/"
  focuses the search and does not fire while typing; **silent** if Frappe renames the search input (nothing on "/").
- **The module dropdown and the Desk controls (P170, reworked after the owner's review the same day; owner,
  2 December 2026; made against Frappe 16.60.2):** `public/module-header-20261115.js` draws the "choose module"
  button; instead of `frappe.ui.Dropdown`'s cascading pop-up it opens a plain anchored list of the current app's
  modules (`frappe.boot.module_sidebars` filtered by `app`, opened with `frappe.app.sidebar.open_module`), with no
  app logo and no second level; the framework then shows the chosen module's own screens in the sidebar. The five
  Desk controls (Reload, Search, My Settings, Manage Dock, Edit Sidebar: the framework's user-menu entries
  `reload`/`settings`/`workspace-selector`, its `.navbar-modal-search-mobile` and its `edit-sidebar` header item) are
  reported to the Desk's top bar (`www/place_holder.html`, `postMessage` type `desk-tools`, same origin) and run when
  the top bar asks (`run-control`); on a desktop inside the Desk their sidebar rows are hidden, and at phone width the
  rows stay for the P153 bottom bar. The first version of the same day (a 2-level accordion drawn by
  `public/two-level-menu-20261202.js`) was replaced; the helper is kept for Insights and Builder (P171).
  **Upgrade: re-check** the dropdown lists the modules and a choice opens the module; the five top-bar icons appear
  only in a Frappe app on a desktop and each one works; the phone bottom bar still has its five buttons; as a limited
  role and an administrator. **Silent** if `module_sidebars`, `open_module`, `user_menu_options`, the entry names
  above or `sidebar_header.menu_items` are renamed (the list is empty, or an icon is missing or does nothing).
  Owner, 2 December 2026 (P170): the groups are an **accordion** — opening Manage, Attributes or Administration
  collapses the one open before it (the `h6.uf-group` toggle clears the other `open[*]` and closes the Attributes
  submenu; opening Attributes clears the `h6` groups). Paperless's own caret/sort glyph on the group headings is
  hidden (icon elements inside `h6.uf-group`: `i`, `svg`, `i-bs`, `[class^="bi-"]`), so only our own expand
  chevron (the `::after`) shows; the label is a text node and the chevron a pseudo-element, so both stay.
  **Upgrade: re-check** at full browser width that only our chevron shows (no up/down glyph) and that opening one
  group closes the others, at desktop and phone width. **Silent** if Paperless renames the heading or draws the
  glyph as the heading's own text.
