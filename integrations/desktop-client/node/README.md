# wc-node: the Windows client's place on the private network

Written with AI assistance (Claude). **State: the first version being built (P198). Nothing here is released or deployed.**

`wc-node.exe` is a small program the Windows client (WC) starts for itself. It joins the private network as its own
device, one per Windows user, once an administrator has approved it, and gives the WC two local doors: an HTTP proxy on
`127.0.0.1` that asks a password and reaches only the hosts it was given, and a helper the Desk's page asks for
LocalSend. It runs as the signed-in user, needs no administrator rights and installs no driver or service: the network
part is a library inside the program (`tsnet`, from Tailscale's open source), used with our own control server
(`integrations/headscale/`), never the vendor's.

## The contract with the app

`../CONTRACT.md`, sections 1 and 2: JSON lines on stdin and stdout. What is not said there:

- `control_url` and `approval_url` must be `https://`; the vendor's control server is refused. `state_dir` must be a
  folder of its own inside `%LOCALAPPDATA%`; `downloads_dir` an absolute path. The origin of `approval_url` is taken as
  the Desk's: the helper answers only that origin, and the transfer records go there, through the private network.
- `hosts` is a list of `"name:port=100.x.y.z:port"`: the name the browser asks for, and the private address it is sent
  to. The address comes with the name because the control server gives out no names (`magic_dns: false`), and looking
  the name up would lead to its public address. The Desk's own name must be among them.
- `ports` comes right after the start, before the approval: until the node is connected the proxy answers 502.
- The browser uses the proxy **for these hosts only** and answers its question (407, `Basic realm="wc"`) with the user
  `wc` and the password. Other answers: 403 (not on the list), 502 (not reachable on the private network), 400.
- The app keeps stdin open. When stdin closes, `wc-node` ends with status 0. No other child of the app may inherit that
  pipe. If `wc-node` ends by itself, the app stops using the ports at once: another program could take them over.

A failure is the message `{"t":"state","state":"failed","code":...}`, the same code on stderr (`wc-node: <code>`), and an
exit with status 1. It never says more, so no address, key or password can be in it:

| Code | Meaning |
|:--|:--|
| `bad_config` | the first line is missing, damaged or not allowed |
| `join_failed` | the network part could not start |
| `state_unreadable` | the kept state is damaged, or belongs to another Windows user or PC: delete the folder, then a new approval |
| `already_running` | another `wc-node` uses this folder |
| `listen_failed` | no port on 127.0.0.1 |

## Approval

The node asks the control server to be let in and gets a code (`needs_approval`). The app shows it; the person gives it to
an administrator, who approves it as a **Windows client** (`tag:desktopclient`): `integrations/headscale/README.md`, `POST
/approve-desktopclient`. There is no time limit on the wait and no join key. Once a minute, and at once for a new code,
the node also tells the ERP (`approval_url`, over the ordinary internet): `code`, `machine_key` (32 hex digits of the
public machine key), `name` (`wc-` and eight hex digits, naming neither the PC nor the person) and `device` (the PC's
name, so an administrator can tell two waiting PCs apart). That message is not trusted: what a device becomes is decided
by what the administrator approves.

When an administrator removes the device, or its time runs out (30 days by default), the node goes back to
`needs_approval` with a new code by itself. When the control server cannot be reached it says `lost`, and `connected`
when it is back.

## LocalSend

The thin client's rules and calls (`docs/guides/thin-client-localsend.md`), written again in Go. Different here:

- **Only our own devices:** devices the private network's server has tagged `tag:desktopclient` or `tag:thinclient`. Any
  other device is refused and never listed. Its port (TCP 53317, on the private network only, never on the PC's own
  network) is open only while a person is signed in to the Desk. No multicast.
- **Only a thin client's word counts as checked.** It runs our own system. A Windows client is in its user's hands and could
  be altered, so its person's full name is neither shown nor kept (`verified: false`, empty `full_name`, in the offer, the
  list and the record), and its device model comes from its tag. It is not told our person's full name either. A
  device with both tags counts as a Windows client. Symbols (such as a tick) and invisible characters are taken out of
  every device's LocalSend name, by the same rule as in the Desk and the ERP.
- **Offers that come to nothing** (refused before the person is asked, taken back, or not answered) give one record each,
  with the first file's name, the number of files and their size together. At most 20 refused ones a minute from one
  address are recorded; at most 40 of one address and 200 in all wait for the ERP, and when the box is full they are
  dropped before any other record.
- **Received files go to the PC's Downloads folder** as soon as the person accepted and the bytes are checked. The name is
  made safe for Windows, an existing file is never overwritten (`name (1).pdf`), the file carries Windows' "from another
  computer" mark, and nothing opens it. A folder that cannot hold the mark (a FAT disk) counts as "not saved". The
  Desk's page gets no bytes: `status` lists the file under `received` (`failed: true` when it could not be saved) until the
  page answers `received/<id>/saved` or `/failed`; `GET received/<id>` answers 404.
- **Sent files** come from the page as bytes with a name; a path in the name is refused.

The helper's calls: `/ping`; `/localsend/...` as the thin client's service on 8770; and `/session/status`, `/session/begin`,
`/session/end` as its helper on 8768. **LocalSend is on only between `/session/begin` and the sign-out.** The page hands over
a ticket from the ERP (`localsend_api.windows_ticket`: for transfer records only, one hour) and a new one every 30 minutes,
each with the `next_id` that `/session/status` just gave; for the same person a new one interrupts nothing. The node sends
the ERP a record of each transfer, and nothing about sessions. A record the ERP refuses with `tc_old_ticket` or
`ls_signed_out` waits for the same person's next ticket and never goes with another person's; what waits is kept in
`localsend.sealed` for up to 30 days. Refusals are the thin client's codes;
new: `old-session` (409, the session id is not the one just given out) and, to another device, 500 when the file could
not be saved.

## Support viewing

The package `support/` (its rules are at the top of `support.go`), plugged in at one place, `viewing.go`. It listens on
TCP 5900 on the private network only, hears administrators only (devices tagged `tag:admin`, or the sign-in names in
`support_admins`), asks the person each time, and shows only the app's own window, view-only. If it cannot start, the node
runs without it.

Each request, answer and end goes into `support-record.jsonl` in `state_dir`, the newest 1000 lines. A refused device is
recorded once a minute, and refused ones are dropped before the others. It names the
administrator's device and sign-in name in clear, on purpose (`../CONTRACT.md`, section 6).

## What protects the kept state, and what does not

The node's identity (its private keys) is in `node.sealed` in the state folder, sealed with Windows' data protection
(DPAPI) for this Windows user. `localsend.sealed`, sealed the same way, holds LocalSend's certificate and the messages for
the ERP that still wait, with their tickets. Accepted files are in memory until they are written to Downloads.

- **Protected:** another ordinary user of the PC cannot open the folder; a copy of the file on another PC, in a backup
  or on a stolen disk cannot be read without the user's Windows sign-in; a second `wc-node` cannot use it.
- **Not protected:** any other program running as the same Windows user can ask Windows to open the file, and could then
  join as this WC. An administrator of the PC can too. DPAPI is as strong as the user's Windows password when the
  disk is not encrypted. The proxy's password is in the memory of the shell and of `wc-node`, which the same programs can read.
- If a PC is lost, an administrator removes its node on the control server; the file is then worthless.

The proxy listens on 127.0.0.1, which every user of the same PC can reach; the password keeps them out. The node also opens
one UDP port on the PC's network, as every WireGuard program does, to talk to the server directly. Windows' firewall
was set to ask about new programs, but no question was seen in the trial below, and the node connected through a relay. The relays are Tailscale's public ones, as for the phones (`integrations/headscale/config.yaml.template`); they
carry only encrypted traffic.

What it may reach on the private network, and who reaches it, is decided by the control server's policy, not here:
`integrations/headscale/policy.hujson`. Never the thin clients' sign-in gate.

## Building

Go 1.27.5 or newer; the exact library versions are in `go.mod` and `go.sum`. The build tags are the phone's vetted set
(`mobile-native/pn/tags.txt`: no log upload, no features we do not use) less one, `ts_omit_health`: without that part the
library cannot say whether the node is connected (a build that keeps the tag fails on purpose). The library versions
are the phone's too, except `golang.org/x/net` v0.64.0 and `golang.org/x/crypto` v0.60.0 (fixes GO-2026-7051 and
GO-2026-7052); Go 1.27.5 fixes six flaws of 1.27.4 (checked on osv.dev, 24 December 2026). In Git Bash, in this folder:

    export CGO_ENABLED=0 GOTOOLCHAIN=local GOFLAGS=-mod=readonly
    go build -p 2 -trimpath -tags "$(sed s/,ts_omit_health// ../../../mobile-native/pn/tags.txt)" -ldflags "-s -w -H windowsgui" -o wc-node.exe .

`-H windowsgui` keeps a console window from appearing. The program is not signed. Never commit it.

## Tests

    go test -p 2 -tags "$(sed 's/,ts_omit_health//;s/,ts_omit_tailnetlock//' ../../../mobile-native/pn/tags.txt)" ./...

(The second tag less is needed by the test control server.) They need no server and no administrator rights: the program
runs as a real child process against Tailscale's own test control server and relay, all on 127.0.0.1. Covered: the code, the
message to the ERP, the approval; expiry and removal with a new approval; a lost control server; the proxy's refusals;
listening on 127.0.0.1 only; the end when stdin closes; the next start with the kept state; no key, password, ticket or
signed-in person readable in the folder; a file each way over the private network; support viewing heard from an administrator only, asked, declined, allowed; LocalSend's port closed while nobody is signed in.

Two tests use this repository's real Python code (they need Python): `TestWithTheThinClientsCode` sends both ways against
the thin client's `tclocalsend.py`; `TestTheERPTakesTheRecords` lets the ERP's own rules sign the ticket and check the
transfer records. They take the files from the checkout named in `WC_TEST_SOURCES`, else from this
checkout, else from the branches `origin/p198/v1-desk` and `origin/erp/next-1224`, and say which; without Python or the files they
are skipped and say so.

**Tried on the test network, 24 December 2026, with the trial version (a join key, no LocalSend)** (Headscale v0.29.8 with this branch's policy; Windows 11, a user without
administrator rights, a PC that also runs Tailscale's own client; temporary stand-in devices, all removed afterwards):
first join 4.7 seconds, later starts without a key about 3; the test ERP's sign-in page came through the proxy in 0.3 to 0.7
seconds with its certificate valid; no or a wrong password 407; the sign-in gate, a thin client and another server 502, as
the control server does not even tell the node that they exist. The connection stayed on a relay for the minute it was
watched, never direct.

**Not covered:** approval by our real control server and approval service, LocalSend between two real PCs, the app, a direct connection, another PC or network, sleep and network changes, large downloads,
many users at once.

## Settings

From the app, in `config`: `support_consent_seconds` (30; 10 to 120) and `support_session_minutes` (60; 5 to 480); a value
out of range counts as the default. Fixed in the code:

| What | Value | Where |
|:--|:--|:--|
| LocalSend: receive, send | on, on | `lsrules.go`, `lsDefaults` |
| LocalSend: largest transfer, kinds of file | 10 MB, documents and images | the same |
| LocalSend: the person's answer; the other device's | 60 s; 120 s | `localsend.go` |
| LocalSend: requests from one device; transfers going out | 20 a minute; 3 at once | the same |
| Records for the ERP: kept; tried again after | 30 days, 2000 records; 15 s to 5 minutes | `session.go` |
| Telling the ERP that it waits | every minute | `approval.go` |
| Proxy: opening a connection; a request's header; idle | 15 s; 10 s; 60 s | `proxy.go` |

## Licences

Tailscale (`tailscale.com` v1.106.4): BSD-3-Clause, https://github.com/tailscale/tailscale. Its own libraries are listed
in `go.mod`; their notices must ship with the first release. The proxy follows the phone's node (`mobile-native/pn`).
This module is under the repository's licence (AGPL-3.0-or-later).
