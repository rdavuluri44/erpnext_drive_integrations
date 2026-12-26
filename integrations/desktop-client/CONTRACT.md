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
- `signedOut()`: the person signed out; the app clears the offline copy and the notification counts, tells the node, stops
  running downloads and deletes their unfinished part, takes the strip about the last one away (finished files stay), and ends
  Chat (section 7). Until the next page loads no download begins. The same happens when the window leaves the Desk's address or goes to its `/login`. It may be called more than once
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
  sites, control server, product name, `publisher`, `update_url`, `trusted_phones` (section 11), optional `update_channel`. `sign_in_site` (`https://name`, one of `hosts`): only over it do the no-Bluetooth and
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
  tab of the app in front, with Shift the one before; Alt+Space the command box; Alt+Home the Desk's Home. Nothing at all: Alt+F4, F5, Ctrl+R,
  Ctrl+F5, Ctrl+Shift+R, Ctrl+N, in every frame. Ctrl+PageUp/PageDown and Alt+PageUp/PageDown go to the page untouched.
- The app takes these keys before the engine and gives the Desk the event `key` with one of `app-next`, `app-previous`, `tab-next`, `tab-previous`,
  `commands`, `home`. The Desk handles the same keys itself where no app does, and never twice.
- **Between the key and the box.** After `commands` no page of a frame, nor the Desk's own page, hears a key until the command box has the keyboard, 1.5 seconds at
  most: the app keeps the letters and puts them into the box in order; Enter, Tab, Escape and all others do nothing. After `app-next` and
  `app-previous` it is the same without a box: letters are dropped. The app sees the box by itself: an `<input>` with the focus in an open modal
  `<dialog>` of the Desk's page. A box of another make would get no letters, and the page behind its keys back after 1.5 seconds. In a page of a frame that
  sees Alt+Space itself (thin client, browser) the Desk's own rule `type:` does the same.
- `desktopClient.can`: a frozen list, here `["lock","keys-1225"]`. `desktopClient.lock()` gives a promise `{ok}`; it locks Windows.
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

**Update list v2.** Two readers: the Windows client's updater (`update/internal/wcu`) and the thin client. Fixed on 25 December 2026; another form gets another
first line. Examples, good and one or more for every refusal: `update/internal/wcu/testdata/list-v2.json` (made by `tests/desktop_update_vectors.py`).

**The file:** at most 2,097,152 bytes, three parts joined by one LF each, nothing before, between or after them:

1. `wc-update-v2`
2. the envelope: `{"chain":[{"list":L,"approval":A},...],"approval":A}`, with `A` = `{"body":...,"signed":...,"signature":...}`. `chain` is `[]` when empty, at most 500 links
3. the update list

**One spelling.** The envelope, the update list and each list of phones are JSON without spaces, with the fields in the order shown here and no others. An
optional field is there only when it says something (never `false`, `""` or `null`). A reader writes what it read again and refuses it when a byte differs; so
names twice, other escapes and bytes behind the end are out. `L`, `body` and the phones' keys are base64 with `=`; `signed` and `signature` are base64url
without `=`. No line breaks in them. Times are UTC in whole seconds, `2027-01-10T12:00:00Z`; days are `2027-01-31`.

**The update list:** `{"v":2,"product","channel","serial","version","issued","expires","too_old_after"?,"paused"?,"paused_below"?,"package":{"name","size","sha256"}}`

| Field | Rule |
|:--|:--|
| `product` | equal to the reader's own, letter for letter. **The thin client's is always `thinclient`**; a Windows client's comes from `config.json` and may not be that, in any spelling |
| `channel` | equal to the reader's own: `stable`, or `trial` for trial builds |
| `serial` | whole number above 0, the clock's seconds (Unix time). Never below the highest this reader has taken; the same one again is fine. At most 86,400 above the time of the approval |
| `version`, `paused_below` | 2 to 4 numbers of up to 5 digits with dots, no zero in front (`1.2.3`); compared by number, missing ones are 0 |
| `issued`, `expires` | `expires` after `issued` |
| `too_old_after` | a day; after it versions older than `version` stop |
| `paused` | `true`: every version is paused |
| `package` | `name`: `[a-z0-9][a-z0-9._-]{0,80}` and the product's own ending (Windows: `.zip`); `size` above 0 and at most the product's own limit (Windows: 1 GiB); `sha256`: 64 small hex digits |

A reader that cannot carry out `too_old_after`, `paused` or `paused_below` refuses a list that has it (`list_invalid`): the administrator approved it.

**A list of phones:** `{"v":1,"product","channel","serial","prev"?,"phones":[...]}`. `phones`: 1 to 20 P-256 public keys (SubjectPublicKeyInfo, DER, uncompressed point), sorted by
their base64 text as bytes, none twice. `prev`: the SHA-256 (hex) of the exact bytes of the list before it; only the first list has none, and that one is in the
reader's own settings (`trusted_phones`), never in `chain`. **Each product and channel has its own lists of phones,** so a phone counts for the thin client only after an
approval of its own.

**The chain.** The reader starts from the newest list of phones it knows. For each link in order: `serial` not above the known one's: skip it. Otherwise `prev` must
be the known list's SHA-256, product and channel the reader's own, and a phone of the known list must have approved it; then it is the known one. The
reader keeps the newest for good, also when the update list after it is refused, and never goes back.

**The approval.** What the phone app sends for a settings change (`custom_hr.presence_rules`):

- `signature`: ECDSA P-256 with SHA-256 over the 21 bytes `unformat-decision-v1` + LF, then the decoded `signed`. DER, or r and s side by side in 64 bytes.
  The key is one of the trusted phones'. Checked first; nothing else is read before it holds.
- `signed`, at most 8,192 bytes decoded: a JSON object with `user` (not empty), `method` = `erpnext_drive_integrations.custom_hr.api.admin_setting_set`, `request_id`,
  `body_sha256` (hex, of the decoded `body`), `signed_at` (ISO 8601 with a zone), and perhaps `clock_offset_s` (a number of seconds, at most 86,400 either way; missing or `null` is 0).
  The time of the approval is `signed_at` + `clock_offset_s`.
- `body`, at most 32,768 bytes decoded: a JSON object with `page` = `desktop_updates`, `key` = `release` for an update list or `phones` for a list of phones, `computer_request` (not
  empty), `request_id` (not empty, the same as in `signed`) and `value`.
- Both objects are written by the phone app, so spaces and the order are free; but valid UTF-8, no name twice, no object or array inside, nothing
  behind the end. Unknown names are allowed.
- **`value` is the text the phone showed, and equals the text the reader makes itself,** byte for byte, lines joined by LF:

| `release` | `phones` |
|:--|:--|
| `<product> <version>` | `Phones that approve updates of <product>` |
| `Code <code of package.sha256>` | `Channel <channel>` |
| `Channel <channel>` | `Phone <code of the SHA-256 of the key's DER>`, one line for each, in the list's order |
| `Pause: none`, or `every version`, or `every version older than <paused_below>`, or `every version, and later still every version older than <paused_below>` | `List <SHA-256 of the list's bytes, hex>` |
| `Older versions stop after <too_old_after>`, only when there is one | |
| `List <SHA-256 of the list's bytes, hex>` | |

  A code is the first 80 bits of a SHA-256 in Crockford's base32 (`0123456789ABCDEFGHJKMNPQRSTVWXYZ`), four groups of four with `-`.
  **One approval never covers both products:** the product is in the first line and in the hash of the last one.

**Dates.** `now` is the reader's clock. Refused: an approval or `issued` more than 24 hours ahead; `now` after `expires`; `now` more than 60 days (5,184,000 seconds) after the approval. For a
link of the chain only the first counts, and its serial's limit: a list of phones does not run out.

**Refusals.** The reader changes nothing (but keeps the newer phones) and writes a code to its log:

| Code | When |
|:--|:--|
| `list_too_large`, `list_damaged` | the size; the first line, the envelope's or the list's spelling, another `v` |
| `chain_broken` | a list of phones: its spelling, `prev`, product, channel, keys, or over 500 links |
| `list_product`, `list_channel`, `list_invalid` | for another product, another channel; any other rule of a field, a serial too far ahead of the approval |
| `approval_unknown` | no trusted phone's signature |
| `approval_other` | signed for something else: `method`, `user`, `body_sha256`, `page`, `key`, `computer_request`, `request_id`, `value` |
| `approval_damaged`, `approval_clock` | base64, sizes, JSON, `signed_at`; `clock_offset_s` |
| `list_not_yet`, `list_expired`, `list_serial` | the dates; a serial below the highest taken |

**A new beginning.** When all phones are lost, the ERP makes a list without `prev`, with a higher serial (`desktop_updates.api.restart_phones`). It is never in `chain`, and a
reader takes it from its own settings only. A reader compares the serial of the list in its settings with the one it has kept, and the higher one counts. So on a Windows
PC the new setup file, started over the old version, is the visit; before it, the PC refuses every later update list (`approval_unknown`, `chain_broken`) and changes nothing.

**Not on a thin client.** Once a thin client has its first list (signed setting `update.phone_approval`, mode `key-and-phone`), it keeps that on the PC, and no settings file switches it off or
replaces the first list, also not one with a higher serial: else whoever holds the settings key could swap the phones. After all phones are lost, each thin client needs a visit with a fresh stick.

**The rest, for the Windows client**

- There is no Ed25519 key and no `pack keygen`. The build prints the package's code; the person compares it with the phone.
- ERP: `desktop_updates`: a build's `release-<version>.json` is added, an administrator whose phone counts starts the approval on the computer (P364's way)
  and confirms on their key phone; only then the server writes the file for the update server
  (`desktop_updates.service.write_published`, off without `desktop_updates_folder`); there is no guest call. The signed reason is always `Approval of updates`. Each product has its own builds, phones and list there (`desktop_updates/products.py`);
  the thin client's package is `latest.json`, at most 65,536 bytes, its list `latest.list` beside it, never with
  `too_old_after`, `paused` or `paused_below`; it is off until the owner decides that its image checks the approval. Trial builds have a
  throw-away test phone (`update/cmd/testphone`).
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

Who may help, checked at every step and every 20 seconds of a view: `work`: everyone above the person by `Employee.reports_to`, up the line (a loop or a switched-off
account ends the walk), none: the administrators; `computer`: administrators. A paused administrator does not count. Never the person themselves.

Calls (`support_help/api.py`, POST unless named, the ERP session of the Desk; refusals `{ok: false, code}`):

| Call | Who | In | Out |
|---|---|---|---|
| `ask` | the person, on a proven thin client or Windows client | `kind` | `{ok, id}`; `already`, `device_unknown`, `nobody`, `too_many` |
| `cancel`, `keep_waiting`, `end` | the person | `id` | `{ok}` |
| `mine` GET | the person | - | `{request: {id, kind, state, helper, asked_at, reason} or null}` |
| `list` GET | a helper | - | `{requests: [{id, name, kind, state}]}`, only those this person may take, and those another took a moment ago (`taken_by_other`) |
| `take`, `drop`, `end` | a helper | `id` | `take`: `{ok}` or `taken_by_other`, `not_allowed`; `drop`: back to `waiting` |
| `viewer` | the helper, after Allow | `id` | `{ok, url, ticket}`: the relay's address on this site and a ticket good once, for 30 seconds |
| `may_show` | the person's Desk, before it draws a page | `id`, `app`, `route` | `{ok, show: true or false}`; anything unsure is false |

`ask` binds the request to the device whose proof the ERP holds for this session (sections 13 and 14), never to one the page names.
`may_show` answers with the **helper's** own rights: an ERP list, form, report or page they could open. Mail, chat, Drive, the web windows, the editor, pay pages without
payroll rights and everything unknown are always false.

**Device and ERP.** The gate (thin client) or the node (Windows client) believes no page. The Desk only names the view's `id`; the device asks the ERP itself, as
section 15 describes the road (same site, TLS, no cookie, no redirects, 10 seconds, the key of section 13 or 14). Without that key: no view.
Module `support_help/device_api.py`:
- `view` `{machine_key, name, view, signature}`. Signed: five lines joined by `\n`: `tc-support-view-v1` or `wc-support-view-v1`, the site, `machine_key`, `name`, `view`.
  In `message`: `{ok: true, allowed, state, helper, kind, until, secret_sha256, challenge}` or `{ok: false, code}` with section 15's codes. Only for this device's
  own view. `challenge` is fresh at each answer, good once, for 60 seconds.
- `answer` `{machine_key, name, view, challenge, answer, signature}`. Signed: seven lines: `tc-support-answer-v1` or `wc-support-answer-v1`, the site, `machine_key`, `name`,
  `view`, `challenge`, `answer`. `answer`: `allow`, `decline`, `no_answer`, or `ended:<reason>`. `{ok: true}` or a code; a used or old challenge is `bad_proof`.

**Order.** 1 the person asks. 2 A helper takes it; the ERP makes the one-time secret (32 random bytes, hex; it keeps the SHA-256 for the device). 3 The person's Desk sees
`taken` and hands the id over: thin client `support-open` on the consent channel, Windows client `desktopClient.support.open(id)`. 4 The device asks `view`. 5 The question
is drawn by the thin client's own extension or the Windows client's own window, **never by the Desk's page**, with the ERP's helper name; only a real click counts; 30 seconds. 6 The device sends
`answer`. 7 Only then the ERP gives the relay the secret and the helper a ticket. 8 The relay dials the device. The device asks `view` every 20 seconds; `allowed: false` ends the
view at once, no usable answer ends it 50 seconds after the last yes. 60 minutes at most.

**The relay** (`integrations/support-relay/`, Go, one small container): a node of the private network with the tag `tag:support-relay`. The policy opens TCP 5900 of `tag:thinclient` and
`tag:desktopclient` to this tag only. The helper's Desk connects by WebSocket to the `url` the ERP gives, used exactly as it is: `/support-relay/<id>/<attempt>-<ticket's hash>-<the ERP's signature>`, on the site's own address or on the relay's own name (`cloud_support_relay.host`, so that a helper at a thin client gets the picture through the gate). An unsigned address is refused. Origin checked (the Desk's only), with the ticket in the first message, never in the
address. The relay asks the ERP (`support_help/relay_api.py`, `redeem` and `still`, a secret from its environment) which device it is, dials that node by name, checks
its tag, and writes one line, `support-v1 <view> <secret>\n`, before the picture's protocol (RFB, no password). After the protocol's opening it passes `SetPixelFormat`, `SetEncodings` and `FramebufferUpdateRequest` from the viewer and
drops `KeyEvent`, `PointerEvent`, `ClientCutText`; an unknown message ends the view, because its length is not known. The device filters the same way again, and rewrites
`SetEncodings` to uncompressed pictures, so that it can paint the boxes. The port is 5900 on both clients: from this version on the thin client's `tailnet.vnc_port` is fixed at it. It keeps no picture and logs no content.
The device accepts a connection only from a node with this tag, only while an allowed view is open, the secret once, compared by its SHA-256 in constant time.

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
- A view's id is 32 lower-case hex; a challenge and the one-time secret are 64 lower-case hex. `secret_sha256` is over the secret's text as the relay sends it, not over the bytes it stands for.
- `until` is in seconds since 1970, 0 before the Allow; `seconds` is the time left, for a device whose clock is wrong; the device ends at the earlier of `seconds` and its own 60 minutes.
- `answer_seconds` (10 to 120, the ERP's setting `support_help_answer_seconds`): how long the person has for the question, on both devices. Without a usable number the device takes its own setting.
- After the ERP took an Allow the device asks `view` again at once, so that the Desk hears `allowed` without waiting for the next look.
- Both sides speak RFB 3.8, security type None. Pictures: Raw on the thin client; Raw or ZRLE on the Windows client, whose node paints the boxes before it packs. The relay passes both.
- **What is covered** goes from the device to the relay in the protocol's `ServerCutText`: exactly `support-covered-v1 all`, `support-covered-v1 part` or `support-covered-v1 none`, before the first picture it is about.
  The relay takes it out, tells the helper's Desk `{"covered": ...}`, and passes no `ServerCutText` on, whatever it says.
- **Asked again.** After `no_answer` the helper may ask again: the same id with a new secret and a new challenge. So a device takes `support-open` for an id it has had before, and asks the person anew.
- **Who reports an end.** The ERP takes `ended:` with any reason of this section; the first one it has stands. The thin client's gate reports the ends it decides itself: `ended_person` (End now), `time_limit`, `lost`; nothing after
  the ERP's no. For `support-close` the Desk tells the ERP and the gate answers `support-ended {reason: "ended_person"}`; the Windows client's node asks `view` first and reports `lost` when the ERP has no reason yet. A broken connection is noticed by the relay too, which tells the ERP.
- Another helper's name in the middle of a view ends it (`not_allowed`). `secret_sha256` is the same from the question to the end of a view: the ERP makes a new secret only when a helper takes or asks
  again. So another hash, during the question or the view, is another helper or another attempt and ends the running one; an empty hash alone ends nothing.
- When the Desk's page goes away (another document, a closed tab, a lost connection to it), the device covers everything at once and ends the view.

**Who sees "Get help".** Only where the device can be viewed: a thin client whose `tc-info` lists `support` in `can`, or a Windows client whose `desktopClient.can` has it. An older image and a plain browser do not
show it. Taking a request and seeing the picture needs neither: every helper's Desk has that.

**Record.** Who asked, who took it, the answers, start, end and reason, in the ERP; the device keeps its own lines as before. No picture and no page name is kept.

## 18. The Desk's fixed place for messages

One place in the top bar, `#ph-notice`, beside `#ph-status`; no switch turns it off. It shows the newest message with its button, `+N` for more, and a click opens the list. Only messages without a number of
their own. The Desk has one function, `notices.put({key, text, actions, stay})` and `notices.drop(key)`; `stay` is `act` (until acted on or dropped), `seen` (until opened or closed) or
`short` (6 seconds). The same `key` replaces. Every `#ph-saved` message goes through it. The Windows client's `notify` has one more `kind`: `help` ("Someone is seeking help.").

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
- **In the webmail.** The mail's frame posts `{source: "cloud-session", type: "file-request", id, call: "state"|"ask", message_id, link, confirmed}` to the Desk's page, which relays it to `file_links.file_requests.state` or `.ask` and answers
  `{source: "cloud-desk", type: "file-request", id, state}`: `not_a_file_link`, `not_asked`, `asked`, `received`, `ended`, or null when it failed. Only from the webmail's own frame and origin. The guide: `docs/guides/file-requests.md`.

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
