/* Files in a mail (P182; docs/guides/files-and-links.md, section 7): the webmail cannot reach the business system itself, so it asks this
   page. Only the calls below, only their own fields, only from Mail's own frame at Mail's address, and the answer goes there only. The
   business system decides everything: this page carries the question with the person's own sign-in. It never sees a link's address.
   The page calls `deskMailFiles.attach({mail, frame, origin, csrf, chat})` once; `chat` takes a letter that goes to Chat instead. */
(() => {
  'use strict';
  const PLACE = '/api/method/erpnext_drive_integrations.file_links.', BASE = PLACE + 'mail_files.';
  const NO_ANSWER = 'no_answer', AT_ONCE = 3;
  const text = most => v => typeof v === 'string' && v.length <= most ? v : undefined;
  const texts = (count, most) => v => Array.isArray(v) && v.length <= count && v.every(one => typeof one === 'string' && one.length <= most) ? v : undefined;
  const people = texts(500, 320), word = text(300);
  const CALLS = {
    limits: {get: true, take: {}},
    from_drive: {take: {space_id: word, path: text(4000), request_id: word}},
    prepare: {take: {files: texts(500, 300), from: text(320), to: people, cc: people, bcc: people, message_id: text(1000), inside_links: texts(500, 300), hold_for: word, request_id: word}},
    check_inside: {take: {from: text(320), to: people, cc: people, bcc: people}},
    sending: {take: {reference: word}},
    cards: {at: 'cards.', take: {files: texts(50, 160)}},
    outcome: {take: {reference: word, result: word, missing: people}},
  };

  class Refused extends Error {
    constructor(code, message, more) { super(message || code); this.code = code; this.more = more || {}; }
  }

  /* SHA-256 piece by piece: the browser's own needs the whole file in memory. */
  const K = [], START = [];
  for (let n = 2; K.length < 64; n++) {
    let prime = true;
    for (let d = 2; d * d <= n; d++) if (n % d === 0) { prime = false; break; }
    if (!prime) continue;
    const part = x => (x - Math.floor(x)) * 4294967296 | 0;
    if (START.length < 8) START.push(part(Math.sqrt(n)));
    K.push(part(Math.cbrt(n)));
  }
  function sha256() {
    const h = Int32Array.from(START), w = new Int32Array(64), rest = new Uint8Array(64);
    let held = 0, total = 0;
    const block = (b, at) => {
      for (let i = 0; i < 16; i++) w[i] = b[at + 4 * i] << 24 | b[at + 4 * i + 1] << 16 | b[at + 4 * i + 2] << 8 | b[at + 4 * i + 3];
      for (let i = 16; i < 64; i++) {
        const x = w[i - 15], y = w[i - 2];
        w[i] = w[i - 16] + ((x >>> 7 | x << 25) ^ (x >>> 18 | x << 14) ^ x >>> 3) + w[i - 7] + ((y >>> 17 | y << 15) ^ (y >>> 19 | y << 13) ^ y >>> 10) | 0;
      }
      let [a, b1, c, d, e, f, g, k] = h;
      for (let i = 0; i < 64; i++) {
        const one = k + ((e >>> 6 | e << 26) ^ (e >>> 11 | e << 21) ^ (e >>> 25 | e << 7)) + (e & f ^ ~e & g) + K[i] + w[i] | 0;
        const two = ((a >>> 2 | a << 30) ^ (a >>> 13 | a << 19) ^ (a >>> 22 | a << 10)) + (a & b1 ^ a & c ^ b1 & c) | 0;
        k = g; g = f; f = e; e = d + one | 0; d = c; c = b1; b1 = a; a = one + two | 0;
      }
      [a, b1, c, d, e, f, g, k].forEach((v, i) => { h[i] = h[i] + v | 0; });
    };
    const add = bytes => {
      let at = 0;
      total += bytes.length;
      if (held) {
        const more = Math.min(64 - held, bytes.length);
        rest.set(bytes.subarray(0, more), held); held += more; at = more;
        if (held < 64) return;
        block(rest, 0); held = 0;
      }
      for (; at + 64 <= bytes.length; at += 64) block(bytes, at);
      rest.set(bytes.subarray(at)); held = bytes.length - at;
    };
    return {
      add,
      hex() {
        const bits = total * 8, end = new Uint8Array((held < 56 ? 56 : 120) - held + 8);
        end[0] = 0x80;
        new DataView(end.buffer).setUint32(end.length - 8, Math.floor(bits / 4294967296));
        new DataView(end.buffer).setUint32(end.length - 4, bits >>> 0);
        add(end);
        return [...h].map(v => (v >>> 0).toString(16).padStart(8, '0')).join('');
      },
    };
  }

  const sleep = ms => new Promise(done => setTimeout(done, ms));

  /** One call; a refusal has the business system's own code and words. No answer, or a fault of the server's: `no_answer`. */
  async function erp(csrf, name, data, {get, form, signal, at} = {}) {
    let answer, body;
    try {
      const query = get ? '?' + new URLSearchParams(Object.entries(data || {}).filter(([, v]) => v !== undefined)) : '';
      answer = await fetch((at ? PLACE + at : BASE) + name + query, {
        method: get ? 'GET' : 'POST', cache: 'no-store', credentials: 'same-origin', signal,
        headers: Object.assign({Accept: 'application/json'}, get ? {} : {'X-Frappe-CSRF-Token': csrf()}, get || form ? {} : {'Content-Type': 'application/json'}),
        ...(get ? {} : {body: form || JSON.stringify(data || {})}),
      });
      body = await answer.json();
    } catch (_) {
      if (signal && signal.aborted) throw new Refused('stopped');
      throw new Refused(NO_ANSWER);
    }
    const said = body && body.message && typeof body.message === 'object' ? body.message : body || {};
    if (answer.ok && said.ok !== false) return said;
    if (typeof said.code !== 'string' || !said.code) throw new Refused(NO_ANSWER);
    throw new Refused(said.code, typeof said.message === 'string' ? said.message : typeof said.error === 'string' ? said.error : '', said);
  }

  /** A call that changes nothing when it is repeated, over a line that breaks. */
  async function sure(call, signal) {
    for (const pause of [1000, 3000, 8000, 0]) {
      try { return await call(); } catch (error) {
        if (!pause || ![NO_ANSWER, 'in_progress'].includes(error.code) || signal && signal.aborted) throw error;
        await sleep(pause);
      }
    }
  }

  async function upload(csrf, file, signal, progress) {
    const ask = crypto.randomUUID();
    const begun = await sure(() => erp(csrf, 'start', {name: file.name, size: file.size, request_id: ask}, {signal}), signal);
    const digest = sha256();
    let digested = 0, sent = Number(begun.received) || 0;
    while (sent < file.size) {
      const piece = file.slice(sent, sent + begun.part_bytes);
      if (digested === sent) { digest.add(new Uint8Array(await piece.arrayBuffer())); digested += piece.size; }
      const at = sent;
      sent = await sure(async () => {
        const form = new FormData();
        form.append('file', begun.file); form.append('start', String(at)); form.append('part', piece, 'part');
        try { return Number((await erp(csrf, 'part', null, {form, signal})).received); } catch (error) {
          /* It had arrived, only the answer was lost. */
          if (error.code === 'part_invalid' && Number(error.more.received) > at) return Number(error.more.received);
          throw error;
        }
      }, signal);
      if (!(sent > at) || sent > digested) throw new Refused('file_changed');
      progress(sent, file.size);
    }
    return sure(() => erp(csrf, 'finish', {file: begun.file, sha256: digest.hex()}, {signal}), signal);
  }

  async function opened(csrf, args) {
    const given = text(100)(args.inside), id = given && /^[A-Za-z0-9_-]{43}$/.test(given) ? given : '';
    if (!id && !word(args.file)) throw new Refused('file_not_found');
    let answer;
    try {
      /* The id opens the file, so it stands in no address. */
      answer = await fetch(BASE + (id ? 'received' : 'open?file=' + encodeURIComponent(args.file)), Object.assign({cache: 'no-store', credentials: 'same-origin'},
        id ? {method: 'POST', body: JSON.stringify({id}), headers: {'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': csrf()}} : {}));
    } catch (_) { throw new Refused(NO_ANSWER); }
    /* Anything but a download is a page or a refusal. */
    if (!answer.ok || !/^attachment/i.test(answer.headers.get('Content-Disposition') || '')) throw new Refused('file_not_found');
    return answer.blob();
  }

  /** The small picture of a file, or the refusal with the seconds to wait. Never kept by the browser. */
  async function picture(csrf, args) {
    let answer, body = {};
    try {
      answer = await fetch(PLACE + 'cards.picture', {method: 'POST', cache: 'no-store', credentials: 'same-origin', body: JSON.stringify({id: text(160)(args.id)}),
        headers: {'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': csrf()}});
      if (answer.ok && answer.headers.get('Content-Type') === 'image/jpeg') return await answer.blob();
      body = (await answer.json()).message || {};
    } catch (_) { throw new Refused(NO_ANSWER); }
    throw new Refused(typeof body.code === 'string' && body.code ? body.code : NO_ANSWER, '', body);
  }

  function attach({mail, frame, origin, csrf, chat}) {
    const running = new Map(), waiting = [];
    let busy = 0;
    const turn = () => new Promise(done => { if (busy < AT_ONCE) { busy++; done(); } else waiting.push(done); });
    const next = () => { const one = waiting.shift(); if (one) one(); else busy--; };
    addEventListener('message', async event => {
      const f = frame(), d = event.data;
      if (!f || event.source !== f.contentWindow || event.origin !== mail || !d || d.source !== 'cloud-session' || d.type !== 'mail-files'
          || typeof d.id !== 'string' || !d.id || d.id.length > 100) return;
      if (d.call === 'stop') { running.get(d.id)?.abort(); return; }
      if (running.has(d.id) || running.size >= 200) return;
      const answer = more => {
        if (origin(f) === mail && f.contentWindow === event.source) event.source.postMessage(Object.assign({source: 'cloud-desk', type: 'mail-files', id: d.id}, more), mail);
      };
      const stop = new AbortController(), args = d.args && typeof d.args === 'object' ? d.args : {};
      running.set(d.id, stop);
      try {
        let found;
        if (d.call === 'upload') {
          if (!(d.file instanceof File)) throw new Refused('file_not_found');
          const beat = setInterval(() => answer({sent: 0, total: 0}), 20000);      /* it waits for its turn, or is being scanned */
          try {
            await turn();
            try { if (stop.signal.aborted) throw new Refused('stopped'); found = await upload(csrf, d.file, stop.signal, (sent, total) => answer({sent, total})); } finally { next(); }
          } finally { clearInterval(beat); }
        } else if (d.call === 'open') found = await opened(csrf, args);
        else if (d.call === 'to_chat') {
          /* P17: a mail to a colleague goes to Chat instead, with what was written. */
          if (!chat || !chat({name: /^[a-z0-9._-]{1,64}$/.test(args.name) ? args.name : '', text: String(args.text || '').slice(0, 60000), files: args.files === true})) throw new Refused('not_available');
          found = {};
        }
        else if (d.call === 'picture') found = await picture(csrf, args);
        else {
          const call = Object.hasOwn(CALLS, d.call) ? CALLS[d.call] : null;
          if (!call) throw new Refused('not_available');
          const data = Object.fromEntries(Object.entries(call.take).map(([key, check]) => [key, check(args[key])]).filter(([, v]) => v !== undefined));
          const ask = () => erp(csrf, d.call, data, call);
          found = ['sending', 'limits', 'cards', 'check_inside'].includes(d.call) ? await ask() : await sure(ask);
        }
        answer({ok: true, answer: found});
      } catch (error) {
        const refused = error instanceof Refused ? error : new Refused(NO_ANSWER);
        answer({ok: false, code: refused.code, message: refused.message === refused.code ? '' : refused.message, files: Array.isArray(refused.more.files) ? refused.more.files : [], ...(Number(refused.more.wait) ? {wait: Number(refused.more.wait)} : {})});
      } finally { running.delete(d.id); }
    });
  }

  window.deskMailFiles = {attach, sha256};
})();
