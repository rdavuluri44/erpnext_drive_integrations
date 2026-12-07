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

### Publishing the control server on the test site's proxy (P29, P191)

A device that is not on the company tailnet (an office PC booting the thin client, a phone away from the office)
reaches the control server through the proxy, under its own host:
1. In the test profile, add the host `headscale` to `hosts` (for example `test-headscale.<domain>`) and set
   `headscale_url` to the server's address and port (the address the stack is bound to, port 8085 by default).
2. Make the DNS record for that host, then render and deploy the test ingress (`tools/prepare_ingress.py`; the test
   site's deploy step does this). Without both settings no route exists.
3. Set the server's `server_url` to `https://<that host>`, render the config again and restart only the Headscale stack.
4. Check from outside the tailnet: `https://<host>/health` answers; `https://<host>/api/v1/node` and `/swagger` are
   refused from the internet and work from the private networks; a test device joins with a one-time key.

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
- `integrations/headscale/policy.hujson`: the four tags and the deny-by-default rules.
- `tests/test_headscale_module.py`: the image is pinned, the port is bound to one address, the template holds no
  secret, the policy is deny-by-default.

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
- Related: [The backup door](backup-door.md), [Leavers](leavers.md), [Roles and access](roles-and-access.md).
