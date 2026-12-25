// Unit tests of the visible-cells logic (P253). Run: node --test tests/onlyoffice_visiblecells.test.js
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const core = require('../integrations/onlyoffice/plugins/visiblecells/scripts/core.js');

test('column letters and numbers', () => {
    assert.equal(core.columnNumber('A'), 1);
    assert.equal(core.columnNumber('Z'), 26);
    assert.equal(core.columnNumber('AA'), 27);
    assert.equal(core.columnNumber('XFD'), 16384);
    assert.equal(core.columnLetters(1), 'A');
    assert.equal(core.columnLetters(28), 'AB');
    assert.equal(core.columnLetters(16384), 'XFD');
});

test('addresses as the editor gives them', () => {
    assert.deepEqual(core.parseArea('A2:C10'), { r1: 2, r2: 10, c1: 1, c2: 3 });
    assert.deepEqual(core.parseArea('$B$3'), { r1: 3, r2: 3, c1: 2, c2: 2 });
    assert.deepEqual(core.parseArea('C10:A2'), { r1: 2, r2: 10, c1: 1, c2: 3 });
    assert.deepEqual(core.parseArea("'Payments 2026'!D4:E5"), { r1: 4, r2: 5, c1: 4, c2: 5 });
    assert.deepEqual(core.parseArea('B:B'), { r1: 1, r2: core.MAX_ROWS, c1: 2, c2: 2 });
    assert.deepEqual(core.parseArea('4:9'), { r1: 4, r2: 9, c1: 1, c2: core.MAX_COLS });
    assert.equal(core.parseArea('nonsense'), null);
    assert.equal(core.parseArea('A1:3'), null);
    assert.equal(core.areaAddress({ r1: 2, r2: 2, c1: 2, c2: 2 }), 'B2');
    assert.equal(core.areaAddress({ r1: 2, r2: 9, c1: 1, c2: 5 }), 'A2:E9');
});

test('visible runs skip hidden rows', () => {
    const hidden = { 3: true, 5: true, 6: true };
    assert.deepEqual(core.visibleRuns(2, 9, hidden), [[2, 2], [4, 4], [7, 9]]);
    assert.deepEqual(core.visibleRuns(3, 3, hidden), []);
});

test('the visible blocks of a filtered selection', () => {
    // A1:E21 with the rows of a filter that keeps "Pending" (as on the test sheet)
    const hiddenRows = [3, 5, 6, 8, 10, 11, 13, 15, 16, 18, 20, 21];
    const result = core.visibleBlocks([core.parseArea('A1:E21')], hiddenRows, [], { lastRow: 21, lastCol: 5 });
    assert.equal(result.blocks.map(core.areaAddress).join(','),
        'A1:E2,A4:E4,A7:E7,A9:E9,A12:E12,A14:E14,A17:E17,A19:E19');
    assert.equal(result.hiddenSkipped, 12);
});

test('hidden columns are cut out too, and a whole column stops at the used rows', () => {
    const result = core.visibleBlocks([core.parseArea('A:C')], [2], [2], { lastRow: 4, lastCol: 3 });
    assert.equal(result.blocks.map(core.areaAddress).join(','), 'A1,C1,A3:A4,C3:C4');
});

test('several selected areas, rows and columns in order', () => {
    const blocks = core.visibleBlocks([core.parseArea('A2:A5'), core.parseArea('C2:C5')], [3], [], null).blocks;
    assert.deepEqual(core.rowsOf(blocks), [2, 4, 5]);
    assert.deepEqual(core.colsOf(blocks), [1, 3]);
});

test('formulas move like a fill: relative references only', () => {
    assert.equal(core.shiftFormula('=B2*$C$1', 3, 0), '=B5*$C$1');
    assert.equal(core.shiftFormula('=SUM(A1:A3)+$A2+A$2', 2, 1), '=SUM(B3:B5)+$A4+B$2');
    assert.equal(core.shiftFormula('="A1"&B1', 1, 0), '="A1"&B2');
    assert.equal(core.shiftFormula("='My sheet'!A1+Sheet2!B2", 1, 0), "='My sheet'!A2+Sheet2!B3");
    assert.equal(core.shiftFormula('=LOG10(A1)+ROUND(B1,2)', 1, 0), '=LOG10(A2)+ROUND(B2,2)');
    assert.equal(core.shiftFormula('=SUM(A:A)+SUM(3:4)', 2, 1), '=SUM(B:B)+SUM(5:6)');
    assert.equal(core.shiftFormula('=A1', -1, 0), '=#REF!');
    assert.equal(core.shiftFormula('plain text A1', 1, 0), 'plain text A1');
    assert.equal(core.shiftFormula(42, 1, 0), 42);
    assert.equal(core.shiftFormula('=1.5E3+A1', 1, 0), '=1.5E3+A2');
});

test('clipboard text: tabs, line breaks and quoted cells', () => {
    assert.deepEqual(core.parseTable('a\tb\r\nc\td\r\n'), [['a', 'b'], ['c', 'd']]);
    assert.deepEqual(core.parseTable('"x\ty"\t"q""z"\n"two\nlines"\n'), [['x\ty', 'q"z'], ['two\nlines']]);
    assert.deepEqual(core.parseTable('one'), [['one']]);
    assert.deepEqual(core.parseTable(''), []);
    assert.deepEqual(core.parseTable('a\t\tc\n'), [['a', '', 'c']]);
    const rows = [['a', 'b\tc'], ['say "hi"', '']];
    assert.deepEqual(core.parseTable(core.formatTable(rows)), rows);
});

test('paste goes into visible rows only, hidden rows untouched', () => {
    const plan = core.planPaste([['1', 'x'], ['2', 'y'], ['3', 'z']], { r: 2, c: 7 }, [3, 5, 6], [], 100, 100);
    assert.deepEqual(plan.rows, [2, 4, 7]);
    assert.deepEqual(plan.cells.map((c) => [c.r, c.c, c.value]),
        [[2, 7, '1'], [2, 8, 'x'], [4, 7, '2'], [4, 8, 'y'], [7, 7, '3'], [7, 8, 'z']]);
    assert.ok(plan.cells.every((c) => ![3, 5, 6].includes(c.r)));
});

test('paste skips hidden columns and reports a sheet that ends', () => {
    const plan = core.planPaste([['a', 'b']], { r: 1, c: 1 }, [], [2], 10, 10);
    assert.deepEqual(plan.cols, [1, 3]);
    assert.equal(core.planPaste([['a'], ['b']], { r: 9, c: 1 }, [10], [], 10, 10).error, 'not-enough-rows');
    assert.equal(core.planPaste([['a', 'b']], { r: 1, c: 10 }, [], [], 10, 10).error, 'not-enough-columns');
});

test('fill down copies the first visible row with formulas moved', () => {
    const cells = core.planFill([{ c: 8, value: '=C2*2' }, { c: 9, value: 'Paid' }], 2, [4, 7]);
    assert.deepEqual(cells, [
        { r: 4, c: 8, value: '=C4*2' }, { r: 4, c: 9, value: 'Paid' },
        { r: 7, c: 8, value: '=C7*2' }, { r: 7, c: 9, value: 'Paid' }
    ]);
});

// ---- P272: keyboard use of the filter window (scripts/filterkeys.js) ----
const keys = require('../integrations/onlyoffice/plugins/visiblecells/scripts/filterkeys.js');

test('filter window: keys are named, modified keys are left alone', () => {
    assert.equal(keys.keyName({ key: 'Tab' }), 'Tab');
    assert.equal(keys.keyName({ key: 'Tab', shiftKey: true }), 'ShiftTab');
    assert.equal(keys.keyName({ key: 'ArrowDown' }), 'Down');
    assert.equal(keys.keyName({ key: 'Enter' }), 'Enter');
    assert.equal(keys.keyName({ key: 'Escape' }), 'Escape');
    assert.equal(keys.keyName({ key: 'c' }), 'C');
    assert.equal(keys.keyName({ key: 'C' }), 'C');
    assert.equal(keys.keyName({ key: 'C', shiftKey: true }), null);
    assert.equal(keys.keyName({ key: 'c', ctrlKey: true }), null);   // Ctrl+C stays copy
    assert.equal(keys.keyName({ key: 'Tab', altKey: true }), null);
    assert.equal(keys.keyName({ key: ' ' }), null);                  // Space stays ONLYOFFICE's tick
    assert.equal(keys.keyName({ key: 'x' }), null);
});

test('filter window: the agreed key table', () => {
    const table = [
        // part, key, action (null: ONLYOFFICE's own behaviour)
        ['search', 'Tab', 'focusList'], ['search', 'ShiftTab', 'focusMenu'], ['search', 'Down', 'focusList'],
        ['search', 'Enter', 'apply'], ['search', 'C', null], ['search', 'Escape', null],
        ['list', 'Tab', 'focusMenu'], ['list', 'ShiftTab', 'focusSearch'], ['list', 'Up', null], ['list', 'Down', null],
        ['list', 'Enter', 'apply'], ['list', 'C', 'clear'], ['list', 'Escape', null],
        ['menu', 'Tab', 'focusSearch'], ['menu', 'ShiftTab', 'focusList'], ['menu', 'Up', 'menuPrevious'],
        ['menu', 'Down', 'menuNext'], ['menu', 'Enter', 'menuPick'], ['menu', 'Right', 'menuOpen'],
        ['menu', 'C', 'clear'], ['menu', 'Escape', null],
        ['submenu', 'Up', 'menuPrevious'], ['submenu', 'Down', 'menuNext'], ['submenu', 'Enter', 'menuPick'],
        ['submenu', 'Left', 'menuBack'], ['submenu', 'Escape', 'menuBack'], ['submenu', 'Tab', 'focusSearch'],
        ['submenu', 'C', 'clear'],
        ['other', 'Tab', 'focusSearch'], ['other', 'ShiftTab', 'focusMenu'], ['other', 'Enter', null],
        [null, 'Tab', null]
    ];
    for (const [zone, key, expected] of table) {
        assert.equal(keys.action(zone, key), expected, zone + ' ' + key);
    }
});

test('filter window: menu steps wrap round', () => {
    assert.equal(keys.step(-1, 5, true), 0);
    assert.equal(keys.step(-1, 5, false), 4);
    assert.equal(keys.step(4, 5, true), 0);
    assert.equal(keys.step(0, 5, false), 4);
    assert.equal(keys.step(2, 5, true), 3);
    assert.equal(keys.step(0, 0, true), -1);
});

// ---- P272: frozen panes with rows out of reach (scripts/frozenview.js) ----
const frozen = require('../integrations/onlyoffice/plugins/visiblecells/scripts/frozenview.js');

test('frozen view: freeze again from the top only when rows or columns are out of reach', () => {
    const no = () => false;
    const yes = () => true;
    assert.deepEqual(frozen.parseCell('A4'), { row: 4, col: 1 });
    assert.deepEqual(frozen.parseCell('$C$10'), { row: 10, col: 3 });
    assert.equal(frozen.parseCell('nonsense'), null);
    // the reported case: two rows frozen, the view starts at row 2, row 1 out of reach
    assert.deepEqual(frozen.plan({ frozen: true, top: { row: 2, col: 1 }, paneTopLeft: 'A4' }, no, no), { rows: 2, cols: 0 });
    // rows and columns
    assert.deepEqual(frozen.plan({ frozen: true, top: { row: 3, col: 2 }, paneTopLeft: 'D5' }, no, no), { rows: 2, cols: 2 });
    // a normal freeze from the top: nothing to do
    assert.equal(frozen.plan({ frozen: true, top: { row: 1, col: 1 }, paneTopLeft: 'A3' }, no, no), null);
    // row 1 hidden on purpose: left alone
    assert.equal(frozen.plan({ frozen: true, top: { row: 2, col: 1 }, paneTopLeft: 'A4' }, yes, no), null);
    // nothing frozen, or the view cannot be read
    assert.equal(frozen.plan({ frozen: false }, no, no), null);
    assert.equal(frozen.plan(null, no, no), null);
    assert.equal(frozen.plan({ frozen: true, top: { row: 2, col: 1 }, paneTopLeft: null }, no, no), null);
    // only columns frozen while the view starts at row 2: rows are not cut, nothing frozen to redo there
    assert.equal(frozen.plan({ frozen: true, top: { row: 2, col: 1 }, paneTopLeft: 'C2' }, no, no), null);
});

test('frozen view: the view is read by shape from the editor settings', () => {
    // as the built editor gives it (10.0.0 build 169): minified names, r1 and r2 kept, c1 the key before r1
    const settings = {
        pane: { state: 'frozen', S1: 'A4', Oqc: 0, Qqc: 2 },
        top: { ka: 0, r1: 1, sa: 0, r2: 1, xX: 3, yX: 3 },
        asc_getIsFreezePane: () => true
    };
    const editor = { Asc: { editor: { asc_getSheetViewSettings: () => settings } } };
    assert.deepEqual(frozen.readView(editor), { frozen: true, top: { row: 2, col: 1 }, paneTopLeft: 'A4' });
    settings.asc_getIsFreezePane = () => false;
    assert.deepEqual(frozen.readView(editor), { frozen: false });
    assert.equal(frozen.readView({}), null);
});

// ---- P275: Alt with ONLYOFFICE's own sheet, list and filter keys (scripts/sheetkeys.js) ----
const sheets = require('../integrations/onlyoffice/plugins/visiblecells/scripts/sheetkeys.js');
const alt = (key, extra) => Object.assign({ key, altKey: true, ctrlKey: false, metaKey: false, shiftKey: false }, extra);
const plain = { editing: false };

test('sheet keys: Alt+Up / Alt+Down go on to ONLYOFFICE, only Alt\'s release is kept; Alt+PageUp / Alt+PageDown have no job from us', () => {
    assert.equal(sheets.decide(alt('PageUp'), plain), null); // P198, 25 December 2026
    assert.equal(sheets.decide(alt('PageDown'), plain), null);
    assert.equal(sheets.decide(alt('', { keyCode: 34 }), plain), null);
    assert.equal(sheets.decide(alt('ArrowDown'), plain), 'quiet');
    assert.equal(sheets.decide(alt('ArrowUp'), plain), 'quiet');
    assert.equal(sheets.decide(alt('PageDown'), { editing: true }), null);
    assert.equal(sheets.decide(alt('ArrowDown'), { editing: true }), null);
});

test('sheet keys: Alt+Home / Alt+End are no longer ours (20 December 2026); other keys are left alone', () => {
    assert.equal(sheets.decide(alt('Home'), plain), null);
    assert.equal(sheets.decide(alt('End'), plain), null);
    assert.equal(sheets.decide(alt('', { keyCode: 35 }), plain), null);
    // Ctrl+PageUp / Ctrl+PageDown and Shift+PageUp / Shift+PageDown are never touched
    assert.equal(sheets.decide({ key: 'PageUp', ctrlKey: true }, plain), null);
    assert.equal(sheets.decide({ key: 'PageDown', ctrlKey: true }, plain), null);
    assert.equal(sheets.decide({ key: 'PageUp', shiftKey: true }, plain), null);
    assert.equal(sheets.decide(alt('PageDown', { ctrlKey: true }), plain), null);
    assert.equal(sheets.decide(alt('PageDown', { shiftKey: true }), plain), null);
    assert.equal(sheets.decide(alt('ArrowLeft'), plain), null);
    assert.equal(sheets.attach.length, 2);
    assert.equal(sheets.nextSheet, undefined);
    assert.equal(sheets.MESSAGE_SOURCE, undefined);
});

function fakeEditor() {
    const listeners = { keydown: [], keyup: [] };
    const posted = [];
    const editor = {
        document: { querySelector: () => null, querySelectorAll: () => [] },
        top: { postMessage: (data, origin) => posted.push([data, origin]) },
        addEventListener: (type, fn) => { listeners[type].push(fn); },
        removeEventListener: () => {}
    };
    const fire = (type, ev) => {
        const e = Object.assign({ stopped: false, prevented: false, target: { tagName: 'TEXTAREA', id: 'area_id' },
            preventDefault() { this.prevented = true; }, stopImmediatePropagation() { this.stopped = true; } }, ev);
        for (const fn of listeners[type]) { fn(e); if (e.stopped) break; }
        return e.stopped || e.prevented;
    };
    return { editor, fire, posted };
}

test('sheet keys: in the editor no sheet, file-tab or Ctrl key is stopped and nothing is posted to the page', () => {
    const { editor, fire, posted } = fakeEditor();
    sheets.attach(editor, () => false);
    for (const ev of [alt('PageUp'), alt('PageDown'), alt('Home'), alt('End'), alt('ArrowDown'),
        { key: 'PageUp', ctrlKey: true }, { key: 'PageDown', ctrlKey: true },
        { key: 'PageUp', shiftKey: true }, { key: 'PageDown', shiftKey: true }]) {
        assert.equal(fire('keydown', ev), false, JSON.stringify(ev));
    }
    assert.deepEqual(posted, []);
});

test('sheet keys: the release of Alt after a key of ours is kept from the editor (no key tips)', () => {
    const { editor, fire } = fakeEditor();
    sheets.attach(editor, () => false);
    // Alt+PageDown has no job from us (P198, 25 December 2026): the key and the release both go on
    fire('keydown', { key: 'Alt', altKey: true });
    assert.equal(fire('keydown', alt('PageDown')), false);
    assert.equal(fire('keyup', { key: 'Alt' }), false);
    // Alt pressed and released alone: the editor sees the release (its own key tips)
    fire('keydown', { key: 'Alt', altKey: true });
    assert.equal(fire('keyup', { key: 'Alt' }), false);
    // Alt+Down (ONLYOFFICE's list or filter): the key goes on, the release of Alt does not
    fire('keydown', { key: 'Alt', altKey: true });
    assert.equal(fire('keydown', alt('ArrowDown')), false);
    assert.equal(fire('keyup', { key: 'Alt' }), true);
    // Alt+; from code.js marks it too
    fire('keydown', { key: 'Alt', altKey: true });
    sheets.markAltHandled(editor);
    assert.equal(fire('keyup', { key: 'Alt' }), true);
});

const tint = require('../integrations/onlyoffice/plugins/visiblecells/scripts/selectiontint.js');
const key = (k, extra) => ({ type: 'key', event: Object.assign({ key: k, ctrlKey: false, metaKey: false, altKey: false, shiftKey: false }, extra) });
const ctrl = (k) => key(k, { ctrlKey: true });
const run = (events, start) => events.reduce((state, ev) => tint.next(state, Object.assign({ now: 1000 }, ev)), start);
const purple = () => tint.next({ mode: 'off' }, { type: 'selected', now: 0 });

test('Alt+; colour: purple after Alt+;, green after a command, then gone at the next click or key', () => {
    assert.equal(purple().mode, 'purple');
    for (const command of [ctrl('c'), ctrl('x'), ctrl('v'), ctrl('d'), key('Delete'), { type: 'copy' }, { type: 'cut' },
        { type: 'paste' }, key('C', { metaKey: true })]) {
        assert.equal(run([command], purple()).mode, 'green', JSON.stringify(command));
    }
    // owner, 23 December 2026: "doesn't disapper, it stays until other click or some activity"
    const green = run([ctrl('c')], purple());
    assert.equal(run([{ type: 'changed' }, { type: 'selection', same: true }, key('Control'), ctrl('c')], green).mode, 'green');
    assert.equal(run([{ type: 'mousedown', inSheet: true }], green).mode, 'off');
    assert.equal(run([{ type: 'mousedown', inSheet: false }], green).mode, 'off');
    assert.equal(run([key('ArrowDown')], green).mode, 'off');
    assert.equal(run([key('a')], green).mode, 'off');
    // nothing comes back by itself once it is off
    assert.equal(run([key('a'), ctrl('c'), { type: 'changed' }], green).mode, 'off');
});

test('Alt+; colour: without a command it goes at once when the selection changes, on Esc, typing or another sheet', () => {
    for (const ev of [{ type: 'selection', same: false }, key('Escape'), key('x'), { type: 'sheet' }, { type: 'editing' }]) {
        assert.equal(run([ev], purple()).mode, 'off', JSON.stringify(ev));
    }
    // still the same areas (the editor's own selection event, Enter or Tab inside them, holding a modifier): purple
    for (const ev of [{ type: 'selection', same: true }, key('Shift'), key('Enter'), key('Alt'),
        key(';', { altKey: true }), { type: 'mousedown', inSheet: true }]) {
        assert.equal(run([ev], purple()).mode, 'purple', JSON.stringify(ev));
    }
    // typing in a dialog's own field (for example Format cells, opened from the toolbar) is not typing into a cell
    assert.equal(tint.next(purple(), Object.assign(key('x'), { inField: true, now: 1000 })).mode, 'purple');
});

test('Alt+; colour: a toolbar or menu click, or another Ctrl key, is a command once the cells change', () => {
    const now = 5000;
    const clicked = tint.next(purple(), { type: 'mousedown', inSheet: false, now });
    assert.equal(clicked.mode, 'purple');
    assert.equal(tint.next(clicked, { type: 'changed', now: now + 200 }).mode, 'green');
    // a change long after the click (another person's edit, a save) does not count
    assert.equal(tint.next(clicked, { type: 'changed', now: now + tint.COMMAND_WINDOW_MS + 1 }).mode, 'purple');
    // a change with no click or key before it does not count either
    assert.equal(tint.next(purple(), { type: 'changed', now }).mode, 'purple');
    const bold = tint.next(purple(), Object.assign(ctrl('b'), { now }));
    assert.equal(bold.mode, 'purple');
    assert.equal(tint.next(bold, { type: 'changed', now: now + 100 }).mode, 'green');
    // the signals of Alt+;'s own selection, right after it, are not a command
    const early = tint.next(tint.next({ mode: 'off' }, { type: 'selected', now: 0 }), { type: 'mousedown', inSheet: false, now: 10 });
    assert.equal(tint.next(early, { type: 'changed', now: 20 }).mode, 'purple');
});

test('Alt+; colour: the colour matrix paints purple and green, fill and borders in one 15% shade', () => {
    assert.deepEqual(tint.PURPLE, { r: 150, g: 70, b: 220 });
    assert.equal(tint.FILL_ALPHA, 0.15);
    assert.equal(tint.matrixValues(tint.PURPLE), '0 0 0 0 0.588  0 0 0 0 0.275  0 0 0 0 0.863  0 0 0 1 0');
    assert.equal(tint.matrixValues(tint.GREEN), '0 0 0 0 0.157  0 0 0 0 0.686  0 0 0 0 0.353  0 0 0 1 0');
    const table = tint.alphaTable().split(' ');
    assert.equal(table.length, 20);
    assert.equal(table[0], '0');
    assert.ok(table.slice(1).every((v) => v === '0.15'));
    assert.equal(tint.isCommandKey({ key: 'Delete' }), true);
    assert.equal(tint.isCommandKey({ key: 'Backspace' }), false); // it types into the active cell only
    assert.equal(tint.isCommandKey({ key: 'v', ctrlKey: true, altKey: true }), false);
});

function fakeSheetPage(selection) {
    const listeners = {};
    const callbacks = {};
    const elements = {};
    const sheet = { contains: (node) => node && node.inSheet };
    const canvas = { style: { filter: '' } };
    const node = (tag) => ({ tag, attrs: {}, children: [], style: {}, setAttribute(k, v) { this.attrs[k] = v; },
        appendChild(c) { this.children.push(c); if (c.attrs && c.attrs.id) { elements[c.attrs.id] = c; }
            (c.children || []).forEach((g) => this.appendChild.call(c, g)); } });
    const register = (n) => { if (n.attrs.id) { elements[n.attrs.id] = n; } n.children.forEach(register); };
    const doc = {
        getElementById: (id) => (id === 'ws-canvas-overlay' ? canvas : id === 'ws-canvas-outer' ? sheet : elements[id] || null),
        createElementNS: (ns, tag) => node(tag),
        body: { appendChild: (n) => register(n) }
    };
    const jsApi = {
        GetSelection: () => ({ GetAreas: () => ({ GetCount: () => selection.length,
            GetItem: (i) => ({ GetAddress: () => selection[i - 1] }) }) }),
        GetActiveSheet: () => ({ GetName: () => 'Sheet1' })
    };
    const editor = {
        document: doc,
        Asc: { editor: { getJsApi: () => jsApi, asc_registerCallback: (n, fn) => { callbacks[n] = fn; },
            asc_unregisterCallback: (n) => { delete callbacks[n]; } } },
        addEventListener: (type, fn) => { (listeners[type] = listeners[type] || []).push(fn); },
        removeEventListener: (type, fn) => { listeners[type] = (listeners[type] || []).filter((f) => f !== fn); }
    };
    const fire = (type, ev) => (listeners[type] || []).forEach((fn) => fn(Object.assign({ type, target: { tagName: 'DIV' } }, ev)));
    return { editor, canvas, callbacks, listeners, elements, fire };
}

test('Alt+; colour in the page: only a CSS filter on the editor\'s selection canvas, nothing written to the cells', () => {
    const selection = ['A2:C2', 'A5:C7'];
    const page = fakeSheetPage(selection);
    let clock = 0;
    const control = tint.attach(page.editor, () => false, () => clock);
    assert.equal(page.canvas.style.filter, '');
    assert.equal(control.selected(), true);
    assert.equal(page.canvas.style.filter, 'url(#visible-cells-tint-purple)');
    assert.ok(page.elements['visible-cells-tint-purple'] && page.elements['visible-cells-tint-green']);
    // the editor's own selection event with the same areas keeps it
    page.callbacks.asc_onSelectionChanged();
    assert.equal(control.mode(), 'purple');
    clock = 1000;
    page.fire('keydown', { key: 'c', ctrlKey: true });
    assert.equal(page.canvas.style.filter, 'url(#visible-cells-tint-green)');
    page.fire('keyup', { key: 'Control' });
    page.callbacks.asc_onCanUndoChanged(true);
    assert.equal(control.mode(), 'green');
    page.fire('mousedown', { target: { inSheet: true } });
    assert.equal(page.canvas.style.filter, '');
    // a click elsewhere on the sheet: another selection, the colour goes at once
    control.selected();
    selection.splice(0, selection.length, 'D9');
    page.callbacks.asc_onSelectionChanged();
    assert.equal(page.canvas.style.filter, '');
    // switched off with the plugin: listeners and callbacks taken away, the canvas as the editor left it
    control.selected();
    control.stop();
    assert.equal(page.canvas.style.filter, '');
    assert.deepEqual(Object.keys(page.callbacks), []);
    assert.ok(Object.values(page.listeners).every((list) => list.length === 0));
});

test('Alt+; colour in the page: another editor version without the canvas shows no colour and breaks nothing', () => {
    const page = fakeSheetPage(['A2']);
    page.editor.document.getElementById = () => null;
    const control = tint.attach(page.editor, () => false);
    assert.equal(control.selected(), false);
    page.fire('keydown', { key: 'c', ctrlKey: true });
    assert.equal(control.mode(), 'off');
    const broken = fakeSheetPage(['A2']);
    broken.editor.Asc.editor.getJsApi = () => { throw new Error('gone'); };
    assert.equal(tint.attach(broken.editor, () => false).selected(), false);
});

// ---- P275: extra spaces at the start or end of cell text (temporary, until ONLYOFFICE/DocumentServer#4041) ----
const spaces = require('../integrations/onlyoffice/plugins/visiblecells/scripts/spaces.js');

test('extra spaces: the agreed texts (owner, 24 December 2026)', () => {
    assert.equal(spaces.foundText(14), '14 cells have extra spaces at the start or end.');
    assert.equal(spaces.cleanedText(14), '14 cells cleaned. Ctrl+Z brings them back.');
    assert.equal(spaces.TEXT.none, 'No extra spaces in the selected cells.');
    assert.equal(spaces.TEXT.failed, 'Nothing was changed. Try again.');
    assert.equal(spaces.TEXT.title, 'Extra spaces');
    assert.equal(spaces.lineText({ sheet: 'Sheet1', col: 1, value: 'MS ', cells: 14 }), 'Column A \u00b7 "MS\u00b7" \u2192 "MS" \u00b7 14 cells');
    // one cell: the same text in the singular
    assert.equal(spaces.foundText(1), '1 cell has extra spaces at the start or end.');
    assert.equal(spaces.cleanedText(1), '1 cell cleaned. Ctrl+Z brings them back.');
    assert.equal(spaces.NOTE_MS, 2000);
});

test('extra spaces: what the filter trims (String.prototype.trim), formulas and text marks left alone', () => {
    for (const v of ['MS ', ' MS', '  MS  ', 'MS\t', 'MS\u00a0', 'two words ', '   ']) {
        assert.equal(spaces.hasExtraSpaces(v), true, JSON.stringify(v));
    }
    for (const v of ['MS', 'two words', '', '=A1 ', 42, null, " 'quoted"]) {
        assert.equal(spaces.hasExtraSpaces(v), false, JSON.stringify(v));
    }
    assert.equal(spaces.dotted('MS '), 'MS\u00b7');
    assert.equal(spaces.dotted('  a b '), '\u00b7\u00b7a b\u00b7');
    assert.equal(spaces.dotted('   '), '\u00b7\u00b7\u00b7');
    // typing: only a cell whose text was just changed
    assert.equal(spaces.shouldTrimTyped('', 'MS '), true);
    assert.equal(spaces.shouldTrimTyped('MS', 'MS '), true);
    assert.equal(spaces.shouldTrimTyped('MS ', 'MS '), false); // Esc, or nothing changed
    assert.equal(spaces.shouldTrimTyped('', 'MS'), false);
    assert.equal(spaces.shouldTrimTyped('', '=TRIM(A1) '), false);
    assert.equal(spaces.shouldTrimTyped('', null), false);
});

test('extra spaces: areas stop at the used part of the sheet and at the cell budget', () => {
    assert.deepEqual(spaces.areasToScan([{ sheet: 'S', area: 'B:B', used: 'A1:D20' }]),
        [{ sheet: 'S', address: 'B1:B20', r1: 1, c1: 2 }]);
    assert.deepEqual(spaces.areasToScan([{ sheet: 'S', area: 'F1:G5', used: 'A1:D20' }]), []);
    assert.deepEqual(spaces.areasToScan([{ sheet: 'S', area: 'A1:D20', used: 'A1:D20' }, { sheet: 'T', area: 'A1:A9', used: 'A1:A9' }], 10),
        [{ sheet: 'S', address: 'A1:D2', r1: 1, c1: 1 }, { sheet: 'T', address: 'A1:A2', r1: 1, c1: 1 }]);
    assert.deepEqual(spaces.areasToScan([{ sheet: 'S', area: 'A1:D20', used: 'A1:D20' }, { sheet: 'T', area: 'A1:A9', used: 'A1:A9' }], 8),
        [{ sheet: 'S', address: 'A1:D2', r1: 1, c1: 1 }]);
    const lines = spaces.sortLines([
        { sheet: 'T', col: 1, value: 'b ', cells: 1 }, { sheet: 'S', col: 2, value: 'a ', cells: 1 },
        { sheet: 'S', col: 1, value: 'z ', cells: 1 }, { sheet: 'S', col: 1, value: 'c ', cells: 1 }], ['S', 'T']);
    assert.deepEqual(lines.map((l) => l.sheet + l.col + l.value), ['S1c ', 'S1z ', 'S2a ', 'T1b ']);
});

/** A small fake of the Office API: cells keep a value, a formula or text; SetValue reads numbers as the editor does. */
function fakeBook(sheets) {
    const writes = [];
    const key = (r, c) => r + ',' + c;
    const make = (name, data) => {
        const cells = {};
        Object.keys(data).filter((k) => k !== 'used' && k !== 'hidden').forEach((addr) => {
            const a = core.parseArea(addr);
            cells[key(a.r1, a.c1)] = typeof data[addr] === 'object' ? data[addr] : { value: data[addr] };
        });
        const cellApi = (r, c) => ({
            GetValue: () => (cells[key(r, c)] ? cells[key(r, c)].value : ''),
            GetFormula: () => (cells[key(r, c)] ? cells[key(r, c)].formula || String(cells[key(r, c)].value) : ''),
            SetValue: (text) => {
                writes.push([name, r, c, text]);
                if (text.charAt(0) === "'") {
                    cells[key(r, c)] = { value: text.slice(1), mark: true };
                } else if (/^\d+$/.test(text)) {
                    cells[key(r, c)] = { value: Number(text) };
                } else {
                    cells[key(r, c)] = { value: text };
                }
            },
            ClearContents: () => { writes.push([name, r, c, '']); delete cells[key(r, c)]; },
            GetAddress: () => core.areaAddress({ r1: r, r2: r, c1: c, c2: c }), GetRow: () => r, GetCol: () => c
        });
        return {
            cells,
            api: {
                GetName: () => name,
                GetVisible: () => !data.hidden,
                GetUsedRange: () => ({ GetAddress: () => data.used || 'A1:C5' }),
                GetRangeByNumber: (r, c) => cellApi(r + 1, c + 1),
                GetRange: (addr) => {
                    const a = core.parseArea(addr);
                    if (a.r1 === a.r2 && a.c1 === a.c2) {
                        return cellApi(a.r1, a.c1);
                    }
                    return { GetFormula: () => {
                        const rows = [];
                        for (let r = a.r1; r <= a.r2; r++) {
                            const row = [];
                            for (let c = a.c1; c <= a.c2; c++) { row.push(cellApi(r, c).GetFormula()); }
                            rows.push(row);
                        }
                        return rows;
                    } };
                }
            }
        };
    };
    const book = {};
    Object.keys(sheets).forEach((name) => { book[name] = make(name, sheets[name]); });
    global.Api = {
        GetSheets: () => Object.values(book).map((s) => s.api),
        GetSheet: (name) => (book[name] ? book[name].api : null)
    };
    return { book, writes };
}

function inEditor(command, scope) {
    global.Asc = { scope };
    // callCommand sends the source text: the command must work without anything from spaces.js around it
    // eslint-disable-next-line no-new-func
    return new Function('return (' + command.toString() + ')();')();
}

test('extra spaces: the commands find one line per value and column, and clean only the ticked lines', () => {
    const { book, writes } = fakeBook({
        Sheet1: { used: 'A1:C6', A1: 'Name', A2: 'MS ', A3: 'MS ', A4: 'MS', A5: ' MS', B2: 'MS ', B3: { value: 'x ', formula: '=A2&" "' },
            C2: 12, C3: '12 ', C4: ' =a', C5: "'b " },
        Hidden: { hidden: true, used: 'A1:A1', A1: 'skip ' }
    });
    const sheets = inEditor(spaces.sheetsCommand, {});
    assert.deepEqual(sheets, [{ sheet: 'Sheet1', used: 'A1:C6' }]);
    const areas = spaces.areasToScan(sheets.map((s) => ({ sheet: s.sheet, area: s.used, used: s.used })));
    const found = inEditor(spaces.scanCommand, { areas, maxLines: spaces.MAX_LINES });
    // A: "MS " twice and " MS"; B: "MS " (the formula is left alone); C: "12 " and " =a" as text, not "'b "
    assert.equal(found.cells, 6);
    const lines = spaces.sortLines(found.lines, ['Sheet1']);
    assert.deepEqual(lines.map(spaces.lineText), [
        'Column A \u00b7 "\u00b7MS" \u2192 "MS" \u00b7 1 cell',
        'Column A \u00b7 "MS\u00b7" \u2192 "MS" \u00b7 2 cells',
        'Column B \u00b7 "MS\u00b7" \u2192 "MS" \u00b7 1 cell',
        'Column C \u00b7 "\u00b7=a" \u2192 "=a" \u00b7 1 cell',
        'Column C \u00b7 "12\u00b7" \u2192 "12" \u00b7 1 cell'
    ]);
    // the person unticks column B's line: it keeps its space
    const ticked = lines.filter((l) => l.col !== 2);
    const result = inEditor(spaces.cleanCommand, { areas, lines: ticked });
    assert.deepEqual(result, { cleaned: 5, failed: 0 });
    const s = book.Sheet1.cells;
    assert.equal(s['2,1'].value, 'MS');
    assert.equal(s['3,1'].value, 'MS');
    assert.equal(s['5,1'].value, 'MS');
    assert.equal(s['2,2'].value, 'MS ');            // unticked: kept
    assert.equal(s['3,2'].formula, '=A2&" "');       // a formula: never touched
    assert.deepEqual(s['3,3'], { value: '12', mark: true }); // stays text, not the number 12
    assert.deepEqual(s['4,3'], { value: '=a', mark: true }); // stays text, not a formula
    assert.equal(s['5,3'].value, "'b ");              // a text mark of its own: left alone
    assert.ok(writes.every((w) => w[0] === 'Sheet1'));
    // a cell changed by someone else in the meantime is left alone
    const again = inEditor(spaces.cleanCommand, { areas, lines: ticked });
    assert.deepEqual(again, { cleaned: 0, failed: 0 });
});

test('extra spaces: typing "MS " and leaving the cell asks for that one cell only; Esc asks nothing', () => {
    const callbacks = {};
    const sheetCells = { A2: 'MS' };
    const active = { addr: 'A2' };
    const cell = (addr) => ({ GetFormula: () => sheetCells[addr] || '', GetAddress: () => addr,
        GetRow: () => core.parseArea(addr).r1, GetCol: () => core.parseArea(addr).c1 });
    const sheet = { GetName: () => 'Sheet1', GetActiveCell: () => cell(active.addr), GetRange: cell };
    const editor = { Asc: {
        c_oAscCellEditorState: { editEnd: 0, editStart: 1, editText: 2 },
        editor: { getJsApi: () => ({ GetActiveSheet: () => sheet, GetSheet: () => sheet }),
            asc_registerCallback: (n, fn) => { callbacks[n] = fn; }, asc_unregisterCallback: (n) => { delete callbacks[n]; } } } };
    const typed = [];
    const stop = spaces.attachTyping(editor, (c) => typed.push(c));
    callbacks.asc_onEditCell(1);
    callbacks.asc_onEditCell(2);
    sheetCells.A2 = 'MS ';
    active.addr = 'A3'; // Enter moves on: the cell typed in is the one where typing started
    callbacks.asc_onEditCell(0);
    assert.deepEqual(typed, [{ sheet: 'Sheet1', address: 'A2', r1: 2, c1: 1, col: 1, value: 'MS ' }]);
    // Esc: the text is as before, nothing is asked
    active.addr = 'A2';
    callbacks.asc_onEditCell(1);
    callbacks.asc_onEditCell(0);
    assert.equal(typed.length, 1);
    stop();
    assert.deepEqual(Object.keys(callbacks), []);
});

test('extra spaces: a view-only file gets no note and no menu item', () => {
    assert.equal(spaces.isViewOnly({ isViewMode: true }, null), true);
    assert.equal(spaces.isViewOnly({ isViewMode: false }, null), false);
    assert.equal(spaces.isViewOnly({}, { Asc: { editor: { getViewMode: () => true } } }), true);
    assert.equal(spaces.isViewOnly({}, { Asc: { editor: { getViewMode: () => false, isRestrictionView: () => true } } }), true);
    assert.equal(spaces.isViewOnly({}, { Asc: { editor: { getViewMode: () => false, isRestrictionView: () => false } } }), false);
});

test('extra spaces: the note after cleaning goes after 2 seconds', () => {
    const body = { children: [], appendChild(n) { this.children.push(n); n.parentNode = this; }, removeChild(n) { this.children = this.children.filter((c) => c !== n); n.parentNode = null; } };
    const doc = { body, getElementById: (id) => body.children.find((c) => c.id === id) || null,
        createElement: () => ({ style: {}, setAttribute() {}, textContent: '' }) };
    let pending = null;
    let wait = 0;
    const timers = { set: (fn, ms) => { pending = fn; wait = ms; return 1; }, clear: () => { pending = null; } };
    assert.equal(spaces.showPageNote({ document: doc }, spaces.cleanedText(14), spaces.NOTE_MS, timers), true);
    assert.equal(body.children[0].textContent, '14 cells cleaned. Ctrl+Z brings them back.');
    assert.equal(wait, 2000);
    pending();
    assert.equal(body.children.length, 0);
    assert.equal(spaces.showPageNote({ document: null }, 'x', 10, timers), false);
});
