/*
 * Visible cells: Alt with the sheet keys, the same on a PC and a thin client (P275, owner, 16 and 20 December 2026).
 *
 *   Alt+PageUp / Alt+PageDown
 *               ONLYOFFICE's own again: the previous / next sheet (owner, 20 December 2026, "all good. go with your
 *               recommend"); only the release of Alt that follows is kept from the editor (no key tips)
 *   Alt+Up / Alt+Down
 *               ONLYOFFICE's own, untouched (drop-down list, pick from list, a column's filter on its heading); only
 *               the release of Alt that follows is kept from the editor, so its key tips do not cover what opened
 *   Ctrl+PageUp / Ctrl+PageDown
 *               not touched here (the file tabs, P277, are given these keys outside this plugin)
 *
 * Alt+Home / Alt+End (16 December 2026) are no longer ours: Chrome takes Alt+Home for its home page. Nothing is posted
 * to the page around the editor any more. While a cell is being typed in, or another window of the editor has the
 * keyboard, every key is left to ONLYOFFICE. It listens in the editor's page (only possible when the plugin is
 * installed on the document server and shares the editor's origin, like Alt+;). The decision is pure and tested in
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

    function keyOf(event) {
        var key = event.key;
        var code = event.keyCode;
        if (key === 'PageUp' || code === 33 || key === 'PageDown' || code === 34) {
            return 'PageUpDown';
        }
        if (key === 'ArrowUp' || key === 'Up' || code === 38 || key === 'ArrowDown' || key === 'Down' || code === 40) {
            return 'UpDown';
        }
        return null;
    }

    /**
     * What a key does: 'quiet' (the key goes on to ONLYOFFICE; only the release of Alt is kept from it) or null (left
     * to ONLYOFFICE altogether). No key is taken from ONLYOFFICE.
     * state: { editing: a cell is being typed in or another editor window has the keyboard }
     */
    function decide(event, state) {
        if (!event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) {
            return null;
        }
        if (!keyOf(event) || (state && state.editing)) {
            return null;
        }
        return 'quiet';
    }

    // ---- in the editor's page ----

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

    /*
     * ONLYOFFICE shows its key tips (letters over the toolbar) when Alt is released with no other key seen in between.
     * After Alt+; (swallowed before ONLYOFFICE sees it) and after Alt+Up / Alt+Down / Alt+PageUp / Alt+PageDown, which
     * go on to ONLYOFFICE, the release of Alt is kept from it (found with real key presses, 16 December 2026: after
     * Alt+; and over a filter window opened with Alt+Down, the key tips showed and the next letter typed went to them).
     */
    var ALT_HANDLED = '__visibleCellsAltHandled';

    function markAltHandled(editor) {
        editor[ALT_HANDLED] = true;
    }

    function isAltRelease(event) {
        return event.key === 'Alt' || event.keyCode === 18;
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
                editing: (isEditing && isEditing()) || busyElsewhere(editor, event.target)
            });
            if (name === 'quiet') {
                markAltHandled(editor); // the key itself goes on to ONLYOFFICE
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
        decide: decide,
        attach: attach,
        markAltHandled: markAltHandled
    };
}));
