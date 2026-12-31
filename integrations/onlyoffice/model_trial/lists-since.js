// (P61, OFFICE-30) The undo of a step with drop-down lists after a colleague has put in or deleted whole rows or columns: every cell of every list looks at what it would look at
// if the step had never been made. What is right is worked out here by counting, with no code of the editor.
// node lists-since.js TREE [ROUNDS] [SEED] [SHOW]
const [, , tree, rounds = 0, seed = 1, verbose] = process.argv;
const T = require('./pages.js')(tree);
let q = +seed * 7919 + 1;
const rnd = n => (q = (q * 48271) % 2147483647) % n, pick = a => a[rnd(a.length)], L = i => String.fromCharCode(65 + i);
const num = t => [...t].reduce((n, x) => n * 26 + x.charCodeAt(0) - 64, 0) - 1;
const REF = /((?:'[^']+'|Sheet\d)!)?(\$?)([A-Z]{1,2})(\$?)(\d+)(?::(\$?)([A-Z]{1,2})(\$?)(\d+))?/g;
// what one cell sees: every reference counted from the first cell of the list
const seen = (text, dr, dc) => String(text).replace(REF, (m, s, a, c, b, r, a2, c2, b2, r2) => {
	const at = (fix, n, d) => fix ? n : n + d, one = [at(b, r - 1, dr), at(a, num(c), dc)], two = c2 ? [at(b2, r2 - 1, dr), at(a2, num(c2), dc)] : one;
	return `<${(s || '').replace(/'/g, '')}${Math.min(one[0], two[0])},${Math.min(one[1], two[1])},${Math.max(one[0], two[0])},${Math.max(one[1], two[1])}>`;
});
const cellsOf = (ranges, texts, into, sheet) => {
	const r0 = Math.min(...ranges.map(r => r.r1)), c0 = Math.min(...ranges.map(r => r.c1));
	for (const r of ranges) for (let y = r.r1; y <= r.r2; y++) for (let x = r.c1; x <= r.c2; x++) {
		const k = `${sheet}!${L(x)}${y + 1}`;
		(into[k] = into[k] || []).push(texts.map(t => seen(t, y - r0, x - c0)).join(' & '));
	}
};
const lists = p => p.S.sheets.map(s => ((s.dataValidations || {}).elems || []));
const texts = v => [v.formula1, v.formula2].filter(f => f && f.text != null).map(f => f.text);
const real = (p, t) => String(t).replace(/^=?MyList$/, () => 'name:' + p.S.wb.dependencyFormulas.getDefNameByName('MyList', null).ref);
const page = p => {
	const o = {};
	lists(p).forEach((all, i) => all.forEach(v => cellsOf(v.ranges, texts(v).map(t => real(p, t)), o, i + 1)));
	return JSON.stringify(Object.keys(o).sort().map(k => k + ' ' + o[k].sort().join(' ; ')));
};
// what the file gets: written and read again by the editor's own writer for one list
const written = p => {
	const {C, w} = p.S, o = {};
	lists(p).forEach((all, i) => all.forEach(v => {
		const mem = new C.CMemory(), W = new w.TRIAL_WRITER(mem, p.S.wb, false, {});
		W.WriteDataValidation(v);
		const bytes = mem.data, end = mem.GetCurPosition(), view = new DataView(bytes.buffer, bytes.byteOffset), raw = [];
		const str = (at, n) => { let s = ''; for (let j = 0; j < n; j += 2) s += String.fromCharCode(view.getUint16(at + j, true)); return s; };
		for (let at = 0; at < end;) {
			const kind = view.getUint8(at + 1);
			at += 2;
			if (kind === 6 || kind === 5 && 0) { const n = view.getUint32(at, true); raw.push(str(at + 4, n)); at += 4 + n; } else at += [0, 1, 2, 3, 4, 8][kind];
		}
		// the cells, then the formulas, as they stand there
		cellsOf(raw[0].split(' ').map(p.S.at), raw.slice(1).map(t => real(p, t)), o, i + 1);
	}));
	return JSON.stringify(Object.keys(o).sort().map(k => k + ' ' + o[k].sort().join(' ; ')));
};
const say = p => lists(p).map(all => all.map(v => v.ranges.map(r => r.getName()).sort().join() + ' ' + texts(v).map(t => real(p, t)).join(' & ')).join('; ')).join(' | ');
const put = (p, all) => {
	const {X, A, wb, sheets} = p.S;
	wb.dependencyFormulas.addDefName('MyList', all.name || 'Sheet1!$C$10:$C$14', null, false);
	all.forEach(({s, where, f}, n) => {
		const v = T.val(p.S, sheets[s], where, f[0]);
		v.Id = 'v' + n;
		if (f[1]) { v.type = A.EDataValidationType.Whole; v.operator = 0; v.formula2 = new (A.CDataFormula || X.CDataFormula)(f[1]); v._init(sheets[s]); }
	});
};
const go = (p, o) => {
	const {A} = p.S, s = p.S.sheets[o.s], I = A.c_oAscInsertOptions, D = A.c_oAscDeleteOptions;
	if (o.kind === 'line') return T.line(p, o, o.s);
	if (o.kind === 'sort') return s.getRange3(o.r1, o.c1, o.r2, o.c2).sort(A.c_oAscSortOptions.Ascending, o.c1);
	if (o.kind === 'clear') return s.clearDataValidation([new A.Range(o.c1, o.r1, o.c2, o.r2)], true);
	const B = new A.Range(o.c1, o.r1, o.c2, o.r2);
	if (o.kind === 'cut') return s._moveRange(B, new A.Range(o.c1 + o.dc, o.r1 + o.dr, o.c2 + o.dc, o.r2 + o.dr), false, p.S.sheets[o.to]);
	const say = (add, t) => s.shiftDataValidation(add, (add ? I : D)[t], B, true);
	if (o.kind === 'down') { s._shiftCellsBottom(B); say(true, 'InsertCellsAndShiftDown'); }
	if (o.kind === 'right') { s._shiftCellsRight(B); say(true, 'InsertCellsAndShiftRight'); }
	if (o.kind === 'up') { say(false, 'DeleteCellsAndShiftTop'); s._shiftCellsUp(B); }
	if (o.kind === 'left') { say(false, 'DeleteCellsAndShiftLeft'); s._shiftCellsLeft(B); }
};

// an interval after rows were put in or taken out; null: nothing is left
const pass = ([lo, hi], o) => {
	if (o.add) return o.at <= lo ? [lo + o.n, hi + o.n] : o.at <= hi ? [lo, hi + o.n] : [lo, hi];
	const end = o.at + o.n - 1, cut = x => x < o.at ? x : x <= end ? null : x - o.n;
	if (o.at <= lo && hi <= end) return null;
	return [lo >= o.at && lo <= end ? o.at : cut(lo), hi >= o.at && hi <= end ? o.at - 1 : cut(hi)];
};
const through = (box, sheet, ops) => ops.reduce((b, o) => {                // box: {r: [lo, hi], c: [lo, hi]}
	if (!b || o.s !== sheet) return b;
	const next = pass(o.row ? b.r : b.c, o);
	return next && (o.row ? {r: next, c: b.c} : {r: b.r, c: next});
}, box);
const NONE = Symbol('one text is not enough');
// the text that says for all cells what they have to look at; NONE: there is none, it would take several
const textFor = (text, sheet, cells, firstWas, firstNow, ops) => {
	let isNone = false;
	const res = String(text).replace(REF, (m, s, a, c, b, r, a2, c2, b2, r2) => {
		const there = s ? +s.match(/\d/)[0] - 1 : sheet, two = !!c2, R1 = r - 1, C1 = num(c), R2 = two ? r2 - 1 : R1, C2 = two ? num(c2) : C1, votes = new Set();
		let gone = 0;
		for (const {was, now} of cells) {
			const dr = was[0] - firstWas[0], dc = was[1] - firstWas[1], p = [b ? R1 : R1 + dr, a ? C1 : C1 + dc, (two ? b2 : b) ? R2 : R2 + dr, (two ? a2 : a) ? C2 : C2 + dc];
			const box = through({r: [Math.min(p[0], p[2]), Math.max(p[0], p[2])], c: [Math.min(p[1], p[3]), Math.max(p[1], p[3])]}, there, ops);
			if (!box) { gone++; continue; }
			const q = [p[0] <= p[2] ? box.r[0] : box.r[1], p[1] <= p[3] ? box.c[0] : box.c[1], p[0] <= p[2] ? box.r[1] : box.r[0], p[1] <= p[3] ? box.c[1] : box.c[0]];
			const ro = now[0] - firstNow[0], co = now[1] - firstNow[1];
			votes.add([b ? q[0] : q[0] - ro, a ? q[1] : q[1] - co, (two ? b2 : b) ? q[2] : q[2] - ro, (two ? a2 : a) ? q[3] : q[3] - co].join());
		}
		if (gone && !votes.size) return '#REF!';
		if (gone || votes.size !== 1) { isNone = true; return m; }
		const [x1, y1, x2, y2] = [...votes][0].split(',').map(Number);
		if (x1 < 0 || y1 < 0 || x2 < 0 || y2 < 0) { isNone = true; return m; }
		return (s || '') + a + L(y1) + b + (x1 + 1) + (two ? ':' + a2 + L(y2) + b2 + (x2 + 1) : '');
	});
	return isNone ? NONE : res;
};
const wanted = (all, ops) => {
	const o = {};
	const name = textFor(all.name || 'Sheet1!$C$10:$C$14', 0, [{was: [0, 0], now: [0, 0]}], [0, 0], [0, 0], ops);
	for (const {s, where, f} of all) {
		const was = where.map(at0), cells = [], now = [];
		for (const b of was) {
			const box = through(b, s, ops);
			if (box) now.push({r1: box.r[0], r2: box.r[1], c1: box.c[0], c2: box.c[1]});
			for (let r = b.r[0]; r <= b.r[1]; r++) for (let c = b.c[0]; c <= b.c[1]; c++) {
				const one = through({r: [r, r], c: [c, c]}, s, ops);
				if (one) cells.push({was: [r, c], now: [one.r[0], one.c[0]]});
			}
		}
		if (!cells.length) continue;
		const first = [Math.min(...was.map(b => b.r[0])), Math.min(...was.map(b => b.c[0]))], firstNow = [Math.min(...now.map(b => b.r1)), Math.min(...now.map(b => b.c1))];
		const says = f.filter(Boolean).map(t => t === 'MyList' ? 'name:' + name : textFor(t, s, cells, first, firstNow, ops));
		if (says.includes(NONE)) return null;
		cellsOf(now, says, o, s + 1);
	}
	return JSON.stringify(Object.keys(o).sort().map(k => k + ' ' + o[k].sort().join(' ; ')));
};
const at0 = t => { const m = t.match(/^([A-Z]+)(\d+)(?::([A-Z]+)(\d+))?$/), r = m[2] - 1, c = num(m[1]); return {r: [r, m[4] ? m[4] - 1 : r], c: [c, m[3] ? num(m[3]) : c]}; };
const count = {right: 0, refused: 0, WRONG: 0, 'written wrong': 0, threw: 0, 'several texts needed': 0, 'the colleague was refused': 0}, by = {}, why = {};
let shown = 0;
// a colleague deletes what only the noted list has, and takes that back: it looks like new rows then. Coming back wrong is never allowed, a refusal is
const box = (r1, r2, c1 = 0, c2 = 16383) => ({r1, r2, c1, c2}), out = (at, n = 1, s = 0, row = true) => ({kind: 'line', s, row, add: false, at, n});
const clear = (r1, r2) => ({kind: 'clear', s: 0, r1, r2, c1: 5, c2: 5});
for (const [name, source, step, theirs] of [
	['the list deleted, its first source row by the colleague and back', '$C$30:$C$34', out(9, 5), out(24)],
	['the same with the source on the other sheet', 'Sheet2!$C$30:$C$34', out(9, 5), out(29, 1, 1)],
	['the list deleted, its whole source and back', '$C$30:$C$34', out(9, 5), out(24, 5)],
	['the list deleted, the column of its source and back', '$C$30:$C$34', out(9, 5), out(2, 1, 0, false)],
	['the list cleared, a row of its cells and back', '$C$30:$C$34', clear(9, 13), out(9)],
	['a part of the list cleared, a row of that part and back', '$C$30:$C$34', clear(9, 10), out(9)],
	['a part of the list cleared, a row of the rest and back', '$C$30:$C$34', clear(9, 10), out(12)],
	['the column of the list deleted, a row of its cells and back', '$C$30:$C$34', out(5, 1, 0, false), out(9)],
	['the list deleted, a row far below and back', '$C$30:$C$34', out(9, 5), out(50)],
	['the list deleted, its source cut to the other sheet and back', '$C$30:$C$34', out(9, 5), {kind: 'cut', s: 0, to: 1, r1: 24, r2: 28, c1: 2, c2: 2, dr: 0, dc: 0}],
	['the list deleted, a part of its source cut and back', '$C$30:$C$34', out(9, 5), {kind: 'cut', s: 0, to: 0, r1: 24, r2: 25, c1: 2, c2: 2, dr: 0, dc: 9}],
	['the list deleted, its source sorted and back', '$C$30:$C$34', out(9, 5), {kind: 'sort', s: 0, r1: 24, r2: 28, c1: 2, c2: 2}],
	['two rows of the list deleted, a row of the source and back', '$C$30:$C$34', out(10, 2), out(28)],
]) {
	const [A, B] = [0, 1].map(T.make), all = [{s: 0, where: ['F10:F14'], f: [source]}];
	for (const p of [A, B]) { put(p, all); for (let r = 25; r < 35; r++) p.S.sheets[0].getRange2('C' + r).setValue('w' + (90 - r)); p.S.start(); }
	const start = page(B), text = [say(B)];
	const next = () => text.push(say(B));
	A.get(B.act(() => go(B, step))); next();
	B.get(A.act(() => go(A, theirs))); next();
	const back = A.undo();
	B.get(back); next();
	const before = page(B), u = B.undo();
	A.get(u); next();
	const want = u.length ? start : before, res = !back.length ? 'threw' : page(A) !== want || page(B) !== want ? 'WRONG' : u.length ? 'right' : 'refused';
	count[res]++;
	console.log(res.padEnd(7), name + ':', text.join(' -> '));
}
for (let k = 0; k < +rounds; k++) {
	const all = [];
	const source = [1 + rnd(3), 4 + rnd(20)];
	for (let n = 1 + rnd(3); n > 0; n--) {
		const s = rnd(4) ? 0 : 1, r = 5 + rnd(12), c = 5 + rnd(3) + 4 * n, h = rnd(9), wd = rnd(4) ? 0 : 1 + rnd(2), other = rnd(3) ? '' : `Sheet${2 - s}!`, x = r + pick([1, 1, 1, 2, 0, -1, 4, 9]), y = pick([1, 2, 3, c - 1]);
		const ref = pick([() => `$${L(y)}$${x + 1}:$${L(y)}$${x + 5}`, () => `$${L(source[0])}$${source[1]}:$${L(source[0])}$${source[1] + 4}`, () => `Sheet2!$${L(source[0])}$${source[1]}:$${L(source[0])}$${source[1] + 4}`,
			() => `${other}$${L(y)}$${x}:$${L(y)}$${x + 4}`, () => `${other}$${L(y)}${x}`, () => `$${L(y)}${x}`, () => `${L(y)}$${x}`, () => `${other}${L(y)}${x}`,
			() => `$${L(y)}$3:$${L(y)}${x}`, () => `${L(c)}${r + 1}>${other}$${L(y)}${x}`, () => `SUM(${other}$${L(y)}${x}:$${L(y)}${x + 2})>1`, () => '"yes,no"', () => 'MyList']);
		const where = [`${L(c)}${r + 1}:${L(c + wd)}${r + 1 + h}`];
		if (!rnd(5)) where.push(`${L(c)}${r + h + 4}:${L(c)}${r + h + 5}`);
		all.push({s, where, f: rnd(5) ? [ref()] : [`$${L(y)}${x}`, `$${L(y + 1)}${x + 1}`]});
	}
	all.name = `Sheet${1 + rnd(2)}!$C$${5 + rnd(6)}:$C$${12 + rnd(6)}`;
	const step = () => {
		const s = rnd(3) ? 0 : 1, kind = pick(['line', 'line', 'line', 'line', 'line', 'line', 'line', 'line', 'cut', 'up']), r1 = rnd(26), c1 = rnd(10), r2 = r1 + rnd(6), c2 = c1 + rnd(3);
		if (kind === 'line') { const isRow = rnd(5) > 0; return {kind, s, row: isRow, add: rnd(2) > 0, at: isRow ? r1 : rnd(12), n: 1 + rnd(isRow ? 5 : 2)}; }
		return {kind, s, r1, c1, r2, c2, to: kind === 'cut' && !rnd(4) ? 1 - s : s, dr: 1 + rnd(9), dc: rnd(9)};
	};
	const mine = Array.from({length: rnd(3) ? 1 : 2}, step), when = mine.length > 1 && rnd(2) ? 1 : mine.length;
	// rows and columns by name: on the page with my steps, and where I did nothing
	const make = () => [0, 1].map(() => ({true: Array.from({length: 90}, (x, i) => 'o' + i), false: Array.from({length: 40}, (x, i) => 'o' + i)}));
	const here = make(), alone = make(), theirs = [], apart = [];
	const act = (all, o, name) => { const a = all[o.s][o.row]; if (o.add) a.splice(o.at, 0, ...Array.from({length: o.n}, (x, i) => name + i)); else a.splice(o.at, o.n); };
	mine.slice(0, when).forEach((o, i) => { if (o.kind === 'line') act(here, o, 'm' + i + '-'); });
	let isPlain = true;
	const stack = [];
	for (let i = 1 + rnd(3); i > 0 && isPlain; i--) {
		const o = {kind: 'line', s: rnd(3) ? 0 : 1, row: rnd(5) > 0, add: rnd(2) > 0};
		o.at = rnd(o.row ? 36 : 14); o.n = 1 + rnd(o.row ? 3 : 1);
		const a = here[o.s][o.row], b = alone[o.s][o.row], was = JSON.stringify([here, alone, apart]);
		if (o.add) {
			const x = b.indexOf(a.slice(o.at).find(n => n[0] !== 'm')), y = b.indexOf(a.slice(0, o.at).reverse().find(n => n[0] !== 'm'));
			if (x !== y + 1) { isPlain = false; break; }                       // in the gap of my rows: before or behind them? Nobody can say
			const there = {...o, at: x};
			act(alone, there, 't' + i + '-'); apart.push(there);
		} else {
			const runs = [];                                                // as one block where they are side by side: the editor chooses its text once for a block
			a.slice(o.at, o.at + o.n).filter(n => n[0] !== 'm').map(n => b.indexOf(n)).reverse().forEach(x => { const last = runs[runs.length - 1]; if (last && last.at === x + 1) { last.at = x; last.n++; } else runs.push({...o, at: x, n: 1}); });
			runs.forEach(there => { act(alone, there); apart.push(there); });
		}
		act(here, o, 't' + i + '-');
		theirs.push(o);
		stack.push(was);
		while (stack.length && !rnd(3)) {                                     // the colleague takes the last one back
			const [h, l, t] = JSON.parse(stack.pop());
			here.splice(0, 2, ...h); alone.splice(0, 2, ...l); apart.splice(0, 99, ...t);
			theirs.push({kind: 'undo'});
		}
	}
	if (!isPlain || (mine.some(o => o.kind === 'cut' && !o.dr && !o.dc))) { k--; continue; }
	const kind = mine.map(o => o.kind === 'line' ? (o.row ? 'rows ' : 'columns ') + (o.add ? 'in' : 'out') : o.kind).join('+') + (when < mine.length ? ', theirs between' : '') + (theirs.some(o => o.kind === 'undo') ? ', theirs taken back' : '');
	const b = by[kind] = by[kind] || [0, 0, 0];
	try {
		const [A, B, late] = [0, 1, 2].map(T.make);
		for (const p of [A, B, late]) { put(p, all); p.S.start(); }
		if (page(B) !== wanted(all, [])) throw new Error('the trial itself: ' + page(B) + ' --- ' + wanted(all, []));
		const sent = [], give = (to, s) => { sent.push(...s); to.get(s); }, text = [say(B)];
		mine.forEach((o, i) => { give(A, B.act(() => go(B, o))); if (i + 1 === when) theirs.forEach(o => {
			const s = o.kind === 'undo' ? A.undo() : A.act(() => go(A, o));
			if (o.kind === 'undo' && !s.length) throw null;                     // refused for the colleague: then there is another right answer
			give(B, s);
		}); text.push(say(B)); });
		let want = wanted(all, apart), res = 'right';
		if (!want) {                                                            // the editor chooses one text then: the same as where nobody else was
			const only = T.make(); put(only, all); only.S.start();
			apart.forEach(o => only.act(() => go(only, o)));
			want = page(only); count['several texts needed']++;
		}
		for (let i = mine.length - 1; i >= 0; i--) {
			const before = page(B), u = B.undo();
			give(A, u);
			text.push(say(B));
			if (!u.length) { res = 'refused'; want = before; const r = (B.log.slice(-1)[0] || '?').replace('undoOwnStep refused: ', '').replace(/[:,].*/, ''); why[r] = (why[r] || 0) + 1; break; }
		}
		late.get(sent);
		const bad = [['mine', page(B)], ['theirs', page(A)], ['late', page(late)]].filter(x => x[1] !== want).map(x => x[0]);
		if (!bad.length && written(B) !== page(B)) { count['written wrong']++; if (shown++ < 3) console.log('WRITTEN', text.slice(-1)[0]); }
		if (bad.length) res = 'WRONG';
		count[res]++;
		b[res === 'right' ? 0 : res === 'refused' ? 1 : 2]++;
		if (res === 'WRONG' && shown++ < (+verbose || 4)) console.log(`WRONG ${kind} for ${bad}: ${text.join(' -> ')}\n   right ${want.slice(0, 500)}\n   is    ${page(B).slice(0, 500)}\n   ${JSON.stringify([mine, theirs, apart, when])}`);
	} catch (e) {
		if (e === null) { count['the colleague was refused']++; continue; }
		count.threw++;
		if (shown++ < 3) console.log('threw', kind, String(e.stack).slice(0, 900));
	}
}
console.log(JSON.stringify(count), JSON.stringify(why));
console.log('right/refused/wrong:', Object.entries(by).map(([k, v]) => k + ' ' + v.join('/')).join('; '));
process.exit(count.WRONG + count['written wrong'] + count.threw ? 1 : 0);
