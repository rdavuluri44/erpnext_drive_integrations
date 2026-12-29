// Files sent in the chat screen go to Drive, and the chat keeps a link (P181, P73; owner, 4 December 2026; guide
// docs/guides/files-and-links.md, register CHAT-18). Used by index.js; it changes no file of Element's.
//
// Element sends files in two ways, both through its own client object:
//   * every attachment (paperclip, drag and drop, paste, Ctrl+Shift+U): `mxContentMessages.sendContentToRoom`. It gets a client whose
//     `uploadContent` hands the file to the Desk, and whose `sendMessage` posts the business system's message. So Element's
//     own question, progress bar, Cancel, order, replies and threads stay as they are;
//   * a voice message: `uploadContent` of a nameless sound, then `sendMessage`.
// The Desk's page makes the calls to the business system (`chat_upload`, `chat_file`): this page has neither its address
// nor its sign-in. Until the Desk says that it can (`files`, on), everything goes as before.
const KEY = 'com.unformat.file_link', VOICE = 'com.unformat.voice';
const BOT = 'erp';                      // the business system's name on the chat server (integrations/chat/configure.py, BRIDGE_USER)
const HELD = 'mxc://in-drive/';         // stands for "the file is in Drive" between Element's two steps; never sent
const PICTURES = ['image/png', 'image/jpeg', 'image/gif', 'image/webp'];
const LINK = /^[A-Za-z0-9-]{6,60}$/;
const KEPT = 200;                       // previews kept while this page runs
// Refusals whose sentence the person is shown. Not among them until their words are agreed: infected, not_scanned; Element's own
// "failed to upload" window is shown for those.
const AGREED = ['file_too_large', 'type_refused', 'file_empty', 'name_invalid'];
const LATER = 'The file cannot be fetched now. Try again in a few minutes.';
const SILENT = 130000;                  // the Desk gives up after 120 seconds without a word of the business system
const TRIES = [2000, 5000, 15000];      // Drive looks at a new file for a moment before it hands it out
export const FILE_STYLE = `
.uf-file{display:flex;align-items:center;gap:12px;width:min(478px,100%);padding:12px 16px;border:1px solid var(--cpd-color-border-interactive-secondary);border-radius:12px;background:var(--cpd-color-bg-subtle-secondary);color:var(--cpd-color-text-primary);font:var(--cpd-font-body-md-regular);text-align:left;cursor:pointer}
.uf-file:hover{background:var(--cpd-color-bg-subtle-primary)}.uf-file[disabled]{cursor:progress;opacity:.7}
.uf-file svg{flex:none;width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linejoin:round}
.uf-file b{display:block;font-weight:600;overflow-wrap:anywhere}.uf-file small{color:var(--cpd-color-text-secondary)}
.uf-file-picture{display:block;padding:0;border:0;background:none;cursor:zoom-in}.uf-file-picture img{display:block;max-width:min(256px,100%);max-height:256px;border-radius:8px}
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
    const asked = new Map();        // what the Desk was asked: number -> its waiting answer
    const previews = new Map();     // link -> the picture's address in this page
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
                if (type) remember(fileOf(message).link, URL.createObjectURL(file));     // the sender sees it at once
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

    function remember(link, address) {
        previews.set(link, address);
        if (previews.size > KEPT) {
            const [oldest] = previews.keys();
            URL.revokeObjectURL(previews.get(oldest));
            previews.delete(oldest);
        }
    }
    async function fetchFile(link, small) {
        for (let n = 0; ; n++) {
            const answer = await desk('get', { link, small });
            if (answer.file instanceof Blob) return answer;
            if (answer.code !== 'drive_unavailable' || n >= TRIES.length) throw Object.assign(new Error('refused'), { said: answer.said || LATER });
            await new Promise((resolve) => setTimeout(resolve, TRIES[n]));
        }
    }

    /** The card in the conversation, in Element's own React (`window.React`, part of its interface for modules). */
    function Card({ file }) {
        const R = window.React, el = R.createElement, picture = PICTURES.includes(file.type) && !file.voice;
        const [src, setSrc] = R.useState(previews.get(file.link) || '');
        const [busy, setBusy] = R.useState(false);
        const [problem, setProblem] = R.useState('');
        const [sound, setSound] = R.useState('');
        R.useEffect(() => {
            if (!picture || src) return undefined;
            let here = true;
            fetchFile(file.link, true).then(({ file: blob }) => {
                const address = previews.get(file.link) || URL.createObjectURL(blob);
                if (!previews.has(file.link)) remember(file.link, address);
                if (here) setSrc(address);
            }).catch((error) => { if (here) setProblem(error.said || LATER); });
            return () => { here = false; };
        }, [file.link]);
        R.useEffect(() => () => { if (sound) URL.revokeObjectURL(sound); }, [sound]);
        const open = async (event) => {
            event.preventDefault();
            if (busy) return;
            setBusy(true);
            setProblem('');
            try {
                const { file: blob, name } = await fetchFile(file.link, false);
                if (file.voice) setSound(URL.createObjectURL(new Blob([blob], { type: /^audio\//.test(file.type) ? file.type : 'audio/ogg' })));
                else if (picture) view(new Blob([blob], { type: file.type }), file.name);
                else save(blob, name || 'file');       // the business system's name for it: the message's is its sender's word
            } catch (error) {
                setProblem(error.said || LATER);
            }
            setBusy(false);
        };
        const words = el('span', null, el('b', null, file.name), el('small', null, sizeText(file.size)));
        const icon = el('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' }, el('path', { d: 'M6 3h8l4 4v14H6zM14 3v4h4' }));
        return el('div', { className: 'uf-file-message', 'data-file': file.link },
            sound ? el('audio', { controls: true, autoPlay: true, src: sound })
                : picture && src ? el('button', { type: 'button', className: 'uf-file-picture', title: file.name, disabled: busy, onClick: open }, el('img', { src, alt: file.name }))
                    : el('button', { type: 'button', className: 'uf-file', disabled: busy, onClick: open }, icon, words),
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
