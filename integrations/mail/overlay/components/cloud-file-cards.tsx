'use client';
import { useEffect, useMemo, useRef, useState } from 'react';
import { attachmentIcon } from '@/components/email/attachment-chips';
import { cardsFor, linksOf, pictures, type Card, type CardMail, type Link } from '@/lib/cloud-file-cards';
import { deskFor } from '@/lib/cloud-mail-files';
import { DESK } from '@/lib/cloud-session';
import { cn, formatFileSize } from '@/lib/utils';

// P182: the files of a mail as cards, only inside the Desk; elsewhere the plain links in the mail do the same. A tap opens the
// very address that stands in the mail, so the same rule and the same record hold. The words of a refusal come from the business system.
const AGAIN_MS = 60000, AGAIN_MOST = 5;
type Pictures = ReturnType<typeof pictures>;

export function CloudFileCards({ email, off }: { email?: (CardMail & { id: string }) | null; off?: boolean }) {
  const links = useMemo(() => (email && !off && typeof window !== 'undefined' && window.self !== window.top ? linksOf(email, DESK) : []), [email, off]);
  const key = links.map((one) => one.id).join();
  // A new mail starts afresh, and what was shown is gone.
  return links.length ? <Row key={key} links={links} /> : null;
}

function Row({ links }: { links: Link[] }) {
  const [cards, setCards] = useState<Card[]>([]);
  const [drawn, setDrawn] = useState<Pictures | null>(null);
  const first = useRef(links);

  useEffect(() => {
    const desk = deskFor(window, DESK), made = pictures(desk);
    let gone = false, timer: ReturnType<typeof setTimeout> | undefined;
    setDrawn(made);
    const look = async (left: number) => {
      let again = true;
      try {
        const found = await cardsFor(desk, first.current);
        if (gone) return;
        setCards(found);
        again = found.some((one) => one.again);
      } catch { /* the links in the mail are still there */ }
      if (again && left && !gone) timer = setTimeout(() => void look(left - 1), AGAIN_MS);
    };
    void look(AGAIN_MOST);
    return () => { gone = true; clearTimeout(timer); made.end(); };
  }, []);

  if (!cards.length) return null;
  return (
    <div data-testid="cloud-file-cards" className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,15rem),1fr))] gap-2 px-4 py-2">
      {cards.map((card) => <Tile key={card.id} card={card} link={first.current.find((one) => one.id === card.id)!} drawn={drawn} />)}
    </div>
  );
}

function Tile({ card, link, drawn }: { card: Card; link: Link; drawn: Pictures | null }) {
  const place = useRef<HTMLDivElement>(null);
  const [url, setUrl] = useState<string | null>(null);
  const wanted = card.may_open && !!card.picture;

  // Fetched only when the card comes on the screen, kept in memory only, and gone with the card.
  useEffect(() => {
    if (!wanted || !drawn || !place.current) return;
    let gone = false, made: string | null = null;
    const seen = new IntersectionObserver((all) => {
      if (!all.some((one) => one.isIntersecting)) return;
      seen.disconnect();
      void drawn.of(card).then((blob) => { if (blob && !gone) setUrl(made = URL.createObjectURL(blob)); });
    });
    seen.observe(place.current);
    return () => { gone = true; seen.disconnect(); if (made) URL.revokeObjectURL(made); setUrl(null); };
    // The card's own fields do not change while it is shown.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wanted, drawn, card.id]);

  const name = card.name || link.name, { icon: Icon, className } = attachmentIcon(card.type, name);
  const inner = (
    <>
      {url ? <img src={url} alt="" className="h-10 w-10 shrink-0 rounded-md bg-muted object-cover" />
        : <span aria-hidden="true" className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-muted"><Icon className={cn('h-5 w-5', className)} /></span>}
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="truncate text-sm text-foreground" dir="auto">{name}</span>
        <span className="text-xs text-muted-foreground">{card.may_open ? <bdi>{formatFileSize(card.size ?? 0)}</bdi> : card.message}</span>
      </span>
    </>
  );
  const look = 'flex min-h-14 min-w-0 items-center gap-2.5 rounded-lg border border-border bg-card px-2 py-1';
  return (
    <div ref={place} data-testid="cloud-file-card">
      {card.may_open
        ? <a href={link.href} target="_blank" rel="noopener noreferrer" title={name} className={cn(look, 'transition-colors hover:bg-muted/50')}>{inner}</a>
        : <div className={cn(look, 'opacity-80')}>{inner}</div>}
    </div>
  );
}
