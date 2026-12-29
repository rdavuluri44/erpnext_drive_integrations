// P182: puts `cloud-mail-files.ts` into upstream's mail client (register WEBMAIL-1). Upstream's file is not copied: a few of its
// methods are wrapped here, so its updates reach us. `METHODS` names what we rely on; a missing one stops the webmail at the start,
// rather than letting a file leave as an attachment.
import { JMAPClient } from '@/lib/jmap/client';
import type { Email } from '@/lib/jmap/types';
import { toast } from '@/stores/toast-store';
import { DESK } from '@/lib/cloud-session';
import {
  asBlobId, cancelled, CHECKED_HEADER, COLLEAGUES, deskFor, DRAFT_HEADER, draftHeader, fileId, FORWARD_HEADER, goOn, header, insideId, insideParts, isOurs, Refusal, SENDING_HEADER, sendWithFiles, splitForward, tell, TEXTS, withFiles,
  type Desk, type Kept, type Limits, type Part, type Road,
} from '@/lib/cloud-mail-files';

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Loose = Record<string, any>;
type Method = (this: Loose, ...args: never[]) => unknown;
type Calls = Parameters<Road['request']>[0];

const METHODS = ['request', 'submissionRequest', 'createDraft', 'sendEmail', 'getEmail', 'getFullEmails', 'getThreadEmails', 'fetchBlob', 'fetchBlobArrayBuffer', 'uploadBlob', 'cancelEmailSubmission',
  'rescheduleEmailSubmission', 'restoreEmailToDraft', 'getScheduledEmails', 'getMailboxes', 'retireDraftCall', 'getAccountId', 'getSubmissionAccountId', 'getSubmissionAccountIds', 'resolveSubmissionAccountId', 'makeRoomForSubmission', 'destroyEmailSubmissions', 'sendImipReply', 'sendImipInvitation', 'sendImipCancellation'];

const desk = (): Desk | null => (typeof window !== 'undefined' && window.self !== window.top ? deskFor(window, DESK) : null);
let known: { at: number; limits: Promise<Limits | null> } | null = null;

/** The limits of a mail's files; null where the administrators have switched links off. Without the Desk (a window of its own, or the
 *  webmail's own address) nobody can say so: refused, never "off". */
export function fileLimits(): Promise<Limits | null> {
  if (!known || Date.now() - known.at > 300000) {
    const asked = desk()?.call<Limits>('limits') ?? Promise.reject<Limits>(new Refusal('no_answer', TEXTS.noDesk));
    const now = known = { at: Date.now(), limits: asked.then((found) => (found?.on ? found : null)) };
    now.limits.catch(() => { if (known === now) known = null; });
  }
  return known.limits;
}
/** Not answered is not "switched off": then nothing is attached or sent. */
async function needed(): Promise<Limits | null> {
  try { return await fileLimits(); } catch (error) { throw error instanceof Refusal && error.code === 'not_allowed' ? error : new Error(TEXTS.noDesk); }
}

type Upload = { onProgress?: (loaded: number, total: number) => void; signal?: AbortSignal };
/** A file the person attaches: to the business system, and only its id into the draft. */
export async function uploadAttachment(client: { uploadBlob: (file: File, options?: Upload) => Promise<{ blobId: string }> }, file: File, options: Upload = {}): Promise<{ blobId: string }> {
  if (!await needed()) return client.uploadBlob(file, options);
  const kept = await desk()!.call<Kept>('upload', {}, { file, progress: options.onProgress, signal: options.signal, wait: 180000 });
  return { blobId: asBlobId(kept.file) };
}
/** A file chosen in Drive, named where it lies. null: it lies where the business system cannot read it, so the file itself is needed. */
export async function fromDrive(space: string, path: string): Promise<{ blobId: string; size: number } | null> {
  try {
    const kept = await desk()!.call<Kept>('from_drive', { space_id: space, path, request_id: crypto.randomUUID() }, { wait: 180000 });
    return { blobId: asBlobId(kept.file), size: kept.size };
  } catch (error) {
    if (error instanceof Refusal && ['no_access', 'path_invalid', 'file_not_found'].includes(error.code)) return null;
    throw error;
  }
}

/** The files behind links in a mail's text that open for our own people only. */
export const insideFiles = (text: string, forwarded: boolean) => (text.includes('/received-file?id=') && typeof DOMParser !== 'undefined'
  ? insideParts(new DOMParser().parseFromString(text, 'text/html'), forwarded).map(({ blobId, name, type, size }) => ({ blobId, name, type, size })) : []);

const stays = (part: Part, html?: string) => !!part.cid && !!html?.includes(`cid:${part.cid.replace(/^<|>$/g, '')}`);

/** A picture in the text above the limit is made smaller; the mail server would refuse it. */
async function smaller(blob: Blob, most: number): Promise<Blob | null> {
  try {
    const image = await createImageBitmap(blob);
    for (const width of [1600, 1200, 800]) {
      const scale = Math.min(1, width / image.width), canvas = document.createElement('canvas');
      canvas.width = Math.round(image.width * scale); canvas.height = Math.round(image.height * scale);
      const pen = canvas.getContext('2d')!;
      pen.fillStyle = '#fff'; pen.fillRect(0, 0, canvas.width, canvas.height); pen.drawImage(image, 0, 0, canvas.width, canvas.height);
      const made = await new Promise<Blob | null>((done) => canvas.toBlob(done, 'image/jpeg', 0.8));
      if (made && made.size <= most) return made;
    }
  } catch { /* not a picture this browser reads */ }
  return null;
}

const MINE = 'cloud-mail-sending';      // which draft of the person a mail on its way was made from
const kept = (): Record<string, string> => { try { return JSON.parse(localStorage.getItem(MINE) || '{}'); } catch { return {}; } };
const keep = (change: (all: Record<string, string>) => void) => { try { const all = kept(); change(all); localStorage.setItem(MINE, JSON.stringify(all)); } catch { /* no storage */ } };
/** One tab at a time sends, or goes on with what was left. */
const alone = <T,>(work: () => Promise<T>, wait = true): Promise<T | undefined> =>
  (navigator.locks ? navigator.locks.request('cloud-mail-sending', wait ? {} : { ifAvailable: true }, (lock) => (lock ? work() : undefined)) as Promise<T | undefined> : work());

/** The same arguments with another list of files at place `at`. */
const withParts = (all: unknown[], at: number, parts: Part[]) => { const more = [...all]; more[at] = parts.length ? parts : undefined; return more as never[]; };

/** The mails these calls make, with our header for the mail server's filter. */
const marked = (calls: Calls, word: string): Calls => {
  for (const [name, set] of calls) if (name === 'Email/set') for (const mail of Object.values((set.create ?? {}) as Record<string, Loose>)) mail[`header:${FORWARD_HEADER}:asText`] = word;
  return calls;
};

const roadOf = (client: Loose, own: Loose): Road => ({
  request: (calls) => own.submissionRequest.call(client, calls), desk: desk()!,
  room: (account) => own.makeRoomForSubmission.call(client, account).catch(() => undefined), now: () => Date.now(), sleep: (ms) => new Promise((done) => setTimeout(done, ms)),
});

/** Not done while this file loads: upstream's client and the auth store need each other, so the client may not be there yet. The auth
 * store calls it at its first change, before anybody is signed in, and the layout too (components/cloud-mail-files.tsx). */
export function install(proto: Loose = JMAPClient.prototype): void {
  if (proto.cloudMailFiles) return;
  const lost = METHODS.filter((name) => typeof proto[name] !== 'function');
  if (lost.length) throw new Error(`The mail client has changed: ${lost.join(', ')}`);
  const own: Loose = Object.fromEntries(METHODS.map((name) => [name, proto[name]]));
  const wrap = (name: string, made: Method) => { proto[name] = made; };
  proto.cloudMailFiles = true;

  // An invitation to a meeting, or the answer to one, is no letter to colleagues. A receipt (`sendReadReceipt`) the filter knows by its kind.
  for (const name of ['sendImipReply', 'sendImipInvitation', 'sendImipCancellation'])
    wrap(name, function (...args: never[]) {
      const client = Object.create(this) as Loose;
      for (const way of ['request', 'submissionRequest']) client[way] = (calls: Calls, ...more: unknown[]) => own[way].call(this, marked(calls, 'appointment'), ...more);
      return own[name].apply(client, args);
    });

  // A draft: our files' names in a header, never as an attachment.
  wrap('createDraft', async function (...args: never[]) {
    const all = [...args as unknown as unknown[]], parts = (all[8] ?? []) as Part[], ours = parts.filter((p) => isOurs(p.blobId));
    const [forwarded, references] = splitForward(all[12] as string[] | undefined);
    if (!ours.length && !forwarded) return own.createDraft.apply(this, args);
    if (forwarded) all[12] = references;
    const client = Object.create(this) as Loose;
    client.request = (calls: Calls, ...more: unknown[]) => {
      for (const [name, set] of calls) if (name === 'Email/set') for (const mail of Object.values((set.create ?? {}) as Record<string, Loose>)) {
        if (ours.length) mail[`header:${DRAFT_HEADER}:asText`] = draftHeader(ours);
        if (forwarded) mail[`header:${FORWARD_HEADER}:asText`] = forwarded;
      }
      return own.request.call(this, calls, ...more);
    };
    const rest = parts.filter((p) => !isOurs(p.blobId));
    return own.createDraft.apply(client, withParts(all, 8, rest));
  });

  wrap('getEmail', async function (...args: never[]) {
    const mail = await own.getEmail.apply(this, args) as Email | null;
    if (!mail) return mail;
    const reference = mail.keywords?.$draft && !header(mail as never, 'Received') ? header(mail as never, SENDING_HEADER) : '';
    if (reference) {
      // Another person's mail on its way (a shared mailbox), or one that somebody may already have: not to be changed.
      const said = await desk()?.call<{ state: string; hand_overs: { state: string }[] }>('sending', { reference }).catch((error) => (error instanceof Refusal && error.code === 'not_found' ? 'other' : null));
      if (!said) throw new Error(TEXTS.notNow);      // changed now, it could reach somebody twice
      if (said === 'other' || (said.state === 'open' && said.hand_overs.some((one) => one.state === 'waiting' || one.state === 'sent'))) throw new Error(TEXTS.readOnly);
    }
    return withFiles(mail as never) as Email;
  });

  for (const name of ['getFullEmails', 'getThreadEmails'])
    wrap(name, async function (...args: never[]) { return ((await own[name].apply(this, args)) as Email[]).map((mail) => withFiles(mail as never) as Email); });

  wrap('fetchBlob', async function (...args: never[]) {
    const blobId = args[0] as unknown as string;
    if (!isOurs(blobId)) return own.fetchBlob.apply(this, args);
    return desk()!.call<Blob>('open', fileId(blobId) ? { file: fileId(blobId) } : { inside: insideId(blobId) }, { wait: 180000 });
  });
  wrap('fetchBlobArrayBuffer', async function (...args: never[]) {
    const [blobId, , , , most] = args as unknown as [string, unknown, unknown, unknown, number | undefined];
    if (!isOurs(blobId)) return own.fetchBlobArrayBuffer.apply(this, args);
    const bytes = await (await this.fetchBlob(blobId) as Blob).arrayBuffer();
    return most ? bytes.slice(0, most) : bytes;
  });

  wrap('sendEmail', async function (...args: never[]) {
    const all = [...args as unknown as unknown[]], html = all[9] as string | undefined, [forwarded, references] = splitForward(all[12] as string[] | undefined);
    if (forwarded) all[12] = references;
    const inText = html ? insideFiles(html, false) : [];
    let parts = (all[10] ?? []) as Part[];
    // A mail without files goes also while the Desk or the business system does not answer.
    const limits = parts.length || inText.length ? await needed()
      : await Promise.race([fileLimits().catch(() => null), new Promise<null>((done) => setTimeout(done, 2000, null))]);
    if (!limits) {
      if (parts.some((p) => isOurs(p.blobId))) throw new Error(TEXTS.noDesk);
      if (!forwarded) return own.sendEmail.apply(this, args);
      const plain = Object.create(this) as Loose;
      plain.sendEmail = (...more: unknown[]) => own.sendEmail.apply(plain, more);
      plain.submissionRequest = (calls: Calls) => own.submissionRequest.call(this, marked(calls, forwarded));
      return own.sendEmail.apply(plain, all as never[]);
    }
    parts = await Promise.all(parts.map(async (part) => {
      if (isOurs(part.blobId)) return part;
      const most = limits.picture_kb * 1024;
      const shown = stays(part, html);
      if (shown && part.size <= most) return part;
      const blob = await own.fetchBlob.call(this, part.blobId, part.name, part.type) as Blob;
      if (shown) {
        const made = await smaller(blob, most);
        if (!made) throw new Error(`${TEXTS.refused} (${part.name})`);
        const { blobId } = await own.uploadBlob.call(this, new File([made], part.name, { type: made.type }));
        return { ...part, blobId, type: made.type, size: made.size };
      }
      // One that came another way: with a forwarded mail, or from an add-on.
      return { ...part, ...await uploadAttachment(this as never, new File([blob], part.name, { type: part.type })) };
    }));
    // A link the person put into the text by hand. What stands in a quoted part is left alone.
    for (const found of inText) if (!parts.some((p) => p.blobId === found.blobId)) parts.push(found);
    const ours = parts.filter((p) => isOurs(p.blobId)), draft = all[7] as string | undefined;
    const client = Object.create(this) as Loose;
    // Upstream repeats a send by itself when a picture's place has changed: with our files too.
    client.sendEmail = (...more: unknown[]) => own.sendEmail.apply(client, more);
    // Upstream drops the record of a mail that has left; ours is still held for a moment, and may be needed after a stop.
    if (ours.length) client.destroyEmailSubmissions = async () => [];
    client.submissionRequest = async (calls: Calls) => {
      if (forwarded) marked(calls, forwarded);
      const mails = calls.filter(([name]) => name === 'Email/set').flatMap(([, set]) => Object.values((set.create ?? {}) as Record<string, Loose>));
      if (!ours.length) {
        for (const mail of mails) mail[`header:${CHECKED_HEADER}:asText`] = 'checked';
        return own.submissionRequest.call(this, calls);
      }
      const road = roadOf(this, own);
      const noting: Road = { ...road, request: (asked) => {
        const reference = asked[0][0] === 'Email/set' ? mails[0]?.[`header:${SENDING_HEADER}:asText`] : null;
        if (reference && draft) keep((list) => { list[reference as string] = draft; });
        return road.request(asked);
      } };
      try { return await sendWithFiles(noting, calls, ours); } finally {
        const reference = mails[0]?.[`header:${SENDING_HEADER}:asText`];
        if (reference) keep((list) => { delete list[reference as string]; });
      }
    };
    const rest = parts.filter((p) => !isOurs(p.blobId)), work = () => own.sendEmail.apply(client, withParts(all, 10, rest)) as Promise<unknown>;
    return ours.length ? alone(work) : work();
  });

  // Upstream shows the mail server's own words, with its codes. Asked before, the person never comes here inside the Desk.
  const sending = proto.sendEmail as (...args: never[]) => Promise<unknown>;
  wrap('sendEmail', async function (...args: never[]) {
    try { return await sending.apply(this, args); } catch (error) {
      throw COLLEAGUES.test(String((error as Error)?.message)) ? new Error(TEXTS.colleagues) : error;
    }
  });

  // Taken back or sent at another time: a mail with files went to the mail server once for each recipient.
  const siblings = async (client: Loose, id: string, account: string): Promise<{ emailId?: string; ids: string[] }> => {
    const one = (await own.request.call(client, [['EmailSubmission/get', { accountId: account, ids: [id], properties: ['emailId'] }, '0']])).methodResponses?.[0]?.[1]?.list?.[0];
    if (!one?.emailId) return { ids: [id] };
    const found = (await own.request.call(client, [['EmailSubmission/query', { accountId: account, filter: { emailIds: [one.emailId] }, sort: [{ property: 'sentAt', isAscending: true }] }, '0']])).methodResponses?.[0]?.[1]?.ids as string[] | undefined;
    return { emailId: one.emailId, ids: found?.includes(id) ? found : [id] };
  };
  const referenceOf = async (client: Loose, emailId: string, account: string): Promise<string> => {
    const found = (await own.request.call(client, [['Email/get', { accountId: account, ids: [emailId], properties: [`header:${SENDING_HEADER}:asText`] }, '0']])).methodResponses?.[0]?.[1]?.list?.[0];
    return String(found?.[`header:${SENDING_HEADER}:asText`] ?? '').trim();
  };
  /** Takes a mail back. Whether the business system knows it: only then may the mail go out anew. */
  const takeBack = async (client: Loose, id: string, account: string): Promise<boolean> => {
    const { emailId, ids } = await siblings(client, id, account), reference = emailId ? await referenceOf(client, emailId, account) : '';
    if (!reference) { for (const one of ids) await own.cancelEmailSubmission.call(client, one, account); return true; }
    const road = roadOf(client, own);
    // The oldest first: when it has left already, none of the others is touched.
    for (const one of ids) if (!await cancelled(road, account, one)) throw new Error(TEXTS.left);
    await own.destroyEmailSubmissions.call(client, ids, account).catch(() => undefined);
    return !!desk() && tell(road, reference, 'not_sent');
  };
  wrap('cancelEmailSubmission', async function (...args: never[]) {
    const [id, given] = args as unknown as [string, string | undefined];
    await takeBack(this, id, given ?? await own.resolveSubmissionAccountId.call(this, id));
  });
  wrap('rescheduleEmailSubmission', async function (...args: never[]) {
    const [id, emailId, identityId, until, given] = args as unknown as [string, string, string, string, string | undefined];
    const account = given ?? await own.resolveSubmissionAccountId.call(this, id);
    if (!await referenceOf(this, emailId, account)) return own.rescheduleEmailSubmission.apply(this, args);
    if (!desk()) throw new Error(TEXTS.later);
    // Its links belong to this sending, so it is sent anew: taken back, a draft again, and out with links of its own.
    const known = await takeBack(this, id, account);
    const boxes = await own.getMailboxes.call(this, account) as { id: string; role?: string }[], drafts = boxes.find((box) => box.role === 'drafts');
    if (drafts) await own.restoreEmailToDraft.call(this, emailId, drafts.id, undefined, account);
    if (!known) throw new Error(TEXTS.refused);
    const mail = await this.getEmail(emailId, account) as Email | null;
    if (!mail) throw new Error(TEXTS.refused);
    const people = (list?: { name?: string; email: string }[] | null) => (list ?? []).map((one) => (one.name ? `${JSON.stringify(one.name)} <${one.email}>` : one.email));
    const body = (parts?: { partId?: string }[]) => (parts?.[0]?.partId ? mail.bodyValues?.[parts[0].partId]?.value : undefined);
    const html = mail.htmlBody?.[0]?.type === 'text/html' ? body(mail.htmlBody) : undefined, from = mail.from?.[0];
    return this.sendEmail(people(mail.to), mail.subject ?? '', body(mail.textBody) ?? '', people(mail.cc), people(mail.bcc), identityId, from?.email, emailId, from?.name, html,
      mail.attachments, mail.inReplyTo, mail.references, until, undefined, { draftAccountId: account });
  });
  wrap('getScheduledEmails', async function (...args: never[]) {
    const found = await own.getScheduledEmails.apply(this, args), seen = new Set<string>();
    const emails = (found.emails as Loose[]).filter((mail) => { const one = `${mail.scheduledAccountId}/${mail.id}`; return !seen.has(one) && !!seen.add(one); });
    return { ...found, emails, total: Math.max(emails.length, found.total - (found.emails.length - emails.length)) };
  });

  proto.cloudGoOn = function () { return goOnWithLeft(this, own); };
}

/** Mails that were on their way when the webmail was closed. Another computer of the person may be sending one at this moment, so only
 *  those that are older than any sending takes. */
async function goOnWithLeft(client: Loose, own: Loose): Promise<void> {
  if (!await fileLimits().catch(() => null)) return;
  await alone(async () => {
    // The person's own mailbox and every other one they may send from: a mail begun in a group mailbox is left there.
    const mine = own.getAccountId.call(client) as string;
    for (const account of new Set([mine, ...own.getSubmissionAccountIds.call(client) as string[]]))
      await goOnIn(client, own, account, account === mine).catch(() => undefined);
  }, false);
}

/** An unsent mail that is not needed any more: to Trash, because our mail server destroys none (register WEBMAIL-4). */
const retire = async (client: Loose, own: Loose, id: string, account: string): Promise<void> => {
  try { await own.request.call(client, [await client.retireDraftCall(account, id, '0')]); } catch { /* it stays in the drafts */ }
};

async function goOnIn(client: Loose, own: Loose, account: string, first: boolean): Promise<void> {
  const boxes = await own.getMailboxes.call(client, ...(first ? [] : [account])) as { id: string; role?: string }[];
  const drafts = boxes.find((box) => box.role === 'drafts'), sent = boxes.find((box) => box.role === 'sent');
  if (!drafts || !sent) return;
  const names = [`header:${SENDING_HEADER}:asText`, 'id', 'from', 'subject', 'receivedAt'];
  const answer = await own.request.call(client, [
    ['Email/query', { accountId: account, filter: { inMailbox: drafts.id }, sort: [{ property: 'receivedAt', isAscending: false }], limit: 200 }, '0'],
    ['Email/get', { accountId: account, '#ids': { resultOf: '0', name: 'Email/query', path: '/ids' }, properties: names }, '1'],
  ]);
  const list = (answer.methodResponses?.find(([name]: [string]) => name === 'Email/get')?.[1]?.list ?? []) as Loose[];
  for (const mail of list) {
    const reference = String(mail[names[0]] ?? '').trim();
    if (!reference || Date.now() - Date.parse(mail.receivedAt) < 15 * 60000) continue;
    const from = mail.from?.[0]?.email as string;
    const identities = (await own.request.call(client, [['Identity/get', { accountId: account }, '0']])).methodResponses?.[0]?.[1]?.list as { id: string; email: string }[] | undefined;
    const identity = identities?.find((one) => one.email.toLowerCase() === from?.toLowerCase());
    if (!identity) continue;
    const end = await goOn(roadOf(client, own), { emailId: mail.id, accountId: account, submissions: own.getSubmissionAccountId.call(client, account), reference, from, identityId: identity.id,
      subject: mail.subject ?? '', sent: { mailboxIds: { [sent.id]: true }, 'keywords/$draft': null } });
    const written = kept()[reference];      // the person's own draft it was made from
    if (end === 'none' && written) await retire(client, own, mail.id, account);
    if (end && end !== 'none') {
      if (written) await retire(client, own, written, account);
      if (end.missing.length) toast.warning(TEXTS.missed(end.missing.join(', ')), { message: mail.subject ?? '', duration: 15000 });
    }
    if (end) keep((all) => { delete all[reference]; });
  }
}
