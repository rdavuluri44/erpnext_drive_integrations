# Release a change to production

**Status:** in use · **Owner of this SOP:** operator (a person or an agent working for the owner) · **Last
reviewed:** 26 November 2026

The rule behind every step: **branch → test → merge → main → production**, and production always runs content
that is on `main` (`AGENTS.md`). A merge is not a release: merged changes stay "merged, not deployed" until this
procedure is finished.

## Purpose

The tools list what a release reaches and check afterwards that nothing was left behind, but people decide when
to release, make the rollback point, do the checks the test site cannot cover and write the record. Each of these
has been missed at least once (a stack left behind, a note not updated, logs lost on a recreate), which is why they
are written down.

## Who

- **Owner:** gives the go for each production change and picks the moment.
- **Operator:** carries it out and records it.

## When

After a pull request was tested on the test site, its tested commit recorded in the pull request, and the owner
merged it. Security fixes come before features. A pull request that was not deployed to the test site goes ahead only
when the owner decided so for that pull request and the decision is written in it (for example a byte-identical proof
when nothing that runs changed: owner, 26 November 2026, P91); never on the operator's own judgement.

## Steps

1. **Advisories.** Check the security advisories and release notes of every component the release ships or
   touches, against the versions we pin. Write "advisories checked: none open" or the list in the pull request and
   the release record. A known high or critical flaw blocks the release unless the owner accepts it in writing.
   **When the release brings the real client address to the ERP (P141, P143):** first list the users whose
   "Restrict IP" names the proxy's network, who would be refused afterwards: `bench --site <site> execute
   erpnext_drive_integrations.operations.release_checks.users_restricted_to_network --kwargs "{'network':
   '<workspace network>'}"`, and correct them before the release.
2. **Plan.** Run `python3 tools/promotion_plan.py <commit production runs> origin/main`. It lists every stack,
   setup step, live setting and restart the release reaches, and what the test site could not cover. Read it to
   the end; tell the owner what users will notice.
3. **Upgrades only:** walk the register of our changes to that app (`docs/upstream-customizations.md`, checklist
   at the top), on test first.
4. **Go and moment.** Get the owner's go for this release and agree a quiet moment.
5. **Rollback point** for every stack in the plan: image tags, copies of the compose and profile files. Write
   where they are.
   **A copy of each database the release changes**, always the ERP's when a migrate runs, and the sign-in service's when its
   setup steps run: made right before the release, its size compared with the last one, and restored once on the test
   server within the days before. Putting a copy back loses what people did since, so it is the last way back, not the first.
6. **Logs.** On the host, before any stack is recreated: `tools/archive_container_logs.py` (a recreate deletes
   container logs).
7. **Promote every stack in the plan**, not only the ERP: build where the plan says, render and redeploy, run the
   setup steps, apply the live settings, restart what it names. **When a change alters a database's or Redis'
   shutdown time** (`stop_grace_period`), also recreate those containers of the stacks whose files changed, at the
   quiet moment and after step 6: a plain redeploy keeps the old time (decision log, 21 November 2026, P57). For the ERP, plan about 20 minutes extra when the
   core image has to be rebuilt. A full render (`tools/prepare_runtime.py`) records every mount it writes
   (`mount-record.json` in the runtime folder). **When you replace one mounted file by hand** (a one-file
   promotion, as P97 did), record it right after: `python3 tools/runtime_mounts.py record --runtime RUNTIME
   --mount NAME --commit SHA` (SHA: the main commit the file came from).
   **When the render refuses with "Refused: this production release would leave the ERP unable to send mail"**
   (P261): nothing was written. Add the mail server's name with its private address to each role the message
   names, in the profile's `production_bindings.erp.<role>.extra_hosts`, and render again. Do not deploy without it.
   **When the plan lists the proxy** (the route builder or a route file changed): render production's route files
   (`deployment/production/*.traefik.yaml`, `deployment/config/proxy/`) from main with the production hosts, compare
   them with the files installed on the proxy, and install every difference; a route on test that production lacks is
   part of this release (owner, 8 December 2026).
   **The office editor's image, script or page** (P61): only with no file open. Ask people to close their documents, let the editor save them, change server and browser script together in one
   restart, and have every tab with the editor or Drive loaded anew before anyone opens a file. A tab left open keeps the old script. The same on the way back.
   **ERP: put the new code on every web and worker container before its migrate begins, and restart the workers once more when it has ended.** A worker with the old
   code or an old copy of the settings would write hidden values into the search index the migrate has just built (P403). An entry
   "Personal data: ..." in the error log about the search means the index is empty or incomplete: migrate again.
8. **Check what test could not cover**, right after promotion: a browser and protocol check of the affected apps
   (production-only route files, sign-in). **Every ERP release:** `python3 tools/check_erp_mail.py --site <site>
   --suffix <ERP stack suffix>` on the ERP host must end in `SUMMARY 4 of 4 roles reach the outgoing mail server`
   (P261); a FAIL is a failed step (see "When it goes wrong").
   **Every ERP release, settings pages (P371):** keep the ERP migrate's output. Copy into the release record its
   lines `Decided settings (...)` (a value the owner decided for the sites, set once by a release patch: `set`,
   `already`, `kept` because an admin chose another value, or `failed`). A `failed` line, or an error log entry that a
   decided value could not be stored, is a failed step. So is a new error log entry of `settings_fill`, which fills the
   boxes stored empty. Then open and save every settings page of ours once, as an
   administrator: none may refuse. The same on the test site first.
9. **Drift check.** Run `tools/drift_check.py` on production with its config. Every stack must be clean (exit 0).
   The release is not finished while it reports drift. It also compares the mounted runtime files (P99): a file
   "changed by hand" or "behind" is drift; "not compared" means no record yet (listed, not a failure).
10. **Record**, in the same session: the release entry (tested commit, rollback point, what test could not
    cover, checks run, failed or skipped checks), the event receipt, the work item's status, and the handover.
    A step left for later (a stack not promoted, a route not installed) is opened as a work item the same day and
    named in the record; "follow-up" in a record alone is not enough.
11. **Owner's browser check** of the main sites, when the release changes what users see.

## Checks

- The commit promoted is the tested commit, from `main`.
- Rollback point exists and its location is written down before the first change.
- Drift check clean after the last change.
- Release record and receipt pushed.

## Record

The release log, the event receipt and the handover in the private operations repository; the pull request keeps
the promotion plan and the test record.

## When it goes wrong

- **A step fails:** stop. Do not improvise on production. Roll back the stacks already changed to the rollback
  point, say so in the record, and fix the cause in the repository (branch, test, merge), then release again.
- **The test site is down or failing:** that blocks the release until it is restored and the test passes.
- **Drift check reports a stack behind:** the release missed it; promote that stack and run the check again.
- **A hand change was needed on production:** record it at once as a manual live change (what, why, how verified),
  and bring it into the repository so the next release reproduces it.
- **Urgent fix:** the same order applies, faster; never a direct edit in production.

## Private companion

Host names, access, where each stack's profile and rollback copies live, the drift-check config and the release
log are in the private operations repository (promotion notes there).
