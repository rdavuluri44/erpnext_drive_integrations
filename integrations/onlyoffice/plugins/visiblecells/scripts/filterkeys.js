/*
 * Visible cells: keyboard use of the spreadsheet's filter window (the drop-down of an AutoFilter button), P272.
 *
 * ONLYOFFICE's filter window has a search box, a list of values and a menu (sort, filters, Clear, Reapply). With
 * the keyboard alone, Tab does not reach the menu and there is no key that clears the column's filter. This part
 * adds that, as agreed in the key table (docs/guides/visible-cells.md, section 3):
 *
 *   search box --Tab--> value list --Tab--> menu --Tab--> search box   (Shift+Tab goes the other way)
 *
 * It listens in the editor's page (only possible when the plugin is installed on the document server and shares
 * the editor's origin, like Alt+;) and drives the window's own controls: the same focus, menu items, Clear and OK
 * that a mouse would use. Nothing of ONLYOFFICE's own is changed. If the window is not found (another editor
 * version), every key keeps its normal behaviour.
 *
 * The decision table (which key does what where) is pure and tested in tests/onlyoffice_visiblecells.test.js.
 */
(function (root, factory) {
    var api = factory();
    if (typeof module === 'object' && module.exports) {
        module.exports = api;
    } else {
        root.VisibleCellsFilterKeys = api;
    }
}(typeof self !== 'undefined' ? self : this, function () {
    'use strict';

    // ---- the key table (pure) ----

    /** A key event as a name, or null for keys this part leaves alone. */
    function keyName(event) {
        if (event.ctrlKey || event.altKey || event.metaKey) {
            return null;
        }
        var key = event.key;
        var code = event.keyCode;
        if (key === 'Tab' || code === 9) {
            return event.shiftKey ? 'ShiftTab' : 'Tab';
        }
        if (event.shiftKey) {
            // Shift+C types a capital in the search box and does nothing elsewhere
            return null;
        }
        if (key === 'Enter' || code === 13) {
            return 'Enter';
        }
        if (key === 'Escape' || key === 'Esc' || code === 27) {
            return 'Escape';
        }
        if (key === 'ArrowUp' || key === 'Up' || code === 38) {
            return 'Up';
        }
        if (key === 'ArrowDown' || key === 'Down' || code === 40) {
            return 'Down';
        }
        if (key === 'ArrowLeft' || key === 'Left' || code === 37) {
            return 'Left';
        }
        if (key === 'ArrowRight' || key === 'Right' || code === 39) {
            return 'Right';
        }
        if (key === 'c' || key === 'C' || (!key && code === 67)) {
            return 'C';
        }
        return null;
    }

    /*
     * What a key does in each part of the window. A missing entry means: leave the key to ONLYOFFICE (typing in the
     * search box, arrows and Space in the value list, Esc closing the window without applying).
     */
    var TABLE = {
        search: { Tab: 'focusList', ShiftTab: 'focusMenu', Down: 'focusList', Enter: 'apply' },
        list: { Tab: 'focusMenu', ShiftTab: 'focusSearch', Enter: 'apply', C: 'clear' },
        menu: { Tab: 'focusSearch', ShiftTab: 'focusList', Up: 'menuPrevious', Down: 'menuNext', Enter: 'menuPick',
                Right: 'menuOpen', C: 'clear' },
        submenu: { Tab: 'focusSearch', ShiftTab: 'focusList', Up: 'menuPrevious', Down: 'menuNext', Enter: 'menuPick',
                   Left: 'menuBack', Escape: 'menuBack', C: 'clear' },
        other: { Tab: 'focusSearch', ShiftTab: 'focusMenu' }
    };

    /** The action for a key in a part of the window ('search', 'list', 'menu', 'submenu', 'other'), or null. */
    function action(zone, key) {
        var row = TABLE[zone];
        return (row && key && row[key]) || null;
    }

    /** The next index in a list of n items, wrapping round; -1 (nothing yet) starts at the first or the last. */
    function step(index, n, forward) {
        if (n <= 0) {
            return -1;
        }
        if (index < 0) {
            return forward ? 0 : n - 1;
        }
        return forward ? (index + 1) % n : (index - 1 + n) % n;
    }

    // ---- the window (in the editor's page) ----

    /** The open filter window of the spreadsheet editor, or null. */
    function openDialog(editor) {
        try {
            var holder = editor.SSE && editor.SSE.getController && editor.SSE.getController('DocumentHolder');
            var dlg = holder && holder.dlgFilter;
            if (dlg && dlg.$window && dlg.input && dlg.cellsList && dlg.filtersMenu && dlg.isVisible && dlg.isVisible()) {
                return dlg;
            }
        } catch (e) {
            // another editor version: leave every key alone
        }
        return null;
    }

    function el(cmp) {
        var $el = cmp && (cmp.cmpEl || cmp.$el);
        return $el && $el[0] ? $el[0] : null;
    }

    function inside(container, node) {
        return !!(container && node && (container === node || container.contains(node)));
    }

    function visible(node) {
        return !!(node && node.offsetParent !== null);
    }

    /** The <ul> of the main menu. */
    function menuRoot(dlg) {
        var root = el(dlg.filtersMenu);
        if (root && root.tagName !== 'UL') {
            root = root.querySelector('ul.dropdown-menu') || root;
        }
        return root;
    }

    /** The links of the usable items of a menu list: visible, not a separator, not switched off. */
    function menuLinks(ul) {
        var links = [];
        if (!ul) {
            return links;
        }
        for (var i = 0; i < ul.children.length; i++) {
            var li = ul.children[i];
            if (li.tagName !== 'LI' || /\b(divider|disabled)\b/.test(li.className) || !visible(li)) {
                continue;
            }
            var a = li.querySelector(':scope > a');
            if (a) {
                links.push(a);
            }
        }
        return links;
    }

    function zoneOf(dlg, target) {
        if (inside(el(dlg.input), target)) {
            return 'search';
        }
        if (inside(el(dlg.cellsList), target)) {
            return 'list';
        }
        var root = menuRoot(dlg);
        if (inside(el(dlg.filtersMenu), target)) {
            var ul = target.closest ? target.closest('ul') : null;
            return ul && ul !== root ? 'submenu' : 'menu';
        }
        return inside(el(dlg), target) || inside(dlg.$window[0], target) ? 'other' : null;
    }

    function focusSearch(dlg) {
        dlg.input.focus();
    }

    function focusList(dlg) {
        var list = dlg.cellsList;
        list.focus();
        // nothing marked yet: mark the first value ("Select all"), so Space works at once; no tick changes
        if (list.getSelectedRec && !list.getSelectedRec() && list.selectByIndex && list.store && list.store.length) {
            var rec = list.selectByIndex(0, true);
            if (rec && list.scrollToRecord) {
                list.scrollToRecord(rec);
            }
        }
    }

    function focusMenu(dlg) {
        var links = menuLinks(menuRoot(dlg));
        if (!links.length) {
            return;
        }
        // leaving the search box: the editor hands focus back to the sheet when that box loses focus to a link,
        // so let it lose focus first, then move to the menu (checked on 10.0.0 build 169)
        var doc = links[0].ownerDocument;
        if (doc.activeElement && doc.activeElement.tagName === 'INPUT' && inside(el(dlg.input), doc.activeElement)) {
            doc.activeElement.blur();
        }
        links[0].focus();
    }

    function menuMove(target, forward) {
        var ul = target.closest('ul');
        var links = menuLinks(ul);
        var next = links[step(links.indexOf(target.closest('li') && target.closest('li').querySelector(':scope > a')),
                              links.length, forward)];
        if (next) {
            next.focus();
        }
    }

    /** Open the sub-menu of the focused item (Number filter, Text filter, ...) and focus its first item. */
    function menuOpen(target) {
        var li = target.closest('li');
        if (!li || !/\bdropdown-submenu\b/.test(li.className)) {
            return false;
        }
        var a = li.querySelector(':scope > a');
        a.click(); // the item's own click: shows its sub-menu
        setTimeout(function () {
            var links = menuLinks(li.querySelector(':scope > ul'));
            if (links.length) {
                links[0].focus();
            }
        }, 260); // the menu shows a sub-menu 200 ms after the click
        return true;
    }

    function menuPick(target) {
        if (menuOpen(target)) {
            return;
        }
        var li = target.closest('li');
        var a = li && li.querySelector(':scope > a');
        if (a) {
            a.click(); // as a mouse click: sorts, opens the filter's own window, clears or reapplies
        }
    }

    function menuBack(target) {
        var sub = target.closest('ul');
        var li = sub && sub.parentElement && sub.parentElement.closest('li');
        if (li) {
            li.classList.remove('over');
            var a = li.querySelector(':scope > a');
            if (a) {
                a.focus();
            }
        }
    }

    /** Clear this column's filter: the menu's own Clear item, when it is there and switched on. */
    function clear(dlg) {
        var li = el(dlg.miClear);
        if (!li || /\bdisabled\b/.test(li.className) || !visible(li)) {
            return;
        }
        var a = li.querySelector(':scope > a') || li;
        a.click();
    }

    /** Apply and close: the window's own OK button (it refuses an empty choice, as with the mouse). */
    function apply(dlg) {
        var ok = el(dlg.btnOk) || dlg.$window[0].querySelector('#id-apply-filter button');
        if (ok) {
            ok.click();
        }
    }

    function run(name, dlg, target) {
        switch (name) {
        case 'focusSearch': focusSearch(dlg); break;
        case 'focusList': focusList(dlg); break;
        case 'focusMenu': focusMenu(dlg); break;
        case 'menuNext': menuMove(target, true); break;
        case 'menuPrevious': menuMove(target, false); break;
        case 'menuOpen': menuOpen(target); break;
        case 'menuPick': menuPick(target); break;
        case 'menuBack': menuBack(target); break;
        case 'clear': clear(dlg); break;
        case 'apply': apply(dlg); break;
        }
    }

    /** Listen in the editor's page. Returns a function that stops listening. */
    function attach(editor) {
        var onKey = function (event) {
            var key = keyName(event);
            if (!key) {
                return;
            }
            var dlg = openDialog(editor);
            if (!dlg) {
                return;
            }
            var target = event.target;
            var name = action(zoneOf(dlg, target), key);
            if (!name) {
                return;
            }
            event.preventDefault();
            event.stopImmediatePropagation();
            try {
                run(name, dlg, target);
            } catch (e) {
                if (editor.console) {
                    editor.console.warn('Visible cells: filter keys: ' + e);
                }
            }
        };
        editor.addEventListener('keydown', onKey, true);
        return function () {
            editor.removeEventListener('keydown', onKey, true);
        };
    }

    return {
        TABLE: TABLE,
        keyName: keyName,
        action: action,
        step: step,
        attach: attach
    };
}));
