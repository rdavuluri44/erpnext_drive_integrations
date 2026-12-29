// P182: our wrapper (overlay/lib/cloud-mail-client.ts) around upstream's own, unchanged JMAP client. `.github/workflows/webmail.yml`
// copies this file into the prepared webmail and runs it there with upstream's test runner.
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { JMAPClient } from '@/lib/jmap/client';
import type { IJMAPClient } from '@/lib/jmap/client-interface';

type Loose = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
const ANNA = 'anna@out.example', BEN = 'ben@out.example', OWN = 'us@example.com', DESK = 'https://erp.example.com';
const LIMITS = { on: true, file_mb: 100, files: 20, recipients: 20, refused_types: [], picture_kb: 300 };
const PLAN = { blobId: 'cloud-file:f1', name: 'Plan.pdf', type: 'application/pdf', size: 9 };
let asked: [string, Loose][], sets: Loose[], handed: Loose[], ends: string[], limits: Loose, client: Loose, said: Loose, refused: Record<string, string>, left: Loose[], from: string[], deny = '';

beforeEach(async () => {
  vi.resetModules();
  asked = []; sets = []; handed = []; ends = []; limits = LIMITS; said = { state: 'ended', hand_overs: [] }; refused = {}; left = []; from = [];
  // The Desk: another window, which answers what the page sends it.
  const desk = { postMessage: (m: Loose) => {
    asked.push([m.call, m.args]);
    const answer = ({ limits, sending: said, outcome: { code: 'done' }, open: new Blob(['the file']), upload: { file: 'f9', name: 'x', size: 3, ready: true, needs_code: false },
      prepare: { reference: 'ref', text: 'Plan.pdf (1 KB)', html: '<div data-mail-files="ref"><p>Plan.pdf (1 KB)</p></div>', hand_overs: [{ recipients: [ANNA] }, { recipients: [BEN] }], hold_seconds: 30 } } as Loose)[m.call];
    queueMicrotask(() => window.dispatchEvent(Object.assign(new MessageEvent('message', { origin: DESK, data: { source: 'cloud-desk', type: 'mail-files', id: m.id, ...(refused[m.call] ? { ok: false, code: refused[m.call], message: '' } : { ok: true, answer }) } }), {})));
  } };
  vi.stubGlobal('parent', desk); vi.stubGlobal('top', desk);
  const heard = window.addEventListener.bind(window);
  vi.spyOn(window, 'addEventListener').mockImplementation(((type: string, listener: (e: MessageEvent) => void, ...more: never[]) =>
    heard(type, type === 'message' ? ((e: MessageEvent) => { Object.defineProperty(e, 'source', { value: desk, configurable: true }); listener(e); }) as never : listener as never, ...more)) as never);
  const { JMAPClient: Client } = await import('@/lib/jmap/client');
  const { useAuthStore } = await import('@/stores/auth-store');
  useAuthStore.setState({ isLoading: true });       // what every sign-in does first: it brings our part in
  client = Client.withBearer('https://mail.example.test', 'token', OWN) as unknown as Loose;
  client.accountId = 'a';
  Object.defineProperty(client, 'request', { configurable: true, writable: true, value: undefined });
  delete client.request;
  // The mail server, below `request`: one answer for each call.
  vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
    const calls = (JSON.parse(String(init?.body)) as Loose).methodCalls as [string, Loose, string][];
    const methodResponses = calls.map(([name, args, id]) => {
      if (name === 'Mailbox/get') return [name, { list: [{ id: 'd', role: 'drafts' }, { id: 's', role: 'sent' }, { id: 't', role: 'trash' }] }, id];
      if (name === 'Mailbox/query') return [name, { ids: args.filter?.role === 'trash' ? ['t'] : [] }, id];
      if (name === 'Identity/get') return [name, { list: [{ id: 'i', email: OWN, name: 'Us' }] }, id];
      if (name === 'Email/set') {
        if (args.create) { sets.push(...Object.values(args.create) as Loose[]); return [name, { created: Object.fromEntries(Object.keys(args.create).map((k) => [k, { id: `m${sets.length}`, blobId: 'b' }])) }, id]; }
        ends.push(...Object.keys(args.update ?? {}).map((k) => `update ${k}`), ...(args.destroy ?? []).map((k: string) => `destroy ${k}`));
        return [name, { updated: Object.fromEntries(Object.keys(args.update ?? {}).map((k) => [k, null])), destroyed: args.destroy }, id];
      }
      if (name === 'EmailSubmission/set') {
        if (args.create && deny) return [name, { notCreated: Object.fromEntries(Object.keys(args.create).map((k) => [k, { type: 'forbiddenToSend', description: deny }])) }, id];
        if (args.create) { from.push(args.accountId); handed.push(...Object.values(args.create) as Loose[]); return [name, { created: { 1: { id: `s${handed.length}`, sendAt: '2026-12-29T10:00:00Z' } } }, id]; }
        ends.push(...Object.keys(args.update ?? {}).map((k) => `cancel ${k}`), ...(args.destroy ?? []).map((k: string) => `drop ${k}`));
        return [name, { updated: Object.fromEntries(Object.keys(args.update ?? {}).map((k) => [k, null])), destroyed: args.destroy }, id];
      }
      if (name === 'EmailSubmission/get') return [name, { list: [{ id: 's1', emailId: 'm1', undoStatus: 'pending', deliveryStatus: {} }] }, id];
      if (name === 'EmailSubmission/query') return [name, { ids: ['s1', 's2'] }, id];
      if (name === 'Email/get') return [name, { list: args.accountId === 'g' && left.length ? left : [{ id: 'm1', keywords: { $draft: true }, headers: [{ name: 'X-Cloud-Files', value: 'ref' }], 'header:X-Cloud-Files:asText': 'ref' }] }, id];
      return [name, { list: [], ids: [] }, id];
    });
    return new Response(JSON.stringify({ methodResponses, sessionState: 's' }), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }));
  client.apiUrl = 'https://mail.example.test/jmap';
});
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });
const send = (files?: Loose[], html = '<p>Hi</p>', until?: string) => client.sendEmail([ANNA], 'S', 'Hi', [], [BEN], 'i', OWN, 'draft1', 'Us', html, files, undefined, undefined, until);

it('wraps the real client, whose methods are all there', () => {
  expect(JMAPClient).toBeTypeOf('function');
  expect(client.cloudMailFiles).toBe(true);
});

it('sends a mail with a file once to each recipient, with no attachment in it', async () => {
  const sent = await send([PLAN]);
  expect(sets).toHaveLength(1);
  expect(sets[0].attachments).toBeUndefined();
  expect(sets[0]['header:X-Cloud-Files:asText']).toBe('ref');
  expect(JSON.stringify(sets[0].bodyValues)).toContain('data-mail-files');
  expect(handed.map((one) => one.envelope.rcptTo.map((r: Loose) => r.email))).toEqual([[ANNA], [BEN]]);
  expect(handed.every((one) => one.envelope.mailFrom.parameters.HOLDFOR === '30')).toBe(true);
  expect(sent.emailId).toBe('m1');
  expect(ends).toContain('update m1');
  expect(ends.filter((one) => one.startsWith('drop'))).toEqual([]);
  expect(asked.filter(([call]) => call === 'outcome').map(([, args]) => args.result)).toEqual(['sent']);
});

it('leaves a mail without files to upstream, and says that its links were looked at', async () => {
  await send();
  expect(handed).toHaveLength(1);
  expect(sets[0]['header:X-Cloud-Inside-Links:asText']).toBe('checked');
  expect(asked.map(([call]) => call)).not.toContain('prepare');
});

it('sends a mail without files also when the Desk is silent', async () => {
  vi.stubGlobal('parent', { postMessage: () => undefined });
  await send();
  expect(handed).toHaveLength(1);
});

it('turns a file that came another way into a link', async () => {
  client.fetchBlob = undefined; delete client.fetchBlob;
  client.downloadUrl = 'https://mail.example.test/d/{accountId}/{blobId}/{name}?accept={type}';
  const answer = globalThis.fetch;
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => (String(url).includes('/d/') ? new Response('abc') : answer(url, init))));
  await send([{ blobId: 'real', name: 'old.pdf', type: 'application/pdf', size: 3 }]);
  expect(asked.find(([call]) => call === 'prepare')?.[1].files).toEqual(['f9']);
  expect(sets[0].attachments).toBeUndefined();
});

it('shows a link pasted into the text as a file that goes along, but not one in a quoted part', async () => {
  const link = (id: string) => `<a href="${DESK}/received-file?id=${id.repeat(43)}">Old.pdf</a> (3 KB)`;
  await send(undefined, `<p>${link('a')}</p><blockquote>${link('b')}</blockquote>`);
  expect(asked.find(([call]) => call === 'prepare')?.[1].inside_links).toEqual([`/received-file?id=${'a'.repeat(43)}`]);
});

it('sends as before while files in mails are switched off', async () => {
  limits = { on: false };
  await send([{ blobId: 'real', name: 'a.pdf', type: 'application/pdf', size: 3 }]);
  expect(sets[0].attachments).toHaveLength(1);
  await expect(send([PLAN])).rejects.toThrow();
  expect(handed).toHaveLength(1);
});

it('keeps the names of the files in a draft', async () => {
  await client.createDraft([ANNA], 'S', 'Hi', [], [], 'i', OWN, undefined, [PLAN], 'Us', '<p>Hi</p>');
  expect(sets[0].attachments).toBeUndefined();
  expect(sets[0]['header:X-Cloud-Draft-Files:asText']).toMatch(/^[A-Za-z0-9_-]+$/);
});

it('takes a mail back from everybody', async () => {
  await client.cancelEmailSubmission('s1', 'a');
  expect(ends.filter((one) => one.startsWith('cancel'))).toEqual(['cancel s1', 'cancel s2']);
  expect(asked.filter(([call]) => call === 'outcome').map(([, args]) => args.result)).toEqual(['not_sent']);
});

it('sends no file at all without the Desk, and none while the Desk is silent: neither whole nor as a link', async () => {
  const old = { blobId: 'real', name: 'old.pdf', type: 'application/pdf', size: 3 };      // forwarded, or in a draft of before
  vi.stubGlobal('top', window.self);         // a window of its own
  await expect(send([old])).rejects.toThrow('This file cannot be attached now');
  await expect(send([PLAN])).rejects.toThrow();
  const { uploadAttachment } = await import('@/lib/cloud-mail-client');
  await expect(uploadAttachment({ uploadBlob: async () => ({ blobId: 'whole' }) }, new File(['x'], 'a.pdf'))).rejects.toThrow();
  vi.stubGlobal('top', { postMessage: () => undefined }); vi.stubGlobal('parent', { postMessage: () => undefined });
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  const silent = expect(send([old])).rejects.toThrow('This file cannot be attached now');
  await vi.advanceTimersByTimeAsync(31000); await silent;
  vi.useRealTimers();
  expect([sets, handed]).toEqual([[], []]);
});

it('offers no window of its own', async () => {
  const { composerPopoutsAvailable, popoutsAvailable } = await import('@/lib/popout/support');
  expect([composerPopoutsAvailable(), popoutsAvailable()]).toEqual([false, false]);
});

it('drops no file silently while files in mails are switched off', async () => {
  limits = { on: false };
  await expect(send([{ ...PLAN, blobId: 'cloud-inside:' + 'q'.repeat(43) }])).rejects.toThrow();
  expect(handed).toEqual([]);
});

it('opens a mail on its way only when the business system says that nobody has it', async () => {
  refused = { sending: 'no_answer' };
  await expect(client.getEmail('m1')).rejects.toThrow('This mail cannot be opened now');
  refused = {}; said = { state: 'open', hand_overs: [{ recipients: [ANNA], state: 'sent' }] };
  await expect(client.getEmail('m1')).rejects.toThrow('Read only.');
  said = { state: 'open', hand_overs: [{ recipients: [ANNA], state: 'not_sent' }] };
  expect((await client.getEmail('m1')).id).toBe('m1');
});

it('finishes a mail that was begun in a group mailbox', async () => {
  const may = { accountCapabilities: { 'urn:ietf:params:jmap:submission': {} } };
  client.session = { primaryAccounts: { 'urn:ietf:params:jmap:submission': 'a' }, accounts: { a: may, g: may } };
  left = [{ id: 'm7', from: [{ email: OWN }], subject: 'S', receivedAt: '2026-12-01T10:00:00Z', 'header:X-Cloud-Files:asText': 'ref' }];
  said = { state: 'open', hold_left: 20, hand_overs: [{ recipients: [ANNA], state: 'sent' }, { recipients: [BEN], state: 'open' }] };
  await client.cloudGoOn();
  expect([from, handed.map((one) => one.envelope.rcptTo[0].email), handed.map((one) => one.envelope.mailFrom.parameters.HOLDFOR)]).toEqual([['g'], [BEN], ['20']]);
  expect(ends).toContain('update m7');
});

it('does not send a mail anew at another time when the business system says that it has left', async () => {
  refused = { outcome: 'already_sent' };
  await expect(client.rescheduleEmailSubmission('s1', 'm1', 'i', '2027-01-05T10:00:00Z', 'a')).rejects.toThrow('It is in your drafts');
  expect(handed).toEqual([]);
});

// P17: the mail server lets a forward to colleagues pass, and only our app can say that a mail is one.
const HEADER = 'header:X-Cloud-Forwarded:asText';
it('says that a mail is a forward, and never as one of its references', async () => {
  const { forwardMark, isForward, splitForward } = await import('@/lib/cloud-mail-files');
  const mark = forwardMark('<one@out.example>');
  expect([isForward([mark]), isForward(['one@out.example']), splitForward(['a@b', mark]), splitForward([forwardMark()])[0]])
    .toEqual([true, false, ['one@out.example', ['a@b']], 'yes']);
  await client.sendEmail([ANNA], 'S', 'Hi', [], [BEN], 'i', OWN, 'draft1', 'Us', '<p>Hi</p>', undefined, undefined, [mark]);
  await client.createDraft([ANNA], 'S', 'Hi', [], [], 'i', OWN, undefined, undefined, '<p>Hi</p>', undefined, undefined, [mark]);
  expect(sets.map((mail) => mail[HEADER])).toEqual(['one@out.example', 'one@out.example']);
  expect(JSON.stringify(sets)).not.toContain('cloud-forward:');
  sets.length = 0;
  await send();
  expect(HEADER in sets[0]).toBe(false);
});

it('says a refusal of a mail to colleagues in our words, without the server\'s codes, and leaves the draft', async () => {
  try {
    deny = 'Server rejected DATA: 554 5.7.1 internal-mail Write to colleagues in Chat.';
    await expect(send()).rejects.toThrow(/^Write to colleagues in Chat\.$/);
    expect([handed.length, ends]).toEqual([0, ['update m1']]);        // the copy of this try goes to Trash, the person's draft stays
    deny = 'Server rejected DATA: 554 5.7.1 something';
    await expect(send()).rejects.toThrow(/something/);
  } finally { deny = ''; }
});

const LETTER = { text: 'S\n\nHi', files: false };
const outgoing = (more: Loose = {}) => ({ surface: 'composer', mode: 'compose', fromEmail: OWN, to: [ANNA], cc: [], bcc: [], cloud: { answers: false, letter: async () => LETTER }, ...more }) as never;
it('asks before a new mail to colleagues, and what the person chooses happens', async () => {
  const { mayGo } = await import('@/lib/cloud-inside-mail');
  const calls: [string, Loose][] = []; let verdict = 'refused';
  const desk = { call: async (name: string, args: Loose) => { calls.push([name, args]); if (verdict === 'fault') throw Error('x'); return name === 'to_chat' ? {} : { verdict, message: 'm', chat_name: 'anna' }; } } as never;
  const choose = (choice: string) => vi.fn(async () => choice as never);
  for (const [said, choice, goes] of [['refused', 'close', false], ['refused', 'send', false], ['warn', 'send', true], ['warn', 'close', false], ['allowed', 'close', true], ['fault', 'close', true]] as const) {
    verdict = said;
    expect(await mayGo(desk, outgoing(), choose(choice)), `${said} ${choice}`).toBe(goes);
  }
  verdict = 'refused'; calls.length = 0;
  expect(await mayGo(desk, outgoing(), choose('chat'))).toBe(false);
  expect(calls[1]).toEqual(['to_chat', { name: 'anna', ...LETTER }]);
  calls.length = 0;       // the draft could not be saved: nobody is taken away from the text
  expect(await mayGo(desk, outgoing({ cloud: { answers: false, letter: async () => null } }), choose('chat'))).toBe(false);
  expect(calls.map(([name]) => name)).toEqual(['check_inside']);
  calls.length = 0;
  for (const more of [{ mode: 'reply' }, { surface: 'calendar' }, { cloud: { answers: true, letter: async () => LETTER } }])
    expect(await mayGo(desk, outgoing(more), choose('close'))).toBe(true);
  expect(calls).toEqual([]);
});

it('tells the Desk the login the mail server confirmed, from the real client', async () => {
  const { accountForDesk } = await import('@/lib/cloud-session');
  const { DemoJMAPClient } = await import('@/lib/demo/demo-client');
  expect(accountForDesk(client, { providerSession: true }, 1)).toBe('');          // not connected yet
  client.session = { username: 'login@example.com' };
  expect(accountForDesk(client, { providerSession: true }, 1)).toBe('login@example.com');
  const demo: IJMAPClient = new DemoJMAPClient();
  expect(accountForDesk(demo, { providerSession: true }, 1)).toBe('');
});
