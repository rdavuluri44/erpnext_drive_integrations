# The private network: Headscale

**State:** the control server is chosen (owner, 6 December 2026) and a trial module is built and tried on the test
VM. **Nothing is on production**, and no phone app or thin-client image carries a node yet. Sign-in through the
sign-in service was tried on the test VM on 7 December 2026 and works. Last checked against branch `p29/headscale-trial`
on 7 December 2026.

## 1. What it is for, and who uses it

The private network (a tailnet) lets phones, thin clients and admin tools reach our servers without those servers
being open to the whole internet. Headscale is the control server: it decides which devices belong to the network,
hands out their addresses and keys, and applies the access policy. We run our own instead of the vendor's, so keys
and the list of devices stay with us.

- **The owner:** decides where it runs and which stage of closing the public side comes next (P191).
- **The operator:** deploys it from this repository, creates users and enrolment keys, and removes devices.
- **An administrator:** reviews the devices on the network and reaches one when support is needed (the admin desk
  icon is planned, P191).
- **A user:** never meets it. The phone app and the thin-client image will carry the client themselves (P191).

## 2. Setting it up from scratch

For the trial (a production placement repeats the same steps after merge and test, under the release rule):
1. Render `integrations/headscale/config.yaml.template` from the deployment profile: the server's address
   (`__SERVER_URL__`) and a base domain (`__BASE_DOMAIN__`). No secret goes into the file.
2. Choose the address the server binds to (`HEADSCALE_BIND`). It has no default: the stack refuses to start
   without it, so the server is never published on every address by accident. The port defaults to 8085.
3. Start the stack from `integrations/headscale/compose.yml` and check that the health check passes and that the
   server answers only on the chosen address.
4. Run the program's own config test, then check the access policy loads.
5. Create a user for the administrators, then a one-time enrolment key for a test device: single use, expiring in
   minutes, carrying one tag (phone, thin client, server or admin).
6. Join one device of each tag and check three things: each gets an address in the network's range; a phone cannot
   reach a thin client ("no matching peer"); a phone reaches only the server tag on 443.
7. Remove the test devices and expire the keys.

Check at the end: no key is left that is not expired or used, and nothing about the stack is reachable from
outside the chosen address.

**Production at its own name** (owner, 7 December 2026; first done by hand at 09:07 IST, then brought into the
repository so it can be rebuilt from it):
1. A DNS record for the vpn host pointing to the production host (by hand, at the registrar).
2. In the sign-in service, by hand (register AUTHENTIK-17): an OAuth2 provider, confidential, PKCE, scopes `openid
   email profile`, strict redirect `https://<vpn host>/oidc/callback`, implicit-consent authorization flow, **grant
   types `authorization_code` and `refresh_token` set**; an application for it; a group of the administrators
   (for example `vpn-admins`).
3. A profile (private records) with `server_url`, `base_domain`, `bind` (the host's private-network address),
   `admins` (their sign-in names), and `oidc` (issuer, client id, the group). Nothing confidential in it.
4. `python3 integrations/headscale/render.py --profile <profile> --output <host folder>`; copy `compose.yml` there.
5. `HEADSCALE_BIND=<address> docker compose -p headscale-prod up -d`; copy the sign-in client's key file into the data
   volume as `/var/lib/headscale/oidc-client-secret` (root-only) and restart the container.
6. `headscale users create admin` (the user that owns tagged keys).
7. Install `cloud-headscale.yaml` in the proxy's dynamic folder (register PROXY-8); check `https://<vpn host>/health`
   answers 200, that an administrator signs in, and that a person outside the group is refused.

8. **The thin clients' settings file on the same name** (P194; owner, 7 December 2026): set `settings_port` (8086)
   in the profile and render again, so the route also sends `/thinclient/settings/` to the settings server. Put the
   signed `settings.json` and `settings.json.sig` (SOP `thin-client-image.md`, "The signed settings file") in
   `<host folder>/thinclient-settings/`, then
   `SETTINGS_BIND=<address> docker compose -p headscale-settings -f settings.compose.yml up -d`. Check:
   `https://<vpn host>/thinclient/settings/settings.json` answers 200, and any other path under it answers 404.

Made by hand and not in the repository: the DNS record, the sign-in provider, application and group, the key file,
and the settings-signing key (it stays on the production host, root-only).

**Protected like every other stack** (owner, 7 December 2026; P201):
8. `render.py` also writes `rendered-from.json` (the repository commit); copy it to the host folder with the other
   files. The drift check reads it (stack `headscale` in its settings, `deployment/drift-check.example.json`), and
   reports the stack behind when `integrations/headscale/` changed on main since.
9. Add the stack to the nightly backup's settings: a stop-and-copy group `headscale` for the data volume (the
   container stops for a few seconds; devices keep their connections) and the host folder in the paths
   (`integrations/backup/backup-production.example.json`). Add the database to the restore drill's `sqlite_files`
   (`restore-drill.example.json`): the drill checks it is present and intact.
10. Add the server's health address to the outside probe's targets (health and certificate expiry), so a failure
    reaches the admin through the alert path like the other public names.
11. If the volume is lost or damaged: [control server recovery](../sop/private-network-server-recovery.md).

## 3. The workflow

- **Enrolling a device:** the operator (later the app, P191) issues a one-time, expiring, tagged key. The device
  joins with it, and the key can never be used again. A thin client joins as an ephemeral node, so it disappears
  from the list after it has been silent for 30 minutes.
- **Reviewing devices:** the operator lists the devices, their tags and when they were last seen.
- **A device is lost or a person leaves:** delete the device and expire any key it holds. Closing the other doors is
  in [Leavers](leavers.md).
- **The server is down:** devices already on the network keep talking to each other for a while; new devices and
  key renewals fail until it is back. This is why the control server stays public and why the backup door is
  reachable another way ([The backup door](backup-door.md)).

## 4. The rules (logic)

- **Headscale, not NetBird** (owner, 6 December 2026; decision log "The private network's control server is
  Headscale, not NetBird"): one program, BSD licence, and the official clients can be embedded in the phone app and
  the thin-client image.
- **Our own address range, apart from the company's existing network** (6 December 2026): so devices of the two
  never clash.
- **Deny by default** (6 December 2026): admins reach everything; phones and thin clients reach only the server tag
  on 443. Each wider rule is a decision of its own.
- **Thin clients reach the call server's media port** (owner, 25 December 2026, P140: calls only over the private network): UDP
  7882 on `tag:erp`, one way. The operator's `check_calls.py` proves that the server carries the tag, and the
  server's own firewall lets that port in from the private network's interface only ([calls in chat](../sop/chat-calls.md), step 4).
- **A build VM, reached only by a developer PC on SSH** (owner, 8 December 2026, "go headscale"): `tag:builddev`
  reaches `tag:buildvm` on port 22; the VM reaches nothing and the PC reaches nothing else. Decision log, "A build VM
  on the private network, reached only by a developer PC on SSH (P29)". How to add one: the
  [devices SOP](../sop/private-network-devices.md), "A build VM or a developer PC joins".
- **The Windows client has its own tag** (owner, 24 December 2026, P198; not on production): `tag:desktopclient` reaches
  the ERP on TCP 443, the call server beside it on UDP 7882 (calls in Chat, since 25 December 2026) and LocalSend (TCP 53317) on
  Windows clients and thin clients, which reach it there too. It never reaches
  the thin clients' sign-in gate (so "thin client only" holds) or another server. `tag:admin` devices reach its viewing port
  (TCP 5900), where the person must allow each session. Since 25 December 2026 the program also asks the business system whether that administrator is on the
  owner's list and refuses a device with a tag, because a tag names no person: viewing works from an administrator's own sign-in (`group:admins`) only. **Replaced** the same day: "the ERP and nothing else", the trial's
  rule, before LocalSend and viewing came into the first version. The first rules were tried on the test network; all of them
  on a real Headscale 0.29.8 on GitHub's runner (`.github/workflows/headscale-real.yml`). **A rule without `"proto"` lets UDP
  through as well** (seen there): the client's rule for 443 therefore says `"proto": "tcp"`. The phones' rule for 443 does not.
- **A Windows client is approved per Windows user, for 30 days** (`HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS`, 1 to 365), on the
  page the thin clients use, by an administrator who types the code's last six characters. Its node is named `wc-` and
  eight hex digits. The approval service has a call of its own for it, so a Windows client can never be approved as a thin
  client or the other way round. Its keys are sealed on the PC by Windows for that user; an administrator removes the node of
  a leaver or a lost PC here ([SOP](../sop/private-network-devices.md)): removing the program does not. See
  [The Windows client](desktop-client.md).
- **That approval renews by itself while it is used** (owner, 25 December 2026; built, not released). The administrator approves
  once. The first person who signs in on that PC with a passkey afterwards is its person; while they are signed in there, the end
  moves to a full period from then, at most once a day. **The passkey sign-in must be recent:** at most 30 days old, and never older
  than one period of the approval (security review, 25 December 2026; fixed in the code). Older: nothing is renewed until they sign in
  again. So an approval ends at the latest two periods after the last passkey sign-in. Not used for 30 days: approve again. **Remove** or **Expire** on the Devices page
  ends it for good. **The key that renews lies in the PC's security chip where there is one** (owner, 25 December 2026); another key is never
  accepted for a running approval (`key_changed`): a new code. Two people on one Windows account: only its person renews it. Without the sign-in service's claim
  `unformat_login` ([sign-in](sign-in.md)) nothing is renewed.
- **End a Windows client on the page, not on the control server.** Headscale revives an ended device when its end is moved on, so
  a renewal at the same moment could undo an end made on the server itself (seen); a deleted device stays deleted. On the page,
  approval, renewal, Remove and Expire wait for each other.
- **The tag proves the PC, not the person or the program** (security review, 25 December 2026): any program of the same Windows
  user can use the Windows client's connection. So nothing a Windows client says of its person is shown as checked, in
  LocalSend or in its record; a thin client's word is.
- **Keys are single-use, expiring and tagged** (6 December 2026): a leaked key is useless after minutes.
- **The control server stays public** (owner, 7 December 2026, P191): a device enrols, renews and learns its peers
  through it. Everything else can close in stages, after the node release is in every phone.

## 5. In the code

- `integrations/headscale/compose.yml`: the image, pinned by version and digest; one published port bound to the
  required address; a health check; a memory limit.
- `integrations/headscale/config.yaml.template`: the settings. Defaults: address range `100.100.0.0/16`;
  ephemeral devices expire after 30 minutes of silence; the policy comes from a file; the public relay list is used
  (no own relay yet); the sign-in client secret is read from a file and never written in the template. These are
  deployment settings, set by the operator; they are not admin-panel settings.
- `integrations/headscale/policy.hujson`: the tags (admin, phone, thin client, server, ERP, sign-in gate, Windows
  client, build VM, developer PC, builder and admin builder) and
  the deny-by-default rules. Thin clients reach each other only on LocalSend's port 53317 (P326; owner, 20 December
  2026), and since P198 thin clients and Windows clients reach each other there too; see
  [LocalSend on thin clients](thin-client-localsend.md).
- `tests/test_headscale_module.py`: the image is pinned, the port is bound to one address, the template holds no
  secret, the policy is deny-by-default, and the Windows client reaches the ERP, the calls' port and LocalSend only, never the
  sign-in gate.

## 6. SOPs and related guides

- **Work items:** P29 (the module), P191 (every client reaches the app over the private network).
- **Open (P191):** the SOP for issuing enrolment keys and removing devices is written with the enrolment flow.
- **Open (P191):** the public HTTPS name and proxy route for phones outside the network; whether the client's
  diagnostics are switched off in the embedded node.
- **Sign-in through the sign-in service (tried 7 December 2026):** create a confidential client with PKCE and the
  grant types `authorization_code` and `refresh_token` set (an API-made provider with them empty fails at the callback),
  a strict redirect to the server's `/oidc/callback`, and keep the secret in a root-only file in the data volume. The
  `allowed_groups` filter works by group name. Headscale maps users, not groups, so the administrators' list in the
  policy stays by hand. The email-verified claim is false by default and did not block sign-in; check before using
  `allowed_users` or `allowed_domains`.
- SOP: [control server recovery](../sop/private-network-server-recovery.md) (P201).
- Related: [The backup door](backup-door.md), [Leavers](leavers.md), [Roles and access](roles-and-access.md).

## 7. Devices on the Desk (P196)

**Workflow.** An administrator opens **Devices** (`/private-network`; since P369 step 1 a tab of Admin, before an
application of its own in the Desk menu; desk-portal.md, "The Desk's tab row for every application"). A list that did
not load says "The list did not load. Nothing was changed. Press Refresh to try again.":
- the list shows every device with its tag, owner, addresses, online, last seen and expiry; a PC with blank or
  factory-default hardware IDs is flagged "weak PC IDs";
- **a stick waits** (moved to another PC, repaired, or its 30 days ran out): it shows a code; the administrator
  places the PC first, types the code twice, approves, then removes the stick's old device
  ([SOP](../sop/private-network-devices.md));
- **a lost device:** Remove (type its name);
- **a new device:** make a one-time key (one tag, single-use, 1 to 24 hours, shown once).

**Logic.**
- Administrators only (owner, 7 December 2026); the role is a setting, default System Manager. Every change (approve,
  remove, expire, one-time key) needs the same strong sign-in as an HR approval: the key phone and a check-in today
  (owner, 7 December 2026); reading the list needs the role only. **The built-in `Administrator` account is refused for
  every change** (owner, 7 December 2026): the presence rule treats it as the system's own work and skips it, so an admin
  signs in with their own account. The server's own console (no web request) is not affected. **Decided (found 7 December 2026,
  decided by the owner on 8 December 2026, option B):** from a computer the phone check refuses every change, because an
  approval sent to the phone needs a document and these calls have none. The page therefore lists devices but changes
  none from a browser for now; a named admin makes device changes on the key phone, in the app's own screens, when they
  are built (P196). No phone route for these changes is built meanwhile, and the phone app release carries no new work for it.
- A moved or expired stick waits for an administrator's approval (owner, 7 December 2026); it does not need a new key.
- An approved stick is always `tag:thinclient` with a fresh expiry of `thinclient_expiry_days` (default 30).
- Every action needs a typed confirmation and is written to the admin alert inbox with who and when.
- A one-time key is shown once and never stored; the control server's API key never reaches a browser or a log.

**In the code.** `erpnext_drive_integrations/private_network/` (`rules.py` settings and checks, `headscale.py` the
REST calls, register HEADSCALE-1, `api.py` the page's calls, `desk.py` the menu entry); the page in
`www/private-network.html` and `www/private_network.py`. Settings (`cloud_private_network` in the site config):

| Setting | Default | Range | Who |
|---|---|---|---|
| `role` | System Manager | a role | owner |
| `tags` | tag:thinclient, tag:phone, tag:server, tag:admin | 1 to 12 tags | owner |
| `key_hours` | 1 | 1 to 24 | admin, per key |
| `thinclient_expiry_days` | 30 | 1 to 365 | owner |
| `base_url`, `api_key`, `service_user` | none, none, admin | deployment settings | operator |

Refusals: "Not permitted" (not an administrator), "This is not the code a stick shows", "Type the code again to
confirm", "Type the device name to confirm", "Type the tag to confirm", "This tag is not offered here", "A key lasts
1 to 24 hours", "Unknown device", and the control server's status ("could not be reached", "answered 401").

**Setup checklist.** 1. On the control server, `headscale apikeys create --expiration 90d`. 2. Put
`cloud_private_network` (address, key, service user) in the ERP's deployment profile and deploy. 3. Open Devices as
an administrator and check the list. 4. Put the key's renewal date in the operator's calendar.

## 8. Phones join (P241; built ahead, off)

**State:** decided by the owner on 14 December 2026 ("yes, go to all, as recommended"): built ahead and merged off;
the owner decides the switch-on date. Nothing changes for anyone until then and until every item of the switch-on
list below is done. Only the narrow key service on the control server's host makes a phone's key, never the ERP with
the admin key: without the service configured phones never join, whatever else is set. Phones reach the ERP only.

**Workflow.**
1. The operator puts the phones' values in the ERP's site config (deployment profile), beside the Devices page's
   settings: `"phones": {"control_url": "https://<vpn host>", "server_address": "100.x.y.z:443"}`, the control
   server's public address and this server's address on the private network. A wrong value only switches phones off
   (it is logged); the Devices page keeps working. The narrow key service must be set too (P234's
   `cloud_thinclient_approval`, with the two phone calls of switch-on item 1); without it `pn_join` answers
   `private_network_off` and `bootstrap` says no.
2. The owner sets **Phones connect through the company's private network** (`private_network`) to yes in Phone App
   Settings. `bootstrap` tells the phones yes only while the phones' values are valid. The admin may name roles in
   `private_network_roles`; empty means everyone with the app on their key phone.
3. Each key phone, signed in and unlocked, asks `pn_join` once with the phone key's signature (as a decision), joins
   with the key, and from then on sends its own requests through the private network. The node stays on the phone
   across locks; after a wipe (sign-out, safety sign-out, key erase) the app leaves and a later sign-in asks again.
4. An administrator sees each phone node in **Devices** with the person it was made for, and removes a lost phone's
   node there (SOP `lost-phone-end-all-sessions.md`); at a leaver, the admin checks that no phone node names the
   person (SOP `leaver-offboarding.md`).
5. A person's phone nodes are removed by the server, by a job, when all their sessions end (a key suspension, an
   away-today incident, the admin's block), when the user is disabled or the Employee is no
   longer Active, and when a new phone key is enrolled. An Activity Log row records each removal.

**Logic.**
- Single-use, ephemeral, `tag:phone`, short-lived keys (6 December 2026, "Keys are single-use, expiring and tagged");
  the policy lets `tag:phone` reach only `tag:erp:443`, the ERP (owner, 14 December 2026), and
  `phones.server_address` is held to port 443. A key never lasts past the phone sign-in's own end.
- Only the key phone's own app sign-in, with the phone key's signature over the request, gets a key: a copied sign-in
  token alone gets none. A suspended key gets none.
- The day's limit is an atomic per-person, per-day counter in the cache (every ask counts), so calls at once cannot
  pass it together; each key is recorded before it is made (no record, no key), and a key returned without its id is
  expired and refused.
- The signature counts strictly once, even where a kept answer would let a decision's resend pass.
- The key is never stored or logged; its id and the person go into the Activity Log. A log line names only a status
  code; any error between making the key and returning it expires the key.
- The kill switch does not remove phone nodes: it is pressed on the key phone, the only phone that holds a node, and
  ends the other sessions; an old phone's node goes at the new key (`rekeyed`).

**In the code.** `private_network/phone.py` (`join`, `people`, `ready`, `remove_nodes_later`, `remove_nodes_job`),
the call `custom_hr.api.pn_join`, `rules.phones` and `rules.may_join`, `thinclient_approval.Service.phone_key` and
`expire_phone_key` (the key service); the removal is
started from `send_token.end` (`NODES_GO`). Settings:

| Setting | Where | Default | Range | Who |
|---|---|---|---|---|
| `private_network` | Phone App Settings | no | yes, no | owner |
| `private_network_roles` | Phone App Settings | empty (everyone with the app) | roles that exist | admin |
| `private_network_key_minutes` | Phone App Settings | 10 | 1 to 60 | owner |
| `private_network_joins_per_day` | Phone App Settings | 6 | 1 to 48 | admin |
| `phones.control_url` | site config `cloud_private_network` | absent | a plain https address, port 1 to 65535 or none | operator |
| `phones.server_address` | site config `cloud_private_network` | absent | `100.x.y.z:443` inside 100.64.0.0/10 (the ERP; port 443 only) | operator |
| the key service (`url`, `token`) | site config `cloud_thinclient_approval` (P234) | absent | https, or http on a private address; a token of 32+ characters | operator |

Refusal codes: `private_network_off`, `phone_only`, the signature's codes, `key_check_unavailable`, `key_suspended`,
`private_network_not_allowed`, `sign_in_ending`, `too_many_joins`, `control_unavailable`, `send_only`
(`custom_hr/API.md`, `pn_join`).

**Switch-on list (all before the switch goes on; the open technical points are marked `OWNER-AGENT` in the code).**
1. **3c, who makes the keys (owner, 14 December 2026: only a narrow key service on the Headscale host, never the ERP
   with the admin key).** Built in code so that only the narrow service next to the control server makes a phone's key, as P234 does for thin clients
   (`integrations/headscale/thinclient_approval.py`: its own secret, the ERP's addresses only, a daily ceiling); the
   ERP never uses the control server's admin key for it. To build in that service: `POST /phone-key`
   (`{"tag": "tag:phone", "seconds": n, "ephemeral": true}`: a single-use key, only `tag:phone`, at most 60 minutes,
   answering `{"ok": true, "key": ..., "id": ...}`), `POST /phone-key-expire` (`{"id": ...}`), and node removal by key
   id (today `remove_nodes_job` still lists and deletes with the Devices page's settings). The service caps or expires
   keys the ERP never acknowledged (the ERP timed out after the service made a key). The service's address in
   `cloud_thinclient_approval.url` is its private-network (tunnel) address or https, never plain http across a local
   network: the join key and the service's token must not cross it in clear. The Devices page's one-time key refuses
   `tag:phone` (a key made by hand would have no key-id record and its node would never be removed).
2. **The key id to person record.** Today the Activity Log row (`private-network: phone key <id>`). Frappe's log
   clean-up deletes Activity Log rows after their retention (90 days by default; confirm on the site), anyone who may
   insert Activity Log rows can link a key id to another person, and Headscale's key ids restart if its database is
   recreated. Replace it by a small doctype (key id unique, user, created, the key's `createdAt`), outside the log
   clean-up, written by the system only.
3. **Removal must not fail open.** Today a control server that is down gives one Error Log line, with no retry. Add a
   daily sweep of `tag:phone` nodes without a live phone sign-in, and an alert into the one alert inbox.
4. **The key in a log line (code built):** `headscale._call` errors carry only the HTTP status, the key service's
   errors only its code, and any error between making the key and returning it expires the key and drops it from the
   frame. On the test site, check that the service's error text never holds a key.
5. **What a phone may reach (owner, 14 December 2026: the ERP only; built).** `policy.hujson` lets `tag:phone` reach
   only `tag:erp:443`, and `phones.server_address` is held to :443. At switch-on: give the ERP's node `tag:erp` (beside
   its `tag:server`), no other node, and set `server_address` to that node's address. The Devices page never makes a
   key with `tag:erp` (nor `tag:phone`), even when the site config's tags list names it.
6. **3a, Headscale 0.29.8 field checks:** `preAuthKey.id` in the create answer and on nodes, the `preauthkey/expire`
   body, and that error text has no key.
7. 3c/3d: ephemeral phone nodes and the daily limit (agreed: 10-minute single-use keys, 6 joins a day, with Headscale's
   `ephemeral_node_inactivity_timeout` raised to about one shift, 10 hours); no removal at a plain sign-out (the app
   leaves by itself). 3b the own relay on and the public relay list empty in `config.yaml.template`; 3e the
   certificate pins the app carries; 3f when the public address closes; 3g the background-running page; PN-4 the PC
   tether; B71 the switch.

**Setup checklist.** 1. Every item above, and the owner's switch-on date. 2. Own relay on, public relay list empty, on the
control server. 3. The key service's settings and the phones' values in the site config; deploy. 4. On the test site:
Headscale's answers (item 6); two `pn_join` at once at the last allowed join (exactly one passes); who may write the
key-id record; one key phone joins, appears in Devices with its person, and is removed on suspension, deactivation and
a new key; the phone reaches only the ERP's 443. 5. Switch on in production with the owner's go.
