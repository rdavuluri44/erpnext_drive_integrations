# Drive (ownCloud Infinite Scale) adapters (`drive`)

Workspace adapter for the ownCloud web client (editor chrome, theme, outside-click), Mail attachment picker, Drive configuration templates and native desktop/mobile client registrations.

## Purpose

Integrates ownCloud Infinite Scale as the office Drive: an editor workspace adapter (chrome, theme from the editor, outside-click), the Mail attachment picker, configuration templates and native client registrations.

## Contents

- `integrations/drive/**`
- `deployment/stacks/drive.compose.json`
- `deployment/drive-clients.example.json`
- `deployment/native-clients-lock.json`
- `tools/prepare_native_drive_clients.py`

## Requirements

Modules: `authentik-identity`.

ownCloud Infinite Scale and Web at the versions noted below; module `authentik-identity` for sign-in; module `onlyoffice-editor` for the editor start page.

## Reuse

Serve `workspace.js` and `mail-picker.js` as oCIS Web external assets and mount the `config/` files; register native clients with `tools/prepare_native_drive_clients.py`.

## Configuration

The stack pins oCIS **9.0.0-rc.3** on the test site and in production (owner, 1 December 2026; P126) until the
final 9.0.0 is out, which goes to the test site first and then to production. The config directory's sanitized
retained examples were written for oCIS 8.2.3 / Web 12.5.0 and have not been redone for 9.0: compare them with
the running 9.0 configuration before reusing one. Initialize oCIS with its native `ocis init` to generate private service secrets; those generated secrets are deliberately absent here. Keep native storage, service configuration and proof keys persistent outside Git.

Render the example domain and deploy these public files through the native oCIS configuration mounts:

| Source | Deployment purpose |
| --- | --- |
| config/web-with-picker.json | Web config: server/issuer, scripts and empty external_apps |
| config/app-registry.yaml | Office MIME registry (default app ONLYOFFICE); DOCX/XLSX/PPTX creation enabled, ODF creation disabled |
| config/csp.yaml | Native Web CSP; only the retained portal origin is included in the example |
| config/apps.yaml | Native external-app registry |
| workspace.js | Serve as `/assets/apps/cloud-workspace/workspace-20261231-versions.js` |
| mail-picker.js | Serve as `/assets/apps/office-mail-picker/bridge.js` |

The native oCIS Web config and app-registry environment variables must point to these mounted files. Preserve upstream CSP directives when adapting hosts; frame ancestors, WOPI hosts and cross-window message origins must match the intended installation.

Create the Drive web provider with public client ID `office-web`, global issuer mode and the two exact HTTPS callbacks in deployment/drive-clients.example.json. Desktop and iOS use separate native client IDs/callbacks while every display name remains **Drive**. Their non-secret registration examples are included; match credentials privately to the selected ownCloud client release. Never put a confidential secret in Web config.

Deploy ONLYOFFICE Docs on `office.example.com` (module `onlyoffice-editor`, `integrations/onlyoffice/README.md`) and the oCIS collaboration service with matching WOPI configuration: the editor's `ipfilter` names the collaboration service, and both use the same JWT. The editor's layout and private sheet views come from its patched WOPI start page, re-applied on every editor upgrade (register entry OFFICE-1 in `docs/upstream-customizations.md`). Collabora was used until November 2026 and retired with P42.

File tabs (P277): inside the Desk the workspace adapter tells the Desk what its page shows (a file open in an
editor, whether its changes are still saving, or the place it is at) and, once the Desk keeps file tabs, offers a
file about to open in a page that already holds another file to the Desk first (through ownCloud Web's router), so
every open file keeps its own page and editor; a file Drive would open in a new window (its Open dialog, a link)
becomes a file tab too. The Desk's keys (P198, 25 December 2026: Ctrl + the key above Tab, Ctrl+Tab, Alt+Space, Alt + the key above Tab, Alt+Home; the reload keys and Ctrl+N do nothing) pressed in Drive go to the Desk, on a thin client and in the Windows client, and Drive tells the office editor the same; Ctrl+PageUp / Ctrl+PageDown are no longer ours. File tabs are for thin clients
only (owner, 18 December 2026): on a PC the Desk says "new-tabs" instead, and a file about to open in Drive's page in
the Desk opens in a new browser tab from the person's click; the page stays where it was. See `docs/guides/desk-portal.md`, "Files open at once", and register DRIVE-1.

Version history (P61, 31 December 2026): the office editor saves first and then says `versions`. The workspace adapter takes that only from the editor in its own page and only while a file is
open in it, and asks the Desk to show `/f/<id>?details=versions` in Drive's own tab; without the Desk it goes there in the same browser tab. Before that it waits until Drive has checked the file just written (30 seconds at most, 5 for one answer); if the editor says `typing` or `saving` meanwhile, the person stays in the file. No window is opened. See
`docs/guides/office-editor.md` and register OFFICE-31.

Thin clients (P190, P219): inside the Desk the workspace adapter saves a file the Desk hands over into the person's
Personal space, folder Downloads (`save-download`), and for the Desk's "Add a file from Drive" lists the person's
spaces and folders (`web-files`) and reads one file up to the Desk's limit (`web-file`), always with the person's own
sign-in and reading only; see `docs/guides/thin-client-web.md`.

The Open dialog over the editor (Drive's ⋮ → Open, P275): the workspace adapter makes it cover about 75% of the
screen (87% of the width and height), lets Esc close it like its Cancel button, and lists the person's ten files
changed recently in its left pane (Drive's own search, newest first, opened through `/f/<file id>` in a new tab);
see `docs/guides/office-editor.md`.

Recent files in Drive's left pane (P268): under the pane's entries, "Recent" lists the ten files changed last
(the same search as the Open dialog's list), each with its name and time; a click opens `/f/<file id>` through
`window.open`, which the file-tabs block hands to the Desk; see `docs/guides/drive-and-work-photos.md`.

The workspace adapter hides duplicate Drive chrome in editors, retains filename/actions, slims TXT/Markdown headers and checks exact editor origins before processing messages. The attachment bridge never transfers an OIDC token to Mail. The native Office hostname remains required for WOPI/editing even without an Office launcher.

Preview sizes: oCIS makes thumbnails only in the sizes listed in `THUMBNAILS_RESOLUTIONS` and serves the next larger one for any other request. The stack setting `CI_DRIVE_OCIS_THUMBNAILS_RESOLUTIONS` keeps the upstream default list and adds `256x256` for the photo store's previews (P74); without it a 256 px request returns a 1080 px image.

Drive's own public links are off (owner, 29 December 2026): `OCIS_ENABLE_PUBLIC_SHARING`, stack setting `CI_DRIVE_OCIS_OCIS_ENABLE_PUBLIC_SHARING`, default `"false"`. `links_trial.py` shows it on the pinned release (`.github/workflows/drive-links-trial.yml`); `count_links.py <data folder>` prints how many links exist, numbers only. See `docs/guides/files-and-links.md` and register DRIVE-11.

Per-owner worker credentials and application data remain private. Editing-format policies affect creation choices; they do not convert existing documents or prohibit uploads.

## Tests

- `tests/test_rebuild_templates.py`
- `tests/test_drive_open_dialog.py` (the Open dialog over the editor, P275)
- `tests/test_drive_recent.py` (recent files in Drive's left pane, P268)

Run all suites offline with `python tools/run_unit_tests.py` in the matching ERP Python environment.

## Licenses

- ownCloud Infinite Scale — Apache-2.0 — https://github.com/owncloud/ocis
- ownCloud Web — AGPL-3.0 — https://github.com/owncloud/web

Upstream licenses are as published by each project; verify them at the pinned version before redistributing (LICENSES.md). This module's own code: AGPL-3.0-or-later (`LICENSE`; owner, 19 November 2026).

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude); changes follow the repository → permanent test → production workflow and are accepted by the owner (see AGENTS.md).

Test-site marker: on hostnames starting with `test.` or `test-` (enforced by the renderer) this module shows the shared TEST SITE marker, a 3px striped top line with a small tab, top window only, no layout space. Drive: in `workspace.js`.

## Web theme

`theme/` is a tenant-neutral theme for the web client: the sign-in and callback page ("Logging you in...") is white without the upstream logo. The renderer copies it to Drive's web assets (`web/assets/themes/cloud/`) and `config/web-with-picker.json` plus the stack's `WEB_UI_THEME_PATH` select it (oCIS overrides the file's theme with that setting). Switching themes needs an oCIS restart, then a collaboration restart (keep its networks). Derived from ownCloud web's theme (Apache-2.0); see `theme/README.md`.

**Inside the Desk (owner, 30 November 2026):** Drive's own search sits at the top of the left pane (the top header
is hidden in the Desk), as wide as the pane and wider while in use; it is shown there, never moved, so it stays after
Preferences (P138); the Preferences row always has an ordinary row's
look unless Preferences is open.
