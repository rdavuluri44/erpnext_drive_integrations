# Desktop client (the Windows client, "WC")

Written with AI assistance (Claude). **State: step 0, a trial (P198). Nothing is released.** The rules, the workflow
and the findings are in [the guide](../../docs/guides/desktop-client.md).

## Purpose

A Windows 11 app that opens our apps in its own full-screen browser window and joins the private network with a node of
its own, installed without administrator rights. macOS and Linux may follow as other builds of this module.

## Contents

- [`app/`](app/README.md): the browser window, on CEF (C++, being built; it replaces step 0's C# trial).
- [`node/`](node/README.md): the private-network node, `wc-node.exe` (Go, a trial).

Each part's README has the commands to build and try it.

## Requirements

- Windows 11, 23H2 or newer. Phone sign-in needs Bluetooth on the PC.
- The `headscale` module, or another Tailscale-compatible control server, for the private network.

## Reuse

The module is meant to work with any web system: the address it opens and the control server are settings, not code.
Replace our name and logo before you ship it as your own product (`branding/`).

## Configuration

The trial's settings are in the two READMEs; none is final. No address, name or key of an installation belongs in this folder; they come from the deployment
profile.

## Tests

`tests/test_desktop_client.py` checks that no address or key is committed here and that WebView2 is not used. Each part
has its own tests, run by hand (`dotnet`, `go test`); CI does not run them yet.

## Licenses

Our code: AGPL-3.0-or-later. Being evaluated: CEF and CefSharp (BSD-3-Clause), .NET (MIT), Velopack (MIT), Tailscale (BSD-3-Clause).
See `docs/open-source.md`.
