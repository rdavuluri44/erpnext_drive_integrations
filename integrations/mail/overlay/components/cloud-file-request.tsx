'use client';
import { useEffect, useRef, useState } from 'react';
import { DESK } from '@/lib/cloud-session';
import { clicked, deskFor, type FileState } from '@/lib/cloud-file-request';
import { uiHooks } from '@/lib/plugin-hooks';
import type { ExternalLinkContext } from '@/lib/plugin-types';

// P397 (texts: the owner, 26 December 2026): beside a mail with a link to a file-sharing service, whether its sender was
// asked to upload the file to us; a click on such a link asks instead of opening it. Only inside the Desk; every other
// link opens as always. The state and the asking are in lib/cloud-file-request.ts.
const ASKED = 'We asked the sender to upload the file to us.';
const UNKNOWN = 'You have not written to this sender before. Ask them to upload the file to us?';

type Shown = { kind: 'asked' } | { kind: 'question'; answer: (yes: boolean) => void } | null;

export function CloudFileRequest({ emailId, messageId }: { emailId?: string; messageId?: string | string[] }) {
  const id = Array.isArray(messageId) ? messageId[0] : messageId;
  const [seen, setSeen] = useState<{ id: string; state: FileState } | null>(null);
  const [shown, setShown] = useState<Shown>(null);
  const first = useRef<HTMLButtonElement>(null);
  const state = seen && seen.id === id ? seen.state : null;

  useEffect(() => {
    if (!id || window.self === window.top) return;
    let gone = false;
    void deskFor(window, DESK).state(id).then((answer) => { if (!gone && answer) setSeen({ id, state: answer }); });
    return () => { gone = true; };
  }, [id]);

  // Upstream's own hook for a click on an outside link, in every way a mail is shown. It is taken only while a mail with
  // a file link is open.
  const ours = !!state && state !== 'not_a_file_link';
  useEffect(() => {
    if (!ours || !id || !emailId) return;
    const hook = uiHooks.onBeforeExternalLink.register('cloud-file-request', async (ctx: ExternalLinkContext) => {
      if (ctx.emailId !== emailId) return undefined;
      const outcome = await clicked(deskFor(window, DESK), id, ctx.href,
        () => new Promise<boolean>((answer) => setShown({ kind: 'question', answer })));
      if (outcome === 'open') return undefined;
      if (outcome === 'asked') {
        setSeen((old) => (old && (old.state === 'received' || old.state === 'ended') ? old : { id, state: 'asked' }));
        setShown({ kind: 'asked' });
      }
      return false;
    });
    return () => hook.dispose();
  }, [ours, id, emailId]);

  useEffect(() => { if (shown) first.current?.focus(); }, [shown]);

  if (!ours) return null;
  const close = (yes: boolean) => { if (shown?.kind === 'question') shown.answer(yes); setShown(null); };
  return (
    <>
      {state !== 'not_asked' && (
        <div role="note" data-testid="cloud-file-request" className="border-b border-border bg-muted/50 px-4 py-2 text-sm text-foreground">{ASKED}</div>
      )}
      {shown && (
        <div className="fixed inset-0 z-[100] flex items-center justify-center bg-black/40 p-4"
          onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); close(false); } }}>
          <div role="alertdialog" aria-modal="true" aria-describedby="cloud-file-request-text"
            className="w-full max-w-sm rounded-lg border border-border bg-background p-5 text-foreground shadow-lg">
            <p id="cloud-file-request-text" className="text-sm">{shown.kind === 'question' ? UNKNOWN : ASKED}</p>
            <div className="mt-4 flex justify-end gap-2">
              {shown.kind === 'question' && (
                <button type="button" onClick={() => close(false)} className="min-h-[40px] rounded-md border border-border px-4 text-sm hover:bg-muted">Cancel</button>
              )}
              <button type="button" ref={first} onClick={() => close(true)} className="min-h-[40px] rounded-md bg-primary px-4 text-sm text-primary-foreground hover:bg-primary/90">{shown.kind === 'question' ? 'Ask' : 'OK'}</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
