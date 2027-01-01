// The formula of a coloured rule when cells move (register OFFICE-28), tried on the editor's own functions in node, without a browser:
//     node rule_oracle.js SDKJS_WITH_OUR_PATCHES [ROUNDS] [SEED] [HOW_MANY_TO_SHOW]
// A random rule on a small sheet (so that its edges come often) and a random move. The formula is written out for each cell of the rule by itself, and ONLYOFFICE's
// own parserFormula.shiftCells moves each of them. Where more than half of the cells then look the same way, the rule must say that for them; else it must say what
// the untouched editor makes of it. It also counts the cells each text is right for: ours may never be fewer than the untouched editor's.
const fs = require('fs'), path = require('path'), vm = require('vm');
// the model of the cell editor from its source, with a sheet of this size
function load(root, rows, cols) {
	const cfg = JSON.parse(fs.readFileSync(path.join(root, 'configs/cell.json'), 'utf8')).sdk;
	const nothing = () => {};
	const node = new Proxy(function () {}, {get: (t, k) => k === Symbol.toPrimitive ? () => '' : k === 'length' ? 0 : k === Symbol.iterator ? undefined : node, apply: () => node, construct: () => node, set: () => true});
	const w = {console, setTimeout, clearTimeout, setInterval: nothing, clearInterval: nothing, performance, Uint8Array, TextDecoder, TextEncoder, URL,
		navigator: {userAgent: 'node', platform: '', appVersion: '', language: 'en'}, location: {search: '', href: '', protocol: 'http:', host: ''},
		document: node, Image: function () {}, XMLHttpRequest: function () {}, requestAnimationFrame: nothing, addEventListener: nothing, removeEventListener: nothing,
		devicePixelRatio: 1, localStorage: {getItem: () => null, setItem: nothing}, atob, btoa, screen: {}, Worker: function () {}, HTMLElement: function () {}, Element: function () {}, Node: function () {}, Event: function () {}, MouseEvent: function () {}};
	w.window = w; w.self = w; w.top = w; w.parent = w; w.global = undefined;
	vm.createContext(w);
	const bad = [];
	w.jQuery = w.$ = node;
	for (const name of ['XREG', ...cfg.min, ...cfg.common]) {
		let code = fs.readFileSync(name === 'XREG' ? path.join(root, 'vendor/xregexp-all-min.js') : path.join(root, name), 'utf8').replace(/^\uFEFF/, '');
		if (rows) code = code.replace(/\b1048576\b/g, rows).replace(/\b1048575\b/g, rows - 1).replace(/\b16384\b(?=;|,)/g, cols);
		try { vm.runInContext(code, w, {filename: name}); } catch (e) { bad.push(name + ': ' + String(e.stack).split('\n').slice(0, 2).join(' ')); }
	}
	return {w, bad};
}
const [root, rounds, seed0, verbose] = [process.argv[2], +process.argv[3] || 20000, +process.argv[4] || 28, process.argv[5]];
const N = 24, M = 10;
const {w, bad} = load(root, N, M); if (bad.length) { console.log(bad); process.exit(1); }
const X = w.AscCommonExcel, C = w.AscCommon, A = w.Asc, T = X.cElementType, K = C.c_oNotifyType;
const nothing = () => {}, soft = new Proxy(function () {}, {get: (t, k) => k === Symbol.toPrimitive ? () => '' : soft, apply: () => undefined});
const api = {isDocumentLoadComplete: true, asc_getLocale: () => 1033, handlers: {trigger: nothing}, sendEvent: nothing};
A.editor = w.editor = new Proxy(api, {get: (t, k) => k in t ? t[k] : soft});
C.g_oTableId.init(A.editor);
const wb = api.wbModel = new X.Workbook(new X.asc_CHandlersList(), A.editor, true);
C.History.init(wb);
C.CollaborativeEditing = api.collaborativeEditing = new X.CCollaborativeEditing(new X.asc_CHandlersList());
for (const [i, n] of ['One', 'Two'].entries()) { const s = new X.Worksheet(wb, i); s.sName = n; wb.aWorksheets.push(s); wb.aWorksheetsById[s.getId()] = s; }
const [one, two] = wb.aWorksheets;
let seed = seed0;
const rnd = n => {
	seed = (seed + 0x6D2B79F5) | 0;
	let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
	t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
	return Math.floor(((t ^ (t >>> 14)) >>> 0) / 4294967296 * n);
};
const pick = a => a[rnd(a.length)];
const col = c => String.fromCharCode(65 + c);
const area = (rows, cols) => { const r1 = rnd(N), c1 = rnd(M); return new A.Range(c1, r1, Math.min(M - 1, c1 + rnd(cols)), Math.min(N - 1, r1 + rnd(rows))); };
function reference(at) {
	const abs = pick([0, 1, 2, 2, 3]), cell = (r, c) => (abs & 2 ? '$' : '') + col(c) + (abs & 1 ? '$' : '') + (r + 1);
	const near = () => [Math.max(0, Math.min(N - 1, at.r1 + rnd(5) - 2)), rnd(M)];
	const [r, c] = abs & 1 ? [rnd(N), rnd(M)] : near(), sheet = pick(['', '', '', 'Two!', 'One!']);
	switch (rnd(6)) {
		case 0: { const d = Math.min(M - 1, c + rnd(3)); return sheet + `$${col(c)}:$${col(d)}`; }
		case 1: return sheet + `$${r + 1}:$${r + 1}`;
		case 2: case 3: { const r2 = Math.min(N - 1, r + rnd(5)), c2 = Math.min(M - 1, c + rnd(3)); return sheet + cell(r, c) + ':' + cell(r2, c2); }
	}
	return sheet + cell(r, c);
}
const parse = text => { const f = new X.parserFormula(text, {onFormulaEvent: nothing}, one); f.parse(); return f; };
const moveTo = (f, r, c) => { f.outStack = f.outStack.map(e => f.applyOffset(e, new C.CellBase(r, c))); return f; };
const isRef = e => [T.cell, T.cellsRange, T.cell3D, T.cellsRange3D].includes(e.type);
// what a formula looks at, seen from its cell
function way(f, r, c) {
	return f.outStack.map(e => {
		if (e.type === T.error) return '#';
		if (!isRef(e)) return '';
		const b = e.getBBox0(), all = [b.r1 === 0 && b.r2 === N - 1, b.c1 === 0 && b.c2 === M - 1];
		const row = (x, t) => all[0] || b.isAbsRow(t) ? '$' + x : (x - r + 2 * N) % N, cl = (x, t) => all[1] || b.isAbsCol(t) ? '$' + x : (x - c + 2 * M) % M;
		const s = e.type === T.cellsRange3D ? e.wsFrom : e.type === T.cell3D ? e.getWS() : one;
		return [s.getId(), ...[row(b.r1, b.refType1), row(b.r2, b.refType2)].sort(), ...[cl(b.c1, b.refType1), cl(b.c2, b.refType2)].sort()].join(' ');
	}).join(' | ');
}
const first = ranges => [Math.min(...ranges.map(x => x.r1)), Math.min(...ranges.map(x => x.c1))];
const cells = ranges => { const s = new Set(); ranges.forEach(x => { for (let r = x.r1; r <= x.r2; r++) for (let c = x.c1; c <= x.c2; c++) s.add(r * M + c); }); return [...s].map(n => [Math.floor(n / M), n % M]); };
const count = {}, wrong = {}, sum = {}, worse = {};
for (let round = 0; round < rounds; round++) {
	const ranges = [area(10, 3)]; if (rnd(4) === 0) { const more = area(5, 2); if (!ranges[0].isIntersect(more)) ranges.push(more); }
	const [r0, c0] = first(ranges), at = {r1: r0, c1: c0}, text = pick([1, 1, 2]) === 1 ? reference(at) + '>5' : `SUM(${reference(at)},${reference(at)})>5`;
	const kind = pick(['rows in', 'rows out', 'columns in', 'columns out', 'down', 'up', 'right', 'left', 'move', 'move', 'to the other sheet', 'over', 'over']), sheet = pick([one, one, one, two]);
	let bbox = area(4, 3), offset = null, type = K.Shift, to = undefined;
	if (kind.startsWith('rows')) bbox = new A.Range(0, bbox.r1, M - 1, bbox.r2);
	if (kind.startsWith('columns')) bbox = new A.Range(bbox.c1, 0, bbox.c2, N - 1);
	const h = bbox.r2 - bbox.r1 + 1, v = bbox.c2 - bbox.c1 + 1;
	if (['rows in', 'down', 'rows out', 'up'].includes(kind)) offset = new C.CellBase(['rows in', 'down'].includes(kind) ? h : -h, 0);
	else if (['columns in', 'right', 'columns out', 'left'].includes(kind)) offset = new C.CellBase(0, ['columns in', 'right'].includes(kind) ? v : -v);
	else if (kind === 'over') type = K.Delete;
	else {
		type = K.Move;
		const same = kind !== 'move' && rnd(3) === 0;
		offset = same ? new C.CellBase(0, 0) : new C.CellBase(rnd(N - h + 1) - bbox.r1, rnd(M - v + 1) - bbox.c1);
		to = kind === 'move' ? sheet.getId() : (sheet === one ? two : one).getId();
		if (kind === 'move' && !offset.row && !offset.col) continue;
	}
	const data = {type, sheetId: sheet.getId(), sheetIdTo: to, bbox, offset}, left = kind === 'to the other sheet' && sheet === one;
	const tell = f => f.shiftCells(type, data.sheetId, bbox, offset, to);
	const votes = new Map(); let total = 0, isOver = false;
	const whole = f => f.outStack.map(e => { const b = isRef(e) && e.getBBox0(); return b ? [b.r1 === 0 && b.r2 === N - 1, b.c1 === 0 && b.c2 === M - 1].join() : ''; }).join('|');
	for (const [r, c] of cells(ranges)) {
		const own = parse(`$${col(c)}$${r + 1}`);                  // where the cell goes: a formula that looks at it knows
		if ((left || type === K.Delete && sheet === one) && bbox.contains(c, r)) continue;  // it leaves the rule
		if (sheet === one && !left && type !== K.Delete) tell(own);
		if (own.outStack[0].type === T.error) continue;
		const b = own.outStack[0].getBBox0(), f = moveTo(parse(text), r - r0, c - c0);
		isOver = isOver || whole(f) !== whole(parse(text));  // an area round the edge of the sheet reads as whole rows or columns
		tell(f);
		const k = way(f, b.r1, b.c1);
		votes.set(k, (votes.get(k) || []).concat([[b.r1, b.c1, f.assemble(true)]])); total++;
	}
	const rule = new X.CConditionalFormattingRule(); rule.ranges = ranges.map(x => x.clone());
	const f = parse(text), was = f.assemble(true);
	if (!(rule.shiftRelativeFormula && rule.shiftRelativeFormula(f, data, one))) tell(f);
	const says = f.assemble(true), alone = parse(text); tell(alone);
	const theirs = alone.assemble(true);                    // what the untouched editor makes of it: it follows for the first cell
	let after = ranges;
	if (sheet === one && type === K.Shift) after = rule.getShiftedRanges(offset, bbox, one) || ranges;
	if (sheet === one && type === K.Move) after = ranges.flatMap(x => { const p = x.intersection(bbox); if (!p) return [x]; p.setOffset(offset); return [...bbox.difference(x), ...(left ? [] : [p])]; });
	const top = [...votes].sort((a, b) => b[1].length - a[1].length)[0];
	let result;
	if (!total) result = 'no cell left';
	else if (top[1].length * 2 <= total) result = says === theirs ? 'no majority, as the untouched editor' : 'WRONG: something of its own without a majority';
	else {
		const [r1, c1] = first(after), got = new Set(top[1].map(([r, c]) => way(moveTo(parse(says), r - r1, c - c1), r, c)));
		if (got.size === 1 && got.has(top[0])) result = 'as most cells say';
		else if (says === theirs && !top[1].some(([r, c, t]) => { const s = moveTo(parse(t), r1 - r, c1 - c).assemble(true); return top[1].every(([r, c]) => way(moveTo(parse(s), r - r1, c - c1), r, c) === top[0]); })) result = 'no text can say it, as the untouched editor';
		else if (says === theirs && isOver) result = 'over the edge of the sheet, as the untouched editor';
		else if (says === theirs) result = 'WRONG: as the untouched editor, though most cells agree';
		else result = 'WRONG: not what most cells say';
		if (result.startsWith('WRONG')) data.got = [...got].slice(0, 3);
	}
	count[result] = (count[result] || 0) + 1;
	if (total) {
		// for how many cells of the rule a text is right, read from the first cell the rule has now
		const [r1, c1] = first(after), right = t => { let n = 0; votes.forEach((list, k) => list.forEach(([r, c]) => { n += way(moveTo(parse(t), r - r1, c - c1), r, c) === k; })); return n; };
		const n = {cells: total, ours: right(says), unchanged: right(was), 'untouched editor': right(theirs)}, group = result === 'as most cells say' ? 'majority' : 'no majority or no text';
		sum[group] ??= {}; for (const k in n) sum[group][k] = (sum[group][k] || 0) + n[k];
		for (const k of ['unchanged', 'untouched editor']) if (n.ours < n[k]) { const w = (worse[`${group}, fewer right than ${k}`] ??= {}); w[kind] = (w[kind] || 0) + 1; }
	}
	if (result.startsWith('WRONG')) (wrong[result + ', ' + kind] ??= []).push({round, ranges: ranges.map(x => x.getName()).join(), text, sheet: sheet.sName, bbox: bbox.getName(), offset: offset && [offset.row, offset.col], says, after: after.map(x => x.getName()).join(), most: [top[0], top[1].length], total, got: data.got});
}
console.log(JSON.stringify(count));
console.log('cells that are right', JSON.stringify(sum));
console.log('rounds with fewer right cells', JSON.stringify(worse));
for (const k in wrong) { console.log(k, wrong[k].length); wrong[k].slice(0, +verbose || 1).forEach(x => console.log('   ', JSON.stringify(x))); }
process.exitCode = Object.keys(wrong).length || Object.keys(worse).some(k => k.includes('untouched')) ? 1 : 0;
