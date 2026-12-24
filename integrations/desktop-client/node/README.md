# wc-node: the Windows client's place on the private network

Written with AI assistance (Claude). **State: a trial (P198, step 0). Nothing here is released or deployed.**

`wc-node.exe` is a small program the Windows client (WC) starts for itself. It joins the private network as its own
device, one per Windows user, and gives the WC one local door to it: an HTTP proxy on `127.0.0.1` that asks a password
and reaches only the hosts it was given. It runs as the signed-in user, needs no administrator rights and installs no
driver or service: the network part is a library inside the program (`tsnet`, from Tailscale's open source), used
with our own control server (`integrations/headscale/`), never the vendor's.

## The contract with the WC's shell

1. The shell makes a new random password (at least 32 characters), starts `wc-node.exe` with redirected stdin, stdout
   and stderr, no arguments, and writes **one JSON line** to stdin:

   | Field | What |
   |:--|:--|
   | `proxy_password` | new at every start, 32 characters or more, kept in memory only |
   | `control_url` | `https://` address of our control server |
   | `auth_key` | the one-time join key, only for the first enrolment; otherwise left out or empty |
   | `state_dir` | the node's own folder, inside `%LOCALAPPDATA%` (refused elsewhere) |
   | `hosts` | list of `"name:port=100.x.y.z:port"`: the name the browser asks for, and the private address it is sent to |

   An unknown field is refused. The address comes with the name because the control server gives out no names
   (`magic_dns: false`), and looking the name up would lead to its public address.
2. When the node is connected, stdout gets **one JSON line**: `{"port": 51234}`. It can take up to 60 seconds.
3. The browser uses `127.0.0.1:<port>` as its HTTP proxy **for these hosts only**, and answers the proxy's question
   (407, `Basic realm="wc"`) with the user `wc` and the password. CONNECT (https) and plain http both work.
4. The shell keeps stdin open. When stdin closes, because the shell ended or crashed, `wc-node` ends with status 0. No
   other child of the shell may inherit that pipe, or the node outlives the shell.
5. If `wc-node` ends by itself, the shell stops using the port at once: another program could take it over and be
   offered the password.

A failure ends the program with status 1 and one line on stderr, `wc-node: <code>`. It never says more, so no address,
key or password can be in it:

| Code | Meaning |
|:--|:--|
| `bad_config` | the line on stdin is missing, damaged or not allowed |
| `needs_key` | not enrolled, or no longer (removed, expired), or the key was refused: a new one-time key is needed |
| `join_timeout` | no connection within 60 seconds, for example the control server cannot be reached |
| `join_failed` | the node could not start |
| `state_unreadable` | the kept state is damaged, or belongs to another Windows user or PC: delete the folder and enrol again |
| `already_running` | another `wc-node` uses this folder |
| `listen_failed` | no port on 127.0.0.1 |

The proxy answers 407 (no or wrong password), 403 (host or port not on the list), 502 (the host is not reachable on the
private network) and 400 (not a proxy request). These codes are for the shell's log, not for a person's screen.

## What protects the kept state, and what does not

The node's identity (its private keys) is in `node.sealed` in the state folder, sealed with Windows' data protection
(DPAPI) for this Windows user.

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

What it may reach on the private network is decided by the control server's policy, not here: `tag:desktopclient`
reaches the ERP on 443 and nothing else, never the thin clients' sign-in gate (`integrations/headscale/policy.hujson`).

## Building

Go 1.27.5 or newer; the exact library versions are in `go.mod` and `go.sum`. The build tags are the phone's vetted set
(`mobile-native/pn/tags.txt`: no log upload, no features we do not use). The library versions
are the phone's too, except `golang.org/x/net` v0.64.0 and `golang.org/x/crypto` v0.60.0 (fixes GO-2026-7051 and
GO-2026-7052); Go 1.27.5 fixes six flaws of 1.27.4 (checked on osv.dev, 24 December 2026). In Git Bash, in this folder:

    export CGO_ENABLED=0 GOTOOLCHAIN=local GOFLAGS=-mod=readonly
    go build -p 2 -trimpath -tags "$(cat ../../../mobile-native/pn/tags.txt)" -ldflags "-s -w -H windowsgui" -o wc-node.exe .

`-H windowsgui` keeps a console window from appearing. The program is not signed. Never commit it.

## Tests

    go test -p 2 -tags "$(sed s/,ts_omit_tailnetlock// ../../../mobile-native/pn/tags.txt)" .

(The one tag less is needed by the test control server.) They need no server and no administrator rights: the program runs as a real child process against Tailscale's own test
control server and relay, all on 127.0.0.1. Covered: no, wrong and right password; a host or port not on the list; an address
no device has; listening on 127.0.0.1 only; the end when stdin closes, also while joining; a refused key; coming back with the kept state
and no key; no key or password readable in the folder.

**Tried on the test network, 24 December 2026** (Headscale v0.29.8 with this branch's policy; Windows 11, a user without
administrator rights, a PC that also runs Tailscale's own client; temporary stand-in devices, all removed afterwards):
first join 4.7 seconds, later starts without a key about 3; the test ERP's sign-in page came through the proxy in 0.3 to 0.7
seconds with its certificate valid; no or a wrong password 407; the sign-in gate, a thin client and another server 502, as
the control server does not even tell the node that they exist. The connection stayed on a relay for the minute it was
watched, never direct.

**Not covered:** the browser shell, a direct connection, another PC or network, sleep and network changes, large downloads,
many users at once.

## Settings

None for a person or an administrator yet. Fixed in the code: joining 60 seconds, opening a connection 15, a request's header 10,
an idle connection 60.

## Licences

Tailscale (`tailscale.com` v1.106.4): BSD-3-Clause, https://github.com/tailscale/tailscale. Its own libraries are listed
in `go.mod`; their notices must ship with the first release. The proxy follows the phone's node (`mobile-native/pn`).
This module is under the repository's licence (AGPL-3.0-or-later).
