# Production approval on GitHub, and a break-glass deploy or rollback (G10)

**Status:** draft; the GitHub pipeline is decided but not built (P71) · **Owner of this SOP:** owner · **Last
reviewed:** 1 December 2026

The rules are in the guide [releasing a change](../guides/operations-release-and-promotion.md).

## Purpose

Under P71, a merge to `main` promotes the same tested build to production, waiting in a protected GitHub
"production" environment for the owner's approval; a rollback is approving the previous version again. When GitHub
or the pipeline cannot be used, a release or a rollback still has to be possible, without becoming a way around the
rules.

## Who

- **Owner:** approves every production deployment.
- **Operator:** carries out a break-glass deploy or rollback.

## When

- Every production release, once P71 is built.
- Break glass: only when production is broken or at risk, and the normal way cannot be used.

## Steps (today, before P71)

Releases are deployed by the operator with the [production release](production-release.md) SOP, on the owner's go.
A rollback uses that release's rollback point.

## Steps (break glass)

1. **Only the owner approves** (owner, 1 December 2026): the owner says "break glass", for this one deploy or rollback. Nobody
   else can, and there is no standing permission.
2. The operator acts on the owner's word and deploys only content that is on `main` (or the recorded rollback point), with the
   [production release](production-release.md) steps: rollback point, logs archived, drift check afterwards.
3. **The same day**, it is recorded as an incident: why the normal way could not be used, what was deployed, and the
   checks.

## Checks

- Production runs a commit on `main` or the recorded rollback point; the drift check is clean.

## Record

The release record and an incident record in the private operations repository.

## When it goes wrong

- **A break-glass deploy fails:** roll back to the rollback point and tell the owner.

## Private companion

Access to production and the rollback points are in the private operations repository.

**Decided** (owner, 1 December 2026): only the owner approves an emergency production change, including on GitHub once P71
is built; the operator acts on the owner's word; it is recorded as an incident the same day.
