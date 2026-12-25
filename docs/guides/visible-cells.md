# Visible cells in spreadsheets (Alt+;)

## 1. What it is for, and who uses it

Everyone who works in filtered spreadsheets in the office editor (ONLYOFFICE, opened from Drive). With a filter on,
ONLYOFFICE's paste also writes into the rows the filter hides, so pasted values land on rows nobody sees. Our
plugin **Visible cells** adds Excel's **Alt+;** ("select visible cells only") and makes paste and fill on that
selection write only into the visible rows. The admin installs it once with the editor; there is nothing to set.

## 2. Setting it up from scratch

1. The plugin is part of the editor stack: `integrations/onlyoffice/plugins/visiblecells` is copied into the runtime
   (mount `editor_onlyoffice_3`) and mounted read-only as the editor's plugin folder
   `/var/www/onlyoffice/documentserver/sdkjs-plugins/visiblecells` (`deployment/stacks/editor-onlyoffice.compose.json`).
2. Deploying the editor stack is enough: ONLYOFFICE lists every folder in its plugin folder and starts this one with
   every spreadsheet. A new mount means the editor container is recreated once (about two minutes without the
   editor; open files are saved first, see [office editor](office-editor.md)).
3. **Check at the end** (filtered test sheet, made-up data): the checklist in section 5.

## 3. The workflow

**Select only the visible cells**

1. Filter the list as usual.
2. Select the cells to work on: a block, whole columns, or the whole sheet.
3. Press **Alt+;**. The selection now holds only the visible cells; hidden rows (and hidden columns) are left out.
   The same command is in the cell menu (right-click): **Select visible cells (Alt+;)**.
4. The selected cells turn **purple** at once (fill and border in one pale purple shade), so it is clear the
   selection worked and the next command goes to the visible cells only (P275, owner, 23 December 2026). The colour
   is only on this person's screen: the file, the cells' formatting and the undo steps are not changed. It does not
   show when the plugin is installed from the marketplace (another origin, menus only).
5. ~~A short note at the bottom of the editor says "N visible rows selected" for about 3 seconds~~ (P275, owner,
   20 December 2026; replaced 23 December 2026, owner: "build it how i asked").

**The colour, situation by situation** (owner, 23 December 2026: "i asked the selection to turn some purple color so
the user knows instantly to apply the command with confidence", and "doesn't disapper, it stays until other click or
some activity")

| Situation | The selection looks | What the person can do next |
|---|---|---|
| Alt+; (or **Select visible cells** in the cell menu) has selected the visible cells | Purple | Give the command: Ctrl+C, Ctrl+X, Ctrl+V, Ctrl+D, Delete, or a toolbar or menu action |
| A command on that selection: Ctrl+C, Ctrl+X, Ctrl+V (also the paste into visible rows), Ctrl+D, Delete, copy or cut from a menu, or a toolbar, menu or Ctrl key action (bold, a format) that changes the cells | Green | The same command again keeps it green; anything else ends it |
| After green: the next click (anywhere in the editor) or key | As usual (the editor's grey) | Carry on as usual |
| Purple, and the selection changes without a command (a click on other cells, the arrows, Shift+arrows) | As usual, at once | Alt+; again to select the visible cells of the new selection |
| Purple, and Esc, typing into a cell, or another sheet is chosen | As usual, at once | Alt+; again when needed |
| Purple, and the sheet is scrolled or zoomed | Still purple, on the same cells (the editor draws the selection itself; the plugin only colours it) | Give the command |
| Alt+; finds no visible cell, or the editor version has no selection layer the plugin knows | No colour (for no visible cell, the message "The selection has no visible cells.") | As before |

Backspace is not a command on the selection: in ONLYOFFICE, as in Excel, it empties the active cell and starts typing
in it, so the colour goes. Typing in a field of the editor's own windows (for example Format cells, opened from the
toolbar) leaves the colour as it is.

**Then, on that selection:**

| To | Press | What happens |
|---|---|---|
| Copy the visible rows (for example to another sheet or another file) | Ctrl+C, then Ctrl+V where they go | Only the visible rows are copied; they arrive one under the other. |
| Paste into the visible rows | Ctrl+V | The first copied row goes into the first visible row, the next into the next visible row, and so on. Hidden rows are not touched. One copied row (or one value) goes into every visible row of the selection. |
| Fill the first row down | Ctrl+D | The first visible row is copied into the other visible rows; formulas follow their row (`=C2*2` becomes `=C7*2` in row 7). |
| Clear | Delete | Only the visible cells are cleared. |
| Undo | Ctrl+Z | Each paste or fill is one step. |

**Without the keyboard** (for example on a tablet): the cell menu has **Paste into visible rows** (a small window:
press Ctrl+V or paste in it, then **Paste**) and **Fill down into visible rows**.

**Good to know**

- Copy, Delete, Ctrl+D and dragging the fill handle already skip the rows a *filter* hides in ONLYOFFICE, also
  without Alt+;. Paste is the one that does not; that is why paste needs Alt+; first.
- A paste starts at the top-left selected cell. If more rows are pasted than the selection shows, the plugin carries on
  into the next visible rows below it, still skipping hidden ones.
- An empty value in the pasted rows empties that cell but keeps its formatting, comments, data validation and
  conditional formatting (P272, 16 December 2026; before, the cell was cleared completely).
- Text and numbers are pasted as values. A copied formula arrives as its result (that is what the clipboard
  carries); use Ctrl+D to copy a formula down.
- While a cell is being typed in, Alt+; and Ctrl+D do what the editor normally does.

**The filter window with the keyboard only** (P272, 16 December 2026; to be agreed by the owner before merging)

Open a column's filter with **Alt+↓** on its heading cell (ONLYOFFICE's own key). The window has three parts: the
search box, the list of values, and the menu (sort, text or number filters, Clear, Reapply).

| Where the cursor is | Key | What happens |
|---|---|---|
| Window opens | | The cursor is in the search box (ONLYOFFICE's own). |
| Search box | typing (also C) | Narrows the list of values (ONLYOFFICE's own). |
| Search box | Tab or ↓ | To the list of values; the first value ("Select all") is marked. |
| Search box | Shift+Tab | To the menu. |
| List of values | ↑ ↓ | Move through the values (ONLYOFFICE's own). |
| List of values | Space | Tick or untick the marked value (ONLYOFFICE's own). |
| List of values | Tab | To the menu; its first item is marked. |
| List of values | Shift+Tab | Back to the search box. |
| Menu | ↑ ↓ | Move through the items (hidden and greyed-out items are skipped; wraps round). |
| Menu | Enter | Does the marked item, as a click would: sort, Clear, Reapply; on an item with an arrow (text or number filter, colours) it opens its list. |
| Menu | → | Opens the marked item's list. |
| Item's list | ↑ ↓, Enter | Move, and pick (for example "Equals..." opens ONLYOFFICE's custom filter window). |
| Item's list | ← or Esc | Back to the menu item. |
| Menu | Tab | Back to the search box (the cycle: search → values → menu → search). |
| Menu | Shift+Tab | To the list of values. |
| List of values or menu | C | Clears this column's filter and closes the window (as Excel's "Clear filter"); nothing happens when the column has no filter. |
| Search box or list of values | Enter | Applies the ticked values and closes the window (ONLYOFFICE's OK button; it refuses an empty choice, as with the mouse). |
| Anywhere in the window | Esc | Closes the window without applying (ONLYOFFICE's own). |

Ctrl+C, Shift+C and keys with Alt keep their normal meaning. Colour lists (sort or filter by colour) are still
picked with the mouse.

**Frozen panes that hide the rows above them** (P272, 16 December 2026; to be agreed by the owner before merging)

A file saved while its view was scrolled (for example in Excel, with row 2 at the top and two rows frozen) opens with
its frozen area starting at that row: row 1 is above it, cannot be scrolled to, and "Unhide" does nothing because the
row is not hidden. The plugin puts that right by itself:

| Situation | What happens | What the person sees |
|---|---|---|
| A spreadsheet opens, or another sheet is chosen, and its panes are frozen while its view starts below row 1 (or right of column A), with the rows (columns) before it not hidden | The same number of rows and columns is frozen again from the top of the sheet; the selection stays where it was | Row 1 (column A) is visible again above the frozen line; the frozen line is where it was in the file's frozen rows |
| The rows above are hidden on purpose | Nothing | The sheet as saved |
| Panes frozen from the top, or nothing frozen | Nothing | The sheet as saved |

It is a change of view only (no cell changes). Like a freeze done by hand, it is saved with the file, so the next
opening is already right, and Ctrl+Z straight after opening would bring the old view back.

**Sheets with the keyboard** (P275; owner, 20 December 2026: "no to three key combination / try shift+pg.up/down",
then "all good. go with your recommend"; the same on a PC and a thin client)

| Key | What happens |
|---|---|
| Alt+PageUp / Alt+PageDown | ONLYOFFICE's own: the previous / next sheet. No job from the plugin (kept by the owner, 25 December 2026). |
| Alt+↑ / Alt+↓ | ONLYOFFICE's own, as before: on a cell with a drop-down list it opens the list, on a filter heading cell the column's filter, elsewhere the pick-from-list. |
| Ctrl+PageUp / Ctrl+PageDown | The editor's own: the previous / next sheet, on thin clients and in the Windows client (owner, 25 December 2026, P198; ~~on a thin client they were for the open files' tabs, P277~~). In Chrome on a PC the browser keeps them for its own tabs. |
| ~~Alt+Home / Alt+End~~ | No longer the plugin's (replaced 20 December 2026): Chrome takes Alt+Home for its home page. |

After Alt+;, Alt+PageUp, Alt+PageDown, Alt+↑ and Alt+↓, letting go of Alt no longer shows ONLYOFFICE's key tips (the
letters over the toolbar); Alt pressed and released on its own still shows them (found with real key presses,
16 December 2026: until then the key tips showed after Alt+; and over a filter window or list opened with Alt+↓, and
the next letter typed went to them instead of the filter's search box).

**Extra spaces at the start or end of cell text** (P275; temporary, until ONLYOFFICE fixes
[DocumentServer#4041](https://github.com/ONLYOFFICE/DocumentServer/issues/4041))

ONLYOFFICE's filter shows "MS" and "MS " as one value, while a pivot table counts them as two. So the plugin takes such
spaces away, and lets the person keep the ones that are meant (screens agreed by the owner, 24 December 2026):

| Situation | Text shown | What the person can do next |
|---|---|---|
| Types "MS " in a cell and leaves it (Enter, Tab, a click) | The cell shows "MS"; no note | Ctrl+Z once: "MS " comes back (spaces meant for alignment stay) |
| A spreadsheet opens with such cells (on any shown sheet) | A small window: "14 cells have extra spaces at the start or end." | **Review**, **Not now** (asked again the next time the file opens) |
| Review | The window "Extra spaces": one line per different value in each column, for example Column A · "MS·" → "MS" · 14 cells (a dot shows each space); all lines ticked; with findings on several sheets, each sheet's name above its lines | Untick the lines to keep; **Clean ticked**, **Cancel** |
| After cleaning | "14 cells cleaned. Ctrl+Z brings them back." at the bottom of the editor, for 2 seconds | Ctrl+Z brings every cleaned cell back in one step |
| Right-click, **Extra spaces**, and nothing found in the selected cells | "No extra spaces in the selected cells." | OK |
| Right-click, **Extra spaces**, with findings | The window "Extra spaces" for the selected cells, as under Review | Untick, **Clean ticked**, **Cancel** |
| Something fails (the cells cannot be read or written) | "Nothing was changed. Try again." | OK |
| A view-only file | No note, no menu item | None |

- "Spaces" are what the filter itself ignores: spaces, tabs, line breaks and no-break spaces at either end. Spaces in
  the middle ("two  words") are not touched.
- Formulas are never touched. A cleaned value stays text: "12 " becomes the text "12" (with the editor's text mark, as
  Excel does), not the number 12. Text starting with an apostrophe of its own is left out.
- A cell changed by someone else between the list and **Clean ticked** is left as it is.
- Typing is cleaned only where the plugin is installed on the document server (as for Alt+;); the note on opening and
  the cell menu work everywhere.

## 4. The logic

- **Alt+; as in Excel** (owner, 14 December 2026: "i need the same key combination like how microsoft works.
  Alt+;"; "its a deal breaker"). Excel's own key, so nobody learns a new one.
- **Only what ONLYOFFICE lacks is added** (checked on 10.0.0 build 169, 14 December 2026): its copy, Delete,
  Ctrl+D and fill handle already skip filtered rows, and its copy of a selection of several areas already copies
  only those areas. It has no command that selects the visible cells, and its paste writes into hidden rows (into
  one cell as well as into a selection of several areas, where it repeats the block at every area). The plugin adds
  the selection, and paste and fill-down that write only into visible rows.
- **Plain text from the clipboard:** the plugin reads the clipboard's text (tab between cells, a line between rows),
  the same text any spreadsheet program puts there, so it also works for data copied from another file or program.
- **One undo step per paste or fill**, so a mistake is one Ctrl+Z away.
- **Sheets with ONLYOFFICE's own Alt+PageUp / Alt+PageDown, a note after Alt+;** (P275, owner, 20 December 2026).
  Alt+Home / Alt+End did not work in Chrome (it takes Alt+Home for its home page); the owner: "lets fix one
  combination that works same on both os.browser and image for changing sheets in the editor". Alt+Shift+PageUp /
  PageDown were free (Chromium's `chrome/browser/ui/accelerator_table.cc` gives PageUp / PageDown only to Ctrl and
  Ctrl+Shift; ONLYOFFICE 10.0.0's `cell/model/Shortcuts.js` only to plain, Shift, Ctrl and Alt); the owner: "no to
  three key combination / try shift+pg.up/down". Shift+PageUp / Shift+PageDown are taken: ONLYOFFICE extends the
  selection one screen up / down with them (`SelectUpOneScreen` / `SelectDownOneScreen`), so they were not used.
  Recommended and agreed ("all good. go with your recommend"): Alt+PageUp / Alt+PageDown back to ONLYOFFICE's own
  sheet switch, the file tabs on Ctrl+PageUp / Ctrl+PageDown (P277). For Alt+;, the owner asked for a pale colour on
  the selection ("pl give some other pale color shade so user can be sure of the selection is working"): the editor
  draws a selection of several areas in a fixed grey at 15% and has no setting or public call for its colour, and a
  fill written into the cells would change the file, so a short note "N visible rows selected" was recommended and
  agreed instead. ~~The note~~ replaced 23 December 2026 (next entry).
- **A colour on the Alt+; selection, purple, then green after the command** (P275, owner, 23 December 2026). The
  owner, about the note: "i see this in action but its too slow and very confusing. i can nver be sure of what i'm
  doing. build it how i asked"; and then, on green for a second: "doesn't disapper, it stays until other click or
  some activity". The colour is drawn without writing anything into the cells and without the editor's compiled
  names: the editor draws every selection on a canvas of its own (`ws-canvas-overlay`, above the cells canvas; sdkjs
  v10.0.0.169 `cell/api.js`); while the colour is on, the plugin gives that canvas a CSS filter (an SVG colour
  matrix) that paints what is drawn there purple or green and gives every drawn pixel, fill or border, the same 15% shade. Because the editor
  keeps drawing the selection itself, the colour stays on the right cells when the sheet is scrolled, zoomed, resized
  or has frozen panes. Set aside: drawing our own rectangles over the cells (no public call gives a cell's place on
  the screen except the active cell's, so the plugin would have to add up row heights and columns itself and could
  misplace the colour on scrolling, zoom and frozen panes); changing the editor's selection colour (fixed in its
  compiled code, `new CColor(110, 110, 110)` in `_drawMultiSelectionRange`); a fill in the cells (changes the file).
- **Extra spaces: cleaned when typed, a ticked list for existing cells; temporary** (P275, owner, 23 December 2026, on
  "MS" and "MS " shown as one item in the filter but two in the pivot: "1= go, but if the spaces are deliberate for
  alignment, let user press 'undo' so the spaces remain / 2= for remove, give selection dots so user can choose
  whichone to remove and which one to retain / remember this is temporary and when onlyoffice fixes, this will go";
  screens agreed 24 December 2026). The cause is ONLYOFFICE's: its filter trims the text (sdkjs v10.0.0.169
  `cell/model/autofilters.js` lines 1308 and 5161-5163, `String.prototype.trim`) and its pivot does not; reported as
  DocumentServer#4041. Cleaning a typed cell straight away keeps new data clean, and one Ctrl+Z keeps spaces that were
  meant. Existing cells change only after the person has seen the list and ticked what to clean, in one undo step.
  The whole of it goes when ONLYOFFICE's filter keeps the two values apart (register OFFICE-12).
- ~~**Sheets with Alt+Home / Alt+End, files with Alt+PageUp / Alt+PageDown**~~ (replaced 20 December 2026 by the entry
  above) (owner, 16 December 2026, P275): one set
  of keys on every PC and thin client. ~~Alt+↑ / Alt+↓ for sheets~~ (agreed first the same day, replaced: they open
  drop-down lists and pick-from-list in ONLYOFFICE, and the owner: "we can't lose that feature"). Alt+PageUp /
  Alt+PageDown used to switch sheets in ONLYOFFICE; they now belong to the open files (P277) and, on a thin client,
  the browser's tabs (P276). Checked in a real Chromium 156 window (X server key presses, 16 December 2026): the page
  receives Alt+Home, Alt+End, Alt+PageUp, Alt+PageDown (and Alt+Shift+PageUp / PageDown, the fallback considered),
  also inside the editor, and stopping Alt+Home keeps Chrome from going to its home page (without the stop it does);
  Ctrl+PageUp / Ctrl+PageDown are taken by the browser for its tabs.

## 5. The code, settings and the check

- **Code:** `integrations/onlyoffice/plugins/visiblecells` (`scripts/core.js`: the logic, no editor needed;
  `scripts/code.js`: the commands, menu and keyboard; `paste.html` and `scripts/paste.js`: the paste window;
  `scripts/filterkeys.js`: the filter window's keys; `scripts/frozenview.js`: frozen panes frozen again from the
  top; `scripts/sheetkeys.js`: no key tips after Alt with ONLYOFFICE's own sheet, list and filter keys, P275;
  `scripts/selectiontint.js`: the purple and green colour of the Alt+; selection, P275, 23 December 2026;
  ~~the note after Alt+;, `showNote` and `visibleRowsNote`~~, removed 23 December 2026;
  `scripts/spaces.js`, `spaces.html` and `scripts/spaceswindow.js`: extra spaces, P275, 24 December 2026, temporary).
  Register entries OFFICE-9 and OFFICE-12 (extra spaces, a workaround to retire) in `docs/upstream-customizations.md`
  list what it relies on.
- **Extra spaces, fixed in the code** (top of `scripts/spaces.js`, no setting): at most 300,000 cells looked at in one
  go, on opening or for a right-clicked range (`MAX_SCAN_CELLS`; rows beyond are left out); at most 1,000 lines in the
  list (`MAX_LINES`); the note after cleaning for 2 seconds (`NOTE_MS`, agreed); the check on opening starts 0.8
  seconds after the plugin (`OPEN_DELAY_MS`). Hidden sheets are not looked at.
- ~~**The message for the file tabs (P275, for P277)**~~ (replaced 20 December 2026): the plugin no longer posts
  `{source: 'cloud-editor-keys', type: 'file-tab', step}`; the file tabs use Ctrl+PageUp / Ctrl+PageDown (P277).
- **Settings:** none. The colours and times are fixed at the top of `scripts/selectiontint.js`: purple
  `rgb(150, 70, 220)` and green `rgb(40, 175, 90)` (`PURPLE`, `GREEN`), fill and borders in one shade at 15% (`FILL_ALPHA`, an SVG alpha table after the colour matrix; owner, 24 December 2026: "if you can make the color shade a bit lighter", then "make it a bit lighter and make the boarders match the same shade"),
  a toolbar or menu click or a Ctrl key counts as the command when the cells change within 1.5 seconds
  (`COMMAND_WINDOW_MS`), and changes in the first 0.3 seconds after Alt+; are its own (`QUIET_MS`). Two limits are fixed in the code: at most 5,000 separate areas in one selection, and 200,000
  rows looked at in one go (a filtered list of 5,000 rows takes about a quarter of a second).
- **Tests:** `tests/test_onlyoffice_visiblecells.py` and `tests/onlyoffice_visiblecells.test.js`.
- **Checklist after every editor upgrade** (test site, a filtered sheet with made-up data, a "payments" layout with
  hidden rows in between):
  1. select a block of the list, Alt+;: only the visible rows are selected;
  2. Ctrl+C, then Ctrl+V on another sheet: the visible rows arrive one under the other;
  3. select an empty column next to the list, Alt+;, Ctrl+V three lines: they land in the first three visible rows,
     the hidden rows stay as they were;
  4. a formula in the first row, select the column, Alt+;, Ctrl+D: every visible row has it, with its own row number;
  5. Alt+; then Delete: hidden cells keep their values;
  6. Ctrl+Z after 3 and 4: one step each;
  7. (P272) on the filter heading, Alt+↓, then walk the key table above: Tab, Tab, Tab comes back to the search box;
     Space ticks; Enter applies; C clears; in the menu ↑ ↓ and Enter sort, → opens "Text filter", ← comes back;
  8. (P272) open a sample file frozen with its view at row 2 (`topLeftCell="A2"`, two rows frozen): row 1 shows above
     the frozen line; the same on a second such sheet when it is chosen; a sheet whose row 1 is hidden stays as saved.
  9. (P275) a workbook of four sheets (the second hidden) with a filter and a drop-down list on the first:
     Alt+PageDown goes to the next shown sheet, Alt+PageUp back, with no key tips after Alt; Alt+↓ on the drop-down cell opens its
     list and on the filter heading the filter, typing then goes into the filter's search box, with no key tips;
     Alt+; turns the selection purple, the file is not marked as changed, and no key tips show; scroll down and back:
     the purple stays on the same cells; Ctrl+C turns it green, and it stays green until the next click or key; Alt+;
     again, then a click on another cell: the colour goes at once; Alt+; again, then Bold from the toolbar: green; Ctrl+PageUp / Ctrl+PageDown are not stopped by the plugin.
  10. (P275, extra spaces) type "MS " in a cell and press Enter: it shows "MS"; Ctrl+Z once: "MS " is back. Open a file
     with "MS " (twice) and " MS" in column A and "12 " in a text cell of column B: the note says "4 cells have extra
     spaces at the start or end."; Not now closes it, and opening the file again asks again; Review shows three lines,
     all ticked; untick the " MS" line, Clean ticked: the note "3 cells cleaned. Ctrl+Z brings them back." for 2
     seconds, " MS" keeps its space, "12" stays text (left-aligned); one Ctrl+Z brings all three back. Right-click an empty range, Extra spaces: "No extra
     spaces in the selected cells." The same file opened view-only: no note, no menu item. When the filter keeps "MS"
     and "MS " apart on a new version: retire it (register OFFICE-12).
