/*
 * Visible cells: extra spaces at the start or end of cell text (P275). A TEMPORARY WORKAROUND, to be removed when
 * ONLYOFFICE fixes ONLYOFFICE/DocumentServer#4041: its AutoFilter trims cell text (and ignores capitals) when it
 * builds the list of values and when it filters (sdkjs v10.0.0.169 cell/model/autofilters.js, `Asc.trim`, which is
 * String.prototype.trim), while a pivot table compares the text exactly. So "MS" and "MS " are one item in the filter
 * and two in the pivot.
 *
 * Owner, 23 December 2026: "1= go, but if the spaces are deliberate for alignment, let user press 'undo' so the spaces
 * remain / 2= for remove, give selection dots so user can choose whichone to remove and which one to retain / remember
 * this is temporary and when onlyoffice fixes, this will go". Screens agreed by the owner on 24 December 2026:
 *
 *   Types "MS " and leaves the cell     the cell shows "MS"; no note; Ctrl+Z once brings "MS " back
 *   A spreadsheet opens with such cells "14 cells have extra spaces at the start or end."   Review, Not now
 *   Review                              list "Extra spaces": one line per different value in each column,
 *                                       Column A · "MS·" → "MS" · 14 cells, all ticked; "Clean ticked", Cancel
 *   After cleaning                      "14 cells cleaned. Ctrl+Z brings them back." (2 seconds)
 *   Right-click, nothing found          "No extra spaces in the selected cells."   OK
 *   Something fails                     "Nothing was changed. Try again."   OK
 *   View-only file                      no note, no menu item
 *
 * "Extra spaces" are what String.prototype.trim removes (the same as the filter): spaces, tabs, line breaks and
 * no-break spaces at either end. Formulas are never touched; nor is text whose trimmed form starts with an apostrophe
 * (the editor would read it as its own text mark). A cleaned cell keeps its text type: if the trimmed text would
 * turn into a number, a date or a formula, it is written as text (with the editor's text mark, as Excel does).
 *
 * The pure parts are tested in tests/onlyoffice_visiblecells.test.js. The two commands (scanCommand, cleanCommand)
 * run inside the editor through callCommand, which sends their source text: they use no names from outside.
 */
(function (root, factory) {
    var core = typeof module === 'object' && module.exports ? require('./core.js') : root.VisibleCells;
    var api = factory(core);
    if (typeof module === 'object' && module.exports) {
        module.exports = api;
    } else {
        root.VisibleCellsSpaces = api;
    }
}(typeof self !== 'undefined' ? self : this, function (core) {
    'use strict';

    // ---- limits and times (fixed here; no admin setting) ----

    var MAX_SCAN_CELLS = 300000;   // cells looked at in one go (on opening, or for a right-clicked range)
    var MAX_LINES = 1000;          // lines in the list "Extra spaces"
    var NOTE_MS = 2000;            // "N cells cleaned. Ctrl+Z brings them back." shows for 2 seconds
    var OPEN_DELAY_MS = 800;       // the check on opening waits until the editor has drawn the sheet

    var DOT = '\u00b7';            // the dot that shows a space in the list
    var NOTE_ID = 'visible-cells-spaces-note';

    // ---- the texts (agreed by the owner, 24 December 2026) ----

    var TEXT = {
        title: 'Extra spaces',
        none: 'No extra spaces in the selected cells.',
        failed: 'Nothing was changed. Try again.'
    };

    function cells(n) {
        return n === 1 ? '1 cell' : n + ' cells';
    }

    /** "14 cells have extra spaces at the start or end." */
    function foundText(n) {
        return cells(n) + (n === 1 ? ' has' : ' have') + ' extra spaces at the start or end.';
    }

    /** "14 cells cleaned. Ctrl+Z brings them back." */
    function cleanedText(n) {
        return cells(n) + ' cleaned. Ctrl+Z brings them back.';
    }

    // ---- what counts as extra spaces ----

    /** True for text with spaces at the start or end that the plugin may clean. */
    function hasExtraSpaces(value) {
        if (typeof value !== 'string' || value.charAt(0) === '=') {
            return false; // not text, or a formula
        }
        var trimmed = value.trim();
        return trimmed !== value && trimmed.charAt(0) !== "'";
    }

    /** The value with every space at its start and end shown as a dot: "MS " -> "MS·". */
    function dotted(value) {
        var text = String(value);
        var start = text.length - text.replace(/^\s+/, '').length;
        var end = text.length - text.replace(/\s+$/, '').length;
        if (start === text.length) {
            return new Array(text.length + 1).join(DOT);
        }
        return new Array(start + 1).join(DOT) + text.slice(start, text.length - end) + new Array(end + 1).join(DOT);
    }

    /** Column A · "MS·" → "MS" · 14 cells */
    function lineText(line) {
        return 'Column ' + core.columnLetters(line.col) + ' ' + DOT + ' "' + dotted(line.value) + '" \u2192 "' +
            String(line.value).trim() + '" ' + DOT + ' ' + cells(line.cells);
    }

    /** After typing: clean only a cell whose text was just changed and now has extra spaces. */
    function shouldTrimTyped(before, after) {
        return typeof after === 'string' && after !== before && hasExtraSpaces(after);
    }

    /** The lines in sheet order, then column, then value. */
    function sortLines(lines, sheetOrder) {
        var order = {};
        (sheetOrder || []).forEach(function (name, i) { order[name] = i; });
        return lines.slice().sort(function (a, b) {
            var sa = order.hasOwnProperty(a.sheet) ? order[a.sheet] : 1e9;
            var sb = order.hasOwnProperty(b.sheet) ? order[b.sheet] : 1e9;
            if (sa !== sb) {
                return sa - sb;
            }
            if (a.col !== b.col) {
                return a.col - b.col;
            }
            return a.value < b.value ? -1 : a.value > b.value ? 1 : 0;
        });
    }

    /**
     * The areas to look at: each {sheet, address} limited to the sheet's used part (a whole column stops at the last
     * used row) and, all together, to `budget` cells (rows beyond it are left out). parts = [{sheet, area, used}] with
     * addresses as the editor gives them. Returns [{sheet, address, r1, c1}].
     */
    function areasToScan(parts, budget) {
        var left = budget === undefined ? MAX_SCAN_CELLS : budget;
        var out = [];
        for (var i = 0; i < parts.length && left > 0; i++) {
            var area = core.parseArea(parts[i].area);
            var used = core.parseArea(parts[i].used || parts[i].area);
            if (!area || !used) {
                continue;
            }
            var a = {
                r1: Math.max(area.r1, used.r1), r2: Math.min(area.r2, used.r2),
                c1: Math.max(area.c1, used.c1), c2: Math.min(area.c2, used.c2)
            };
            if (a.r1 > a.r2 || a.c1 > a.c2) {
                continue;
            }
            var width = a.c2 - a.c1 + 1;
            var rows = Math.min(a.r2 - a.r1 + 1, Math.floor(left / width));
            if (rows < 1) {
                break;
            }
            a.r2 = a.r1 + rows - 1;
            left -= rows * width;
            out.push({ sheet: parts[i].sheet, address: core.areaAddress(a), r1: a.r1, c1: a.c1 });
        }
        return out;
    }

    // ---- commands: run inside the editor, no closures (callCommand sends the source text) ----

    /** The shown sheets, in order, with their used part. */
    function sheetsCommand() {
        var sheets = Api.GetSheets();
        var out = [];
        for (var i = 0; i < sheets.length; i++) {
            if (sheets[i].GetVisible && !sheets[i].GetVisible()) {
                continue;
            }
            var used = sheets[i].GetUsedRange();
            out.push({ sheet: sheets[i].GetName(), used: used ? used.GetAddress(false, false, 'xlA1', false) : 'A1' });
        }
        return out;
    }

    /**
     * Find the cells with extra spaces in Asc.scope.areas ([{sheet, address, r1, c1}]). Returns {cells, lines}: one
     * line {sheet, col, value, cells} per different value in each column (at most Asc.scope.maxLines lines).
     */
    function scanCommand() {
        var scope = Asc.scope;
        var out = { cells: 0, lines: [] };
        var index = {};
        for (var a = 0; a < scope.areas.length; a++) {
            var area = scope.areas[a];
            var sheet = Api.GetSheet(area.sheet);
            if (!sheet) {
                continue;
            }
            var values = sheet.GetRange(area.address).GetFormula();
            if (!Array.isArray(values)) {
                values = [[values]];
            }
            for (var i = 0; i < values.length; i++) {
                for (var j = 0; j < values[i].length; j++) {
                    var v = values[i][j];
                    if (typeof v !== 'string' || v.charAt(0) === '=') {
                        continue;
                    }
                    var t = v.trim();
                    if (t === v || t.charAt(0) === "'") {
                        continue;
                    }
                    var col = area.c1 + j;
                    var key = area.sheet + '\u0001' + col + '\u0001' + v;
                    out.cells++;
                    if (index.hasOwnProperty(key)) {
                        out.lines[index[key]].cells++;
                    } else if (out.lines.length < scope.maxLines) {
                        index[key] = out.lines.length;
                        out.lines.push({ sheet: area.sheet, col: col, value: v, cells: 1 });
                    }
                }
            }
        }
        return out;
    }

    /**
     * Clean the cells of Asc.scope.areas whose sheet, column and text are one of Asc.scope.lines. The cells are read
     * again first, so a cell changed in the meantime (by someone else) is left alone. One command: one undo step.
     * Returns {cleaned, failed}.
     */
    function cleanCommand() {
        var scope = Asc.scope;
        var wanted = {};
        for (var k = 0; k < scope.lines.length; k++) {
            wanted[scope.lines[k].sheet + '\u0001' + scope.lines[k].col + '\u0001' + scope.lines[k].value] = true;
        }
        var result = { cleaned: 0, failed: 0 };
        var read = function (cell) {
            var back = cell.GetValue();
            return back === null || back === undefined ? '' : back;
        };
        for (var a = 0; a < scope.areas.length; a++) {
            var area = scope.areas[a];
            var sheet = Api.GetSheet(area.sheet);
            if (!sheet) {
                continue;
            }
            var values = sheet.GetRange(area.address).GetFormula();
            if (!Array.isArray(values)) {
                values = [[values]];
            }
            for (var i = 0; i < values.length; i++) {
                for (var j = 0; j < values[i].length; j++) {
                    var v = values[i][j];
                    var col = area.c1 + j;
                    if (typeof v !== 'string' || !wanted[area.sheet + '\u0001' + col + '\u0001' + v]) {
                        continue;
                    }
                    var t = v.trim();
                    var cell = sheet.GetRangeByNumber(area.r1 + i - 1, col - 1);
                    if (t === '') {
                        cell.ClearContents(); // the value only: formatting and the rest stay
                    } else {
                        cell.SetValue(t.charAt(0) === '=' ? "'" + t : t);
                        if (read(cell) !== t) {
                            cell.SetValue("'" + t); // keep it text: "12 " stays the text "12", not a number
                        }
                    }
                    if (read(cell) === t) {
                        result.cleaned++;
                    } else {
                        cell.SetValue("'" + v); // put it back as it was
                        result.failed++;
                    }
                }
            }
        }
        return result;
    }

    // ---- typing: the cell just typed in (only where the plugin shares the editor's origin) ----

    /** The active cell of the editor: {sheet, address, r, c, value}; null if it cannot be read. */
    function readActive(api) {
        try {
            var js = api.getJsApi();
            var sheet = js.GetActiveSheet();
            var cell = sheet.GetActiveCell();
            var value = cell.GetFormula();
            return {
                sheet: sheet.GetName(),
                address: cell.GetAddress(false, false, 'xlA1', false),
                r: cell.GetRow(),
                c: cell.GetCol(),
                value: value === null || value === undefined ? '' : String(value)
            };
        } catch (e) {
            return null;
        }
    }

    function readCell(api, where) {
        try {
            var value = api.getJsApi().GetSheet(where.sheet).GetRange(where.address).GetFormula();
            return value === null || value === undefined ? '' : String(value);
        } catch (e) {
            return null;
        }
    }

    /**
     * Listen for the end of typing in a cell. onTyped({sheet, address, r1, c1, col, value}) is called for a cell
     * whose text was just changed and now has extra spaces. Returns stop().
     */
    function attachTyping(editor, onTyped) {
        var api = editor.Asc && editor.Asc.editor;
        var states = editor.Asc && editor.Asc.c_oAscCellEditorState;
        var END = states ? states.editEnd : 0;
        var open = null;
        var onEdit = function (state) {
            var editing = state !== END;
            if (editing && !open) {
                open = readActive(api) || { unreadable: true };
                return;
            }
            if (!editing && open) {
                var start = open;
                open = null;
                if (start.unreadable) {
                    return;
                }
                var after = readCell(api, start);
                if (shouldTrimTyped(start.value, after)) {
                    onTyped({ sheet: start.sheet, address: start.address, r1: start.r, c1: start.c, col: start.c,
                              value: after });
                }
            }
        };
        try {
            api.asc_registerCallback('asc_onEditCell', onEdit);
        } catch (e) {
            return function () {};
        }
        return function () {
            try {
                api.asc_unregisterCallback('asc_onEditCell', onEdit);
            } catch (e) {
                // already gone with the editor
            }
        };
    }

    /** True for a file the person can only view: no note, no menu item. */
    function isViewOnly(info, editor) {
        if (info && info.isViewMode) {
            return true;
        }
        try {
            var api = editor && editor.Asc && editor.Asc.editor;
            if (api && ((api.getViewMode && api.getViewMode()) || (api.isRestrictionView && api.isRestrictionView()))) {
                return true;
            }
        } catch (e) {
            // another origin: the plugin's own information decides
        }
        return false;
    }

    /** "N cells cleaned. Ctrl+Z brings them back." at the bottom of the editor for NOTE_MS. False if not possible. */
    function showPageNote(editor, text, ms, timers) {
        var clock = timers || { set: function (fn, t) { return setTimeout(fn, t); }, clear: function (id) { clearTimeout(id); } };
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
            if (note.visibleCellsTimer) {
                clock.clear(note.visibleCellsTimer);
            }
            note.visibleCellsTimer = clock.set(function () {
                note.visibleCellsTimer = null;
                if (note.parentNode) {
                    note.parentNode.removeChild(note);
                }
            }, ms === undefined ? NOTE_MS : ms);
            return true;
        } catch (e) {
            return false;
        }
    }

    return {
        MAX_SCAN_CELLS: MAX_SCAN_CELLS,
        MAX_LINES: MAX_LINES,
        NOTE_MS: NOTE_MS,
        OPEN_DELAY_MS: OPEN_DELAY_MS,
        TEXT: TEXT,
        foundText: foundText,
        cleanedText: cleanedText,
        hasExtraSpaces: hasExtraSpaces,
        dotted: dotted,
        lineText: lineText,
        shouldTrimTyped: shouldTrimTyped,
        sortLines: sortLines,
        areasToScan: areasToScan,
        sheetsCommand: sheetsCommand,
        scanCommand: scanCommand,
        cleanCommand: cleanCommand,
        attachTyping: attachTyping,
        isViewOnly: isViewOnly,
        showPageNote: showPageNote
    };
}));
