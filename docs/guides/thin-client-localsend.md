# Sharing files with LocalSend on thin clients (P326)

**State:** the thin client's side is built on branch `p308/localsend` (20 December 2026) and tested against a fake
peer on one machine; not yet in an image, not yet tried with real LocalSend apps or on the test site. The Desk page's side (the questions, the search box, the Drive uploads) is built
separately and must match the local API in section 5 exactly. Written with AI assistance (Claude).

**Since the update after 20261222-b91c841 (owner, 23 December 2026: "TC sessions not showing users on lan. i see this as a
security risk anyway. lets stop this"; 24 December 2026: "yes to 13,14,16,17", then "1-9, go as recommended"):** a thin
client announces and answers LocalSend **only on the private network**. Nothing is sent or answered on the office
network: no multicast there, and the firewall rule never opens the office network's interfaces. People on the office
network no longer see thin clients in their LocalSend apps; LocalSend apps on the private network (our thin clients,
and devices the company enrolled there) still do. The same UDP port on the private network now also carries the
server's signed nudge, **LS_broadcast** (P374, guide [Thin clients](thin-clients.md), "Web sites from the admin panel
and LS_broadcast"). Where the text below still speaks of the office network, it describes the earlier versions.
**Replaced:** P326's desks announced on the office network by their PC (`DeskRelay`) are gone with it: a desk is its own
node on the private network and is found there like any thin client.

**With Windows clients too (owner, 24 December 2026, P198; being built, nothing released):** our Windows app
([guide](desktop-client.md)) speaks the same LocalSend, and files go both ways between Windows clients and thin clients over
the private network. The person sees the same questions in the same Desk. What differs on the Windows client:
- received files went to the PC's Downloads folder in the first builds; since 26 December 2026 (owner) they go to **Drive, Personal, Downloads**, as on the
  thin client;
- it talks only to devices the control server has tagged `tag:desktopclient` or `tag:thinclient`, and does not listen for
  LS_broadcast;
- its limits are fixed: 10 MB, documents and images;
- its transfers are in the same record on Admin's tab "Thin clients", as "Windows client <name>"; that name is only what the PC
  says, and the time is the server's own. The ticket for these reports is
  `localsend_api.windows_ticket` (one hour, renewed every 30 minutes; refusals `ls_signed_out` 403, `ls_bad_request` 400).
- **What a Windows client says of itself is never believed** (security review, 25 December 2026): on a PC any program of its user
  can speak for the app and claim a name. By itself it has the yellow question mark, no full name, and "desktop" as its kind of
  device. It is not told the full name of the person at the other device either. A device with both tags counts as a Windows
  client. A thin client is still shown as checked on a Windows client;
- **the tick between Windows clients comes from the ERP** (owner, 25 December 2026: "need it now"; built, not released). The
  sender's Desk gets a random statement from the ERP, good for 10 minutes, for the person signed in and this PC's address on the
  private network. The PC sends it along; the receiving Desk asks the ERP about it, together with the address the private network
  itself reports. Only the ERP's yes shows the tick and the full name, in the list, in the question and in the record; no
  answer means the question mark. An offer appears at once with the question mark and changes when the answer comes;
- **after the sender signs out, the tick can stay up to about 2.5 minutes** in a Desk that is already open: it asks the ERP again after
  2 minutes and drops an answer older than 2.5;
- **a gap that stays:** whoever got such a statement can report a transfer with that person that never happened, within its 10
  minutes (2 more either way). It stands under the reporter's own name and PC. The other person's own line for the same file (same
  SHA-256) is then missing: **compare the two before relying on such a line.** And when an address passes to another PC, the old
  statement can work there for the rest of its 10 minutes, while that sign-in stands;
- symbols and invisible characters are taken out of every device's LocalSend name, so no name brings a tick of its own;
- **one record per offer that came to nothing** (refused, taken back or not answered), however many files it named: the first
  file's name, how many files, the total size. At most 20 refused offers a minute from one address are recorded; at most 40 of
  one address and 200 in all wait for the ERP, and they give way before any other record;
- a thin client lists Windows clients, to send files to them, **only from its own next update on**, never as verified: a
  thin client does not ask the ERP about statements. Until then a Windows client can send to a thin client, not the other way round (P198).

## 1. What it is for, and who uses it

People on a thin client need to pass a file to someone who is not on a thin client (a phone, a laptop) on the same
office network, or over the private network. [LocalSend](https://github.com/localsend/localsend) is a free app for
Windows, macOS, Linux, Android and iOS that does this without any server. The owner decided (20 December 2026) that the
thin client speaks its open protocol, so ordinary LocalSend apps find a thin client and send to it, and the thin client
sends to them.

| Role | Uses it for |
|:--|:--|
| Office staff | accept a file someone sends (it goes to their Drive, Personal, Downloads); send a file from Drive to someone |
| Operator | the five settings below, in the thin clients' signed settings |
| Owner | who may send to whom (`localsend.peers`) |

## 2. Setting it up from scratch

1. An image with `thinclient-localsend` (P326 or later). Nothing to install on the thin client.
2. The settings (optional; the defaults are the owner's): `localsend.*` in the deployment profile, signed with the
   other thin-client settings (see [Thin clients](thin-clients.md)).
3. The other side: the LocalSend app from its official store or <https://localsend.org>. In its settings, keep
   encryption (HTTPS) on, the default.

## 3. The workflow

- **Signed in only.** While a person is signed in to the Desk (a Work session), the thin client shows up in LocalSend
  apps as **LS_name**: `name` is the person's sign-in name up to the "@" (the office network never sees the whole mail
  address). Nobody signed in, a Personal session, or both `receive` and `send` off: the thin client is silent, answers
  nothing and its port is closed.
- **Receiving.** Someone picks LS_name in their app and sends. The Desk shows "LS_sender wants to send you <file>
  (<size>)" with **Accept** and **Decline**. Only after Accept are the bytes taken; they are kept in memory only and the
  Desk puts them into the person's Drive, Personal, Downloads, and says "Saved to Drive → Downloads: <file>" (owner,
  20 December 2026: "we already have 'Downloads' lets use it rather than creating another folder"). Decline, no answer in 60 seconds, a file over
  `localsend.max_mb`, a file type not in `localsend.allowed_types`, or somebody already sending: the sender's app is told no (the protocol's refusal), and nothing
  is kept.
- **Sending.** The person may send any file they can open in Drive (of an allowed type). The person types
  a name in the search box (LocalSend devices seen on the office network, and the organization's other thin clients on
  the private network), picks one, and the Desk hands the file over. The thin client asks the other device, which shows
  its own Accept question; the Desk shows: waiting, accepted, declined, done or failed.
- **Between offices, over the private network.** A thin client in one office finds and sends to a thin client in
  another office over the private network: the private network's access policy lets one thin client reach another
  thin client's LocalSend port, 53317, and nothing else of it (owner, 20 December 2026). Only that path gives the
  green tick: a colleague is verified only when reached over the private network, so without the rule every row would
  show the yellow question mark. Phones, servers and other devices on the private network have no rule for it.
- **Windows clients (P198; from the thin client's next update).** A thin client finds and lists the organization's
  Windows clients (the tag `tag:desktopclient`, which only an administrator's approval gives), and files go both ways. They
  are **never verified**: they show as "LS_name" with the yellow question mark, without a full name, in the send list, in
  the question before a file is accepted and in the transfer record. The tag proves which PC it is, not who uses it: on a
  PC any program of its user can speak for the app and claim any name. For the same reason a thin client does not tell a
  Windows client the full name of the person signed in.
- **Sign-out** wipes everything held and cancels what is being sent.
- **Desks on one PC** (P281; owner, 21 December 2026: "i dont see v15 on my windows localsend. why?"). On a PC that runs
  several desks, each desk is found in LocalSend apps on the office network like a thin client of its own: the PC
  announces each desk where someone is signed in, under that desk's LS_name, and passes the transfer through to that
  desk on a port of its own. A desk where nobody is signed in is not announced and its port is closed. Nothing changes
  for the person: the Accept question, the Drive folder and sending are the desk's own.

## 4. The rules (logic)

| Rule | Who decided, when, why | Decision log |
|:--|:--|:--|
| The thin client speaks LocalSend's protocol (version 2), as a configurable item, to share files on the office network with people who are not on thin clients, and over the private network. | Owner, 20 December 2026: "can you build local send within ts.image and make it a configurable item ... i think this is useful for sharing files on lan with other non-TS users / they're on vpn so remote sharing also possible?"; "get this in the current build". | "Thin client: sharing files with LocalSend (P326)" |
| Defaults: receive on, send on, 10 MB, documents and images, from everyone on the office network. | Owner, 20 December 2026: "lets accept files from all users on lan for now ... when full onboarding is finished, we'll restrict sharing within organization / both this will be an admin setting". | same |
| Any file the person can open in Drive may be sent; there is no setting for the folders it comes from. | Owner, 20 December 2026: the restriction to remove is "send only from Downloads" (an earlier draft had `localsend.send_folders`, default Downloads; never released). | same |
| Only the file types in `localsend.allowed_types` are taken or sent (default documents and images), an admin setting. | Owner, 20 December 2026, correcting a draft that had dropped the type limit: "i didn't say this". | same |
| The recipient list marks our own: a colleague on one of our thin clients, reached over the private network, is verified (green tick, hover "verified"); anyone else is unverified (yellow question mark, hover "unverified"); no extra confirmation step. A verified row shows the person's full name. | Owner, 20 December 2026: the recipient list must show whether a person is really ours. | same |
| The private network lets a thin client reach another thin client on port 53317 (LocalSend) and nothing else of it; no other kind of device gets a rule for it. The verified mark depends on it. | Owner, 20 December 2026: "LocalSend between thin clients only"; "go, both as recommended". | same |
| `peers: "organization"` means the private network only: devices whose address is a peer in this thin client's private-network list. Devices on the office network are ignored whatever they call themselves. | Design (P326): a LocalSend name is chosen by whoever runs the app, so "LS_" plus a colleague's name proves nothing; a private-network address does, because only the company's enrolled devices get one. | same |
| The name is LS_ plus the sign-in name up to "@". | Design (P326) on the owner's "LS_<signed-in user>": the office network should not learn mail addresses. | same |
| Received files are never written to the thin client's disk; the Desk saves them in Drive. One incoming transfer at a time; files over the limit are refused before anything is sent. | Design (P326), from the owner's "held in memory"; one at a time keeps memory bounded and the question simple. | same |
| Every send and receive is reported to the ERP: the time, from, to, the file's name, size and SHA-256 fingerprint, the result and the receiver's copy in Drive; never a copy of the file; admins only; kept 1 year by default (an ERP setting). Transfers between two devices that are not ours are not seen. | Owner, 20 December 2026: "LS: server need to keep a track of who sent whom and what"; "copy not requried", "only admin", then "go, add it to this build". | "LocalSend on thin clients: the ERP keeps who sent whom which file, admins only, no copy — P329" |
| The thin client reports with the Work session's ticket (P236), which proves the person and the thin client; reports wait on TC_DATA while the ERP cannot be reached. | Design (P329): the ticket is the ERP's own signature for who and where; the service runs as long as the PC, so a report made just before a sign-out or a restart still goes. | same |
| A PIN (LocalSend's optional "PIN required") is not offered: the Desk's Accept question stands in for it. Sending to a device that asks for a PIN fails with a message. | Design (P326): keeps the first version small. | same |

## 5. In the code

**Files:** `integrations/thinclient/rootfs/usr/local/sbin/thinclient-localsend` (the service),
`rootfs/usr/local/lib/thinclient/tclocalsend.py` (the protocol's messages, names, the peer list, the firewall rule),
`rootfs/etc/systemd/system/thinclient-localsend.service`; P329's reports: `tclocalsend.Journal`, `post_report`,
the service's `Reporter`, `thinclient-profile-ctl`'s `work-ticket`; settings in `tcsettings.py` (`localsend` group). Tests:
`tests/test_thinclient_localsend.py`.

**The protocol** ([LocalSend protocol v2](https://github.com/localsend/protocol)): until 24 December 2026, UDP multicast
224.0.0.167 port 53317 on the office network (no longer: nothing is announced by multicast, and no group is joined); HTTPS on TCP 53317 with
`/api/localsend/v2/register`, `/info`, `/prepare-upload`, `/upload`, `/cancel`. The certificate is the PC's own: made
at its first start (RSA 2048, self-signed, 10 years) and kept in the vault (`/run/thinclient-vault/localsend`, sealed
to the PC); with no vault open, one is made for this start only. The fingerprint is the SHA-256 of the certificate
(64 lower-case hex digits; a device's announced fingerprint is compared without regard to case). When the thin client sends, it checks that the receiver's certificate has the fingerprint
it announced. The private network's other thin clients (peers with the tag `tag:thinclient` in `tailscale status
--json`: only an administrator's approval gives it, while the name a device reports for itself proves nothing) are asked with `POST /register` every 2 minutes, because multicast does not cross the private network. They can be reached because the private network's access policy (`integrations/headscale/policy.hujson`) has one rule for it: `{"action": "accept", "src": ["tag:thinclient"], "dst": ["tag:thinclient:53317"]}` (owner, 20 December 2026: LocalSend between thin clients only); `tests/test_headscale_module.py` checks it is the only way a thin client reaches another thin client.

**Desks (P281)**: a desk VM is its own node on the private network and is found there like any thin client. Its QEMU
still forwards one port of the PC to the desk's 53317 (`host.localsend_port` + N − 1; `tchost.localsend_ports`), and the
PC's firewall rule accepts that port from the PC itself only. **Replaced 24 December 2026:** the PC no longer asks its
desks whether they are announcing nor announces them on the office network (P326's `DeskRelay`, `desk_info`), because
LocalSend no longer speaks on the office network at all.

**LS_broadcast (P374)**: a UDP datagram to port 53317 from the private network that starts with `{"ls_broadcast"` is the
server's nudge, not a LocalSend message (`tclocalsend.nudge_parts`, `nudge_message`, `NudgeGate`, the service's
`on_nudge` and `nudge_signed`). It is acted on only when gpgv accepts its signature with the settings keyring
(`/etc/thinclient/settings-keyring.gpg`), its time is within 600 s of the PC's clock (`NUDGE_AGE_SECONDS`), its id was
not seen before (the last 64), and at most once per kind every 20 s (`NUDGE_GAP_SECONDS`). Acting is only writing
`/run/thinclient/settings-nudge` or `update-nudge`, so the PC fetches what is published (itself signed) sooner. It is
listened for in every state, also while nobody is signed in.

**Refusals to a sender** (the protocol's codes): 403 declined, no answer in 60 s, a file (or the files together) over
`max_mb`, a file type not allowed (any one file refuses the whole transfer, before the person is asked), nobody signed in, receive off, or a sender not allowed by `peers`; 409 another transfer is under way; 429 too
many requests from one address; 400 a body that is not the protocol's; 401 never (no PIN). Upload: 403 wrong
session, file or token, or another address; 409 another session; 413 more bytes than announced; 422 the SHA-256 the
sender gave does not match.

**File types** (one list, `tclocalsend.TYPES`): a file's type is decided by its name's extension (lower case); the
MIME type the sender gives must be empty, `application/octet-stream` or one of that category's MIME types, else the file
is refused. A name without an extension is refused unless `any` is allowed.

| Category | Extensions | MIME types |
|:--|:--|:--|
| `documents` | pdf, txt, csv, rtf, md, doc, docx, odt, xls, xlsx, ods, ppt, pptx, odp | `application/pdf`, `text/plain`, `text/csv`, `text/markdown`, `application/rtf`, `text/rtf`, `application/msword`, `application/vnd.openxmlformats-officedocument.*` (word, spreadsheet, presentation), `application/vnd.ms-excel`, `application/vnd.ms-powerpoint`, `application/vnd.oasis.opendocument.text`, `.spreadsheet`, `.presentation` |
| `images` | jpg, jpeg, png, gif, webp, heic, heif, bmp, tif, tiff | `image/jpeg`, `image/png`, `image/gif`, `image/webp`, `image/heic`, `image/heif`, `image/bmp`, `image/tiff` (no SVG: it can carry scripts) |
| `audio` | mp3, m4a, aac, wav, ogg, opus, flac | `audio/*` |
| `video` | mp4, m4v, mov, webm, mkv, 3gp | `video/*` |
| `archives` | zip, 7z, tar, gz | `application/zip`, `application/x-7z-compressed`, `application/x-tar`, `application/gzip` |
| `any` | every type (alone in the list) | every type |

**Names from a sender** are never used as paths: the name is cut to its last part after any `/` or `\`, control
characters and leading dots are removed, it is cut to 255 bytes, and an empty result becomes `file`. The Desk saves it
in Drive under that name.

**Firewall** (nftables table `inet thinclient_localsend`, input hook): since 24 December 2026 the private network only.
UDP 53317 is accepted on `tailscale0` in every state (LS_broadcast and the protocol's own messages there); TCP 53317 is
accepted on `tailscale0` while a person is signed in and receive is on; both are dropped everywhere else, the office
network's interfaces (`en*`, `eth*`, `wl*`) always. `peers` no longer changes the rule (the private network is the only
one either way). On a PC that runs desks, each desk's port is accepted from the PC itself only and dropped everywhere
else. The service's stop closes the desks' ports with the rest. Before 24 December 2026 the office network's interfaces
were opened too (**replaced**).

**Limits:** one incoming transfer at a time; 20 requests a minute from one address; at most twice `max_mb` held in
memory waiting for the Desk, and at most 160 MB of file bytes in memory at once (incoming, held and going out
together: a new offer or send above it is refused, `busy`); held files go after 10 minutes, at sign-out and when the
service stops. At most 24 office-network connections and 16 Desk connections at once (more are closed at once), each
closed after 30 s without a byte; datagrams (UDP 53317) go to 4 worker threads through a queue of 64 (a flood is
dropped). A server or the datagram listener that stops is started again within seconds, and the main loop never
ends on an error, so held files are not lost. The service runs
as root with every capability dropped except `CAP_NET_ADMIN` (the firewall rule), a read-only file system, no shell,
and at most 400 MB of memory.

### The local API for the Desk page

`http://127.0.0.1:8770`, JSON unless stated, this machine only. A request is answered only when all of these hold,
exactly as the Web app's helper on 8768:
- the `Host` header is `127.0.0.1:8770`;
- the `Origin` is the Desk's own (`/etc/thinclient/desk-origin`); CORS answers that origin only, with
  `Access-Control-Allow-Private-Network: true` on the preflight;
- the connecting socket belongs to the kiosk user;
- it carries `X-Thinclient-Web-Token`: the same token the Web app's helper takes (`window.thinclientWebToken`).

Errors are `{"error": code, "message": text}` with an HTTP status; the Desk shows `message` to the person. Codes:
`not-allowed` (403), `not-signed-in` (409), `off` (409: the setting is off), `busy` (409), `too-large` (413),
`type-not-allowed` (415: the name's type is not in `localsend.allowed_types`),
`bad-name` (400), `bad-request` (400), `unknown-peer` (404), `unknown` (404), `failed` (500).

| Call | Answer |
|:--|:--|
| `GET /localsend/status` | `{"available": true, "signed_in": bool, "alias": "LS_name" or "", "fingerprint": hex, "receive": bool, "send": bool, "max_mb": 10, "allowed_types": ["documents", "images"], "peers": "all" or "organization", "full_name": text, "incoming": [offer], "received": [file], "sending": [transfer], "save_failed": [failed], "refused_not_recorded": n}` (P329: refused offers over the per-sender limit, counted since the service started). The Desk asks every 2 seconds while signed in. |
| `POST /localsend/incoming/<id>/accept` | `{"id": id, "state": "accepted"}`; the files arrive in `received` |
| `POST /localsend/incoming/<id>/decline` | `{"id": id, "state": "declined"}` |
| `GET /localsend/received/<file_id>` | the bytes (`application/octet-stream`, `Content-Length`) |
| `POST /localsend/received/<file_id>/saved` `{"result": "accepted", "drive_path": text, "drive_link": "https://…"}` or `{"result": "virus"}` (P329; an empty body counts as accepted without a path) | `{"id": file_id, "saved": true}`: Drive stored it (or found a virus and deleted it); the bytes are dropped, and the transfer record gets the result and the receiver's copy in Drive |
| `POST /localsend/received/<file_id>/failed` `{"reason": text}` | `{"id": file_id, "failed": true}`: Drive did not store it; the bytes are forgotten at once (nothing stays held) and the file is listed in `save_failed`, so the Desk shows "Could not save the file. Nothing was saved." `reason` (up to 200 characters) is for the log, never shown |
| `POST /localsend/me` `{"full_name": text}` | `{"full_name": text}`: the signed-in person's full name, which the Desk knows (never a mail address: one with "@" is refused, `bad-request`); sent once after sign-in, forgotten at sign-out. Our other thin clients see it, never the office network |
| `GET /localsend/peers` | `{"peers": [peer]}`, newest first, only those `localsend.peers` allows; the Desk filters for its search box |
| `POST /localsend/peers/refresh` | `{"started": true}`: announce again and ask the private network's thin clients |
| `POST /localsend/send?to=<to>&name=<file name>`, body: the file's bytes | `{"id": id, "state": "waiting"}`. `to`: the picked row's `to` from `/localsend/peers` (`fingerprint@address`; a bare fingerprint takes the newest row with it), or an address `host` or `host:port` (IPv4) |
| `GET /localsend/send/<id>` | one `transfer` |
| `POST /localsend/send/<id>/cancel` | `{"id": id, "state": "cancelled"}` |
| `POST /localsend/end` | `{"ended": true}`: the Desk's sign-out; everything held is wiped and sending stops |

- **offer:** `{"id", "from": {"alias", "fingerprint", "address", "device_type"}, "files": [{"name", "size", "type"}],
  "total": bytes, "expires_in": seconds, "verified": bool, "full_name": text}`: waiting for Accept or Decline (gone
  after 60 s). `verified` and `full_name` follow the peer row's rule (below): `verified` is true only when the
  sender's address is one of our thin clients on the private network (the same `verified()` check); `full_name` only
  then, from the sender's offer or its peer row, else `""`. The Desk's prompt shows the same mark as the send list
  (owner, 20 December 2026).
- **file:** `{"id", "name", "size", "type", "from_alias", "time"}`: accepted and fully received, waiting for Drive.
- **failed:** `{"id", "name", "reason", "time"}`: a received file the Desk could not save; forgotten, listed for 10
  minutes and gone at sign-out.
- **peer:** `{"to", "alias", "fingerprint", "address", "port", "protocol", "device_type", "device_model", "source":
  "lan" or "private-network", "verified": bool, "full_name": text, "seen": seconds ago}`. One row per device and
  address: the same alias (even the same device) seen over the private network and on the office network is two
  rows. `"verified": true` only when the device was reached over the private network and its address is one of our
  thin clients in the private network's peer list (`tailscale status`, peers with the tag `tag:thinclient`, which only
  an administrator's approval gives; a Windows client, `tag:desktopclient`, is listed but always `false`, P198); every office-network (multicast) row is `false`, whatever its source address. The Desk shows a green tick (hover "verified") or a yellow question mark
  (hover "unverified"); no extra confirmation step (owner, 20 December 2026). `"full_name"`: only on verified rows
  (else `""`): our thin clients add `fullName` to their `/info` and `/register` answers only for verified
  callers (one of our thin clients, by the same rule), and to the `info` of their `prepare-upload` only when the receiver is one of
  our thin clients by the same rule, so the receiving Desk can name the sender.
- **transfer:** `{"id", "to": {"alias", "address"}, "name", "size", "state", "sent": bytes, "message"}`; `state`:
  `waiting` (the other device is asking its person), `accepted` (bytes going), `declined`, `done`, `failed` (`message`
  says why: busy, needs a PIN, no answer, wrong certificate, too large, the connection), `cancelled`.

The Desk's own side: Accept and Decline, then `GET /localsend/received/<file_id>` and the upload into Drive,
Personal, Downloads, then `POST .../saved` (or `POST .../failed` when Drive refused it); the search box and the send dialog. The thin client never talks to Drive.

### The transfer record (P329)

Owner, 20 December 2026: "LS: server need to keep a track of who sent whom and what"; on the record: "copy not
requried", "only admin", then "go, add it to this build". The ERP's side (the record, who may read it, the retention)
is in `erpnext_drive_integrations/thinclient_sessions/README.md`, "The LocalSend transfer record".

- **What is reported, once per file, when it is finished:**

| Direction | Result | When |
|:--|:--|:--|
| received | `declined` | the person declined, or did not answer in 60 seconds (detail says which) |
| received | `cancelled` | the sender cancelled, or the person signed out, before or during the transfer |
| received | `failed` | the sender stopped sending (2 minutes), Drive did not save it (`/failed`), not saved within 10 minutes, or signed out before it was saved |
| received | `accepted` | Drive saved it (`/saved`), with the receiver's copy in Drive |
| received | `virus` | Drive found a virus and deleted it (`/saved` `{"result": "virus"}`) |
| received | `refused-type`, `refused-size`, `refused-busy`, `refused-off`, `refused-outside`, `refused-signed-out` | an offer refused before the person is asked: a file type not allowed, over `max_mb`, another transfer under way, receiving switched off, a device outside the organization (`peers: organization`), nobody signed in. The file's name and size come from the offer; no fingerprint (no file arrived). At most 20 a minute per sender address are recorded; the rest are counted, and the count goes into that address's next record (and `refused_not_recorded` in the status) |
| sent | `sent`, `declined`, `failed`, `cancelled` | the transfer's end state (`done` is reported as `sent`) |

  Each report: a new `id` (32 hex), `at` (the PC's time), `direction`, `result`, `file_name`, `file_size`, `sha256`
  (computed from the bytes; for a file never received, the sender's announced one or empty), `detail`, and the other
  device: `peer_alias`, `peer_address`, `peer_fingerprint`, `peer_verified` (one of our thin clients over the private
  network), `peer_full_name` (verified only). Never the file's bytes. Not reported: requests refused for coming too
  often (the protocol's 20 a minute) or not being the protocol's. **Nobody signed in** and **outside the
  organization** are rare in practice: the firewall closes the port when nobody is signed in and, with `peers:
  organization`, keeps it open on the private network only; and a report made with nobody signed in is stored with
  an empty user, so no ticket is ever attached to it: it is never sent, and the thin client drops it after 30 days.
- **Who and where:** the service asks `thinclient-profile-ctl` (verb `work-ticket`, root only) for the open Work
  session's ticket, person and thin client name every 2 seconds, and adds them to each report as it is made, so a
  report keeps the session it happened in (also across a sign-out). A report made before the Desk's ticket came
  through waits for that person's ticket.
- **Kept until the ERP has it:** the reports wait in `reports.json` (0600) under `localsend/` on the data partition
  (TC_DATA, `/run/thinclient-data`; in memory, `/run/thinclient/localsend-reports`, when the PC has none), so a
  restart or a power cut loses nothing. At most 2000 (the oldest go first); a report not sent within 30 days is
  dropped. **P350:** the ERP refuses a report whose session ticket is more than 24 hours (`ticket_max_hours`) after the
  ticket's signed time (when the ERP wrote the session) when the ERP receives it (`tc_old_ticket`, 403), and the thin client drops it on that 403. So a thin client that cannot
  reach the ERP for more than 24 hours (a weekend outage, for example) loses its queued LocalSend reports and session
  events for good. They are sent in order to the ERP's `erpnext_drive_integrations.thinclient_sessions.localsend_api.report`
  (POST, JSON, the report with `ticket`, `user`, `device`), from the Desk's own address (`/etc/thinclient/desk-origin`);
  while the ERP does not answer, the wait grows from 15 seconds to 5 minutes. A refusal (400, 403, 404, 409) drops the
  report; anything else is tried again. The ERP's id check makes a resend harmless.
- **An ended session on the ERP keeps the report** (the ERP side, 27 December 2026): on 403 `tc_session_ended` (the ERP
  closed the session after 30 minutes without hearing from it, for example during a network cut; the next beat with
  the session's own ticket reopens it) the report stays and is sent again after the next beat (5 minutes,
  `REPORT_ENDED_WAIT_SECONDS`), for at most 2 hours from its first such refusal (`REPORT_ENDED_KEEP_SECONDS`: long
  enough for a cut and the beats that reopen the session, short enough not to carry reports of a session the ERP really
  ended), within the 2000. That session's other reports wait with it; other sessions' reports go on. The 2 hours are
  counted in memory, so a restart of the service starts them again. Other 403s drop the report as before. Code:
  `post_report` (`ended`), `Journal.send` (`ended`, `last_ended`), `thinclient-localsend` `Reporter._run`; tests in
  `tests/test_thinclient_localsend.py` (`Reports`).
- **Not checked yet:** a real ERP and a real thin client (only the unit tests and the fake peer on one machine); that
  the service can make its folder on a FAT32 TC_DATA made by Windows.

**Settings** (in the signed settings, group `localsend`; checked when signed and again when applied, written to
`/etc/thinclient/localsend.json`, which the service reads every few seconds: nothing restarts. Left out of the signed
file while all hold their defaults, so images built before P326 still take the file):

| Setting | Default | Allowed | What it does |
|:--|:--|:--|:--|
| `localsend.receive` | `true` | true, false | others may send to this thin client |
| `localsend.send` | `true` | true, false | the person may send from Drive |
| `localsend.max_mb` | `10` | 1 to 100 | the largest file (and all files of one transfer together) in either direction |
| `localsend.allowed_types` | `["documents", "images"]` | 1 to 5 of `documents`, `images`, `audio`, `video`, `archives`, each once; or `["any"]` alone | the file types taken and sent (the table above) |
| `localsend.peers` | `"all"` | `"all"`, `"organization"` | `all`: any device on the private network (since 24 December 2026; before, the office network too); `organization`: our thin clients only, by the tag only an administrator's approval gives (section 4) |

On a PC that runs desks, one more, in the `host` group (it is bound when a desk starts, so it applies at the next start):

| Setting | Default | Allowed | What it does |
|:--|:--|:--|:--|
| `host.localsend_port` | `53318` | 1025 to 65532; the four ports from it must not include 53317, 22220 or 8765 to 8770 | the PC's port for desk 1's LocalSend; desk N uses this + N − 1 |

The desks' timing is fixed in `tclocalsend.py` with the protocol's other timings: `DESK_CHECK_SECONDS` (10) and
`DESK_CHECK_TIMEOUT` (3).

## 6. SOPs and related guides

- **SOPs:** none: the person's steps are in the workflow; the operator's choices are the settings.
- **Guides:** [Thin clients](thin-clients.md), [The Web app on thin clients](thin-client-web.md), [The Desk](desk-portal.md).
- **Open source:** LocalSend's protocol is implemented by us from its published description; no LocalSend code is
  copied (see `docs/open-source.md`).
- **Work item:** P326.
