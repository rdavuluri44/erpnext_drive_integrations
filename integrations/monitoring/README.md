# Workspace monitoring

## Purpose

Run the probes on a host independent of the services it watches. They use
Python's standard library and require outbound HTTPS. Redirects are reported
at the target route, and each configured route has its own expected status.
The probes verify TLS, make no authenticated requests and discard response
bodies. A successful status shows that the monitored route answered.

## Contents

- `https_probe.py` for HTTPS and optional TCP targets
- `job_probe.py` and systemd units for backup and restore-drill reports
- `truenas_pool_probe.py` and `cloud-storage-pool-monitor.service`/`.timer` for how full the TrueNAS pools are (P255)
- `cloud-https-monitor.service` and `cloud-https-monitor.timer`
- `scanner_probe.py` and `cloud-scanner-monitor.*`: the shared virus scanner answers, its mail filter listens and
  its signatures are fresh (P273; guide [Virus scanning](../../docs/guides/virus-scanning.md))

## Requirements

Python 3 with its standard library, trusted CA certificates, outbound HTTPS
and systemd for scheduled runs. The units as shipped also need the alert sender
(`tools/send_alert.py`, module `admin-alerts`) in `/opt/cloud-alerts`; to reuse the
probes without it, drop the sender prefix from `ExecStart`.

## Reuse

Install `https_probe.py` in `/opt/cloud-monitoring`, the unit files in the
systemd unit directory and a host-specific `targets.json` in
`/etc/cloud-monitoring`. The config must be readable by the dynamic service
user. Keep credentials out of the URLs and the target labels.

The three units run their probe through the ERP alert sender (P72 stage 2), so a probe failure now reaches the
admin's alert inbox: `https-probe` (critical, the DOWN lines name the failing site or certificate), `backup`
(critical) and `restore-drill` (warning); a probe passing again resolves it. Install the sender in
`/opt/cloud-alerts` and the `cloud-alerts` group first (`erpnext_drive_integrations/admin_alerts/README.md`,
"Installing the sender"); without `/etc/cloud-alerts/config.json` the probes run exactly as before. The HTTPS
unit's dynamic user reads the sender token through `SupplementaryGroups=cloud-alerts`; the two report monitors
need the network for the sender, so they no longer use `PrivateNetwork`.

## Configuration

```json
[
  {"name": "Website", "url": "https://example.com/", "statuses": [200], "minimum_certificate_days": 21},
  {"name": "Document manager", "url": "https://dms.example.com/", "statuses": [302]},
  {"name": "App link proof", "url": "https://erp.example.com/.well-known/assetlinks.json", "statuses": [200]},
  {"name": "Storage host", "kind": "tcp", "host": "storage.example.com", "port": 443}
]
```

Every HTTPS target's certificate is checked: it is reported down when it expires within `minimum_certificate_days`
(default **21**, `CERTIFICATE_DAYS` in `https_probe.py`; range 1 to 90). Owner, 1 December 2026: no separate
reminder, three weeks to fix a failed renewal. Before, a target without the setting was not checked.

Install and enable `cloud-backup-monitor.timer` only where the production
backup reports are written. Enable `cloud-restore-drill-monitor.timer` on
the test host. Their units read the existing private reports every five
minutes, with freshness limits of 26 hours and eight days respectively. If
the report directories differ, configure the service command accordingly.
The checks do not start backup or restore jobs. TCP checks establish that a
private port accepts connections. Storage pools on the NAS: see "TrueNAS pool space" below; keep the NAS's native alerts too.

## TrueNAS pool space (P255)

On 15 December 2026 the NAS pool that holds the VMs filled up (0 B free) and TrueNAS paused the test VM and the other
VMs. TrueNAS's own capacity alert mails only the NAS's own admin user, so nothing reached the alert inbox.
`truenas_pool_probe.py` reads every pool's size and allocation from the NAS's websocket API (`pool.query`, allowed
to a Read-Only Administrator key) with the client and certificate pinning of `tools/truenas_versions.py`, and prints
one line per pool, `OK vmpool 66.2% used (155.3 GiB free)` or `DOWN vmpool 91.0% used (41.2 GiB free)`.

| Exit | Meaning | Alert (key `storage-pool`) |
|:--|:--|:--|
| 0 | every pool below the warning line | resolved |
| 1 | a pool at or above the warning line | warning |
| 2 | the check could not run: no key, no NAS address, a bad config, the NAS unreachable, a pool without a size | warning |
| 3 | a pool at or above the critical line | critical (mailed at once) |

**Settings** (`/etc/cloud-monitoring/storage-pools.json`, optional, readable by the service; a missing file means
the defaults). The defaults are in one place, `DEFAULTS` in the probe, and the limits in `LIMITS`; a value outside
them stops the check with exit 2, so a bad setting is itself reported.

| Setting | Default | Range |
|:--|:--|:--|
| `warning_percent` | 80 | 50 to 95 |
| `critical_percent` | 90 | above `warning_percent`, at most 98 |
| `truenas` (`url`, `cert_sha256`) | the upstream watch's profile (`/etc/upstream-watch/profile.json`) | a `wss://` address |

**Install** (on the test VM, where the sender and the upstream watch already are): copy `truenas_pool_probe.py` and
`tools/truenas_versions.py` to `/opt/cloud-monitoring`, the two unit files to `/etc/systemd/system`, then
`systemctl daemon-reload && systemctl enable --now cloud-storage-pool-monitor.timer` (every five minutes). The unit
takes the read-only key the upstream watch uses (P130), `/etc/credstore/upstream-watch.truenas-api-key` (root-only),
with `ImportCredential`: without the file the probe still runs and reports "no TrueNAS API key file" to the inbox,
where `LoadCredential` would make the unit fail before anything is reported. `--pools-json FILE` reads a saved
`pool.query` answer instead of the NAS, for drills.

**TrueNAS's own mail stays the backup.** The check runs on the test VM, which is itself a VM on the pool it watches:
when the pool is full, TrueNAS pauses the test VM and this check stops with it. Keep TrueNAS's own `ZpoolCapacity`
alert and its mail to the NAS admin on; it is the alert that still arrives then. A check that stops running is not
alerted by this unit.

**Freeing space in the guests:** the VM guests on the NAS run `fstrim` daily at 01:30, before TrueNAS's 02:00
snapshots (`deployment/vm-guest/fstrim.timer.d/`, guide `docs/guides/operations-test-site.md`), so blocks the guests
deleted are returned to the pool before a snapshot keeps them.

## Tests

Run `python3 tests/test_https_monitor.py` and `python3 tests/test_truenas_pool_probe.py` from the repository root.

Check locally with `python3 https_probe.py targets.json`. Exit status 1
means at least one probe failed, and status 2 means the configuration is
invalid. Enable the timer with `systemctl enable --now cloud-https-monitor.timer`.
Read the checks through `journalctl -u cloud-https-monitor.service`.
This module provides probe results for an operator or notification integration; here the alert inbox.

## Licenses

The module uses the repository license and ships no external dependencies.

AI-assisted development by Codex; the alert-sender wiring (P72) by Claude Code.

## Metrics and logs

The Compose files in `observability/` use immutable upstream images for
Prometheus, Grafana, Loki, Alloy, node_exporter and cAdvisor. Start the
dashboard and storage components with the `central` profile. The default
bindings are loopback. Use a private HTTPS proxy for the dashboard. Keep
the required `admin_password` file, deployment URL and private scrape target
addresses outside Git. Set the password file to root:root and mode 0440 for the pinned Grafana
image, which runs with GID 0. Verify the configured administrator can
sign in before enabling the private proxy. Never include credentials in metric labels or logs.

Every service uses `restart: always` (P57, 26 November 2026): after a production reboot Prometheus once stayed
down for 26 minutes although it had `unless-stopped`, and with it every metric alert. `always` starts a container
whenever Docker starts, whatever happened before, so on a host that runs only the exporters, **remove** the four
central containers instead of leaving them stopped: `docker compose rm -s -f prometheus loki alloy grafana`
(their named volumes stay). The host's boot check also starts, once, any container that ran before a reboot and
did not come back (`tools/host_check.py`).

The exporters can run alone on a watched host. Where a remote Prometheus
requires access, set `METRICS_BIND` to its private network address. cAdvisor
uses read-only host mounts and local Docker and containerd sockets to read
container metrics. cAdvisor collects CPU, memory, network and OOM metrics.
Host disk capacity is collected by node_exporter. Keep the exporters isolated from application networks.
Allow access to the exporter ports only over the private monitoring network.

Prometheus keeps 14 days of metrics up to its configured size limit.
Loki keeps the allowlisted monitoring journal streams for seven days. Alloy
collects the HTTPS, backup and restore monitor units. The initial deployment
does not ingest arbitrary application logs. The dashboard and Prometheus
rules cover host capacity, exporter reachability and container usage.
The rules are visible through Prometheus. No external alert channel is
configured by this module.

For a local test, run `docker compose --profile central config --quiet`,
check the Prometheus config and rules with `promtool`, and verify a fresh
Prometheus sample and a Loki query against the running collectors.
