// One rule: the text that is kept is always in the A1 style, also while a page shows R1C1. Every step is done twice, by a page that shows A1 and by one that shows R1C1:
// cells (three of them with one shared formula, as Excel writes them), coloured rules, lists, names and a table's total row have to come out with the same texts on both
// pages, and so has the undo. node r1c1.js TREE [step] (P61, OFFICE-28)
const T = require('./pages.js')(process.argv[2]), only = process.argv[3];
const mode = (p, on) => {
	const X = [p.S.X, p.S.A, p.S.C].find(o => o && 'g_R1C1Mode' in o);
	X.g_ActiveCell = new p.S.A.Range(0, 0, 0, 0);
	X.g_R1C1Mode = on;
};
const area = (s, p, where) => { const b = p.S.at(where); return s.getRange3(b.r1, b.c1, b.r2, b.c2); };
const see = p => {
	const names = [], at = v => v.ranges.map(x => x.getName()).join();
	// unread: the page has the text, but doesn't understand it
	const text = f => f.getFormula() + (f.outStack.length ? '' : ' (unread)');
	p.S.wb.dependencyFormulas._foreachDefName(d => { names.push(d.name + ' ' + d.ref + ' ' + text(d.parsedRef)); });
	return p.S.wb.aWorksheets.map(s => {
		const cells = [], tables = (s.TableParts || []).map(t => t.Ref.getName() + ' ' + t.TableColumns.map(c => c.TotalsRowFormula ? text(c.TotalsRowFormula) : '').join());
		s.getRange3(0, 0, 40, 25)._foreachNoEmpty(c => {
			if (c.isFormula()) c.processFormula(f => cells.push(String.fromCharCode(65 + c.nCol) + (c.nRow + 1) + ' ' + text(f)));
		});
		return [s.sName, cells.sort().join(' '), Object.values(s.aConditionalFormattingRules || {}).map(r => at(r) + ' ' + r.aRuleElements[0].Text).sort().join(' '),
			(s.dataValidations && s.dataValidations.elems || []).map(v => at(v) + ' ' + v.formula1.text).sort().join(' '), tables.join(' ')].join(' | ');
	}).concat(names.sort().join(' ')).join('\n      ');
};
const move = (from, to, isCopy, sheet = 0) => (s, p) => s._moveRange(p.S.at(from), p.S.at(to), isCopy, p.S.sheets[sheet]);
const fill = (from, n, isDown) => (s, p) => { const r = area(s, p, from); r.promote(false, isDown, n, r.canPromote(false, isDown, n)); };
const steps = {
	'rows put in': s => s.insertRowsBefore(0, 2), 'a row put in between the shared ones': s => s.insertRowsBefore(6, 1), 'a row put in the table': s => s.insertRowsBefore(11, 1),
	'rows deleted': s => s.removeRows(1, 2), 'the cell deleted': s => s.removeRows(4, 4), 'a row of the table deleted': s => s.removeRows(11, 11), 'two blocks deleted': s => { s.removeRows(8, 8); s.removeRows(1, 1); },
	'a column put in': s => s.insertColsBefore(1, 1), 'a column deleted': s => s.removeCols(1, 1),
	'cells put in': (s, p) => area(s, p, 'C2:C3').addCellsShiftBottom(), 'cells deleted': (s, p) => area(s, p, 'C2:C3').deleteCellsShiftUp(),
	'the cell cut': move('C5', 'A9'), 'the area cut': move('C5:C8', 'G21:G24'),
	'formulas cut': move('H1:H3', 'H11:H13'), 'formulas cut to the other sheet': move('H1:H3', 'H11:H13', false, 1),
	'formulas copied': move('H1:H3', 'I11:I13', true), 'formulas copied to the other sheet': move('H1:H3', 'I11:I13', true, 1),
	'shared ones cut': move('J5:J7', 'M9:M11'), 'one of the shared ones cut': move('J6', 'M9'), 'shared ones cut to the other sheet': move('J5:J7', 'J11:J13', false, 1),
	'shared ones copied': move('J5:J7', 'M9:M11', true),
	'a rule cut': move('B15:B18', 'E21:E24'), 'a rule cut to the other sheet': move('B15:B18', 'E21:E24', false, 1),
	'a rule copied': move('B15:B18', 'E21:E24', true), 'a rule copied to the other sheet': move('B15:B18', 'E21:E24', true, 1),
	'a list cut': move('D15:D18', 'E21:E24'), 'a list cut to the other sheet': move('D15:D18', 'E21:E24', false, 1),
	'a list copied': move('D15:D18', 'E21:E24', true), 'a list copied to the other sheet': move('D15:D18', 'E21:E24', true, 1),
	'the table cut': move('P10:Q14', 'S23:T27'), 'the table copied': move('P10:Q14', 'S23:T27', true),
	'filled down': fill('H1:H2', 3, true), 'filled to the right': fill('H1', 2, false), 'a shared one filled down': fill('J7', 3, true),
	'sorted': (s, p) => area(s, p, 'G15:H18').sort(p.S.A.c_oAscSortOptions.Descending, 6),
	'the sheet copied': (s, p) => p.S.wb.copyWorksheet(0, 2, 'Third'), 'the sheet renamed': s => s.setName('New one'),
	'typed in the style shown': (s, p) => area(s, p, 'K1').setValue(p.on ? '=R5C3+R[6]C[2]' : '=$C$5+C7'),
};
const page = () => {
	const p = T.make(), {X, A, wb} = p.S, [s, other] = p.S.sheets, put = (where, v, sheet = s) => sheet.getRange2(where).setValue(v), window = A.editor.wb;
	// no sheet is being added, and nobody waits for a result here
	A.editor.wb = new Proxy(window, {get: (t, k) => k === 'model' ? wb : t[k]});
	X.parserFormula.prototype.calculate = function () { return this.value = new X.cNumber(1); };
	['C5', 'C6', 'C7', 'C8'].forEach((c, i) => put(c, String(i + 1)));
	[15, 16, 17, 18].forEach((r, i) => { put('G' + r, String(i + 1)); put('H' + r, '=C' + (5 + i) + '+$C$5'); });
	put('H1', '=C5*2');
	put('H2', '=SUM($C$5:$C$8)');
	put('H3', '=Sheet2!B2+C$6');
	put('B2', '=Sheet1!C5+Sheet1!$C$6', other);
	const parent = new X.CCellWithFormula(s, 4, 9), shared = new X.parserFormula('C5*3+$C$8', parent, s);
	shared.parse();
	shared.setShared(p.S.at('J5:J7'), parent);
	s.getRange2('J5:J7')._foreach(c => c.setFormulaInternal(shared));
	put('P10', 'Kind');
	put('Q10', 'Num');
	[11, 12, 13].forEach(r => { put('P' + r, 'k'); put('Q' + r, String(r)); });
	s.autoFilters.addAutoFilter('TableStyleLight9', p.S.at('P10:Q13'));
	s.autoFilters.changeFormatTableInfo('Table1', A.c_oAscChangeTableStyleInfo.rowTotal, true);
	put('Q14', '=SUM(Table1[Num])+$C$5');
	s.TableParts[0].TableColumns[1].setTotalsRowFormula('SUM(Table1[Num])+$C$5', s);
	put('K2', '=SUM(Table1[Num])+C8');
	p.S.rule(s, 'F20', '$C$5>0');
	p.S.rule(s, 'B15:B18', '$C15="go"');
	T.val(p.S, s, ['D15:D18'], '$C$5:$C$8');
	T.val(p.S, s, ['D25:D26'], 'C5:C7');
	wb.dependencyFormulas.addDefName('Limit', 'Sheet1!$C$5', null);
	wb.dependencyFormulas.addDefName('Own', 'Sheet1!$C$6:$C$7', s.getId());
	p.S.start();
	shared.buildDependencies();
	return p;
};
let wrong = 0;
const run = (step, on) => {
	const A = page(), B = page(), start = see(B), out = [];
	B.on = on;
	mode(B, on);
	const sent = B.act(() => step(B.S.sheets[0], B));
	mode(B, false);
	A.get(sent);
	out.push(see(B), see(A));
	mode(B, on);
	const undone = B.undo();
	mode(B, false);
	A.get(undone);
	out.push(see(B), see(A));
	// what was there before comes back, or nothing happens
	return {out, isRefused: !undone.length, isSame: out[0] === out[1] && out[2] === out[3], isBack: out[2] === (undone.length ? start : out[0])};
};
for (const [what, step] of Object.entries(steps)) {
	if (only && only !== what) continue;
	try {
		const a = run(step, false), r = run(step, true), faults = [];
		if (String(a.out) !== String(r.out)) faults.push('not the same in both styles');
		if (!r.isSame && a.isSame) faults.push('the two pages differ');
		if (!r.isBack && a.isBack) faults.push('the undo leads elsewhere');
		// asked here is the style; a fault that is the same in A1 belongs to another trial, but it is told
		const known = (!a.isSame ? '; the two pages differ, in A1 too' : '') + (!a.isBack ? '; the undo leads elsewhere, in A1 too' : '');
		if (faults.length) ++wrong;
		console.log(faults.length ? 'WRONG' : 'ok   ', what + (r.isRefused ? ' (undo refused)' : '') + (faults.length ? ': ' + faults.join('; ') : '') + known);
		if (only) ['after, by him', 'after, on her page', 'undone, by him', 'undone, on her page'].forEach((when, i) => console.log('  ' + when + '\n   A1 ' + a.out[i] + '\n   R1C1 ' + r.out[i]));
	} catch (e) {
		++wrong;
		console.log('threw', what, String(e.stack).slice(0, 500));
	}
}
// what the window for a rule shows: the kept text, in the style of the page
{
	const p = page(), s = p.S.sheets[0], rule = Object.values(s.aConditionalFormattingRules).find(r => r.aRuleElements[0].Text === '$C$5>0'), F = p.S.X.CFormulaCF, f = new F();
	f.Text = rule.aRuleElements[0].Text;
	mode(p, true);
	f.recalcFormula(s, true);
	mode(p, false);
	if (f.Text !== 'R5C3>0') ++wrong;
	console.log(f.Text === 'R5C3>0' ? 'ok   ' : 'WRONG', 'a rule is shown in R1C1:', f.Text);
}
console.log(wrong ? wrong + ' WRONG' : 'all right');
process.exit(wrong ? 1 : 0);
