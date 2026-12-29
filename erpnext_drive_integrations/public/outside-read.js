// The page of a reader from outside (P414, www/outside_read.html). What it shows stands in this page's memory only: nothing goes into localStorage, IndexedDB or a cache, and nothing
// leaves it. Everything is written as text, never as HTML. Written with AI assistance (Claude).
(() => {
	'use strict';
	const D = JSON.parse(document.getElementById('data').textContent), T = D.words, $ = (id) => document.getElementById(id);
	const ahead = D.now - performance.now() / 1000, seconds = () => Math.floor(ahead + performance.now() / 1000);
	const LEDGER = 'GL Entry', NOTES = 'notes', NAMES = { [LEDGER]: 'Ledger', [NOTES]: 'My notes' };
	const FIELDS = { name: 'No.', docstatus: 'State', po_no: 'Order no.', posting_date: 'Date', transaction_date: 'Date', idx: '#', qty: 'Quantity', uom: 'Unit', voucher_no: 'Record', voucher_type: 'Kind',
		reference_doctype: 'Kind', reference_name: 'Record', allocated_amount: 'Amount', is_return: 'Return' };
	const ENDS = ['outside_ended', 'outside_sign_in_again', 'outside_other_browser', 'outside_not_known'], SILENT = 180000;
	let me = null, over = false, last = 0, used = 0, looked = 0, turn = 0, silent = 0;

	const label = (field) => FIELDS[field] || (field.charAt(0).toUpperCase() + field.slice(1)).replaceAll('_', ' ');
	const say = (code, more) => { $('say').textContent = code ? (T[code] || T.outside_failed).replace(/\{(\w+)\}/g, (_, key) => ({ ...me, ...more })[key] ?? '') : ''; };
	function el(kind, props, ...kids) {
		const made = Object.assign(document.createElement(kind), props);
		made.append(...kids.filter((kid) => kid !== null && kid !== undefined));
		return made;
	}
	const button = (text, onclick, props) => el('button', { type: 'button', textContent: text, onclick, ...props });
	const number = (value) => Number(value).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
	const shown = (field, value) => value === null || value === undefined || value === '' ? '' : field === 'docstatus' ? ({ 1: '', 2: 'Cancelled' }[value] ?? '')
		: field === 'is_return' ? (value ? 'Yes' : '') : typeof value === 'number' && !['idx', 'count'].includes(field) ? number(value) : String(value);

	// After the end nothing stays on the screen.
	function close(code) {
		over = true; turn++;
		$('page').replaceChildren(button('Sign in', () => location.replace('/login'))); $('tabs').replaceChildren(); say(code);
	}
	// `silent`: since when the server has not said that this may still be shown; 0 when it has.
	async function call(name, values) {
		silent = silent || performance.now();
		const said = await outsideKey.call(name, values, D.csrf).catch(() => ({ code: 'outside_failed' }));
		if (said.code !== 'outside_failed') silent = 0;
		if (!over && ENDS.includes(said.code)) close(said.code);
		return said;
	}
	async function ask(name, values) {
		last = performance.now();
		const said = await call(name, values);
		if (over) return null;
		say(said.code || '', said.code === 'note_too_long' ? { longest: 2000 } : said.code === 'too_many_notes' ? { most: 500 } : {});
		return said.code ? null : said.message;
	}

	// Once a minute, and when the page is looked at again: may it still show this? It does not count as reading, so on a computer of ours it keeps nobody signed in.
	const still = () => call('still', {});

	// ---------- a table ----------
	/* columns: [{field, number, open}]; sort: {field, down}, asked for with onsort(field) */
	function table(columns, rows, { sort, onsort, foot } = {}) {
		if (!rows.length) return el('p', { className: 'soft', textContent: T.read_nothing });
		const head = el('tr', {}, ...columns.map((c) => el('th', { className: c.number ? 'n' : '', scope: 'col', ariaSort: sort && sort.field === c.field ? (sort.down ? 'descending' : 'ascending') : null },
			onsort && c.sort !== false ? button((c.label || label(c.field)) + (sort && sort.field === c.field ? (sort.down ? ' ↓' : ' ↑') : ''), () => onsort(c.field)) : c.label || label(c.field))));
		const line = (row) => el('tr', {}, ...columns.map((c) => {
			const text = shown(c.field, row[c.field]);
			return el('td', { className: c.number ? 'n' : '' }, c.open && c.open(row) && text ? button(text, c.open(row)) : text);
		}));
		const all = el('table', {}, el('thead', {}, head), el('tbody', {}, ...rows.map(line)));
		if (foot) all.append(el('tfoot', {}, el('tr', {}, ...columns.map((c, i) => el('td', { className: c.number ? 'n' : '' }, c.field in foot ? shown(c.field, foot[c.field]) : i ? '' : 'Total')))));
		return el('div', { className: 'wide' }, all);
	}
	const sorted = (rows, { field, down }) => [...rows].sort((a, b) => {
		const [x, y] = [a[field] ?? '', b[field] ?? ''], order = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), 'en', { numeric: true });
		return down ? -order : order;
	});
	const other = (sort, field) => ({ field, down: sort.field === field ? !sort.down : false });
	const field = (text, control) => el('label', {}, text, control);
	const choice = (options, value, onchange) => { const s = el('select', { onchange: () => onchange(s.value) }, ...options.map(([v, t]) => el('option', { value: v, textContent: t }))); s.value = value; return s; };
	const day = (value, onchange) => { const i = el('input', { type: 'date', value: value || '', onchange: () => onchange(i.value) }); return i; };
	const words = (value, onchange) => { const i = el('input', { type: 'search', maxLength: 60, value: value || '', autocomplete: 'off', onchange: () => onchange(i.value) }); return i; };
	// One view at a time: an answer that comes after another tab was opened is dropped.
	const start = () => { const mine = ++turn; return (...kids) => { if (mine === turn && !over) $('page').replaceChildren(...kids.filter(Boolean)); }; };

	// ---------- lists and their totals ----------
	async function list(doctype, want) {
		const at = { first: '', last: '', text: '', start: 0, sort: 'day', down: true, by: '', only: null, ...want }, put = start(), again = (more) => void list(doctype, { ...at, start: 0, ...more });
		const asked = { doctype, first: at.first || null, last: at.last || null, text: at.text };
		const found = at.by && !at.only ? await ask('totals', { ...asked, by: at.by }) : await ask('records', { ...asked, start: at.start, sort: at.sort, down: at.down, only: at.only });
		const pays = doctype === 'Payment Entry', party = pays ? 'party_name' : doctype.startsWith('Purchase') ? 'supplier_name' : 'customer_name', date = doctype.endsWith('Order') ? 'transaction_date' : 'posting_date';
		const bar = el('div', { className: 'row' }, field('From', day(at.first, (first) => again({ first }))), field('To', day(at.last, (last) => again({ last }))), field('Find', words(at.text, (text) => again({ text }))),
			pays ? null : field('Totals by', choice([['', '-'], ['party', label(party)], ['month', 'Month'], ['status', 'Status'], ['project', 'Project']], at.by, (by) => again({ by, only: null }))),
			at.only ? button('Back to totals', () => again({ only: null })) : null);
		if (!found) return put(bar);
		if (at.by && !at.only) {
			const drill = (row) => row.value || at.by !== 'project' ? () => again({ only: { by: at.by, value: row.value || '' }, name: row.title }) : null;
			const rows = found.items.map((row) => ({ ...row, title: row.title || '-' })), one = new Set(rows.map((row) => row.currency)).size === 1;
			return put(bar, table([{ field: 'title', label: at.by === 'party' ? label(party) : label(at.by), open: drill }, { field: 'count', label: 'Records', number: true }, { field: 'currency' }, { field: 'amount', number: true }], rows,
				{ foot: one ? { amount: rows.reduce((sum, row) => sum + (row.amount || 0), 0) } : null }));
		}
		const sorts = { name: 'name', [date]: 'day', [party]: 'party', status: 'status' }, back = Object.fromEntries(Object.entries(sorts).map(([f, s]) => [s, f]));
		const columns = ['name', date, party, 'status', 'docstatus'].map((f) => ({ field: f, sort: f !== 'docstatus', open: f === 'name' ? (row) => () => void record(doctype, row.name, () => again({ start: at.start })) : null }));
		put(bar, at.only && at.name ? el('p', { textContent: at.name }) : null,
			table(columns, found.items, { sort: { field: back[at.sort], down: at.down }, onsort: (f) => again({ sort: sorts[f], down: at.sort === sorts[f] ? !at.down : f === date }) }),
			el('div', { className: 'row' }, button('Previous', () => again({ start: Math.max(0, at.start - 50) }), { disabled: !at.start }),
				button('Next', () => again({ start: at.start + 50 }), { disabled: at.start + found.items.length >= found.total }),
				el('span', { className: 'soft', textContent: found.total ? `${at.start + 1}-${at.start + found.items.length} of ${found.total}` : '' })), write(doctype));
	}

	// ---------- the ledger: filtered, sorted and added up here ----------
	const part = () => el('p', { className: 'soft', textContent: T.read_ledger });
	async function ledger(want) {
		const put = start(), at = { first: '', last: '', text: '', by: '', only: null, sort: { field: 'posting_date', down: false }, rows: null, ...want };
		if (!at.rows) { const found = await ask('ledger', { first: at.first || null, last: at.last || null }); at.rows = found ? found.items : []; }
		const again = (more) => void ledger({ ...at, ...more }), of = (row, by) => by === 'month' ? String(row.posting_date).slice(0, 7) : row[by] || '-';
		const find = at.text.trim().toLowerCase(), rows = at.rows.filter((row) => (!find || Object.values(row).some((v) => String(v ?? '').toLowerCase().includes(find))) && (at.only === null || of(row, at.by) === at.only));
		const add = (some) => some.reduce((sum, row) => ({ debit: sum.debit + (row.debit || 0), credit: sum.credit + (row.credit || 0) }), { debit: 0, credit: 0 });
		const bar = el('div', { className: 'row' }, field('From', day(at.first, (first) => again({ first, rows: null }))), field('To', day(at.last, (last) => again({ last, rows: null }))), field('Find', words(at.text, (text) => again({ text }))),
			field('Totals by', choice([['', '-'], ['account', 'Account'], ['party', 'Party'], ['voucher_type', 'Kind'], ['month', 'Month'], ['project', 'Project']], at.by, (by) => again({ by, only: null }))),
			at.only !== null ? button('Back to totals', () => again({ only: null })) : null);
		if (at.by && at.only === null) {
			const groups = new Map();
			for (const row of rows) groups.set(of(row, at.by), [...groups.get(of(row, at.by)) || [], row]);
			const sums = [...groups].sort(([a], [b]) => a.localeCompare(b)).map(([value, some]) => { const s = add(some); return { value, count: some.length, ...s, balance: s.debit - s.credit }; }), all = add(rows);
			return put(bar, part(), table([{ field: 'value', label: label(at.by), open: (row) => () => again({ only: row.value }) }, { field: 'count', label: 'Lines', number: true }, { field: 'debit', number: true }, { field: 'credit', number: true }, { field: 'balance', number: true }],
				sums, { foot: { ...all, balance: all.debit - all.credit } }), write(LEDGER));
		}
		const opens = (row) => me.lists.includes(row.voucher_type) ? () => void record(row.voucher_type, row.voucher_no, () => again({})) : null;
		put(bar, part(), at.only !== null ? el('p', { textContent: at.only }) : null, table(['posting_date', 'account', 'party', 'debit', 'credit', 'voucher_type', 'voucher_no', 'project'].map((f) => ({ field: f, number: f === 'debit' || f === 'credit', open: f === 'voucher_no' ? opens : null })),
			sorted(rows, at.sort), { sort: at.sort, onsort: (f) => again({ sort: other(at.sort, f) }), foot: add(rows) }), write(LEDGER));
	}

	// ---------- one record and its files ----------
	async function record(doctype, name, back) {
		const put = start(), seen = await ask('record', { doctype, name });
		const bar = el('div', { className: 'row' }, button('Back', back), el('strong', { textContent: `${doctype} ${name}` }));
		if (!seen) return put(bar);
		const facts = el('dl', {}, ...Object.entries(seen.head).filter(([f, v]) => f !== 'name' && shown(f, v)).map(([f, v]) => el('div', {}, el('dt', { textContent: label(f) }), el('dd', { textContent: shown(f, v) }))));
		let sort = { field: 'idx', down: false };
		const box = el('div', {}), draw = () => {
			const fields = seen.lines.length ? Object.keys(seen.lines[0]) : [], numbers = new Set(fields.filter((f) => f !== 'idx' && seen.lines.some((row) => typeof row[f] === 'number')));
			box.replaceChildren(seen.lines.length ? table(fields.map((f) => ({ field: f, number: numbers.has(f), open: f === 'reference_name' ? (row) => () => void record(row.reference_doctype, row.reference_name, () => void record(doctype, name, back)) : null })),
				sorted(seen.lines, sort), { sort, onsort: (f) => { sort = other(sort, f); draw(); }, foot: numbers.has('amount') ? { amount: seen.lines.reduce((sum, row) => sum + (row.amount || 0), 0) } : null }) : '');
		};
		draw();
		const files = el('div', { className: 'row' }, ...seen.attachments.map((file) => button(file.title, () => void paper(doctype, name, file, () => void record(doctype, name, back)))));
		put(bar, seen.whole ? null : el('p', { className: 'soft', textContent: T.read_part }), facts, box, files, write(doctype, name));
	}
	async function paper(doctype, name, file, back, page = 0) {
		const put = start(), found = await ask('attachment', { doctype, name, file: file.file, page });
		const bar = el('div', { className: 'row' }, button('Back', back), el('strong', { textContent: file.title }));
		if (!found) return put(bar);
		if (!/^data:image\/jpeg;base64,/.test(found.picture)) return put(bar);
		const turnTo = (to) => void paper(doctype, name, file, back, to);
		bar.append(button('Previous', () => turnTo(page - 1), { disabled: !page }), button('Next', () => turnTo(page + 1), { disabled: page + 1 >= found.pages }), el('span', { className: 'soft', textContent: `${page + 1} of ${found.pages}` }));
		put(bar, el('img', { src: found.picture, alt: file.title, draggable: false }));
	}

	// ---------- their own notes ----------
	function write(about, name) {
		const text = el('textarea', { maxLength: 2000, ariaLabel: 'Note' }), done = el('span', { className: 'soft', role: 'status' });
		const keep = button('Save note', async () => {
			keep.disabled = true;
			const said = await ask('note_keep', { text: text.value, doctype: about, record: name || null });
			keep.disabled = false; done.textContent = said ? 'Saved' : '';
			if (said) text.value = '';
		});
		return el('section', {}, field('Note', text), el('div', { className: 'row' }, keep, done));
	}
	async function notes() {
		const put = start(), found = await ask('notes');
		const one = (note) => {
			const opens = note.record ? () => void record(note.about, note.record, () => void notes()) : note.about === LEDGER ? () => void ledger() : () => void list(note.about);
			const card = el('div', { className: 'note' }), draw = () => card.replaceChildren(el('p', { textContent: note.text }), el('div', { className: 'row' },
				me.lists.includes(note.about) || note.about === LEDGER && me.kinds.includes('ledger') ? button(note.record || NAMES[note.about] || note.about, opens) : null, el('span', { className: 'soft', textContent: new Date(note.at * 1000).toLocaleString('en-GB') }),
				note.unread ? null : button('Change', () => {
					const text = el('textarea', { maxLength: 2000, value: note.text, ariaLabel: 'Note' });
					card.replaceChildren(text, el('div', { className: 'row' }, button('Save note', async () => { if (await ask('note_keep', { name: note.name, text: text.value })) { note.text = text.value.trim(); draw(); } }), button('Cancel', draw)));
				}), button('Delete', () => card.replaceChildren(el('p', { textContent: note.text }), el('div', { className: 'row' }, T.read_drop, button('Delete', async () => { if (await ask('note_drop', { name: note.name })) card.remove(); }), button('Cancel', draw))))));
			draw();
			return card;
		};
		put(el('p', { className: 'soft', textContent: T.read_notes_stay }), ...(found ? found.items.length ? found.items.map(one) : [el('p', { className: 'soft', textContent: T.read_nothing })] : []));
	}

	// ---------- signing out ----------
	async function leave() {
		over = true; turn++; $('page').replaceChildren(); $('tabs').replaceChildren(); me = null;
		// A thin client ends its Work session, as at the Desk's sign-out.
		if (window.thinclientWebToken) await Promise.race([new Promise((done) => setTimeout(done, 2500)), fetch('http://127.0.0.1:8768/session/end', { method: 'POST', cache: 'no-store', credentials: 'omit', keepalive: true,
			headers: { 'Content-Type': 'application/json', 'X-Thinclient-Web-Token': window.thinclientWebToken }, body: JSON.stringify({ reason: 'sign-out' }) }).catch(() => {})]);
		location.replace('/api/method/erpnext_drive_integrations.portal.sso.finish_logout');
	}

	// ---------- the name and the time over everything, always ----------
	function paint() {
		const text = nameText(D.name, seconds() * 1000), pen = document.createElement('canvas').getContext('2d');
		if (pen) pen.font = '600 16px system-ui,sans-serif';
		const long = (t) => pen ? pen.measureText(t).width : t.length * 9, both = nameHalves(text), fit = nameFit(long(text), Math.max(...both.split('\n').map(long)), innerWidth, innerHeight), mark = $('mark');
		mark.style.backgroundImage = `url("data:image/svg+xml,${encodeURIComponent(nameTile(fit.two ? both : text, D.strength, fit.width, fit.scale))}")`;
		mark.style.backgroundPosition = `${fit.x}px ${fit.y}px`;
	}

	// Nothing is taken along: no copy (but in a field they type in), no menu to save a picture, no dragging, no print. A photo of the screen is not stopped by this; the name is on it.
	const typing = (e) => e.target instanceof Element && e.target.closest('input, textarea');
	for (const kind of ['copy', 'cut', 'contextmenu', 'dragstart']) document.addEventListener(kind, (e) => { if (!typing(e) || kind === 'dragstart') e.preventDefault(); }, true);
	document.addEventListener('keydown', (e) => { if ((e.ctrlKey || e.metaKey) && ['p', 's'].includes(e.key.toLowerCase())) e.preventDefault(); }, true);
	for (const kind of ['pointerdown', 'keydown', 'wheel']) document.addEventListener(kind, () => { used = performance.now(); }, { capture: true, passive: true });
	addEventListener('pageshow', (e) => { if (e.persisted) location.reload(); });
	addEventListener('resize', paint);
	document.addEventListener('visibilitychange', () => { if (!document.hidden && me && !over) { looked = performance.now(); void still(); } });
	setInterval(() => {
		paint();
		if (!me || over) return;
		if (seconds() >= me.ends) return close('outside_ended');
		if (silent && performance.now() - silent >= SILENT) return close('outside_failed');
		if (!document.hidden && performance.now() - looked >= 60000) { looked = performance.now(); void still(); }
		if (!me.idle) return;
		// On a computer of ours: nobody there, so nothing stays on the screen; somebody who only reads and scrolls stays signed in.
		if (performance.now() - used > me.idle * 60000) return void leave();
		if (used > last && performance.now() - last > me.idle * 20000) void ask('mine');
	}, 15000);

	(async () => {
		paint();
		used = performance.now();
		me = await ask('mine');
		if (!me) { if (!over) $('page').replaceChildren(button('Try again', () => location.reload())); return; }
		const views = [...me.lists.map((name) => [name, () => list(name)]), ...(me.kinds.includes('ledger') ? [[LEDGER, () => ledger()]] : []), [NOTES, () => notes()]];
		const go = (name, open) => { for (const tab of $('tabs').querySelectorAll('button')) tab.setAttribute('aria-current', tab.dataset.view === name); say(''); void open(); };
		$('tabs').append(...views.map(([name, open]) => { const tab = button(NAMES[name] || name, () => go(name, open)); tab.dataset.view = name; return tab; }),
			el('span', { textContent: `${T.read_ask.replace('{who}', me.ask)} ${T.read_until.replace('{last}', me.last_day)}` }), button('Sign out', () => void leave()));
		go(...views[0]);
	})();
})();
