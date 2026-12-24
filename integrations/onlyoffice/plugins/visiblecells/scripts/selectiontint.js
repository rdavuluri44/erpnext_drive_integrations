/*
 * Visible cells: the selection made by Alt+; turns purple, and green once a command is given on it (P275, owner,
 * 23 December 2026: "i asked the selection to turn some purple color so the user knows instantly to apply the command
 * with confidence"; "build it how i asked"; then "doesn't disapper, it stays until other click or some activity").
 *
 *   after Alt+;            the selected areas are purple (fill and border in one pale purple shade)
 *   a command on them      green: Ctrl+C, Ctrl+X, Ctrl+V (also our paste into visible rows), Ctrl+D, Delete, a copy
 *                          or cut from a menu, or a toolbar, menu or Ctrl key change that changes the cells
 *   then                   green stays until the next click or key; then the selection looks as usual again
 *   without a command      the colour goes at once when the selection changes (a click elsewhere, the arrows), on
 *                          Esc, on typing into a cell, and when another sheet is chosen
 *
 * How: nothing is written into the cells (no change to the file, its undo steps or anybody else's screen). The editor
 * draws its selection on a canvas of its own, `ws-canvas-overlay`, above the cells; while the colour is on, that
 * canvas gets a CSS filter (an SVG colour matrix) that paints what is drawn there purple or green and makes the
 * editor's 15% fill a little stronger. The editor keeps drawing the selection itself, so the colour follows
 * scrolling, zoom, frozen panes and resizing with no sums of ours. Only this person's page is coloured. If the canvas
 * is not found (another editor version), there is no colour and everything else works as before.
 *
 * Only where the plugin shares the editor's origin (installed on the document server), like Alt+;. The decision is
 * pure and tested in tests/onlyoffice_visiblecells.test.js.
 */
(function (root, factory) {
    var api = factory();
    if (typeof module === 'object' && module.exports) {
        module.exports = api;
    } else {
        root.VisibleCellsTint = api;
    }
}(typeof self !== 'undefined' ? self : this, function () {
    'use strict';

    // ---- colours and times (fixed here; no admin setting) ----

    var PURPLE = { r: 150, g: 70, b: 220 };   // before a command: "apply the command with confidence"
    var GREEN = { r: 40, g: 175, b: 90 };    // after a command, until the next click or key
    var FILL_ALPHA = 0.15;                   // one shade for the fill and the borders of the selected areas
    var COMMAND_WINDOW_MS = 1500;            // a toolbar or menu click, then a change within this time: a command
    var QUIET_MS = 300;                      // signals right after Alt+; are the selection's own, not a command

    var OVERLAY_ID = 'ws-canvas-overlay';    // the editor's canvas for the selection
    var SHEET_ID = 'ws-canvas-outer';        // the cells' area (clicks there are selection, not commands)
    var FILTER_PREFIX = 'visible-cells-tint-';

    /** The colour matrix that paints everything one colour; the alpha table below sets the shade. */
    function matrixValues(colour) {
        var c = function (v) { return Math.round(v / 255 * 1000) / 1000; };
        return '0 0 0 0 ' + c(colour.r) + '  0 0 0 0 ' + c(colour.g) + '  0 0 0 0 ' + c(colour.b) +
            '  0 0 0 1 0';
    }

    /** Every drawn pixel, fill or border, gets the one shade FILL_ALPHA (owner, 24 December 2026: "make the
     *  boarders match the same shade"); empty pixels (and the faintest edge pixels, under 5%) stay clear. */
    function alphaTable() {
        var values = ['0'];
        for (var i = 1; i < 20; i++) { values.push(String(FILL_ALPHA)); }
        return values.join(' ');
    }

    function lower(event) {
        return typeof event.key === 'string' ? event.key.toLowerCase() : '';
    }

    /** Ctrl+C, Ctrl+X, Ctrl+V, Ctrl+D (Cmd on a Mac) and Delete: a command on the selected cells. */
    function isCommandKey(event) {
        var key = lower(event);
        var code = event.code || '';
        if ((event.ctrlKey || event.metaKey) && !event.altKey) {
            return key === 'c' || key === 'x' || key === 'v' || key === 'd' ||
                code === 'KeyC' || code === 'KeyX' || code === 'KeyV' || code === 'KeyD';
        }
        return key === 'delete' && !event.altKey && !event.shiftKey;
    }

    function isModifierOnly(event) {
        var key = event.key;
        return key === 'Control' || key === 'Shift' || key === 'Alt' || key === 'Meta' || key === 'AltGraph' ||
            key === 'CapsLock' || key === 'OS';
    }

    /**
     * The next state. state = {mode: 'off' | 'purple' | 'green', armedAt, pendingUntil}; ev = {type, now, ...}:
     *   selected                  Alt+; has made the selection
     *   key {event, inField}      a key in the editor (inField: in a dialog's or panel's own field)
     *   mousedown {inSheet}       a press of a mouse button (inSheet: on the cells)
     *   copy / cut / paste        the browser's own events
     *   changed                   the editor's undo list changed (cells or formatting changed)
     *   selection {same}          the selection changed; same: it is still the areas Alt+; selected
     *   sheet / editing           another sheet was chosen / a cell is being typed in
     */
    function next(state, ev) {
        var mode = state ? state.mode : 'off';
        var now = ev.now || 0;
        var off = { mode: 'off' };
        var green = { mode: 'green', armedAt: state && state.armedAt };
        if (ev.type === 'selected') {
            return { mode: 'purple', armedAt: now, pendingUntil: 0 };
        }
        if (mode === 'off') {
            return off;
        }
        if (ev.type === 'sheet' || ev.type === 'editing' || (ev.type === 'selection' && !ev.same)) {
            return off;
        }
        if (ev.type === 'selection') {
            return state;
        }
        if (ev.type === 'copy' || ev.type === 'cut' || ev.type === 'paste') {
            return green;
        }
        if (mode === 'green') {
            if (ev.type === 'mousedown') {
                return off;
            }
            if (ev.type === 'key') {
                var k = ev.event;
                if (isModifierOnly(k) || ev.inField || isCommandKey(k)) {
                    return state; // holding Ctrl, or the same command again: still green
                }
                return off;
            }
            return state; // 'changed': the command's own change
        }
        // purple
        if (ev.type === 'changed') {
            var commanded = now <= (state.pendingUntil || 0) && now - (state.armedAt || 0) >= QUIET_MS;
            return commanded ? green : state;
        }
        if (ev.type === 'mousedown') {
            if (ev.inSheet) {
                return state; // a click on other cells changes the selection: the selection event decides
            }
            return { mode: 'purple', armedAt: state.armedAt, pendingUntil: now + COMMAND_WINDOW_MS };
        }
        if (ev.type === 'key') {
            var e = ev.event;
            if (isModifierOnly(e) || ev.inField) {
                return state;
            }
            if (isCommandKey(e)) {
                return green;
            }
            if (lower(e) === 'escape') {
                return off;
            }
            if (e.ctrlKey || e.metaKey) {
                // another Ctrl key (bold, a format, undo): green once it has changed the cells
                return { mode: 'purple', armedAt: state.armedAt, pendingUntil: now + COMMAND_WINDOW_MS };
            }
            if (typeof e.key === 'string' && e.key.length === 1 && !e.altKey) {
                return off; // typing goes into the active cell, not the selection
            }
            return state; // arrows, Enter, Tab: the selection event decides
        }
        return state;
    }

    // ---- in the editor's page ----

    function overlay(editor) {
        try {
            return editor.document.getElementById(OVERLAY_ID);
        } catch (e) {
            return null;
        }
    }

    /** The SVG filters, once in the editor's page. */
    function ensureFilters(doc) {
        if (doc.getElementById(FILTER_PREFIX + 'purple')) {
            return true;
        }
        var ns = 'http://www.w3.org/2000/svg';
        var svg = doc.createElementNS(ns, 'svg');
        svg.setAttribute('width', '0');
        svg.setAttribute('height', '0');
        svg.setAttribute('aria-hidden', 'true');
        svg.style.cssText = 'position:absolute;width:0;height:0;overflow:hidden;';
        [['purple', PURPLE], ['green', GREEN]].forEach(function (pair) {
            var filter = doc.createElementNS(ns, 'filter');
            filter.setAttribute('id', FILTER_PREFIX + pair[0]);
            filter.setAttribute('color-interpolation-filters', 'sRGB');
            filter.setAttribute('x', '0');
            filter.setAttribute('y', '0');
            filter.setAttribute('width', '100%');
            filter.setAttribute('height', '100%');
            var matrix = doc.createElementNS(ns, 'feColorMatrix');
            matrix.setAttribute('type', 'matrix');
            matrix.setAttribute('values', matrixValues(pair[1]));
            filter.appendChild(matrix);
            var transfer = doc.createElementNS(ns, 'feComponentTransfer');
            var alpha = doc.createElementNS(ns, 'feFuncA');
            alpha.setAttribute('type', 'discrete');
            alpha.setAttribute('tableValues', alphaTable());
            transfer.appendChild(alpha);
            filter.appendChild(transfer);
            svg.appendChild(filter);
        });
        doc.body.appendChild(svg);
        return true;
    }

    /** Show the state on the editor's selection canvas; 'off' takes our filter away again. */
    function paint(editor, mode) {
        var canvas = overlay(editor);
        if (!canvas) {
            return false;
        }
        try {
            if (mode === 'purple' || mode === 'green') {
                ensureFilters(editor.document);
                canvas.style.filter = 'url(#' + FILTER_PREFIX + mode + ')';
            } else if (String(canvas.style.filter || '').indexOf(FILTER_PREFIX) !== -1) {
                canvas.style.filter = '';
            }
            return true;
        } catch (e) {
            return false;
        }
    }

    /** The selection as one text ("Sheet1!A2:C2,A5:C7"), from the editor's Office API; null if it cannot be read. */
    function readSelection(editor) {
        try {
            var api = editor.Asc.editor.getJsApi();
            var areas = api.GetSelection().GetAreas();
            var list = [];
            for (var i = 1; i <= areas.GetCount(); i++) {
                list.push(areas.GetItem(i).GetAddress(false, false, 'xlA1', false));
            }
            return api.GetActiveSheet().GetName() + '!' + list.join(',');
        } catch (e) {
            return null;
        }
    }

    function inField(target) {
        var tag = target && target.tagName;
        return (tag === 'INPUT' || tag === 'TEXTAREA' || !!(target && target.isContentEditable)) &&
            target.id !== 'area_id'; // area_id: the editor's own input for the sheet
    }

    function inSheet(editor, target) {
        try {
            var sheet = editor.document.getElementById(SHEET_ID);
            return !!(sheet && target && sheet.contains(target));
        } catch (e) {
            return false;
        }
    }

    /**
     * Listen in the editor's page. isEditing() tells whether a cell is being typed in. Returns {selected, stop}:
     * selected() after Alt+; has made its selection (the colour goes purple); stop() takes everything away.
     */
    function attach(editor, isEditing, clock) {
        var now = clock || function () { return Date.now(); };
        var state = { mode: 'off' };
        var snapshot = null;
        var api = editor.Asc && editor.Asc.editor;

        var step = function (ev) {
            var before = state.mode;
            ev.now = now();
            state = next(state, ev);
            if (state.mode !== before) {
                paint(editor, state.mode);
                if (state.mode === 'off') {
                    snapshot = null;
                }
            }
        };
        var onKey = function (event) {
            if (state.mode === 'off' || (isEditing && isEditing())) {
                return;
            }
            step({ type: 'key', event: event, inField: inField(event.target) });
        };
        var onMouse = function (event) {
            if (state.mode !== 'off') {
                step({ type: 'mousedown', inSheet: inSheet(editor, event.target) });
            }
        };
        var onClipboard = function (event) {
            if (state.mode !== 'off' && !(isEditing && isEditing())) {
                step({ type: event.type });
            }
        };
        var onSelection = function () {
            if (state.mode !== 'off') {
                var current = readSelection(editor);
                step({ type: 'selection', same: current !== null && current === snapshot });
            }
        };
        var onSheet = function () { step({ type: 'sheet' }); };
        var onChanged = function () {
            if (state.mode !== 'off') {
                step({ type: 'changed' });
            }
        };
        var onEditCell = function () {
            if (isEditing && isEditing()) {
                step({ type: 'editing' });
            }
        };
        var callbacks = [
            ['asc_onSelectionChanged', onSelection],
            ['asc_onActiveSheetChanged', onSheet],
            ['asc_onCanUndoChanged', onChanged],
            ['asc_onEditCell', onEditCell]
        ];
        callbacks.forEach(function (pair) {
            try {
                api.asc_registerCallback(pair[0], pair[1]);
            } catch (e) {
                // that signal is missing in this version: the keys and clicks still decide
            }
        });
        editor.addEventListener('keydown', onKey, true);
        editor.addEventListener('mousedown', onMouse, true);
        ['copy', 'cut', 'paste'].forEach(function (type) {
            editor.addEventListener(type, onClipboard, true);
        });

        return {
            selected: function () {
                snapshot = readSelection(editor);
                if (snapshot === null || !overlay(editor)) {
                    return false; // no colour in this editor version; Alt+; has still done its work
                }
                step({ type: 'selected' });
                return true;
            },
            mode: function () { return state.mode; },
            stop: function () {
                editor.removeEventListener('keydown', onKey, true);
                editor.removeEventListener('mousedown', onMouse, true);
                ['copy', 'cut', 'paste'].forEach(function (type) {
                    editor.removeEventListener(type, onClipboard, true);
                });
                callbacks.forEach(function (pair) {
                    try {
                        api.asc_unregisterCallback(pair[0], pair[1]);
                    } catch (e) {
                        // already gone with the editor
                    }
                });
                paint(editor, 'off');
                state = { mode: 'off' };
            }
        };
    }

    return {
        PURPLE: PURPLE,
        GREEN: GREEN,
        FILL_ALPHA: FILL_ALPHA,
        COMMAND_WINDOW_MS: COMMAND_WINDOW_MS,
        QUIET_MS: QUIET_MS,
        matrixValues: matrixValues,
        alphaTable: alphaTable,
        isCommandKey: isCommandKey,
        next: next,
        paint: paint,
        attach: attach
    };
}));
