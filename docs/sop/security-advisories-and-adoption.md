# Security advisories before a release, and checks before adopting a tool (G2)

**Status:** in use · **Owner of this SOP:** the operator (or agent) preparing the change; the owner accepts a risk ·
**Last reviewed:** 1 December 2026

The rules are in the guides [releasing a change](../guides/operations-release-and-promotion.md) and
[the upstream watch and our copies](../guides/operations-upstream-watch-and-copies.md); `AGENTS.md`, "Security before
features and deployments" and "Choosing a tool".

## Purpose

Nothing we ship carries a known serious flaw by accident, and nothing new is adopted without the same checks every
time (decision log, "Security before features and deployments"; owner, 28 November 2026, "Choosing a tool").

## Who

- **Operator or agent** preparing a promotion, an upgrade or a new dependency.
- **Owner:** accepts a known high or critical flaw in writing, or chooses between tools.

## When

- Before every production promotion, every upgrade and every new dependency.
- At the start of every session: the latest upstream-watch digest.

## Steps

1. **List what the change ships or touches,** at the versions we pin (`deployment/upstream-lock.json`,
   `deployment/build-lock.json`, `deployment/upstream-watch.json`, the app's own lock files).
2. **Check the official advisories** for each: GitHub Security Advisories and OSV, plus the release notes, including
   known bugs in features we run.
3. **Record** in the pull request and the release record: `advisories checked: none open` or the list, each with the
   check date, the source link, the exact version reviewed and what was decided.
4. **A known high or critical flaw** in what we ship blocks the release unless the owner accepts it in writing.
5. **Session start:** read the newest upstream-watch digest; raise anything marked "upgrade now" before new feature
   work; decide every finding within the week ([decide every finding](upstream-findings-decisions.md)).
6. **A new tool** (an app, image, library or service, build-only tools too): go through "Choosing a tool" in
   `AGENTS.md` yourself; compare two or three in one table with the date and source of every check; try it on the
   test site when the choice rests on behaviour; give one recommendation with the alternative; the owner chooses.
   Record the decision-log entry, the open-source list entry (`docs/open-source.json`, with its watch key), the
   working agreements' stack table, and the work item, in the same session.
7. **An upgrade** also walks the register of our changes ([upgrade checklist](upgrade-checklist.md)).

## Checks

- Every promotion's pull request and release record carries its "advisories checked" line.
- Every adopted tool is in the open-source list and watched (or says why not).

## Record

The pull request, the release record, `docs/upstream-findings.json`, the decision log, `docs/open-source.json`.

## When it goes wrong

- **A flaw is found after release:** security fixes come before features; prepare the fix through the same order
  (branch, test, merge, production), tell the owner what the wait costs if it must wait for a batch.
- **No advisory database covers a component:** say so in the record, and check its own security page or tracker.

## Private companion

None needed.
