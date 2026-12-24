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

test('sheet keys: Alt+PageUp / Alt+PageDown and Alt+Up / Alt+Down go on to ONLYOFFICE; only Alt\'s release is kept', () => {
    assert.equal(sheets.decide(alt('PageUp'), plain), 'quiet');
    assert.equal(sheets.decide(alt('PageDown'), plain), 'quiet');
    assert.equal(sheets.decide(alt('', { keyCode: 34 }), plain), 'quiet');
    assert.equal(sheets.decide(alt('ArrowDown'), plain), 'quiet');
    assert.equal(sheets.decide(alt('ArrowUp'), plain), 'quiet');
    assert.equal(sheets.decide(alt('PageDown'), { editing: true }), null);
    assert.equal(sheets.decide(alt('ArrowDown'), { editing: true }), null);
});

test('sheet keys: Alt+Home / Alt+End are no longer ours (20 December 2026); other keys are left alone', () => {
    assert.equal(sheets.decide(alt('Home'), plain), null);
    assert.equal(sheets.decide(alt('End'), plain), null);
    assert.equal(sheets.decide(alt('', { keyCode: 35 }), plain), null);
    // Ctrl+PageUp / Ctrl+PageDown (the file tabs, P277) and Shift+PageUp / Shift+PageDown are never touched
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
    // Alt, Alt+PageDown (ONLYOFFICE's next sheet), release Alt: the key goes on, the release is swallowed
    fire('keydown', { key: 'Alt', altKey: true });
    assert.equal(fire('keydown', alt('PageDown')), false);
    assert.equal(fire('keyup', { key: 'Alt' }), true);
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

test('Alt+; note: "N visible rows selected", one row in the singular', () => {
    assert.equal(core.visibleRowsNote(1), '1 visible row selected');
    assert.equal(core.visibleRowsNote(12), '12 visible rows selected');
    assert.equal(core.visibleRowsNote(0), '0 visible rows selected');
});
