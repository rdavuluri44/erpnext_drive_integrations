# Change log

## 1.4.0

- After Alt+; the selected cells turn purple at once. When a command is given on them (Ctrl+C, Ctrl+X, Ctrl+V, the
  paste into visible rows, Ctrl+D, Delete, or a toolbar, menu or Ctrl key change that changes the cells) they turn
  green, and stay green until the next click or key. Without a command the colour goes as soon as the selection
  changes, on Esc, on typing into a cell, or when another sheet is chosen. Only this person's screen is coloured
  (a CSS filter on the editor's own selection canvas); nothing is written into the cells (P275).
- The note "N visible rows selected" after Alt+; is gone (replaced by the colour) (P275).
- A lighter purple and green, fill and borders in one 15% shade (was a 28% fill with solid borders), after trying it on the test site (P275).

## 1.3.0

- Alt+PageUp / Alt+PageDown are ONLYOFFICE's own previous / next sheet again; the plugin no longer takes Alt+Home /
  Alt+End (Chrome takes Alt+Home for its home page) and no longer posts a `file-tab` message to the top page. The
  file tabs move to Ctrl+PageUp / Ctrl+PageDown, outside this plugin (P275, P277).
- After Alt+; a short note, "N visible rows selected", shows for about 3 seconds; the file and the cells' formatting
  are not touched (P275).

## 1.2.0

- Alt+Home / Alt+End go to the previous / next sheet (hidden sheets skipped). Alt+PageUp / Alt+PageDown no longer
  switch sheets: the editor posts a `file-tab` message to the top page instead, for file tabs (P275).
- Letting go of Alt after Alt+;, one of these keys, or Alt+↑ / Alt+↓ (ONLYOFFICE's own lists and filter) no longer
  shows ONLYOFFICE's key tips, which took the next letter typed (P275).

## 1.1.0

- The spreadsheet's filter window works with the keyboard alone: Tab cycles search box, list of values and menu;
  arrows and Enter in the menu; C clears the column's filter; Enter applies (P272).
- A sheet whose panes are frozen while its view starts below row 1 is frozen again from the top when it opens or is
  chosen, so the rows above the frozen area can be reached (P272).

## 1.0.1

- An empty pasted value clears only the cell's contents (`ClearContents()`); its formatting, comments, data
  validation and conditional formatting stay (P272, as asked in ONLYOFFICE's review of the marketplace copy).

## 1.0.0

- First version: Alt+; selects the visible cells of the selection; on such a selection Ctrl+V pastes and Ctrl+D
  fills only into the visible rows; the same three actions in the cell menu, with a paste window.
