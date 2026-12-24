# Admin board (P196)

An **Admin** application (a gear) in the Desk menu, for administrators: the first page to open, read only. Development
is assisted by AI agents (Claude Code).

## Purpose

- **One place to look first:** open alerts by severity, the newest open alerts, which sources report to the alert
  inbox and whether each is all passing, the private network's device totals, and the admin tool links.
- **Nothing is changed here.** Each change is made on the page that owns it: Devices (`/private-network`) for
  devices, Alerts (`/admin-alerts`) for the inbox. The board links to both.
- **Only what already reports.** Backups, the drift check and the monitoring checks show up as rows once they report
  to the alert inbox. The board measures nothing itself, so there is nothing to keep in step with them.

## Contents

- `rules.py`: the counts, the per-source rows, the newest open alerts, the device totals and the links (no Frappe;
  unit-tested).
- `api.py`: who may see it (the alert inbox's admin role, checked on every call), the reads, and `board` (the same
  data as a call).
- `desk.py`: the Desk menu entry and, since P369 step 1, its tabs: Admin and Alerts (the alert inbox's admin role),
  Devices (the private network's rule), Thin clients (`sections`: Thin clients, Sessions, LocalSend transfers, each
  with its page's rule). The entry exists when the person may open at least one tab; it opens on the first.
- `api.py` `badges` (GET, P369): the open alerts this person has not seen yet and the thin clients waiting, for the
  badges on the icon and the tabs; `None` where the person may not see them.
- `../www/thin-clients.html`, `../www/thin_clients.py`, `../public/thin_client_sessions/thin-clients.js`: the tab
  "Thin clients" (`/thin-clients`), P369.
- `../www/admin-board.html`, `../www/admin_board.py`: the page (`/admin-board`), with no form and no script.
- `../public/app-logos/admin.svg`: the gear.

## Requirements

- The admin alert inbox (`admin_alerts`) switched on; without it the entry and the page are not offered.
- For the device totals: the private network's settings and a reachable control server (see
  `private_network/README.md`). When the control server does not answer, the board says so and shows the rest.

## Configuration

No settings of its own. Who sees it is the alert inbox's role (`cloud_alerts.role`, default System Manager). The tool
links are the inbox's `cloud_alerts.links`. The board shows the five newest open alerts (`rules.TOP_OPEN`).

## Tests

`tests/test_admin_board.py`: the counts and rows on plain data, and the real module on a fake site (who is refused
before anything is read, device totals, a control server that is down, the gear shown to administrators only, and
that the page has no form or script).

## Reuse

Depends on the admin alert inbox and, optionally, on the Devices module. `rules.py` takes plain rows and can be used
by another app as it is.

## Licenses

Our code: AGPL-3.0-or-later, as the repository. No third-party code. The gear is our own.
