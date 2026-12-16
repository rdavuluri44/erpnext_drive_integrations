/*
 * Visible cells: sheet and file keys, the same on a PC and a thin client (P275, owner, 16 December 2026).
 *
 *   Alt+Up      the previous sheet
 *   Alt+Down    the next sheet; on a filter heading cell it keeps opening that column's filter (ONLYOFFICE's own)
 *   Alt+PageUp / Alt+PageDown
 *               no longer switch sheets; the editor does nothing but tell the page it sits in (window.top) with
 *               {source: 'cloud-editor-keys', type: 'file-tab', step: -1 | 1}, for the file tabs of P277
 *   Ctrl+PageUp / Ctrl+PageDown
 *               unchanged (ONLYOFFICE's own sheet keys)
 *
 * Hidden sheets are skipped; at the first or last sheet Alt+Up / Alt+Down do nothing (as Ctrl+PageUp/PageDown).
 * While a cell is being typed in, or another window of the editor has the keyboard, Alt+Up and Alt+Down are left to
 * ONLYOFFICE. It listens in the editor's page (only possible when the plugin is installed on the document server and
 * shares the editor's origin, like Alt+;). The decision (which key does what) is pure and tested in
 * tests/onlyoffice_visiblecells.test.js.
 */
(function (root, factory) {
    var api = factory();
    if (typeof module === 'object' && module.exports) {
        module.exports = api;
    } else {
        root.VisibleCellsSheetKeys = api;
    }
}(typeof self !== 'undefined' ? self : this, function () {
    'use strict';

    /** The message to the page around the editor (documented in docs/guides/visible-cells.md, section 5). */
    var MESSAGE_SOURCE = 'cloud-editor-keys';

    function arrow(event) {
        var key = event.key;
        var code = event.keyCode;
        if (key === 'ArrowUp' || key === 'Up' || code === 38) {
            return 'Up';
        }
        if (key === 'ArrowDown' || key === 'Down' || code === 40) {
            return 'Down';
        }
        if (key === 'PageUp' || code === 33) {
            return 'PageUp';
        }
        if (key === 'PageDown' || code === 34) {
            return 'PageDown';
        }
        return null;
    }

    /**
     * What a key does: 'previousSheet', 'nextSheet', 'previousFile', 'nextFile', 'filter' (left to ONLYOFFICE, which
     * opens the column's filter) or null (left to ONLYOFFICE).
     * state: { editing: a cell is being typed in or another editor window has the keyboard,
     *          onFilterHeading: function () -> true when the active cell is a filter heading cell }
     */
    function decide(event, state) {
        if (!event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) {
            return null;
        }
        var key = arrow(event);
        if (key === 'PageUp') {
            return 'previousFile';
        }
        if (key === 'PageDown') {
            return 'nextFile';
        }
        if (!key || (state && state.editing)) {
            return null;
        }
        if (key === 'Up') {
            return 'previousSheet';
        }
        if (state && state.onFilterHeading && state.onFilterHeading()) {
            return 'filter'; // ONLYOFFICE opens the column's filter; only the release of Alt is kept from it
        }
        return 'nextSheet';
    }

    /** The next sheet to show from index `from`, skipping hidden ones; -1 when there is none that way. */
    function nextSheet(from, count, step, isHidden) {
        for (var i = from + step; i >= 0 && i < count; i += step) {
            if (!isHidden(i)) {
                return i;
            }
        }
        return -1;
    }

    /** A1-style address (one cell or a range, possibly with a sheet name) as {r1, r2, c1, c2}, or null. */
    function parseRange(address) {
        var m = /^(?:.*!)?\$?([A-Za-z]{1,3})\$?(\d+)(?::\$?([A-Za-z]{1,3})\$?(\d+))?$/.exec(String(address || '').trim());
        if (!m) {
            return null;
        }
        var col = function (letters) {
            var n = 0;
            letters = letters.toUpperCase();
            for (var i = 0; i < letters.length; i++) {
                n = n * 26 + (letters.charCodeAt(i) - 64);
            }
            return n;
        };
        var r1 = parseInt(m[2], 10);
        var c1 = col(m[1]);
        var r2 = m[4] ? parseInt(m[4], 10) : r1;
        var c2 = m[3] ? col(m[3]) : c1;
        return { r1: Math.min(r1, r2), r2: Math.max(r1, r2), c1: Math.min(c1, c2), c2: Math.max(c1, c2) };
    }

    /** True when the cell {r, c} is in the heading row of a filter range (address of the range, heading first). */
    function inHeading(cell, rangeAddress) {
        var range = parseRange(rangeAddress);
        return !!(cell && range && cell.r === range.r1 && cell.c >= range.c1 && cell.c <= range.c2);
    }

    // ---- in the editor's page ----

    /** The active cell as {r, c} (1-based), from the documented Office API. */
    function activeCell(editor) {
        var js = editor.Asc.editor.getJsApi();
        var cell = js.GetActiveSheet().GetActiveCell ? js.GetActiveSheet().GetActiveCell() : null;
        var address = cell ? cell.GetAddress(false, false, 'xlA1', false) : js.GetSelection().GetAddress(false, false, 'xlA1', false);
        var area = parseRange(String(address).split(':')[0]);
        return area ? { r: area.r1, c: area.c1 } : null;
    }

    /**
     * A filter heading cell: the heading row of the sheet's AutoFilter (documented ApiWorksheet.GetAutoFilter) or of a
     * formatted table with its filter buttons shown (asc_getCellInfo().asc_getFormatTableInfo()).
     */
    function onFilterHeading(editor) {
        try {
            var cell = activeCell(editor);
            if (!cell) {
                return false;
            }
            var sheet = editor.Asc.editor.getJsApi().GetActiveSheet();
            var filter = sheet.GetAutoFilter ? sheet.GetAutoFilter() : null;
            if (filter && filter.GetRange && inHeading(cell, filter.GetRange().GetAddress(false, false, 'xlA1', false))) {
                return true;
            }
            var info = editor.Asc.editor.asc_getCellInfo();
            var table = info && info.asc_getFormatTableInfo ? info.asc_getFormatTableInfo() : null;
            if (table && table.asc_getFirstRow() && table.asc_getFilterButton() && inHeading(cell, table.asc_getTableRange())) {
                return true;
            }
        } catch (e) {
            // another editor version: as if it were not a heading cell (Alt+Down then goes to the next sheet)
        }
        return false;
    }

    /** True when the keyboard is in a window or field of the editor's own, not in the sheet. */
    function busyElsewhere(editor, target) {
        var doc = editor.document;
        if (doc.querySelector('.asc-window.modal:not(.hidden)')) {
            var shown = [].some.call(doc.querySelectorAll('.asc-window.modal'), function (w) {
                return w.offsetParent !== null || w.style.display === 'block';
            });
            if (shown) {
                return true;
            }
        }
        var tag = target && target.tagName;
        return (tag === 'INPUT' || tag === 'TEXTAREA' || (target && target.isContentEditable)) && target.id !== 'area_id';
    }

    function showSheet(editor, step) {
        var api = editor.Asc.editor;
        var count = api.asc_getWorksheetsCount();
        var index = nextSheet(api.asc_getActiveWorksheetIndex(), count, step, function (i) {
            return api.asc_isWorksheetHidden(i);
        });
        if (index >= 0) {
            api.asc_showWorksheet(index);
        }
    }

    /*
     * ONLYOFFICE shows its key tips (letters over the toolbar) when Alt is released with no other key seen in between.
     * A key of ours is swallowed before ONLYOFFICE sees it, so the release of Alt that follows is swallowed too
     * (found with real key presses, 16 December 2026: after Alt+Down, and after Alt+; since P253, the key tips showed
     * and the next letter typed went to them).
     */
    var ALT_HANDLED = '__visibleCellsAltHandled';

    function markAltHandled(editor) {
        editor[ALT_HANDLED] = true;
    }

    function isAltRelease(event) {
        return event.key === 'Alt' || event.keyCode === 18;
    }

    function tellPage(editor, step) {
        try {
            editor.top.postMessage({ source: MESSAGE_SOURCE, type: 'file-tab', step: step }, '*');
        } catch (e) {
            // no page around the editor: nothing to tell
        }
    }

    /**
     * Listen in the editor's page. isEditing() tells whether a cell is being typed in. Returns a function that stops
     * listening.
     */
    function attach(editor, isEditing) {
        var onKey = function (event) {
            if (!event.altKey) {
                return;
            }
            var name = decide(event, {
                editing: (isEditing && isEditing()) || busyElsewhere(editor, event.target),
                onFilterHeading: function () { return onFilterHeading(editor); }
            });
            if (!name) {
                return;
            }
            markAltHandled(editor);
            if (name === 'filter') {
                return; // the key itself goes on to ONLYOFFICE
            }
            event.preventDefault();
            event.stopImmediatePropagation();
            try {
                if (name === 'previousSheet' || name === 'nextSheet') {
                    showSheet(editor, name === 'nextSheet' ? 1 : -1);
                } else {
                    tellPage(editor, name === 'nextFile' ? 1 : -1);
                }
            } catch (e) {
                if (editor.console) {
                    editor.console.warn('Visible cells: sheet keys: ' + e);
                }
            }
        };
        var onAltDown = function (event) {
            if (isAltRelease(event) && !event.repeat) {
                editor[ALT_HANDLED] = false;
            }
        };
        var onKeyUp = function (event) {
            if (isAltRelease(event) && editor[ALT_HANDLED]) {
                editor[ALT_HANDLED] = false;
                event.preventDefault();
                event.stopImmediatePropagation();
            }
        };
        editor.addEventListener('keydown', onAltDown, true);
        editor.addEventListener('keydown', onKey, true);
        editor.addEventListener('keyup', onKeyUp, true);
        return function () {
            editor.removeEventListener('keydown', onAltDown, true);
            editor.removeEventListener('keydown', onKey, true);
            editor.removeEventListener('keyup', onKeyUp, true);
        };
    }

    return {
        MESSAGE_SOURCE: MESSAGE_SOURCE,
        decide: decide,
        nextSheet: nextSheet,
        parseRange: parseRange,
        inHeading: inHeading,
        attach: attach,
        markAltHandled: markAltHandled
    };
}));
