// A page that shows R1C1 is not worse off with our patches than in the untouched editor (P61, OFFICE-28). ONLYOFFICE keeps and reads formulas there in the style shown, for
// cells, names, rules and a table's total row; that is not repaired. Each step is done by a page in A1 and by one in R1C1, which a person has just switched, or which opens the
// file so, with our patches and without. Every text, on both pages, after the step and after its undo, has to be the one of the A1 page, or what the untouched editor has too.
// node r1c1.js TREE UNTOUCHED [step]
const [,, tree, old, only] = process.argv, make = require('./pages.js'), ours = make(tree), untouched = make(old);
const mode = (p, on) => {
	const X = [p.S.X, p.S.A, p.S.C].find(o => o && 'g_R1C1Mode' in o);
	X.g_ActiveCell = new p.S.A.Range(0, 0, 0, 0);
	X.g_R1C1Mode = on;
};
const area = (s, p, where) => { const b = p.S.at(where); return s.getRange3(b.r1, b.c1, b.r2, b.c2); };
// as the page does when it draws: each rule's formula is read, if it hasn't been yet
const draw = p => p.S.sheets.forEach(s => Object.values(s.aConditionalFormattingRules || {}).forEach(r => r.aRuleElements.forEach(e => {
	const X = p.S.X, parent = is => { const q = new X.CConditionalFormattingFormulaParent(s, r, is); return q; };
	if (!e.aCFVOs) return e.getFormula(s, parent(true));
	e.aCFVOs.forEach(v => {
		if (!v.formula) { v.formula = new X.CFormulaCF(); v.formula.Text = v.Val; v.formulaParent = parent(false); }
		v.formula.init(s, v.formulaParent);
	});
})));
const see = p => {
	const all = {}, at = v => v.ranges.map(x => x.getName()).join(), has = (k, v) => { while (k in all) k += "'"; all[k] = v; };
	// unread: the page has the text, but doesn't understand it
	const text = f => f.getFormula() + (f.outStack.length ? '' : ' (unread)');
	p.S.wb.dependencyFormulas._foreachDefName(d => { has('name ' + d.name, d.ref); has('name ' + d.name + ', read', text(d.parsedRef)); });
	p.S.wb.aWorksheets.forEach((s, n) => {
		has('sheet ' + n, s.sName);
		(s.TableParts || []).forEach(t => has(n + ' table ' + t.Ref.getName(), t.TableColumns.map(c => c.TotalsRowFormula ? text(c.TotalsRowFormula) : '').join()));
		s.getRange3(0, 0, 40, 25)._foreachNoEmpty(c => {
			if (c.isFormula()) c.processFormula(f => has(n + ' cell ' + String.fromCharCode(65 + c.nCol) + (c.nRow + 1), text(f)));
		});
		Object.values(s.aConditionalFormattingRules || {}).forEach(r => r.aRuleElements.flatMap(e => e.aCFVOs ? e.aCFVOs.map(v => [v.Val, v.formula]) : [[e.Text, e]]).forEach(([t, f]) => {
			has(n + ' rule ' + at(r), t);
			has(n + ' rule ' + at(r) + ', drawn', f && f._f ? f._f.outStack.length ? f._f.assemble(true) : 'nothing' : '-');
		}));
		(s.dataValidations && s.dataValidations.elems || []).forEach(v => has(n + ' list ' + at(v), v.formula1.text));
	});
	return all;
};
const rule = (p, where, ...f) => {
	const {X, A} = p.S, r = new X.CConditionalFormattingRule(), e = f[1] ? new X.CColorScale() : new X.CFormulaCF();
	r.type = f[1] ? A.ECfType.colorScale : A.ECfType.expression;
	r.ranges = [p.S.at(where)];
	r.priority = 1;
	if (f[1]) f.forEach(t => { const v = new X.CConditionalFormatValueObject(); v.Type = A.c_oAscCfvoType.Formula; v.asc_setVal('=' + t); e.aCFVOs.push(v); });
	else e.Text = f[0];
	r.aRuleElements = [e];
	return r;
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
	'a rule on C5>0 copied': move('F21', 'L21', true), 'a rule on C5>0 cut': move('F21', 'L21'), 'a rule on C5>0 cut to the other sheet': move('F21', 'L21', false, 1),
	'a rule on SUM(C5:C8) copied': move('F22', 'L22', true), 'a rule on SUM(C5:C8) cut to the other sheet': move('F22', 'L22', false, 1),
	'a scale copied': move('F23:F24', 'L23:L24', true), 'a scale cut to the other sheet': move('F23:F24', 'L23:L24', false, 1),
	'a rule put on': (s, p) => s.setCFRule(rule(p, 'N1', p.on ? 'R5C3>0' : '$C$5>0')), 'a rule deleted': s => s.deleteCFRule(Object.values(s.aConditionalFormattingRules).find(r => r.ranges[0].r1 === 20).id, true),
	'a scale put on': (s, p) => s.setCFRule(rule(p, 'N1:N2', p.on ? 'R5C3' : '$C$5', p.on ? 'R6C3' : '$C$6')),
	'typed in the style shown': (s, p) => area(s, p, 'K1').setValue(p.on ? '=R5C3+R[6]C[2]' : '=$C$5+C7'),
};
const page = (T, isOpened) => {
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
	p.S.rule(s, 'F21', 'C5>0');
	p.S.rule(s, 'F22', 'SUM(C5:C8)>3');
	s.addCFRule(rule(p, 'F23:F24', '$C$5', '$C$8'));
	T.val(p.S, s, ['D15:D18'], '$C$5:$C$8');
	T.val(p.S, s, ['D25:D26'], 'C5:C7');
	wb.dependencyFormulas.addDefName('Limit', 'Sheet1!$C$5', null);
	wb.dependencyFormulas.addDefName('Own', 'Sheet1!$C$6:$C$7', s.getId());
	if (isOpened) mode(p, true);
	p.S.start();
	draw(p);
	mode(p, false);
	shared.buildDependencies();
	return p;
};
const run = (T, step, on, isOpened) => {
	const A = page(T), B = page(T, isOpened), start = JSON.stringify(see(B)), out = [];
	B.on = on;
	const both = () => { mode(B, on); draw(B); mode(B, false); draw(A); out.push(see(B), see(A)); };
	mode(B, on);
	const sent = B.act(() => step(B.S.sheets[0], B));
	mode(B, false);
	A.get(sent);
	both();
	mode(B, on);
	const undone = B.undo();
	mode(B, false);
	A.get(undone);
	both();
	return {out, isRefused: !undone.length};
};
const when = ['after, by him', 'after, on her page', 'undone, by him', 'undone, on her page'];
// the same text in the A1 style. ONLYOFFICE counts R[4] from the cell that is chosen, here always A1
const style = /(^|[^\w.$])R(\d+|\[-?\d+\])?C(\d+|\[-?\d+\])?(?![\w(])/g;
const letters = n => (n > 26 ? letters(Math.floor((n - 1) / 26)) : '') + String.fromCharCode(65 + (n - 1) % 26);
const place = (v, show) => v && v[0] !== '[' ? '$' + show(+v) : show(1 + (v ? +v.slice(1, -1) : 0));
const inA1 = t => String(t).replace(' (unread)', '').replace(style, (all, before, r, c) => before + place(c, letters) + place(r, String));
const isStyle = t => String(t).search(style) >= 0;
let wrong = 0;
for (const [what, step] of Object.entries(steps)) {
	if (only && only !== what) continue;
	try {
		const right = run(ours, step, false);
		for (const isOpened of [false, true]) {
			const a = run(ours, step, true, isOpened), b = run(untouched, step, true, isOpened), worse = [];
			let same = 0, kept = 0;
			a.out.forEach((got, i) => {
				// not taken back here, but in A1: refusing is safe, and everything stands as after the step
				const isStill = i > 1 && a.isRefused && !right.isRefused, want = right.out[isStill ? i - 2 : i];
				for (const k of new Set([...Object.keys(got), ...Object.keys(want)])) {
					if (got[k] === want[k]) ++same;
					else if (got[k] === (isStill ? b.out[i - 2] : b.out[i])[k] || (isStill && got[k] === a.out[i - 2][k])) ++kept;
					// both have kept the same wrong text for this rule: what is drawn then is wrong in both
					else if (k.endsWith(', drawn') && got[k.slice(0, -7)] !== want[k.slice(0, -7)] && got[k.slice(0, -7)] === b.out[i][k.slice(0, -7)]) ++kept;
					// on his own page it is written in R1C1, but for the right cells, and the untouched editor has such texts there as well
					else if (i % 2 === 0 && isStyle(got[k]) && inA1(got[k]) === String(want[k]) && Object.values(b.out[i]).some(isStyle)) ++kept;
					else worse.push(when[i] + ', ' + k + ': ' + got[k] + '; in A1: ' + want[k] + '; untouched: ' + b.out[i][k]);
				}
			});
			if (worse.length) ++wrong;
			console.log(worse.length ? 'WORSE' : 'ok   ', what + (isOpened ? ', opened in R1C1' : '') + ': ' + same + ' as in A1, ' + kept + ' as in the untouched editor' + (a.isRefused ? ', undo refused' + (right.isRefused ? ' in A1 too' : '') : '') + worse.slice(0, only ? 99 : 4).map(t => '\n      ' + t).join(''));
		}
	} catch (e) {
		++wrong;
		console.log('threw', what, String(e.stack).slice(0, 500));
	}
}
console.log(wrong ? wrong + ' WORSE' : 'nothing worse than untouched');
process.exit(wrong ? 1 : 0);
