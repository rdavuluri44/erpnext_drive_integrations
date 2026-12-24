# The Windows client ("WC")

**State:** step 0, a trial (P198, 24 December 2026). The browser window and the private-network node exist as trial
programs. **Nothing is released, on test or on production.** Phone sign-in from the trial window **works**: the owner
completed it on a Windows 11 PC on 24 December 2026, with a passkey on the phone. What does not exist yet is marked
"planned". Development of this part is assisted by AI agents (see the repository README).

## 1. What it is for, and who uses it

A Windows app that opens our apps in its own full-screen window and joins the private network by itself. It is for
people with an ordinary Windows 11 PC. When it works, they use it for our apps instead of a browser.

- **A user** installs it without administrator rights, signs in with their phone and works.
- **An administrator** approves each new user of a PC, and can see the WC's window when the person allows it.
- **The operator** builds, signs and publishes its versions (planned).
- **The owner** decides each step, every screen text and when browsers are retired.

The module is `desktop-client`. macOS and Linux come later as other builds of the same module.

## 2. Setting it up from scratch

**Planned**, except where marked. The trial's own commands are in the README of each part.

1. The private network runs ([the guide](private-network.md)), and its policy has the WC's tag,
   `tag:desktopclient`. Check that a node with this tag cannot reach the thin clients' sign-in gate.
2. The PC runs Windows 11, 23H2 or newer, with Bluetooth on. A desktop without Bluetooth gets a USB adapter.
3. The person installs the WC. Windows must not ask for an administrator's password.
4. The person starts it. It shows a code; an administrator approves this Windows user.
5. The person signs in with ERP Mobile on their phone. Windows may ask once whether the app may use passkeys: Yes.
6. Check at the end: the Desk opens; a page prints; a download arrives; the keys in section 4 work; Alt+Tab, the Win
   key, Ctrl+Alt+Del and Win+L still belong to Windows.

## 3. The workflow (planned)

1. **Start.** The WC joins the private network, checks that it is not too old, and opens the Desk's sign-in.
2. **Sign-in.** By phone only. No password and no key is kept on the PC.
3. **Work.** ERPNext's own pages, full screen, with a minimise button. Approvals work as in any browser on the Desk;
   decisions the phone signs stay on the phone.
4. **No connection.** The WC says so and tries again by itself. The Inbox and tasks read last can still be read.
5. **Support.** An administrator asks to see the window; the person taps Allow, each time, and can end it at any time.
6. **Update.** The WC says that an update is ready. One that is too old does not open the Desk until it is updated.
7. **Close or sign out.** What was kept in memory is gone.
8. **A leaver:** the administrator removes that person's node. Another Windows user of the same PC is not affected.

Every screen's text is agreed with the owner before the screen is built.

## 4. The rules (logic)

All are the owner's decisions of 24 December 2026 (decision log, "The Windows client"), unless a line says otherwise.

| Rule | Why |
|:--|:--|
| Sign-in by phone only | As on thin clients; no secret on the PC |
| CEF in Chrome style; plain Chromium as the fallback | Open source, and the same engine as the thin client. WebView2 is closed source |
| ERPNext's own pages; the frame uses only our own calls, with one call list per client | One set of screens and one set of rules on the server |
| Approval per Windows user | One person cannot use another's node, and a leaver is removed cleanly |
| The node's port on the PC asks a password made new at each start | Every program on the PC can try that port |
| The WC has its own tag, never the thin client's | "Thin client only" is enforced by the network and the server, not by a check in a program people can change |
| Support sees the WC's window only, and the person allows it each time | The rest of a person's screen is theirs |
| Offline: in memory only, up to 12 hours, counting sleep; no pay, no amounts | A file on a PC can be opened by any program running as the same person |
| Copy and paste with other programs allowed | People work with other programs beside it |
| Chromium security fixes within days; a WC that is too old stops | We ship the browser engine, so its fixes are our job |
| No paid code signing; without a signature, on test PCs only | Staff should not learn to click past Windows' warning |
| Windows 11 only | The company has no Windows 10 PCs |
| CefSharp for the trial only (step 0's finding, not a decision of the owner yet) | It runs Chromium without its sandbox, and its security fixes come weeks late |
| ~~The trial runs on Windows 10 and 11~~ | Replaced 24 December 2026 by "Windows 11 only" |
| ~~The developer's side builds it~~ | Replaced 24 December 2026: our side builds it |
| ~~A sealed offline copy on the PC~~ | Replaced 24 December 2026 by "in memory only" |
| ~~Alt+Tab switches the WC's apps in full screen~~ | Replaced 24 December 2026: Windows keeps Alt+Tab |

**The keys, the same on the WC and the thin client:**

| Job | Key |
|:--|:--|
| Switch apps | Ctrl+Tab (there is no Ctrl+Shift+Tab) |
| Switch tabs | Ctrl+PageDown / Ctrl+PageUp |
| Switch sheets in a spreadsheet | Alt+PageDown / Alt+PageUp |
| Back to the Desk | Alt+Home |

Windows keeps Alt+Tab, the Win key, Ctrl+Alt+Del and Win+L. The WC installs no keyboard hook. On the thin client,
Ctrl+Tab comes with a later update.

**In the trial window** (`shell/src/Wc.Core/KeyRouter.cs`): the window takes the keys above before the page sees them,
except Alt+PageDown / PageUp, which stay the editor's. Pressing Alt+Home on the Desk opens the Desk's first page. The
browser's own commands (Ctrl+N, T, W, S, H, J, L, O, U, Ctrl+1 to 9, F11, F12 and the like) go to the page only, so
Ctrl+S saves in the Desk and Ctrl+W closes nothing. Copy, paste, print, find, zoom and reload work as in a browser. A
page that asks for Keyboard Lock is refused.

## 5. In the code

| Part | Where | State |
|:--|:--|:--|
| Browser window, keys, downloads ([README](../../integrations/desktop-client/shell/README.md)) | `integrations/desktop-client/shell/` | trial program; it has no texts or messages yet |
| Private-network node, `wc-node.exe` ([README](../../integrations/desktop-client/node/README.md)) | `integrations/desktop-client/node/` | trial program; tried on the test network on 24 December 2026, not yet together with the window |
| The WC's tag, `tag:desktopclient` | `integrations/headscale/policy.hujson` | tried on the test network, not on production; held by `tests/test_headscale_module.py` |
| Installer and updater | not started | planned; see section 7 |
| Server calls and their refusal codes for the WC | not started | planned; none exists yet |

**The node's contract.** The window starts `wc-node.exe` and writes one line to it: a password made new at this start
(32 characters or more, in memory only), the control server's `https` address, the node's own folder, the hosts it may
reach, and, the first time only, a one-time join key. The node answers with the port of its door on this PC
(127.0.0.1). The browser uses that door for these hosts only, and must give the password. While the node is missing or
has ended, these hosts fail; they never go out another way. When the window ends, the node ends.

**What the node may reach** is decided by the control server's policy, not by the program: `tag:desktopclient` reaches
`tag:erp:443` only. LocalSend between our users and support viewing need rules of their own, which are not written yet.

**What protects the node's identity.** Its keys are in one file in the user's own Windows folder, sealed by Windows for
that Windows user (DPAPI).
- Protected: another ordinary user of the PC, and a copy of the file on another PC, cannot open it.
- **Not protected:** any program running as the same person, and an administrator of the PC. If a PC is lost, an
  administrator removes its node on the control server; the file is then worthless.

**The node's failure codes** (for the log, never on a person's screen): `bad_config`, `needs_key`, `join_timeout`,
`join_failed`, `state_unreadable`, `already_running`, `listen_failed`. What each means is in the node's README.

**Settings of the trial window** (`config.local.json` beside the program, set by whoever installs the trial; an unknown
setting is refused):

| Setting | Default | Allowed |
|:--|:--|:--|
| `apps` | a neutral example address | `https` addresses, `http` only on this PC; the first is the Desk |
| `full_screen` | `true` | `true`, `false` |
| `data_dir` | the user's own Windows folder, `wc-shell` | a full path |
| `download_dir` | the person's Downloads folder | a full path |
| `remote_debugging_port` | `0`, off | 1024 to 65535; developers only, whoever reaches it controls the window |
| `node` | left out: no private network | `path`, `control_url`, `state_dir`, `hosts`, `auth_key_file` (deleted once the node has joined) |

The program ends with code 2 when the settings are missing or not valid, and 3 when the engine does not start. It shows
no message yet.

**Settings planned; none exists yet.** Each gets its place, and who may change it, when it is built.

| Setting | Default | Range |
|:--|:--|:--|
| How long the last-read Inbox and tasks stay readable offline | 12 hours | up to 12 hours |
| Oldest version that may still work | to be set at step 2 | never below a CEF branch that still gets fixes |

## 6. What the office editor does with these keys

Read in ONLYOFFICE's source at the newest public 10.0.0 tag, `v10.0.0.176` (repository `ONLYOFFICE/sdkjs`), and in our
own files. Not tried in the WC with a real document yet.

| Key | Spreadsheet | Text document | Presentation |
|:--|:--|:--|:--|
| Ctrl+PageUp / PageDown | previous / next sheet (`cell/model/Shortcuts.js` 108-109) | nothing assigned on Windows | nothing assigned |
| Alt+PageUp / PageDown | previous / next sheet (same lines) | previous / next page (`word/Editor/Shortcuts.js` 289-290), or the header above / below (116-117) | nothing assigned |
| Ctrl+Tab | nothing assigned in a browser (`cell/model/Shortcuts.js` 349-351 is for ONLYOFFICE's own desktop app); the Tab code then moves one cell (`cell/view/EventsController.js` 1155) | nothing assigned in a browser (320 onward) | nothing assigned in a browser (264 onward) |
| Alt+Home | nothing assigned; the Home code then goes to the first column and keeps the key (`EventsController.js` 1302-1303) | nothing assigned | nothing assigned |

Our own parts:
- `integrations/onlyoffice/editor-wopi.ejs` line 230 takes Ctrl+PageUp / PageDown for the Desk's tabs, but only after
  the Desk has said that it keeps tabs, which it does on a thin client only. In the WC the window takes these keys
  first, so the editor never sees them.
- `integrations/onlyoffice/plugins/visiblecells/scripts/sheetkeys.js` lines 46-54 leave Alt+PageUp / PageDown to the
  editor and only keep its key tips away afterwards.

**So the WC's window takes Ctrl+Tab, Ctrl+PageUp / PageDown and Alt+Home before the page sees them, and leaves
Alt+PageUp / PageDown alone.** The trial window does this.

## 7. Findings of step 0 (24 December 2026; the owner decides after the trial)

**The private network: works on the test network.** On a Windows 11 PC, as a user without administrator rights, the node
joined in 4.7 seconds and came back in about 3. The test ERP's sign-in page came through it with a valid certificate. No
password or a wrong one was refused. The thin clients' sign-in gate, a thin client and another server could not be
reached. The connection went through a relay, never directly. Not tried: the browser window through the node, another PC
or network, sleep, large downloads, many users at once.

**Phone sign-in: proven once.** The owner completed it from the trial window on a Windows 11 PC on 24 December 2026,
with a passkey on the phone. A second PC is still to be tried. How it works, from the source: on Windows 11 from 23H2,
Windows itself handles sign-in by phone for all apps ([passkeys.dev](https://passkeys.dev/docs/reference/windows/)).
Chromium then leaves it to Windows
([`fido_discovery_factory.cc`](https://chromium.googlesource.com/chromium/src/+/158.0.8127.108/device/fido/fido_discovery_factory.cc)
line 82), and CEF has no code of its own for it. From 24H2, Windows asks whether the app may use passkeys
([Microsoft](https://learn.microsoft.com/en-us/windows/security/identity-protection/passkeys/)).

**Which CEF branch a release follows. Recommendation: the extended branch.** CEF supports
[three kinds](https://chromiumembedded.github.io/cef/branches_and_building):

| Branch | Fixes | Now |
|:--|:--|:--|
| Stable | all, for about 2 weeks | none listed (160 is in beta) |
| **Extended** | all, for about 8 weeks | 156; its last refresh is planned for 4 January 2027 |
| Long-term | only fixes that are not specific to one system, for about 9 months | 150; the next is 160 |

- Stable would mean a new browser generation every few weeks. Long-term leaves out fixes that concern Windows only.
- By CEF's pattern (every fourth version from 152) the next extended branch is **160**, so a first release should
  start there.
- **CefSharp does not keep up.** It has published packages for 156 and 150, but the newest for 156 is of
  17 November (Chromium 156.0.8078.96). Chrome's extended channel has had five updates since, each with critical
  fixes, and stood at
  [156.0.8078.159](https://chromereleases.googleblog.com/2026/12/extended-stable-update-for-desktop_01884818848.html)
  on 17 December. CefSharp's newest package, 158.0.70, is on a branch CEF no longer supports: fine for the trial, not
  for a release.
- **CEF itself lags too:** four to six days for the updates of 1 and 8 December; those of 15 and 17 December had no CEF
  build on 24 December. "Within days" therefore needs our own build on each CEF build, and a decision on what happens
  when CEF is late.

**CefSharp is for the trial only.** It starts CEF with `no_sandbox = true`, fixed in its code
([`CefSettingsBase.h`](https://github.com/cefsharp/CefSharp/blob/v158.0.70/CefSharp.Core.Runtime/CefSettingsBase.h)).
The sandbox is what keeps a page that exploits a flaw in Chromium away from the person's files. So the trial opens our
own pages only, on test PCs. Recommendation for step 1: CEF used directly, with its sandbox on. The code that names
CefSharp is one file (`shell/src/Wc.Shell/Engine/CefEngine.cs`), so the rest of the window can stay. What this costs is
not estimated yet.

**Installer and updater. Recommendation: Velopack, with our own check of the signature.** The alternative is NSIS with
a small updater of our own.

| | Velopack | NSIS + our updater | Inno Setup | WiX |
|:--|:--|:--|:--|:--|
| Licence | MIT | zlib; parts bzip2 and CPL-1.0 | its own; not on the OSI list; commercial users are "requested to purchase" | MS-RL; a fee for the ready-made program when used commercially |
| Newest stable release | 1.2.161, 29 September 2026 | 3.13, 27 September 2026 | 7.1.1, 28 October 2026 | 7.0.1, 26 October 2026 |
| Installs without administrator rights | yes, by default | yes, as we write it | yes (`lowest`) | yes (per user) |
| Downloads only what changed | yes | no | no | no |
| Checks our own key | **no; we add it** | we write it | signature files, at installation only | no |
| Uninstall | yes, in Windows' list | as we write it | yes | yes |

- Velopack compares checksums only ("not a security measure",
  [#105](https://github.com/velopack/velopack/issues/105)). Our own update source must refuse a list that is not signed
  with our key, and any entry without a SHA-256.
- The package it rebuilds from the changes is not compared with the signed list again (`UpdateManager.cs`, 1.2.161), so
  we check the finished package before it is applied.
- Large files can break its small updates, which then fall back to the full download
  ([#1176](https://github.com/velopack/velopack/issues/1176)). CEF's main library is that large: measure it.
- CEF adds about 130 to 180 MB, compressed, to a full download ([CEF
  builds](https://cef-builds.spotifycdn.com/index.html), the "minimal" files). The whole trial window, with .NET, is
  529 MB in 460 files, 243 MB as a zip.

**A free signature from SignPath Foundation: possible, not certain.** Its
[conditions](https://signpath.org/terms.html) (undated; its code of conduct is a draft) and how we stand:

| Condition | Us |
|:--|:--|
| Open-source licence, no commercial second licence | AGPL-3.0: yes |
| No closed-source component | The WC: yes. **The phone app in the same repository uses Google's closed messaging and location parts:** ask whether only the WC counts |
| Already released in the form to be signed | **No:** an unsigned release must come first |
| A reputation that can be checked | **Weak:** a repository of five weeks |
| Only our own files signed; CEF's files may be inside unsigned | possible |
| Built from the public source by an automatic build; a person approves each release | to build |
| A "Code signing policy" section with the team roles, and a privacy statement | to write |
| Two-step sign-in for everyone in the team | to check |
| An uninstaller | planned |

Windows would show **SignPath Foundation** as the publisher, not our name. The conditions do not mention AI. Nobody has
applied or written to them.

## 8. SOPs and related guides

- SOPs to be written with the step that needs them (P198): approving a WC user, installing it, removing a leaver,
  releasing a version, and support viewing.
- [The private network](private-network.md), [Thin clients](thin-clients.md),
  [The "thin client only" group](thin-client-only.md), [Sign-in](sign-in.md), [Office editor](office-editor.md).
- Work items: P198 (this client), P375 (one repository, reusable modules), P193 ("thin client only").
