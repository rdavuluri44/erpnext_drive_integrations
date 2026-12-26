# Headscale (the private network's own control server, P29)

Written with AI assistance (Claude). Chosen by the owner on 6 December 2026 over NetBird (comparison in
`docs/decisions.md`). **Runs on the test VM (trial) and on production at its own name since 7 December 2026 (rendered by `render.py`).**

## Purpose

Headscale is the open-source, self-hosted control server that Tailscale's clients can use instead of Tailscale's
hosted service. It decides which devices join the private network, gives each an address, and applies the access
policy. The phone app, the thin-client image and the Windows client (P198) carry their own node; this module
stands up the server, its policy and the approval service.

## Contents

- `compose.yml`: one container, the image pinned by version and digest, bound to one host address only.
- `config.yaml.template`: the server's settings; every `__NAME__` comes from the deployment profile. No secret.
- `policy.hujson`: the access policy (deny by default; tags decide who reaches what). P374: `tag:server` reaches a
  thin client only on UDP 53317 (`"proto": "udp"`), for the signed nudge. The Windows clients
  (`tag:desktopclient`, P198) reach the ERP on TCP 443, the call server on the ERP's node on UDP 7882 (calls in Chat) and, with the thin clients, each other's LocalSend port (TCP 53317);
  they sign in through a gate of their own (`tag:signin-gate-desktop`, TCP 443) and never reach the thin clients' gate, nor a thin client theirs. Only `tag:support-relay` (`integrations/support-relay/`) reaches the viewing port (TCP 5900) of
  a thin client or a Windows client, and nothing else: the administrators' own rules leave port 5900 out on every node, since
  Headscale has no "deny" (P347; owner, 26 December 2026).
- `systemd/thinclient-settings-publisher.service` (P374): the settings publisher (`integrations/thinclient/settings_publisher.py`)
  on the settings server: the ERP's web sites list is signed there with the settings key, which never leaves the host,
  then the thin clients are nudged. Its own user, the ERP token's SHA-256 as a systemd credential, private network
  only. Install: SOP "Thin client images and sticks", "The web sites list from the ERP". It takes the "Upload files" and
  "Download files" ticks (`upload_sites`, `download_sites`; a list left out stays left out, `[]` stays `[]`) and the
  thin client's own limits (100 sites, 400 hosts); bodies up to 512 KB. **Install it before the ERP release with the
  ticks**: an older publisher refuses the ERP's new body, and every save on the Websites page says "Not saved"
  (guide "Thin clients", section 23c).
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

- `thinclient_approval.py` and `systemd/headscale-thinclient-approval.service`: the thin-client approval service
  (P234): the ERP's only way to approve a waiting thin client, so the ERP never holds the Headscale key (below).

- `settings.compose.yml` and `settings-nginx.conf`: a small read-only web server for the thin clients (P194). It serves
  only the signed settings file, its signature and the start-screen logo under `/thinclient/settings/`, and the
  sticks' signed updates under `/thinclient/updates/` (`latest.json`, its signature and per version the three system
  files; owner, 9 December 2026), and for administrators each release's stick image under `/thinclient/sticks/<version>/`
  and `/thinclient/sticks/latest/` (P225, owner, 12 December 2026: kept downloadable, with range requests so a broken
  download continues; only on the private network, the public route does not send that path there; since P239,
  13 December 2026, compressed: `stick.img.xz` with `stick.img.xz.sha256` and `stick.img.sha256`, the raw `stick.img`
  still served where a version's folder has it). Folders:
  `SETTINGS_FOLDER`, `UPDATES_FOLDER` and `STICKS_FOLDER`. The route sends both paths there when
  the profile names `settings_port`. It also **takes the thin clients' support reports** (owner, 10 December 2026):
  `PUT /thinclient/reports/<node name>/report.txt`, at most 256 KB, never served back, into `REPORTS_FOLDER` (the only
  writable folder; owned by nginx's uid 101, with `.incoming/` inside). The route sends that path there only when the
  profile also names `reports_from`, the sign-in gate's internal address, and admits it only from that address
  (`ipAllowList`), so only an approved thin client, through the gate, can send one. Since P240 (delta updates, owner,
  13 December 2026) each version folder under `/thinclient/updates/` also serves `filesystem.squashfs.chunks`, the
  system image's piece index that the signed list names; a thin client then fetches only the pieces it lacks, as byte
  ranges of `filesystem.squashfs`, which nginx answers itself for static files.
- `signin-gate.compose.yml` and `signin-gate-nginx.conf`: the sign-in gate (P193), a private-network node
  (`tag:signin-gate`, reachable only from thin clients) that passes sign-in connections unchanged to the proxy from
  one fixed internal address, so the sign-in service can tell a thin client's sign-in from any other
  (`docs/guides/thin-client-only.md`).
- `signin-gate-desktop.compose.yml`: the same for the Windows clients (P198): a node of its own (`tag:signin-gate-desktop`,
  reachable only from `tag:desktopclient`, on 443) with a fixed address of its own. Never one gate for both, or "thin client
  only" would let in a PC. ERP Desktop's `hosts` sends the sign-in host there: `<sign-in host>:443=<this node's private address>:443`.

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
   **A thin client's build VM (P279)** joins as its own machine with its own key, never ephemeral (it keeps its node
   state on its data disk and comes back after every on-demand start): `headscale preauthkeys create --user <id>
   --expiration 1h --tags tag:builder`, written straight to a root-only file on the admin's machine (never printed or
   pasted into a chat), then `ssh root@<thin client> thinclient-buildvm join < keyfile` over the private network (P287's
   admin SSH) and the file deleted. The thin client keeps it, root only, until the VM's next start, gives it to the VM
   once and deletes it; the VM is named `builder-<last six hex digits of the thin client's wired card>`. The policy lets
   only `tag:admin-builder` reach `tag:builder:22`; a build VM reaches nothing. See `docs/sop/private-network-devices.md`.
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

## The thin-client approval service (P234)

The admin approves a waiting thin client or Windows client on the ERP's page "Thin clients waiting", after the person at the PC reads
the code out over the phone (guide `docs/guides/thin-clients.md`, section 4; SOP `docs/sop/thin-client-approval.md`).
Headscale 0.29.8 has no scoped API keys: every key may do everything. So the ERP gets no key; this service on the
Headscale host holds one and does five things (the third, `/renew`, since P366; approving and renewing a Windows client
since P198). Headscale 0.29.8 also cannot list waiting requests, so the list on the
ERP's page comes from the thin clients themselves (each tells the ERP its code, name and machine key while it waits);
this service only acts on a code the ERP sends.

- `POST /approve` with exactly `{"code", "machine_key", "name"}` and `Authorization: Bearer <the ERP's token>`:
  1. the name must be a thin client's (`<THINCLIENT_NAME_PREFIX>-` and six hex digits, `-weak` allowed), and the
     day's count under `APPROVALS_PER_DAY_MAX`;
  2. `POST /api/v1/auth/register` with the code, under `HEADSCALE_USER` (a user the policy gives no rights);
  3. the registered device's machine key must start with `machine_key` (else it is deleted: `key_mismatch`), its name
     must be `name`, and it may carry no tag but `tag:thinclient` (else undone: deleted, or expired if it had a tag:
     `not_a_thin_client`);
  4. `POST /api/v1/node/<id>/tags` with `["tag:thinclient"]` (a constant), then the expiry now +
     `HEADSCALE_THINCLIENT_EXPIRY_DAYS`.
  Answers: `200 {"ok": true, "node_id", "name", "until", "approved_today"}`, or `{"ok": false, "code"}` with
  `bad_request` (400), `unauthorised` (401), `not_allowed_from` (403), `unknown_code` (404), `key_mismatch` and
  `not_a_thin_client` (409), `daily_limit` (429), `headscale_unreachable` (502), or `headscale_refused` with
  Headscale's own status. Should tagging fail after the register, the device stays under `HEADSCALE_USER`, which the
  policy gives no rights: it reaches nothing until an administrator tags or deletes it.
- `POST /approve-desktopclient` with the same three fields and, if the client has one, `renew_key` (P198): the same steps for a **Windows client**,
  with `tag:desktopclient` and `HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS`. The path the ERP calls decides the tag, so what
  the administrator approves decides it, not what the device says of itself. The name must be a Windows client's
  (`wc-` and eight hex digits), and a device that already has another tag is refused: `not_a_desktop_client` (409),
  undone as above. A Windows client's name is refused by `/approve`. Its values are in `desktopclient_approval.py`,
  installed beside `thinclient_approval.py`. The ERP calls it when the waiting device's
  name is a Windows client's (`private_network/thinclient_approval.py`).
  - `renew_key` is the public half of the client's signing key: 64 hex digits (Ed25519) or `p256:04` and 128 (in the PC's security
    chip, as the client says). The service keeps its kind (`windows`, `tpm`, `none`) and SHA-256 by device number in
    `desktopclient-keys.json` in its state folder, never the key. **A key is never swapped:** a renewal with another key, or none, is
    refused `key_changed`. A client approved before this was recorded gets its key recorded at its first renewal.
  - If that file cannot be read, both Windows client calls answer `keys_unreadable` (503) and nothing is approved; thin
    clients are not affected. Restore the file, or delete it: each client's key is then recorded anew at its next renewal.
  - **Update this service before the ERP:** the older one refuses the new field (`bad_request`).
- `POST /reject` with exactly `{"code"}`: `POST /api/v1/auth/reject`, so the waiting request is turned down; it
  registers nothing. A code Headscale no longer has: `unknown_code` (404).
- `POST /renew` with exactly `{"machine_key", "name"}` (P366 step 4, owner, 23 December 2026: a thin client its TPM
  proved renews its key at start): exactly one node with that machine key and name, tagged `tag:thinclient` only and
  not yet expired, gets its expiry set to now + `HEADSCALE_THINCLIENT_EXPIRY_DAYS`. It registers, tags and deletes
  nothing. The ERP calls it only after the TPM proof passed (`private_network/tpm.py`). Refusals `unknown_node` (404),
  `not_a_thin_client` and `node_expired` (409, an expired node needs an approval), `daily_limit` (429, its own count
  under `RENEWALS_PER_DAY_MAX`).
- `POST /renew-desktopclient` with `{"node_id", "machine_key", "name"}` and `renew_key` (P198; owner, 25 December 2026): the
  **Windows client** the ERP was given at the approval gets its expiry set to now +
  `HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS`, never more. `200 {"ok": true, "node_id", "name", "until"}`. It registers, tags
  and deletes nothing. Refusals: `unknown_node` (404: no node has this id, machine key and name: removed, or approved
  again); `not_a_desktop_client` (409: not exactly `tag:desktopclient`, or another kind of name); `node_expired` (409: it
  ran out or an administrator ended it, and needs an approval); `key_changed` (409, above); `renewed_recently` (409: its end is already later than one
  period less 20 hours, so nothing is changed); `daily_limit` (429, its own count under `RENEWALS_PER_DAY_MAX`); and the
  codes every call has.
  - **What the service does not decide:** that the request comes from that very PC, and for which person. The ERP does: the
    PC proves itself with a signing key whose public half the approval bound to the node
    (`integrations/desktop-client/node/README.md`, "Renewal").
  - Headscale 0.29.8 **revives** an expired node when its expiry is moved on, and has no "only if unchanged". The service
    reads the node just before it writes. Seen on the real Headscale (25 December 2026): a node an administrator **ends**
    between the two is back for a full period, without a new approval; one that is **deleted** in between stays deleted, and the
    service answers `headscale_refused` with status 500. So the ERP must drop its own record of the client before it ends
    the node, under the lock its renewals take; and an administrator who ends a node on the server itself, past the ERP,
    looks once more afterwards, or deletes it.
- `GET /healthz`: `{"ok": true}`. Nothing else is served.
- It answers only addresses in `APPROVAL_ALLOW_FROM` (its own check) and systemd's IP firewall allows only what the
  drop-in `allow.conf` lists (the ERP's addresses, Headscale's address, and, with Docker's published port, the
  Headscale container's own addresses). One request at a time, a body of at most 1 KB, 10 seconds per request.
- Its journal names the device number and name for each approval and the code of each refusal, never the code, key
  or token. Install, rotate and remove: the SOP, sections C and D.

| Setting | Where | Default | Allowed |
|:--|:--|:--|:--|
| `APPROVAL_BIND` | `/etc/headscale-thinclient-approval.env`, required | none | one local address; never `0.0.0.0` |
| `APPROVAL_PORT` | same | 8087 | 1024 to 65535 |
| `APPROVAL_ALLOW_FROM` | same, required | none | the ERP's addresses, comma-separated |
| `HEADSCALE_URL` | same | none | `https://...`, or `http://` on a loopback, private or 100.64.0.0/10 address |
| `HEADSCALE_USER` | same | `thinclient-approvals` | a Headscale user name |
| `THINCLIENT_NAME_PREFIX` | same | `thinclient` | lower-case letters, digits and `-` |
| `APPROVALS_PER_DAY_MAX` | same | 100 | 1 to 100 (the ERP's own `thinclient_approvals_per_day` is usually lower) |
| `RENEWALS_PER_DAY_MAX` | same | 500 | 1 to 2000 (P366: one renewal per thin client start); the Windows clients' renewals: the same limit, counted apart |
| `HEADSCALE_THINCLIENT_EXPIRY_DAYS` | `/etc/headscale-thinclient.env` (shared with the expiry job) | 30 | 1 to 365 |
| `HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS` | same (shared with the expiry job) | 30 | 1 to 365; the Windows clients' (P198) |
| `headscale-api-key`, `erp-token-sha256` | root-only files in `/etc/headscale-thinclient-approval/`, passed with `LoadCredential=` | none | a Headscale API key; the SHA-256 (hex) of the ERP's token |

**Tried on the test VM, 13 December 2026** (Headscale `v0.29.8`, Tailscale `v1.104.4` stand-ins in userspace
containers, the test ERP): the service under the unit, the ERP's backend reaching it and nothing else; the results
of the admin's page are in the pull request of P234 (stand-in thin clients announced, refused, approved with the typed
match, a wrong match and another machine key refused) and the typed code (`approve-thinclient.sh`) approved one. All
removed afterwards, with the temporary key expired. Found: Docker's published port reaches the container's own
address, which the firewall drop-in must allow.

## The desks' keys (P295): removed

**Removed completely (owner, 19 December 2026: "remove it completely").** A service here once made single-use keys
for the desks of a multi-desk PC, so a desk would join without its own approval code. It needed a Headscale API key
with full control of the private network kept on the server, so the owner chose a one-time approval per desk instead
and then had the service taken out: no service, no unit, no sign-in gate port 8088 and no policy line for it remain.
Each desk of a multi-desk PC shows its own approval code once and is approved as any thin client; the administrator
deletes the node of a removed desk in the node list (SOP `docs/sop/thin-client-approval.md` section C2). Decision log
"Desk screens and the desks' keys removed" (19 December 2026).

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
SSH, and reaches nothing itself (owner, 8 December 2026), and that the Windows client (`tag:desktopclient`, P198)
reaches only the ERP on TCP 443, the call server's UDP port 7882 there and the LocalSend port of Windows clients and thin clients, never the sign-in gate. The behaviour of the running server
(health, a node joining, the policy applied) is tried on the test VM, not by this test.

`trial/real_headscale.py` runs the real Headscale release (the version of `compose.yml`), the approval service and real
nodes on 127.0.0.1 of GitHub's runner (`.github/workflows/headscale-real.yml`; not meant for a computer in use): a Windows
client approved and renewed; every refusal, with the node as it was; an administrator who ends or deletes the node between
the service's check and its write; the policy, by Headscale's own filter rules and by what really gets through; the policy of a
pause loaded into the running server, and back. Another Headscale version: change it in the workflow too, which fails
until then.

`python3 -m unittest tests.test_thinclient_approval` checks the approval service (only `tag:thinclient`, the
checks after the register, the refusal, the secret, the addresses, the daily cap, the settings and the unit's
hardening), the ERP's page calls, and `approve-thinclient.sh` with a fake `docker` (P234).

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
