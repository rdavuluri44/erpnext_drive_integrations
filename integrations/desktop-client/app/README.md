# The Windows client's window

Written with AI assistance (Claude). **Being built (P198, fourth build). Nothing here is released or signed.** The agreed
behaviour is in [the guide](../../../docs/guides/desktop-client.md); how the parts talk to each other is in
[CONTRACT.md](../CONTRACT.md), Electron's part in its section 21.

`wc.exe` is Electron under our name and icon, **with Chromium's sandbox on for every page**. It shows the Desk full screen, runs as
the signed-in person and needs no administrator rights and no other program on the PC. Our code is plain JavaScript in `src/`,
packed into `resources\app.asar`; there is no npm package in it and nothing to compile. Only two stand-ins of the tests are C++ (`tests/e2e/node.cc`, `update.cc`; built with `-Checks`).

## Pinned version

`electron.lock.json`: Electron 45.8.2 (MIT) with Chromium 156.0.8078.159 and Node 24.24.0; address, size and SHA-256 of the
publisher's list. Checked on 26 December 2026: the newest stable 45.x, none of its published advisories open for it. To change it, put in the new
version, size and checksum and let the checks run; `chromium_min` is the oldest engine that a release may have.

## Build

On GitHub: `.github/workflows/desktop-client.yml` builds it, runs all checks and keeps the package for five days. On a
Windows PC with Python and Node.js:

    tools\build.ps1 -Work C:\a\folder [-Version 1.2.3] [-Name "Our client"] [-Icons a16.png,a256.png] [-Config config.json]

It runs the unit tests, checks Electron against its checksum and writes `<Work>\package` (`tools/package.py`): `electron.exe` as
`wc.exe` with name, version and icon; Electron's switches (fuses) set, so that the program takes no other app, no Node options and no
debugger, and runs only the `app.asar` whose checksum stands in `wc.exe`; the pages; the licences. The name and icon that Windows shows come from
`-Name` and `-Icons` (default: `branding/unformat`): replace them, and the pages' logo, before you ship it as your own.

`tools\notices.ps1` (run by `update\build.ps1`) adds the licences of Go and of every module really built into the node
and the updater, and stops the release when a notice, Electron's, Chromium's or ours, is missing.

## Settings

`config.json` beside the program, written when the package is built for a deployment. Start from `config.example.json`.
Missing or not valid: the page "not set up" and nothing else; the log says which rule failed, never the value.

| Setting | Default | Allowed |
|:--|:--|:--|
| `desk` | none, needed | the Desk's address, `https` (`http` only on this PC, for tests) |
| `sites` | the Desk's own | other sites that may load, each `https://name` or `https://name:port`, without a path |
| `sign_in_site` | empty: the page "no Bluetooth" never comes; the build of a release needs it | the site where people sign in with their phone, `https://name`; its name and port must be in `hosts`; it may load without being in `sites` |
| `control_url` | empty: no private network | the control server, `https` |
| `approval_url` | none; needed with `control_url` | the full address of the ERP's call for a waiting PC, on the Desk's own origin |
| `hosts` | none; needed with `control_url` | `name:port=100.x.y.z:port`, the Desk's name among them: these go through the node only, never directly. The sign-in host points to the Windows clients' own sign-in gate, not to the ERP's node: `<sign-in host>:443=<desktop gate's private address>:443` (`integrations/authentik/browser-block/README.md`) |
| `chat_site` | empty: no calls | the site of Chat, `https://name`, one of `sites`, not the Desk's own and not `sign_in_site`; only with `call_server` |
| `call_server` | empty: no calls | `100.x.y.z:port`, the call server on the private network; only with `chat_site`, and with `control_url` |
| `offline_hours` | 12 | 0 (off) to 12: how long the last copy may be shown without a connection |
| `support_admins` | none | no longer used: the ERP says who may view (CONTRACT.md, section 13); an older config with it is still accepted |
| `support_consent_seconds` | 30 | 10 to 120: how long the question waits for an answer |
| `support_session_minutes` | 60 | 5 to 60 |
| `product` | empty | Windows' app id; the updater's setting too |
| `name` | empty | the program's name beside the clock; the updater's setting too |

Other names are left alone: the updater has its settings in the same file.

`wc.exe --autostart` starts put away. It takes no other argument: with any other one (`--remote-debugging-port`, `--no-sandbox`,
an address) it ends at once with 4 and a line in the log. Other exit codes: 0 ended by the person, by Windows or because another
copy runs; 3 the engine did not start (a message box says so).

Its files are in `data\` of the product's folder (`%LOCALAPPDATA%\wc\data` when it was not installed): the engine's
`browser`, `node`, `drop` (always emptied, see Files), and `app.log` (1 MB, the one before is kept). The log never holds an address, not
even a site's name (only "desk", "own site 2", "outside"), a password, a key, a person or a page's text.

## The sources

| File | What |
|:--|:--|
| `src/core.js`, `src/web.js` | every rule, without Electron: what may load, whose key it is, who may use the camera, what the pages may say, the list of websites and their filter |
| `src/main.js` | what is settled before the first window: arguments, folders, settings, the engine's switches, one copy only |
| `src/app.js` | the window, the Desk, our pages, the icon beside the clock, calls, help, updates, the end |
| `src/files.js`, `src/outside.js` | files without the disk; the outside websites |
| `src/node.js`, `src/win.js` | the node's process; what is asked of Windows' own programs, and the log |
| `src/preload-*.js` | what runs in the pages before their own scripts, in a world of its own |
| `pages/` | [our own pages](pages/README.md) |

## How it works

- **Window.** Full screen on the monitor with the pointer; a row with Close only. Close puts it away: minimised, with an icon
  beside the clock (Open, Quit). The taskbar, the icon, a notification or a second start bring it back. It ends by Quit, by an update or with Windows.
- **Keys** (`route`). The window sees a key only when Windows gives it to our window: no keyboard hook, no global shortcut, and a test looks for one.

  | Key | Goes to |
  |:--|:--|
  | Ctrl and the key above Tab, with Shift too (by its place, whatever is printed on it) | the Desk, event `key`: `app-next`, `app-previous` |
  | Ctrl+Tab, Ctrl+Shift+Tab | the Desk: `tab-next`, `tab-previous`; while outside websites are in front, their tabs |
  | Alt+Space | the Desk: `commands`; Windows' menu of the window never opens |
  | Alt+Home | the Desk: `home`; from another page, the Desk's address is loaded |
  | Alt+F4, F5, Ctrl+R, Ctrl+F5, Shift+F5, Ctrl+Shift+R, Ctrl+N, a keyboard's own reload key | nobody |
  | Ctrl+P, Ctrl+F, Ctrl and + - 0 | the page; when it leaves them alone, Windows' print window, our find bar, the size |
  | every other key | the page only |

  A key of the Desk's reaches no page. Held down, app and tab keys go on; `commands` and `home` come once. While one of our own pages is in front they do nothing.
- **What is typed right after such a key** (`KeyHold`). Until the Desk's own part has the keyboard, 1.5 seconds at most, no page hears a key: letters go to
  the command box in order, everything else does nothing. Ctrl, Alt and Shift pass. Not held: what an input method (Chinese, Japanese) composes.
- **One window** (`newWindow`, `linkTaken`, `linkOf`). No page gets a window. Where a new window's address goes, and a link that would take the Desk's place or
  lead an app's frame to another of our sites:

  | Address | Goes to |
  |:--|:--|
  | `/desk/...` or `/insights...` on the Desk's own origin (`/app/...` counts as `/desk/...`; also inside `?open=` and `#open:`) | event `open-link` `{path}` |
  | `/received-file?id=` and 20 to 140 letters, digits, `-` or `_`, on the Desk's own origin | asked first: a file goes into Drive; else (in the archive, ended) event `open-link` `{path}` |
  | another of `sites` | event `open-link` `{site, path}` |
  | the Desk's page itself | nowhere: it is there |
  | anything else on the Desk's origin, and `blob:` | the Desk as a file, when a file comes; a page is dropped and logged |
  | another website | the Desk, event `web` `{type: "blocked", host}`, only by the person's own click; never this PC's browser |
  | none (`window.open()`) | refused, but see below |

  The Desk's page is never loaded again for a link, so unsaved work stays. Left alone: the steps of signing in and out, forms, a reload the Desk asks for itself.
  While nobody is signed in a new window's address loads in the window. One click or key asks for at most one outside address, within 5 seconds.
- **Printing** opens Windows' print window, without a preview. What the business system writes into "a new window", or opens at `/printview`, is a frame nobody sees, and that is printed.
- **Files** (`src/files.js`). Nothing is written to the PC. A server's answer that is a file is read through the engine's own developer interface, from inside this
  program, into memory (500 MB at most), and the download is ended before it begins; a file a page makes itself is read in the page; what the engine still takes for a
  download (Save in the PDF reader, Alt and a click) is ended and asked again into memory. The few bytes that leaves behind are in `data\drop`, emptied at once. The Desk gets
  the event `download` `{name, from, blob}` (`from`: site and path, without the part after `?`) and stores it in Drive. Only from `desk`, `sites` and `sign_in_site` (`mayDownload`).
  Types that make Explorer ask a server (`reachesOut`: lnk, url, scf, library-ms, theme and their like) are refused, `{name, blocked: true}`. A sign-out drops every file on its way.
  A file received by LocalSend goes from the node to the Desk's page; the app has no part in it.
- **Outside websites** (`src/outside.js`, `src/web.js`; CONTRACT.md 16). In the same window below the Desk's bar, one tab for each site, in our own row. They have a session of their own in memory, wiped at the
  sign-out, no bridge and none of our sites. Their only way out is a filter in this program: it takes https to listed hosts only, looks the name up itself and refuses every
  address on this PC or a private network. The list comes from the Desk; `web_never.json` in the package wins over it, and without that file nothing opens.
  Not ticked: no download (the server's file is answered away before the engine sees it, and the page loses the right to save), no upload (the window to
  choose a file never opens, dropped and pasted files do not arrive; `carried` stops a named file in what a page sends and tells the Desk, and stops bare bytes, such as page statistics, without a word). A PDF is a file here. No printing, whatever is ticked: every page and every window it opens is sandboxed without `allow-modals` (`SANDBOX` in `src/web.js`), so the engine itself refuses; `alert` and `confirm` are ours instead: the site's host as the title, three at most until the person clicks in the page, and none (`confirm` says no) while the window is put away, the site is not in front or a page of ours is. Never the screen's picture. No service worker, because it could answer without that sandbox. An opened window has its opener's limits, and waits until its file questions are watched. Ticked: a file goes to the Desk as `web` `{type: "download"}`; for an upload the page
  gets what the Desk gives from Drive, for up to 10 minutes before or after its question, never a file of the PC. While nothing was given, its upload box does nothing.
  `web.open` answers `{ok: true}` or `{ok: false, code}`: `not_listed`, `never_allowed`; `web.give`: `no_file`, `upload_off` (no open site may upload), `failed` (the page did not take it within a minute). When the watch over the file questions ends, the page closes. A page that a site opens on a listed address stands over it in its tab.
- **Help** (CONTRACT.md 17). The question and the strip are pages of ours, above everything a page can draw, also when a page fills the screen. Allow counts only after the question
  has been in front for a second. The Desk names what must be covered; the app moves those boxes to where the Desk stands in the window, covers everything while a page of ours, the find bar or an outside website
  is in front, and covers everything again when the Desk moves. When the Desk's page goes away (another document, closed, crashed, no answer for 30 seconds),
  the picture is covered at once and the node gets `support_close` (`pageGone`, `DeskWatch`); a download or a new address in the same page only covers until it is clear that the page stays, and so do 2 seconds without an answer.
  The strip then says that the helper can't see the page. Without the strip on the screen the node sends nothing.
- **The sign-in service learns which program asks** (`clientCookie`): the cookie `unformat_client=desktop`, for `sign_in_site`'s host only, set before the first page and again whenever it goes. It chooses
  the text of a refusal and decides nothing. The outside websites' session never has it.
- **Own sites** (`decide`). Only `desk` and `sites` load. **Scripts, pictures and connections from elsewhere are not blocked** in them: that is for each site's own content security policy.
- **Bridge** (`src/preload-desk.js`). `window.desktopClient` exists only in the top page of the Desk's own origin, `window.wcPage` only in our own pages. The page's process is not
  trusted: `src/app.js` checks again who speaks, `parseDeskCall` and `parsePageCall` check every value. **Every page of the ERP's own origin can reach the Desk's powers**
  through `top.desktopClient`: a script hole anywhere in the ERP gives all of them, and no more than the list in `../CONTRACT.md`, section 3.
- **Private network** (`src/node.js`, `ProxyRule`). The node's secrets are new at each start and go to it on stdin; it ends with the app. While it is absent its hosts fail; they never go another
  way, and their names are never looked up outside. It is started again after 1, 2, 5, 15, 30, then 60 seconds.
- **What stays on the disk.** The Desk's session keeps no copy of what pages load (`cache: false`), only what they store themselves, so that a sign-in lasts over a restart. A sign-out deletes that
  (`leaves`, `settle`, `wipe` in `src/app.js`): not at once, because the server's sign-out still needs its cookies, but 3 seconds after the page that follows has loaded, when nothing can be reached, or before
  the Desk comes again. Cookies set after the Desk was left belong to the next sign-in and stay, and so do the three in `KEPT_COOKIES`, which hold nobody's data. `data\signed-out` marks a sign-out until
  somebody is in the Desk again, or longer when the wipe did not finish; it is on the disk before anything goes on. Somebody who comes back without a sign-out keeps everything only when the ERP's sign-in is the same one
  or names the same user (its cookies `sid` and `user_id`, compared in memory); else, also when that is not known after a restart, it is wiped and the Desk loads again. The sign-in page is not loaded again once somebody has clicked or typed in it, or while Windows asks for a passkey. A start that finds it deletes the whole folder before the engine opens it (`clearLeft` in `src/win.js`).
- **Last copy** (`OfflineCopy`). In memory only; gone after `offline_hours` (sleep counts), at sign-out and at the end.
- **Notifications.** Only while put away and only the agreed texts, from the icon beside the clock. They name nobody.
- **No Bluetooth** (`atSignIn`). The page comes only over `sign_in_site`; whether Bluetooth is on is asked of Windows every few seconds there. When Windows does not say, nothing is shown.
- **Calls.** In every frame whose real origin is `chat_site` `RTCPeerConnection` gets the node's relay and nothing else, also later and after the node started again. `chat_site` gets camera and microphone
  without a question; for the screen our own page comes each time, without our own window in it. Every other site of ours is refused. No sound of the PC is shared.
- **A sign-out** ends the calls (the node takes a new password at once), empties Chat's frame (if it is still there after 2 seconds, the Desk loads again), drops files and outside websites. For 5 seconds, longer
  while Chat has not gone, no link opens and no page may ask to stay.
- **Paused** and **too old**: our page instead of the Desk. Read at the start, every 15 minutes and after each look for an update. A pause waits for unsaved work, 30 minutes at most (`PauseWait`); an update
  while paused installs by itself, once for each good look of the updater.
- **Refused without a question:** camera, microphone and screen outside Chat, location, notifications of pages, client certificates, password boxes of sites, wrong certificates.
- **Variables left in the person's environment** (`weakensUs`, `SSLKEYLOGFILE` among them) are cleared first, and the node inherits none of them. This stops a setting somebody left behind, not a
  program that runs as the same person.

- **The first start after CEF** begins with an empty `data\browser`, so people sign in once more. CEF's `data\profile` is deleted when the Desk itself has loaded after a sign-in, not at the sign-in page: until then the version before is the way back.

### Lessons worth keeping

- A new page area answers its developer interface only once it has a page: load `about:blank` first, then arm it, then the site.
- A download that is ended the ordinary way still leaves its first bytes on the disk. Take the answer before the engine does.
- `dns-prefetch` asks for names although a proxy is set: `host-resolver-rules` stops it.
- Electron has no protection against pages that call this PC or the private network: the filter does that.
- Alt+Space comes as `system-context-menu`, not as a key.

## Tests

- **Unit tests** (`tests/unit`): every rule, the filter with real connections, the node's process with a stand-in. `node --test "tests/unit/*.test.js"`, no window.
- **The pages** (`pages/tests`), in a browser without a window.
- **End to end** (`tests/e2e/check.py`): the real window, keys and mouse against TLS sites, a proxy and a stand-in node on the same machine, in parts that run side by side. For the build machine only: it
  trusts a test certificate and uses the mouse. The parts run a second package with `tests/e2e/checks.js` in it, a line into the running app; the part `window` also starts the package as it is, and a changed one.
  `package.py` refuses a package with that file. The part `node` uses the real `wc-node.exe` on Tailscale's test network, all on this computer.
- **The full package** (`tests/e2e/package.ps1`), there too: installed as an ordinary user, started, updated, paused, brought back and removed.
- **By hand:** a call with a real camera, a real call server and Element Call, phone sign-in, a real printer, Windows' own keys, two monitors, how a notification looks, the real node with a real control server.
