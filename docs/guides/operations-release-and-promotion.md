# Releasing a change: branch, test, merge, main, production

How a change travels from a branch to production: tested on the test site first, merged by the owner, promoted
in batches with a rollback point, and finished only when the drift check is clean.

## 1. What it is for, and who uses it

Every deployment must be reproducible from the repository, and production must run only what is on `main` and was
tested.

- **Developer or operator:** builds the change on a branch, deploys it to the test site and records the test.
- **Owner:** merges (or tells the operator to), gives the go for production and picks the moment.
- **Operator:** promotes, checks and records.

## 2. Setting it up from scratch

1. **Branch protection on `main`** on GitHub; only the owner merges. Outside contributors work by fork and pull
   request (`CONTRIBUTING.md`).
2. **The pull request template** (`.github/pull_request_template.md`) with its "tested commit and result" line and the
   "Promotion plan" section.
3. **"Offline checks"** (`.github/workflows/check.yml`) on every push and pull request: the client-identity check, the
   outside-work check, the repository checks and the unit tests. The phone app's build (`native-app`) runs once per
   push and only when an app file changed (P312).
4. **`deployment/promotion-map.json`** covering every tracked file (a test fails when a file matches no rule).
5. **The drift check on production:** a read-only clone of `main`, its settings from
   `deployment/drift-check.example.json`, the nightly timer, reporting to the alert inbox (`docs/production-moves.md`).
6. **The private release log, event receipts and handovers** in the operations repository.
7. **Check at the end:** `tools/promotion_plan.py` prints a plan for a recent range; `tools/drift_check.py` reports
   every stack clean.

## 3. The workflow

1. **Work item first:** a P item records the objective, scope and acceptance (see
   [work items and records](operations-work-list-and-records.md)).
2. **Branch** (a fork for outside contributors). Unit tests and repository checks pass; they are a gate before the
   test site, not a replacement for it.
3. **Test site:** deploy the branch itself and validate it, including the affected integrations. Record the tested
   commit, the results and what could not be tested in the pull request.
4. **Before asking the owner to merge:** check overlapping open pull requests and changes on `main`; brief the owner
   on each material conflict; name every commit by another author ("Accepted outside work" line). Retest after a
   conflict is resolved.
5. **Merge** by the owner. A merge is not a release: the change is "merged, not deployed" until step 7.
6. **Batch:** changes asked for together are tested together and released together; one item waits for its batch.
7. **Promote** with the [production release SOP](../sop/production-release.md):
   - advisories checked for everything the release ships;
   - `tools/promotion_plan.py <commit production runs> origin/main`;
   - the register walked for an upgrade;
   - the owner's go and a quiet moment;
   - a rollback point per stack;
   - container logs archived;
   - every stack in the plan promoted;
   - browser and protocol checks of what test could not cover;
   - the drift check clean;
   - the release record, receipt and handover written.

**Exceptions:**
- **A step fails:** stop, roll back the stacks already changed, record it, and fix the cause through the same order.
- **The test site is down or failing:** that blocks the release.
- **The drift check reports a stack behind:** the release missed it; promote it and check again.
- **A hand change was unavoidable:** record it at once as a manual live change and bring it into the repository.
- **Urgent fix:** the same order, faster.
- **Releasing one item ahead of its batch:** only the owner decides; the operator says once what waiting costs.

## 4. The rules (logic)

- **Branch → test → merge → `main` → production; production-only files get a recorded browser and protocol check
  after promotion.** Decision log, 20 November 2026, "The order of work: branch, test, merge, main, production":
  merging first put untested code on the branch production is built from, and production-only settings once broke
  Mail inside the portal.
- **Code → repository → test → production, always.** Owner, 17 November 2026 (project principles).
- **Skipping the test site is only ever the owner's exception, for one change.** Owner, 26 November 2026 (public
  #88, P91): a change where nothing that runs changed was accepted on a byte-identical proof of the generated build
  files instead of a test-site deploy. The pull request records the owner's decision; an agent never skips the test
  site on its own.
- **Another author's work reaches `main` only with its own acceptance; no branch is built on an unaccepted pull
  request.** Decision log, 29 November 2026, "Another author's work reaches main only with its own acceptance (P123)",
  after a colleague's pull request reached `main` inside one of ours without its own review.
- **The outside-work check reads the pull request's own commits, and only a maintainer's "Accepted outside work"
  line counts.** Decision log, 30 November 2026, "The outside-work check reads only a maintainer's acceptance, on the
  pull request's own commits (P123)" (owner: "review and rectify"): a contributor can edit their own pull request's
  text, and GitHub's merge commit changes on every run. How a reviewer does it: the
  [pull request review SOP](../sop/pull-request-review.md).
- **Every pull request carries its promotion plan; a release is finished only when the drift check is clean.**
  Decision log, "Every release lists the stacks it reaches and ends with a clean drift check (P59)" (owner,
  21 November 2026): a release missed the website stack.
- **A route built for test reaches production in the same release** (owner, 8 December 2026): the route builder
  (`tools/prepare_ingress.py`, `tools/signin_pkce.py`) belongs to the production proxy as well as to the test site in
  `deployment/promotion-map.json`. Production's routes are not built by it: they are the route files in
  `deployment/production/*.traefik.yaml` and `deployment/config/proxy/`. So a route built there for an application
  production runs is written into those files too, in the same pull request (the stay-inside-the-Desk rule is checked
  by a test); the release renders production's route files from main and compares them with the installed ones. A
  route that is on test but not on production is a release item, never skipped. Found when Drive opened outside the Desk on production: the rule that keeps it inside
  (P112) was on test only, and the 7 December release left the proxy for a follow-up that was never opened as a work
  item. A step left for later in a release record is opened as a work item the same day.
- **Deployments move to GitHub Actions (decided, built in part):** a pull request deploys its branch to test and
  records it; closing without merging resets test (built); a merge promotes the same tested build to production after
  the owner's approval in a protected environment; public job logs stay neutral, secrets stay on the servers, forks
  never run on our runners, and a break-glass procedure covers GitHub being down. Decision log, 21 November 2026,
  "Deployments move to GitHub Actions … (P71)" (owner: "lets go with this github ci/cd"). Until it is built, the
  [production release SOP](../sop/production-release.md) is done by hand.
- **The drift check also compares mounted runtime files, and runs its own code from `main`.** Decision log,
  26 November 2026, "The drift check compares mounted runtime files, and runs its own code from main (P99)".
- **Security before features:** advisories checked before every promotion; a known high or critical flaw blocks
  the release unless the owner accepts it in writing. Decision log, "Security before features and deployments":
  Frappe was promoted on 21 November 2026 with a published high advisory.
- **Build, test and release in batches.** Owner, 28 November 2026 (working agreements): one quiet moment, one
  rollback point per stack, one drift check and one round of the owner's attention.
- **Main is the single source of truth for what runs; every production deployment has a record.** Owner,
  26 November 2026 (working agreements).
- **Another author's work reaches `main` only with its own acceptance.** Decision log, 29 November 2026 (owner,
  P123), after a colleague's pull request reached `main` inside one of ours.
- **Contributors cannot change production:** an app under test is blocked on production, contributors work by fork,
  only the owner merges. Decision log, 18 November 2026, "Test-only app access and safe contributions (P38)".
- **An emergency production change (break glass) is approved by the owner only; the operator acts on the owner's
  word; it is recorded as an incident the same day.** Owner, 1 December 2026 (decision "The owner's answers to the open points of the SOPs" (1 December 2026)); the same holds for the
  GitHub approval once P71 is built.

- **Every ERP role must reach the outgoing mail server after a release** (P261; 15 December 2026, after production
  sent no mail for about a month: its ERP roles had no route to the mail server's private port). Right after
  the migrate and restart, `tools/check_erp_mail.py` runs `release_checks.outgoing_mail()` (the noreply sender's own
  TLS session and a NOOP; no message is sent) in each role that sends mail (backend, queue-short, queue-long,
  scheduler); one failing or missing role fails the release step ([SOP](../sop/production-release.md), step 8).
- **A production render refuses an ERP without a private route to the mail server** (P261; owner, 15 December 2026,
  built after the go of 19 December 2026). `tools/prepare_runtime.py` stops before writing anything when a mail role
  (backend, queue-short, queue-long, scheduler) has no `extra_hosts` entry for the mail server's name in
  `production_bindings.erp.<role>`, or the entry points at an address that is not private. The name is `erp_mail_host`
  in the profile, or else `CI_IDENTITY_SERVER_AUTHENTIK_EMAIL__HOST`. The refusal starts "Refused: this production
  release would leave the ERP unable to send mail (P261)" and names each role and the entry to add
  ([SOP](../sop/production-release.md), step 7).

- **Every settings page of ours comes with its defaults, after every update** (P371; owner, 23 December 2026: "go,
  fix production and add the code fix to next build"). Found when Phone App Settings could not be saved on the test
  site: Frappe writes a settings page's defaults only while the page has no saved values at all, so a box added to a
  page later stays empty on every site that saved the page before. The form shows an empty number as 0 and sends 0,
  and the page's range check refuses 0; and a reader that reads the box directly takes empty as 0, not as the
  default. So after every install and migrate `settings_fill.fill`, the last step, writes into each box stored empty the
  value that applies now, asked from the page's own reader, so nothing that runs changes; a stored value is never
  touched, 0 included. A second step with the same purpose, `settings_defaults.fill`, ran first until 25 December 2026
  and was taken out before any release (owner: "3 = go").
- **A value the owner decides for the sites is set by a one-time release patch, never as a code default** (P371).
  The patch (`patches.txt`, `post_model_sync`) runs once per site in the update's migrate, on the test site first
  and then production, and before the after-migrate fill. It sets each value only while the page still holds what it
  held before the decision, so a value an admin set since is kept and reported; it writes directly (an owner-only
  box refuses a page save made during a migrate) and logs on the page (its history and timeline). A fresh site never runs it: its pages
  start with their defaults. The first one, `operations/patches/decided_settings_values.py`, sets the five values the
  owner decided on 23 December 2026 ("yes" to "take the five P371 settings as recommended in the table?", then
  "go"). Before P371 these boxes were empty or 0 on the sites, and ran as 0:

  | Page | Box | Set to | Default | Replaces |
  |:--|:--|:--|:--|:--|
  | Notification Service Settings | `notice_mail` (unread-notice reminder mail) | 1, on | on | empty, 0 |
  | Outside Chat Settings | `working_start_hour` | 9 | 9 | empty, 0 |
  | Outside Chat Settings | `move_messages_max` | 10 | 10 | empty, 0 |
  | Phone Sign-up Settings | `rekey_auto` (automatic re-key; owner only) | 0, off, as it ran | on | empty |
  | ~~File Link Settings~~ | ~~`erp_mail_print_as_link`~~ | ~~0, off~~: the setting is gone since 29 December 2026 (owner: a link always) | | |

  The one kept at 0 is stored by the patch before the fill runs, so the fill does not give it its default 1.
  The release record keeps the migrate's `Decided settings` and `settings defaults filled` lines
  ([production release SOP](../sop/production-release.md), step 8).

- **Before `cloud_features.erp_mail_links` is switched on** (P182, [files and links](files-and-links.md), section 8): look in production, and write into the release
  record, what System Settings says for "Attach view link" (`attach_view_link`) and "Store sent PDF" (`store_attached_pdf_document`): both are put off and
  held off from then on, and links they mailed before keep opening until Frappe ends them (`document_share_key_expiry`). Fill `company_mail_domains`. Look at the
  mail queue: a mail with a file that waits there leaves with links. The mail server: the ERP's mail login is not on `mail_may_attach`.
  **Way back:** the switch off; wait until no mail with a file is left in the queue, else those stay there until it is on again.

- **An old record of somebody else does not end an update half done** (found on the test site, 28 December 2026). Rows of a record type that is
  gone are taken out of Log Settings, with one line in the error log; the other rows stay. Our fields, rights and histories are put back also
  beside a field of somebody else, or a row of rights of the record type itself, that Frappe refuses today; that one stays as it is. When
  Frappe's message names one of our own fields the update stops. An assignment of a pay record that was deleted is closed,
  and a role is taken off an account also when the account holds one that is gone. What only makes the Desk handy (links in the menus, the task
  rights of the project roles) is reported in the error log as "not done at this update" when it fails, and tried again at the next update.
  **What stops the update on purpose:** the owner's record, the rights on personal and pay records, the phone app's sign-in, the versions of the
  security settings, the approvers' rights and the blocks on approving one's own request. Correct what the message names, then migrate again.

- **Proxy version** (P163): Coolify's proxy runs the Traefik pinned in `deployment/coolify-proxy.json` (3.8.3 since the security round of 20 December 2026); a change
  is applied with `tools/coolify_proxy_image.py --restart` and verified with `--check`.

## 5. In the code

| Part | Where |
|:--|:--|
| Promotion plan | `deployment/promotion-map.json`, `tools/promotion_plan.py FROM TO` or `--files ...` (exit 1 when a file is unclassified) |
| Drift check | `tools/drift_check.py --config CONFIG` (exit 0 clean, 1 a check could not run, 2 drift), `tools/runtime_mounts.py record --runtime RUNTIME --mount NAME --commit SHA` after a one-file promotion |
| Drift states | each stack: clean, **behind**, **not on main**, **unknown**; each mount: equal, **behind**, **changed by hand**, not compared |
| Outside work | `tools/check_foreign_commits.py`, `.github/our-authors.txt` |
| Logs | `tools/archive_container_logs.py` |
| Mail route before a release | `tools/prepare_runtime.py` (`erp_mail_route_problems`; a ValueError starting "Refused: this production release would leave the ERP unable to send mail"); test `tests/test_rebuild_templates.py` |
| Mail after a release | `tools/check_erp_mail.py --site SITE --suffix STACK` (exit 1: a role cannot reach the mail server or is missing), `erpnext_drive_integrations/operations/release_checks.py` (`outgoing_mail`); test `tests/test_check_erp_mail.py` |
| Settings pages' defaults (P371) | `erpnext_drive_integrations/operations/settings_defaults.py` (`set_decided`, `plan`, `log`), `erpnext_drive_integrations/settings_fill.py` (`fill`, last in `after_migrate`); release patch `operations/patches/decided_settings_values.py` (`DECIDED`); test `tests/test_settings_defaults.py` (every settings page saves as the form sends it; page defaults equal the code's default tables; the patch on an old site), `tests/test_settings_fill.py` |
| Old records of others at an update | `erpnext_drive_integrations/migrate_steps.py` (`own_fields`, `go_on`), `admin_record/service.py` (`_least_days`), `custom_hr/pay_privacy.py` (`remove_old_shares`); test `tests/test_migrate_steps.py`, and on a real site `tools/new_site/old_rows.py` |
| Tests | `tests/test_promotion_plan.py`, `tests/test_drift_mounts.py`, `tests/test_foreign_commits.py`, `tests/test_settings_defaults.py` |

**Settings:**

| Setting | Default | Who changes it |
|:--|:--|:--|
| Drift check `stacks` (where each stack's commit is recorded: Coolify service, profile or container) | per deployment | operator |
| Drift check `served` (public addresses whose content must equal a file) | per deployment | operator |
| Drift check schedule | nightly at 03:30 (random delay up to 10 minutes), and by hand after every promotion | via pull request |
| Alert severity | drift: warning; a check that could not run: critical | via pull request |

## 6. SOPs and related guides

- SOPs: [production release](../sop/production-release.md). [Production approval
  and break glass](../sop/production-approval-and-break-glass.md) (G10, draft until P71).
- Guides: [building and deploying](operations-build-and-deploy.md), [the test site](operations-test-site.md),
  [upstream changes and posts](operations-upstream-changes-and-posts.md).
- Work items: P38, P59, P62, P71, P99, P123, P371.
