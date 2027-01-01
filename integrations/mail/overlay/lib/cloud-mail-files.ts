// P182 (owner, 4 and 29 December 2026): every file of a mail goes out as a link. docs/guides/files-and-links.md, section 7, is the
// contract: the business system keeps the files and makes the links, the mail server puts each recipient's own into the mail, and
// nobody sees an address here. The webmail cannot reach the business system; the Desk that frames it makes the calls.
// Nothing in this file needs a browser or the upstream code, so it can be tried alone. `cloud-mail-client.ts` puts it in place.

/** What stands for a mail's file in the composer and in a draft, where upstream has the id of an attachment's content. */
const FILE = 'cloud-file:';
/** A file that came in by mail and opens for our own people only; it is sent on. */
const INSIDE = 'cloud-inside:';
export const SENDING_HEADER = 'X-Cloud-Files';
export const DRAFT_HEADER = 'X-Cloud-Draft-Files';
export const CHECKED_HEADER = 'X-Cloud-Inside-Links';
/** Says to our mail server's filter that a mail sends another one on, or is about an appointment: then it is no new mail to colleagues
 *  (docs/guides/mail-between-colleagues.md). It leaves with no mail. */
export const FORWARD_HEADER = 'X-Cloud-Forwarded';
const FORWARD = 'cloud-forward:';

/** The composer has no field of its own for "this is a forward", so it stands among the ids of earlier mails until it is saved or sent. */
export const forwardMark = () => FORWARD + 'yes';
export const isForward = (references?: string[]) => !!references?.some((one) => one.startsWith(FORWARD));
/** [what the header says, the real references] */
export function splitForward(references?: string[]): [string, string[] | undefined] {
  const mark = references?.find((one) => one.startsWith(FORWARD));
  return mark ? ['yes', references!.filter((one) => !one.startsWith(FORWARD))] : ['', references];
}

// Reviewed by the owner in the next version (29 December 2026).
export const TEXTS = {
  later: 'The mail was not sent. Try again in a few minutes.',
  refused: 'The mail was not sent. It is in your drafts.',
  virus: 'The mail was not sent. A file has a virus.',
  program: 'Programs are not allowed.',
  locked: 'Locked files are not allowed. Unlock it and attach it again.',
  macros: 'Files with macros are not allowed.',
  colleagues: 'Write to colleagues in Chat.',
  noDesk: 'This file cannot be attached now. Try again in a few minutes.',
  readOnly: 'Read only.',
  left: 'The mail has been sent.',
  notNow: 'This mail cannot be opened now. Try again in a few minutes.',
  missed: (who: string) => `${who} did not get the mail.`,
};

export interface Part { blobId: string; name: string; type: string; size: number; disposition?: 'attachment' | 'inline'; cid?: string }
export interface Limits { on: boolean; file_mb: number; files: number; recipients: number; refused_types: string[]; picture_kb: number }
export interface Kept { file: string; name: string; size: number; ready: boolean; needs_code: boolean }
interface Prepared { reference: string; text: string; html: string; hand_overs: { recipients: string[] }[]; hold_seconds: number }
type State = 'open' | 'waiting' | 'sent' | 'not_sent';
interface Sending { state: 'open' | 'ended'; hand_overs: { recipients: string[]; state: State }[]; hold_left: number }

export const fileId = (blobId?: string) => (blobId?.startsWith(FILE) ? blobId.slice(FILE.length) : null);
export const insideId = (blobId?: string) => (blobId?.startsWith(INSIDE) ? blobId.slice(INSIDE.length) : null);
export const isOurs = (blobId?: string) => !!(fileId(blobId) ?? insideId(blobId));
export const asBlobId = (file: string) => FILE + file;

// ---------- the Desk ----------

/** The part of a window this file uses. */
export interface DeskWindow {
  parent: { postMessage(message: unknown, origin: string): void };
  addEventListener(type: 'message', listener: (event: MessageEvent) => void): void;
  removeEventListener(type: 'message', listener: (event: MessageEvent) => void): void;
}
export class Refusal extends Error {
  readonly code: string;
  readonly files: string[];
  /** Seconds until it is worth asking again, or 0. */
  readonly wait: number;
  constructor(code: string, message: string, files: string[] = [], wait = 0) { super(message); this.name = 'Refusal'; this.code = code; this.files = files; this.wait = wait; }
}
export interface Desk {
  call<T>(name: string, args?: Record<string, unknown>, more?: { file?: File; progress?: (sent: number, total: number) => void; signal?: AbortSignal; wait?: number }): Promise<T>;
}

let last = 0;
/** One call at a time is a question with an id of its own; only the Desk's answer to it counts. No answer: `no_answer`. A file is
 *  handed over as it is; the browser does not copy its bytes. */
export function deskFor(win: DeskWindow, desk: string): Desk {
  return {
    call<T>(name: string, args = {}, { file, progress, signal, wait = 30000 }: Parameters<Desk['call']>[2] = {}): Promise<T> {
      return new Promise<T>((resolve, reject) => {
        const id = `mail-files-${Date.now()}-${++last}`;
        let timer: ReturnType<typeof setTimeout>;
        const send = (message: Record<string, unknown>) => win.parent.postMessage({ source: 'cloud-session', type: 'mail-files', id, ...message }, desk);
        const end = () => { clearTimeout(timer); win.removeEventListener('message', heard); signal?.removeEventListener('abort', stop); };
        const stop = () => { send({ call: 'stop' }); end(); reject(new Refusal('stopped', 'stopped')); };
        const again = () => { clearTimeout(timer); timer = setTimeout(() => { end(); reject(new Refusal('no_answer', TEXTS.noDesk)); }, wait); };
        const heard = (event: MessageEvent) => {
          const data = event.data;
          if (event.origin !== desk || event.source !== (win.parent as unknown) || data?.source !== 'cloud-desk' || data.type !== 'mail-files' || data.id !== id) return;
          if (typeof data.sent === 'number') { again(); progress?.(data.sent, data.total); return; }
          end();
          if (data.ok === true) resolve(data.answer as T);
          else reject(new Refusal(String(data.code || 'no_answer'), String(data.message || TEXTS.noDesk), Array.isArray(data.files) ? data.files.map(String) : [], Number(data.wait) || 0));
        };
        if (signal?.aborted) { reject(new Refusal('stopped', 'stopped')); return; }
        win.addEventListener('message', heard);
        signal?.addEventListener('abort', stop);
        again();
        send({ call: name, args, ...(file ? { file } : {}) });
      });
    },
  };
}

// ---------- a draft: the files' names stand in a header, the files themselves are not in it ----------

const coded = (text: string) => btoa(String.fromCharCode(...new TextEncoder().encode(text))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=/g, '');
const decoded = (text: string) => new TextDecoder().decode(Uint8Array.from(atob(text.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0)));

/** One word for each file, so that a mail server may break the line between them. */
export const draftHeader = (parts: Part[]) => parts.filter((p) => isOurs(p.blobId)).map((p) => coded(JSON.stringify([p.blobId, p.name, p.type, p.size]))).join(' ');

export function readDraftHeader(value: string): Part[] {
  const found: Part[] = [];
  for (const word of value.trim().split(/\s+/)) {
    try {
      const [blobId, name, type, size] = JSON.parse(decoded(word)) as unknown[];
      if (typeof blobId === 'string' && isOurs(blobId) && /^cloud-[a-z]+:[A-Za-z0-9_-]{1,64}$/.test(blobId) && typeof name === 'string')
        found.push({ blobId, name, type: typeof type === 'string' ? type : 'application/octet-stream', size: Number(size) || 0, disposition: 'attachment' });
    } catch { /* a word that is not ours */ }
  }
  return found;
}

export interface MailShown {
  headers?: unknown; attachments?: Part[]; keywords?: Record<string, boolean>; hasAttachment?: boolean;
  bodyValues?: Record<string, { value: string }>;
}
export function header(mail: MailShown, name: string): string {
  const all = mail.headers;
  const found = Array.isArray(all) ? all.find((h) => h?.name?.toLowerCase() === name.toLowerCase())?.value
    : Object.entries((all ?? {}) as Record<string, unknown>).find(([key]) => key.toLowerCase() === name.toLowerCase())?.[1];
  return String((Array.isArray(found) ? found[0] : found) ?? '').trim();
}

/** A draft or a sent mail of ours as the person knows it: its files are attachments, and the lines that stood in for the links are gone.
 *  A mail that arrived is left alone, whatever its headers say: it has a `Received` line, which a stored one never has. */
export function withFiles<M extends MailShown>(mail: M): M {
  const forwarded = mail.keywords?.$draft && !header(mail, 'Received') ? header(mail, FORWARD_HEADER) : '';
  return withParts(forwarded ? { ...mail, references: [...((mail as { references?: string[] }).references ?? []), forwardMark()] } : mail);
}
function withParts<M extends MailShown>(mail: M): M {
  const parts = header(mail, 'Received') ? [] : readDraftHeader(header(mail, DRAFT_HEADER));
  if (!parts.length) return mail;
  const names = parts.filter((p) => fileId(p.blobId)).map((p) => `${p.name} (`);
  const bodyValues = Object.fromEntries(Object.entries(mail.bodyValues ?? {}).map(([key, body]) => [key, { ...body, value: header(mail, SENDING_HEADER) ? withoutBlock(body.value, names) : body.value }]));
  return { ...mail, hasAttachment: true, attachments: [...(mail.attachments ?? []), ...parts], ...(mail.bodyValues ? { bodyValues } : {}) };
}

function withoutBlock(value: string, names: string[]): string {
  const at = value.lastIndexOf('<div data-mail-files="');
  if (at >= 0) return value.slice(0, at) + value.slice(value.indexOf('</div>', at) + '</div>'.length);
  const lines = value.trimEnd().split(/\r?\n/), own = lines.slice(-names.length);
  return names.length && own.length === names.length && names.every((name, i) => own[i].startsWith(name)) ? lines.slice(0, -names.length).join('\n').trimEnd() : value;
}

// ---------- links of ours that open for our own people only ----------

/** The files behind such links in a text that is written now. In a reply the quoted part stays out: a "Reply all" must not hand out
 *  files of older mails unseen. */
export function insideParts(root: ParentNode, forwarded: boolean): Part[] {
  const found = new Map<string, Part>();
  for (const link of root.querySelectorAll<HTMLAnchorElement>('a[href*="/received-file?id="]')) {
    const id = /\/received-file\?id=([A-Za-z0-9_-]{43})(?![A-Za-z0-9_-])/.exec(link.getAttribute('href') ?? '')?.[1];
    if (!id || found.has(id) || (!forwarded && link.closest('blockquote,[data-quoted-html]'))) continue;
    const size = /^\s*\((\d+(?:\.\d+)?) (bytes|KB|MB|GB)\)/.exec(link.nextSibling?.textContent ?? '');
    found.set(id, { blobId: INSIDE + id, name: link.textContent?.trim() || 'File', type: 'application/octet-stream', disposition: 'attachment',
      size: size ? Math.round(Number(size[1]) * { bytes: 1, KB: 1024, MB: 1048576, GB: 1073741824 }[size[2] as 'KB']) : 0 });
  }
  return [...found.values()];
}

// ---------- sending ----------

type Call = [string, Record<string, unknown>, string];
// The answers are read as they come from the mail server.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Answers = { methodResponses: [string, any, string][] };
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Loose = Record<string, any>;

export interface Road {
  /** To the mail server, over the network, never repeated by itself. */
  request(calls: Call[]): Promise<Answers>;
  desk: Desk;
  /** The mail server keeps a limited number of records of what was handed over; this takes away old ones. */
  room(submissions: string): Promise<void>;
  sleep(ms: number): Promise<void>;
  now(): number;
}
interface Order { accountId: string; submissions: string; emailId: string; identityId: string; from: string; hold: number; reference: string; mail?: Loose; rcpt?: Loose }
type Taken = { ok: true; id?: string; sendAt?: string; missed: string[] } | { ok: false; text: string; forNow: boolean };

const key = (people: string[]) => people.map((p) => p.trim().toLowerCase()).sort().join('\n');
const result = (answers: Answers, name: string) => answers.methodResponses.find(([n]) => n === name)?.[1] as Loose | undefined;
const address = (list: unknown) => ((list ?? []) as { email: string }[]).map((one) => one.email);

function partOf(create: Loose, type: string): string | undefined {
  const inside = (part?: Loose): string | undefined => (part?.type === type && part.partId ? part.partId : (part?.subParts as Loose[] | undefined)?.map(inside).find(Boolean));
  const listed = (type === 'text/html' ? create.htmlBody : create.textBody) as Loose[] | undefined;
  return listed?.[0]?.partId ?? inside(create.bodyStructure);
}

/** The mail server's word for a new mail only to colleagues (docs/guides/mail-between-colleagues.md). */
export const COLLEAGUES = /\binternal-mail\b/;

/** The words for a refusal of the mail server. Its own text never reaches the person. */
export function refusalText(description: string): { text: string; forNow: boolean } {
  const forNow = /\b4\d\d\b/.test(description) && !/\b55\d\b/.test(description);
  const file = /\b(program|locked|macros)-file\b/.exec(description)?.[1] as 'program' | 'locked' | 'macros' | undefined;
  return { forNow, text: file ? TEXTS[file] : /infected/.test(description) ? TEXTS.virus : COLLEAGUES.test(description) ? TEXTS.colleagues : forNow ? TEXTS.later : TEXTS.refused };
}

async function sending(road: Road, reference: string): Promise<Sending | null> {
  try { return await road.desk.call<Sending>('sending', { reference }); } catch (error) {
    if (error instanceof Refusal && error.code === 'not_found') throw error;
    return null;        // the business system or the Desk does not answer now
  }
}

const HAND_AGAIN_MS = 180000;       // the virus scanner may still be at work on the first try

/** After a hand-over without an answer: what became of it? Never sent again on a guess, and the person is not asked:
 *  while nobody can say, it waits. A webmail that is closed meanwhile goes on at its next start (`goOn`). */
async function settle(road: Road, order: Order, people: string[]): Promise<Taken> {
  const began = road.now();
  for (let pause = 2000; ; pause = Math.min(pause * 1.3, 10000)) {
    await road.sleep(pause);
    const said = await sending(road, order.reference);
    const state = said?.hand_overs.find((one) => key(one.recipients) === key(people))?.state;
    if (state === 'sent') return { ok: true, missed: [] };
    if (state === 'not_sent' || (said?.state === 'ended' && state === 'open')) return { ok: false, text: TEXTS.later, forNow: false };
    if (state === 'open' && road.now() - began > HAND_AGAIN_MS) return handOver(road, order, people);
  }
}

async function handOver(road: Road, order: Order, people: string[], roomMade = false): Promise<Taken> {
  let answers: Answers;
  try {
    answers = await road.request([['EmailSubmission/set', {
      accountId: order.submissions,
      create: { '1': { emailId: order.emailId, identityId: order.identityId, envelope: {
        mailFrom: { email: order.from, parameters: { ...order.mail, HOLDFOR: String(order.hold) } },
        rcptTo: people.map((email) => ({ email, ...(order.rcpt ? { parameters: order.rcpt } : {}) })),
      } } },
    }, '1'], ['EmailSubmission/get', { accountId: order.submissions, ids: ['#1'], properties: ['deliveryStatus'] }, 'deliveryStatus']]);
  } catch { return settle(road, order, people); }
  const made = result(answers, 'EmailSubmission/set');
  if (!made) return { ok: false, ...refusalText(String(result(answers, 'error')?.description ?? '')) };
  const refused = made.notCreated?.['1'], record = made.created?.['1'];
  if (refused?.type === 'overQuota' && !roomMade) { await road.room(order.submissions); return handOver(road, order, people, true); }
  if (refused || !record) return { ok: false, ...refusalText(String(refused?.description ?? refused?.type ?? '')) };
  const status = (result(answers, 'EmailSubmission/get')?.list?.[0]?.deliveryStatus ?? {}) as Record<string, { delivered?: string }>;
  const missed = Object.keys(status).filter((one) => status[one]?.delivered === 'no');
  if (missed.length && missed.length === Object.keys(status).length) return { ok: false, text: TEXTS.refused, forNow: false };
  return { ok: true, id: record.id, sendAt: record.sendAt, missed };
}

/** Whether it was taken back. Without an answer the mail server is asked what became of it, until it says so: never a guess. */
export async function cancelled(road: Road, submissions: string, id?: string): Promise<boolean> {
  if (!id) return false;       // it left without a record; nobody can take it back
  for (let pause = 1000; ; pause = Math.min(pause * 1.5, 10000)) {
    try {
      if (id in (result(await road.request([['EmailSubmission/set', { accountId: submissions, update: { [id]: { undoStatus: 'canceled' } } }, '0']]), 'EmailSubmission/set')?.updated ?? {})) return true;
    } catch { /* it may have been done all the same */ }
    try {
      const found = result(await road.request([['EmailSubmission/get', { accountId: submissions, ids: [id], properties: ['undoStatus'] }, '0']]), 'EmailSubmission/get');
      if (found) {
        const status = found.list?.[0]?.undoStatus;
        if (status === 'canceled') return true;
        if (status !== 'pending') return false;       // it has left, or its record is gone
      }
    } catch { /* asked again */ }
    await road.sleep(pause);
  }
}

/** The business system is told what became of the mail: whether it took that. When it cannot be told, it finds out by itself. */
export async function tell(road: Road, reference: string, said: 'sent' | 'not_sent' | 'partly', missing: string[] = []): Promise<boolean> {
  for (const pause of [0, 1000, 5000]) {
    if (pause) await road.sleep(pause);
    try { await road.desk.call('outcome', { reference, result: said, ...(missing.length ? { missing } : {}) }); return true; } catch (error) {
      if (error instanceof Refusal && error.code !== 'no_answer' && error.code !== 'in_progress') return false;    // `already_sent`: those links lie with nobody
    }
  }
  return false;
}

/** Hands the mail over to everybody in turn. While the first can still be taken back, one refusal takes all of them back. */
async function toEverybody(road: Road, order: Order, lists: string[][], begun: boolean): Promise<{ first?: string; sendAt?: string; missing: string[] } | { text: string }> {
  const done: { ok: true; id?: string; sendAt?: string; missed: string[] }[] = [], missing: string[] = [];
  let since = begun ? 0 : road.now();
  for (const people of lists) {
    let taken = await handOver(road, order, people);
    const held = () => !begun && road.now() - since < (order.hold - 5) * 1000;
    if (!done.length && taken.ok) since = begun ? 0 : road.now();
    if (!taken.ok && !done.length && !begun) return { text: taken.text };
    if (!taken.ok && held()) {
      const back = await Promise.all(done.map((one) => cancelled(road, order.submissions, one.id)));
      if (back.every(Boolean)) return { text: taken.text };
      // Some have it for good. Those who were just taken out get it again: the same mail, the same links.
      for (const [i, out] of back.entries()) if (out) { const again = await handOver(road, order, lists[i]); if (!again.ok) missing.push(...lists[i]); }
      begun = true;
    }
    for (let left = 5; !taken.ok && taken.forNow && left; left--) { await road.sleep(20000); taken = await handOver(road, order, people); }
    if (taken.ok) { done.push(taken); missing.push(...taken.missed); } else missing.push(...people);
  }
  const first = done.find((one) => one.id);
  return { first: first?.id, sendAt: first?.sendAt, missing };
}

/** In the place of upstream's one request that stores a mail and hands it over: the same answer, for a mail with files. `calls` is
 *  that request. Upstream then does what it always does: it removes the copy after a failure, and tells who was refused. */
export async function sendWithFiles(road: Road, calls: Call[], parts: Part[]): Promise<Answers> {
  const store = calls.find(([name]) => name === 'Email/set')?.[1] as Loose | undefined;
  const hand = calls.find(([name]) => name === 'EmailSubmission/set')?.[1] as Loose | undefined;
  if (!store?.create || !hand?.create) throw new Error(TEXTS.refused);
  const [ref, create] = Object.entries(store.create as Record<string, Loose>)[0];
  const asked = Object.values(hand.create as Record<string, Loose>)[0];
  const identities = result(await road.request([['Identity/get', { accountId: store.accountId, ids: [asked.identityId], properties: ['id', 'email'] }, '0']]), 'Identity/get')?.list as { email: string }[] | undefined;
  const own = identities?.[0]?.email;
  const from = own && !own.includes('*') ? own : address(create.from)[0];     // the only sender the mail server takes from this account
  const files = parts.map((p) => fileId(p.blobId)).filter((id): id is string => !!id);
  const inside = parts.map((p) => insideId(p.blobId)).filter((id): id is string => !!id).map((id) => `/received-file?id=${id}`);
  const params = asked.envelope?.mailFrom?.parameters as Record<string, string | null> | undefined;
  const later = Number(params?.HOLDFOR) || 0;     // the time to undo, or a mail that is sent later
  let prepared: Prepared;
  try {
    prepared = await road.desk.call<Prepared>('prepare', { files, from, to: address(create.to), cc: address(create.cc), bcc: address(create.bcc),
      message_id: create.messageId[0], inside_links: inside, ...(later ? { hold_for: String(later) } : {}), request_id: crypto.randomUUID() }, { wait: 120000 });
  } catch (error) {
    if (!(error instanceof Refusal)) throw error;
    const names = parts.filter((p) => error.files.includes(fileId(p.blobId) ?? '') || error.files.some((one) => one.endsWith(insideId(p.blobId) ?? '\n'))).map((p) => p.name);
    throw new Error(error.message + (names.length ? ` (${names.join(', ')})` : ''));
  }
  const bodies = create.bodyValues as Record<string, { value: string }>;
  const text = partOf(create, 'text/plain') ?? partOf(create, 'text'), html = partOf(create, 'text/html');
  if (prepared.text && text && bodies[text]) bodies[text] = { ...bodies[text], value: `${bodies[text].value}\n\n${prepared.text}` };
  if (prepared.html && html && bodies[html]) {
    const value = bodies[html].value, end = value.search(/<\/body>\s*(<\/html>\s*)?$/i);
    bodies[html] = { ...bodies[html], value: end < 0 ? value + prepared.html : value.slice(0, end) + prepared.html + value.slice(end) };
  }
  Object.assign(create, { [`header:${SENDING_HEADER}:asText`]: prepared.reference, [`header:${DRAFT_HEADER}:asText`]: draftHeader(parts), [`header:${CHECKED_HEADER}:asText`]: 'checked' });
  const stored = await road.request([['Email/set', store, '0']]);
  const emailId = result(stored, 'Email/set')?.created?.[ref]?.id as string | undefined;
  if (!emailId) { await tell(road, prepared.reference, 'not_sent'); return stored; }

  const order: Order = { accountId: store.accountId, submissions: hand.accountId, emailId, identityId: asked.identityId, from, reference: prepared.reference,
    hold: prepared.hold_seconds, mail: params, rcpt: asked.envelope?.rcptTo?.[0]?.parameters };
  const lists = prepared.hand_overs.map((one) => one.recipients);
  const made = await toEverybody(road, order, lists, false);
  const answer: Answers = { methodResponses: [['Email/set', { created: { [ref]: { id: emailId } } }, '0']] };
  if ('text' in made) {
    await tell(road, prepared.reference, 'not_sent');
    answer.methodResponses.push(['EmailSubmission/set', { notCreated: { '1': { description: made.text } } }, '1']);
    return answer;
  }
  answer.methodResponses.push(['EmailSubmission/set', { created: { '1': { id: made.first ?? 'sent', sendAt: made.sendAt } } }, '1'],
    ...await file(road, order, hand));
  const status = Object.fromEntries(lists.flat().map((one) => [one, made.missing.includes(one) ? { delivered: 'no', smtpReply: '' } : { delivered: 'queued' }]));
  answer.methodResponses.push(['EmailSubmission/get', { list: [{ deliveryStatus: status }] }, 'deliveryStatus']);
  // Held longer, it may still be taken back, which withdraws the links; nobody has to be told it left: the business system sees it.
  if (made.missing.length) await tell(road, prepared.reference, 'partly', made.missing);
  else if (!later) await tell(road, prepared.reference, 'sent');
  return answer;
}

/** Into Sent, or away, as upstream asked for at the hand-over. */
async function file(road: Road, order: Order, hand: Loose): Promise<Answers['methodResponses']> {
  const patch = Object.values((hand.onSuccessUpdateEmail ?? {}) as Record<string, Loose>)[0];
  if (!patch && !hand.onSuccessDestroyEmail) return [];
  try { return (await road.request([['Email/set', { accountId: order.accountId, ...(patch ? { update: { [order.emailId]: patch } } : { destroy: [order.emailId] }) }, '2']])).methodResponses; }
  catch { return [['Email/set', { notUpdated: { [order.emailId]: { type: 'serverUnavailable' } } }, '2']]; }
}

// ---------- after a stop in the middle ----------

export interface Left { emailId: string; accountId: string; submissions: string; reference: string; from: string; identityId: string; subject: string; sent: Record<string, unknown> }

/** A mail that was being sent when the webmail was closed. Nobody has it: 'none', and it is an ordinary draft again. Somebody may have
 *  it: only forward; answers who did not get it. null: not ours to go on with, or finished. */
export async function goOn(road: Road, left: Left): Promise<{ missing: string[] } | 'none' | null> {
  let said: Sending | null;
  try { said = await sending(road, left.reference); } catch { return null; }
  if (!said || said.state === 'ended') return null;
  if (said.hand_overs.every((one) => one.state === 'open' || one.state === 'not_sent')) { await tell(road, left.reference, 'not_sent'); return 'none'; }
  const order: Order = { ...left, hold: Math.max(1, said.hold_left) };      // nobody gets it before the time it was meant for
  const missing = said.hand_overs.filter((one) => one.state === 'not_sent').flatMap((one) => one.recipients);
  for (const one of said.hand_overs.filter((each) => each.state === 'waiting')) if (!(await settle(road, order, one.recipients)).ok) missing.push(...one.recipients);
  const made = await toEverybody(road, order, said.hand_overs.filter((one) => one.state === 'open').map((one) => one.recipients), true);
  if ('missing' in made) missing.push(...made.missing);
  await file(road, order, { onSuccessUpdateEmail: { '#1': left.sent } });
  await tell(road, left.reference, missing.length ? 'partly' : 'sent', missing);
  return { missing };
}
