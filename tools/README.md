# Tools

Every tool belongs to one module (modules.json). Tools stay in this directory so the
paths used by running servers (for example the production snapshot export and the test
refresh worker) do not change; this index groups them by module.

## Reboot resilience (`deployment`)

- `host_check.py` — Post-boot check, crash-loop watch and tailnet wait for a Docker host (P57); the office editor's registration with Drive: five-minute check with one repair, the `editor-restart` step after any Drive restart, and the check account setup (P80).
- `render_host_checks.py` — Render its config, systemd units and the Docker start-after-Tailscale drop-in from the private profile.

## Admin alert inbox (`admin-alerts`)

- `send_alert.py` — Send one alert (or its resolve) to the ERP alert inbox, or wrap a check (`run -- COMMAND`) so its result opens or resolves an alert; mails critical alerts directly when ERP is unreachable (P72, P53).
- `alert_watch_host.py` — Host side of the phone alert watch (P351): runs its check in the ERP stack's own backend container (compose project and service labels, exactly one), once it has been up 10 minutes, and prints only the check's word or one fixed ERROR line.

## Upstream watch (`deployment`)

- `open_source.py` — One list of every open-source project we use, borrow from or evaluate; renders the README acknowledgements and `docs/open-source.md` and checks them against the upstream watch and `modules.json` (P35).
- `upstream_posts.py` — The list of our posts on other projects and a read-only check for replies, state changes and unlisted posts; `check --gh --record` at every session start (P35).
- `upstream_watch.py` — Daily digest of new releases, security advisories, end of life and licence changes for every pinned component, from public sources only; never upgrades anything (P62). Every finding that asks for action needs a decision in `docs/upstream-findings.json` within `decide_within_days` (7 by default), or it is an alert (P130, [SOP](../docs/sop/upstream-findings-decisions.md)). A licence change to one not in `deployment/licence-policy.json` is an urgent **hold**: stay on our version and part ways (P124, [SOP](../docs/sop/upstream-licence-change.md)).
- `truenas_versions.py` — What the TrueNAS server really runs: its version and update state and every app's installed and latest version, read over its websocket API with a read-only key and a pinned certificate; the watch uses these instead of hand-typed versions (P130).
- `upstream_copies.py` — Our own copy of exactly what we pin (images by digest, sources at the pinned commit with their licence files, the ERP build's release files), every byte checked, in a content-addressed store synced to RustFS and pushed to a private registry; never changes a pin (P124, `deployment/upstream-copies.service.example`, [restore SOP](../docs/sop/upstream-copies-restore.md)).

## Drive (ownCloud Infinite Scale) adapters (`drive`)

- `prepare_native_drive_clients.py` — Populate private fresh-identity inputs from pinned official native defaults.

## Mail (Stalwart and Bulwark Webmail) (`mail`)

- `prepare_mail.py` — Prepare pinned upstream Mail plus the selected overlay and corresponding source; stops when the upstream files differ from the overlay's recorded base (P91).
- `refresh_webmail_overlay_base.py` — Move the webmail overlay to a new upstream commit: lists the files to merge, then records the new base (P91).

## Drive to DMS document worker (`document-worker`)

- `enroll_worker.py` — Enroll revocable, owner-scoped TEST/production document worker credentials.
- `retarget_worker.py` — Retarget only worker-generated links after a TEST data refresh.

## authentik identity configuration (`authentik-identity`)

- `authentik_blueprint.py` — Render the retained native authentik graph, without exporting any users/keys.

## ONLYOFFICE editor (`onlyoffice-editor`)

- `editor_safety.py` — Editor file safety (P61): list and rescue parked edits, unstick a document, tell whether a file is open before the editor is replaced, and a five-minute watch for failed saves, disk and cache; never deletes a document.
- `refresh_editor_original.py` — On an image change, copy the new image's own start page to `editor-wopi.original.ejs` without starting it, and record image and checksum in `integrations/onlyoffice/upstream.json` (P91).

## Reproducible build and deployment (`deployment`)

- `build_erp_core.py` — Build the prepared public ERP core with the pinned official apps_json input.
- `check_erp_mail.py` — After-release check (P261): every ERP role that sends mail reaches the outgoing mail server (`release_checks.outgoing_mail`, no message sent); exit 1 when a role fails or is missing.
- `check_repository.py` — Offline syntax, schema, import (P68: imports of our own modules and names must exist) and publication checks; refuses the private work list's numbers in every text file and file name (the phone app's own row labels excepted). Never reads a live site.
- `check_update_list.py` — One published update list of the Windows client (`updates.list`): whether a step of its chain was signed before the owner's phone counted, which every PC refuses (P198). Reads that file only; prints no key and no name.
- `check_decisions_documented.py` — Every decision written down (P161; the owner's working agreements, 1 December 2026). In CI on every push and pull request, forks included. A pull request fails when:
  - a decision-log entry it adds or changes has no Where line naming an SOP (`docs/sop/`) or a guide (`docs/guides/`), and does not say "no manual step: <reason>";
  - a named SOP or guide does not exist;
  - an SOP or guide it changes holds an open point ("Open:", "Still open") without a P item;
  - it changes behaviour (code, doctypes, hooks, settings or deployment files under `erpnext_drive_integrations/`, `integrations/`, `deployment/`; not Markdown or tests) and no SOP or guide, unless its description has a line "No doc change: <reason>".

  On a push it checks the entries dated from `START_DATE` on. `--all` lists every entry that still names no SOP or guide, and every open point without a P item: P162's work list. It never fails. When P162 is done, `START_DATE` moves to the project's first day, and from then on the whole log is checked.
- `coolify_native.py` — Register a prepared Compose service through local Coolify's native models.
- `initialize_erp.py` — Initialize one empty ERP site using the pinned native installer.
- `migrate_asset_references.py` — Rewrite retired addon asset prefixes in system settings, never business text.
- `prepare_auth_bridge.py` — Render a source-IP-limited forward-auth bridge on an existing SSO host (one or more public test addresses; optional separate private-entry-point router).
- `sso_proxy_trust.py` — On the SSO host, trust forwarded headers on the private (tailnet) entry point used by the test sign-in bridge, from exact addresses only (normally the test VM; `prepare_auth_bridge.py --print-forwarded-trust`), so the sign-in gateway returns to the requested page (P65). Writes the proxy compose file and Coolify's saved proxy configuration; never touches public entry points; the proxy restart is a separate step.
- `prepare_test_relay.py` — Render a pass-through relay (SNI, PROXY protocol, port 80) for the six test hostnames on another Traefik host, for a test host without a public address.
- `coolify_proxy_http3.py` — Switch HTTP/3 off on a relay host's Coolify proxy (saved configuration and compose file).
- `coolify_proxy_tls_resolver.py` — Add the TLS-ALPN Let's Encrypt resolver (`letsencrypt-tls`) to a relay host's Coolify proxy, for the relayed test names (P11); `--restart`, `--check`.
- `coolify_proxy_hosts.py` — Persist the proxy's workspace network/aliases and optional private (tailnet) host pins in Coolify's saved proxy configuration and compose file.
- `prepare_erp_image.py` — Prepare an ERP build entirely from pinned public sources, with no private image; every change to frappe_docker's Containerfile must find its upstream line exactly once (P91).
- `prepare_ingress.py` — Render complete workspace ingress for a controller's existing Traefik proxy.
- `prepare_runtime.py` — Prepare portable native service mounts/configuration from a Git checkout.
- `promotion_plan.py` — List the stacks, steps, live settings and restarts a change reaches, and what test cannot cover (P59).
- `erp_image_record.py` — Build once, release what was tested (P306): records an ERP image's digest, commit, site and time when it is built, and refuses (exit 1) any other image in the release step.
- `drift_check.py` — Read-only check on production that every stack runs what `main` says, that the mounted runtime files equal main or their deployment record (P99), and that served pages match (P59).
- `runtime_mounts.py` — Which runtime mount is made from which repository file; the record of what was mounted, and `record` for a one-file promotion (P99).
- `render_runtime.py` — Render public deployment URLs into a build tree; never edit the Git checkout.
- `run_unit_tests.py` — Run mock-based rules/security suites in separate processes, without a live site. Names every skipped test; in CI a skip that is not in `tests/allowed-skips.txt` fails (P312).
- `test_host_aliases.py` — Resolve this test host's own HTTPS services locally, retaining TLS checks.
- `verify_erp_assets.py` — Read-only native-bench asset manifest/hook check; run inside the ERP image.

## Permanent test site and one-way refresh (`test-refresh`)

- `activate_test_refresh.py` — Enable the test-only button/timer after a verified production snapshot restore.
- `export_snapshot.py` — Restricted production -> test data export. There is no restore/import path.
- `prepare_test_profiles.py` — Derive root-private test refresh/bootstrap profiles from native receipts. `erp_site_settings` in the private profile sets the test site's own portal look (allow list: `cloud_portal_hide_entity_name`, `cloud_portal_logo_height`, `cloud_portal_logo_position`, `cloud_portal_clean_root_address`).
- `rehearse_empty_test.py` — Rehearse four-app restore ONLY on a fresh test without business documents.
- `restore_test_data.py` — Restore a verified four-app data snapshot into one explicit TEST runtime.
- `snapshot_archive.py` — Validate data-only refresh archives before touching any test service.
- `test_egress.py` — Restrict the isolated test workspace to local apps and its existing SSO.
- `test_refresh_worker.py` — Consume fixed test refresh requests; all privileged configuration is host-only.
- `verify_test_collaboration.py` — Activate and verify native test Drive office registration after cold restore.
- `verify_test_processing.py` — Create one synthetic personal PDF on test and verify Drive -> DMS processing.
- `verify_test_queues.py` — Run a timestamp-only job through each test ERP queue, without business writes.

Development of these tools is assisted by AI agents (Anthropic's Claude); see AGENTS.md.
