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
- `{"t":"config","v":1,"proxy_password","helper_token","control_url","state_dir","hosts":[...],"device_name","downloads_dir","approval_url","support_admins":[...],"support_consent_seconds","support_session_minutes"}`
  first, once. Both secrets are new at each start, 32 characters or more. `support_admins` holds sign-in names exactly as
  the control server gives them (empty: only devices tagged `tag:admin` may view); the two support limits are optional
  (defaults 30 s and 60 min, ranges 10-120 s and 5-480 min).
- `{"t":"window","hwnd":"<decimal>","visible":true|false}` when the window is made, put away or shown.
- `{"t":"support_answer","id","allow":true|false}`, `{"t":"support_end","id"}`
- `{"t":"signed_out"}` ends support viewing and forgets the LocalSend person.

Node to app:
- `{"t":"state","state":"starting"|"needs_approval"|"connected"|"lost"|"failed","code":"<approval code or error code>"}`
- `{"t":"ports","proxy":N,"helper":N}` once both listen (127.0.0.1 only). When the node ends, the app stops using both.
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
`verified` and `full_name` are only ever set for thin clients; a Windows client's peer is listed without them, because any
program of that PC's user can claim a name. The person's own full name is sent to thin clients only.

## 3. App and Desk: `window.desktopClient`

Set by the app before any page script, in the top frame of the Desk's own origin only, frozen:

- `version`: like `"v0.1"`
- `helper()`: `{base:"http://127.0.0.1:N", token}` or `null` while the node is not connected
- `notify(kind, count)`: `kind` is `approval`, `mail`, `chat` or `task`. The app owns the texts and shows one only while
  the window is put away; it shows nothing for a `count` that did not grow
- `unsaved(names)`: the apps with unsaved work (`[]` when none), for the question on Quit
- `keepOffline(inbox, tasks)`: the last-read lists, already without pay and amounts, kept in the app's memory only; each
  is at most 50 of `{title, detail}`, strings of up to 200 characters; two empty lists clear the copy
- `signedOut()`: the person signed out; the app clears the offline copy and the notification counts and tells the node. It
  may be called more than once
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
`support-ask`, `support-bar`, `unsaved`. `support-ask` and
`support-bar` read `name` (the question also has an `id`, which the bridge adds to the answer by itself); `no-bluetooth` reads the codes `off` and `none`; `too-old` reads `working` and `failed`. The page
`download` (the strip at the bottom) reads `saved` and `failed` and has the actions `open_file` and `show_file`. If the engine itself cannot start, the app shows Windows' own message box.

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
- `update-status.json` at the top: the running version, the last good check and the reason of the last failure.
- `chromium_min` in `app/cef.lock.json`: a release with an older engine is refused. A trial build (`-Trial`) has its own
  channel `trial` and file names, and never mixes with the release.
- `too_old_after` (a date) in the signed update list stops an old version: the app shows `too-old`.
- Autostart: `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, `wc.exe --autostart`, which starts minimised.

## 6. Rules for everyone

No administrator rights. No key hook and no Keyboard Lock. No remote debugging in a release build. No secret, host name
or person in a log. One exception, as on the thin client: the support record (who asked, when, the answer) is a separate
file in the Windows user's own folder, `support-record.jsonl`, at most 1000 lines, written by the node. No text on a screen that is not in the agreed table.
