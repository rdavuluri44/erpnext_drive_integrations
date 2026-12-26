# Support relay

## Purpose

A helper sees the screen of a person who asked for help inside the Desk, without a program of their own. This small service is the road between the two: WebSocket from the helper's Desk on
one side, the viewing port of the person's thin client or Windows client on the private network on the other. View only.

It decides nothing. The business system (`erpnext_drive_integrations/support_help/`) says which device a ticket belongs to
and whether a view may go on; the device itself asks the person. The whole workflow is in
[the guide](../../docs/guides/support-help.md); the interface is section 17 of
[the contract](../desktop-client/CONTRACT.md). Written with AI assistance (Claude).

## Contents

| File | What |
|:--|:--|
| `relay.go` | one view: origin, ticket, the ERP's two answers, the device, the end |
| `rfb.go` | the picture's protocol, followed message by message in both directions |
| `main.go` | settings, the private network's node, finding the device, the health check |
| `relay_test.go`, `browser_test.go` | the tests, with a made-up ERP and device; a real browser with noVNC on GitHub |
| `Dockerfile`, `tags.txt`, `compose.yml` | the image (one static program, no shell, not root) and how it runs |
| `../../deployment/config/proxy/cloud-support-relay.yaml` | the proxy's route |

**A view, step by step**

1. `GET /support-relay/<id>/<attempt>-<SHA-256 of the ticket>-<signature>`, as the ERP's `viewer` gave it, with the Desk's own `Origin` (compared
   whole, whatever name leads here; no cookie is read). The signature is HMAC-SHA256 with the relay's key over `support-relay-v1 <id>/<attempt>-<hash>`. Anything
   else is 403 or 404 before it takes a place; a third waiting connection of one attempt is 503.
2. The first message, within 10 seconds, is `{"ticket": "..."}`: the one the address was made for, not shown before, or the ERP is not asked. The ERP takes it once (`relay_api.redeem`) and names the
   device, its tag and the one-time word for it.
3. The device is looked up by the control server's name, never by what a device calls itself. It must be the only one of that
   name and have exactly the tag the ERP named, `tag:thinclient` or `tag:desktopclient`. TCP 5900 is dialled and no other
   port; the network's policy allows no other either.
4. The relay writes `support-v1 <id> <one-time word>` to the device and `{"ok": true}` to the Desk. From then on pictures are
   binary messages.
5. Text messages to the Desk: `{"covered": "all" | "part" | "none"}` before the picture it is about, and one
   `{"ended": "<reason>"}` at the end.

**What passes.** To the helper: pictures in Raw and ZRLE, a new size. No clipboard text at all, no bell. To the device: the
picture's format (32 bits, before the first request), the encodings we know, requests for a picture. Keys, clicks and
clipboards are read and dropped. Every other message, a rectangle outside the picture, or a length over its limit ends the
view (`lost`).

**When it ends.** The ERP is asked every 20 seconds; its no ends the view at once with its reason, no usable answer ends it 50
seconds after the last yes. The time limit is the ERP's. The ERP not reachable is `lost` from the start. When the device leaves, the relay waits up to 4 seconds for the
reason the device gives the ERP. The Desk closing the connection is `ended_helper`, a connection that breaks is `lost`.

**What it keeps.** No picture. One line of log for each view: time, id, seconds, reason. No name and no ticket.

## Requirements

- The private network's control server with the tag `tag:support-relay` in its policy (`integrations/headscale/policy.hujson`).
- The business system with `support_help`, and its site configuration `cloud_support_relay` with a `key` of 32 characters or more.
- A proxy that ends TLS, passes WebSocket and sees the caller's own address.
- **Helpers on the private network.** The proxy's route takes private-network addresses only. A helper elsewhere can take a request but gets
  no picture (`lost`). Who comes through:
  - **ERP Desktop:** when the Desk's name is in its `hosts`, as it has to be: the connection leaves the PC's node and arrives from its address.
  - **A thin client: when the relay has a name of its own** ("A name of its own" below). It reaches the Desk over the ordinary internet, so
    under the Desk's name its helper gets no picture.
  - An ordinary browser: only on a device of the private network that reaches the Desk's name there.

## Reuse

Any service can take the ERP's place that answers the two calls `redeem` and `still` (`relay.go`, `erp`). Any VNC server can be
the device that offers no password, reads the first line, and speaks RFB 3.8 with Raw or ZRLE.

## Configuration

From the environment. Changed by whoever runs the server, with a restart.

| Name | Default | Range |
|:--|:--|:--|
| `SITE_URL` | none | `https://<host>` of the Desk, nothing after it |
| `HEADSCALE_URL` | none | `https://<host>` of our own control server; the vendor's is refused |
| `RELAY_KEY_FILE` | none | a file with the ERP's key, 32 characters or more |
| `AUTH_KEY_FILE` | none | a file with the single-use key of the first join; empty afterwards |
| `MAX_VIEWS` | 10 | 1 to 50 views at once; four times as many may wait with their ticket |
| `STATE_DIR` | `/state` | the node's identity |

Fixed in the code (`relay.go`, `usual`): 15 seconds to reach the device, 20 for the protocol's beginning, 30 for a helper who
does not take what is sent, 60 minutes for any view, two waiting connections for one attempt.
Nothing is counted by network address: all thin clients share the gate's. The gate itself lets one thin client hold 64 connections.

**Setting it up**

1. Build the image from this folder at the released commit, and write that commit as `{"commit": "<commit>"}` into
   `rendered-from.json` in the stack's folder: the drift check reads it.
2. On the host, a folder (mode 700) with `compose.yml`, `state/` (700) and `keys/` with `relay-key` and `authkey` (400); `state/`,
   `keys/` and the two files belong to user 65532. Make the relay's key on the server and write it straight into the file and the ERP's
   site configuration, never through a chat or a mail.
3. The policy with `tag:support-relay` is on the control server. Make a single-use key with exactly this tag, write it into
   `authkey`, start the stack.
4. The container is healthy once it has joined with its own tag. Empty `authkey`. Install the proxy's route
   (`deployment/config/proxy/cloud-support-relay.yaml`) with the private network's address range (`prefix_v4` of the Headscale profile) in place of the
   placeholder; a relay or router that forwards public visitors must not lie inside it. On the test site: `"support_relay": true` in the profile, which
   uses `admin_networks`.
5. Check: `/support-relay/` with a made-up end of the right form (32 zeros, `/1-`, 64 zeros, `-`, 64 zeros) answers 403 from everywhere; on the
   ordinary internet, and never on the private network, the proxy's own log names the allow-list as the reason. If the private network is
   refused too, the proxy sees another address than the device's own (translated on the way): put that right, do not widen the list. Then a real view with a
   colleague ([SOP](../../docs/sop/windows-client-support-viewing.md)).

**A name of its own** (for helpers at thin clients; without it they get no picture). Placeholder: `help.example.com`.

1. Choose a name for the relay only, below the Desk's or beside it under the same parent domain (the ERP and the Desk refuse any other), and allowed
   on the thin clients (`allowed_hosts`, normally that parent domain). Point it
   at the proxy in the public DNS, so that the proxy gets its certificate.
2. In the proxy's route put this name in place of the Desk's, and add the thin clients' gate (`GATE_ADDRESS/32`) beside the private network's range.
   On the test site: `"support_relay": {"host": "help.example.com", "gates": ["<GATE_ADDRESS>"]}`.
3. The site configuration: `cloud_support_relay` gets `"host": "help.example.com"` beside `key`. `SITE_URL` stays the Desk's: only its page may connect.
4. Restart the gate with the new `signin-gate-nginx.conf` (64 connections for one client, 1024 together). Signing in stops for that moment.
5. ERP Desktop: add `help.example.com:443=<the ERP's private address>:443` to its `hosts`, before step 3, or its helpers lose the picture.
6. Thin clients: add the name to `tailnet.signin_hosts` in the signed settings, before step 3. `tailnet.signin_address` stays.

Who can come from the gate's address: thin clients (`tag:thinclient`) and, by the rules that let administrators reach every node, `group:admins` and
`tag:admin`. Nothing else of the private network has a rule to the gate, and the gate refuses other containers. The gate does not open TLS and
passes any name to the proxy, but the route lets its address in for this one name and path only. Whoever comes still needs the Desk's page, a signed address and its ticket.

The state holds the node's private key: keep it in the server's encrypted backup, or make a new join key after a loss. A new
relay key: replace both places and restart the relay.

## Tests

    go vet . && go test .

The rest is on GitHub (`.github/workflows/support-relay.yml`): the image is built, has no shell, runs as an ordinary user and
refuses to run without its settings; the fuzz tests of both directions; a real browser with the Desk's own viewer.
`tests/test_support_relay.py` checks the image's file, the compose file and the route. Not covered: a real Headscale with this
program, the site's proxy, a long view.

## Licenses

Ours: AGPL-3.0-or-later, as the repository. Built in: Tailscale's `tsnet` (BSD-3-Clause), `coder/websocket` (ISC) and the Go
libraries they need (`go.mod`).
