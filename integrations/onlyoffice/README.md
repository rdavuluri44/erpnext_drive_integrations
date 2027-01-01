# ONLYOFFICE editor customisation (`onlyoffice-editor`)

Space-saving layout and private sheet views for ONLYOFFICE Docs opened from
Drive through WOPI.

## Purpose

P42: ONLYOFFICE replaces Collabora. In WOPI mode the editor's layout is set by
ONLYOFFICE's WOPI start page (`editor-wopi.ejs`); ONLYOFFICE Community ignores
the official layout options, so our copy of that page applies the layout the
owner agreed on 18 November 2026 (goal: maximum working space).

## Agreed layout (final, owner approved 18 November 2026)

Editor (this module, `editor-wopi.ejs`):
- **One header row:** compact header; Drive's ✕ and ⋮ at the left, then the
  tabs, the file name, and ONLYOFFICE's logo at the far right. The tabs get
  the space first: the file name and the logo shrink (the logo down to its
  icon) before the tabs scroll; the tab scroll arrows are 28 px wide. Avatar, header search, Share and open-file-location are removed (the
  co-editor count appears only while others are in the file).
  The same row in every editor (P117, 28 November 2026): the tabs row is a `<section class="box-tabs">` in
  spreadsheets and presentations but a `<div class="box-tabs">` in text documents, PDFs and diagrams, so the
  layout names the class only. Text documents had kept the stock header until then. The "Editing" mode
  button of text documents (`#slot-btn-edit-mode`) is hidden; Track changes stays on the Collaboration tab,
  the Viewing and Reviewing modes are no longer reachable from the header.
- **Logo:** its icon at the far left, above Save, opens About (owner, 3 December 2026); never a link to the vendor
  site. The 10.0.0 source's additional terms no longer carry the older "retain the original Product logo" clause;
  they require the notices, a modification notice with dates and a clearly accessible, prominently visible way to
  them, which the logo gives. No trademark rights are granted.
- **Light or dark as Drive is** (owner, 29 November 2026; until then always the light theme): before the
  editor starts, the page asks Drive (its parent page) for the mode and starts ONLYOFFICE's light or dark theme;
  without an answer within 0.8 s it starts light. In light the agreed greys stay exactly as they were; in dark
  our fixed greys (side strip, its button, the About card) give way to the editor's own dark colours and the
  sheet headers get a dark set. A change of mode while a file is open is applied in place where the editor
  allows it, otherwise when the file is opened next.
- **Tabs start beside the logo**; Drive's ⋮ sits between the file name and the editor's ✕, which closes the file.
- **One side strip, on the right, header grey (#D9D9D9), opened from a
  hamburger (≡) at the far right of the status bar** (after zoom +, like the
  sheet list), on desktop and phones. It takes no width while closed, opens
  over the sheet, and closes with the button or a click on the sheet; it
  stays while one of its settings panels is open. The hamburger is pinned to
  the bottom-right corner above the strip, and one tap closes an open
  settings panel together with the strip. It holds:
  first the contextual settings buttons (cell, shape, image, text, slicer,
  pivot field list: the pivot list and object settings exist only here),
  then the former left strip (search, comments, chat, spell check, about).
  Their panels still open on the left; the empty left column collapses while
  no panel is open. Tried and replaced: always visible, auto-hide on hover,
  an edge handle on phones. Phones use the desktop editor because
  ONLYOFFICE's touch editor is view-only in the free edition (verified on
  10.0.0 build 169).
- **Headers:** row and column headers #D9D9D9, hover #C6C6C6, selected row
  or column #A6A6A6, text #262626; numbers of filtered rows blue (#1F5BC6). The row-number column width is drawn by
  ONLYOFFICE's compiled engine and cannot be changed; white text on the
  selected header is impossible in sheet views (one text colour for all
  headers). Only ONLYOFFICE's official theme tokens are used.
- **Private sheet views:** a person works in their own view per sheet
  ("Private - <name>"), made at their first filter or sort and reused on reopening,
  so their filters do not change what others see; protected sheets are skipped; no
  green "Sheet View mode" headers. **Sorting is shared** (owner, 22 December 2026):
  ONLYOFFICE's sort rewrites the cells in every view (sdkjs v10.0.0.169
  `WorksheetView.sortRange` -> `Workbook._doSort`, no view check), so a sort changes
  the order for everyone; the first sort after opening a spreadsheet asks first
  (`makeSortQuestion`, `SORT_QUESTION`): Sort runs it, Cancel or Esc drops it;
  no more questions until the file is opened again. Filters never ask.
  Loop guard (21 Nov 2026): one created view per person, sheet and visit; no second attempt while one is in flight. Before, creating a view fired the sheet-changed event before the rename showed in the list, so another view was created each time (22 "Temporary View N" in one shared workbook). Tested by a headless-Chrome simulation (`tests/test_onlyoffice_private_views.py`). Stray "Temporary View N" views already in a file are removed by hand in View manager.
  New views are recognised by being new (28 Nov 2026, P117): the editor has named a new view "Temporary View N"
  and "ViewN"; the keeper knew only the first name, renamed nothing and made a view at each attempt (seven
  "ViewN" in one file on the test site). It now takes the active view whose name was not in the list before.
  Views left behind under such names are not removed automatically.
  Isolation (23 Nov 2026, P61): a private view exists to keep each person's filters (~~and sorting~~: replaced
  22 Dec 2026, sorting is shared) out of everyone else's work (others may see the views; their cursors stay visible, they only show where someone
  is). ONLYOFFICE refuses to create or rename a view while another person has View manager open or is
  changing views; the keeper used to try once and give up, leaving the person in the shared Default view.
  Now a refused creation or rename is tried again every 4 s (at most 10 times per sheet and visit; a view
  this visit created is renamed again, never created twice) while the person's filter waits for it, at most 20 s.
  ~~A notice with "Back to my view" shows when a person stays in a view that is not their own~~ (replaced 30 Dec 2026, owner):
  nothing on the screen says in which view a person is. Only a filter that could not be applied is told, "Your filter did not work
  just now. Try again.", for 6 s and without a button (`makeFilterNotice`). A sheet is known by its own id, not by its place, and a
  filter in somebody else's view goes into a fresh own view, never into a copy of theirs.
  ~~View cap: no view is added to a sheet that already has 20~~ (a technical number of ours, 22 Nov 2026; replaced 30 Dec 2026): the filter then went into
  the shared view, for everybody. An own view is always made; this goes only together with the script part that leaves private views out at the next opening (register OFFICE-16).
  A view the page made and could not name in two tries is deleted again, by the object itself (`throwAway`, `emptyBin`), never one a person made.
- **No drawing before the file is open** (30 Dec 2026, owner; `makeOpenSign`): every redraw our page wants goes through `cloudSign(w).redraw()`, which waits for
  ONLYOFFICE's `asc_onDocumentContentReady` and then asks for one. A spreadsheet can also be opened again in the same tab (a newer file after a lost
  connection: `asc_onCloseFile`, then the ready sign again); in between a change of size, zoom or colours waits: the
  styles are gone then, and by the code the editor could stop there; not reproduced. New code here never dispatches `resize`
  itself. `page_trial.py` tries the opening in the real editor (`.github/workflows/editor-page-trial.yml`); a file opened again and a lost
  line are not in its ordinary run: start the workflow by hand with `tab` or `line`.
- **Licence notice:** the About panel keeps ONLYOFFICE's notices and adds that
  this is a modified version based on ONLYOFFICE by Ascensio System SIA
  (additional terms 2 and 3). About is the only place these notices appear
  (File → Info is document information), so its strip button stays. About
  shows only when clicked, as a small card (340 px) beside the strip instead
  of a full-window page, with a ✕ close button; Esc or the side-menu
  hamburger also close it.
- **Side-menu hamburger:** four thin lines, matching ONLYOFFICE's sheet-list
  button.
- **Click relay:** a click in the editor tells Drive to close its open file
  menu (no data sent).
- **Open another file (P275, owner, 16 December 2026):** Drive's ⋮ → Open shows Drive's file list over the
  editor at about 75% of the screen; Esc closes it like Cancel; its left pane lists the person's ten files changed
  recently (Drive's `workspace.js`, register DRIVE-1).
- **Sheet keys (P275; P198, 25 December 2026):** Ctrl+PageUp / Ctrl+PageDown and Alt+PageUp / Alt+PageDown are the
  editor's own, with no job from us; Alt+↑ / Alt+↓ stay ONLYOFFICE's own (drop-down lists, pick from list, filter); the "Visible cells" plugin
  (`scripts/sheetkeys.js`) only keeps ONLYOFFICE's key tips away after them and no longer takes Alt+Home / Alt+End or
  posts file-tab messages. After Alt+; the selected cells turn purple, and green once a command is given on them, until the next
  click or key (23 December 2026; it replaced the note "N visible rows selected"). Guide
  `docs/guides/visible-cells.md`.

Drive (`integrations/drive/workspace.js`, while `/external-onlyoffice/` is open):
- Drive's top bar is hidden; its ⋮ (file menu) and ✕ (close) float in the
  editor's header row at the **top left** (easier to reach on phones):
  transparent, icons rgb(56,56,56), ✕ 24 px icon in a 32 px button at 10 px
  from the left edge, ⋮ 16 px at 46 px.
- **Phones (up to 768 px):** the status bar shows only add sheet (+),
  ONLYOFFICE's sheet list (≡) and our side-menu hamburger; sheet tabs, their
  scroll arrows, zoom and the save-status text are hidden.
- Drive's tooltips are hidden while editing (the ⋮ tooltip stayed on screen).
- Drive's file menu is styled like ONLYOFFICE's (Segoe UI 13 px, dark grey,
  single border, grey hover).
- The editor frame fills the whole window (fixed, edge to edge, no border or
  rounded corners) for a native-app look; Drive's details panel, when
  opened, stays beside it.

Saving: auto-assembly writes changes to Drive every 2 to 3 minutes while open
and within seconds of closing (`deployment/config/onlyoffice-local-production-linux.json`).

## Saving state for the Desk's file tabs (P277)

The start page always tells Drive when the document's changes are saving and when they are saved
(`{source: 'cloud-editor-ui', type: 'saving', value}`), from ONLYOFFICE's `onDocumentStateChange`. The Desk closes
a file from its tab row only once its changes are saved ("Saving… the file closes when it's saved."). 

A cell that is still being typed in is no change for ONLYOFFICE yet, so in a spreadsheet the start page also sends
`{source: 'cloud-editor-ui', type: 'typing', value}` (`cloudCellTyping`, from ONLYOFFICE's own callback `asc_onEditCell`): the
Desk then names Drive in its question about unsaved work. Re-check both callbacks at an ONLYOFFICE upgrade.

**The Desk's keys (P198, 25 December 2026):** on a thin client and in the Windows client the start page
(`cloudFileTabKeys`) takes Ctrl + the key above Tab, Ctrl+Tab, Alt+Space, Alt + the key above Tab and Alt+Home in every editor and hands them to the
Desk (`window.top`, `{source: 'cloud-desk-keys', type: 'key', key}`); F5, the other reload keys and Ctrl+N do nothing there (Ctrl+R, "align
right" in a text document, too). Ctrl+PageUp / Ctrl+PageDown are the editor's own again (previous / next sheet), and
Alt+PageUp / Alt+PageDown have no job from us. In a plain browser every key is left alone.
See `docs/guides/desk-portal.md`, "Files open at once".

## Contents

- `integrations/onlyoffice/editor-wopi.ejs`: patched start page (mounted read-only)
- `integrations/onlyoffice/editor-wopi.original.ejs`: the unmodified page from the pinned image, for review and diff
- `deployment/stacks/editor-onlyoffice.compose.json`, `deployment/config/onlyoffice-local-production-linux.json`
- `tests/test_onlyoffice_editor.py`
- `integrations/onlyoffice/plugins/visiblecells/`: our plugin "Visible cells" (Alt+; and paste or fill into visible
  rows only, P253), mounted as the editor's plugin folder `sdkjs-plugins/visiblecells`; its own README, and the
  guide `docs/guides/visible-cells.md`
- `tools/editor_safety.py`, `integrations/onlyoffice/editor-safety.{service,timer}.example`,
  `integrations/onlyoffice/editor-safety.example.json`, `tests/test_editor_safety.py` (file safety, P61)

## Requirements

ONLYOFFICE Docs 10.0.0 build 169 (package `onlyoffice-documentserver` 10.0.0-169),
pinned by digest. `upstream.json` records the image and the checksum of its own
start page; the tests fail unless the stored original, that record and the image in
`deployment/stacks/editor-onlyoffice.compose.json` agree, so an image change alone
cannot mount the old patched page over a new editor (P91).

## Reuse

Select `editor_product: onlyoffice` in the runtime profile. On an ONLYOFFICE
upgrade (register entries OFFICE-1 to OFFICE-5 in `docs/upstream-customizations.md`):

1. On a host with Docker, run `tools/refresh_editor_original.py --image
   onlyoffice/documentserver@sha256:<new digest> --version "<version> build <n>"`.
   It copies the new image's start page to `editor-wopi.original.ejs` without
   starting the image, and updates `upstream.json`.
2. Re-apply the marked `cloud-integrations` changes to `editor-wopi.ejs` against the
   new original (compare old and new original first).
3. Change the image in the stack and in `deployment/upstream-watch.json`; run the tests.
4. Check whether the sheet-view guard is still needed (below).

## Configuration

Auto-assembly (periodic save to Drive while open) and the WOPI IP filter are
in `deployment/config/onlyoffice-local-production-linux.json`.

## Tests

- `tests/test_onlyoffice_editor.py`
- `tests/test_editor_safety.py` (file safety tool, see below)

## Licenses

- ONLYOFFICE Docs: GNU AGPL v3 with additional terms (attribution, modified
  version notice, no trademark grant), https://github.com/ONLYOFFICE/DocumentServer;
  pinned image, its user interface adjusted at runtime by the start page
  above. The ONLYOFFICE name and logo stay visible; About states the
  modification.
- `editor-wopi.ejs`: Apache License 2.0, (c) Ascensio System SIA; modified
  here (changes marked `cloud-integrations`), notice kept.

Developed with AI assistance (Claude); the owner reviews and is responsible.

Test-site marker: on hostnames starting with `test.` or `test-` (enforced by the renderer) this module shows the shared TEST SITE marker, a 3px striped top line with a small tab, top window only, no layout space. Editor: in the start page, when the office host is opened directly.

## Sheet views that crash the editor (21 November 2026)

ONLYOFFICE 10.0.0 (build 169) can save a sheet view with a column filter that has nothing
inside it (`<columnFilter colId="5" id="{...}"></columnFilter>`). The editor's own
`IU()` method ("is any filter applied") then throws `Cannot read properties of null
(reading 'IU')` when it applies the view; the grid stays blank and the file is unusable for
everyone who opens it. It happened to a shared workbook between 15:32 and 16:16 IST on
20 November (the first save with such a filter is in that window; none before it).

- **Guard** (`SHEET-VIEW-FILTER-GUARD` block of `editor-wopi.ejs`, installed when the editor
  app is ready): replaces `Asc.CT_NsvFilter.prototype.IU` by a null-safe copy, only when the
  loaded build still has the unsafe form, so a fixed upstream build is left alone. Remove the
  guard when the pinned image is upgraded to a build that no longer needs it.
- **Repair tool** (`sheetview_sanitize.py IN.xlsx OUT.xlsx [--temporary] [--drop-all-views]`):
  removes only empty column filters (optionally the empty "Temporary View N" shells, or every
  view as a last resort) and keeps every other byte of the workbook; run it on a copy and upload
  the result as a new file or a new version. `IN.xlsx` alone only reports.
- Tests: `tests/test_onlyoffice_sheetview_filter.py` (reproduces the exact error with the
  editor's original method in headless Chrome).

## File safety (P61)

Aim: a failed save is seen within minutes, no edit is lost, and a stuck file is
recovered without deleting it. Nothing guarantees that a save never fails.

`tools/editor_safety.py` runs as root on the editor's Docker host. It reaches ONLYOFFICE
only through `docker exec` in the editor container: the command service
(`http://localhost/command`), signed with the container's own JWT secret (read from the
container, kept in memory, never printed or put on a command line), and the editor's log
files. It never deletes a parked document or a Drive file.

- `forgotten`: lists the documents ONLYOFFICE parked because their save to Drive failed.
- `rescue`: copies every parked document to the recovery folder (root-only, one folder per
  document key, `manifest.jsonl` with time, size and checksum); content already copied is
  skipped.
- `unstick KEY`: shows how many people have the document open, forces a save to Drive and
  rescues parked edits. With `--yes` it then closes the document for everyone (the next
  opening loads Drive's latest version) and rescues again.
- `open`: run right before the editor is replaced or restarted for a changed script. Exit 0: no file
  is open. Exit 2: a tab has a file open, or it cannot be told; do not replace the editor. It asks the
  document service inside the container (`/info/info.json`, open connections for editing and reading)
  and names the script's address (`cache_tag`), which the image makes anew at every start.
- `address --not OLD`: after the restart, with the address `open` named before. Exit 0: another one. Exit 2:
  the same (two starts within one minute) or it cannot be told; restart again a minute later.
- `watch` (systemd timer every five minutes): counts new editor log lines for failed saves
  to Drive (`PutFile` errors, also from the Drive editor bridge), edits the editor could
  not apply (`changesError`) and parked documents (`storeForgotten`); names the document
  keys concerned; runs the rescue; asks the running editor whether our corrections are in
  (`editor/use.py --check`, writes nothing; the image's own script instead of ours is an alarm); checks disk use of the editor and Drive volumes
  (alarm at 80 percent) and the editor cache (alarm at 2048 MB). Signals only, delivery
  is P72: exit code 0 fine, 1 a check could not run, 2 an alarm;
  `/var/lib/cloud-editor-safety/status.json`; one journal line per run
  (`journalctl -u editor-safety`).

The cache is not pruned by this tool: ONLYOFFICE deletes cached document folders older than
one day itself every hour (`services.CoAuthoring.expire.files` 86400 s, `filesCron` hourly,
pinned build's defaults). Deleting cache files by hand could destroy unsaved edits.

**Restarts.** The editor container gets five minutes to stop (`stop_grace_period` in
`deployment/stacks/editor-onlyoffice.compose.json`): on every stop the image's own start
script runs ONLYOFFICE's `documentserver-prepare4shutdown`, which saves every open document
to Drive and parks what it cannot save. Docker's default of ten seconds cut it short. For a
host reboot, stop the editor first (`docker stop -t 300 <editor container>`), because
Docker gives containers only fifteen seconds when the host shuts down; see the planned
reboot procedure in `docs/production-moves.md`. The watch rescues anything parked after
the restart.

**Install** (same host as the editor): copy `editor-safety.example.json` to
`/etc/cloud-editor-safety/config.json` and adjust the container prefixes; copy
`editor-safety.service.example` and `editor-safety.timer.example` to `/etc/systemd/system/`
(without `.example`; the service expects the repository checkout in
`/opt/cloud-integrations/repository`); `systemctl enable --now editor-safety.timer`. Make
sure the recovery folder is inside the backed-up area or copied there. The service runs
the watch through the alert sender (P72 stage 2), so an alarm or a failed watch reaches the
admin's alert inbox (key `editor-safety`, critical); install the alert sender in `/opt/cloud-alerts` and the `cloud-alerts` group (`erpnext_drive_integrations/admin_alerts/README.md`, "Installing the sender") first. Without
`/etc/cloud-alerts/config.json` the watch runs exactly as before.

### A file will not open: do not delete it

For everyone: **do not delete the file and do not upload a copy.** Deleting loses its version
history and links; a copy splits the work in two. Close the editor and tell the
administrator the file name and the time.

For the administrator:
1. Look at `/var/lib/cloud-editor-safety/status.json` (or run
   `tools/editor_safety.py watch`): `documents` names the document keys with failed saves or
   edits that could not be applied; the editor log around that time names the file.
2. `tools/editor_safety.py unstick KEY`: forced save and rescue; read what it says.
3. If the file still does not open: `tools/editor_safety.py unstick KEY --yes` closes it for
   everyone (warn the people who have it open), then open it again from Drive.
4. If it still shows a blank grid: in Drive, download the latest version; run
   `sheetview_sanitize.py FILE.xlsx` to see whether it holds the unreadable sheet views; if
   so, `sheetview_sanitize.py FILE.xlsx FIXED.xlsx` and upload `FIXED.xlsx` under the same
   name, so it becomes a new version. A bad save can also be undone by restoring an earlier
   version from Drive's version list.
5. Parked edits rescued into the recovery folder are complete copies of the document as it
   was being edited. Open a copy locally, compare it with Drive's version and decide with
   the owner of the file what to keep. Parked documents stay in the editor until someone
   removes them deliberately; this tool never does.

Tests: `tests/test_editor_safety.py` (a fake Docker plays the editor, with sample log lines
shaped like the incident of 20 November 2026).

## Our build of the spreadsheet script (register OFFICE-25)

The repairs below are readable patches to ONLYOFFICE's public source, in `source/`. The script is built from that source and
the patches; built without them, it is the image's own file, byte for byte. The image stays as published.

    python3 source/build_cell.py build SDKJS OUT source/*.patch    compile; needs Java, and the compiler named in source/lock.json (COMPILER_JAR)
    python3 source/build_cell.py pack OUT OWN editor source/*.patch    the folder a site gets, only for a version meant for a site
    python3 faults.py                                    every fault, on the untouched editor and on ours, in one table (Docker)
    python3 faults.py --image NEW --untouched            which faults does a new release still have?

`editor/use.py` puts both built files, the browsers' packed copies and the server's compiled copy in place before the editor starts: all or nothing, and
nothing on another image. `use.py --which` says which build runs. Only the spreadsheet editor is changed. How to upgrade: the register entry.

## Every file opens, whichever script comes first (register OFFICE-37)

Ten files of the editors' start build on a part they do not name; when the browser gets them in another order, the file stays grey. `editor/start/` holds
the image's own files with the missing names added, and `editor/use.py` puts all of them in place, or none.

    python3 source/start_files.py make APPS      make them from the image's own web-apps/apps folder
    python3 source/start_files.py proves         nothing in them but our two additions?
    python3 start_trial.py [ROUNDS]              spreadsheet, text, presentation, PDF, a form and the phone's view, in Chrome, with some scripts from the cache and some not

## Date filters and sheet views (register OFFICE-8)

In ONLYOFFICE Docs 10.0.0 build 169, a new sheet view on a sheet with an active date filter makes the save fail, and
the private views above create one by themselves. Our build of the script corrects it; on an editor without it, filters are cleared before upload
([SOP](../../docs/sop/spreadsheet-upload.md)). After every editor image change, run on the test host:

    python3 tools/onlyoffice_filter_check.py --sudo

and record the result in `filter-view-check.json`; the tests fail until the recorded image equals the pinned one.

## Row height of merged cells (register OFFICE-14)

"Auto fit row height" also counts every line of a text that is wrapped in cells merged across columns.

## Sheet views: start clean, and one check (register OFFICE-15 to OFFICE-19)

The editor leaves stored views named "Private - ..." out when a file opens; the own view is made anew at the first filter. Every other view stays.
ONLYOFFICE stops on a sheet view that lacks a table (for example after it was renamed) or holds a column with nothing inside. One check at the place where the
editor looks a view's entry up puts both right, in the browser and on the server. The words of a filter are written as text into the change record.
Server and browsers must run the same script: change it only with no file open, and have every tab loaded again. Our page (`makePrivateViewKeeper` in `editor-wopi.ejs`) runs every changing call through `act`, so an error opens
ONLYOFFICE's error window and ends the editing; it is never dropped.

`filter_trial.py` tries both in the editor we pin, with a made-up workbook. It needs Docker, so GitHub runs it (`editor-source-trial.yml`).

`table_trial.py` belongs to the same run: a table whose file spells out its heading row (register OFFICE-20) is read like one that leaves it out, so a sort keeps
the headings on top; and a renamed table keeps the filters of every sheet view (register OFFICE-21).

`source/` holds our changes to ONLYOFFICE's own source (AGPL v3; every changed place says so, with the date): `10-filter-follows.patch` (register OFFICE-22, with OFFICE-19),
`15-hidden-rows-stay.patch` (register OFFICE-23), `17-only-removed-rows.patch` (register OFFICE-26) and `18-hidden-rows-keep-theirs.patch` (register OFFICE-38). `follow_trial.py` and `hidden_rows_trial.py` try them, and show the faults on the untouched editor (`editor-source-trial.yml`).
`49-cut-names-the-sheet.patch` (register OFFICE-40): cells cut to another sheet take their sheet's name along in formulas, names and charts; `cut_trial.py` tries it.
`51-arrays-stay-whole.patch` (register OFFICE-42): what would change only a part of an array formula is refused, also when a filter hides the other part; `array_trial.py` tries it.

`52-joining-frees-locks.patch` (register OFFICE-44): somebody who opens a file while a colleague works in it is not shut out of the place where the colleague was; `join_trial.py` tries it.

`stress_trial.py` lets two made-up people work at random in one workbook and prints the shortest list of steps to a fault (`editor-stress-trial.yml`; its head says how to start and replay it).

## Undo with two people in a file (register OFFICE-24)

`source/40-undo-own-step.patch` changes ONLYOFFICE's source so that an undo follows its own step through the colleagues' later changes, or refuses it and says so beside the cell.
`undo_trial.py` tries it in the editor we pin (`editor-source-trial.yml`): `cases`, `tables`, `attached`, `more` (the notice, redo, one person with the published script), `notes` (comments, and what a colleague puts into new rows, columns and cells), `speed` (2,499 blocks in one step, and up to 1,000 blocks with formulas beside them), and `random SEED MINUTES`: two people
at random, each undo compared with a model of the sheet. Its last line is `RESULT ... all right`, `wrong: ...`, or `not known: ...` when a page of the editor did not start.
`lock_trial.py` tries an undo and a colleague's step that cross (`locks`), requests at the same moment, late answers, links, charts and drop-down lists (`asked`), hides the undo's request from the server to see that the cases notice it (`fault`), and counts refusals while a colleague types (`count`).
`node model_trial/refused-count.js SDKJS` counts, without a browser, how often an undo is refused: each ordinary step on a sheet with a filtered table, a total row, a list, a coloured rule and a chart, against each step of a colleague since.
It also says so when a page is not as it should be afterwards. Started by hand, not by GitHub (SDKJS: ONLYOFFICE's source with our patches).

## The formula of a coloured rule goes along (register OFFICE-28)

`source/45-rules-follow.patch`: when cells move, the text of a rule's formula moves with them. `undo_trial.py rule` asks each person's window, the saved file and that file opened again.
A relative formula is written for what more than half of the rule's cells look at; without a majority it does what the untouched editor does. `node source/rule_oracle.js SDKJS` tries that with
20,000 random moves, without a browser (SDKJS: ONLYOFFICE's source with our patches; the build job runs it).
With others in the file, a step that reaches a rule with a formula is taken back only when nobody has moved cells since on that rule's sheets. `model_trial/rules.js` tries that, `model_trial/rule-cells.js` single cells put in or deleted.

## India: typed dates read dd-mmm-yy (register OFFICE-11)

With the India region (en-IN), a date typed as numbers (22-12-26, 22/12/2026, 2026-12-22) gets the
format `dd-mmm-yy` (22-Dec-26), and `dd-mmm-yy` is first in English (India)'s list of date formats. The region's
short date stays dd-mm-yyyy (formula bar, TODAY(), built-in format 14).
