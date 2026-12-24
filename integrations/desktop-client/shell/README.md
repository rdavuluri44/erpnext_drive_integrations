# The Windows client's browser window (step 0, a trial)

Written with AI assistance (Claude). **A trial (P198, step 0). Nothing here is released, signed or for daily use.** The
rules are in [the guide](../../../docs/guides/desktop-client.md).

`wc-shell.exe` opens our apps full screen on CEF (Chromium) in Chrome style. It runs as the signed-in user, needs no
administrator rights and no installed .NET.

## Limits of this trial

- **No sandbox.** CefSharp starts CEF with `no_sandbox = true`, fixed in its code (`CefSettingsBase.h`). A page that
  exploits a flaw in Chromium has all the rights of the Windows user. Open only our own test pages with it.
- **Chromium 158.0.8127.108 is behind.** Later security fixes are not in it, among them the critical CVE-2026-155242
  ([Chrome, 17 December 2026](https://chromereleases.googleblog.com/2026/12/)).
- **Microsoft's Visual C++ runtime** (`msvcp140.dll`, `vcruntime140.dll`, `vcruntime140_1.dll`): CefSharp needs it. A build
  without `-VcRuntime` runs only where it is installed; see "Build".
- A page that saves several files after one click: Chromium asks its own question before the second. Its text is
  Chromium's, not agreed yet.
- No texts, no messages, no way to close a tab from the keyboard, no list of tabs. Each needs the owner's agreement.
- Hosts outside the private network go directly when `node` is set; Windows' own proxy setting is then not used.

## Pinned versions (24 December 2026)

| What | Version | Licence |
|:--|:--|:--|
| .NET SDK / the runtime we ship | 10.0.405 / 10.0.16 (`global.json`) | MIT |
| CefSharp.WinForms.NETCore | 158.0.70 | BSD-3-Clause |
| CEF / Chromium | 158.0.7 / 158.0.8127.108 | BSD-3-Clause |
| Tests only: xunit, its runner, Microsoft.NET.Test.Sdk | 2.9.3, 4.0.2, 18.13.0 | Apache-2.0, Apache-2.0, MIT |

`packages.lock.json` holds the hash of every package. A changed package or a known advisory on one stops the build.

CefSharp brings a helper program of its own, `CefSharp.BrowserSubprocess.exe`. It looks for an installed .NET (6.0 or
later) and shows a Windows error box when there is none. It is left out: `wc-shell.exe` starts itself again for the engine's helper
processes, with the .NET in the folder. `build.ps1` fails if their program is there.

## Build

The .NET SDK in a user folder is enough (Microsoft's `dotnet-install` or zip, checked against its published hash).

    powershell -ExecutionPolicy Bypass -File build.ps1 [-Dotnet C:\path\dotnet.exe] [-Node C:\path\wc-node.exe] [-VcRuntime C:\path\Microsoft.VC145.CRT]

`-VcRuntime` puts Microsoft's three C++ runtime files beside the program, where Windows takes them first; nothing is
installed and no administrator is needed. Microsoft allows files beside the program but does not recommend it: its
updates then come only with ours ([Microsoft](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files)).
**Only licensed Visual Studio users may hand these files on**, from `VC\Redist` of their installation
([list](https://learn.microsoft.com/en-us/visualstudio/releases/2022/redistribution)). Linking them in is not possible with
CefSharp: its libraries are C++/CLI, which cannot use the static runtime
([/clr](https://learn.microsoft.com/en-us/cpp/build/reference/clr-restrictions)). `libcef.dll` does not need them.

It restores the pinned packages, runs the unit tests and writes `out\app`: 529 MB in 460 files, 243 MB as a zip. It opens
no window. Never commit what it makes.

## Run

    out\app\wc-shell.exe [--config C:\path\file.json] [https://address]

Without `--config` it reads `config.local.json` beside the program (Git ignores that name). An address on the command line
replaces the first app. A second start brings the first window forward.

| Setting | Default | Allowed |
|:--|:--|:--|
| `apps` | `["https://erp.example.com/app"]` | `https` addresses; `http` only on this PC. The first is the Desk |
| `full_screen` | `true` | |
| `data_dir` | empty: `%LOCALAPPDATA%\wc-shell` | a full path; holds the browser profile and `shell.log` |
| `download_dir` | empty: the person's Downloads folder | a full path |
| `remote_debugging_port` | `0`, off | 1024 to 65535, for a developer only: whoever reaches it controls the window |
| `node` | left out: no private network | the object below |
| `node.path` | `wc-node.exe` | beside the program, or a full path |
| `node.control_url`, `node.state_dir`, `node.hosts` | none | see [the node's contract](../node/README.md). `state_dir` is inside `%LOCALAPPDATA%`; a host is `name:port=100.x.y.z:port` |
| `node.auth_key_file` | empty | a file with the one-time join key, for the first start; deleted once the node has joined |

An unknown setting is refused. Exit codes: 2 the settings are not valid, 3 the engine did not start; the reason is in
`shell.log`. The log never holds an address's query, a password or a key.

## How it works

- **Keys** (`src/Wc.Core/KeyRouter.cs`). The window sees a key only when Windows gives it to our window: there is no
  keyboard hook, and a test looks for one in the code.

  | Key | Goes to |
  |:--|:--|
  | Ctrl+Tab | the next app, before the page sees it |
  | Ctrl+PageDown, Ctrl+PageUp | the next / previous tab, before the page sees it |
  | Alt+Home | the Desk, before the page sees it; on the Desk, its first page |
  | Alt+PageDown, Alt+PageUp | the page (the editor's sheets), untouched |
  | Ctrl+N, Ctrl+T, Ctrl+W, Ctrl+S, Ctrl+Shift+Tab, F11, F12 and the browser's other commands | the page only; the engine never acts on them |
  | Copy, paste, print, find, zoom, reload | the page, then the engine |

  Chrome keeps some keys for itself, and CefSharp has no way to say no to its commands. So such a key is taken from the
  engine and handed to the page through the engine's own developer interface, inside the process.
- **Keyboard Lock** is refused. This Chromium gives it to any page without asking unless its `KeyboardLockPrompt` feature
  is on, so that is switched on and the answer is set to no.
- **New windows** become a tab of the same app. The page that opened it gets no handle to it.
- **Downloads** go to the Downloads folder without a question, under a cleaned name that never replaces a file.
  Each gets Windows' mark for files from another computer; CEF does not set it, and Office's protected view depends on it.
- **Private network** (`ProxyRule.cs`, `NodeProcess.cs`). Only the hosts in `node.hosts` go through the node. While it
  is absent, starting or gone they fail; they never go out another way. The password is new at each start, goes to the node
  on stdin and is given only to `127.0.0.1`, that port and the realm `wc`.
- **The engine** is behind `src/Wc.Shell/Engine/IEngine.cs`. Only `CefEngine.cs` names CefSharp, and a test holds that.

## Tests

- **Unit tests** (`tests/Wc.Core.Tests`): keys, settings, proxy, the node's contract, tabs, file names. `build.ps1` runs them.
- **Engine check** (`tests/Wc.EngineCheck`): the real window and engine against pages on this PC, with a stand-in for the
  node. The window is outside the screen. It writes `result.txt` into the folder it is given:

      Wc.EngineCheck.exe C:\an\empty\folder

- **By hand:** phone sign-in; Alt+Tab, the Windows key, Ctrl+Alt+Del and Win+L; a real printer.

## Trying install and update

`try-install.ps1` puts each version in a folder of its own under `%LOCALAPPDATA%\Programs\wc-trial` and points a link,
`current`, at one of them. It needs no administrator rights. It shows that the folder can be installed, updated and taken back that way; the
real installer is a later choice.
