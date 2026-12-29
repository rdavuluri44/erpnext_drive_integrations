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
	async function sign(kind, ...parts) {
		const mine = await pair();
		if (!mine) return '';
		const said = JSON.stringify([PREFIX, kind, location.origin, ...parts]);
		return base64(await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, mine.privateKey, text(said)));
	}

	// The first time, with the secret of the mail's link. Answers the server's {url} or {code}.
	async function first(secret) {
		const mine = await make();
		const body = { secret, key: base64(await crypto.subtle.exportKey('raw', mine.publicKey)), signature: await sign('first', await hash(secret)) };
		const answer = await fetch(API + 'browser_key.start', { method: 'POST', credentials: 'omit', cache: 'no-store',
			headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify(body) });
		const said = await answer.json().catch(() => ({}));
		return answer.ok && said.message ? said.message : { code: said.code || 'outside_failed' };
	}

	// The page of a sign-in that waits: signs its challenge and sends it. Without a key it sends none, and the server says why.
	async function signIn(data) {
		const form = document.createElement('form');
		form.method = 'post'; form.action = data.action;
		const said = { challenge: data.challenge, csrf_token: data.csrf, signature: await sign('signin', data.challenge).catch(() => '') };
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
			if (said.code !== 'outside_time' || again) return { code: said.code || 'outside_failed' };
			known = { time: said.outside_time, at: performance.now() };
		}
	}
	window.outsideKey = { first, signIn, call };
})();
