# Desktop client (the Windows client, "WC")

Written with AI assistance (Claude). **State: the first version is being built (P198). Nothing is released.** The
workflow, the rules, every setting and every code are in [the guide](../../docs/guides/desktop-client.md).

## Purpose

A Windows 11 app that opens the workspace in its own full-screen window and joins the private network with a device of its
own, installed without administrator rights and updated by signed packages. macOS and Linux may follow as other builds of
this module.

## Contents

- [`CONTRACT.md`](CONTRACT.md): how the parts talk to each other. A change there comes first.
- [`app/`](app/README.md): the window, on CEF with Chromium's sandbox on (C++), and [`app/pages/`](app/pages/README.md), our
  own pages (start, approval, no connection and the others).
- [`node/`](node/README.md): `wc-node.exe`: the private network, LocalSend and support viewing (Go).
- [`update/`](update/README.md): setup, starter, updates and removal, and `pack`, which makes and signs a release (Go).
- [`shell/`](shell/README.md): the trial window of step 0 (C#, CefSharp), replaced by `app/`. Not part of the first version.

By hand: [installing](../../docs/sop/windows-client-install.md), [approving](../../docs/sop/thin-client-approval.md),
[removing a device](../../docs/sop/private-network-devices.md), [viewing](../../docs/sop/windows-client-support-viewing.md),
[releasing](../../docs/sop/windows-client-release.md), [a late browser fix](../../docs/sop/windows-client-late-browser-fix.md).

## Requirements

- Windows 11, 23H2 or newer. Phone sign-in needs Bluetooth on the PC.
- The `headscale` module with its approval service, or no private network (`control_url` empty).
- To build: Go 1.27.5; for `app/` also Visual Studio's C++ tools, CMake, Ninja and Python (GitHub's Windows has them).

## Reuse

The address it opens, its sites, the control server, the name and the publisher are settings, not code. A web page that is
not our Desk works too: it knows the program only by `window.desktopClient`, and may leave it unused. Replace our name and
logo before you ship it as your own product (`branding/`; `-Logo` and `-Icons` of the build), and use a signing key of your own.

## Configuration

One file, `config.json`, put into the package when it is built. Every setting with its default and range is in
[the guide, section 5](../../docs/guides/desktop-client.md#5-in-the-code). No address, name or key of an installation belongs
in this folder; they come from the deployment profile.

## Tests

- `tests/test_desktop_client.py`: no key is committed here and WebView2 is not used.
- `.github/workflows/desktop-client.yml` (app), `desktop-client-update.yml` (setup, updates, pages) and `wc-node.yml` (node), on
  GitHub's Windows. The commands are in each part's README.
- The Desk's and the server's part: `tests/test_desk_windows_client.py`, `tests/test_windows_client_waiting.py`,
  `tests/test_localsend_windows_client.py`, `tests/test_desktopclient_approval.py`, `tests/test_headscale_module.py`.

## Licenses

Our code: AGPL-3.0-or-later. In the package: CEF (BSD-3-Clause) with Chromium and its credits, Tailscale (BSD-3-Clause) with its
libraries, `golang.org/x/sys` (BSD-3-Clause). The trial: CefSharp (BSD-3-Clause), .NET (MIT). See `docs/open-source.md`.
