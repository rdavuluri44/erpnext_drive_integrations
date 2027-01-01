# Windows client: how its parts talk to each other (P198, step 1)

One page, so the parts can be built side by side. A change here comes first, then the code on both sides.
The agreed behaviour is in `docs/guides/desktop-client.md`. AI-assisted by Claude Code.

## Parts

| Part | Folder | What it is |
|:--|:--|:--|
| App | `app/` | Electron (section 21; before 26 December 2026 C++ on CEF). Window, tray, keys, own-sites rule, downloads, printing, notifications. Replaces the step 0 trial in `shell/` |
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
  (defaults 30 s and 60 min, ranges 10-120 s and 5-60 min). `call_server` (`100.x.y.z:port`, the call server's address on
  the private network, from 100.64.0.0/10) and `call_password` (new at each start, 32 characters or more) come together or not
  at all, else `bad_config`; without them the node opens no call relay (section 7). The app makes the password (64 hex digits)
  and sends both only when `chat_site` is set too.
- `{"t":"window","hwnd":"<decimal>","visible":true|false}` when the window is made, put away or shown.
- `{"t":"support_answer","id","allow":true|false}`, `{"t":"support_end","id"}`
- `{"t":"support_bar","id","shown":true|false}` says whether the person sees the bar with End now: after `support_started`,
  once the bar's page has said hello and its window is on the screen, and at each change. The node sends the viewer no byte
  before `true`. Without it within 5 seconds of `support_started`, or of a `window` with `visible` true, or with `false`
  while the window is shown, the view ends. `window` with `visible` false makes the picture blank and takes `true` back: the
  view goes on, and the app says it again once the window is there. Before `support_started` and while the window is put
  away the message does nothing.
- `{"t":"signed_out","call_password"}` ends support viewing, forgets the LocalSend person and their statement (section 2), and ends
  the calls. `call_password` is new each time (32 characters or more; only when `config` had one): from then on the call relay takes this one
  and never the old one again (section 7). When it is missing or too short, the relay takes nobody until the node starts again. The Desk's
  `POST /session/end` alone ends LocalSend only.
- Signing in with two characters from the phone (P422): `{"t":"phone","at":""|"page"|"held"}` says where the person is: `page` at the sign-in page, `held` with our part in front.
  The node listens and signs only at `held`, and never while somebody is signed in by its own knowledge (`node/README.md`). `{"t":"phone_press"}`: a press on the line, which is a button only while `phone_quiet` is on; it ends that.
  `{"t":"phone_typing","id"}`: both characters stand there, so this start does not count as unused; then
  `{"t":"phone_typed","id","characters","browser"}`: `browser` is the 32 hex digits of this browser's flow, empty when the app could not get them (the start ends).
  `{"t":"phone_end","id","end":"signed_in"|"other_way"|"failed"}`.
- `{"t":"fault_sign","seq":N,"sha256"}` asks for the signature of a fault report (section 23): 64 lower-case hex digits, six a minute at most.

Node to app:
- `{"t":"state","state":"starting"|"needs_approval"|"connected"|"lost"|"failed","code":"<approval code or error code>"}`
- `{"t":"ports","proxy":N,"helper":N,"calls":N}` (`calls` only with a `call_server`) once all listen (127.0.0.1 only). When the node ends, the app stops using both.
- `{"t":"support_ask","id","name"}`, `{"t":"support_started","id","name"}`, `{"t":"support_ended","id"}`. Every ask gets
  exactly one `support_ended`, also after Decline or no answer; the app then closes the question or the bar. An ask while
  the window is put away brings the window to the front first, as on the thin client.
- For P422: `{"t":"phone_way","on","known"}` whether the business system offers it; `{"t":"phone_hears"}`, `{"t":"phone_deaf","why"}` whether this PC listens;
  `{"t":"phone_quiet","on"}`: after 3 unused starts within 5 minutes this PC opens no field by itself for 5 minutes;
  `{"t":"phone_window","id","seconds"}` shows the field, again with another time when a second phone starts; then `{"t":"phone_closed","id"}`, `{"t":"phone_refused","id","why":"wrong_code"|"failed"}`
  or `{"t":"phone_note","id","note","number"}`. The note and the number (16 hex digits) go into the body of the app's own request to the sign-in service only. No script
  of any page gets them, nor the characters or `browser`; no log has the values of these lines.
- `{"t":"fault_signed","seq":N,"machine_key","name","signature"}` answers each `fault_sign`. Without a signature `signature` is `""` and the other two are missing:
  the app keeps the report and asks again later.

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
- `call({name, room, left} | null)`: a call in Chat waits for this person's answer; `null`: none waits any more.
  `name`: the name of the person who calls, or of the room, one line of plain text, at most 80 characters; the Desk cuts a longer one before it calls. `room`: true for a call in a room.
  `left`: whole milliseconds until its ringing ends, 1 to 600000. Anything else is refused.
  The Desk calls it when the call that comes first changes, also while Chat is in front. A new call replaces the one before.
  The app owns the two texts: "<name> is calling." and "Call started in <name>."
  The app shows the notice only while the window is put away and the PC is not locked. A lock state that can't be read counts as locked.
  If the PC is unlocked while the call still rings, the notice comes then. It is taken away when the PC is locked, at `null`, when `left` is over, at sign-out, and when the window comes back.
  A click brings the window back and sends the Desk `open` with the kind `call`.
  The name goes into no log, no fault report and not into `notify`; `notify('call')` is refused.
  An app without `call` breaks nothing in the Desk, and a Desk that never calls it breaks nothing in the app
- `unsaved(names)`: the apps with unsaved work (`[]` when none), for the question on Quit
- `keepOffline(inbox, tasks)`: the last-read lists, already without pay and amounts, kept in the app's memory only; each
  is at most 50 of `{title, detail}`, strings of up to 200 characters; two empty lists clear the copy
  A thin client that names `offline-1229` in `tc-info.can` gets the same lists as `{source:"desk", type:"keep-offline", inbox, tasks}` in the Desk's own window.
  It clears its copy itself when a Work session ends in any way, since a session that ends without the Desk's sign-out sends nothing any more
- `signedOut()`: the person signed out; the app clears the offline copy and the notification counts, tells the node, stops
  running downloads and deletes their unfinished part, takes the strip about the last one away (finished files stay), and ends
  Chat (section 7). Until the next page loads no download begins. The same happens when the window leaves the Desk's address or goes to its `/login`. It may be called more than once
- `on(event, fn)`: `helper` (the helper came or went), `open` (`kind`: a notification was clicked), `visible` (`true` or
  `false`), `update` (`{version}`: an update is ready; sent again after each load of the Desk while one waits)
- `restartForUpdate()`
- `can` has `full-rights` when the settings have a `sign_in_site`; only then `rights` is there (section 22)
- `can` has `report` when the app can take "Report error" (section 24)

A missing function never breaks the Desk: it checks before each call. The app checks every value it is given
(type, length, range) and accepts calls only from that origin's top frame. The Desk is recognised by this object alone:
the app puts no mark in its User-Agent.

## 4. App and local pages: `window.wcPage`

`wcPage.state()` gives `{page, code, app, items, ...}`; `wcPage.on("state", fn)`; `wcPage.act(name)` with `name` one of
`sign_in`, `bluetooth_settings`, `update_now`, `retry`, `close`, `allow`, `decline`, `end_support`, `keep_working`,
`close_anyway`. Pages: `start`, `approval`, `signin-failed`, `no-bluetooth`, `offline`, `too-old`, `not-set-up`,
`support-ask`, `support-bar`, `unsaved`, `paused`. `support-ask` and
`support-bar` read `name` (the question also has an `id`, which the bridge adds to the answer by itself); `no-bluetooth` reads the codes `off` and `none`; `too-old` reads `working`, `failed`, and the causes `disk`, `network`, `damaged`, `open` and `busy`. The page
`download` (the strip at the bottom) reads `saved`, `failed` and `blocked` and has the actions `open_file` and `show_file`
(`blocked` has no button). `paused` reads `product`, the shown name (`name` in `config.json`), and has only `close`, which
puts the window away. `rights` (the bar above the full rights, section 22) reads `code` and `left`, and says `end_rights`. `paused` comes before `too-old` when both hold. When either comes up, the Desk behind it is emptied and the windows it opened are closed. If the engine itself cannot start, the app shows Windows' own message box.

## 5. App and updater

- Settings: `config.json` beside the program, written when the package is built for a deployment: server address, own
  sites, control server, product name, `publisher`, `update_url`, `trusted_phones` (section 11), optional `update_channel`. `sign_in_site` (`https://name`, one of `hosts`): only over it do the no-Bluetooth and
  sign-in-failed pages appear. The repository holds only `config.example.json`.
- At every start the app's log says `this system: <version>, settings <sha256>`: the folder's version and the SHA-256 (64 hex digits) of
  `config.json`'s bytes beside the program; `missing` without a file, `unreadable` when Windows does not give it. Nothing else is in that line.
- The updater writes `update-ready.json` (`{"version"}`) when a checked update is ready; the app reads it at start and
  every 15 minutes. `update.exe apply` ends the app, switches and starts it again. `update.exe check` looks for one.
- `update.exe` ends with 0, or for a failure with its cause: 10 disk full, 11 no connection, 12 damaged, 13 still open, 14 another one runs; 1 and every other number: not known. **`apply`
  answers before the app ends:** the app sets `WC_UPDATE_ANSWER=1` for it; the line `{"result":"yes"}` on its output means that it switches now, and only then
  the app ends itself. With a failure, or no answer within 60 seconds (the app then ends the updater, which has changed nothing yet), the app stays open and shows the cause. With new unsaved work at the yes the app ends the updater, which
  changes nothing for 10 seconds after its yes, and asks its question again. A yes that nobody reads changes nothing. App and updater always come from the same version's folder. Every case is in a table in `update/README.md`. `update.exe apply --quiet`: an update that the app installs by itself while paused; no box says that it did not come.
- New log codes, also in `update-status.json`: `file_in_use`, `server_wrong`, `app_gone`.
- Installed in `%LOCALAPPDATA%\Programs\<product>\`: versions in `versions\<version>\`, app and node data in `data\`,
  a small starter `wc.exe` (the one autostart and the Start menu use), `update-ready.json` and `too-old.json`
  (`{"version","after"}`) at the top. A waiting update is also finished at the next start.
- The app runs `update.exe check` every 4 hours, outside any job object that ends with the app.
- `update-status.json` at the top: `{"version","channel","paused","offered","list_issued","last_good","last_try","reason"}`, the
  PC's clock in UTC. `paused`: whether the program that was started last is paused. `reason`: `ok`, `version_failed` (the offered
  version did not come up here), `not_checked`, or a code of `update/README.md`.
- `chromium_min` in `app/electron.lock.json`: a release with an older engine is refused. A trial build (`-Trial`) has its own
  channel `trial` and file names, and never mixes with the release.
- A pause comes from the approved update list: `paused` (`true`) pauses every version, `paused_below` (a version) every version older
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
- **After a sign-out the person's call cannot come back.** `signed_out` closes every connection to the relay and replaces the
  password. The app gives the new one to no page until Chat's old page is gone (its frame is empty, or another page took the
  Desk's place), and then only to a page of `chat_site` made since. So nothing depends on how fast the old page goes.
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
  tab of the app in front, with Shift the one before; Alt+Space the command box; Alt and the key above Tab (by its place) the Desk's Home, Alt+Home too (owner, 28 December 2026). Nothing at all: Alt+F4, F5, Ctrl+R,
  Ctrl+F5, Ctrl+Shift+R, Ctrl+N, in every frame. Ctrl+PageUp/PageDown and Alt+PageUp/PageDown go to the page untouched.
- The app takes these keys before the engine and gives the Desk the event `key` with one of `app-next`, `app-previous`, `tab-next`, `tab-previous`,
  `commands`, `home`. The Desk handles the same keys itself where no app does, and never twice.
- **Between the key and the box.** After `commands` no page of a frame, nor the Desk's own page, hears a key until the command box has the keyboard, 1.5 seconds at
  most: the app keeps the letters and puts them into the box in order; Enter, Tab, Escape and all others do nothing. After `app-next` and
  `app-previous` it is the same without a box: letters are dropped. The app sees the box by itself: an `<input>` with the focus in an open modal
  `<dialog>` of the Desk's page. A box of another make would get no letters, and the page behind its keys back after 1.5 seconds. In a page of a frame that
  sees Alt+Space itself (thin client, browser) the Desk's own rule `type:` does the same.
- **Letting go of Ctrl** (owner, 28 December 2026). A quick press and release swaps the last two apps, or tabs, without a popup; a longer hold opens the popup, and letting go opens the marked one.
  After an `app-*` or `tab-*` word the Desk gets `key` `ctrl-up` once, when Ctrl is let go, whatever page had the keyboard, always after its press. From that press until `ctrl-up` the app takes the arrow keys and Enter itself and
  gives the Desk `left`, `right`, `up`, `down`, `enter`; no page sees these keys. `cancel`: the window lost the keyboard while Ctrl was held, also by Ctrl+Esc, which opens Windows' Start menu; no `ctrl-up` follows.
- **Esc twice** within 2 seconds puts the window away on the Windows client, never on the thin client: both presses not held down and used by nothing (a popup, dialog, menu, find bar, full screen, support view, question, or a page that called
  `preventDefault`). The Desk tells its own with `desktopClient.escaped(used)`; not known counts as used. Never while a call, a support view or a question about unsaved work shows.
- **Thin client, the same words:** `{source:"thinclient", type:"key", key}` to the Desk's own window, `key` one of `ctrl-up`, `app-next`, `left`, `right`, `up`, `down`, `enter`, `cancel`, `commands`, `home`. The thin client names `keys-1228` in
  `tc-info.can`, the Desk in its `hello`; without the Desk's word it does as before, so the Desk's page goes out first. `tab-next` and `tab-previous` (Ctrl+Tab, with Shift) come only when the Desk's `hello` names `tab-keys-1228`; the thin client then takes the key before
  the page, which without the word handles it itself. Not from its Browser or Guest: there the key belongs to their own tabs. `switched` in `/web/status` rises only at `app-next` without `over-1228`, never for `commands` or `home`.
- **A Desk that does not answer** (owner, 1 January 2027; replaces, for this case only, "Ctrl + the key above Tab is only the Desk's" of 25 December 2026). The client takes Ctrl + the key above Tab, with and without Shift, in every frame and before the page, and hands it to the Desk as `app-next` / `app-previous` with an `id`: text, 1 to 64 letters, digits, `-`, a new one for each press and each repeat of a held key. The words keep the order of the keys; `ctrl-up` follows once when Ctrl is let go, always after its press, as above.
  - **Thin client:** `{source:"thinclient", type:"key", key, id, front}` to the Desk's own window; `front` is `"desk"` (pressed in the Desk's window, in any of its frames) or `"browser"` (pressed in the thin client's Browser; also what a word without `front` means).
  - **Windows client:** the event `key` with `{key, id}` in place of the word alone.
  - **The Desk's answer, one for both:** `window.postMessage({source:"desk", type:"key-taken", id}, location.origin)`, once for every `id`, after it has handled the key, also when the key did nothing (a question is open) or failed. Only the Desk's own page answers, never a frame. The client takes it only when `event.source` is that same window, it is the top frame, the origin is the Desk's, and the `id` is one it waits for.
  - **Who knows it:** the Desk names `key-taken` in `can` of its `hello` (`{source:"desk", type:"hello", can}`), now on the Windows client too. The client forgets it at each new document. Without the word the client does as before: the thin client leaves the key in the Desk's window to the page, no `id` is sent and no box ever comes. So the Desk's page goes out first.
  - **The box:** 6 seconds after the first `app-next` that has no answer, also when it was pressed only once: "The Desk isn't answering.", under it "What isn't saved will be lost.", buttons "Wait" (has the keyboard; Esc is the same) and "Load again". More presses in that time neither start it anew nor bring a second box. An answer to that press, or to any press or repeat after it, ends the wait, or takes the box away. For its first second the box takes no key, Esc too, and "Load again" takes no click either, also not one whose button went down before, because the box can come up while the person types or clicks; "Wait" takes the mouse at once. On the thin client the Browser, when it is open, comes forward with the box on top; after "Wait" the person goes on in the Browser. After "Wait" it comes again only after another press and 6 seconds.
  - **No box** at the sign-in, while the screen is locked, over another box or question of the client's, when the client's window is not in front, or after the page has gone. Time in which the PC slept or another box held the page does not count.
  - **"Load again"** ends the Desk's page process, asks the page nothing, and loads the Desk. The program, the Browser and the outside websites stay open. Nothing loads again by itself. A page that crashes is handled as before.
- **Thin client, the letters before the box:** after `commands` it sends `{source:"thinclient", type:"typed", text}` to the Desk's own window, exactly once and first thing when the page loses the keyboard within 4 seconds, also with an empty text:
  single characters only, at most 100; Enter, Tab and Escape dropped. None comes when the page keeps the keyboard, or when `home` or an `app-*` word follows first. Never carried across a sign-out, never logged. The Desk puts the text before what the
  box holds, as plain text; it starts nothing by itself. An Enter pressed before the text is there waits, 500 ms at most, then it is dropped and the next one counts; after a text that moved the person's choice Enter does nothing for 500 ms.
- `desktopClient.can`: a frozen list, here with `lock`, `keys-1225`, `put-away` (`desktopClient.putAway()`, the menu's "Minimise") and `over-web` (section 16). `desktopClient.lock()` gives a promise `{ok}`; it locks Windows.
- **`keys-1229`** in a thin client's `tc-info.can`: it does Find, Print, larger, smaller and usual size itself. The Desk's shortcut list shows these lines on a thin client
  only with this word (`needs` in `shortcuts.json`), on the Windows client always.
- Thin client: `tc-info.can` `["lock","switch-off","keys-1225"]`, messages `lock` and `switch-off` with `{ok, error}`, `error` one of `busy`,
  `other-desk-signed-in`, `failed`. A menu entry or command is shown only when the host can do it.

## 10. One window, links in the running Desk

- The app opens no second window except the print view and Windows' own sign-in windows. A page's new window with an address of our own: the app sends
  the Desk the event `open-link` `{path}`; the Desk opens it in the right app and tab without a reload. Another website: section 16, never the PC's own browser.
- `path` is an address of the Desk's own origin without the origin, checked by the app **and** the Desk against the same rule as `#open:`. An address
  of another of our own sites goes as `{site, path}`, `site` the site's origin from the Windows app (`https://files.example.com`: it knows no app
  names) or an app's id; the Desk takes only the origin or id of an app this person has.
- Thin client: `{source:"thinclient", type:"open-link", path}` to the Desk's window, answer `{source:"desk", type:"open-link", ok}`. The Desk says
  `{source:"desk", type:"hello", can:["open-link"]}` at load and when it gets `{source:"thinclient", type:"hello"}`. Only messages whose `event.source` is the
  window itself and whose origin is the Desk's count.

## 11. An update is approved on a phone; no key of ours elsewhere

**Update list v2, list of phones v2.** Two readers: the Windows client's updater (`update/internal/wcu`) and the thin client. Fixed on 25 December 2026; the list of phones, the owner's lost phone and
the channel `test` changed on 27 December 2026, before any release, so the first line stays. Another form after a release gets another first line. Examples, good and one or more for every refusal:
`update/internal/wcu/testdata/list-roles.json` (133 cases, made by `tests/desktop_update_vectors.py`). `list-v2.json` is the frozen older form, only for the thin client's reader until that reads this one.

**The file:** at most 2,097,152 bytes, three parts joined by one LF each, nothing before, between or after them:

1. `wc-update-v2`
2. the envelope: `{"chain":[LINK,...],"approval":A}`, with `A` = `{"body":...,"signed":...,"signature":...}` and `LINK` = `{"list":L,"approval":A,"second"?:A,"stop"?:A}`. `chain` is `[]` when empty, at most 500 links
3. the update list

**One spelling.** The envelope, the update list and each list of phones are JSON without spaces, with the fields in the order shown here and no others. An
optional field (`?`) is there only when it says something (never `false`, `""` or `null`). A reader writes what it read again and refuses it when a byte differs; so
names twice, other escapes and bytes behind the end are out. `L`, `body` and the phones' keys are base64 with `=`; `signed` and `signature` are base64url
without `=`. No line breaks in them. Times are UTC in whole seconds, `2027-01-10T12:00:00Z`; days are `2027-01-31`.

**The update list:** `{"v":2,"product","channel","serial","version","issued","expires","too_old_after"?,"paused"?,"paused_below"?,"package":{"name","size","sha256"}}`

| Field | Rule |
|:--|:--|
| `product` | equal to the reader's own, letter for letter. **The thin client's is always `thinclient`**; a Windows client's comes from `config.json` and may not be that, in any spelling |
| `channel` | equal to the reader's own: `stable` on the real site, `test` on a test site, `trial...` for trial builds |
| `serial` | whole number above 0, the clock's seconds (Unix time). Never below the highest this reader has taken; the same one again is fine. At most 86,400 above the time of the approval |
| `version`, `paused_below` | 2 to 4 numbers of up to 5 digits with dots, no zero in front (`1.2.3`); compared by number, missing ones are 0 |
| `issued`, `expires` | `expires` after `issued` |
| `too_old_after` | a day; after it versions older than `version` stop |
| `paused` | `true`: every version is paused |
| `package` | `name`: `[a-z0-9][a-z0-9._-]{0,80}` and the product's own ending (Windows: `.zip`); `size` above 0 and at most the product's own limit (Windows: 1 GiB); `sha256`: 64 small hex digits |

A reader that cannot carry out `too_old_after`, `paused` or `paused_below` refuses a list that has it (`list_invalid`): the administrator approved it.

**A list of phones:** `{"v":2,"product","channel","serial","prev"?,"owner","admin"?,"helper"?}`. The last three are P-256 public keys (SubjectPublicKeyInfo, DER, uncompressed point), none in two places.
`prev`: the SHA-256 (hex) of the exact bytes of the list before it; only the first list has none, and that one is in the reader's own settings (`trusted_phones`), never in `chain`.
**Each product and channel has its own lists of phones,** so a phone counts for the thin client only after an approval of its own.

| Phone | Approves updates | Changes the list | The owner's phone is lost |
|:--|:--|:--|:--|
| `owner` | yes, alone | yes, alone; nobody else can | can stop the new one, alone |
| `admin` | yes, alone | no | puts in the new one together with `helper`; can stop it alone |
| `helper` | **no** (`approval_unknown`) | no | puts in the new one together with `admin`; can stop it alone |

**Two people on a real site.** A first list without `admin` is good only for the channel `test` and for channels that begin with `trial`; else the reader refuses its own settings (`config_phones`). Once a list has
`admin`, a later one without is `chain_broken`: another administrator is put in the place in one step.

**The chain.** The reader starts from the newest list of phones it knows. For each link in order: `serial` not above the known one's: skip it. Otherwise `prev` must
be the known list's SHA-256, product and channel the reader's own, and **the known list's `owner`** must have approved it (`approval`, key `phones`); then it is the known one. The
reader keeps the newest for good, also when the update list after it is refused, and never goes back.

**The owner's lost phone.** A link with `second` is the one exception. All of this must hold, else `chain_broken` (a wrong signer: `approval_unknown`):

- the known list has `admin` and `helper`; the new one has the same two, another `owner`, and `prev` = the known list's SHA-256;
- `approval` is by the known list's `admin`, `second` by its `helper`, both with the key `recovery` over the same text;
- `stop`, when there is one, is by any **one** of `owner`, `admin`, `helper` of the known list, never by the new phone, with the key `recovery_stop`. A `stop` in a link without `second` is `chain_broken`.

**When the new phone counts: two waits, both must be over.**

1. 24 hours after the later of the two approvals. For each, the later of the phone's own clock and its corrected clock counts.
2. 24 hours after **this reader** first read the step. It keeps in its own store the step, when it read it, how long ago that provably is, the latest time its clock has shown, and the time since the system's start at the
   last check. The time since the start (sleep counted) decides, so a clock set forward shortens nothing. Over a restart the wall clock decides, from the latest time it has shown, and never less than the time since the start.
   What cannot be kept has not been waited.

| Until both are over | After |
|:--|:--|
| the list before it holds; `admin` goes on approving updates, and so does the lost phone | the new `owner` counts, the lost phone no longer |
| what the new phone signs is not taken yet (`list_not_yet`); a list of phones it signed for a time before wait 1 is over is `chain_broken` | the new phone approves updates and changes the list |
| no other change of the list follows the old one | a second replacement may follow this one, with its own 24 hours; signed (the later of the two) before this one counted by wait 1, it is `chain_broken`. A PC where the first one still waits answers as before until then |

**A stop, and when it is too late.**

- A stop counts when its own time (the earlier of that phone's two clocks) is before the later end of the two waits. A later one is `chain_broken`.
- A known stop stays, also when a later file leaves it out.
- **Final:** when both waits are over and the file the reader reads **then** has the step without a stop, the new list becomes the known list. From then on no stop counts, whatever time it names, also after a restart, a changed clock or an
  update of the reader. The time in a stop is its signer's own word, so later nothing could tell a new one from an old one.
- The reader keeps, beside the known list, from when its `owner` counts (the end of wait 1), in UTC, as long as that phone is the owner; so a list of phones signed before that is `chain_broken` however late it is read.
  A reader that lacks this time (its phones came with a setup file) learns it before it follows the chain: from the known list it goes back by `prev`, over the lists of the same `owner`, to the step with `second` that brought this
  `owner`. Of two links with the same list the first counts. Once it is known:
  - a replacement that the reader holds and that was signed before that time (the later of its two signatures counts) is dropped, with its waits and its stop; a file that brings it again is `chain_broken`;
  - a step teaches nothing while one of its two times is more than 24 hours ahead of now, or its serial more than 24 hours after one of them;
  - a step teaches nothing when it changes no phones: when the list before it is in the file and has the same `owner`, or another `admin` or `helper`. The reader then goes on back.
- **Known limits of learning it,** all only for a reader that lacks the time:
  - the file leaves the step out: the reader still takes a list signed too early;
  - the administrator and the second one sign a `recovery` over a list that the owner's phone had brought, and the file has that step before the owner's own link, or without it: the reader learns a time that is too late, and an
    honest list signed before it is `chain_broken` there. The same when the two sign the genuine step
    again with a later date and the file carries that one. A file alone cannot settle it. It needs both phones' signatures and the server that writes the file, and only a newer setup file helps that reader.
- **The server** refuses such a signature (`signature_expired`) and never publishes such a chain; the file before it stays, and the administrators get an alert. When it takes a signature in, a step before it that is dated ahead counts
  already, whatever today's clock says; only the look before publishing judges it by now, as the readers do.
- A reader that was off when its hours ended still takes a stop from the first file it reads afterwards, if that stop's time is early enough.
- After a stop the owner's old phone, or a new replacement with a higher serial, goes on from the list before.
- **Known limit, accepted by the owner on 27 December 2026:** a server in wrong hands can hold a stop back from the PCs. It cannot make one up, and it cannot shorten a wait.

**The approval.** What the phone app sends for a settings change (`custom_hr.presence_rules`):

- `signature`: ECDSA P-256 with SHA-256 over the 21 bytes `unformat-decision-v1` + LF, then the decoded `signed`. DER, or r and s side by side in 64 bytes.
  The key is the one of the phone that may sign this (above). Checked first; nothing else is read before it holds.
- `signed`, at most 8,192 bytes decoded: a JSON object with `user` (not empty), `method` = `erpnext_drive_integrations.custom_hr.api.admin_setting_set`, `request_id`,
  `body_sha256` (hex, of the decoded `body`), `signed_at` (ISO 8601 with a zone), and perhaps `clock_offset_s` (a number of seconds, at most 86,400 either way; missing or `null` is 0).
  The time of the approval is `signed_at` + `clock_offset_s`. `user` is the sign-in name, or the mark of the key (SHA-256 of its DER, 64 small hex digits), so that the public file names nobody; a mark must be the one of the key that signed (`approval_other`).
- `body`, at most 32,768 bytes decoded: a JSON object with `page` = `desktop_updates`, `key` = `release`, `phones`, `recovery` or `recovery_stop`, `computer_request` (not
  empty), `request_id` (not empty, the same as in `signed`) and `value`.
- Both objects are written by the phone app, so spaces and the order are free; but valid UTF-8, no name twice, no object or array inside, nothing
  behind the end. Unknown names are allowed.
- **`value` is the text the phone showed, and equals the text the reader makes itself,** byte for byte, lines joined by LF:

| `release` | `phones`, `recovery`, `recovery_stop` |
|:--|:--|
| `<product> <version>` | `phones`: `Phones that approve updates of <product>`; `recovery`: `New phone of the owner, counts after 24 hours`; `recovery_stop`: `Stop the owner's new phone` |
| `Code <code of package.sha256>` | `Channel <channel>` |
| `Channel <channel>` | `Owner <code>` |
| `Pause: none`, or `every version`, or `every version older than <paused_below>`, or `every version, and later still every version older than <paused_below>` | `Administrator <code>`, only when there is one |
| `Older versions stop after <too_old_after>`, only when there is one | `Second administrator, signs no updates <code>`, only when there is one |
| `List <SHA-256 of the list's bytes, hex>` | `List <SHA-256 of the list's bytes, hex>`; for a stop too it is the new list, the one that is stopped |

  A code is the first 80 bits of a SHA-256 in Crockford's base32 (`0123456789ABCDEFGHJKMNPQRSTVWXYZ`), four groups of four with `-`; a phone's is of its key's DER.
  **One approval never covers both products:** the product is in the bytes that the last line's hash covers.

**Dates.** `now` is the reader's clock. Refused: an approval or `issued` more than 24 hours ahead; `now` after `expires`; `now` more than 60 days (5,184,000 seconds) after the approval. For a
link of the chain only the first counts, and its serial's limit: a list of phones does not run out.

**Refusals.** The reader changes nothing (but keeps the newer phones) and writes a code to its log, never to a person:

| Code | When |
|:--|:--|
| `list_too_large`, `list_damaged` | the size; the first line, the envelope's or the list's spelling, another `v` |
| `chain_broken` | a list of phones: its spelling, `v`, `prev`, product, channel, keys, a phone twice, `admin` left out, over 500 links; the owner's new phone: any rule above, a stop that is too late |
| `list_product`, `list_channel`, `list_invalid` | for another product, another channel; any other rule of a field, a serial too far ahead of the approval |
| `approval_unknown` | not signed by a phone that may sign this |
| `approval_other` | signed for something else: `method`, `user`, `body_sha256`, `page`, `key`, `computer_request`, `request_id`, `value` |
| `approval_damaged`, `approval_clock` | base64, sizes, JSON, `signed_at`; `clock_offset_s` |
| `list_not_yet`, `list_expired`, `list_serial` | the dates, or the owner's new phone does not count here yet; a serial below the highest taken |
| `config_phones` | the first list in the reader's own settings: not valid, or without `admin` where it needs one |
| `package_phones` | the update's own `trusted_phones` are neither the list that counts, nor the known one, nor one that it comes from |

**A new beginning.** When the owner's phone is lost and the other two cannot help, the ERP makes a list without `prev`, with a higher serial (`desktop_updates.api.restart_phones`). It is never in `chain`, and a
reader takes it from its own settings only. A reader compares the serial of the list in its settings with the one it has kept, and the higher one counts. **Only a setup file brings one:** an update that carries other phones
is refused (`package_phones`), whoever approved it. So on a Windows PC the new setup file, started over the old version, is the visit; before it, the PC refuses every later update list
(`approval_unknown`, `chain_broken`) and changes nothing.

**Not on a thin client.** Once a thin client has its first list (signed setting `update.phone_approval`, mode `key-and-phone`), it keeps that on the PC, and no settings file switches it off or
replaces the first list, also not one with a higher serial: else whoever holds the settings key could swap the phones. After a new beginning each thin client needs a visit with a fresh stick.

**What the thin client's reader must do with a list of phones v2.** It is switched off and knows only `{"v":1,...,"phones":[...]}`; that form is gone. Before `thinclient` is switched on in `desktop_updates/products.py` it

- reads `owner`, `admin`, `helper` as above, and refuses `v` 1 (`chain_broken` in the chain, `config_phones` in its settings);
- takes updates from `owner` and `admin` only, changes of the list from `owner` only, and never a list that leaves `admin` out;
- reads `second` and `stop`, keeps its own 24 hours beside the kept links on `TC_DATA`, and makes the change final as above. Without a store it can write, the hours never end and the list before holds;
- takes the channel `test`, and a first list without `admin` only there and for `trial...`;
- passes all 133 cases of `list-roles.json`. Given to the reader: `known_phones`, `known_recovery`, `known_waited_s`, `last_serial`. Expected: the code, `phones_after`, `counts_after`.

**The rest, for the Windows client**

- There is no Ed25519 key and no `pack keygen`. The build prints the package's code; the person compares it with the phone.
- ERP: `desktop_updates`: a build's `release-<version>.json` is added, an administrator whose phone counts starts the approval on the computer (P364's way)
  and confirms on their key phone; only then the server writes the file for the update server
  (`desktop_updates.service.write_published`, off without `desktop_updates_folder`); there is no guest call. The signed reason is always `Approval of updates`. Each product has its own builds, phones and list there (`desktop_updates/products.py`);
  the thin client's package is `latest.json`, at most 65,536 bytes, its list `latest.list` beside it, never with
  `too_old_after`, `paused` or `paused_below`; it is off until the owner decides that its image checks the approval. Trial builds have a
  throw-away test phone (`update/cmd/testphone`).
- **Each site sees its own channel only.** A test site's is `test`, every other site's `stable`; the server decides, not a person. Another channel's build is refused (`release_channel`). The page gives the file for
  the setup file on a real site only after the administrator was added (`admin_needed`).
- **Three people.** Whenever somebody is put on the list, or two put in the owner's new phone, everybody on it needs an active employee record (`person_unknown`), and no two the same one (`person_same`). Taking the second administrator
  off is never blocked. Only the server can check this: a PC sees phones, not people.
- The node's `GET /updates/status` answers `{"machine_key","version","last_good","reason"}`; the Desk gives it to `desktop_updates.api.pc_told` once an hour.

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
- **Replaced on 26 December 2026 by section 17:** who may ask to view a screen is a person on the ERP's list. The node asks the ERP itself, over the private network, not the approval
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

## 14. A thin client proves itself for a session's ticket (P394)

**Who asks whom.** The ERP never calls the thin client. The Desk page in the thin client's browser carries it:
Desk -> ERP `ticket_proof.challenge` -> Desk -> the thin client's helper `POST /session/proof` -> Desk -> ERP `api.ticket` with the proof ->
helper `/session/begin` as today. (Both ERP calls: `erpnext_drive_integrations.thinclient_sessions.`, POST, signed in, CSRF token.)

**Two keys, two steps.** The TPM signs once per start; a session key it vouched for signs each session, so a sign-in does not wait for the TPM.

*Step 1, the session key.* At each start the thin client makes an Ed25519 key pair (private half: memory, root only). Public half: 64 lower-case hex.
- **With a TPM 2.0:** `private_network.tpm.challenge` gets one more field, `session_key`. When the answer has `"session_key": true`, the quote's
  qualifying data (what the TPM's AK signs over, RSASSA with SHA-256, PCRs as today) becomes
  `SHA-256("thinclient-tpm-proof-v1" 00 secret 00 code 00 machine_key 00 name 00 session_key)`: today's bytes, then `00` and the 64 hex characters in ASCII.
  Without `"session_key": true` (an older ERP): today's bytes. `tpm.prove` takes one more field, `key_signature` (below). The ERP keeps the key only when the TPM is Approved, the
  start is a released one and the name is the TPM's: results `approved` and `renewed`, not a first `recorded`. The key then counts
  `thinclient_key_days` (7; 1 to 30) as `TPM`; a start that proved itself proves again (`code` empty, same key) at least daily while running. A newer key
  replaces the older one of the same machine key.
- **The administrator's code**, for a PC without a TPM, a desk `-d<N>`, a TPM not approved yet, or a proof that failed (also a start that is not a released one):
  `private_network.waiting.announce` gets `renew_key` = the public half, the same in **every** message of that code, with or without `tpm`; a message without
  it, or with another, and none is kept. It counts only from the administrator's approval of that waiting entry, as `Approval`, until that
  approval's last day. One approved before this image has no key and needs one new approval.
  - Without a TPM the private half is kept beside the node's saved state, root only, so the approval covers later starts.
  - With a TPM it stays in memory: the next start has a new key and must prove itself or be approved anew. So a joined PC whose proof fails while the switch is on
    must ask for a new code (once per start). A good proof replaces the key's record (`TPM`). The first failed `tpm.prove` with this `session_key` and its `key_signature` ends an approval
    given before it: that does not count. One given after it stays when a later try of the same start fails again.
  - The administrator sees: the PC in the list of waiting ones (one that proves an approved TPM approves itself, unless that is switched off); in the Activity Log
    `Thin client TPM proof: <code>: <name>`, failed; in the session list "Proof of the thin client": `Approval`. The waiting list itself does not name the failure.
- **`key_signature`** (`tpm.prove`, whenever `session_key` was sent): 128 lower-case hex, Ed25519 by the session key over six lines joined by `\n`, none at the end:
  `tc-start-v1`, the site (as in step 2), the challenge's `id`, machine_key, name, session_key. It is read only when the proof fails, and only for the record of that very
  name and machine key: the public half is no secret, so a failed proof without its holder's word changes nothing. Missing or wrong: no refusal; an
  approval given before the failure then stays.
- **Desks.** A desk `<PC's node name>-d<N>` (N 1 to 9) enrols by itself: its own code, line in the waiting list, approval, machine key and session key; no
  `tpm` (refused `not_a_thin_client`, as is `tpm.challenge` for a desk). `device` must be the very node name the key was kept for: a PC's key never counts
  for its desks, nor a desk's for its PC or another desk. Approving a PC approves no desk.
- Removing or expiring the thin client on the Devices page deletes its key; a PC's also deletes the keys of its desks (each desk's own node stays until removed).

*Step 2, each session.*
- `ticket_proof.challenge` `{session_id, device, profile}` answers `{ok: true, challenge}`: 32 random bytes as 64 lower-case hex, good for 120 seconds and once (a
  wrong try uses it up too), only for this signed-in session, person, `session_id`, `device` and `profile`. Else `{ok: false, code}`: `not_needed` (the
  switch is off, or not signed in) or `tc_bad_request`.
- Helper: `POST /session/proof` `{challenge, session_id, device, profile}`, with the origin and token checks of `/session/begin`, answers 200 `{key, signature}`:
  `key` the public half, `signature` 128 lower-case hex. Ed25519 over these UTF-8 bytes, seven lines joined by `\n`, nothing after the last:
  `tc-session-v2`, the site, challenge, session_id, device, profile, was. `was` is the helper's own old name, exactly as `/session/status` gives it;
  without one the last line is empty, so the text ends with the `\n` after the profile.
- The site is `https://<host>` in lower case (with a port only if the address has one) from the image's own configuration, never from the page.
- The helper signs only when `session_id` is its own `next_id`, `device` its own, `profile` `work` or `personal`, and `challenge` 64 hex. It signs nothing else.
- `device` is the node's name (a desk: `<PC's node name>-d<N>`), not a name made from a network card. When the old card-made name differs, `/session/status`
  gives it as `was`; the Desk sends it with `ticket`, the thin client with `offer`, so a site or hours set under the old name still count.
  In `ticket` it is signed; another or a missing one is `tc_not_proven`. In `offer` it is not: that answer only shows or hides the Personal switch.
- `api.ticket` `{profile, session_id, device, tz}` as today plus `challenge`, `key`, `signature`. The rest of its answer is unchanged.

**Refusal codes.** Helper: `bad-request` 400, `not-this-session` 409, `no-key` 409 (the key is not made or not accepted yet), its usual origin and token
refusals; the Desk treats every one, a 404 and no answer alike: it asks for the ticket without a proof. ERP: `tc_not_proven` 403 for every missing
or wrong proof (unknown, used, old or foreign challenge; unknown, expired or removed key; another PC; bad signature), on purpose without saying which.
`tpm.challenge` and `tpm.prove` keep their codes; a wrong session key is `quote_nonce`; a malformed one counts as none. `announce`: `not_a_thin_client`.

**The switch** `thinclient_ticket_proof` (owner; Phone App Settings), default `off`:
- `off`: the Desk asks for no challenge and never calls `/session/proof`; `ticket` ignores a proof. An older image works exactly as today. Keys sent in
  step 1 are kept already, so a new image can go out first.
- `watch`: asked, nobody refused; the session's row says `TPM`, `Approval` or `none` (an older image: `none`, after one 404 from its helper).
- `on`: without a proof `tc_not_proven`; an older image gets no ticket. Sessions that have their ticket go on. When to turn it on: "From `watch` to `on`" below.

**Test values.** Private key 32 bytes `07`; site `https://erp.example.com`; challenge 64 x `c`; session_id 32 x `a`; device `thinclient-a1b2c3`; profile `work`; no `was`:
- key `ea4a6c63e29c520abef5507b132ec5f9954776aebebe7b92421eea691446d22c`
- signature `e48820a02e4a4502da3f3055a935b399db3cd51dcf647cf2120baac9c43a3718a5878ee90b0e9f47d7c0d283768eb83e2269ebd808545ba1791b30be126f980a`
- signature with `was` `thinclient-0d0d0d`: `fb2f6f71c46ef2e60f7b86837c4a413479eab03f66264b579d808ecb94aa79ff752f10508b0a958249d20a73914c46f50fc70242a2df283a65111b89151f3805`
- `key_signature` for the id 32 x `d`, machine_key 16 x `ab`, name `thinclient-a1b2c3`: `88a1b864f41f83a2d8878709fbea77f301848cfc20afbadba482cc8253ddafff9c433dc7798417c566d1e7a1ac570e424f2abe26dae853af230d22c745fcd909`
- quote data with that key, secret 32 bytes `73`, code `LAzpnEyHxUd6DONgAbCdEfGh`, machine_key 16 x `ab`, name `thinclient-a1b2c3`: `029b724ec348d3eb51eec214ec02ca7c0e2dee8d30583d32bfca3f7741b8bf1d`

**When a thin client asks for a new code.** The guest answer of `thinclient_sessions.api.offer` carries `ticket_proof`: `on` or `off`
(`watch` is told as `off`; missing, from an older ERP, is `off`). Only when it is `on`, this start's key does not count (the proof
failed and no approval came since) **and nobody is signed in on that thin client**, it asks for a new code, once per start: a new
join request, then the approval page with the code and the waiting messages with `renew_key`. While a person is signed in it waits
until they are out, because the new join request cuts the private network.

**When the ERP no longer has the key** (a row removed by hand, a PC removed with its desks): `api.ticket` answers `tc_not_proven` although the
Desk sent a proof. The Desk then calls the helper once: `POST /session/proof-refused` `{session_id}`, with the origin and token checks of
`/session/begin`; answer 200 `{ok: true}`, and nothing more is told. From then on this start's key does not count, as after a failed proof: the
rule above applies, until a good proof or an approval. Without a proof sent, the Desk does not call it. An older image answers 404: ignored.

**From `watch` to `on`.** A PC whose key does not count asks for no code during `watch`, so it stays `none`. Turn it on when every remaining
`none` is a known PC, and an administrator is there to approve its code.

## 15. Who may view a thin client's screen (P198)

**Replaced on 26 December 2026 by section 17** (the list, `may_view` and direct viewers). What stays from here: the road to the ERP, the key, the codes, the times.

The owner's list "Who may view screens for support" (section 13) holds for thin clients too. The support gate (`thinclient-vnc-gate`) asks the ERP
whether this person may view, signed with the key of section 14; there is no second key. The ERP's side is
`private_network/support_viewers.py`. An older image does not ask, so nothing changes on it.

**Who asks.** Only the gate (root), with the private half that section 14 keeps for root. The `/session/proof` helper still signs session proofs only;
the browser and the page never reach this signature.

**Before the consent prompt**, for each connection:
1. `whois` of the caller. A node with any tag (`Node.Tags` not empty, `tag:admin` included) or without a `UserProfile.LoginName` is refused: it names no
   person.
2. A LoginName longer than 140 characters, or with a control or invisible formatting character, is refused.
3. Ask the ERP, waiting at most 10 seconds. Only `{"ok":true,"allowed":true}` goes on to the consent prompt. Anything else closes the
   connection, and the person sees nothing.

**The call.** `POST https://<site>/api/method/erpnext_drive_integrations.private_network.support_viewers.may_view`, over the private network, with the
normal TLS check, without a cookie, as JSON or form fields:
- `machine_key`: 32 lower-case hex, the one the key was kept under;
- `name`: the node name the key was kept under (a desk: its own name, `x-d<N>`);
- `viewer`: LoginName, unchanged;
- `signature`: 128 lower-case hex, Ed25519 over these UTF-8 bytes, five lines joined by `\n`, none at the end: `tc-support-v1`, the site (as in section
  14), `machine_key`, `name`, `viewer`.

A session's signature (`tc-session-v2`) is refused here, and this one is refused there.

**The answer**, HTTP 200, in `message`: `{"ok":true,"allowed":true|false}` or `{"ok":false,"code"}`: `bad_request` (a field cannot be read), `not_known` (no key
kept for this machine key and name, or it ran out), `bad_proof` (the signature is wrong), `too_many` (more than 600 questions in an hour from this
machine), `not_available` (the ERP cannot tell now). Another HTTP status, a time-out or an unreadable text is no usable answer.

**While the Allow prompt is open**, ask every 20 seconds too, by the same rules: an Allow given after a no, or when the last yes is
50 seconds old, starts no view.

**While a view runs**, ask every 20 seconds, beside the copying of the picture and never blocking it:
- `allowed:false` or `not_known` ends the view at once;
- after any other answer, or none, the view goes on, and ends when the last `allowed:true` is 50 seconds old (a monotonic clock, from when that question
  was sent).

Ending is as today: both sockets closed, wayvnc stopped, the banner gone. The person's prompt, the banner, "End now" and both time limits stay.

**The record.** As now, one line for each request and answer in the journal and in `support-log.jsonl`, also for a refusal before the prompt and for an end by
the list. New values of `answer`, log words that are on no screen: `refused: tagged device`, `refused: no person`, `refused: not on the list`,
`refused: no answer from the ERP`, `session over (not on the list)`, `session over (no answer from the ERP)`.

**Before such an image goes out.** The list is empty by default: with it, nobody views a thin client until the owner has put names on the list. A thin client
without a kept key gets `not_known` and cannot be viewed until its next proof or approval gives it one (section 14). A desk of a multi-desk PC
comes in through `announce` under its own name `x-d<N>`, and its key is kept under that name.

**Test values.** Private key 32 bytes `07`; site `https://desk.example.com`; machine_key 32 x `b`; name `thinclient-a1b2c3`; viewer `boss@example.com`:
- key `ea4a6c63e29c520abef5507b132ec5f9954776aebebe7b92421eea691446d22c`
- signature `c2716a4eccd79d677773a5493e8a7165c06bc0baffbbaf2311eea9b4df6ed3b9c7870ce22023c6d95bf023127e79bb9ef79a540fd1bca012e01cfca3234abf04`

## 16. Outside websites and files (P374, P397)

The same rules on the thin client and the Windows client (owner, 26 December 2026). Files of ours never land on the PC, and an outside website gets
one only where an administrator allowed it.

**The list.** A site is `{id, name, url, hosts, media, upload, download}`; `upload` and `download` are off for a new site. The sites
already listed keep both on when the ticks are introduced (owner, 26 December 2026). In the thin client's signed settings: `web.upload_sites` and `web.download_sites`, lists of site ids like
`web.media_sites`. On a thin client an **absent** key means every listed site keeps both on, as before these keys (the image may arrive before the ERP that sends them); a **present** key,
also an empty list, means only the sites in it. So the ERP always sends both keys. The Windows client reads `upload` and `download` of `sites`: anything but `true` is off. An older image ignores the keys. Limits: 100 sites, 400 hosts, 100 ids per list, 20
hosts per site. Until every thin client runs an image with these limits the ERP keeps the former ones (20 sites, 100 hosts): site setting, default former.

**Never.** `erpnext_drive_integrations/thinclient_sessions/web_never.json`: `{"version": 1, "hosts": {"mail": [], "transfer": [], "storage": [], "social": []}}`.
An entry covers the host and everything below it, and **wins over every listed site** (a listed `example.com` never opens a refused
`mail.example.com`). The server refuses to approve a site with such an address, a client refuses to open it; both read this one file.

**Calls** (`thinclient_sessions/web_sites_api.py`; the ERP session of the person at the Desk; the outside window never calls the ERP):

| Call | Who | In | Out |
|---|---|---|---|
| `sites` GET | signed in | - | `{sites: [the site above]}` |
| `ask` POST | signed in | `host`, `reason` (1 to 300 characters) | `{ok, state}`: `sent`, `waiting` (asked already), `allowed`, `never`; refusals `{ok: false, error}`: `not_address`, `no_reason`, `too_many` |
| `answers` GET | signed in | - | `{answers: [{id, host, state: approved or refused, reason}]}`, own ones not yet seen |
| `seen` POST | signed in | `id` | `{ok}` |
| `record` POST | signed in | `site`, `direction` (`up`, `down`), `name`, `size`, `sha256` when known | `{ok}`; refused `not_allowed` when the tick is off |
| `requests` GET, `decide` POST | administrators | `id`, `approve`, `name`, `work`, `personal`, `send_out`, `upload`, `download`, `media`, `why` | `{ok}`; `needs_why` with `broken` (list of guideline codes) when a guideline is broken and `why` is empty |

Guidelines: `not_work` (the answer to "for our work" is no) and `personal_send_out` (personal accounts and files out are both yes). An approval against
one needs `why` and goes to the alert inbox of the other administrators. Every request, answer, tick and decision is logged.

**Window and Desk.** The outside window has its own data, wiped at the sign-out, shares nothing with the Desk and cannot reach the private network. It tells the
Desk, and the Desk shows the texts. Windows client: `desktopClient.can` has `web`; `desktopClient.web` has `sites(list)`, `open(id)`, `show()`, `hide()`,
`give({name, blob})` (a file picked from Drive, for the next upload) and `on("web", fn)` with one of
`{type: "blocked", host}`, `{type: "upload-off", site}`, `{type: "download-off", site}`, `{type: "download", site, name, blob}`, `{type: "uploaded", site, name, size}`,
`{type: "tabs", tabs}`. Thin client: the same `type`s in the message the Desk already gets from its extension (`source: "thinclient"`); `host` is the host name only,
never a path. The Desk decides by `ask` whether the person may ask or reads "This site is not allowed.".

**A popup over the outside website** (owner, 28 December 2026: the website stays visible behind it).
- **Windows client:** `can` has `over-web`. `desktopClient.web.over(true|false)` gives a promise `{ok}`, or `{ok: false, code: "not_now"}`: no website in front, a question, a support view or a page of ours over it. The Desk puts its class `ph-over` on
  the body first and takes it off after `over(false)` has answered; its bar stays visible. With it on, the Desk's view lies above the website with a transparent ground and has the keyboard; the website is drawn below and gets no key and no
  click. The client ends it itself (a question, a support view, the website or the window goes away, the Desk's page ends or does not answer) and says `on("web")` `{type: "over", on: false}`.
- **Thin client:** `over-1228` in `tc-info.can` and in the Desk's `hello`. The Desk asks with `{type:"thinclient-over-ask", id, on:true, box:{x, y, width, height}}` (the page's CSS pixels) and gets `{type:"thinclient-over", id, ok}` or `code:"not_now"`;
  then, within 4 seconds of the key (about 3.75 at the latest), it opens one `about:blank` window of its own origin and draws only the popup into it. Closing the window and `on:false` end it; when the thin client closes it, that counts as cancel. On `not_now`: `/web/hide`, then the popup in the page.
- **Tabs:** an entry of `{type: "tabs"}` is `{site, active, id, title, current}`; `current` equals `active`. `title` is the site's name from the administrators' list, the host in a tab with our question, or "New tab"; never the website's own title,
  never an address; at most 80 characters, without control and direction characters. `desktopClient.web.tab(id)` shows one; an unknown id does nothing. While the outside window is in front the Desk gets `tab-next` and `tab-previous`.

**A typed address, and asking with the full address** (owner, 27 December 2026: "yes, build the + tab and ask admin button"; replaces "no address bar" of 10 December 2026 and a separate "Ask for a website" button).
A `+` at the end of the outside window's tabs opens a tab with one box to type or paste an address. An address on the list opens in that tab. For any other, and for a link that leads to one, the tab shows the client's own page
"This site is not on our list. Why do you need it?" with the full address, a box for the reason, "Ask admin to allow" and "Cancel". Alt+Space is for commands only and offers no address.

- **The address:** `https` or `http`, at most 2,000 characters, no name or password in it; the part after `#` is dropped by the client. The list is decided by the host alone, as before; `never` wins. A typed text without a scheme gets `https://`; words that are no
  address are searched, see the next point. The client's own rules (nothing on the private network, port 443) stay.
- **Words instead of an address** (owner, 27 December 2026: "when she type gst portal, load the duckduckgo results automatically with gst portal as the string"; replaces "no search engine" of the same day).
  The same tab opens `https://html.duckduckgo.com/html/?q=` with the words, only while `html.duckduckgo.com` is on the list. It is an ordinary entry, there by default, both ticks off; an administrator may remove it, and it does not come back.
  Without it the box keeps the text and shows "This is not a website address. Check it and try again." The same sentence, and no search, for a scheme the client does not open, `name@host`, an IP address, `localhost` and names of the private network. A full address of our own sites opens in the Desk, as a link to it does, and is never searched.
  A result opens the address in `uddg` of DuckDuckGo's own redirect, `http` or `https` only, decoded once, and is then decided like any other address. Neither a client nor the server writes down the words.
- **`ask`** takes `url`, `from_url` (the page whose link led there, left out for a typed address), `client` (`windows` or `thin`) and `reason`; `host` alone still works. The server takes the host out of `url` itself and refuses `not_address` when a sent `host` differs.
  Answers as in the table; without a reason it only says the state (`no_reason`: the person may ask).
- **`ask_from_pc`** POST (guest, the Work session's `ticket`, limited as `blocked`): the same input and answers for the thin client's web helper; the person is the ticket's. Refused as `blocked` is.
- **What is kept:** the request keeps `url` as it came and `from_url` without the part after `?`. Only administrators read them, on the page for websites. **Never** in a log, an alert, a mail, an error or the record of administrators: there the host only.
  The part after `?` is deleted when the request is answered, the rest 30 days later.
- **Windows client:** the page in the tab never calls the ERP. `on("web", fn)` gets `{type: "ask", id, url, from_url, reason}` (no `reason`: tell me the state); the Desk calls `ask` and answers with `desktopClient.web.answered({id, state})`, `state` one of
  `sent`, `waiting`, `allowed`, `never`, `no_reason`, `too_many`, `not_address`, `failed`. `blocked` is still sent for a blocked address inside a page (not the tab itself). `id` is the client's, used once; an answer to an unknown `id` is ignored.
- **Texts:** `sent`, `waiting`: "Sent to your administrator."; `never`: "This site is not allowed."; `too_many`: "You have asked for many sites today. Try again tomorrow, or talk to your administrator.".

**Name and time over the outside window** (owner, 27 December 2026: the name on the screen covers it as it covers the Desk). The same line, strength and settings (`name_on_screen`, `name_on_screen_strength`).
- **Drawn by the client in a layer of its own above the pages,** never put into a page: an outside website can neither read nor remove it, and no click goes to it. It also stands over the client's own pages in that window, not on printouts.
- **Windows client:** the Desk calls `desktopClient.web.mark({name, strength, now})` when it opens and whenever the values change, or `mark(null)` when it is switched off; `now` is the server's time in seconds, the client counts on from it and never uses the PC's clock.
- **Thin client:** `mark_for_pc` POST (guest, the Work session's `ticket`, limited as `blocked`) answers `{ok, name, strength, now}`, or `{ok, name: null}` when it is switched off. The name is not logged.
- **No answer never takes the line away.** On a refusal (403 `tc_session_ended`), an error or no connection the client keeps the last line and counts its time on while the person is signed in; otherwise pulling the network cable would remove the name. It goes only at the sign-out, or when the answer is `name: null`.

**Files of the Desk's own apps in the Windows client.** A download from Mail, Drive, the editor or the ERP, and a file received by LocalSend, goes into the person's
Drive, Personal, Downloads, as on the thin client; the bytes stay in memory, never in the PC's Downloads folder. A file already in Drive is not saved a second time.
The app gives the Desk the event `download`: `{name, blob, from}` for a finished download, `{name, blocked: true}` for a kind of file that is not allowed.

**File links in mail.** A link to a host under `transfer` or `storage` is not opened. On the click: a sender we have written to before gets the request at once,
for any other the person confirms. The request carries our own upload link; the upload needs a code sent to the sender's address, and is scanned. Then a mail
arrives for the person in the same thread, and they download the file themselves: nothing is saved into Drive by itself, and the sender gets no
receipt (owner, 26 December 2026). The trail (mail id, request, upload, scan result, SHA-256, times) is kept.

## 17. Help: a helper sees the person's screen inside the Desk (P198, P347)

Replaces section 15's list and direct viewers, and section 13's `may_view` (owner, 26 December 2026). View only, private network only. UltraVNC and every other
direct viewer go: administrators' devices no longer reach the viewing port.

**The request.** ERP module `support_help/` (record "Help Request"). `kind` is `work` or `computer`. States: `waiting`, `taken`, `allowed`, then `ended` with
a `reason`: `cancelled`, `declined`, `no_answer`, `ended_person`, `ended_helper`, `lost`, `time_limit`, `not_allowed`, `cover_failed`, `signed_out`.

Who may help, checked at every step and every 20 seconds of a view: `work`: at once everyone active in the person's own department (any project, any level; exactly this
department); after `support_help_admin_minutes` (10; 1 to 60) without anybody taking it the administrators too. No department, or nobody else in it: everyone above the person by `Employee.reports_to`, then the
administrators. `computer`: administrators. A paused administrator does not count. Never the person themselves.

Calls (`support_help/api.py`, POST unless named, the ERP session of the Desk; refusals `{ok: false, code}`):

| Call | Who | In | Out |
|---|---|---|---|
| `ask` | the person, on a proven thin client or Windows client | `kind` | `{ok, id}`; `already`, `device_unknown`, `nobody`, `too_many` |
| `cancel`, `keep_waiting`, `end` | the person | `id` | `{ok}` |
| `mine` GET | the person | - | `{request: {id, kind, state, helper, asked_at, reason} or null}` |
| `list` GET | a helper | - | `{requests: [{id, name, kind, state}]}` (here `id` is good for `take` only), only to a computer's session, only those this person may take, and those another took a moment ago (`taken_by_other`). The helper's own rows also carry `view`, the view's id, for after a reload |
| `take`, `drop`, `end` | a helper | `id` | `take`: `{ok, id}` (the view's id, for all other calls) or `taken_by_other`, `too_many` (five refused tries count together), `not_allowed` (with `problem`, such as `HELP-4`, when it is a fault of ours); `drop`: back to `waiting` |
| `viewer` | the helper, after Allow | `id` | `{ok, url, ticket}`: the relay's address on this site and a ticket good once, for 30 seconds |
| `may_show` | the person's Desk, before it draws a page | `id`, `app`, `route` | `{ok, show: true or false}`; anything unsure is false |

`ask` binds the request to the device whose proof the ERP holds for this session (sections 13 and 14), never to one the page names.
`may_show` answers with the **helper's** own rights: an ERP list, form, report or page they could open. Mail, chat, Drive, the web windows, the editor, pay pages without
payroll rights and everything unknown are always false.

**Device and ERP.** The gate (thin client) or the node (Windows client) believes no page. The Desk only names the view's `id`; the device asks the ERP itself, as
section 15 describes the road (same site, TLS, no cookie, no redirects, 10 seconds, the key of section 13 or 14). Without that key: no view.
Module `support_help/device_api.py`:
- `view` `{machine_key, name, view, signature}`. Signed: five lines joined by `\n`: `tc-support-view-v1` or `wc-support-view-v1`, the site, `machine_key`, `name`, `view`.
  In `message`: `{ok: true, allowed, state, helper, kind, until, attempt, relay, challenge}` or `{ok: false, code}` with section 15's codes. Only for this device's
  own view. `challenge` is fresh at each answer, good once, for 60 seconds.
- `answer` `{machine_key, name, view, challenge, answer, signature}`. Signed: seven lines: `tc-support-answer-v1` or `wc-support-answer-v1`, the site, `machine_key`, `name`,
  `view`, `challenge`, `answer`. `answer`: `allow`, `decline`, `no_answer`, or `ended:<reason>`. `{ok: true}` or a code; a used or old challenge is `bad_proof`.

**Order.** 1 the person asks. 2 A helper takes it; the ERP counts the `attempt` up. 3 The person's Desk sees
`taken` and hands the id over: thin client `support-open` on the consent channel, Windows client `desktopClient.support.open(id)`. 4 The device asks `view`. 5 The question
is drawn by the thin client's own extension or the Windows client's own window, **never by the Desk's page**, with the ERP's helper name; only a real click counts; 30 seconds. 6 The device sends
`answer`. 7 Only then the ERP gives the helper a ticket, and the relay the device's name and the `attempt` for it. 8 The relay dials the device. The device asks `view` every 20 seconds; `allowed: false` ends the
view at once, no usable answer ends it 50 seconds after the last yes. 60 minutes at most.

**The relay** (`integrations/support-relay/`, Go, one small container): a node of the private network with the tag `tag:support-relay`. The policy opens TCP 5900 of `tag:thinclient` and
`tag:desktopclient` to this tag only. The helper's Desk connects by WebSocket to the `url` the ERP gives, used exactly as it is: `/support-relay/<id>/<attempt>-<ticket's hash>-<the ERP's signature>`, on the site's own address or on the relay's own name (`cloud_support_relay.host`, so that a helper at a thin client gets the picture through the gate). An unsigned address is refused. Origin checked (the Desk's only), with the ticket in the first message, never in the
address. The relay asks the ERP (`support_help/relay_api.py`, `redeem` and `still`, the relay's own key to the ERP) which device it is, dials that node by name, checks
its tag, and writes one line, `support-v1 <view> <attempt>\n`, before the picture's protocol (RFB, no password). After the protocol's opening it passes `SetPixelFormat`, `SetEncodings` and `FramebufferUpdateRequest` from the viewer and
drops `KeyEvent`, `PointerEvent`, `ClientCutText`; an unknown message ends the view, because its length is not known. The device filters the same way again, and rewrites
`SetEncodings` to uncompressed pictures, so that it can paint the boxes. The port is 5900 on both clients: from this version on the thin client's `tailnet.vnc_port` is fixed at it. It keeps no picture and logs no content.
The device accepts a connection only from a node with this tag, only while an allowed view is open, only with this view's id and its present attempt, and once for each attempt; anything else is closed without a byte.

**Covering.** A view **starts covered**. The Desk sends `cover` with a rising `seq`: either `all: true`, or `boxes: [[x, y, w, h], ...]` in pixels of the picture (at most 32), and the
device answers `ok` with that `seq` once no picture without these boxes can leave any more. An empty `boxes` shows everything. The picture is the whole screen on a thin client
(the Desk window's position plus CSS pixels times `devicePixelRatio`; today the Desk fills the screen, so the position is 0,0) and our own window's page area on the Windows client (CSS pixels times
`devicePixelRatio`). Round outwards. Before a page is drawn the Desk
asks `may_show`; until the yes it is covered. A page that may not be shown: its area, its tab's name and any message naming it are boxes. Scrolling, resizing, zooming or a lost message: `all` first, then the new boxes.
No `ok` within 2 seconds: the view ends (`cover_failed`) and the page is drawn; the person's own work never waits for a view. Another window of any program, the locked screen and a window put away
count as `all`. The box is flat grey; its text is drawn by the helper's Desk, not into the picture: the relay passes `{"covered": "all" | "part" | "none"}` as a text message.

**Channels.** Thin client: the page cannot open `consent.sock`. The road is page, our consent extension's content script, native host, gate, and the same way back. The page posts
`{source: "desk", type, ...}` to its own window; the extension takes these only from the Desk's own address and the top frame, and answers `{source: "thinclient", type, ...}`. Beside today's messages, to the gate `support-open {view}`, `cover {seq, all, boxes}`, `support-close`; from it `cover-ok {seq}`, `support-state {state, helper}`,
(gate to extension only: `strip {covered}`, and `request` as before with the ERP's helper name as `who`),
`support-ended {reason}`. Windows client: `desktopClient.can` has `support`; `desktopClient.support` has `open(id)`, `cover({seq, all, boxes})` (a promise of the `ok`), `close()`, `on("support", fn)`
with `{type: "state", state, helper}` and `{type: "ended", reason}`. App and node carry the same as `support_open`, `support_cover`, `support_cover_ok`, `support_close`, `support_ended`; `support_ask`,
`support_answer`, `support_bar` stay, with the ERP's helper name.

**Exact forms.**
- A view's id is 32 lower-case hex; a challenge is 64 lower-case hex. `attempt` is a number in the ERP's answers and decimal text in the relay's line; it is 0 when `allowed` is false. With `allowed: true` and no usable `attempt` there is no view.
- `until` is in seconds since 1970, 0 before the Allow; `seconds` is the time left, for a device whose clock is wrong; the device ends at the earlier of `seconds` and its own 60 minutes.
- `answer_seconds` (10 to 120, the ERP's setting `support_help_answer_seconds`): how long the person has for the question, on both devices. Without a usable number the device takes its own setting.
- After the ERP took an Allow the device asks `view` again at once, so that the Desk hears `allowed` without waiting for the next look.
- Both sides speak RFB 3.8, security type None. Pictures: Raw on the thin client; Raw or ZRLE on the Windows client, whose node paints the boxes before it packs. The relay passes both.
- **What is covered** goes from the device to the relay in the protocol's `ServerCutText`: exactly `support-covered-v1 all`, `support-covered-v1 part` or `support-covered-v1 none`, before the first picture it is about.
  The relay takes it out, tells the helper's Desk `{"covered": ...}`, and passes no `ServerCutText` on, whatever it says.
- **Asked again.** After `no_answer` the helper may ask again: the same id with the next `attempt` and a new challenge. So a device takes `support-open` for an id it has had before, and asks the person anew.
- **Who reports an end.** The ERP takes `ended:` with any reason of this section; the first one it has stands. The thin client's gate reports the ends it decides itself: `ended_person` (End now), `time_limit`, `lost`; nothing after
  the ERP's no. For `support-close` the Desk tells the ERP and the gate answers `support-ended {reason: "ended_person"}`; the Windows client's node asks `view` first and reports `lost` when the ERP has no reason yet. A broken connection is noticed by the relay too, which tells the ERP.
- Another helper's name in the middle of a view ends it (`not_allowed`). `attempt` is the same from the question to the end of a view.
  Another one, during the question or the view, is another helper or another try and ends the running one (`not_allowed`); a 0 with `allowed: false` ends it by the ERP's own reason.
- When the Desk's page goes away (another document, a closed tab, a lost connection to it), the device covers everything at once and ends the view.

**A counter, no secret (owner, 27 December 2026: "no, in this build only").** It replaces the one-time secret of 26 December. `attempt` is a whole number, 1 to 9999, written without a leading zero;
it rises by one whenever a helper takes the request or asks again. The device takes exactly one connection for each attempt, and the relay gets a device's name from the ERP once for each attempt (`redeem`).
`relay` is the relay's own full name on the private network (lower case, no dot at the end; the site config's `cloud_support_relay.node`): the device takes a connection only from the node that the network
itself gives this name (`whois`, `Node.Name`) and that has the tag; without a usable `relay` in the answer there is no view, and without the setting the ERP offers none (`not_available`).
The view's id is given to the two Desks concerned, the device and the relay only: `list` names a request by another id, `take` gives the view's.
What guards the port: the network's policy, the relay's tag and name, an allowed view that is open now, its id and attempt, and the ERP's yes every 20 seconds. No person ever sees, gets or types a password.

**Who sees "Get help".** Only where the device can be viewed: a thin client whose `tc-info` lists `support` in `can`, or a Windows client whose `desktopClient.can` has it. An older image and a plain browser do not
show it. Taking a request and seeing the picture needs neither: every helper's Desk has that.

**Record.** Who asked, who took it, the answers, start, end and reason, in the ERP; the device keeps its own lines as before. No picture and no page name is kept.

## 18. The Desk's fixed place for messages

One place in the top bar, `#ph-notice`, beside `#ph-status`; no switch turns it off. It shows the newest message with its button, `+N` for more, and a click opens the list. Only messages without a number of
their own. The Desk has one function, `notices.put({key, text, actions, stay})` and `notices.drop(key)`; `stay` is `act` (until acted on or dropped), `seen` (until opened or closed) or
`short` (6 seconds). The same `key` replaces. Every `#ph-saved` message goes through it. The Windows client's `notify` has one more `kind`: `help` ("Someone is seeking help.").

**The update phones tell here too.** The Desk asks `desktop_updates.api.news` and puts each answer under the key `updates-phone`, until it was seen:

- `news()` → `{"ok":true,"news":[{"id":"<row>:<n>","event":"updates_phone","text":"..."}]}`. `text` is a whole sentence of the server; the Desk shows it as it is and makes none of its own. Empty for everybody it is not for.
- `seen(id)` → `{"ok":true}`. It ends that one message for the person who asks, not for the others. An unknown id, or somebody else's, changes nothing and gets the same answer.

| What happened | Who is told |
|:--|:--|
| a phone can now approve updates, or no longer can | the owner |
| the administrator and the second administrator both approved the owner's new phone | the owner, with the time from which it counts and whom to call |
| the owner's new phone was stopped | the owner, the administrator and the second administrator |

The same text goes out by mail at once; a mail that fails stops nothing. Kept for 30 days.

## 19. File requests in mail (P397), the rest of section 16's last part

ERP module `file_links/` (`file_requests.py`, `incoming.py`, `request_rules.py`).
- **Automatic**, on arrival, when the sender is known (one of our recipients has written to that address before) and all of these hold: the sender's address passed the mail server's checks (else: unknown);
  not marked as spam; not an automatic mail (`Auto-Submitted`, `Precedence`, `List-*`, an empty return path); no request yet for this Message-ID; fewer than `file_request_auto_per_day` (3; 0 to 20) today for this sender.
- The request goes **to the sender only**, once per mail, with `Auto-Submitted: auto-replied`, in the thread.
- When the file has arrived and is clean, or had a virus, **every recipient of ours of the first mail** gets their own mail in the same thread, whomever the sender included; nobody outside does; a blind
  copy is never named to others. The same when the sender answers the request with the file attached.
- **The file's link** opens for everybody signed in to the ERP, for nobody else; each opening is recorded (who, when). The link holds an unguessable id. Kept as long as mail (`retention_days` of the mail
  settings), deleted together with it; no earlier change or deletion, by nobody.
- Calls for Mail's page: `file_requests.state(message_id)`, `file_requests.ask(message_id)`: `asked`, `asked_before`, `confirm` (unknown sender), `not_a_file_link`.
- Upload: at most `file_request_max_mb` (100; 1 to 500), `file_request_days` (7; 1 to 30).
- **Reminders** (owner, 27 December 2026; replaces "one mail for each request"): up to `file_request_reminders` (2; 0 to 2), `file_request_reminder_hours` (24; 12 to 168) apart, in the same thread, to the
  sender only; they stop when the file came, the sender said no or the request ended. The link is the same one, made again from the site's key; only its hash is stored.
- **The sender may say no**, after the code, with the button "I will not send it" (`request_public.decline`, POST): the request ends (`declined`) and every recipient of ours is told in the Desk:
  `file_requests.news()` gives `{ok, news: [{id, event: 'declined', sender, subject}]}` (made plain, cut to 80 and 100 characters; still text from outside), `file_requests.seen(id)` puts it away; `ok: false`: switched off.
- **A file waits for the virus scanner without a time limit**, locked, within `file_request_waiting_max_mb` (5000; 500 to 100000) for all together. After an hour the recipients get one mail and the
  administrators one alert. When such a file is then not accepted, each recipient who had been told that we were still checking gets one mail ("We could not accept Plan.pdf. Please ask the sender for
  another file."). Two alerts for administrators: the scanner does not answer; no more room for waiting files (from then on uploads are refused).
- **In the webmail.** The mail's frame posts `{source: "cloud-session", type: "file-request", id, call: "state"|"ask", message_id, link, confirmed}` to the Desk's page, which relays it to `file_links.file_requests.state` or `.ask` and answers
  `{source: "cloud-desk", type: "file-request", id, state}`: `not_a_file_link`, `not_asked`, `asked`, `received`, `ended`, `declined`, `virus`, `locked` (too many wrong codes), `refused` (not kept after the wait for the scanner, no virus; or lost), or null when it failed. Only from the webmail's own frame and origin. The guide: `docs/guides/file-requests.md`.

## 20. The archive for old files

ERP module `file_archive/`: one engine, one adapter for each kind (`links`, `mail`, `drive`; chat files are Drive files). A kind works only while `archive_<kind>` is on; each is off by default until its trial has passed.
- **Night job:** files older than `archive_after_days` (1095; 365 to 3650) are copied to two stores (`stores` in the deployment profile: two S3 addresses or folders, never the same one), both copies are read back
  and compared by SHA-256 and size, and only then the adapter removes the original and leaves the entry. Any failure leaves the original and raises one alert.
- **Ask:** `archive.ask(kind, id)`: `{ok, state}`: `asked`, `coming`, `here`. Brought back at the next quiet time (`archive_quiet_from`, `archive_quiet_to`: 22:00 to 06:00), always within 24 hours, checked by SHA-256, and here
  for `archive_back_days` (30; 1 to 365). `archive.state(kind, ids)` for the note beside a file. Who may ask: who may open the file.
- **Told:** `archive.news()` gives the fixed place what this person has not read yet (`arrived`, `late`, `failed`; `open` is the path on our own host where the file opens, or empty), `archive.seen(id)` ends one. `archive.entries(start)` is the administrators' list. The calls are `file_archive.api.*`.
- **Trials, 26 December 2026:** `mail` and `drive` found no safe way, so both stay off and cannot be switched on. A stored mail can only be replaced by another one, which breaks its signatures; on oCIS 9.0.0-rc.3 a file whose
  bytes are away answers an error to opening, links, old versions and the download of its folder.
- **End:** when the kind's own rule deletes the file, both copies go too.
- Texts: the agreed table; administrators see names, for private files only the person and the date.

## 21. The Windows client on Electron

The app in `app/` is Electron, one version pinned with its checksum in `app/electron.lock.json`; CEF's files go. Sections 1 to 12 stay as they are where they say "app": same pages, same `window.desktopClient`, same node
lines, same updater files. What differs:
- `chromium_min` is read from `electron.lock.json`; the release's engine version is Electron's and Chromium's.
- No Node.js in any page: sandbox on, context isolation on, no integration, no `remote`; `window.desktopClient` and `window.wcPage` come from preload scripts and only for the exact origin's top frame. Fuses: run-as-node, the inspect
  arguments and NODE_OPTIONS off, asar integrity and only-load-from-asar on, cookie encryption on. Our start code ends the program when a debugging switch is on the command line.
- Every session goes through the node's proxy or our own filter proxy; no request goes around it (`host-resolver-rules` for prefetch). The outside window has a session of its own in memory, wiped at the sign-out, and its
  filter proxy lets only the listed hosts out and nothing into the private network.
- An outside site's upload and download: refused by default; with the tick the bytes stay in memory and go to the Desk (section 16). A cancelled download must leave no file on the disk.
- Downloads of our own sites also stay in memory and go into Drive (section 16); LocalSend's received files too (`GET /received/<id>` of the node's helper port, as on the thin client).

## 22. Full rights in the sign-in service, inside the window (P198, P28)

The sign-in service in the Desk's place counts as a sign-out and wipes what is open. So the full rights (guide `docs/guides/full-rights.md`) open in a space of their own, below the bar.

- **Who has it:** `desktopClient.can` has `full-rights`. Only then the Desk shows "Open full rights"; an older client shows no button.
- **Calls:** `rights.open(case)` gives `{ok}`, or `{ok: false, code}` with `not_now` or `not_here`; the Desk never says an address. `rights.time(case, seconds)`: 0 to 3600, or `null` while nobody has signed in there yet; it never makes the time longer. `rights.show()`, `rights.hide()`, `rights.close(case)`.
- **Events:** `rights.on('rights', fn)` with `{type, case}`: `beat` (every 10 seconds until the time is known and whenever no answer came, otherwise every minute), `open`, `end` (the person pressed "End full rights now"), `over` (the space is closed).
- **The space:** a new session in memory each time, through the node, and only the sign-in service's address. No download, upload, new window, camera or microphone; text can be copied.
- **The end:** 90 minutes at most by the client's own clock. After `end` it closes when the Desk says so, or after 20 seconds (3 seconds when the program ends). `signedOut` and every other way out of the Desk clear it. The server ends the rights itself; the client's silence for five minutes counts as gone, so sleep ends them too.

## 23. Fault reports (P198, guide `docs/guides/fault-logs.md`)

The program tells the ERP by itself when something unusual happened. The guide's section 3 holds the fields, limits and answers; both clients follow it.

- **Who sends:** the app's main process, never a page. The Desk has no part in it, and `window.desktopClient` no call for it.
- **What goes:** codes and numbers only. Never a text, address, file name, title or person's name.
- **The call:** `POST /api/method/erpnext_drive_integrations.fault_logs.api.report` with `report`, `key`, `signature`; at most 80 KB, `report` at most 32 KB.
- **The signature:** the node signs three lines of its own: `pc-fault-v1`, the ERP's origin, the SHA-256 of `report`. It takes only the SHA-256 from the app (section 1), and its helper port has no such call.
- **Not sent is not lost:** what waits stays on the PC for 7 days, 20 reports at most.

## 24. "Report error" (P107)

The fields, answers, limits and the grey rule stand in `docs/guides/report-error.md`; here is only what the app and the Desk say to each other.

- `desktopClient.report({id, kind, page, code, message, all, boxes, message_box, labels, names})`: the person pressed "Report error". Gives a promise: `{ok: true}` once the picture is taken and covered, `{ok: false, code}` with `bad_request` or `not_now`. Until the answer, 2 seconds at most, the Desk paints nothing new.
- `all` and `boxes` as in section 17: pixels of the window's page area, at most 32 boxes. For now the app covers everything for every call, whatever `page`, `all` and `boxes` say, and takes no picture of the page: it draws a grey one. `boxes` stays in the call for a page that needs more one day.
- When everything is covered, the app draws two things again as text, never from the picture: `labels`, at most 32 of `{text, box}`, only words that stand in the list `labels` of `grey.json`; and `message` at `message_box`.
- The app adds its log, cleaned by the same rule (`names`, at most 200, are the names the Desk knows; used for this only), keeps the report and sends it in the person's session. `on("report", fn)` tells `{id, state, case}`: `sent` with the case's number, `waiting`, or `failed`.
- At most 5 unsent reports of one person stay for 7 days, readable by this Windows user only. One more is not taken: `on("report")` tells `failed` for it, and no other report is dropped. One goes only while the person who made it is signed in.
- After the Desk has loaded, the app tells the state of each report of the person signed in that the Desk has not heard the end of: `waiting`, `sent` with its case, or `failed`. An end that no Desk was there to hear is kept until one is. Before a sign-out the Desk says how many are not sent.
- `on("frame", fn)` tells `{origin, code, frame}` when a page directly inside the Desk's page did not open: `origin` is the address's origin, never its path; `code` is `SERVER_ERROR` (answered 500 or above) or `NO_ANSWER`. `frame` is the name the Desk gave that frame (`place-holder-...`), or empty. The Desk marks only that frame. Without a name it believes the word only when a single frame of that origin has never opened, so a page that works is never covered. Not for a load that was stopped or that the app itself refused. A page that answers 500 or above with an empty body may not be told. The Desk takes only origins it put into a frame itself, and asks the ERP first, so a lost connection shows nothing.
- Without `report` in `can` the Desk sends the case itself, without a picture or a log.

The Windows client and the Desk are written; `offer` says no until the ERP has a place for the cases.
