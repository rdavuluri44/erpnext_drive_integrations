// An array formula and rows that a filter hides: what the window does is really called, with two people (P61).
// A step is right when it is refused and nothing changed, or when every array is still whole on both pages and both show the same.
// node array-rows.js TREE
const T = require('./pages.js')(process.argv[2]);
const only = process.argv[3];
const name = (c, r) => String.fromCharCode(65 + c) + (r + 1);
const see = p => {
	const o = [], s = p.S.sheets[0];
	s.getRange3(0, 0, 60, 20)._foreachNoEmpty(c => {
		const f = c.isFormula() && c.getFormulaParsed(), a = f && f.getArrayFormulaRef(), v = c.getValueWithoutFormat();
		if (f || v) o.push(name(c.nCol, c.nRow) + (f ? '=' + c.getFormula() + (a ? '{' + a.getName() + '}' : '') : '') + ' ' + v);
	});
	return o.sort().join('; ');
};
// an array is whole when as many cells hold it as its area has, all of them inside
const broken = p => {
	const at = {};
	p.S.sheets[0].getRange3(0, 0, 60, 20)._foreachNoEmpty(c => {
		const f = c.isFormula() && c.getFormulaParsed(), a = f && f.getArrayFormulaRef();
		if (a) (at[a.getName()] = at[a.getName()] || [a, []])[1].push([c.nCol, c.nRow]);
	});
	return Object.keys(at).filter(k => { const [a, l] = at[k]; return l.length !== (a.c2 - a.c1 + 1) * (a.r2 - a.r1 + 1) || l.some(([c, r]) => !a.contains(c, r)); });
};
// the window of one sheet: its own functions, without drawing and with every lock given
const view = p => {
	const {X, A, C, wb} = p.S, s = p.S.sheets[0], log = [], nothing = () => {};
	const soft = new Proxy(function () {}, {get: (t, k) => k === Symbol.toPrimitive ? () => '' : k === 'length' ? 0 : k === Symbol.iterator ? [][Symbol.iterator] : soft, apply: () => undefined});
	const real = new Set(['changeWorksheet', 'setSelectionInfo', 'emptySelection', 'af_deleteCellsInTable', 'af_insertCellsInTable', 'af_checkInsDelCells', 'intersectionFormulaArray', 'applyFillHandle', 'getSelectedRange', '_getRange', 'cutsArrayFormula', 'checkMoveFormulaArray', 'moveRangeHandle', 'applyMoveRangeHandle']);
	const own = {
		model: s, log, get own() { return own; }, workbook: new Proxy({Api: new Proxy({}, {get: (t, k) => A.editor[k] === undefined || k === 'onWorksheetChange' ? nothing : A.editor[k]})}, {get: (t, k) => k in t ? t[k] : nothing}), collaborativeEditing: {getGlobalLock: () => false, getCollaborativeEditing: () => true},
		handlers: {trigger: (k, id) => { if (/error/i.test(k)) log.push(id); }}, cellCommentator: new Proxy({}, {get: () => () => false}), objectRender: {selectedGraphicObjectsExists: () => false, updateDrawingObject: nothing, updateSizeDrawingObjects: nothing, drawingArea: soft, controller: soft},
		getApi: () => own.workbook.Api, traceDependentsManager: null,
		_isLockedCells: (r, t, f) => { f(true); }, _isLockedAll: f => f(true), _isLockedDefNames: f => f(true), _getFreezePaneOffset: () => null, _isLargeRange: () => false, cache: soft, arrRecalcRanges: [], arrChangedRanges: [],
	};
	wb.handlers.add('asc_onError', id => { log.push(id); });
	A.editor.canEdit = () => true;
	return new Proxy(own, {get: (t, k) => k in t ? t[k] : real.has(k) ? X.WorksheetView.prototype[k] : (require('./notices.js').asked('view.' + String(k)), nothing)});
};
const page = (o) => {
	const p = T.make(), {A, X} = p.S, v = A.editor.wb, m = new Proxy(p.S.wb, {get: (t, k) => k === 'addingWorksheet' ? null : t[k]}), s = p.S.sheets[0];
	A.editor.wb = new Proxy(v, {get: (t, k) => k === 'model' ? m : t[k]});
	for (let i = 1; i <= 30; i++) s.getRange2('A' + i).setValue(String(i));
	(o.arrays || []).forEach(([box, f]) => s.getRange2(box).setValue(f, null, null, p.S.at(box)));
	if (o.table) {
		s.autoFilters.addAutoFilter('TableStyleLight9', p.S.at(o.table));
	}
	(o.cells || []).forEach(([c, v]) => s.getRange2(c).setValue(v));
	// a filter as the editor keeps it, of the sheet or of the table; the rows it leaves out are hidden below
	if (o.hidden) {
		const isOfTable = o.table && !o.filter, f = isOfTable ? s.TableParts[0].AutoFilter : s.AutoFilter = new X.AutoFilter(), c = new X.FilterColumn();
		if (!isOfTable) f.Ref = p.S.at(o.filter || 'A1:C30');
		c.ColId = 0;
		c.Filters = new X.Filters();
		(f.FilterColumns = f.FilterColumns || []).push(c);
		if (!(isOfTable ? s.TableParts[0] : f).isApplyAutoFilter()) throw Error('no filter in force');
	}
	p.S.start();
	(o.hidden || []).forEach(r => p.S.step(() => s.setRowHidden(true, r - 1, r - 1)));
	p.S.C.History.Clear();
	p.view = view(p);
	return p;
};
let wrong = 0, all = 0;
// must: 'refused', 'done' or 'any' (only whole and the same); what: the cells looked at afterwards, as {cell: value}
const run = (title, o, chosen, act, must, what) => {
	if (only && !title.includes(only)) return;
	all++;
	let say;
	try {
		const A = page(o), B = page(o), before = see(B), sel = B.S.sheets[0].selectionRange;
		sel.ranges = chosen.split(' ').map(B.S.at);
		sel.activeCellId = sel.ranges.length - 1;
		sel.activeCell = new B.S.C.CellBase(sel.getLast().r1, sel.getLast().c1);
		if (o.active) sel.activeCell = new B.S.C.CellBase(B.S.at(o.active).r1, B.S.at(o.active).c1);
		const S = B.S;
		const sent = B.act(() => act(B.view, S.A, S.X, S));
		A.get(sent);
		const [a, b] = [see(A), see(B)], refused = B.view.log.includes(S.A.c_oAscError.ID.CannotChangeFormulaArray), torn = [...new Set([...broken(A), ...broken(B)])];
		const values = what ? Object.entries(what).filter(([c, v]) => [A, B].some(p => p.S.sheets[0].getRange2(c).getValueWithoutFormat() !== String(v))) : [];
		say = a !== b ? `the two pages differ:\n     ${b}\n     ${a}` : torn.length ? `cut: ${torn}\n     ${b}` : refused && b !== before ? 'refused, and changed all the same' : must === 'refused' && !refused ? `not refused (${B.view.log})` : must === 'done' && (B.view.log.length || b === before) ? `not done (${B.view.log})` : values.length ? `wrong values ${values}: ${b}` : '';
		if (!say && process.argv[4]) console.log('   ' + b);
	} catch (e) { say = 'threw: ' + String(e.stack).split('\n').slice(0, 4).join(' | '); }
	if (say) wrong++;
	console.log((say ? 'WRONG ' : 'right ') + title + (say ? '\n     ' + say : ''));
};
const at = [['C7', 'seven'], ['C8', 'eight']];
const F = [['F5:F8', '=A14:A17*2']], G = [['F5:F8', '=A14:A17*2'], ['H5:H8', '=A14:A17*3']];
const rows = (v, A) => v.changeWorksheet('delCell', A.c_oAscDeleteOptions.DeleteRows), up = (v, A) => v.changeWorksheet('delCell', A.c_oAscDeleteOptions.DeleteCellsAndShiftTop);
const addRows = (v, A) => v.changeWorksheet('insCell', A.c_oAscInsertOptions.InsertRows), down = (v, A) => v.changeWorksheet('insCell', A.c_oAscInsertOptions.InsertCellsAndShiftDown);
const clear = how => (v, A) => v.emptySelection(A.c_oAscCleanOptions[how]), table = (v, A, X, S) => v.af_deleteCellsInTable(S.sheets[0].TableParts[0].DisplayName, A.c_oAscDeleteOptions.DeleteRows);
const tableRow = (v, A, X, S) => v.af_insertCellsInTable(S.sheets[0].TableParts[0].DisplayName, A.c_oAscInsertOptions.InsertTableRowAbove);

const tableColumn = (v, A, X, S) => v.af_deleteCellsInTable(S.sheets[0].TableParts[0].DisplayName, A.c_oAscDeleteOptions.DeleteColumns), addColumn = (v, A, X, S) => v.af_insertCellsInTable(S.sheets[0].TableParts[0].DisplayName, A.c_oAscInsertOptions.InsertTableColLeft);
const merge = (v, A) => v.setSelectionInfo('merge', A.c_oAscMergeOptions.Merge), fill = (to, way, area = 3) => (v, A, X, S) => {
	const r = S.at(to);
	Object.assign(v.own, {activeFillHandle: area === 2 ? new A.Range(r.c2, r.r1, r.c2, r.r2) : r, fillHandleDirection: way, fillHandleArea: area, resizeTableIndex: null, canChangeColWidth: 0});
	v.applyFillHandle(0, 0, false, true);
};

run('Delete rows: a hidden row in the middle of the array', {arrays: F, hidden: [6]}, 'A5:T8', rows, 'refused');
run('Delete rows: more rows than the array, one of its rows hidden', {arrays: F, hidden: [7]}, 'A4:T9', rows, 'refused');
run('Delete rows: the first row of the array hidden', {arrays: F, hidden: [5]}, 'A5:T8', rows, 'refused');
run('Delete rows: hidden rows beside the array only', {arrays: F, hidden: [3, 10]}, 'A2:T11', rows, 'done');
run('Delete rows: all rows of the array hidden', {arrays: F, hidden: [5, 6, 7, 8]}, 'A4:T9', rows, 'done', {F4: 28, F7: 34});
run('Delete rows: nothing hidden', {arrays: F}, 'A5:T8', rows, 'done', {F5: ''});
run('Delete rows: above an array with a hidden row', {arrays: F, hidden: [3, 6]}, 'A2:T4', rows, 'done', {F3: 28, F6: 34});
run('Delete rows: two blocks chosen, a hidden row in the array of one', {arrays: F, hidden: [6]}, 'A5:T8 A12:T12', rows, 'refused');
run('Delete rows: with the heading row of the filter, so that all goes', {arrays: F, filter: 'A2:C12', hidden: [6]}, 'A2:T12', rows, 'done', {F5: ''});
run('Delete rows: all rows of a table, an array beside it', {arrays: F, cells: at, table: 'C4:D8'}, 'A5:T8', rows, 'refused');
run('Delete rows: all rows of a table, an array beside it from the second on', {arrays: [['F6:F8', '=A14:A16*2']], cells: at, table: 'C4:D8'}, 'A5:T8', rows, 'done', {C5: '', F6: ''});
// only cells of column A chosen, none of the table: then all four rows go, and the whole array with them
run('Delete rows: beside all rows of a table, which are not chosen themselves', {arrays: F, cells: at, table: 'C4:D8'}, 'A5:A8', rows, 'done', {F5: ''});
// the filter goes also when only a part of its heading row is chosen: the editor widens the choice to whole rows
run('Delete rows: a part of the heading row of the filter chosen', {arrays: F, filter: 'A2:C12', hidden: [6]}, 'A2:A12', rows, 'done', {F5: ''});
run('Delete rows: the filter goes, the active cell in a table that is not filtered', {arrays: F, filter: 'A2:C12', hidden: [6], table: 'L1:M30', active: 'L3'}, 'A2:T12', rows, 'done', {F5: ''});
run('Shift cells up: a hidden row in the array', {arrays: F, hidden: [6]}, 'F5:F8', up, 'done', {F5: ''});
run('Insert rows: in the array', {arrays: F, hidden: [6]}, 'A7:T8', addRows, 'refused');
run('Insert rows: above the array', {arrays: F, hidden: [6]}, 'A4:T5', addRows, 'done', {F7: 28, F10: 34});
run('Insert cells down: above the array', {arrays: F, hidden: [6]}, 'F4:F4', down, 'done', {F6: 28});
for (const how of ['All', 'Text', 'Formula']) run(`Clear ${how}: a hidden row in the array`, {arrays: F, hidden: [6]}, 'F5:F8', clear(how), 'refused');
run('Clear All: all rows of the array hidden', {arrays: F, hidden: [5, 6, 7, 8]}, 'A4:F9', clear('All'), 'done', {F5: 28, A5: 5});
run('Clear All: nothing hidden', {arrays: F}, 'F5:F8', clear('All'), 'done', {F5: ''});
run('Clear All: hidden rows beside the array', {arrays: F, hidden: [3]}, 'F2:F9', clear('All'), 'done', {F5: ''});
run('Clear Format: a hidden row in the array', {arrays: F, hidden: [6]}, 'F5:F8', clear('Format'), 'any');
run('Clear All: two areas chosen, the first is half an array', {arrays: F}, 'F5:F6 C2:C2', clear('All'), 'refused');
run('Table rows: an array below, wider than the table', {arrays: [['C15:F15', '=A20*2']], table: 'C3:D9'}, 'C5:D6', table, 'refused');
run('Table rows: the same with a hidden row', {arrays: [['C15:F15', '=A20*2']], table: 'C3:D9', hidden: [6]}, 'C5:D7', table, 'refused');
run('Table rows: an array below, as wide as the table', {arrays: [['C15:D16', '=A20*2']], cells: at, table: 'C3:D9', hidden: [6]}, 'C5:D7', table, 'done', {C13: 40});
run('Table rows: an array beside the table', {arrays: F, cells: at, table: 'C3:D9', hidden: [6]}, 'C5:D7', table, 'done', {F5: 28, F8: 34});
run('Table row put in: an array below, wider than the table', {arrays: [['C15:F15', '=A20*2']], table: 'C3:D9'}, 'C5:D5', tableRow, 'refused');
run('Table row put in: an array below, as wide as the table', {arrays: [['C15:D16', '=A20*2']], table: 'C3:D9'}, 'C5:D5', tableRow, 'done', {C17: 40});
run('Table column: an array to the right, taller than the table', {arrays: [['H5:H12', '=A14*2']], table: 'C3:E9'}, 'D5:D5', tableColumn, 'refused');
run('Table column: an array to the right, as tall as the table', {arrays: [['H3:H9', '=A14*2']], cells: at, table: 'C3:E9'}, 'D5:D5', tableColumn, 'done', {G3: 28});
run('Table column put in: an array to the right, taller than the table', {arrays: [['H5:H12', '=A14*2']], table: 'C3:E9'}, 'D5:D5', addColumn, 'refused');
run('Merge: a hidden row in the array', {arrays: F, hidden: [6]}, 'E5:F8', merge, 'refused');
run('Merge: nothing hidden', {arrays: F}, 'E5:F8', merge, 'any');
run('Fill down: over an array with a hidden row', {arrays: F, cells: [['F3', 'x']], hidden: [6]}, 'F3:F3', fill('F3:F9', 1), 'refused');
run('Fill down: over an array, nothing hidden', {arrays: F, cells: [['F3', 'x']]}, 'F3:F3', fill('F3:F9', 1), 'done', {F5: 'x', F8: 'x'});
run('Fill to the right: over an array with a hidden row', {arrays: F, cells: [['E5', 'a'], ['E6', 'b'], ['E7', 'c'], ['E8', 'd']], hidden: [6]}, 'E5:E8', fill('E5:G8', 0), 'refused');
run('Fill back over an array with a hidden row, which clears it', {arrays: F, hidden: [6]}, 'E5:F8', fill('E5:F8', 0, 2), 'refused');
console.log(`${all - wrong} of ${all} right`);
process.exitCode = wrong ? 1 : 0;
