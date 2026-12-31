// After an undo every cell of every coloured rule looks at what it looked at before the step: on both pages, and for one who opens the file late.
// What it looks at is worked out here from the text, cell by cell, with no code of the editor (P61, OFFICE-24, OFFICE-28).
// node rules.js SDKJS [ROUNDS [SEED [SHOW]]]      SDKJS: the source with our patches; without rounds only the fixed cases. ROWS=1: only rows, more often with a colleague's
const [, , tree, rounds = 0, seed = 1, verbose] = process.argv;
const T = require('./pages.js')(tree);
let q = +seed * 7919 + 1;
const rnd = n => (q = (q * 48271) % 2147483647) % n, pick = a => a[rnd(a.length)], L = i => String.fromCharCode(65 + i);
const num = t => [...t].reduce((n, x) => n * 26 + x.charCodeAt(0) - 64, 0) - 1;
const REF = /((?:'[^']+'|Sheet\d)!)?(\$?)([A-Z]{1,2})(\$?)(\d+)(?::(\$?)([A-Z]{1,2})(\$?)(\d+))?/g;
// what one cell sees: every reference counted from the first cell of the list
const M = [1048576, 16384], mod = (n, m) => ((n % m) + m) % m;
const seen = (text, dr, dc) => String(text).replace(REF, (m, s, a, c, b, r, a2, c2, b2, r2) => {
	const at = (fix, n, d, k) => mod(fix ? n : n + d, M[k]), one = [at(b, r - 1, dr, 0), at(a, num(c), dc, 1)], two = c2 ? [at(b2, r2 - 1, dr, 0), at(a2, num(c2), dc, 1)] : one;
	return `<${(s || '').replace(/'/g, '')}${Math.min(one[0], two[0])},${Math.min(one[1], two[1])},${Math.max(one[0], two[0])},${Math.max(one[1], two[1])}>`;
});
const cellsOf = (ranges, texts, into, sheet) => {
	const r0 = Math.min(...ranges.map(r => r.r1)), c0 = Math.min(...ranges.map(r => r.c1));
	for (const r of ranges) for (let y = r.r1; y <= r.r2; y++) for (let x = r.c1; x <= r.c2; x++) {
		const k = `${sheet}!${L(x)}${y + 1}`;
		(into[k] = into[k] || []).push(texts.map(t => seen(t, y - r0, x - c0)).join(' & '));
	}
};
const lists = p => p.S.sheets.map(s => Object.values(s.aConditionalFormattingRules || {}));
const texts = v => v.aRuleElements.flatMap(e => e.aCFVOs ? e.aCFVOs.map(x => x.Val) : [e.Text]);
const real = (p, t) => String(t).replace(/^=?MyList$/, () => 'name:' + p.S.wb.dependencyFormulas.getDefNameByName('MyList', null).ref);
const page = p => {
	const o = {};
	lists(p).forEach((all, i) => all.forEach(v => cellsOf(v.ranges, texts(v).map(t => real(p, t)), o, i + 1)));
	return JSON.stringify(Object.keys(o).sort().map(k => k + ' ' + o[k].sort().join(' ; ')));
};
const say = p => lists(p).map(all => all.map(v => v.ranges.map(r => r.getName()).sort().join() + ' ' + texts(v).map(t => real(p, t)).join(' & ')).join('; ')).join(' | ');
const put = (p, all) => {
	const {X, A, wb, sheets} = p.S;
	wb.dependencyFormulas.addDefName('MyList', all.name || 'Sheet1!$C$10:$C$14', null, false);
	all.forEach(({s, where, f}, n) => {
		const v = new X.CConditionalFormattingRule();
		v.ranges = where.map(p.S.at);
		if (f[1]) {
			const e = new X.CColorScale();
			v.type = A.ECfType.colorScale;
			f.forEach(t => { const o = new X.CConditionalFormatValueObject(); o.Type = A.c_oAscCfvoType.Formula; o.Val = t; e.aCFVOs.push(o); });
			v.aRuleElements.push(e);
		} else {
			const t = new X.CFormulaCF();
			t.Text = f[0];
			v.type = A.ECfType.expression;
			v.aRuleElements.push(t);
		}
		v.id = 'r' + n;
		sheets[s].addCFRule(v);
	});
};
const go = (p, o) => {
	const {A} = p.S, s = p.S.sheets[o.s], I = A.c_oAscInsertOptions, D = A.c_oAscDeleteOptions;
	if (o.kind === 'line') return T.line(p, o, o.s);
	const B = new A.Range(o.c1, o.r1, o.c2, o.r2);
	if (o.kind === 'cut') return s._moveRange(B, new A.Range(o.c1 + o.dc, o.r1 + o.dr, o.c2 + o.dc, o.r2 + o.dr), false, p.S.sheets[o.to]);
	const say = () => {};
	if (o.kind === 'down') { s._shiftCellsBottom(B); say(true, 'InsertCellsAndShiftDown'); }
	if (o.kind === 'right') { s._shiftCellsRight(B); say(true, 'InsertCellsAndShiftRight'); }
	if (o.kind === 'up') { say(false, 'DeleteCellsAndShiftTop'); s._shiftCellsUp(B); }
	if (o.kind === 'left') { say(false, 'DeleteCellsAndShiftLeft'); s._shiftCellsLeft(B); }
};
const count = {right: 0, refused: 0, WRONG: 0, threw: 0}, by = {};
let shown = 0;
// theirs: the colleague's step, as it stands after mine; alone: the same on a page where I did nothing
const round = (what, all, mine, theirs, alone, when = mine.length) => {
	const kind = (what || mine.map(o => o.kind + (o.kind === 'line' ? (o.row ? ' rows ' : ' columns ') + (o.add ? 'in' : 'out') : '')).join(', ')) + (theirs ? (when < mine.length ? ' + theirs between' : ' + theirs') : '');
	const b = by[kind] = by[kind] || {right: 0, refused: 0, WRONG: 0};
	try {
		const [A, B, late, only] = [0, 1, 2, 3].map(T.make);
		for (const p of [A, B, late, only]) { put(p, all); p.S.start(); }
		const sent = [], pass = (to, s) => { sent.push(...s); to.get(s); }, states = [page(B)], text = [say(B)];
		mine.forEach((o, i) => {
			pass(A, B.act(() => go(B, o))); states.push(page(B)); text.push(say(B));
			if (theirs && i + 1 === when) { pass(B, A.act(() => go(A, theirs))); only.act(() => go(only, alone)); text.push(say(B)); }
		});
		let res = 'right', want = states[mine.length];
		for (let i = mine.length - 1; i >= 0; i--) {
			const before = page(B), u = B.undo();
			pass(A, u);
			text.push(say(B));
			if (!u.length) { res = 'refused'; want = before; break; }
			want = theirs ? (i ? null : page(only)) : states[i];
			if (want && page(B) !== want) break;
		}
		late.get(sent);
		const bad = [['mine', page(B)], ['theirs', page(A)], ['late', page(late)]].filter(x => want && x[1] !== want).map(x => x[0]);
		if (bad.length) res = 'WRONG';
		count[res]++;
		b[res]++;
		if (what || (res === 'WRONG' && shown++ < (+verbose || 4))) console.log(`${res.padEnd(7)} ${kind}: ${text.join(' -> ')}${bad.length ? '  wrong for: ' + bad + (theirs ? ', right is ' + say(only) : '') : ''} ${res === 'refused' ? (B.log.slice(-1)[0] || '').replace('undoOwnStep refused: ', '') : ''}${what ? '' : ' ' + JSON.stringify([mine, theirs, when])}`.slice(0, 700));
	} catch (e) {
		count.threw++;
		if (shown++ < 3) console.log('threw', kind, String(e.stack).split('\n').slice(0, 4).join(' ').slice(0, 500));
	}
};
const row = (at, n, add, s = 0) => ({kind: 'line', row: true, at, n, add, s}), one = (where, ...f) => [{s: 0, where: [where], f}];
const far = row(200, 1, true);
for (const theirs of [null, far]) {
	round('$C23, a row in at 15', one('F10:F28', '$C23'), [row(14, 1, true)], theirs, theirs);
	round('$C23, two rows in', one('F10:F28', '$C23'), [row(14, 1, true), row(14, 1, true)], theirs, theirs);
	round('three of five gone on the other sheet', one('F10:F14', 'Sheet2!$C10'), [row(11, 3, false, 1)], theirs, theirs);
	round('three of five gone, three rows below', one('F10:F14', '$C13'), [row(14, 3, false)], theirs, theirs);
	round('A10:A12 cut to H10', one('F10:F14', '$H10'), [{kind: 'cut', s: 0, to: 0, c1: 0, c2: 0, r1: 9, r2: 11, dr: 0, dc: 7}], theirs, theirs);
}
for (let k = 0; k < +rounds; k++) {
	const all = [];
	for (let n = 1 + rnd(3); n > 0; n--) {
		const s = rnd(4) ? 0 : 1, r = 5 + rnd(8), c = 5 + rnd(3) + 4 * n, h = rnd(9), wd = rnd(4) ? 0 : 1 + rnd(2), other = rnd(3) ? '' : `Sheet${2 - s}!`, x = r + pick([1, 1, 1, 2, 0, -1, 4, 9]), y = pick([1, 2, 3, c - 1]);
		const ref = pick([() => `$${L(y)}$${x + 1}:$${L(y)}$${x + 5}`, () => `${other}$${L(y)}$${x}:$${L(y)}$${x + 4}`, () => `${other}$${L(y)}${x}`, () => `$${L(y)}${x}`, () => `${L(y)}$${x}`, () => `${other}${L(y)}${x}`,
			() => `$${L(y)}$3:$${L(y)}${x}`, () => `${L(c)}${r + 1}>${other}$${L(y)}${x}`, () => `SUM(${other}$${L(y)}${x}:$${L(y)}${x + 2})>1`, () => '"yes,no"', () => 'MyList', () => 'MyList']);
		const where = [`${L(c)}${r + 1}:${L(c + wd)}${r + 1 + h}`];
		if (!rnd(5)) where.push(`${L(c)}${r + h + 4}:${L(c)}${r + h + 5}`);
		all.push({s, where, f: rnd(4) ? [ref()] : [`$${L(y)}$${x}`, `$${L(y + 1)}$${x + 1}`]});
	}
	all.name = `Sheet${1 + rnd(2)}!$C$${5 + rnd(6)}:$C$${12 + rnd(6)}`;
	const step = () => {
		const s = rnd(3) ? 0 : 1, kind = process.env.ROWS ? 'line' : pick(['line', 'line', 'line', 'line', 'cut', 'cut', 'cut', 'up', 'down', 'left', 'right']), r1 = rnd(22), c1 = rnd(kind === 'cut' ? 6 : 10), r2 = r1 + rnd(6), c2 = c1 + rnd(3);
		if (kind === 'line') { const isRow = !!process.env.ROWS || rnd(4) > 0; return {kind, s, row: isRow, add: rnd(2) > 0, at: isRow ? r1 : rnd(9), n: 1 + rnd(isRow ? 5 : 2)}; }
		return {kind, s, r1, c1, r2, c2, to: kind === 'cut' && !rnd(4) ? 1 - s : s, dr: rnd(12) - Math.min(5, r1), dc: rnd(9) - Math.min(4, c1)};
	};
	const mine = Array.from({length: rnd(4) ? 1 : 2}, step);
	if (mine.some(o => o.kind === 'cut' && !o.dr && !o.dc && o.to === o.s)) { k--; continue; }
	// a row of the colleague, counted back through my rows; not where it would be ambiguous
	let theirs = null, alone = null;
	const when = mine.length > 1 && rnd(2) ? 1 : mine.length;
	if (rnd(3) && mine.every(o => o.kind === 'line' && o.row)) {
		const s = rnd(3) ? 0 : 1;
		let at = rnd(45), isPlain = true;
		theirs = row(at, 1, rnd(2) > 0, s);
		for (const o of mine.slice(0, when).reverse()) if (o.s === s) {
			if (o.add) { if (at >= o.at - 1 && at <= o.at + o.n) isPlain = false; else if (at > o.at) at -= o.n; } else { if (Math.abs(at - o.at) <= 1) isPlain = false; else if (at > o.at) at += o.n; }
		}
		if (!isPlain) { k--; continue; }
		alone = {...theirs, at};
	}
	round('', all, mine, theirs, alone, when);
}
console.log(JSON.stringify(count));
if (+rounds) console.log('right/refused/wrong:', Object.entries(by).filter(([k]) => !/^(\$|three|A10)/.test(k)).map(([k, v]) => `${k} ${v.right}/${v.refused}/${v.WRONG}`).slice(0, 16).join('; '));
for (const [k, v] of Object.entries(by)) if (v.WRONG && rounds > 0) console.log('  ', k, JSON.stringify(v));
process.exit(count.WRONG + count.threw ? 1 : 0);
