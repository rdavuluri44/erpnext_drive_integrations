# Upgrading an upstream app: walking the register (G3)

**Status:** in use · **Owner of this SOP:** operator · **Last reviewed:** 1 December 2026

The workflow and its rules are in the guide [our changes upstream and our posts](../guides/operations-upstream-changes-and-posts.md).
The checklist itself lives at the top of the register, [`docs/upstream-customizations.md`](../upstream-customizations.md).

## Purpose

We patch, override and rely on the internals of software we did not write. An upgrade can silently undo one of those
changes, above all a setting made by hand. The register lists each change and what an upgrade needs; this SOP makes
sure every entry is walked.

## Who

- **Operator:** walks the register, on a branch, with the test site.
- **Owner:** gives the go to promote.

## When

Every pull request that changes a version in `deployment/upstream-lock.json` or `deployment/build-lock.json`, or an
image pin in `deployment/upstream-watch.json`.

## Steps

1. Read the release notes and the security advisories of the new version, and the register's section for the app,
   "Several apps", and the private companion's section.
2. Re-apply every **re-apply** entry in the same pull request. A patch whose anchor no longer matches must fail the
   build; never loosen it to make it pass.
3. Build the branch and deploy it to the test site ([test-site deployment](test-site-deployment.md)).
4. Re-check every **re-check** entry, the **silent** ones first, with its listed test or a browser check. Re-check
   the settings made by hand too ([re-checking live settings](live-settings-recheck.md)).
5. Write one line per entry in the pull request: re-applied, checked and working, not affected, or broken and fixed.
   Note the new upstream version on each entry touched.
6. Retire workarounds upstream has fixed: remove our code, update the entry and the `workaround` note in
   `deployment/upstream-watch.json`, and say so on the upstream issue ([upstream posts](upstream-posts.md)).
7. Promote with the [production release](production-release.md) steps; the release record names the entries checked
   and those the test site could not cover.

## Checks

- Every entry for the app has a line in the pull request.
- The advisories line in the pull request says "none open" or lists them with a disposition.

## Record

The pull request (one line per entry), the register (new versions), and the release record.

## When it goes wrong

- **An entry broke and cannot be fixed in time:** do not promote; keep production on the old version and record why.
- **An entry is missing from the register** (found during the upgrade): add it in the same pull request.

## Private companion

The register's private companion (live object names, settings on the live servers) is in the private operations
repository, with the same entry IDs.
