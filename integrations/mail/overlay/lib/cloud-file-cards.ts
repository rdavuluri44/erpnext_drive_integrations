// P182: a file of ours in a mail as a card with a small picture (docs/guides/files-and-links.md, section 7, "File cards"). The mail
// itself holds a plain link. The Desk asks the business system what the reader may see; nothing is stored in the browser.
import { Refusal, type Desk } from '@/lib/cloud-mail-files';

export interface CardMail {
  subject?: string; inReplyTo?: string[] | string | null;
  textBody?: { partId?: string }[]; htmlBody?: { partId?: string }[]; bodyValues?: Record<string, { value: string }>;
}
export interface Link { id: string; href: string; name: string }
export interface Card { id: string; may_open: boolean; again: boolean; message?: string; file?: string; name?: string; size?: number; type?: string; kind?: string; picture?: boolean }

const MOST = 50, TRIES = 8;
const ID = /\/received-file\?id=([A-Za-z0-9_-]{43})(?![A-Za-z0-9_-])/;

/** The files a mail brings. Only links to our own Desk. In an answer the quoted part stays out: those files stand in the older mail. */
export function linksOf(mail: CardMail, desk: string): Link[] {
  const found = new Map<string, Link>(), value = (parts?: { partId?: string }[]) => (parts ?? []).map((p) => mail.bodyValues?.[p.partId ?? '']?.value ?? '');
  const add = (href: string, name: string) => {
    const id = href.startsWith(`${desk}/received-file?id=`) ? ID.exec(href)?.[1] : undefined;
    if (id && !found.has(id) && found.size < MOST) found.set(id, { id, href: `${desk}/received-file?id=${id}`, name });
  };
  const answer = !!mail.inReplyTo?.length;
  for (const html of value(mail.htmlBody)) {
    if (!html.includes('/received-file?id=')) continue;
    for (const link of new DOMParser().parseFromString(html, 'text/html').querySelectorAll<HTMLAnchorElement>('a[href]')) {
      if (!(answer && link.closest('blockquote,[data-quoted-html]'))) add(link.getAttribute('href') ?? '', link.textContent?.trim() || 'File');
    }
  }
  // A mail without a page: the address stands under or beside the file's name.
  if (!found.size) for (const line of value(mail.textBody).join('\n').split(/\r?\n/)) if (!(answer && line.startsWith('>'))) for (const href of line.match(/https:\/\/[^\s<>"]+/g) ?? []) add(href, 'File');
  return [...found.values()];
}

/** The cards, once for each file. An id the business system does not know gets none: the link was not ours. */
export async function cardsFor(desk: Desk, links: Link[]): Promise<Card[]> {
  const said = await desk.call<{ cards: (Card & { code?: string })[] }>('cards', { files: links.map((one) => `mail:${one.id}`) });
  return said.cards.filter((one) => one.code !== 'link_not_found').map((one) => ({ ...one, id: one.id.slice('mail:'.length) }));
}

/** Pictures one after the other, so a mail with many files does not hold up the server. `null`: there is none, the icon stays. */
export function pictures(desk: Desk, sleep = (ms: number) => new Promise<void>((done) => setTimeout(done, ms))) {
  const have = new Map<string, Promise<Blob | null>>();       // the same file twice is asked for once
  let last: Promise<unknown> = Promise.resolve(), ended = false;
  const ask = async (id: string): Promise<Blob | null> => {
    for (let tries = 0; tries < TRIES && !ended; tries++) {
      try { return await desk.call<Blob>('picture', { id: `mail:${id}` }, { wait: 60000 }); } catch (error) {
        if (!(error instanceof Refusal) || error.code !== 'busy') return null;
        await sleep(Math.min(Math.max(error.wait || 3, 1), 30) * 1000);
      }
    }
    return null;
  };
  return {
    of(card: Card): Promise<Blob | null> {
      const key = card.file ?? card.id;
      let made = have.get(key);
      if (!made) { made = last.then(() => (ended ? null : ask(card.id))); last = made.catch(() => null); have.set(key, made); }
      return made;
    },
    end() { ended = true; have.clear(); },
  };
}
