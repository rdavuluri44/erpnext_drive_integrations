# Headscale (the private network's own control server, P29)

Written with AI assistance (Claude). Chosen by the owner on 6 December 2026 over NetBird (comparison in
`docs/decisions.md`). **Runs on the test VM (trial) and on production at its own name since 7 December 2026 (rendered by `render.py`).**

## Purpose

Headscale is the open-source, self-hosted control server that Tailscale's clients can use instead of Tailscale's
hosted service. It decides which devices join the private network, gives each an address, and applies the access
policy. The phone app and the thin-client image will carry their own node (P191); until they do, this module only
stands up the server and its policy.

## Contents

- `compose.yml`: one container, the image pinned by version and digest, bound to one host address only.
- `config.yaml.template`: the server's settings; every `__NAME__` comes from the deployment profile. No secret.
- `policy.hujson`: the access policy (deny by default; tags decide who reaches what).
- `expire_thinclients.py` and `systemd/headscale-thinclient-expiry.*`: an hourly job that gives every `tag:thinclient`
  node without an expiry one of now + `HEADSCALE_THINCLIENT_EXPIRY_DAYS` (Headscale gives a node joined with a key
  none). Install: copy the script to `/opt/headscale/`, the two units to `/etc/systemd/system/`, then
  `systemctl enable --now headscale-thinclient-expiry.timer`.
- `duplicate_nodes.py` and `systemd/headscale-duplicate-nodes.*` (P227): every minute, reads Headscale's own
  connection page (`/debug/batcher` on the metrics address `127.0.0.1:9090`, inside the container's network only,
  reached with `nsenter`; never published) and raises a critical alert (`headscale-duplicate-node`) through the alert
  sender when one node has held two or more connections for `HEADSCALE_DUPLICATE_MINUTES`: one identity in use on two
  machines, a copied stick. It prints node ids and names only and changes nothing in Headscale; the administrator
  removes the node (SOP "Thin client images and sticks", "A node connected from two machines"). Install: copy the
  script to `/opt/headscale/`, the two units to `/etc/systemd/system/`, then
  `systemctl enable --now headscale-duplicate-nodes.timer` (the alert sender must be installed first:
  `docs/guides/admin-alerts.md`). It relies on the page's wording in Headscale v0.29.8: re-check at every upgrade
  (register HEADSCALE-2).

- `settings.compose.yml` and `settings-nginx.conf`: a small read-only web server for the thin clients (P194). It serves
  only the signed settings file, its signature and the start-screen logo under `/thinclient/settings/`, and the
  sticks' signed updates under `/thinclient/updates/` (`latest.json`, its signature and per version the three system
  files; owner, 9 December 2026). Folders: `SETTINGS_FOLDER` and `UPDATES_FOLDER`. The route sends both paths there when
  the profile names `settings_port`. It also **takes the thin clients' support reports** (owner, 10 December 2026):
  `PUT /thinclient/reports/<node name>/report.txt`, at most 256 KB, never served back, into `REPORTS_FOLDER` (the only
  writable folder; owned by nginx's uid 101, with `.incoming/` inside). The route sends that path there only when the
  profile also names `reports_from`, the sign-in gate's internal address, and admits it only from that address
  (`ipAllowList`), so only an approved thin client, through the gate, can send one.
- `signin-gate.compose.yml` and `signin-gate-nginx.conf`: the sign-in gate (P193), a private-network node
  (`tag:signin-gate`, reachable only from thin clients) that passes sign-in connections unchanged to the proxy from
  one fixed internal address, so the sign-in service can tell a thin client's sign-in from any other
  (`docs/guides/thin-client-only.md`).

## Requirements

Docker with Compose; one address to bind (the host's own private-network address on the test VM); a public HTTPS
name for `server_url` once phones outside the private network must join (a proxy route, a separate decision);
the sign-in service (authentik) client for the optional sign-in section.

## Configuration

| Setting | Where | Default | Allowed |
|:--|:--|:--|:--|
| `HEADSCALE_BIND` | environment, required | none | one local address; never `0.0.0.0` |
| `HEADSCALE_PORT` | environment | 8085 | 1024 to 65535 |
| `HEADSCALE_CONFIG`, `HEADSCALE_POLICY` | environment | `./config.yaml`, `./policy.hujson` | file paths |
| `server_url`, `base_domain` | config | from the profile | an HTTPS address; a name different from the server's |
| `prefixes.v4` | config | `100.100.0.0/16` | a range inside 100.64.0.0/10 that the company's existing private network does not use |
| `node.ephemeral.inactivity_timeout` | config | 30m | a removed phone's node is deleted after this idle time |
| `HEADSCALE_THINCLIENT_EXPIRY_DAYS` | `/etc/headscale-thinclient.env`, read by `expire_thinclients.py` | 30 | 1 to 365 days; a thin-client node must join again with a fresh single-use key after this (owner, 7 December 2026) |
| `HEADSCALE_DUPLICATE_MINUTES` | `/etc/headscale-thinclient.env`, read by `duplicate_nodes.py` | 5 | 2 to 60 minutes one node must hold two or more connections before the alert; shorter than 2 would alert on a PC whose network dropped and came back (P227) |

## Reuse

1. Render the three files from a profile: `python3 integrations/headscale/render.py --profile PROFILE.json --output DIR`.
   It writes `config.yaml`, `policy.hujson` and `cloud-headscale.yaml` (the proxy route, for the proxy's dynamic
   folder); keep them and the profile out of Git (the profile lives with the deployment's private records).
2. `HEADSCALE_BIND=<address> docker compose up -d`; `docker compose exec headscale headscale health`.
3. Make a user, then a **single-use, short-lived, tagged key**:
   `headscale users create <name>` and `headscale preauthkeys create --user <id> --expiration 10m --tags tag:phone`
   (add `--ephemeral` for a phone's node). The key is handed to the app's own sign-in step, never typed by a person.
4. Join a trial node with a Tailscale client and `--login-server <server_url> --auth-key <key>`; check that it gets
   an address inside `prefixes.v4`, and that the policy allows only what `policy.hujson` lists.

## Profile (render.py)

| Key | Default | Allowed |
|:--|:--|:--|
| `server_url` | none, required | an `https://` address with no path |
| `base_domain` | none, required | a domain name different from the server's host |
| `prefix_v4` | `100.100.0.0/16` | a range inside 100.64.0.0/10 |
| `bind` | none (no route written without it) | one IP address: the host's private-network address |
| `port` | 8085 | 1024 to 65535 |
| `cert_resolver` | `letsencrypt` | the proxy's certificate resolver name |
| `admins` | none | sign-in user names added to `group:admins`; required when `oidc` is set |
| `oidc` | none (sign-in off) | `issuer` (https), `client_id`, `allowed_groups` (group names) |

The profile never holds a credential: `render.py` refuses keys named like one. The sign-in client's key is a
root-only file copied into the data volume as `/var/lib/headscale/oidc-client-secret`. `group:admins` gets the
profile's names; the repository's `policy.hujson` names nobody, and lets `group:admins` reach every node.

## Backup, probe and drift check (P201)

`render.py` writes `rendered-from.json` with the repository commit next to the rendered files; the drift check reads
it. Only a clean, committed checkout is rendered. The data volume is in the nightly backup (stop-and-copy) and its
database in the restore drill; the server's health address is in the outside probe. Recovery:
`docs/sop/private-network-server-recovery.md`.

## Safety notes

- The trial is a separate network. The test VM does not join it. The company's existing private network is not changed.
- Tailscale's own diagnostics: nodes built on Tailscale's libraries send logs to Tailscale unless switched off
  (`TS_NO_LOGS_NO_SUPPORT` or the library's equivalent); to settle when the app's node is built (P191).
- Update with a new pinned version; read the release notes (a security release changes how clients must be updated).
- The backup door stays: the private network's own administrator login must not depend on the sign-in service.

## Tests

`python3 -m unittest tests.test_headscale_module` checks, without a container, that the image is pinned by version and
digest, that the one published port is bound to a required single address, that the template holds no secret, and that
the policy denies by default and lets phones reach only the servers' web port, and that a build VM (`tag:buildvm`) is reached only by a developer PC (`tag:builddev`) on
SSH, and reaches nothing itself (owner, 8 December 2026). The behaviour of the running server
(health, a node joining, the policy applied) is tried on the test VM, not by this test.

**Tried on the test VM, 6 December 2026** (image `v0.29.8`, Tailscale clients `v1.104.4` in userspace containers):
`configtest` and `policy check` pass; the health address answers on the one bound address and not on the loopback; a
phone-tagged and a thin-client-tagged node each joined with a single-use, ephemeral, 10-minute tagged key, got an
address in `100.100.0.0/16`, and the phone could not reach the thin client ("no matching peer"); the test nodes were
removed afterwards.

**Sign-in through authentik, tried on the test VM, 7 December 2026:** a confidential client with PKCE (S256), scopes
`openid email profile`, and a strict redirect to the server's `/oidc/callback` on its plain private-network address (no
HTTPS name was needed for the test). A person signed in with a passkey under the normal flow, Headscale made a user and a
node in the address range, and the policy then allowed admin to server, admin to thin client and phone to server and
refused phone to thin client, phone to admin and thin client to phone, tested with real connections to port 443. A user
outside `allowed_groups` was refused ("not in any allowed group") and no node was made. The test objects were removed
afterwards. Things found:
- A provider made through the API or a script needs its grant types set explicitly (`authorization_code` and
  `refresh_token`). Empty means "Invalid grant_type" and a 403 at the callback; the admin screen sets them itself.
- authentik sends group *names* in the `groups` claim, so `allowed_groups` works by name. Headscale maps *users*, not
  groups, so the policy's `group:admins` stays a hand-written list of users.
- `email_verified` is false by default in authentik. It did not block sign-in here, because no `allowed_users` or
  `allowed_domains` was set; check Headscale's handling before using either.
- The client's secret file is read from the data volume (`/var/lib/headscale/oidc-client-secret`), root-only, never in
  the template.

**Not tried:** a public HTTPS name, a phone outside the private network, the apps' embedded nodes, a restart of the
server with nodes joined.

## Licenses

Headscale: BSD-3-Clause, https://github.com/juanfont/headscale, v0.29.8 (26 November 2026). Minimum Tailscale
client: 1.80.0 (1.104.4 or newer for the SSH fixes of 0.29.7). This module's files are under the repository's
licence (AGPL-3.0-or-later).
