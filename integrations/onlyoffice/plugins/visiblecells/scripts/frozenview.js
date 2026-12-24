/*
 * Visible cells: rows above frozen panes that cannot be reached (P272).
 *
 * A file saved while its view was scrolled (for example by Excel, with the sheet's top row at 2 and two rows
 * frozen) opens in ONLYOFFICE with its frozen area starting at that row: row 1 is above it, cannot be scrolled to,
 * and "unhide" does nothing because the row is not hidden. The fix is a view change only: unfreeze, go to the top
 * of the sheet, freeze the same number of rows and columns again, and put the selection back.
 *
 * Reading where the view starts has no documented call: the editor's own sheet-view settings
 * (asc_getSheetViewSettings) are read by shape, not by minified names (register entry OFFICE-9). The fix itself
 * uses the documented Office API (ApiFreezePanes). The decision is pure and tested.
 */
(function (root, factory) {
    var api = factory();
    if (typeof module === 'object' && module.exports) {
        module.exports = api;
    } else {
        root.VisibleCellsFrozenView = api;
    }
}(typeof self !== 'undefined' ? self : this, function () {
    'use strict';

    function columnNumber(letters) {
        var n = 0;
        for (var i = 0; i < letters.length; i++) {
            n = n * 26 + (letters.charCodeAt(i) - 64);
        }
        return n;
    }

    /** "A4" -> {row: 4, col: 1}; null if it is not a cell address. */
    function parseCell(address) {
        var m = /^\$?([A-Z]{1,3})\$?(\d{1,7})$/.exec(String(address || '').toUpperCase());
        return m ? { row: parseInt(m[2], 10), col: columnNumber(m[1]) } : null;
    }

    /**
     * What to do for one sheet. view = {frozen, top: {row, col}, paneTopLeft: "A4"}; hiddenAbove(n) / hiddenLeft(n)
     * say whether every row above row n (every column left of column n) is hidden.
     * Returns {rows, cols} to freeze again from the top, or null to leave the sheet alone.
     */
    function plan(view, hiddenAbove, hiddenLeft) {
        if (!view || !view.frozen || !view.top) {
            return null;
        }
        var top = view.top;
        var pane = parseCell(view.paneTopLeft);
        if (!pane || (top.row <= 1 && top.col <= 1)) {
            return null; // the view starts at A1 (or we cannot tell): nothing is out of reach
        }
        var rows = Math.max(0, pane.row - top.row);
        var cols = Math.max(0, pane.col - top.col);
        var rowsCut = top.row > 1 && rows > 0 && !hiddenAbove(top.row);
        var colsCut = top.col > 1 && cols > 0 && !hiddenLeft(top.col);
        if (!rowsCut && !colsCut) {
            return null; // the rows (columns) above the frozen area are hidden on purpose, or nothing is frozen there
        }
        return { rows: rows, cols: cols };
    }

    /** Read the active sheet's view from the editor's own settings, by shape. Null if not found. */
    function readView(editor) {
        try {
            var api = editor.Asc.editor;
            var settings = api.asc_getSheetViewSettings();
            if (!settings || !settings.asc_getIsFreezePane || !settings.asc_getIsFreezePane()) {
                return { frozen: false };
            }
            var top = { row: 1, col: 1 };
            var paneTopLeft = null;
            Object.keys(settings).forEach(function (key) {
                var value = settings[key];
                if (!value || typeof value !== 'object') {
                    return;
                }
                if (typeof value.r1 === 'number' && typeof value.r2 === 'number' && value.state === undefined) {
                    // the view's top-left cell, 0-based. r1 and r2 keep their names in the built editor; the
                    // column (c1) is renamed, but a range is built as c1, r1, c2, r2: c1 is the key before r1
                    var names = Object.keys(value);
                    var c1 = names[names.indexOf('r1') - 1];
                    var col = typeof value[c1] === 'number' ? value[c1] + 1 : 1;
                    top = { row: value.r1 + 1, col: col };
                } else if (value.state === 'frozen') {
                    Object.keys(value).forEach(function (k) {
                        if (typeof value[k] === 'string' && parseCell(value[k])) {
                            paneTopLeft = value[k]; // the first cell below and right of the frozen area
                        }
                    });
                }
            });
            return { frozen: true, top: top, paneTopLeft: paneTopLeft };
        } catch (e) {
            return null; // another editor version: leave the sheet alone
        }
    }

    return {
        parseCell: parseCell,
        plan: plan,
        readView: readView
    };
}));
