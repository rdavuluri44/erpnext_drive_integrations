// Single cells put in or deleted at a coloured rule, against what Excel LTSC 2021 has (C2 deleted: our own reading); a rule whose source is cut to another sheet; and cells cut onto a rule (P61, OFFICE-28). node rule-cells.js TREE
const make = () => { for (const k of Object.keys(require.cache)) delete require.cache[k]; return require('./workbook.js')(process.argv[2]); };
const cells = t => { const o = new Set(); t.split(',').forEach(x => { const [a, b = a] = x.trim().split(':'), p = v => [v.charCodeAt(0), +v.slice(1)], [c1, r1] = p(a), [c2, r2] = p(b); for (let c = c1; c <= c2; c++) for (let r = r1; r <= r2; r++) o.add(String.fromCharCode(c) + r); }); return [...o].sort().join(); };
let bad = 0;
for (const [rule, box, way, right] of [['C2:C9', 'C5:C5', 'left', 'C2:C9'], ['C2:C9', 'C2:C2', 'left', 'C2:C9'], ['C2:D9', 'C5:C5', 'left', 'C2:D4,C6:D9,C5'], ['C2:D9', 'C5:D5', 'left', 'C2:D9'], ['C2:F5', 'D3:D3', 'up', 'C2:F2,C3:C5,E3:F5,D3:D4'],
	['C2:C9', 'C5:C5', 'right', 'C2:C4,C6:C9,D5'], ['C2:D9', 'C5:C5', 'right', 'C2:D4,C6:D9,D5:E5'], ['C2:F5', 'D3:D3', 'down', 'C2:F2,C3:C5,E3:F5,D3:D6']]) {
	const {X, A, sheets: [s], at, start, step} = make(), v = new X.CConditionalFormattingRule(), f = new X.CFormulaCF();
	v.ranges = [at(rule)]; f.Text = '$A2>1'; v.type = A.ECfType.expression; v.aRuleElements.push(f); v.id = 'x'; s.addCFRule(v); start();
	const B = at(box);
	step(() => way === 'left' ? s._shiftCellsLeft(B) : way === 'up' ? s._shiftCellsUp(B) : way === 'right' ? s._shiftCellsRight(B) : s._shiftCellsBottom(B));
	const all = Object.values(s.aConditionalFormattingRules || {}), got = all.map(r => r.ranges.map(x => x.getName()).join()).join(' + '), isRight = got && cells(got.replace(/ \+ /g, ',')) === cells(right);
	const isKnown = way === 'down';                          // a difference that stays, see the register
	if (!isRight && !isKnown) bad++;
	console.log(isRight ? 'as Excel' : isKnown ? 'known   ' : 'OTHER   ', rule, 'delete/insert', box, way, '->', got || 'no rule', all.map(r => r.aRuleElements[0].Text).join(), isRight ? '' : '  Excel: ' + right);
}
const T = require('./pages.js')(process.argv[2]);
// the rule says what most of its cells look at; an area with a sheet's name goes along only with patch 49
const with49 = require('fs').readFileSync(process.argv[2] + '/cell/model/FormulaObjects/parserFormula.js', 'utf8').includes("the sheet's name goes along in every formula");
if (with49) for (const text of ['SUM(Sheet1!$B10:$C10)>1', 'SUM($B10:$C10)>1', 'Sheet1!$B10>1']) for (const [from, to] of [[11, 13], [9, 11]]) {
	const [A, B] = [0, 1].map(T.make);
	for (const p of [A, B]) { const {X, A: a, sheets: [s]} = p.S, v = new X.CConditionalFormattingRule(), f = new X.CFormulaCF(); v.ranges = [p.S.at('F10:F14')]; f.Text = text; v.type = a.ECfType.expression; v.aRuleElements.push(f); v.id = 'r'; s.addCFRule(v); p.S.start(); }
	const say = p => Object.values(p.S.sheets[0].aConditionalFormattingRules).map(r => r.ranges.map(x => x.getName()).join() + ' ' + r.aRuleElements[0].Text).join(';');
	A.get(B.act(() => { const R = B.S.A.Range, b = new R(1, from, 2, to); B.S.sheets[0]._moveRange(b, b.clone(), false, B.S.sheets[1]); }));
	const one = say(B), two = say(A), u = B.undo(); A.get(u);
	if (one !== 'F10:F14 ' + (text.includes('!') ? text.replace('Sheet1', 'Sheet2') : text.replace('$B', 'Sheet2!$B')) || one !== two || !u.length || say(B) !== say(A) || say(B) !== 'F10:F14 ' + text) bad++;
	console.log(text, 'rows', from + 1, to + 1, '->', one, one === two ? '' : 'OTHER PAGE ' + two, '| undo', u.length ? say(B) : 'refused', say(A) === say(B));
}
// cells cut onto two cells of the rule F29:G32, with no rule or with another one, and the undo: what Excel LTSC 2021 leaves of it
const WHOLE = 'F29:G32', LESS = 'F29:F30,F31:G32';
for (const [what, from, rule, right, theirs = ''] of [['from the same sheet, without a rule', 0, '', WHOLE], ['from the same sheet, with another rule', 0, 'E2:F3', WHOLE, 'G29:H30'], ['from the other sheet, without a rule', 1, '', WHOLE],
	['from the other sheet, with another rule', 1, 'E2:F3', LESS, 'G29:H30'], ['from the other sheet, one column with another rule', 1, 'F2:F3', LESS, 'H29:H30'],
	['from the other sheet, a part of the cells of another rule', 1, 'E1:F9', LESS, 'G29:H30'], ['from the other sheet, which has a rule elsewhere', 1, 'A20:A21', LESS]]) for (const isTyped of [false, true]) {
	const [A, B] = [0, 1].map(() => { const p = T.make(), all = p.S.sheets; p.S.rule(all[0], 'F29:G32', '$A29>1'); if (rule) p.S.rule(all[from], rule, '$B2>2'); p.S.start(); return p; });
	const ranges = (p, start) => Object.values(p.S.sheets[0].aConditionalFormattingRules || {}).filter(r => r.aRuleElements[0].Text.startsWith(start)).map(r => r.ranges.map(x => x.getName()).join()).join(), is = (a, b) => a === b || (a && b && cells(a) === cells(b));
	const every = p => p.S.sheets.map(s => Object.values(s.aConditionalFormattingRules || {}).map(r => cells(r.ranges.map(x => x.getName()).join()) + ' ' + r.aRuleElements[0].Text).sort().join(';')).join('|'), was = every(B);
	A.get(B.act(() => B.S.sheets[from]._moveRange(B.S.at('E2:F3'), B.S.at('G29:H30'), false, B.S.sheets[0])));
	const got = ranges(B, '$A'), isRight = is(got, right) && is(ranges(B, '$B'), theirs) && every(A) === every(B);
	if (isTyped) B.get(A.act(() => A.S.sheets[1].getRange2('J9').setValue('his')));
	const u = B.undo(); A.get(u);
	const isBack = u.length && every(A) === was && every(B) === was;
	if (!isRight || !isBack) bad++;
	console.log(isRight ? 'as Excel' : 'OTHER   ', 'cut onto a rule', what + (isTyped ? ', a colleague types' : ''), '->', got, '| undo', isBack ? 'right' : u.length ? 'WRONG' : 'refused');
}
// E2:F3 has a rule and is cut to G29 on the other sheet: what the rule says there, as Excel LTSC 2021 saves it
for (const [text, right] of [['LEN($B2)>2', 'LEN($B29)>2'], ['E2>2', 'G29>2'], ['E8>2', 'G35>2'], ['$B$2>2', '$B$2>2'], ['Sheet2!E9>1', 'Sheet2!G36>1'], ['SUM(E$2:F$3)>1', 'SUM(G$2:H$3)>1'], ['SUM($E$2:$F$3)>1', 'SUM($E$2:$F$3)>1'], ['$E$2>1', '$E$2>1'], ['E$2>1', 'G$2>1']]) {
	const [A, B] = [0, 1].map(() => { const p = T.make(); p.S.rule(p.S.sheets[0], 'E2:F3', text); p.S.start(); return p; });
	const say = (p, i) => Object.values(p.S.sheets[i].aConditionalFormattingRules || {}).map(r => r.ranges.map(x => x.getName()).join() + ' ' + r.aRuleElements[0].Text).join(';'), was = [0, 1].map(i => say(B, i)).join('|');
	A.get(B.act(() => B.S.sheets[0]._moveRange(B.S.at('E2:F3'), B.S.at('G29:H30'), false, B.S.sheets[1])));
	const got = say(B, 1).replace(/'/g, ''), isRight = got === 'G29:H30 ' + right && say(A, 1) === say(B, 1), u = B.undo();
	A.get(u);
	const isBack = u.length && [A, B].every(p => [0, 1].map(i => say(p, i)).join('|') === was);
	if (!isRight || !isBack) bad++;
	console.log(isRight ? 'as Excel' : 'OTHER   ', 'a rule cut to the other sheet', text, '->', got, '| undo', isBack ? 'right' : u.length ? 'WRONG' : 'refused');
}
console.log(bad ? bad + ' WRONG' : 'all right');
process.exit(bad ? 1 : 0);
