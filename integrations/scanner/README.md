# Shared virus scanner (`scanner`)

One ClamAV service that Drive, mail, chat and the documents app hand every incoming file to (P273). How each app
treats an infected file, who is told, and every setting with its default and range: the guide
[Virus scanning](../../docs/guides/virus-scanning.md).

## Purpose

An infected file must never reach a person through Drive, mail, chat or the documents app. Each app hands the file
to this one scanner; one set of signatures is kept fresh and watched for all of them.

## Contents

- `start.sh`: the container's start script. It writes ClamAV's three configuration files from the stack's settings
  and starts the signature updater (freshclam), the scanning daemon (clamd, TCP 3310) and the mail filter
  (clamav-milter, TCP 7357), as the image's `clamav` user; the container stops when any of them stops.
- The stack: `deployment/stacks/scanner.compose.json` (ClamAV 1.5.5 `_base`, pinned by digest; 2 GiB memory limit;
  read-only root; no published port; its own internal `scanner` network with a fixed address, and an `updates`
  network for the signature downloads only).
- The callers: `deployment/stacks/drive.compose.json` (oCIS antivirus), `integrations/mail/stalwart_bootstrap.py`
  (mail filter), `integrations/chat/configure.py` (upload check), `integrations/dms/virus_scan.py` (documents).
- The monitor: `integrations/monitoring/scanner_probe.py` and `cloud-scanner-monitor.*`.

## Requirements

Docker with Compose; outbound HTTPS from the `updates` network to ClamAV's signature mirror
(`database.clamav.net`); about 1.5 GB of memory, 1 GB of disk for the signatures, and four times the largest file to scan
free on the same volume (checked at start).

## Reuse

Deploy the stack, then point any app that speaks clamd's protocol at `clamav:3310` on the scanner network, or a
mail server's milter at the scanner's fixed address, port 7357.

## Configuration

`CI_SCANNER_CLAMAV_MAX_SCAN_MB` (100, 1 to 1000), `CI_SCANNER_CLAMAV_ALERT_OVER_LIMIT` (`no` or `yes`),
`CI_SCANNER_CLAMAV_UPDATE_CHECKS` (12, 1 to 50),
`CI_SCANNER_CLAMAV_MAIL_WHEN_DOWN` (`tempfail` or `accept`), `CI_SCANNER_CLAMAV_SUBNET` (`172.30.252.0/24`) and
`CI_SCANNER_CLAMAV_ADDRESS` (`172.30.252.10`); checked by `tools/prepare_runtime.py` and again by `start.sh`.

## Tests

`tests/test_virus_scanning.py` (a fake scanner speaking clamd's protocol; the project's own code imported for real).
On the test site the real scanner is tried with the EICAR test string, never with real malware.

## Licenses

ClamAV is GPL-2.0, run unchanged as a separate service from its official image; our files here are under this
repository's licence.

## AI-assisted development

Written with the help of AI agents; the maintainers review and stand behind every change.
