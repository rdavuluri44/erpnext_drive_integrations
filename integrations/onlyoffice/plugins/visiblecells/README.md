# Visible cells

A plugin for the ONLYOFFICE spreadsheet editor: **select only the visible cells** of a filtered range with
**Alt+;**, as in Excel, and **paste or fill into the visible rows only**, so that rows hidden by a filter (or hidden
by hand) stay unchanged.

## How to use

Filter → select → **Alt+;** → **Ctrl+C** / **Ctrl+V** (or **Ctrl+D**, **Delete**).

1. Filter the list.
2. Select the cells to work on (a block, whole columns or the whole sheet).
3. Press **Alt+;**. The selection now holds only the visible cells, and it turns **purple**.
4. Then:
   - **Ctrl+C** copies only the visible rows; paste them anywhere with Ctrl+V.
   - **Ctrl+V** pastes into the visible rows: the first copied row goes into the first visible row, the next into the
     next visible one, and so on. A single copied row or value goes into every visible row of the selection.
   - **Ctrl+D** copies the first visible row into the other visible rows; relative references in formulas follow
     their row.
   - **Delete** clears only the visible cells.
   - **Ctrl+Z** undoes a paste or a fill in one step.

   Once a command is given, the selection turns **green** and stays green until the next click or key; then it
   looks as usual again.

The same actions are in the cell menu (right-click): **Select visible cells (Alt+;)**, **Paste into visible rows** (a
small window: paste the copied cells into it, then **Paste**) and **Fill down into visible rows**.

## Extra spaces (temporary)

ONLYOFFICE's filter shows "MS" and "MS " as one value while a pivot table counts two
(ONLYOFFICE/DocumentServer#4041). Until that is fixed the plugin:

- takes the spaces at the start and end of a typed cell away as soon as the cell is left; **Ctrl+Z** once brings them
  back when they were meant (installed on the document server only);
- on opening a spreadsheet with such cells, says "14 cells have extra spaces at the start or end." with **Review** and
  **Not now**. **Review** lists one ticked line per value and column, for example Column A · "MS·" → "MS" · 14 cells
  (a dot shows each space); untick what to keep, then **Clean ticked**: "14 cells cleaned. Ctrl+Z brings them back."
  One Ctrl+Z undoes the whole cleaning;
- offers the same list for the selected cells in the cell menu, **Extra spaces**.

Formulas are not touched and a cleaned value stays text. Nothing of it appears in a view-only file. It goes once
ONLYOFFICE's filter keeps the two values apart.

## Also (installed on the document server only)

- **The filter window with the keyboard:** in a column's filter window (Alt+↓), Tab goes from the search box to the
  list of values, then to the menu, then back; in the menu the arrows move and Enter picks; **C** clears the column's
  filter; Enter applies; Esc cancels.
- **Frozen panes with rows out of reach:** a sheet saved with its view scrolled below row 1 and panes frozen opens
  with the rows above the frozen area out of reach. The plugin freezes the same rows and columns again from the top
  of the sheet when the file opens or the sheet is chosen.
- **A colour on the Alt+; selection:** right after Alt+; the selected cells are purple, so it is clear at once that
  the selection worked and the next command goes to the visible cells only. A command on them (Ctrl+C, Ctrl+X,
  Ctrl+V, Ctrl+D, Delete, or a toolbar, menu or Ctrl key change that changes the cells) turns them green, until the
  next click or key. Without a command the colour goes as soon as the selection changes (a click elsewhere, the
  arrows), on Esc, on typing into a cell, or when another sheet is chosen. Only this person's screen is coloured:
  the plugin puts a colour filter on the editor's own selection layer, so the colour follows scrolling and zoom,
  and nothing is written into the cells, the file or its undo steps. (Not shown when the plugin is installed from
  the marketplace.) ~~A note "N visible rows selected" for about 3 seconds~~ (1.3.0, replaced in 1.4.0).
- **Lists and filters:** Alt+↑ / Alt+↓ stay ONLYOFFICE's own (drop-down lists, pick from list, filter); after them,
  letting go of Alt does not show ONLYOFFICE's key tips. **Sheets:** Ctrl+PageUp / Ctrl+PageDown and Alt+PageUp /
  Alt+PageDown are the editor's own; the plugin does nothing with them (1.6.0).

## What it needs

- ONLYOFFICE Docs 10.0 or later, spreadsheet editor. Tested with 10.0.0 build 169 (Community Edition).
- **The keyboard shortcuts work when the plugin is installed on the document server** (in its `sdkjs-plugins`
  folder), because the plugin then shares the editor's address and can see its keys. Installed from the plugin
  marketplace, the plugin runs from another address: the cell-menu items work, the shortcuts do not.
- Nothing is sent anywhere; the plugin only reads and writes the open sheet.

## Install on a document server

Copy this folder to `/var/www/onlyoffice/documentserver/sdkjs-plugins/visiblecells` (or mount it there read-only).
The editor lists every folder there; open a spreadsheet again to load it. No restart is needed. To remove it,
delete the folder; it can also be switched off per person under **Plugins > Background plugins**.

## How it works, and its limits

- The selection is read with the Office JavaScript API (`GetSelection`, `GetAreas`, `GetRange("5:5").GetHidden()`)
  and limited to the used part of the sheet.
- The API reads a selection of several areas but has no documented call that makes one; the plugin gives the first
  range the others as its areas and calls `Select()`. If a later editor version changes this, Alt+; does nothing
  (the console says "unsupported"); paste and fill from the cell menu still work.
- A paste writes text and numbers as values: the clipboard carries a copied formula as its result. Use Ctrl+D to
  copy a formula down.
- At most 5,000 separate areas in one selection; a filtered list of 5,000 rows takes about a quarter of a second.
- ONLYOFFICE itself already skips rows hidden by a filter for copy, Delete, Ctrl+D and the fill handle; its paste
  does not, and it has no "select visible cells". This plugin adds those two.

## Licence

GNU Affero General Public License v3.0 or later, as the repository it comes from. Developed with AI assistance
(Claude Code); the authors review and test every change and are responsible for it.
