# Retiring a server (H4)

**Status:** used once (the move off the first server) · **Owner of this SOP:** the operator; the owner gives the go ·
**Last reviewed:** 1 December 2026

The rules are in the guides [building and deploying](../guides/operations-build-and-deploy.md) and
[backups and recovery](../guides/operations-backups-and-recovery.md).

## Purpose

A server that is no longer used must not keep any way in: keys, a private-network device, sign-in providers,
DNS names or backups that still trust it.

## Who

The operator, on the owner's go (retiring a server is a change to production).

## When

After its services run elsewhere and the drift check is clean there.

## Steps

1. **Confirm nothing runs there that is still needed:** every stack moved, checked on its new host, drift check clean.
2. **Keep the evidence:** archive the containers' logs (root-only, compressed, 30 days at least) and take a last
   backup; record where they are.
3. **Remove its ways in:**
   - its SSH keys from every other machine's authorised keys, and its own keys from GitHub and the providers;
   - its device from the private network (tailnet);
   - sign-in service providers, outposts and redirect addresses that named it;
   - its DNS names, or point them at the new host ([DNS changes](dns-changes.md));
   - its alert and monitoring targets, so its absence is not reported as an outage, and the ones that must move.
4. **Remove its access to backups:** its backup credentials revoked; protected copies stay.
5. **Wipe or destroy its disks** as the provider allows.
6. **Record** it in the handover and an event receipt; update the project folder map and the private runbooks.

## Checks

- No machine, provider or sign-in object still names it; the monitoring shows nothing missing.

## Record

The private handover, an event receipt, and the private runbooks.

## When it goes wrong

- **Something stops working after removal:** that thing still depended on the old host; restore the access only long
  enough to move it, then repeat step 3.

## Private companion

The host names, keys and provider steps are in the private operations repository.
