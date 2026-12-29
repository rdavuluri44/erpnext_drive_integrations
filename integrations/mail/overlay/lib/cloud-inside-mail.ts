// Mail between colleagues (P17; owner, 29 December 2026). Before a new mail is sent the business system says whether one that goes only to
// our own people may go; the mail server's filter has the last word. docs/guides/mail-between-colleagues.md
import type { OutgoingContext } from '@/lib/outgoing/send-pipeline';
import type { Desk } from '@/lib/cloud-mail-files';

export interface Letter { text: string; files: boolean }
declare module '@/lib/outgoing/send-pipeline' {
  interface OutgoingContext {
    /** From our composer: whether the mail answers or sends on another one, and what is written in it, once it is in the drafts (null: it is not, and the person was told). */
    cloud?: { answers: boolean; letter: () => Promise<Letter | null> };
  }
}
export interface Said { verdict: 'allowed' | 'warn' | 'refused'; message: string; chat_name: string | null }
export type Choice = 'chat' | 'send' | 'close';

/** Whether the mail goes. No answer in three seconds, or a refusal of the question: it goes, and the mail server decides. */
export async function mayGo(desk: Desk, mail: OutgoingContext, show: (said: Said) => Promise<Choice>): Promise<boolean> {
  if (mail.surface !== 'composer' || mail.mode !== 'compose' || mail.cloud?.answers) return true;
  let said: Said;
  try {
    said = await desk.call<Said>('check_inside', { from: mail.fromEmail, to: mail.to, cc: mail.cc, bcc: mail.bcc }, { wait: 3000 });
  } catch { return true; }
  if (said?.verdict !== 'warn' && said?.verdict !== 'refused') return true;
  const choice = await show(said);
  if (choice === 'chat') {
    // The mail stays open and unsent, whatever becomes of its way to Chat.
    try {
      const letter = await mail.cloud?.letter();
      if (letter) await desk.call('to_chat', { name: said.chat_name ?? '', ...letter }, { wait: 5000 });
    } catch { /* it is still in front of the person */ }
    return false;
  }
  return choice === 'send' && said.verdict === 'warn';
}
