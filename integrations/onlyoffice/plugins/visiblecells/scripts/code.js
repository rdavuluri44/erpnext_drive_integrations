/*
 * Visible cells: select only the visible cells of a filtered sheet (Alt+;, as in Excel), and paste or fill
 * into the visible rows only. Pure logic is in core.js (window.VisibleCells).
 */
(function (window) {
    'use strict';

    var plugin = window.Asc.plugin;
    var core = window.VisibleCells;

    // The most hidden rows a single command looks through: a whole-column selection on a large sheet stays fast.
    var MAX_SCAN_ROWS = 200000;
    // A selection of more separate areas than this is refused rather than slowing the editor down.
    var MAX_AREAS = 5000;

    var TEXT = {
        select: 'Select visible cells (Alt+;)',
        paste: 'Paste into visible rows',
        fill: 'Fill down into visible rows',
        pasteTitle: 'Paste into visible rows',
        nothingVisible: 'The selection has no visible cells.',
        tooMany: 'The selection breaks into too many separate areas. Select fewer rows and try again.',
        notEnoughRows: 'The sheet ends before every pasted row found a visible row.',
        notEnoughColumns: 'The sheet ends before every pasted column found a visible column.',
        nothingToFill: 'Select at least two visible rows: the first is copied into the others.',
        emptyPaste: 'There is nothing to paste.'
    };

    // ---- commands: run inside the editor, no closures (callCommand sends the source text) ----

    /** Read the selection, its hidden rows and columns, and the used part of the sheet. */
    function inspectCommand() {
        var scope = Asc.scope;
        var sheet = Api.GetActiveSheet();
        var selection = Api.GetSelection();
        var areasApi = selection.GetAreas();
        var areas = [];
        for (var i = 1; i <= areasApi.GetCount(); i++) {
            areas.push(areasApi.GetItem(i).GetAddress(false, false, 'xlA1', false));
        }
        var used = sheet.GetUsedRange();
        var usedAddress = used ? used.GetAddress(false, false, 'xlA1', false) : 'A1';
        // rows and columns to look at, as given by the plugin (1-based, inclusive)
        var hiddenRows = [];
        var row;
        var visibleFound = 0;
        for (row = scope.r1; row <= scope.r2; row++) {
            if (sheet.GetRange(row + ':' + row).GetHidden()) {
                hiddenRows.push(row);
            } else {
                visibleFound++;
                if (scope.needVisible && visibleFound >= scope.needVisible) {
                    break;
                }
            }
        }
        var hiddenCols = [];
        for (var col = scope.c1; col <= scope.c2; col++) {
            var letters = '';
            var n = col;
            while (n > 0) {
                var m = (n - 1) % 26;
                letters = String.fromCharCode(65 + m) + letters;
                n = Math.floor((n - 1) / 26);
            }
            if (sheet.GetRange(letters + ':' + letters).GetHidden()) {
                hiddenCols.push(col);
            }
        }
        return {
            sheet: sheet.GetName(),
            areas: areas,
            used: usedAddress,
            hiddenRows: hiddenRows,
            hiddenCols: hiddenCols,
            scannedTo: row
        };
    }

    /** Read only the selection and the used range (no row scan). */
    function selectionCommand() {
        var sheet = Api.GetActiveSheet();
        var areasApi = Api.GetSelection().GetAreas();
        var areas = [];
        for (var i = 1; i <= areasApi.GetCount(); i++) {
            areas.push(areasApi.GetItem(i).GetAddress(false, false, 'xlA1', false));
        }
        var used = sheet.GetUsedRange();
        return { sheet: sheet.GetName(), areas: areas, used: used ? used.GetAddress(false, false, 'xlA1', false) : 'A1' };
    }

    /**
     * Select a list of areas ("A2:C2,A5:C7"). The Office API reads a selection of several areas (GetSelection,
     * GetAreas) but has no call that makes one; ApiRange.Select() selects the range's own areas, so the first
     * range is given the others as its areas. The editor's range objects are found by their type, not by name.
     */
    function selectCommand() {
        var sheet = Api.GetActiveSheet();
        var list = Asc.scope.address.split(',');
        var sample = Api.GetSelection();
        var kind = sample && sample.areas && sample.areas[0] && sample.areas[0].constructor;
        if (!kind) {
            return 'unsupported';
        }
        var inner = function (range) {
            var keys = Object.keys(range);
            for (var k = 0; k < keys.length; k++) {
                if (keys[k] !== 'areas' && range[keys[k]] instanceof kind) {
                    return range[keys[k]];
                }
            }
            return null;
        };
        var first = sheet.GetRange(list[0]);
        var areas = [];
        for (var i = 0; i < list.length; i++) {
            var part = inner(i === 0 ? first : sheet.GetRange(list[i]));
            if (!part) {
                return 'unsupported';
            }
            areas.push(part);
        }
        first.areas = areas;
        first.Select();
        var count = Api.GetSelection().GetAreas().GetCount();
        return count === list.length ? 'ok' : 'partial:' + count;
    }

    /** Read the values (formulas where a cell has one) of one row of cells. */
    function readRowCommand() {
        var scope = Asc.scope;
        var sheet = Api.GetActiveSheet();
        var cells = [];
        for (var i = 0; i < scope.cols.length; i++) {
            var cell = sheet.GetRangeByNumber(scope.row - 1, scope.cols[i] - 1);
            var formula = cell.GetFormula();
            var value = typeof formula === 'string' && formula.charAt(0) === '=' ? formula : cell.GetValue();
            cells.push({ c: scope.cols[i], value: value === null || value === undefined ? '' : String(value) });
        }
        return cells;
    }

    /** Write cells: [{r, c, value}]. One command, so one undo step. */
    function writeCommand() {
        var sheet = Api.GetActiveSheet();
        var cells = Asc.scope.cells;
        for (var i = 0; i < cells.length; i++) {
            var cell = sheet.GetRangeByNumber(cells[i].r - 1, cells[i].c - 1);
            if (cells[i].value === '') {
                // the value only: formatting, comments, validation and conditional formatting stay
                cell.ClearContents();
            } else {
                cell.SetValue(cells[i].value);
            }
        }
        return cells.length;
    }

    // ---- running commands one at a time (the plugin has one command slot) ----

    var queue = Promise.resolve();

    function run(command, scope, recalc) {
        queue = queue.then(function () {
            return new Promise(function (resolve) {
                window.Asc.scope = scope || {};
                plugin.callCommand(command, false, !!recalc, function (result) {
                    resolve(result);
                });
            });
        });
        return queue;
    }

    function notify(message) {
        // a short message in the editor; plain text only
        try {
            plugin.executeMethod('ShowError', [message, 0]);
        } catch (e) {
            if (window.console) {
                window.console.warn('Visible cells: ' + message);
            }
        }
    }

    // ---- the actions ----

    function boundsOf(areas) {
        var parsed = areas.map(core.parseArea).filter(Boolean);
        if (!parsed.length) {
            return null;
        }
        return {
            areas: parsed,
            r1: Math.min.apply(null, parsed.map(function (a) { return a.r1; })),
            r2: Math.max.apply(null, parsed.map(function (a) { return a.r2; })),
            c1: Math.min.apply(null, parsed.map(function (a) { return a.c1; })),
            c2: Math.max.apply(null, parsed.map(function (a) { return a.c2; }))
        };
    }

    /** The selection with its hidden rows and columns, limited to the used part of the sheet. */
    function inspect() {
        return run(selectionCommand).then(function (sel) {
            var bounds = sel && boundsOf(sel.areas);
            if (!bounds) {
                return null;
            }
            var used = core.parseArea(sel.used) || { r2: 1, c2: 1 };
            var lastRow = Math.max(used.r2, bounds.r1);
            var lastCol = Math.max(used.c2, bounds.c1);
            var scope = {
                r1: bounds.r1,
                r2: Math.min(bounds.r2, lastRow, bounds.r1 + MAX_SCAN_ROWS),
                c1: bounds.c1,
                c2: Math.min(bounds.c2, lastCol)
            };
            return run(inspectCommand, scope).then(function (info) {
                info.bounds = bounds;
                info.limit = { lastRow: scope.r2, lastCol: scope.c2 };
                return info;
            });
        });
    }

    function selectVisible() {
        return inspect().then(function (info) {
            if (!info) {
                return;
            }
            var result = core.visibleBlocks(info.bounds.areas, info.hiddenRows, info.hiddenCols, info.limit);
            if (!result.blocks.length) {
                notify(TEXT.nothingVisible);
                return;
            }
            if (result.blocks.length > MAX_AREAS) {
                notify(TEXT.tooMany);
                return;
            }
            var address = result.blocks.map(core.areaAddress).join(',');
            var rows = core.rowsOf(result.blocks).length;
            return run(selectCommand, { address: address }).then(function (done) {
                if (done === 'ok') {
                    showNote(core.visibleRowsNote(rows));
                }
                return done;
            });
        });
    }

    /*
     * A short note in the editor's page for about 3 seconds (P275, owner, 20 December 2026: the selection alone looked
     * too subtle). Only the page shows it: the file and the cells' formatting are not touched. Only where the plugin
     * shares the editor's origin (installed on the document server); from the marketplace there is no note.
     */
    var NOTE_ID = 'visible-cells-note';
    var NOTE_MS = 3000;
    var noteTimer = null;

    function showNote(text) {
        var editor = editorWindow();
        if (!editor) {
            return;
        }
        try {
            var doc = editor.document;
            var note = doc.getElementById(NOTE_ID);
            if (!note) {
                note = doc.createElement('div');
                note.id = NOTE_ID;
                note.setAttribute('role', 'status');
                note.setAttribute('aria-live', 'polite');
                note.style.cssText = 'position:fixed;left:50%;bottom:56px;transform:translateX(-50%);z-index:10000;' +
                    'padding:8px 16px;border-radius:4px;background:#1f3a5f;color:#ffffff;font:13px Arial,sans-serif;' +
                    'box-shadow:0 2px 8px rgba(0,0,0,.3);pointer-events:none;';
                doc.body.appendChild(note);
            }
            note.textContent = text;
            if (noteTimer) {
                window.clearTimeout(noteTimer);
            }
            noteTimer = window.setTimeout(function () {
                noteTimer = null;
                if (note.parentNode) {
                    note.parentNode.removeChild(note);
                }
            }, NOTE_MS);
        } catch (e) {
            // the note is a help only: Alt+; has done its work
        }
    }

    /** Paste a table of text into the visible rows, from the first selected cell down. */
    function pasteVisible(text) {
        var table = core.parseTable(text || '');
        if (!table.length) {
            notify(TEXT.emptyPaste);
            return Promise.resolve();
        }
        var width = table.reduce(function (w, row) { return Math.max(w, row.length); }, 0);
        return inspect().then(function (info) {
            if (!info) {
                return;
            }
            var start = { r: info.bounds.r1, c: info.bounds.c1 };
            var selected = core.visibleBlocks(info.bounds.areas, info.hiddenRows, info.hiddenCols, info.limit);
            var selectedRows = core.rowsOf(selected.blocks);
            var plan;
            if (table.length === 1 && selectedRows.length > 1) {
                // one copied row into a taller selection: it goes into every visible row of the selection
                plan = { cells: [] };
                var cols = core.colsOf(selected.blocks).slice(0, Math.max(width, 1));
                selectedRows.forEach(function (r) {
                    table[0].forEach(function (value, j) {
                        if (j < cols.length) {
                            plan.cells.push({ r: r, c: cols[j], value: value });
                        }
                    });
                });
                return run(writeCommand, { cells: plan.cells }, true);
            }
            // more rows than the selection shows: look further down for visible rows
            return run(inspectCommand, {
                r1: start.r,
                r2: Math.min(core.MAX_ROWS, start.r + MAX_SCAN_ROWS),
                c1: start.c,
                c2: Math.min(core.MAX_COLS, start.c + width * 4 + 16),
                needVisible: table.length
            }).then(function (more) {
                plan = core.planPaste(table, start, more.hiddenRows, more.hiddenCols, more.scannedTo, core.MAX_COLS);
                if (plan.error === 'not-enough-rows') {
                    notify(TEXT.notEnoughRows);
                    return;
                }
                if (plan.error) {
                    notify(TEXT.notEnoughColumns);
                    return;
                }
                return run(writeCommand, { cells: plan.cells }, true);
            });
        });
    }

    /** Copy the first visible row of the selection into its other visible rows (formulas adjusted). */
    function fillVisible() {
        return inspect().then(function (info) {
            if (!info) {
                return;
            }
            var selected = core.visibleBlocks(info.bounds.areas, info.hiddenRows, info.hiddenCols, info.limit);
            var rows = core.rowsOf(selected.blocks);
            var cols = core.colsOf(selected.blocks);
            if (rows.length < 2) {
                notify(TEXT.nothingToFill);
                return;
            }
            return run(readRowCommand, { row: rows[0], cols: cols }).then(function (source) {
                var cells = core.planFill(source, rows[0], rows.slice(1));
                return run(writeCommand, { cells: cells }, true);
            });
        });
    }

    // ---- the paste window (works wherever the plugin runs, also without keyboard access) ----

    var pasteWindow = null;

    function openPasteWindow() {
        if (pasteWindow) {
            return;
        }
        pasteWindow = new window.Asc.PluginWindow();
        pasteWindow.attachEvent('visiblecellsPaste', function (text) {
            closePasteWindow();
            pasteVisible(text);
        });
        pasteWindow.attachEvent('visiblecellsCancel', closePasteWindow);
        pasteWindow.show({
            url: 'paste.html',
            description: TEXT.pasteTitle,
            isVisual: true,
            isModal: true,
            isInsideMode: false,
            EditorsSupport: ['cell'],
            size: [420, 200],
            buttons: []
        });
    }

    function closePasteWindow() {
        if (pasteWindow) {
            plugin.executeMethod('CloseWindow', [pasteWindow.id]);
            pasteWindow = null;
        }
    }

    plugin.button = function (id, windowId) {
        if (pasteWindow && windowId === pasteWindow.id) {
            closePasteWindow();
        }
    };

    // ---- keyboard (only where the plugin shares the editor's origin: installed on the document server) ----

    function editorWindow() {
        try {
            var parent = window.parent;
            if (parent && parent !== window && parent.document && parent.Asc && parent.Asc.editor) {
                return parent;
            }
        } catch (e) {
            // another origin (for example installed from the marketplace): no keyboard shortcut, menus only
        }
        return null;
    }

    /** True while the selection is made of more than one area (as Alt+; leaves it). */
    function hasSeveralAreas(editor) {
        try {
            var api = editor.Asc.editor.getJsApi();
            return api.GetSelection().GetAreas().GetCount() > 1;
        } catch (e) {
            return false;
        }
    }

    var editingCell = false;

    function attachKeyboard() {
        var editor = editorWindow();
        if (!editor) {
            return false;
        }
        var states = editor.Asc.c_oAscCellEditorState;
        try {
            // the editor says when a cell is being typed in: Alt+; and Ctrl+D are then left to it
            editor.Asc.editor.asc_registerCallback('asc_onEditCell', function (state) {
                editingCell = !states || state !== states.editEnd;
            });
        } catch (e) {
            editingCell = false;
        }
        var onKey = function (event) {
            if (editingCell) {
                return;
            }
            var semicolon = event.code === 'Semicolon' || event.key === ';';
            if (event.altKey && !event.ctrlKey && !event.metaKey && semicolon) {
                event.preventDefault();
                event.stopImmediatePropagation();
                // P275: the release of Alt that follows must not show ONLYOFFICE's key tips (scripts/sheetkeys.js)
                if (window.VisibleCellsSheetKeys) {
                    window.VisibleCellsSheetKeys.markAltHandled(editor);
                }
                selectVisible();
            } else if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey &&
                       (event.code === 'KeyD' || event.key === 'd' || event.key === 'D') && hasSeveralAreas(editor)) {
                event.preventDefault();
                event.stopImmediatePropagation();
                fillVisible();
            }
        };
        var onPaste = function (event) {
            if (editingCell || !hasSeveralAreas(editor) || !event.clipboardData) {
                return;
            }
            var text = event.clipboardData.getData('text/plain');
            if (!text) {
                return;
            }
            event.preventDefault();
            event.stopImmediatePropagation();
            pasteVisible(text);
        };
        editor.addEventListener('keydown', onKey, true);
        editor.addEventListener('paste', onPaste, true);
        // P272: Tab, arrows, Enter and C in the filter window (scripts/filterkeys.js)
        var filterKeys = window.VisibleCellsFilterKeys ? window.VisibleCellsFilterKeys.attach(editor) : null;
        // P275: no key tips after Alt with ONLYOFFICE's own sheet, list and filter keys (scripts/sheetkeys.js)
        var sheetKeys = window.VisibleCellsSheetKeys ?
            window.VisibleCellsSheetKeys.attach(editor, function () { return editingCell; }) : null;
        // P272: frozen panes that leave rows above them out of reach (scripts/frozenview.js)
        watchFrozenView(editor);
        // the plugin can be switched off while the file stays open: take the shortcut away with it
        window.addEventListener('pagehide', function () {
            editor.removeEventListener('keydown', onKey, true);
            editor.removeEventListener('paste', onPaste, true);
            if (filterKeys) {
                filterKeys();
            }
            if (sheetKeys) {
                sheetKeys();
            }
        });
        return true;
    }

    // ---- frozen panes that hide the rows above them (P272; scripts/frozenview.js) ----

    /** Read whether rows 1..top-1 and columns 1..left-1 are all hidden (at most 1,000 of each are looked at). */
    function hiddenEdgesCommand() {
        var sheet = Api.GetActiveSheet();
        var scope = Asc.scope;
        var rows = true;
        var cols = true;
        var r;
        for (r = 1; r < Math.min(scope.top, 1001); r++) {
            if (!sheet.GetRange(r + ':' + r).GetHidden()) {
                rows = false;
                break;
            }
        }
        for (var c = 1; c < Math.min(scope.left, 1001); c++) {
            var letters = '';
            var n = c;
            while (n > 0) {
                letters = String.fromCharCode(65 + (n - 1) % 26) + letters;
                n = Math.floor((n - 1) / 26);
            }
            if (!sheet.GetRange(letters + ':' + letters).GetHidden()) {
                cols = false;
                break;
            }
        }
        return { rowsHidden: rows, colsHidden: cols };
    }

    /** Freeze the same rows and columns again from the top of the sheet; the selection is put back. */
    function refreezeCommand() {
        var sheet = Api.GetActiveSheet();
        var scope = Asc.scope;
        var selection = Api.GetSelection();
        var address = selection ? selection.GetAddress(false, false, 'xlA1', false) : 'A1';
        var panes = sheet.GetFreezePanes();
        panes.Unfreeze();
        sheet.GetRange('A1').Select(); // the view goes back to the top of the sheet
        if (scope.rows > 0 && scope.cols > 0) {
            panes.FreezeAt(sheet.GetRangeByNumber(0, 0).GetAddress(false, false) + ':' +
                           sheet.GetRangeByNumber(scope.rows - 1, scope.cols - 1).GetAddress(false, false));
        } else if (scope.rows > 0) {
            panes.FreezeRows(scope.rows);
        } else {
            panes.FreezeColumns(scope.cols);
        }
        sheet.GetRange(address).Select();
        return address;
    }

    function fixFrozenView(editor) {
        var frozen = window.VisibleCellsFrozenView;
        var view = frozen && frozen.readView(editor);
        var no = function () { return false; };
        if (!view || !frozen.plan(view, no, no)) {
            return Promise.resolve(null);
        }
        return run(hiddenEdgesCommand, { top: view.top.row, left: view.top.col }).then(function (edges) {
            var todo = frozen.plan(view, function () { return edges.rowsHidden; },
                                   function () { return edges.colsHidden; });
            return todo ? run(refreezeCommand, todo).then(function () { return todo; }) : null;
        });
    }

    function watchFrozenView(editor) {
        var check = function () {
            setTimeout(function () {
                fixFrozenView(editor);
            }, 300); // after the editor has drawn the sheet
        };
        try {
            editor.Asc.editor.asc_registerCallback('asc_onActiveSheetChanged', check);
        } catch (e) {
            // no sheet-change event in this version: the check runs when the file opens only
        }
        check();
    }

    // ---- menus ----

    function contextItems() {
        return [
            { id: 'visiblecells-select', text: TEXT.select, separator: true },
            { id: 'visiblecells-paste', text: TEXT.paste },
            { id: 'visiblecells-fill', text: TEXT.fill }
        ];
    }

    plugin.init = function () {
        plugin.keyboard = attachKeyboard();
        plugin.attachEvent('onContextMenuShow', function (options) {
            var items = options && (options.type === 'Selection' || options.type === 'Target') ? contextItems() : [];
            plugin.executeMethod('AddContextMenuItem', [{ guid: plugin.info.guid, items: items }]);
        });
        plugin.attachContextMenuClickEvent('visiblecells-select', selectVisible);
        plugin.attachContextMenuClickEvent('visiblecells-paste', openPasteWindow);
        plugin.attachContextMenuClickEvent('visiblecells-fill', fillVisible);
    };

    plugin.onThemeChanged = function (theme) {
        plugin.onThemeChangedBase(theme);
    };

    // for tests and the browser console
    window.VisibleCellsPlugin = {
        selectVisible: selectVisible,
        pasteVisible: pasteVisible,
        fillVisible: fillVisible,
        fixFrozenView: function () { var editor = editorWindow(); return editor ? fixFrozenView(editor) : null; }
    };
}(window));
