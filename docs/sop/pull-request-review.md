# Reviewing a pull request before the owner merges it (I5)

**Status:** in use · **Owner of this SOP:** the owner's agent or a maintainer · **Last reviewed:** 1 December 2026

The rules are in the guides [releasing a change](../guides/operations-release-and-promotion.md) and
[work items and records](../guides/operations-work-list-and-records.md), and in `AGENTS.md` ("Work items and pull
request review").

## Purpose

The owner merges; the reviewer makes sure that what reaches `main` is what was agreed, tested, and nobody else's work
slipped in unaccepted. A merge that skipped these checks once brought a colleague's code onto `main` without its own
review (29 November 2026).

## Who

- **Reviewer:** the owner's agent or a maintainer (`.github/maintainers.txt`).
- **Owner:** accepts another author's pull request, grants exceptions, merges.

## When

Before asking the owner to merge any pull request; again after a conflict is resolved.

## Steps

1. **Work item.** The pull request names its P item (public-safe), the approach, the key decisions and why, and the
   test evidence. A pull request without a P item needs the owner's exception, recorded in the private records.
2. **Tested commit.** The description records the exact commit deployed to the test site, the result, and what the
   test site could not cover. Without it the owner does not merge.
3. **Promotion plan.** The `tools/promotion_plan.py` output is in the description: the stacks, steps, live settings
   and restarts the change reaches.
4. **Overlap.** List the other open pull requests and the changes on `main` that touch the same behaviour. For each
   material conflict, brief the owner: what each change wants, what each resolution keeps or drops, your
   recommendation. Ask before resolving a conflict that changes agreed behaviour; retest and record the new commit.
5. **Another author's work** (owner, 29 November 2026):
   - never build a branch on another author's pull request before the owner has accepted that pull request by name;
     a general "looks good" is not acceptance;
   - to use part of it earlier, take only the reviewed part as your own commit, crediting the author;
   - list every commit the pull request brings by another author. The "Offline checks" fail until a **maintainer**
     writes an `Accepted outside work` line naming them, in a review or comment (or in the pull request's own text
     when a maintainer opened it). A line written by the contributor does not count (decision log, 30 November 2026,
     P123). Re-run the failed job after the line is written.
6. **Decisions written down.** Every decision the change carries is in the decision log with its `*Where:*` line, its
   SOP and its guide (P161, P162).
7. **Checks green:** client identity, outside work, repository checks, unit tests.
8. **Tell the owner** in one message: what it does, the test result, the overlap, the outside work, and your
   recommendation.

## Checks

- The tested commit in the description is the head of the pull request (or the difference is explained).
- No commit by another author is unnamed.

## Record

The pull request itself (description, reviews, the acceptance line); the owner's acceptance of outside work and any
exception in the private records.

## When it goes wrong

- **Another author's work reached `main` anyway:** an incident. Tell the owner at once, record it, review what came
  in; the owner decides whether it stays or is taken out before the next release.
- **A contributor changed `.github/` or `tools/check_foreign_commits.py`:** their pull request runs its own copy of
  the check, so review those files by hand; the check cannot vouch for itself.

## Private companion

Acceptances, exceptions and the owner's reasons are in the private operations repository.
