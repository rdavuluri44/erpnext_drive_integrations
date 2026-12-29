// P182: the files of a mail as cards (overlay/lib/cloud-file-cards.ts and components/cloud-file-cards.tsx), in the prepared webmail.
import { act, cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { CloudFileCards } from '@/components/cloud-file-cards';
import { linksOf, pictures } from '@/lib/cloud-file-cards';
import { Refusal, type Desk } from '@/lib/cloud-mail-files';
import { DESK } from '@/lib/cloud-session';

type Loose = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
const id = (letter: string) => letter.repeat(43), link = (letter: string, name: string) => `<a href="${DESK}/received-file?id=${id(letter)}">${name}</a> (3 KB)`;
const page = (html: string, more = {}) => ({ id: 'm1', htmlBody: [{ partId: '1' }], bodyValues: { 1: { value: html } }, ...more });

it('takes only links to our own Desk, each once, and not the quoted ones of an answer', () => {
  const html = `${link('a', 'Plan.pdf')}${link('a', 'Plan.pdf')}<a href="https://evil.example/received-file?id=${id('b')}">x</a><blockquote>${link('c', 'Old.pdf')}</blockquote>`;
  expect(linksOf(page(html), DESK).map((one) => one.name)).toEqual(['Plan.pdf', 'Old.pdf']);
  expect(linksOf(page(html, { inReplyTo: ['x@y'] }), DESK).map((one) => one.name)).toEqual(['Plan.pdf']);
  const plain = { textBody: [{ partId: '1' }], bodyValues: { 1: { value: `Plan.pdf (3 KB)\n${DESK}/received-file?id=${id('a')}\n> ${DESK}/received-file?id=${id('b')}` } } };
  expect(linksOf({ ...plain, inReplyTo: ['x@y'] }, DESK).map((one) => one.id)).toEqual([id('a')]);
});

it('asks for one picture after the other, waits while the server is busy, and stops when the mail is left', async () => {
  let now = 0, most = 0, busy = 2;
  const asked: string[] = [], waited: number[] = [];
  const desk = { call: async (_: string, args: Loose) => {
    asked.push(args.id); most = Math.max(most, ++now); await Promise.resolve(); now--;
    if (args.id.endsWith('a') && busy) { busy--; throw new Refusal('busy', '', [], 4); }
    if (args.id.endsWith('b')) throw new Refusal('no_picture', '');
    return new Blob(['p']);
  } } as unknown as Desk;
  const made = pictures(desk, async (ms) => { waited.push(ms); });
  const card = (name: string, file = name) => ({ id: name, file, may_open: true, again: false });
  const [a, b, c, twin] = await Promise.all([card('a'), card('b'), card('c'), card('d', 'c')].map((one) => made.of(one)));
  expect([!!a, b, !!c, twin === c]).toEqual([true, null, true, true]);
  expect(asked).toEqual(['mail:a', 'mail:a', 'mail:a', 'mail:b', 'mail:c']);
  expect([waited, most]).toEqual([[4000, 4000], 1]);
  made.end();
  expect(await made.of(card('e'))).toBeNull();
});

let asked: [string, Loose][], cards: Loose[], see: () => void;
beforeEach(() => {
  asked = [];
  const desk = { postMessage: (m: Loose) => {
    asked.push([m.call, m.args]);
    const answer = m.call === 'cards' ? { cards } : new Blob(['p'], { type: 'image/jpeg' });
    queueMicrotask(() => window.dispatchEvent(new MessageEvent('message', { origin: DESK, data: { source: 'cloud-desk', type: 'mail-files', id: m.id, ok: true, answer } })));
  } };
  vi.stubGlobal('parent', desk); vi.stubGlobal('top', desk);
  const heard = window.addEventListener.bind(window);
  vi.spyOn(window, 'addEventListener').mockImplementation(((type: string, listener: (e: MessageEvent) => void, ...more: never[]) =>
    heard(type, type === 'message' ? ((e: MessageEvent) => { Object.defineProperty(e, 'source', { value: desk, configurable: true }); listener(e); }) as never : listener as never, ...more)) as never);
  const seen: (() => void)[] = [];
  see = () => seen.forEach((one) => one());
  vi.stubGlobal('IntersectionObserver', class { constructor(tell: (all: Loose[]) => void) { seen.push(() => tell([{ isIntersecting: true }])); } observe() {} disconnect() {} });
  URL.createObjectURL = vi.fn(() => 'blob:one'); URL.revokeObjectURL = vi.fn();
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

it('shows a card for each file, fetches a picture only when it is seen, and lets it go with the mail', async () => {
  cards = [{ id: `mail:${id('a')}`, may_open: true, again: false, file: 'n1', name: 'Plan.pdf', size: 2048, type: 'application/pdf', picture: true },
    { id: `mail:${id('b')}`, may_open: false, again: false, code: 'no_access', message: 'You do not have access to this file.' },
    { id: `mail:${id('c')}`, may_open: false, again: false, code: 'link_not_found', message: 'x' }];
  const shown = render(<CloudFileCards email={page(link('a', 'Plan.pdf') + link('b', 'Pay.pdf') + link('c', 'Odd.pdf'))} />);
  expect(await screen.findAllByTestId('cloud-file-card')).toHaveLength(2);
  expect(shown.container.querySelectorAll('a')).toHaveLength(1);
  expect(shown.container.querySelector('a')!.getAttribute('href')).toBe(`${DESK}/received-file?id=${id('a')}`);
  expect(shown.container.textContent).toContain('Pay.pdf');
  expect(shown.container.textContent).toContain('You do not have access to this file.');
  expect(asked.map(([call]) => call)).toEqual(['cards']);
  await act(async () => { see(); await new Promise((done) => setTimeout(done, 20)); });
  expect(asked.at(-1)).toEqual(['picture', { id: `mail:${id('a')}` }]);
  expect(shown.container.querySelector('img')!.getAttribute('src')).toBe('blob:one');
  shown.unmount();
  expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:one');
});

it('shows nothing for a mail marked as phishing, or outside the Desk', () => {
  cards = [];
  expect(render(<CloudFileCards email={page(link('a', 'Plan.pdf'))} off />).container.innerHTML).toBe('');
  vi.stubGlobal('top', window); vi.stubGlobal('self', window);
  expect(render(<CloudFileCards email={page(link('a', 'Plan.pdf'))} />).container.innerHTML).toBe('');
  expect(asked).toEqual([]);
});
