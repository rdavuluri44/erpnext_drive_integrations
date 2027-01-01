// Files sent in the chat screen go to Drive, and the chat keeps a link (P181, P73; owner, 4 December 2026; guide
// docs/guides/files-and-links.md, register CHAT-18). Used by index.js; it changes no file of Element's.
//
// Element sends files in two ways, both through its own client object:
//   * every attachment (paperclip, drag and drop, paste, Ctrl+Shift+U): `mxContentMessages.sendContentToRoom`. It gets a client whose
//     `uploadContent` hands the file to the Desk, and whose `sendMessage` posts the business system's message. So Element's
//     own question, progress bar, Cancel, order, replies and threads stay as they are;
//   * a voice message: `uploadContent` of a nameless sound, then `sendMessage`.
// The Desk's page makes the calls to the business system (`chat_upload`, `chat_file`, and `cards` and `picture` for how a file
// looks): this page has neither its address nor its sign-in. Until the Desk says that it can (`files`, on), everything goes as before.
const KEY = 'com.unformat.file_link', VOICE = 'com.unformat.voice';
const BOT = 'erp';                      // the business system's name on the chat server (integrations/chat/configure.py, BRIDGE_USER)
const HELD = 'mxc://in-drive/';         // stands for "the file is in Drive" between Element's two steps; never sent
const PICTURES = ['image/png', 'image/jpeg', 'image/gif', 'image/webp'];
const LINK = /^[A-Za-z0-9-]{6,60}$/;
const KEPT = 200;                       // small pictures kept, in this page's memory only
const TOGETHER = 50;                    // the most files `cards` takes
const ASK_AGAIN = [15000, 60000];       // a card that could not be found out
const BUSY_TRIES = 8;                   // the server makes few pictures at once; after these the icon stays
const QUIET = ['no_picture', 'rate_limited'];       // no picture, and nothing about the person's right
const PAGE = 'M6 3h8l4 4v14H6zM14 3v4h4';
const ICONS = {
    other: PAGE, document: PAGE + 'M9 12h6M9 16h6', pdf: PAGE + 'M10 18v-6h2.5a1.7 1.7 0 0 1 0 3.4H10',
    picture: 'M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4', sheet: 'M4 5h16v14H4zM4 10h16M4 14.5h16M10 5v14',
    slides: 'M3 5h18v11H3zM12 16v4M8 20h8', drawing: 'M4 20L20 4v16zM12 16h4v-4z', archive: 'M3 4h18v4H3zM4 8h16v12H4zM10 12h4',
    sound: 'M9 18V6l10-2v12M4 18a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0-5 0M14 16a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0-5 0', video: 'M3 6h12v12H3zM15 10l6-3v10l-6-3z',
};
// Refusals whose sentence the person is shown. Not among them until their words are agreed: infected, not_scanned; Element's own
// "failed to upload" window is shown for those.
const AGREED = ['file_too_large', 'type_refused', 'file_locked', 'file_macros', 'file_empty', 'name_invalid'];
const LATER = 'The file cannot be fetched now. Try again in a few minutes.';
const SILENT = 130000;                  // the Desk gives up after 120 seconds without a word of the business system
const TRIES = [2000, 5000, 15000];      // Drive looks at a new file for a moment before it hands it out
export const FILE_STYLE = `
.uf-file{display:flex;align-items:center;gap:12px;width:min(478px,100%);padding:12px 16px;border:1px solid var(--cpd-color-border-interactive-secondary);border-radius:12px;background:var(--cpd-color-bg-subtle-secondary);color:var(--cpd-color-text-primary);font:var(--cpd-font-body-md-regular);text-align:left;cursor:pointer}
.uf-file:hover{background:var(--cpd-color-bg-subtle-primary)}.uf-file[disabled]{cursor:progress;opacity:.7}
.uf-file svg{flex:none;width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linejoin:round}
.uf-file b{display:block;font-weight:600;overflow-wrap:anywhere}.uf-file small{color:var(--cpd-color-text-secondary)}
.uf-file-picture{flex-direction:column;align-items:flex-start;width:auto;max-width:min(290px,100%)}.uf-file-picture img{display:block;max-width:min(256px,100%);max-height:256px;border-radius:8px}
.uf-file-problem{margin:4px 0 0;color:var(--cpd-color-text-critical-primary);font:var(--cpd-font-body-sm-regular)}
.uf-file-view{max-width:96vw;max-height:96vh;padding:0;border:0;background:none;cursor:zoom-out}.uf-file-view::backdrop{background:rgba(0,0,0,.8)}
.uf-file-view img{display:block;max-width:96vw;max-height:96vh}
.uf-file-say{max-width:420px;padding:20px;border:0;border-radius:12px;background:var(--cpd-color-bg-canvas-default);color:var(--cpd-color-text-primary);font:var(--cpd-font-body-md-regular)}
.uf-file-say button{display:block;margin:16px 0 0 auto;padding:6px 18px;border:0;border-radius:8px;background:var(--cpd-color-bg-action-primary-rest);color:var(--cpd-color-text-on-solid-primary);font:inherit;cursor:pointer}
`;

/** What the message says of its file, or null. It is a sender's word: only a well-formed one counts. */
export function fileOf(content) {
    const file = content && content[KEY];
    if (!file || typeof file !== 'object' || typeof file.link !== 'string' || !LINK.test(file.link) || typeof file.name !== 'string') return null;
    const voice = content[VOICE];
    return { link: file.link, name: file.name.slice(0, 200), size: Number.isFinite(file.size) ? file.size : 0,
        type: typeof file.type === 'string' ? file.type : '', voice: voice && Number.isFinite(voice.duration) ? voice : null };
}
/** One answer of `cards`, or null: anything else than what was agreed counts as no answer. */
export function cardFrom(one) {
    if (!one || typeof one !== 'object') return null;
    if (one.may_open !== true) return { may_open: false, again: one.again === true, message: typeof one.message === 'string' ? one.message.slice(0, 300) : '' };
    if (typeof one.name !== 'string' || typeof one.file !== 'string' || !one.file) return null;
    return { may_open: true, file: 'file:' + one.file, name: one.name.slice(0, 200), size: Number.isFinite(one.size) ? one.size : 0,
        kind: Object.prototype.hasOwnProperty.call(ICONS, one.kind) ? one.kind : 'other', picture: one.picture === true };
}
export function sizeText(size) {
    return size < 1024 ? size + ' B' : size < 1048576 ? Math.round(size / 1024) + ' KB' : (size / 1048576).toFixed(1) + ' MB';
}
/** The business system's message with what Element put on its own: the reply, the thread, whom it mentions. */
export function joined(message, content) {
    const out = { ...message };
    for (const key of ['m.relates_to', 'm.mentions']) if (content[key] !== undefined) out[key] = content[key];
    return out;
}

export function chatFiles({ client, send, say = show }) {
    let on = false, most = 0, number = 0;
    let turn = 0;                   // counts the sign-ins: what was asked for in an earlier one is not kept
    const asked = new Map();        // what the Desk was asked: number -> its waiting answer
    const previews = new Map();     // the file's number (the sender's own: its link) -> the picture's address in this page
    const numbers = new Map();      // link -> the number its file had last
    const held = new Map();         // a voice message in Drive, until Element sends it
    const known = new Map();        // room -> the bot is in it
    const patched = new WeakSet();

    function desk(call, data, { progress, signal } = {}, limit = 0) {
        return new Promise((resolve, reject) => {
            const id = 'f' + (++number);
            let late = 0;
            const heard = () => { clearTimeout(late); if (limit) late = setTimeout(() => { send({ type: 'chat-file-stop', id }); hear({ type: 'chat-file', id, code: '' }); }, limit); };
            const stop = () => { clearTimeout(late); asked.delete(id); send({ type: 'chat-file-stop', id }); reject(new Error('stopped')); };
            if (signal && signal.aborted) { reject(new Error('stopped')); return; }
            if (signal) signal.addEventListener('abort', stop, { once: true });
            asked.set(id, { progress, heard, end: (answer) => { clearTimeout(late); if (signal) signal.removeEventListener('abort', stop); resolve(answer); } });
            heard();
            send({ type: 'chat-file', id, call, ...data });
        });
    }
    /** Heard from the Desk only (index.js checks who speaks). True: it was for this file. */
    function hear(data) {
        if (data.type === 'files') {
            on = data.on === true;
            most = Number.isFinite(data.most_mb) ? data.most_mb : 0;
            return true;
        }
        if (data.type !== 'chat-file') return false;
        const waiting = asked.get(data.id);
        if (!waiting) return true;
        if (Number.isFinite(data.loaded)) { waiting.heard(); if (waiting.progress) waiting.progress({ loaded: data.loaded, total: data.total }); return true; }
        asked.delete(data.id);
        waiting.end(data);
        return true;
    }

    /** null: this chat goes as before (the Desk cannot, or somebody of another server is in it). Else who may open its files:
     *  '' where the business system is in the room and asks the room itself, or the chat names of the people in it. */
    async function people(cli, roomId) {
        const room = cli.getRoom(roomId), domain = cli.getDomain();
        if (!on || !room) return null;
        if (!known.get(roomId)) {
            let state;
            try {
                state = (await cli.getStateEvent(roomId, 'm.room.member', '@' + BOT + ':' + domain)).membership;
            } catch (error) {
                if (!error || (error.errcode !== 'M_NOT_FOUND' && error.httpStatus !== 404)) throw error;    // not known is not "no"
            }
            if (state === 'join') known.set(roomId, true);
        }
        if (known.get(roomId)) return '';
        await room.loadMembersIfNeeded();
        const ids = room.getMembers().filter((one) => ['join', 'invite'].includes(one.membership)).map((one) => one.userId);
        if (ids.some((id) => !id.endsWith(':' + domain))) return null;
        return JSON.stringify(ids.filter((id) => id !== cli.getUserId()).map((id) => id.slice(1).split(':')[0]));
    }
    /** The file to Drive: the message to post, or an error. A refusal with a sentence for the person carries it (`said`). */
    async function keep(cli, roomId, who, file, name, watch, again = true) {
        const tooLarge = () => Object.assign(new Error('refused'), { said: `This file is larger than ${most} MB, the most that is sent in chat.` });
        if (most && file.size > most * 1048576) throw tooLarge();
        const answer = await desk('send', { room: roomId, people: who, name, file, request: 'web-' + crypto.randomUUID() }, watch, SILENT);
        if (answer.message && fileOf(answer.message)) return answer.message;
        if (answer.code === 'room_unknown' && who === '' && again) {       // the business system has left the room
            known.delete(roomId);
            const now = await people(cli, roomId);
            if (now) return keep(cli, roomId, now, file, name, watch, false);
        }
        if (answer.code === 'file_too_large' && most) throw tooLarge();
        throw Object.assign(new Error('refused'), AGREED.includes(answer.code) && answer.said ? { said: answer.said } : {});
    }

    /** Element's client for one attachment: the file goes to Drive, the small picture Element makes goes nowhere. */
    function forOne(cli, roomId, who, file, name, failed) {
        let message = null;
        const mine = turn;
        const own = {
            uploadContent: async (what, options = {}) => {
                if (what !== file) return { content_uri: HELD + 'small' };
                try {
                    message = await keep(cli, roomId, who, file, name, { progress: options.progressHandler, signal: options.abortController && options.abortController.signal });
                } catch (error) {
                    if (error.said) failed(error.said);
                    throw error;
                }
                const type = PICTURES.includes(file.type) && file.size < 8 * 1048576;
                if (type && mine === turn) remember(fileOf(message).link, URL.createObjectURL(file));     // the sender sees it at once
                return { content_uri: HELD + 'file' };
            },
            sendMessage: (room, thread, content) => (room === roomId ? cli.sendMessage(room, thread, joined(message, content)) : Promise.reject(new Error('another chat'))),
        };
        return new Proxy(cli, {
            get(target, key) {
                if (Object.prototype.hasOwnProperty.call(own, key)) return own[key];
                const value = target[key];
                return typeof value === 'function' ? value.bind(target) : value;
            },
        });
    }
    function takeAttachments(messages) {
        if (!messages || patched.has(messages) || typeof messages.sendContentToRoom !== 'function') return;
        patched.add(messages);
        const before = messages.sendContentToRoom;
        messages.sendContentToRoom = async function sendContentToRoom(file, roomId, relation, cli, reply, first) {
            const name = file.name || 'file';
            let who;
            try {
                who = await people(cli, roomId);
            } catch (_) {
                who = '';       // the chat server did not say: the business system asks it, and refuses if it must
            }
            if (who === null) return before.call(this, file, roomId, relation, cli, reply, first);
            const mine = new Set(this.getCurrentUploads(relation));
            const failed = (sentence) => {
                // Element would only say that it failed. Its own upload is ended as by its Cancel, and the reason is shown.
                const upload = this.getCurrentUploads(relation).find((one) => !mine.has(one) && one.roomId === roomId && one.fileName === (file.name || one.fileName));
                if (!upload) return;
                this.cancelUpload(upload);
                say(sentence);
            };
            return before.call(this, file, roomId, relation, forOne(cli, roomId, who, file, name, failed), reply, first);
        };
    }
    /** A voice message is uploaded by the recorder itself, without a name and without saying for which room: it is the open one. */
    function takeVoice(cli, openRoom) {
        if (patched.has(cli)) return;
        patched.add(cli);
        forget();       // another sign-in: nothing of the one before
        if (cli.on) cli.on('Session.logged_out', forget);
        const upload = cli.uploadContent, post = cli.sendMessage;
        cli.uploadContent = async function uploadContent(file, options) {
            const voice = file instanceof Blob && !(file instanceof File) && /^audio\//.test(file.type);
            const roomId = voice && openRoom(cli), who = roomId ? await people(cli, roomId) : null;
            if (who === null) return upload.call(cli, file, options);
            const message = await keep(cli, roomId, who, file, /ogg/.test(file.type) ? 'Voice message.ogg' : 'Voice message', {});
            const place = HELD + fileOf(message).link;
            held.set(place, { message, roomId });
            return { content_uri: place };
        };
        cli.sendMessage = function sendMessage(roomId, thread, content) {
            const at = content === undefined ? thread : content;      // Element also calls it without a thread
            const place = at && at.url, kept = held.get(place);
            if (!kept) return String(place).startsWith(HELD) ? Promise.reject(new Error('already sent')) : post.apply(cli, arguments);     // no chat ever gets our stand-in address
            if (kept.roomId !== roomId) return Promise.reject(new Error('another chat'));     // who may open it was asked for that one
            const { message } = kept;
            const sound = at['org.matrix.msc1767.audio'] || {};
            const next = { ...joined(message, at), [VOICE]: { duration: Number(sound.duration) || 0 } };
            // Kept until it is posted: a second press meanwhile is the same message, one after a refusal posts it again.
            kept.posting = kept.posting || Promise.resolve(content === undefined ? post.call(cli, roomId, next) : post.call(cli, roomId, thread, next))
                .then((done) => { held.delete(place); return done; }, (error) => { kept.posting = null; throw error; });
            return kept.posting;
        };
    }
    /** Wherever Element shows a message as words (its notices, the line of a pinned message or a thread, forwarding), the
     *  file's name and size are the words, without the address the message carries for other apps. */
    function shortWords(event) {
        const kind = event && Object.getPrototypeOf(event);
        if (!kind || patched.has(kind) || typeof kind.getContent !== 'function') return;
        patched.add(kind);
        const before = kind.getContent, short = new WeakMap();
        kind.getContent = function getContent() {
            const content = before.call(this);
            if (!content || !content[KEY] || !fileOf(content)) return content;
            if (!short.has(content)) short.set(content, { ...content, body: `${fileOf(content).name} (${sizeText(fileOf(content).size)})` });
            return short.get(content);
        };
    }

    function forget() {
        turn++;
        numbers.clear();
        for (const address of previews.values()) URL.revokeObjectURL(address);
        previews.clear();
    }
    /** The right to a file has ended, or it has no picture: none of its pictures stays. */
    function drop(link) {
        for (const key of [link, numbers.get(link)]) {
            if (previews.has(key)) URL.revokeObjectURL(previews.get(key));
            previews.delete(key);
        }
        numbers.delete(link);
    }
    function remember(key, address) {
        previews.set(key, address);
        if (previews.size > KEPT) {
            const [oldest] = previews.keys();
            URL.revokeObjectURL(previews.get(oldest));
            previews.delete(oldest);
        }
    }
    async function fetchFile(link) {
        for (let n = 0; ; n++) {
            const answer = await desk('get', { link });
            if (answer.file instanceof Blob) return answer;
            if (answer.code !== 'drive_unavailable' || n >= TRIES.length) throw Object.assign(new Error('refused'), { said: answer.said || LATER });
            await new Promise((resolve) => setTimeout(resolve, TRIES[n]));
        }
    }

    /** What the business system says of this file for this person now: a card, a refusal, or null (no answer). The files of one
     *  moment are asked for together. Nothing is remembered: an answer counts for the drawing that asked. */
    const asking = new Map();
    function cardOf(link) {
        if (!asking.size) setTimeout(() => {
            const all = [...asking];
            asking.clear();
            for (let n = 0; n < all.length; n += TOGETHER) {
                const part = all.slice(n, n + TOGETHER);
                desk('cards', { links: part.map(([one]) => one) }, {}, SILENT).then((answer) => {
                    const cards = Array.isArray(answer.cards) ? answer.cards : [];
                    for (const [one, { done }] of part) done(cardFrom(cards.find((card) => card && card.id === 'chat:' + one)));
                });
            }
        }, 50);
        if (!asking.has(link)) {
            let done;
            const answer = new Promise((resolve) => { done = resolve; });
            asking.set(link, { answer, done });
        }
        return asking.get(link).answer;
    }
    /** One small picture after the other, only while its card is on the screen. {src}, {said} (the right has ended), {} (none: the
     *  icon stays), or null: the card had left the screen. */
    let line = Promise.resolve();
    async function pictureOf(link, number, wanted) {
        const mine = turn;
        const once = async () => {
            if (!wanted() || mine !== turn) return null;
            if (previews.has(number)) return { src: previews.get(number) };
            const answer = await desk('picture', { link }, {}, SILENT);
            if (mine !== turn) return {};           // signed out meanwhile: nothing of it is kept
            if (answer.file instanceof Blob) {
                remember(number, URL.createObjectURL(answer.file));
                return { src: previews.get(number) };
            }
            if (answer.code === 'busy') {
                await new Promise((resolve) => setTimeout(resolve, 1000 * Math.min(30, Math.max(1, Number(answer.wait) || 2))));
                return 'busy';
            }
            return answer.again === false && !QUIET.includes(answer.code) ? { said: answer.said || LATER } : {};
        };
        for (let n = 0; n < BUSY_TRIES; n++) {      // a busy one goes to the end of the line
            const step = line.then(once);
            line = step.catch(() => {});
            const got = await step;
            if (got !== 'busy') return got;
        }
        return {};
    }

    /** The card in the conversation, in Element's own React (`window.React`, part of its interface for modules). Until the business
     *  system has answered, and when it does not, it shows the message's own words and the plain icon. */
    function Card({ file }) {
        const R = window.React, el = R.createElement, image = PICTURES.includes(file.type) && !file.voice;
        const [src, setSrc] = R.useState(previews.get(file.link) || '');
        const [card, setCard] = R.useState(null);
        const [busy, setBusy] = R.useState(false);
        const [problem, setProblem] = R.useState('');
        const [sound, setSound] = R.useState('');
        const place = R.useRef(null);
        R.useEffect(() => {
            if (file.voice) return undefined;
            let here = true, later = 0;
            const ask = async (n) => {
                const answer = await cardOf(file.link);
                if (!here) return;
                if (answer && answer.may_open) { numbers.set(file.link, answer.file); setCard(answer); }
                else if (answer && !answer.again) { drop(file.link); setSrc(''); setProblem(answer.message || LATER); }
                else if (n < ASK_AGAIN.length) later = setTimeout(() => ask(n + 1), ASK_AGAIN[n]);
            };
            ask(0);
            return () => { here = false; clearTimeout(later); };
        }, [file.link]);
        R.useEffect(() => {
            if (!card) return undefined;
            if (!card.picture) { drop(file.link); setSrc(''); return undefined; }       // also over the sender's own: a sensitive file has the icon
            const known = previews.get(card.file) || previews.get(file.link);
            if (known) { setSrc(known); return undefined; }
            let here = true, seen = false, working = false, done = false;
            const look = async () => {
                if (!here || !seen || working || done) return;
                working = true;
                const got = await pictureOf(file.link, card.file, () => here && seen).catch(() => ({}));
                working = false;
                if (!got) { look(); return; }
                done = true;
                if (!here) return;
                if (got.src) setSrc(got.src);
                if (got.said) { drop(file.link); setSrc(''); setProblem(got.said); }
            };
            const watch = new IntersectionObserver((entries) => { seen = entries[entries.length - 1].isIntersecting; look(); });
            watch.observe(place.current);
            return () => { here = false; watch.disconnect(); };
        }, [card]);
        R.useEffect(() => () => { if (sound) URL.revokeObjectURL(sound); }, [sound]);
        const open = async (event) => {
            event.preventDefault();
            if (busy) return;
            setBusy(true);
            setProblem('');
            try {
                const { file: blob, name } = await fetchFile(file.link);
                if (file.voice) setSound(URL.createObjectURL(new Blob([blob], { type: /^audio\//.test(file.type) ? file.type : 'audio/ogg' })));
                else if (image) view(new Blob([blob], { type: file.type }), file.name);
                else save(blob, name || 'file');       // the business system's name for it: the message's is its sender's word
            } catch (error) {
                setProblem(error.said || LATER);
            }
            setBusy(false);
        };
        const { name, size } = card || file;
        const words = el('span', null, el('b', null, name), el('small', null, sizeText(size)));
        const icon = el('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' }, el('path', { d: ICONS[card ? card.kind : 'other'] }));
        return el('div', { className: 'uf-file-message', 'data-file': file.link, 'data-kind': card ? card.kind : '', ref: place },
            sound ? el('audio', { controls: true, autoPlay: true, src: sound })
                : el('button', { type: 'button', className: src ? 'uf-file uf-file-picture' : 'uf-file', disabled: busy, onClick: open },
                    src ? el('img', { src, alt: '' }) : icon, words),
            problem ? el('p', { className: 'uf-file-problem', role: 'status' }, problem) : null);
    }

    return {
        hear, takeAttachments, takeVoice, shortWords,
        /** Element's own place for messages drawn by a module. */
        draw(api) {
            api.customComponents.registerMessageRenderer(
                (event) => event.type === 'm.room.message' && !!fileOf(event.content),
                (props) => window.React.createElement(Card, { file: fileOf(props.mxEvent.content), key: props.mxEvent.eventId }),
                { allowEditingEvent: false });
        },
    };
}

function box(className, ...inside) {
    const dialog = document.createElement('dialog');
    dialog.className = className;
    dialog.append(...inside);
    dialog.addEventListener('close', () => dialog.remove());
    document.body.append(dialog);
    dialog.showModal();
    return dialog;
}
function show(sentence) {
    const text = document.createElement('p'), ok = document.createElement('button');
    text.style.margin = '0';
    text.textContent = sentence;
    ok.type = 'button';
    ok.textContent = 'OK';
    const dialog = box('uf-file-say', text, ok);
    ok.addEventListener('click', () => dialog.close());
}
function view(blob, name) {
    const picture = document.createElement('img'), address = URL.createObjectURL(blob);
    picture.src = address;
    picture.alt = name;
    const dialog = box('uf-file-view', picture);
    dialog.addEventListener('click', () => dialog.close());
    dialog.addEventListener('close', () => URL.revokeObjectURL(address));
}
/** As Element saves a file: a click on a link of this page; the thin client and the Windows client take it from there. */
function save(blob, name) {
    const link = document.createElement('a'), address = URL.createObjectURL(new Blob([blob], { type: 'application/octet-stream' }));
    link.href = address;
    link.download = name;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(address), 60000);
}

/** "View source" would show the address the message carries for other apps: it is not offered on a file. */
export function hideSource() {
    let onFile = false;
    const note = (event) => { onFile = !!event.target.closest?.('.mx_EventTile')?.querySelector('.uf-file-message'); };
    document.addEventListener('contextmenu', note, true);
    document.addEventListener('pointerdown', (event) => { if (event.target.closest?.('.mx_EventTile')) note(event); }, true);
    return () => {
        if (onFile) for (const item of document.querySelectorAll('.mx_MessageContextMenu [aria-label="View source"]')) item.style.display = 'none';
    };
}
