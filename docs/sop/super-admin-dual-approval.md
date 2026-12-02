# Dual approval for super-administrator access (A13)

**Status:** decided 1 December 2026, to be built (P28) · **Owner of this SOP:** owner · **Last reviewed:** 1 December 2026

## Purpose

Super-administrator access to the business system can change anything. P28 plans that two independent people
approve it, with their own passkeys. Two open sessions or two authenticators on one identity are not two people.

## Who

- **Owner:** decides the model, and who may request and approve.
- **Two approvers:** named by the owner.

## When

Before a privileged session or a sensitive change, once the model is built.

## Steps (today)

Until P28 is built there is no second approval in the system. Today:
1. Super-administrator work is done only by the people the owner names, and only for the task at hand.
2. The owner is told **every time**, before it starts, and the work is recorded afterwards.
3. Direct `Administrator` sign-in, API tokens and impersonation ([A6](admin-impersonation.md)) follow the same rule.

## Checks

- Every privileged session has a named person, a reason and a record.

## Record

Who, when, why and what changed, in the private operations repository.

## When it goes wrong

- **A privileged session nobody announced:** tell the owner at once; treat it as an incident.

## Private companion

The named people are in the private operations repository.

## The decided rule (owner, 1 December 2026; to be built under P28)

- Top-level admin rights are given for **one short session, about an hour**.
- Each session is approved by **a second person the owner names**; nobody approves their own.
- **Signing in as another user** (impersonation, [A6](admin-impersonation.md)) follows the same rule.
- **The same rule covers the server, deployment-tool and database administrators**, not only the business system.
- **Until it is built, the owner is told every time** (the steps above).
