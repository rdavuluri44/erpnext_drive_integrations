# Windows client: how its parts talk to each other (P198, step 1)

One page, so the parts can be built side by side. A change here comes first, then the code on both sides.
The agreed behaviour is in `docs/guides/desktop-client.md`. AI-assisted by Claude Code.

## Parts

| Part | Folder | What it is |
|:--|:--|:--|
| App | `app/` | C++ on CEF (Chrome style, sandbox on): `wc.exe` is CEF's `bootstrap.exe` renamed, our code is `wc.dll`. Window, tray, keys, own-sites rule, downloads, printing, notifications. Replaces the step 0 trial in `shell/` |
| Pages | `app/pages/` | Our own local pages, HTML, CSS and plain JS, no outside files, served by the app as `https://wc.invalid/<page>` |
| Node | `node/` | Go, `wc-node.exe`: private network, password proxy, approval, LocalSend, support viewing |
| Updater | `update/` | Install, autostart, update, removal, signature check |
| Desk | the ERP's `place_holder.html` and server code | The shared Desk; it knows a Windows client only by `window.desktopClient` |

## 1. App and node: JSON lines on the node's stdin and stdout

UTF-8, one object a line, at most 64 KiB. Secrets only here, never on a command line or in a log. End of stdin ends the
node. Every message has `"t"`. Unknown message types are ignored; an unknown field in `config` is refused.

App to node:
- `{"t":"config","v":1,"proxy_password","helper_token","control_url","state_dir","hosts":[...],"device_name","downloads_dir","approval_url","support_admins":[...],"support_consent_seconds","support_session_minutes","call_server","call_password"}`
  first, once. Both secrets are new at each start, 32 characters or more. `support_admins` is accepted and not
  used any more (section 13); the two support limits are optional
  (defaults 30 s and 60 min, ranges 10-120 s and 5-480 min). `call_server` (`100.x.y.z:port`, the call server's address on
  the private network, from 100.64.0.0/10) and `call_password` (new at each start, 32 characters or more) come together or not
  at all, else `bad_config`; without them the node opens no call relay (section 7). The app makes the password (64 hex digits)
  and sends both only when `chat_site` is set too.
- `{"t":"window","hwnd":"<decimal>","visible":true|false}` when the window is made, put away or shown.
- `{"t":"support_answer","id","allow":true|false}`, `{"t":"support_end","id"}`
- `{"t":"signed_out"}` ends support viewing, forgets the LocalSend person and their statement (section 2), and ends the calls. The
  call relay stays open for the next person. The app closes the chat page too, or it could call again by itself. The Desk's
  `POST /session/end` alone ends LocalSend only.

Node to app:
- `{"t":"state","state":"starting"|"needs_approval"|"connected"|"lost"|"failed","code":"<approval code or error code>"}`
- `{"t":"ports","proxy":N,"helper":N,"calls":N}` (`calls` only with a `call_server`) once all listen (127.0.0.1 only). When the node ends, the app stops using both.
- `{"t":"support_ask","id","name"}`, `{"t":"support_started","id","name"}`, `{"t":"support_ended","id"}`. Every ask gets
  exactly one `support_ended`, also after Decline or no answer; the app then closes the question or the bar. An ask while
  the window is put away brings the window to the front first, as on the thin client.

## 2. The node's helper port

The same HTTP calls, answers and error codes as the thin client's helper for LocalSend (`/ping` and the LocalSend paths
that `place_holder.html` calls), so the Desk's screens are shared. Each call carries `X-Thinclient-Web-Token:
<helper_token>`; the Origin must be the Desk's; loopback only. Paths the Windows client does not have answer 404.
A received file is written to Downloads first, then listed under `received` in `/localsend/status` as `{id, name, size}`,
or with `failed: true`; `POST /received/<id>/saved` or `/failed` takes it off the list.
LocalSend is on only between `/session/begin` and the sign-out, as on the thin client: the Desk reads `/session/status`,
gets a ticket for transfer reports only (`localsend_api.windows_ticket`, one hour, renewed every 30 minutes) and hands it
over with `/session/begin`. A report refused with `tc_old_ticket` or `ls_signed_out` is kept and sent with the same
person's next ticket, never another person's. The node sends no Work session events with this ticket.
The node sets `verified` and `full_name` only for thin clients; what a Windows client says of itself is never believed,
because any program of that PC's user can claim a name. The person's own full name is sent to thin clients only.

**The tick for Windows clients: the ERP vouches, never the other PC.**
- The sender's Desk asks `localsend_api.peer_statement` (POST `address`: this node's private address, from
  `/localsend/status`, field `address`, `""` until connected): `{ok, statement, expires_in}`. An address is one of the private
  network's (`100.64.0.0/10` or `fd7a:115c:a1e0::/48`), in its one written form. `statement` is random and says nothing by
  itself; the ERP keeps who asked, from which computer sign-in, for which address. Good for 10 minutes (`expires_in` 600) and
  only while that sign-in stands; the ERP keeps only its SHA-256, for 2 hours, to check a report that comes later. Refusals:
  `ls_signed_out` 403, `ls_bad_request` 400, `ls_too_many` 429.
- The Desk hands it to its node: `POST /localsend/statement` `{statement}` (`^[A-Za-z0-9_-]{16,128}$`), every 5 minutes and at
  each sign-in: `{"stored": true}`, or `bad-request` 400, `not-signed-in` 409. The node forgets it at the sign-out, and after 10
  minutes. The node sends it as the extra field `statement` in its device information and offers, to devices tagged
  `tag:desktopclient` or `tag:thinclient` only.
- The receiving node lists it as `statement` beside `address` (the address the private network itself reports, never one the
  other side wrote): in a peer's row both, in an offer `from.address` and `statement` beside `verified`. `statement` is `""`
  when there is none or its form is wrong. The node still says `verified: false`.
- The receiving Desk asks `localsend_api.check_statement` (POST `statement`, `address`): `{ok, full_name}` only for a live
  statement made for exactly that address; every other case, also past its limit, is one and the same answer without a reason
  (`{ok: false}`). An offer is shown at once with the question mark; the Desk asks again after 2 minutes. Only with a yes the
  Desk shows the tick and the name. No answer, or an error: the question mark.
- The node's transfer report carries `peer_statement` (`""` when none). It counts when it was made for exactly `peer_address` and
  the transfer's time lies in its 10 minutes, 2 more either way. A `peer_verified` from a Windows client counts for nothing, as
  before. An ERP that knows the field comes before nodes that send it.

## 3. App and Desk: `window.desktopClient`

Set by the app before any page script, in the top frame of the Desk's own origin only, frozen:

- `version`: like `"v0.1"`
- `helper()`: `{base:"http://127.0.0.1:N", token}` or `null` while the node is not connected
- `notify(kind, count)`: `kind` is `approval`, `mail`, `chat`, `task`, `file` (someone wants to send a file) or `signin`
  (the sign-in ended while the window was put away; sent once, never after the person's own sign-out). The app owns the texts and
  shows one only while the window is put away; it shows nothing for a `count` that did not grow. A click on any of them brings
  the window back. On the Desk's address the Desk gets `open` with the kind; when the window has left it (an expired session leads
  to the company website), the app loads the Desk again and sends no `open`
- `unsaved(names)`: the apps with unsaved work (`[]` when none), for the question on Quit
- `keepOffline(inbox, tasks)`: the last-read lists, already without pay and amounts, kept in the app's memory only; each
  is at most 50 of `{title, detail}`, strings of up to 200 characters; two empty lists clear the copy
- `signedOut()`: the person signed out; the app clears the offline copy and the notification counts, tells the node and ends
  Chat (section 7). The same happens when the window leaves the Desk's address or goes to its `/login`. It may be called more than once
- `on(event, fn)`: `helper` (the helper came or went), `open` (`kind`: a notification was clicked), `visible` (`true` or
  `false`), `update` (`{version}`: an update is ready; sent again after each load of the Desk while one waits)
- `restartForUpdate()`

A missing function never breaks the Desk: it checks before each call. The app checks every value it is given
(type, length, range) and accepts calls only from that origin's top frame. The Desk is recognised by this object alone:
the app puts no mark in its User-Agent.

## 4. App and local pages: `window.wcPage`

`wcPage.state()` gives `{page, code, app, items, ...}`; `wcPage.on("state", fn)`; `wcPage.act(name)` with `name` one of
`sign_in`, `bluetooth_settings`, `update_now`, `retry`, `close`, `allow`, `decline`, `end_support`, `keep_working`,
`close_anyway`. Pages: `start`, `approval`, `signin-failed`, `no-bluetooth`, `offline`, `too-old`, `not-set-up`,
`support-ask`, `support-bar`, `unsaved`, `paused`. `support-ask` and
`support-bar` read `name` (the question also has an `id`, which the bridge adds to the answer by itself); `no-bluetooth` reads the codes `off` and `none`; `too-old` reads `working` and `failed`. The page
`download` (the strip at the bottom) reads `saved`, `failed` and `blocked` and has the actions `open_file` and `show_file`
(`blocked` has no button). `paused` reads `product`, the shown name (`name` in `config.json`), and has only `close`, which
puts the window away. `paused` comes before `too-old` when both hold. When either comes up, the Desk behind it is emptied and the windows it opened are closed. If the engine itself cannot start, the app shows Windows' own message box.

## 5. App and updater

- Settings: `config.json` beside the program, written when the package is built for a deployment: server address, own
  sites, control server, product name, `publisher`, `update_url`, `update_key` (public half), optional `update_channel`
  and `update_key_spare`. `sign_in_site` (`https://name`, one of `hosts`): only over it do the no-Bluetooth and
  sign-in-failed pages appear. The repository holds only `config.example.json`.
- The updater writes `update-ready.json` (`{"version"}`) when a checked update is ready; the app reads it at start and
  every 15 minutes. `update.exe apply` ends the app, switches and starts it again. `update.exe check` looks for one.
- Installed in `%LOCALAPPDATA%\Programs\<product>\`: versions in `versions\<version>\`, app and node data in `data\`,
  a small starter `wc.exe` (the one autostart and the Start menu use), `update-ready.json` and `too-old.json`
  (`{"version","after"}`) at the top. A waiting update is also finished at the next start.
- The app runs `update.exe check` every 4 hours, outside any job object that ends with the app.
- `update-status.json` at the top: `{"version","channel","paused","offered","list_issued","last_good","last_try","reason"}`, the
  PC's clock in UTC. `paused`: whether the program that was started last is paused. `reason`: `ok`, `version_failed` (the offered
  version did not come up here), `not_checked`, or a code of `update/README.md`.
- `chromium_min` in `app/cef.lock.json`: a release with an older engine is refused. A trial build (`-Trial`) has its own
  channel `trial` and file names, and never mixes with the release.
- A pause comes from the signed update list: `paused` (`true`) pauses every version, `paused_below` (a version) every version older
  than that one, and stays in every later list. While the running version is paused, the updater keeps `paused.json` at the top;
  only its presence counts. It goes when a good version starts, and is back before an older one starts. Only a newer good list
  changes a pause. The app reads the file at start, every 15 minutes and after every check, and shows `paused` instead of the Desk
  while it is there.
  - With unsaved work the page `unsaved` comes first. "Close anyway": `paused`. "Keep working": `paused` as soon as nothing is
    unsaved, the question again every 15 minutes, and `paused` in any case **30 minutes** after the first look that asked for it
    (`kPauseWaitSeconds`, a constant). Sleep counts; the PC's clock, new unsaved work or another answer change nothing. After a restart
    of the program, or without unsaved work, it comes at once. A call alone is not waited for.
  - While `paused` is shown and `update-ready.json` is there, the app runs `update.exe apply` without a question, once for each
    `last_good` of `update-status.json`. It keeps that in `data\pause.json` (`{"good","until"}`), or does not try. The window comes back
    put away if it was (for 5 minutes at most).
  - A good list is signed with our key, for this product and channel, in date and not older than one already seen. Any other
    neither begins nor ends a pause; neither does a setup file. A pause outlasts its list's end date. `paused.json` also keeps
    the list's serial, so an old list cannot end a pause when `state.json` is lost.
  - The version with the fix starts without `paused.json`, on trial. If it does not come up twice, the file is back first.
- `update_url` is fetched by the updater over the ordinary network, never through the node, so that a paused PC still gets the fix
  while the network's policy keeps it from the ERP. Its name is not in `hosts`, and it is no private address; packing refuses both.
- `chat_site` (`https://name`, one of `sites`) and `call_server` (`100.x.y.z:port`) in `config.json`: both or neither (section 7).
- `too_old_after` (a date) in the signed update list stops an old version: the app shows `too-old`.
- Autostart: `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, `wc.exe --autostart`, which starts minimised.

## 6. Rules for everyone

No administrator rights. No key hook and no Keyboard Lock. No remote debugging in a release build. No secret, host name
or person in a log. One exception, as on the thin client: the support record (who asked, when, the answer) is a separate
file in the Windows user's own folder, `support-record.jsonl`, at most 1000 lines, written by the node. No text on a screen that is not in the agreed table.

## 7. Calls in Chat (P140)

- The node opens a call relay (TURN) on 127.0.0.1, TCP only (the engine binds UDP to the network cards), user and realm `wc`,
  password `call_password`. It relays UDP over the private network to `call_server` only: address **and** port of every packet are
  checked, both ways, everything else is dropped. No TCP relaying, no port of the browser's choice, nothing logged. Its limits
  are fixed in the node (its README), not fields of `config`.
- A call ends with the browser's connection, with the node, and at `signed_out`. Putting the window away ends nothing.
- The app gives it to pages of `chat_site` only, in frames too, by putting `turn:127.0.0.1:<calls>?transport=tcp` first in the
  ICE servers of `RTCPeerConnection` (constructor and `setConfiguration`), before any page script. The page's own servers
  stay; ours offers none (section 13).
- Camera, microphone and screen sharing are allowed for `chat_site` only, without a question of ours; for screen sharing the
  person picks what to share each time. Everything else stays refused. A call goes on while the window is put away; it ends with
  the pages `paused` and `too-old`.
- The browser process gives port and password only to a frame that shows `chat_site` at that moment. When the node starts again,
  new and open connections get the new ones; a call that runs goes on once its page restarts the connection (ICE restart).
- At a sign-out the app closes every window a page opened, without asking, opens none for 5 seconds (longer while it still waits for Chat to go),
  and empties Chat's frame in the Desk from outside its page. If the frame is still there after 2 seconds, the Desk loads again, up to 10
  seconds later when the Desk is just leaving for the server's sign-out. A frame of Chat that had moved itself to `blob:` or
  `about:blank` is found too; then the Desk always loads again.

## 8. Approval that renews by itself

An approval lasts 30 days (a setting of the approval service). While its person signs in there with a passkey the sign-in
service accepts, the ERP renews it: only for a Windows client that is approved now, only for the person that client belongs
to, never one an administrator removed or ended, never longer than one full period. Unused for 30 days: approve again.

- The administrator approves a device, not a person. The first person who signs in with a passkey on it afterwards and passes
  the proof is its person. Another person on the same Windows account gets `other_person` and changes nothing. Remove, Expire
  or a new approval clears it.
- The node's waiting message carries `renew_key` every time: the public half of its signing key, 64 lower-case hex
  digits (Ed25519) or the TPM's form (section 12). A message without it, or with a different one, once: that approval is never renewed.
- The Desk asks `private_network.client_renewal.challenge` (POST): `{ok, challenge}`, 64 hex digits, for this person's this
  sign-in, used once, good for 2 minutes.
- The Desk hands it to the node: `POST /renewal/proof` `{challenge}`: `{machine_key, name, signature}`. Refusals: `bad-request`
  400, `not-ready` 409, `new-key` 409, `no-key` 409 (section 12), `too-many` 429.
- The signed text is five lines joined by a line feed, none at the end: `wc-renew-v1`, the Desk's origin (the node's own setting;
  the ERP's side takes the site's `host_name`), the challenge, the machine key, the name. The signature is 128 hex digits.
- The Desk sends `private_network.client_renewal.renew` (POST `challenge`, `machine_key`, `name`, `signature`). The ERP checks it
  against its own record and asks the approval service: `POST /renew-desktopclient` `{node_id, machine_key, name, renew_key}`:
  `{ok, node_id, name, until}`.
- "With a passkey" is the signed claim `unformat_login: "passkey"` of the sign-in service. Without it nothing is renewed.
- The passkey sign-in itself, by the token's `auth_time`, is at most 30 days old and never older than one period of the approval;
  otherwise `sign_in_too_old`. The person sees nothing; the next real sign-in renews.
- The proof shows this PC and this Windows user, not that the program is unaltered.

# Third build (P198, P394, P398)

Where it differs from the sections above, this part counts. The owner of a part may refine its details here, in its own section.

## 9. Keys, menu and command box

- Keys, the same on the thin client and here: Ctrl + the key above Tab (by its place, not its letter) next app, with Shift the one before; Ctrl+Tab next
  tab of the app in front, with Shift the one before; Alt+Space the command box; Alt+Home the Desk's Home. Nothing at all: Alt+F4, F5, Ctrl+R,
  Ctrl+F5, Ctrl+Shift+R, Ctrl+N, in every frame. Ctrl+PageUp/PageDown and Alt+PageUp/PageDown go to the page untouched.
- The app takes these keys before the engine and gives the Desk the event `key` with one of `app-next`, `app-previous`, `tab-next`, `tab-previous`,
  `commands`, `home`. The Desk handles the same keys itself where no app does, and never twice.
- `desktopClient.can`: a frozen list, here `["lock","keys-1225"]`. `desktopClient.lock()` gives a promise `{ok}`; it locks Windows.
- Thin client: `tc-info.can` `["lock","switch-off","keys-1225"]`, messages `lock` and `switch-off` with `{ok, error}`, `error` one of `busy`,
  `other-desk-signed-in`, `failed`. A menu entry or command is shown only when the host can do it.

## 10. One window, links in the running Desk

- The app opens no second window except the print view and Windows' own sign-in windows. A page's new window with an address of our own: the app sends
  the Desk the event `open-link` `{path}`; the Desk opens it in the right app and tab without a reload. Another website: the PC's own browser.
- `path` is an address of the Desk's own origin without the origin, checked by the app **and** the Desk against the same rule as `#open:`. An address
  of another of our own sites goes as `{site, path}`, `site` one of the Desk's own list of apps.
- Thin client: `{source:"thinclient", type:"open-link", path}` to the Desk's window, answer `{source:"desk", type:"open-link", ok}`. The Desk says
  `{source:"desk", type:"hello", can:["open-link"]}` at load and when it gets `{source:"thinclient", type:"hello"}`. Only messages whose `event.source` is the
  window itself and whose origin is the Desk's count.

## 11. An update is approved on a phone; no key of ours elsewhere

- The update list's first line becomes `wc-update-v2`, then the approval (JSON on one line), then the list's exact bytes. The Ed25519 keys and
  `pack keygen` go. The approval holds what the phone sent: the exact request body, the signed document and its signature.
- What a phone signs today (`custom_hr.presence_rules`): ECDSA P-256 with SHA-256 over `unformat-decision-v1\n` and a JSON document with `user`,
  `method`, `request_id`, `body_sha256`, `signed_at`, `clock_offset_s`. The updater checks the signature, that `method` is the approving call and
  nothing else, that `body_sha256` is the body's, and that the body's value names this list's version **and** its SHA-256.
- The phones that count are a list too (`trusted phones`: public key and key id, a serial). The first list is in `config.json` when the package is
  made; every later one is approved by a phone that counts already, and travels with the update list as a chain the updater checks from the last it knows.
- No list, an old serial, a broken chain or an unknown phone: nothing changes on the PC, with a code of `update/README.md`.
- ERP: `desktop_updates` (new module): a list waits, an administrator starts the approval on the computer (P364's way) and confirms on their key phone; the
  file is published only after it. A trial channel stays apart, with a throw-away key made in the test run.

## 12. The approval's key in the TPM

- The renewal key (section 8) is made in the PC's TPM through Windows' own key store (Platform Crypto Provider), for this Windows user, not
  exportable: ECDSA P-256. `renew_key` then is `p256:` and the 65-byte uncompressed point in lower-case hex (`p256:04` and 128 digits); the
  signature 64 bytes r||s (128 digits), SHA-256 of the same five lines. Without a usable TPM an Ed25519 key kept by Windows (DPAPI) takes its
  place, as in section 8. The approval service and the ERP take both forms and record which.
- An approval with a TPM key renews at each proof and needs no code again. A failed or missing proof: the administrator's code.
- **The key of an approval is never replaced under it.** The node chooses a key only while it waits for an administrator: its TPM key if that
  still works, else a new one in the TPM, else Ed25519. All messages of one wait carry the same.
  - The TPM was cleared, or its key is gone: `POST /renewal/proof` answers `no-key` (409). The approval runs to its end, then one code.
  - A PC approved with an Ed25519 key that has a usable TPM: the node makes the new key at once and answers `new-key` (409) from then
    on. The approval runs to its end (at most its period), then one code, and the TPM key counts.
- `POST /approve-desktopclient` and `POST /renew-desktopclient` take an optional `renew_key`. The service keeps its kind and SHA-256 by node and
  refuses a renewal with another key, or none: `key_changed` (409). The ERP then drops its record: the next approval is the administrator's.
- **A TPM is the client's own word.** The form of a key does not prove a chip: an altered program could send a P-256 key it holds itself. The
  administrator's page shows what the client said. The key proves that it is the same key as at the approval, no more.

## 13. Sign-out, browser block, support, calls

- The end of the person's phone sign-in ends their thin client and Windows client sessions at once (ERP side; the app sees its usual ended session).
- The browser block is a setting that is off, and a list of persons. The app proves itself at the sign-in the way the ERP part defines here; its User-Agent
  is no proof.
- **Who may ask to view a screen** is a person on the ERP's list. The node asks the ERP itself, over the private network, not the approval
  service: that one holds the control server's key, hears the ERP only, and a Windows client has no way to it.
  - `POST /api/method/erpnext_drive_integrations.private_network.support_viewers.may_view` `{machine_key, name, viewer, signature}`, without a
    cookie. `viewer` is the sign-in name the control server gives for the viewer's device, unchanged. `signature` is the renewal key's (either
    form) over five lines joined by a line feed, none at the end: `wc-support-v1`, the Desk's origin, `machine_key`, `name`, `viewer`. So only
    an approved PC can ask, and only yes or no for one person. No time in the text: a repeated question gets today's answer.
  - In `message`: `{ok: true, allowed: true|false}`, or `{ok: false, code}`: `bad_request`, `not_known`, `bad_proof`, `too_many`, `not_available`.
  - Only `allowed: true` lets the question reach the person; anything else is refused and recorded, and the person sees nothing. A device
    with any tag, `tag:admin` too, names no person and is refused.
  - Asked again after Allow and every 20 seconds of a view. `allowed: false` or `not_known` ends it at once; without a usable answer it ends 50
    seconds after the last yes was asked for.
  - The list narrows, it does not open: the control server's policy lets only `group:admins` and `tag:admin` reach the viewing port.
- Calls run over the private network only. The call server offers no public relay, so `chat_site` pages get only the node's relay as ICE server.
- `paused` text and the question before it have the time and the app's name (`unsaved`: `until`, `items`).
