# Event receipts: merges, deploys, rollbacks, incidents and manual changes (I1)

**Status:** in use · **Owner of this SOP:** operator · **Last reviewed:** 1 December 2026

The rules are in the guide [work items and records](../guides/operations-work-list-and-records.md).

## Purpose

Every event that changes what runs has one record, so anyone can see later what happened, in which order, and how it
was checked. Without it, a stack can run something nobody can explain.

## Who

- **Operator** (a person or an agent).

## When

- A public pull request is merged.
- A deploy or a rollback, on test or production.
- An incident.
- A manual live change (anything done by hand on a server or in an admin screen).

## Steps

1. Write **one record per event**, with the private logging command where the project has one, so a retry does not
   duplicate it.
2. **A merge:** the pull request, merge time, merge commit and checks. Its work item becomes "merged, not deployed".
3. **A deploy or rollback:** the environment, the exact revision, the outcome, the checks run, failed or skipped, and
   the rollback point. Mark the work as deployed only after the deploy reported success.
4. **Manual work:** what changed, why, and how it was verified; and a work item to bring it into the repository.
5. **An incident:** what happened, when it was found, what was done, and what is still open.
6. If the automation is unavailable or failed, write and push the record by hand in the same session.

## Checks

- Each event has exactly one record; each production deployment has one, without exception.

## Record

In the private operations repository (event receipts and the release log).

## When it goes wrong

- **A stack runs a revision with no record, or one not on `main`:** that is an incident; record it, find how it got
  there, and bring it back to `main`.

## Private companion

The logging command, the receipts and the release log are in the private operations repository.
