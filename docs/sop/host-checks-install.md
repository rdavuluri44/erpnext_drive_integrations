# Installing the host checks and timers (G7)

**Status:** in use · **Owner of this SOP:** operator · **Last reviewed:** 1 December 2026

The workflow and its rules are in the guides [building and deploying](../guides/operations-build-and-deploy.md) and
[monitoring and alerts](../guides/operations-monitoring-and-alerts.md); the commands are in
[`docs/production-moves.md`](../production-moves.md), "Installing the host checks".

## Purpose

The boot check, the restart watch, the network check and the editor check run as systemd units on each host, made
from rendered templates and installed by hand (register entry HOST-1). A host without them reboots silently, and a
failure reaches nobody.

## Who

- **Operator.**

## When

On every new or rebuilt host, and after a change to the host-check templates.

## Steps

1. Install the alert sender first (`erpnext_drive_integrations/admin_alerts/README.md`, "Installing the sender"):
   both units report through it.
2. Render the units from a checkout with the host's private profile (`tools/render_host_checks.py`). Where the mail
   server's public name does not reach its submission port from this host (production: it answers only on its
   private-network address), set the alert mail's optional `address` to that private address; the certificate is
   still checked for the public name, and no hosts-file line is added (decision log, 27 November 2026, P57).
3. Install the check program, its config and the units; install the Docker drop-in that makes Docker wait for the
   private network.
4. `systemctl daemon-reload`; enable the boot check and the restart-watch and network-check timers; start the
   timers. This restarts no container.
5. On hosts with Drive: run `host_check.py editor-setup` once (it creates the check account and stores its token,
   printing nothing), then enable the editor-check timer.
6. Test the boot check without a reboot (`host_check.py boot --config ...`).

## Checks

- `systemctl list-timers` shows the timers; the boot check's test run passes.
- **The installed program is the one just rendered** (decision log, 28 November 2026, P80): its help lists every
  command the units call (`boot`, `watch`, `network`, `editor`, `editor-restart`, `editor-setup`), and each timer's
  first run ends without a usage error (`systemctl status <unit>`). On 28 November an older copy without the editor
  commands had replaced it unnoticed and the editor check failed every five minutes.
- A test alert reaches the alert inbox.

## Record

The host, the date and the commit the units were rendered from, in the private operations repository.

## When it goes wrong

- **The test run fails:** it names what is wrong (a missing container, a port not listening, the editor not
  registered); fix that, not the check.

## Private companion

Each host's profile, its ports and its private-network address are in the private operations repository.
