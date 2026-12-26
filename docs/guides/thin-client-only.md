# The "thin client only" group

**State:** built on branch `p193/thinclient-only` (P193), tried on the test site; not on production yet.

Members of this group sign in only on our thin clients: any approved thin client, none tied to a person. On any
other browser, a phone, or the phone app, the sign-in service refuses them with a plain message. Development of
this part is assisted by AI agents (see the repository README).

## 1. Who does what

- **The owner** decides who is in the group (6 and 9 December 2026).
- **The administrator** adds and removes people (the SOP `docs/sop/thin-client-only-group.md`), and approves the thin
  clients they use (`docs/sop/thin-client-image.md`).
- **The operator** sets the parts up once (section 5) and checks them after every sign-in service upgrade.
- **A member** signs in on any thin client, with a passkey on their phone, as everyone does.

## 2. The workflow

1. A thin client joins the private network after an administrator's approval (as today).
2. Once joined, it sends the sign-in host to the **sign-in gate**, a private-network node that only thin clients
   may reach. The gate passes the connection, still encrypted, to the proxy from one fixed internal address.
3. The sign-in service sees that address and lets a member of the group in. From anywhere else it refuses them just
   before the sign-in would complete.
4. A person who is not in the group never meets the check, on a thin client or anywhere else.
5. **Adding a person** ends their open sign-in sessions and tokens, and the SOP ends the applications' own sessions,
   so the rule holds at once. **Removing a person** lets them sign in anywhere again.

## 3. The rules (logic)

- **The device is the proof, not the person's claim** (owner, 6 December 2026: "their data and the app are used only
  on machines we built"). A thin client is an approved node whose identity is sealed in the PC's TPM (or bound to
  its hardware); only such nodes reach the gate (the private network's policy), and only the gate holds its internal
  address. A browser cannot claim it: a forged `X-Forwarded-For` is dropped by the proxy (tested 9 December 2026).
- **Thin clients are not tied to people** (owner, 9 December 2026: "thinclient images are user agnostic"): any
  member may use any approved thin client.
- **Nobody is locked out by surprise** (owner, 9 December 2026): a person joins the group only once a thin client is
  on their desk. The first member, who has a thin client, joins first; two more join on the day their thin clients
  arrive.
- **Administrators are never put in the group**: the admin screens are not used from a thin client.
- **Free tools only**: authentik's own policy and deny stage, Headscale's policy, Tailscale and nginx. Company
  certificates (P82) can be added on top later; this does not wait for them.
- **Ways around, and how each is closed** (reviewed 9 December 2026):

  | Way around | Closed by |
  |---|---|
  | An ordinary PC's browser, a phone's browser | The sign-in service refuses: the request does not come through the gate. |
  | The phone app | It signs in through the same sign-in service: refused. |
  | A session or token from before joining | `add_member` ends the person's sign-in sessions and tokens. |
  | The applications' own sessions (business system, Drive, chat, mail) | The SOP ends them when a person joins. |
  | A forged forwarding header | The proxy drops it; tested. |
  | Another container on the server using the gate's address | The gate lets in only the private network's range. |
  | A phone, server or build machine on the private network | The policy lets only thin clients reach the gate; tested. |
  | ERP Desktop on a PC (P198) | It has a gate of its own (`tag:signin-gate-desktop`, `signin-gate-desktop.compose.yml`) with another address, which this check does not name: a member is refused there. Never put both clients behind one gate. |
  | An administrator's own device on the private network | Administrators reach every node. Accepted: an administrator could also add the person to the group. |
  | A new sign-in flow added later | `check()` reports every flow that signs people in without the refusal. |
  | A hand edit of the policy | `plan`/`apply` refuse to overwrite it; `check()` reports it. |
  | A sign-in from a thin client that has not joined yet | It uses the public address, so a member is refused until it has joined. |

## 4. In the code

| Part | Where | What it does |
|:--|:--|:--|
| Thin client | `integrations/thinclient/rootfs/usr/local/sbin/thinclient-tailnet` (`signin_route`) | Once joined, the hosts in `tailnet.signin_hosts` go to `tailnet.signin_address` (a marked block in the hosts file); before joining, the block is removed. |
| Thin-client settings | `tcsettings.py`, `thinclient.py` | `tailnet.signin_address` (a private-network address) and `tailnet.signin_hosts` (up to 10 host names), together or not at all; left out of the signed file while empty, so older images keep accepting it. |
| Private network | `integrations/headscale/policy.hujson` | `tag:signin-gate`; only `tag:thinclient` reaches it, on 443. |
| The gate | `integrations/headscale/signin-gate.compose.yml`, `signin-gate-nginx.conf` | A Tailscale node (pinned v1.104.4) and nginx passing TLS unchanged to the proxy from `GATE_ADDRESS`; one log line per connection; at most 64 connections for one thin client. It also carries the picture for a helper at a thin client, when the support relay has a name of its own ([relay](../../integrations/support-relay/README.md)). |
| Sign-in service | `integrations/authentik/thinclient-only/thinclient_only_access.py` | The group, the policy and the refusal stage; `plan`, `apply` (receipt), `check`, `rollback`, `add_member`, `remove_member`. `test_native.py`: 22 live checks, rolled back. |

**The refusal** (shown by the sign-in service): "This account signs in only on the company's thin clients. Use a
thin client, or ask the administrator."

**Settings:** `tailnet.signin_address` (default `""`, a 100.64/10 address), `tailnet.signin_hosts` (default `[]`, at
most 10), in the signed settings file; the profile of `thinclient_only_access.py` (group name, gate addresses, object
names); `GATE_ADDRESS` for the gate. None is secret.

## 5. Setting it up from scratch

1. The private network runs (`private-network.md`) and the thin clients join it.
2. Render the policy with `tag:signin-gate` (render.py) and reload Headscale.
3. On the server: a folder for the gate (mode 700), a single-use key tagged `tag:signin-gate` written straight into
   its `key/authkey` (never shown), then `docker compose -p signin-gate -f signin-gate.compose.yml up -d` with
   `GATE_ADDRESS` (a free fixed address on the proxy's internal network) and `HEADSCALE_URL`. After the join, replace
   the key file with an empty file.
4. Check from a thin-client node: the sign-in host through the gate answers with its certificate; from any other
   node it does not.
5. In the sign-in service: `thinclient_only_access.py` `plan`, then `apply` with a receipt, then `check` (empty).
6. In the signed thin-client settings: `tailnet.signin_address` (the gate's private address) and
   `tailnet.signin_hosts` (the sign-in host); sign and publish.
7. Add people with the SOP, only once a thin client is on their desk.
