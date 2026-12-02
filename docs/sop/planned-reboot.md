# Planned reboot and the checks after a restart (G6)

**Status:** in use · **Owner of this SOP:** operator · **Last reviewed:** 1 December 2026

The workflow and its rules are in the guide [building and deploying](../guides/operations-build-and-deploy.md); the
details are in [`docs/production-moves.md`](../production-moves.md), "Planned reboot procedure" and "After a reboot
or restart: checklist".

## Purpose

A reboot must bring everything back by itself (P57). It is done deliberately, at night, so that open documents are
saved and anything that does not come back is found at once.

## Who

- **Operator.** The owner is told beforehand.

## When

For kernel updates and other changes that need a restart; never by accident.

## Steps

1. Announce it. Pick a time away from the nightly backup and from any refresh or deploy.
2. Take a rollback note (running containers, image tags) and check that the last backup succeeded.
3. Check that the boot check and the restart watch are installed and enabled, and that Docker waits for the private
   network ([installing the host checks](host-checks-install.md)).
4. Stop the office editor first, with a long grace (`docker stop -t 300`), so it saves every open document to Drive.
   Then reboot. Expect one to two minutes of downtime for every app.
5. After the restart, read the boot check's result. Verify by hand only what it reports:
   - all containers running, none restarting;
   - the monitoring stack back, with fresh samples;
   - the business system, sign-in, Drive, mail, documents and the editor answer;
   - Drive opens a document in the editor (a download offer means the editor is not registered);
   - the services on the private network listen.
6. The next nightly backup finds its containers.

**After changes to the boot or host-check files:** rehearse on the test host first: reboot, run the checklist, then
restart Drive five times in a row and check the editor each time.

## Checks

- The boot check passed, or each container it could not start is explained.

## Record

The downtime, the cause of the restart and any repair the boot check made, in the release record.

## When it goes wrong

- **A container stays down:** read the boot check's journal, which names it; start it, find out why it did not come
  back by itself, and fix that in the repository.

## Private companion

Hosts and the timing of the nightly jobs per server are in the private operations repository.
