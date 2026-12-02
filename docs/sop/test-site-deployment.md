# Deploying a branch to the test site (G8)

**Status:** in use, partly (a maintainer installs contributors' branches until P54) · **Owner of this SOP:**
operator · **Last reviewed:** 1 December 2026

The workflow and its rules are in the guides [the test site](../guides/operations-test-site.md) and
[releasing a change](../guides/operations-release-and-promotion.md); the commands are in
[`docs/test-rebuild-runbook.md`](../test-rebuild-runbook.md).

## Purpose

Every change is deployed to the permanent test site and validated there before it is merged. Production must never
get something the test site did not run.

## Who

- **Operator** (or a maintainer, for a contributor's branch).
- **Developer:** says what to test, and reads the result.

## When

For every pull request that changes what runs, before the owner is asked to merge.

## Steps

1. **Ask first:** the test site is shared. Check that no one else's build is on it, or agree to combine branches
   (merge them into one test branch, so nobody's review is lost).
2. Deploy only a **pushed commit**, never uncommitted work.
3. Render the runtime for **test**, from the stack's own folder; never re-render a runtime another build is using.
   Build the image from the rendered tree, not from a plain checkout.
4. Before deploying, search the rendered tree for placeholder domains (`example.com`): a placeholder left in means
   the profile is incomplete.
5. Archive the containers' logs, then deploy and migrate.
6. Validate the change and the integrations it touches, with made-up accounts per role. Check that sign-in works
   ([sign-in check](sign-in-check-after-deploy.md)).
7. Write in the pull request: the tested commit, what was checked and the result, and what the test site could not
   cover.
8. Tell the others using the test site which branch and commit now runs.

## Checks

- The deployed commit is the one in the pull request.
- The TEST SITE marker shows in every app.
- The test site still runs no business scheduler or outbound mail unless the profile says so.

## Record

The pull request's test record; the private handover names what runs on the test site.

## When it goes wrong

- **The build or migrate fails:** fix it on the branch and deploy again; never patch the test containers by hand.
- **The disk is near full:** the deployment tool cleans unused images above 80 percent; make room before building,
  so a rollback image is not deleted.
- **The pull request closes unmerged:** GitHub Actions puts the approved `main` build back, if that branch is still
  what runs.

## Private companion

The test host, its stacks and the current render are in the private operations repository.
