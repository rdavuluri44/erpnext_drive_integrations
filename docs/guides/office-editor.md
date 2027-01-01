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
3. In a spreadsheet, each person works in their own sheet view, so their filters don't change what others see.
   Sorting changes the row order for everyone. Before a person's first sort in a file, the editor asks whether to go
   ahead. (Owner, 22 December 2026; decision "Sorting is shared".)
   - **The question:** "This file may be used by other people, and sorting can't be kept private: it changes the row order for everyone. Sort only if this is your own file. Do you still want to sort?" with **Sort** and **Cancel**. Cancel (or Esc) changes nothing and shows nothing
     more. Sort runs the sort; no more questions until the file is opened again. If the sort itself fails,
     ONLYOFFICE's own message shows, as before. Filters never ask.
4. Changes reach Drive every 2 to 3 minutes while the file is open, and within seconds of closing it.
5. In a filtered spreadsheet, **Alt+;** selects only the visible cells, and Ctrl+V or Ctrl+D on that selection writes
   only into the visible rows (our plugin, P253): [visible cells](visible-cells.md).
6. **Open another file from the editor:** Drive's ⋮ → **Open** shows Drive's file list over the editor (P275). It
   covers about three quarters of the screen. Its left pane lists **Files changed recently**: the ten files the
   person can reach in Drive that changed last, newest first, only kinds the editor opens, and not the file already
   open; the list is left out when there are none. A click on one, or on a file in the list, opens it in a new tab;
   **Esc** or **Cancel** closes the window (Esc first closes one of Drive's own menus if one is open in it).
7. **Keys in spreadsheets** (P275, 20 December 2026; the same on a PC and a thin client): Alt+PageUp / Alt+PageDown
   previous and next sheet (ONLYOFFICE's own); Alt+↑ / Alt+↓ as before (drop-down lists, pick from list, a column's
   filter). ~~Alt+Home / Alt+End~~ (16 December 2026) replaced: Chrome takes Alt+Home. After Alt+; the selected
   cells turn purple, and green once a command (copy, paste, fill, Delete) is given, until the next click or key
   (P275, 23 December 2026; ~~a note "N visible rows selected" for about 3 seconds~~, replaced 23 December 2026). **Ctrl+PageUp / Ctrl+PageDown** move between the Desk's tabs (Drive
   and its open files; thin clients only), in every editor, taken by the editor's start page before ONLYOFFICE; in
   spreadsheets the tab switch wins over ONLYOFFICE's own Ctrl sheet keys (owner, 20 December 2026, P277: "these both
   will change with my present request Ctrl+Pg.up/down"; on a PC Chrome keeps these keys for its own tabs).
   **Ctrl+Tab** in any editor goes to the Desk's application switcher on a thin client (Alt+Tab until 24 December
   2026, P198; ONLYOFFICE itself uses Ctrl+Tab only as the browser's next tab, so nothing of the editor's is lost).
   **Alt+PageUp / Alt+PageDown** stay ONLYOFFICE's own: the previous / next sheet in spreadsheets. Details:
   [visible cells](visible-cells.md), [Desk](desk-portal.md).

**Exceptions:**
- **Before uploading a spreadsheet, clear its filters** ([spreadsheet upload](../sop/spreadsheet-upload.md)).
- **A file will not open: never delete it and never upload a copy.** Close the editor and tell the admin the file
  name and the time. The admin follows the runbook in `integrations/onlyoffice/README.md` ("A file will not open"):
  1. read the status;
  2. `unstick` (forced save and rescue);
  3. `unstick --yes` (closes the file for everyone);
  4. `sheetview_sanitize.py` for an unreadable sheet view, or restore an earlier version in Drive.
- **A person's own view is made at their first filter or sort on a sheet** (owner, 22 December 2026). Opening a file
  or moving between sheets makes no view. The filter or sort waits until the own view exists and is applied there. The view lasts until the file is
  opened anew: then everybody starts in Default, with no private filter (owner, 30 December 2026; decision "A spreadsheet opens clean").
  ~~A person who already has a view on that sheet is moved into it~~ (at an opening; within a visit it still holds).
- **Another person has View manager open,** so a private view can't be made: the editor tries again every 4 s (at
  most 10 times per sheet and visit). A filter or sort waits at most 20 s; then it is not applied and one line
  says "Your filter did not work just now. Try again." (owner, 22 December 2026; it replaced "Your filter or sort was not applied: your own view
  could not be made just now. Try again in a moment."). It has no button and goes after 6 seconds
  or at the next filter (owner, 30 December 2026; ~~"Back to my view", and a notice when a person stays in a view that isn't their own~~).
- **Two people make their first filter at the same moment:** ONLYOFFICE may refuse one of them with its own window, "The existing sheet view cannot be edited and the new ones
  cannot be created at the moment as some of them are being edited." Nothing is filtered yet. Press OK; if the line above shows, filter again (seen in the page trial, 1 January 2027).
- **A person is in a colleague's view** (they picked it by hand) and filters: the filter goes into a fresh view of their own, without the colleague's filters.
- **The connection was lost and the file is newer in Drive:** the editor opens the file again in the same tab. A filter waiting at that moment is not applied (the same line).
  - Limit: after a file is opened again in the tab the first filter may not be applied; the same line says so.
- **The line is cut for a moment:** what happens is ONLYOFFICE's own, the same without our page and corrections (tried 30 December 2026, one run each).
  - Nothing typed just before: the file is opened again by itself, without a message, and the person goes on working.
  - Something typed a second before: it is kept, in the file and for colleagues. After a cut of a minute the person goes on working. After 5 seconds the sheet
    is locked and says "Version changed. Connection has been restored, and the file version has been changed. ..."; nothing can be typed until the page is loaded again.
  - Limit: what is typed in the very moment of the cut can be missing from the file, though the person still sees it on the screen.
  - The editor's server is started again with something typed a second before: it is kept; the sheet is locked with "The document cannot be edited right now.
    Trying to update file, please wait...", and still was after a minute and a half. A restart with nothing unsaved was not tried.
- ~~**A sheet already has 20 views:** no view is added, and the person works in the normal view~~ (22 November 2026; replaced 30 December 2026: the filter then reached
  everybody, and private views no longer stay in the file). An own view is made however many there are.
- **The new view cannot get its name** (refused twice, about 6 seconds): it is deleted again, the filter is not applied, and the same line shows. If that is refused too, it is tried
  again every 4 seconds, after three tries every 30 seconds, so ONLYOFFICE's own message does not keep coming back; until then filters on that sheet are not applied.
- **Two people with the same full name are in the file:** the second one's view gets a short mark behind the name, "Private - <name> (k3f9)", always the same for that
  person. Without it they would share one view, and one's filter would change the other's rows.
  - Limit: when the file is opened again while others keep it open, the mark can come or go. The person then starts in the normal view and gets a new view at their first filter.
  - Limit: a namesake who opens the file while the first one's connection is cut can share the first one's view.
- **A person gives the new view a name of their own before it has ours:** it is theirs; the page leaves it alone, the filter is not applied, and the same line shows.
- **A protected sheet that allows filters:** no own view; the filter is for everybody. The same for a slicer and a macro.
- **Somebody switches the filter buttons of a table off:** ONLYOFFICE removes that table's filter from every view, so everybody's private filter on it is gone too, also
  after the buttons are switched on again. Each person filters again.
- **Version history** (P61, 31 December 2026; File menu, or the Collaboration tab): the changes are saved and written to Drive, then the file's versions show in the Drive tab the person
  already has. No new window opens, so a browser has nothing to block. The file stays open in its own tab.
  - Drive in a browser tab of its own, or a file in its own window: Drive shows the versions in that same tab, in place of the file.
  - Two people in the file: only the one who pressed it sees the versions; the other one goes on working.
  - Saving fails: the person stays in the file with everything they typed, and sees the editor's own error. It can come after a few seconds; at the latest it comes after a minute, also when the server
    gave no answer at all. If their own write or an automatic one still runs after a minute, the editor shows its
    "Saving" and no error; press again once it is over. If the same write still hasn't ended a minute after that, the error comes. If a colleague's write still runs then, the error comes although that write may end well; press again.
  - Somebody types on after pressing it, and the minute is over before that is written too: nothing opens and no error comes. Press again.
  - Somebody who has just opened a file that a colleague changed earlier: the versions can take until 30 seconds after the file was opened. Everybody else gets them as soon as the file is written.
  - The line to the editor is lost: the person stays in the file, with the editor's own sign. Once the line is back they press again.
  - A cell is still open with a wrong formula: the editor says so once and the versions don't open. Put the formula right and press again.
  - Drive checks each written file for viruses. The versions open once that is over, 30 seconds at most. Somebody who types on in the file meanwhile stays there; press again when ready.
  - Somebody who may only look at the file: nothing needs saving, Drive opens at once and shows the file's details. The versions themselves Drive keeps from readers.
  - **Setting an old version back:** close the file first, everybody. While it is open for editing Drive refuses, and its page says nothing about it: "Restore" seems to do nothing
    (Drive's own behaviour, seen 31 December 2026, not changed by us). Closing can add one more version with the newest content on top of the list.
  - Opened by a link without signing in: "Version history" isn't in the menu (Drive shows versions only to people who are signed in; our Drive has such links off).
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
- **Private sheet views isolate filters; a person's own view is made at their first filter or sort** (owner,
  22 December 2026; decision "A private sheet view only from the first filter or sort"). Their filters never reach
  other people. ~~Their sorting never reaches other people~~ (replaced 22 December 2026: see the next point). ~~Every person is kept in their own view, made at every sheet visit~~ (owner,
  23 November 2026; decision "Private sheet views isolate filters", P61; replaced 22 December 2026: a view on every
  sheet anyone opened).
- **Sorting is shared; the editor asks before the first sort** (owner, 22 December 2026; decision "Sorting is shared
  (ONLYOFFICE limit)"). ONLYOFFICE's sort rewrites the cells themselves, in every view, so a sort changes the row order
  for everyone in the file, also in a private view. The first sort after opening a spreadsheet asks first (the question
  in section 3), in our own dialog over the editor (Cancel has the focus; Tab moves between the two buttons; Esc is
  Cancel). The question comes before anything else: before a view is made or the sort waits for it. After Sort, the
  sort waits for the person's own view, as a filter does. ~~A one-time notice after the first sort~~ (built and
  replaced the same day, never released).
- **Nothing on the screen says in which view a person is** (owner, 30 December 2026; decision "The editor says nothing about views, and draws nothing before a
  file is open"). ~~"You are in "<view name>", another person’s view ..." and "You are in the shared Default view ..." with "Back to my view"~~ (owner, 23 November
  2026). ONLYOFFICE's own tip about Sheet View mode is off too (owner, 22 December 2026).
- **Nothing is drawn before a file is open, also when it is opened again in the same tab** (owner, 30 December 2026; same decision). Why: a file opened
  again has no styles for a while, and by the code the editor could stop there; not reproduced.
- **One header row in every editor; a new view is recognised by being new** (owner, 28 November 2026; decision
  "One header row in every office editor", P117). The "Editing" mode button of text documents is hidden, and
  Track changes stays on the Collaboration tab.
- **File safety: a failed save is seen within minutes, and no edit is lost or deleted** (owner, 21 November 2026;
  decision "Editor file safety", P61).
- **The editor stays registered with Drive after every Drive restart** (decision of 25 November 2026, P80).
- **Filters are cleared before a spreadsheet is uploaded** (owner, 3 December 2026; P61). Why: with an active date
  filter on a sheet, a new sheet view makes the save fail, and private views are made at the first filter or sort.
- **File name at the bottom** (owner, 4 December 2026): the file name is in the bottom bar, left of "Filter mode" in
  spreadsheets and left of the language and zoom controls in documents and presentations; the top right keeps the
  ⋮ and the ✕ on every screen size.

- **A document that works for long or waits for its server should not stop the Desk** (28 December 2026). The editor's pages ask for a
  browser process of their own; a browser short of memory may decline (register OFFICE-13). All open documents share it, so they can still hold up one another; a message box of the browser
  (`alert`) in a document still stops the whole window.
- **"Auto fit row height" shows the whole text of merged cells** (owner, 29 December 2026; register OFFICE-14). For text that is wrapped in cells
  merged across columns, the row gets the height of all its lines: by the command (right-click the row's number, "Set row height") or a double
  click on the row's lower edge. One Ctrl+Z takes it back. The row then keeps this height, as if set by hand: give the command again when the text
  grows. Hidden rows, turned text and cells merged over several rows stay as they are. If an editor upgrade changes ONLYOFFICE's code, the
  start log says "NOT applied (register OFFICE-14)" and the command shows one line again.
- **A spreadsheet opens clean** (owner, 30 December 2026; decision of that name; P61, register OFFICE-16). A stored view whose name starts with
  "Private - " is not loaded, and the next save leaves it out of the file. Views with any other name stay: name a view differently to keep it.
- **One check for every sheet view** (owner, 30 December 2026; P61, register OFFICE-15). A view that lacks a table gets it; a column with nothing inside is left
  out; an entry for a table that is gone does nothing. Views made by hand too.
- **A filter in one's own view works also after a table was renamed** (owner, 29 December 2026; P61, register OFFICE-15). A view that does not know
  a table gets what it lacks at the first filter. ~~A filter it held under the table's old name is not taken over: filter again.~~ (replaced 31 December 2026: "filter again" did not
  work, the window offered only the words still shown; now the filter goes along, see "Renaming a table" below) If an editor upgrade
  changes ONLYOFFICE's code, the administrators get the alarm "the editor runs without our correction" within five minutes; until it is fixed the way out is: View, Sheet View, Default; the same menu, View
  manager, delete the own view "Private - ..."; filter again.
- **Renaming a table keeps everybody's filters in it** (owner, 31 December 2026; P61, register OFFICE-21). The filter window offers every word again, to everybody in the file, and
  "Clear" works; nobody has to filter again. With two people in the file Ctrl+Z does not take a renaming back
  (ONLYOFFICE's own; it says "Can't undo this."): rename the table back by hand.
- **A filter always follows the records** (owner, 31 December 2026; P61, register OFFICE-22). After table rows are added, deleted, sorted or moved, everybody still sees the rows of their own filter, in
  Default and in every view, whoever did it. A new row stays visible to everybody who is in that view until the filter is given again; who comes into the view later sees it only when it matches. A value typed into a row that no longer matches leaves the row
  there until then. "Reapply" (Data tab) hides what no longer matches and shows what matches again, also a row hidden by hand inside the filter, as giving the filter again always did. Rows in a closed group stay hidden, and rows outside the filter's range are not touched (P61, 31 December 2026).
- **Hidden records keep what stands on them** (P61, 31 December 2026, register OFFICE-38): when the visible rows of a filtered list are deleted, the hidden rows keep their drop-down lists, notes and comments, and a chart below moves up by the deleted rows only.
- **Deleting table rows leaves hidden records alone** (owner, 31 December 2026; P61, register OFFICE-23): with rows chosen across a filter, only those that show are deleted, as with "Entire row".
- **A colleague's text stays beside its record** (owner, 31 December 2026: every fault we find goes into the one patch; P61, register OFFICE-26), also when somebody deletes rows across a filter, or several blocks of rows or columns, at the same moment. Rows in which a colleague is typing are not deleted, whichever block they are in; delete them again when the colleague is done.
  **Known limit:** a macro that shifts cells (not entire rows or columns) is not covered.
- **A saved workbook opens in Excel, also after OK with everything ticked in a view** (P61, register OFFICE-27, 31 December 2026). A file saved before this repair can make Excel offer a repair that loses formats and
  pivot tables: don't take it; open the file here, type into a cell, wait until it is saved and download it again.
  Two views of a sheet never have one name, for the same reason (31 December 2026): a name that is taken, also in other capitals, gets a number behind it, "View1 (2)", as a copy does, and a name over 127 characters is cut. No message says so.
- **A coloured rule goes along with the cell it looks at** (P61, register OFFICE-28, 31 December 2026): rows, columns or cells put in or deleted, cells cut and pasted, a sheet renamed. When a row is put in or deleted in the middle of a rule that compares
  each row with another one (`=A2=A3`), the few rows at that spot can look at the wrong row: Excel cuts the rule in two there, we don't. Before, the colour could be
  wrong after the file was opened again. **A file already saved with a wrong rule can't be mended by us:** look at the rule once (Conditional formatting, Manage rules) and correct the cell in it.
  **Don't work with the R1C1 reference style** (File, Advanced Settings): while your page shows it, ONLYOFFICE can keep formulas on your page in the wrong style, for example after you delete rows above them. We haven't repaired that. Some undos are refused there. Don't name a table in a colour rule or a drop-down list (`Data[Town]`): Excel refuses the whole file. Give the column a name and use that.
  Cells that you cut and put on coloured cells no longer take the colour rule away there, as in Excel. Cells cut from another sheet that has colour rules still do, in Excel too.
- **Sorting keeps a table's headings on top,** also in files other programs made (owner, 31 December 2026; P61, register OFFICE-20). A file sorted before that may have its headings
  among the records and miss one: take it from an earlier version in Drive.
- **A drop-down list goes on offering the cells it was made for** when rows or columns are deleted, or cells are cut (P61, register OFFICE-30; ONLYOFFICE's own fault). A list whose cells each look at another cell (`$C10`) keeps
  what is right for most of them. A list that already offers the wrong cells
  in a saved file stays wrong: set its source anew.
- **Undo takes back one's own step, also with colleagues in the file** (owner, 31 December 2026: "build the editor patch"; P61, register OFFICE-24). It finds the place again after the
  colleagues' changes and leaves these alone. When that is not certain, nothing changes, and beside the cell stands for a few seconds "Can't undo this. Someone changed it since." or "Can't undo
  this."; the next Ctrl+Z takes the step before. Rows, columns or cells one has put in stay when a
  colleague has put anything there since: a word, a comment, a link, a colour, a picture; also when a colleague's formula, name or
  rule elsewhere points into them, and new columns stay once a colleague has filtered on that sheet since. A comment that a colleague has answered stays too. You put in or delete whole rows, then a colleague puts in or deletes a row of a table above them: your step can't be undone. You cut cells to another place, then a colleague cuts them from there or pastes over them: your step can't be undone, and his stays; if he has taken it back, yours goes. Cells copied with the mouse over a part of themselves can't be taken back with colleagues in the file. When a step took out or put in more than 25 blocks of rows, it can't be undone while a colleague works in a row between them. A deleted column of a table does not come back with colleagues in the file. The last record does, unless a colleague has changed the size or the name of the table since; in a filtered list that is not a table it does not. Rows deleted in several blocks at once (the ones that show in a filtered table) don't come back when a coloured rule with a formula has lost all its cells that way. On a sheet with a coloured rule that has a formula, rows, columns or cells you put in, deleted or cut there don't go back once a colleague has done the same on that sheet, or on another sheet the rule looks at. Cells you cut out of a part of what such a rule adds up don't go back at all while others are in the file. On a sheet with a drop-down list, a row or block that was put in or deleted across the list goes back also after a colleague has put in or deleted whole rows or columns elsewhere on the sheet, but not right beside or inside one's own, and not after a colleague has moved single cells of the list or changed the list. It is also refused when the list is gone since your step and a colleague has deleted a row or column of its cells or choices, even if they have taken that back. **While a colleague is changing the same cells or rows,** the undo is refused with "Can't undo this."; press Ctrl+Z again a moment later. **When two people change the same cells at the same moment,** the one who came second is refused, with an ordinary step as with an undo. **A very big undo that takes too long is given up:** the editor stops looking, nothing changes, and it says "Can't undo
  this."; put it right by hand. ~~An undo with two people in the file could write over the colleague's cells or do nothing~~ (ONLYOFFICE's own fault).
- **An error ends the editing, it never passes unseen** (owner, 29 December 2026; P61). When a filter, a sort or the own view fails inside the editor,
  ONLYOFFICE's error window opens, the document can only be read, and the server's log has a `changesError` line. Open the file again to go on.
  An error in our own layout only gets a line in the log, "editing goes on". ONLYOFFICE itself may still end the editing at a harmless error (OFFICE-15).
  ~~Our page dropped such an error~~ (what was typed after it was not saved).
- **The own view fails already when the file opens:** open the file once more in the same browser tab. It then starts in Default, and the own view can be deleted
  as above. In a new tab the first opening fails once more.
- **A change of the editor's files goes in with no file open,** and people load the page again afterwards; the same on the way back. Why: everybody in a file and the server must run the same script; a
  tab left open keeps the old one, with its old faults ([release SOP](../sop/production-release.md), step 7).
- **The Open dialog is large, closes with Esc and lists files changed recently** (owner, 16 December 2026, "agreed,
  go"; P275, first version of P268). The size: about 75% of the screen (87% of its width and height; before, Drive's
  own 80% by 60%). "Changed", not "opened": Drive keeps no record of who opened a file, and its search has no
  "changed by" either, so the list holds the files the person can reach (own, shared and spaces) that changed last,
  by whoever. It is read from Drive's own search (`mtime:"last 7 days"`, widened to 30 days, this year and last year
  until ten are found). Opening uses Drive's own link `/f/<file id>` in a new tab, as a pick in the dialog does.
- **No "Sheet View mode" tip** (owner, 22 December 2026: "when we open a file first time in editor, it shows a
  dialogue on private views and it repeats if not clicked on it. if possible make this goaway. we dont need it first
  time neither want it to annoy users"). ONLYOFFICE's tip "You are in Sheet View mode ..." never shows, for anyone.
- **Sheet keys** (owner, 16 December 2026, P275): see [visible cells](visible-cells.md).

- **Locale: India by default, set once for the ERP and the editor** (owner, 22 December 2026: "build 'locale' as
  configurable item with default set to india / force date format in dd-mmm-yy format as far as possible / give
  thousand separator in indian style (lakhs and crores, not in millions) xx,xx,xx,xxx / add few more locale
  parameters specific to india / let all this captured and configured in onlyoffice / as default"). ~~US formats in
  the editor~~ (oCIS sends no region, so the editor followed the language, en-US).
  - **Where it is set:** Desk Web Settings, field "Locale" (System Manager): India (default) or United Kingdom.
    Refused otherwise (`locale_not_offered`). Every change is in the document's history.
  - **The editor:** new and "General" cells follow the locale's region (India: en-IN, lakh and crore grouping,
    Indian dates, the rupee). A cell or column already formatted in a file (for example m/d/yyyy) keeps its format;
    pick the cells and choose the format again to change them. When Drive is opened outside the Desk before the Desk
    has told it the locale, the editor uses en-IN.
  - **Typed dates in India read dd-mmm-yy** (owner, 22 December 2026: "i want dd-mmm-yy to be default date format in
    spreadsheet"; "go, add 22-Dec-26 to this release"). With the India region, a date typed as 22-12-26, 22/12/2026,
    22-Dec-26 or 2026-12-22 becomes a date shown as 22-Dec-26. Day first: 05-01-27 is 5 January 2027. dd-mmm-yy is
    first in English (India)'s list of date formats (Format cells, Date, after the short and long date). While a date
    is being edited, the formula bar shows it as 22-12-2026, with the full year, so a year is never cut to two
    digits. TODAY() and DATE() still show 22-12-2026 (the region's short date) unless formatted. Other regions are
    unchanged. If an editor upgrade changes ONLYOFFICE's code, the editor starts without this and its start log says
    "NOT applied (register OFFICE-11)"; typed dates then read 22-12-2026 again.
  - **The ERP:** System Settings' date format dd-mm-yyyy (Frappe offers no dd-MMM-yy), number format
    `#,##,###.##` (amounts in words then read in lakhs and crores), first day of the week Monday; country India,
    currency INR and time zone Asia/Kolkata only when empty. A format an admin chose in System Settings is kept: only
    an empty value, Frappe's own fallback (yyyy-mm-dd, #,###.##, Sunday) or the previous locale's value is replaced.
    Applied once at install, once at the update that brings it, and when the setting changes. Time is 24-hour in
    Frappe (both of its choices are).
  - **Our own pages and mails:** dates read dd-MMM-yy (22-Dec-26), date and time "22-Dec-26, 14:05": onboarding mails
    and pages, the shared-file page, the team Inbox, the private network pages, the thin-client session log and the
    test-refresh panel. Reports drawn by Frappe's Desk follow System Settings (dd-mm-yyyy).
  - **Financial year April to March:** ERPNext keeps it in its Fiscal Year records, made with the company; the locale
    does not make company data.

- **Version history never costs anybody their changes, and never opens a window** (owner, 31 December 2026: "build the version history repair"; P61, OFFICE-31). Before, the versions opened in a
  new browser window, which a pop-up blocker stops, and with unsaved changes ONLYOFFICE first asked whether to leave without saving; its OK took every unsaved change back.
  - Saving comes first. Drive is told only when it is certain that everything known at the press, and everything the person types until then, is in Drive: the server has said that a write with it ended
    well, or that nothing is newer than such a write. If it isn't certain, the person stays in the file.
  - What a colleague types after the press is not waited for; it is saved as always.
  - **How the page knows:** the server tells everybody in the file when any write ends, and answers every question for a write once. ONLYOFFICE's page keeps most of that to itself, so our page hears the
    messages directly. ~~Waiting 3 or 15 seconds for a word and then opening~~ (the first version of 31 December 2026, never released).
  - Somebody who may only look is never asked about; the versions open at once.
  - **What the page can't know:** whether a colleague's write that began before this person came is still running. When the last change is older than that, the server says "nothing newer" and nothing is heard
    for 30 seconds after the person came, the page takes it as written (31 December 2026; first proposed as 15 seconds, but a big file with a virus scan can take longer). If that write lasts longer, the newest version is missing from the list until it is over. Times are
    whole seconds, so a colleague's change in the very second a write began can also be missing for a moment. Nothing is lost in either case.
  - **A write that failed before** is repeated by the server at the next press. ONLYOFFICE's page would then show "Saving" for 15 minutes and end with an error, though the file is written (its fault); our page
    corrects that answer before the editor sees it.
  - The editor tells Drive only "versions". Which file it is comes from Drive's own address, so no page can send a person to another place this way.

## 5. In the code

| Part | Where |
|:--|:--|
| Patched start page and the unchanged original | `integrations/onlyoffice/editor-wopi.ejs`, `editor-wopi.original.ejs`, `upstream.json` |
| Stack and editor config | `deployment/stacks/editor-onlyoffice.compose.json`, `deployment/config/onlyoffice-local-production-linux.json` |
| Drive's side while the editor is open | `integrations/drive/workspace.js` (the Open dialog: its last block, P275) |
| File safety | `tools/editor_safety.py` (`forgotten`, `rescue`, `unstick KEY [--yes]`, `open`, `address --not OLD`, `watch`), examples in `integrations/onlyoffice/` |
| Repair of unreadable sheet views | `sheetview_sanitize.py` |
| Upgrade helper | `tools/refresh_editor_original.py` |
| The opening and views, tried in the real editor | `integrations/onlyoffice/page_trial.py`, run by `.github/workflows/editor-page-trial.yml`; a file opened again (`tab`) and a lost line (`line`) only when started by hand |
| Filters in sheet views, headings and renamed tables, tried in the real editor | `integrations/onlyoffice/filter_trial.py`, `table_trial.py`, `rules_trial.py`, run by `.github/workflows/editor-source-trial.yml` |
| Filters that follow the records, the change in ONLYOFFICE's source and its trial | `integrations/onlyoffice/source/10-filter-follows.patch`, `15-hidden-rows-stay.patch`, `17-only-removed-rows.patch`, `18-hidden-rows-keep-theirs.patch`, `follow_trial.py`, `hidden_rows_trial.py`, run by `.github/workflows/editor-source-trial.yml` |
| Date-filter re-check | `tools/onlyoffice_filter_check.py`, record `integrations/onlyoffice/filter-view-check.json`; 1 January 2027: fixed with our packed script, still broken without it |
| Tests | `tests/test_onlyoffice_editor.py`, `test_onlyoffice_private_views.py`, `test_onlyoffice_sheetview_filter.py`, `test_editor_safety.py`, `test_drive_open_dialog.py`, `test_site_locale.py` |
| Locale (ERP and editor region) | `erpnext_drive_integrations/portal/site_locale.py`, Desk Web Settings, patch `portal/patches/locale_defaults.py` |
| Repairs and own rules in the spreadsheet script (OFFICE-2, 8, 11, 14 to 21; 19 comes with the patch for OFFICE-22, and no built script goes to a site without it) | patches to ONLYOFFICE's source in `integrations/onlyoffice/source/`; built files and `use.py`, run before the editor starts, in `integrations/onlyoffice/editor/`; register OFFICE-25 |
| Which faults a release has, with and without ours | `integrations/onlyoffice/faults.py`, run by `.github/workflows/editor-source-trial.yml`. A fault that the untouched editor we pin no longer shows turns it red: the trial has gone blind |
| The editor's own browser process | the header `Origin-Agent-Cluster: ?1` in `deployment/production/office-onlyoffice.traefik.yaml` and `tools/prepare_ingress.py`; `tests/test_editor_own_process.py`; trial with the real editor `integrations/onlyoffice/own-process-test/trial.py` |
| The source of a drop-down list | `integrations/onlyoffice/source/42-lists-follow.patch`; tried by `integrations/onlyoffice/lock_trial.py sources` |
| Cells cut to another sheet | `integrations/onlyoffice/source/49-cut-names-the-sheet.patch`; tried by `integrations/onlyoffice/cut_trial.py`, run by `.github/workflows/editor-source-trial.yml` |
| An array formula stays whole | `integrations/onlyoffice/source/51-arrays-stay-whole.patch`; tried by `integrations/onlyoffice/array_trial.py` and `model_trial/array-rows.js`, run by `.github/workflows/editor-source-trial.yml` |
| Opening a file while a colleague works in it | `integrations/onlyoffice/source/52-joining-frees-locks.patch`; tried by `integrations/onlyoffice/join_trial.py`, run by `.github/workflows/editor-source-trial.yml` |
| Undo with two people | `integrations/onlyoffice/source/40-undo-own-step.patch`; tried by `integrations/onlyoffice/undo_trial.py` and `lock_trial.py`, run by `.github/workflows/editor-source-trial.yml` |
| Every file opens, whichever script comes first (OFFICE-37) | `integrations/onlyoffice/editor/start/`, made by `integrations/onlyoffice/source/start_files.py`, put in place by `use.py`; tried by `integrations/onlyoffice/start_trial.py` |
| Version history | start page, `VERSIONS-BEGIN` to `VERSIONS-END`; `workspace.js` (`__ufVersions`); the Desk's `linkOf` and `ask` (`place_holder.html`); `tests/test_editor_versions.py`; tried with the real Drive and editor by `integrations/onlyoffice/versions_trial.py` |
| Upstream register | OFFICE-1 to OFFICE-44 |

**Settings:**

| Setting | Value | Where |
|:--|:--|:--|
| Auto-assembly interval | 2 minutes (Drive sees a change in about 3) | editor config file |
| ~~Private views per sheet~~ | ~~at most 20~~ no limit since 30 December 2026 | start page |
| Retry of a refused view | every 4 s, at most 10 per sheet and visit | start page |
| Light/dark answer wait | 0.8 s, then light | start page |
| Region of new and "General" cells | the site's locale (Desk Web Settings `locale`, default India: en-IN); en-IN when Drive does not answer | start page, `workspace.js`, Desk page |
| Open dialog: files changed recently | 10, newest first; search windows 7 days, 30 days, this year, last year; up to 500 results each | `workspace.js` (fixed) |
| Open dialog size | 87% of the width and height | `workspace.js` (fixed) |
| Version history: longest wait for saving | 60 s, then the person stays in the file | start page (fixed) |
| Version history: a change from before the person came | taken as written 30 s after they came, when the server says "nothing newer" and nothing else is heard | start page (fixed) |
| Version history: asked again | every 3 s while it isn't certain | start page (fixed) |
| Version history: wait for Drive's virus scan | asked every half second, 30 s at most, 5 s for one answer | `workspace.js` (fixed) |
| Editor stop time | 5 minutes | stack |
| Safety watch | every 5 minutes; writes down which build of the script runs; the image's own instead of ours is an alarm; disk alarm at 80 %; cache alarm at 2048 MB | `editor-safety.example.json` |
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
