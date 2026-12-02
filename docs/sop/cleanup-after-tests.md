# Cleaning up after a test (H6)

**Status:** in use · **Owner of this SOP:** whoever ran the test (person or agent) · **Last reviewed:** 1 December 2026

The rules are in the guides [the test site](../guides/operations-test-site.md) and
[building and deploying](../guides/operations-build-and-deploy.md).

## Purpose

A test leaves things behind: throwaway servers and containers, temporary API keys, one-time sign-in links, made-up
accounts, copies of secrets in files, extra disk use. Left there, they cost money, fill the test server's disk, or
become a way in.

## Who

Whoever ran the test.

## When

At the end of every test or check, before reporting it done.

## Steps

1. **Throwaway servers and containers:** stop and remove them; a disposable container is started with no network
   unless the test needs one.
2. **Temporary keys and links:** remove every API key, token and one-time sign-in link made for the test; never print
   them, only write them to a protected file, and delete the file.
3. **Made-up accounts:** keep only the ones the seed tool manages; remove any made by hand for one check, or record
   why they stay (for example a deactivated test chat account kept to prove a name stays reserved).
4. **Temporary changes on a shared test service** (a listener, a route, a restart): agree them with whoever else uses
   the test site first, undo them, check the service is "same" as before (names and settings, never values), and
   record them as a temporary live change.
5. **Disk:** remove build folders and images you made that nothing needs; the test server's image cleanup runs only
   above 80 percent, so do not rely on it.
6. **Record** what was made and removed in the handover.

## Checks

- No key, link or file with a secret is left; the shared service answers as before.

## Record

The private handover (and an event receipt for a temporary live change).

## When it goes wrong

- **Something cannot be removed yet:** record what, where and until when, and remove it at the next session.

## Private companion

The test server's paths and the seed tool's accounts are in the private operations repository.
