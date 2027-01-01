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
  folder of its own inside `%LOCALAPPDATA%`. `downloads_dir`, `support_admins`, `support_consent_seconds` and `support_session_minutes`
  of an older app are taken and not used. The origin of `approval_url` is taken as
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

## Signing in with two characters from the phone (P422)

`phone.go`, `nearby/`, `screen_windows.go`. While the app says `held` (the sign-in page is in front), the screen is on and the business system has the way on, the
node listens through Windows' own Bluetooth watcher for our number in an advertisement. It only listens: no pairing, no question, no added component. It sends the
number's SHA-256, never the number, signed with this PC's key. Once the two characters are typed and the system gives the note, the app gets it with the number.
The app says where the person is, and the node does not take that alone: it neither listens nor signs, and ends a start, while somebody is signed in by its own
knowledge. That knowledge is the helper's: the Desk names its person with `POST /session/begin`, and it is gone with `POST /session/end`, `signed_out` or the node's
end. **What it cannot know:** somebody whose Desk has not called `/session/begin` in this run of the node (the first moments after a sign-in or after the node started
anew, or no ticket from the business system). There it has only the app's word.
Anybody near can make numbers up: each is listened to twice a second and ten of them together, then 4 questions at once
and 20 in a burst, with room for one more every 3 seconds; what is more is dropped and not remembered.
Every refusal ends that start; `not_available` and `limited` are none (the system is busy), so the node asks again. How a sign-in ended is said
until the system has it, for half a minute at least: without that word the system ends the sign-in again. The characters, the number, the note and the secrets stay in memory and are in no log.

## Approval

The node asks the control server to be let in and gets a code (`needs_approval`). The app shows it; the person gives it to
an administrator, who approves it as a **Windows client** (`tag:desktopclient`): `integrations/headscale/README.md`, `POST
/approve-desktopclient`. There is no time limit on the wait and no join key. Once a minute, and at once for a new code,
the node also tells the ERP (`approval_url`, over the ordinary internet): `code`, `machine_key` (32 hex digits of the
public machine key), `name` (`wc-` and eight hex digits, naming neither the PC nor the person) and `device` (the PC's
name, so an administrator can tell two waiting PCs apart) and `renew_key` (below), the same in every message. That message is not trusted: what a device becomes is decided
by what the administrator approves.

When an administrator removes the device, or its time runs out (30 days by default), the node goes back to
`needs_approval` with a new code by itself. When the control server cannot be reached it says `lost`, and `connected`
when it is back.

### Renewal

An approval lasts 30 days and is renewed while the client is used (`../CONTRACT.md`, section 8). The ERP decides for whom;
it must know that the request comes from this very PC. What a PC only says (its name, its machine key's digits, an address)
is no proof, so the node has a **signing key** of its own:

- **In the PC's security chip** (TPM 2.0; `tpm_windows.go`): ECDSA P-256, made through Windows' own key store for this Windows user,
  never exportable, without a window or administrator rights. `node.sealed` keeps only its name and public half.
- **Without a usable chip:** Ed25519, in `node.sealed`. A chip that needs more than 30 seconds counts as not usable.

The key is chosen only while the node waits for an administrator, and never replaced under an approval. When the chip was
cleared the proof is refused (`no-key`); when a PC approved with the older key has a usable chip, the new key is made at once
and the proof is refused (`new-key`). Either way the approval runs to its end and one approval by code follows, with the
new key. Uninstalling leaves the chip's key behind: it is useless without an approval.

1. `renew_key`, the public half (64 hex digits, or `p256:04` and 128 for the chip's), goes with every waiting message. The administrator approves that request by
   its code; the ERP keeps the key with the node the approval made. Two different keys, or one message without: it keeps none.
2. Later the Desk gets a one-time challenge from the ERP and asks `POST /renewal/proof` `{"challenge"}` (64 lower-case hex
   digits) here: `{"name", "machine_key", "signature"}`.
3. `signature` (128 hex digits) is over five lines joined by a line feed, none at the end: `wc-renew-v1`, the Desk's origin
   from the node's own `config`, the challenge, `machine_key`, `name`. The ERP checks it with the key, machine key and name on
   **its** record and its own configured address. The page cannot have any other text signed.
4. The ERP asks the approval service (`POST /renew-desktopclient`, `integrations/headscale/README.md`).

Refusals: `bad-request` (400), `not-ready` (409, no machine key yet), `new-key` and `no-key` (409, above), `too-many` (429, over 10 a minute). A client approved
without a key works for its period and is then approved once more.

**What this proves:** the request came through a program of this Windows user on this PC that can open `node.sealed` or
holds the helper's token. A key in the chip cannot be copied to another PC, but another program of the same user can have the
chip sign. It does not prove that the program is an unaltered WC, nor to the ERP that the key is in a chip: that is the node's word.

### Updates

**Fault reports:** the app asks over stdin, `{"t":"fault_sign","seq","sha256"}`, and gets `{"t":"fault_signed","seq","machine_key","name","signature"}`, the signature empty when there is none. Signed is only our own text
(`pc-fault-v1`, our site, the digest), six a minute at most. The helper has no such call, so no page can ask.

`GET /updates/status` tells the Desk what the updater wrote in `update-status.json`: `{"machine_key", "version", "last_good", "reason"}`. The Desk
passes it to the ERP, which alerts the administrators of a PC that gets no updates (`desktop_updates/pcs.py`). It is only what the PC says of itself.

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
- **A received file never touches the PC's disk.** It waits in this program's memory for the Desk, as on the thin client: `status`
  lists it under `received`, `GET received/<id>` gives its bytes, and `POST received/<id>/saved` (`{result, drive_path, drive_link}`;
  `result: "virus"` when Drive found one) or `/failed` (`{reason}`) forgets them and makes the record for the ERP. Nobody takes it for 10
  minutes, or the person signs out: forgotten, recorded as failed. Files waiting count against the 160 MB of all transfers together.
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

### The tick for a Windows client's person

The ERP vouches, never the other PC (`../CONTRACT.md`, section 2). The node only carries the ERP's statement:

- `status` has `address`, this node's address on the private network (empty until connected). `POST /localsend/statement`
  `{"statement"}` answers `{"stored": true}`; refusals `bad-request` (400: not 16 to 128 of `A-Z a-z 0-9 _ -`) and
  `not-signed-in` (409).
- It goes as the field `statement` in the device information and in offers, to our own devices only, for at most 10 minutes
  after it was handed over. The first one is told to the others at once. The thin client's present code passes over it.
- Another device's statement is listed as `statement` beside `address` in peers and offers (one of another form counts as
  none); `verified` stays `false` for a Windows client. It goes into the transfer record as `peer_statement`.
- Our own is only in memory and forgotten at the sign-out. Another's is on the disk only inside a record that still waits
  (sealed), and goes with it.

## Calls in Chat

A browser sends a call's sound and pictures itself, over UDP, and knows nothing of the private network. With `call_server`
and `call_password` the node opens a TURN server on `127.0.0.1` (`calls.go`; Pion's library) and carries the packets to
the call server. TCP on 127.0.0.1, not UDP: the engine binds UDP to the PC's network cards, and from there 127.0.0.1 cannot be reached
(tried 25 December 2026). What it lets through:

- **One address and one port.** TURN itself permits an address with all its ports, so every packet is checked again, both
  ways; any other is dropped. Only UDP; no port of the browser's choice; no TCP relaying.
- **Never the PC's own network:** the relayed port is the node's own on the private network and is opened only while a
  device there has the call server's address, as for the proxy.
- **The password first:** a connection without it is closed after 10 seconds, or after 3 wrong tries. Wrong tries on one
  connection do not stop others, or any program on the PC could stop the person's calls.
- **It ends** with the browser's connection, with the node, and at `signed_out`: the call belongs to the person who left, and
  nobody after them may hear it or be heard in it. Putting the window away ends nothing. `signed_out` brings
  the next `call_password`: the old one is worthless from that moment, also on a connection that was made before, so the page of the chat
  that is still there cannot call again. Without a good new one there are no calls any more until the node starts again. The Desk's `/session/end` alone ends LocalSend only.
- Nothing is logged.

## Support viewing

A helper sees the app's own window inside their Desk (`../CONTRACT.md`, section 17; `docs/guides/support-help.md`). The package `support/`
(its rules are at the top of `support.go`) is plugged in at one place, `viewing.go`. If it cannot start, the node runs without it.

1. The app says `support_open` with the request's id. The node asks the ERP itself (`view`, signed with the approval's key) and asks the
   person with the ERP's name of the helper. No answer in time is a no.
2. After Allow it takes one connection on TCP 5900 of the private network: from the node that the ERP names (`relay`, compared with the
   name the network itself gives the caller) and that has exactly the tag `tag:support-relay`; any other is closed before its line is read. And only with this
   view's id and its present attempt, once for each attempt. Anything else is closed without a byte.
   The last 64 attempts that had their connection are remembered: asked to open one again, the node refuses before the person is asked
   (`not_allowed`). When the ERP names another helper or attempt while the question is open, the question goes and the ERP gets no answer.
3. No byte of the picture's protocol leaves before the app says that the bar with End now is on the screen. The app's word counts here: the node does not look
   for the bar itself.
4. The picture is the inside of the app's window (Raw or ZRLE), flat grey at first. `support_cover` says what is grey: everything, or boxes. They are painted into the
   raw picture before it is packed. `support_cover_ok` with the same `seq` comes once no older picture can leave: the next
   rectangle of a picture under way is grey already. A cover that cannot be read counts as everything; one with an older `seq` does nothing.
   Boxes belong to the window's size at that moment: at another size the picture is grey until the next cover.
5. Put away, the PC locked, or Windows not saying whether it is: grey. Keys, clicks and the clipboard are thrown away; any message we do not know ends
   the view.

The word on what is grey goes to the relay as a server's clipboard text, `support-covered-v1 all|part|none`, before the picture it is about.

`support_ended` has the id and one `reason` of the contract. The ERP is told too, unless it knew before. The view ends with `lost` when the bar is not
there within 5 seconds or goes, when the relay leaves, when the page closes (`support_close`: all is covered at once), when the ERP names another helper, attempt or relay, or 50 seconds after the ERP's last yes (it is asked
every 20); with `cover_failed` when a cover does not hold within 2 seconds.

Each request, answer and end goes into `support-record.jsonl` in `state_dir`, the newest 1000 lines, with the helper's name in clear, on purpose
(`../CONTRACT.md`, section 6). A refused device is recorded once a minute, and refused ones are dropped before the others.

## What protects the kept state, and what does not

The node's identity (its private keys) is in `node.sealed` in the state folder, sealed with Windows' data protection
(DPAPI) for this Windows user. `localsend.sealed`, sealed the same way, holds LocalSend's certificate and the messages for
the ERP that still wait, with their tickets. Received files are only in memory, until the Desk has stored them.

- **Protected:** another ordinary user of the PC cannot open the folder; a copy of the file on another PC, in a backup
  or on a stolen disk cannot be read without the user's Windows sign-in; a second `wc-node` cannot use it.
- **Not protected:** any other program running as the same Windows user can ask Windows to open the file, and could then
  join as this WC. An administrator of the PC can too. DPAPI is as strong as the user's Windows password when the
  disk is not encrypted. The proxy's password is in the memory of the shell and of `wc-node`, which the same programs can read.
- If a PC is lost, an administrator removes its node on the control server; the file is then worthless.

The proxy and the call relay listen on 127.0.0.1, which every user of the same PC can reach; their passwords keep them out. The node also opens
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
signed-in person readable in the folder; a file each way over the private network; support viewing refused to a device without the relay's tag, declined, allowed, ended by the sign-out; LocalSend's port closed while nobody is signed in; a
stand-in call through the relay to a node there, not to its other ports nor to an address no device has, ended by the
sign-out; the proof of a renewal, with the key told while waiting.

`TestWindowsKeyStores` runs the real key store calls, on the chip where the machine has a usable one (else that half is skipped
and says so) and on Windows' software store everywhere, and deletes its keys. The whole program is tested without a chip.

`trialnode/` is not part of the program: test nodes for the check against the real Headscale
(`integrations/headscale/trial/`), built and run on GitHub's runner only.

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

**Tried with a trial of the call relay, 25 December 2026** (Edge without a window, a real call server and Tailscale's test
control server, all on one PC): sound and pictures both ways through the relay. That was the trial's code; `calls.go` was
written from it and is tested with a TURN client, not yet with a browser.

**Not covered:** a real call in the app with this code; approval and renewal through the ERP (the approval service and the real
Headscale are tested together on GitHub, without the ERP and this program), LocalSend between two real PCs, the app, a direct connection, another PC or network, sleep and network changes, large downloads,
many users at once.

## Settings

The time for the person's answer and the length of a view come from the ERP (Phone App Settings, owner only: `support_help_answer_seconds`, 30, 10 to
120; `support_help_minutes`, 60, 5 to 60); the node holds to the same limits. Fixed in the code:

| What | Value | Where |
|:--|:--|:--|
| LocalSend: receive, send | on, on | `lsrules.go`, `lsDefaults` |
| LocalSend: largest transfer, kinds of file | 10 MB, documents and images | the same |
| LocalSend: the person's answer; the other device's | 60 s; 120 s | `localsend.go` |
| LocalSend: requests from one device; transfers going out | 20 a minute; 3 at once | the same |
| Records for the ERP: kept; tried again after | 30 days, 2000 records; 15 s to 5 minutes | `session.go` |
| Telling the ERP that it waits | every minute | `approval.go` |
| LocalSend: a statement is sent for | 10 minutes | `localsend.go` |
| Renewal: proofs; wait for the chip | 10 a minute; 30 s | `renewal.go` |
| Support viewing: one answer of the ERP; asked again; a yes counts; the bar; a cover; the relay | 10 s; 20 s; 50 s; 5 s; 2 s; 60 s | `support/` |
| Proxy: opening a connection; a request's header; idle | 15 s; 10 s; 60 s | `proxy.go` |
| Phone sign-in: the way is asked; an unused start; the field stays away | every 10 minutes; 3 within 5 minutes; 5 minutes | `phone.go` |

The call relay (`calls.go`, `callDefaults`; the ranges are checked in the code, a value outside is moved to the nearest):

| What | Default | Range |
|:--|:--|:--|
| Relayed ports at once | 16 | 2 to 64 |
| Addresses named on one connection | 8 | 1 to 32 |
| Bandwidth, each way, all calls together | 20 Mbit/s | 2 to 100 |
| Longest connection | 12 hours | 1 to 24 |
| Without a word from the browser | 10 minutes | 1 to 60 |
| Time to give the password | 10 seconds | 2 to 30 |
| Wrong passwords on one connection | 3 | 1 to 10 |

The three doors on 127.0.0.1 (`door.go`; fixed): each has 1024 places for connections that have not shown the password or the
token. One more takes the place of the oldest of them, once that has had half a second; never of one that has shown the secret.
A stranger can make the proxy and the helper keep 32 KB for a connection, the call relay 8 KB.

What remains: any program on the PC, also another Windows user's, that keeps very many connections coming fills Windows' own
queue for the port, and new connections are refused while it goes on. What is under way is not closed by it. Measured on GitHub's
machine (`TestFloods`; 6 tries each, every connection opened again at once): at 600 connections none refused at any door; the
first refusals at 1000 at the helper (2 of 6) and the proxy (3 of 6) and at 1300 at the relay (4 of 6); all refused at 1100 at the
proxy and at 1500 at the other two. A PC of another speed gives other numbers. Memory with all 1024 places held: 4 to 23 MB for a door when
they say nothing, at the most they can send 22 MB at the relay, 75 MB at the helper and 79 MB at the proxy.

## Licences

Tailscale (`tailscale.com` v1.106.4): BSD-3-Clause, https://github.com/tailscale/tailscale. Its own libraries are listed
in `go.mod`; their notices must ship with the first release. The call relay is
Pion's: `github.com/pion/turn/v5` v5.1.5 with `stun/v4`, `dtls/v3`, `transport/v5`, `logging` and `randutil`, all MIT, and through
them `github.com/wlynxg/anet` v0.0.5, BSD-3-Clause.
The proxy follows the phone's node (`mobile-native/pn`).
This module is under the repository's licence (AGPL-3.0-or-later).
