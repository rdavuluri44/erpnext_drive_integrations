'use client';
import { useEffect, useRef, useState } from 'react';
import { DESK } from '@/lib/cloud-session';
import { deskFor } from '@/lib/cloud-mail-files';
import { mayGo, type Choice, type Said } from '@/lib/cloud-inside-mail';
import { registerPreSendCheck } from '@/lib/outgoing/send-pipeline';

// P17 (owner, 29 December 2026): a new mail only to colleagues. "Restrict" shows why it does not go, "Allow with a warning" a red banner.
// Only inside the Desk; on the webmail's own address the mail server's filter decides alone. lib/cloud-inside-mail.ts has the rule.
export function CloudInsideMail() {
  const [shown, setShown] = useState<{ said: Said; answer: (choice: Choice) => void } | null>(null);
  const first = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (window.self === window.top) return;
    return registerPreSendCheck('cloud-inside-mail', 5, (mail) => mayGo(deskFor(window, DESK), mail,
      (said) => new Promise<Choice>((answer) => setShown({ said, answer }))));
  }, []);
  useEffect(() => { if (shown) first.current?.focus(); }, [shown]);
  if (!shown) return null;
  const warn = shown.said.verdict === 'warn';
  const close = (choice: Choice) => { shown.answer(choice); setShown(null); };
  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-black/40 p-4"
      onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); close('close'); } }}>
      <div role="alertdialog" aria-modal="true" aria-describedby="cloud-inside-mail-text" data-testid="cloud-inside-mail"
        className={warn ? 'w-full max-w-2xl rounded-lg bg-red-700 p-8 text-white shadow-lg' : 'w-full max-w-sm rounded-lg border border-border bg-background p-5 text-foreground shadow-lg'}>
        <p id="cloud-inside-mail-text" className={warn ? 'text-2xl font-semibold' : 'text-sm'}>{shown.said.message}</p>
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" onClick={() => close(warn ? 'send' : 'close')}
            className={warn ? 'min-h-[40px] rounded-md border border-white px-4 text-sm' : 'min-h-[40px] rounded-md border border-border px-4 text-sm hover:bg-muted'}>{warn ? 'Ignore' : 'Cancel'}</button>
          <button type="button" ref={first} onClick={() => close('chat')}
            className={warn ? 'min-h-[40px] rounded-md bg-white px-4 text-sm font-medium text-red-800' : 'min-h-[40px] rounded-md bg-primary px-4 text-sm text-primary-foreground hover:bg-primary/90'}>Take me to Chat</button>
        </div>
      </div>
    </div>
  );
}
