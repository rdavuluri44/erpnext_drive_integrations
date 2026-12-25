# The Windows client's window

Written with AI assistance (Claude). **Being built (P198, step 1). Nothing here is released or signed.** The agreed
behaviour is in [the guide](../../../docs/guides/desktop-client.md); how the parts talk to each other is in
[CONTRACT.md](../CONTRACT.md).

`wc.exe` shows the Desk full screen on CEF (Chromium) in Chrome style, **with Chromium's sandbox on**. It runs as the
signed-in person, needs no administrator rights and no other program on the PC (the C++ runtime is linked in).

`wc.exe` is CEF's own `bootstrap.exe` with our name and icon: it holds the sandbox. Our code is `wc.dll` beside it.

## Before a release

**Chromium 156.0.8078.149 is behind.** Chrome's 156.0.8078.159 fixes CVE-2026-155242 (critical). No release before CEF
has a build with that fix: change `cef.lock.json` and let the checks run.

## Pinned versions

| What | Version | Licence |
|:--|:--|:--|
| CEF, extended stable, "minimal" package | 156.0.35 (`cef.lock.json`: address, size, SHA-1 of the publisher, SHA-256) | BSD-3-Clause |
| Chromium in it | 156.0.8078.149 | BSD-3-Clause and others (`licences\CEF-CREDITS.html` in the package) |

## Build

On GitHub: `.github/workflows/desktop-client.yml` builds it, runs all checks and keeps the package for five days. On a
Windows PC with Visual Studio's C++ tools, CMake, Ninja and Python:

    tools\build.ps1 -Work C:\an\empty\folder [-Version 1.2.3] [-Name "Our client"] [-Icons a16.png,a256.png] [-Config config.json]

It checks CEF against its checksums, runs the unit tests and writes `<Work>\package`. The name and icon that Windows shows
come from `-Name` and `-Icons` (default: `branding/unformat`): replace them, and the pages' logo, before you ship it as
your own.

`tools\notices.ps1` (run by `update\build.ps1`) adds the licences of Go and of every module really built into the node
and the updater, and stops the release when a notice, CEF's, Chromium's or ours, is missing.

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
| `hosts` | none; needed with `control_url` | `name:port=100.x.y.z:port`, the Desk's name among them: these go through the node only, never directly |
| `chat_site` | empty: no calls | the site of Chat, `https://name`, one of `sites`, not the Desk's own and not `sign_in_site`; only with `call_server` |
| `call_server` | empty: no calls | `100.x.y.z:port`, the call server on the private network; only with `chat_site`, and with `control_url` |
| `offline_hours` | 12 | 0 (off) to 12: how long the last copy may be shown without a connection |
| `support_admins` | none | no longer used: the ERP says who may view (CONTRACT.md, section 13); an older config with it is still accepted |
| `support_consent_seconds` | 30 | 10 to 120: how long the question waits for an answer |
| `support_session_minutes` | 60 | 5 to 480 |
| `product` | empty | Windows' app id; the updater's setting too |
| `name` | empty | the program's name beside the clock; the updater's setting too |

Other names are left alone: the updater has its settings in the same file.

`wc.exe --autostart` starts put away. It takes no other argument, and none for the engine. Exit codes: 0 ended by the
person, by Windows or because another copy runs; 3 the engine did not start (Windows' message box says so).

Its files are in `data\` of the product's folder (`%LOCALAPPDATA%\wc\data` when it was not installed): the engine's
`profile`, `node`, and `app.log` (1 MB, the one before is kept). The log never holds an address, not even a site's name (only "desk", "own site 2", "outside"), a
password, a key, a person or a page's text.

## How it works

- **Window** (`src/app.cc`). Full screen on the monitor with the pointer; a strip with Close only. Close puts it
  away: minimised, with an icon beside the clock (Open, Quit). The taskbar, the icon, a notification or a second start
  bring it back. It ends by Quit, by an update or with Windows.
- **Keys** (`Route` in `src/core/core.cc`). The window sees a key only when Windows gives it to our window. There is no
  keyboard hook, and a test looks for one.

  | Key | Goes to |
  |:--|:--|
  | Ctrl and the key above Tab, with Shift too (by its scan code 0x29, whatever is printed on it) | the Desk, event `key`: `app-next`, `app-previous` |
  | Ctrl+Tab, Ctrl+Shift+Tab | the Desk: `tab-next`, `tab-previous` |
  | Alt+Space | the Desk: `commands`; Windows' menu of the window never opens |
  | Alt+Home | the Desk: `home`; from another page, the Desk's address is loaded |
  | Alt+F4, F5, Ctrl+R, Ctrl+F5, Shift+F5, Ctrl+Shift+R, Ctrl+N, a keyboard's own reload key | nobody, in every frame and in the print window; the menu of the right mouse button has no Reload |
  | Ctrl+PageDown, Ctrl+PageUp, Alt+PageDown, Alt+PageUp | the page that has the keyboard (the editor's sheets) |
  | Ctrl+T, W, S, Ctrl+Shift+N, F11, F12 and the browser's other commands | the page only |
  | Copy, paste, print, find, zoom | the page, then the engine |

  The first five rows are taken from the messages of our own page areas' windows (`App::TookKey`), before the engine: its print
  window and its picker lie in the same window and tell us nothing of their keys. Alt+Space would press the button that has the focus there.
  A key of the Desk's reaches no page as a key, so the Desk never gets it twice. Held down, app and tab keys go on; `commands`
  and `home` come once. While one of our own pages or the print window is in front they do nothing.
- **What is typed right after such a key** (`KeyHold`). The command box and the switcher's strip open a moment after the app took
  the key. Until the Desk's own part has the keyboard, 1.5 seconds at most, no page hears a key: letters are kept and go to the box
  in order, Enter, Tab, Escape and all others do nothing. After a key of the switcher letters do nothing either. The bridge
  sees by itself who has the keyboard (a text field in an open modal box of the Desk's page), so the Desk needs nothing for it.
  Ctrl, Alt and Shift pass. Not held: what an input method (Chinese, Japanese) composes.
- **One window** (`App::NewWindow`, `App::LinkTaken`, `LinkOf`). No page gets a window, a small video window neither. Where a new
  window's address goes, and a link that a person clicks and that would take the Desk's place or lead an app's frame to another of our sites:

  | Address | Goes to |
  |:--|:--|
  | `/desk/...` or `/insights...` on the Desk's own origin (the rule of `#open:`; `/app/...` counts as `/desk/...`; also inside `?open=` and `#open:` of the Desk's page) | event `open-link` `{path}` |
  | another of `sites` | event `open-link` `{site, path}`, `site` its origin (`https://files.example.com`) |
  | the Desk's page itself | nowhere: it is there |
  | anything else on the Desk's origin, and `blob:` | Downloads when a file comes; a page is dropped and logged |
  | another website | the person's own browser, only by their own click |
  | none (`window.open()`) | refused, but see below |

  The Desk's page is never loaded again for a link, so unsaved work stays.
  A click on such a link is handed over by `kLinkScript` in `src/bridge.cc`, as the engine asks about unsaved work before it tells the app of a link. Left alone: the steps of signing in and out
  (`LeavesDesk`), forms, a reload the Desk asks for itself. While nobody is signed in a new window's address loads in the window.
- **Printing from "a new window"** (`kWindowScript` in `src/bridge.cc`). The business system writes a report into an empty new
  window, or opens `/printview`. In frames of the Desk's own origin that window is a frame nobody sees, and the engine's print
  window opens with what is in it. For everything else `window.open` gives such a page a stand-in, so it does not ask for pop-ups.
- **Lock** (`desktopClient.lock()`): `LockWorkStation`; `{ok}` says whether Windows took it. `desktopClient.can` is `["lock","keys-1225"]`.
- **Own sites** (`Decide`). Only `desk` and `sites` load, in the page, a frame or a new window. Another web address opens
  in the person's own browser when they clicked it themselves; everything else is blocked and logged. Chromium counts a
  script's step up to 5 seconds after a click or key as the person's, and shows no more than that. So one click or key
  opens at most one address outside (the engine mostly sees to it itself; `OutsideRule` makes sure; clicks as Windows reports them to our window, keys as the engine
  shows them before the page). That one may still be chosen by a script within those 5 seconds.
- **No Bluetooth** (`AtSignIn`). The page comes only over `sign_in_site`. CEF tells nothing of a page's passkey request,
  and what the page's process says of it is not trusted, so a setting decides.
- **Bridge** (`src/bridge.cc`). `window.desktopClient` exists only in the top page of the Desk's own origin,
  `window.wcPage` only in our own pages. The page's process is not trusted: `src/client.cc` checks again which page speaks
  and `ParseDeskCall` / `ParsePageCall` check every value.
  **Every page of the ERP's own origin can reach the Desk's powers.** A frame there shares the Desk's origin, so its scripts can
  use `top.desktopClient`: the helper's password (LocalSend among it), the lock, the last copy, sign-out. No check here can tell them apart, so a script
  hole anywhere in the ERP gives all of these. They are no more than the list in `../CONTRACT.md`, section 3; pages of the other `sites` have none of it.
- **Private network** (`src/win/node.cc`, `ProxyRule`). Its secrets are new at each start and go to the node on stdin. It
  inherits only its pipes and ends with the app. While it is absent its hosts fail; they never go another way. The
  password answers only the node's own question. It is started again after 1, 2, 5, 15, 30, then 60 seconds.
- **Last copy** (`OfflineCopy`). In memory only; gone after `offline_hours` (sleep counts), at sign-out and at the end.
- **Notifications.** Only while put away and only the six agreed texts. They come from the icon beside the clock, so
  Windows needs no package and no shortcut for them.
  A click brings the window back and tells the Desk; when the window has left the Desk, it loads the Desk again.
- **Scripts, pictures, fonts and connections from elsewhere are not blocked.** The engine could ask us about each one, but
  not about WebSockets, and it would cost every request a detour. It would also break pages that need them, among them
  remote pictures in mail and Drive's maps. What a page may fetch is for each site's own content security policy.
- **Support's question** (`SupportQuestion`). Allow counts only after the question has been in front for a second, and only
  for the question that was shown; the page and the app each check it. Decline always counts.
- **Support's bar** is a window of its own above every other window of ours, as long as the viewing runs
  (`App::KeepBarAbove` looks five times a second). It goes and comes with our window. `App::SayBar` tells the node (`support_bar`) when it is
  on the screen: its page has spoken, its window shows and ours is not put away. Without that the node sends nothing.
- **Downloads** come only from `desk`, `sites` and `sign_in_site`, or from a page of theirs that made the file itself
  (`MayDownload`). They go to the Downloads folder under a cleaned name that never replaces a file, with Windows' mark for files
  from another computer; CEF does not set it, and Office's protected view depends on it. A strip at the bottom says so
  for 20 seconds in front of the person, also when a download was blocked for where it comes from. Its Open is only for the person's own click and only for a file with the mark, so
  Windows can still warn; without the mark it shows the folder instead.
- **Open starts documents and pictures only** (`MayOpen`): pdf, txt, csv, rtf, md, docx, xlsx, pptx, jpg, jpeg, png, gif, webp,
  heic, heif, bmp, tif, tiff. These are the types LocalSend takes without doc, xls, ppt, odt, ods and odp, which can hold macros.
  For every other type the same button shows the file in its folder. The type is what Windows takes for it (`FileType`): the last extension
  of the final name, without dots, spaces and ":" streams at the end.
- **Types that make Explorer ask a server are never saved** (`ReachesOut`): lnk, url, scf, pif, website, library-ms, search-ms,
  searchconnector-ms, theme, themepack, deskthemepack, `{...}` and desktop.ini, and also download, the name that the engine itself gives to a lnk, url, scf or local file. The file names an icon, a picture or a place on
  somebody's server; when its folder is only shown, Windows may sign in there and so give away a hash of the person's password.
  Known on Windows 11 for [scf](https://0patch.com/blog/scf-file-ntlm-hash-disclosure), [url](https://0patch.com/blog/url-file-ntlm-hash-disclosure)
  and [theme](https://0patch.com/blog/we-patched-cve-2024-38030-found-another), and used in attacks with [library-ms](https://research.checkpoint.com/2025/cve-2025-24054/)
  and [lnk](https://www.helpnetsecurity.com/2026/04/29/windows-cve-2026-32202-exploited/). Microsoft fixed most of them, several only at the second try.
  The others of the list are of the same kind; no public proof was found for them. The strip says "blocked", as for another site. A zip with such a file in it is not looked into.
- **Variables left in the person's environment** (`WeakensUs`) are cleared first in every process, and the node inherits none of
  them: `SSLKEYLOGFILE` (the engine, and the node's library, would write the keys of all connections into that file), `CHROME_LOG_FILE`,
  `CHROME_HEADLESS`, `GOOGLE_API_KEY`, `GOOGLE_DEFAULT_CLIENT_*`, `CEF_CRASH_REPORTER_*`, `BREAKPAD_DUMP_LOCATION`, `VK_*`, `ANGLE_*`, `DAWN_*`, `ICU_DATA`,
  `GODEBUG`. Chromium has none for extra switches, a proxy or root certificates on Windows. This stops a setting somebody left behind, not a program that runs as the same person.
- **Sign-in failed** (`SignInFailed`): `sign_in_site` or the Desk's `/login` answers with 400 to 499, or sends the person back with `error=`.
- **Calls** (`kCallScript` in `src/bridge.cc`, `App::GiveCalls`). In every frame whose real origin is `chat_site`, before any
  script of the page, `RTCPeerConnection` (made new, and `setConfiguration`) gets the node's relay and nothing else: calls go over the
  private network only, so the page's own servers are left out, and without a node there is none. The browser process gives port and password only to a frame that shows `chat_site` at that moment, and
  the page's process only to a page with that origin. After a restart of the node, new and open connections get its new way.
  A call that was running then stands still until its page restarts the connection (ICE restart; LiveKit does it by
  itself) or makes a new one. Element Call is a frame of Chat's own origin inside Element Web, so it is covered; workers have no `RTCPeerConnection`.
- **A sign-out ends the calls for good** (`Node::SignedOut`): the node cuts them and takes a new password from then on. Only a page of
  Chat made after the old one is gone gets it (`chats_go_`), so an old page cannot call again however slow it or the PC is.
- **A sign-out ends the downloads** (`App::ForgetDownloads`, `FileRequests`): what runs is stopped and its unfinished file deleted by the engine, the strip
  goes, and a file that was asked for before but answered only after does not come. Finished files stay in the Windows user's Downloads folder.
- **Notifications at a sign-out:** the counts start anew. At the Desk's own sign-out ours is taken back the way Windows documents for the icon beside the
  clock; coming to the front takes the icon away as well. That it also leaves the notification centre is not documented and not tested. A session that ends by
  itself leaves it: a click on it leads to the sign-in. The texts name nobody.
- **A sign-out ends Chat** (`App::EndChats`): whether the Desk says so or the window leaves the Desk (session over, sign-in
  elsewhere, the sign-in service). Chat's frame in the Desk is emptied; if it is still there after 2 seconds, the Desk loads again.
  For 5 seconds, longer while the app still waits for Chat to go, no link opens and no page may ask to stay.
- **Our own window is not in the picker for screens** (`WM_GETTEXTLENGTH` in `App::OnMain`). The picker photographs each window on a
  thread of its own. For a window of ours that is not Chromium's, Windows sends that request to our window's thread, and at
  "Share" that thread waits for the picker's thread to end: both waited for ever, once in 10 to 24 quick picks in the test. The picker leaves
  windows without a title out, so ours has none when it asks. Whoever wants to share the Desk shares the whole screen.
- **Page processes** (`isolate-origins`): the Desk and `chat_site` each have their own, apart from the other sites.
- **Camera, microphone, screen** (`MayCapture`). Decided by the origin of the frame that asks, whatever page is around it:
  `chat_site` gets camera and microphone without a question; for the screen Chrome's own picker comes each time. Every
  other site, the Desk too, is refused. In the Desk, Chat's frame does not get the *names* of the devices: Chromium looks
  that up under the page around a frame, and the Desk stays blocked there.
- **Paused** (`paused.json` beside `versions`, written by the updater) and **too old**: our page instead of the Desk; the Desk
  is emptied without asking it. Read at the start, every 15 minutes and after each
  look for an update. Over, the Desk comes back by itself. Close on the page "paused" puts the window away.
  A pause that comes while a page has unsaved work asks about it first, with the time it comes and the apps' names; after "Keep working" the pause comes when
  the work is saved, and the question again every 15 minutes. **It waits 30 minutes at most** (`PauseWait`, a constant), counted
  from the first look that asked for it while work was open; sleep counts, the PC's clock does not matter, and only a pause that
  was lifted and set again starts anew. Then it comes, and what is not saved is lost. After a restart it comes at once. It
  does not wait for a call without unsaved work: the call ends with the page "paused".
- **An update while paused** installs by itself (`App::ApplyWhilePaused`): `update.exe apply` when `update-ready.json` is there,
  once for each `last_good` of `update-status.json`. `data\pause.json` remembers that over the restart, so a version that does
  not take is tried again only after the next good look. The window starts put away if it was (for 5 minutes at most).
- **Refused without a question:** camera, microphone and screen outside Chat, location, notifications of pages, Keyboard Lock, client
  certificates, password boxes of sites, wrong certificates. Given: the clipboard, several downloads after one click,
  and the Desk's calls to the node's helper on this PC.
- **Remote debugging cannot be switched on:** the engine reads no command line from outside.

### Lessons worth keeping

- Chromium gives Keyboard Lock to any page without asking unless its `KeyboardLockPrompt` feature is on; so it is
  switched on and the answer is set to no.
- Clearing passwords or closing connections with an empty callback ended CEF 158.0.7 at once: always give one.
- CEF 156.0.35 ends when it makes a page area while Chrome's assistant (`Glic`) is on: it is switched off, with
  Chromium's own experiments. `tests/e2e/crash.py` finds such a place with the publisher's symbols.
- The engine reports "closed" while it still uses its window: destroy our window around it one step later, not then.
- When an area inside our window closes, the engine sends "close" to the outermost window. So strips are hidden, not closed.
- A new area takes the keyboard, even in a minimised window, unless it is made with `WS_EX_NOACTIVATE`.
- For a print the engine makes a second copy of the page, scripts and bridge included. Forgetting the first cuts it off.
- After a key we took, the engine keeps the releases to itself.
- The print window's picture is a frame at `chrome://print/`; a rule about frames must let it through.
- Without `disable-chrome-login-prompt` the proxy's question becomes a password box of Chrome's.
- Chrome keeps some keys for itself. `OnPreKeyEvent` sees them first; the page gets them through the engine's own
  developer interface, inside the process.

## Tests

- **Unit tests** (`tests/unit`): every rule in `src/core`, and the file mark. `build.ps1` runs them.
- **End to end** (`tests/e2e/check.py`): the real window, keys and mouse against TLS sites, a proxy and a stand-in node on
  the same machine, in nine parts that run side by side. For the build machine only: it trusts a test certificate and uses
  the mouse. It leaves pictures. Its part `calls` runs a second build of our code, `wc-fake-media.dll`, with Chromium's made-up
  camera and microphone and, for the part `wait`, a shorter wait before a pause; `build.ps1` and the checks refuse a `wc.dll` that has this switch.
  Its part `node` uses the real `wc-node.exe` on Tailscale's test network, all on this computer (`tests/e2e/network`): the sites,
  a call through the node's relay to a stand-in call server, the sign-out and a node that ended.
- **The full package** (`tests/e2e/package.ps1`), there too: the release with the real app and the real node, signed with a
  key made on the spot, installed as an ordinary user, started, updated, paused while it runs, brought back by a fix that installs itself, and removed.
- **By hand:** a call with a real camera, a real call server and Element Call, phone sign-in, a real printer, Windows' own keys, two monitors, how a notification looks,
  the real node with a real control server.
