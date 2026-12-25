# Devices on the Desk (P196)

A **Devices** application in the Desk menu, for administrators: the private network's devices (the Headscale
control server's nodes), and the four things an administrator does with them, without a terminal on the server.
Development is assisted by AI agents (Claude Code).

## Purpose

- **See the devices:** name, tag, owner, addresses, online, last seen, expiry. A thin client whose PC has fewer than
  two strong hardware IDs is flagged "weak PC IDs" (the stick names itself `…-weak`, P194).
- **Approve a waiting stick** (owner, 7 December 2026): a stick moved to another PC, or one whose 30 days on the
  network ran out, shows "This stick needs an administrator's approval" and a code. The administrator types the
  code here, and again to confirm; the device joins as `tag:thinclient` with a fresh expiry. This is the page form
  of `integrations/headscale/approve-thinclient.sh` (P194).
- **Remove a device** (a lost stick, a retired PC) and **expire a device now** (it must be approved again).
- **Make a one-time key** for one new device: one tag from the allowed list, single-use, 1 to 24 hours. Shown once
  on the page, never stored or logged.
- **Every action** needs a typed confirmation (the code, the device name or the tag) and is written to the admin
  alert inbox with who did it and when, so every administrator sees it.

## Contents

- `rules.py`: settings with defaults and ranges, who may act, codes and confirmations, the device rows (no Frappe;
  unit-tested).
- `headscale.py`: the calls to Headscale's REST API (`/api/v1/node`, `auth/register`, `node/{id}/tags`,
  `node/{id}/expire`, `DELETE node/{id}`, `user`, `preauthkey`), with the API key as a bearer token; errors carry
  the status only (no Frappe; unit-tested with a fake server). Register entry HEADSCALE-1.
- `api.py`: the page's calls (`devices`, `approve`, `remove`, `expire`, `one_time_key`), checked on every call; the four
  that change something also call the presence guard of an HR approval (the key phone, a check-in today), and refuse the built-in `Administrator`
  account in a web request (`_settings_for_a_change`), which the guard would skip as system work.
- `desk.py`: the Desk menu entry, only for administrators on sites with the settings.
- `phone.py` (P241, built ahead and merged off; the owner decides the switch-on date): the key phone's single-use join key, made
  only by the narrow key service (`thinclient_approval.Service.phone_key`, never with the API key below), the call `custom_hr.api.pn_join`
  (signed by the phone key, as a decision); `people`, which names the person each phone node in the list was made for
  (`person` in `devices`); and the removal of a person's open join keys and phone nodes at a suspension, a deactivation or a new phone key
  (from `send_token.end`), and when a person who is neither HR nor the admin is left without an Employee record (`record_changed`; everyone is looked at once a day too).
  Without a record only HR or the admin may join. Off unless the Phone App Settings switch `private_network` is yes, `phones` is set below
  and the key service (`cloud_thinclient_approval`) is set (checked only there, so a wrong value never hides this page). Guide:
  `docs/guides/private-network.md`, section 8.
- `thinclient_approval.py` (no Frappe; unit-tested) and `waiting.py`: thin clients waiting for the admin's approval
  (P234; owner, 13 December 2026: "lets just keep this to admin only ... user spells out over phone to confirm").
  `announce` (open to anyone, POST `code`, `machine_key`, `name`; 300 per address per hour, at most 50 entries, kept
  in the cache) is the waiting thin client's message, once a minute; it approves nothing. `waiting_list` (GET, the
  admin) gives the entries still waiting: name, code, when it asked, the address it asked from. `approve` (POST
  `entry`, `last6`) approves only when `last6` is the end of the entry's code (letters without case), and `refuse`
  (POST `entry`) turns it down; both refuse the built-in `Administrator`, then call the presence guard, then ask the
  approval service next to Headscale (`integrations/headscale/thinclient_approval.py`). The ERP holds no Headscale
  key: only the service's address and its secret. Every approval, refusal and refused attempt goes to the Activity
  Log. Guide `docs/guides/thin-clients.md`, section 4; SOP `docs/sop/thin-client-approval.md`.
- `../www/thinclient-approvals.html`, `../www/thinclient_approvals.py`, `../public/private_network/waiting.js`: the
  page "Thin clients waiting" (`/thinclient-approvals`), in the Desk menu for the admin on sites with the service.
- `../www/private-network.html`, `../www/private_network.py`: the page (`/private-network`).
  `../public/private_network/`: its script and style.

## Requirements

- Headscale v0.29 or newer with its REST API on the address in `base_url` (register HEADSCALE-1), and an API key.
- The ERP server must reach that address; the browser never talks to the control server.
- The admin alert inbox (`admin_alerts`) for the action records; without it they go to the error log.

## Configuration

Site settings (`site_config.json`, written by the deployment profile), never in Git:

```json
"cloud_private_network": {
  "base_url": "https://vpn.example.com",
  "api_key": "<headscale apikeys create, from the password manager>",
  "role": "System Manager",
  "service_user": "admin",
  "tags": ["tag:thinclient", "tag:phone", "tag:server", "tag:admin"],
  "key_hours": 1,
  "thinclient_expiry_days": 30
}
```

| Setting | Default | Range | Who changes it |
|---|---|---|---|
| (whole block) | absent: no Devices page | `enabled: false` or `cloud_features.private_network: false` turns it off | operator |
| `base_url` | none (required) | https on any name; http only on a private or tailnet address | operator |
| `api_key` | none (required) | a Headscale API key (secret; never shown, logged or returned) | operator |
| `role` | `System Manager` | a role name | owner |
| `service_user` | `admin` | the Headscale user that owns tagged devices | operator |
| `tags` | the four policy tags | 1 to 12 tags like `tag:thinclient` | owner |
| `key_hours` | 1 | 1 to 24 (the page may ask for any value in the range) | admin, per key |
| `thinclient_expiry_days` | 30 | 1 to 365 | owner |
| `phones` | absent: phones do not join | `control_url` (a plain https address, the control server for the phone's node) and `server_address` (`100.x.y.z:443` inside 100.64.0.0/10, this server on the private network; port 443 only) | operator |

**Thin clients waiting (P234)** has its own block, independent of `cloud_private_network`:

```json
"cloud_thinclient_approval": {
  "url": "http://100.64.0.5:8087",
  "token": "<the ERP's secret for the approval service, from the password manager>"
}
```

| Setting | Default | Range | Who changes it |
|---|---|---|---|
| (whole block) | absent: no page; the calls answer `not_available` | `enabled: false` turns it off | operator |
| `url` | none (required) | https on any name; http only on a private or tailnet address | operator |
| `phone_token` | absent: phones never join; taken out of a working setting, no phone node is removed either | the key service's second token (32+ characters, never the same as `token`), for phones' join keys only (P241; SOP `thin-client-approval.md` C1) | operator |
| `token` | none (required) | 32 to 200 characters of `A-Z a-z 0-9 . _ ~ -` (secret; never shown, logged or returned) | operator |
| `thinclient_waiting_minutes` (Phone App Settings) | 30 | 5 to 120 | admin |

The API key: `headscale apikeys create --expiration 90d` on the control server, kept in the password manager and the
deployment profile; rotate it before it expires (`docs/sop/private-network-devices.md`).

## Tests

`tests/test_private_network.py`: the settings and their ranges, who may act, codes and confirmations, the REST calls
against a fake control server, and the page's calls on a fake site with the real module (the API key and the
one-time key never reach a record).
`tests/test_thinclient_approval.py`: the approval service, the rules, and `announce`, `waiting_list`, `approve`
and `refuse` on a fake site (the admin, the typed match, the expiry, the listing, the log).

## Reuse

Independent of the rest of the add-on apart from the Desk menu entry and the admin alert inbox (without the inbox,
actions go to the error log). `rules.py` and `headscale.py` can be used by another Frappe app as they are.

## Licenses

Our code: AGPL-3.0-or-later, as the repository. It calls Headscale (BSD-3-Clause) over its API; no Headscale code is
copied. The Devices logo is our own.
