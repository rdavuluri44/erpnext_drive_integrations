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
- [Telegram Bot API (outside communication)](#telegram-bot-api-outside-communication)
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
- [Thin clients (Debian live-boot, Chromium, cage, CUPS, dnsmasq)](#thin-clients-debian-live-boot-chromium-cage-cups-dnsmasq) (sway since P219: THINCLIENT-10)
- [Windows client (Electron, Tailscale's library, Windows)](#windows-client-electron-tailscales-library-windows)
- [Headscale (private network control server)](#headscale-private-network-control-server)
- [FusionPBX and FreeSWITCH (office phone system)](#fusionpbx-and-freeswitch-office-phone-system)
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
- **Upgrade:** **re-check** on every app bump. **Loud:** `tools/prepare_erp_image.py` stops right after it has fetched the apps and names
  every version the apps do not take; New site installs all the apps with the same list, which also tries what their packages ask for.
- **Checked against** Frappe 16.69.1, ERPNext 16.64.2, Frappe HR 16.62.1, India Compliance 16.14.0, India Payroll 16.3.1 and Insights 3.52.2
  (1 January 2027): Frappe asks for `pypdf` 7.4.2, `filelock` 4.3.3 and `frappe-flow` 0.1.32; every other version stays.
- **Tests:** `tests/test_prepare_erp_image.py::FixedPythonVersions`.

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
- **Islands (1 January 2027, read in Frappe 16.69.1):** a form may hold a field of the type Vue Component, which names an island: a piece of a
  page that its app builds. Frappe knows an island only by its line in `assets.json`, which the build writes, and refuses every checked change to a
  form that names one it does not know (Property Setter, Customize Form). Three fields have one today: two on ERPNext's Project, and Frappe HR's
  profile on Employee, which was a page's island until 16.60.2. The image builds them: `bench init` runs `bench build` with each app's own build, and
  stops when one fails. The check therefore also fails when such a field names an island that is not there, and when the cache still
  holds the list of the image before (`frappe.utils.get_assets_json` reads the cache first, and old containers can fill it again during a migrate).
  Our own setup is not stopped by such a list: it makes its property setters without that check, and `migrate_steps.own_fields` tries again without it.
- **Upgrade:** **re-check:** run it after every upgrade; confirm it still finds the
  manifest (a changed format could make it pass falsely).
- **Tests:** `tests/test_islands.py`.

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

### BUILD-12 The scheduler wakes every minute

- **What and why:** Frappe wakes its scheduler every 240 seconds unless the bench says otherwise, so our jobs for every minute ran every four.
- **How:** the configurator in `deployment/stacks/erp.compose.json` writes `scheduler_tick_interval` 60 into the common site settings. Frappe reads
  it once, when the scheduler starts. Frappe's own jobs of the kind "All" keep their four minutes (`scheduler_interval`, another setting).
- **Made against:** Frappe v16.63.1 (`frappe/utils/scheduler.py`). **Upgrade:** **re-check** the name. **Silent.**
- **Tests:** `tests/test_scheduler_tick.py`.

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
  again with `tools/make_face_test_crowd.py`); the app's `OwnFace.MODEL_ID` and its pinned files change with it (P349).
  An OpenCV upgrade (through an upstream app) re-runs the live engine
  test (`tests/test_custom_hr_face_engine.py`) in the new image. Training data of AuraFace and MiniFASNet is not
  published (P95, legal opinion).
- **Test:** `tests/test_custom_hr_face_engine.py` (pins, fetch refusal, image wiring; live part in the image).
- **Workaround to retire:** the per-size detector, once `setInputSize` works again in OpenCV 5.
## Frappe

Made against: v16.60.2 (`2df0425`). Entries say themselves when they were read again against v16.69.1 (`2ac00f511`); "read" means the two
versions' source was compared, not that it was tried on a site.

### FRAPPE-MCP Frappe's MCP endpoint kept off (P187)

- **What and why:** Frappe's own data patch switches `System Settings` > `Enable MCP` on, which lets a desk user, or a
  token acting for one, drive ERP from an AI tool at `/api/v2/mcp`, general method calls included. We do not use it and
  have no rules or monitoring for it (owner, 5 December 2026).
- **How:** `erpnext_drive_integrations/bootstrap.py` sets `enable_mcp` to 0 after install and after every migrate, so an
  administrator who switches it on by hand loses it at the next release.
- **"Connect AI" in My Settings** (since 16.69.1): Frappe shows this tab to everybody, whether the door is open or not. `bootstrap.boot_session` tells the page (`ai_door`), and
  `public/ai-door.js` takes the tab (`connect-ai`) out of `frappe.ui.SettingsDialog` while the door is shut. **Silent** if Frappe renames the tab: it shows again. **Test:** `tests/test_frappe_mcp_off.py`.
- **Upgrade:** **re-check:** after migrate, signed in as a desk user, a POST to `/api/v2/mcp` with the page's request
  token answers 404. Look for new switches or new entry points for AI tools (16.63.1 adds extra MCP roles, none unless
  set). A Flow agent's "Chat Access" (Flow Users, Website Users, Guests; before 16.69.1 the tick "Public") lets people chat with it;
  "Website Users" is anyone signed in. Our guard refuses a save of the whole record (`custom_hr/owner_hooks.py`).
- **Checked against 16.69.1** (read, 1 January 2027): `frappe/mcp/__init__.py` still answers "not found" while the switch is off; `additional_mcp_roles` only moved in
  the form. The step that switches it on (`patches.txt`) was in 16.63.1 already, so an update does not run it again, and our `configure` runs after all steps.

### FRAPPE-NEW-SITE What Frappe does to our app on a brand-new site (P403)

- **What and why:** at an install Frappe saves every settings page once, before our own `after_install` and before anybody chose a
  language (`frappe.installer.init_singles`); its setup wizard gives the first user every role there is; and a web page may leave only by
  Frappe's own `Redirect` (`frappe/website/serve.py`), every other exception becomes the error page.
- **How:** `portal/site_locale.py` `apply` saves System Settings without its mandatory fields while the language is empty;
  `custom_hr/hr_writes.py` `install` records the time stamp as a settings version itself; `phone_app/test_reports.py` `_leave_out` takes the
  report reader role off the first administrator; `www/signed_out.py` raises `frappe.Redirect(302)`. In `custom_hr/administrators.py`,
  `guard_share` lets through the row by which Frappe shares an account with its own person at every save (`User.share_with_self`), and
  `guard_custom_role` the report rights ERPNext and Frappe HR write for the first company of a country, only word for word as
  they ship them (`COUNTRY_REPORTS`; read in their `regional/*/setup.py`). `keep_level` gives the fields Frappe HR adds to Employee their
  level at once, and makes ERPNext's two bank fields for Italy (`ITALY`) without "fetch from".
  `CustomizeGuard` is mixed into Customize Form, because `update_in_custom_field` writes with `db_update` past every hook; virtual fields on
  record types with hidden fields are refused (`Document.get_valid_dict` computes them with the whole record). `personal_data._show_nowhere`
  takes the hidden fields out of the search index (`frappe.utils.global_search` asks no level; ERPNext ships `Employee.personal_email` in it).
  `personal_doors.py`: classes mixed into Document Naming Settings, Notification, Webhook, Audit Trail and RQ Job; `dashboard_chart.get`
  replaced by ours, which asks first and then calls theirs; checks on Document Naming Rule, Workflow and Personal Data
  Download Request. Read again: every whitelisted function or form of a new version that calls `get_doc`, `get_last_doc` or `get_query`
  without a right (`get_query` ignores all rights unless told otherwise).
- **Upgrade:** **re-check:** "New site" (`.github/workflows/new-site.yml`) runs by itself when a pin changes and must pass.
- **Made against:** Frappe 16.63.1, ERPNext 16.62.0, Frappe HR 16.60.2.
- **Checked against Frappe 16.69.1 (read, 1 January 2027):** three of our workarounds are retired, because Frappe does it itself now. (1) "Next record" asks for
  the right to the record and to the sort field (16.68.0). (2) The versions beside a form are cut by the levels of the fields (16.69.0). (3) With an
  empty cache `get_installed_apps` no longer connects as Administrator (16.69.0), so a sign-in is not taken for the built-in account. "New site" asks the first
  two on a real site (`tools/new_site/records.py`); the third shows there as a refused sign-in. New functions read: a spreadsheet's preview, tags,
  icons and groups by assignee; each asks for a right to the record or shows none.
- **Islands on the trial's bench:** it builds no pages, so `tools/new_site/islands.py` writes the lines of `assets.json` from the files the apps' builds read
  (BUILD-6). **Loud** when an app writes its build file in another way. That the islands really build is seen only in a real image.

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
- **P284 (16 December 2026):** after Frappe's own `login_oauth_user`, the callback writes the sign-in username
  (`preferred_username`) into the person's `User Social Login` row (provider `authentik`, same `userid`); relies on
  Frappe keeping that row with `userid` = the subject and leaving `username` empty for this provider. The callback is a
  GET, which Frappe does not commit (`frappe.app.sync_database`), so the write is committed at once. **Re-check** on
  an upgrade: a phone sign-in on test, then `bootstrap`'s `signin_user`. Since 28 December 2026 `custom_hr/signin_service.account` compares that
  row's `userid` with `uid` of authentik's list of users (the subject of `sub_mode` `hashed_user_id`): **re-check** both at an authentik upgrade.
- **Tests:** `tests/test_logout_and_signin.py`, `tests/test_signin_settings.py`, `tests/test_app_signin_return.py`
  (fake Frappe, not real Frappe).
- **Checked against 16.69.1 (read, 1 January 2027):** `login_oauth_user` now signs in the account that has the mail address, and ends quietly when
  there is none; its arguments and the OAuth state are the same. `oauth2_logins.py` did not change. **Re-check** as above.

### FRAPPE-2 Request rewriting: portal redirects, logout, injected session script

- **What:** `before_request` sends `/desk`, `/login?logged_out`, `/signed-out` and
  deep Desk and Insights page loads into the portal, and logs out revoked
  sessions; `after_request` injects `session.js` into every HTML page (replacing
  `</head>`) and sets `Clear-Site-Data` and `Cache-Control: no-store`.
- **How:** `erpnext_drive_integrations/portal/sso.py`, `portal/hooks.py`.
- **Upgrade:** **re-check:** **silent** if Desk, login or logout routes change.
- **P284 (16 December 2026):** a signed-out GET `/login` whose `redirect-to` is Frappe's OAuth authorize for the phone
  app's client goes straight on to the sign-in service. Relies on Frappe's `frappe.integrations.oauth2.authorize`
  sending a signed-out caller to `/login?redirect-to=<the request's full address>`. **Re-check** on an upgrade: a
  signed-out phone sign-in on test comes back to the app; **silent** (the app waits on the sign-in page) if Frappe
  changes that redirect or the authorize path.
- **Tests:** `tests/test_portal_deep_link.py`, `tests/test_logout_and_signin.py`, `tests/test_app_signin_return.py`.
- **Checked against 16.69.1 (read, 1 January 2027):** `app.py` and the authorize redirect did not change. New: an account switched off while it was
  signed in is refused at its next request.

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
- **Checked against 16.69.1 (read, 1 January 2027):** `cmd` is still dispatched: the guard stays.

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
- **Checked against 16.69.1 (read, 1 January 2027):** every name the script uses is there. The release adds `opts.silent` to `frappe.call`; we do not
  use it.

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
- **"Open in a new tab" in the Desk (P369, owner, 28 December 2026; made against Frappe 16.63.1):** the Desk page
  (`www/place_holder.html`, block "P369 step 3") reads Frappe's own elements on a right-click: `.body-sidebar a.item-anchor`
  with `.sidebar-item-label`, `.desktop-container a` with `.desktop-icon .icon-title`, and our own module list, whose entries
  take their address from `Sidebar.module_landing_route`. Whether a tab holds unsaved work is asked with a `beforeunload` event
  that nobody else sees: Frappe's form prevents it while it is dirty (`form.js`, `beforeUnloadListener`), next to `session.js`.
  **Upgrade: re-check** a right-click on a left-pane link, a module and a start-page icon, and the × of a tab with a changed
  form; **silent** if a name changes (the browser's own menu shows, or a tab closes without the question). Tests:
  `tests/test_desk_page_tabs.py` (stand-in page).
- **The Desk's search** (29 November 2026) **was withdrawn on 30 November 2026** (owner: each application's own
  search, with its own filters, is better): the business system's own search screen and Ctrl+K work as Frappe made
  them; nothing of ours is involved.
- **Search row above My Settings (P138, owner, 1 December 2026; made against Frappe 16.60.2):** inside the Desk
  Frappe's own Search row (`.body-sidebar .navbar-modal-search-mobile`, in `.standard-items-band`) stays hidden, so
  the module header draws a Search row of ours (`.uf-search-row`) first in its rows; it clicks Frappe's hidden row,
  which opens Frappe's own search. It is hidden where that row is missing or already shown (an application opened
  on its own). **Upgrade: re-check** the row and a search in each Desk application; **silent** if Frappe renames
  the class (the row would be hidden).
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
- **Checked against 16.69.1 (read, 1 January 2027):** every name and class the script and styles use is there, `sidebar.js` did not change. The key
  `/` is now read from the typed character, so the search shortcut also works on other keyboards. A folded sidebar hides its cards.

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
- **Checked against 16.69.1 (read, 1 January 2027):** `boot.py` and the dock did not change; `bootinfo` has one more key, `flow_turned_off`.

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
- **Checked against 16.69.1 (read, 1 January 2027):** `get_app_data` did not change.

### FRAPPE-8 Items added to upstream sidebars at migrate

- **What:** "Field Attendance" in HRMS "Shift and Attendance", "Construction
  Schedule" in ERPNext "Projects", "Vendor Onboarding" and "KYC Amendment" in
  ERPNext "Buying", and an edit to the "HR Setup" custom sidebar, through the
  internal `add_site_sidebar_item`.
- **How:** `after_migrate` in `custom_hr/setup.py`, `onboarding/setup.py`.
- **Upgrade:** **re-check** the items appear. **Loud** (migrate fails) if the function
  moves; **silent** if upstream renames a sidebar.
- **Tests:** none.
- **Checked against 16.69.1 (read, 1 January 2027):** `add_site_sidebar_item` did not change. An added item that leads nowhere is now judged by the
  right to its kind; ours all lead somewhere.

### FRAPPE-9 Website Settings written on every migrate

- **What:** `home_page=place_holder`, `disable_signup=1`, favicon and app logo, with
  versioned addresses. Any change made in the settings screen is reverted at the
  next migrate (by design).
- **How:** `erpnext_drive_integrations/bootstrap.py`, `portal/combined.py`.
- **Upgrade:** **re-check:** **silent** if field names change.
- **Tests:** `tests/test_brand_assets.py`.
- **Checked against 16.69.1 (read, 1 January 2027):** Website Settings did not change.

### FRAPPE-10 Sign-in key, site settings and OAuth clients written by the configure step

- **What:** creates the authentik Social Login Key, writes scheduler, mail-mute and
  host-name site settings, and on test copies rewrites OAuth Client redirect
  addresses or creates public clients.
- **How:** `erpnext_drive_integrations/operations/bootstrap.py` (run by bench, not on
  migrate).
- **Upgrade:** **re-check** field names.
- **Tests:** `tests/test_test_oauth_clients.py`.
- **Checked against 16.69.1 (read, 1 January 2027):** Social Login Key and OAuth Client did not change.

### FRAPPE-11 Native-app OAuth codes and tokens bound to the browser session

- **What:** `after_insert` on `OAuth Authorization Code` and `OAuth Bearer Token`
  reads their fields and `frappe.form_dict` during the token request; an
  `auth_hooks` validator and a minutely cleanup revoke tokens. Used by our phone
  apps (Raven's phone app, the first client, went with Raven in P108).
- **How:** `erpnext_drive_integrations/portal/mobile.py`, `portal/hooks.py`.
- **Upgrade:** **re-check** a native-app sign-in on test. Loud (sign-in refused) or
  **silent** (binding skipped) if Frappe's OAuth provider changes how it saves these.
- **Tests:** `tests/portal/test_mobile.py` (fake Frappe).
- **Checked against 16.69.1 (read, 1 January 2027):** the two record types did not change. A `code_verifier` for a code that was asked for without a
  `code_challenge` is now refused; our app always sends both. **Re-check** a native sign-in.

### FRAPPE-12 Approval push uses workflow internals

- **What:** imports `get_workflow_name`, `get_doc_workflow_state`,
  `get_next_possible_transitions` and `get_users_next_action_data` from Frappe's
  workflow action module; `after_insert` on `Notification Log` and `Workflow Action`.
- **How:** `erpnext_drive_integrations/portal/push.py`.
- **Upgrade:** **re-check** an approval push on test. Fails only in the background job,
  so users **silently** get no pushes.
- **Tests:** none.
- **Checked against 16.69.1 (read, 1 January 2027):** `get_next_possible_transitions` answers one more field (`send_email_to_creator`); the four
  functions keep their arguments.

### FRAPPE-13 Push through the Frappe push relay

- **What:** posts to the relay's `notification_relay.api.*` as project `hrms`, using
  `Push Notification Settings`; the browser loads Firebase SDK 10.8.0.
- **How:** `erpnext_drive_integrations/portal/push.py`, `public/push-client.js`.
- **Upgrade:** **re-check** when Frappe or HRMS change their push setup. **Silent.**
- **Checked against 16.69.1 (read, 1 January 2027):** the push relay's code did not change.

### FRAPPE-14 Proxy routes that name Frappe endpoints

- **What:** routes that bypass or forward-authenticate
  `/api/method/frappe.integrations.oauth2.get_token`,
  `/api/method/frappe.push_notification.auth_webhook`, Bearer `/api/`,
  `/private/files/` and `/socket.io`; and (P134) `GET /.well-known/assetlinks.json` on the ERP host, passed without
  the sign-in gate and rewritten (`replacePath`) to `portal.native_app.assetlinks`, because Frappe 16 answers every
  GET `/.well-known/*` itself in `frappe/app.py` (`handle_wellknown`, NotFound for unknown paths) and has no hook
  for another one.
  P182: `GET /file-link` and `POST` `erpnext_drive_integrations.file_links.public.look`, `.send_code` and
  `.download` on the ERP host pass without the sign-in gate (our own link page; each call checks the link's
  secret itself); `tests/test_file_links.py::Wiring` checks exactly these four and no broader path.
  P198: `POST` `erpnext_drive_integrations.fault_logs.api.report`, a PC's fault report, 80 KB at most; the call checks the PC's
  signature or ticket itself; `tests/test_fault_logs.py::Wiring`.
- **How:** `deployment/config/proxy/cloud-native-clients.yaml` (was `cloud-raven-native.yaml` until P108),
  `cloud-push-registration.yaml`.
- **Upgrade:** **re-check:** **silent** if an endpoint is renamed (it falls behind the
  sign-in gate, which breaks mobile sign-in and push registration).
- **Tests:** `tests/test_rebuild_templates.py::test_test_ingress_has_production_native_app_routes`
  (structure only); `tests/portal/test_native_app.py::Gateway` (exactly that path and method, no broader
  `/.well-known/` route on the ERP host, the Bearer route method-free behind `check_access`). **Re-check** on a
  Frappe upgrade that `/.well-known/` is still answered by Frappe itself (if Frappe starts serving the file or
  offers a hook, drop the rewrite).
- **Checked against 16.69.1 (read, 1 January 2027):** the endpoints have the same names. Frappe now serves files an app ships in `www/.well-known/`.
  Ours is made from the deployment's settings and holds the signing key's fingerprint, so it cannot be a shipped file: the rewrite stays.
  `X-Forwarded-For` is now read from the right and only from a private address; our nginx sends exactly one address, so the result is the same, as
  long as nginx reaches the backend from a private address.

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
- **Checked against 16.69.1 (read, 1 January 2027):** `authenticate.js` and `frappe_request` did not change; only Frappe's own chat handlers did.

### FRAPPE-16 Backend start wrapper

- **What:** writes `netbird_auth_trusted_proxies` into the site config, sets
  `FORWARDED_ALLOW_IPS`, then starts upstream's `/usr/local/bin/start.sh`.
- **How:** `deployment/erp/backend_start.py`.
- **Upgrade:** **re-check** on frappe_docker bumps. **Loud** (no start) if `start.sh` moves.
- **Checked against 16.69.1 (read, 1 January 2027):** not part of Frappe's source; it goes by the frappe_docker pin, which this upgrade does not
  change.

### FRAPPE-17 Frappe's bundled Gantt library loaded by path

- **What:** the construction schedule page loads
  `assets/frappe/node_modules/frappe-gantt/dist/...` and uses its API.
- **How:** `erpnext_drive_integrations/onboarding/page/construction_schedule/construction_schedule.js`.
- **Upgrade:** **re-check** the page draws. **Silent** (blank page) if Frappe moves or
  upgrades the library.
- **Checked against 16.69.1 (read, 1 January 2027):** frappe-gantt has the same version.

### FRAPPE-18 Our own permission rows on Project and Task

- **What:** adds Custom DocPerm rows for Project Coordinator and Projects Manager.
  Once such rows exist, Frappe ignores the standard permissions for that
  doctype, so **upstream permission changes to Project and Task stop applying.**
- **How:** `erpnext_drive_integrations/onboarding/setup.py`.
- **Upgrade:** **re-check:** compare upstream's standard permissions for Task and
  Project on each ERPNext upgrade and carry over what is new.
- **Checked against ERPNext 16.64.2** (read, 1 January 2027): the standard rights of Project and Task are the same; nothing to carry over.
- **Tests:** none.
- **Checked against 16.69.1 (read, 1 January 2027):** the permissions of Project and Task are ERPNext's: see the ERPNext part. Frappe's way of
  reading Custom DocPerm did not change.

### FRAPPE-19 Test-copy quarantine relies on Frappe's tables

- **What:** relies on Frappe 16.60 storing only a hash of the session id; deletes
  from `tabSessions` and `__Auth`; switches off `Email Account`, `Webhook`,
  `Notification`, `Auto Email Report` and `Scheduled Job Type` by field name.
- **How:** `erpnext_drive_integrations/operations/quarantine.py` (test copies only).
- **Upgrade:** **re-check:** **silent** if an upgrade adds a new kind of outgoing
  message or job that is not switched off. **To verify:** whether payment payouts
  and Insights alerts are covered.
- **Tests:** `tests/test_logout_and_signin.py`.
- **Checked against 16.69.1 (read, 1 January 2027):** the session id is still stored as a hash. A new hourly job sends trial feedback to Frappe, only
  from a site hosted by Frappe; it is a Scheduled Job Type, so it is stopped here like the others.

### FRAPPE-20 Minimum Frappe version

- **What:** Frappe must stay at 16.60.1 or newer (GHSA-vwqr-4mjv-ffrm, exploited
  mail-sender flaw).
- **Upgrade:** none while versions move forward; a test fails on a downgrade
  (`tests/test_logout_and_signin.py`).
- **Checked against 16.69.1 (read, 1 January 2027):** the pin is above the minimum. No published advisory names a version above 16.63.1 as the fix.

### FRAPPE-21 Mail health check uses an Email Account internal

- **What:** `Email Account.get_smtp_server().session.noop()`, plus queries on `Error
  Log` and `Email Queue`. Since P261 (15 December 2026) also Frappe's "suspend sending" switch (the default
  `suspend_email_queue`, `1` while suspended, as Email Queue's `toggle_sending` writes it), the site config's
  `mute_emails`, and `Email Queue` rows with `status = 'Not Sent'`, `creation` and `send_after`. The same sender
  check is the after-release check `tools/check_erp_mail.py` (`operations/release_checks.outgoing_mail`).
- **How:** `erpnext_drive_integrations/onboarding/monitor.py`.
- **Upgrade:** **re-check:** a change turns into a false "mail server does not answer"
  alert, or a renamed switch, status or field silently hides suspended or stuck mail (check that
  `frappe.email.queue` still reads `suspend_email_queue` and that queued mail still starts as "Not Sent").
- **Tests:** `tests/onboarding/test_monitor.py`, `tests/test_check_erp_mail.py`.
- **Checked against 16.69.1 (read, 1 January 2027):** `suspend_email_queue`, "Not Sent" and `get_smtp_server` did not change.

### FRAPPE-22 One-time module rename patches

- **What:** set `Module Def.custom=1` briefly so Frappe allows the rename; rewrite
  the `installed_apps` global. Only our own modules.
- **How:** `custom_hr/patches/rename_module.py`, `migration.py`, `patches.txt`.
- **Upgrade:** none once applied everywhere. Lesson: after Frappe 16.60.2, module
  sync ran before `pre_model_sync` patches (see Lessons).
- **Tests:** `tests/test_custom_hr.py`.
- **Checked against 16.69.1 (read, 1 January 2027):** `migrate.py` and the module sync did not change.

### FRAPPE-23 Our checks on User, File and Contact

- **What:** `User.validate` / `on_trash`, `File.validate` / `on_trash` (evidence
  protection), `Contact.validate` (changing mail or mobile clears verification;
  relies on the Contact controller syncing primary values before our hook).
- **How:** `portal/hooks.py`, `custom_hr/hooks.py`, `onboarding/hooks.py`.
- **Upgrade:** **re-check.**
- **Tests:** `tests/test_hook_composition.py`.
- **Checked against 16.69.1 (read, 1 January 2027):** our hooks still run before the secret is stored and after the primary values are set. New in
  Frappe: API secrets of users are kept as a one-way hash, "Restrict IP" takes networks (CIDR), a contact is linked to an account only by somebody
  who may write accounts.

### FRAPPE-24 Test-data scrambler names upstream doctypes

- **What:** lists of Frappe, ERPNext, HRMS and India Payroll doctypes and
  fields to wipe or rename on test copies. The Raven names stay in the lists (harmless
  when the tables are absent) until no production snapshot holds Raven tables (P108).
- **How:** `tools/cripple_snapshot.py`.
- **Upgrade:** **re-check** the schema changes of every upgrade. **Silent:** new personal
  data fields would not be scrubbed on test.
- **Tests:** `tests/test_cripple_snapshot.py`.
- **Checked against 16.69.1 (read, 1 January 2027):** one new record type, `Tag App` (names of apps). No new field on User or Contact. The lists stay
  as they are.

### FRAPPE-25 Native settings set by hand

- **What:** the no-reply Email Account, the Social Login Key, `session_expiry` 170 h,
  `deny_multiple_sessions=0` (`docs/mail-smtp.md`, `docs/deployment.md`,
  `docs/idle-navigation.md`). Production also has more custom fields than a fresh
  install and legacy File-field property setters that were never reconciled
  (`docs/rebuild-verification.md`). Live values are in the private companion.
- **Upgrade:** **re-check** these settings survive the migrate.
- **Checked against 16.69.1 (read, 1 January 2027):** no patch touches these settings. "Restrict IP" of users is rewritten by one (`10.0.0` becomes
  `10.0.0.0/24`).

### FRAPPE-26 Never uninstall our app with bench

- **What:** `bench uninstall-app` drops the doctypes the app owns (`docs/deployment.md`).
- **Upgrade:** none; a standing rule.
- **Checked against 16.69.1** (read, 1 January 2027): no code, nothing to check.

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
- **Checked against 16.69.1** (read, 1 January 2027): `frappe/rate_limiter.py` is the same.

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
  dead phone address (status `NOT_FOUND`); only that removes a phone, and since P158 its record is deleted for good
  (`mobile_push/sender.py`), not only switched off.
- **Checked against 16.69.1** (read, 1 January 2027): the rate limiter and the permanent deletion are the same.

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
- **Checked against 16.69.1** (read, 1 January 2027): `encrypt` and `decrypt` are the same. A form's history follows the field levels (`desk/form/load.py`,
  `get_versions`).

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
- **Checked against 16.69.1** (read, 1 January 2027): the field names and `get_csrf_token` are the same. Notification Log finds people by account name or mail address.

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
- **Checked against 16.69.1** (read, 1 January 2027): `file_manager.py` and `utils/response.py` are the same. A new preview of Excel files
  (`frappe.core.api.file.get_spreadsheet_preview`) asks for read permission on the File.

### FRAPPE-32 The native app's OAuth client made at every migrate; Frappe's token lifetimes (P134)

- **What:** `portal/native_app.py` makes or puts back one `OAuth Client` from the site config `cloud_native_app`:
  named by its `client_id`, `token_endpoint_auth_method` "None" (public; Frappe's `OAuthClient.validate` still
  writes a random client secret, which is never used), grant "Authorization Code", response "Code", scopes
  `all openid`, `software_id` `erpnext_drive_integrations.native_app` (how we find the clients we made),
  `skip_authorization` 1, one redirect URI `https://<host_name><link_path>` (`/signed-in` since 1 December 2026: a
  plain page outside `/app`, because Frappe 16 redirects `/app/*` to `/desk/*` with the query, so a return link
  opened in a browser would carry the code into the Desk); or, when native sign-in is off or P38
  blocks the app, P38's blocked state (`urn:blocked:` redirect URIs, `skip_authorization` 0). We rely on Frappe
  16.60.2's provider: `authorize` skips the consent page when `skip_authorization` is ticked;
  `validate_redirect_uri` compares the exact URI; `validate_code` checks the verifier **only when a challenge was
  saved** with the code (read at 2df0425, 1 December 2026: `frappe/oauth.py` saves a challenge only when one is
  sent, accepts `plain`, and does not override oauthlib's `is_pkce_required`, so Frappe alone does not require
  PKCE for a public client). **We enforce S256 ourselves:** `portal/mobile.py` `code_created`, an `after_insert`
  hook on OAuth Authorization Code, refuses (and so rolls back) a code for any of our app clients (`mobile.clients()`,
  which includes the native client) without a challenge or with a method other than S256; `validate_client_id` needs one
  of the client's `allowed_roles` (Frappe adds "Desk User" when empty); `validate_bearer_token` checks expiry,
  revocation and that the user is enabled. Lifetimes are not configurable: `get_oauth_server()` makes oauthlib's
  `WebApplicationServer(validator)` without `token_expires_in`, so an access token lasts 3600 s, and a refresh
  token lives until revoked (`validate_refresh_token` checks only its status). Our binding (FRAPPE-11) ends it
  earlier, at the latest at the owner's maximum age (Native Sign-in Settings): a `before_request` hook on
  `/api/method/frappe.integrations.oauth2.get_token` reads `grant_type` and `refresh_token` from
  `frappe.form_dict`, and revokes an over-age pair by setting `OAuth Bearer Token.status` to Revoked (filtered by
  `refresh_token`) before oauthlib runs.
- **How:** `erpnext_drive_integrations/portal/native_app.py` (`ensure_client`, run by `portal/hooks.py`
  `after_migrate` and by `operations/bootstrap.py`), `portal/mobile.py` (`clients`).
- **Upgrade:** **re-check** the OAuth Client fields (`token_endpoint_auth_method` options, `skip_authorization`,
  `redirect_uris`), the consent skip in `authorize`, PKCE in `validate_code` and `save_authorization_code` (if Frappe
  starts requiring S256 itself, our hook stays as a second check), the `/app` to `/desk` redirect (if it stops
  carrying the query, `/signed-in` still stays), and whether a token lifetime setting
  appeared (then make the session length an admin setting). Loud if a field is renamed (the migrate fails);
  **silent** if the consent page comes back or a lifetime changes: test a sign-in on the test site.
- **Tests:** `tests/portal/test_native_app.py` (the values, the idempotent make, the return path outside `/app`),
  `tests/portal/test_mobile.py` (S256 required: `plain` and no challenge refused); Frappe's provider itself only on
  the test site: an authorize request for the native client without `code_challenge`, and one with `plain`, must
  both fail.
- **Checked against 16.69.1** (read, 1 January 2027): redirect addresses are now split at any white space (ours are joined by a space), and a code verifier without a
  stored challenge is refused; ours always sends one.

### FRAPPE-33 On-phone face attendance relies on Frappe's rate limiter, private files and Singles (P135)

- **What:** (1) the face calls' hourly limits are admin settings: `rate_limit(limit=<callable>, ...)`, whose
  callable limit Frappe reads at every call, wrapped so a `RateLimitExceededError` also carries our code
  `limit_reached` (extends FRAPPE-30; `face_sync` is limited the same way). (2) The add-on files are answered with
  `frappe.utils.response.send_private_file('face-addon/<name>')`, a werkzeug Response that Frappe's handler passes
  through: nginx's X-Accel-Redirect (`/protected/`) when the proxy sends `X-Use-X-Accel-Redirect`, else werkzeug
  streams the file with range requests. (3) Field Face Settings are read raw with `frappe.db.get_singles_dict(...,
  cast=False)` so an empty field means "the default", and filled on migrate with `frappe.db.set_single_value`.
  (4) Field Face Change is named `autoincrement`; the version is `MAX(name)`. Made against Frappe 16.60.2 on 30
  November 2026.
- **How:** our code only; nothing of Frappe's is patched.
- **Files:** `erpnext_drive_integrations/custom_hr/face_settings.py`, `face_phone.py`, `api.py`, `face_api.py`.
- **Upgrade:** **re-check** that `rate_limit` still accepts a callable `limit`, that a whitelisted method may answer
  a Response, that `send_private_file` keeps its path rule (`<private_path>/<path>`) and its X-Accel header, and that
  `get_singles_dict(cast=False)` still answers the stored text. **Loud** if a name moves (an import fails); **silent**
  if a whitelisted Response is wrapped as JSON (the app would get a broken file: it checks the SHA-256, so it refuses
  it). Test on the test site: the manifest and one file download with its checksum; the 121st sync within an hour
  refused with `limit_reached`; after the migrate the settings screen shows the values in force.
- **Tests:** `tests/test_custom_hr_face.py`, `tests/test_custom_hr_face_offline.py` (offline; Frappe's side only on the
  test site).
- **Checked against 16.69.1** (read, 1 January 2027): the limiter, private files and Singles are the same.

### FRAPPE-34 Server points for the phone app rely on Frappe's index hook, defaults and request headers (P158)

- **What:** (1) Field Attendance Entry's controller defines `on_doctype_update`, which Frappe runs after it syncs the
  DocType at migrate; it calls `frappe.db.add_index(doctype, fields, name)`, which makes an index only when that
  name is missing. (2) The restore marker is a site default (`frappe.db.get_default` / `set_default`, key
  `custom_hr_data_epoch`), raised with `bench execute`, which commits after the function. (3) The app's
  `X-App-Version` is read with `frappe.get_request_header`, which answers the default outside a request. (4) The
  site's time zone comes from `frappe.utils.get_system_timezone`. (5) Google's FCM (not an app we change): a data
  message at `android.priority` `NORMAL` may wait while the phone sleeps, and Android lowers an app that sends
  `HIGH` messages that show nothing; we send `remove` at `NORMAL` without a `collapse_key`. Made against Frappe
  16.60.2 on 1 December 2026.
- **How:** our code only; nothing of Frappe's is patched.
- **Files:** `erpnext_drive_integrations/custom_hr/doctype/field_attendance_entry/field_attendance_entry.py`,
  `custom_hr/handshake.py`, `custom_hr/request_log.py`, `custom_hr/service.py`, `mobile_push/rules.py`,
  `tools/restore_test_data.py`.
- **Upgrade:** **re-check** that `on_doctype_update` is still called at migrate and `add_index` still skips an
  existing name, that `get_default` / `set_default` and `get_request_header` keep their names, and that
  `get_system_timezone` still exists. **Loud** if a name moves (the call fails at bootstrap or migrate; the time
  zone falls back to null); **silent** if `on_doctype_update` stops being called (no indexes: slower screens). Test on
  the test site: after the migrate, the Field Attendance Entry table's index list (`SHOW INDEX`) names the three;
  `bootstrap` answers `time_zone`, `server_now_utc` and `data_epoch`; a refresh raises `data_epoch`.
- **Tests:** `tests/test_native_bootstrap.py`, `tests/test_request_ids.py`, `tests/test_mobile_push.py` (offline;
  Frappe's and Google's side only on the test site).
- **Checked against 16.69.1** (read, 1 January 2027): `on_doctype_update`, `add_index` and the two defaults we use are the same.

### FRAPPE-35 The app's approvals stand in front of Frappe's workflow action; nobody moves their own document's state; a person submits or cancels a document under a workflow through it (P118)

- **What:** (1) The phone app decides other approvals (the business apps' documents under a workflow) through
  `notifications.api.approval_decide`, which calls Frappe's own `frappe.model.workflow.apply_workflow(doc, action)`
  after its own checks. It relies on `get_workflow_name` (the document type's active workflow), the cached Workflow
  document (`workflow_state_field`, `states` with `doc_status` and `allow_edit`, `transitions` with `allowed`),
  `get_transitions(doc)` (the actions the signed-in person may take, by role and condition), `apply_workflow` raising
  `ValidationError` for a refused action and `TimestampMismatchError` when the document changed, the `Workflow`
  comment it writes on each transition (its author is who acted), `frappe.get_doc(..., for_update=True)` locking the
  row (under MariaDB 11.8's `innodb_snapshot_isolation` the database may refuse the wait: `QueryDeadlockError`, or
  `QueryTimeoutError`, both answered `busy`), a `queue_in_background` type's submission or cancellation being queued,
  `Document.has_permlevel_access_to`, `precision`, `meta.get_title_field`, and DocType `module` with Module Def
  `app_name` (only `erpnext`, `hrms`, `india_compliance`, `india_payroll`, `payment_integration_utils` and
  `razorpayx_integration` document types are decided here). (2) **Two custom fields on Workflow Transition**, made at
  every migrate (`notifications/setup.py`): `sends_for_approval` ("Sends for approval") and `withdraws_request`
  ("Withdraws the request"), both off by default. Only the migrate that first makes them ticks "Sends for approval"
  on the transitions out of a Draft-like first state (status 0) allowed to that state's `allow_edit` role, into
  another status-0 state that waits for another role's decision. A `validate` hook on Workflow refuses "Sends for
  approval" except on a step out of the first state into a status-0 state that waits for another role's decision
  (it has a way out, not itself marked, allowed to a different role), and "Withdraws the request" on a step into a status-1 state; a Property Setter turns
  on `track_changes` for Workflow at every migrate. (3) **A `doc_events["*"]` guard** (`approvals.guard_own_approval`)
  on `validate`, `before_submit`, `before_update_after_submit` and `before_cancel`, comparing with
  `get_doc_before_save`: the people a document belongs to (who made it or an earlier amended version; the employee it
  is for or pays) may move its workflow state only through a marked transition, into a cancelled state or back into
  the first state, so Frappe's own Desk buttons, `bulk_workflow_approval` and a direct save of the state field (the
  form, `frappe.client.set_value`, `PUT /api/resource`) follow the owner's rule; Frappe's own `validate_workflow` has
  no such check, and the transition's "allow self approval" is overruled. A save that does not move the state is not
  touched. (4) **The request's entry points** (`notifications/entry_points.py`): `override_whitelisted_methods` for
  `frappe.client.insert`, `insert_many`, `save`, `submit`, `cancel`, `set_value`, `bulk_update`,
  `frappe.desk.form.save.savedocs` and `cancel`, `frappe.desk.doctype.bulk_update.bulk_update.submit_cancel_or_update_docs`,
  `run_doc_method` (also as `runserverobj` and `frappe.handler.run_doc_method`, `allow_guest` as Frappe's own) and
  `frappe.desk.form.linked_with.cancel_all_linked_docs` (with its root); each takes Frappe's own arguments, checks,
  then calls Frappe's own function. `savedocs` uses Frappe's map (`Save` 0, `Submit` 1, `Update` 1, `Cancel` 2). An
  `auth_hooks` entry, which Frappe runs in `validate_auth` after the token, API-key and cookie sign-in, reads
  `frappe.request` for `/api/resource` and `/api/v1/resource` (the body through `frappe.api.v1.get_request_form_data`,
  and `run_method`), `/api/v2/document` (the JSON body; `/method/submit` and `/method/cancel`; a name holding "/"),
  `/api/v2/method/run_doc_method` (a fixed v2 route that no override reaches) and `/api/v2/mcp` (JSON-RPC
  `tools/call` of `call_document_method`, `create_document`, `update_document`; their argument names `doctype`,
  `name`, `method`, `data` are read as we expect them, to check against Frappe's MCP code). A caller who is not
  signed in is answered `not_allowed`. The rule: on a document type with an active workflow, a submission
  (0 to 1, also an insert with `docstatus` 1) is refused when the workflow has a submitted state, a cancellation
  (1 to 2) only when it has a transition into a cancelled state (as Frappe's own `can_cancel_document`). Refused
  with `not_through_workflow`, for everyone but the Administrator. (5) **The Bank Reconciliation Tool, other make-and-submit calls, and Data Import** (owner, 1 December 2026):
  overrides (`entry_points.WRAPPED`) of ERPNext's `bank_reconciliation_tool.create_journal_entry_bts`,
  `create_payment_entry_bts`, `create_internal_transfer`, `create_bulk_internal_transfer`,
  `create_bank_entry_and_reconcile`, `create_bulk_bank_entry_and_reconcile`, `create_payment_entry_and_reconcile`,
  `create_bulk_payment_entry_and_reconcile`, `payment_request.make_payment_request`,
  `sales_order.make_raw_material_request`, `stock_entry_utils.make_stock_entry`,
  `purchase_order.make_subcontracting_order`, `asset.transfer_asset`, `project_budgets.create_project_budget` and
  `proforma_invoice.make_proforma_invoice` and `batch.split_batch` call ERPNext's own function through
  `frappe.call` (so every argument Frappe would pass reaches it, `company_bank_account` included; positional
  arguments, as `frappe.model.mapper.make_mapped_doc` and `map_docs` send them, are bound to ERPNext's parameter names
  with `inspect.signature(...).bind_partial`), the bulk bank ones once per bank transaction, and keep ERPNext's own
  HTTP methods (`@frappe.whitelist()` where ERPNext's is, so GET still works). `make_subcontracting_order` catches
  every error around its own `submit()` and writes "Submit Action Failed" on the order, so for a gated Subcontracting
  Order it is called with `submit` off and `save` on instead of being held. `split_batch` answers the new batch,
  read from the held Repack entry's target row (`batch_no`, or its Serial and Batch Bundle's entry). Document
  methods through `run_doc_method` that submit what they make (`SUBMIT_SWITCHES`: Production Plan
  `make_material_request`, which reads `submit_material_request` from the document sent and keeps it after
  `load_from_db`; Job Card `make_stock_entry_for_semi_fg_item(auto_submit)`) run with that switch off for a gated
  Material Request or Stock Entry; a Production Plan called by name is sent whole (`as_dict`, with its `modified`, so
  Frappe's `check_if_latest` still holds). On the routes that call Frappe's own document-method runners, which no
  override reaches (and a body rewritten in an auth hook may not be what they read), these two methods are refused
  (`not_through_workflow`, pointing to the Desk button) when the switch is on and the type they make is gated: v2's
  fixed `/api/v2/method/run_doc_method` (`document.submit_material_request`, `kwargs.auto_submit`), v2's
  `/api/v2/document/<doctype>/<name>/method/<method>` and v1's `/api/resource/<doctype>/<name>` with `run_method`
  (`execute_doc_method` passes `frappe.form_dict` as the method's arguments; a Production Plan's switch is read as
  stored), and the MCP tool `call_document_method` (`doctype`, `name`, `method`, `args`). A
  `before_submit` hook (`entry_points.hold_submit`), during the call only, raises before anything of the submission
  is written for the outermost document of a type with an active workflow and a submitted state; it relies on
  `frappe.flags.currently_saving` (Frappe adds a document in `set_user_and_timestamp`, before `before_submit`, and
  removes it after the save) to tell a nested submission (left alone) from the outermost one, and puts that list
  back after the call. A document that would be inserted already submitted is refused. The answers keep each
  caller's shape (the bank transaction; `{transaction, payment_entry|journal_entry}`; the document; its name) with
  `waits_for_approval`, and `frappe.msgprint` shows a link to the draft (`get_link_to_form`). This relies on each
  function inserting, then submitting, then matching, as in ERPNext 16.60.0 (`886ab6a`). A `validate` hook on Data
  Import refuses `submit_after_import` for such a type, an override of
  `frappe.core.doctype.data_import.data_import.form_start_import` checks again at start, and a `before_submit` hook
  (`refuse_import_submit`) fails a row the importer would insert or save with `docstatus` 1 while
  `frappe.flags.in_import` is set (not at a migrate). Cancel All without a list (`docs=None`, which Frappe hands to a
  discovery job) is refused when the root or a document type linking to it (`get_linked_doctypes`) has a workflow with
  a cancel step; so is a Cancel All past Frappe's listing cap, found by calling its own `keep_currently_linked` (it
  raises `frappe.model.delete_doc.LinkedDocumentsOverflow`). v2's `run_doc_method` reads `document` (a document without a name, or not in the database, counts
  as new). Not wrapped, after reading ERPNext 886ab6a and Frappe HR 1b2d7e0 (whitelisted functions that submit):
  the POS calls (`pos_invoice.create_payment_request`, `update_payments`, `point_of_sale.create_opening_voucher`),
  bank statement imports (`insert_transactions`, `create_bank_entries`), Unreconcile Payment, Transaction Deletion
  Record, the stock reports' repost entries, the other document methods called through `run_doc_method` that
  submit inside (Workstation `complete_job`, Leave Allocation `create_leave_adjustment`, Appraisal `add_feedback`), Frappe HR's loops (`mark_employee_attendance`,
  `create_assignment_for_multiple_employees`), `create_interview_feedback` and `review_request`; see the work item. (6) At every migrate, Frappe HR's `HR Settings`
  fields `prevent_self_leave_approval` and `prevent_self_expense_approval` are set to 1 (both exist in Frappe HR
  16.60.0, checked on the test site on 1 December 2026), and a `validate` hook on HR Settings refuses unticking them
  outside a migrate. Made against Frappe 16.60.2 and Frappe HR 16.60.0 on 1 December 2026. The Desk keeps Frappe's
  own workflow buttons.
- **How:** our code only; nothing of Frappe's is patched. Our overrides replace Frappe's whitelisted entry points:
  if another installed app overrides the same method, the last app's override wins (Frappe takes the last hook).
  The guard and the entry points are part of the notification service and are off when that feature is switched
  off (`cloud_features`).
- **Files:** `erpnext_drive_integrations/notifications/approvals.py`, `entry_points.py`, `api.py`, `rules.py`,
  `events.py`, `hooks.py`, `setup.py`, `docs/sop/workflow-approvals.md`.
- **Upgrade:** **re-check** that the workflow names above still exist with the same arguments; that
  `get_transitions` still applies roles and conditions for the session user; that `apply_workflow` still writes its
  `Workflow` comment; that the guard's four events still run for every save that changes the state field, with
  `get_doc_before_save` answering there; **that each overridden method still has the arguments our wrapper passes**
  (`insert(doc)`, `insert_many(docs)`, `save(doc)`, `submit(doc)`, `cancel(doctype, name)`,
  `set_value(doctype, name, fieldname, value)`, `bulk_update(docs)`, `savedocs(doc, action)`,
  `save.cancel(doctype, name, workflow_state_fieldname, workflow_state)`,
  `submit_cancel_or_update_docs(doctype, docnames, action, data, task_id)`,
  `run_doc_method(method, docs, dt, dn, arg, args)`, `cancel_all_linked_docs(docs, ignore_doctypes_on_cancel_all, root_doctype, root_name)`,
  the wrapped calls' insert-submit-match order (their arguments pass through `frappe.call`), that
  `frappe.flags.currently_saving` is still filled before `before_submit` and emptied after the save,
  `form_start_import(data_import)`, Data Import's `submit_after_import` and its importer still running
  `before_submit` for a row with `docstatus` 1, `get_linked_doctypes(doctype)`, v2 `run_doc_method(method,
  document, kwargs)`, and whether a new whitelisted call makes and submits a document (then add it to `WRAPPED`)), that `auth_hooks` still run
  after the token sign-in, that `get_request_form_data` keeps its name, that v2's fixed routes and the MCP tools keep
  their names and arguments,
  and whether a new whitelisted call or REST route can submit or cancel a document (then add it); that Workflow
  Transition still has `allow_self_approval` (our fields are inserted after it) and Workflow Document State
  `allow_edit`; and that the two HR Settings fields keep their names. **Loud** if a name or an argument moves (the
  call fails with an error, so the Desk's Save or Submit breaks: test them first after an upgrade); **silent** if
  the guard's events stop running for a path, a new entry point appears, or an HR Settings field is renamed.
- **Test-site check:** a purchase order workflow with two levels of approvers, a Draft first step, a withdraw step and
  a cancel step. Both approvers see it at their level; one decides; the other gets `decided` with who and when; a
  changed document is refused with `changed`; the creator gets no actions and `own_document`, also with the Desk's
  button and with `frappe.client.set_value` on the state field, but can send, withdraw, cancel and take it back to
  Draft; the form's Submit and its Update on a draft, `frappe.client.submit`, a REST `POST` with `docstatus` 1 (v1 as
  JSON and as a form, v2), a v2 `/method/submit` on a name holding "/", v2 `run_doc_method`, an MCP
  `call_document_method` submit, cancel-all-linked from a workflow document, and a bulk submit of 20 are refused with
  `not_through_workflow` before anything is queued; the same `POST` by an API-key Administrator passes; a Journal
  Entry and a bulk internal transfer from the Bank Reconciliation Tool, under a workflow, are made as drafts and the
  answer says they wait for approval, and once approved they can be matched; a Data Import with "Submit after
  import" for a workflow type is refused on save and at start; a plain Cancel on a type whose workflow has no cancel
  step works; a gain or loss Journal Entry made by a payment, and a Payroll Entry's submit and cancel (accrual entry,
  slips), work as before; a single-step workflow that starts at Pending cannot be moved by its own person; saving a
  workflow with "Sends for approval" on an approving step is refused and the change history lists every mark; a
  repeat with the same request ID answers the first answer with `repeated`; after the first migrate, the log lists
  the transitions ticked "Sends for approval" and HR Settings shows both "prevent self approval" boxes ticked, and
  unticking one is refused.
- **P238 (13 December 2026) also relies on:** `Document.apply_fieldlevel_read_permissions` (blanks what the person
  may not read, in the header and the table rows, as `frappe.client.get` does), `frappe.get_meta(...).fields` with
  `hidden`, `print_hide`, `fieldtype`, `options` (a Currency field's currency: a field name or
  `Company:company:default_currency`, as the form reads it), `label`, `Document.precision` on table rows, the `File` record's
  `attached_to_doctype` / `attached_to_name` / `file_url` / `is_private` / `is_folder`; for the amend:
  `frappe.copy_doc(doc)` keeping every field (the `no_copy` ones too, such as the item rows' `po_detail`,
  `purchase_order` and `material_request` links), then doing what the Desk's amend does (`cancel_reason` and the
  workflow state cleared, `amendment_date` set to `frappe.utils.today()`, `amended_from` set; the Desk's client
  scripts do not run), `frappe.DuplicateEntryError` when the `-1` name is taken (`already_amended` when the earlier
  amendment is then found, else `refused`), a plain `frappe.db.get_value` of `amended_from` (no index: a locking read would scan and lock the table), `amended_from` naming the draft
  `<name>-1` (Frappe's `_get_amended_name`), the workflow's first state set by `validate_workflow` on a draft without
  a state, `frappe.has_permission(doctype, 'amend', doc)` and `'create'`, `Document.add_comment`, and the Activity Log
  doctype's `reference_doctype` / `reference_name`. **Upgrade: re-check** on the test site: `approval_document` of a
  Purchase Order with a field at a higher permission level leaves that field out in the header and the lines, and
  numbers come as decimal text; cancel a Purchase Order through its workflow, then `approval_amend` makes `<name>-1`
  in the workflow's first state with `amended_from` set and a comment, the Activity Log has the row, and a second
  amend answers `already_amended`; amend a Purchase Order-linked Purchase Invoice once from the Desk and once from the
  phone and compare `po_detail` and `purchase_order` on the rows (they must match); amend a Leave Application and an Expense Claim from the phone and check they validate as from the Desk; check that `amended_from` is indexed on each amendable table (`SHOW INDEX`). **Loud** if a name moves (the call
  fails); **silent** if the Desk's amend starts clearing other fields than the three above (compare as just
  described). **Who amends (owner, 14 December 2026)** also relies on: the Employee's `user_id`, `status` and
  `department`; ERPNext's `Project User` table (`parent`, `user`) and every Link to Project of a document and its
  lines; the workflow's `Comment` rows (`comment_type` `Workflow`, their `owner` is who moved the state); Workflow
  Transition `allowed`; `frappe.get_roles`; Frappe HR's `leave_approver` and `expense_approver`. **Re-check:** a
  colleague in the maker's department and project amends a cancelled Purchase Order, one outside the project and a
  holder of an approving role are refused, and one who moved its workflow state is refused. **Loud** if a field or
  table name moves (the call fails); **silent** if the workflow stops writing its Comment rows.
- **Tests:** `tests/test_app_approvals.py`, `tests/test_notification_service.py` (offline; Frappe's side only on the
  test site).
- **Checked against 16.69.1** (read, 1 January 2027): cancelling a document now also sets the workflow's cancelled state (`model/document.py`,
  `set_workflow_state_on_cancel`). It runs after `before_cancel`, so our checks see the old state as before. `model/workflow.py`, `form/save.py` and `bulk_update` are
  the same. What runs after the save sees the new state. On the test site: cancel one document under a workflow; its waiting notice closes.

### FRAPPE-36 Verify, approve and pay only on the key phone; work tied to the day's check-in (P172, P173)

- **What:** (1) **`doc_events["*"]`** (`custom_hr/presence_hooks.py`, loaded always): on `validate`,
  `before_update_after_submit` and `before_cancel`, a workflow state moved by this save (compared with
  `get_doc_before_save`; a new document made in a later state than the first counts too) is an approve unless a
  transition between the two states is marked "Sends for approval" or "Withdraws the request" (FRAPPE-35's fields);
  on `before_submit`, a Payment Entry, Payment Order, Payroll Entry, Salary Slip or a bank or cash Journal Entry is a
  pay, any other document a submit. Relies on `frappe.model.workflow.get_workflow_name`, the cached Workflow, and on
  `frappe.local.request` being unset in background jobs and the scheduler (checked where their request queued them).
  (2) **`override_whitelisted_methods`** for `frappe.model.workflow.bulk_workflow_approval` (it queues 20 or more
  documents for a job): checked, then Frappe's own is called with the same arguments. (3) **`doc_events`** on
  `Submission Queue` (`before_insert`: Frappe's `queue_submission` for `queue_in_background` types), `Auto Repeat`
  (`validate`: `submit_on_creation` of a payment type) and `Data Import` (`validate`, and P118's `data_import_start`).
  (4) **An `auth_hooks` entry** after FRAPPE-11's: the device of the request comes from the native token binding
  that FRAPPE-11 checked, or the cookie session's registry row; any other `Authorization` header is no device.
  Ends sessions through `frappe.sessions.clear_sessions(user, force=True)` and the registry, and revokes OAuth Bearer
  Tokens by `status`. (5) **Activity Log** rows (subject `apple-signin: <action>`, `content`, `reference_doctype`,
  `reference_name`, `user`; its `operation` field is not used, being a Select of Login, Logout, Impersonate), read back
  by a daily job; and a **Notification Log** to the person who acted (Frappe's bell; our push relay sends it to the
  phone).
  (6) P118's `entry_points` and, when that feature is off, stand-ins in `presence_hooks` check the routes that queue
  work: bulk submit and update (a workflow state or an approval field set in bulk is a decision), `run_doc_method`,
  `savedocs` (a `queue_in_background` submit), Data Import (update of a workflow type, submit after import); the
  paying document methods (`PAY_METHODS`) through REST are checked in the `auth_hooks` entry. (7) **The payment
  apps:** `override_whitelisted_methods` for `payment_integration_utils`'s `bulk_pay_and_submit` (it queues 20 or
  more) and `razorpayx_integration`'s `make_payout_with_razorpayx` (a payout on a submitted Payment Entry, no
  document hook): checked, then their own called with the same arguments. (8) Frappe HR's own approval fields
  (Leave Application `status`, Expense Claim `approval_status`, Shift Request `status`) read as decisions.
- **Made against:** Frappe v16 as in the test ERP image of `79f4f99` (read in the image: `bulk_workflow_approval`
  queues at 20 documents, `before_request` runs before `validate_auth`, `queue_submission` inserts the queue row in the
  request).
- **Upgrade action:** **re-check**: `bulk_workflow_approval`'s signature and its queueing; the payment apps' paying
  calls (their paths and arguments, and any new one); Frappe HR's approval fields; any new Frappe route that
  submits, cancels or moves a workflow state in a background job from a request (it must be checked in that request);
  Activity Log's fields.
- **Test:** on the test site, from a QR laptop session: the Desk's workflow Approve button, bulk approval of 25
  documents, a Payment Entry submit, `run_doc_method` `submit_salary_slips` and a REST v2 document method are each
  refused `phone_only`; the same from the phone session works; a Data Import of Payment Entries is refused on the
  laptop.
- **Tests:** `tests/test_presence_gates.py`, `tests/test_presence_rules.py` (offline).
- **Checked against 16.69.1** (read, 1 January 2027): `bulk_workflow_approval` and Submission Queue are the same; no new call that submits in the background was found.

### FRAPPE-37 Our own link page relies on Frappe passing a streamed answer through, guest calls and its mail (P182)

- **What:** `file_links.public.download` (a whitelisted guest call) returns a werkzeug `Response` that streams a
  temporary spool (`wrap_file`, `direct_passthrough`); Frappe's handler passes a `Response` returned by a
  whitelisted method on as it is, and closing the answer closes (and deletes) the spool. The three open calls are
  POST, so what they write (the download record, the count of wrong codes) is committed with the answer; they are
  called without a cookie (`credentials: "omit"`), so Frappe's CSRF check does not apply. The visitor's address is
  `frappe.local.request_ip`. The one-time code is sent with `frappe.sendmail(..., delayed=False)`; Frappe's mail
  queue keeps the sent mail until its own clean-up. The page is a `www` file with a route rule and no base
  template. Made against Frappe 16.60.2 on 5 December 2026; not yet tried on a running site.
- **How:** our code only; nothing of Frappe's is patched.
- **Files:** `erpnext_drive_integrations/file_links/public.py`, `service.py`, `www/file_link.*`.
- **Upgrade:** **re-check** on the test site: a download of a file larger than 8 MB arrives whole and leaves no
  temporary file behind; a wrong code is counted (the row is there after the refusal); the record shows the
  visitor's real address, not the proxy's. **Loud** if `Response` or `wrap_file` move (the download fails).
- **Tests:** `tests/test_file_links.py` (Frappe faked; the streamed answer itself is not exercised offline).
- **Workaround to retire:** no.
- **Checked against 16.69.1** (read, 1 January 2027): the visitor's address (`frappe/auth.py`, `utils/ip_network.py`) is taken from `X-Forwarded-For` only when the web
  server in front has a private address. Our nginx sends one address and its network (`network_subnet`) must be private; else everybody has the proxy's address.

### FRAPPE-38 Our call stands in front of Frappe's upload call; a file row may point at a call (P20)

- **What:** `override_whitelisted_methods` maps `upload_file` (and `frappe.handler.upload_file`) to
  `file_links.erp_files.upload_file`. For an attachment of an existing record of a type on the admin's list
  (`erp_record_types`, empty by default) it sets the upload form's `method` to `file_links.erp_files.attach` and
  then calls Frappe's own `upload_file`, which still does everything (permission to write the record, pieces of a
  large upload, the file types a person without Desk access may send) and hands the file to that method
  (`frappe.local.uploaded_file`, `uploaded_filename`; the method is called without arguments and reads the record
  from `frappe.form_dict`). In every other case the call is Frappe's, unchanged. `attach` writes the file to
  Drive and inserts a File row whose `file_url` starts with `/api/method/` (Frappe's `URL_PREFIXES` counts that as
  a remote file: nothing is written to the disk). We also listen to File `on_trash`. Why: files attached to ERP
  records live in Drive (owner, 4 December 2026). Made against Frappe 16.60.2 (`2df0425`) on 5 December 2026;
  not yet tried on a running site.
- **How:** hooks only (`override_whitelisted_methods`, `doc_events`); nothing of Frappe's is patched.
- **Files:** `erpnext_drive_integrations/file_links/erp_files.py`, `hooks.py`, `mail_rules.py` (`READ_URL`).
- **Upgrade:** **re-check** on the test site: attach a file to a record of a listed type from the Desk (it is in
  Drive, the sidebar shows it, it opens, nothing new under the site's `private/files`); attach one to a record of
  another type (Frappe's own, on disk); a large file sent in pieces; delete the attachment (the pointer is marked
  removed). **Loud** if `upload_file` stops taking `method` or stops setting `frappe.local.uploaded_file` (the
  upload answers `file_needed`). **Silent** if `/api/method/` leaves `URL_PREFIXES` (the File row is refused:
  "URL must start with http"): the test above catches it.
- **Tests:** `tests/test_mail_erp_links.py` (Frappe's upload stood in for).
- **Workaround to retire:** no.
- **Checked against 16.69.1** (read, 1 January 2027): the call is now limited to 300 a minute per person, and every piece of a large file counts as one. The Desk sends
  files and pieces (25 MB) one after another. The phone app has calls of its own. The half-received file has another name.

### FRAPPE-39 Every mail of the ERP carries links: Frappe's mail queue, and its call for a mail from the Desk (P17, P20, P182)

- **What:** while `cloud_features.file_links` and `cloud_features.erp_mail_links` are both true, a class of ours is mixed into **Email Queue**
  (`extend_doctype_class`): `before_insert` takes the files out of the MIME text and the `attachments` list and leaves one recipient, `after_insert`
  makes a twin of the row for each other recipient (Frappe's `get_duplicate`), `send` first stores the files in Drive and makes the links, `claim`
  gives the reloaded row its text with the links, in memory only. The same is mixed into Salary Slip (`email_salary_slip`: a fixed text, the PDF
  made when the mail leaves; Frappe HR's mail template and PDF password are not used) and Auto Email Report (`send`, `get_html_table`).
  Mixed into Email Account: `append_email_to_sent_folder` does nothing for a mail with links. Communication, `after_insert`: which mail of a
  request is the full copy.
  `override_whitelisted_methods` maps `frappe.core.doctype.communication.email.make` to `file_links.erp_mail.make`, which checks what the person
  may mail, writes the record of a full copy (`legal_copy`, `legal_reason`, `legal_note`) and calls Frappe's own.
  Why: mails the ERP sends carry links, not files (owner, 4 and 29 December 2026).
- **How:** hooks only; nothing of Frappe's is patched.
- **Files:** `erpnext_drive_integrations/file_links/erp_queue.py`, `erp_mail_rules.py`, `erp_senders.py`, `erp_mail.py`, `mail_links.py`, `hooks.py`.
- **Upgrade:** **re-check**; the check "New site" sends real mails through the pinned Frappe (`tools/new_site/erp_mails.py`). Compare in
  `email_queue.py`: `new`, `get_duplicate`, `send`, `claim` (that it reads the row again and `build_message` uses `queue_doc.message`),
  `SendMailContext.attachments` (the three kinds `fid`, `file_url`, `print_format_attachment`); in `email_body.py` that texts are quoted-printable; in
  `standard.html` the class `email-footer-cell`; Frappe HR's `email_salary_slip`. **Silent** if Frappe starts sending mail past Email Queue.
- **Tests:** `tests/test_erp_queue.py`, `tests/test_mail_erp_links.py`, `tools/new_site/erp_mails.py`.
- **Workaround to retire:** no.
- **Checked against 16.69.1** (read, 1 January 2027): `new`, `get_duplicate`, `send`, `claim`, `build_message` and `attachments` are the same; no road past Email Queue
  was found. A mail's date is set when it leaves, the plain text is made another way, and a print that the print settings do not allow is refused. New: a planned mail is
  sent at once (through our `send`) or cancelled (its rows are deleted; our hourly `sweep` clears what was kept beside them).

### FRAPPE-40 The site's locale writes System Settings' formats while they are untouched (owner, 22 December 2026)

- **What and why:** one setting, `locale` (Desk Web Settings, default India), sets the ERP's date format, number format
  and first day of the week, and fills country, currency and time zone when they are empty
  ([office editor guide](guides/office-editor.md), section "Locale"). The pinned Frappe offers no dd-MMM-yy date
  format; India gets dd-mm-yyyy, the nearest one it offers.
- **How:** `portal/site_locale.py` saves the System Settings document (its own save also writes the site defaults
  Frappe reads), once at install (`after_install`), once through the patch `portal.patches.locale_defaults`, and when
  an admin changes the setting. A value counts as untouched when it is empty, Frappe's own fallback
  (`yyyy-mm-dd`, `#,###.##`, `Sunday`, from `frappe/locale.py`) or the previous locale's value.
- **Relies on (re-check at every upgrade):** System Settings' options for `date_format`, `number_format` and
  `first_day_of_the_week` (the test lists them as offered by v16.63.1), Frappe's fallbacks in `frappe/locale.py`, and
  `money_in_words` writing lakhs and crores when the number format is `#,##,###.##`. A Language record's own formats
  (Frappe v16 reads them before System Settings) are not set by us; if an admin sets them, they win.
- **Upgrade:** **re-check** the options and fallbacks; a new dd-MMM-yy option would let the Desk use it.
- **Tests:** `tests/test_site_locale.py`.
- **Workaround to retire:** no.
- **Checked against 16.69.1** (read, 1 January 2027): the formats and `frappe/locale.py` are the same.

### FRAPPE-OUTSIDE-READERS An account that opens a few calls and nothing else; the name of an account (P414, P198)

- **What:** the last check of who is calling (`custom_hr/administrators.py`, `check_request`, in `auth_hooks`) refuses every address but ours for an outside reader; `has_permission` and `permission_query_conditions` for
  `*` give such an account no record and no row; `get_shared` and `get_shared_doctypes` of `frappe/share.py` answer "none" for it (replaced in the running process,
  because Frappe lets a share outweigh both hooks); `doc_events` for `*` and `before_job` refuse saving and jobs. `User.validate` sets the one role and
  `Website User` after Frappe chose the kind of account, and refuses a typed name (a new account gets HR's name or its address); `Employee.on_update` writes HR's corrected name into the account.
- **How:** `outside_access/hooks.py`, `outside_access/door.py`, `outside_access/guards.py`, `custom_hr/account_names.py`, root `hooks.py`.
- **Relies on:** `auth_hooks` running on every request after keys and tokens; hooks named `*` being asked for every kind of record; `on_trash`,
  `before_rename` and `before_change` (also for `db_set`) running for `*`. The questions for rights and lists going through those two functions as `frappe.share.<name>`,
  with the account in second and in first place. These places read the table of shares themselves (checked against Frappe 16.69.1, Insights 3.52.2, Frappe HR 16.62.1):
  - `frappe/utils/user.py`, `build_permissions`: which kinds the Desk names as readable; it opens no record. Closed by the door.
  - `frappe/desk/doctype/event/event.py`, `get_events`: its own SQL for the calendar. Closed by the door.
  - `insights/permissions.py`, `_build_docshare_query`: Insights' own rules. Closed by the door, and by the hooks for `*`, which are asked beside them.
  - `frappe/flow/api/api.py`, and in Insights `api/list_filters.py`, `api/workbooks.py` and the dashboard: with whom something is shared. They give no right. Closed by the door.
  - `hrms/hr/doctype/employee_onboarding/onboarding_activities.py` (since Frappe HR 16.61.0), `unshare_with_former_assignee`: finds the read-only share of
    somebody whose onboarding task went to another person, to delete it. It shows nothing. No part of Frappe HR uses the file yet: it imports
    `employee_request`, which that version does not contain. Once it is used, `share_with_assignee` gives whoever gets a task a share of the onboarding record
    without asking for the right to share. For an outside reader that share opens nothing (the two functions above); for people of the company it would. A test
    fails when a version starts using it.

  The test fails when an app gets another such place, or one more in the same file.
- **Upgrade:** **re-check** (silent). Run `outside_access.check.every_kind` on the test site, and `tests/test_outside_access.py` with `OUTSIDE_APPS`
  set to the sources of the new versions.
- **Tests:** `tests/test_outside_access.py`, `tests/test_account_names.py`.
- **Checked against 16.69.1** (read, 1 January 2027): `share.py` is the same, and the same files read DocShare. The calendar also shows events to their participants; our
  door closes it to outsiders.

### ERPNEXT-OUTSIDE-READERS Fields and project of ten kinds of records are read directly (P414)

- **What:** Sales Order, Purchase Order, Sales Invoice, Purchase Invoice, Payment Entry, Purchase Receipt, Delivery Note, their lines, Payment Entry Reference and
  GL Entry are read by SQL with the field names of `outside_access/rules.py`; whose project a line has: its own, else that of the record.
- **Relies on:** `accounts_controller.get_gl_dict` giving a ledger line the project of the record unless the line has its own; so a voucher with anything of another project is left out of the ledger as a whole.
- **Upgrade:** **re-check** (a renamed field is loud, a new way to hold pay in one of these is silent). Read what is new in these kinds before adding a field.
- **Checked against ERPNext 16.64.2** (read, 1 January 2027): no new field in the ten kinds holds a person, pay or bank details.
- **Tests:** `tests/test_outside_access.py` with `OUTSIDE_APPS` compares every field with the sources (ERPNext 16.64.2).

## ERPNext

Made against: v16.60.0 (`886ab6a`). See also FRAPPE-5, -7, -8, -18.

### FRAPPE-41 Our calls stand in front of Frappe's two "mark as read" calls of the bell (P325)

- **What:** `override_whitelisted_methods` maps `mark_as_read` and `mark_all_as_read` of
  `frappe.desk.doctype.notification_log.notification_log` to `notifications/entry_points.py`
  (`bell_mark_as_read`, `bell_mark_all_as_read`). Each runs Frappe's own function first, then marks the signed-in
  person's `inform` record of the same notice (same document, same sentence) read, so the 4-hour notice mail does not
  follow.
- **How:** hooks only; nothing of Frappe's is patched.
  An error of ours is rolled back to a savepoint and logged; Frappe's own mark stays.
- **Relies on:** Frappe 16.60.2 and 16.63.1 (both read): in 16.60.2 the bell calls the server only for "Mark all as
  read"; opening one notice marks nothing. From 16.63.1 opening one notice calls `mark_as_read`. Both functions exist
  in both versions and write `read` with `frappe.db.set_value`, so no document event of Notification Log runs; the
  DocType gives no role write.
- **Upgrade:** **re-check** the two names and their arguments (`docname`; none). **Silent** if Frappe's bell calls
  another function: a notice read there would be mailed after 4 hours again.
- **While a migrate runs ahead of the deploy:** the new hooks may already be in the shared cache, and the old image has
  neither function. **Check on the test site** that "Mark all as read" still works with the old image serving.
- **Tests:** `tests/test_notification_service.py` (`NoticeMail`, on a fake of Frappe's two functions).
- **Checked against 16.69.1** (read, 1 January 2027): both calls have the same names and arguments.

### FRAPPE-42 The load test's made-up accounts rely on Frappe's user limit, contacts and order of notices (P144)

- **What:** test copy only. The command gets past Frappe's limit of new users an hour (`throttle_user_limit`, default 60)
  for itself; it saves made-up Employees and Field Sites with `flags.ignore_validate`; it deletes the contact Frappe makes
  for each new user, by its fields `user`, `Contact Email`, `Contact Phone` and `Dynamic Link`; and it refuses while a
  `Notification` or `Assignment Rule` is on for what it makes, because Frappe writes their notices after the commit.
  The procedure uses `bench ready-for-migration` to see that no background job waits or runs.
- **How:** `erpnext_drive_integrations/custom_hr/load_test.py`.
- **Upgrade:** **re-check** with a run of 10 accounts on the test site before the next load test
  ([load test](sop/load-test.md)): the accounts are made, and the clean-up answers `still_open: 0`.
- **Tests:** `tests/test_load_accounts.py`.
- **Checked against 16.69.1** (read, 1 January 2027): **changed:** Frappe keeps a one-way hash of a user's API secret (`utils/password.py`). The load test now writes it
  with `set_api_secret`; `phone_app/test_reports.py`, which read the secret back, asks `check_api_secret`. Relies on both names. **Loud** if they move. Nothing else of
  ours reads a user's secret back. Without the database backup there is no way back to the version before.

### ERPNEXT-1 Custom fields on Task, Supplier and Contact

- **What:** `hov_baseline_*` after Task `exp_end_date`; the KYC and vendor
  onboarding fields after Supplier `pan`; `hov_*` after Contact `designation`.
- **How:** `create_custom_fields(update=True)` on every migrate,
  `erpnext_drive_integrations/onboarding/setup.py`.
- **Upgrade:** **re-check** the anchor fields still exist. **Silent:** fields move to the
  end of the form.
- **Checked against ERPNext 16.64.2** (read, 1 January 2027): the anchor fields are there.

### ERPNEXT-2 Supplier, address, contact and bank records rely on naming rules

- **What:** relies on ERPNext naming a Bank Account "`<account_name> - <bank>`" and on
  the fields `branch_code`, `party_type`, `is_company_account`.
- **How:** `onboarding/vendor.py`, `onboarding/kyc.py`.
- **Upgrade:** **re-check** a vendor approval on test. **Loud** at approval time.
- **Checked against ERPNext 16.64.2** (read, 1 January 2027): the naming and the fields are the same. New: saving a supplier with another main address
  asks for the right to read that address; who approves a vendor has made it.
- **Tests:** `tests/onboarding/test_onboarding.py`, `tests/onboarding/test_kyc.py`.

### ERPNEXT-3 "Request response" button on Purchase Order

- **What:** a `doctype_js` script that reads `supplier_name`, `supplier`,
  `contact_email`.
- **How:** `onboarding/hooks.py`, `onboarding/client/request_response.js`.
- **Upgrade:** **re-check** the button works.
- **Checked against ERPNext 16.64.2** (read, 1 January 2027): the three fields are there; some of the form's own calls changed their kind, ours did
  not.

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
- **Checked against ERPNext 16.64.2** (read, 1 January 2027): nothing changed on Employee, Designation and Department. A project with unfinished tasks
  stays below 100 percent; we do not read that figure.
- **Tests:** `tests/test_team_tasks.py` (offline, on a stand-in); the levels on the test site with the made-up
  accounts.
- **The Inbox (P121 step 2):** the turnaround figures read the task's own `creation` and `completed_on`; a task made
  from a chat message keeps the room and the event in `source_key` (`chat:<room>/<event>`). Nothing upstream is
  changed. **Upgrade: none** beyond the line above. Tests: `tests/test_team_tasks_inbox.py`.

### FRAPPE-43 The owner and the administrators: guards on every way to the administrator role, and a System Console that only reads (P398)

- **What and why:** only the owner may give or take System Manager (owner, 25 December 2026). Frappe lets every System Manager do that in many places, so each place where it is written is
  guarded. Once an owner is set up:
  - document events on User, Has Role, User Role Profile, User Social Login, Block Module, User Email, Role Profile, Role, Custom DocPerm, DocShare, DocType, OAuth Client, User Permission,
    Server Script, Package Import, Social Login Key and LDAP Settings; on Employee and Field Face Enrolment for the owner's saved face;
  - `auth_hooks` (`check_request`, after every other hook that signs a caller in) and `on_login`: a paused administrator and the built-in Administrator get no further;
  - `override_whitelisted_methods` puts `administrators.console_execute` in front of `frappe.desk.doctype.system_console.system_console.execute_code`: only SQL that reads goes through, else
    `server_only`;
  - Frappe's setup wizard (`frappe.desk.page.setup_wizard.setup_wizard`: `setup_complete`, `complete_app_setup`, `initialize_system_settings_and_user`) runs through ours, on a new site only; Installed
    Applications and Report are guarded too;
  - `has_permission` and `permission_query_conditions` on OAuth Bearer Token and OAuth Authorization Code: each person sees only their own; console queries and reports do not read those tables;
  - `before_rename` of Employee and Field Face Enrolment for the owner's;
  - `before_request` refuses everything under `/backups`: no database backup, no site configuration, no archive of files;
    the same for the backup links of Frappe's Cloud Settings (`frappe.integrations.frappe_providers.cloud_settings.pilot_request`);
  - `extend_doctype_class` on Insights' `Insights Data Source v3` (`InsightsSource`): it looks at each query text on its way to the database (`_get_ibis_backend`, the connection's `query` of mysqlclient) and
    refuses the tables of sessions, tokens and passwords; a driver it cannot watch is refused for this site's own database;
  - no DocType may be called `Sessions`;
  - an hourly check compares the administrators in the database with the record, for what was written past the document events.
- **How:** hooks only, `custom_hr/owner_hooks.py`, always loaded and last; `custom_hr/administrators.py`, `owner_recovery.py`, `installed.py` (User `before_save`, Department `after_rename`; 27 December 2026). **One patch, in memory** (28 December 2026): from the first
  request of a process, `frappe.utils.logger.sanitized_dict` also hides what `ownership._hide` names, for the Error Log and the log files; nothing else of Frappe's is patched.
- **Relies on:** those document types and their event names; the order in which Frappe runs `auth_hooks`; the console's and the wizard's method names and arguments; backups served under `/backups`; Insights' method and driver named above; the site's
  `encryption_key`; zxcvbn as Frappe ships it (common passwords); that Frappe's own permission check still runs;
  `utils/error.py` and `utils/logger.py` both taking the request through `sanitized_dict`, which answers with a copy (the check "New site" fails when they no longer do).
- **Upgrade:** **re-check** on every Frappe release: search its source for new writers of `Has Role` and for new ways to run code or sign in from the browser. **Silent** when a new way
  appears: only the hourly check sees the result. **Loud** when a method is renamed: the tests fail. On the test site: an administrator tries to add one on the user page, with a role profile, a data
  import and the API; each is refused.
- **Tests:** `tests/test_owner_and_administrators.py`, `tests/test_owner_recovery.py`, on a stand-in of Frappe. Not run on a real site yet.
- **After an Insights upgrade,** on the test site: a chart on ordinary records works, and a native query on the sessions table is refused.
- **Upstream:** nothing to report: Frappe treats all System Managers as equal on purpose.
- **Checked against 16.69.1** (read, 1 January 2027): no new writer of `Has Role`, no new way to run code or sign in was found. Invitations, LDAP and social sign-in find
  the person by mail address. Our guards meet the hashed secret as before (Frappe's mask, or a new value).

### FRAPPE-44 Our call stands in front of Frappe's OAuth `revoke_token` (P198)

- **What and why:** the phone app signs out with `frappe.integrations.oauth2.revoke_token`. When that ends the phone's sign-in, the person's computers must end too (owner, 25 December 2026).
  `override_whitelisted_methods` maps it to `portal/phone_signout.py` (`revoke_token`), which runs Frappe's own function first; events of OAuth Bearer Token catch a token revoked or deleted by hand.
- **Relies on:** the function's name and arguments; the fields `status`, `user` and `client` of OAuth Bearer Token, and its events.
- **Upgrade:** **re-check:** on the test site a sign-out on a phone ends a computer's session within seconds. **Silent** if Frappe signs tokens out another way: computers would stay signed in.
- **Tests:** `tests/test_phone_signout.py`. Upstream issue: none.
- **Checked against 16.69.1** (read, 1 January 2027): `revoke_token` and OAuth Bearer Token are the same.

### FRAPPE-45 While somebody helps, the Desk reads from Frappe's own objects whether a page is drawn (P347)

- **What:** a helper sees a page of the business system only once Frappe has drawn it and nothing stands over it. Frappe
  changes the address first and keeps the page before on the screen until the new record has come, so the address alone
  is not enough. Nothing of Frappe is changed; the Desk only reads.
- **How:** `erpnext_drive_integrations/www/place_holder.html`. `helpDrawn` reads `frappe.router` (`current_route`, `routes`,
  `path_on_screen()`, `private_workspace()`), `frappe.container.page` (`label`, `frm`), `cur_frm` (`doctype`, `docname`, `doc`,
  `layout.doc`), `frappe.workspaces`, `frappe.workspace._page`, `.workspace-skeleton`, `frappe.query_report` (`report_name`, `report_doc`,
  `datatable`); `erpStands` reads `frappe.request.ajax_count`. `openOver` knows what opens over a page by its role and class
  (the lists `OVER` and `BESIDE`: `.modal`, `.awesomplete`, `.dropdown-menu`, `.popover`, `.side-panel`, `.es-toast`, ...), and
  counts everything beside `.main-section` in the document.
- **Made against:** Frappe 16.63.1.
- **Upgrade:** **re-check.** A renamed object covers the page (safe, but the helper sees nothing). **Silent and unsafe:** a new kind of
  box, list or panel drawn inside `.main-section` with a class or role that is not in `OVER` is shown to the helper; so is an old
  page if Frappe sets the objects above before it draws. Compare `router.js`, `views/container.js`, `views/formview.js`,
  `form/form.js`, `views/workspace/workspace.js`, `views/reports/query_report.js` and `ui/components/` with the version before.
- **Tests:** `tests/test_desk_notices_help.py`, `tests/test_desk_notices_helper.py` (a stand-in for Frappe, not Frappe itself). On the test site, with a second person
  helping: open a form, a list, a report and a workspace (each is seen); go from one record to another on a slow line (the old one is
  never seen under the new address); open a dialog, a link field's list, a menu, the notifications and a mail (the page is
  covered while each is open).
- **Checked against 16.69.1** (read, 1 January 2027): `router.js`, `container.js`, `formview.js` and `query_report.js` are the same. New lists and panels
  (`ui/components/`) have the role `listbox` or `dialog`, which `OVER` names. `position.js` leaves an invisible element of no size in the page; `openOver` does not count
  it.

### FRAPPE-46 The logs of what people did cannot be deleted, shared or shortened (P398)

- **What and why:** Frappe lets a System Manager delete Access Log and Deleted Document, open any log to other roles, shorten the days in Log Settings and switch off the history of
  changes. Its door for AI tools (`System Settings.enable_mcp`, on by default) is shut by every migrate and opened only on the server. `admin_record/guards.py` refuses all of it in a request or a job; only the server itself may. Log Settings is lifted to 180 days for these logs at every save (Frappe's own default is 90).
- **How:** hooks (`admin_record/hooks.py`, always loaded): `doc_events` on the logs, Log Settings, Custom DocPerm, DocShare, Custom Field, Property Setter, DocType, Scheduled Job Type (our own
  job only) and System Settings (the scheduler); the last of `auth_hooks`, the first of `after_request`, `before_job` and `after_job` write what an administrator did. **One patch, in memory:** from
  the first request of an administrator in a process, `rq.Queue.enqueue_call` also tells the record who queued a job that will run as `Administrator`; Frappe keeps that nowhere. The job itself is unchanged.
- **Relies on:** the names of the log document types; `clear_old_logs` deleting without document events; `run_log_clean_up` saving Log Settings before it clears; `after_request` running after the
  rollback of a refused request and before the answer goes out; `after_job` running after failed jobs too; the names of Frappe's calls listed in `admin_record/rules.py` and `quiet_calls.txt`; `cmd` running before the path is looked at; `Queue.enqueue_call` getting the job as `kwargs` with `user` and `method`;
  `run_doc_method` taking `dt` or `docs`, in `/api/v2` `document`; the names and arguments of the tools at `/api/v2/mcp` (`rules.TOOLS`).
- **Upgrade:** **re-check** on every Frappe release: new log document types, new ways to clear them, and renamed calls. A renamed call is still written, as a change. Read new calls that only read into `quiet_calls.txt`. Look for new calls
  that run a function named by the caller (a parameter that reaches `frappe.get_attr`, `frappe.call` or `import_module`) and put them into `rules.INNER`; the quiet list may hold no name that
  writes, commits or runs a template or condition of the caller. Last done in full on 27 December 2026; for Frappe 16.69.1 on 1 January 2027. **Silent** when a quiet call starts to write, and when `after_request`,
  `auth_hooks` or `enqueue_call` move.
- **Tests:** `tests/test_admin_record.py`, on a stand-in of Frappe. Not run on a real site yet.
- **Upstream:** nothing to report: Frappe trusts a System Manager on purpose.
- **Checked against 16.69.1** (read, 1 January 2027): **changed:** five new calls that only read are in `quiet_calls.txt`, `get_assignee_groups` is a list, the preview
  of an Excel file counts as a file, and five new questions at the door for AI tools change nothing (`DOOR_TELLS`). New hook `override_mcp_tools`: none of ours. No new
  log type and no new way to clear one was found.

### FRAPPE-47 The Desk's colour themes set Frappe's own colour variables (P198)

- **What and why:** the person's colour theme (`docs/guides/desk-portal.md`, "The colour themes") on ERPNext, Frappe and Insights
  inside the Desk. Kept as the user default `cloud_desk_colour`.
- **How:** `public/session.js` puts one style sheet, for the screen only, over the page. It sets the variables of
  `frappe/public/css/espresso/colors.css` and `legacy.css` (`--surface-*`, `--ink-*`, `--outline-gray-*`, `--bg-color`, `--fg-color`,
  `--card-bg`, `--control-bg`, `--text-color`, `--border-color`, `--btn-primary` and others) and colours `.btn.btn-primary`, the open
  row of the sidebar (`.standard-sidebar-item.active-sidebar`) and links in forms and lists. No red, amber or green variable is set.
- **Made against:** Frappe v16.63.1 (its two CSS files read). Settings by hand: none.
- **Upgrade:** **re-check** a list, a form, a dialog and Insights in light and dark. **Silent** if a variable is renamed: that part then keeps upstream's
  colour. Test: `tests/test_desk_colours.py` (values and names; no upstream page).
- **Upstream:** none.
- **Checked against 16.69.1** (read, 1 January 2027): the variables and both selectors are the same.

### FRAPPE-48 Our steps after an update pass by old rows Frappe refuses

- **What and why:** Frappe checks a whole form, list of rights or account when one row is saved; one old row of somebody else ended the update.
- **How:** `migrate_steps.own_fields` (`create_custom_fields`, a second time with `ignore_validate`), `make_property_setter(validate_fields_for_doctype=False)`,
  `update_permission_property(validate=False)` (the check reads the rows of the record type itself, never the site's own), `flags.ignore_links` where a role is taken off an account or our sign-in client is written, and
  `admin_record/service.py` takes rows without a record type out of Log Settings before the save (Frappe itself drops them only in its daily clean-up).
- **Made against:** Frappe v16.63.1. **Upgrade:** **re-check** these arguments. **Loud**: the "New site" check holds such rows (`tools/new_site/old_rows.py`).
- **Upstream:** nothing posted.
- **Checked against 16.69.1** (read, 1 January 2027): the arguments are the same.

### FRAPPE-49 ERPNext's line "Sent via ERPNext" is off in every mail

- **What and why:** ERPNext adds the line and a link to its maker at the end of every mail; no agreed text has it, and outsiders got it.
- **How:** `bootstrap.py`, after install and after every migrate: Frappe's own switch, System Settings > "Disable Standard Email Footer". Frappe
  reads it from the defaults (`email_body.get_footer`), which only a save of the form fills, so both places are written. The footer of a mail
  account, the sender's address and the line to unsubscribe stay. An administrator who takes the tick out loses that at the next migrate.
- **Made against:** Frappe v16.63.1, ERPNext v16. **Upgrade:** **re-check**. **Loud**: the "New site" check writes a footer on a real site.
- **Tests:** `tests/test_frappe_mcp_off.py`, `tools/new_site/trial.py`.
- **Checked against 16.69.1** (read, 1 January 2027): `get_footer` is the same.

### FRAPPE-50 Two settings of Frappe are held off, and two mails with open links are changed (P182)

- **What and why:** only while `cloud_features.erp_mail_links` is on. System Settings "Attach view link" put a link into mails that opens the document
  without signing in; "Store sent PDF" keeps a second copy beside the one in Drive. Both are put to 0 when the form is saved, after a migrate and
  every hour. "Download your data" mailed a signed link that opened without signing in; it is now the file's own address. The mail with a backup's
  links is refused (`backup_mail_off`); the download itself was refused before (`refuse_backup_download`).
- **How:** hooks only: `doc_events` on System Settings, `extend_doctype_class` on Personal Data Download Request, `override_whitelisted_methods` on
  `frappe.desk.page.backups.backups.schedule_files_backup`. **Files:** `file_links/erp_senders.py`, `hooks.py`.
- **Before the update:** look at both settings in production and note them in the release record. View links mailed earlier open until they end.
- **Upgrade:** **re-check** the method `generate_file_and_send_mail` against ours. **Tests:** `tools/new_site/erp_mails.py`.
- **Checked against 16.69.1** (read, 1 January 2027): **changed:** the mail goes to the account's mail address, no longer to its name. Ours does the same
  (`get_email_address`, `get_user_display_id`). Test: `tests/test_mail_erp_links.py`.

### FRAPPE-FORMS The page of an unsaved form is read, and a lost one is put back into it

- **What and why:** when the sign-in ends before a form was saved, the person gets it back (guide `docs/guides/desk-portal.md`, "A form that was not saved comes back"). Our script
  reads the forms Frappe's page holds and puts a lost one back as an unsaved form. No file of Frappe is changed.
- **Relies on:** `frappe.views.formview[..].frm`, `frm.opendocs`, `cur_frm`, `locals`, `__islocal`, `__unsaved`, `frappe.model.docinfo`, `add_to_locals`, `with_doc`, `clear_doc`,
  `with_doctype`, `frappe.perm.get_perm`, `frappe.request.ajax_count`, `frm.refresh_fields`, `frm.dirty`, `frm.beforeUnloadListener`, `remove_from_locals`, `frappe.get_route`; the address of `savedocs` and its `localname`; that a new form keeps its files by its
  temporary name; on the server `tabSessions` with `hash_sid`, `get_expired_threshold`, `impersonated_by` in the session, `frappe.db.after_commit`, `QueryTimeoutError`, `QueryDeadlockError` and `log_error` with `defer_insert`.
- **How:** `public/form-copy.js`, `form_copy/`, `www/place_holder.html` (block "P198-FORMS").
- **Upgrade:** **re-check:** the check "Unsaved forms" on GitHub (`tools/form_copy_trial/`) must pass with the new version. **Silent** without it: the page sends nothing, or a form
  opens with other prices.
- **Tests:** `tools/form_copy_trial/`, `tests/test_form_copy.py`.
- **Checked against 16.69.1** (read, 1 January 2027): everything named above is the same. **Changed:** the trial's check of a person's key uses
  `set_api_secret`, names the person in `api_key_accounts` for it (our own door, `custom_hr/api_keys.py`, refuses any other key first) and asks first that the key signs in.

### ERPNEXT-DAY-CLOSING Six kinds of papers have an oldest day and two marks; unfinished ones are listed (P417)

- **What and why:** a paper of a day too long ago is refused, one that comes after its noon is marked, and the unfinished ones are listed every morning (guide `docs/guides/day-closing.md`).
- **How:** hooks only: `validate` and `before_cancel` of Purchase Receipt, Purchase Invoice, Sales Invoice, Payment Entry, Delivery Note and Stock Entry; the read-only fields `custom_entered_late`
  and `custom_changed_late` on them; an index on `posting_date, docstatus` of Payment Entry; `ignore_links_on_delete` for our list. No file of ERPNext is changed.
- **Relies on:** our `validate` runs after ERPNext's, which sets today's `posting_date` unless `set_posting_time`; `before_cancel` runs inside the save, so the mark is kept; depreciation, deferred income,
  payroll and the matching of payments write Journal Entries or ledger rows, never one of the six; a job runs as Administrator without a request; `flags.is_consolidated`, which only POS Invoice Merge Log gives;
  `amended_from`; that Frappe takes no `flags` from a request (`RESERVED_KEYWORDS`); `frappe.desk.reportview.build_match_conditions`; Leave Application's `status` Open.
- **Upgrade:** **re-check:** `tools/new_site/papers.py` ("New site" on GitHub) must pass. Look also for a new job of ERPNext that makes one of the six with an old day for a person.
- **Checked against ERPNext 16.64.2, Frappe HR 16.62.1, India Compliance 16.14.0** (read, 1 January 2027): no new job makes one of the six papers.
  India Compliance has new steps at submit and cancel of a purchase invoice: `tools/new_site/purchase_dates.py` cancels one.
- **Tests:** `tools/new_site/papers.py`, `tests/test_day_closing.py`.

### ERPNEXT-6 The goods receipt in two steps, and the due date counted from the arrival (P418)

- **What:** fields on Purchase Receipt, Purchase Invoice, Payment Terms Template and Warehouse; the label of the receipt's `posting_date` is "Arrival Date", its
  `set_posting_time` is on by default, and the invoice's `due_date` is read only while it follows from the arrival (property setters). A receipt is a draft until it is accepted.
  A receipt line with a rejected inspection passes when nothing of it is accepted. An invoice with `update_stock` for goods is refused. ERPNext's sums of the due date and the
  payment schedule run with the arrival in the place of `bill_date`; the field itself is never changed.
- **How:** `doc_events`; `extend_doctype_class` over `validate_qi_rejection` (Purchase Receipt), `set_payment_schedule` and `validate_due_date` (Purchase Invoice);
  `purchase_dates/receipt.py`, `bill.py`, `setup.py`. Nothing is patched.
- **Relies on:** those three methods; that they read `self.bill_date`; `erpnext.accounts.party.get_due_date`; `get_due_date` and `get_discount_date` in
  `erpnext.controllers.accounts_controller`; the columns `due_date_based_on`, `discount_validity_based_on` of Payment Schedule; `purchase_receipt`, `po_detail` and
  `purchase_order_item`, `pr_detail` and `stock_qty` on the lines; `UOM Conversion Factor` with the category `Mass`; that a draft writes no stock.
- **Made against:** Frappe v16.63.1, ERPNext v16.62.0, India Compliance as pinned.
- **Upgrade:** **re-check** with `tools/new_site/purchase_dates.py`. **Silent** if ERPNext counts the due date in another method: it would count from the vendor's date again.
- **Checked against ERPNext 16.64.2, India Compliance 16.14.0** (read, 1 January 2027): the methods are the same. At a save ERPNext now makes the
  instalments before it sets the bill's day; a bill made from a receipt or an order still shows the sum of its terms until its first save, so our
  lines in `set_payment_schedule` stay.
- **Tests:** `tests/test_purchase_dates.py`, `tools/new_site/purchase_dates.py`.

### ERPNEXT-5 Nobody under 18 on Employee (P421)

- **What and why:** ERPNext asks for a date of birth and refuses only one in the future; we refuse one under 18 (owner, 31 December 2026).
- **How:** `custom_hr/age_rules.py`, from our `validate` hook on Employee (`custom_hr/guards.py`); nothing of ERPNext is changed.
- **Relies on:** Employee's `date_of_birth`, `status` (Active, Inactive, Suspended, Left) and `user_id`; every form, API call and import saving the record through `validate`;
  Frappe's Data Import rolling back a refused row alone and keeping only its message in Data Import Log.
- **Made against:** Frappe v16.63.1, ERPNext v16.62.0.
- **Upgrade:** **re-check** (the "New site" workflow tries the form's call, an import and a direct save).
- **Checked against ERPNext 16.64.2** (read, 1 January 2027): nothing changed on Employee.
- **Tests:** `tests/test_nobody_under_18.py`, `tools/new_site/ages.py`.

## HRMS (Frappe HR)

Made against: v16.60.0 (`1b2d7e0`). See also FRAPPE-5, -7, -8.

### HRMS-1 Custom fields on Employee, HR Settings and Attendance

- **What:** placed after `attendance_device_id`, `allow_geolocation_tracking`, `shift`.
- **How:** `custom_hr/setup.py`, on every migrate.
- **Upgrade:** **re-check** the anchors.
- **Checked against Frappe HR 16.62.1** (read, 1 January 2027): the three anchors are there.
- **Tests:** `tests/test_custom_hr.py`.

### HRMS-2 One attendance path: HRMS check-in switched off

- **What and why:** sets `HR Settings.allow_employee_checkin_from_mobile_app=0` (only
  if the field exists), switches off auto attendance on our field-site shifts,
  and blocks `Employee Checkin` (owner decision 22 November 2026, `docs/decisions.md`).
- **How:** `custom_hr/setup.py`, `custom_hr/guards.py`, `custom_hr/hooks.py`.
- **Upgrade:** **re-check:** **silent** if HRMS renames the field (the setting is then
  skipped) or adds a check-in route that does not create `Employee Checkin`.
- **Checked against Frappe HR 16.62.1** (read, 1 January 2027): the field is there, and no new way to check in.
- **Tests:** `tests/test_custom_hr.py`.

### HRMS-3 Attendance guards and our own attendance

- **What:** `Attendance.validate` lets HRMS leave attendance through and blocks other
  direct edits; cancelling attendance with evidence is blocked, except by HR's own act on the approved day (P24);
  we create, submit and cancel Attendance ourselves; Employee hooks.
- **How:** `custom_hr/guards.py`, `custom_hr/service.py`, `custom_hr/hooks.py`; and
  `custom_hr/attendance_exception.py` (`record_day`, P243): HR's worked day of a rejection's exception, a
  new Attendance (Present or Half Day) inserted and submitted as the signed-in person, behind the owner-only
  switch `exception_record_day_on_phone`.
- **Relies on:** Frappe running `validate` at a submit as well as at a save; HRMS making leave attendance with
  `ignore_validate` after the leave application is stored as approved; and HRMS only showing a message, not refusing, for On Leave or a Half Day with a leave
  type and no leave (v16.60.2, `attendance.py` `check_leave_record`), so `guards.leave_day` asks for the approved leave.
  Also on Frappe loading the stored entry before a save (`get_doc_before_save`, read in `on_update`), by which
  `FieldAttendanceEntry` keeps earlier verifiers (P325).
- **The other half of a submitted Half Day (P325, v16.60.2):** `override_whitelisted_methods` puts
  `guards.mark_employee_attendance` in place of the Employee Attendance Tool's `mark_employee_attendance`; it asks our
  two rules, then calls HRMS's own with everything it was sent. An approved Attendance Request is caught at `Attendance`
  `before_change` (the other half, or `status` when the request turns the Half Day into a full day), which Frappe
  (v16.63.1) runs in `Document.db_set` before the value is stored. Both names a
  request can use for it are replaced (HRMS's own test module imports it). Relies on the tool's
  path and argument names (`mark_half_day`, `half_day_employee_list`, `half_day_status`, `date`), on the request
  writing with `db_set`, and on a leave approval naming its `leave_application` in the same write (left alone) or making
  a new day with `ignore_validate` (`leave_application.py`, lines 348 to 350; a Half Day of leave made by hand is asked).
- **Cancelling a day by hand (P325, v16.60.2):** `Attendance` `before_cancel` asks our two rules, except for the cancels
  HRMS makes itself. Relies on a leave approved over a holiday cancelling with `ignore_permissions`; on
  `AttendanceRequest.on_cancel` running after the request is stored as cancelled and before Frappe (v16.63.1,
  `document.py`) takes it out of `frappe.flags.currently_saving` (a discard stores docstatus 2 too, with `db_set`); and on
  `linked_with.cancel_all_linked_docs` cancelling a submitted root last in the same transaction and skipping any other
  root. **Loud** if one of these changes: that cancel is then refused.
  Our Cancel All wrapper is loaded with the notifications feature only: while that is off, Cancel All treats the days of
  a request or leave as cancelled by hand, so it is stricter (an own mark or a paid day refuses it).
- **The links of a day (P325):** `Attendance` `before_validate` refuses `attendance_request` and `leave_application` set by
  hand. Relies on HRMS inserting its own days with `ignore_permissions`, on `check_leave_record` setting the leave in the
  controller's `validate`, after `before_validate`, and on the Desk's Amend and `frappe.copy_doc` copying both `no_copy` fields.
  A draft or an amended copy moved to another worker or date loses both for good: put back to the right date, the request link
  does not return, so a later cancel of that request leaves the day in place and HR cancels it by hand.
  **Loud**: "Not permitted" where HRMS or an amendment sets one another way.
- **A cancel as it is stored (P325):** `before_cancel` of Leave Application, Attendance Request and Compensatory Leave
  Request refuses other values than the stored ones for whose and which days. Needed because Frappe (v16.63.1,
  `document.py` `_save`) stores what the caller sent before `on_cancel`, and HRMS finds the days by it (`attendance_request.py`
  `on_cancel`, `leave_application.py` `cancel_attendance`). **Loud** if HRMS changes such a field itself before the cancel.
  Re-check: approve a request, cancel it and a leave in the Desk
  (also with Cancel All), approve a leave over a holiday that has attendance, and amend a day a request made.
- **Payroll done (P24 review, v16.60.2):** `hr_writes.not_paid` reads `Salary Slip` with `LOCK IN SHARE MODE` (plain SQL, as our other
  locked reads: `employee`, `docstatus`, `start_date`, `end_date`). Relies on HRMS's index on `employee, start_date, end_date`
  (`salary_slip.py`, `on_doctype_update`), so it locks that employee's slips, drafts too, and the gap beside them: a new slip for that
  employee waits until HR's write ends. HRMS submits a payroll run in one transaction (`payroll_entry.py`,
  `submit_salary_slips_for_employees`), so HR's write waits for the whole run, up to the database's lock timeout. **Loud** if a column
  goes; slower and more waiting (**silent**) if the index goes.
- **HR's cancel of an approved day (P24, v16.60.2):** `attendance_exception.cancel_day` cancels the Attendance and, for half
  a day, inserts and submits a new Half Day, as the signed-in person, with `flags.field_service` for our guard. Relies on
  HRMS's HR User and HR Manager holding Create, Submit and Cancel on Attendance (`attendance.json`); on HRMS setting the
  other half of a Half Day without a leave to Absent (`attendance.py`, `check_leave_record`), which payroll then takes off;
  on Frappe (v16.63.1) letting a record that is not submittable keep a link to a cancelled one (`document.py`,
  `get_invalid_links`; `delete_doc.py`, `check_if_doc_is_linked`); and on payroll leaving out a day without attendance
  (`salary_slip.py`, `get_working_days_details`: Payroll Settings, based on Attendance, unmarked as Absent). Re-check: cancel one
  approved day as not there and one as half a day, then a trial salary slip. **Loud**, except the payroll settings (**silent**).
- **Upgrade:** **re-check** a leave approval (a full day and a half day) on test, and (switch on, test site only) a Present and a Half Day
  recorded from the phone on an exception: inserted, submitted, HR's own Attendance rules and our guard
  applied. **Loud** if HRMS changes how leave creates attendance or what an Attendance insert or submit checks.
  **Silent** if HRMS renames the tool's function or its arguments, or writes `half_day_status` another way: search HRMS
  for `half_day_status` and try both ways as an HR person who marked the worker that day (refused) and as another one (saved).
- **Checked against Frappe HR 16.62.1** (read, 1 January 2027): `check_leave_record`, `cancel_attendance`, `on_cancel` of the Attendance Request and
  the Employee Attendance Tool are the same. New: an Attendance Request and the list of unmarked days span at most 366 days, and a half day needs its
  date.
- **Tests:** `tests/test_custom_hr.py`, `tests/test_custom_hr_exception.py`, `custom_hr/integration_tests.py`
  (live site).

### HRMS-4 "Request response" button on Job Offer

- **What:** a `doctype_js` script reading `applicant_name`, `applicant_email`.
- **How:** `onboarding/hooks.py` loads `onboarding/client/request_response.js`, the
  same script as Purchase Order. The button shows only when a response rule for
  Job Offer is enabled.
- **Upgrade:** **re-check** the button on a Job Offer.
- **Checked against Frappe HR 16.62.1** (read, 1 January 2027): the form of the Job Offer is the same.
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
- **Checked against Frappe HR 16.62.1** (read, 1 January 2027): the pages under `/hrms` are served as before.

### HRMS-6 Personal and pay records: the person and the HR Head, no administrator

- **Since 27 December 2026** (owner; it replaces "and the admin" of decisions 13 and 26 below): `custom_hr/personal_*.py`, registered by
  `custom_hr/personal_hooks.py`. At every migrate Property Setters put the pay fields of Employee on permlevel 1 and the other personal ones on 2 (also
  `User.birth_date`); the rows of System Manager on every personal type (`personal_rules.TYPES`, read in Frappe HR and ERPNext 16.60.0) become rows
  of our role Owner Records; three roles Records Window ... get exactly read, write, create, submit and import. We wrap
  `frappe.desk.form.load.get_versions` and `get_attachments` (the form carries every old value), `File.is_downloadable`, Insights' data source
  (`Insights Data Source v3`, read again in 3.51.0) and `data_import.download_template` (it can carry records and asks only for read).
  Since the review of 27 December 2026 also (read in Frappe 16.63.1, ERPNext 16.62.0, Frappe HR 16.60.2): `frappe.utils.jinja.get_jenv`,
  `Database.sql` (only while a foreign text is rendered), `workflow.get_workflow_safe_globals`, `TemplatePage.render_template` and
  `desk.search.sanitize_searchfield` (`personal_templates.install`, once in a process; the fingerprints of the apps' own texts are kept in Redis per release, `remember`); mixins on Report, Employee and User; `clear_user_permissions` and
  `add_user_permissions`; ERPNext's `employee.create_user`, which writes `user_id` past every check (only HR Head, owner or server); HR Manager reads Email Queue, personal mails only. Frappe checks the level of a field in filters, `order_by` and `group_by`
  itself (`database/query.py`, `check_filter_field_permission`): look at it again, our guide relies on it.
  **Upgrade: re-check** each of these, new modules for Insights' list (`personal_rules.OPEN_MODULES`, also for texts and reports: `OPEN_TEXT`, `OPEN_REPORTS`), new personal types and fields, and the tests of the SOP [personal data](sop/personal-data.md), "Checks on the test site".
  **Silent** if a wrapped function moves: old values or files show again.
  **Checked against Frappe HR 16.62.1** (1 January 2027): yearly pay stays with the HR Head, and bank details stay at their level.
  `personal_data.setup` makes sure of both after every migrate (`_pay_level_closed`): only the HR Head, Owner Records and the window for pay have rights
  there. Frappe HR's own step for it (`hrms.patches.v16_0.restrict_employee_ctc`, since 16.62.0) never runs: `personal_data.pay_level_first`, before every
  migrate and at our install, puts `ctc` on that level, takes other roles' rights there away and writes the step's line into the Patch Log as done. **Re-check**
  that the step does nothing more than the level and the rights. `tools/new_site/pay_levels.py` watches the table of rights during the migrates, and signs in as an HR Exec, a manager and an employee and looks.
  Frappe HR's page with the profile now keeps to the levels for the person too: a person sees their own record whole there (`OwnRecord`) and corrects their own
  personal details (`pay_privacy.save_details`: while it runs, `OwnRecord.get_permlevel_access` adds the personal level for reading one's own record, never the
  pay level). A value that page would leave out is refused in words. Relies on `save_details` asking `doc.get_permlevel_access("read")`, `can_manage_employee` and
  `get_user_employee`. **Silent** if it asks another way: the corrected value is missing; `pay_levels.own_page` stops there.
  Rights `setup` gives at every migrate besides: leave ledger entries come from leave papers, HR User and HR Manager may write them as in Frappe HR, the role All
  reads them; the HR Head reads the mails about personal records; the owner's role links an employee to an account. Installing Frappe HR again needs a migrate after it.
  Since P403 also India Payroll (`TAX_PAPERS`, its rows of System Manager become Owner Records and the HR Head gets read, report, export and print; five fields on Employee), the roles of
  payment_integration_utils and razorpayx_integration (`PAYING`), and Frappe's `Access Log.page` on level 2 (`frappe.utils.print_format.report_to_pdf` keeps the whole report there). "New site"
  asks a real site with all our apps for every record type with such a field that an administrator reads, and stops at one nobody has looked at (`tools/new_site/records.py`, `REVIEWED`).
  Since the third review also: the arguments of every read Frappe gives a text (`personal_calls.SHAPES`: `model/qb_query.py` execute, `Database.get_value`, `exists`,
  `count`, `get_single_value`, `get_last_doc`; the forms of fields and filters in `database/query.py`) and the names of its other functions (`personal_templates._PLAIN`; a
  new one is not there until it is added): **re-check** both at every upgrade; `before_rename` on every record type (`model/rename_doc.py` rewrites links by a query); a mixin on Frappe HR's
  Employee Transfer (`on_submit` empties the old `user_id`, then inserts the new employee); ERPNext's reports with a party type (`personal_rules.OWED`; `accounts_receivable.py` takes
  every party type of the account type when none is given). Look for new reports and tools of that kind.


- **Who made a record is never written again** (27 December 2026; `custom_hr/record_maker.py`, every record type). Frappe (v16.63.1) refuses another `owner` or
  `creation` in a save, submit or change after the submit (`Document.validate_set_only_once`), but stores them as sent at a cancel (`frappe.client.save` with docstatus 2)
  and in the rows of a record, and compares the **sent** owner when it asks for rights (`permissions.get_doc_permissions`, `is_user_owner`). A permission hook and an event for `"*"` put the stored ones back. **Upgrade: re-check** that the hooks of `"*"`
  are still asked before those of the record type and before the owner is compared (`has_controller_permissions`, `reversed`), that `before_validate`, `before_cancel` and
  `before_update_after_submit` still run before `db_update`, and that `set_user_and_timestamp` still fills a new record itself. **Silent** if it breaks: whoever made a record could approve it.

- **What:** Frappe HR gives the Employee role read (and on several, write, create, submit or delete) on its pay
  records, filtered by User Permissions. ERPNext's Employee is a tree on `reports_to`, and a User Permission on one's
  own Employee also allows every record below it unless "hide descendants" is ticked (Frappe 16.60.2
  `permissions.has_user_permission` / `get_allowed_docs_for_doctype`). So a manager read the payslips of everyone
  reporting to them (found on the test site, 1 December 2026), and Frappe HR gives HR User every pay record. The owner
  decided (1 December 2026, decisions 13 and 26): pay records are seen only by the person, the HR Head (HR Manager) and
  the admin (System Manager; no more since 27 December 2026); nobody shares or assigns them to anyone else; a person still sees their own salary
  package and bank details.
- **How:** our hooks and settings; nothing of Frappe HR is patched. All in `custom_hr/pay_privacy.py`, registered by
  `custom_hr/pay_hooks.py`, which the root `hooks.py` loads whatever `cloud_features` says:
  - `permission_query_conditions` and `has_permission` for the pay records of Frappe HR v16.60.0 (doctype JSONs read
    at commit 1b2d7e0, 1 December 2026): Salary Slip, Salary Structure Assignment, Additional Salary, Employee Tax
    Exemption Declaration and Proof Submission, Employee Benefit Application, Claim and Ledger, Salary Withholding,
    Employee Incentive, Retention Bonus, Leave Encashment, Employee Promotion, Employee Other Income, Payroll
    Correction and Bank Details Change Request. For anyone but HR Manager, System Manager and Administrator, only
    records of their own Employee (`user_id`), for every kind of access. The hook answers True where it allows,
    because Frappe 16's `has_controller_permissions` treats any falsy answer as a refusal. Left out: Employee Advance
    and Overtime Slip (their Expense or Leave Approver, often the manager, must read them), Gratuity, Full and Final
    Statement and Arrear (HR roles only), Payroll Entry (no `employee` link).
  - DocShare and ToDo `validate`: a pay record is shared or assigned only to its person or the HR Head,
    never to everyone (Assign To and Assignment Rules make ToDos and share the record).
  - `override_whitelisted_methods`, each running the pay rule first and then the original function:
    - `hrms.payroll.doctype.salary_slip.salary_slip.make_salary_slip_from_timesheet` (it checks only read on the
      Timesheet);
    - Frappe HR's Employee Profile page (`hrms.hr.page.employee_profile.employee_profile`): `get_profile` and the six
      calls that answer its private part (`save_details`, `upload_document`, `review_document`, `request_document`,
      `remove_document`, `review_request`) drop the bank account and the bank change requests for anyone but the
      person, the HR Head and the admin; `get_bank_number` is refused for them. The page reads the bank fields with
      `frappe.db.get_value`, which no permission level stops;
    - Frappe HR's promotion form (`hrms.hr.doctype.employee_promotion.employee_promotion`, since 16.62.0): `get_current_salary`,
      `get_revised_salary_details` and `calculate_revised_base`;
    - `frappe.desk.notifications.get_open_count` for Employee: someone else's Employee record counts no pay records.
      The Employee dashboard itself is cached for everyone, so it is not changed.
  - DocShare, ToDo and Assignment Rule `validate`: no share or open assignment of a pay record to anyone but its
    person, the HR Head or the admin, never to everyone; an assignment rule over a pay doctype assigns only to the HR
    Head or the admin.
  - `after_migrate` (`pay_privacy.setup`, safe to run again):
    - Property Setters move the Employee fields `ctc`, `salary_mode`, `bank_name`, `bank_ac_no`, `iban` and
      `ifsc_code` to permlevel 1, and Custom DocPerm rows give HR Manager read and write at level 1;
    - shares of pay records made before the rule, to anyone it refuses, are deleted; open assignments to them are
      cancelled through Frappe's own assignment removal (so the record's list of assignees follows); assignment
      rules over pay doctypes that name them are disabled (counts logged, never names).
    The first custom rule on a doctype makes Frappe copy its standard permissions into Custom DocPerm, which from
    then on decides that doctype's permissions. Permission levels follow roles, not records, so a person reads their
    own values through `pay_privacy.my_pay_details`.
  - **What this changes for people** (owner, decision 26): HR User (the HR Exec) can neither set nor see the salary
    package, salary mode or bank fields of new or existing employees; cannot review Bank Details Change Requests or
    make Employee Promotions, Payroll Corrections or Additional Salaries (an advance's return included); the HR Head
    does. Frappe HR's own phone pages no longer show a person their own salary package or bank (our app's My HR
    does). An HR User's saved report views with pay columns stop working.
  - **Insights:** Insights shows the ERP's own tables to each reader with that reader's permissions, so these rules
    apply there too. But a chart or dashboard shared with "Everyone", and an alert, run with the permissions of the
    person who made them. So never share a chart, dashboard or alert built on pay records with "Everyone", or with a
    role other than the HR Head and the admin. Never connect Insights to the ERP database through a separate database
    connection: that connection applies none of these rules. (SOP field-roles.)
  - "Hide descendants" was not used: it would also hide the team's Employee records, leave and attendance.
- **Files:** `erpnext_drive_integrations/custom_hr/pay_privacy.py`, `custom_hr/pay_hooks.py`,
  `erpnext_drive_integrations/hooks.py`.
- **Upgrade:** **re-check**:
  - that Frappe still calls `permission_query_conditions` hooks with the user and the doctype and ANDs them with the
    user permissions (`model/db_query.get_permission_query_conditions`), and that a falsy `has_permission` refuses;
  - that DocShare, ToDo and Assignment Rule still run `validate`, and that the four wrapped calls keep their paths
    and signatures (and that Frappe HR's profile page still has the `private` part's `bank`, `bank_request` and
    `bank_decided`);
  - whether Frappe HR added pay doctypes the Employee role can read (compare its doctype permissions with
    PAY_DOCTYPES), or Employee pay fields (compare with EMPLOYEE_PAY_FIELDS);
  - that ERPNext's and Frappe HR's new Employee permissions reach the Custom DocPerm rows (a custom set no longer
    follows the standard one by itself).
  **Silent** if a hook stops being called: managers or HR User see pay again. Test on the test site with two made-up
  people, their manager, an HR User and the HR Head: each person lists and opens only their own slip and sees their
  own pay details; the manager and the HR User list only their own and are refused the others' (403), also through a
  share or an assignment; the HR Head lists all and an administrator none; the Employee form hides the pay fields from everyone but
  the HR Head and the admin.
- **Tests:** `tests/test_custom_hr_load_and_payslips.py` (offline; Frappe's side only on the test site).
### HRMS-7 Work from home on the Leave Application (P174)

- **What and why:** work from home is asked and decided with the leave application (P174, part of P172; owner,
  2 December 2026). Custom fields on Leave Application after `description` (`custom_wfh_section`,
  `custom_work_from_home`, `custom_wfh_from_date`, `custom_wfh_to_date`, `custom_wfh_column`,
  `custom_wfh_leave_only`, `custom_wfh_status`, `custom_wfh_decided_by`, `custom_wfh_decided_at`); document events on
  Leave Application (`validate`, `before_submit`, `on_submit`: a supervisor's entries on the leave's days flagged,
  `on_cancel`: those flags taken back) and on Attendance Request (`validate`: "Work From Home" refused for
  supervisors).
- **Relies on:** HRMS's approval being the submit with `status` Approved or Rejected (`on_submit` refuses Open and
  Cancelled); `leave_approver` on the application; the Employee's `leave_approver` and the Department's
  `leave_approvers` (Department Approver rows, `parentfield` `leave_approvers`) as the approvers on record; that
  `validate` runs before `before_submit` at a submit, also through a workflow; Attendance Request's `reason` value
  "Work From Home"; the Leave Application fields `half_day` and `half_day_date`.
- **How:** `custom_hr/work_from_home.py` (fields made by `custom_hr/setup.py` on every migrate), `custom_hr/hooks.py`.
- **Upgrade:** **re-check** on test: the anchor `description`, a leave application with work from home approved by the
  leave approver and refused for HR, an Attendance Request "Work From Home" for a supervisor. **Loud** if HRMS adds a
  way to approve a leave without a submit, or renames the approver fields.
- **Checked against Frappe HR 16.62.1** (read, 1 January 2027): the anchor and the fields of the Leave Application are the same.
- **Tests:** `tests/test_work_from_home.py`.

### HRMS-8 Leave from the phone on the Leave Application (P145, P237)

- **What and why:** the phone app asks for leave, reads and withdraws the person's own requests through our calls
  `leave_apply`, `leave_cancel` and `my_leave` (S-A on #225, 13 December 2026). No change to HRMS: the calls make and
  save Leave Applications as the signed-in person.
- **Relies on:** a draft Leave Application with status `Open` being how HRMS sends a request to the leave approver;
  a draft is withdrawn with Frappe's `discard` (docstatus 2, level-0 write only), and HRMS's `on_discard` sets its
  status `Cancelled` (an ordinary employee cannot write `status`: it is at permission level 1); with no approver
  sent, Frappe HR's own default (`get_leave_approver`: the Employee's, else the department's first leave approver),
  taken only when it is on record; Frappe HR's refusals as `ValidationError` and `PermissionError`; the fields `leave_type`, `from_date`,
  `to_date`, `half_day`, `half_day_date`, `description`, `leave_approver`, `total_leave_days`, `employee`, `company`;
  the Employee's `leave_approver`; the Employee role's permissions on its own Leave Application (create, read, write
  through the Employee user permission), set on the site.
- **How:** `custom_hr/leave.py`, `custom_hr/api.py`.
- **Upgrade:** **re-check** on test: apply, withdraw an open request, read the list, and a person who cannot see
  another's request, as an employee with no approver or HR role. **Loud** if `discard` no longer sets `Cancelled`
  (the call answers `leave_refused`), or HRMS renames those fields.
- **Checked against Frappe HR 16.62.1** (read, 1 January 2027): the calls and fields we use are the same. The calendar shows leaves of a department
  only as HR Settings says.
- **Tests:** `tests/test_custom_hr_leave.py`.

### HRMS-11 The approver's role on the two request doctypes (P291; #391, 17 December 2026)

- **What and why:** an approver on record without an HR role decides and cancels their own people's Compensatory Leave
  Requests and Attendance Requests (P283); HRMS gives Submit and Cancel there only to HR. Our role `Request Approver`
  gets read, write, submit and cancel on both (Custom DocPerm), scoped by User Permission rows on Employee
  (`applicable_for` each doctype, our read-only Check `custom_hr_approver_sync` on User Permission), kept in step with
  who is on record. No change to ERPNext or HRMS.
- **Relies on:** Frappe v16 `add_permission` / `update_permission_property` (Custom DocPerm copies the standard rows
  first); `Document._save` checking write and then submit or cancel, `Document.discard` checking write; User
  Permissions on a link field with `applicable_for` narrowing only that doctype and adding up with an "apply to all"
  row (`has_user_permission`, `get_allowed_docs_for_doctype`); the `Has Role` child of User; `frappe.enqueue` with
  `job_id` and `deduplicate`; HRMS v16.60.1 `AttendanceRequest.on_cancel` cancelling `Attendance` rows with
  `attendance_request` = the request and `docstatus` 1 (our `cancel_own_attendance` cancels them first for a role
  holder); `CompensatoryLeaveRequest.on_cancel` and both `on_submit`s writing with no permission check of the caller
  (`db_set`, `insert(ignore_permissions=True)`).
- **How:** `custom_hr/approver_role.py` (`install` at migrate, `sync` daily too, `changed` on Employee `on_update` and
  Department and User `on_update` / `on_trash` with `run` in the background, `cancel_own_attendance` on the Attendance
  Request's `before_cancel` after `decider_only_cancels`); `permission_query_conditions` and `has_permission` for the
  two doctypes limit a holder without HR or System Manager to their marked rows and own records (Frappe narrows by
  `applicable_for` rows only where some exist, and unions them with apply-to-all rows); on their people's requests
  `has_permission` allows only read, select, write, submit and cancel (`ON_PEOPLE`), whatever HRMS gives the role
  Employee there.
- **Upgrade:** **re-check** on test: a project manager who is someone's leave approver, without an HR role, sees only
  their people's and their own requests in the list, approves, rejects and cancels their people's ones (an Attendance
  Request's attendance cancelled too), and is refused their own; set someone else as approver and they lose the role
  and the rows. Compare HRMS's standard DocPerm rows of the two doctypes with their Custom DocPerm rows (made at the
  first `add_permission`, which Frappe then uses alone) and carry over any HRMS change. **Loud** if HRMS adds a permission check to its submit or cancel side effects (a role holder's
  approve or cancel is then refused). Our list condition and permission check limit the role whatever Frappe's User
  Permissions do; **silent** if Frappe stops calling `permission_query_conditions` or `has_permission` for them.
- **Checked against Frappe HR 16.62.1** (read, 1 January 2027): the rights on both types and their cancelling are the same.
- **Tests:** `tests/test_custom_hr_approver_role.py`, the P291 tests in `tests/test_custom_hr_hr_requests.py`.

### HRMS-10 HR's requests for other people from the phone (P283; Q6 on #383, 15 December 2026)

- **What and why:** HR makes a Compensatory Leave Request, an Attendance Request or a Shift Assignment for another
  employee from the key phone, as a draft another HR person submits or rejects (kept with Frappe's Discard, the reason
  a Comment); HR withdraws or cancels one (calls `hr_request_make`, `hr_request_decide`, `hr_request_cancel`,
  `hr_request_outcome`). The maker of a Compensatory Leave Request or an Attendance Request never submits it on any
  path; of a Shift Assignment, only when made on the phone. No change to ERPNext or HRMS: our calls run as the signed-in HR person, and one `doc_events`
  hook of our app.
- **Relies on:** the three doctypes being submittable, with no status workflow of their own (a draft is a request, a
  submit its approval, a deleted draft its rejection, Frappe's Cancel takes it back); their fields: Compensatory Leave
  Request `employee`, `leave_type`, `work_from_date`, `work_end_date`, `half_day`, `half_day_date`, `reason`;
  Attendance Request `employee`, `company`, `from_date`, `to_date`, `half_day`, `half_day_date`, `include_holidays`,
  `reason` (`On Duty` or `Work From Home`), `explanation`; Shift Assignment `employee`, `company`, `shift_type`,
  `start_date`, `end_date`, `status` (`Active`); `owner` (who made it); HRMS's own checks at the save and the submit
  (holidays worked and their attendance for compensatory leave, overlapping requests, the shift's limits), refused as
  `ValidationError` or `PermissionError`; the Salary Slip's `employee`, `docstatus`, `start_date`, `end_date`; Frappe's
  Activity Log (`reference_doctype`, `reference_name`, `subject`); HR Settings `allow_multiple_shift_assignments`
  (HRMS's `validate_same_date_multiple_shifts`; on: our duplicate rule leaves overlapping shifts to HRMS).
- **How:** `custom_hr/hr_requests.py`, the calls in `custom_hr/api.py`; `maker_never_submits` on the three doctypes'
  `before_submit` in `custom_hr/hooks.py` (every submit path calls `Document.submit`, so `before_submit` runs for the
  Desk's form, Frappe's bulk `submit_cancel_or_update_docs` and its job, `frappe.client.submit` and imports; Shift
  Assignments only with our Activity Log line `hr-phone: request made`); `submit_rules` on the Compensatory Leave
  Request's and Attendance Request's `before_submit`, `owner_only_edits` on their `validate` (Frappe's
  `get_doc_before_save`); the Version log (`ref_doctype`, `docname`, `owner`, `data` `changed`) and `modified_by` for
  who shaped a request; `frappe.has_permission` on the Employee; `DocumentLockedError` as the busy answer;
  `owner_only_edits` on the Shift Assignment's `validate` too; `get_doc_before_save` and `as_dict` at `before_submit`
  (a change carried by the submit itself); HRMS's Attendance Request `validate_shifts` filling `shift` only when empty (a set
  one changed counts), and Frappe running `before_validate` before the controller's `validate` (`shift_sent` marks a
  shift sent over an empty one in `doc.flags`); the Attendance Request's `include_holidays`, the Shift Assignment's `overtime_type` and
  `shift_location`. **Silent** if Frappe stops loading the document before save at a submit (every submit would then be
  judged unchanged). Relies on Frappe v16's `Document.discard`
  (draft only, Write permission, `before_discard` / `on_discard`, `docstatus` 2) and `Document.add_comment`.
- **Upgrade:** **re-check** on test: as HR make each kind for someone on the phone; the maker cannot submit it on the
  Desk (`raised_by_you`), another HR person can; a Compensatory Leave Request or Attendance Request made on the Desk
  cannot be submitted by its maker, also with the list's bulk Submit; a Desk-made shift and the Shift Assignment Tool
  work as before; a rejected request stays (discarded) with its Comment; a Shift Request's approval
  still makes and submits its Shift Assignment. **Loud** if Frappe drops `discard`, or HRMS adds a status workflow to these doctypes, renames those
  fields or `allow_multiple_shift_assignments`, or approves one without a submit.
- **Checked against Frappe HR 16.62.1** (read, 1 January 2027): the fields and the saving are the same; the two new limits of HRMS-3 hold for HR too.
- **Tests:** `tests/test_custom_hr_hr_requests.py`.

### HRMS-9 One mobile and one mail per person, and the maker of a leave never approves it (#383, 15 December 2026)

- **What and why:** the MD's rule "no duplication allowed" (Q13 on #383): a person is matched and their number
  verified by the Employee's mobile, so one number belongs to one person on every path; and the person who made a
  leave for someone else (HR on their behalf) never approves it (Q11), on the Desk as on the phone. No change to
  ERPNext or HRMS: two `doc_events` hooks of our app.
- **Relies on:** the Employee field `cell_number` and `status` (`Active`); Frappe's `Document.has_value_changed`
  (compared with the document before the save; a new document counts as changed); the Leave Application's `owner`
  (who made it), `employee`, `status` (`Approved`) and the Employee's `user_id`; HRMS approving a leave by saving it
  with status Approved and submitting it (`validate`, then `before_submit`).
- **How:** `custom_hr/hr_writes.py` (`one_number_one_person` and `tell_contact_changed` on Employee `validate`:
  a taken mobile or personal mail refused, a change mailed to the old addresses through Frappe's `sendmail`;
  `maker_never_approves` on Leave Application `validate` and `before_submit`; `not_their_approver` on Leave
  Application `validate`: a new leave whose `leave_approver` is the one making it for someone else;
  the second-approver rule, with our custom fields `custom_waits_second_approver` and `custom_second_approver_pending`
  (made at migrate): `carry_second_mark` on Leave Allocation `before_insert` (an amendment keeps the mark),
  `keep_second_mark` on `validate`, `second_approver_only` on `before_submit` (sets a request flag for that
  allocation's own ledger entries) and `submitted` on `on_submit` (clears it), `comp_off_starts` / `comp_off_done` on
  Compensatory Leave Request `before_submit` / `on_submit` (HRMS's `create_additional_leave_ledger_entry` marks
  nothing on the entry), `ledger_rule` on Leave Ledger Entry `before_insert`, the one place every way of giving
  days passes (HRMS writes a ledger entry for a submit, for `allocate_leaves_manually`, which itself saves with
  `db_set`, for an update after submit, and for a Leave Adjustment, `transaction_type` "Leave Adjustment" with its
  allocation in `leave_allocation`), and `refresh_pending` on its `after_insert` (the employee's drafts counted
  again, deferred with `frappe.enqueue(..., enqueue_after_commit=True)` to `recount_drafts`); `assignment_rule` /
  `assignment_done` on Leave Policy Assignment `before_submit` / `on_submit` (HRMS makes and submits the allocations,
  with `leave_policy_assignment` set, inside the assignment's `on_submit`; the Leave Control Panel submits
  assignments or makes allocations; the earned-leave scheduler `allocate_earned_leaves` adds entries with
  `create_additional_leave_ledger_entry` as Administrator); HRMS's `get_carry_forwarded_leaves` (an
  assignment's projection) and the Leave Type's `is_carry_forward`; the Leave Policy Detail's
  `annual_allocation`; the Earned Leave Schedule rows (`parent`, `number_of_leaves`, `attempted`, `failed`,
  `is_allocated`) and the Leave
  Type's `is_earned_leave` (earned leave still to come); the allocation's `leave_policy_assignment`, `leave_policy` and
  `earned_leave_schedule` (`assignment_links` on Leave Allocation `before_insert` and `validate`; tried on the test
  ERPNext); `assignment_draft` on Leave Policy Assignment `validate`; HRMS's `retry_failed_allocations` (recognised by the
  form's `run_doc_method` request with `method` `retry_failed_allocations`; passes while given + entry + rows not
  attempted stay within all the schedule rows; the same retry through the API v2 document-method route has another
  request shape and stays refused above the setting, on purpose: retry from the form); every counted row is read with
  `LOCK IN SHARE MODE` after the employee's lock, in plain SQL because Frappe 16's `get_all` has no `for_update`
  (**Loud** if a table or column is renamed); a document method call (`run_doc_method` with `docs`) builds the allocation from the
  browser's copy, so `ledger_rule` compares the entry's `employee` and `leave_type` with the stored allocation (tried
  on the test ERPNext with `allocate_leaves_manually`); the Leave Control Panel's `allocate_leave` request (`dt` / `docs`) for its own
  sentence; every positive entry counts, whatever its type; the employee's row is locked
  (`SELECT ... FOR UPDATE`) before counting, after the allocation's own row (Frappe's order); a clash at the
  same moment reaches the Desk as "This employee's leave changed at the same moment. Try again." and stays a server
  error on the phone's calls (it resends by itself); the background recount locks each draft's row, never the Employee, in the job's one transaction; a deadlock
  or a lock wait timeout is still possible (two requests at once, MariaDB's snapshot isolation) and is handled by a
  rollback: the Desk shows that sentence, the phone (`X-App-Version`) answers busy or resends, and the recount queues
  itself again, at most twice; never during a migration, a patch or an install (it re-raises); Frappe 16 lets an update
  write `owner` without a Version, so the maker check also reads the stored `owner` and `modified_by`, the Version
  rows (`ref_doctype`, `docname`, `owner`) and our Activity Log line (`reference_doctype`, `reference_name`, `user`),
  and a draft's `owner` change is refused; a rejected draft is
  kept with Frappe's `Document.discard` (v16: `docstatus` 2 by `db_set`, `before_discard` / `on_discard` hooks; Leave
  Allocation has none) and a Comment; relying on the ledger entry's
  `transaction_type`,
  `transaction_name`, `employee`, `leave_type`, `from_date`, `to_date`, `leaves` and `docstatus`, HRMS deleting a
  cancelled allocation's entries, the allocation's `new_leaves_allocated`, `unused_leaves`, `from_date`, `to_date`,
  and a draft allocation being deletable), registered in
  `custom_hr/hooks.py`. Also relies on `Document.get_doc_before_save`, `is_new`, the Employee's `personal_email` and
  `company_email`, and the User's `email`.
- **Upgrade:** **re-check** on test: save an Employee with another active employee's mobile on the Desk (refused
  `mobile_taken`); as HR, make a leave for someone and try to approve it on the Desk (refused `raised_by_you`); with
  the setting on, a phone allocation above it cannot be submitted or topped up with "Allocate leaves" by its maker,
  and a Leave Policy Assignment still makes and submits its allocations; "Allocate leaves" above the setting is
  refused for every HR manager, and so is a Leave Adjustment (Allocate) above it; a Desk allocation above the
  setting waits for a second HR manager (and shows on the phone's list); a Compensatory Leave Request still adds its
  days. **Loud** if HRMS renames the Leave Adjustment's `leave_allocation` (its entries are then refused
  `not_found`). The deploy order: migrate before
  the setting is raised above 0; until migrate makes the two fields, the ledger refuses only entries above the setting
  (`second_approver_not_ready`) and lets everything else through. **Loud** if HRMS stops writing a Leave Ledger Entry
  for each allocation and top-up, or renames its `transaction_type`, `transaction_name` or `leaves`. **Silent** if
  HRMS starts keeping a cancelled allocation's ledger entries (they would be counted: safe side) or writes a
  Compensatory Leave Request's days outside its submit (they would be refused).
  **Loud** if HRMS renames those fields or approves a leave without saving its status.
- **Checked against Frappe HR 16.62.1** (read, 1 January 2027): a month's earned leave is no longer rounded before it is given, so our two comparisons
  allow for the tail of a sum (`hr_writes.TAIL`). `retry_failed_allocations`, the schedule's fields and the ledger's are the same.
- **Tests:** `tests/test_custom_hr_hr_writes.py`.

### HRMS-12 The company's holidays open Personal on the thin clients (P236)

- **What and why:** "Also on company holidays" reads the company's holidays (owner, 28 December 2026).
- **How:** read only, `thinclient_sessions/free_time.py`: submitted `Holiday List Assignment` rows (`assigned_to`, `applicable_for`
  Company, `holiday_list`, `from_date`), else `Company.default_holiday_list`; `Holiday` (`holiday_date`, `is_half_day`) and
  `Holiday List.to_date`. Before the first assignment its list counts, as in HRMS's `holiday_list.py`.
- **Made against:** ERPNext v16.62.0, HRMS v16.60.2.
- **Upgrade:** **re-check** these names. A renamed field is one line an hour in the Error Log, and holidays count as ordinary days.
- **Checked against ERPNext 16.64.2, Frappe HR 16.62.1** (read, 1 January 2027): the names are the same.
- **Tests:** `tests/test_thinclient_sessions.py` (`CompanyHolidays`, with stand-ins).

### HRMS-13 Approval routes on Leave Application, Expense Claim and Shift Request (P118)

- **What and why:** three Frappe Workflows, made switched off by a command, so these requests can be decided in the app (owner, 29 December 2026).
- **How:** `custom_hr/approval_route_rules.py` (the routes), `custom_hr/approval_routes.py`, `custom_hr/approval_route_hooks.py` (`doc_events` and
  `extend_doctype_class`).
- **Relies on, in HRMS:** `leave_approver`, `expense_approver`, `approver`; `status` (Leave Application, Shift Request) and `approval_status` with their values;
  `on_submit` refusing an undecided one; `PWANotificationsMixin.notify_approver` and `LeaveApplication.notify_leave_approver` as the only messages to the
  approver; `share_doc_with_approver` sharing to read and submit, and
  taking the share of the approver before away with the rights of whoever saves (only a System Manager has them on a share, so an HR
  Manager could not enter another approver; while the route is on we take it away first); Department Approver's tables `leave_approvers`, `expense_approvers`, `shift_request_approver`;
  `is_paid` on the claim; `total_claimed_amount`, `total_sanctioned_amount` and the lines' `amount`, `sanctioned_amount`, with 0 granted on a rejected claim;
  `grand_total` as granted and `total_taxes_and_charges` less `total_advance_amount`, and as the amount booked as owed; a tax with a `rate` worked out at every save.
- **Relies on, in Frappe:** `validate_workflow` checking a step on every save; a workflow state's `update_field` and `update_value`; a condition's safe
  names; `frappe.share.add_docshare`; saving a Workflow fills the state of older documents by their status (switching on then puts them right).
- **Workaround (a claim with an advance cannot be rejected):** `ExpenseClaim.calculate_total_amount` sets every granted amount to 0 when the claim is Rejected, and
  `validate_total_advance_amount` then refuses it ("Total advance amount cannot be greater than total sanctioned amount"). `OneNotice.validate_total_advance_amount`
  skips that check for a draft with the status Rejected while the route is on. **Upstream:** to be reported to frappe/hrms, not posted yet. **Retire** once HRMS lets it be rejected.
- **Relies on, for that:** the names `validate_total_advance_amount(precision)`, `round_floats_in`, `set_base_fields_amount`.
- **Made against:** Frappe v16.63.1, HRMS v16.60.2. Switching off calls HRMS's `share_doc_with_approver` again.
- **Upgrade:** **re-check** (the "New site" workflow tries every step on a real site). **Quiet** if HRMS renames its two notices: the approver is told twice.
- **Checked against Frappe HR 16.62.1** (read, 1 January 2027): the two notices and `share_doc_with_approver` are the same. New: a claim without an
  approver is refused when HR Settings says one is needed; the self-service account type no longer submits, cancels or amends a Shift Request.
- **Tests:** `tests/test_approval_routes.py`, `tools/new_site/routes.py`.

### HRMS-14 The daily attendance closing on Attendance (P416)

- **What and why:** HR enters a missing day from our list, as Frappe HR's own Attendance (owner, 29 December 2026).
- **How:** `custom_hr/attendance_closing.py`; three read-only fields on Attendance at permission level 1 (`custom_entered_by_hr`, `custom_entry_reason`, `custom_closing_row`; `custom_hr/setup.py`), read by HR User and HR Manager through Custom DocPerm, which copies
  HRMS's own rules for Attendance: **compare them at an upgrade**; the own-attendance rule in `custom_hr/guards.py`; `doc_events` on
  Attendance (submit, cancel) and Leave Application (cancel).
- **When:** the list in the morning after the day (9:00) and the HR Head at noon, both settings (owner, 30 December 2026); the shifts' end times come from Shift Type.
- **Relies on:** Attendance's `status` with Present, Half Day, Absent, On Leave and Work From Home, `leave_application`, one submitted Attendance per person and day, and
  Attendance changing the status when an approved leave covers the day (we refuse then); Leave Application's `half_day`, `half_day_date`, `status`; `get_holiday_list_for_employee(employee,
  raise_exception, as_on)` in ERPNext and `Holiday.holiday_date`; Employee's `relieving_date`; Attendance Request's `from_date`, `to_date` and drafts;
  Frappe's change history of our Field Site (Version `data`: `added`, `removed`, `row_changed`), which tells who was on the member list that day.
- **Made against:** Frappe v16.63.1, ERPNext v16.62.0, HRMS v16.60.2.
- **Upgrade:** **re-check** (the "New site" workflow tries every step on a real site). **Quiet** if the holiday lookup changes: days off would be listed, or missing people not; and if the form of the change history changes, or it is deleted early: somebody taken off a list that day.
- **Checked against ERPNext 16.64.2, Frappe HR 16.62.1** (read, 1 January 2027): `get_holiday_list_for_employee` and HRMS's rules for Attendance are
  the same.
- **Tests:** `tests/test_attendance_closing.py`, `tools/new_site/closing.py`.

## India Compliance

Made against: v16.11.1 (`6898239`). **Upgrade to v16.11.3 (`fe3a98e`, P188, with the December batch): both entries to re-check on the test site; this line changes to v16.11.3 once they pass.**

### INDIA-COMPLIANCE-1 Private GSTIN lookup function (high priority)

- **What:** imports the underscore-private
  `india_compliance.gst_india.utils.gstin_info._get_gstin_info` and reads its result
  keys.
- **How:** `erpnext_drive_integrations/onboarding/vendor.py`.
- **Upgrade:** **re-check.** **Silent:** a change shows only "GST lookup is not
  available". The live lookup has never been accepted (no API secret,
  `docs/retained.md`).
- **Checked against India Compliance 16.14.0** (read, 1 January 2027): the function, its arguments and the keys of its answer are the same.
  It asks the service at a new address; answers stored before the upgrade are not found again, so the first lookup of each number asks anew.
- **Tests:** `tests/onboarding/test_onboarding.py` (faked).

### INDIA-COMPLIANCE-2 India Compliance fields on Supplier and Address

- **What:** records are created with `gstin` and `gst_category`; our fields are
  anchored after Supplier `pan`.
- **How:** `onboarding/kyc.py`, `onboarding/setup.py`.
- **Upgrade:** **re-check.**
- **Checked against India Compliance 16.14.0** (read, 1 January 2027): the fields are there.

## Chat (Synapse and the Matrix Authentication Service)

Made against: Synapse v1.166.0, Matrix Authentication Service v1.30.0. Both run unmodified; everything here is
configuration we write (`integrations/chat/configure.py`).

**Moved to Synapse v1.167.1 and MAS v1.31.1 and re-checked on the test site (security round, 20 December 2026).** The
test chat stack ran the new images with everything else unchanged (the same Coolify definition apart from the three
image lines and the template mount). Results per entry: CHAT-1 re-checked (no new account, registration or login
option in either release's notes; a person registered in MAS for the check got a token Synapse accepted through the
delegation, sent and received messages, and the token was refused once the person was deactivated); CHAT-2
re-checked (a room asked for with encryption was made without it, switching a room to encryption answered 403; the
federation version, key and server addresses still answer 404 and no federation listener runs); CHAT-3 re-checked
(old-style login 404, legacy SSO login 404, admin paths not routed); CHAT-4 re-checked (the bot signs in, an
invitation to a person on this server was accepted automatically, `auto_accept_invites` unchanged); CHAT-5, -6 not
affected (Sygnal unchanged); CHAT-7, -8 not affected (Element Web unchanged; the chat screen answers 200); CHAT-9
re-checked (registration 403 at the proxy, compat login 404, both our clients reach the sign-in page, an unknown
redirect address 400; MAS 1.31.1 now also refuses a private-scheme redirect without a dot, and ours has one);
CHAT-10 **re-applied** (below); CHAT-11 re-checked (transports and discovery file unchanged, `livekit` only; a ticket
for a call room issued by our token service; Synapse now also advertises `org.matrix.msc4195.stable` and serves its
own MSC4195 token address, which issues tickets only for other servers' call servers and is not used by our apps);
CHAT-12, -13 not tried live (no change to the client interface they use in either changelog); CHAT-14 re-checked (a
clean upload 200, the EICAR test file 400).

### CHAT-1 Sign-in delegated to the authentication service, which uses only the sign-in service

- **What and why:** Synapse's `matrix_authentication_service` block; passwords and registration off on both sides;
  one upstream OAuth2 provider; people cannot change name or mail address or deactivate their account. One passkey
  sign-in for everything (P73).
- **How:** `integrations/chat/configure.py` (`homeserver`, `mas`), `deployment/stacks/chat.compose.json`.
- **Since P198:** `on_backchannel_logout: logout_all`: a logout message signed by the sign-in service ends the browser's sign-in and the tokens
  given through it. Read in MAS 1.31.1's source (`upstream_oauth2/backchannel_logout.rs`): `sub` alone means every sign-in of the person.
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
- **Element Web 1.12.38 (31 December 2026):** still reads `io.element.e2ee` (its source, `WellKnownUtils.ts`). Nothing to do.
- **Tests:** `tests/test_chat_stack.py`.

### CHAT-4 The business system's bot; invitations accepted automatically

- **What and why:** an application service registration (`bridge.yaml`) for one user, `@erp`, with the aliases
  `#site-…`, `#team-…`, `#notices-…`, `#space-…`, `#room-…` and (P178) `#outside-…`, and no call-back address; `auto_accept_invites` for invitations from this server. The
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
- **Element Web 1.12.38 (31 December 2026), re-checked:** same kind of image (Alpine 3.24, nginx, same start script and health check). No
  setting of ours is renamed. The new, larger link preview in the message field stays away through our `UIFeature.urlPreviews: false`. Addresses the pages
  really call: see the workflows "Real Element" and "Real call".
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
  Ctrl+K shortcut for its search window, the room's file field beside its message box (`.mx_MessageComposer ~ input[type="file"]`), the settings `fontSizeDelta`, `theme` and
  `use_system_theme`, and the translation keys `composer|placeholder`, `composer|placeholder_reply`,
  `composer|placeholder_thread`.
- **Ctrl+Shift+U (P198):** Element 1.12.38 lists this key as "Upload a file" and sends `upload_file`, but nothing in it listens. The module opens the
  paperclip's file field, whatever Element's language. **Upgrade: re-check** the key; **silent** if that field moves. Retire once Element's key works.
- **The Desk's tabs (P369):** the module shows one project or one room and tells the Desk the projects, rooms and unread counts. It goes to a room by Element's own
  address (`#/room/…`) and leaves drafts and a running call to Element. Element folds the left pane while a call is open and unfolds it afterwards. **Upgrade: re-check** with
  `integrations/chat/tabs-test/trial.py` (passed on 1.12.36 and 1.12.38 on 28 December 2026, with a stand-in chat server).
- **The Desk's colour theme (P198):** the module sets the variables `--cpd-color-*` of Element's design tokens (11.3.0 read) on `body`, with
  `!important`; critical, success and info colours stay. **Upgrade: re-check** the room list, a room and a dialog in light and dark. **Silent** if a variable is renamed: that part then keeps upstream's
  colour. Test: `tests/test_desk_colours.py` (values and names; no upstream page).
- **The window of an incoming call (owner, 31 December 2026):** the module hid all of Element's pop-ups (`mx_ToastContainer`), so a computer rang for up to 90 seconds
  with nothing to press. The pop-up is now hidden only while it holds no `mx_IncomingCallToast`. Element shows one at a time, the highest priority first: a call has 100, every other one less (read in
  1.12.38; only Element's older kind of call also has 100, and `use_exclusively` puts Element Call in its place). Hidden in the window: the technical address and the line of who is in the call (the last part of
  `mx_IncomingCallToast_AvatarWithDetails`), "Expand" (`mx_IncomingCallToast_expandButton`) and the edge that shows that more pop-ups wait (`mx_ToastContainer_stacked`). "Join with video" starts on in Element, without a
  setting; the module presses it once, before the window is painted. Element's setting `user_notice` makes a pop-up of priority 100 too; we don't set it: whoever does must look at it again, for it could stand before a call.
  The window is at most 360 pixels wide and the name is cut and isolated (`unicode-bidi`) by our style. **Upgrade: re-check** with `integrations/chat/call-test/two_people.py` and `integrations/chat/tabs-test/trial.py`. **Loud** there; without them **silent**: a renamed switch
  starts the camera at Join, a renamed class hides the window or shows the address. Retire the switch's part once Element has a setting.
- **A call is told to the Desk (owner, 31 December 2026):** the module reads Element's list of pop-ups (`window.mxToastStore`: `getToasts`, `dismissToast`, its event `update`; keys that begin with `call_`, priority 100), so
  whatever Element does not ring for is not told. Element does not ring again after its page is loaded again: such a call is looked for once, by the event `org.matrix.msc4075.rtc.notification` and the person's own push rules.
  Join sends Element's `view_room` with `view_call`, `skipLobby` and `voiceOnly` (camera off); Decline presses Element's button or calls `sendRtcDecline`.
  In a chat between two people the window names the person who calls, as the Desk's box does (`callName`, `nameTheCaller`: the text of `.mx_IncomingCallToast_AvatarWithDetails>:last-child>:first-child`), and shows no picture. **Upgrade: re-check** with the same two trials. **Silent** without them.
- **Two faults of Element that calls meet (31 December 2026, 1.12.38), worked round in the module:** (1) the ring of a call that came and went before the person's first click starts together with the next call's ring, and goes on when that call is over too
  (`LegacyCallHandler.play` waits for `AudioContext.resume()`, and `pause` finds nothing to stop); the module lets a looping sound go on only while the window on top rings. (2) A call shown in its room covers the window of another
  incoming call (`#mx_PersistedElement_container` lies above `#matrixchat`), so Decline can't be pressed; the module shows that window in the browser's top layer. Posted upstream: the first as [element-web#36447](https://github.com/element-hq/element-web/issues/36447), the second as a comment on [element-web#36440](https://github.com/element-hq/element-web/issues/36440#issuecomment-8262262407), with an open repair, #36441. **Retire at the first Element release that holds #36441:** `aboveTheCall` in the module goes. **Upgrade: re-check** both in
  `integrations/chat/call-test/two_people.py`; retire each once Element has mended it.
- **The Desk's text size (repaired 31 December 2026):** the module set `baseFontSizeV2`, which Element had already dropped before 1.12.36:
  the Desk's smaller or larger text did nothing in Chat, and nobody was told. Element's setting is now `fontSizeDelta`, the pixels more or less than the browser's own
  size (-2, 0, +2). The trial of the tabs now measures the size and the mode in the real page.
- **Made against:** Element Web 1.12.38 (image pinned in `deployment/stacks/chat.compose.json`), plug-in interface
  2.7.0. **Re-checked 31 December 2026** against 1.12.36: every class name, published object, translation key and colour variable the module
  uses is in both; `mx_SpaceCreateMenu` alone is in neither (only its frame, which the module names too).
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
- **The phone app's return address (P147; owner, 6 December 2026, C2 on #225):** the app's client lists one
  redirect URI, the https address `https://<ERP host>/chat-signed-in` (`APP_REDIRECT`; `configure.py`
  refuses anything else, a private scheme included). MAS compares it exactly. The app reads this return inside its own
  sign-in (P392; until then a verified App Link opened the app for it). The ERP serves the browser page for it (P148), so MAS itself serves nothing new.
- **How:** `integrations/chat/configure.py` (`mas`: `clients`, `APP_REDIRECT`, the listener's resources without `compat`,
  `oauth.device_code_grant_enabled`), `integrations/chat/element-config.json` (`oidc_static_clients`),
  `tools/prepare_ingress.py` (`chat-auth-registration`).
- **Made against:** Matrix Authentication Service 1.30.0, Element Web 1.12.38 (`oidc_static_clients` and `no_universal_links` read in its files,
  31 December 2026; a sign-in through the sign-in service is tried on the test site only).
- **Upgrade:** **re-check:** **silent** if MAS adds another way for a client to appear (a new registration path or
  a setting that turns one on). **Loud for people** if Element stops honouring `oidc_static_clients` (it would try to
  register and be refused) or changes the address it returns to after sign-in (today its own address with
  `?no_universal_links=true`; MAS then answers "redirect_uri is not allowed for this client"). Clients registered before this change stay in MAS's database until
  they are removed. **Loud for the app** if MAS stops accepting an https redirect URI for a public client, or starts
  matching it loosely (re-check that only the exact address is accepted).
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
- **The phone app reads this page itself (P392, 24 December 2026):** it walks the chat sign-in without a browser, so the
  page's script does not run there. The app posts the page's own Continue form, once, and only when the page is at
  `/consent/<id>` on the chat sign-in host, carries this attempt's state in its cancel link and this person's chat name,
  and has exactly one form `cloud-continue` (a POST with no address of its own) with one hidden field, `csrf`; then it
  accepts only a 303 to its return address (`mobile-native`: core `AuthFlow.consentCsrf`, app `KeyFlow`). Anything else
  ends the round with "Chat could not be opened. Tap Sign in to chat to try again."; the ERP sign-in stays.
- **How:** `integrations/chat/mas-templates/` (the image's 49 template files, identical to the v1.30.0 release's
  `templates/`, plus our change), `integrations/chat/mas-templates-base.json` (the image, and the checksum of every
  upstream file), `integrations/chat/configure.py` (`templates.path`, `skip_confirmation`),
  `deployment/stacks/chat.compose.json` (`mas`, mount `chat_mas_0` at `/cloud-templates`).
- **Made against:** Matrix Authentication Service 1.30.0 (image pinned in `deployment/stacks/chat.compose.json`).
  **Re-applied for 1.31.1 (20 December 2026):** the 49 files taken again from the 1.31.1 image (identical to the
  v1.31.1 release's `templates/`; 30 files changed upstream, mostly page titles, `pages/consent.html` included), our
  change made again in the new consent page, unchanged; `mas-cli templates check` renders every template in every
  language on the test site; the proxy still replaces MAS's headers (`X-Frame-Options: DENY` from MAS, our
  `frame-ancestors` outside).
- **Upgrade:** **re-apply every MAS upgrade.** **Loud:** `tests/test_chat_mas_templates.py` fails when the MAS
  image pin changes, and when any copied file differs from the recorded upstream checksum; MAS refuses to start if
  a template it needs is missing. To redo: copy `/usr/local/share/mas-cli/templates` from the new image, make the
  same change in `pages/consent.html`, update the base record. **Re-check the consent page for the phone app too:** the
  form, its `csrf` field, the chat name and the cancel link's state, which the app reads.
  `tests/test_chat_mas_templates.py` (`test_the_app_reads_the_pinned_consent_form`) is the check: it fails when
  these parts of the template and of the app's sample page (`mobile-native/core/src/test/resources/consent-page.html`)
  differ. A changed page then needs a new app build on the phones before the new MAS, and
  that build must read both pages, the old one and the new one: phones and server do not change at the same moment.
  **Silent** if MAS changes the
  page's address or its answer to the form (303): sign in to chat on a test phone. **Silent** if MAS renames the consent
  form or the client's field in the template. **Retire** when MAS lets trusted clients skip consent (#6199): remove the copy,
  the mount and `templates.path`.
- **Tests:** `tests/test_chat_mas_templates.py`; live: a fresh sign-in inside the Desk frame shows neither page,
  and a chat sign-in in the phone app ends in Chat.

### CHAT-11 Calls: Element Call with our own call server (LiveKit) and its token service (P140)

- **What and why (owner, 1 December 2026):** voice and video calls with screen sharing in chat, on our own call
  server. A switch for the administrator (`CI_CHAT_CONFIGURE_CALLS`, off by default). **Since 25 December 2026 (owner) only
  over the private network**; ~~reachable both over the tailnet or the office network and from anywhere through a relay on
  port 443~~.
- **How:**
  - `integrations/chat/configure.py`: Synapse names the call server (`matrix_rtc`, type `livekit` with
    `livekit_service_url`; the same in the client discovery file as `org.matrix.msc4143.rtc_foci`), turns on
    `msc4143_enabled`, delayed events (`max_event_delay_duration`) and their rate limits, serves the `openid`
    resource and `/.well-known/matrix/server` (lk-jwt-service checks a person's OpenID token there; other servers
    stay refused). It also writes the call server's file (`livekit.yaml`) and, since 22 December 2026, the token
    service's application-service registration (`call-auth.yaml` for Synapse, the same file as
    `/call-auth-config/registration.yaml` for the token service; below).
  - `deployment/stacks/chat.compose.json`: `call` (LiveKit, **host network**, so its media port is on the
    server's own private network address; started by our `start.sh` and watched by our `check.sh`, below) and `call-auth` (lk-jwt-service, only our server's people
    may start a call), compose profile `calls`. Its plain signalling port (7880) listens only on the host's address on
    Docker's default bridge (`bind_addresses`, `CI_CHAT_CONFIGURE_CALL_SIGNAL_ADDRESS`), where the proxy reaches it,
    not on the office network or the tailnet (2 December 2026).
  - `integrations/chat/element-config.json`: `UIFeature.voip` and `UIFeature.widgets` on (Element hides the call
    buttons in rooms of more than two people without widgets), `element_call.use_exclusively`.
  - `tools/prepare_ingress.py`: the call host's `/livekit/jwt/` and `/livekit/sfu/`. Sound and pictures never pass the
    proxy.
  - The bot's room rules allow `org.matrix.msc3401.call.member` at the members' level (new rooms, and older rooms
    at the next sync); the Desk's chat frame may use camera, microphone and screen sharing.
- **Against:** Element Web 1.12.38 (Element Call 0.30.2 inside) since 31 December 2026 (below); before it Synapse 1.166.0, Element Web 1.12.36 (Element Call 0.28.2), LiveKit 1.13.11,
  lk-jwt-service 0.10.0; the membership check against Synapse 1.167.1 and lk-jwt-service 0.11.0; LiveKit 1.14.0 since
  22 December 2026 (below).
- **LiveKit 1.13.11 -> 1.14.0** (owner, 22 December 2026, "go, upgrade livekit to 1.14.0 in #504"): 1.14.0 fixes
  security issues (livekit/livekit#5335; among them the embedded TURN server we use relaying to broadcast and loopback
  addresses, clients choosing their own identity with `publish=`, webhooks without a timeout, data blobs without access
  control) and recommends upgrading from 1.13.11. Same image variant (Alpine 3.24, busybox `wget` for our health check;
  `Dockerfile` differs only in the Go and Alpine patch versions). No setting of ours renamed or removed; the new limits'
  defaults are kept (`turn.per_user_relay_allocation_limit` 24, `turn.per_allocation_permission_limit` 32, webhook
  attempts time out after 10 s). Storing a LiveKit data blob now needs `canUpdateOwnMetadata`, which lk-jwt-service
  does not grant: **re-check** at the first real call that Element Call does not rely on data blobs.
- **Element Call 0.28.2 -> 0.30.2** (inside Element Web 1.12.38, 31 December 2026; read in its source and lk-jwt-service's):
  - **The ticket now comes through the chat server.** Our entry has both `url` and `livekit_service_url`. 0.28.2 asked the token service at the call host; 0.30.2
    asks Synapse (`/_matrix/client/unstable/io.element.msc4195/rtc/livekit/get_token`), which passes it on (MSC4512). It turns to the call host only
    where Synapse does not know the request; any other refusal ends the call. Old and new pages meet in the same call
    (tried 31 December 2026 on GitHub with 1.12.36 and 1.12.38, whichever starts: sound, picture, shared screen).
    Both proofs stand in runs that are red as a whole, for other reasons:
    - The old page starts, the new one joins: "Real call" run 52968581183, second job, all green. Its first job has two old pages, which do not take their
      ticket through the chat server, and the trial asks for that.
    - The new page starts, the old one joins: run 52969464509, second job. Its four red lines come after the token service's restart in a call between two,
      where one hanging up ends the call for both. The trial expected otherwise; the job with two new pages fails in the same four lines.
  - **New condition:** the token service's `LIVEKIT_URL` (`CI_CHAT_CALL_AUTH_LIVEKIT_URL`) must be, letter for letter, the `url` Synapse names
    (`wss://<call host>/livekit/sfu`, without a slash at the end). Otherwise the token service answers 400 and **no call starts**. Before, it did not matter. So
    `tools/prepare_runtime.py` (`check_call_public`) makes it from `CI_CHAT_CONFIGURE_CALL_URL`, whatever a profile says.
  - **The "has left" message** is now always handed to the token service, with a delay of one hour instead of 18 seconds. The token service sends it when the
    person's connection to the call server ends. If that failed, somebody whose browser vanished would stand in the call for up to an hour.
  - **A restart of the token service** makes it forget these messages, which it keeps in memory only. The page renews its own every 5 minutes as well, so nobody
    in the call is thrown out (read in Element Call's source; the trial watches for less than a minute). It can keep them in a Redis (`LIVEKIT_REDIS_URL`), but the chat
    stack has none, and those of the business system and of the documents stack are on private networks of their own. So the SOP says: no restart during calls, and
    everybody joins again after one.
  - **Data blobs:** these calls do not need `canUpdateOwnMetadata` (lk-jwt-service 0.11.0, `docs/configuration.md`); this answers the point above.
  - **`m.livekit`:** 0.30.2 understands both kinds. We keep announcing `livekit`, which the older pages need too.
  - **A phone app with calls** needs Element Call 0.28.1 or newer, to recognise the others in the same call.
- **Only over the private network** (owner, 25 December 2026). What LiveKit 1.14.0 does by itself, and what we set:
  - **Relay off** (`turn.enabled: false`).
  - **Media over TCP off** (`rtc.tcp_port: 0`). LiveKit opens that port on every address of the host, whatever `interfaces` and `ips`
    say (`net.ListenTCP` in `NewWebRTCConfig`, `livekit/mediatransportutil`).
  - **Media over UDP** (7882) on one address: `rtc.interfaces.includes: [tailscale0]` and `rtc.ips.includes: [100.64.0.0/10]`. Both,
    because an internet provider may hand out addresses of that range too; this also leaves out IPv6.
  - **ICE lite** (`rtc.use_ice_lite: true`): otherwise LiveKit also asks its STUN servers for its own address and opens two more UDP
    ports, of any number, for each person in a call, on the public address too where one is set (seen on the runner).
  - `start.sh` waits for that address, because LiveKit looks at the host's addresses only when it starts; without it the
    call server does not start.
  - `check.sh`, in the health check, compares what LiveKit really listens on with what it may, and `check_calls.py` does the same
    on the host, for the operator.
  - **With `CI_CHAT_CONFIGURE_CALL_PUBLIC_ADDRESS`** (calls with people on other Matrix servers: Yes) `ips.includes` gains that one
    address, without the interface filter, and lk-jwt-service gets `LIVEKIT_REMOTE_CAN_PUBLISH_HOMESERVERS=*`.
- **No outside STUN server** (P140, 25 December 2026): without `rtc.stun_servers`, LiveKit names Google's and Twilio's public
  STUN servers to every app (`iceServersForParticipant`, `pkg/service/roommanager.go`); it would ask them itself too
  (`NewWebRTCConfig`), which ICE lite ends. An empty list counts as none given, so there is no setting for "no STUN". `stun_servers`
  names `127.0.0.1:9`: each device itself, where nothing answers. ~~The relay's own name and port~~ (the same day).
- **Upgrade: re-check** both with the workflow "Call server" (`integrations/chat/call-test/`), which runs the pinned image with our
  configuration and a real browser. **Silent** if a key is renamed: LiveKit would listen on every address, or name the public
  STUN servers again; the health check and the workflow notice the first, the workflow the second. The image must keep
  `/bin/sh`, `ip`, `netstat`, `awk`, `wget` and `/livekit-server`.
- **A ticket only for the room's members** (P140, owner's "go", 22 December 2026): lk-jwt-service **0.11.0** runs
  only as an application service of Synapse, and for every ticket, on every endpoint (the legacy `/sfu/get` and
  `/get_token` our apps use, and the MSC4195 `/_matrix/client/v1/rtc/livekit/get_token` that Synapse passes on), asks
  Synapse whether the person is joined to the call's room; otherwise 403 `M_FORBIDDEN`. Wiring:
  - `integrations/chat/configure.py` (`call_auth`, with calls on): the registration `id: call-tokens`, `url: null`
    (no room events), `sender_localpart: _call_tokens`, users `@.*:<server name>` non-exclusive (it claims nobody),
    `io.element.msc4502.scopes: [urn:matrix:client:io.element.msc4502:rooms:is_joined]`,
    `io.element.msc4512.proxy_prefix: rtc/livekit`, `io.element.msc4512.proxy_url: http://chat-call-auth:8080`;
    Synapse loads it next to the bot's (`app_service_config_files`) and turns on `msc4502_enabled` and
    `msc4512_enabled` (both experimental in Synapse 1.167.1).
  - `deployment/stacks/chat.compose.json` (`call-auth`): `LIVEKIT_HS_SERVER_NAME`, `LIVEKIT_AS_REGISTRATION_FILE`
    (the tokens only in that file, volume `call-auth-config`, which the call server does not mount),
    `LIVEKIT_CS_API_URL_OVERRIDES=<server name>=http://chat-synapse:8008` (membership is asked of Synapse on the
    workspace network); `LIVEKIT_FULL_ACCESS_HOMESERVERS` removed (0.11 ignores it). Two new generated secrets,
    `CI_CHAT_CONFIGURE_CALL_AS_TOKEN` and `CI_CHAT_CONFIGURE_CALL_HS_TOKEN`.
  - 0.11.0 also lets people of other servers only watch and listen by default
    (`LIVEKIT_REMOTE_CAN_PUBLISH_HOMESERVERS`, empty unless calls with other servers are Yes, above).
  - The MSC4195 address straight at the call host (`/livekit/jwt/_matrix/...`) is refused without Synapse's token
    (401 `M_MISSING_TOKEN`).
- **The token service reaches the call host through the host** (2 December 2026): lk-jwt-service creates call rooms
  through LiveKit's server API at the call host's public address. `tools/prepare_runtime.py` (`call_auth_hosts`)
  gives the `call-auth` service the host entry `<call host>:host-gateway`, so the name reaches the host's proxy, which
  holds the certificate. Without it a test host's own-name alias (127.0.0.1) pointed the container at its own
  loopback, creating a room failed (`CreateRoom: connection refused`) and no call could start.
- **Upgrade:** **re-check** at every Element Web, Element X or Synapse upgrade:
  - the transport kind: Element Call 0.29 understands `m.livekit` through Synapse (lk-jwt-service as an
    application service, MSC4502/MSC4512). Once the Element Call inside Element Web and Element X can use it in
    a chat app, move to it and drop the deprecated `livekit` kind and the `openid`/server discovery file;
  - **silent** if `UIFeature.widgets` stops being needed or `feature_*` names change (calls button gone);
  - the `rtc_foci` key may stop being read (Element Call 0.24 already did); keep it while any app reads it.
  - at every LiveKit upgrade: `bind_addresses` still covers only the signalling port (and not the media
    port, which has its own listener); **silent** if it changes, so run `check_calls.py` on the test host.
- **Tests:** the workflow "Real call" (`integrations/chat/call-test/two_people.py`): two made-up people in the pinned pages and servers, on GitHub's runner;
  `tests/test_chat_stack.py` (class `Calls`), `tests/test_chat_rooms.py`, `tests/test_desk_top_bar.py`;
  live: a call of two and of three people in the Desk's chat, over the private network, with a screen
  shared (SOP [calls in chat](sop/chat-calls.md)).
- **Upstream links:** https://github.com/element-hq/element-call/blob/main/docs/self_hosting.md,
  https://github.com/element-hq/lk-jwt-service, https://github.com/livekit/livekit/blob/v1.14.0/config-sample.yaml,
  https://github.com/livekit/livekit/releases/tag/v1.14.0, https://github.com/livekit/livekit/pull/5335,
  https://github.com/element-hq/lk-jwt-service/releases/tag/v0.11.0,
  https://github.com/element-hq/lk-jwt-service/blob/v0.11.0/docs/security.md.
- **Known limit (closed 22 December 2026, above):** ~~lk-jwt-service in this mode lets any Matrix server's people
  ask for a ticket to a call that already exists (it checks their own server's OpenID answer); only our people can
  start one.~~ Found on the test site, 1 December 2026: any person of our server who knew a room's ID could get a
  ticket into a call in a room they were not in.
- **Retired 25 December 2026: the relay** (LiveKit's embedded TURN server) and its settings `CALL_TURN_HOST`, `CALL_INTERFACES` and
  `CALL_RELAY_ADDRESSES`. What we had learned about it (it refuses private addresses, and passes packets to any public one) is in the
  decision log, "Calls: the relay may reach the call server's own address".
- **Upgrade (token service):** **re-check** at every lk-jwt-service or Synapse upgrade, on the test chat, that a
  person not in a room gets 403 and a member gets a ticket, on `/sfu/get` and through Synapse
  (`p140m.py check` in the private test round); **loud** if Synapse renames the MSC4502/MSC4512 switches or the
  registration keys (`io.element.*` will change once the MSCs are in the spec): the token service then cannot check
  membership and refuses every ticket (502 `M_UNKNOWN`), so calls stop rather than open up.

### CHAT-12 The outside rooms: threads, and reading what members wrote, edited and removed (P178)

- **What and why:** the business system's bot (CHAT-4) also keeps one room per department for communication with
  outsiders and a front desk room. It posts an outsider's messages as a thread, and every minute reads what
  members wrote since its last run, to send a member's reply to the outsider. The chat server never calls the
  business system. The bot's registration reserves the addresses `#outside-…` for it. Second part (5 December
  2026): the same reading also takes a member's edit and removal of their own message (changed or removed for the
  outsider inside a window) and the line `!move <department>` typed in a thread; and the bot posts notes in the
  thread about what the business system sent by itself.
- **How:** `erpnext_drive_integrations/outside_chat/rooms.py`; `erpnext_drive_integrations/chat_rooms/matrix.py`
  (`send`, `messages` with the kinds of entry asked for, `position`, `creator`); `integrations/chat/configure.py`
  (`bridge`: the alias pattern).
- **Relies on (Synapse's client interface):** `GET /rooms/{room}/messages` with `dir=b&limit=1` answering a
  `start` mark for "now", and with `dir=f&from=<mark>` and a filter of types answering the messages after it and
  an `end` mark; a thread being a message with `m.relates_to` of `rel_type` `m.thread`; an edit carrying
  `m.new_content`; the room's first state entry (`m.room.create`) naming who made it as its `sender`; a repeated
  `PUT …/send/…/{key}` with the same key answering the same message; room rules with `invite`, `kick` and
  `state_default` at 100 keeping members from inviting.
- **Relies on, second part:** the same `/messages` call with a filter of two types, `m.room.message` and
  `m.room.redaction`; an edit being an `m.room.message` whose `m.relates_to` has `rel_type` `m.replace` and the
  **first** message's ID (also for a second edit), with the new text in `m.new_content`; a removal being an
  `m.room.redaction` that names the removed message in `redacts` (beside the content in older room versions,
  inside it from room version 11; both are read); a member being able to remove only their own message (the
  default `redact` level of 50, members at 0), though a removal by anyone but the writer is refused by us in any
  case; a message whose text starts with `!` arriving as an ordinary text message in the thread; a notice
  (`m.notice`) posted with `m.relates_to` of a thread showing in that thread.
- **Made against:** Synapse 1.166.0. **Not tried on a server yet** (offline tests only, 5 December 2026).
- **Element Web 1.12.38 (31 December 2026), by its release notes and source:** replies in a thread, edits and removals are sent in the same form.
- **Upgrade:** **re-check:** **silent** if the marks or the filter change (members' replies would stop reaching
  outsiders, or be read twice: the log's chat-server ID stops a second sending); **silent** if a client stops
  sending replies as threads (the bot would answer "write inside a thread"); **loud** if the registration format
  changes; **silent** if removals stop being given with a type filter or change their shape (a member's deletion
  would no longer remove the message for the outsider, and nobody would be told); **silent** if an edit stops
  naming the first message (the bot would answer "that message was not sent to an outsider").
- **Tests:** `tests/test_outside_chat.py`, `tests/test_outside_chat_second.py`, `tests/test_chat_rooms.py` (the
  reserved address); live: a member's reply in a thread reaches a test recipient; a person added by hand is
  removed at the next run; a member's edit and removal inside the window change the test recipient's chat, and
  after it the bot answers in the thread; `!move` moves a thread and is not sent to the recipient.
### CHAT-13 The bot is asked who is in a room, and for the room's fixed address (P181, P73)

- **What and why:** a file sent in chat is kept in Drive and opened only by the people in its room. The business
  system therefore asks the chat server, through its bot `@erp` (CHAT-4) and the ordinary client interface, two
  things about a room the bot is in: one person's member entry (`GET /_matrix/client/v3/rooms/<room>/state/
  m.room.member/<user>`; only `join` counts) and the room's fixed address (`.../state/m.room.canonical_alias`), from
  which the room's folder in Drive is chosen. We rely on: a room made with `room_alias_name` gets that address as
  its canonical alias (Matrix specification, `createRoom`); only the bot can change that entry in a room it made
  (our room rules, `state_default` 100); a room the bot is not in is answered 403. No admin right, no change to
  Synapse. Made against Synapse as pinned on 5 December 2026, from the Matrix specification; not yet tried against
  a running chat server.
- **Files:** `erpnext_drive_integrations/chat_rooms/matrix.py` (`membership`, `alias`),
  `erpnext_drive_integrations/file_links/inside.py` (`member_of`).
- **Upgrade:** **re-check** on the test site: a member of a site room sends a file and another member opens it; a
  person who is not in the room is refused (`not_a_member`); a room the bot is not in is refused (`room_unknown`).
  **Silent** if a member entry's `membership` values change meaning (people would be refused, never let in: only
  `join` passes). A room without a fixed address keeps its files under `Other rooms`.
- **Tests:** `tests/test_chat_files.py` (the chat server stood in for at the bot's `send`).
- **Workaround to retire:** no. The chat server refusing a direct upload is CHAT-18.

### CHAT-18 Files sent in the chat screen go to Drive; the chat server can refuse its own uploads (P181; made against Element Web 1.12.38 and Synapse 1.166.0)

- **What and why:** files are kept only in Drive (owner, 4 December 2026). Our module (`integrations/chat/web-module/files.js`) hands every
  file a person sends in the chat screen to the Desk's page, which sends it to the business system (`chat_upload`), and draws the
  message's file from there (`chat_file`), as a card with a small picture (`cards`, `picture`).
- **What we rely on in Element:** `window.mxContentMessages` (`sendContentToRoom`, `getCurrentUploads`, `cancelUpload`; it uploads with the
  client's `uploadContent` and sends with its `sendMessage`); the voice recorder's nameless `audio/*` upload followed by `sendMessage` with
  `org.matrix.msc1767.audio`; `api.customComponents.registerMessageRenderer` and `window.React`; an event's `getContent`; the menu entry labelled "View source".
- **What we rely on in Synapse:** the rules module's `check_event_allowed` and `check_media_file_for_spam` (as CHAT-14). With
  `DIRECT_FILES` `off` (default `on`) a message with a file of the chat server and a sticker are refused, and an upload that is not a
  PNG, JPEG, GIF or WebP; people's and rooms' pictures stay, and files sent before stay readable.
- **Element Web 1.12.38 (31 December 2026):** all of it is still there. New: `sendContentToRoom` takes out a picture's hidden details when the trial setting
  `feature_strip_upload_metadata` is on. It is off, and **must stay off**: Element then swaps the file for another one, and our module would not recognise it.
- **Upgrade:** **re-check** with `integrations/chat/files-test/trial.py` (GitHub runs it against the image we pin). **Silent** if Element
  uploads some other way: the file then goes to the chat server, or is refused there when `DIRECT_FILES` is `off`.
- **Tests:** the trial above; `tests/test_desk_chat_files.py`, `tests/test_chat_files.py`, `tests/test_chat_stack.py`, `tests/test_virus_scanning.py`.
- **Workaround to retire:** no.

### CHAT-19 A text from Mail stands in the message field (P17; made against Element Web 1.12.38)

- **What and why:** "Take me to Chat" in the webmail brings the written text along ([guide](guides/mail-between-colleagues.md)). Our module (`index.js`, message
  `write`) opens or makes the chat with the person, or lets the person pick one, and puts the text into the message field. It sends nothing.
- **Relies on:** the module interface's `composer.insertPlaintextIntoComposer`; the classes `mx_MessageComposer` and `mx_BasicMessageComposer_input`; a message
  field of its own for each room; the account data `m.direct`; `getDMInviter` for a chat somebody has asked for.
- **Upgrade:** **re-check** with `integrations/chat/files-test/trial.py`. When something is missing, Chat says that the text is in Drafts. The interface and the classes are in 1.12.38
  (31 December 2026).
- **Workaround to retire:** no.

### CHAT-14 Every upload scanned through Synapse's media spam-check callback (P273; made against Synapse 1.166.0)

- **The file rule too (P17, 1 January 2027):** the same callback, and `check_event_allowed` for the names, run `/cloud-file-rule/file_check.py` with Synapse's own Python. Who uploads is read from the request's log context (`synapse.logging.context.current_context().request.requester`). **Upgrade: re-check** with both. Test: `tests/test_virus_scanning.py`, `tests/test_file_check.py`.

- **What:** our rules module (`company_rules.py`, written by `integrations/chat/configure.py`) registers
  `check_media_file_for_spam` when its configuration has `virus_scan` (setting `VIRUS_SCAN`, default `on`). It streams
  the stored upload (`ReadableFileWrapper.path`) to the shared scanner (`clamav:3310`, clamd's `INSTREAM`) in a worker
  thread (`ModuleApi.defer_to_thread`) and returns `Codes.FORBIDDEN` when the file is infected or could not be scanned;
  thumbnails (`file_info.thumbnail`) are not scanned again.
- **What we rely on** (`synapse/media/media_storage.py`, `synapse/rest/media/upload_resource.py` at v1.166.0): a
  refusal deletes the stored file, stores nothing in the database and answers the upload with **400 "Bad content"**;
  the callback also runs for remote media and URL previews (both off here).
- **Upgrade:** **re-check** on the test site with the EICAR test file (refused), a clean file (accepted) and the
  scanner stopped (refused). **Silent** if the callback's arguments or the wrapper's `path` change.
- **Tests:** `tests/test_virus_scanning.py`, `tests/test_chat_stack.py`.

### CHAT-3 Proxy paths that name Matrix endpoints

- **What:** `/_matrix`, `/_synapse/client` and `/_synapse/mas` go to Synapse; `/_matrix/client/*/login`, `logout`
  and `refresh` go to the authentication service, which no longer serves them (CHAT-9: no old-style login), so
  they answer "not found"; `/_synapse/admin` is not routed.
- **How:** `tools/prepare_ingress.py` (test site). Production route file: not written yet.
- **Upgrade:** **re-check:** **silent** if upstream adds a delegated path (sign-in from an app then fails).
- **Tests:** `tests/test_chat_stack.py`.

### CHAT-15 The link server: the server name's discovery files (P146)

- **What and why (owner, 1 December 2026):** where the server name is the company's domain, the stack's `links`
  server (nginx) answers that domain's `/.well-known/matrix/client` (and `/server` when other servers or calls are
  allowed), so `@name:<domain>` leads chat apps to the chat service.
- **Replaced (owner, 6 December 2026, C2):** until then this entry also covered the app's chat sign-in returning to
  `https://<chat address>/phone/chat`, with `/.well-known/assetlinks.json` (`APP_LINK_KEYS`, `APP_LINK_RELEASE_KEYS`)
  and a return page served here, and a private scheme allowed on test. The return is now
  `https://<ERP host>/chat-signed-in`, proved by the business system's own assetlinks.json (CHAT-9, P134); the
  `/phone/chat` path, its page, the keys settings, the `TIER` check and the `chat-app-link` route are removed, and the
  configure service deletes the two retired files from the `links` volume.
- **Since P392 (24 December 2026)** no link opens the app for this return any more: the app walks the chat sign-in itself
  and reads the return address inside the app. The address stays registered at MAS (`APP_REDIRECT`).
- **How:** `integrations/chat/configure.py` (`links`, `write_links`), `integrations/chat/links-nginx.conf`,
  `deployment/stacks/chat.compose.json` (`links`, volume `links`), `tools/prepare_ingress.py` (`chat-server-name`,
  only with `chat_server_name_route`). Production route file: not written yet (P146).
- **Made against:** nginx 1.30.8, Synapse 1.166.0. The link server moved to nginx 1.30.9 (the one nginx image since P202) on 21 December 2026.
- **Upgrade:** **re-check:** **silent** if Synapse adds keys to its own client discovery file that ours lacks (the
  test compares them).
- **Tests:** `tests/test_chat_stack.py`; live: `https://<server name>/.well-known/matrix/client` is served as
  `application/json` without a redirect.
- **Also (review of 3233775):** MAS is told `on_conflict: fail` for the chat name (checked against MAS 1.30's own
  configuration check: `fail`, `add`, `replace` and `set` exist), so a taken name, also a deactivated account's, is
  never linked to another person; Synapse's `ip_range_blacklist` is everything while other servers are off. Upgrade:
  **re-check** that MAS keeps `on_conflict` and its meaning.

### CHAT-16 Alerts without a message's content: our filter in front of Sygnal (P146)

- **What and why (owner, 1 December 2026; C7):** only a room's and an event's IDs may pass through Google. Synapse's
  `push.include_content: false` leaves the message body out, but to a pusher that did not ask for `event_id_only`
  Synapse still sends `sender`, `sender_display_name`, `room_name` and `room_alias` (review of 2b243b4). The app
  picks the format, so our filter (`alerts-filter`, a short standard-library script run in the pinned Sygnal image)
  receives every alert at the gateway's old address and passes on only `event_id`, `room_id`, `prio`, the counts and
  the phone's own push details; Sygnal is on a network of its own (`alerts-inner`) that Synapse is not on.
  `group_unread_count_by_room: true` keeps the unread number counting rooms (Synapse's default, stated).
- **How:** `integrations/chat/configure.py` (`homeserver`, `push`), `integrations/chat/alerts_filter.py`,
  `deployment/stacks/chat.compose.json` (`alerts-filter`, `alerts` networks).
- **Made against:** Synapse 1.166.0, Sygnal v0.17.0 (the push gateway API r0.1).
- **Upgrade:** **re-check:** **silent** if the push gateway API adds a field Sygnal needs (alerts stop: the filter
  drops it; Sygnal's log says so) or Synapse renames `push` settings. **Loud** if the Sygnal image loses Python (the
  filter does not start).
- **Tests:** `tests/test_chat_stack.py` (the filter runs for real against a stand-in gateway); live: a test alert seen
  at the gateway carries IDs and counts only.

### CHAT-17 The proxy requires PKCE S256 for chat sign-in (workaround)

- **What and why (reviews of 2b243b4 and 3233775; checked on the test site, 1 December 2026):** MAS 1.30 accepted an
  authorization request for our public phone client with no `code_challenge`, with `code_challenge_method=plain`
  (it advertises both), with a challenge but no method (taken as plain), and with a challenge of any length. A
  sign-in code caught on the way back (a private scheme claimed by another app) could then be exchanged without the
  app's secret. MAS's policy has no PKCE input (its compiled policy names none), so it cannot be enforced there.
  Both our clients use S256. MAS answers only `GET` and `HEAD` on exactly `/authorize` (other spellings 404, `POST`
  405, two methods 400). The proxy refuses, on any spelling of the path (case, extra or encoded characters, trailing
  slash): anything but `GET`; no method `S256`; any method value that is not `S256`; no challenge of 43 to 128
  URL-safe characters; any challenge value that is not one. A `;` in the query: Traefik matches what it forwards
  (with `encodeQuerySemicolons` off, `;` becomes `&` in both; with it on, as the test proxy runs, neither splits and
  the rule refuses the request), so MAS sees exactly what the rule checked.
- **How:** `tools/prepare_ingress.py` (`PKCE_REFUSED`, route `chat-auth-pkce`, `check_chat_guards`: every file it writes
  with the chat sign-in host has the guard); production's `deployment/production/chat.traefik.yaml` carries the
  same route, kept equal by `tests/test_rebuild_templates.py`.
- **Made against:** Matrix Authentication Service 1.30.0, Traefik 3.7.20 and 3.8.0.
- **Upgrade:** **re-check:** **silent** if MAS adds another authorization path (a pushed request or a new address), or
  if Traefik changes how it matches query values or starts matching a query differently from what it forwards. On
  every Traefik upgrade, repeat the live proof below with the new image. **Retire** when MAS can require S256 for
  public clients itself.
- **Tests:** `tests/test_chat_stack.py`; live (1 December 2026, a throwaway Traefik 3.7.20 with the generated rule):
  only the good S256 GET passed; no PKCE, plain, S256 without a challenge, a challenge without a method, short or
  bad challenges, two methods either way, two challenges, an encoded key, lower-case s256, POST, HEAD,
  `/authorize/`, `/Authorize`, `/%61uthorize` and `//authorize` were refused. Repeated on 2 December 2026 with
  Traefik 3.8.0, the test proxy's image (`traefik@sha256:00c9734983e74ae35a1fc18eaee9e9da13f3dde95c4e45b3b8c3b60e0dbd2d17`),
  in a throwaway container (the running proxy was not touched): the same result for every case, with two challenges
  tried in both orders. The two `;` cases (`x=1;code_challenge_method=S256` and `code_challenge_method=S256;x=1`)
  were tried with `encodeQuerySemicolons` off (forwarded with `&`, so MAS sees S256; passed) and on, as the test
  proxy runs on both entry points (not split by either side; refused).

## Telegram Bot API (outside communication)

A service we call, not software we run or change. Nothing of Telegram's is installed. Listed because the bot
relies on behaviour only Telegram controls.

### TELEGRAM-1 What the company bot relies on (P178)

- **What and why:** the company's bot for short communication with outsiders
  (`erpnext_drive_integrations/outside_chat/`). Telegram delivers the bot's updates to the business system and the
  bot answers with `sendMessage`. Second part (5 December 2026): consent by inline buttons, a member's edit and
  deletion passed on with `editMessageText` and `deleteMessage`, and a link to the bot in fallback mails.
- **Relies on (Bot API, as documented on 5 December 2026):**
  - `setWebhook` with `secret_token`: Telegram then sends that value in the header
    `X-Telegram-Bot-Api-Secret-Token` with every call. This is the only proof that a call comes from Telegram.
  - a contact shared with a `request_contact` button carries `contact.user_id` equal to the sender's `from.id`;
    this is the only proof that a number is the sender's own.
  - in a private chat `chat.id` equals the user's id; a bot cannot write to someone who has not started it
    (answered 403).
  - `edited_message` for an outsider's edit, with the same `message_id`; `callback_query` for a menu button;
    `allowed_updates` limiting what is delivered; an update is delivered again until it is answered 200.
  - the bot's token is part of the address of every call (`/bot<token>/<method>`), so the module never puts an
    address or a library's error text into a log.
- **Relies on, second part** (written from what the Bot API documentation is known to say; it was not read
  again on 5 December 2026 and nothing was tried against Telegram, so each point is to confirm on the test site):
  - an inline button's `callback_data` (at most 64 bytes; ours is `consent:<record name>:<place>`) coming back
    unchanged in `callback_query.data`, with `callback_query.from` (the account that pressed) and
    `callback_query.message.message_id` (the message the button is on). A press counts only when that account is
    the one the question was sent to and that message is the one it was sent in. `answerCallbackQuery` stops the
    button's wait mark.
  - `editMessageText` changing a message the bot sent in a private chat, at any age, with Telegram showing it as
    edited; with `reply_markup` `{"inline_keyboard": []}` the buttons are removed. An edit that changes nothing is
    answered 400 "message is not modified": we count that as done (the same edit sent again after a lost answer).
  - `deleteMessage` removing a message the bot sent in a private chat for the outsider, for 48 hours after it was
    sent (our window is at most 120 minutes). A message already gone is answered 400 "message to delete not
    found": counted as done. These two descriptions are compared and never kept.
  - `https://t.me/<bot's public name>` opening the bot (the link in a fallback mail; the name is in the site
    config, `bot_username`).
- **Not tried against Telegram yet** (offline tests only). To prove on the test site: the header and the contact
  share on a real phone; what the bot is told when an outsider deletes a message (as far as known: nothing); a
  press on a button and the message losing its buttons; an edit and a deletion as the outsider sees them; the two
  descriptions above as Telegram words them today.
- **Upgrade:** **re-check** when Telegram announces a Bot API change (there is no version we pin): **silent** if
  the contact share stops carrying the user id (every share would be refused: nobody could verify); **loud** if
  the header changes (every call refused, and the admin alerted about wrong secrets); **silent** if the wording
  of "message is not modified" or "message to delete not found" changes (a repeated edit or deletion would be
  shown to the room as failed although it was done); **loud** if a press stops carrying the message it was on
  (every press refused as "not available").
- **Tests:** `tests/test_outside_chat.py`, `tests/test_outside_chat_second.py`.

## Insights

Made against: v3.50.3 (`d733108`).

### INSIGHTS-1 Patch on the Insights frontend source

- **What and why:** `frontend/src2/session.ts` takes identity from Insights' own
  signed-in user API instead of a presentation cookie shared with the parent
  domain (production and test cookies collided); `frontend/src2/router.ts` and
  `components/AppSidebar.vue` keep the sidebar visible in workbooks
  (`integrations/insights/README.md`, `docs/source-review.md`).
- **How:** `integrations/insights/patch_session.py`, run and compiled in
  `deployment/erp/Dockerfile.addon`, in the layer before our app is copied (P306, 20 December 2026: it is rebuilt
  only when the core image or the patch script changes). No compiled bundle is copied.
- **Upgrade:** **re-apply** on every Insights upgrade; it was rewritten once already for
  3.15.1 to 3.50.3 (commit `edf508c`). Checked against 3.52.2 (1 January 2027): the links of the sidebar moved to `components/nav_links.ts`, so
  two of our lines follow others there; the session, the workbook route and the upgrade tour are as before. New there: on a phone a bar with
  tabs (`MobileTabBar.vue`) stands in place of the sidebar, in a workbook too, because we keep the menu there. Every line it changes must appear exactly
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
- **Checked against Insights 3.52.2** (read, 1 January 2027): the page is served as before.

### INSIGHTS-3 `sqlglot` pinned to Insights' version

- **What:** `sqlglot==30.22.0` for Insights 3.50.3 (BUILD-3).
- **Upgrade:** **re-check** on every Insights upgrade.
- **Checked against Insights 3.52.2** (read, 1 January 2027): it still pins 30.22.0.

### INSIGHTS-4 The upgrade tour does not open by itself

- **What and why:** Insights 3.50 opens its upgrade tour over the screen on every visit until Finish or Skip; on
  phones it covers the page (owner, 4 December 2026).
- **How:** `integrations/insights/patch_session.py` (`patch_upgrade_tour`) makes `opensByItself()` in
  `frontend/src2/upgrade/upgrade.ts` answer no. The sidebar card still opens the tour while items are left.
- **Upgrade:** **re-check, enforced:** the build stops if the function changed. Retire it if upstream stops opening
  the tour by itself.
- **Checked against Insights 3.52.2** (read, 1 January 2027): `opensByItself` is the same and the patch fits.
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
- **PAYMENT-3 (P217, S10):** a pay whose payout may have gone out before a rollback is resent by the app only
  while razorpayx_integration keys every payout by the Payment Entry's name: `RazorpayXPayout.
  _set_idempotency_key_header` sets `self.payout_headers["X-Payout-Idempotency"] =
  to_hyphenated(self.source_docname)`, and `PayoutWithPaymentEntry` sends `"source_docname": self.doc.name`
  (checked 11 December 2026 against the installed app). **Re-check, enforced (a tripwire; the owner's default
  `pay_resend_after_rollback` = no is the real protection):** `presence.payout_key_is_entry_name` reads that source
  at run time (the header setter, `_make_payout` calling it and sending `headers=self.payout_headers`, both pay kinds
  calling `_make_payout`, `source_docname`) and keeps every pay's mark when any of it changed, whatever
  `pay_resend_after_rollback` says; `signed_decision_integration_tests.run` fails on the site when it no longer holds. Tests:
  `tests/test_presence_gates.py` (`PayoutKey`).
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
  using authentik's send-mail context (`url`, `username`, `expires`); the `-apple` ones while the link's own
  passkey step takes the staff's keys only (read through the API at each sending); file names can be renamed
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
- The discovery address (`/application/o/<slug>/.well-known/openid-configuration`) lists claims by evaluating
  every scope mapping of the provider for guardian's anonymous user (`AnonymousUser`, a real user row: its
  `is_authenticated` is true), skips a mapping that raises but logs a `property_mapping_exception` for it, and
  keeps the list for an hour (`views/provider.py`, `get_claims_cached`, authentik 2026.8.7). Investigated
  18 December 2026 (P294): the errors seen on production came from that hourly evaluation and from people the
  mail mapping refuses. Our `chat` and `office_mail` mappings (`deployment/scope-mappings.example.json`) return `{}` for
  that user, so they log nothing (chat 18 December 2026, mail the same day); a signed-in person without a chat name
  or a mailbox is still refused, and that refusal is still logged.
  **Upgrade: re-check** that the anonymous user's name is still `AnonymousUser` and discovery still skips errors.
- **Upgrade:** **re-check.**

### AUTHENTIK-15 Sign-in clients: authorization code only; one mail client for the webmail and the phone app (P148)

- **What:** in `integrations/authentik/configuration.json` no OAuth client offers the `password` grant and nothing
  is listed twice. `office-mail` serves both the webmail and the phone app: it keeps `issuer_mode: per_provider`
  (one issuer, because Stalwart has `lenientIssuerMatch: False`) and gains the app's return link
  `https://<ERP host>/mail-signed-in` (strict), which the app reads inside its own sign-in (P392; until then an App
  Link opened the app for it). The test site's copy gets the same path from `app_return_host` in `configure_test_clients.py`'s
  private profile. The gateways (proxy providers) keep authentik's own grant set: authentik resets it on every start
  (`ProxyProvider.set_oauth_defaults`).
- **Tokens for the app (ML-2 on #225; owner, 6 December 2026):** `office-mail` is a public client (no secret on
  the phone), offers the `offline_access` scope (authentik's managed mapping) and the `refresh_token` grant, and sets
  its lifetimes explicitly: access token `minutes=5`, refresh token `days=30`, refresh token threshold `days=7`
  (was `hours=1`). authentik 2026.8.7 issues a new refresh token, and revokes the old one, only when the refresh
  comes within the threshold of the old one's end (`views/token.py`, `create_refresh_response`), so with one hour a
  person in practice signed in again every 30 days; with 7 days a weekly user stays signed in. A public client may
  use the token endpoint and the revocation endpoint (`/application/o/revoke/`) with its client ID alone
  (`views/token_revoke.py` authenticates only confidential clients; read at 2026.8.7). The test copy gets the same
  from `configure_test_clients.py`: client type public, `offline_access` added, the password grant dropped from
  every test client, and the three lifetimes from the profile (`mail_token_lifetimes`, with ranges). The mail server
  is unchanged: the app's tokens carry the same issuer and audience.
- **How:** the fresh-install graph above; on the live production instance the provider is changed by hand in the
  admin with the release batch (promotion plan of #226; SOP `mail-in-the-phone-app.md`, step A).
- **PKCE, closed at the proxy:** authentik 2026.8.7 has no setting that requires PKCE for a public client, and on
  the test sign-in service (read-only, 1 December 2026) it accepted a mail sign-in request with no PKCE, with
  `plain`, with a challenge but no method (it then means `plain`), with S256 but no challenge, as a form POST, and
  with two copies of the method (it keeps the last). The proxy refuses all of these: router `authentik-mail-pkce`
  in `deployment/config/proxy/authentik.yaml` and `signin-mail-pkce` in the test ingress, both from
  `tools/signin_pkce.py`. For the mail client it requires every `code_challenge_method` to be exactly `S256` and
  every `code_challenge` to be 43 to 128 PKCE characters; it refuses every authorize request that is not GET or
  HEAD, for every client (the test log had 356 GETs and nothing else in a week). Our webmail sends S256
  (`login/page.tsx`). The return page `/mail-signed-in` on the ERP (outside `/app`, which Frappe redirects with the
  query) needs no sign-in, removes the answer from the address bar, and is not written to the ERP's nginx log.
- **Proved through Traefik 3.8.0** (2 December 2026; the test proxy's image,
  `traefik@sha256:00c9734983e74ae35a1fc18eaee9e9da13f3dde95c4e45b3b8c3b60e0dbd2d17`, run as a throwaway container
  with the rule generated by `tools/signin_pkce.py`; the running proxy was not touched). Only the good S256 GET
  passed. Refused (403): no PKCE, `plain`, lower-case `s256`, S256 without a challenge, a challenge without a
  method, a short challenge, a challenge with a character outside the PKCE alphabet, two methods in either order,
  two challenges in either order, an encoded parameter name, a POST with `plain` in the body, HEAD, `%61uthorize`,
  and a doubled slash. An upper-case `/application/o/Authorize/` passes the proxy, but authentik answers it as an
  unknown application (a redirect to that name's discovery address, exactly as for `/application/o/nothing-here/`),
  never as the sign-in, so it is harmless; without the trailing slash, and with other parts in upper case, authentik
  answers 404 (read-only on the test sign-in service, 2 December 2026). A `;` in the query: the test proxy
  runs with `encodequerysemicolons=true` on both entry points; tried with the option off and on, Traefik 3.8.0
  matches what it forwards (off: `;` becomes `&` in both; on: neither splits, and the two cases with `;` are
  refused), so the rule holds either way.
- **Upgrade:** **re-check** that authentik still stores grant types as set and still checks return links strictly;
  look for a setting that requires PKCE and switch it on when one appears. **Re-check** the refresh token threshold
  rule (when a refresh gives a new refresh token) and that the revocation endpoint still takes a public client's ID
  alone: **loud for people** if either changes (the app is signed out early, or cannot sign out cleanly). On every
  Traefik upgrade, repeat the proof above with the new image (cases in the record of 2 December). Repeated on Traefik
  3.8.2 (P292, 17 December 2026, through the test proxy): the good S256 GET and HEAD pass to authentik; no PKCE,
  `plain`, `s256`, S256 without a challenge, a short challenge, two methods, `;` in the query and POST are refused
  (403).
- **Tests:** `tests/test_signin_clients.py`, `tests/test_mail_alerts.py` (the return page and its route).

### AUTHENTIK-16 The business system makes phone sign-up invitations and reads passkeys through the API (P82)

- **What and why:** after a phone sign-up is approved, the business system makes a single-use, expiring invitation
  for the flow `erp-mobile-enrollment` with the fixed data `{username, email, erp_signup_request}` when the app asks
  for it (keeping only its name), removes it by name when the request is refused or expires, and finds the enrolment by listing the person's passkeys; for a replacement
  phone it removes the old ERP Mobile keys the enrolment flow left (`erpnext_drive_integrations/phone_app/`).
- **How:** authentik's REST API with an API token of a service account (site config `cloud_signup_authentik`):
  `GET flows/instances/?slug=`, `POST`, `GET ?name=` and `DELETE stages/invitation/invitations/`,
  `GET core/users/?username=`, and the app runs the flow through the flow API with the token the ERP's App Link
  carries (`/erp-mobile-invite#itoken=<pk>&flow=<slug>`),
  `GET authenticators/admin/all/?user=`, `GET authenticators/admin/webauthn/<pk>/` (the AAGUID), `GET
  core/users/<pk>/` (`attributes.app_keys`, the sign-in service's record of accepted keys), and `DELETE` of an
  invitation or a webauthn key only where the account may (the issuing account of CONTRACT.md 5.5 may not; the admin
  is alerted). Relies on: an
  invitation's `pk` being the link token (`/if/flow/<slug>/?itoken=<pk>`); `single_use` and `expires` being honoured;
  each webauthn key record carrying its AAGUID (`aaguid`, or `device_type.aaguid`). A passkey
  listed without an AAGUID stops the approval (`signin_service_error`) instead of guessing which key is old. Made
  against 2026.8.7, from the API the invitation companion already uses (`test_native.py`).
- **Upgrade:** **re-check** on the test site: approve a test person's sign-up, see the invitation in the admin
  screens with its fixed data and expiry, open the link, enrol, and see the request turn Enrolled; refuse another and
  see its invitation gone. A renamed field fails closed (no invitation, or no enrolment found; the person cannot
  finish), never open.
- **Tests:** `tests/test_phone_signup.py` (the API faked).

### AUTHENTIK-17 The private network's sign-in client, made by hand (P29)

- **What and why:** Headscale's administrators sign in through the sign-in service. One confidential OAuth2 provider
  with PKCE (S256), scopes `openid email profile`, a strict redirect to `https://<vpn host>/oidc/callback`, the
  implicit-consent authorization flow and the brand's own sign-in flow (the passkey rule applies); an application
  (slug `headscale`) and a group (`vpn-admins`) holding the administrators. Made by hand (production, 7 December
  2026), not by a blueprint. The client's key is copied to a root-only file in Headscale's data volume.
- **Relies on:** authentik sending group *names* in the `groups` claim (Headscale's `allowed_groups`); the grant
  types being set (`authorization_code`, `refresh_token`): a provider made through the API or a script leaves them
  empty and every sign-in ends in "Invalid grant_type" and a 403 at Headscale's callback.
- **Upgrade:** **re-check** on an authentik upgrade: an administrator signs in at the vpn host and a person outside
  the group is refused ("not in any allowed group"). Object names and ids are in the private companion.
- **Files:** `integrations/headscale/render.py`, `docs/guides/private-network.md` (setup steps).

### AUTHENTIK-18 The "thin client only" group is refused outside the sign-in gate (P193)

- **What and why:** members of the group sign in only on our thin clients (owner, 6 and 9 December 2026). Objects made
  by `integrations/authentik/thinclient-only/thinclient_only_access.py`: the group; an expression policy (true when
  the person being signed in is in the group and `ak_client_ip` is not a gate address); a deny stage with a plain
  message, bound with that policy at the nearest free position before the login stage of every flow that has one
  (evaluated when the stage runs, policy failure refuses). `add_member` also deletes the person's authenticated
  sessions and OAuth2 access and refresh tokens.
- **Relies on:** `ak_client_ip` being the address the proxy connected from (the proxy is a trusted proxy, and it drops
  a client's own `X-Forwarded-For`: tested on the test site, 9 December 2026); the flow executor evaluating a stage
  binding's policies when the stage runs (`evaluate_on_plan` off, `re_evaluate_policies` on); the deny stage's
  `deny_message`; the models `AuthenticatedSession`, `AccessToken`, `RefreshToken`.
- **Upgrade:** **re-check** on an authentik upgrade: run `test_native.py` (22 checks, rolled back) on the new release,
  then `check(profile)` on the live instance (empty).
- **Files:** `integrations/authentik/thinclient-only/`, `docs/guides/thin-client-only.md`,
  `docs/sop/thin-client-only-group.md`. Object names on production are in the private companion.

### AUTHENTIK-19 One line on the sign-in screen; the tab carries the deployment's name (P206)

- **What and why:** the owner (10 December 2026): "keep a single line as 'Log in to continue'"; the apps behind the
  sign-in may change, so no app's name. `integrations/authentik/signin-text/signin_text.py` sets the title of each
  flow the profile names ("Log in to continue", "Set up your passkey", "Replace your passkeys"), the brand's title
  (the browser tab) to the deployment's `brand_name`, and adds one marked block to the brand's style sheet that hides
  authentik's own line "Log in to continue to <application>." (`renderPrelude` of the identification stage: the first
  `<p>` of its form, drawn only when an application started the sign-in). authentik has no setting for that line.
  Settings made in the admin screens (flow titles, brand title) are covered by the same tool: `check(profile)` lists
  any difference, `apply` puts the profile's text back, `rollback(receipt)` puts the titles back and takes the block
  out. The fresh-install graph (`configuration.json`) carries the same title and block.
- **Relies on:** the tag `ak-stage-identification`, its form `pf-c-form` and the line being its first `<p>`; the brand
  style sheet being adopted into the stage's shadow root (as AUTHENTIK-5 is). Made against authentik 2026.8.7.
- **Upgrade:** **re-check** on an authentik upgrade: open an application's sign-in on the test site and see that only
  the heading "Log in to continue" is above the field (the check in `integrations/authentik/signin-text/README.md`).
  If the line shows again, it is **loud** (visible on the screen), never a security problem. Then `check(profile)` on
  the live instance (empty).
- **Workaround to retire:** if authentik adds a setting to leave out the application line, use it and drop the block.
- **Files:** `integrations/authentik/signin-text/`, `integrations/authentik/configuration.json`,
  `docs/guides/sign-in.md`. The profiles (with the deployment's name and the live flow names) are in the private
  companion.

### AUTHENTIK-20 Who has which mailbox: the person's `office_mailbox` attribute, read by the mail mapping and the ERP (P294)

- **What and why:** one list (owner, 18 December 2026, option B). The mailbox a person signs in to Mail as is the
  attribute `office_mailbox` on the person in the sign-in service, set in its admin screens (Directory, Users, the
  person, Attributes). The `office_mail` scope mapping returns it as the claim `office_mailbox` and refuses a
  signed-in person without it (`deployment/scope-mappings.example.json`, `integrations/authentik/configuration.json`);
  before, the live mapping held a hand-written table keyed by mail address, which the ERP could not read. The ERP reads
  the same attribute (`custom_hr/mail_reach.signin_login`) for the Desk's "no mailbox" message and the phone app's
  `has_mailbox`.
- **How:** a setting on each person (made by hand, on the owner's word: SOP
  [mailboxes-and-membership](sop/mailboxes-and-membership.md)) and the mapping's expression. The ERP calls
  `GET /api/v3/core/users/?username=` (the sign-in username P284 keeps, then the ERP address in small letters) and
  `?email=` with the issuing account of AUTHENTIK-16 (`cloud_signup_authentik`), which already has `view_user`; no new
  account, token or right. The answer is kept five minutes per person.
- **Relies on:** `User.attributes` in the user list's answer and the `email` filter of the user list (authentik
  2026.8.7, `core/api/users.py` `UsersFilter`); the mapping's `request.user.attributes`.
- **Upgrade:** **re-check** on the test site: a person with `office_mailbox` signs in to webmail and the phone app
  gets `has_mailbox` true; a person without it is refused at webmail and sees the Desk's message. A renamed field
  makes the ERP's answer "not known" (webmail as before), never a wrong mailbox.
- **Files:** `erpnext_drive_integrations/custom_hr/mail_reach.py`, `deployment/scope-mappings.example.json`,
  `integrations/authentik/configuration.json`, `tests/test_mailbox_attribute.py`. Which person has which mailbox is
  in the private companion.

### AUTHENTIK-21 The gateway's bare 400 on its return address becomes a page that starts the sign-in again (P252)

- **What and why (owner, 14 December 2026):** the embedded proxy outpost (the sign-in gateway in front of the ERP)
  sets its session cookie when a sign-in starts, with `Max-Age` = the provider's `access_token_validity` + 1 second
  (`minutes=5` on production, `configuration.json`, "Workspace ERPNext gateway"). When the sign-in page waits longer
  (the passkey prompt left open), the browser drops the cookie, and the gateway answers its return address
  `/outpost.goauthentik.io/callback` with an empty 400 ("auth callback without a valid session cookie"); the browser
  shows "HTTP ERROR 400" and the person is stuck. The same empty 400 comes when another request of the same site
  deleted the pending cookie, or when two tabs signed in at once. On that one address only, the proxy replaces the 400
  with our page `signin-restart.html` (Traefik `errors` middleware, the page served from the ERP's assets). Its
  script goes to the page the person asked for (the `redirect` claim of the gateway's state token, read but never
  trusted, used only when it is on the same site and not one of the gateway's own addresses; otherwise `/app`). The
  sign-in service's own session exists already, so the person lands there without a second passkey. At most 2
  automatic restarts a minute per tab (session storage), then a "Sign in again" button; without session storage only
  the button.
- **Relies on:** the gateway's return address being `/outpost.goauthentik.io/callback`, its failure being a 400 (not a
  redirect or another status), and its state being a JWT with a `redirect` claim (made against authentik 2026.8.7). If
  the claim goes, the page still works and opens the Desk.
- **Upgrade:** **re-check** on an authentik upgrade: on the test site, open
  `/outpost.goauthentik.io/callback?X-authentik-auth-callback=true&state=x&code=x` without the gateway's cookie; the
  page must show and lead into a fresh sign-in (`tests/test_signin_restart.py` checks the routes and the page's
  rules). **Silent** if the gateway changes the status or the address: the old empty 400 is back.
- **Workaround to retire** once upstream restarts the sign-in itself: goauthentik/authentik
  [#26447](https://github.com/goauthentik/authentik/issues/26447),
  [#26642](https://github.com/goauthentik/authentik/issues/26642),
  [#27723](https://github.com/goauthentik/authentik/issues/27723). The thin client also sends such a tab back to the
  Desk from its own extension (THINCLIENT-3, P252), for an ERP that does not carry this page yet.
- **Files:** `deployment/config/proxy/identity-apps.yaml` (`erp-public-auth-callback`, `public-signin-restart`),
  `tools/prepare_ingress.py` (`outpost-return`, `signin-restart`), `erpnext_drive_integrations/public/signin-restart.html`
  and `.js`, `docs/guides/sign-in.md`.

### AUTHENTIK-22 The ERP's ID token says that a sign-in used a passkey (P198)

- **What and why:** `amr` in authentik 2026.8.7 is `mfa` for a passkey given after a user name and for a code alike. The
  ERP renews a Windows client's approval only after a passkey sign-in. `integrations/authentik/login-claim/login_claim.py`
  adds the scope mapping `unformat-login-claim` (scope `openid`) to the ERP's provider: `"unformat_login": "passkey"`, from the
  session's own login event, absent whenever it is not certain. Since 25 December 2026 also `unformat_session` (authentik's name for this session, so that a sign-out on the phone
  ends exactly that one through `core/authenticated_sessions`) and `unformat_gate` (the sign-in came from the thin clients' gate, `gate_addresses`). Object made live by the tool: `plan`, `apply` with a
  receipt, `check`, `rollback`. Since 28 December 2026 also `unformat_passkey`: which passkey, a hash of its credential id (P236).
- **Relies on (2026.8.7):** `WebAuthnDevice.credential_id`; `prompt=login` asking for the passkey although a login is held, and giving a new `auth_time`
  (Guest on the thin clients); `authentik.events.signals.get_login_event`; the event's `action` `login`, `user.pk`, and in its
  context `auth_method` (`auth_mfa`, `auth_webauthn_pwl`, `password`), `auth_method_args.mfa_devices` and `.device`, each a
  device as `{app, model_name, pk, name}` (`authentik_stages_authenticator_webauthn`, `webauthndevice`); `source`, `outpost`,
  `is_user_switch`; `http_request.path` with the flow's slug (`/api/v3/flows/executor/<slug>/`); a remembered second step
  (`last_auth_threshold`) being skipped before `auth_method` is written; scope mappings of one provider merged into one
  answer; `WebAuthnDevice.user` and `.confirmed`. And on `auth_time` in the ID token being the time of the real sign-in: a silent
  single sign-on must keep the old time, because a renewal needs a passkey sign-in at most 30 days old.
- **Upgrade:** **re-check** on an authentik upgrade: read those places in the new source, then on the test site
  `check(profile)` is `[]`, a passkey sign-in to the ERP gives `login` = `passkey` in its sign-in registry, and a recovery
  sign-in and a code give none; `unformat_session` is the uuid the sessions list shows, and deleting it signs Drive, mail and chat out. A renamed field is **silent**: no claim, so no renewal, and approvals run out after their days;
  it never lets one through. **The one thing that would let a wrong one through** is a remembered step or a code recorded as a
  passkey device: look at that first. Look too that a silent single sign-on does not give a new `auth_time`.
- **Tests:** `tests/test_login_claim.py`; `integrations/authentik/login-claim/test_native.py` on a real authentik ("Real authentik").
- **Workaround to retire** if authentik's `amr` names the second step itself.
- **Files:** `integrations/authentik/login-claim/`, `erpnext_drive_integrations/portal/sso.py` (`claim_login`),
  `tests/test_login_claim.py`. The profile is in the private companion.
- **Since 26 December 2026** also `unformat_desktop_gate`: the sign-in came from the Windows clients' own gate (`desktop_gate_addresses`).

### AUTHENTIK-23 Everybody signs in only with our clients (P198)

- **What and why:** `integrations/authentik/browser-block/browser_block_signin.py` refuses everybody while the ERP's switch is on
  (`attributes.unformat_browser_block` of the group `browser-block-everybody`; a pass is the same attribute on the person) unless the request comes from one of the two gates, the login used the phone app's own key, a pass
  runs, or a member of the Apple group uses their Apple key on an Apple device (by its browser's own word; two switches). Objects made live by the tool, with a receipt and a rollback: a deny stage and its policy right before every login stage; a policy on
  every authorization flow; the application `browser-block-commands`, whose policy carries out the ERP's `everybody`, `nobody`, `pass` and `end` (the phone's sign-out and "end all sessions", for anybody; called through
  `check_access`, so the ERP's token needs no right to write people; only a service account of the ERP's group is heard, with its token in
  `Authorization: Bearer`, because a link can carry an administrator's cookie into this GET). Nobody is stopped unless the ERP's switch is on.
- **Relies on (2026.8.7):** a flow's own policies being evaluated before the plan cache; `negate` and `failure_result` of a binding; the deny
  stage's text from the plan's `deny_message`; `ReevaluateMarker`; `ak_client_ip`; the session's login event with `client_ip` and
  `auth_method_args.unformat_device` (P173) and `http_request.user_agent`; `User.groups` as the direct groups; a recovery key signing in without a flow; `create_logout_token`, `IDToken()._resolve_sub` and a stored token's `_id_token` with `claims`;
  that authentik's own logout message goes only to applications whose access token still lives (`providers/oauth2/signals.py`), which is why chat is
  told from the policy; `check_access` answering an account that is no administrator `passing` and no message; that a refresh token outlives its session
  (`RefreshToken.session`, set to null); `AuthenticatedSession.uuid` and its `session.session_key`; the cache keeping a value for a day; the models of sessions and of access, refresh and device tokens.
- **Upgrade:** **re-check**: `test_native.py` in `ak shell` on the test site, `check(profile)` is `[]`, then lines 2 to 5 of the list in the tool's README.
- **Workaround to retire:** none.
- **Files:** `integrations/authentik/browser-block/`, `erpnext_drive_integrations/portal/browser_block.py` (`sync`, `compare`),
  `tests/test_browser_block_signin.py`. The profile is in the private companion.

### AUTHENTIK-24 Mail only with a mailbox the business system signed; "impersonate" off

- **What and why:** whoever administers authentik could act as anybody or write another person's `office_mailbox` on their own account.
  `integrations/authentik/content-guard/content_guard.py` switches the tenant's `impersonation` off, replaces the mappings "Office mail identity
  mapping" and "Chat name" (an Ed25519 signature over the account's `uuid` and the mailbox, asked for when the owner's signed setting says `on`; no claim to an acting session), offers Drive's `roles`,
  makes the application `content-guard-commands` and gives the business system's group the right to read scope mappings and events. Live objects, with a
  receipt and a rollback. The business system (`custom_hr/content_guard.py`) signs, compares every five minutes and tells the owner.
- **Relies on (2026.8.7):** `Tenant.impersonation` and the capability `can_impersonate` in `root/config/`; `User.uuid`, read only in the API;
  `token.session.user` staying the administrator's in an impersonation; an exception in a mapping leaving the claim out; `check_access`; the
  user list's `groups_obj` and `is_superuser`; `Role.assign_perms` and `Group.roles`; the package `cryptography` in the server's image; `events/events/` (filter `actions`, `ordering`, `context.http_request.path` and
  `request_id`, `context.model`), no event for a recovery link's `FlowToken` or the tenant; `core/users/me/` and `core/brands/current/`.
- **Upgrade:** **re-check:** `check(profile)` is `[]`; a made-up person with a typed mailbox is refused at webmail (`mailbox_approval` at `on`), a flow edited and put back is listed, one with an approved mailbox gets in. The owner is told
  once when the update changes authentik's own mappings. A renamed field is loud (`not_read`, told after an hour) or refuses mail; it never gives a mailbox.
- **Workaround to retire:** when authentik can keep one attribute from its administrators.
- **Tests:** `tests/test_content_guard.py` (the real texts, authentik as a stand-in).

### AUTHENTIK-25 Full rights only for a while, through one separate account

- **What and why:** nobody holds full rights in daily work (owner, 27 December 2026; P28). `integrations/authentik/full-rights/full_rights.py` makes the
  account, group and flow `full-rights`, the application `full-rights-commands` (checks the business system's Ed25519 signature), a notification
  rule without recipients that ends what is over at the next event, and a role that lets the business system read events and expression policies.
  `move` takes `is_superuser` off every other group. The invitation service also accepts an invitation the business system signed. Live objects, with
  receipts, a rollback and a way back.
- **Relies on (2026.8.7):** the login stage storing the end of the session as a fixed time; sessions being looked up by `expires`; an inactive
  person being signed out at the next request; a policy changing `pending_user` in the plan before the login stage; `re_evaluate_policies`;
  policies running inside the request; notification rules evaluating their policies for every event (worker); `GroupParentageNode`; `Role.assign_perms`;
  guardian's `RoleModelPermission` and `RoleObjectPermission` with rising numbers; authentik's managed role `ak-managed-role--user-<number>`; the names
  `authentik Admins` and `default-email-transport`; the recovery link of authentik's own page being a `FlowToken`; `BlueprintInstance.enabled`; `User.uuid` staying
  the same when an account is renamed; an event with an action of our own (`custom_full_rights_open`) reaching the notification rules.
- **Upgrade:** **re-check:** "Real authentik" (`.github/workflows/full-rights-real.yml`) passes with the new version, then `check(profile)` is `[]`
  and one window opens and ends. An update could make a group superuser again: `state()` shows `only_way_to_full_rights`.
- **Workaround to retire:** when authentik can give full rights for a limited time.
- **Tests:** `tests/test_full_rights.py`, `integrations/authentik/full-rights/test_native.py`.

### AUTHENTIK-26 Outside readers: an own way in, for a time, to the ERP only

- **What and why:** auditors read in the business system with a passkey of their own laptop, which nobody else may use (owner, 28 December 2026; P414). `integrations/authentik/outside-reader/outside_reader.py` makes a group,
  two flows with their stages and policies, a redirect step right after the name in the ordinary sign-in flow, a policy on every authorization flow, a policy in the place of the staff groups on the ERP's applications, a claim and the
  application `outside-reader-commands`. Every other application without a staff group gets a plain rule "not this group" (mode "all") and a policy with its text. Live objects, with a receipt, a rollback and `everybody_out`. The browser block has an optional setting `outside_readers`.
- **Relies on (2026.8.7):** the redirect stage's mode `flow` with `keep_context` handing on `pending_user` and the address to go back to; `authentication: require_redirect`; `ReevaluateMarker` dropping a step whose
  policy says no; a policy changing `flow_plan.context`; the deny stage's text from `deny_message`; an invitation deleted when it is opened and `continue_flow_without_invitation`; `device_type_restrictions` when a key is made and `webauthn_allowed_device_types` per
  step at the sign-in; `auth_method_args.mfa_devices`; `session_duration` as a fixed end and `terminate_other_sessions`; the login event's `context.http_request.path` naming the flow; `check_access`; `goauthentik.io/user/can-change-*`;
  authentik's list of kinds (`mds/aaguid.json`) knowing Windows Hello; an external account not opening the user pages; policy results not kept (`AUTHENTIK_CACHE__TIMEOUT_POLICIES=0`);
  for our own computers (P415): the WebAuthn user id made from the account (`User.uid`), so a second account keeps the two passkeys apart; an account that is off refused at the login step; the redirect stage's mode
  `static` leading to the ERP's page for the first time there; a policy's `redirect` in the plan's context as the address after the last step (`flows/views/executor.py`, `_flow_done`);
  without a name (1 January 2027): what AUTHENTIK-27 says of a validate stage without a person, and a redirect stage handing on `auth_method_args` and `pending_user` of a key proven in the flow before;
  for a guest's Android phone: a step's policies asked again in the request that brings the answer, before the step reads it (`flows/views/executor.py`, `dispatch`; `flows/planner.py`, `next`), the next step then taking that request;
  the question kept in the plan, not in the step (`PLAN_CONTEXT_WEBAUTHN_CHALLENGE`, `.../device_challenges`); `invalid_response_action: restart`;
  a negated group binding answered by the engine itself (`policies/engine.py`, `compute_static_bindings`), while a policy that raises an error gives the binding's `failure_result` (`policies/process.py`).
- **Upgrade:** **re-check:** "Real authentik" (`.github/workflows/full-rights-real.yml`) passes with the new version, `check(profile)` is `[]`, then step 6 of the tool's README. **Loud** if a name changes (nobody from outside gets in); a login event without its
  path refuses too.
- **Workaround to retire:** the notice on the page of a refused application, when authentik shows a flow policy's text there (`handle_no_permission_authenticated()` without the result).
- **Tests:** `tests/test_outside_reader_signin.py`, `tests/test_outside_signin.py`, `integrations/authentik/outside-reader/test_native.py`.

### AUTHENTIK-27 The passkey at once, without a name; two lines less on every page of the sign-in

- **What and why:** the owner (28 December 2026) did away with typing a mail address before the passkey, and with the lines "Powered by authentik" and the language choice. `integrations/authentik/signin-page/signin_page.py`
  makes two flows, a passkey stage, a redirect stage, a deny stage and four policies (a fifth, two steps into the outside readers' own flow and their own passkey step behind the staff's, with the setting `outside_readers`), one link in the footer (tenant `footer_links`) and one marked block in the brand's style sheet. Live objects, with a receipt, `switch_off` and `rollback`.
- **Relies on (2026.8.7):** a validate stage without a person asking for any passkey and setting `pending_user`, `auth_method_args.device` and `mfa_devices`; a held login narrowing it to that person, read from the request's user, which a policy may set for that one request; a policy that ends a login just before the login step and keeps the plan, after it asked `PolicyEngine` about the login step the way `flows/markers.py` does (`plan.bindings`, the context of the plan); every policy of a step run in the web process itself (`policies/engine.py`, `task.run()`); `SESSION_KEY_IMPERSONATE_USER`; user switching off in the brand (`flow_user_switch` empty: with it, "add a user" would end the first login); a policy changing `flow_plan.context["redirect"]`
  and the session; the plan's `.../device_challenges`; the executor choosing its method after the policies ran (a forgotten page); `last_login_uid` in the session of the authorization page (`prompt=login` asked twice without it); the redirect stage's mode `flow`.
  On the page: the brand's style sheet written into the page with `>` escaped (so our block has none); `ak-brand-links` with the line as its last `li`, `[part="locale-select"]` in `ak-flow-executor`, its `slug` attribute, and in `ak-stage-authenticator-validate-webauthn` the parts `ak-form-static`, `ak-empty-state` and `button.pf-m-primary`.
- **Upgrade:** **re-check:** "Real authentik" (`.github/workflows/full-rights-real.yml`) passes with the new version: `test_page.py` fails when one of the lines or authentik's own words come back. Then `check(profile)` is `[]`.
- **Workaround to retire:** the style sheet's words, when authentik lets a stage carry its own; the note for `prompt=login`, when authentik asks once.
- **Tests:** `tests/test_signin_page.py`, `integrations/authentik/signin-page/test_native.py`, `test_page.py`.

### AUTHENTIK-28 App passwords are not for people

- **What and why:** people sign in with a passkey (owner, 21 December 2026; P360). `integrations/authentik/app-passwords/app_passwords.py` adds to authentik's
  database a trigger on `authentik_core_token`, its function and a small table, all named `unformat_app_passwords`, and the role `app-passwords-reader`. The trigger gives an
  app password of an account that is not on the list a short end, or refuses it, and writes an event `custom_app_password`. The business system
  (`custom_hr/app_passwords.py`) alerts on that event and tries the rule daily.
- **Relies on (2026.8.7):** the table `authentik_core_token` with `token_uuid`, `key`, `intent`, `user_id`, `expires`, `expiring`, and the intent `app_password`; every kind
  of token stored in that table; an ended app password opening nothing; the columns of `authentik_events_event` and `id`, `username` of `authentik_core_user`; `model_created` and `model_updated`
  naming the token's number without dashes (who did it); `core/tokens/` letting an account make and delete its own; the permission `authentik_core.view_token` showing no value.
- **Upgrade:** **re-check:** "Real authentik" (`.github/workflows/full-rights-real.yml`) passes with the new version (it updates a database with the trigger in place), then
  `check(profile)` is `[]`. **Loud** if a column is renamed: authentik starts, storing a new token fails, and the daily check alerts. Look for new kinds of token that work like an app password: that would be **silent**.
- **Workaround to retire:** when authentik can forbid app passwords for people.
- **Tests:** `tests/test_app_passwords.py`; `test_native.py`, `test_copy.sql` and `test_business_system.py` in the tool's folder.

### AUTHENTIK-29 App-keys gates and the app's enrollment flow (P82)

- **What:** objects made in authentik by `integrations/authentik/app-keys/configure_app_keys.py` (made against
  2026.8.7): four expression policies (`app-keys-signin`, `-setup`, `-invitation`, `-enrolled`), each bound negated
  with failure result true to a deny stage placed right after every passkey setup and sign-in stage of every flow
  except recovery and exempt flows; the flow `erp-mobile-enrollment` (invitation, invitation gate, a WebAuthn setup
  stage, a prompt stage with the fields `app_key_attestation_object` and `app_key_client_data`, enrolled gate); every
  WebAuthn setup and validate stage set to "authentik: Unknown devices" plus the two Apple types, user verification
  required, `last_auth_threshold` 0 (steps that no gate follows: Apple types only); every proxy provider's
  `intercept_header_auth` off (also in `configuration.json`); people's app passwords and API tokens stay (AUTHENTIK-28
  has their rule); the groups for Apple users and for invitation issuers; and, per person, the attribute `app_keys` (signed records of
  enrolled app keys, with their chain's serials). **P173 adds:** the policies `app-keys-suspended`, `-session` and
  `-command`; the deny stages `app-keys-deny-suspended` (after every sign-in gate, after the setup gate of a
  setup-and-sign-in flow, and first in every authorization-designation flow) and `app-keys-deny-session` (after every
  sign-in step of a gated flow, and second in every authorization flow); in the session the mark
  `app_keys_second_device_limited` and, once the sign-in opened its first application, `app_keys_slot_taken`; the flow
  `erp-tablet-enrollment` (the phone flow's stages, shared); the scope mapping `app-keys-device-claim` (scope `openid`)
  on the providers the profile names; the policy `app-keys-authorize` bound to every authorization-designation flow
  itself; the application `app-keys-commands` (no provider) with `app-keys-command` bound to it; the group `Tablet Key Invitation Issuers`; per person the attribute
  `app_keys_suspension`; per record the kind `tablet` and the unsigned fields `purpose`, `reason`, `public_key_cose`,
  `public_key_spki`.
- **How:** objects and settings made by a script in `ak shell` (`configure_app_keys.sh check | apply | rollback`),
  with a full dump and the before-state saved root-only before each apply. A rebuilt sign-in service gets them by
  running it again; the private companion names the profile and where the files are kept.
- **Upgrade:** **re-check**: `configure_app_keys.sh ... check` (every gate "gated", no ungated sign-in path, no
  proxy reading the Authorization header, the suspension gate first in every authorization flow,
  the device claim present on the named providers), also after any new flow or provider, and after any tool that
  sets a provider's property mappings (it can drop the device claim: run `apply` again), `native-test` and
  `smoke.sh` on the test service. **Silent** if a new flow or stage type signs people in (the check
  lists it as ungated) or if authentik starts honouring device-type restrictions differently.
- **Known by name:** the flows of two other tools, whose own guard is looked for instead of ours: `outside-reader-signin` and
  `outside-reader-passkey` (AUTHENTIK-26; their passkey steps are left as they are), `computer-signin` and `computer-unlock`
  (the phone's code on a computer). A tool that renames its flow or guard changes `OWN_RULES` in `configure_app_keys.py` too.
- **Tests:** `tests/test_app_keys.py`, `integrations/authentik/app-keys/test_native.py` and `test_apply.py` (both on a real
  authentik in `.github/workflows/full-rights-real.yml`), `smoke.sh`.
- **Workaround to retire:** partly. If authentik lets us add our AAGUID to its device-type list and keeps the whole
  attestation (format and chain), the prompt step and the "Unknown devices" restriction can go (authentik #16049 asks
  for AAGUID management; not yet posted by us).

### AUTHENTIK-30 authentik internals the app-keys gates read (P82)

- **What:** the gates rely on, at 2026.8.7:
  - `WebAuthnDevice` fields `aaguid`, `credential_id`, `public_key` (base64url COSE), `attestation_certificate_pem`
    (the first `x5c` certificate only), `last_used` (empty until the first sign-in), `user`, `confirmed`; no format,
    chain or backup flags are stored;
  - the setup stage stores a key of any unknown AAGUID when "Unknown devices" is allowed, and its "packed" check
    passes any chain (py_webauthn without roots);
  - the validate stage checks device types only for keys that have one, and puts verified keys in
    `auth_method_args` (`mfa_devices`, or `device` for a sign-in without a user first);
  - the flow plan context keys `pending_user`, `prompt_data`, `invitation`, `invitation_in_effect` and
    `goauthentik.io/stages/authenticator_webauthn/challenge` (still present after the setup stage);
  - stage policies re-evaluated before the next stage with `flow_plan` in the request context, and a negated
    binding's failure result not negated (an error keeps the deny step); the invitation stage leaves out expired
    invitations through its model's manager, and the gate checks the expiry again;
  - py_webauthn's `known_root_certs` names `google_hardware_attestation_root_*` (2 to 5 at 3.0.0), and
    `salted_hmac` with authentik's secret key.
- **Upgrade:** **re-check.** Read the WebAuthn setup and validate stage code, the device model and the invitation
  stage on the new version, then run `native-test` and `smoke.sh`. **Silent** if a field changes meaning (for example
  if the stored certificate became the root) or Google's roots are renamed: the gates would refuse everyone, which
  is visible but not an error in the logs.
- **Tests:** as AUTHENTIK-29.

### AUTHENTIK-31 authentik internals the device rules rely on (P173)

- **What:** at 2026.8.7, the device rules (`integrations/authentik/app-keys`, P173) rely on:
  - the validate stage saving the assertion's signature counter on the device (`set_sign_count`) before the next
    stage, and refusing a counter that does not grow (py_webauthn); the route is read from it;
  - `auth_method_args` of the flow plan being copied into the login event (`on_user_logged_in`), which is kept inside
    the session (`SESSION_LOGIN_EVENT`) and read back by `get_login_event(token.session)`; event context keys with
    "key", "token", "pass" or "secret" are masked, so ours avoid them;
  - scope mappings evaluated with `token` (whose `session` is the sign-in session) for the ID token and userinfo,
    merged in scope-name order;
  - stage policies run in the same process (not a subprocess) when the worker is not a daemon, so a gate can change
    the plan context and the session; `ReevaluateMarker` without the policy cache;
  - the session's `expires` from `set_expiry` checked on every load and expired sessions removed every 5 minutes
    (`clean_expired_models`), with back-channel logout through `AuthenticatedSession` deletion;
  - deleting an `AuthenticatedSession` sending back-channel logout and deleting its access tokens, while refresh and
    device tokens only lose their session (`SET_DEFAULT`), so the module deletes them itself;
  - a stage policy run in the same process (`PolicyProcess.run`) sending its result, with the binding and the whole
    policy text, through a pipe before the engine reads it: a result over the pipe's buffer (64 KiB on Linux) blocks
    the request for ever (seen on test 2 December 2026; added to authentik #20120), so each rendered policy stays under
    48 KiB;
  - a flow's own policy bindings checked when an app's sign-in is planned, with the flow as the request's object, an
    authorization flow without steps redirecting straight back to the app (`requires_flow_executor`);
  - a `GET` with an `Authorization` header being the caller's own doing: a browser sends its cookie by itself, never this
    header. authentik answers a wrong token with 403 and takes an empty one for none, so the command policy reads the
    header itself;
  - an application's access check (`GET /api/v3/core/applications/<slug>/check_access/`): no permission needed, the
    caller as the policy's user, the API request as its HTTP request, `passing` only for non-administrators; the
    policy test API, by contrast, answers non-administrators with `WrongAppError` for an expression policy;
  - a stage binding with `re_evaluate_policies` evaluated again on every request of that stage, the answer's POST
    included, before the stage reads it, with the DRF request (`data`) as the policy's HTTP request; a failing
    binding policy leaving the stage out (the userHandle check, K16c, on the passkey sign-in steps, whose bindings
    get `re_evaluate_policies` on and mode `all`); the WebAuthn `user.id` being the person's `uid`;
  - guardian roles attached to groups (`Role.groups`).
- **How:** no patch; objects made by `configure_app_keys.sh apply`, as AUTHENTIK-29.
- **Upgrade:** **re-check**: read the validate stage, the login signal, `IDToken.new` and `UserInfoView.get_claims`,
  the session store, the OAuth token models' `session` links, `PolicyProcess.run` and the pipe, the flow planner's
  `requires_flow_executor` and the applications' `check_access` on the new version, then
  `native-test` (it builds the ERP's ID token through `IDToken.new`) and `smoke.sh` (it calls the access check with
  an issuing account's token). **Silent** if the counter stopped being saved (every sign-in would become `qr`: no
  approvals on the phone, visible to people) or if the test API began running policies in a subprocess or with a
  context of its own (the calls would fail: visible to the ERP).
- **Workaround to retire:** partly. If authentik exposes the authenticator's attachment or transports to policies,
  or offers per-user session limits and an idle timeout (discussions #10104, #14304; not posted by us), the counter
  rule and parts of the session gate can go.
- **Tests:** `tests/test_app_keys.py` (Devices), `test_native.py` (P173 block), `smoke.sh` (command).

### AUTHENTIK-32 Sign-in with two characters from the phone app

- **What and why:** a person types two characters at a computer after the fingerprint on the phone (owner, 1 January 2027; P422). `integrations/authentik/phone-signin/phone_signin.py` makes the flows `computer-proof`, `computer-signin` and
  `computer-unlock` with their stages and policies, and the application `phone-signin-commands`. Live objects, with a receipt and a rollback. Today's sign-in is only read.
- **Relies on (2026.8.7):** policies changing `pending_user`, `auth_method` and `auth_method_args` in the plan before the login stage; `re_evaluate_policies`; a prompt field's `initial_value_expression` with the request's session; the shared cache
  (`django.core.cache`, its `add` giving a place once only); a bound rule's target being `policybindingmodel_ptr_id`; `check_access`; a rule that raises an error writing what was typed into an event (so ours catch everything, and `admit` takes what was typed out of the plan); the login event keeping `auth_method_args` and `get_login_event` finding it for a session (the strike ends that login by it); the same of `signin-page/`, whose reader it uses.
- **Upgrade:** **re-apply** (the fingerprint), then **re-check:** `test_guards.py` passes with the new version, `check(profile)` is `[]`. Until then this way is closed by itself and the QR code works.
- **Workaround to retire:** when authentik offers a sign-in approved on another device that keeps our guards.
- **Tests:** `integrations/authentik/phone-signin/test_guards.py`, `tests/test_phone_code_signin.py`.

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

- **Theirs, left as it is (seen on 29 December 2026):** after cutting and pasting, ownCloud Web 12.5.0 says "2 items were copied successfully", although they were
  moved. Its `useFileActionsPaste.ts` empties the clipboard before the work is done and then takes the kind of transfer from it; the same on its main branch.
  Not reported upstream yet.
- **Files looked at before the upload (P17, 1 January 2027; made against ownCloud Web 12.3.6 and 12.5.0, read in their sources):** the last block of the script puts itself before
  `$uppyService.uppy.addFiles`, which it finds at `#owncloud`'s `__vue_app__`, and shows a refusal through the store `messages` (`showErrorMessage`). **Upgrade: re-check** in the browser: pick a program,
  drop a folder with a locked file, and see the sentence. **Silent** if `uppyService.ts` no longer passes every picked and dropped file to `addFiles`. Test: `tests/test_drive_file_rule.py`.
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
  (`workspace-20261231-erp.js` in `web-with-picker.json`, from 31 December 2026: sharing waits, DRIVE-12, and version history, OFFICE-31; before it
  `workspace-20261224-erp.js`, from 24 December 2026: Ctrl+Tab to the Desk's application
  switcher instead of Alt+Tab, P198; before it `workspace-20261222-erp.js`, from 22 December 2026: the locale region
  and the recent list without times); change it whenever the script changes, or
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
- **The Desk's colour theme (P198):** `workspace.js` sets Drive's `--oc-color-*` variables (backgrounds, text, borders, the `brand`,
  `primary` and `passive` swatches, the folder icon) with `!important`, because Drive writes its theme on the page itself. The
  `danger`, `warning` and `success` swatches stay. **Upgrade: re-check** the file list, a dialog and the bar in light and dark. **Silent** if a variable is renamed: that part then keeps upstream's
  colour. Test: `tests/test_desk_colours.py` (values and names; no upstream page).

- **The owner's look, 29 November 2026 (P111, P53):** the copy of the pane on `/account` gets Drive's own look
  for the open page (classes `oc-button-primary oc-button-primary-raw-inverse active` on Preferences, passive on
  the others, `#nav-highlighter` moved under Preferences; before, the highlight stayed under the page Drive had
  open and Preferences' icon turned white on white under the mouse) and is hidden below 640 px, where Drive
  itself draws no pane. `/files/spaces/projects` is switched to Drive's table view whenever the person has not
  pressed the tiles button since signing in (P267, 15 December 2026; before, only on a narrow screen), by pressing
  Drive's view buttons (`.viewmode-switch-buttons button`, classes `resource-table` and `resource-tiles`, the shown
  one `aria-pressed="true"`; labels as a fallback). The person's own press (a trusted click) is kept in
  `sessionStorage` `uf-drive-view` with the sign-out mark `cloud_logout_epoch`; a narrow screen always gets the
  table. The script tells the Desk
  `{type: 'ready', signedIn}` and answers `{type: 'find', text, round}` by opening Drive's own results page
  `/files/search/list?term=<text>&provider=files.sdk` (`{type: 'found', round, ok}`). It answers the editor's
  mode question and colours its ✕, ⋮ and file menu over a dark editor (`body.uf-editor-dark`). **Upgrade:
  re-check** the Preferences highlight, the narrow width (640 px), the view buttons (their classes and
  `aria-pressed`) and the search route;
  **silent** if any of them changes. Test: `tests/test_desk_top_bar.py` (static).
- **File tabs (P277, 16 December 2026; checked on oCIS 9.0.0-rc.3):** a block of the same script, inside the Desk
  only. It reaches ownCloud Web's router (vue-router 4) through the Vue app on `#owncloud`
  (`__vue_app__.config.globalProperties.$router`, set by Vue on the element it is mounted on; not a documented
  interface) and adds a `beforeEach` guard: once the Desk has said it keeps file tabs, a navigation to an editor route
  (`/external-onlyoffice/…`, `/external/…`, `/text-editor/…`, also under `/vault/`) of another file than the one open
  is held and offered to the Desk, which answers "open here" or "elsewhere"; the router's first navigation is never
  held. The file is told apart by the route's `fileId` query. It reports the page's address and, for the text editor,
  whether `#app-save-action` is enabled (unsaved), and presses it before the Desk closes the file. It wraps
  `window.open`: a same-origin editor address or `/f/<id>` link (Drive's Open dialog, P275's recent files) goes to
  the Desk as a file tab; a Drive page inside a Drive page (the dialog's file list) hands it to its parent page
  (`window.__ufOpenFile`); anything else, or without the Desk, opens as before. **Upgrade:
  re-check** opening a second file from inside an open one (the tab row appears, the first file stays alive), the
  route names and the `fileId` query; **silent** if `__vue_app__` or the router go (files then open in place as
  before P277, one replacing the other). Test: `tests/test_desk_file_tabs.py` (node, with a stand-in router).
  **Thin clients only (owner, 18 December 2026):** on a PC the Desk says "new-tabs" instead of "file-tabs"; the same
  `beforeEach` guard then opens the editor route in a new browser tab (`window.open` from the person's click, the new
  tab's `opener` cut) and keeps the page; a blocked tab opens the file in place. **Upgrade: re-check** on a PC that a
  second file opens in a new browser tab from Drive inside the Desk.

- **The Open dialog over the editor (P275, owner, 16 December 2026; made against oCIS 9.0.0-rc.3, Web of that
  release):** Drive's "Open" in the editor's file menu shows Drive's own file list in embed mode inside a modal
  (`.oc-modal.open-with-app-modal`, an iframe of the Files app with `embed=true&embed-target=file` and
  `embed-file-types=<the editor's kinds>`, Drive's Cancel button `.files-embed-actions [data-testid="button-cancel"]`;
  a pick opens the editor route in a new tab). The last block of `workspace.js`:
  - in the page holding the dialog, a style of ours sizes `.open-with-app-modal` to 87% of the width and height
    (Drive's own: 80% by 60%) and lets its body and iframe fill it; Esc there presses the iframe's Cancel;
  - inside the dialog's list (same origin, recognised by `embed=true` and `embed-target=file`), Esc presses Cancel
    unless one of Drive's own menus or windows is open there (`.oc-modal`, `.tippy-box`, `.oc-drop`);
  - a section of ours, `#uf-recent`, after `#web-nav-sidebar .oc-sidebar-nav`: the ten files changed last, from
    Drive's search (`REPORT /remote.php/dav/spaces/` with `oc:search-files`, KQL `mtime:"last 7 days"`, then
    `"last 30 days"`, `"this year"`, `"last year"` until ten are found; folders, kinds not in `embed-file-types` and
    the file open behind the dialog (`fileId` of the parent page) left out), with the token Web keeps under
    `oc_oAuth.user:*`; a click opens `/f/<file id>` in a new tab and presses Cancel. Drive's search has no
    "changed by" and no record of opens.
  **Upgrade: re-check** on the test site: the dialog's size, Esc in the list and on the dialog, Esc with the list's
  New menu open, the recent list and a click on it. **Silent** if a class, the test id, the embed parameters or the
  KQL `mtime` values change (the dialog keeps Drive's own size, Esc does nothing, or the list is not shown).
  Test: `tests/test_drive_open_dialog.py` (static).

- **Recent files in Drive's left pane (P268, owner, 20 December 2026; made against oCIS 9.0.0-rc.3, Web of that
  release):** a block of `workspace.js` before P275's, everywhere except Drive's file pickers (`embed=true`). A
  section of ours, `.uf-drive-recent`, after each `#web-nav-sidebar .oc-sidebar-nav` (also in the Preferences copy
  `#uf-account-nav`, where the copied markup of the list is replaced by a live one), hidden under
  `.oc-app-navigation-collapsed`: heading "Recent", the ten files changed last from the same search as P275 (`REPORT
  /remote.php/dav/spaces/`, `oc:search-files`, KQL `mtime:"last 7 days"` widened to `"last year"`, folders left
  out), with the token Web keeps under `oc_oAuth.user:*`, asking as a script; "No recent files yet." or "Recent files
  could not be loaded." otherwise. A click calls `window.open('/f/<file id>')`, which P277's wrapper hands to the
  Desk. The list shows names only (owner, 22 December 2026). The script's file name is `workspace-20261231-erp.js` (from 31 December 2026). **Upgrade: re-check** on the test site the list under
  the pane's entries (a space, Shares, Preferences), a click inside the Desk on a PC and on a thin client, and the
  folded pane. **Silent** if `#web-nav-sidebar`, `.oc-sidebar-nav`, the token key or the KQL `mtime` values change
  (the list is not shown, or says it could not be loaded). Test: `tests/test_drive_recent.py` (node, with a
  stand-in page).

- **"Send to…" in Drive's right-click menu for LocalSend (P326, owner, 20 December 2026; made against oCIS 9.0.0-rc.3,
  Web of that release; not yet tried on the test site):** ownCloud Web's extension point for file actions
  (`registerExtension` / the `action` extensions of an app) needs an app package built and registered in `apps` of
  the Web configuration; the item is only for thin clients and is switched on by the Desk at run time, so it is drawn
  by `workspace.js` instead (block "P308"), the way P268's and P275's parts are. It relies on: the file rows and tiles
  carrying the file id in `data-item-id`; the menu that a right-click or a row's ⋮ opens being `#oc-files-context-menu`
  with a `ul` of `li` items holding `button`s (our item copies the first item's classes and is appended to the first
  `ul`), hidden through its tippy instance (`[data-tippy-root]._tippy`) or Escape; and the file id's form
  `<space id>!<item>` (the space is the part before `!`). The file's path comes from `PROPFIND
  /remote.php/dav/meta/<id>` (`oc:meta-path-for-user`), its kind, size and folder-ness from `PROPFIND` with `Depth: 0`
  under `/dav/spaces/<space>/<path>`, its bytes from `GET`. **Upgrade: re-check** on the test site, on a thin client
  (or a browser marked `?thinclient=1` with a stand-in service): the item on a PDF in Personal, in a project space and
  in a shared file; not on a folder or an `.exe`; the menu closing on a press. **Silent** if the row attribute, the
  menu id or the meta path property change: "Send to…" just does not appear. Test: `tests/test_desk_localsend.py`.

### DRIVE-2 Mail attachment picker

- **What:** `integrations/drive/mail-picker.js` ("for ownCloud Web 12.5.0"): Web's embed
  messages `owncloud-embed:file-pick` / `owncloud-embed:cancel`, `resource.webDavPath`,
  `/config.json`, downloads over `/dav/`.
- **Workaround for Web's start-up (30 November 2026, P126):** Web's sign-in can drop the address's one-time code
  before the script runs, so the picker never armed. The script also takes the code from the window's name, which
  Mail sets to `office-file-picker-<code>`; a name never restarts the 10-minute limit, and a pick clears it.
  **Re-check** on upgrade whether the address keeps the code through sign-in; if so, the fallback can go.
- **Names the place first (P182, 29 December 2026):** Mail is told space and path; only when it asks for it does the file itself go over. A Mail that does not
  answer within 1.5 seconds gets the file as before. Relies on `/spaces/<id>/` in `resource.webDavPath`; any other path sends the file (**silent**, one more copy).
- **Upgrade:** **re-check** attaching a Drive file in webmail. Loud (error in the picker).
- **Tests:** `tests/test_desk_mail_files.py` (the place), `tests/test_mail_picker.py` (the script in Node with stand-ins for the browser; skipped without Node).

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
  `/graph/v1.0/me`, `/me/drives`, tags; WebDAV; `/app/list`. All of them use Drive's inner address: at the public one the proxy
  refuses `/auth-app` and every `Authorization: Basic` but a public link's (user name `public`), because an app token is a sign-in
  without a passkey (P198; route `drive-app-tokens` in `tools/prepare_ingress.py` and `deployment/production/drive.traefik.yaml`).
  oCIS takes app tokens only as Basic (`services/proxy/pkg/middleware/app_auth.go`) and keeps them in `appauth.json` of its data folder.
- **Upgrade:** **re-check.** Loud (errors in worker logs). **Silent** if oCIS takes app tokens another way or at another address: try one from outside, it must answer 403.
- **Tests:** `tests/test_drive_store.py`, `tests/test_retarget_worker.py` (mocked), `tests/test_drive_front_door.py` (every route).

### DRIVE-7a Downloads from a thin client saved into the person's Personal space (P190)

- **What and why:** a thin client has no disk, so a download would be lost at the next start. Our Drive page script
  (`integrations/drive/workspace.js`, `saveDownload`) accepts a file from the Desk and saves it in the person's own
  Personal space, folder `Downloads`, with the person's own sign-in token (never overwriting: a taken name gets
  " (2)", " (3)"). It uses Graph `/graph/v1.0/me/drive` for the space id and WebDAV `MKCOL`, `HEAD` and `PUT` under
  `/dav/spaces/<id>/Downloads/`. oCIS ignores `If-None-Match: *` (tried on the test site: the second file with the same
  name overwrote the first), so the name is looked for with `HEAD` first.
- **Upgrade:** **re-check** on the test site with a made-up person: a file handed over appears in Personal, Downloads;
  a second file of the same name becomes "name (2)"; the page's own token location (`oc_oAuth.user:`) is unchanged.
- **Tests:** `tests/test_downloads_to_drive.py`.

### DRIVE-7d Files listed and read for a thin client's web browser (P219)

- **What and why:** the Desk's "Add a file from Drive" (the Web app on thin clients) asks our Drive page script
  (`integrations/drive/workspace.js`, `webFiles` and `webFile`) for the person's spaces, a folder's contents and a
  file's bytes, with the person's own sign-in token, reading only. It relies on Graph `/graph/v1.0/me/drives`
  (`driveType` `personal` and `project`, a disabled space marked by `root.deleted`), WebDAV `PROPFIND` with `Depth: 1`
  under `/dav/spaces/<id>/<path>` (`d:resourcetype`, `d:getcontentlength`, `oc:size`, `oc:name`; the folder itself is
  one of the answers and is left out by its address) and `GET` of a file. Downloads use DRIVE-7a unchanged.
- **Upgrade:** **re-check** on the test site with a made-up person on a thin client (or a browser marked with
  `?thinclient=1` and a stand-in helper): Personal and a project space are listed, a folder opens, a file is read and
  a file over the limit is refused with `too-large`.
- **Tests:** `tests/test_desk_web_app.py`.

### DRIVE-7b A Drive file resolved and read as a stream for our own link page (P181, P182)

- **What and why:** our link page hands a Drive file to a visitor through the business system, so Drive's address
  and token never reach the visitor and Drive's own public links are not used. `drive_files.resolve` asks WebDAV
  `PROPFIND` (Depth 0) on `/dav/spaces/<space id>/<path>` for `d:getcontentlength`, `d:getetag`,
  `d:getlastmodified`, `d:getcontenttype`, `d:resourcetype`, `oc:fileid` and `oc:checksums` (oCIS answers its own
  SHA1, MD5 and ADLER32; the SHA-256 is computed by us). `drive_files.stream` reads the same address with `GET` as a
  stream. Both use the photo store's account and app token (DRIVE-7). Made against oCIS 9.0.0-rc.3 on
  5 December 2026, from its documentation; not yet tried against a running Drive.
- **Files:** `erpnext_drive_integrations/file_links/drive_files.py`.
- **Upgrade:** **re-check** on the test site: a link made for a file shows its size; the download's SHA-256 in the
  record equals the file's; a file changed in Drive is refused; a folder and a missing file are refused. Loud
  (`drive_unavailable` on the page, a line in the error log).
- **Tests:** `tests/test_file_links.py` (Drive stood in for).
- **Workaround to retire:** no. If oCIS offers a way to lock one version of a file for a keeping period, use it
  for the sent version (P182).

### DRIVE-7e One part of one version of a Drive file, for the phone (P244, #225 need 11)

- **What and why:** a large file of a project's space reaches the phone in parts over a weak signal (`file_links`
  `fetch` with `start` and `version`). `drive_files.part` reads `/dav/spaces/<space id>/<path>` with WebDAV `GET`,
  `Range: bytes=<start>-<end>` and `If-Match: "<etag>"` (the ETag `PROPFIND` answered, DRIVE-7b): we rely on oCIS
  answering 206 with that exact `Content-Range`, and 412 once the file is another version. Anything else (a 200
  with the whole file, another range, a short answer) is refused and never passed on. Made against oCIS 9.0.0-rc.3
  on 13 December 2026 from its documentation (oCIS serves WebDAV downloads with range support); not yet tried
  against a running Drive.
- **Files:** `erpnext_drive_integrations/file_links/drive_files.py` (`_open_part`, `part`),
  `erpnext_drive_integrations/file_links/inside.py` (`fetch_part`).
- **Upgrade:** **re-check** on the test site: a large file fetched in parts adds up to the file (its SHA1 equals
  `X-File-Checksum`); a file changed between two parts is refused (`file_changed`). Loud if oCIS stops honouring
  `Range` (every part answers `drive_unavailable`); **silent** only if oCIS ignored `If-Match` (a changed file
  would still be refused by the `PROPFIND` check before each part, so only a change in the moment between the two
  would pass; the phone's whole-file check against `X-File-Checksum` catches it).
- **Tests:** `tests/test_chat_files.py` (`InParts`, and `DriveAndChatAtTheWire` for the headers and the exact 206).
- **Workaround to retire:** no.

### DRIVE-7c A file sent in chat written to Drive, never over an existing file; the company chat space (P181)

- **What and why:** a file uploaded into a chat room is kept once, in Drive, by the photo store's account
  (DRIVE-7). `drive_files.store` makes the folders (`MKCOL`, as the photo store) and writes the file with WebDAV
  `PUT` on `/dav/spaces/<space id>/<path>`, sent as a stream, with the header `If-None-Match: *`: we rely on oCIS
  answering 412 instead of writing over a file that is there, and on the answer's `OC-FileId`. Rooms of a project
  use the project's space, in the folder `Chat (rooms)/<room address>`; other rooms use one project-type space
  named "Chat files", created at its first use with `POST /graph/v1.0/drives` (as the photo store creates a
  project's space) and remembered in File Link Settings. A small picture of a chat photo is Drive's own preview
  (`?preview=1&x=256&y=256`, the photo store's call; needs `256x256` in `THUMBNAILS_RESOLUTIONS`, DRIVE-8). Made
  against oCIS 9.0.0-rc.3 on 5 December 2026, from its documentation; not yet tried against a running Drive.
- **Files:** `erpnext_drive_integrations/file_links/drive_files.py` (`store`),
  `erpnext_drive_integrations/file_links/inside.py`, `erpnext_drive_integrations/file_links/inside_rules.py`
  (`chat_home`, `chat_path`).
- **Upgrade:** **re-check** on the test site: a photo sent in a site room is in the project's space under
  `Chat (rooms)`, and the same upload sent again with another request ID makes a second file, never a changed
  first one; a `PUT` with `If-None-Match: *` on an existing path answers 412 (**silent** if oCIS stops honouring
  the header: the path carries the time and a mark of the request, so a clash needs the same second and mark);
  a file sent in a head-office room is in the space "Chat files"; a picture's preview opens. The document worker
  must not pick up the space "Chat files" or the folder `Chat (rooms)` (as for the photo spaces).
- **Tests:** `tests/test_chat_files.py` (Drive stood in for).
- **Workaround to retire:** no.

### DRIVE-7f A file received through LocalSend saved into Personal, Downloads, after the virus scan (P326)

- **What and why:** a file a person accepts on a thin client (LocalSend, P326) is saved by our Drive page script
  (`saveDownload`, asked as `ls-save`) exactly as DRIVE-7a, into the same folder `Downloads`, and the answer waits for oCIS's
  virus scan (DRIVE-10; owner, 20 December 2026, "go, both into this build"): the Desk says "Saved" only once the scan
  passed. It relies on oCIS answering a file still in postprocessing with **425 Too Early**, an upload the antivirus
  step deleted with **404**, a clean one with **200**, to `HEAD` under `/dav/spaces/<id>/Downloads/<name>` (asked every 2
  s for 30 s, then "still being checked"). A name answering 425 counts as taken, so a file being scanned is never
  overwritten. P329 (owner, 20 December 2026, the LocalSend transfer record): the answer also carries the upload's
  `OC-FileId` response header, when oCIS sends one, and the Desk turns it into the link `<Drive>/f/<id>` (ownCloud
  Web's private link) for the record.
- **Upgrade:** **re-check** on the test site with a made-up person: a clean PDF ends "clean" within 30 s; the EICAR
  test file ends "infected" and is gone; with the scanner stopped the answer is "pending". **Silent** if oCIS answers a
  processing file with 200 (the Desk would say "Saved" before the scan) or an infected one with something other than
  404 (it would say "Could not save"). P329: the upload's answer still has `OC-FileId` and `<Drive>/f/<id>` opens the
  file for its owner; **silent** if not (the record then keeps the path only, without a link).
- **Tests:** `tests/test_desk_localsend.py` (`VirusScan`).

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

### DRIVE-10 Every upload scanned by oCIS's antivirus service; an infected file deleted (P273; made against oCIS 9.0.0-rc.3)

- **What:** oCIS runs its `antivirus` service (`OCIS_ADD_RUN_SERVICES` gets `,antivirus` appended in the stack, so a
  profile cannot drop it) with `ANTIVIRUS_SCANNER_TYPE=clamav`, `ANTIVIRUS_CLAMAV_SOCKET=tcp://clamav:3310` (the
  shared scanner on the scanner network; the client is `dutchcoders/go-clamd`, which takes `tcp://`),
  `ANTIVIRUS_INFECTED_FILE_HANDLING=delete` and `ANTIVIRUS_MAX_SCAN_SIZE` (a setting, default `100MB`: only that many
  bytes of a larger file are scanned). `POSTPROCESSING_STEPS` (a setting, default `virusscan`) makes every upload, in
  every space, wait for the scan before it is usable.
- **What we rely on** (`services/antivirus/pkg/service/service.go` at v9.0.0-rc.3): infected → the outcome set by
  `ANTIVIRUS_INFECTED_FILE_HANDLING` (`delete` removes the upload) and oCIS's own "virus found" notification to the
  uploader; a scanner error → outcome `retry`, so the upload stays "processing" and postprocessing tries again with
  back-off (`POSTPROCESSING_MAX_RETRIES`, `POSTPROCESSING_RETRY_BACKOFF_DURATION`, upstream defaults).
- **The download address:** the antivirus service fetches each upload from the address in its event, built from
  `STORAGE_USERS_DATA_GATEWAY_URL` (upstream default `https://localhost:9200/data`). Our oCIS serves plain HTTP behind
  the proxy (`PROXY_TLS=false`), so that default fails ("server gave HTTP response to HTTPS client", seen on the test
  site, 16 December 2026) and every upload waits for ever.
- **Stuck uploads:** uploads whose scan retries ran out, or that waited across an oCIS restart, stay "processing"
  (seen on the test site); `ocis storage-users uploads sessions --processing --restart` scans them again. Set to `http://localhost:9200/data` (setting
  `CI_DRIVE_OCIS_STORAGE_USERS_DATA_GATEWAY_URL`, which must follow `PROXY_TLS` and `PROXY_HTTP_ADDR`).
- **How:** `deployment/stacks/drive.compose.json`, `deployment/stacks/inputs.json`; ranges checked by
  `tools/prepare_runtime.py` (`check_scanner_settings`).
- **Upgrade:** **re-check** on the test site with the EICAR test file: refused and deleted, the uploader told, a clean
  file usable, uploads held while the scanner is stopped. **Silent** if the variable names, the outcome on errors or
  the `tcp://` address form change.
- **Tests:** `tests/test_virus_scanning.py`.

### DRIVE-11 Drive's own public links are off (owner, 29 December 2026; P181; made against oCIS 9.0.0-rc.3)

- **What and why:** a file goes outside through our own link page only, with its code and its record. `OCIS_ENABLE_PUBLIC_SHARING`
  (upstream default `true`, in oCIS since 8.2.0) is `false` by a stack setting, `CI_DRIVE_OCIS_OCIS_ENABLE_PUBLIC_SHARING`.
- **What we rely on** (source at v9.0.0-rc.3): the sharing service refuses a new link, and an internal link opened up, at the one
  place every call goes through (reva `publicshareprovider.go`, `CreatePublicShare` and `UpdatePublicShare`); the same value goes
  out as the capability `files_sharing.public.enabled`, by which ownCloud Web hides "Public links" and "Shared via link".
- **Chosen over** a set of our own role definitions without the permission `PublicLink.Write` (`SETTINGS_BUNDLES_PATH`): that
  replaces all of upstream's roles with a copy to maintain at every upgrade, and works per role, not for everybody. Over a front
  door rule: the calls that make links are many, and share their addresses with sharing between colleagues.
- **What it does not do:** links made before still open; their maker can still change or delete them by a call; a quick link asked
  for where one exists answers the existing one. Internal links (signed-in people only) can still be made.
- **How:** `deployment/stacks/drive.compose.json`, `deployment/stacks/inputs.json`; the value is checked by
  `tools/prepare_runtime.py` (`check_drive_links`). Drive must be restarted, then the editor bridge (DRIVE-5).
- **Upgrade:** **re-check:** set the new release in `.github/workflows/drive-links-trial.yml` and read its result. **Silent** if the
  variable is renamed: links would be on again.
- **Tests:** `tests/test_drive_store.py` (the setting); `integrations/drive/links_trial.py` on GitHub (links on, off and on again:
  Graph, OCS 1 and 2, a whole space, upload boxes, quick links, an internal link opened up, the page in a browser).

### DRIVE-12 Drive's page sends a sharing when the file is ready (owner, 31 December 2026; made against oCIS 9.0.0-rc.3 and its Web)

- **What:** a block of `workspace.js`. Drive's page sends a sharing with a person or a group when the file is ready; until then it says "Checking the file… Keep this page open.", and after 30 seconds "Not shared yet. Try
  again in a minute."
- **How:** the page makes its calls with the window's `fetch`; the block stands in front of it. It holds `POST /graph/v1beta1/drives/<space>/items/<file>/invite` while `HEAD /dav/spaces/<file>`
  answers 425 (being checked, DRIVE-10); no answer to the first question within 10 seconds lets it go on. Every other call passes untouched. The text after 30 seconds goes into the title of Drive's own message
  (`.oc-notification-message-danger .oc-notification-message-title`, only one that begins with "Failed to add share", as many as were held back); no message is hidden. In another
  language of Drive's page its own words stay.
- **Upgrade:** **re-check:** set the new release in `.github/workflows/drive-share-trial.yml` and read its result. **Silent** if Web no longer uses the window's `fetch`, or if the address, the message's
  classes or its first words change.
- **Tests:** `tests/test_drive_share_wait.py` (node, with stand-in answers); `integrations/drive/share_trial.py` on GitHub (the real page).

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
  retry keeper, the AGPL "modified version" notice and the test marker
  (`integrations/onlyoffice/README.md`, `docs/decisions.md` P42).
- **How:** `integrations/onlyoffice/editor-wopi.ejs` (and the unmodified
  `editor-wopi.original.ejs`), mounted read-only over
  `/var/www/onlyoffice/documentserver/web-apps/apps/api/wopi/editor-wopi.ejs`. Injects
  CSS and DOM changes into the editor frame by element ID and uses `Asc` sheet-view
  APIs.
- **Saving state for the Desk's file tabs** (P277, 16 December 2026): `onDocumentStateChange` is always registered
  (upstream registers it only when the WOPI host asks for edit notifications, and our handler still sends those only
  then); it posts `{source: 'cloud-editor-ui', type: 'saving', value}` to Drive (true while changes are saving,
  false once saved). **Re-apply** with the page; **silent** if the event stops firing (a × then closes at once).
- **A cell still being typed in** (P198, 25 December 2026): in spreadsheets the page listens to ONLYOFFICE's internal, undocumented callback `asc_onEditCell` on `Asc.editor`
  (`Asc.c_oAscCellEditorState.editEnd` means done) and posts `{source: 'cloud-editor-ui', type: 'typing', value}`, so the Desk's question about unsaved work names Drive. **Re-check** at every
  ONLYOFFICE upgrade: type in a cell, do not press Enter, choose Sign out: Drive is named. **Silent** if the callback goes.
- **File-tab keys in the other editors** (P277, 16 December 2026): in text documents, presentations, PDFs and diagrams
  (spreadsheets: the "Visible cells" add-on, P275) the page listens on the editor frame's window, before ONLYOFFICE,
  for Alt+PageUp / Alt+PageDown, posts `{source: 'cloud-editor-keys', type: 'file-tab', step}` to `window.top` and
  swallows the Alt release that follows (else ONLYOFFICE's key tips come up). **Re-apply** with the page;
  **re-check** that the keys still move between file tabs and no key tips appear; **silent** if the frame's name
  (`frameEditor`) or the editor path (`spreadsheeteditor`) change.
- **A private view from the first filter or sort** (owner, 22 December 2026): the page wraps eight of the editor's
  filter and sort calls on its API object (`asc_applyAutoFilter`, `asc_applyAutoFilterByType`,
  `asc_reapplyAutoFilter`, `asc_sortColFilter`, `asc_clearFilter`, `asc_clearFilterColumn`, `asc_sortCells`,
  `asc_setSortProps`, names from sdkjs `cell/api.js` at v10.0.0.169; web-apps does not use their return values).
  A call outside the person's own view is held until the view exists, then applied there. **Re-check** at every
  upgrade that these are still the calls the filter menu, the filter window, the sort buttons and Custom sort make;
  **silent** if one goes or a new one is added: that action then works in the current view, as before P61.
- **Sorting is shared; a question before the first sort** (owner, 22 December 2026; decision "Sorting is shared
  (ONLYOFFICE limit)"): ONLYOFFICE's sort rewrites the cells in every view (sdkjs v10.0.0.169 `WorksheetView.sortRange`
  -> `Workbook._doSort`, no view check), so no view keeps a sort private. Three of the wrapped calls are sorts
  (`SORT_CALLS`: `asc_sortColFilter`, `asc_sortCells`, `asc_setSortProps`); the first one after the file is opened
  shows our own dialog (`makeSortQuestion`) in the editor frame before anything else; Sort runs the call with its
  arguments, Cancel drops it. While it is open the page takes every key at the frame's window (capture), because the
  editor takes the focus back after its filter menu closes. **Re-check** at every upgrade whether sorting still changes
  every view (if upstream makes it per view, the question is retired), that these are still the sort calls, and that
  keys typed while asking do not reach the sheet (Esc cancels with the focus on the sheet); **silent** if a sort call goes or is added: that kind of sort then runs without asking.
- **The "Sheet View mode" tip is off** (owner, 22 December 2026): before the first view is entered the page sets the
  editor's `Common.Utils.InternalSettings` key `sse-hide-sheet-view-tip` to true, as the tip's own ✕ does for one
  visit (key read in web-apps v10.0.0.169, `controller/Statusbar.js`). Not a documented setting: **re-check** the key
  at every upgrade; **silent** if it goes (the tip shows again when a person enters their view). Since 30 December 2026 it is set while the file loads.
- **No drawing before the file is open** (owner, 30 December 2026): the page listens to `asc_onDocumentContentReady` and `asc_onCloseFile` on `Asc.editor`, wraps
  `asc_Resize`, `asc_setZoom` and `asc_setSkin`, and stops `resize` on the frame's window, all only while a file is opened again in the same tab (sdkjs v10.0.0.169
  `asc_refreshFile` -> `asc_CloseFile`: the styles are gone until the file is read, and `WorkbookView.resize` draws without them;
  by the code it could stop there; not reproduced). **Re-check** at every
  upgrade with `page_trial.py tab` and `page_trial.py line` (its workflow, started by hand; the ordinary run leaves both out). **Limit:** a change of size in the 0.15 seconds before the file is closed still draws,
  because the sheet's own listener waits that long; the script part (OFFICE-18) covers it. To retire when ONLYOFFICE does not draw a closed file.
- **Only together with OFFICE-16** (30 December 2026): the page makes an own view however many a sheet has. Without the script part that leaves private views out at
  the opening, files would fill up with them. Release the page and the script together, and take them back together.
- **A mark behind the name** when another person of the same full name is in the file: read from the web-apps collection `Common.Collections.Users` (`username`,
  `idOriginal`; v10.0.0.169 `common/main/lib/controller/Chat.js`). **Silent** if it goes: the two share one view again. **Re-check** with `page_trial.py`.
- **The page's own new view** is told from a colleague's by being active from the moment it exists (`asc_addNamedSheetView`), and is not deleted while another view has its
  name (`deleteNamedSheetViews` looks up by name); it asks for its own name again instead (`asc_setName`, by id). **Re-check** both at every upgrade.
- **A new view that gets no name in two tries is deleted** with `asc_deleteNamedSheetViews`, recognised as the object the page made; the page counts the calls of
  `asc_addNamedSheetView` that are not its own, so a view made by hand at that moment is never taken for it. **Limit:** a "ViewN" stays when the deletion is refused too and the
  file is closed before that ends.
- **A new view copies the active one** (sdkjs `asc_addNamedSheetView`): the page goes to Default first when that is somebody else's.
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
- **How:** `integrations/onlyoffice/source/20-filters-kept.patch` (OFFICE-25), since 31 December 2026: a column with nothing inside is left out where a file is opened and
  where a view is read, and the question "is a filter set?" no longer stops at one. It replaces the change our start page made in the built script
  (`editor-wopi.ejs`), which came too late when the script read the file in one go. Repair tool for a saved file: `integrations/onlyoffice/sheetview_sanitize.py`.
- **Upgrade:** **re-check** with `integrations/onlyoffice/faults.py`; drop this part when the untouched editor passes.
- **In the trial:** `filter_trial.py view`, "a column with nothing inside".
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
  a stock editor when a person creates the view; our private view keeper (OFFICE-1) created one on every sheet
  visited until 22 December 2026, so with it opening such a file was enough; since then it creates one at the
  person's first filter or sort. Our empty-filter guard (OFFICE-2) neither causes nor prevents it.
- **Cause:** `Filters.Read_FromBinary2` (`cell/model/WorkbookElems.js`) stores the return value of
  `AutoFilterDateElem.Read_FromBinary2`, which returns nothing, so a date filter read back from a change record
  becomes an empty entry; writing it again throws. Still so in upstream `master` on 3 December 2026.
- **How:** `integrations/onlyoffice/source/20-filters-kept.patch` (OFFICE-25): the element is read and then stored.
- **Second correction, same place:** `AutoFilterDateElem` wrote start and end as whole numbers in the change record, so a date filter by hour, minute or second lost its time
  in a view's copy. Both are written and read as full numbers. It changes the record, so server and browsers must run the same script. A record made by an editor without the
  correction and read by one with it (or the other way) gives a wrong date filter: only with no file open.
- **Upgrade:** **re-check, enforced:** run `tools/onlyoffice_filter_check.py` on the test host and record the result in `integrations/onlyoffice/filter-view-check.json`; the
  tests fail on a new image until then. When it reports fixed on the version we run, bring the owner the result to retire the practice of the
  [upload SOP](sop/spreadsheet-upload.md).
- **Tests:** `tests/test_onlyoffice_filter_check.py`; the check itself needs a Docker host. `model_trial/dates.js` and `filter_trial.py` (part `clean`): a table filtered by an
  hour, a minute and a second, a view made from it; the same rows for two people and for one who joins, and after the file was saved and opened again; the words of the filter
  in the saved file are compared too. Without the time of day in the change record all three are wrong.
  1 January 2027, `tools/onlyoffice_filter_check.py`: the image alone fails to save, with the packed script of OFFICE-25 it saves; both control cases saved each time.
- **Upstream:** reported on ONLYOFFICE/DocumentServer#3954 (comment, 3 December 2026).

### OFFICE-9 Our plugin "Visible cells": Alt+; and paste into visible rows (P253, re-check every upgrade)

- **What and why:** with an AutoFilter on, ONLYOFFICE's paste writes into the hidden rows too, and it has no "select
  visible cells only" (Excel's Alt+;). Checked on 10.0.0 build 169 (14 December 2026): copy, Delete, Ctrl+D and the
  fill handle already skip rows hidden by a filter; paste does not, neither into one cell nor into a selection of
  several areas (it repeats the block at each area). The plugin adds Alt+; (select the visible cells of the selection),
  and, on such a selection, Ctrl+V and Ctrl+D that write only into visible rows, each as one undo step; the same three
  actions are in the cell menu. Guide: [visible cells](guides/visible-cells.md).
- **How:** our own plugin, `integrations/onlyoffice/plugins/visiblecells`, mounted read-only as the editor's plugin
  folder `sdkjs-plugins/visiblecells` (mount `editor_onlyoffice_3`); ONLYOFFICE lists every folder there in its
  `/plugins.json`, and the plugin starts with every spreadsheet (type `background`). Nothing of ONLYOFFICE's own is
  changed.
- **Relies on (re-check at every upgrade):**
  - the Office API calls `GetSelection`, `GetAreas`, `GetUsedRange`, `GetRange("5:5").GetHidden()`,
    `GetRangeByNumber`, `SetValue`, `ClearContents` (9.1 and later; `Clear` until P272), `GetFormula` (documented);
  - **not documented:** the API reads a selection of several areas but has no call that makes one. The plugin
    gives the first range the others as its `areas` and calls `Select()`, finding the editor's own range objects by
    their type, not by a minified name. **Silent** if it goes: Alt+; then does nothing (the plugin reports
    "unsupported" in the console);
  - **not documented, keyboard only:** installed on the document server, the plugin shares the editor's origin and
    listens for Alt+;, Ctrl+V and Ctrl+D in the editor's window, and for `asc_onEditCell` so it stays out of the way
    while a cell is typed in. **Silent** if it goes: the shortcut stops, the cell-menu items still work.
  - **not documented, P272 (16 December 2026), filter window keys:** the plugin finds the open filter window through
    the editor's controller (`SSE.getController('DocumentHolder').dlgFilter`) and drives its own parts: the search
    box, the value list (`cellsList`), the menu (`filtersMenu`, its `li > a` items and sub-menus), `miClear` and the
    OK button. Two editor behaviours it works around: focus moved from the search box straight to a menu link is
    taken back by the sheet, so the box loses focus first; and the value list's own `focus()` marks nothing, so the
    first value is marked. **Silent** if it goes: the keys keep ONLYOFFICE's own behaviour;
  - **not documented, P272, frozen panes:** where the view starts and where the frozen area ends are read from
    `asc_getSheetViewSettings()` by shape (the range with `r1`/`r2`, the column being the key before `r1`; the pane
    with `state: "frozen"` and its first unfrozen cell); the fix uses the documented `ApiFreezePanes` (`Unfreeze`,
    `FreezeRows`, `FreezeColumns`, `FreezeAt`) and `Select`. Listens for `asc_onActiveSheetChanged`. **Silent** if it
    goes: the sheet opens as before (row 1 out of reach);
  - **not documented, P275 (16 December 2026, changed 20 December 2026), Alt and the sheet keys:** no key is taken
    from ONLYOFFICE any more: Alt+PageUp / Alt+PageDown (its previous / next sheet, `cell/model/Shortcuts.js`) and
    Alt+↑ / Alt+↓ (drop-down list, pick from list, filter) go on to it. ONLYOFFICE shows its key tips when Alt is
    released with no other key seen in between; after these keys and after Alt+; the plugin swallows that release of
    Alt (keyup); one of the editor's own windows open is seen by `.asc-window.modal`. ~~Alt+Home / Alt+End between
    sheets and the `file-tab` message on Alt+PageUp / Alt+PageDown~~ (removed 20 December 2026). **Silent** if it goes:
    the key tips show again after these keys;
  - ~~**not documented, P275 (20 December 2026), the note after Alt+;**~~ (removed 23 December 2026, replaced by the
    colour below);
  - **not documented, P275 (23 December 2026), the colour of the Alt+; selection:** the editor's selection canvas
    `#ws-canvas-overlay` (sdkjs `cell/api.js`, the element ids the editor writes into its page) gets a CSS
    `filter: url(#visible-cells-tint-purple)` or `-green` (an SVG `feColorMatrix` added to the page's `body`) while the
    colour is on; it relies on the editor drawing only the selection and its marks on that canvas, with the fill of a
    selection of several areas at 15% (`_drawSelectionElement`). The documented Office API reads the selection to
    tell whether it changed; the editor's events `asc_onSelectionChanged`, `asc_onActiveSheetChanged`,
    `asc_onCanUndoChanged` and `asc_onEditCell` say when to take it away or turn it green. Nothing is written into
    the document. **Silent** if it goes: no colour; Alt+; and the rest work as before;
  - **plugin updates and the editor's caches (found 16 December 2026):** the editor serves `sdkjs-plugins/` under
    its versioned path with `Cache-Control: immutable` (one year) and its service worker caches the same files. A
    browser that already opened a spreadsheet keeps the plugin files it had until the editor's version changes or
    the browser's site data are cleared; an in-place update of this folder does not reach it.
- **Upgrade:** **re-check** on the test site with the guide's checklist (filtered test sheet: Alt+;, paste, Ctrl+D,
  Delete, undo, copy to another sheet; P272: the filter window's keys and a file frozen with its view at row 2; P275:
  Alt+PageUp / Alt+PageDown between sheets with no key tips, Alt+↓ on a drop-down cell and on a filter heading, the
  purple and green colour after Alt+;, also after scrolling).
  Retire the filter keys once ONLYOFFICE's filter window has them itself (the upstream request and pull request
  are in the upstream posts list). Retire the plugin once ONLYOFFICE has "select visible cells" and a paste that
  skips hidden rows of its own.
- **Tests:** `tests/test_onlyoffice_visiblecells.py` (its logic in `tests/onlyoffice_visiblecells.test.js`, wiring,
  config and icons); the editor behaviour is checked on the test site.
- **Upstream:** the feature requests on ONLYOFFICE's forum (visible cells only; paste into filtered rows); the plugin
  is offered to ONLYOFFICE's plugin marketplace.

### OFFICE-10 The editor's region comes from the site's locale, India by default (owner, 22 December 2026)

- **What and why:** ONLYOFFICE takes the format of new and "General" cells (dates, digit grouping, currency) from
  `editorConfig.region`. Our start page passed only the WOPI `rs` value, which oCIS never sends (its collaboration
  service sends the person's language as `ui`, for example `en-US`), so the editor fell back to the language's region,
  the United States: dates m/d/yyyy and groups of three digits. The owner wants Indian formats by default.
- **How:** in `editor-wopi.ejs`, `region` is the site's locale region when Drive passes it, else `rs`, else `en-IN`
  (`CLOUD_REGION_DEFAULT`). The region travels Desk page (`ph-locale-data`, with the look message) -> Drive
  (`workspace.js` keeps it in the browser as `cloud-desk-region` and adds it to its answer to "mode?") -> the start
  page. `lang` is unchanged (the person's language from oCIS). The editor's server settings
  (`local-production-linux.json`) cannot set it: the start page's extra settings (`docs_api_config`) come only from the
  WOPI host's form, which oCIS does not fill.
- **Relies on (re-check at every upgrade):** `editorConfig.region` (documented) and that en-IN groups digits in lakhs
  and crores and shows the rupee in the editor (**not checked** on 10.0.0 build 169 before the test site). A file's
  own cell formats stay as saved: a column saved as m/d/yyyy keeps it.
- **Upgrade:** **re-apply** with the start page (OFFICE-1).
- **Tests:** `tests/test_site_locale.py` (wiring); the editor's behaviour is checked on the test site.
- **Workaround to retire:** no.

### OFFICE-11 India: a typed date shows as dd-mmm-yy (22-Dec-26) (owner, 22 December 2026; re-apply)

- **What and why:** the owner, 22 December 2026: "i want dd-mmm-yy to be default date format in spreadsheet", then
  "go, add 22-Dec-26 to this release". In 10.0.0 build 169 the en-IN region (OFFICE-10) gives a date typed as numbers
  its short date, dd-mm-yyyy (22-12-2026), and en-IN's own list of date formats has no dd-mmm-yy. Our choice, not a
  fault of ONLYOFFICE's.
- **How:** `integrations/onlyoffice/source/50-own-rules.patch` (OFFICE-25), for en-IN only:
  - the reader of typed text (`cell/model/NumFormat.js`, the parser's date part) gives a date typed as numbers (22-12-26, 22/12/2026, 2026-12-22) the format `dd-mmm-yy`
    when the region is en-IN, instead of the region's short date (`getShortDateFormat`). The day and month order is still read from en-IN's short date (day first), so
    05-01-27 is 5 January. A date typed with a month name (22-Dec-26) keeps ONLYOFFICE's own `d-mmm-yy`, which shows the same for days 10 to 31 (5-Dec-26 for the 5th);
  - `[$-14009]dd\-mmm\-yy;@` is put first in en-IN's own list of date formats (Format cells, Date, English (India)). In the editor that list follows the region's short date
    and long date, as ONLYOFFICE builds it.
  - The short date itself is **not** changed: it is also the edit text in the formula bar (22-12-2026, four-digit
    year), built-in format 14 in files and the format of TODAY() and DATE(). Changing it would show two-digit years
    while editing, so retyping a 2045 date would make it 1945, and files would carry it as Excel's "system short
    date". A TODAY() cell therefore still shows 22-12-2026 unless formatted.
- **Upgrade:** **re-apply** with the other patches (OFFICE-25).
- **Year first:** the reader chooses the format in two places, and a date typed with the year first (2026-12-22) takes the other one. The correction of 22 December changed only one,
  so such a date showed 22-12-2026 in the trial of 31 December 2026, although this entry named it. Both places are changed now.
- **Tests:** `rules_trial.py`, "a typed date", in the real editor on GitHub. On the test site, 22 December 2026 (the same change in its first form): with region en-GB the
  entries showed 22/12/2026 (unchanged).
- **Upstream:** none (a choice, not a fault).
- **Workaround to retire:** no.

### OFFICE-12 "Visible cells": extra spaces at the start or end of cell text (P275, temporary; re-check every upgrade)

- **What and why:** ONLYOFFICE's AutoFilter trims cell text (and ignores capitals) when it builds the list of values and
  when it filters (sdkjs v10.0.0.169 `cell/model/autofilters.js` lines 1308 and 5161-5163, `Asc.trim`, which is
  `String.prototype.trim`), while a pivot table compares the text exactly: "MS" and "MS " are one item in the filter
  and two in the pivot. Our plugin "Visible cells" 1.5.0 works around it (owner, 23 December 2026: "1= go, but if the
  spaces are deliberate for alignment, let user press 'undo' so the spaces remain / 2= for remove, give selection dots
  so user can choose whichone to remove and which one to retain / remember this is temporary and when onlyoffice
  fixes, this will go"; screens agreed 24 December 2026): a typed cell loses the spaces at its ends at once (one Ctrl+Z
  brings them back); on opening a spreadsheet that has such cells a note offers a list with a tick per value and column
  to clean them; the same list is in the cell menu ("Extra spaces"). Guide: [visible cells](guides/visible-cells.md).
- **How:** `integrations/onlyoffice/plugins/visiblecells/scripts/spaces.js` (logic and the two commands),
  `spaces.html` and `scripts/spaceswindow.js` (the window), wired in `scripts/code.js`. Nothing of ONLYOFFICE's own is
  changed.
- **Relies on (re-check at every upgrade):**
  - the Office API calls `GetSheets`, `GetSheet`, `GetVisible`, `GetUsedRange`, `GetRange(...).GetFormula()` (an array
    by rows for a range of several cells, the value without format where there is no formula), `GetValue`,
    `SetValue` (a leading `'` makes the text mark, as in Excel), `ClearContents`, `GetActiveCell`, `GetRow`, `GetCol`
    (documented); one `callCommand` is one undo step;
  - **not documented, typing:** `asc_onEditCell` (any state other than `editEnd` while a cell is typed in, `editEnd`
    once the value is saved, sdkjs `cell/view/CellEditorView.js`), read through `Asc.editor.getJsApi()` in the editor's
    window (only where the plugin shares the editor's origin). **Silent** if it goes: typed cells keep their spaces;
    the note on opening and the cell menu still work;
  - view-only: the plugin's `info.isViewMode`, and in the editor's window `getViewMode()` and `isRestrictionView()`.
- **Upgrade:** **re-check** with the guide's checklist (P275, extra spaces). On every new ONLYOFFICE version also check
  whether its filter still merges "MS" and "MS ": when it keeps them apart, **retire** this workaround (remove
  `spaces.js`, `spaces.html`, `spaceswindow.js` and their wiring, this entry and its tests; say so on the issue).
- **Tests:** `tests/onlyoffice_visiblecells.test.js` (the texts, what counts as extra spaces, the two commands on a fake
  Office API, typing, view-only, the note) and `tests/test_onlyoffice_visiblecells.py`.
- **Upstream:** reported on [ONLYOFFICE/DocumentServer#4041](https://github.com/ONLYOFFICE/DocumentServer/issues/4041)
  (24 December 2026).
- **Workaround to retire:** yes, when ONLYOFFICE's filter keeps "MS" and "MS " apart (#4041).

### OFFICE-13 The editor's pages in a browser process of their own (28 December 2026; re-check)

- **What and why:** Desk, Drive and editor share one domain, so the browser ran them in one process: a document that works for long,
  or waits for an answer that does not come, stopped the whole Desk. Every answer of the editor's address now carries
  `Origin-Agent-Cluster: ?1`, which asks the browser for a process of its own. A choice of ours, not a fault of ONLYOFFICE's.
- **How:** a proxy rule. Production: `deployment/production/office-onlyoffice.traefik.yaml` (`office-onlyoffice-own-process`); a site from the
  templates: `tools/prepare_ingress.py` (`office-own-process`). ONLYOFFICE's own web server and service worker stand behind the proxy; the
  service worker keeps no page that is asked with POST, and our start page, the first of the address, is. The first page decides for the window.
- **Limits:** all open documents share that one process, so they still wait for one another. `alert()` and `confirm()` in a document stop the
  whole window as before; ONLYOFFICE shows one when its parts have not loaded within 30 seconds (`main/index.html`, `requireTimeoutID`).
  A browser that is short of memory may ignore the header. Cost: about 50 MB more memory (headless Chrome on a developer's PC, not
  measured on a thin client).
- **Not shown to cure** the standstill the owner saw on 28 December 2026: with two real spreadsheets it did not come back in the trial,
  with or without the header, and its cause is still open.
- **After the release** loading the Desk again is enough: a window opened with a document before the header came, then loaded again,
  had the document in a process of its own (headless Chrome; the test below repeats it).
- **Relies on (re-check at every upgrade):** page and editor speak across addresses by `postMessage` only, and the editor uses no `document.domain`.
- **Upgrade:** **re-check** with `integrations/onlyoffice/own-process-test/trial.py` and the new version's package.
- **Tests:** `tests/test_editor_own_process.py`.
- **Workaround to retire:** no.

### OFFICE-14 "Auto fit row height" and merged, wrapped cells (owner, 29 December 2026; re-apply)

- **What and why:** the owner's text stood in B to G, merged and wrapped, and "Auto fit row height" showed only its first line.
  ONLYOFFICE measures the whole text and then counts one line on purpose, as Microsoft does (`_updateRowHeight`,
  `cell/view/WorksheetView.js`, "mergedWrapHeight"; 8.1.0 counted all of it).
- **Made against:** 10.0.0 build 169. **How:** `integrations/onlyoffice/source/50-own-rules.patch` (OFFICE-25), `autoFitRowHeight`: after
  the command has fitted the rows as before, a row with such a cell gets the height of the whole text, in the same undo step.
  It is kept as a height set by hand; a fitted height would fall back to one line at the next change.
- **Only the command** does this (the menu, the toolbar, a double click on the row's edge, `AutoFit` in a macro). Opening a file or typing
  changes no row. Left as they are: hidden rows, turned text, cells merged over several rows, protected sheets.
- **Limits:** text that grows later needs the command again. At most 409 pt a row, the format's own limit. Excel shows the height as a fixed one.
  A text can wrap one line later on a screen with another scale (150 %) or in another program; the height was measured on the screen of whoever gave the
  command, so there a line can be missing or left over. The editor's zoom at 75 to 200 % made no difference in the trial; at 50 % one row got a line more.
  Below 50 % the command counts one line, as before. Rows with such a cell always cost an undo step, also when nothing changes. `AutoFit` from a macro on a
  sheet that has not been opened yet counts one line. 10,000 such rows at once took 32 s, against 15 s for ONLYOFFICE's own command; taking it back took 15 s.
- **An error in our part** is caught and the undo step is closed. Before the first row, the command ends as ONLYOFFICE made it; later, the rows already
  done keep their new height.
- **Upgrade:** **re-apply** with the other patches (OFFICE-25), or drop this part if theirs is mended. By hand: text over B to G, merged and wrapped, long and short; the menu
  and a double click on the row's edge; one Ctrl+Z; save and open again.
- **Tests:** `rules_trial.py`: merged texts, a hidden row, a row with a fixed height, no wrapping, several rows merged and the tallest row, also after the file was saved and
  opened again. A hidden row gets the height of its own text and stays hidden, as with ONLYOFFICE's own command. Two lines are not proven by it, as nothing changes without them: the
  measuring that is never shown, and the limit of 409.5. The same change in its first form was tried in the real editor on 29 December 2026 (made-up file, with and without the
  correction): long and short text, line breaks, two fonts, an indent, a hidden row, a filter, a merge wider than the screen, a protected sheet, two people at
  once, view only, zoom 50 to 200 %, screen scale 125 and 150 %, save and open again, the converter's PDF, LibreOffice. Not tried: Excel; a row that another
  person's private view hides.
- **Upstream:** [ONLYOFFICE forum 9870](https://community.onlyoffice.com/t/spreadsheet-merged-cells-autofit-stopped-working/9870) (July 2024, answered as
  "expected behavior"; not our post).
- **Workaround to retire:** yes, when ONLYOFFICE's own command fits these rows.

### OFFICE-15 A filter in a sheet view that does not know the table (owner, 29 December 2026; re-apply)

- **What and why:** a sheet view keeps an entry for every table and filter range of its sheet. Without the entry, a filter in that view stopped
  the editor: `applyAutoFilter` (`cell/model/autofilters.js`) looks the entry up and has no branch for "not found" ("Cannot read properties of
  undefined (reading 'mMg')", mMg = createFilter). The person got "An error occurred during the work with the document" and could only read.
  Our private views make people work in views, so they meet it; it happens on ONLYOFFICE's own page too.
- **How an entry goes missing** (seen in made-up trials on GitHub): a table is renamed (the views keep its old name); a program gives the tables other names and
  numbers (here a script that writes the made-up workbook anew); the filter buttons are switched off (every view loses the entry) and on again with a selection wider than the table, with cells beside
  it (the views get an entry for a sheet range instead, 30 December 2026). The view stays like that in the file, so every later filter in it failed too.
- **A column with nothing inside:** OK in the filter window with everything ticked, on a column without a filter, left such a column in the view: `applyAutoFilter`
  takes it out only for a column that was there before. Saved, it stopped the next opening as soon as the sheet was shown ("reading 'FH'").
  Our page's guard (OFFICE-2) did not prevent it: it looks for the script every 50 ms, and the script reads the file before that. Seen on 30 December 2026 on ONLYOFFICE's page and ours.
- **Made against:** 10.0.0 build 169. **How:** `integrations/onlyoffice/source/20-filters-kept.patch` (OFFICE-25). Since 30 December
  2026 the check stands at the lookup every reader uses (`Worksheet.getNvsFilterByTableName`, `CT_NamedSheetView.getNsvFiltersByTableId`), which replaces the change in `applyAutoFilter`:
  1. a missing entry is made there, without any column; a column with nothing inside is left out there;
  2. at the opening the same, and an entry for a table or range that is gone is left out;
  3. filter buttons switched on, or off and taken back: the entry put in replaces one left under the same name;
  4. OK with everything ticked takes the column out again;
  5. inserting or deleting columns passes over a view without the entry ("reading 'wB'");
  6. `CT_NsvFilter.clone` can copy a view with a stored sort rule ("Cannot set properties of null (setting '0')").
- **The server** makes the same changes again when it saves, from the same file, so both have the correction or neither.
- **Our own page:** the filter that waits for the person's own view ran inside a timer whose errors were dropped (`editor-wopi.ejs`,
  `makePrivateViewKeeper`): no message, and what was typed after it was never saved. Now every changing call there runs through `act`: an error
  goes into the server's log (`changesError`, which `tools/editor_safety.py` looks for), the document becomes read-only and ONLYOFFICE's own error window
  opens. The log line carries no query of an address (it would name the file in Drive) and has at most 4000 characters.
- **For the whole visit:** ONLYOFFICE's handler takes itself off at the first error, also one it then ignores (a browser extension). Our page listens for the
  whole visit, so an error in a later callback ends the same way; when theirs acted, ours does nothing. Ours ends the editing only for an error out of the
  editor's own script (`/sdkjs/` in its address or stack). A refused promise (clipboard, a fetch, a sound), an error of the toolbar and one of our own page
  (timers, layout, notices) get a line in the log, "editing goes on", at most 5 a visit.
  ONLYOFFICE's own handlers are left as they are: they end the editing at the first refused promise and the first error of a visit, harmless or not (seen on
  their untouched page, 29 December 2026). So a harmless error is milder only once theirs took itself off.
- **No lock-out:** the own view is opened by itself at every opening. When that fails, the page remembers it (this browser tab, this file and sheet) and leaves
  the person in Default the next time, with a line in the log, so they can delete the view. Only this switch is left out.
- **No browser keeps the old script after a restart** (holds for every correction in `sdk-all.js`, also the earlier ones): the image's start script makes a new
  address for the editor's files at every start, from the minute of the start (`documentserver-flush-cache.sh`, `cache_tag` in `ds-cache.conf`). So the year a browser
  keeps files is for one start of the editor only. Seen on 30 December 2026: another address after each of two restarts. Two starts within the same minute would share one,
  so `tools/editor_safety.py address --not OLD` compares it after the restart (promotion plan).
  **What stays is the tab that is open during the restart:** it goes on with the old script until it is loaded again. Until 30 December 2026 only a written step
  ("wait until no file is open") stood against that. Now `tools/editor_safety.py open` asks the editor and refuses (exit 2) while a tab has a file open or it cannot be told.
- **Never unnoticed:** `tools/editor_safety.py watch` asks the running editor every five minutes (`editor/use.py --check`, writes nothing). The image's own
  script, or an older compressed copy for the browsers, is an alarm to the administrators (`editor-safety`, critical).
- **On a site only with no file open, and every tab loaded again afterwards; the same on the way back.** The server and all browsers must run the same script: an
  open tab with the old one stops when another person's filter with the new entry reaches it.
- **Limits:** the listener is in spreadsheets only. ~~After a table was renamed, a filter stored in a view before is not taken over; people filter again.~~ (filtering again did not work; put right by OFFICE-21) The entry
  under the old name does nothing and is left out at the next opening. A stored sort rule is kept, not applied.
- **Left alone until 30 December 2026, now OFFICE-19:** in a sheet view, filter, switch the filter buttons off and on: the old filter's rows are hidden again, and
  the same filter once more shows all rows.
- **Relies on (re-check at every upgrade):** in our page `sendClientLog`, `sendEvent`, `asc_coAuthoringDisconnect`, `asc_onError` with `EditingError` (sent by their handler
  only) and `c_oAscError`, by their public names.
- **Upgrade:** **re-apply** with the other patches (OFFICE-25).
- **Tests:** `integrations/onlyoffice/filter_trial.py` in the real editor (`.github/workflows/editor-source-trial.yml`);
  `tests/test_onlyoffice_private_views.py`, `tests/test_editor_safety.py`. The untouched image also fails at a plain range (the same error as a table) and
  at a stored sort rule (point 6): in each of the four rounds that asked it, 31 December 2026 and 1 January 2027.
  In part `clean` it fails at five more cases, in all five rounds (52899314698, 52914165920, 52942429143, 53082337161, 53095037434): the own view, which has no entry for the table,
  too. The server's log has the error of this entry ("reading 'mMg'") for each; where the trial says that the filter window did not come, the editor had stopped before.
- **Upstream:** reported 29 December 2026, [DocumentServer 4051](https://github.com/ONLYOFFICE/DocumentServer/issues/4051). Similar, another place: [DocumentServer 3954](https://github.com/ONLYOFFICE/DocumentServer/issues/3954). sdkjs `master` and
  `develop` had the same code on 29 December 2026.
- **Workaround to retire:** yes, when ONLYOFFICE handles a view without an entry.

### OFFICE-16 A stored view named "Private - ..." is not loaded (owner, 30 December 2026; re-apply)

- **What and why:** decision "A spreadsheet opens clean". Private views stayed in the file with every fault they had; now each opening starts without them.
- **How:** `integrations/onlyoffice/source/50-own-rules.patch` (OFFICE-25): `Worksheet.prototype.initPostOpen` leaves them out, in the browser and on the server, before the
  recorded changes are applied. Views get their numbers while the file is read, so the others keep theirs. The name is the page's
  (`editor-wopi.ejs`); a test compares the two.
- **A change recorded before the correction was in** names its view by number. The left-out views are kept in memory under their numbers, not shown and not saved, so
  such a change does not land in Default for everyone. `applyAutoFilter` told by the name whether a change belongs to the view a person is in; now by
  the view itself, so it does not hide rows in a new view of the same name either. Tried in a unit test only.
- **Limits:** a view somebody named "Private - ..." in another program is left out too. "View1" and other names stay, also when our page once left them behind.
- **Server and browsers must run the same script:** same bytes in the change record, but another set of views. On a site only with no file open, every tab loaded
  again; the same on the way back. After the way back, views left out and saved since then are gone from the file (Drive keeps the earlier versions).
- **Upgrade:** **re-apply** with the other patches (OFFICE-25).
- **Seen on the untouched script (1 January 2027, GitHub run 53076780472):** a person filters in the own view, and the file is saved and opened again: the own view was open again with its rows hidden, 3 of 3; with ours 0 of 3.
  The random trial calls that "rows are hidden at the opening". It names only the views of the sheet in front, so a view on another sheet is not in its message.
- **Tests:** `filter_trial.py` (part `clean`), also with a tab that was open since before the change: its private filter reaches nobody else, nor Default in the saved file.
  The older script finds the view of a change by its name, so in that one tab the filter of the same person's newer tab counts too, until the tab is loaded again.
- **Workaround to retire:** no; it is our own rule.

### OFFICE-17 The words of a filter are written as text into the change record (30 December 2026; re-apply)

- **What and why:** `Filters.Write_ToBinary2` (`cell/model/WorkbookElems.js`) writes the words of a filter with `WriteLong`, so each becomes 0. A sheet view made while
  Default or another view is filtered by words was saved with the filter "0": at the next opening it hid every row. Seen on 30 December 2026.
- **How:** `integrations/onlyoffice/source/20-filters-kept.patch` (OFFICE-25): text is written and read. The count is written below zero to say so; a record in the old form is still read.
- **It changes the bytes of the change record.** Browsers and server must run the same script. The untouched script reads a count below zero as no words at all, and then reads the rest of
  the record from the wrong place: not only the words but what follows them is wrong. On a site only with no file open, every tab loaded again.
- **From the corrections of before (`patch_sdkjs.py`) to the built script and back** this is safe: both write and read the same form. Going back to ONLYOFFICE's own script is not.
- **Limit:** a view already saved with "0" stays as it is; clear its filter.
- **Upgrade:** **re-apply**. **Tests:** as OFFICE-16. **Upstream:** not reported yet. **Workaround to retire:** yes, when ONLYOFFICE writes text.

### OFFICE-18 No redraw while a document is loaded again (30 December 2026; re-apply; not reproduced)

- **What and why:** by the code, a redraw (a window's `resize`) while the editor loads the file again in the open tab stops at "Cannot read properties of null
  (reading 'c')": the workbook's standard font is gone, the drawing still stands. **Not reproduced:** on 30 December 2026 neither a slow first opening nor a second
  loading in the tab showed it, with the window resized all the time, on ONLYOFFICE's page and ours. So this is a harmless guard, not a proven repair.
- **How:** `integrations/onlyoffice/source/50-own-rules.patch` (OFFICE-25): `WorkbookView.prototype.resize` does nothing while the document is not loaded and the workbook's standard font is not there.
- **Upgrade:** **re-apply**. **Tests:** none that shows the fault; the table of the round says "not tried". **Workaround to retire:** yes, when ONLYOFFICE checks it.

### OFFICE-19 What a filter leaves behind in a sheet view (30 December 2026; re-apply)

- **What and why:** seen on 30 December 2026 in a view, with a made-up file: filter, filter buttons off, on again. The view held no filter, yet the old rows were hidden
  again. The filter window then listed only the words still shown, all ticked, so the same filter once more showed all rows. No error, nothing lost.
- **Cause:** a view hides rows with a mark of its own (64 in the row's flags), which counts only while a filter lies over the row. Switching the buttons off takes the
  filter away first, so the marks are never cleared, and the next filter there makes them count again, also one a colleague puts there.
- **ONLYOFFICE's own, on their untouched page and script:** the leftover rows in a view with a plain range (29 December 2026); in Default switching off and on leaves
  nothing behind. A range filter laid over a table (its headings and the cells beside them selected), saved and opened again: the same filter once more shows all rows, in
  Default too (30 December 2026).
- **How:** all three points are in ONLYOFFICE's source, `integrations/onlyoffice/source/10-filter-follows.patch` (before: `patch_sdkjs.py`, `LEFT_CHANGES`). A site must not get a built script without
  this patch: the fault would come back there (`tools/prepare_runtime.py` refuses one):
  1. before a filter is put on a table or range, marks on rows with no filter over them are taken away (`_clearViewMarksWithoutFilter`, in `addAutoFilter` and `applyAutoFilter`). They don't count at that moment, so no screen
     changes; rows hidden by hand or in a closed group under a filter carry the same mark and keep it;
  2. a recorded filter, or the clearing of one, that names a view which is gone is left out; by the code, the filter was applied to Default for everybody, and the
     clearing stopped on a table with a stored sort (`applyAutoFilter`, `Redo` in `autofilters.js`);
  3. a table's own filter button and window go before those of a range filter that lies over the table: the window read the range's (empty) filter while the
     filter was written to the table's (`WorksheetView.js`: once for the keys, once for the mouse).
- **Server and browsers must run the same script:** same bytes in the change record; point 2 changes what a record does.
- **Limit:** buttons on taken back with Ctrl+Z and then buttons off taken back too: the view has its filter again, its rows show until it is given once more. By the code.
- **Seen on the untouched editor (31 December 2026):** point 1, point 2 for a filter that is given (it lands in Default, on the screen and in the file) and point 3 are wrong there. Clearing a filter in a view
  that is gone was right there too; that half of point 2 is by the code only.
- **Upgrade:** **re-apply**. **Tests:** `follow_trial.py`, part `left`, a case for each point; `filter_trial.py`, part `made`. **Upstream:** not reported yet. **Workaround to retire:** yes, when ONLYOFFICE clears the marks.

### OFFICE-20 A table whose file spells out its heading row (31 December 2026; re-apply)

- **What and why:** some programs write `headerRowCount="1"` for a table; Excel leaves it out, because 1 is the default. In such a file a sort moved the heading row in among
  the records. When the file was opened again, the column names were written over the record that had come to stand in the first row: that record was lost.
- **Cause:** inside the editor "no number" means a heading row and 0 means none. The reader keeps a 1 as it is, and then half the places ask "is there no number?":
  `TablePart.getRangeWithoutHeaderFooter`, `getTableRangeForFormula`, the ribbon's "Header row" (tick and switch) and the place of the sort state. `isHeaderRow()` accepts a 1.
- **How:** `integrations/onlyoffice/source/30-headings-stay.patch` (OFFICE-25), `TablePart.setHeaderRowCount`: any number but 0 is read as no number, wherever a table is read (a file, a pasted table, a table in a change record).
- **What stays as it is:** 0 (no heading row), the total row, the change records (none carries this number by itself). The next save leaves the number out, which means the same.
  A file that says 2 or more is saved as one heading row; the editor knows no more than one.
- **What it does not do:** a file the fault has been at is not repaired. One that was sorted and saved, and not opened since, still loses that record at its next
  opening. The record is in Drive's version from before the sort.
- **Server and browsers must run the same script.** A tab still on the script of before can sort the headings in with the rows and lose a record; nothing tells it, so every tab is
  loaded again. **Way back:** the script of before, no file open; files saved in between stay good.
- **Upgrade:** **re-apply**. **Tests:** `table_trial.py heading`.
  **Upstream:** reported 31 December 2026, https://github.com/ONLYOFFICE/DocumentServer/issues/4053. The fault no longer happens in ONLYOFFICE's test build 10.1.0.7; it still does in 10.0.5.68.
  **Workaround to retire:** yes, when a release holds the fix.

### OFFICE-21 A table renamed while sheet views filter it (31 December 2026; re-apply)

- **What and why:** when somebody renamed a table, everybody's filter window was stuck there: it offered only the words still shown, and "Clear" was grey, while the rows stayed
  hidden. In a view kept in the file, the filter was gone at the next opening. With two people in the file, ONLYOFFICE does not take a renaming back (it has no reverse
  change for it), so Ctrl+Z did not help.
- **Cause:** a view finds its filters by the table's name (`nsvFilters[].tableId`), and `changeDisplayNameTable` (sdkjs `cell/model/autofilters.js`) renames the table, its formulas
  and slicers, but not the views. **ONLYOFFICE's own,** the same on their untouched script; there the next filter also stopped the editor (OFFICE-15).
- **How:** `integrations/onlyoffice/source/20-filters-kept.patch` (OFFICE-25), `changeTableNameInViews`; the views "start clean" keeps aside in `50-own-rules.patch`: right after the new name, every view of the sheet gets it, also those "start clean" keeps aside. An entry left under
  the new name by a table that is gone goes first. When another table of the sheet has that very name, nothing is touched.
- **Colleagues, undo, redo and the server's save** come through the same function. The change record keeps its form.
- **What it does not do:** taking a renaming back with two people in the file still does nothing (the editor now says "Can't undo this.", OFFICE-24): rename it back by hand, the filters go along.
- **Server and browsers must run the same script.** **Way back:** as OFFICE-20.
- **Limits:** with two people in the file, undoing a filter made before the rename does nothing (the undo looks for the old name); clear the filter instead. A table deleted, its name given to
  another and both undone: the private filter of the first is gone and its rows show. No cell is lost in either.
- **Upgrade:** **re-apply**. **Tests:** `table_trial.py rename`.
  **Upstream:** reported 31 December 2026, https://github.com/ONLYOFFICE/DocumentServer/issues/4051#issuecomment-8235728278. The fault no longer happens in ONLYOFFICE's test build 10.1.0.7; it still does in 10.0.5.68.
  **Workaround to retire:** yes, when a release holds the fix.

### OFFICE-22 The hidden rows of a filter follow their records (31 December 2026; re-apply)

- **What and why:** a filter shows records 1, 3, 5 and 7. Record 3 deleted with the table's Delete > Row: the screen showed 1, 4, 6 and 8, without a message. Adding a table row, cells
  deleted or inserted with a shift, a macro, a colleague's sort and cutting a record to another row of the table did the same, also for a colleague who had done nothing. "Reapply" hid still more.
  No cell was lost by this; the danger was editing or deleting a record that was not meant.
- **Cause:** a hidden mark belongs to the row of the sheet (one mark for Default, one for the view a person is in), and the cells of a table move without their rows.
- **How:** in ONLYOFFICE's source, `integrations/onlyoffice/source/10-filter-follows.patch`, against sdkjs `v10.0.0.169`:
  1. one function, `Worksheet._moveFilterMarks`, moves both marks with the records. It is called at the four places where cells of a row move and the row stays (`_shiftCellsUp`,
     `_shiftCellsBottom`, `_sortByArray`, `_moveRange`), so menus, macros, undo, redo, a colleague's change and the server's save all come through it. Only filters whose whole width moves are
     concerned; a filter beside keeps its rows. A hidden record that goes away gets a normal "show row" change first, so that undo hides it again;
  2. a new sheet row starts without either mark (`_insertRowsBefore`); a colleague in the same view did not see it;
  3. "Reapply" shows the rows that match again, and not only hides the others. That includes a row hidden by hand inside the filter: the editor has one mark for both, and shows it too when the word is given again; before, "Reapply" left it hidden.
     Rows that a filter beside hides and rows in a closed group stay hidden (a group whose last row a filter hides counts as closed, as its button shows). "Reapply" itself neither closes nor opens a group. "Remove duplicates" shows and hides as before;
  4. OFFICE-19 in the source, in place of `LEFT_CHANGES`;
  5. rows that an undo puts back: `Worksheet.setRowsPutBack` remembers them, `Workbook.hideRowsPutBack` hides those that their filter hides, once all values are in (`CHistory.UndoRedoEnd`): for
     each person by his own filter, and in Default. Used only by the repair of Undo (`40-undo-own-step.patch`); without it nothing calls the first and the second does nothing. It only hides, so a row
     that did not match but showed (a new empty row, a value typed later) comes back hidden for a colleague.
- **What stays as it is:** a value typed into a row that no longer matches leaves the row where it is until the filter is given again. A new row stays visible to everybody who is in that view until then;
  who comes into the view later gets the rows its filter gives, so an empty new row or such a value is hidden for that person (ONLYOFFICE's own; no record says that a row is new).
- **The change record:** same form, no new kind. One more "show row" record when a hidden record goes away in Default. **Server and browsers must run the same script:** each moves the marks itself; with
  an older script on one side the rows shown differ (and in Default the file keeps the server's), the cells do not.
- **Limits:** without the repair of Undo, undoing a deletion made in a view: a record that was hidden in Default only comes back visible there until that filter is given again. Two filtered tables side by side: a row both hide is
  given to one or the other by its values. A column put in or taken out in
  the same moment as an undo: by the code, the rows put back may show until "Reapply". Putting a filter on a table beside another filtered one still shows rows the other hides (ONLYOFFICE's own); "Reapply" on the other puts it right.
- **Time (measured 31 December 2026, 5,000 records, 2,499 separate rows deleted at once, two people):** "Entire row" takes as long as in the unchanged editor (about 1 second for the one, 2.5 for the other).
  The table's "Row" takes 1.3 and 3.3 seconds; there the unchanged editor is quicker (0.3 and 0.9) because it deletes the hidden rows too.
- **Upgrade:** **re-apply** (the patch must fit the new tag; then the trial). **Tests:** `follow_trial.py` (`editor-source-trial.yml`): on the untouched editor the faults must show, on ours all must be right.
  **Upstream:** https://github.com/ONLYOFFICE/DocumentServer/issues/4055 and https://github.com/ONLYOFFICE/DocumentServer/issues/4054. **To retire:** yes, when a release holds the fix.

### OFFICE-23 Rows that a filter hides stay when table rows are deleted (31 December 2026; re-apply)

- **What and why:** rows 3 to 5 chosen under a filter that hides record 4, then the table's Delete > Row: record 4 was deleted as well, unseen. Delete > Entire row leaves hidden rows alone.
- **How:** `integrations/onlyoffice/source/15-hidden-rows-stay.patch`: `WorksheetView.af_deleteCellsInTable` asks the same question as the sheet's command (`bIsExcludeHiddenRows`) and deletes only the
  rows that show, in one step. As there, a row hidden by hand or in a closed group also stays, but only while a filter is on. A macro that names cells gets exactly these cells, as before.
  A table that becomes longer or shorter now calls only the formulas that name it (`DependencyGraph.tableListeners`); before, every formula pointing at any cell of the table was built again for each block of rows.
- **It also repairs a wrong sum (ONLYOFFICE's own):** a formula that names a table's column (`=SUM(Data[No])`) is told of the table's new place only if its old cells still touch the table there. A column put
  in before the table, or ten rows above it, left the sum of the first column at 0, on the page and in the saved file, one person alone. With this patch such a formula is found by the table's name.
  `copy_trial.py`, part `moved`, run 53007027472, 31 December 2026, untouched image: one column hits the first column's formula, three columns or ten rows all three, one row none. The 0 is in the saved
  file and still there when it is opened again; a number that changes then repairs the formula of its own column only. With ours every number was right (the run is red all the same: it expected `Data` where the
  editor writes `Data[]`, the whole table; Excel LTSC 2021 opens that spelling without a complaint). Reported 31 December 2026, https://github.com/ONLYOFFICE/DocumentServer/issues/4067.
  Run 53011367958, the same day, one person, a column put in before the table: untouched image 0; Undo brings 36 back, also saved and opened again; Redo gives 0 again; F2 and Enter in the formula's
  cell, or the formula typed anew, gives 36. With ours 36 throughout. **Until repaired: Undo, or F2 and Enter in the formula's cell.**
- **The change record:** same form; one record for each block of rows.
- **Time and limit (measured 31 December 2026, 5,000 records with a formula beside each, 2,499 separate rows deleted at once, two people, one run):** the table's "Row" shows after 11 seconds for the one and 21 for the
  other; the editor is busy for 11.9 and 8.2 seconds (10.8 and 7.9 when the formula reads the record under its own). "Entire row": busy for 1.9 and 2.0 (2.1 and 2.2). All formulas and records were right, in the saved file too.
  The untouched editor, same workbook: "Row" 0.1 and 0.2 seconds, but it deletes the hidden records too and leaves about 2,500 formulas as #REF!, in the saved file as well; "Entire row" 1.6 and 1.5 (1.7 and 1.6), all right.
  Why "Entire row" is cheaper (from the code): equal formulas down a column are kept as one; there the formula moves together with its record, so it stays one. The table's "Row" moves the records away from
  under the formulas, so each becomes a formula of its own and is made again for each block. The time grows with both numbers. The next point repairs it.
- **What points at the rows moves once for all blocks:** `integrations/onlyoffice/source/60-one-pass.patch`, new file `cell/model/ShiftRun.js`. Before the first block moves, each formula and name is counted through all blocks in numbers,
  with ONLYOFFICE's own arithmetic (`Range.forShift`), and written once; the blocks then move as before. Formulas that name the table hear once, at the end, that it became longer or shorter. It holds for the table's "Row", for "Entire row" (around the loop of OFFICE-38),
  for changes that arrive from others, for Undo and Redo, and where the editor leads formulas through such blocks on a copy of the workbook (OFFICE-24, 33). What it does not know (a formula for an area of cells, one formula shared inside the moved columns, `INDEX(...):A5`) moves block by block as before, and one block alone is as before.
  Lists and conditions for what is typed follow block by block too, by `followValidations` (OFFICE-30). So does a coloured rule with a formula (OFFICE-28), also one that only stands on the rows and looks at other cells:
  each formula of a rule has a note of the places it looks at, so only the rules are asked at each block and not all formulas of the workbook.
  The areas that a chart reads are not moved at such a delete, with or without this patch (read in the source, 1 January 2027).
  Undo and Redo of 300 blocks or more show the editor's own box, "The operation might take more time than expected. Please wait...", while they work.
  No new kind of change record.
  Tests: `oracle_trial.py` makes the same random steps on the build with and without this patch and compares cells, formulas, names, hidden rows, the saved file and what is sent; `pace_trial.py` measures.
  Known difference, two people: the formulas and names that A's Undo writes again are sent in another order, and the note of a name says where it stood before the Undo instead of halfway. Whoever receives it reads only
  the name from that note. In 324 rounds 53 differed in this and in nothing else: values, formulas and names on both pages, also with today's script on the receiving one, and the saved file with its hidden rows after the Undo were as without this patch. Which rows the pages themselves hide was not compared: the trial asked single cells, and `GetHidden` answers only for whole rows (found and corrected 1 January 2027; the next point has the rounds with it). The comparison
  lets only this kind pass (`known()` in the trial). A third person who opened each of the 27 workbooks at its end in a browser, from the changes stored on the server, saw what the others saw and what today's build shows, with either script (run 53038725583). With two people the editor has no Redo.
  **Run again with the corrected question, 1 January 2027 (run 53053862324):** 27 new workbooks with two people in all four mixes of scripts, 25 with one person; new in them are columns filled down in two or three goes and arrays over several cells.
  Values, formulas, names, hidden rows on every page, the saved file and what a third person sees later are the same with and without this patch; 49 rounds differ in the known way only. One person, 200 steps that changed something: 195 Undos gave everything back, 4 differ only in
  the number of a formula that includes its own cell, and in one (whole rows that take away one of an array's two cells) the cell stays empty after Undo; the saved file still has the whole array. That is so without this patch too, and on the untouched image (run 53064074811).
  Two people, 219 steps: 170 back, 3 such numbers, 46 refused and unchanged: 43 of them had deleted the table's last record, 3 a part of an array (OFFICE-24). The command "Shift cells up" changed nothing in any round, so the rounds say nothing about it.
  Time with this patch, two people, 2,499 blocks, one run, shown at the one and the other: the table's "Row" 1.3 and 3.5 seconds, its Undo 4.6 and 7.6; "Entire row" 2.2 and 5.6, its Undo 5.8 and 10.5. Without it, "Entire row" on another machine of the same run: 1.7 and 4.3, 4.8 and 7.9.
  The same build differs by about three quarters from machine to machine, so both were then measured on one.
  **Both builds on one machine, 1 January 2027 (run 53064074811),** 2,499 blocks, two people, each build three times in turn, shown at the one and the other. "Entire row" with this patch 2.1 and 5.5, 2.2 and 5.4, 2.2 and 5.6 seconds, without it 2.3 and 5.8, 2.4 and 5.9, 2.6 and 6.2;
  its Undo with it 5.9 and 10.6, 5.6 and 10.1, 5.9 and 10.4, without it 6.7 and 11.3, 6.9 and 11.6, 7.2 and 11.7. One block alone: no difference beyond the spread. The table's "Row" with it (twice) 1.3 and 3.7, 1.3 and 3.6, its Undo 4.7 and 7.6, 4.8 and 7.8; without it (once) 13.6 and 25.6, and its Undo was refused as too long.
  Same run, 9 new workbooks with two people in all four mixes of scripts and 9 with one person: 0 rounds different, 11 in the known way. Two people, 90 steps that changed something: 67 came back, 23 were refused and unchanged (14 had deleted the table's last record, 9 others a part of an array). One person: 89 of 90 came back, the other is
  an array that was cut. "Shift cells up" beside and under a table changed something in 30 rounds and came back in all 30, for one person and for two. Untouched image, two people: where a filter hides a part of an array and "Entire row" takes the shown part, the two pages then show different areas and results for that array, and Undo is refused.
  These rounds ran before OFFICE-24 could take back the deletion of a table's last record with two people; that together with this patch is not tried yet.
  A formula whose range includes its own cell shows `#NUM!` when the file opens and a number after the step and its Undo; the formula itself is as before. Seen with one person and with two, with and without this patch.
- **Upgrade:** **re-apply**. **Tests:** `follow_trial.py`, part `stay`. **Upstream:** a report is ready, not posted yet. **To retire:** yes, when a release holds the fix.

### OFFICE-38 Hidden rows keep their drop-down lists and notes when the visible rows are deleted (31 December 2026; re-apply)

- **What and why:** a filtered list, rows chosen across it, Delete > Entire row. Only the rows that show are deleted, as it should be. But the hidden rows that stay lost their notes and comments, a
  drop-down list lost as many cells as rows had been chosen, and a chart below went up by all chosen rows instead of the deleted ones. One person alone is enough. Seen on ONLYOFFICE's own image 10.0.0.169:
  rows 3 to 11 chosen, 4, 7 and 10 hidden, a list on D2:D13: it kept 3 cells instead of 6, the notes on rows 4 and 7 were gone, and the chart stood 3 rows too high. The saved file has the same.
- **Cause (ONLYOFFICE's own):** `WorksheetView.changeWorksheet` (delete rows) moves comments, watched cells, lists and drawings by everything that was chosen, and only `removeRows` leaves the hidden rows out.
  Right already, because they move with each block that is deleted: coloured rules, merged cells, links, protected ranges, the print area, names and formulas.
- **How:** `integrations/onlyoffice/source/18-hidden-rows-keep-theirs.patch`: the blocks that will really go are worked out first; each one is deleted together with what stands on it, from the last one up.
  The drawings follow block by block.
- **The change record:** same form; the changes of comments and lists stand beside the block they belong to.
- **Not reached by it:** rows of a table (OFFICE-23 has done it there for comments and lists; drawings don't move with table rows), and a macro that names cells: it deletes hidden rows too, as asked.
- **Upgrade:** **re-apply**. **Tests:** `hidden_rows_trial.py` (one person: before, deleted, taken back, done again; twelve things each time, in the saved file), `model_trial/blocks.js`.
  Excel LTSC 2021 deletes the same rows and keeps the list, the notes, the rule and the chart's place as ours does. **Upstream:** https://github.com/ONLYOFFICE/DocumentServer/issues/4068. **To retire:** yes, when a release holds the fix.

### OFFICE-24 Undo takes back the person's own step with two people in the file (31 December 2026; re-apply)

- **What and why:** in fast co-editing, Ctrl+Z after a colleague's change could write over the colleague's cells, put rows back in the wrong place, bring back only a part, or do nothing
  (after a sort). Reported by somebody else as https://github.com/ONLYOFFICE/DocumentServer/issues/4044; every case of it was seen on the untouched 10.0.0 build 169.
- **Cause (ONLYOFFICE's own):** an undo with two people sends opposite changes, made for the sheet as it was at the step. They were moved past the later changes by rules that knew only some kinds
  of change, counted with the wrong height (`heightUndo` was taken from the other change), and altered the records already sent.
- **How:** `integrations/onlyoffice/source/40-undo-own-step.patch`. A new file, `cell/model/UndoTrace.js`, follows every place of the step through all later changes in their order and
  makes the opposite changes for the sheet as it is now. No recorded change is altered. What went away with the cells (merged areas, links, coloured rules, formulas) comes back for everybody.
- **The safety net:** a place that cannot be followed with certainty (a colleague wrote there, removed it, or the change is of a kind not known here, such as renaming a table) refuses the whole step:
  nothing changes, nothing is half done. The step is given up; the next Ctrl+Z takes the step before it, and typing goes on.
- **New rows, columns or cells are taken out again only when they are unused.** Anything a colleague has put there since refuses it: a word, comment, link, colour, merged cells, a rule, a validation, a picture.
  The code lists what is known to be **harmless** (for example a sheet's name or its frozen rows); a kind of change that is not on that list refuses, so a new kind in a later version is refused, not lost.
  A picture or chart anywhere on that sheet since then refuses too, because its place is not followed.
- **A formula that points into them refuses too,** on any sheet: in a cell, a name, a validation, a coloured rule or the target of a link. Otherwise the undo would leave `#REF!` in it without a word. A sum
  across them refuses as well. Where the place cannot be read from the text (`INDIRECT`, `OFFSET`, formulas sorted or copied since, a chart, a sparkline or a pivot table, a rule changed since, a table's name when cells moved
  afterwards), the undo is refused. Moving cells back asks the same.
- **A colleague's validation or coloured rule, and cells that moved after it:** refused as well. What the editor receives of them is the object it goes on using, so its cells and its formula
  move along and no longer say where they were.
- **Columns, and cells put in sideways,** also stay when a colleague has set any filter on that sheet since.
- **The last records of a table are deleted:** they come back into it, with its filter, total row, rules, lists, names and formulas. Cells that come back widen a table only between its other rows, so the undo then makes the table longer by the
  rows it lost at its end, with the step that the editor itself sends when a row is added to the end of a table: by the table's name and by one row, so an older page understands it and a colleague's rows above don't matter. **Refused**
  when the table no longer has the size that the step has left it with (a colleague has put in or deleted one of its rows, made it longer or shorter, given it another name or turned the total row on), when its total row itself was
  deleted, and for a filtered list that is no table: it has no name, and no step of the editor makes it longer. When two people each delete a last record, the second one's comes back and the first one's is refused, in either order: nothing
  tells which of the two rows stood above the other. (`model_trial/table-end.js`, `copy_trial.py copies-undo`)
- **A table that lost a column** is not made whole by an undo with others in the file: refused. Its column came back as "Column1". (`copy_trial.py copies-undo`)
- **A colleague deletes a row with words in it** on a sheet where your step has changed a drop-down list: your undo goes through. It was refused, because the emptied cells stand between the list's note and the row in the record. The same when
  he puts a row in and takes it back, and when you have deleted a row of a table and he puts a row in above it. (`model_trial/table-end.js`)
- **A formula stands in a row that a colleague deletes and takes back,** and your step had changed what it adds: refused. It came back a row short without a word. (`model_trial/table-end.js`)
- **Comments** are followed like cells: a comment that comes back stands on its own cell. An own comment that a colleague has answered or changed since stays, and the notice says so.
  In the untouched image a comment can go from one page only: B puts rows in above it, deletes its column and takes both back; B's page no longer shows it, A's page and the saved file do (run 53094051388). With `40-undo-own-step` and `42-lists-follow`
  it is on both pages and in the file, in all six cases of `undo_trial.py noteplace`.
- **Time:** looking for the places of one step stops after 3 seconds and refuses with "Can't undo this."; the clock is looked at inside the formulas and lists that have to be written anew too. A step in which cells
  moving rewrote more than 20,000 formulas (each counted once for each block that rewrote it) is refused before any work. 50 blocks beside 100 formulas (about 1,200) and 100 blocks
  beside 200 (about 5,000) are taken back, the latter in about 0.1 seconds in node (0.9 before single cells were searched instead of followed step by step, and all formulas were brought back in one replay); 100 blocks beside 5,000 formulas and 1,000 blocks beside 2,000 are refused at once (seen in node; the trial's part `speed` has the three sizes as cases of its own). Putting the changes in place comes after that. Measured by the trial's
  part `speed` with 5,000 records and 2,499 blocks deleted in one step: undo stops the page for about 2.5 seconds, for the colleague about 2.2. The deletion itself takes about 1.3 seconds; with a
  formula beside each record it takes about 24, and its undo is refused. That time is spent in the deletion of the blocks, not in the undo.
  These figures are for rows of the table. Whole rows of the sheet are two cases of their own in the part `speed`: they must come back, a refusal is wrong too; no page
  stands still for more than 3 seconds, the colleague's page is at work for no more than 10 in all, and what the colleague typed beside them stays, on both pages and in the saved file.
- **Undo of many whole rows, two people** (run 53043367629, 1 January 2027; 5,000 records with a formula beside each; seconds until it shows at the one who undoes / at the other). Deleted rows come back: 25 blocks 0.3 / 0.6, 100 blocks
  0.6 / 1.0, 1,000 blocks 2.1 / 3.9, 2,499 blocks 4.4 / 8.2; with formulas that read the next record 2.9 / 5.5. Rows that a macro put in go again: 0.4 / 0.7, 1.7 / 3.4 and 7.6 / 14.7 (100, 1,000, 2,499). None was refused, and the last record stood in
  its old row on both pages; the contents were not compared in this run. The untouched image, 2,499 blocks: its Undo did nothing within two minutes.
- **With many coloured rules in the sheet the Undo of very many blocks is refused:** ten rules over 5,000 records, 2,499 separate table rows deleted at once, two people: "Can't undo this." after about 3 seconds (runs 53031617487 and
  53038725583, 31 December 2026 and 1 January 2027). Following each rule's cells back through all blocks, one rule after the other, takes 2.2 of the 2.8 seconds. To be repaired later: all rules in one pass.
- **When a colleague has deleted every cell of the step,** nothing is left to undo; that is said too.
- **What the person sees then,** beside the active cell, for about six seconds or until another cell is chosen: "Can't undo this. Someone changed it since.", or "Can't undo this." when no colleague
  is the reason. It uses the editor's own message for data validation: no window, no click, and the cell stays chosen.
- **An undo first asks for the locks of an ordinary step** (rows, columns, cells or the sheet it touches), all of them or none, before anything is changed or sent. Until then an undo asked for
  none, so an undo and a colleague's step that was still on its way could cross, and the pages ended with different rows. In a table that gap was **ours**: the untouched editor's undo gives up on table
  rows, this patch makes it work. With cells moved outside a table the untouched editor has it too. When a colleague holds one of the locks, or the server has not answered within 3 seconds, nothing
  changes, the step can be undone again later, and the person sees "Can't undo this.". One person alone in the file asks for no lock. No change record gets other bytes by this.
  Reported without a table: https://github.com/ONLYOFFICE/DocumentServer/issues/4059.
- **Each kind of change has its lock by name:** that of the ordinary step, for links, drop-down lists, coloured rules, comments, names, pictures and charts as well, and for the arrow that a sort leaves in a heading. For a kind that is not listed, or a lock without a
  sheet or a place, the undo is refused while others are in the file, and the step is given up so that the ones before it can be undone. A lock without a sheet stopped the **other** person's page (a fault of ours in
  a build that was never released; found by the trial).
- **The rule for what it asks for** stands in the source beside it (`getUndoLocks`): what an ordinary step with the same changes asks for, nothing beyond it; a colleague's lock is in the way only where the server says so too;
  a change whose place is not known refuses. Two faults of ours against it, in builds that were never released, found by `lock_trial.py asked`: deleted rows with a height of their own came back only while no
  colleague was typing anywhere on the sheet, and a new chart could not be taken back with others in the file, because its print settings don't say which chart they belong to. Such a part now goes along with the drawing of the same step. With several drawings the step itself has to show which of them holds it; otherwise the undo is refused. The undo of a list inside a drawing, such as those of a chart, is a change of another form that names its object itself: it was not known here, so no chart could be taken back at all with others in the file.
- **Open: a chart and a picture pasted in one step** can't be taken back while others are in the file. It is refused with the notice, and nothing changes. A part of one of them names no drawing, and it is not
  known yet which part. To be looked at with the next change of `42-lists-follow` (OFFICE-30). Two charts in one step, or one picture alone, are taken back.
- **You put in or delete whole rows, then a colleague puts in or deletes a row of a table above them:** your step can't be undone. A row of a table moves only the table's columns, so your rows don't stand side by side any
  more. The same when cells are pushed down, or right through whole columns. It is refused with the notice, each time it is tried, and nothing changes. When the colleague's row is a whole one, or stands below, the step goes back.
  (`model_trial/pressed-again.js`, and `lock_trial.py locks`, which expected the undo until 1 January 2027.)
- **You cut cells to another place, then a colleague cuts any of them from there, or pastes others over them:** your step can't be undone, and the notice says that someone changed it since. Cells that he had moved on as a whole were found and
  brought back to their first place, so his step was gone on both pages without a word; a fault of ours in builds that were never released. It goes by the colleague's own step in the record, not by what the cells hold, so it goes
  through when he has taken his cut back exactly, with Ctrl+Z or by hand. Cells that you copied with the mouse are treated the same. Rows or columns that he puts in, a word beside, and your own later moves change nothing. (`model_trial/moved-on.js`)
- **Refused, because an area would come back a row short:** a total that stands inside the area it adds (`=SUM(B2:B6)` in B6 or B4), when an end of that area is cut within the sheet together with a row beyond it; and a step that holds several cuts, one of them to another sheet, as
  only a macro makes it. (`model_trial/cut-alone.js`)
- **You copy cells with the mouse:** the undo takes away all that came along, and what stood there before comes back: words, formulas, merged cells, links, notes, coloured rules, lists, tables; row heights are not copied. Merged cells and links
  come along without a record of their own, and an undo left them behind without a word, also with nobody else working. The place was cleaned by the copy, so what is there now came with it, unless a colleague has merged, linked or written
  there since: then it is refused, and so it is when he has put a row into the copy. **Refused in any case:** cells copied over a part of themselves (what stood in that part is in no record), a protected area, a list copied to another
  sheet, and a table once rows have come or gone. (`model_trial/copied.js`)
- **You cut a formula to another sheet and what it looks at stays:** `=B2` becomes `=Sheet1!B2` there. The undo wrote the old text while the cell was still on the other sheet, so it came back as `=Sheet2!B2` and showed 0, on both pages; a fault
  of ours in builds that were never released. The old text is now written when the cell is at home again. When rows have come or gone on one of the two sheets since, the undo is refused, as before. (`model_trial/cut-alone.js`)
- **A filled-down formula that several blocks of one step move** comes back as it was. A file holds such a column as one or more shared formulas (each points to the row below, say). When cells of one move together with what they
  look at, ONLYOFFICE moves them without a note, and the note of a later block then has a text from the middle of the step: `=C13*2` came back as `=C8*2`, on both pages and without a word, in builds of ours that were never released.
  The first text that was noted is now led back through the opposites of the blocks before it. **The check:** the text that is to come back, taken forward through those blocks again, has to end at the text that was noted; otherwise the
  undo is refused. Until then nothing compared formulas: the last check on a copy looks at merged cells, links and coloured rules. In a step with more than 2,000,000 (formulas times blocks) only the texts that were led to another one
  are checked. **An array formula** moves without a note too, so its area is led back like its cell; a colleague's step since then, or deleted rows that take only a part of the array or all of it, refuse the undo. **A formula that the same step
  has written** (a macro) is left to the opposite of that write; its note is not of what stood there before. **Left as it is:** the total formula that a table keeps for itself stays `#REF!` when its cell comes back; its cell in the sheet is
  right. The untouched editor does that with one person alone too: https://github.com/ONLYOFFICE/DocumentServer/issues/4077. (`model_trial/arrays.js`.) It all counts within the 3 seconds; only cells of a shared formula or an array are led back block by block, a formula of its own has its first note from the start: 2,000 blocks with 4,000 formulas that each point to the next row were taken back; at 2,500 blocks with 5,000 a busy computer refused some of them. (`model_trial/formulas.js`: 24 of its 228 rounds were wrong before.)
- **More than 25 blocks of whole rows or columns in one step ask for one frame** from the first block to the last, as more than 50 blocks of cells do. The editor asks for each block by itself, and the page of each colleague draws
  everything again for every single lock, about 25 ms each: 2,499 blocks that come back were 4,998 locks, and the colleague's page stood still for two minutes. **The price:** while a colleague works in a row between the first and the
  last block, the undo is refused with the notice; with 25 blocks or fewer only a block's own rows count. (`model_trial/frames.js`: the number of locks, and that they cover each place the undo writes.)
- **Rows or columns put in by one step, and more put in inside them by the same step** (a macro does that): the undo's lock ends at the last of them. It ended as many lines too early as were put in inside, so a word that a colleague typed into
  one of those at that moment would have been lost; a fault of ours in builds that were never released. (`model_trial/frames.js` compares the lines the undo takes out with the locks.)
- **An undo starts when the page may save,** so two undos never ask at the same moment: the second waits, and both are taken back.
- **Cells put in, where a formula, a name, a print area, a protected range or a sparkline is covered only in part by the cells that would go again:** the undo is refused. Taking such cells out cuts the area
  (`SUM(C9:C17)` became `SUM(C9:C12)`), in the untouched editor too. Whole rows and columns are not concerned. The same for cells cut to another sheet, when the way back covers the whole width of
  such an area and reaches beyond one end of it.
- **A part of a coloured rule whose cells are all deleted** stays where it stands, in the untouched editor (its own fault, https://github.com/ONLYOFFICE/DocumentServer/issues/4065, left as it is here; the later patch for coloured rules, OFFICE-28, takes the range off as Excel does). The step now notes it, so that the undo puts it back and does not push it down.
- **A step can take out several blocks of rows** (the visible rows of a filtered list), and ONLYOFFICE moves rules, merged cells and links once for each block. The step's notes are joined for each of them: the undo puts it back
  to where it stood before the first block. In builds of ours that were never released every block's note was put back, the last one won, and a rule on C2:C20 came back as C2:C15. A rule that went away as a whole after
  another block, and whose formula looks at cells, refuses the undo: its formula has moved with the first block already. So does a merged area or a link that cut cells took along and that the same step then deleted.
- **A coloured rule that lost its first or last row, where a colleague has moved cells inside it since:** refused as well; where the lost row belongs is not certain any more.
- **A coloured rule, and a cell in it deleted sideways:** ONLYOFFICE gives the rule of the deleted cell to the cell beside it (its own fault, https://github.com/ONLYOFFICE/DocumentServer/issues/4066, left as it is here; with OFFICE-28 the cell beside it is no longer coloured, but the cell that moves into the gap isn't either, where Excel keeps the rule whole). The undo puts the rule's cells back exactly as they were noted; without
  this it stayed one column too far left in that row, in a build of ours that was never released.
- **Two requests at the same moment:** ONLYOFFICE's server compares only the ids of locks, so it gives both people the same cells, for ordinary steps too. Its answer lists all locks of the file. Whoever finds another
  person's lock on the same place in it has come second and steps back; the first one never sees the second's. Changed in `cell/model/CollaborativeEditing.js` (`onCallbackAskLock`) and `common/docscoapi.js` (`_onGetLock`).
  The second one's locks stay with it until its next save, but allow it nothing: a second try before that asks again (`isLockedByMe`). For that moment the first one can be refused on the same cells too, and when the
  lock of a drawing goes back, the second one may briefly not see the first one's mark on it; its next request is still refused.
- **The last check, before anything is sent** (`CUndoTrace.CheckCopy`): all changes of the undo are done on a copy of the areas that stand on cells (merged cells, links, coloured rules), with the editor's own
  code for moving them. What the undo puts back has to stand exactly where it is expected, a change has to find what it changes, a merged area or a link that the undo puts there or
  changes may not lie on another one of its kind, such a merged area not on a table, and an area made since may not grow. Areas that the undo doesn't touch are not compared with each other: a file that came in with two
  of them on the same cells stays as it is and can still be undone in. Otherwise the undo is refused, so a case nobody has thought of ends with a refusal. It refuses, for example, when a colleague has unmerged the cells since, or has deleted the row that was the
  edge of a rule beside mine. Two undos in a row on one merged area left two areas on top of each other in a version that was never released; found in review. Lists have their own check (OFFICE-30).
  - Refused although it could come back, and safe: a row in the middle of a coloured rule deleted, and a colleague has deleted the rule or made it smaller since; a row of a merged area deleted, then the rest of it cut
    away, and both taken back one after the other (the second is refused).
  - On the copy: merged cells, links and coloured rules, each with its place; tables only as places that merged cells may not touch.
  - Not on the copy, each with its own check where its change is made: drop-down lists (the state noted before the step, OFFICE-30), notes, names, formulas, filters, tables, and pictures, shapes and charts.
  - **ONLYOFFICE's own, left as it is:** a row or column step that is taken back leaves the places of the notes' windows where the step had put them. When such a note is then
    deleted with its row and comes back by an undo, the other person's note has no place; it is shown, and ONLYOFFICE leaves a note without one out when it writes the file
    (`Serialize.js`, `WriteComments`). Seen in the model only, on the untouched source too; what the saving server makes of it is not tried. The rounds count it under its own name.
  - **Tests:** `model_trial/several.js` does several undos in a row with a colleague in between, on two sheets, also of cells cut within a sheet and to the other one. What a
    colleague typed into cells that had been cut there goes back with those cells. After each undo it compares, on both people's pages and for one who opens the file later: values, merged cells,
    links, coloured rules, notes, sums (also those that look at the other sheet) and names. The notes move with the editor's own code there. In `several.js` and `between.js` undo is also pressed once while no lock is given, before the colleague's step arrives: nothing changes, and the next press works as if the first had not been. Not compared in it: lists (`lists.js`), filters, tables and drawings (the trials in
    the browser: `undo_trial.py`, `lock_trial.py`).
- **A drop-down list (validation) that only went along with rows or columns** goes back with them, with its source: as noted before the step, moved along by whole rows or columns of others since; otherwise the undo is refused (OFFICE-30). One of several ranges deleted whole is taken out of the list's cells also when the others stand still
  (`CDataValidation.prototype.shift`, a fault of theirs: the list then stood on cells it never had).
- **A colleague's change that throws an error on the copy** refuses the undo and leaves nothing behind: recording, an open transaction, the mark "not sent" and the lock on calculating are put back
  (`Workbook.prototype.transformFormulasByChanges`). Otherwise what the person types next would be neither recorded nor sent.
- **The change record gets one optional property,** `isPutBack`, only in the record of rows or cells that an undo puts back. Filters use it to give each person's own answer for these rows (OFFICE-22).
  Every other record keeps its bytes. ONLYOFFICE's own script passes over it, and a record without it is read as before: tried both ways with one person on the untouched script.
- **On a site only with no file open, and every tab loaded anew afterwards; the same on the way back** ([release SOP](sop/production-release.md)). A tab on the old script loses nothing by the new
  record, but its own Undo still has the old fault.
- **Limits:** a colleague's newer value is never replaced by an older one, so such an undo is refused. An older server beside newer tabs was not tried. `common/collaborativeHistory.js` is shared
  with the text and slide editors; only the spreadsheet script is built and put in place, so nothing changes there, and those editors were **not tested** with it.
- **Tests:** `undo_trial.py` in the real editor (`.github/workflows/editor-source-trial.yml`): the cases of the issue on the untouched image (wrong) and with the repair; tables, 5,000 rows, saving and opening
  again, redo; `lock_trial.py locks` (an undo and a colleague's step that cross, in both orders) and `lock_trial.py asked` (two requests at the same moment, a word far from the rows, links, charts, a picture and a shape put in, pasted, moved and deleted, the visible rows of a filtered table, late answers, a lost line, drop-down lists, also as the saved file has them), `lock_trial.py fault` (the server never hears of the undo's request: the named cases must go wrong) and `lock_trial.py count` (how often an undo is refused while a colleague types); people at random, compared with a model of the sheet; the notice; one person with the published script; comments and what a colleague puts into new cells (`notes`); 2,499 blocks (`speed`).
  `stress_trial.py` no longer lists a sort taken back with two people as known.
- **Upgrade:** **re-apply** with the other patches; first run `undo_trial.py cases` on the untouched new version. **Upstream:** a text for the issue above is ready, not posted yet.
  **To retire:** yes, when a release passes `undo_trial.py` by itself.

### OFFICE-25 Our build of the spreadsheet script (31 December 2026; build anew at every upgrade)

- **What and why:** until 31 December 2026 our repairs changed statements in ONLYOFFICE's **built** script while the editor started, found by names that are other ones in every
  build. Now they are readable patches to their public source (`ONLYOFFICE/sdkjs`), in `integrations/onlyoffice/source/`; the script is built from source and patches, and the image
  stays untouched. Each repair stands where the fault is, and can be offered to ONLYOFFICE as it is.
- **Why the build can be trusted:** the source at tag `v10.0.0.169`, unchanged, compiled with Closure Compiler `v20240317`, gives the image's own two files **byte for byte**. The
  GitHub check proves that first, each time, and then builds the same with our patches.
- **Pinned** in `source/lock.json`: the tag and its commit, the compiler with its checksum. `source/build_cell.py` refuses any other. Another compiler gives other short names, and so another
  file. Both are in our own copies (`tools/upstream_copies.py`).
- **The patches,** in this order: `10-filter-follows` (OFFICE-19, 22), `15-hidden-rows-stay` (OFFICE-23), `17-only-removed-rows` (OFFICE-26), `18-hidden-rows-keep-theirs` (OFFICE-38), `20-filters-kept` (OFFICE-2, 8, 15, 17, 21, 27, 29, 32, 35),
  `30-headings-stay` (OFFICE-20), `38-copy-keeps-to-itself` (OFFICE-33), `40-undo-own-step` (OFFICE-24), `42-lists-follow` (OFFICE-30), `44-sign-stays` (OFFICE-34), `45-rules-follow` (OFFICE-28), `46-heading-stays` (OFFICE-36), `47-heading-filled` (OFFICE-39), `49-cut-names-the-sheet` (OFFICE-40), `51-arrays-stay-whole` (OFFICE-42), `50-own-rules` (OFFICE-11, 14, 16, 18: ours, not faults of theirs, except 14 and 18). After the first packed version came `52-joining-frees-locks` (OFFICE-44) and `60-one-pass` (OFFICE-23). Changed places carry a comment with the date and the entry; the heading of the built files says that they are changed, when, and where the patches are (AGPL v3).
- **`40-undo-own-step` and `38-copy-keeps-to-itself` only together.** To work out formulas, the undo repeats a step on a copy of the workbook. Without 38 that also reaches the page itself: the notes on the sheet
  moved twice for the person who took the step back, and moved even when the undo was refused. Found by `model_trial/several.js` on a source without 38. A test holds that both are among the patches.
- **What a site gets:** the folder `integrations/onlyoffice/editor/`: the two built files, packed, `build.json` (what they are made of, their checksums and those of the image's own) and `use.py`. The
  built files are put there only for a version meant for a site (`build_cell.py pack`), and not before `10-filter-follows` is among the patches (OFFICE-19). `tools/prepare_runtime.py` refuses
  a revision without them, built without that patch, with another checksum, made for another image than the stack's, or with a file that does not belong there; `use.py` refuses such a file too and runs with `python3 -I`.
- **Taken into use wholly or not at all:** `use.py` runs before every start. It replaces both files, the packed copies for browsers and the server's compiled copy, and keeps the image's own
  beside them. If it is stopped half-way, the next start puts it right; the editor never starts with one file of each kind. An image whose files are not the ones we built for is left alone.
- **Which build runs:** `use.py --which`. `tools/editor_safety.py watch` writes it down every five minutes; the image's own script where ours should be is an alarm.
- **Only the spreadsheet editor.** A change in the shared part (`common/`) reaches spreadsheets only; texts and presentations keep ONLYOFFICE's own files.
- **On a site only with no file open, and every tab loaded again afterwards,** as OFFICE-15. **Way back:** the revision of before, the same way; the container is made anew.
- **Before a release, by hand:** a pull request can change the built files and their proof together. So: 1. start "Editor source trial" from **main**, on the commit to be released; its step
  "The files kept for the sites are what source and patches give" must say so. 2. If `source/lock.json` changed since the last release, compare it with the publisher: the tag and its commit on
  ONLYOFFICE's GitHub page, the compiler's checksum with the package at npm. Write both into the release record.
- **Upgrade:** 1. `faults.py --image NEW --untouched` says which faults the new release still has; drop the patches it no longer needs. 2. Set tag, commit and version in `lock.json`; the
  unchanged build must be the new image's own files. If not, their compiler or its settings changed: find them first. 3. Apply the patches; one that does not apply is adapted by hand in
  readable code. 4. `faults.py` for the whole table, then the stress trial. 5. `pack`, and the test site.
- **Tests:** `.github/workflows/editor-source-trial.yml` (build, swap, every fault with and without ours, speed, stress), `source/swap_trial.sh`, `tests/test_onlyoffice_built_script.py`,
  `tests/test_onlyoffice_faults.py`, `tests/test_editor_safety.py`.
- **The untouched image in the round of the joined patches** (run 53021857812, 31 December 2026) was asked only for the parts it had not answered with the same cases; for the others its table says "not known".
  They were answered before: `view`, `made`, `heading`, `rename` and `fault` in 52914165920; `clean`, `rules` and `speed` in 52942429143; `several` and `shift` in 52967104815; `cases` in 52948140167; `notes` in
  52962508664; `sources` and `copies-undo` in 52986964788; `renamed-old` in 53002438690; `headings` in 53016259712. The number of cases was the same; the trial scripts have changed since, so not every case is proven
  unchanged. One case of `asked` ("a chart deleted") is missing in the round, because a page did not open; 53019956212 answered all 41.
  The next round, with the repaired undo, the lists and the cells cut to another sheet (run 53055201612), asked it only for `locks` and `notes`, whose cases had changed, and for the count of the start. `cut-to-sheet` was answered in
  53044099801, the rest in 53021857812 and the runs above.
- **The first packed version** (1 January 2027) is the pair that run 53055201612 built and tried: the thirteen patches above, the same by checksum. 63 jobs of that round were right, three were red, each explained:
  `page`: ONLYOFFICE refuses a second person's first view now and then, 1 of 30 on the untouched image and 2 of 30 with ours (run 53065350542). `random2`: the trial's judge was wrong, and blames the untouched image the same way, 10 of 10 (run 53069843704);
  repaired in `stress_trial.py`. `count`: broken-off starts, OFFICE-37.
- **Opened in Excel LTSC 2021** (1 January 2027): 136 workbooks saved by the editor with these patches, all without repair and with their tables; a file damaged on purpose was refused before and after. 27 come from that round
  (`asked`, `cut-to-sheet`, `excel`, `hidden`), 109 from run 53081030621 (`rename`, `heading`, `headings`, `headings-text`, `renamed`, `moved`: OFFICE-20, 21, 23, 36, 39).
  Only opening and tables were looked at; values and looks were not compared.
- **The second packed version** (1 January 2027): eighteen patches, those thirteen (`40` and `42` are newer than in the first) with `44-sign-stays`, `45-rules-follow`, `51-arrays-stay-whole`, `52-joining-frees-locks` and `60-one-pass`.
  Run 53103782373 built the pair; run 53107812194 built it anew and found the kept files to be what source and patches give, byte for byte. Right with ours in the second run: `excel`, `rename`, `renamed`, `headings-text`, `cut-to-sheet`, `arrays`,
  `joining`, `undo-rule`, `undo-sign`, and the swap. In the first: `undo-rule`, `undo-onto`, `undo-noteplace`. Red there: `undo-sign`, because the trial typed without a pause (see the faults not repaired by us); five rounds of it with the
  repaired trial were all right with ours and all wrong on the untouched image (run 53116090078). `undo-typed`, the same with and without ours: [#4075](https://github.com/ONLYOFFICE/DocumentServer/issues/4075).
  The other parts of the whole round were not asked again with this pair.
  Two people and pivot tables, random steps compared with the script without the one pass (run 53107001268): 117 rounds and files, 73 of the steps changed something, none not alike; also with one script of each kind side by side.
- **The second version opened in Excel LTSC 2021** (1 January 2027): 152 different workbooks saved in run 53107812194 (`arrays` 16, `cut-to-sheet` 11, `excel` 15, `headings-text` 26, `joining` 2, `rename` 14, `renamed` 16, `undo-rule` 52), all without repair
  and with all their tables; a file damaged on purpose was refused before and after. Values and looks were not compared. A list whose source names a table's column (#4075) is not among them: Excel refuses that one.
- **Speed** (31 December 2026, GitHub, made-up file, one run each; image's own / ours): opening 2.4 / 2.25 s, 5,000 rows 2.5 / 1.8 s, 1,000 cells written 179 / 158 ms, memory 108 / 109 MB. No difference
  beyond chance.
- **Workaround to retire:** patch by patch, as ONLYOFFICE takes them over; 11 and 16 stay ours.

### OFFICE-26 A colleague's text stays beside its record when rows or columns are deleted (31 December 2026; re-apply)

- **What and why:** two people in a file. One chooses a row that a filter hides on his screen, then Delete > Entire row: nothing is deleted, as it should be. The next word a colleague types stands one row
  too high on the screen of the first, beside another record, and can go into the saved file that way (seen on ONLYOFFICE's own images, 31 December 2026: both screens on 10.0.0 and 10.1.0.7,
  the saved file on 10.1.0.7). Met by the random rounds of the stress trial (seed 82).
- **Cause (ONLYOFFICE's own):** each person keeps a note of the rows and columns he has put in or taken out and not sent yet, and moves what arrives from others by it. The note also goes to the others,
  whose editors move their own next change by it before they send it. `WorksheetView._isLockedCells` made the note from what was chosen, when the lock was given, and not from what then moved.
- **How:** `integrations/onlyoffice/source/17-only-removed-rows.patch`: the note is made where the change is recorded (`Worksheet._noteOwnShift`, called by `_removeRows`, `_insertRowsBefore`, `_removeCols`
  and `_insertColsBefore`), once for each block that really moves. Every menu item and every macro comes through there. Undo and redo note for themselves, as before.
- **Every place looked at (31 December 2026, by the code; the trial's part `blocks` tries those marked T):**

  | Place | The editor as it is | With the repair |
  |---|---|---|
  | Rows deleted, some or all chosen rows hidden by a filter (T, part `rows`) | wrong: hidden rows are noted | right |
  | Rows deleted, several blocks chosen with Ctrl (T) | wrong: one block is noted | right |
  | Rows deleted, all rows of a table chosen (one stays; T) | wrong: one row too many is noted | right |
  | Columns deleted, one block | right: a filter hides none, and those hidden by hand go too | right |
  | Columns deleted, several blocks chosen with Ctrl (T) | wrong: one block is noted | right |
  | Rows or columns put in, one block (T) or several chosen | right: only the last block chosen gets new ones, and that one is noted | right |
  | Whole rows or columns put in or deleted by a macro (T) | wrong: nothing is noted | right |
  | Cells put in or deleted with a shift; table rows and table columns (T: a table row) | right: nothing is noted, but every cell that would move is locked first, and a step on one in use is refused | the same |
  | Cells put in or deleted with a shift by a macro | wrong: neither noted nor locked | the same, not repaired |
  | Undo and redo | right: noted from the record itself | the same |

- **Every block of rows is locked:** with several blocks chosen, `WorksheetView.changeWorksheet` locked only the topmost for the others (columns: all). A colleague could be typing in a row of another block
  while it was deleted. Now all are locked, so the deletion is refused as with one block, and possible once the colleague is done.
- **Known limit, not repaired:** a macro that shifts cells (not entire rows or columns) takes no lock and makes no note, so a colleague's text that crosses it on its way can stand in the wrong
  cell. By the code only, not tried. It needs a lock for macros, which is another kind of change.
- **The change record:** the same bytes. The numbers that go along with it, for the locks and next changes of the others, now name what really moved.
- **Upgrade:** **re-apply**. **Tests:** `follow_trial.py`, part `blocks` (see the table) and part `rows` (a hidden row chosen; the colleague's words sent before and after the deletion, each reaching the other late; the undo, when the repair of
  Undo is in the build). **Upstream:** https://github.com/ONLYOFFICE/DocumentServer/issues/4056. **To retire:** yes, when a release holds the fix.

### OFFICE-27 Excel refuses a saved file: a column without a filter in a view, two views of one name, a name too long (31 December 2026; re-apply)

- **What and why:** in a sheet view (also in one's own private view), OK with everything ticked on a column that had no filter left that column in the view without a filter. A second OK on the same
  column took it out again; "Clear", and everything ticked on a filtered column, never left one. Excel LTSC 2021 ends
  itself on such a file and then offers to repair it; after the repair the formats and pivot tables are gone. Proven on 31 December 2026 with Excel itself: the same file with only these empty
  entries (`<columnFilter ...></columnFilter>` in `xl/namedSheetViews`) taken out opens whole. In ONLYOFFICE the file always opens; no cell is lost.
- **How:** `integrations/onlyoffice/source/20-filters-kept.patch`. A column that filters nothing is not kept when OK is given with everything ticked (OFFICE-2), and none is written into the file
  (`CT_NsvFilter.toStream`), whichever way it came there. A file saved before is put right by its next save in our editor.
- **Two views of one name on a sheet** are refused by Excel LTSC 2021 in the same way, also when the names differ only in capitals (tried with Excel itself, 31 December 2026; accented letters and other
  scripts not tried). The editor could make them: two people adding a view at the same moment both got "View1" (each page looks only at the views it knows), and a rename never asked whether the name was
  taken. Now the second one gets the next free name, as a copy does ("View1 (2)"), without a message. Because every page holds the views in an order of its own, the names follow from the views' numbers,
  which are the same on every page and on the server: the lowest number keeps the name (views of the file first, in the file's order). When the first view goes or gets another name, the second gets back the
  name it was given; when somebody types the name exactly as it is shown, with its number, it stays. An opened file that already has two such views is put right by its next save.
- **A view's name over 127 characters** is refused by Excel too (tried with Excel LTSC 2021 itself, 31 December 2026, 127 opens, 128 does not; counted in UTF-16 units: 63 emoji and a letter open, 64 emoji do not). ONLYOFFICE's window takes no more, but the number behind a
  copy, or "Private - " before a long full name, went over it. The name is now cut, then the number put behind it; a longer one in a file is cut when the file is opened, and saved so.
- **Our page** (`editor-wopi.ejs`) knows the view it made by itself, not by its name. Two people with the same full name who filter before the editor's list of people is complete ask for one name; the second
  went into the first one's view, and the filter ran there. A number behind the name (`carries`, `stillAsMade`) is not a name a person gave. While the person's own entry is missing in that list, the list is not
  there yet: no view is taken by its name, a filter waits for the list, and after 10 seconds it gets a view of its own.
- **A page that still runs the older script** finds views by their name: with two of one name a filter or a deletion can hit the first of the two. So everybody opens the file again after a release that changes
  the script; our release steps close every file before it.
- **Files saved before the repair** stay refused by Excel until then: open the file here, type into a cell, let it be saved, download it again.
- **Every workbook the trials save** is looked at (`filter_trial.look_at`): no column without a filter, no column twice in one filter, no two views of a sheet with one name (capitals make no difference), none with a name over 127 characters. A column twice in one filter opens in Excel (tried 31 December 2026): the trials say so in a line of its own, not as a refusal. A column with only its button hidden opens too.
- **The change record:** the same bytes; a view that waits for its name is recorded with the name it was given. An older script would show two equal names (see above).
- **Upgrade:** **re-apply** (it is part of patch 20). **Tests:** `filter_trial.py`, part `excel`, and the check above in every part. Excel itself is not in the trial. **Upstream:** https://github.com/ONLYOFFICE/DocumentServer/issues/4058 (two views of one name) and
  https://github.com/ONLYOFFICE/DocumentServer/issues/4060 (the column without a filter).
  **To retire:** yes, when a release passes the part `excel` by itself.

### OFFICE-28 A coloured rule's formula goes along when cells move (31 December 2026; re-apply)

- **What and why:** a rule of conditional formatting that looks at a cell (`$C$5`) kept that text when cells moved. On the screen the colour went along, but the rule's own window, the saved file and the
  file opened again still had the old cell: the colour was gone or wrong for the next person who opened it. No undo and no second person is needed.
- **Cause (ONLYOFFICE's own):** the parsed formula of a rule is told when cells move, its text is not (`CConditionalFormattingFormulaParent.onFormulaEvent` leaves out `ChangeFormula`; a validation
  does take it). A rule that was never evaluated (no colour, a sheet nobody has open) was not told at all, and nor was the value of a scale, a bar or a set of icons in the file.
- **How:** `integrations/onlyoffice/source/45-rules-follow.patch`. The formulas of a rule listen from the moment the rule is on a sheet until it is taken off, and what they become is kept as their
  text: formula rules, "between", scales, bars and icons with a formula. Top, bottom and average rules hold none.
- **The cell it looks at is deleted:** `#REF!`, as in a validation; undo brings the formula back.
- **A relative formula** (`A2=A3` for A2 to A100) keeps one text for the whole rule. When cells move under a part of it only, the text is written for the way of looking that more than half of the cells have afterwards. Without such
  a majority the rule follows for its first cell, exactly as the untouched editor does on the screen. Compared over 140,000 random moves: in those without a majority that text is right for more cells than one
  left unchanged (about 59 against 50 in 100), and ours was never right for fewer cells than the untouched editor's.
  **Known limit:** Excel cuts the rule in two there; ours is wrong for the few cells at the edge: with a row put in at 3, A2 and A3; two rows at 50, A49 to A51. Compared with what Excel LTSC 2021 saves, nine cases.
  Cells cut and pasted over a side of what a few rows look at cut that side off for these rows only, as in a cell's formula; the rule keeps what most rows look at.
- **A rule with several places** loses the one whose cells are deleted; ONLYOFFICE left it, over the cells that came there.
- **Single cells deleted, the rest shifted left or up** (DocumentServer issue 4066): where the deleted cells are as wide (or high) as the rule, it stays whole, and the cell that comes into the gap gets it. ONLYOFFICE gave the
  deleted cell's part to the cell beside it. Compared with Excel LTSC 2021: a rule on C2:C9 with C5 deleted, on C2:D9 with C5 and with C5:D5, on C2:F5 with D3 deleted upward, and two cells put in to the right. The first or last
  cell of the rule is treated in the same way; that was not looked at in Excel.
- **Cells cut onto cells that have a rule:** ONLYOFFICE took the place out of the rule at every cut. Now the rule keeps it, as in Excel, also beside a rule that the cells bring along on the same sheet. Cells from another
  sheet still take their place out of it when that sheet has a rule anywhere: Excel does the same. Compared with Excel LTSC 2021 in eleven cases, seven of them in the trial. Copied cells are as before.
- **Cells with a rule cut to another sheet:** the rule goes along, and looks along with its cells: `E2>2` of E2 says `G29>2` in G29. ONLYOFFICE left the old address in it, so that it looked at the wrong cells of the new sheet. Compared
  with what Excel LTSC 2021 saves, nine formulas. Where a formula names its own old sheet (`Sheet1!E9>1`), Excel looks at the new sheet afterwards; ours keeps the old name.
  **Left as ONLYOFFICE has it:** a rule whose cells have all gone stays on the old sheet as well; Excel takes it away there. Deleting it at the cut was tried: where the rule looks at the cells that are cut, the undo brought it
  back with `#REF!`.
- **Cut again after a refused undo** (1 January 2027): with two people the undo of cutting the cell that a rule looks at is refused, with the notice. Who then cuts the old, now empty place onto the new one gets `#REF!` in the rule, as in every formula that looks
  there; Excel LTSC 2021 does the same, and so does the untouched image, where that undo does nothing either.
- **While the page shows R1C1: left as ONLYOFFICE has it, and wrong there** (1 January 2027). ONLYOFFICE keeps and reads formulas in the style that is shown. Seen in the browser on the untouched image
  (run 53093831701, two people): one shows R1C1 and deletes the rows above `=C5*2`; after the style is turned off, that page has `=R[1]C[2]*2` instead of `=C3*2`. The other page and the saved file are right.
  Filling down and copying a cell came out right there. Seen only without a browser (`model_trial/r1c1.js`), in the untouched source and with this patch: after filling down, the other page gets `R[6]C[2]*2` and can't read it; names, cells and a table's total row keep R1C1 texts on the page that moved them; a rule on `C5` that is copied there can be read as "column 5".
  **Ours does five things there,** so that nothing gets worse than without us: what this patch moves itself, a rule's formula, is kept in the A1 style (`onFormulaEvent`, `CFormulaCF.setOffset`, a cut to another sheet); a rule's kept text is read in the A1
  style (`CFormulaCF.init`; the value of a scale that was typed in R1C1 is read as it was typed), because a rule notes here what its formula becomes; so is a noted rule, from a colleague or brought back by an undo (`UndoRedo.js`); the undo, and two people's changes that cross, count their formulas in the A1 style (`_forwardTransformationFormula`); and an undo that would send a text in the R1C1 style is refused
  with the usual notice (`CUndoTrace.HasShownStyle`). `executeInR1C1Mode` gives the style back also after an error: the one pass (OFFICE-23, `CShiftRun.Start`) catches an error from in there, and the page would have stayed in A1.
  `model_trial/r1c1.js TREE UNTOUCHED` does every step in both styles, with our patches and without, and compares each text on both pages. The full repair, one rule "a kept text is always A1", is begun but not in this set.
  **Known small corner:** a colour scale with a value typed in R1C1 may lose its colour on that person's page after the undo of its deletion (read in the code, not seen). **Not tried:** the clipboard; the links of `IMPORTRANGE`.
- **A rule or a list that names a table** (`SUM(Data[No])>1`, `Data[Town]`): Excel LTSC 2021 refuses the whole workbook; through a name, or with `INDIRECT`, it takes it. The editor lets a person type such a list and saves it as typed;
  Excel refused that very file (1 January 2027, untouched image). Excel doesn't let a person type either. For the rule the browser has not shown it yet.
  Not repaired here; reported, https://github.com/ONLYOFFICE/DocumentServer/issues/4075. `undo_trial.py typed` shows what it does.
- **A difference from Excel that stays:** a cell put in below a coloured one is coloured in Excel. In ONLYOFFICE it isn't, before and after this patch.
- **Also put right on the way:** a copied sheet shared its rules with the first one, so a row put in on one moved the rules of both. Each has its own now.
- **The change record keeps its bytes;** each person's editor shifts the formula by itself. Only a page that shows R1C1 sends other bytes than before: the formulas of its undo are in the A1 style. An own undo with two people sends a lost formula back in ONLYOFFICE's own record for "the formula of a rule is changed".
- **Undo (OFFICE-24):** a deleted rule, or a rule's old formula, is no longer brought back when cells have moved since: it would point to the wrong cell. The undo is refused.
  With a colleague in the file, a step that reaches a rule with a formula is taken back only when nobody has put in, deleted, cut or moved cells since on a sheet of that rule: its own and those it looks at (`CUndoTrace.AreRulesSure`, asked
  before anything is worked out; a name, a table or `#REF!` in the formula counts as every sheet). Why so strict: the text depends on which cells the rule has at that moment. Counting it back exactly was tried and went wrong
  without a word in three cases of random trials. A cut that took a part of an area a rule looks at isn't taken back either, also when nobody has done anything since. Rules without a formula are not touched by this, and one person alone
  in the file takes back everything.
- **Time:** 5,000 rows, every other row deleted in one step (2,499 blocks), in node on a quiet machine. 50 rules that look into their own row (`$B2>1`): 1.9 s and the undo 2.5 s; 50 that compare with the next row (`$B2=$B3`): 2.5 s and
  3.1 s; 20 of these: 1.1 s and 1.9 s; without this patch 0.6 s and 1.2 s for 50. The cells are not counted where more than half of them surely look as far as before (`_isMostlyKept`); the result is the same. A rule that compares with
  another sheet is still counted at each block.
- **Goes with `49-cut-names-the-sheet`:** cells cut to another sheet take along every formula that looks at them, also an area with the sheet's name in front (`Sheet1!$B10:$C10`). A rule counts its cells in the same way. Without 49
  the text of such an area stays as it is.
- **Limits:** a file already saved with the wrong cell cannot be mended by us: it does not say which cell was meant. A rule made by one person at the very moment another one moves cells is not covered, as with a validation.
  Where no way of looking has a majority (few rows, or every row cut to another length), the rule is right for a part of its cells only: look at it then. The same at the very edge of the sheet, where an area
  goes round to the other end and no text can say it. When two people move cells at the same instant, their pages can choose differently until the file is opened again.
  A page that still runs the older script keeps a place of the rule whose cells are deleted until it opens the file again.
  **So no file may be open on the day of the change, and every tab is loaded anew.** Each page moves the formula by itself, and the older script does it otherwise: when such a page cuts cells onto the rule F29:G32 with `$A29>1` and
  takes that back, a page with the new script says `$A2>1` afterwards, without a word.
  When a part of a rule's cells is pasted over, ONLYOFFICE makes the rule smaller and leaves a relative formula as it was (not changed here).
- **Tests:** `undo_trial.py rule`, and `undo_trial.py onto` for cells cut onto a rule, in the real editor: each case asks everybody's window, the saved file and that file opened again; wrong on the untouched image. `source/rule_oracle.js` (in the build, without a
  browser): 20,000 random rules and moves; ONLYOFFICE's own function moves the formula of each cell by itself, and the rule must say what more than half of them say, else what the untouched editor says.
- **Tests without a browser:** `model_trial/rule-cells.js`: single cells put in or deleted, against what Excel has. `model_trial/rules.js`, as `lists.js` for OFFICE-30: what every cell of every rule looks at before a step and after its undo, on both pages and for one who opens the file late.
- **Upgrade:** **re-apply**; first run `undo_trial.py rule` on the untouched new version. **Upstream:** the cuts are reported, https://github.com/ONLYOFFICE/DocumentServer/issues/4074 (1 January 2027); R1C1 isn't yet. **To retire:** yes, when a release passes that part by itself.

### OFFICE-29 Several sheet views deleted at once: wrong ones go (31 December 2026; re-apply)

- **What and why:** `Worksheet.deleteNamedSheetViews` (`cell/model/Workbook.js`) looks up each view's place by its name in the list as it is by then, and still subtracts the number of views already taken out.
  From the second view on, another one goes than was asked for: it could be a colleague's. ONLYOFFICE's own window deletes one at a time, where this can't happen. Our page's clean-up (`editor-wopi.ejs`,
  `emptyBin`) is written for several, but by the code never holds more than one view for a sheet. Found by reading, before anybody met it.
- **How:** `integrations/onlyoffice/source/20-filters-kept.patch`: a view is found by its number, at its place at that moment; one that is gone already is passed over (it stopped the editor before).
  So a view that our own rule sets aside (OFFICE-16) needs no line of its own there.
- **The change record:** the same bytes, one record for each view.
- **Upgrade:** **re-apply** (part of patch 20). **Tests:** `filter_trial.py`, part `several`: two people, three views in one call in two orders; the right ones go on both pages and in the file.
- **Open: seen once, cause not proven** (31 December 2026). In one run with our build the second person's new view was never made, and the word they typed after the deletion was missing on the page and in the
  file. In the next run both words were there. It may be that ONLYOFFICE refused the new view with its own window and that window took the word; the trial now records the window and reads the cell on both pages.
- **Upstream:** to be reported. **To retire:** yes, when a release passes the part `several` by itself.

### OFFICE-30 A drop-down list looks at the wrong cells after rows or columns were deleted (31 December 2026; re-apply)

- **What and why:** a drop-down list whose choices stand in cells (`$C$5:$C$8`). Rows or columns above or left of it are deleted: the list moves with its cells, but its source keeps the old place, so it offers
  other cells. With two people the wrong source is saved, and an undo of such a deletion could end with it. The editor says nothing.
- **Cause (ONLYOFFICE's own):** before the rows are taken out, the list is replaced by a copy with other cells (`CDataValidations.change`). The formula of the copy is not parsed yet, so it does not listen when the
  rows go. It starts to listen at its first use, too late.
- **How:** `integrations/onlyoffice/source/42-lists-follow.patch` (`DataValidation.js`, `Workbook.js`, `UndoRedo.js`, `History.js`). The copy listens at once and the one it replaces stops; a new list listens from the
  start. At each step that moves or removes cells, `Workbook.followValidations` asks every list and condition once, before the formulas of the sheet move.
- **The rule: every reference is judged alone.** A list has one text, written for its first cell (smallest row, smallest column). Each cell that remains goes on looking at the cell it looked at, by the ordinary shift of a
  formula; each reference is then written the way most of those cells need it. A cell that has lost what it looked at has no vote. "Same" means the same cells for the whole list (`$A$5`, and `C$5` in a list of one column),
  "own" means another cell for each (`$C10`, and `C$10:C10`, whose ends are judged each for itself).

  | What happens | "same" reference | "own" reference |
  |---|---|---|
  | Rows, columns or cells in or out elsewhere | as in any formula | as most of the cells need it |
  | The first cell of the list deleted | as in any formula | written for the new first cell: F10:F14 `$C10`, row 10 out: F10:F13 `$C10` |
  | What it looks at deleted | `#REF!` | the cells that still have theirs decide: C10:C14 `C10>C9`, row 9 out: C9:C13 `C9>C8`; none left: `#REF!` |
  | What it looks at cut | follows | follows when more than half of the cells have theirs in the cut, else stays |
  | Part of the list cut | unchanged | written for the new first cell |
  | List and source cut together | follows | follows |
  | No majority | cannot happen | for a cut, the first cell whose source stays; else the first one that still has a source |
  | The text would reach over the edge of the sheet | cannot happen | `#REF!`, as in the untouched editor |

  A source on another sheet follows what happens there, whatever the sheet is called (`Q1`, `Jan26`); a defined name in the text stays, the name itself moves. A list cut to another sheet goes there as in the untouched editor.
- **One text can't say everything:** where the cells need different texts, the minority looks at another cell than before. A cell whose own source was deleted is checked against whatever the common text then gives.
- **The change record:** only that of a list whose first cell was deleted and whose source is not fixed holds another text (`$C11` instead of `$C10`): it is written for the new first cell before the rows go, and the page that
  receives it moves it with them. All other records keep their bytes. Every page works out the followed text itself, from the same state; the note of the text before and after stays on the page that made the step, for its undo. A
  page on the old script would show such a list wrong, so: no file open while this goes in, and every tab loaded anew, as for OFFICE-24.
- **One person's undo and redo** put back the exact text, also after `#REF!`.
- **An own undo with two people puts back what was noted; nothing is worked out.** Every step notes the whole state (cells and both texts) of each list whose cells or sources it reaches, also when
  the text stays as it is: with F10:F14 `$C10` and three of the five source cells deleted, the text still says `$C10`, but the rows coming back would have moved it to `$C13`. The undo writes exactly that state back when nobody has
  touched the list, its cells or what it looks at since. When a colleague has
  only put in or deleted whole rows or columns since, away from those of the step, the noted state first goes along with these, with the editor's own code for moving a list; the list that stands there has to be exactly where the
  state after the step gets to the same way. In every other case it is refused: rows or columns right beside or inside those of the step, rows or columns deleted that
  only the noted list has with its cells or its source (a list deleted, cleared or cleared in part), single cells moved, the list itself changed, or where a colleague added a list that the undo would have to move, put another list on cells that the undo would give theirs back, or renamed or deleted the sheet or name a deleted list looks at.
  A sort moves what the cells hold, not the cells: with a list or its source in the sorted block it can be undone with two people, which was refused before. The person's own later steps are taken back first and count as gone.
  The notes stay on the page that made the step. The undo itself sends a record for each list the step reached, so it holds more records than before; their form is ONLYOFFICE's own.
- **A colleague who deletes rows and takes that back:** nothing in what the page receives says that it is an undo, it looks like new rows. A list that stands gets its cells and its source back with a change of its own, and that is
  seen. A list that no longer stands gets nothing, so the noted state would have lost the row for good. That is why deletions of its own rows and columns are refused. The last check on a copy (OFFICE-24) can't see it: it would compare
  the list with the same state worked out from the same changes.
- **Its own file,** so that it can be dropped alone when ONLYOFFICE repairs it. `40-undo-own-step.patch` must not be released without it: undone lists would go wrong.
- **Limits:** a file saved with a wrong source before this repair keeps it; set the list's source anew. Where a file already has two lists on one cell, an undo with two people that reaches these cells is always refused.
- **Tests without a browser:** `integrations/onlyoffice/model_trial/` loads ONLYOFFICE's own model from the patched source into node. `locks.js` holds what an undo asks for against the lock of a colleague, `drawings.js` does the same for charts made by the editor's own code, shapes and pictures, `sides.js` and `twice.js` look at the cells of a coloured rule after cells came or went beside it or in it, `cutback.js` at the undo of a cut to another sheet, `cutsheet.js` at everything that looks at the cut cells (OFFICE-40). `blocks.js` takes several blocks of rows, and any other mix of steps, out and back at random, and compares values, rules, merged cells, links and lists with a count of its own. `lists-since.js` takes a step back after a colleague's whole rows or columns, some of them taken back by the colleague, and compares every cell of every list with a result counted without the editor's code. `lists.js` compares the source of every cell before a step and after its undo (both pages, one who
  opens the file late, and the list as the editor writes it), with fixed cases and random rounds; `between.js` tries what a colleague does in between; `throws.js` a step that throws on the copy. They run in the build of `editor-source-trial.yml`
  and are the first thing to run on a new version of ONLYOFFICE. They don't show the page, the server or a saved xlsx.
  `notices.js` keeps the notices inside the editor as they are there, made by the editor's own function for opening. Until 1 January 2027 checks with a table replaced them with a function that does nothing; a formula with
  a table's name then kept the old area, and looked like a fault of the editor. Now a check that puts its own handlers in stops, and a notice that nobody hears, or a question to the window that the page cannot answer, makes the check fail unless `notices.js` names it with the reason. `table-sum.js` is the case itself.
- **Tests:** `lock_trial.py sources` (`editor-source-trial.yml`): rows and columns, put in and deleted, another sheet, a name, `#REF!`, undo by one and by two people, two undos in a row, most of the source cells lost while the text stays, saved and opened again, on the untouched image and with ours.
- **Upgrade:** **re-apply**; first run `sources` on the untouched new version. **To retire:** probably soon: on 31 December 2026 ONLYOFFICE's test images 10.0.5.68 and 10.1.0.7 offered the right cells to one
  person after rows and after a column were deleted, on the screen and in the saved file, also for a fixed cell inside a condition and for sheets called like a cell; 10.0.0 did not (`report_lists.py`, branch
  `p61/editor-report-lists`). **They still go wrong where a source is not fixed with `$`:** C10:C14 `C10>C9` with row 9 deleted and F10:F14 `$C3` with row 3 deleted both become `#REF!` for the whole list there, and a list
  of which the first cells were cut keeps the old text. So the patch can't simply go at the next release. Their undo and two people were not tried there. **Upstream:** the `#REF!`
  for the whole list is https://github.com/ONLYOFFICE/DocumentServer/issues/4062. Excel 2021, tried with the same steps, shows `#REF!` only for the first cell; the others stay right. **It is dropped at the next release only after our own cases (`lock_trial.py sources` and `asked`) pass there without it.**

### OFFICE-31 Version history: saved first, shown in Drive's own tab (31 December 2026; re-check)

- **What and why:** ONLYOFFICE's start page opens the versions with `window.open`, long after the click, so a browser's pop-up blocker stops it. With unsaved changes its web-apps first ask whether
  to leave without saving, and the OK of that question calls `undoAllChanges`: everything not saved yet is taken back (`LeftMenu.js`, `clickMenuFileItem`, case `history`, in all four editors).
- **How:** `integrations/onlyoffice/editor-wopi.ejs`, the block `VERSIONS-BEGIN` to `VERSIONS-END`, called once at the end of `onAppReady`, and `onRequestHistory`. It puts itself before
  `clickMenuFileItem` and the File menu's `fireEvent`, for `history` only; saves (`asc_Save`), asks the server to write the file (`forceSaveStart`) and waits until the end of that write is heard. For that
  `cloudLine` puts itself before `emit`, `onevent` and `onconnect` of the editor's Socket.IO, as soon as the library is loaded, and hears each message before the editor does. Then it sends Drive the message
  `versions`. Drive's half: `integrations/drive/workspace.js`, served as `workspace-20261231-erp.js` so that no browser keeps the old one; the Desk's: `linkOf` and `ask` in `place_holder.html`.
- **Relies on:** the controllers `LeftMenu` and `Main` by their names; `asc_Save`, `forceSave` (asks nothing for a reader), `asc_isDocumentModified` / `isDocumentModified`, `asc_onError`, `asc_onStartAction`,
  `asc_onEndAction` with the `Disconnect` number, `asc_onCoAuthoringDisconnect`; `require('socketio')` in the editor's frame, its `Socket` with `emit`, `onevent`, `onconnect`, and `prependAny`, which runs before
  the editor's own listener and hands on the same object (Socket.IO 4.5.3, run in node); the server's messages `auth`, `authChanges`, `saveChanges`, `unSaveLock`, `forceSaveStart` and `forceSave` with their `code`
  (0, 4 for "not modified"), `time`, `success`, `start`; that each `forceSaveStart` gets one answer and each end goes to everybody who edits; that Drive answers 425 for the properties of a file it still checks; Drive's
  link `/f/<id>?details=versions`; our editor page's own `typing` and `saving` messages.
- **If it goes at an upgrade:** without the two controllers ONLYOFFICE's own question comes back and the versions don't open (**silent**). If the messages can't be heard, the person stays in the file and gets the editor's error after a minute.
- **Not changed, and good to know:** while somebody edits the file, Drive refuses to set an old version back (answer 423, the file is locked) and its page tells the person nothing; the file stays as it is.
  Some seconds after everybody closed it, it works. Closing the editor can add one more version with the newest content, so the old one is then the second in the list.
- **Their two faults that we go round, for one later report (nothing posted yet; places at v10.0.0.169):**
  1. A write that failed is repeated at the next `forceSaveStart`, and the answer has no time and comes after the "done"; the editor then shows "Saving" for 15 minutes and an error, though the file is written.
     Server `DocsCoServer.js`: `applyForceSaveCache` (`commandSfcCallback` is awaited, `startedForceSave` stays null) and `startForceSave` (`res.time` is set only with `startedForceSave`). Editor `docscoapi.js`:
     `_onForceSaveStart` takes the missing time; `apiBase.js`: `onForceSave` starts the timer of `c_nMaxConversionTime`. The server gives the same answer without a time while it shuts down, though it writes nothing.
     We hand our own question's answer on as "not modified". **To retire** when the answer carries the time.
  2. The end of a write goes to everybody (`setForceSave`, `c_oPublishType.forceSave`), but the editor drops it unless it began that write itself (`docscoapi.js`: `_onForceSave`; `apiBase.js`: `onForceSave` only with a
     running timer), and "not modified" says neither whether all is written or a write still runs, nor reaches any listener (`onForceSave` with `refuse`).
- **Not known, and accepted:** a colleague's write that began before a person came and runs longer than 30 seconds after that. The newest version is then missing from the list until it is over.
- **Order at a release:** the Desk, then Drive, then the editor's page. A new editor page with an old Drive script saves and then shows nothing. Afterwards everybody whose Drive tab was open before
  **reloads Drive** (in the Desk: reload the page), or "Version history" does nothing there.
- **Upgrade:** **re-check.** **Tests:** `tests/test_editor_versions.py`; `integrations/onlyoffice/versions_trial.py` with the real Drive and editor, in Chrome with its pop-up blocker on.
  **Upstream:** the two faults above are to be reported together. **To retire:** no.

### OFFICE-32 A sheet view that is brought back, or copied with its sheet, holds its tables twice (31 December 2026; re-apply)

- **What and why:** Undo of a deleted sheet view gave it back with a second entry for each table and for the sheet's own filter; every further Undo of the same deletion added one more. A sheet copied with its views had
  the same. The view uses its first entry, so nobody sees it at first, and Excel opens such a file (LTSC 2021, four made-up files, 31 December 2026). When the view's filter is then taken off by the filter buttons, only the
  first entry goes, and the view can filter by the second one: what Default filtered at that moment (shown with the real functions outside the editor, not in it).
- **In the saved file** (untouched 10.0.0, 31 December 2026): after Undo alone the file is right, as an undone step is taken out of the record and only the page is wrong. A copy of such a view, and a copied sheet, are saved
  with the table two or three times. With a second person in the file the untouched editor does not bring a deleted view back at all; ours neither: both pages and the file agree, and nothing is said.
- **Cause (ONLYOFFICE's own):** `Worksheet.addNamedSheetView` puts in an entry for each table unless it is told that the view has them already; these two callers do not say so (`UndoRedo.js`, `Workbook.copyWorksheet`).
- **How:** `integrations/onlyoffice/source/20-filters-kept.patch`: both say so. A file that already holds such an entry loses it when it is opened (`CT_NamedSheetView.initPostOpen`); the first one stays.
- **The change record:** the view of a copied sheet is recorded with one entry for each table instead of two; the form of the record is the same.
- **Tests:** `filter_trial.py`, part `excel`, the four cases that end the part: undo, redo, undo again; a copy of the view; a copied sheet; two people. They count the entries on the page and in the saved file.
- **Upgrade:** **re-apply** (part of patch 20). **Upstream:** not reported; still so in 10.0.0.176 and on their main branch (31 December 2026). **To retire:** yes, when a release passes these cases by itself.

### OFFICE-33 A copy of the workbook changes the real one's name of a table (31 December 2026; re-apply)

- **What and why:** the editor works out how formulas look after somebody else's change on a copy of the workbook that nobody sees. When a table on that copy became longer or shorter, or lost a column, it
  told the real workbook. The real name of the table got the range of the copy, and all formulas that use the name were worked out again, for each block of rows. The
  comments, watched cells and frozen rows on the page also moved, or went away, for steps that were only repeated on the copy.
- **Cause (ONLYOFFICE's own):** `Worksheet.getSnapshot` clones each table together with what it tells its changes to; `setHandlers` fills that only where it is empty, so the copy never gets its own.
  And `UndoRedoWoorksheet.UndoRedo` asks the page for the sheet by its number, also when it works on a copy. `addAutoFilter` makes room for a heading row unless it runs in an undo or a repeat, and does not
  take a copy for one: the cells went down once more there, a formula that an Undo brought back pointed one row too far, and the comments of the page moved again.
- **How:** `integrations/onlyoffice/source/38-copy-keeps-to-itself.patch` (`Workbook.js`, one place): it is emptied in the copy, and the copy then tells itself. `UndoRedo.js`: the page is told only about
  steps on the real workbook. `autofilters.js`: a copy (`isSnapshot`) counts as a repeat when a table is made.
- **Its own file, before `40-undo-own-step`:** our Undo with two people makes such copies much more often, also when the Undo is refused in the end. Patch 40 must not be released without it.
- **The change record:** the same bytes.
- **Not part of it, and not repaired:** a formula typed while somebody else deletes the row or column it looks at can differ between the two. The editor's own step for this
  (`_forwardTransformation`) passes over the changes that are not sent yet. `copy_trial.py`, part `typed`, shows it.
  And a comment whose cell moved because a table's row or column was deleted: the pages show it in the right place, the saved file has it at the old one, with the untouched editor too
  (`WriteComment` in `Serialize.js` writes the place from `coords`, which is not brought up to date there). `copy_trial.py` says it as a note. Seen with two people in the file; one person alone
  is not tried. When a whole sheet row is deleted or put in, by one person, the saved place is right (tried on the untouched 10.0.0.1, 10.0.5.68 and 10.1.0.7).
- **Tests:** `copy_trial.py` (`editor-source-trial.yml`, parts `copies` and `copies-undo`): a table row or column deleted while the other person types formulas with the table's name, in both orders; the own
  Undo, made and refused; what both see, formulas typed after it, the range of the name, two comments, the saved file. A table made from cells without a heading row, then
  the other person's Undo of emptied formulas on another sheet that look at those cells. (With formulas on the same sheet the Undo is refused, and nothing is tried on a copy.)
- **Upgrade:** **re-apply**; look again for places that ask `bUndoChanges` or `bRedoChanges` and reach `Asc.editor.wb`. **Upstream:** not reported yet. **To retire:** yes, when their copy tells itself.

### OFFICE-35 A view holds a column twice, or under its old number (31 December 2026; re-apply)

- **What and why:** two faults of ONLYOFFICE's own, found by the random game in one saved file and proven with the real functions of the untouched 10.0.0 outside the editor.
  1. A sheet has one filter outside its tables. Asked for a second time (`autoFilters.addAutoFilter`, for example with the headings selected beyond a table), that filter stayed as it was, but the columns whose buttons
     are hidden under a merged heading were added to it once more, and every view got them twice. With our OFFICE-15 (one entry for each range) the second time also replaced each view's own filter, so a view could lose it.
  2. A column in a view is written with two numbers. When a column was put in or deleted before it, only one of them moved, so the file said, for example, column 2 outside and column 3 inside; a filter then set on
     the new column 2 gave two entries with one number outside.
- **In Excel:** all of them open without a repair note (LTSC 2021, tried 31 December 2026 with made-up files): a column twice in a view or in the sheet's own filter, and two different numbers. Which column Excel then filters by
  is not known. So no file breaks; what counts is that a view could lose its filter.
- **How:** `integrations/onlyoffice/source/20-filters-kept.patch`: a sheet's filter that is there already is not added again (`autofilters.js`); the filter's own number is written (`CT_ColumnFilter.toStream`); each column
  is written once, in a view (`CT_NsvFilter.toStream`) and in the filter of a sheet or a table (`WriteFilterColumns`, `Serialize.js`): the first entry, by which the editor filters. So a file saved before is put right by its next save.
- **The change record:** the second request writes no record any more. The bytes of all other records are the same.
- **Tests:** `filter_trial.py`, part `excel`, the last two cases (the second guards that a table still gets its buttons back, and that a filter by a cell's value still moves to another list); and every workbook a trial saves is looked at (`filter_trial.look_at`).
- **Upgrade:** **re-apply** (part of patch 20). **Upstream:** not reported yet. **To retire:** yes, when a release passes the case by itself.

### OFFICE-36 A heading gets another word while a column comes in before the table: the next column gets it (31 December 2026; re-apply)

- **What and why:** two people in one workbook. One gives a table's heading another word; before that is sent, the other's new column left of the table comes in. The word stood in the right cell, but the
  table's own list of column names, on the other's page and in the saved file, had it one column too far left: headings No, Name, City, and the table's columns No, City, Town. Formulas that name a
  column then look at another one.
- **Cause (ONLYOFFICE's own):** a change that is not sent yet is moved along with what came in (`applyCollaborative`). `UndoRedoData_AutoFilter` moves its `activeCells`, but not `nRow` and `nCol`, the cell of
  the heading or of the total.
- **How:** `integrations/onlyoffice/source/46-heading-stays.patch` (`cell/model/UndoRedo.js`, one place): these two go along as well.
- **Second cause, in the formulas (ONLYOFFICE's own, reported by somebody else as https://github.com/ONLYOFFICE/DocumentServer/issues/4012, answered as repaired for a coming version):** a formula keeps the
  number of the column it names beside the name. A new column inside the table changes the numbers, and the formula's stayed as it was (`cStrucTable.changeTableRef`). The next heading that got another word
  gave such a formula the name of the column that had its old number by then: `Data[Town]` became `Data[Column1]`. One person alone is enough. The same patch looks the number up again by the name
  (`cell/model/FormulaObjects/parserFormula.js`). **This part goes when a release has their own repair of 4012**; the rest of patch 46 stays until 4064 is repaired as well.
- **The change record:** the same fields; only the numbers are other ones, in the case that was wrong. A page with the script of before reads it. What such a page sends itself is as wrong as before.
- **Tests:** `copy_trial.py`, part `renamed`: a heading and a total, a row and a column, each in both orders; both pages, the table in the saved file. Part `renamed-old`: one page with the script of before (`faults.py` takes the untouched image's).
  Four more cases: a column put in exactly at the heading; two tables side by side; both people looking at another sheet; an undo while the word is being saved, which the editor passes over, and a
  second one after it. Run 53002438690: tables side by side and the other sheet are right with ours; the other two showed the second cause above and an undo that depended on the moment, now held by the trial.
  Run 53006798695, 31 December 2026: all twelve cases of `renamed` right with ours, eight wrong on the untouched image. The undo of a changed heading with two people in the file is refused with the notice.
  A column put in inside the made-up table, which has no style, left the cell of its heading empty: OFFICE-39.
  Added after that run: a table with a style; and one person: a new column undone and then another word, a renamed table, a formula on another sheet.
  Run 52988624927, 31 December 2026: on the untouched image the four cases where the word is sent last are wrong, the other four right; with the repair all eight are right, and
  both cases with an older page. With a row, the untouched image kept the old name Town, and the other person could not use the new one in a formula. The total stood right in the cells on both pages;
  only the table's own label in the file was missing (an empty one in the column to the left, when a column came in).
- **Upgrade:** **re-apply**. **Upstream:** https://github.com/ONLYOFFICE/DocumentServer/issues/4064. **To retire:** yes, when a release passes the part `renamed` by itself.

### OFFICE-39 A table's heading that is not a text with its column's name: Excel does not open the file (31 December 2026; re-apply)

- **What and why:** Excel LTSC 2021 opens a file only if every heading cell of a table is a text cell with exactly its column's name (tried on 31 December 2026: an empty cell, another word, and the number
  2024 under a column called 2024 are refused, also a space more at the end; the text 2024 opens, and capitals do not matter). The untouched editor breaks this in three ways, with one person alone (seen, run 53013596346):
  1. A table without any style (files made by other programs can be so) gets a new column, and the cell of its heading stays empty.
  2. A heading that reads like a date or a percentage, "Jan-26", "5%": whenever a row or a column is put into the table, every heading is written anew as if somebody typed it. "Jan-26" becomes the
     number of a day, for the reader too and for a colleague, "5%" becomes 0.05. A year, 12.50 and 007 (shown as 12.5 and 7) stay as they are.
  3. A macro writes into a heading cell, or numbers are pasted over headings: the table's list of columns does not hear of it.

  Beside it, seen by the reader only: a list whose headings are dates or amounts is made a table, and "Jan-26" becomes the bare number of the day. The file opens (seen, run 53016259712: 2024, Jan-26, 12.50 become 2024, 46023, 12.5). Not part of this patch: formulas that read such a heading change with it.
  Excel LTSC 2021 makes the same three headings the texts 2024, Jan-26 and 12.50, and sums that read them stay unchanged (tried on 1 January 2027). Reported 1 January 2027,
  https://github.com/ONLYOFFICE/DocumentServer/issues/4070.
- **Cause (ONLYOFFICE's own):** `_setColorStyleTable` (`cell/model/autofilters.js`) writes the headings with `setValue` and turns the result into a text afterwards, and only when the table has a style.
- **How:** `integrations/onlyoffice/source/47-heading-filled.patch`: headings and the total row's words are written as the text they are, with or without a style, and one that is right already is left alone.
  And a net for everything else, also for files that are so already (`headingsForFile`, called by `cell/model/Serialize.js`): while a file is written, a heading that is not right becomes a text and its column
  gets that name: a text as it is, without what a format of the cell adds; a number, a date or a formula as it shows. An empty heading, or one that says the same as another, gets the column's name, or that
  with a number. Formulas and slicers that name the column go along. Afterwards the page is as it was, also when the writing stops with an error.
- **The change record:** no new kind. A heading is sent as a text cell, as before after a rename. A page with the script of before reads it.
- **Tests:** `copy_trial.py`, parts `headings` (columns put in, a heading emptied or pasted over, the heading row off and on, Undo and Redo; with a style, without one, one without a name) and `headings-text`
  (years, months, amounts, a formula, two equal headings, two lines, a text format, macros, slicers, files that are wrong already, a write that stops halfway, two people). `filter_trial.headings_unlike` looks at every workbook that any trial gets back.
  Run 53013596346, the version before the last changes: with the patch every case was right, except two whose expectation was wrong in the trial and which end the same in the untouched editor: a column
  put in to the left of a table's first one moves the whole table (the editor's own way), and the heading row of a table without a style can't be switched, so nothing was tried there.
  Excel LTSC 2021 itself opened all 37 saved files of ours without a repair; of the untouched editor's 37 it refused 11, the same 11 that `headings_unlike` names.
  Run 53016259712, the patch before its three log lines for failures: `headings` and `renamed` right; `headings-text` right but for one case that was made wrong in the trial (its formula named a column the
  made-up table did not have; the untouched editor ended the same). The space in front of " 2,024.00" stands in the cell and in the column's name of the saved file.
  Excel LTSC 2021 opened all 41 saved files of ours without a repair and refused 14 of the untouched editor's 41, as many as `headings_unlike` names: columns put in (6), "Jan-26" and "5%" with a row put
  in, macros (5: a number, a word, the Accounting format, two headings that change places, two slicers) and numbers pasted over headings.
- **Upgrade:** **re-apply**. **Upstream:** reported 31 December 2026, https://github.com/ONLYOFFICE/DocumentServer/issues/4069. **To retire:** yes, when a release passes both parts by itself.

### OFFICE-34 A copied formula with one fixed end gets its `$` on the wrong end (31 December 2026; re-apply)

- **What and why:** `=SUM(A$5:A7)` copied four rows up must become `=SUM(A3:A$5)`; the editor makes `=SUM(A$3:A5)`. Copied back it is `=SUM(A$3:A9)`: it adds up other cells, and nothing says so. Seen in a browser on the untouched
  10.0.0.1, 10.0.5.68 and 10.1.0.7. `=SUM(A5:A$7)` comes out right. Columns have the same fault by the code.
- **Cause (ONLYOFFICE's own):** when the two ends of an area have passed each other, `Range.setOffsetWithAbs` changes them round, but the `$` with them only when the second end was the fixed one.
- **How:** `integrations/onlyoffice/source/44-sign-stays.patch` (`cell/utils/utils.js`, two lines). Coloured rules and lists without `$` on both ends (OFFICE-28, OFFICE-30) are moved by the same function in some places.
- **The change record:** no new kind; such a copied formula is recorded with its right text. A formula that is already wrong in a file stays so.
- **Tests:** compared with plain counting for 47,040 small areas and moves: 7,000 wrong before, none after. `undo_trial.py sign` (`editor-source-trial.yml`) copies such a formula up and back in the real editor: five rounds right with ours, five wrong on the untouched image (run 53116090078, 1 January 2027).
- **Upgrade:** **re-apply**. **Upstream:** https://github.com/ONLYOFFICE/DocumentServer/issues/4061 (31 December 2026). Excel 2021, tried with the same steps, gives the right text. **To retire:** yes, when a release gives the right text.

### ONLYOFFICE's own faults found on the way, not repaired by us (31 December 2026; look again at every upgrade)

| Fault | How we know |
|---|---|
| A formula in a cell, `=Sheet2!$B$12`, whose source is cut to Sheet1: it gets the new place but keeps the name Sheet2, so it shows another cell | seen, in the untouched 10.0.0 build 169 script without a browser |
| Something is pasted over the first cells of a drop-down list or condition, or it is taken away from them (`CDataValidations.clear`): its text is not written anew for the cell that is the first one now, so a source without `$` is off for the cells that keep it | only read in the code |
| A drop-down list is cut to a place that overlaps its old one (`_moveDataValidation` empties the new place first): cells lose the list | only read in the code |
| Rows are deleted while hidden rows between them stay: drop-down lists below move by the whole range instead of by the rows that went | only read in the code |
| A table that is made in the editor stands in the saved file as `$A$1:$B$5`, also its filter; Excel writes `A1:B5` | seen, the same in the untouched image and in our build (run 52988624927); Excel opened both files on 31 December 2026 without a repair note, table at A1:B5: nothing to report |
| A renamed heading that comes in from a colleague is moved along with one's own unsent rows and columns (`UndoRedoAutoFilters.UndoRedo` writes `nRow` and `nCol` into the record itself, and asks the real workbook also when it works on a copy). If it were tried on a copy first, it would be moved twice | only read in the code; it does not happen today, because one's own unsent changes are passed over there (OFFICE-33). Tried in both orders with a row and a column: the name lands right. Look again when that is repaired |
| A renamed or new heading is tried on a copy of the workbook (`autofilters._getColumnName`): the copy takes its own language's word for "Column", not the one in the record. Only the copy's own headings differ | only read in the code |
| One person types a formula while another deletes a row above the cells it names: the other person's page keeps the old references, and the saved file too when the deletion reached the server first | seen with two people on the untouched image; https://github.com/ONLYOFFICE/DocumentServer/issues/4063 |
| A whole formula arrives as typed text in one go, without time between the keys: the list of function names opens late, is still open behind the finished formula, and Enter adds a name from it, for example `=DATE()` | seen on the untouched image (run 53114989642, 1 January 2027): 0 of 12 right without a pause, 12 of 12 from 20 ms a key. Nobody types that fast; a trial does, and has to leave time between the keys. Not reported |
| A table heading with a line break (Alt+Enter) loses it when the file is opened. After a save the column has another name, while formulas still name the old one: Excel opens the file and shows `#REF!` | seen on 1 January 2027, the same in the untouched image and in our build, and in Excel LTSC 2021. Their converter takes the break out of the column's name since 10.0 (`Tables.cpp`, commit db9b1004f of 21 May 2026); the script can't see it any more. https://github.com/ONLYOFFICE/DocumentServer/issues/4076 |
| Every save of a sheet with a filter writes the hidden name `_xlnm._FilterDatabase` a second time, after a moved filter with the old place | seen on 1 January 2027, the same in both; harmless in Excel LTSC 2021: no repair note, the right filter. Not reported yet |
| An undo brings back rows that were deleted across a filter: in an array formula that read them, only the first cell gets its value again, the others stay blank on the page until something they read changes | seen on 1 January 2027, the same in the untouched editor and with ours; the saved files had the right values; https://github.com/ONLYOFFICE/DocumentServer/issues/4078 |

Reported to ONLYOFFICE: those with a link.

### OFFICE-41 Each lock of a colleague draws the whole selection again (1 January 2027; not repaired)

- **What:** the editor of everybody else redraws the selection and all dashed frames for every single lock that arrives (`onLocksAcquired` in `cell/api.js` calls `updateSelection`, which draws the frames of all others,
  `_drawCollaborativeElements`). With many locks at once each one draws all frames so far; the page doesn't answer until it is through.
- **Seen:** our Undo of 2,499 deleted whole rows asked for 4,998 locks (OFFICE-24). The other person's page was busy for more than two minutes, about 25 milliseconds for each lock, and had not shown the Undo when the trial stopped it. In another run (53031617487) the page was free again after 128 seconds and still had not shown it after 300. That fits a lost connection: the server drops a page that gives no sign of life for 45 seconds. Seen on its own, with the untouched image and with ours (run 53043367629, `pace_trial.py stand/130`): B's page stands still for 130 seconds while A types. About two seconds after it is free again it is disconnected for good, never gets A's words and takes no typing. The server's code refuses to take a page back when others have changed the file meanwhile; the editor's text for it is "The connection to the server has been interrupted. Please reload the page." (seen, run 53046145245). After 30 seconds B gets everything. **What B had put in just before and was not sent yet is lost for the others:** with 60 and with 130 seconds it still stood on B's own page, A never got it, and it was not in the saved file; the same with the untouched image and with ours. In the trial a call put the word in, at the instant the page stood still. Not tried: the same when nobody else changes the file.
  Profile of 125.4 seconds: 124.2 in `onLocksAcquired`, 114.9 of these in `updateSelection`, 109.0 in drawing the frames (run 53038725583, `pace_trial.py`).
- **Not tried:** the same with the untouched image, where deleting many separate columns asks for one lock for each block (`_isLockedCells`), so it should do it too. Read in the code, not seen.
- **What we do:** nothing in ONLYOFFICE's drawing. An Undo of ours asks for fewer locks instead (OFFICE-24). A repair at the cause would draw once after all locks of one message.
- **Upgrade:** **none**. **Upstream:** not reported yet.

### OFFICE-37 Ten files of the editors' start name every part they build on (31 December 2026; drop when a release has it)

- **What and why:** a file, mostly the second one, stayed grey and never opened. The browser fetches the parts of ONLYOFFICE's page one by one, and a part runs as soon as those it names are there.
  Ten files build on a part they do not name: seven that the editors share, one of the PDF editor, and `Main.js` of the text and the presentation editor.
  When theirs come first, they stop with an error ("extend is not a function") and the editor waits for ever.
- **When:** when a script that others build on comes after them, which happens when some come from a cache and others over the network. Tried on the untouched image, without anything of ours, on GitHub on
  31 December 2026, three runs of the spreadsheet, text, presentation and PDF editors: one of the four base parts held back until the others were there, 48 of 48 files did not open; nothing held back, the
  cache filled or partly filled, 7 of 368 (texts and presentations; one of the seven because a script did not load at all). With ours 0 of these 416.
  Where the browser does not trust the site's certificate, the editor's service worker does not run; there 3 of 12 second files did not open. **Not known:** how often people meet it on a site.
- **A script that does not load at all is another fault, its cause is open.** Seen three times: twice with ours (two different scripts, both just after the trial had cleared Chrome's cache) and once on the untouched image. Counted on GitHub on 31 December 2026, one job
  with ours and two untouched (three more could not start): too early 0 of 513 with ours, 8 of 1,028 untouched. Not loaded: 1 of 30 with ours and 0 of 63 untouched when the trial had cleared Chrome's cache just before; 0 of 483 and
  0 of 965 without that. The browser said `net::ERR_ABORTED`: broken off, not why. Too few to say that one side is worse. Most openings without clearing were those that fill the worker's cache; about half of the chosen
  ones were left out, because it had not filled. That clearing causes it is a guess. `start_trial.py loads` now counts three ways in turn (cleared just before, cleared and five seconds waited, not cleared), names way and
  reason for each opening, and says beforehand what decides: a failure without clearing, on whichever side, means that a repair is due; failures only just after clearing are the trial's own doing, if each way had at least
  100 chosen openings on that side; anything else is not decided. The job `count` reads all the counting jobs together. Until then nothing is repaired.
- **Counted again on 1 January 2027,** the spreadsheet and the presentation editor, `start_trial.py broken` (GitHub run 53069843704, three jobs a side; on request only):

  | The worker's cache filled, Chrome's own cache | with ours | untouched |
  |---|---|---|
  | cleared just before: a script broken off | 3 of 876 | 3 of 756 |
  | cleared, five seconds waited: a script broken off | 7 of 876 | 2 of 756 |
  | both ways: a script broken off | 10 of 1,752 | 5 of 1,512 |
  | both ways: a script came too early (the fault above) | 0 | 26 |
  | files that stayed shut in all | 10 | 31 |

  **Small counts.** 10 against 5 can well be chance (p = 0.44; 7 against 2 alone p = 0.19), and seven of the ten fell in one job. They show that it is not clearly more often with ours, **not** that it is
  exactly as often. By the rule above this is "not decided" for the broken-off scripts. What is clear: fewer files stay shut with ours.
  Seen the same on both sides: all scripts concerned are broken off at one instant, by the browser itself (`net::ERR_ABORTED`, cancelled), 0.1 to 0.4 seconds after the editor's page began; the worker was active before, and the
  editor's page was not loaded a second time. **The cause is not known.**
- **Once more on 1 January 2027, in a round with ours** (GitHub run 53095037434): `CellEditor.js`, `DocumentHolder.js` and `Viewport.js` of the spreadsheet editor at one instant, 1 of 149 openings; none of the three is one of our ten files.
  Together with the count above: 16 of 3,328 openings just after the trial emptied Chrome's own cache, 0 of 1,533 without that. So it goes with an empty Chrome cache while the worker's is full; waiting five seconds does not help.
  In the recorded ones nothing left or reloaded the editor's page, no `window.stop` and no new worker came. ONLYOFFICE's loader (RequireJS) does not ask for a script again. **A person can meet it** in that state of the two caches; how often is not known.
  So the round's `start` tells such an opening, demands that the next one works and that the same case then works too, and is red from the third one in a run, at a second one in the same case, and always when nothing was cleared.
- **And once without emptying Chrome's cache just before** (GitHub run 53129476240, 1 January 2027, with ours): 1 of 153 openings. `Toolbar.js`, `DocumentHolder.js` and `Viewport.js` of the text editor, all at 0.9 seconds, `net::ERR_ABORTED`;
  the file stayed grey, and the next opening worked. So "0 of 1,533 without that" above no longer means never. The opening before it had started with an emptied cache; whether that still counted is not known. The cause is still not known. The untouched editor has the
  same fault (the table above), and none of the three is one of our ten files. By the rule set down before the count, a failure without clearing means that a repair is due: the trial stays red for it.
- **What a person sees after a broken-off start, and what to do:** the editor stays empty. It did not open by itself within 40 more seconds in any of the 15. **Open the file again:** in the round before (GitHub run 53055201612) the next
  opening worked each time; in this count it was not written down. Nothing was typed yet, so nothing is lost.
- **Not built:** our page does not try again by itself. That would be a repair of its own, for both faults of this entry; it is not decided.
- **How:** `integrations/onlyoffice/editor/start/` holds our copies of those ten files, for the spreadsheet, text, presentation and PDF editors. Each is the image's own with two additions: the missing names at the end of its list, and one line that
  says it was changed (AGPL v3). `source/start_files.py` has the list, makes them (`make`) and proves that there is nothing else in them (`proves`, also in the tests); `start/files.json` has the checksums.
- **Taken into use** by the same `use.py`, after the spreadsheet script: all ten or none, with the packed copies for browsers. The image's own stay beside them. A stop half-way is put right at the next start. If one of the
  ten is not the file we made ours from, none is changed; the spreadsheet script does not depend on them. `use.py --check` says when the image's own run. `tools/prepare_runtime.py` refuses a
  revision without them, with another checksum, made for another image, or with a file too many.
- **The browser's cache:** the editor's own service worker keeps the scripts one by one, under a name with the mark of the editor's start; the mark is also in their address and is a new one at each start, to the
  minute, so browsers fetch ours after a release. A page that is still open can hold some old files and some new
  ones: tried in Node in these four editors, with a random part of the ten files ours. None failed more often than the image's own, and all ten together never failed, also with each script as the last one. The editor's server still answers under an older address. Only loading the page again gives a person all of ours.
- **Upgrade:** **drop our files when a release has the entries.** With every new image: 1. does it have ONLYOFFICE's web-apps pull request 3228, or the names in another way? Take those files out of `start_files.py`.
  2. `start_files.py make` with the new image's own `web-apps/apps` for the rest (not the public source: the image has names and addresses filled in); it stops when a list is not the one it knows. 3. `start_trial.py` on the plain image and on ours.
- **Tests:** `tests/test_onlyoffice_built_script.py`; `source/swap_trial.sh` in the image; `integrations/onlyoffice/start_trial.py` in Chrome, with the
  spreadsheet, text, presentation and PDF editors, an empty PDF form to fill in, and the phone's view of a text, a spreadsheet and a presentation (one opening each; the phone's view names none of the ten).
  The round of `.github/workflows/editor-source-trial.yml` runs all of it as part `start`, with the built spreadsheet script in the same new container. The trials of ours stop when these files are not in use.
- **Not tried:** the drawing editor with a drawing. It shares seven of the ten files. Its window came up with ours, but it refused our self-made drawing, as the image's own did; in Node it started in every order, with and without ours.
- **Upstream:** their issues 3822 (our two comments of 31 December 2026) and 3815, web-apps pull request 3228 (not merged; it names five of the files; five more are needed for these four editors).
  **Workaround to retire:** yes, the whole entry.

### OFFICE-40 Cells cut to another sheet: what looks at them keeps the old sheet's name (1 January 2027; re-apply)

- **What and why:** B2:B3 of Sheet1 is cut and pasted on Sheet2 at B10. `=SUM(Sheet1!B2:B3)` on Sheet2 becomes `=SUM(Sheet1!B10:B11)` and shows 0: the new place, but on the old sheet. One person is enough, and nothing says so.
  Seen in the untouched image 10.0.0.169, on the page of both people, in the saved file and when that is opened again, and in the editor's own model without a page (`model_trial/cutsheet.js`): formulas with a sheet's name in them on every sheet, a name for one cell (a name for an area is right), a chart, and formulas that are cut
  along with the cells they look at (`=H2*2` becomes `=Sheet1!H10*2`; that part is ONLYOFFICE/DocumentServer 3840). A formula without a sheet's name on the first sheet is right.
  A formula for one cell (`=Sheet1!B10`) even goes on showing the old number, although that cell is empty. When one person takes such a cut back, drop-down lists keep a wrong source.
- **What is right:** Excel LTSC 2021 with the same workbook, four cuts (1 January 2027): whatever is cut whole follows with the sheet's name, in formulas, names, the sources of drop-down lists, charts and coloured rules, and formulas that are cut along with their cells. A sheet's name that was written stays written, with the new sheet. Not asked of Excel: the undo.
- **Cause (ONLYOFFICE's own):** `parserFormula.shiftCells` moves the area, and changes the sheet only for an area in a defined name. `convertTo3DRefs` compares places that have moved already with the old place of the block, and so gives them the old sheet.
  `WorksheetView.moveRangeHandle` tells the charts the new place on the sheet the cells came from.
- **How:** `integrations/onlyoffice/source/49-cut-names-the-sheet.patch`: the sheet goes along at the place where the area does, for every kind of formula; a reference that is cut along belongs to the new sheet from there on; charts hear which sheet it is.
- **The change record keeps its bytes:** each person's page moves the formulas by itself. So server and pages must run the same script, as for OFFICE-15.
- **Undo (OFFICE-24):** a cut is taken back for both people as before; one that reaches beyond one end of an area is still refused.
- **Left as it is, a difference from Excel:** an area of which only an end is cut shrinks in Excel (B2:B5 without B2:B3 is B4:B5); the editor leaves it. The number is the same right after the cut; it differs when somebody later types into the emptied cells.
- **Coloured rules:** what the page colours by follows with this patch. The rule's text, which its window and the saved file show, is OFFICE-28 and not among the patches yet.
- **Tests:** `cut_trial.py cut-to-sheet` in the editor (`editor-source-trial.yml`): four cuts and a block with its own formulas, one and two people, both pages, undone, the saved file, and that file opened again; and a colleague who types into the pasted cell at that moment.
  1 January 2027: ours right in all 50, the untouched image wrong in 35. When the colleague is typing there already, the cut is refused; when the cut came first, the colleague's typing was not taken. Both pages and the file agree each time. `cutsheet.js` in the build, without a browser.
- **Upgrade:** **re-apply**; first run `cut-to-sheet` on the untouched new version. ONLYOFFICE said on 17 December 2026 in 3840 that its own part is repaired for a coming version; it was not in the public source at v10.0.0.176. **To retire:** when `cut-to-sheet` is right untouched. **Upstream:** reported on 1 January 2027, [DocumentServer issue 4071](https://github.com/ONLYOFFICE/DocumentServer/issues/4071).

### OFFICE-42 A part of an array formula goes, the rest stays (1 January 2027; re-apply)

- **What and why:** F5:F8 holds the array formula `=A14:A17*2`, and a filter hides row 6. Rows 5 to 8 are chosen and deleted. Only the visible rows go; F6 stays, and still says that the array is F5:F8.
  The person who deleted sees 30, a colleague 34. The saved file holds the array with its old area, so when it is opened again it writes over three cells that stand below it now. Nothing says so.
  Seen on the untouched image 10.0.0.169 (run 53064076336, 1 January 2027): deleted, cleared, merged or filled under a filter, and a row of a table put in or deleted above a wider array; with one and with two people, on both
  pages, in the saved file and when it is opened again. The same run with the repair: all 72 answers right. Random rounds met it too, with two people on the untouched image
  (run 53064074811): K7 to K9 showed 0, 0 and 116 to one and 24, 26 and 182 to the other, and an undo changed nothing. The other places below were seen without a page, in ONLYOFFICE's own source (`model_trial/array-rows.js`).
- **What is right:** Excel LTSC 2021 refuses it: "You can't change part of an array" (1 January 2027, `array_trial.py files`, all eight steps). The editor has the same message and uses it when a part is chosen.
- **Cause (ONLYOFFICE's own):** the window asks about the chosen rows, and the step then leaves out the rows that a filter hides.
- **Every place looked at:**

  | Place | The editor as it is | With the repair |
  |---|---|---|
  | Rows deleted, a filter hides a part of the array | cut | refused |
  | Rows deleted, whole rows chosen, all rows of a table and an array beside it: the table keeps its first row | cut, without any hidden row | refused |
  | Cleared (Delete, clear all, cut), merged or filled over, a filter hides a part of the array | cut | refused |
  | Cleared, two areas chosen with Ctrl, a part of an array in the first | cut, without any hidden row | refused |
  | A row or column of a table deleted or put in, an array below or beside the table that is wider or taller than it | cut, without any hidden row | refused |
  | Shift cells up or down, rows put in | right: hidden rows go along, and a part is refused | as before |
  | All rows of the array hidden, or the filter goes with its heading row | right | as before |

- **How:** `integrations/onlyoffice/source/51-arrays-stay-whole.patch`: `Worksheet.isArrayFormulaPartlyHidden` looks once over what is chosen; an array of which some rows show and some don't is refused with the editor's message. Rows and columns of a table ask `checkShiftArrayFormulas`, as all others do.
  Once over, and not once for each visible block: 50,000 rows in 10,000 blocks take about 50 ms.
- **Left as it is:** macros don't come through the window and are not asked (by the code, not tried); a file that was damaged before is not repaired; the "Series" window does not ask about arrays at all (by the code, not tried); dynamic arrays follow the editor's own rules when they are cleared or filled.
- **Tests:** `array_trial.py arrays` in the editor (`editor-source-trial.yml`): eight steps, one and two people, both pages, the message, the saved file, and that file opened again. `array-rows.js` in the build: 41 cases, 23 of them right without the patch.
- **Upgrade:** **re-apply**; first run `arrays` on the untouched new version. **To retire:** when `arrays` is right untouched. **Upstream:** reported by us on 1 January 2027, [DocumentServer #4072](https://github.com/ONLYOFFICE/DocumentServer/issues/4072); no earlier report found.

### OFFICE-44 Opening a file while a colleague works in it shuts nobody out (1 January 2027; re-apply)

- **What and why:** A types in a cell and leaves it while B's file is still opening. B then can't type in that cell, although nobody is there any more: the text is not taken, and the editor reports no error. The same with
  a coloured rule, a protected range and the list of views (a new view is refused, with a message). Nobody has to do anything unusual; it is a question of seconds.
  With nothing held back, B was refused 3 of 12 times on the untouched image 10.0.0.169, and 0 of 12 with ours (run 53077416361, one run each, so a sign and not a rate).
- **How long:** until somebody's next change is saved. Half a minute of doing nothing did not free B. A colleague's change elsewhere did. B's own change elsewhere did too, except once: the list of views, after A's page had closed unsaved.
- **Cause (ONLYOFFICE's own):** what the server says about locks while a page loads waits until the file is there (`_applyPreOpenLocks`). A release is then marked "changes still to come", because for a page that is open they
  do come next. Here they were applied with the file already, so nothing comes that would take the mark away. The marks on coloured rules, protected ranges and the list of views went only when the page saved
  something itself. So the list of views also stays shut when both were there and A's page closes with a new view not yet saved; coloured rules and protected ranges then keep their mark, though B can change them.
- **How:** `integrations/onlyoffice/source/52-joining-frees-locks.patch`, `cell/api.js` only: a release from the time of loading frees at once when no change is waiting, and waits for the change when one is; after any
  release those three marks are drawn anew, and what somebody else still holds stays marked.
- **The change record keeps its bytes.** The server's part is unchanged. Each page does this for itself, so an older page beside a newer one only keeps the old fault.
- **Together with the coloured rules (OFFICE-28):** two cases of `joining`: a row is put in, or two go, while somebody opens the file, and a third person is at another rule. The rule names the right cell, can be changed at once, the other one stays marked and shut, and the saved file says the same.
- **Tests:** `join_trial.py joining` in the editor (`editor-source-trial.yml`), 32 cases, two of them the ones above; of the other 30: for each of the four, A is done while B loads, or after; both were there; A goes without saving, before or while B loads; a third
  person is still at it. A's change must be in B's page before B does anything. 26 of them are judged, four (what else frees B) only tell. Run 53077416361: ours right in all 26, the untouched image wrong in 8. `join_trial.py count` counts.
- **Seen on the way, the same with and without ours:** A's line breaks with a step not yet saved, the server frees the cell after a while, and B types there. When A's line is back, A is told to load the page again; A's text
  was never saved and is lost then. When B left the cell alone, A's step is saved.
- **Not proven, from reading the source in review:** 1. When a release comes before its change is in the page, the lock waits for the change. No order of messages was found that leads there, and no trial exercises it. 2. A release
  that reaches B before B is signed in to the file is dropped by the page; if the server read its list of locks just before, B would stay shut out as before. 3. Two others each add a **new** rule or protected range on one
  sheet: the first one's release takes the mark away while the other is still at it. Only the mark is wrong; the server still holds the lock. ONLYOFFICE does the same at every save.
- **Packed** for the sites with the second version (OFFICE-25); `joining` right with it in run 53107812194.
- **Upgrade:** **re-apply**; first run `joining` on the untouched new version. **To retire:** when it is right there. **Upstream:** reported on 1 January 2027, https://github.com/ONLYOFFICE/DocumentServer/issues/4073.

## Stalwart mail

Made against: 1.1.1; re-checked on 1.2.2 and moved to 1.2.3 (P163); moved to 1.2.4 and re-checked on the test site (P254, 14 December 2026); moved to 1.3.1 and re-checked on the test
site (P292, 17 December 2026); moved to 1.3.2 and re-checked on the test site (P361, 21 December 2026).

### MAIL-1 Set-up through Stalwart's admin JMAP API

- **What:** `integrations/mail/stalwart_bootstrap.py` ("native Stalwart v1.1 JMAP") calls
  `x:Directory`, `x:Bootstrap`, `x:Domain`, `x:Account`, `x:Authentication`,
  `x:SystemSettings`, `x:NetworkListener`. Workarounds: bootstrap mode is detected
  by the error text `'bootstrap mode'`; a container restart activates bootstrap;
  another restart because the running server caches session advertisements.
- **Upgrade:** **re-check** on an isolated server or the test server. Loud. Re-checked on 1.2.2 (P163), which
  needed a one-time role permission step (`STALWART_UPDATE_ROLE_PERMISSIONS=true` for one start) and adds the
  Exchange protocols, kept off by `exchange_off` (`x:Exchange`).
  1.3.0 removed the directory setting `trustedProvider`; the set-up no longer sends it (P292). A directory without a
  tenant reaches its issuer as before. Re-checked on 1.3.1 (P292): the set-up ran with no change to make, 13 accounts.
  Re-checked on 1.3.2 (P361): the set-up ran with nothing to change (no listener closed, no credential removed, no
  restart needed); domains, directory fields, filter, listeners, webhook and accounts identical before and after.
- **Tests:** none (runs during test refresh, `tools/restore_test_data.py`).

### MAIL-2 Sender-only service accounts

- **What:** `integrations/mail/smtp_senders.py`: `x:Account` with a custom role allowing
  only sign-in and sending, and `x:AppPassword` with allowed addresses
  (`docs/mail-smtp.md`).
- **Upgrade:** **re-check.** **Silent** if the permission model changes and the accounts
  get wider rights.
  - 1.3.2 checks an app password made for another account against that account's permissions (GHSA-6p4q-wf5r-75hf).
    Ours ask for exactly what the account holds (`authenticate`, `emailSend`), so nothing changes. Checked on the test
    server (P361) with a throwaway account of this shape: the app password is made and signs in (200); one asking for
    more than the account holds still cannot list accounts (forbidden), on 1.3.1 and 1.3.2 alike. The account was
    removed afterwards. Sending on 465 stays a production check (the test server has no sender accounts).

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
  - 1.3.0 reserves `/book`, `/poll`, `/rsvp` and `/video` for public booking, poll and RSVP pages. They are not routed
    to Stalwart (they reach the webmail, 404), so those features stay unreachable from outside. Checked on 1.3.1
    (P292): `/.well-known/jmap` 307, a password on the public host 403, `/admin` 403.
  - 1.3.2 (P361): the same answers. Stalwart's own OAuth metadata (`/.well-known/oauth-authorization-server`) is
    public through the `/.well-known/` route, but the endpoints it names for client registration and the device grant
    (`/auth/register`, `/auth/device`, GHSA-qx64-f4gw-9jmj) are not routed (404 on the public host); they answer only
    on the private entry point. We sign people in through our sign-in service, not Stalwart's OAuth server.
- **Tests:** `tests/test_rebuild_templates.py`.

### MAIL-4 Stalwart behaviour to check after restarts

- **What:** after a reboot, settings held in memory went stale (JMAP 500) until
  `ReloadSettings` (P57 item 7, not built); the image's log folder did not exist, so
  Stalwart wrote no logs (fixed by P69, MAIL-7: the tracer writes to the data volume). `dnsZoneFile` regenerates itself;
  ignore it in settings comparisons.
- **Upgrade:** **re-check** sign-in and logs after every restart or upgrade.

### MAIL-4b The webmail's failed sign-in leads back to the Desk (P189)

- **What and why:** when sign-in fails (a person with no mailbox, say) the callback page offers **Back to the Desk** and,
  if the Desk started the sign-in, returns to it after 8 seconds. Before, the whole window stayed on the webmail's
  error page, with no way back on a thin client.
- **How:** overlay `integrations/mail/overlay/app/(main)/[locale]/auth/callback/page.tsx` (the hook sits above the early
  returns). English text only.
- **Upgrade:** **re-apply**; **re-check**: sign in to Mail as a person without a mailbox from the Desk: the error page
  shows the button and returns to the Desk.

### MAIL-4a The mail server waits for the sign-in service (P57)

- **What and why:** Stalwart sets up its sign-in directory from the provider's metadata once, at start, and does not try
  again: started beside the sign-in service after a host restart (test, 5 December 2026) it got HTTP 503 and refused
  every mail sign-in until restarted.
- **How:** the `stalwart` service's entrypoint in `deployment/stacks/mail.compose.json` waits for
  `.well-known/openid-configuration` up to `MAIL_SIGNIN_WAIT_SECONDS` (300). After that it starts anyway, so mail keeps
  flowing, and ends the server once the metadata answers; the restart policy starts it again.
- **Upgrade:** **re-check** the image's entrypoint and command (`/usr/local/bin/stalwart --config
  /etc/stalwart/config.json`) and that `curl` is in the image. Same in 1.3.1 (Debian 13, `/usr/bin/curl`; P292) and 1.3.2
  (Debian 13, `/usr/bin/curl`, same entrypoint and command; P361).

### MAIL-5 Mail store backed up as an opaque database

- **What:** stopped and copied for backup and export; not scrambled on test.
- **Upgrade:** **re-check** the restore drill. P292: the cold copy from before the upgrade started in a throwaway 1.2.4
  with the 1.2.4 roles, so the way back works. P361: the cold copy taken before 1.3.2 started in a throwaway 1.3.1
  (307) with roles identical to the "before" roles; removed afterwards.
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
  - **1.3.1 (P292, 17 December 2026):** no permission renamed or removed, no new protocol. The role step added the
    booking, poll and video permissions (`calendarBookingPublish`, `calendarPollInvite`, `calendarPollPublicLink`,
    `sysBooking*`, `sysBookingPage*`, `sysBookingProfile*`, `sysBookingSlot*`, `sysPoll*`, `sysPollResponse*`,
    `sysVideoProviderGet`/`Query`) to User and Group, and the administrator ones to the two administrator roles. None
    destroys mail. The User role keeps its 55 denials. Left on: their pages are not routed (MAIL-3). EWS, MAPI and
    Autodiscover answer 404 or 400 inside the server, as before.
  - **1.3.2 (P361, 21 December 2026):** the role step changed no permission in any role (User 297 enabled and 55
    denied, Group 274 and 5, both administrator roles unchanged). EWS, MAPI and Autodiscover answer as on 1.3.1 inside
    the server and 404 on the public host. 1.3.2's new ActiveSync device API sits behind the ActiveSync path, which is
    not routed.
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
  step never re-adds a permission listed in `disabledPermissions`. P292 (1.3.1): `retention.py status` no problems
  (13 accounts); a message over SMTP got its journal copy in the archive account; no new destroying permission.
  P361 (1.3.2): `retention.py status` no problems (13 accounts); messages in over SMTP and one sent by a person from
  the webmail sign-in (JMAP `EmailSubmission`) each got their journal copy in the archive account; no permission
  changed.
- **Tests:** `tests/test_mail_retention.py` (fake server).

### MAIL-9 Incoming mail handed to the virus scanner's mail filter at DATA (P273; made against Stalwart 1.2.4)

- **What:** `virus_scan_filter` in `integrations/mail/stalwart_bootstrap.py` keeps one `x:MtaMilter` on port 7357:
  `host` = the scanner's fixed address on the scanner network (profile `virus_scan.host`, default `172.30.252.10`,
  the same as `CI_SCANNER_CLAMAV_ADDRESS`), `stages` `{"data": true}`, `protocolVersion` `v6`, `tempFailOnError` true
  (profile `virus_scan.when_down`: `tempfail`, or `accept`), timeouts 10 s / 30 s / 120 s (milliseconds in the API),
  `enable` `{"match": {}, "else": "true"}`. Any other filter on that port is removed; `{"enabled": false}` removes
  ours. A change restarts the mail server (filters are read when it loads its settings).
- **What we rely on** (Stalwart 1.2.4, `crates/common/src/config/smtp/session.rs`, and the object's defaults seen on
  the test server, 16 December 2026): a filter's host name is resolved **once, at load**, and a filter whose name does
  not resolve is **left out** (mail then flows unscanned), hence the fixed address; with `tempFailOnError` a filter
  that cannot be reached defers the message (4xx). The filter (clamav-milter) refuses an infected message with 5xx
  and its `RejectMsg`. Filters run only on SMTP sessions: the test server has no SMTP listener (MAIL-6), so the test
  round adds one for the test and the set-up removes it again.
- **Upgrade:** **re-check** (1.3.0 renames settings; the object's field names and the resolve-at-load behaviour).
  Re-checked on 1.3.1 (P292, 17 December 2026): `MtaMilter` has the same fields and the loading code
  (`session.rs`) is unchanged; no "Unable to resolve milter hostname" line; over a temporary SMTP listener a clean
  message got 250, the EICAR test 550 5.7.1, and both 451 4.3.5 while the scanner was stopped.
  Re-checked on 1.3.2 (P361, 21 December 2026) the same way, with the same results (250; 550 5.7.1; 451 4.3.5 with the
  scanner stopped; 250 and 550 with it back); no "Unable to resolve milter hostname" line. 1.3.2 now treats a message
  that a filter discards, sent over JMAP, like one over SMTP (accepted); ours refuses (5xx) or defers (4xx), so this
  does not apply.
  **Silent** if the filter is dropped: check the mail server's start-up log for "Unable to resolve milter hostname".
- **Tests:** `tests/test_virus_scanning.py`.

## Bulwark webmail

Made against: commit `c843a4a` (1.22.1, re-applied 2 December 2026, P163), `integrations/mail/upstream.json`.

### MAIL-10 Mails with file links copied to the ERP's mailbox (P397; made against Stalwart 1.3.2, from its source)

- **What and why:** a mail from outside with a link to a file-sharing service leads to a request to its sender. The
  ERP must learn of the mail and of what the server itself found out about it.
  `integrations/mail/file_mail.py` adds the system Sieve script `p397-file-mail`; the journal of MAIL-7 includes it as
  its last line (`include :global :optional`). It makes a `redirect :copy` to one mailbox and a slip with `notify`
  (mailto). The redirect asks for no delivery report (`redirect-dsn`, `:notify "NEVER"`; `notify` never does), because the
  report would go to the outside sender; the mailbox has the quota `maxDiskQuota`, and a delivery above it is tried again.
- **Relies on:** the DATA stage setting `env.authenticated_as`, `env.dmarc.result`, `env.dkim.domains`,
  `env.spam.is_spam` and the whole envelope (`${envelope.to}` with every recipient) for the script; redirected and
  notified mails not passing the DATA stage again; `notify` sending nothing for a mail marked `Auto-Submitted` (the
  copy is then dropped by the ERP); `body :content "text" :contains` with a list of hosts; the permission names of
  the mailbox and `allowedIps` of its app password; the JMAP session, `Email/query`, `Email/get`, blob download and
  `Email/set` destroy.
- **Upgrade:** **re-check** on the test site with `file_mail.py status` and one mail each: known sender, blind copy,
  forged address, spam, a mail we send. **Silent**: a renamed variable is empty, and an empty result counts as "not
  checked", so senders are then asked by click only.
- **Not proved yet:** nothing of this has run on a server (26 December 2026).
- **Tests:** `tests/test_file_mail.py`, `tests/test_file_requests.py` (fake server).

### MAIL-13 Our own filter for files in mails, and links in the place of files (P17; tried against Stalwart 1.3.2)

- **What and why:** files of arriving mails become links, links are put into mails that leave, and attached files can be
  refused ([guide](guides/files-in-mail.md)). `integrations/mail/mail_files.py` makes a second `x:MtaMilter` (after the
  virus scanner's), an `x:WebHook` with the reports of queued mails and unreachable filters, and the longer form of the
  journal script of MAIL-7.
- **Relies on:** filters being asked in the order they were made; `tempFailOnError`; headers added by a filter being
  visible to the script; `foreverypart` with `replace :mime`, `editheader` and `mime_part_len()`, which counts the
  decoded length; the archive's `redirect :copy` taking the mail as it was before `replace`; the event names
  `queue.authenticated-message-queued` and `milter.*`; unaccepted reports being repeated; the mail server showing a filter no
  mail when the filter's first answer says so (milter protocol flags, `crates/smtp/src/inbound/milter/client.rs`); an account's id
  being given once only and staying through a new name, `createdAt` being set by the server, and `x:Account/get`, `x:MailingList/get`
  and `x:Domain/get` answering `aliases`, `Email/query` finding a mail by its header Message-ID (`archive_check.py` looks among the mails of that time too), `memberGroupIds`, `recipients` and `catchAllAddress` (who may open a received file).
- **Upgrade:** **re-check** on the test site: `mail_files.py status`, one mail from outside with two files, compared
  with its archive copy byte for byte, one mail with links that leaves, and one mail while the filter is stopped.
- **Tests:** `tests/test_mail_files_filter.py`, `tests/test_mail_files_setup.py`, `tests/test_mail_files_boxes.py` (fake server).

### MAIL-11 A second mailbox given and taken by our program (P198; made against Stalwart 1.3.2, from its source)

- **What and why:** the HR Head decides who opens another mailbox (owner, 27 December 2026); it stands beside the person's own.
  `integrations/mail/mailbox_access.py` asks the ERP every minute and writes it with the administrator login of the mail server.
- **Relies on:** `x:Account/get` and `x:Account/set` with `memberGroupIds` (a member reaches the group's mailbox and may send as it);
  `Mailbox/get` and `Mailbox/set` with `shareWith` in another account, which that login may because it holds `Impersonate`; a shared folder's account and a
  group both listed in the reader's JMAP session; the form of an ordinary account (`roles` User or, for a group, Default; `permissions` Inherit; `credentials`
  only of type AppPassword), by which the archive and the programs' accounts are refused; a session losing the right when it is taken away; both webmail and phone app showing every account of it.
- **Upgrade:** **re-check** on the test site: open and close one group and one personal mailbox, see that `adopt` lists the archive, its reader and every
  program under `refused` and no person there, and look with a session that was open before.
  `stalwart_bootstrap.py` writes a member list anew: the program puts its own back within a minute.
- **Not proved yet:** nothing of this has run on a server (27 December 2026).
- **Tests:** `tests/test_mailbox_access.py` (stand-in).

### MAIL-12 The mailbox of somebody who has left takes no mail and sends none (P198; made against Stalwart 1.3.2, from its source)

- **What and why:** `integrations/mail/mailbox_left.py`, run by the program of MAIL-11 (owner, 27 December 2026). One system Sieve script, `p198-left`, at the RCPT stage
  (`x:MtaStageRcpt`, `script`) refuses the addresses; the account's `permissions` become `Merge` with `authenticate`, `authenticateWithAlias`, `emailSend` and `jmapEmailSubmissionCreate` denied, and `emailReceive`
  while the script refuses the address; its `description` gets " (left)". The account's running script is switched off (`SieveScript/set`), its addresses go from `x:MailingList`, waiting mail is cancelled
  (`EmailSubmission/set`, and `x:QueuedMessage` for what its rules sent).
- **Relies on:** a script's `reject` text that begins with three digits and a space being the SMTP answer; `envelope "to"` being the one recipient at that stage; the variables
  `env.authenticated_as` and `env.spf.result`; the same stage running for a mail sent over JMAP; a denied permission winning over the role's, and app passwords
  and API keys holding no more than their account; `x:Action/set` with `ReloadSettings` taking over a changed script; `Principal/get` answering `description` to whoever the folders are shared with;
  delivery to an account without `emailReceive` failing for good before its rules run, and the notice going to the return path, which for a rule is the colleague; one running script per account, which
  holds the forwarding, filters and automatic replies of the webmail too; `onSuccessDeactivateScript` and `onSuccessActivateScript`; a query of the queue by `returnPath` finding parts of an address.
- **Upgrade:** **re-check** on the test site, with one account and an alias of it:
  1. mail from outside to the address, the alias and `address+x`: refused with the sentence, the successor's address only with an SPF pass (**silent** otherwise);
  2. mail from a colleague in the webmail and the phone app: the same sentence on the screen, and the other recipients still get it;
  3. a bounce (empty sender) is refused and starts nothing; other addresses, the archive and the file mails work as before;
  4. a second change of the script counts without a restart;
  5. an open session, an app password made before, and SMTP with it all stop; reading and sending;
  6. the reader sees the mailbox as "... (left)", read only, and is offered no sender of that name;
  7. a colleague's rule and a list of the server that name the address: nothing arrives, the colleague gets one notice, an outside sender none;
  8. a forwarding rule and an automatic reply of the account: nothing leaves; a mail timed for later is shown as cancelled and does not go;
  9. taken back: mail, sign-in, the old name, the list, the rule that ran (and only that one); retention's `status` stays clean throughout.
- **Not proved yet:** nothing of this has run on a server (27 December 2026).
- **Tests:** `tests/test_mailbox_left.py` (stand-in; the script's text is compared, not run).

### MAIL-8 Webhook to the ERP for mail alerts, and the ERP's account-listing login (P149; made against Stalwart 1.1.1)

- **What:** `alerts_setup` in `integrations/mail/stalwart_bootstrap.py`, when the profile has `alerts`:
  - **the login** `mail-alert-reader`: `x:Account` with a custom role and `permissions` `Replace` with only
    `authenticate`, `sysAccountGet` and, since 29 December 2026 (P17), `sysMailingListGet` and `sysDomainGet`, all only for
    reading, and one `x:AppPassword` with the same rights; its login and secret are written
    to `reader_file` (0600). Kept on reruns while all three questions are answered; replaced when its app password is gone. Spared by the test clean-up of
    other accounts' credentials;
  - **one `x:WebHook`**, found by its header `X-Cloud-Webhook: mail-alerts` (the object has no name field); any
    other webhook with that mark or pointing at the ERP method is destroyed. Fields: events `message-ingest.ham` and
    `jmap.method-call`, `eventsPolicy` `include` (Stalwart's default is `exclude`, which would send every other
    event), level `trace`, `throttle` 1000, `timeout` 10000, a `Value` signature key, and the headers
    `X-Frappe-Site-Name` and `X-Cloud-Key-Id` (the key's 12-character SHA-256 fingerprint, so a new key counts as a
    change).
  - The set-up restarts the mail server when either changed.
- **What the ERP relies on** (`erpnext_drive_integrations/notifications/mail_rules.py`, pinned by
  `tests/test_mail_alerts.py`), **captured on the test server on 1 December 2026** (types only):
  - headers: `X-Signature` (base64 of HMAC-SHA256 over the raw body) with `Content-Type`, `Accept`,
    `Accept-Encoding`, `Content-Length` and the headers we set;
  - body `{"events": [{"id": "<digits>", "createdAt": "YYYY-MM-DDTHH:MM:SSZ", "type": "...", "data": {...}}]}`;
  - `jmap.method-call` data: `command` (str), `accountId` (int), `spanId`, `elapsed`, `listenerId`, `localPort`,
    `remoteIp`, `remotePort`. **`accountId` is the caller's account, not the account the call acted on** (an
    administrator's `Mailbox/get` on a user's account named the administrator);
  - the numeric `accountId` turned into Stalwart's base32 numeral (`abcdefghijklmnopqrstuvwxyz792013`) equals the
    account's ID in `x:Account/get` (checked with a user login; `d333333` is the system account);
  - the reader login with only `authenticate` and `sysAccountGet` may call `/jmap` `x:Account/get` (by full or short
    name) and gets `id`, `@type`, `name`, `emailAddress`, `memberGroupIds`; `x:Domain/get`, `x:WebHook/get` and
    `Mailbox/get` are refused. (Before the two rights above were added; `x:Domain/get` is allowed now.)
  - **A webhook made through the API delivered nothing until the server restarted** (20 seconds without; at once
    after a restart). The network from the mail container to the host was fine. **A destroyed webhook also keeps
    delivering until the next restart** (seen: a probe's deleted webhook still posted with its old key), so removing a
    copy restarts the server too.
  - **`message-ingest.ham`, captured with a temporary listener and two made-up accounts** (acts-21 agreed; removed
    afterwards, state checked the same): **mail from a colleague sent in the webmail way (JMAP `EmailSubmission`)
    produces `message-ingest.ham` for the recipient's account**, and a second one for the mail archive's journal
    account (P69), which nobody reaches, so it alerts nobody. The sender's copy in Sent is
    `message-ingest.jmap-append` (not read). Its data: `accountId`, `blobId`, `changeId`, `documentId`, `elapsed`,
    `from`, `mailboxId` (list of int), `messageId`, `queueId`, `queueName`, `size`, `spanId`, `to` (list), `total`;
    only `accountId` is read. Mail from outside could not be sent on test (the temporary listener refused the made-up
    outside sender), so outside mail is from Stalwart's source: the same event from the same queue.
  - **The list-only login can read every account's stored credentials** (`x:Account/get` with `credentials` gives
    each app password's record, its secret as stored, not the plain password). So the login is limited to the
    ERP's source addresses (`reader_networks`, required on production), the ERP asks only for five properties, its
    file is 0600, and the SOP rotates it. People hold no credentials at all (P18), so what it could see is the
    service accounts' app-password records.
- **Upgrade:** **re-check** with the capture above. **Silent** if event names, the payload keys, the signature
  header, the caller-not-target meaning of `accountId`, the ID alphabet or the permission names change: alerts
  would stop without an error.
  Re-checked on 1.3.2 (P361): the webhook is unchanged (same events and policy) and the reader login's credential was
  kept (same id) and still lists accounts, so the ERP's copy stays valid. 1.3.2 checks app passwords made for another
  account against that account (GHSA-6p4q-wf5r-75hf): the reader's asks for the same two permissions its account holds.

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
- **No sign-in from a hidden page (P180, 5 December 2026; made against 1.22.1):** inside the Desk, neither automatic
  path starts, or notes its attempt, while the frame is 0 wide (the Desk loads Mail hidden for the unread number);
  a page that loaded hidden does not start one later either: the Desk reloads a signed-out Mail frame when it is
  opened, and that page signs in. Before, a Desk reload between the hidden page's request and the person
  opening Mail lost the request while upstream's 30 s guard refused another, and Mail stayed on its sign-in page
  (same with 1.21.2 and 1.22.1). Relies on a hidden frame reporting `innerWidth` 0 and on the Desk reloading it when shown (`wake` in
  `place_holder.html`).
  **Upgrade: re-apply**; **re-check**: open the Desk, wait 5 s, reload, wait 20 s, open Mail: signed in by itself.
- **The sign-in stays in Mail's frame (P198, 29 December 2026; made against 1.22.1, authentik 2026.8.7):** the page's own attempt goes to the sign-in service in its frame, with
  `prompt=none`; before, the Desk took the whole window there and lost what was open in it. The callback page leads `login_required` (and its three
  relatives) back to the sign-in page and tells the Desk. In a frame the button goes to the Desk, which takes the whole window. Files: `lib/cloud-frame-sign-in.ts`,
  the login page, `auth/callback`. Relies on authentik answering `prompt=none` with a redirect, never a page. **Upgrade (also authentik's): re-check** that
  the first opening of Mail leaves the Desk's page as it is. Test: `tests/test_desk_sign_in_ended.py`.
- **The message being written is saved when the Desk leaves by itself (P198, 29 December 2026; made against 1.22.1):** the composer hears `cloud:keep`
  (`keepDrafts` in `lib/cloud-session.ts`) and saves its draft with upstream's own `saveDraft`. **Upgrade: re-apply** with the file; **re-check**: write,
  end the sign-in, sign in again: the text is in Drafts.
- **How:** `integrations/mail/overlay/`, applied by `tools/prepare_mail.py`, which also
  packs the matching source for the AGPL (readable for the web server whatever the umask of the build).
- **Upgrade:** **re-apply** by a three-way merge of each file against the new commit:
  `tools/refresh_webmail_overlay_base.py --checkout <clone>` lists the files upstream
  changed, then `--write` records the new base. **Loud** since P91:
  `overlay_base` in `integrations/mail/upstream.json` holds the upstream checksum of
  every file we replace, `tools/prepare_mail.py` stops when the clone differs, and
  the tests fail when the commit changes without it. Checked against a clone of the
  pinned commit on 26 November 2026.
- **Files go out as links (P182, owner, 4 and 29 December 2026; made against 1.22.1):** `lib/cloud-mail-client.ts` wraps methods of upstream's
  `JMAPClient` (its list `METHODS`), imported by the auth store; the composer stores files through it and shows files behind forwarded links; the
  layout holds `components/cloud-mail-files.tsx`, which finishes a mail that was on its way when the webmail closed. Relies on the places of the arguments
  of `createDraft` (files 9th) and `sendEmail` (HTML 10th, files 11th), on `sendEmail` handing over with `submissionRequest`, and on what it reads from
  the answer. **Upgrade: re-apply; re-check** with `.github/workflows/webmail.yml` (types of the whole webmail with our files, and our wrapper around
  the real client): **loud** there; a missing method also stops the webmail itself.
- **Tests:** `tests/test_webmail_mail_files.py`, `tests/test_webmail_overlay_base.py`; constants in
  `tests/test_logout_and_signin.py`, `tests/test_rebuild_templates.py`.
- **Whose mail stands here (P198):** `accountForDesk` in `lib/cloud-session.ts` tells the Desk the login the mail server confirmed, from the real
  client's `getSessionUsername`. Upstream's interface `IJMAPClient` does not name it, so `source-patches.json` adds it to
  `lib/jmap/client-interface.ts` as one that may be missing (the demo client has none). **Upgrade: re-apply**; **re-check** that the client class
  still has it: without it the Desk compares nothing. Test: `integrations/mail/trial/cloud-mail-client.test.ts`.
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
- **The Desk's colour theme (P198):** our added `lib/desk-colours.ts` sets upstream's `--color-*` variables of `app/globals.css`. With
  upstream's brand palette in use (`style#brand-palette`), the default colour leaves that palette alone. Error, success, warning and
  note colours stay, and a mail's text is in its own frame. **Upgrade: re-check** the list, a mail and the composer in light and dark. **Silent** if a variable is renamed: that part then keeps upstream's
  colour. Test: `tests/test_desk_colours.py` (values and names; no upstream page).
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
    The copy upstream makes for each sending goes the same way when the sending is refused (one more replacement; seen on a
    trial server on 29 December 2026: it stayed in Drafts beside the person's draft).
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

### WEBMAIL-5 Beside a mail with a file link: whether its sender was asked (P397; made against 1.22.1)

- **What and why:** `overlay/components/cloud-file-request.tsx` shows the agreed line beside such a mail, and a click on
  the link asks instead of opening it.
- **How:** `source-patches.json` puts the component after the phishing banner in `components/email/email-viewer.tsx` and
  `components/email/thread-conversation-view.tsx` (two exact replacements each, else the build fails: **loud**). The
  click uses upstream's own plugin hook `uiHooks.onBeforeExternalLink`; answering `false` keeps the link closed.
- **Relies on:** `emailId` and `href` in that hook's context, and `messageId` on the mail.
- **Upgrade:** **re-apply** when the build stops; **re-check** the hook: with a changed context the link opens as any
  other (**silent**).
- **Retire when:** never by itself; it is our own workflow.
- **Tests:** `tests/test_webmail_file_request.py`; the TypeScript was checked against the pinned source.

### WEBMAIL-6 Links to other websites are told to the Desk (P198; made against 1.22.1)

- **What and why:** on a thin client the Desk must know which host was clicked (`docs/guides/desk-portal.md`). `cloud-session-guard.tsx` hears
  clicks on the page itself (`deskLinks`); a mail's own text stands in a sandboxed frame, where every link goes through upstream's plugin
  hook `uiHooks.onBeforeExternalLink`. Our handler (order 200, after WEBMAIL-5's) reads `href`, sends the host and lets the link open.
- **Upgrade:** **re-check** that hook, its `href` and the order of handlers: with a change nothing is told and the Desk says "This site is not allowed."
  (**silent**).
- **Same function elsewhere:** Chat's module (links in Element's page), Drive's script, and the editor's start page, which also wraps
  `window.open` of ONLYOFFICE's frame `frameEditor`, because a link in a file is opened that way (`onHyperlinkClick`, 10.0.0). **Re-check** both there.
- **Tests:** `tests/test_desk_outside_links.py` (the real overlays, stand-ins for the applications).

### WEBMAIL-7 The mailbox of somebody who has left is shown by name (P198; made against 1.22.1)

- **What and why:** upstream shows a shared mailbox by its address. Three replacements in `lib/jmap/client.ts` (`source-patches.json`) read the accounts' names with upstream's own
  `getAccountOwners` when the folder list is loaded, and use the name when it ends with " (left)". Everything else looks as before; if the names cannot be read, the address stands there.
- **Upgrade:** **re-apply**; the build stops when a snippet changed. **Re-check** on the test site, also in the menu for moving a mail.
- **Tests:** `tests/test_mailbox_left.py` (the added method runs in Node.js).

### WEBMAIL-8 Each mailbox is a tab of the Desk's row (P369; made against 1.22.1)

- **What and why:** the Desk shows the mailboxes a person reaches as tabs. On its word the webmail shows one of them alone, without a reload, and it tells the Desk the list, the names and
  the unread number of each inbox. Upstream lists them all in one pane, reads the accounts at sign-in only, and lets a new mail change its sender when another mailbox is opened.
- **How:** our files `components/cloud-mailbox-tabs.tsx`, `lib/cloud-mailbox-tabs.ts`, `stores/cloud-shown-store.ts`, and replacements in `source-patches.json`:
  - `lib/jmap/client.ts`: the session is read again when an answer names another `sessionState`, and once a minute; upstream's `readLeftNames` (WEBMAIL-7) also keeps each account's kind and name.
  - `components/layout/sidebar.tsx`: the pane shows the mailbox of the open tab. `components/mail/mail-app.tsx`: a mail being written keeps its sender; a new folder is made in the mailbox shown.
  - `stores/email-store.ts`: "mark all read" marks the mailbox shown. `app/(main)/[locale]/layout.tsx`: the component is mounted.
- **Outside the Desk** nothing changes but the sender of a mail being written.
- **Relies on:** `openMailLink` for folder links, `confirmLeave`, `usePinnedPerSession`, `refreshSession`, `startSecondaryAccountPoll`, `buildMailboxTree`; on Stalwart naming a group as a `group` principal.
- **Upgrade:** **re-apply**; the build stops when a snippet changed. **Re-check** on the test site: switch, a half-written mail, a mailbox given and taken away, one open for an emergency (no tab).
- **Tests:** `tests/test_webmail_mailbox_tabs.py` (the rules and the added method run in Node.js).

### WEBMAIL-9 "Reply all" names nobody twice (P198; made against 1.22.1)

- **What and why:** a sender who stands among the recipients too was there twice, and a "Reply all" to one's own mail kept one's own address. Now everybody
  stands there once, in To before Cc, and the person who writes not at all, unless nobody else is there. "Reply" is as upstream made it.
- **How:** three replacements in `lib/reply-recipients.ts` (`source-patches.json`).
- **Upgrade:** **re-apply**; the build stops when a snippet changed. Retire once upstream removes doubles. Not reported upstream yet.
- **Tests:** `tests/test_webmail_reply_all.py` (runs in Node.js).

### WEBMAIL-10 The files of a mail as cards with a small picture (P182; made against 1.22.1)

- **What and why:** a file of ours comes in a mail as a plain link. Inside the Desk the webmail shows each as a card: a small picture or an icon, the name and the size, or the
  words why it can't be opened. Upstream knows only real attachments. Other mail programs show the link.
- **How:** our files `components/cloud-file-cards.tsx`, `lib/cloud-file-cards.ts`, and in `source-patches.json` one import and one line beside `CloudFileRequest` (WEBMAIL-5) in
  `components/email/email-viewer.tsx` and `components/email/thread-conversation-view.tsx`. The pictures come through the Desk, stay in memory and go with the mail.
- **Relies on:** `attachmentIcon`, `formatFileSize`, `cn`; the fields `htmlBody`, `textBody`, `bodyValues` and `inReplyTo` of a mail.
- **Upgrade:** **re-apply**; the build stops when a snippet changed. **Re-check** on the test site: a mail from a colleague with a PDF, a sheet and a file you may not open.
- **Tests:** `integrations/mail/trial/cloud-file-cards.test.tsx` (in the prepared webmail, GitHub), `tests/test_desk_mail_files.py` (the Desk's part).

### WEBMAIL-11 A question before a new mail to colleagues, and a header on a forward (P17; made against 1.22.1)

- **What and why:** a new mail only to our own people is refused, or warned of, before it is sent, and can go to Chat with its text
  ([guide](guides/mail-between-colleagues.md)). The mail server lets answers and forwards pass, and only the webmail knows which mail is one.
- **How:** our files `components/cloud-inside-mail.tsx` and `lib/cloud-inside-mail.ts`; the composer (`email-composer.tsx`, WEBMAIL-1) says whether a mail answers or
  sends on another one; `lib/cloud-mail-client.ts` writes `X-Cloud-Forwarded` in `createDraft`, `sendEmail` and the three `sendImip...` calls.
- **Relies on:** `registerPreSendCheck` and `OutgoingContext` (`lib/outgoing/send-pipeline.ts`); the places of `references` among the arguments of `createDraft` and
  `sendEmail`; upstream sending no threading header with a forward.
- **Upgrade:** **re-apply** with the composer; **re-check** in the webmail with the rule on: a new mail, an answer, a forward, and a forward that lay in Drafts.
  **Silent** when the arguments moved: the forward is then refused like a new mail.
- **Tests:** `integrations/mail/trial/cloud-mail-client.test.ts`, `tests/test_desk_mail_files.py`.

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

- **The Desk's colour theme (P198):** `session.js` sets Paperless's `--pngx-*` and Bootstrap's `--bs-*` variables with `!important`,
  because Paperless writes a person's own theme colour on the page itself; inside the Desk the Desk's colour is used in its place.
  Danger, warning and success stay. **Upgrade: re-check** the dashboard, the list and a document in light and dark. **Silent** if a variable is renamed: that part then keeps upstream's
  colour. Test: `tests/test_desk_colours.py` (values and names; no upstream page).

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
  Owner, 2 December 2026 (P170): the groups are an **accordion** — opening Manage, Attributes or Administration
  collapses the one open before it (the `h6.uf-group` toggle clears the other `open[*]` and closes the Attributes
  submenu; opening Attributes clears the `h6` groups). Paperless's own caret/sort glyph on the group headings is
  hidden (icon elements inside `h6.uf-group`: `i`, `svg`, `i-bs`, `[class^="bi-"]`), so only our own expand
  chevron (the `::after`) shows; the label is a text node and the chevron a pseudo-element, so both stay.
  **Upgrade: re-check** at full browser width that only our chevron shows (no up/down glyph) and that opening one
  group closes the others, at desktop and phone width. **Silent** if Paperless renames the heading or draws the
  glyph as the heading's own text.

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

### DMS-6 A pre-consume script refuses an infected document (P273; made against Paperless-ngx 3.4.2)

- **The file rule too (P17, 1 January 2027):** the same script refuses what the table refuses (exit 3), and our middleware (DMS-1) answers an upload of a signed-in person at once with 400
  `{"document": [sentence]}`, which Paperless's page shows. It reads `request.FILES` before Django REST framework does. **Upgrade: re-check** both, and that an ordinary upload still arrives. The document
  worker knows a refusal by "exit status 1" or "3" in the task's text. Test: `tests/test_file_check.py`.

- **What:** `PAPERLESS_PRE_CONSUME_SCRIPT=/opt/cloud-extension/virus_scan.py` (`integrations/dms/virus_scan.py`, an
  executable file in the mounted folder of DMS-1). It streams `DOCUMENT_WORKING_PATH` to the shared scanner
  (`clamav:3310`) and exits 1 when infected, 2 when it could not scan (fail closed).
- **What we rely on** (`src/documents/consumer.py` at v3.4.2): the script runs before the document is parsed, with
  `DOCUMENT_SOURCE_PATH`, `DOCUMENT_WORKING_PATH` and `TASK_ID`; a non-zero exit fails the task
  (`pre_consume_script_error`) and nothing is stored. A file dropped in the consume folder stays there after a failure.
- **Upgrade:** **re-check** on the test site with the EICAR test file and a clean PDF. **Silent** if the variable
  names change (the script then refuses everything: loud for people, so noticed).
- **Tests:** `tests/test_virus_scanning.py`.

### DMS-7 One emergency account, no other superuser (made against Paperless-ngx 3.4.2)

- **What and why:** a superuser sees every document. `cloud_session/emergency.py` makes `emergency-access` after every migrate, off; refuses to save another superuser;
  answers `/cloud-emergency/<address that works once>` while the operator has opened it. `PAPERLESS_ADMIN_USER`, `_PASSWORD` and `_MAIL` are no longer set.
- **Relies on:** `manage_superuser` running only with `PAPERLESS_ADMIN_USER`; `migrate` at every start; `CustomAccountAdapter.save_user` making the first person a superuser only while there
  is no user; Django's `ModelBackend.user_can_authenticate`, `ModelBackend.get_user` and
  `AbstractBaseUser._get_session_auth_hash` (wrapped: the password only on our page, the session only for its opening), `post_migrate`, `pre_save` and `pre_delete`; `settings.DATA_DIR`; our middleware running after Django's authentication.
- **Upgrade:** **re-check:** `integrations/dms/test_native.py` with the Django Paperless then uses; on the test site `e.state()`, one opening, and that a restart leaves exactly one superuser.
  **Silent** if Paperless makes a superuser by a direct database update.
- **Tests:** `integrations/dms/test_native.py`, `tests/test_content_privacy_setup.py`.

## Processing, databases and small components

- **CLAMAV-1** ClamAV 1.5.5 (`_base`, Alpine), the `scanner` stack (P273): our own start script
  (`integrations/scanner/start.sh`) replaces the image's `/init-unprivileged` so the container runs as `clamav`
  (100:101) with a read-only root: it writes `clamd.conf`, `freshclam.conf` and `clamav-milter.conf` to `/tmp` from the
  stack's settings and starts freshclam, clamd and clamav-milter like that script does (first download without
  `NotifyClamd`). Choices: `ConcurrentDatabaseReload no`, `TestDatabases no` (memory), `OnInfected Reject`,
  `OnFail Defer` (or `Accept`), `StreamMaxLength`/`MaxFileSize` from `CI_SCANNER_CLAMAV_MAX_SCAN_MB`, `MaxScanSize` four
  times that, `AlertExceedsMax` from `CI_SCANNER_CLAMAV_ALERT_OVER_LIMIT`, `TemporaryDirectory` on the volume (P397).
  `file_links/incoming.py` counts on these limits and on the name `Heuristics.Limits.Exceeded`. **Re-check** at
  every upgrade: the image's init script, option names, and that `tini`, `nc`, user 100:101 and the clamav binaries
  are where the script expects them (loud: the container does not start).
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
  companion (Docker DNS `127.0.0.11`), the thin clients' settings server (`settings-nginx.conf`, with the
  support-report upload) and the sign-in gate (`stream` pass-through), and the website `default.conf`. All five on
  `1.30.9-alpine` since P202, 10 December 2026 (the website was on `1.30.8-alpine` since P163): re-checked on the
  test site (configuration test, the report upload and its refusals, a connection through the gate, the
  invitation page's health check, the gateway's TLS start, the website's pages). Keep the Alpine variant: the health checks use `wget`, which the Debian image lacks. **Re-check** (low).
- **MONITORING-1** Prometheus, Grafana, Loki, Alloy, node_exporter, cAdvisor
  (`integrations/monitoring/observability/compose.yml`): pinned and, since P91, in
  `deployment/upstream-watch.json` (the watch now reads the module compose files).
  **Re-check** at upgrade. Grafana 13.3.2 and Loki 3.7.11 (P163, 2 December 2026): a start-up check with our config on
  the test VM (there is no test copy), then a dashboard check on production.
  Grafana 13.3.3 (P254, 14 December 2026): the same start-up check, sign-up refused, then the dashboard check on
  production.

## Traefik (Coolify's proxy)

Moved from 3.8.2 to 3.8.3 and re-checked on the test site (security round, 20 December 2026). The same 52 requests on
13 hosts answered the same before and after the restart (status, redirect target, framing headers, `Alt-Svc`, HSTS,
certificate validity, issuer and expiry); the dashboard and API reachable on no host and port 8080 closed; no
configuration refused. Compression, which production's Drive and DMS routes use (the test routes do not), was checked
on a temporary route with production's middleware, removed afterwards: gzip, br and zstd answered compressed, a
standard weight (`q=0.5`) honoured, non-standard weights (`q=.5`, `q=2`) ignored as 3.8.3's migration notes say,
and an `Accept-Encoding` of 2000 entries refused at once. PROXY-1 to -8 unchanged; the 3.8.3 migration notes touch
only TCP IP allow-list logging, Kubernetes, the OpenTelemetry metric unit, the compress weights and the
ingress-nginx provider, none of which we use apart from compression.

Moved from 3.8.0 to 3.8.2 and re-checked on the test site (P292, 17 December 2026). Every route the test proxy serves
(52 requests on 13 hosts, from the containers' labels and the dynamic files) answered the same before and after the
restart: status, redirect target, framing headers, `Alt-Svc`, and a valid certificate per host; the same 13 hosts
from outside through the relay. The sign-in gate redirects to sign-in with or without a spoofed identity header; the
dashboard and API are reachable on no host and on no port (8080 does not answer); the private alert route answers
the ERP's own refusal over the tailnet and the proxy's 403 from the internet (PROXY-7); `/health` on the vpn host 200
(PROXY-8); the forwarded-header trust flag is kept (PROXY-4, -4b); no configuration refused (PROXY-5). The relay
part on the production proxy (PROXY-3, -6) and certificate renewals are checked on production after promotion.

### PROXY-1 Response headers rewritten so apps open inside the portal

- **What:** X-Frame-Options removed for Drive, ONLYOFFICE and Mail; the DMS CSP replaced
  (DMS-5). `deployment/config/proxy/place-holder-frames.yaml`, `tools/prepare_ingress.py`.
- **Upgrade:** **re-check** each app opens in the portal.

### PROXY-2 Routes that bypass the sign-in gate

- **What:** push, native phone-app (also the app link file, P134), onboarding response and invitation routes at
  higher priority, each stripping identity headers (AUTHENTIK-12, FRAPPE-14).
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

### PROXY-4b Relay source trusted for the forwarded header and kept out of the admin networks (P169)

- **What and why:** the test site is relayed from the production proxy, which forwards over HTTP. Traefik on
  the test VM must trust the relay's `X-Forwarded-For` so the `private-admin` allow list evaluates each
  visitor's real address, and the relay's own source address must be excluded from `admin_networks` so it can
  never grant admin on a request with no forwarded header. `tools/prepare_ingress.py` carves every declared
  `proxy_protocol_trusted_ips` source out of `admin_networks` and refuses a relayed host that declares no relay
  source; `tools/coolify_proxy_hosts.py` sets the entry point's `forwardedheaders.trustedips` from the same
  profile field. Without this, admin routes were reachable from the internet through the relay.
- **Upgrade:** **re-check** when the relay or the entry-point trust flag changes, or on a major Traefik upgrade.
- **Tests:** `tests/test_rebuild_templates.py` (`test_relay_source_is_carved_out_of_the_admin_networks`).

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
    checking its expiry date (`getUncheckedDomains` in 3.7.20, unchanged in 3.8.0 and 3.8.2). So no copied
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

## Thin clients (Debian live-boot, Chromium, cage, CUPS, dnsmasq)

Added 2 December 2026 with P166 (trial), against Debian 13 (trixie) at snapshot `20261201T000000Z`: live-boot,
Chromium, cage, CUPS and BlueZ as packaged there, and the dnsmasq in the same Debian release.

### THINCLIENT-1 The image relies on live-boot's `toram` start from a stick, Chromium's managed policies and cage's console lock

- **What and why:** the thin client is a Debian system loaded whole into memory (P166). It relies on: live-boot's
  `boot=live toram live-media-path=/live` finding the squashfs on the stick's or the desktop option's system slot and
  copying it into memory in the start-up image (until 7 December 2026 also `fetch=<http address>`, the retired network
  boot); Chromium reading `/etc/chromium/policies/managed/*.json` (`URLBlocklist`,
  `URLAllowlist`, `DeveloperToolsAvailability`, `BlockExternalExtensions` and the rest in `thinclient.py`); cage
  not allowing a switch to a text console unless started with `-s`; Chromium's phone sign-in (caBLE) over BlueZ;
  `lpadmin -m everywhere` creating a driverless queue.
- **How:** `integrations/thinclient/` (`thinclient.py`, `customize.sh`, `rootfs/`, `templates/`).
- **Upgrade:** **re-check** at every move of `debian.snapshot` to a new Debian release, and at every image build:
  `qemu_stick_test.sh` (Secure Boot on) must show the stick started, the system loaded, the kiosk started and both printer queues;
  the screenshot must show only the browser. **Silent:** a policy renamed in Chromium stops applying without an
  error (the browser opens pages it should block): check that a host outside `allowed_hosts` shows "blocked by
  administrator". A cage release that changes its console default would open a way out: read cage's release
  notes for `-s` and VT handling. **Replaced 11 December 2026 (P219):** cage is retired; the console lock and the
  kiosk window now rely on sway (THINCLIENT-10).
  **Silent (P194, 11 December 2026):** since Chromium 147 the blocklist's `*` no
  longer covers the browser's own pages; we block each internal scheme (`chrome://*`, `chrome-untrusted://*`,
  `devtools://*`, `view-source:*`) and the shortcuts' pages by name, and allow `chrome://print`,
  `chrome-untrusted://print` and the PDF viewer by name. At every Chromium move, re-check on the test VM with the
  kiosk's policy (the internal-pages check: Ctrl+H, Ctrl+J, Ctrl+Shift+Delete, Ctrl+Shift+O and `chrome://settings`
  must show "This page is blocked"; Ctrl+P must show the preview; Ctrl+N must leave no second window, while a Desk
  pop-up stays: the consent extension tells them apart by `chrome.windows` type "normal" with no opener tab). A later Chromium that narrows the scheme entries,
  or renames the print preview pane, would reopen the pages or break printing without an error.
- **Tests:** `tests/test_thinclient.py`; the virtual-machine boot in `qemu_stick_test.sh`.

### THINCLIENT-2 dnsmasq answers only the network boot, never with addresses (retired 7 December 2026)

- **Retired (owner, 7 December 2026):** network boot was built, tried out and retired; the USB stick and the UEFI desktop
  option replace it. The boot service is gone from its host, the templates from the module, and dnsmasq and iPXE are
  "retired" in the open-source list. Nothing is left to re-apply or re-check; the entry stays as the history.
- **What and why (as it was):** the office router keeps handing out addresses (owner, 2 December 2026: the ISP's router stays
  untouched); the boot server's dnsmasq runs in proxy-DHCP mode (`dhcp-range=<network>,proxy`) and serves TFTP for
  the two iPXE files only. It relies on dnsmasq's proxy mode, its `pxe-service` answers and the `iPXE` user class
  to tell the first and second stage apart.
- **How (as it was):** `dnsmasq-thinclient.conf.template`, rendered by `thinclient.py`, run as its own instance
  (`thinclient-dnsmasq.service`); removed from the module on 7 December 2026.
- **Upgrade:** none (retired). It was a **re-check** with the network-boot virtual test after a dnsmasq upgrade.

### THINCLIENT-3 Chromium loads our consent extension from the command line and lets only it use native messaging

- **What and why (P194, owner, 7 December 2026):** the support screen needs the person's consent, and the prompt is
  drawn over the page by our own extension. It relies on Chromium's `--load-extension` for an unpacked extension (still
  allowed in Debian's unbranded Chromium; the feature `DisableLoadExtensionCommandLineSwitch` is switched off in the
  flags so a later default does not drop it), the manifest's `key` giving a fixed extension identity, the managed
  policy `BlockExternalExtensions` (extensions placed by other programs are refused) with `ExtensionInstallAllowlist
  [that identity]`, and
  `NativeMessagingBlocklist ["*"]` with `NativeMessagingAllowlist ["in.unformat.thinclient_consent"]`.
- **P252 (owner, 14 December 2026):** the extension also watches, with `webRequest` and a host permission for
  `https://*/outpost.goauthentik.io/callback*` only, for a top-level load of the sign-in gateway's return address that
  ends in 400 (authentik's proxy outpost after its pending cookie expired), and sends that tab to the Desk, at most
  three times a minute per tab. Relies on Chromium firing `webRequest.onCompleted` with `statusCode` for a main-frame
  load in an unpacked MV3 extension with that host permission, and on the outpost's address and status
  (AUTHENTIK-21). **Silent** if either changes: the person sees "HTTP ERROR 400" again and uses Alt+Home.
  Tests: `tests/test_thinclient_consent.py` (`SignInCallback`).
- **How:** `integrations/thinclient/rootfs/usr/share/thinclient/consent-extension/`,
  `rootfs/usr/share/thinclient/in.unformat.thinclient_consent.json` (copied to `/etc/chromium/native-messaging-hosts/`),
  `tcsettings.chromium_flags` and `chromium_policy`.
- **Upgrade:** **re-check** after every Chromium update in the image: the prompt still shows over the Desk, Accept and
  Decline answer, the banner's End now ends the session. **Loud** when it breaks: no prompt means every support request
  is refused (unanswered), never shown without consent. If Chromium drops `--load-extension` for unbranded builds too,
  the extension moves to a forced install from a local update address (policy `ExtensionInstallForcelist`).
  **Silent (P194, 11 December 2026):** Chromium 156 refuses every `--load-extension` while the policy has
  `ExtensionInstallBlocklist ["*"]` ("Loading of unpacked extensions is disabled by the administrator"; also with
  `ExtensionSettings` "*" blocked or `ExtensionAllowedTypes`), so that entry was replaced by
  `BlockExternalExtensions`. Re-check at every Chromium update: the extension's worker runs (the test container's
  extension check), an external extension file and a CRX from a page are refused. **Not tried on a real boot yet.**

### THINCLIENT-4 wayvnc serves the screen on a private socket only, behind our consent gate

- **What and why (P194, owner, 7 December 2026):** wayvnc has no accept prompt of its own, so it never listens on the
  network: `thinclient-vnc-gate` holds the port and starts wayvnc (`--unix-socket`) as the kiosk user only after the
  person accepts, then joins the two. It relies on wayvnc's Unix-socket mode.
- **How:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-vnc`, `thinclient-vnc-gate`.
- **Upgrade:** **re-check** after a wayvnc update: an accepted session shows the screen. **Loud** when it breaks (the
  gate logs "accepted, but the screen could not be shared").

### THINCLIENT-5 Chromium's Local Network Access policy lets our own sites call the sign-in gate

- **What and why (P193, owner's HP, 10 December 2026):** with the sign-in gate, a thin client's `/etc/hosts` sends the
  sign-in host to the gate's private-network address (100.64/10). Chromium's Local Network Access blocks a page loaded
  from a public address from calling a private one unless the page is allowed; a top-level page change is not blocked.
  So signing in worked, but the Drive's own sign-in page, which fetches the sign-in service's discovery document in the
  background, showed "We're having trouble connecting to the login service". The managed policy
  `LocalNetworkAccessAllowedForUrls` lists our allowed hosts (`https://[*.]<host>`), and nothing else.
  Chromium 156 also blocks a frame of an allowed site unless its parent page delegates the permission (the Drive and
  the DMS are frames of the Desk, 11 December 2026); `LocalNetworkAccessPermissionsPolicyDefaultEnabled: true` makes
  those frames count as allowed, still only for the listed sites.
- **How:** `tcsettings.chromium_policy` (`integrations/thinclient/rootfs/usr/local/lib/thinclient/tcsettings.py`).
- **Upgrade:** **re-check** after every Chromium update in the image, on a thin client with the gate: the Drive's
  sign-in page opens the sign-in service. **Silent** if Chromium renames the policy (the Drive shows the error again):
  look for the policy in `chrome://policy` on a test boot. If Chromium starts to treat 100.64/10 as public, the policy
  is no longer needed but stays harmless. The same for `LocalNetworkAccessPermissionsPolicyDefaultEnabled`: the Drive
  and the DMS opened in the Desk show the errors again if Chromium drops it.
- **Tests:** `tests/test_thinclient.py` (the policy's list); the Drive's sign-in through the gate on the test site.

### THINCLIENT-6 Debian's signed grub reads and writes the desktop's boot state on its FAT32 partition

- **What and why (P195, owner, 10 December 2026):** an office desktop keeps two system slots on its `TC_DATA`
  partition and grub's state file `TC_DATA/grubenv`, as the stick does on its own boot partition. It relies on Debian's
  signed grub (`grubx64.efi.signed`) having `search --fs-uuid`, `load_env -f` and `save_env -f` built in, `save_env`
  writing a 1024-byte file in place on FAT32, and live-boot taking the last `live-media-path=` on the command line.
- **How:** `integrations/thinclient/templates/desktop-grub.cfg`, `build_desktop.sh`; the installers write the state
  file and the partition's ID.
- **Upgrade:** **re-check** at every move of `debian.snapshot` (the signed grub comes from it): the desktop's virtual
  PC starts slot B after an update and falls back to slot A when slot B is damaged. **Loud** if `save_env` stops
  working (the trial never counts down and the PC keeps starting a broken slot): the virtual test shows it.

### THINCLIENT-7 Debian's signed grub finds every system for the desktop menu, and starts other systems' loaders

- **What and why (P218, owner, 10 December 2026):** the installed PC's menu searches, at each start, every partition
  with an `\EFI` folder for Windows Boot Manager and other systems' loaders, instead of one fixed Windows line. It
  relies on Debian's signed grub (`grubx64.efi.signed`) having built in: the device wildcard `(*)` and the file
  wildcard `$dev/EFI/*` in `for` loops, `probe --label`, `regexp --set`, `menuentry --id` with extra arguments reaching
  the entry as `$2` and `$3`, `chainloader` of another vendor's shim or grub with Secure Boot on (the shim's protocol
  checks it), and `load_env` reading our `menu_seconds` and `menu_default` from `TC_DATA/grubenv` (written by
  `thinclient-stick menu`; since P249 `menu_wait` too). P249 (owner, 14 December 2026): the hidden menu opens on Space,
  which relies on GRUB 2.12's hidden wait (`timeout_style=hidden`) starting the line whose `--hotkey` a key is (here a
  `submenu --hotkey " "`), on a submenu started by the wait getting a wait of 0 (it starts its own first line), on a
  submenu seeing only exported variables, and on `function` bodies defining menu lines. The stick's BIOS menu
  (`templates/stick-grub.cfg`, GRUB's `grub-pc-bin`) relies on the same.
- **How:** `integrations/thinclient/templates/desktop-grub.cfg`; `rootfs/usr/local/sbin/thinclient-stick` (`menu`).
- **Upgrade:** **re-check** at every move of `debian.snapshot`, on the desktop's virtual PC with Secure Boot on and a
  second system on the disk: the menu lists it and starts it. **Silent** if a wildcard or `regexp` stops working (the
  menu shows only the thin client, which still starts): the virtual test shows it. **Tried** on 11 December 2026 with
  Debian's signed grub 2.12-9+deb13u4 in the virtual PC (OVMF, Secure Boot on, Microsoft's keys): the menu listed
  "Windows" and "ubuntu" from `\EFI\Microsoft\Boot\bootmgfw.efi` and `\EFI\ubuntu\shimx64.efi`, left out `\EFI\BOOT`
  and our own folders, and chainloaded a Microsoft-signed loader; a real Windows Boot Manager was not tried. grub has
  one set of variables: the search must not reuse the thin client line's (`tests/test_thinclient_install.py`).
- **Tests:** `tests/test_thinclient_desktop.py`, `tests/test_thinclient_install.py` (the script's shape and settings).

### THINCLIENT-8 The stick's TC_INSTALL partition relies on GPT attribute 60 and on live-boot's medium mount

- **What and why (P218, owner, 10 December 2026):** every stick carries the install bundle on partition 6, TC_INSTALL
  (FAT32, GPT type basic data). It relies on Windows honouring GPT attribute 60 (read-only) on a removable disk so the
  drive is shown read-only, and on Linux ignoring it (our own refresh writes it with the attribute set; until the P221
  fix of 12 December 2026 it was lifted and set again with `sgdisk -A`, which also wrote a new protective MBR on a
  stick larger than its image at every start, and an old BIOS PC then refused the stick). It relies on `sgdisk -e`
  moving the backup GPT header to the disk's end and on `sgdisk -n` with explicit sectors to add partition 6 to a
  stick in use without touching the others (the stick's first sector is put back as written afterwards, since
  `sgdisk` writes a new protective MBR), and on
  `partx -a` making the new partition known while the stick is in use. The install mode relies on live-boot mounting
  the started system's partition at `/run/live/medium` (to tell the stick from the PC's disks) and on systemd's
  `systemd.unit=` and `ConditionKernelCommandLine=` (to start only the install program).
- **How:** `integrations/thinclient/build_stick.sh`, `rootfs/usr/local/sbin/thinclient-stick` (`install`),
  `rootfs/usr/local/sbin/thinclient-install`, the `thinclient-install` and `thinclient-stick-install` units.
- **Upgrade:** **re-check** at every move of `debian.snapshot` (gdisk, util-linux, live-boot, systemd come from it) on
  the stick's virtual PC: a stick built without partition 6 gets it after an update; the install mode lists a blank
  virtual disk and installs on it. **Re-check** after a Windows feature update: the TC_INSTALL drive opens read-only.
  **Loud** if `partx -a` or `sgdisk` fail (the journal says so and the stick works on); **silent** if Windows stops
  honouring attribute 60 (the drive becomes writable; the checksums still protect the installers).
- **Tests:** `tests/test_thinclient_install.py`.

### THINCLIENT-9 The Web app's browser relies on Chromium's policy folder, its URL filter and systemd's sandbox

- **What and why (P219, owner, 10 December 2026):** the Web app is a second Chromium for a few outside sites, as its own
  user, that must never get the Desk's policy, session or network. It relies on: Chromium on Linux reading managed
  policy from the one folder `/etc/chromium/policies/managed/` (the sandbox binds `/etc/thinclient-web/policy` over
  it); the URL filter's format (a host without a leading dot covers its subdomains; since Chromium 147 `*` no longer
  covers `chrome://` pages, so they are listed); `LocalNetworkBlockedForUrls` and `LoopbackNetworkBlockedForUrls`
  (Chromium 146 and later) taking `*`; `--app` giving a window with no address bar or tabs; `--load-extension` with a
  fixed identity (`key`) for our Web extension, which Chromium loads only while `ExtensionInstallBlocklist` has no `*`
  entry; `AlwaysOpenPdfExternally`, `DownloadDirectory`, `ForceEphemeralProfiles`;
  a second Chromium process with the same profile handing an address to the running one (`nsenter` into the sandbox);
  Chromium following `XDG_CONFIG_HOME`, `XDG_CACHE_HOME` and `XDG_DATA_HOME` for its crash reports, cache and certificate
  store (set into the profile: the home folder is not writable, and without them Chromium 156 stops at start with
  crashpad's "--database is required", found on the virtual PC on 11 December 2026). On the systemd side: `BindPaths` into an empty `/home` (`ProtectHome=tmpfs`), `InaccessiblePaths`,
  `DeviceAllow=char-drm`, `IPAddressDeny`/`IPAddressAllow`, and nftables' `meta skuid` in the output hook.
- **How:** `tcsettings.web_policy` and `web_flags`, `rootfs/etc/systemd/system/thinclient-web.service`,
  `rootfs/usr/local/bin/thinclient-web-browser`, `rootfs/usr/share/thinclient/web-extension/`,
  `rootfs/usr/local/lib/thinclient/tcweb.py` (`firewall_rules`), `thinclient-web-ctl` (`open_url`).
- **Upgrade:** **re-check** after every Chromium update and every move of `debian.snapshot`, on the virtual PC:
  `chrome://policy` in a test image shows only the Web policy in the Web browser; a page outside the list is blocked;
  `chrome://settings` is blocked; a download lands in the handover folder; a fetch to this machine or the office
  network fails; the extension closes Ctrl+N and Ctrl+T windows. **Silent** if Chromium reads another policy folder
  (the Web browser would get no policy or the kiosk's): the re-check above is the only guard.
  **Not tried on a real boot yet.** First run on the test VM's virtual PC on 11 December 2026 (with sway,
  THINCLIENT-10): the policy, the URL filter, the firewall and the sandbox held; the browser needed the XDG folders
  above; the extension did not load (Chromium refuses every unpacked extension while `ExtensionInstallBlocklist` holds
  `*`), so its Ctrl+N and Ctrl+T rule did not apply. The owner dropped that entry on 11 December 2026 (P194's pull
  request #325 for the kiosk, this entry for the Web browser): the Web policy has `BlockExternalExtensions` and no
  `*` blocklist, and the virtual PC showed the extension running under it, the extensions page blocked and a site's
  CRX not installed.
- **P257 (the tabs, 15 December 2026):** also relies on: an `--app` window opened on our extension's page
  (`chrome-extension://<id>/tabs.html`, allowed by name in `URLAllowlist`) getting a Wayland app id that contains the
  extension's id (`chrome-<id>__tabs.html-<profile>`, Chromium 156), and a site's `--app` window one made from the site's
  address; Chromium refusing the extension's page with `ERR_BLOCKED_BY_CLIENT` while the extension is still loading at
  the start (the extension loads it once more); a second `chromium --app=URL` with the same profile opening an app
  window in the running browser; `chrome.windows` reporting app windows as type `app` and `onFocusChanged` when sway
  gives a window the keyboard; `chrome.storage.session`; a page's `document.title` as its window's Wayland title. Seen
  with Debian's Chromium 156.0.8078.149 under sway headless on the test VM (15 December 2026).
  **Re-check** with the rest at every Chromium update: three sites open as tabs, a switch keeps a typed text, the ×
  closes one. **Silent** if Chromium changed the app id's form: `tcwindow` would find no strip and place every Web window
  as before P257 (all of them under the Desk bar, the newest on top), so the tabs would not switch.
- **Tests:** `tests/test_thinclient_web.py` (the policy, the flags, the unit's lines, the firewall rule's text;
  P257: the extension's window rules in Node, the strip page).

### THINCLIENT-10 The kiosk and the Web app rely on sway's configuration, IPC, security context, floating windows and scratchpad

- **What and why (P219; sway chosen by the owner, 11 December 2026, in place of cage; P231, owner, 12 December 2026:
  the Web window below the Desk bar, swaybar no longer used):** the Desk fills one workspace of sway and the Web
  browser's window floats above it under the Desk bar, and the Web browser must not be able to see or drive the Desk. Against the Debian 13
  packages sway 1.10.1-2 (with swaybar), swayidle 1.8.0-1, swaybg 1.2.1-1 and libwlroots-0.18 0.18.2-3, it relies on:
  - `sway --config FILE` reading only that file, and the commands in it (`xwayland disable`, `swaynag_command -`,
    `default_border none`, `focus_on_window_activation none`, `floating_modifier none`, `tiling_drag disable`,
    `workspace desk output *`; since P231 no `bar`);
  - sway switching consoles only on the `XF86Switch_VT_1` to `_12` keysyms (`sway/input/keyboard.c`), so
    `xkb_options srvrkeys:none` (plain F1 to F12 under Ctrl+Alt) closes the way to a text console; no other built-in
    key does anything without a binding;
  - libxkbcommon taking `XKB_DEFAULT_LAYOUT` and `_VARIANT` from the environment for what the configuration leaves
    empty (sway creates its xkb context without `XKB_CONTEXT_NO_ENVIRONMENT_NAMES`);
  - `SWAYSOCK` from the environment as the IPC socket's place when nothing is there (`sway/ipc-server.c`), and the
    i3 IPC messages `RUN_COMMAND`, `GET_WORKSPACES`, `GET_OUTPUTS` (`scale`), `GET_TREE` and `SUBSCRIBE` to `window`
    events, with each window's `pid` (from the client socket's credentials), `app_id`, `focused` and `fullscreen_mode`,
    and the scratchpad as the workspace `__i3_scratch` in the tree;
  - (P231) the commands `floating enable|disable`, `resize set width W px height H px`, `move position X Y` (relative to
    the workspace), `move scratchpad`, `[con_id=N] scratchpad show`, `fullscreen enable|disable` and `focus`; a
    floating window drawn above the tiled Desk window, and never above a full-screen one (sway 1.10.1 also ignores a
    move onto a workspace whose window is full screen: seen in the virtual PC, 12 December 2026), hence the Desk as an
    app window kept out of full screen; floating windows without a border (`default_floating_border none`), and
    Chromium's app windows drawing no title bar of their own on sway (server-side decorations); sway keeping the size
    a floating window's program asks for, so a Web window is placed again half a second after it opens and after a
    refused full screen (Chromium sets its own size then: seen in the virtual PC, 12 December 2026); the watch
    placing the windows already there when it connects (`sweep`);
  - `wp_security_context_manager_v1` (wayland-protocols staging): sway hides from a client on such a socket
    screencopy, export-dmabuf, data-control, foreign-toplevel, virtual keyboard and pointer, layer-shell, session lock,
    shortcut inhibiting, input method, output management and the security-context manager itself
    (`sway/server.c` `is_privileged`, 1.10.1), and keeps accepting on the socket after the registering client leaves
    until the close fd hangs up;
  - sway avoiding `wayland-0` (its main socket is `wayland-1` as a rule), found by `tcwindow.wayland_display` and
    `thinclient-vnc` in the kiosk user's runtime folder;
  - swayidle's `timeout` and `resume` hooks (swaybar's i3bar protocol is no longer used: `thinclient-web-bar` was removed
    with P231);
  - wlroots choosing its renderer itself on real PCs, and `WLR_RENDERER=pixman` drawing with the processor in the
    virtual PC (`boot.software_render`, test images only);
  - (P257) `window` events `title`, `focus` and `close` with the container's `name` (the window title) and `app_id`;
    sway refusing any change but `scratchpad show` to a hidden scratchpad window ("Can't change floating on hidden
    scratchpad container"), so hidden sites get no command; `floating_minimum_size 75 x 20`, so the tab strip can be
    its row high (sway's default smallest floating window is 75 by 50).
  - (P276, owner, 16 December 2026) sway tiling every new window beside the window already on the workspace until it
    is placed, and ending a window's full screen when another window gets the keyboard (a full-screen window that was
    floating goes back to its floating place); `window` events `floating` and `move`; each node's `type`
    (`floating_con` for a floating window) in the tree. So a kiosk window other than the Desk floats under the Desk bar
    before it is made full screen, and after every window event any window tiled beside the Desk is placed again
    (`tcwindow.Sway.keep_desk_alone`). Chromium, for its part, opens a page's link to a new window from an app window
    (`--app`) in an ordinary window with tabs and an address bar (the Desk's and the Web browser's), hands a second
    process's address to the running browser of the same profile (the Desk address handed over by
    `thinclient-web-ctl`), honours an extension's `commands` (Alt+PageUp / Alt+PageDown) in app windows, and lets the
    more specific host in `URLBlocklist` (the Desk's) win over a site's allowed domain.
  - (Dialogs, owner, 28 December 2026; guide thin-clients.md, "Dialog windows stay above their window") sway sending
    a window's `new` event before it floats it (the event says `con`), and floating GTK's dialogs that name their
    parent (xdg-foreign) by itself; Chromium 156 naming its own windows by `--class` or `chrome-...` for an app window,
    and GTK's dialogs inside it `chromium`. Seen in the virtual PC: Guest's and the Desk's file chooser floated by
    sway, the Web app's left tiled (likely timing, not proven), so `tcwindow.Sway.note_dialog` also takes the name.
- **Known limits:** sway 1.10.1 has no window criteria for the security context, so windows are placed by the user
  their process runs as (`tcwindow.Sway.place`), after they appear; a window is moved within a moment, not before it
  maps. The Debian 13 wlroots carries CVE-2026-121604 (an out-of-bounds read in its Xwayland window manager, fixed in
  0.20.2, open in 0.18.2-3): it needs X11 clients, and the image has no Xwayland (`xwayland disable`; `customize.sh`
  stops the build if the package is installed).
- **How:** `rootfs/usr/share/thinclient/sway/config`, `rootfs/etc/systemd/system/thinclient-kiosk.service`,
  `rootfs/usr/local/lib/thinclient/tcwindow.py` (`Sway`, `SwayIPC`), `rootfs/usr/local/lib/thinclient/tcwayland.py`,
  `rootfs/usr/local/sbin/thinclient-web-ctl` (`seat`, `show`, `desk`), `thinclient-web-helper` (`/web/show` `top`,
  `/web/hide`), `templates/thinclient-browser.template` (`--app` with sites), `thinclient.py` (`CORE_PACKAGES`,
  `COMPOSITOR`, `boot.software_render`), `customize.sh`.
- **Upgrade:** **re-check** at every move of `debian.snapshot` that changes sway, swayidle, swaybg or wlroots, and at a
  move to a new Debian release, on the test VM's virtual PC: Ctrl+Alt+F1 to F12 do nothing; no key switches workspaces
  or ends sway; the Web window shows under the Desk bar, hides to the scratchpad and comes back on the same page, and
  the Desk window shows no browser bars; in the Web browser, a screenshot tool and a fake-input tool
  run through its socket find no screencopy or virtual-keyboard global (`wayland-info`), while the support screen's
  wayvnc still works; a Web window asking for full screen is put back. Read sway's release notes for changes to
  `is_privileged`, the IPC tree's `pid`, `srvrkeys` handling, floating and scratchpad commands, and how floating windows
  are drawn over full-screen ones. (P276) A page the Desk opens in a new window, then "Web": the Desk bar keeps the
  screen's full width, nothing is tiled beside the Desk; Alt+PageUp / Alt+PageDown switch the Web browser's tabs; a link
  to the Desk's address from a Web page opens in the Desk. (Dialogs) **Before any Chromium upgrade**, and at a sway
  change: newer Chromium names app windows by `--class` instead of `chrome-...`, which would make the second sign take
  a site's window for a dialog or miss one; in the virtual PC (`testing/tcend_pc.py record`) record the `new` event
  and tree of a site's window and of the file chooser in Guest, the Desk and the Web app, and check that each dialog
  floats centred with the keyboard and no site window does. **Silent:** a sway that showed a
  privileged global to sandboxed clients would let the Web browser capture or drive the Desk with no error: the
  `wayland-info` check is the only guard. Advisories: security-tracker.debian.org (sway, swayidle, swaybg, wlroots) and
  OSV (`Debian:13`), recorded in the release record.
- **Tests:** `tests/test_thinclient_sway.py` (the configuration has no bindings, the unit, the packages, the IPC and
  Wayland wire protocols against fakes, window placement, the bar; P257 `TabStrip`); `tests/test_thinclient_web.py`
  (the socket's life in the session, idle from the last input); `tests/test_thinclient_windows.py` (P276).

### THINCLIENT-11 The stick's BIOS loader is written by hand, and the image check takes over live-boot's media check

- **What and why (P221, owner, 11 December 2026):** every stick also starts BIOS PCs, and every start checks the slot's
  system against its signed list. It relies on GRUB's i386-pc start code (`boot.img`) keeping the sector of core.img
  at offset 0x5c, the boot drive at 0x64 and the drive check at 0x66, and on `diskboot.img` keeping its list of sectors
  in the last 12 bytes of its sector (start, count, segment 0x820), as `grub-bios-setup` writes them (GRUB 2.12). It
  relies on live-boot reading every file in `/usr/lib/live/boot` in name order and calling `Verify_checksums` with the
  mounted medium before the system image is used (`9990-main.sh`): our `0031-thinclient-verify` comes after live-boot's
  `0030-verify-checksums` and replaces that function. It relies on the protective MBR keeping GRUB's start code in its
  first 440 bytes with the partition table untouched.
- **How:** `integrations/thinclient/build_stick.sh`, `templates/stick-grub.cfg`,
  `rootfs/usr/lib/live/boot/0031-thinclient-verify`, `rootfs/usr/local/lib/thinclient/tc-verify-slot`,
  `rootfs/etc/initramfs-tools/hooks/thinclient-verify`.
- **Upgrade:** **re-check** at every move of `debian.snapshot` that changes grub-pc-bin (the offsets above; a BIOS
  virtual PC, `qemu_stick_test.sh --bios`, starts the kiosk) or live-boot (the function name and the step's place: the
  console says "Image check, slot A: verified"). **Loud** if the BIOS loader breaks (a BIOS PC does not start; UEFI PCs
  are not touched); **silent** if live-boot stops calling `Verify_checksums` (the check no longer runs: the support
  report's `system:` line then says the check did not run).
- **Tests:** `tests/test_thinclient_verify.py`; the BIOS and UEFI virtual PCs in the pull request.
- **By update (12 December 2026, with THINCLIENT-12):** core.img and the modules in `EFI/debian/i386-pc` are refreshed
  from an update's boot set (`thinclient-stick`'s `bios_loader`); on a GRUB upgrade re-check that the patched core.img
  still fits partition 7 (sectors 34 to 2047) and that a BIOS virtual PC starts after a boot-file update
  (`tests/test_thinclient_boot_files.py` covers the write).

### THINCLIENT-12 Debian's signed grub tries a new menu, and our checks of shim and grub follow the firmware's rules

- **What and why (P222, owner, 11 December 2026: "do you think this could be our last build"):** updates bring the
  stick's and the desktop's boot files. It relies on Debian's signed grub having built in `regexp --set` on `$cmdpath`,
  `load_env -f` and `save_env -f` on FAT32 (as THINCLIENT-6), `source` of a menu file from our own folder, and `-f`
  tests, so the small first menu file (`templates/stick-loader.cfg`, `templates/desktop-loader.cfg`) can try a new
  menu for two starts and fall back. Before new binaries go in it relies on the firmware's rules as UEFI and shim
  define them: the `db`, `dbx` and `SbatLevelRT` variables in `/sys/firmware/efi/efivars` (EFI signature lists; shim's
  SBAT CSV), the PE `.sbat` and `.vendor_cert` sections of shim and grub, the Authenticode hash, and `sbverify`
  (sbsigntool) to check a signature against a certificate. On a stick it relies on firmware starting only
  `\EFI\BOOT\BOOTX64.EFI` from removable media, so the swap of shim is the one step without a way back.
- **How:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-stick` (`boot`, and the move to current in
  `good`), `templates/stick-loader.cfg`, `templates/desktop-loader.cfg`, the `tc_boot=` word in both menus,
  `build_stick.sh` (`boot.tar`, the layout under `EFI/thinclient/boot/`), `stick_manifest.py` (the "boot" entry), the
  `thinclient-stick-boot` units; `sbsigntool` in the image.
- **Upgrade:** **re-check** at every move of `debian.snapshot` (shim-signed, grub-efi-amd64-signed and sbsigntool come
  from it) on the stick's virtual PC with Secure Boot on: an update that changes grub and the menu is tried, becomes
  current and starts again; a broken menu falls back by itself; a changed grub is refused. **Re-check** when Debian
  moves shim to Microsoft's 2023 CA: the check must keep the old shim on a PC whose `db` has only the 2011 CA. **Loud**
  if a check cannot run (the binaries are kept and the journal says why); **silent** if grub's `source` or `regexp`
  change behaviour (the menu falls back to `current/` or `prev/`): the virtual test shows it.
- **Tried** on 12 December 2026 in the virtual PC (OVMF, Secure Boot on, Microsoft's keys) with Debian's signed shim
  16 and grub 2.12-9+deb13u4 (SBAT grub 7), taking grub 2.12-9 (SBAT grub 5) by update: staged, made current, started.
  Debian's shim names `.vendor_cert` through the COFF string table (a long section name): read it from there.
- **Tests:** `tests/test_thinclient_boot_files.py`; the virtual-PC run is in the pull request.

### THINCLIENT-13 Debian's signed systemd-boot is shim's second stage on UEFI PCs, with its boot counting as our trial

- **What and why (P223, owner, 12 December 2026: "do this", after four high GRUB advisories open that month):** UEFI
  PCs start Debian's signed systemd-boot instead of grub. We rely on: shim starting whatever lies beside it as
  `grubx64.efi` (Debian's signed systemd-boot there) and checking what that program loads through shim's own
  verification; systemd-boot 257's Type #1 entries (`loader/entries/*.conf`: `title`, `version`, `linux`, `initrd`,
  `options`, `efi`) and `loader/loader.conf` (`timeout`, `default` with a glob, `editor no`, `auto-entries`,
  `auto-firmware`, `console-mode`); its order (entries with no tries left last, then by name, highest first) and its
  default (the first entry matching the glob); its boot counting by file name (`+LEFT-DONE`, renamed at each start
  before the kernel runs); ~~"auto-windows" for `\EFI\Microsoft\Boot\bootmgfw.efi` on the same EFI partition~~
  (P249, 14 December 2026: `auto-entries no` and `auto-firmware no`, because `auto-entries` also adds "EFI Default
  Loader"; Windows is our own `efi` entry `tc-ow-windows`, and systemd-boot leaves out an entry whose program is not
  there); the
  XBOOTLDR partition (type `bc13c2ff-59e6-4262-a352-b275fd6f7172`, FAT, same disk) for a desktop's entries and kernels;
  the `.sdmagic` section and the `LoaderInfo` string to tell systemd-boot from grub; a key press at start showing a
  hidden menu (`timeout 0`). We do not run `bootctl` or `systemd-bless-boot`: `thinclient-stick` writes and renames the
  entries itself from the boot state it keeps (grubenv), so the BIOS way (grub, P221) and the UEFI way share one state.
- **How:** `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcsdboot.py` (the entries, the order, the plan),
  `rootfs/usr/local/sbin/thinclient-stick` (`sd_*`: the menu after every change of state, the move from grub with grub
  kept as `tc-z0-grub`, `tc_loader=` read from the kernel line), `templates/stick-grub.cfg` and
  `templates/desktop-grub.cfg` (`tc_loader=grub-$grub_platform`, `tc_loader=grub-efi`), `build_stick.sh` and
  `build_desktop.sh` (systemd-boot as the boot set's `grubx64.efi`, the first menu), `stick_in_container.sh`
  (`systemd-boot-efi-amd64-signed`), the Windows and Linux installers (XBOOTLDR `TC_DATA`, the entries, the move) and
  uninstallers (only files whose first line is `# thinclient-sdboot`).
- **Upgrade:** **re-check** at every move of `debian.snapshot` (systemd-boot-efi-amd64-signed comes from it) and before
  taking a newer systemd-boot by update, on the stick's virtual PC with Secure Boot on: the start, a trial taken, a bad
  trial falling back by the count, the Windows line, the move from grub and the refresh of systemd-boot by update
  (`p223-vmtests` in the pull request). **Re-check** when Debian moves shim to Microsoft's 2023 CA, as THINCLIENT-12.
  **Loud** if systemd-boot does not start a PC during the move (grub goes back, `sdboot=failed`, the journal says so);
  **silent** if systemd-boot changes its order or its count (a trial would not fall back): the virtual test shows it.
- **Retire:** none planned; grub stays for BIOS PCs (P221).
- **Tests:** `tests/test_thinclient_sdboot.py` (with an emulation of systemd-boot's order and count); the virtual-PC
  run is in the pull request.

### THINCLIENT-15 Delta updates rely on squashfs compressing each block as its own zstd frame, and on nginx's byte ranges

- **What and why (P240, owner, 13 December 2026: "yes", to delta updates with the full download as the fall-back):**
  the piece index cuts `filesystem.squashfs` where a compressed block starts, found by the zstd frame marker
  (`28 b5 2f fd`) that squashfs-tools' zstd compressor writes at the start of every block, and by the compressor id in
  the superblock (offset 20). It relies on mksquashfs writing the same compressed bytes for an unchanged file (the same
  options, the build's `SOURCE_DATE_EPOCH`, files in name order), so an unchanged file gives the same pieces in the next
  build. The thin client fetches the missing pieces as single byte ranges (`Range: bytes=a-b`) of the published image,
  which the settings server's nginx answers itself for static files (206 with `Content-Range`).
- **How:** `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcchunks.py`, `stick_manifest.py`,
  `rootfs/usr/local/sbin/thinclient-stick` (`fetch_file`, `delta_download`), `integrations/headscale/settings-nginx.conf`
  (the index's path). Made against squashfs-tools 4.6.1 (trixie) and nginx 1.30.9-alpine (our pin).
- **Upgrade:** **re-check** at every move of `debian.snapshot` that changes squashfs-tools or zstd, and at a change of
  the image's `compression` or block size: `python3 tcchunks.py measure` between the last release and the new build
  (record the share fetched in the release record; a jump towards 100% means the layout no longer repeats). **Re-check**
  at an nginx pin move: a range of an update file answers 206. **Silent** if mksquashfs stops repeating its layout (the
  update still works, it only fetches more: the support report's `this slot's update:` line and the release record
  show it); **loud** if the server stops answering ranges (the journal says "does not answer byte ranges" and the
  full download takes over).
- **Retire:** none planned.
- **Tests:** `tests/test_thinclient_delta.py`; the virtual-PC run is in the pull request.

### THINCLIENT-16 USB Wi-Fi adapters rely on the kernel ignoring their "driver CD" mode and on usb-modeswitch-data's rule

- **What and why (P248, owner, 14 December 2026: "yes", for the next update):** a TP-Link USB Wi-Fi and Bluetooth dongle
  (Realtek 8821CU) showed no Wi-Fi on an old PC. Such adapters first show themselves as a small disk with their Windows
  driver (Realtek: `0bda:1a2b`). We rely on:
  - the kernel's usb-storage list ignoring `0bda:1a2b` (`US_FL_IGNORE_DEVICE`, "otherwise usb_modeswitch may fail to
    switch the device into Wi-Fi mode"; in `drivers/usb/storage/unusual_devs.h` of the 6.12 stable branch at 6.12.121,
    and in the published image's `modules.alias`: `usb:v0BDAp1A2B... usb_storage`);
  - Debian 13's `usb-modeswitch` 2.6.1-4 and `usb-modeswitch-data` 20191128-7: the udev rule for `0bda:1a2b` in
    `40-usb_modeswitch.rules` and its file `usb_modeswitch.d/0bda:1a2b` (`StandardEject=1`; its target IDs name a
    D-Link DWA-171, `2001:331d`, so usb_modeswitch's own success check may log "no target" for other brands, although
    the eject switches them: the adapter comes back with its own Wi-Fi ID, the TP-Link as `0bda:c820`);
  - `rtw88_8821cu` taking `0bda:c820`'s Wi-Fi interface (`usb:v0BDApC820...icFFiscFFipFF`) with
    `rtw88/rtw8821c_fw.bin` (both in the image since before).
  `tcnet.DRIVER_CD` copies the Wi-Fi IDs of that rule file, so the pages and the support report can name an adapter
  that stayed in its driver CD mode.
- **How:** `integrations/thinclient/thinclient.py` (`WIFI_PACKAGES`), `rootfs/usr/local/lib/thinclient/tcnet.py`
  (`DRIVER_CD`, `usb_wifi_without_driver`, `wireless_aliases`), `thinclient-wifi`, `thinclient-enrol`,
  `thinclient-support-report`. No file of usb-modeswitch is changed.
- **Upgrade:** **re-check** at every move of `debian.snapshot` that changes usb-modeswitch, usb-modeswitch-data or the
  kernel: the rule for `0bda:1a2b` is still in `/usr/lib/udev/rules.d/40-usb_modeswitch.rules`, the kernel still
  ignores it (`modules.alias`), and `DRIVER_CD` still matches the rule file's Wi-Fi entries. **Silent** if Debian drops
  the rule (the adapter stays a disk: the Wi-Fi page and the support report then name `0bda:1a2b`, still in its driver
  CD mode).
- **Retire:** none.
- **Tests:** `tests/test_thinclient_wifi.py` (`UsbWifi`), `tests/test_thinclient_enrol.py` (`NoNetwork`),
  `tests/test_thinclient_report.py`; on real hardware, the owner's old PC with the TP-Link dongle (the pull request
  says what was tried).

### THINCLIENT-17 The start-up image takes the slot of the disk the loader started from (live-boot, systemd-boot, GRUB)

- **What and why (P274, owner, 16 December 2026: "Into this update"):** sticks and erase-installed disks share partition
  names, so each start must use only the partitions of the device it started from. It relies on: systemd-boot setting
  the EFI variable `LoaderDevicePartUUID` (the ID of the EFI partition it started from; the Boot Loader Interface);
  GRUB's `probe --part-uuid` and `probe --label` (GRUB 2.12) and its first root on a BIOS PC being the disk the BIOS
  started; the kernel giving a GPT partition's name as `PARTNAME` in its `uevent`; udev making
  `/dev/disk/by-partuuid/` in the start-up image; and live-boot calling `Cmdline_old` and then `Debug` (`0010-debug`)
  in `Live` (`9990-main.sh`) before it looks for its medium with `LIVE_MEDIA`. Our `0032-thinclient-own-device` defines
  `Debug` again (live-boot's body unchanged, after our step), as `0031-thinclient-verify` replaces `Verify_checksums`
  (THINCLIENT-11). The running system relies on live-boot mounting the slot at `/run/live/medium`.
- **How:** `integrations/thinclient/rootfs/usr/lib/live/boot/0032-thinclient-own-device`,
  `rootfs/usr/lib/live/boot/0031-thinclient-verify`, `rootfs/etc/initramfs-tools/hooks/thinclient-verify` (`efivarfs`),
  `templates/stick-grub.cfg`, `build_stick.sh` (the BIOS loader's first menu), `rootfs/usr/local/lib/thinclient/tcown.py`.
- **Upgrade:** **re-check** at every move of `debian.snapshot` that changes live-boot (that `Live` still calls `Debug`
  after `Cmdline_old` and before `find_livefs`, and that `0010-debug`'s body is the one we copy), systemd-boot or GRUB:
  a stick started on an erase-installed virtual PC writes `result=own` with the stick's disk in
  `/run/thinclient-own-device`, on UEFI and on BIOS. **Silent** if it breaks: the start finds the slot by name as
  before (`result=by-name`), so it still starts.
- **Tests:** `tests/test_thinclient_own_device.py`; the virtual PCs in the pull request.

### THINCLIENT-19 The stick's start screen in the start-up image relies on initramfs-tools' script folders and busybox's read

- **What and why (owner, 21 December 2026, "ok"; screens agreed 22 December 2026, Table 5):** "Starting the thin
  client… Press Space for the start menu" shows from the start-up image's first step. It relies on: initramfs-tools
  copying `/etc/initramfs-tools/scripts/init-top/` and `init-bottom/` into the start-up image and running the
  executable ones (`PREREQ`/`prereqs`); busybox (`BUSYBOX=y`) giving the start-up image's `sh` a `read` with `-s`,
  `-n 1` and `-t 1`, and `stty`; initramfs-tools moving `/run` into the running system (the mark
  `/run/thinclient-start-key.space`); and the kernel's keyboard drivers being in the start-up image (`MODULES=netboot`
  carries initramfs-tools' "base" set: i8042, atkbd, the USB host and HID drivers). `0031-thinclient-verify` writes the
  image check's line to `/dev/kmsg` and to a `console=ttyS*` named on the start line instead of `/dev/console`.
- **How:** `integrations/thinclient/rootfs/etc/initramfs-tools/scripts/init-top/thinclient-start-key`,
  `init-bottom/thinclient-start-key`, `rootfs/usr/lib/live/boot/0031-thinclient-verify`, `customize.sh`.
- **Upgrade:** **re-check** at every move of `debian.snapshot` that changes initramfs-tools, busybox or the kernel: a
  stick start on a virtual PC shows the line before the image check, and a Space sent during the check opens the start
  menu. **Silent** if it breaks: the running system's screen still shows the line for `boot_menu.stick_seconds`.
- **Tests:** `tests/test_thinclient_start_key.py` (`FromTheFirstSecond`, with busybox where it is installed).

## Windows client (Electron, Tailscale's library, Windows)

Added 24 December 2026 with P198. Nothing is released yet. We patch no upstream code here; everything below relies on how it
behaves today.

### WINCLIENT-1 The window relies on Electron's switches, its developer interface and some of Chromium's own names

- **What and why** (rewritten 26 December 2026, when Electron replaced CEF): `wc.exe` is Electron's own program with our name, icon and version; our code is `resources\app.asar`. No file of Electron is patched. We rely on:
  - **its switches (fuses)** in `wc.exe`, set by us: no Node mode, no inspect arguments, no `NODE_OPTIONS`, only `app.asar`, its fingerprint checked, cookies encrypted; and the fingerprint's place and form in `wc.exe`
    (resource `Integrity`/`ElectronAsar`);
  - **the developer interface inside the program** (`webContents.debugger`, no port): `Fetch` gives us a server's file before the engine makes it a download, `Page.setInterceptFileChooserDialog` keeps the window for
    choosing a file shut. A page without it is closed. `Target.setAutoAttach` also stops workers, which must be let go;
  - **events and their order:** `before-input-event` before a page hears a key, `system-context-menu` for Alt+Space, `will-frame-navigate`, `will-redirect`, `setWindowOpenHandler`, `did-frame-navigate`;
  - **its internal events `-run-dialog` and `-cancel-dialogs`** (a page's alert and confirm; 29 December 2026): `app/src/boxes.js` answers them in the engine's place, with the same box, because the engine gives a second box at the
    same time no owner and it could lie behind our window. And on Windows giving the front to an open box when another window of ours goes away. Both: the part "boxes" of the window's checks, which fails if either changes. The two events are hidden: Electron does not document them and can
    change or drop them without a word in its notes;
  - **names that are Chromium's:** the switches `host-resolver-rules`, `isolate-origins` and the ones against slowing a hidden window; the features `HardwareMediaKeyHandling`, `DocumentPictureInPictureAPI`, `WebBluetooth`;
    the page features `FileSystemAccess`, `FileSystemAccessLocal`; the environment variables that `weakensUs` clears (`SSLKEYLOGFILE` and others).
  **Worked around, because Electron does not do it:** pages can call this PC and the private network (Chrome's Local Network Access is missing), so outside websites go through our own filter (`app/src/web.js`); a download that is
  refused still writes its first bytes, so files are taken before that; `dns-prefetch` asks for names past a proxy, so `host-resolver-rules` stops it.
- **How:** `integrations/desktop-client/app/src/`, `app/tools/package.py` (switches, fingerprint, name); pinned in `app/electron.lock.json` (45.8.2, Chromium 156.0.8078.159).
- **Upgrade:** **re-check** at every Electron version: `.github/workflows/desktop-client.yml` (unit tests, the window and the full package on GitHub's Windows), then by hand phone sign-in, a print and a download. **With every new Electron, a small one too,
    look at `-run-dialog` and `-cancel-dialogs` again:** compare `lib/browser/api/web-contents.ts` at the new version with `app/src/boxes.js` (what they are given, the buttons, the tick against more boxes and its words). For a new
  main version read Electron's list of breaking changes and look for new switches (fuses) and environment variables. **Silent:** a renamed feature or switch is ignored without an error; the end-to-end checks are the guard. **Loud:** the
  updater's packer refuses a `wc.exe` with other switches or another fingerprint.
- **Retire:** the filter's refusal of private addresses stays even if Electron brings Local Network Access. The two others go when Electron refuses a download without a trace and `dns-prefetch` follows the proxy.
- **Upstream:** not reported yet (P198).
- **Tests:** `integrations/desktop-client/app/tests/unit`, `app/tests/e2e/check.py`, `app/tests/e2e/package.ps1`.

### WINCLIENT-2 Retired 26 December 2026: CEF did not mark downloads as coming from another computer

- **What it was:** Office opens files from outside in its protected view only when Windows' mark (`Zone.Identifier`) is on them. The CEF version we used did not set it, so we did, when a download ended.
- **Why it is gone:** CEF was replaced by Electron, and no file lands on the PC any more: downloads and LocalSend's files go to Drive. Nothing to do at an upgrade. The number is not used again.

### WINCLIENT-3 The node relies on Tailscale's tsnet library with our own control server

- **What and why:** `wc-node.exe` is our program around `tsnet` v1.106.4. We rely on: the sign-in address in the status giving the
  code Headscale expects; the library asking for a new approval by itself when the device was removed or its time ended; our own
  sealed state store; the tags of a peer coming from the control server; and the build tags of the phone's vetted set less
  `ts_omit_health`, without which it cannot say whether it is connected.
- **How:** `integrations/desktop-client/node/`; `mobile-native/pn/tags.txt`; `golang.org/x/net` and `golang.org/x/crypto` are newer
  than Tailscale's own choice, for GO-2026-7051 and GO-2026-7052.
- **Upgrade:** **re-check** together with the phone's node and Headscale: `.github/workflows/wc-node.yml`, then on the test
  network one approval, a removal with a new code, and one LocalSend file each way. **Loud:** a build with the wrong tags is
  refused.
- **Tests:** `node/*_test.go` against Tailscale's own test control server.

### WINCLIENT-4 Setup, updates and phone sign-in rely on Windows 11

- **Also relied on** (25 December 2026): Windows' answer whether the session is locked (`WTSQuerySessionInformation`, session info level 1): only a clear "unlocked" shows a picture. **Re-check:** which file types Windows opens or reads
  when their folder is only shown; a newly known one goes into it (`reachesOut`, `app/src/core.js`).
- **What and why:** no administrator rights: `HKCU\...\Run` for the start with Windows, a per-user entry in the list of installed
  apps, the app id for notifications, DPAPI for the sealed keys, and
  Windows' own window for sign-in with a phone (Windows 11, 23H2 or newer).
- **How:** `integrations/desktop-client/update/internal/wcu/windows.go`, `node/state_windows.go`, `app/src/win.js`.
- **Upgrade:** **re-check** on each yearly Windows version, on a test PC before staff get it: install, start with Windows, a
  notification, phone sign-in, an update, removal. **Silent:** Windows may turn a start entry off (Task Manager, Startup apps).
- **Tests:** `update/tests/e2e.ps1` on GitHub's Windows; phone sign-in by hand only.

### WINCLIENT-5 The approval's key lies in the TPM through Windows' own key store (P198)

- **What and why:** the key that renews a PC's approval cannot be copied away (owner, 25 December 2026). The node makes an ECDSA P-256 key, not exportable, in Windows' "Microsoft Platform Crypto
  Provider"; without a usable chip an Ed25519 key sealed by DPAPI stays.
- **How:** `integrations/desktop-client/node/`, through Windows' CNG calls.
- **Relies on:** that provider's name, a per-user key without administrator rights, and its refusal to export. A cleared chip loses the key: the node then says `no-key`.
- **Upgrade:** **re-check** on each yearly Windows version on a PC with a chip: a new approval shows the chip's kind, a renewal works, and it still does after a restart. **Silent:** a chip Windows no
  longer offers gives the other kind at the next new approval.
- **Tests:** the node's own; **never on a real chip yet.**

### WINCLIENT-6 Two characters from the phone rely on authentik's own calls and Windows' Bluetooth interface (P422)

- **What and why:** the app goes through the flow `computer-signin` by itself, and the node hears the phone's number (1 January 2027).
- **How:** `integrations/desktop-client/app/src/phone.js`, `app/src/preload-desk.js`, `node/nearby/listen_windows.go`.
- **Relies on, authentik (2026.8.7):** `/api/v3/flows/executor/<slug>/` with the step `ak-stage-prompt` (its `fields` with `field_key` and `initial_value`) and `xak-flow-redirect` as the sign of success; `/api/v3/core/users/me/` answering 401 or 403
  to nobody and `user.username` to somebody; the cookie `authentik_csrf` with the header `x-authentik-csrf`; one flow at a time for each browser, so ours ends the page's own question; the sign-in page asking for a passkey by itself, which we hold.
- **Relies on, Windows 11:** `BluetoothLEAdvertisementWatcher` without administrator rights, its functions called by their places in its interfaces.
- **Upgrade:** **re-check** at every authentik version and each yearly Windows version: one sign-in with a real phone, one with a wrong code, and "Show QR" after it. **Loud:** a step of another name reads "Not signed in".
  **Silent:** a sign-in page that asks for the passkey in another way does not show our line.
- **Tests:** `app/tests/unit/phone.test.js`, the part "phone" of `app/tests/e2e/check.py`, `node/phone_test.go`, `node/nearby/`; all with stand-ins, **never with the real authentik or a real phone yet.**

## Headscale (private network control server)

Added 7 December 2026 with P196, against Headscale v0.29.8 (its REST API description, `/swagger/v1/openapiv2.json`,
read from the trial server that day).

### THINCLIENT-14 The personal profile relies on Chromium's policies, swaybar's click events, resolved's stub and nftables' DNAT

- **What and why (P236, owner, 13 December 2026):** a sealed, ephemeral personal Chromium beside the Work kiosk. Against
  the Debian 13 packages chromium (the snapshot's), sway 1.10.1-2 with swaybar, systemd 257 (resolved) and nftables
  1.1.x, it relies on:
  - Chromium's managed policies read from `/etc/chromium/policies/managed` (a read-only bind of the session's own
    folder): `URLBlocklist` and `URLAllowlist` (the company's names; at most 1000 entries, which is why the public
    block list is a DNS filter), `DnsOverHttpsMode` `off` (so lookups go to the filter), `BrowserSignin` 1 (the
    person's own Google sign-in), `ExtensionInstallBlocklist`, `ExtensionInstallAllowlist`, `ExtensionInstallSources`,
    `BlockExternalExtensions`, `PrintingEnabled`, `FullscreenAllowed`, `DownloadRestrictions`,
    `SafeBrowsingProtectionLevel`, `DownloadDirectory`; and the Web Store installing into `--user-data-dir`;
  - (items 177-177c, owner, 28 December 2026, replacing swaybar's i3bar protocol and `bar personal` of 13 December
    2026) wlr-layer-shell on sway's top layer for our red End (`tcpersonal-end`: anchored top and right, no exclusive
    zone, no keyboard; `wp_cursor_shape_v1` for the hand), drawn over the right end of Chromium's tab row; Chromium
    on Wayland drawing its own title bar (client-side decorations) with its tab strip stopping short of its three window
    buttons, whose order and width follow GTK's `gtk-decoration-layout` (`:minimize,maximize,close`, written into the
    session's `.config/gtk-3.0` and `gtk-4.0`); sway's scene order, which draws a full-screen-global window (our lock)
    above the top layer;
  - Chromium's `--load-extension` (with `--disable-features=DisableLoadExtensionCommandLineSwitch`, which the pinned Chromium
    (156) needs; tried 28 December 2026) for our MV3 extension `personal-extension` (its id fixed by the key in its manifest, kept in
    `ExtensionInstallAllowlist` and out of the admin's blocklist): a content script in the page's own world wraps
    `window.open` so a popup opens as a tab (opener kept), and `chrome.tabs.move` moves a stray window's tabs into the
    first;
  - systemd-resolved's stub at 127.0.0.53:53, to which the personal user's lookups are sent before the `nat output`
    chain moves them to the filter at 127.0.0.1:5353; nftables' `meta skuid` in `output` and `nat` chains;
  - systemd's `BindPaths`, `BindReadOnlyPaths`, `InaccessiblePaths`, `ProtectHome=tmpfs`, `MemoryMax` and
    `KillMode=control-group` for the sandbox; `DynamicUser` for the filter.
- **Known limits:** Chromium could add its own resolver path (a future default of DoH or a built-in resolver ignoring
  the policy): the firewall still refuses the company's addresses and every private range, but the block list would be
  bypassed. QUIC (UDP 443) is allowed like TCP 443.
- **How:** `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcpersonal.py` (`policy`, `flags`,
  `firewall_rules`), `rootfs/usr/local/sbin/thinclient-profile-ctl`, `thinclient-personal-dns`,
  `rootfs/etc/systemd/system/thinclient-personal.service`, `thinclient-personal-dns.service`,
  `rootfs/usr/local/lib/thinclient/tcpersonal-end`, `rootfs/usr/share/thinclient/personal-extension/`,
  `rootfs/usr/share/thinclient/sway/config` (`exec ... tcpersonal-end`).
- **Upgrade:** **re-check** at every move of `debian.snapshot` that changes chromium, sway, systemd or nftables, on the
  virtual PC: a blocked name does not open in Personal; the Desk's address and an office address do not open;
  `chrome://policy` lists the policies above with no errors; an extension installs from the Web Store (or the test
  source); with one tab and with 60 tabs, at display scale 1, 1.25 and 1.5, End covers the three window buttons and
  no tab's close mark (`testing/tcend_try.py`, screenshots); End ends the session while every browser process is
  stopped (SIGSTOP); a page's sign-in popup and a payment popup open as tabs and post back to their opener; the lock
  screen covers End. **Silent:** a Chromium whose tab strip ran under the window buttons, or ignored the GTK layout,
  would put End over a tab with no error; a Chromium that dropped `--load-extension` would let popups open as
  windows again (floating over the first, End over them): the screenshots are the only guard. Read Chromium's release notes for policy deprecations
  (`DnsOverHttpsMode`, `BrowserSignin`, the extension policies). **Silent:** a Chromium that ignored
  `DnsOverHttpsMode` would bypass the block list with no error; the virtual-PC check of a blocked name is the only
  guard.
- **Retire:** none.
- **Tests:** `tests/test_thinclient_personal.py` (the policy, the flags, the firewall rule, the DNS filter, End's
  words, size and drawing); the virtual PC in the pull request (`testing/tcend_try.py`, `testing/tcend_pc.py`).

### HEADSCALE-1 The Devices page relies on Headscale's REST API

- **What and why:** administrators see and manage the private network's devices from the Desk (P196; owner,
  7 December 2026). It relies on: `GET /api/v1/node` (`id`, `givenName`, `name`, `user.name`, `tags`,
  `ipAddresses`, `online`, `lastSeen`, `expiry`); `POST /api/v1/auth/register` with `{user, authId}` answering
  `{node}`; `POST /api/v1/node/{id}/tags` with `{tags}`; `POST /api/v1/node/{id}/expire` with the query `expiry`;
  `DELETE /api/v1/node/{id}`; `GET /api/v1/user`; `POST /api/v1/preauthkey` with `{user (id), reusable, ephemeral,
  expiration, aclTags}` answering `{preAuthKey.key}`; an API key as `Authorization: Bearer`. Phones joining (P241,
  built ahead and merged off; the owner decides the switch-on date) also rely on `node.preAuthKey.id` on every node (the person
  behind a phone node); their keys are made by the narrow key service next to Headscale (`preAuthKey.id` in its
  answer, `POST /api/v1/preauthkey/expire`), never by the ERP. Before the first call `GET /version`, open to anyone, must answer `version` and `commit`: without them
  no key is sent and the page says that the server could not be reached (**loud**).
- **How:** `erpnext_drive_integrations/private_network/headscale.py` (calls), `rules.py` (the auth id from a stick's
  code: `hskey-authreq-` plus the code without spaces), `api.py`.
- **Upgrade:** **re-check** at every Headscale upgrade on the test site: list, approve a waiting request, tag, expire,
  remove, make a key (and, once phones join, a phone's join key with its id and its node's `preAuthKey.id`); and read
  the release notes for changes to these paths and fields (Headscale has changed its
  register flow and its tag fields before). **Silent:** a renamed node field empties a column without an error.
- **Tests:** `tests/test_private_network.py` (a fake server with these shapes).
### HEADSCALE-2 The duplicate-connection alert reads Headscale's debug page (P227)

- **What and why:** one node connected from two machines at once means a copied stick in use (owner, 12 December
  2026). Headscale has no API for a node's connections; its debug page `/debug/batcher` on the metrics address
  (`metrics_listen_addr: 127.0.0.1:9090`, inside the container only) lists `Node <id>:\tconnected (<n> connections)`.
  Seen on v0.29.8: a second machine with the same node key gets a second connection beside the first, not a
  replacement; a closed connection drops at once.
- **How:** `integrations/headscale/duplicate_nodes.py` reads the page with `nsenter` into the container's network
  (nothing published) and parses those lines; `headscale nodes list -o json` for the node's name.
- **Upgrade:** **re-check** at every Headscale upgrade on the test control server: two clients with one node's state
  show "2 connections" and the job alerts; the page and its wording are not a stable interface. **Silent:** a changed
  line format gives "0 nodes connected" and no alert, so the job also fails (exit 1) when the page lacks its title.
- **Tests:** `tests/test_headscale_duplicates.py` (the page as v0.29.8 serves it).

### HEADSCALE-3 The thin-client approval service relies on register, tags, expire and reject (P234)

- **What and why:** the admin approves a waiting thin client in the ERP (owner, 13 December 2026) through a small
  service on the Headscale host, because Headscale 0.29.8 has no scoped API keys and the ERP must not hold an admin
  key; and the ERP learns of waiting thin clients from the thin clients themselves, because Headscale 0.29.8 has no
  API that lists waiting requests (its REST paths read on the test server on 13 December 2026). It relies on:
  `POST /api/v1/auth/register` with `{user, authId}` answering `{node}` with `id`, `machineKey` (`mkey:` and 64 hex
  digits), `name`, `givenName`, `tags`; `POST /api/v1/auth/reject` with `{authId}`; `POST /api/v1/node/{id}/tags`
  with `{tags}`; `POST /api/v1/node/{id}/expire` with the query `expiry`; `DELETE /api/v1/node/{id}`; a tagged node
  being owned by `tagged-devices`. And on Tailscale (1.104.4): a client waiting for approval has no node key yet
  (zeros in its status) but keeps its machine key in its state file (`_machinekey`, `privkey:` and 64 hex digits),
  whose public half is what Headscale records as `machineKey`; its status gives the waiting code in `AuthURL`.
- **How:** `integrations/headscale/thinclient_approval.py` (the service) and the thin client's
  `rootfs/usr/local/lib/thinclient/tcwaiting.py` (the machine key's public half and the message to the ERP).
- **Upgrade:** **re-check** at every Headscale or Tailscale upgrade on the test site: a stand-in thin client announced
  and approved through the page and the service, one refused (`auth/reject`), a second device under another machine
  key refused `key_mismatch` and deleted (as in the Headscale README, "Tried on the test VM, 13 December 2026"); and
  look for a new API that lists waiting requests, which would let the service list them itself. **Silent:** a renamed
  field in the register answer (`machineKey`) makes every approval fail `key_mismatch` (loud for people, not for us);
  a change in Tailscale's state file stops the thin clients' messages (the typed code still works).
- **Tests:** `tests/test_thinclient_approval.py` (a fake Headscale with these shapes), the thin client's
  `tests/test_thinclient_waiting.py`; for Windows clients (P198, `/approve-desktopclient`, the same calls with
  `tag:desktopclient`) `tests/test_desktopclient_approval.py`. Not tried with a running Headscale yet: do it with the
  upgrade check above.

### THINCLIENT-18 The hardware clock next to Windows relies on systemd's /etc/adjtime and timesyncd's 11-minute rule

- **What and why (owner, 21 December 2026: "detect and correct time to local in next update"; approach agreed
  22 December 2026):** Windows keeps the PC's hardware clock in local time; a thin client next to it read it as UTC
  (report times about 5.5 hours ahead). Where Windows is present, `thinclient-clock rtc` writes `/etc/adjtime` with
  `LOCAL` before systemd-timesyncd starts and sets the clock itself. We rely on systemd-timesyncd (Debian 13, systemd
  257) reading `/etc/adjtime` at its start (`clock_is_localtime`, `src/timesync/timesyncd.c`) and then keeping the
  kernel's `STA_UNSYNC` set ("In case the RTC runs in local time, never touch the RTC", `manager_adjust_clock` in
  `src/timesync/timesyncd-manager.c`, checked at tag v257 on 22 December 2026), so the kernel's 11-minute copy of the
  system time into the hardware clock never runs and Windows' clock is not changed. We also rely on the kernel's
  `/sys/class/rtc/rtc0/since_epoch` reading the hardware clock's fields as UTC, and on util-linux's `blkid -p`
  giving `PART_ENTRY_TYPE` and `TYPE` without udev's database. No file of systemd is changed; the image has no
  `/etc/adjtime` of its own.
- **How:** `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcclock.py`, `rootfs/usr/local/sbin/thinclient-clock`,
  `thinclient-clock-rtc.service` (before `systemd-timesyncd.service`), `thinclient-clock-net.service`, `customize.sh`.
- **Upgrade:** **re-check** at every move of `debian.snapshot` that changes systemd: timesyncd still logs "All system
  time to RTC updates are disabled" with `LOCAL`, and still sets `STA_UNSYNC` for it. **Silent** if it stops: the
  kernel would write UTC into the hardware clock every 11 minutes and Windows would start with its clock off by the
  zone's offset until it corrects itself.
- **Retire:** none.
- **Tests:** `tests/test_thinclient_clock.py`; on a real PC next to Windows, see the guide `docs/guides/thin-clients.md`,
  section 22.

### THINCLIENT-23 The web sites list from the ERP relies on Chromium's capture policies and its extension API for refused requests, and on LocalSend's port for the nudge (P374)

- **What and why (owner, 23 and 24 December 2026):** the admin keeps the Web window's sites on an ERP page, ticks the
  camera and microphone per site, and sees the addresses a listed site needed and the policy refused. It relies on:
  Chromium's `AudioCaptureAllowed` and `VideoCaptureAllowed` false with `AudioCaptureAllowedUrls` and
  `VideoCaptureAllowedUrls` (patterns `https://[*.]host`) granting the devices to the listed origins with no question and
  refusing every other origin with no question; Chromium on Linux watching its managed policy folder and reading it
  again about 5 seconds after a change (`ConfigDirPolicyLoader` with a `FilePathWatcher`; every 15 minutes in any case),
  with `URLAllowlist`, `URLBlocklist`, `AudioCaptureAllowedUrls` and `VideoCaptureAllowedUrls` applied while it runs
  (`dynamic_refresh: true` in their definitions; read 24 December 2026), also through the sandbox's folder bind; `chrome.webRequest.onErrorOccurred` reporting a subresource the URL filter refused
  with `net::ERR_BLOCKED_BY_ADMINISTRATOR`, with its `tabId` and `initiator`, to an unpacked extension that has the
  `webRequest` permission and `<all_urls>` host access (the extension only reads; it blocks nothing); native messaging
  for the counts (`thinclient-web-bt-host`). On our side, not upstream's: the LocalSend v2 port (UDP 53317) also carries
  our signed nudge, a datagram starting `{"ls_broadcast"` that LocalSend apps do not send; LocalSend apps that receive it
  ignore it as a message that is not theirs (not checked against every LocalSend version: it is sent only to our thin
  clients, by their private-network address). On the systemd side: `DeviceAllow=char-alsa` and `char-video4linux` with
  `SupplementaryGroups=audio video` in the Web browser's unit (opening nothing while `DevicePolicy=closed` lists no
  such device), and `systemctl set-property --runtime ... DeviceAllow=` applying to the running Web browser at once
  (systemd's device controller; a tick reaches an open Web window without a restart).
- **How:** `tcsettings.web_policy`, `web_media_urls`, `web_media_dropin` (`thinclient-web.service.d/media.conf`),
  `rootfs/usr/share/thinclient/web-extension/background.js` (`noteBlocked`) and `manifest.json`, `tclocalsend.py`
  (`nudge_parts`, `NudgeGate`), `thinclient-localsend` (`Datagrams.listen`, `on_nudge`), `thinclient-settings`,
  `thinclient-update-nudge.path`; on the server `integrations/thinclient/settings_publisher.py`.
- **Upgrade:** **re-check** after every Chromium update, on the virtual PC with a test camera: a ticked site gets the
  camera with no question; an unticked site gets no question and no camera; ticking a site while the Web window is
  open gives it the camera within a minute without closing the window, and an address added while the site is open
  loads within a minute; `chrome://policy` shows both lists; a site
  whose page loads a picture from an address not in the list shows that address on the ERP page within two minutes,
  and an address typed by the person does not. **Silent** if Chromium stops reporting refused subresources to
  `webRequest` (the page then shows no blocked addresses; nothing else breaks) or starts asking about capture again.
- **Not tried on a PC yet** (24 December 2026: unit tests only). Upstream issue: none.
- **Workaround to retire:** no.

### HEADSCALE-4 The approval's key of a Windows client, and the relay that asks to view, rest on what Headscale says of a device (P198)

- **What and why:** the approval service keeps the kind and SHA-256 of each Windows client's key beside Headscale's own record of the device (`desktopclient-keys.json`), and refuses another key (`key_changed`).
  For support viewing the client asks its own node who the caller is (`WhoIs`): it must be the support relay's node, by its one tag `tag:support-relay`. The relay finds the device by the control server's name for it and checks its tag the same way.
- **Relies on:** the device's id staying the same for as long as it is registered; `WhoIs` and the list of peers giving a device's tags as the policy's owner set them, and its full name beginning with the name it was approved under.
- **Upgrade:** **re-check** at every Headscale or Tailscale upgrade on the test network: one renewal; one view through the relay; one connection to TCP 5900 from another tag, refused. A changed form of
  the name or the tags is **loud:** nobody can view.
- **Tests:** `tests/test_thinclient_approval.py`, `integrations/support-relay/relay_test.go`, the node's own, with stand-ins. **Not tried with a real control server yet.**

### THINCLIENT-24 Our own build of tpm2-tss 4.1.7 replaces Debian 13's 4.1.3-1.2 in the image

- **What and why (owner, 24 December 2026: "b", build the fixed version ourselves, rebuild the image and test
  again):** Debian 13 ships tpm2-tss 4.1.3-1.2, and upstream published 12 advisories for 4.1.3 and older on 26 October
  and 4 November 2026, three of them high (CVE-2026-73987 in ESAPI session unmarshalling, CVE-2026-73985 and
  CVE-2026-73982 in FAPI), fixed in 4.1.4 and later. Debian has no fixed build for trixie (no trixie-security,
  -updates or -backports upload; checked 24 December 2026). The image carries the libraries for the vault seal
  (systemd's TPM unlock) and for tpm2-tools 5.7-1 (the TPM proof, `tctpm.py`). We build 4.1.7, the newest 4.1.x
  (30 November 2026), with **Debian's own 4.1.3-1.2 packaging unchanged** (all six of its patches apply to 4.1.7 as
  they are; one changelog entry), so the binary package names and sonames stay Debian's and tpm2-tools 5.7-1 and
  systemd use them as they are. Version `4.1.7-0unformat1~deb13`: above Debian's, and says it is ours.
- **How:** `integrations/thinclient/packages/tpm2-tss/build-debs.sh` (in the thin client's pinned trixie container,
  from the image's Debian snapshot): Debian's source of 4.1.3-1.2; upstream's signed tag 4.1.7 (tag object and commit
  pinned, signature by the maintainer key in `upstream-signing-key.asc`, whose fingerprint is in upstream's
  MAINTAINERS.md); the signed release tarball checked against the tag; the source package and the binary packages,
  built as an unprivileged user with the package's unit tests; and an ABI check against Debian's 4.1.3-1.2 binaries
  (every soname and exported symbol kept). The .debs the image uses, the source package and `SHA256SUMS` are in that
  folder; their SHA-256s are pinned in `thinclient.py` (`OWN_DEBS`) and part of the base's key (`tcbase.py`).
  `customize-base.sh` checks each .deb, installs it over the package of the same name, and stops the build when any
  installed package of the source tpm2-tss has another version. Our copy of the publisher's files:
  `deployment/thinclient-tpm2-tss/build-files.json` (read by `tools/upstream_copies.py`). The daily upstream watch
  follows it as `tpm2-tss` (`deployment/upstream-watch.json`): upstream's releases, advisories and licence at the
  version that list pins, and Debian 13's own tpm2-tss (madison: trixie, -security, -updates, -proposed-updates), so
  a Debian version other than 4.1.3-1.2 is reported the day it appears.
- **Upstream version:** tpm2-tss 4.1.7 (tag `4.1.7`, commit `382aa4e3930382f31288aa299833565e351585fb`); Debian
  packaging 4.1.3-1.2 (snapshot 20261221T000000Z).
- **Upgrade:** **re-check**: drop our build when Debian 13 ships 4.1.4 or later (take the entry out of `OWN_DEBS`,
  delete `packages/tpm2-tss/`, keep the record here). Until then, at every image build: read upstream's 4.1.x
  advisories and releases; a newer 4.1.x with a security fix means running `build-debs.sh` again with the new tag pins
  and updating `OWN_DEBS`. A change to the image's Debian snapshot needs no rebuild (the libraries are built against
  trixie and only need what trixie keeps), but its `packages.txt` must still show our version for every libtss2
  package.
- **Test:** `packages.txt` of the built image lists `4.1.7-0unformat1~deb13` for every `libtss2-*` package (the build
  stops otherwise); the quick check and the full round's TPM cases (the vault seal on a software TPM, the TPM proof's
  `tpm2_*` calls). On a real PC: a start that unseals the vault, and a TPM proof against the approval service.
- **Upstream issue:** none (we use upstream's own release; the request for a Debian 13 update is Debian's to answer,
  not posted).
- **Workaround to retire:** yes, when Debian 13 has tpm2-tss 4.1.4 or later, or a trixie security update that carries
  the fixes (Debian often backports them into 4.1.3; the watch reports any new version and its reason says which).

## FusionPBX and FreeSWITCH (office phone system)

### PBX-1 FusionPBX's installer, pinned and changed on the VM (P167)

- **What and why:** FusionPBX has no official image; its official installer sets up the VM. We pin it and every
  source it clones, and close what it opens: `integrations/pbx/install.sh` sets the installer's options from
  `integrations/pbx/pbx-lock.json`, adds a checkout of our pinned commit after each of its `git clone` lines
  (FusionPBX, FreeSWITCH, libks, sofia-sip, spandsp), makes the administrator's password itself (root-only file,
  never printed; the installer prints it), removes SNMP (started with the community "public"), and replaces the
  installer's firewall (SIP, call audio and the admin page open to anyone) with `pbx-firewall.sh` (office network
  and tailnet only); `harden.sh` also replaces the event socket's well-known
  password "ClueCon" and makes FusionPBX's settings file (database password) 640 instead of world-readable.
- **How:** `integrations/pbx/install.sh`, `harden.sh`, `pbx-firewall.sh` (README "Our changes to the installer"),
  `tests/test_pbx.py`.
- **Upgrade:** **re-apply** at every new installer commit: the script stops when a clone or checkout line it
  changes differs from the reviewed one (**loud**). Re-check that the installer has not added a new open port or
  service (**silent**: compare its `iptables.sh` and `install.sh`).
- **Upstream:** none yet. A pinned-version option in the installer would retire most of this.

### PBX-2 Sign-in through authentik with FusionPBX's OpenID Connect app (P167)

- **What and why:** people sign in to the admin page through single sign-on; the local `admin` stays as the
  backup door. Uses FusionPBX's OpenID Connect app (pinned commit) with its generic plugin, named "microsoft"
  (`integrations/pbx/enable_sso.sh`); a test client made by `authentik_test_client.py`. It relies on the app's
  settings names (`open_id` category, `microsoft_*`), the discovery document, and a FusionPBX user with the same
  e-mail address; groups are not mapped. Known limits: no PKCE or nonce, the ID token's signature is not checked
  (the token comes over a direct TLS connection), sign-out does not end the sign-in service's session, and the
  button reads "Sign in with Microsoft". Results: `integrations/pbx/README.md`, "Trial results".
- **Upgrade:** **re-check** sign-in, the group-to-role mapping and sign-out at every FusionPBX upgrade (**silent**).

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

### PROXY-8 The private network's control server at its own name (P29)

- **What and why:** one router for the vpn host on the public https entry point, forwarding to Headscale on the
  host's private-network address (`HEADSCALE_BIND`, port 8085). Public because phones and thin clients make their
  first join over the internet; what a node may reach is Headscale's policy.
  `deployment/config/proxy/cloud-headscale.yaml`, rendered by `integrations/headscale/render.py` (host, address,
  certificate resolver from the profile).
- **Also (P194, 7 December 2026):** with the profile's `settings_port`, a second router on the same host for
  `/thinclient/settings/` only (priority 1000, above the Headscale router), forwarding to the read-only nginx of
  `integrations/headscale/settings.compose.yml` on port 8086. Since 9 December 2026 (owner) the same router also
  takes `/thinclient/updates/`, the sticks' signed updates served by that nginx.
- **Relies on:** Traefik passing the Tailscale control protocol's upgrade requests (`/ts2021`) and long-lived
  connections through unchanged (checked on the test host through two proxies, 7 December 2026).
- **Upgrade:** **re-check** on a Traefik or Coolify upgrade: `https://<vpn host>/health` answers 200 and a node can
  join. **Re-apply** (reinstall the file) if Coolify resets the proxy's dynamic configuration.

### PROXY-7 A person's page visit to an application's own address goes to the Desk (P112)

- **What and why:** applications are used inside the Desk only. For Drive, the DMS, Mail and the
  business system's own pages, a router with a higher priority than the application's matches
  `Method(GET) && Header(Sec-Fetch-Dest, document)` on a list of page addresses and answers with a
  redirect to `https://<desk>/place_holder#<application>:<path>` (every page of the chat screen, P198; `redirectRegex`,
  `noop@internal`). Inside the Desk a browser sends `Sec-Fetch-Dest: iframe`, so the frames are not
  touched; programs send no such header.
- **How:** `tools/prepare_ingress.py` (`DESK_ONLY`, `desk_only_rule`), profile key `apps_only_inside_desk`
  (default on), for the test site; on production the same routers in `deployment/production/drive.traefik.yaml`,
  `dms.traefik.yaml`, `mail.traefik.yaml` and, for Chat, the switch file `chat-desk-only.traefik.yaml` (8 December 2026: until then the rule was on test only). Production's
  business-system pages (`/desk`, `/insights` opened on their own) are not covered yet: the ERP's production route is
  not a repository file.
- **Relies on:** Traefik v3's `Header` and `PathRegexp` matchers; browsers sending
  `Sec-Fetch-Dest` (all current ones do); each application's page addresses as listed there
  (ownCloud Web 12.5.0, Paperless-ngx 3.4.2, Bulwark Webmail 1.21.2, Frappe 16).
- **Upgrade:** **re-check** after an upgrade of any of the four applications: a new page address
  that is not listed opens on its own (the rule fails open); an address that became an interface
  for programs must be taken off the list. Check a public share link, a sync client and webmail's
  pop-out window.
- **Tests:** `tests/test_desk_top_bar.py` (`OnlyInsideTheDesk`);
  `tests/test_rebuild_templates.py::test_production_routes_keep_applications_inside_the_desk_like_the_test_routes`.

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

### THINCLIENT-25 The name over the Web window relies on sway's wlr-layer-shell overlay layer and an empty input region

- **What and why (owner, 27 December 2026: "yes, add the name on the screen"; the Web window part of it the same
  evening):** the name and the time are drawn over the thin client's Web window in a layer of our own, never inside a
  page: one wlr-layer-shell surface (`zwlr_layer_shell_v1`) on the overlay layer, which sway draws above every window,
  full-screen ones included; its input region is empty (`wl_surface.set_input_region` with a region nothing was added
  to), so sway gives every click, scroll and touch to the window under it; keyboard interactivity none. We rely on sway
  not offering layer-shell or screen capture to the Web browser's sandboxed socket (`tcwayland.py`, sway's
  `filter_global`).
- **How:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-web-mark` (the Wayland client, the standard
  library only), started by `thinclient-web-ctl`; `tcmark.py` reads the image's DejaVu Sans Bold (fonts-dejavu-core)
  itself. Guide: `docs/guides/thin-client-web.md`, section 7.
- **Upstream version:** sway 1.10.1 (Debian 13), wlr-layer-shell-unstable-v1 as wlroots 0.18 serves it.
- **Upgrade:** **re-check** at every sway or wlroots upgrade: the overlay layer still above full-screen windows, an
  empty input region still lets clicks through, and layer-shell still hidden from a security-context socket.
- **Test:** `tests/test_thinclient_web_mark.py` (the requests at the wire). On a thin client: the line over the Web
  window and a full-screen video in it; a click on a link under the line opens it; typing in a site's field works; the
  line goes with another app, the lock and the sign-out.
- **Upstream issue:** none (documented behaviour).
- **Workaround to retire:** no.

### THINCLIENT-27 ALSA's "default" made shared (dmix and dsnoop) on every card, and the SOF laptops' microphone chosen by us

- **What and why (28 December 2026):** the image runs no sound server; ALSA's own definitions make "default" shared only
  for cards it knows (HDA-Intel, USB-Audio) and leave it the bare device for the rest, among them Intel's SOF audio DSP
  (`sof-hda-dsp`), where only one stream could play ("Device or resource busy"). We override `pcm.default` for card 0:
  dmix (playing; group `audio`, mode 0660) and dsnoop (recording; a memory per user, mode 0600, no group), and replace
  the recording device with the built-in
  microphones ("DMIC Raw", device 6, as `alsa-ucm-conf`'s `ucm2/Intel/sof-hda-dsp/HiFi.conf` names it) while no
  microphone is in a jack. We rely on alsa-lib's dmix and dsnoop sharing their state between users of one group (SysV
  shared memory and semaphores with `ipc_gid`, `ipc_perm`; for recording `ipc_key_add_uid`, one memory per user), on
  its `@hooks` load of `/etc/asound.conf` skipping a
  missing file (the link before `thinclient-sound` wrote it), and on the SOF topology's device and control names
  (`Dmic0`, or `PGA10.0 10 Master` with older firmware).
- **How:** `integrations/thinclient/rootfs/etc/alsa/conf.d/60-thinclient-shared.conf`; the link `/etc/asound.conf` ->
  `/run/thinclient-sound/asound.conf` (`customize.sh`); `tcsound.py` (`Share`; `clear_ipc_orphans` at every kiosk
  start, relying on the kernel's attach count in `/proc/sysvipc/shm`). Guide: `docs/guides/thin-clients.md`,
  section 23.
- **Upstream version:** alsa-lib 1.2.14 (Debian 13, `libasound2t64`), SOF firmware and topologies of
  `firmware-sof-signed` 2025.01-1, kernel 6.12 (Debian 13).
- **Upgrade:** **re-check** at every alsa-lib, kernel or `firmware-sof-signed` upgrade: two programs and two users play
  at once, recording works next to playing, a second user's recording is refused while one records, the DMIC
  device's name and number on an SOF laptop.
- **Test:** `tests/test_thinclient_sound.py` (`SharedSound`). In a virtual PC (Intel HD Audio): two users and two
  streams play at once; one user's streams record at once, another user's recording is refused meanwhile. On an SOF
  laptop: the speaker, the headphones, the built-in microphones, a headset.
- **Upstream issue:** none (documented configuration).
- **Workaround to retire:** when a sound server comes (with screen sharing, P140), this file goes and the server's UCM
  handling takes over.
