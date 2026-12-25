# Building and deploying the stacks

How every application we run is built from this repository and pinned public sources, rendered with a private
profile, and registered as a Coolify stack, so that any server can be rebuilt from Git alone.

## 1. What it is for, and who uses it

Production and the test site run only what this repository and its pinned upstreams produce. No server holds a
hand-made service, a copied image or an edited file that Git cannot reproduce.

- **Operator** (a person or an agent with server access): builds, renders, registers and deploys.
- **Owner:** gives the go for production and keeps the private profiles' secrets in the password manager.
- **Developer** (a contributor): works on a branch or fork; deploys to the test site only (see
  [the test site](operations-test-site.md)).

## 2. Setting it up from scratch

Follow `docs/deployment.md` and `docs/test-rebuild-runbook.md` for the exact commands. In order:

1. **A Linux Docker host with Coolify**, administered only over the private network (tailnet). Turn **off**
   Coolify's forced nightly Docker cleanup (Server, Docker cleanup); keep the threshold cleanup (80 percent disk).
2. **Pin the proxy:** apply `deployment/coolify-proxy.json` with `tools/coolify_proxy_image.py --restart`
   (Traefik by tag and digest, not Coolify's moving tag).
3. **Private profile** outside the checkout, from `deployment/runtime.example.json` (test:
   `deployment/test-runtime.example.json`): domain, host names, branding files, feature switches, secrets as file
   references. Required non-generated secrets fail closed.
4. **ERP core image:** `tools/prepare_erp_image.py` then `tools/build_erp_core.py` (frappe_docker and the nine apps
   at the commits in `deployment/upstream-lock.json`, the builder and base image in `deployment/build-lock.json`).
5. **Render the runtime** outside the checkout: `tools/prepare_runtime.py --profile PROFILE --output RUNTIME`. It
   writes the stack definitions, the rendered tree, stable instance secrets and `mount-record.json`.
6. **ERP add-on image:** build `deployment/erp/Dockerfile.addon` with the core image as `ERP_BASE_IMAGE` and
   `RUNTIME/rendered` as the build context (the Dockerfile stays in the checkout). Tag it with the commit.
7. **Mail image:** `tools/prepare_mail.py`, then its pinned upstream Dockerfile. The office editor needs no build
   (a digest-pinned image).
8. **Register each stack** with `tools/coolify_native.py` (one Coolify project per application; one receipt per
   service, kept private; a re-registration returns the same service ID).
9. **Ingress:** `tools/prepare_ingress.py` for the routes; sign-in bridges with `tools/prepare_auth_bridge.py`.
10. **First ERP site:** `tools/initialize_erp.py` (refuses an existing site), then migrate.
11. **Host checks:** install the boot check, restart watch, network check and editor check
    (`docs/production-moves.md`, "Installing the host checks"); install the alert sender first (see
    [monitoring and alerts](operations-monitoring-and-alerts.md)).
12. **Check at the end:** `tools/check_repository.py` and `tools/run_unit_tests.py` pass on the commit; every stack
    answers; reboot the host once and run the after-reboot checklist.

## 3. The workflow

**A normal code release** (after the test site validated the branch and the owner merged it):

1. Fetch the chosen commit from `main`; never pull source into a running container.
2. Render the runtime and build an immutable image tagged with the commit. Record it right after its checks pass:
   `tools/erp_image_record.py record` (the image's digest, the commit, the site, the time, the core image and the
   Dockerfile). The test site's build writes `tested-image.json`, the production preparation `release-image.json`.
3. Pause and drain processing, back up, archive container logs (`tools/archive_container_logs.py`), migrate.
4. Before any role is switched, `tools/erp_image_record.py verify --record release-image.json --tested
   tested-image.json` must pass: it refuses an image rebuilt or retagged since it was recorded, one of another
   commit than the tested one (a commit with the same files counts as the same), or one built from another
   Dockerfile. A missing image or record is a refusal.
5. Deploy the **same image to every ERP role** (web, websocket, workers, scheduler); the frontend serves assets from
   that same release.
6. Run the release steps in [release and promotion](operations-release-and-promotion.md).

**Moving a hand-made service onto the repository build** (`docs/production-moves.md`): private profile with
`existing_volumes`, `existing_mounts`, `extra_networks` and production-only bindings; carry every setting from the
**running** containers; a file route instead of container labels; a dated rollback folder; register, stop the old
containers (nothing deleted), start the new stack; verify pages, sign-in and protocols; repoint backups and the test
export; delete the old service with Coolify's own delete only after the owner confirms.

**After any restart of Drive's oCIS**, run the `editor-restart` step of the host check, so the office editor
registers again.

**Exceptions:**
- A patch to an upstream file no longer finds its line: the build stops. Fix the patch on a branch; never loosen it.
- The core image was deleted: rebuild it (about 20 minutes) before the ERP release.
- A recreated Coolify proxy loses the networks Coolify attached: use `tools/coolify_proxy_http3.py --restart` or
  reattach them; never a bare force-recreate on production.

## 4. The rules (logic)

- **Production is built from the repository; later updates recreate only the app containers and reuse the data
  volumes.** Decision log, 18 November 2026, "Production ERP built from the repository (P37)": reproducible from Git,
  the same code as on test, about two minutes of downtime.
- **Every service set up by hand is moved onto the repository build.** Decision log, `docs/production-moves.md`
  (November 2026): a hand-made service drifts, and a Coolify redeploy can silently restore old settings.
- **Never develop on production, deploy uncommitted changes or copy hand patches.** Owner, 17 November 2026 (project
  principles in `AGENTS.md`).
- **A change made by hand outside the repository is lost at the next build, so it goes into the source.** Decision
  log, 20 November 2026, "No 'All apps' item in the app sidebars".
- **A reboot brings everything back by itself.** Decision log, 20 November 2026, "A reboot must bring everything back
  by itself (P57)", after the editor bridge crash-looped 181 times. Amended 26 November 2026 (owner): the boot check
  also starts, once, every container that ran before the reboot and mails the admin ("After a reboot every container
  that ran before must run again; the admin is mailed (P57)").
- **A changed shutdown time needs the container recreated.** Found in the test drill, 21 November 2026 (public #7,
  P57): a database's or Redis' `stop_grace_period` applies only after that container is recreated, so a promotion
  that changes it recreates those containers at the quiet moment (SOP `production-release.md`, step 7).
- **The installed host-check program is checked after every install.** Found in the retest, 28 November 2026
  (public #76, P80): an older copy without the editor commands had replaced it unnoticed. The SOP
  `host-checks-install.md` now checks every command and each timer's first run.
- **Keep logs and images across releases:** archive container logs before every recreate (root-only, compressed,
  30 days); no forced nightly image cleanup. Decision log, 26 November 2026, "Keep logs and images across releases
  (P59)": a recreate deleted the logs of a failed save, and the cleanup deleted the core image three times.
- **The proxy runs a pinned Traefik image.** Decision log, 26 November 2026, "Coolify's proxy runs a pinned Traefik
  image: 3.7.20 (P90)": a moving tag made the running version depend on the last pull, and 3.7.19 had a high
  advisory.
- **Build once, release what was tested (P306).** Owner, 20 December 2026: "go, set up 1 and 2 for erp build".
  The Insights frontend is patched and built in a layer above our app's files, so a change to our app reuses it from
  the build cache; the built image is recorded and the release refuses any other. Decision log, 20 December 2026,
  "ERP image: Insights built before our app; the release refuses an image other than the recorded one (P306)". The
  test image and the production image still differ (each carries its site's rendered names and is built on its own
  core), so the check ties production to the tested commit and Dockerfile and to the one image built in its
  preparation.
- **Infrastructure images are pinned by version and digest.** Owner, 26 November 2026 (working agreements, release
  rule).
- **A patch on an upstream file must match exactly once, and a replaced file is tied to its upstream checksum.**
  Decision log, 26 November 2026, "Upgrade checks fail loudly on a changed upstream file, image or commit (P91)".
- **Every public name has its own certificate; no copied wildcard.** Decision log, "Every public name has its own
  certificate; no copied wildcard (P11)": the copied wildcard had no renewal.
- **Tests import the real module under test; the repository check resolves our own imports.** Decision log,
  22 November 2026, "Tests import the real module under test" (P64, P68), after a fake copy hid a broken import.
- **The ERP web server clears `X-Forwarded-SSL` and `X-Forwarded-Protocol`; upstream's
  `TRUST_UPSTREAM_FORWARDED_PROTO` is switched on at the next frappe_docker bump.** Decision log, 26 November 2026,
  "The ERP web server clears two forwarded headers now … (P98)" (owner: the recommended options): a browser's copy of
  those headers reached Gunicorn. No manual step; the bump is an upgrade step in register entry BUILD-2, walked by the
  [upgrade checklist](../sop/upgrade-checklist.md).

## 5. In the code

| Part | Where |
|:--|:--|
| Pins | `deployment/upstream-lock.json`, `deployment/build-lock.json`, `deployment/native-clients-lock.json`, `deployment/coolify-proxy.json`, `deployment/python-constraints.txt` |
| Build | `tools/prepare_erp_image.py`, `tools/build_erp_core.py`, `deployment/erp/Dockerfile.addon`, `tools/prepare_mail.py`, `tools/erp_image_record.py` (record and verify the built image, P306) |
| Render | `tools/prepare_runtime.py` (`NETWORK_PEERS` keeps the editor bridge on every network oCIS is on), `tools/render_runtime.py`, `tools/runtime_mounts.py` |
| Register and route | `tools/coolify_native.py`, `tools/prepare_ingress.py`, `tools/prepare_auth_bridge.py`, `deployment/production/*.traefik.yaml`, `deployment/stacks/*.compose.json` |
| First site | `tools/initialize_erp.py`, `tools/verify_erp_assets.py`, `tools/migrate_asset_references.py` |
| Host checks | `tools/host_check.py` (`boot`, `watch`, `network`, `editor`, `editor-restart`, `editor-setup`), `tools/render_host_checks.py`, `deployment/host-checks.example.json` |
| Logs | `tools/archive_container_logs.py` |
| Checks | `tools/check_repository.py`, `tools/run_unit_tests.py`, `.github/workflows/check.yml` ("Offline checks", on every push and pull request; a new push cancels the superseded run; `native-app` builds only when a file under `mobile-native/` or the workflow changed, never on a description edit, and keeps Gradle's downloads and Robolectric's pinned Android jars between runs (every run reads the kept copies, only a push to main saves them); a skipped test in `run_unit_tests.py` or `checkAll` fails unless `tests/allowed-skips.txt` or `mobile-native/allowed-skips.txt` names it with a reason, P312) |
| Map of the code (P390) | `tools/build_code_atlas.py`, a developer's tool run by hand on one's own computer, in a Python environment of its own with `tools/code_atlas_requirements.txt`. It writes `CODE_ATLAS.html` (open it in a browser) and `atlas.json` to `.build/code-atlas/`, which git ignores. The generated map holds facts about guards and tests: keep it on your own computer and do not share it. **Rule:** make the map again after every merge into `main`, with `python tools/build_code_atlas.py`; the line at the top of the page names the commit it was made from, with that commit's date and time, and `--check` says whether the map still fits. The map is never committed, attached or uploaded. Run it only on a checkout you trust: it imports `hooks.py` with the hook files, `custom_hr/contract.py` and `tests/test_module_manifest.py` from it. It shows which app call reaches which server function, record, role, phone storage and test. `tests/test_atlas_parity.py` runs with the offline checks: it fails when the app names a call the server does not have, and when `tests/endpoint_classes.txt` (the names of the server functions that do not stand in the app's source) is not up to date |

**Settings** (private profile; defaults in code):

| Setting | Default | Range or values | Who changes it |
|:--|:--|:--|:--|
| Coolify threshold cleanup | 80 % disk | Coolify setting | operator, owner's go |
| Database stop grace | 60 s (Redis 30 s) | stack files | via pull request |
| `host_checks.containers`, `tcp`, `ignore_prefixes`, `check_bridge` | none; `check_bridge` true where the profile has Drive | profile | operator |
| `host_checks.alert` (`smtp_host`, `address`, port, security, sender, `to`) | off | profile; password in a root-only file | operator |
| `erp_mail_host` (the mail server's name the ERP sends to; production renders with the ERP refuse to go on without a private route for it on every mail role in `production_bindings`, P261) | the setting `CI_IDENTITY_SERVER_AUTHENTIK_EMAIL__HOST` | a host name; the route's address private, not loopback | operator |
| Boot check after Docker start | starts missing containers once after 1 minute | code | via pull request |
| Restart watch | every 5 minutes | timer | via pull request |
| Network check | every 2 minutes | timer | via pull request |
| Editor check | every 5 minutes; one repair, not again within 30 minutes | timer, code | via pull request |

## 6. SOPs and related guides

- SOPs: [production release](../sop/production-release.md), [alerts and daily checks](../sop/admin-alerts-and-daily-checks.md).
  [Moving a hand-made service](../sop/move-hand-made-service.md) (G5), [the planned reboot](../sop/planned-reboot.md)
  (G6), [installing the host checks](../sop/host-checks-install.md) (G7), [test-site
  deployment](../sop/test-site-deployment.md) (G8); the commands are in `docs/production-moves.md` and
  `docs/test-rebuild-runbook.md`.
- Guides: [release and promotion](operations-release-and-promotion.md), [the test site](operations-test-site.md),
  [monitoring and alerts](operations-monitoring-and-alerts.md).
- Work items: P11, P37, P57, P59, P64, P67, P68, P71, P90, P91, P99.
