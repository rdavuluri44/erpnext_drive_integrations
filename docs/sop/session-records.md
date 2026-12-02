# Session records: handover, release log, decision log and the pull request's test record (I2)

**Status:** in use · **Owner of this SOP:** whoever works (person or agent) · **Last reviewed:** 1 December 2026

The rules are in the guide [work items and records](../guides/operations-work-list-and-records.md), and in `AGENTS.md`
and `CLAUDE.md`.

## Purpose

Work passes between sessions, people and agents. What is not written down is lost at the next change of hands, and
the next person makes assumptions.

## Who

- **Whoever works** on the project; the **owner** reads.

## When

- At the start of a session; after every merge and production change; at milestones; at the close.

## Steps

1. **Session start:** read `AGENTS.md`, the newest private handover, the work list's "How to use this list" and
   "Priority order", the open pull requests, the latest drift report and upstream-watch digest; summarise the state.
2. **Every decision:** a decision-log entry in the same change that implements it, the SOP when a manual step changes,
   and the workflow guide (`docs/guides/`) of that workflow.
3. **Every pull request:** its work item; the approach and why; the tested commit and the result on the test site;
   what the test site could not cover; overlapping pull requests and changes on `main`, each material conflict
   briefed to the owner; every commit by another author named.
4. **After a merge or a production change:** the release entry (tested commit, rollback point, what test could not
   cover) and the work item's state, pushed in the same session ([event receipts](event-receipts.md)).
5. **At a milestone and at the close:** the day's handover: what was done; repositories, branches and commits; what
   is unpushed; tests and results; what runs on test and production; rollback information; blockers; the owner's
   open decisions; the exact next step. Never a secret value.

## Checks

- Nothing is left only in a conversation, a comment or an agent's memory.

## Record

The handover and the release log in the private operations repository; the decision log, SOPs and guides here.

## When it goes wrong

- **A session ended without a handover:** the next one reconstructs it from Git, the pull requests and the receipts,
  and writes it first, marking what could not be confirmed.

## Private companion

Handovers and the release log are in the private operations repository.
