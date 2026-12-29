// The key of an outside reader's one browser (P415). It is made here, stays here and cannot be read out, not by this page either: WebCrypto,
// not extractable, kept in IndexedDB. The server's side: outside_access/browser_key.py. Written with AI assistance (Claude).
(() => {
	'use strict';
	const PREFIX = 'unformat-outside-browser-1', NAME = 'unformat-outside-reader', KIND = { name: 'ECDSA', namedCurve: 'P-256' };
	const API = '/api/method/erpnext_drive_integrations.outside_access.';
	const text = (value) => new TextEncoder().encode(value);
	const base64 = (bytes) => btoa(String.fromCharCode(...new Uint8Array(bytes)));
	const hex = (bytes) => Array.from(new Uint8Array(bytes), (b) => b.toString(16).padStart(2, '0')).join('');
	const hash = async (value) => hex(await crypto.subtle.digest('SHA-256', text(value)));

	const open = () => new Promise((done, failed) => {
		const asked = indexedDB.open(NAME, 1);
		asked.onupgradeneeded = () => asked.result.createObjectStore('key');
		asked.onsuccess = () => done(asked.result);
		asked.onerror = () => failed(asked.error);
	});
	async function store(mode, work) {
		const db = await open();
		try {
			return await new Promise((done, failed) => {
				const all = db.transaction('key', mode), asked = work(all.objectStore('key'));
				all.oncomplete = () => done(asked.result);
				all.onerror = all.onabort = () => failed(all.error);
			});
		} finally { db.close(); }
	}
	const pair = () => store('readonly', (kept) => kept.get('pair'));

	// Two tabs of one browser get the same key: one at a time, and what is kept is what counts.
	const make = () => navigator.locks.request(NAME, async () => {
		if (!await pair()) {
			const made = await crypto.subtle.generateKey(KIND, false, ['sign', 'verify']);
			await store('readwrite', (kept) => kept.put({ privateKey: made.privateKey, publicKey: made.publicKey }, 'pair'));
		}
		if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {});
		return pair();
	});
	// On a computer of ours: a new key for each sign-in; whatever an earlier person left counts for nothing.
	const fresh = () => navigator.locks.request(NAME, async () => {
		const made = await crypto.subtle.generateKey(KIND, false, ['sign', 'verify']);
		await store('readwrite', (kept) => kept.put({ privateKey: made.privateKey, publicKey: made.publicKey }, 'pair'));
		return pair();
	});
	const publicOf = async (mine) => base64(await crypto.subtle.exportKey('raw', mine.publicKey));

	const wait = (ms) => new Promise((done) => setTimeout(done, ms));
	const inProgram = () => !!window.desktopClient && typeof window.desktopClient.helper === 'function';
	// Whether this is a computer of ours: our Windows program, or a thin client, whose browser gets its word a moment after the page.
	async function ours() {
		for (let i = 0; i < 10 && !inProgram() && !window.thinclientWebToken; i++) await wait(500);
		return inProgram() || !!window.thinclientWebToken;
	}
	// The computer's own helper signs the server's word. null: no computer of ours; without a signature: it could not.
	async function computer(word) {
		if (!await ours()) return null;
		const post = async (address, token, data) => {
			const answer = await fetch(address, { method: 'POST', cache: 'no-store', credentials: 'omit', body: JSON.stringify(data),
				headers: { 'Content-Type': 'application/json', 'X-Thinclient-Web-Token': token } });
			return answer.ok ? answer.json() : {};
		};
		if (inProgram()) {
			for (let i = 0; i < 40; i++) {
				if (i) await wait(500);
				const helper = window.desktopClient.helper();
				const said = helper ? await post(helper.base + '/renewal/proof', helper.token, { challenge: word }).catch(() => ({})) : {};
				if (said.signature) return { machine_key: said.machine_key, name: said.name, signature: said.signature };
			}
			return { machine_key: '' };
		}
		const HELP = 'http://127.0.0.1:8768', token = window.thinclientWebToken;
		try {
			const now = await (await fetch(HELP + '/session/status', { cache: 'no-store', credentials: 'omit', headers: { 'X-Thinclient-Web-Token': token } })).json();
			const said = await post(HELP + '/session/proof', token, { challenge: word, session_id: now.next_id, device: now.device, profile: 'work' });
			return { session_id: now.next_id, device: now.device, was: now.was || '', key: said.key || '', signature: said.signature || '' };
		} catch (_) { return { session_id: '' }; }
	}

	async function sign(kind, ...parts) {
		const mine = await pair();
		if (!mine) return '';
		const said = JSON.stringify([PREFIX, kind, location.origin, ...parts]);
		return base64(await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, mine.privateKey, text(said)));
	}

	// The first time, with the secret of the mail's link. Answers the server's {url} or {code}.
	async function first(secret) {
		const mine = await make();
		const body = { secret, key: await publicOf(mine), signature: await sign('first', await hash(secret)) };
		return ask('browser_key.start', body);
	}
	async function ask(name, body) {
		const answer = await fetch(API + name, { method: 'POST', credentials: 'omit', cache: 'no-store',
			headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify(body) });
		const said = await answer.json().catch(() => ({}));
		return answer.ok && said.message ? said.message : { code: said.code || 'outside_failed' };
	}

	// The first time on a computer of ours, with the code of the mail. Answers {url} or {code}.
	async function enter(code) {
		const given = await ask('our_computers.word', {});
		return given.word ? ask('our_computers.enter', { word: given.word, code, computer: await computer(given.word) }) : given;
	}

	// The page of a sign-in that waits: signs its challenge and sends it. Without a key it sends none, and the server says why.
	// On a computer of ours the key is made now, and the computer signs too.
	async function signIn(data) {
		const form = document.createElement('form');
		form.method = 'post'; form.action = data.action;
		const said = { challenge: data.challenge, csrf_token: data.csrf };
		if (data.place === 'office') {
			said.key = await fresh().then(publicOf).catch(() => '');
			said.computer = JSON.stringify(await computer(data.challenge));
		}
		said.signature = await sign('signin', data.challenge).catch(() => '');
		for (const [name, value] of Object.entries(said)) {
			const field = document.createElement('input');
			field.type = 'hidden'; field.name = name; field.value = value; form.append(field);
		}
		document.body.append(form);
		HTMLFormElement.prototype.submit.call(form);
	}

	// The server's time, carried on by this page's own counter. This computer's clock is never asked.
	let known = null;
	const now = () => known ? Math.floor(known.time + (performance.now() - known.at) / 1000) : 0;
	async function call(name, values, csrf) {
		const path = API + 'api.' + name, body = JSON.stringify(values || {});
		for (let again = false; ; again = true) {
			const at = now(), once = hex(crypto.getRandomValues(new Uint8Array(16)));
			const signature = await sign('call', path, at, once, await hash(body));
			const answer = await fetch(path, { method: 'POST', credentials: 'same-origin', cache: 'no-store', body,
				headers: { 'Content-Type': 'application/json', Accept: 'application/json', 'X-Frappe-CSRF-Token': csrf || '', 'X-Outside-Proof': [at, once, signature].join('.') } });
			const said = await answer.json().catch(() => ({}));
			if (answer.ok) return { message: said.message };
			// After a stop the session is gone, and Frappe refuses the call before anything of ours is asked: no code of ours, only a 401 or 403.
			if (said.code !== 'outside_time' || again) return { code: said.code || ([401, 403].includes(answer.status) ? 'outside_sign_in_again' : 'outside_failed') };
			known = { time: said.outside_time, at: performance.now() };
		}
	}
	window.outsideKey = { first, signIn, call, enter, ours };
})();
