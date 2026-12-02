# Moving a hand-made service onto the repository build (G5)

**Status:** in use · **Owner of this SOP:** operator · **Last reviewed:** 1 December 2026

The workflow and its rules are in the guide [building and deploying](../guides/operations-build-and-deploy.md); the
commands are in [`docs/production-moves.md`](../production-moves.md).

## Purpose

A service set up by hand drifts, and a redeploy can silently restore old settings. Every such service is moved onto
the repository build, keeping its data. Done carelessly, a setting that only the running container held is lost.

## Who

- **Operator:** does the move.
- **Owner:** gives the go, and confirms before the old service is deleted.

## When

Once per hand-made service, at a quiet moment, after the move was validated on the test site.

## Steps

1. The change is committed, pushed and validated on the test site.
2. Write the private production profile, with `existing_volumes`, `existing_mounts`, `extra_networks` and
   production-only bindings as needed.
3. **Carry every setting from the running containers,** not from reconstructed files. Merge as
   `{**env_file, **environment}` (the environment key wins), then compare the new containers' environment with the
   running ones.
4. Replace the old container labels with a file route rendered from `deployment/production/*.traefik.yaml`; check
   routes elsewhere that name the old routers.
5. Make a dated rollback folder: the old compose file, its env files and the affected routes, with checksums.
6. Register the rendered stack, stop the old containers (restart policy off; nothing deleted), start the new stack
   and install the route.
7. Verify what people rely on: pages, sign-in, framing inside the Desk, protocols (mail, DNS), and that the data is
   the existing data.
8. Point the backup profile and the test-refresh exporter at the new container names.
9. After the owner confirms, delete the old service with the deployment tool's own delete, keeping volumes the new
   stack uses.

## Checks

- Every environment value of the old containers is in the new ones, or its removal is written down.
- The next nightly backup finds every container it names.

## Record

The release record (commit, rollback folder, checks), the decision log, the module's README.

## When it goes wrong

- **Something stops working after the switch:** stop the new stack, start the old containers from the rollback
  folder, and record what was missing.

## Private companion

Hosts, service IDs, the rollback folder's place and the profile are in the private operations repository.
