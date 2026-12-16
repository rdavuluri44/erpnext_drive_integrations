# Office editor

## 1. What it is for, and who uses it

Text documents, spreadsheets and presentations open from Drive in **ONLYOFFICE Docs** (Community Edition), through
Drive's WOPI bridge. Everyone with Drive access edits in it. The admin keeps it registered with Drive, watches its
saves and recovers stuck files.

## 2. Setting it up from scratch

1. Choose `editor_product: onlyoffice` in the runtime profile (the only editor; Collabora is retired).
2. Deploy `deployment/stacks/editor-onlyoffice.compose.json` with the pinned image (ONLYOFFICE Docs 10.0.0 build
   169, by digest). Our start page `integrations/onlyoffice/editor-wopi.ejs` is mounted read-only over the image's
   own.
3. Mount `deployment/config/onlyoffice-local-production-linux.json`: auto-assembly (periodic save to Drive while a
   file is open) and the WOPI IP filter, which must name Drive's collaboration service. The editor and the
   collaboration service use the same JWT.
4. Keep `stop_grace_period` at five minutes, so the editor's own shutdown routine saves every open document.
5. Install the **file safety watch** on the editor's host (`tools/editor_safety.py`, its systemd service and
   timer, `/etc/cloud-editor-safety/config.json`). Install the alert sender first, so its alarms reach the alert
   inbox (key `editor-safety`).
6. Make sure the recovery folder is in the backed-up area.
7. **Check at the end:** open a spreadsheet from Drive; edit; see Drive receive the change within about 3 minutes
   while the file stays open; close it and see the final save within seconds; check that light and dark follow
   Drive.

## 3. The workflow

1. A person opens an office file in Drive. The editor starts in light or dark, as Drive is.
2. The ONLYOFFICE icon at the far left of the header opens About (developer, modification, licence). The tabs
   follow. Drive's ⋮ sits between the file name and the editor's ✕, which closes the file. If a file never
   loads, leave it with the browser's Back.
3. In a spreadsheet, each person works in their own sheet view ("Private - <name>"), so their filters and sorting
   don't change what others see.
4. Changes reach Drive every 2 to 3 minutes while the file is open, and within seconds of closing it.
5. In a filtered spreadsheet, **Alt+;** selects only the visible cells, and Ctrl+V or Ctrl+D on that selection writes
   only into the visible rows (our plugin, P253): [visible cells](visible-cells.md).
6. **Open another file from the editor:** Drive's ⋮ → **Open** shows Drive's file list over the editor (P275). It
   covers about three quarters of the screen. Its left pane lists **Files changed recently**: the ten files the
   person can reach in Drive that changed last, newest first, only kinds the editor opens, and not the file already
   open; the list is left out when there are none. A click on one, or on a file in the list, opens it in a new tab;
   **Esc** or **Cancel** closes the window (Esc first closes one of Drive's own menus if one is open in it).
7. **Keys in spreadsheets** (P275; the same on a PC and a thin client): Alt+↑ / Alt+↓ previous and next sheet
   (Alt+↓ on a filter heading cell still opens the filter); Alt+PageUp / Alt+PageDown no longer switch sheets (they
   are kept for the file tabs, P277); Ctrl+PageUp / Ctrl+PageDown unchanged. Details:
   [visible cells](visible-cells.md).

**Exceptions:**
- **Before uploading a spreadsheet, clear its filters** ([spreadsheet upload](../sop/spreadsheet-upload.md)).
- **A file will not open: never delete it and never upload a copy.** Close the editor and tell the admin the file
  name and the time. The admin follows the runbook in `integrations/onlyoffice/README.md` ("A file will not open"):
  1. read the status;
  2. `unstick` (forced save and rescue);
  3. `unstick --yes` (closes the file for everyone);
  4. `sheetview_sanitize.py` for an unreadable sheet view, or restore an earlier version in Drive.
- **Another person has View manager open,** so a private view can't be made: the editor tries again every 4 s (at
  most 10 times per sheet and visit). A notice "Back to my view" shows when a person stays in a view that isn't
  their own.
- **A sheet already has 20 views:** no view is added, and the person works in the normal view.
- **A planned host reboot:** stop the editor first (`docker stop -t 300`), because Docker gives containers only
  15 seconds at shutdown.

## 4. The rules

- **ONLYOFFICE replaces Collabora** (owner, 18 November 2026; decision "Office editor: ONLYOFFICE replaces
  Collabora", P42). Why: a real 1 MB register opened in 3 to 5 seconds instead of Collabora's 20 to 40.
  ~~Collabora Online~~ (retired 19 November 2026).
- **Layout for working space** (owner, final 18 November 2026; P42):
  - one header row;
  - avatar, header search, Share and open-location removed;
  - one side strip on the right, opened from a hamburger at the far right of the status bar;
  - darker row and column headers (#D9D9D9, selected #A6A6A6).
  - Tried and replaced: ~~an always-visible strip~~, ~~auto-hide~~, ~~a phone edge handle~~.
- **Light or dark follows Drive** (owner, 29 November 2026; decision "Drive, the DMS and the editor after the
  owner's look"). ~~Always the light theme~~ (P42, 18 November 2026: dark hid the strip's icons; fixed by using
  the editor's own dark colours).
- **The logo's icon sits at the far left and opens About, which keeps the licence notices and says the editor is
  modified** (owner, 3 December 2026; P61). It never links to the vendor. ~~At the far right, with no action~~ (P42).
  About also stays in the side strip.
- **Phones use the desktop editor,** because the free edition's touch editor is view-only (P42; register OFFICE-6).
- **Private sheet views isolate filters; every person is kept in their own view** (owner, 23 November 2026;
  decision "Private sheet views isolate filters", P61).
- **One header row in every editor; a new view is recognised by being new** (owner, 28 November 2026; decision
  "One header row in every office editor", P117). The "Editing" mode button of text documents is hidden, and
  Track changes stays on the Collaboration tab.
- **File safety: a failed save is seen within minutes, and no edit is lost or deleted** (owner, 21 November 2026;
  decision "Editor file safety", P61).
- **The editor stays registered with Drive after every Drive restart** (decision of 25 November 2026, P80).
- **Filters are cleared before a spreadsheet is uploaded** (owner, 3 December 2026; P61). Why: with an active date
  filter on a sheet, a new sheet view makes the save fail, and private views are made automatically.
- **File name at the bottom** (owner, 4 December 2026): the file name is in the bottom bar, left of "Filter mode" in
  spreadsheets and left of the language and zoom controls in documents and presentations; the top right keeps the
  ⋮ and the ✕ on every screen size.

- **The Open dialog is large, closes with Esc and lists files changed recently** (owner, 16 December 2026, "agreed,
  go"; P275, first version of P268). The size: about 75% of the screen (87% of its width and height; before, Drive's
  own 80% by 60%). "Changed", not "opened": Drive keeps no record of who opened a file, and its search has no
  "changed by" either, so the list holds the files the person can reach (own, shared and spaces) that changed last,
  by whoever. It is read from Drive's own search (`mtime:"last 7 days"`, widened to 30 days, this year and last year
  until ten are found). Opening uses Drive's own link `/f/<file id>` in a new tab, as a pick in the dialog does.
- **Sheet keys** (owner, 16 December 2026, P275): see [visible cells](visible-cells.md).

## 5. In the code

| Part | Where |
|:--|:--|
| Patched start page and the unchanged original | `integrations/onlyoffice/editor-wopi.ejs`, `editor-wopi.original.ejs`, `upstream.json` |
| Stack and editor config | `deployment/stacks/editor-onlyoffice.compose.json`, `deployment/config/onlyoffice-local-production-linux.json` |
| Drive's side while the editor is open | `integrations/drive/workspace.js` (the Open dialog: its last block, P275) |
| File safety | `tools/editor_safety.py` (`forgotten`, `rescue`, `unstick KEY [--yes]`, `watch`), examples in `integrations/onlyoffice/` |
| Repair of unreadable sheet views | `sheetview_sanitize.py` |
| Upgrade helper | `tools/refresh_editor_original.py` |
| Date-filter re-check | `tools/onlyoffice_filter_check.py`, record `integrations/onlyoffice/filter-view-check.json` |
| Tests | `tests/test_onlyoffice_editor.py`, `test_onlyoffice_private_views.py`, `test_onlyoffice_sheetview_filter.py`, `test_editor_safety.py`, `test_drive_open_dialog.py` |
| Date-filter correction | `integrations/onlyoffice/patch_sdkjs.py`, run before the editor starts |
| Upstream register | OFFICE-1 to OFFICE-8 |

**Settings:**

| Setting | Value | Where |
|:--|:--|:--|
| Auto-assembly interval | 2 minutes (Drive sees a change in about 3) | editor config file |
| Private views per sheet | at most 20 (`MAX_VIEWS`) | start page |
| Retry of a refused view | every 4 s, at most 10 per sheet and visit | start page |
| Light/dark answer wait | 0.8 s, then light | start page |
| Open dialog: files changed recently | 10, newest first; search windows 7 days, 30 days, this year, last year; up to 500 results each | `workspace.js` (fixed) |
| Open dialog size | 87% of the width and height | `workspace.js` (fixed) |
| Editor stop time | 5 minutes | stack |
| Safety watch | every 5 minutes; disk alarm at 80 %; cache alarm at 2048 MB | `editor-safety.example.json` |
| Cache expiry | ONLYOFFICE's own: folders older than one day, hourly | image default (not changed) |

**The watch's exit codes:** 0 fine, 1 a check could not run, 2 an alarm. The watch never deletes a parked
document or a Drive file.

## 6. SOPs and related guides

- Runbook: "A file will not open: do not delete it" in `integrations/onlyoffice/README.md`; planned reboot in
  `docs/production-moves.md`.
- SOPs: [file-will-not-open.md](../sop/file-will-not-open.md),
  [editor-bridge-after-drive-restart.md](../sop/editor-bridge-after-drive-restart.md),
  [admin-alerts-and-daily-checks.md](../sop/admin-alerts-and-daily-checks.md) (step 5, editor safety),
  [planned-reboot.md](../sop/planned-reboot.md),
  [spreadsheet-upload.md](../sop/spreadsheet-upload.md).
- Guides: [drive-and-work-photos.md](drive-and-work-photos.md), [admin-alerts.md](admin-alerts.md).
- Work items: P42, P61, P80, P117, P275.
