// P397: a file link in a mail becomes a request to its sender to upload the file to us. The webmail cannot reach the
// business system itself; it asks the Desk that frames it, and the Desk calls `file_links.file_requests.state` and `ask`.
// Nothing here opens or fetches a link. docs/guides/file-requests.md has the messages.

/** What the business system answers about a mail. */
export type FileState = 'not_a_file_link' | 'not_asked' | 'asked' | 'received' | 'ended';
export type AskState = 'not_a_file_link' | 'asked' | 'asked_before' | 'confirm';

export interface FileRequestDesk {
  state(messageId: string): Promise<FileState | null>;
  ask(messageId: string, host: string, confirmed: boolean): Promise<AskState | null>;
}

/** The part of a window this file uses, so it can be tried without a browser. */
export interface DeskWindow {
  parent: { postMessage(message: unknown, origin: string): void };
  addEventListener(type: 'message', listener: (event: MessageEvent) => void): void;
  removeEventListener(type: 'message', listener: (event: MessageEvent) => void): void;
}

const STATES = ['not_a_file_link', 'not_asked', 'asked', 'received', 'ended', 'asked_before', 'confirm'];
let last = 0;

/** null: the Desk did not answer in time or could not; the caller then behaves as without this feature. */
function call(win: DeskWindow, desk: string, message: Record<string, unknown>, wait: number): Promise<string | null> {
  return new Promise((resolve) => {
    const id = `file-request-${Date.now()}-${++last}`;
    const done = (state: string | null) => { clearTimeout(timer); win.removeEventListener('message', heard); resolve(state); };
    const heard = (event: MessageEvent) => {
      const data = event.data;
      if (event.origin !== desk || event.source !== (win.parent as unknown) || data?.source !== 'cloud-desk'
        || data.type !== 'file-request' || data.id !== id) return;
      done(STATES.includes(data.state) ? data.state : null);
    };
    const timer = setTimeout(() => done(null), wait);
    win.addEventListener('message', heard);
    win.parent.postMessage({ source: 'cloud-session', type: 'file-request', id, ...message }, desk);
  });
}

export function deskFor(win: DeskWindow, desk: string, wait = 8000): FileRequestDesk {
  return {
    state: (messageId) => call(win, desk, { call: 'state', message_id: messageId }, wait) as Promise<FileState | null>,
    ask: (messageId, host, confirmed) =>
      call(win, desk, { call: 'ask', message_id: messageId, host, confirmed }, wait) as Promise<AskState | null>,
  };
}

/**
 * A person clicked a link in this mail. 'open': an ordinary link, open it. 'asked': the sender has been asked. 'cancel':
 * the person said no. `question` shows "Ask them to upload the file to us?" and answers yes or no.
 */
export async function clicked(desk: FileRequestDesk, messageId: string, href: string,
  question: () => Promise<boolean>): Promise<'open' | 'asked' | 'cancel'> {
  let host = '';
  try { host = new URL(href).hostname; } catch { return 'open'; }
  if (!host) return 'open';
  let answer = await desk.ask(messageId, host, false);
  if (answer === 'confirm') {
    if (!await question()) return 'cancel';
    answer = await desk.ask(messageId, host, true);
    if (answer !== 'asked' && answer !== 'asked_before') return 'cancel';
  }
  return answer === 'asked' || answer === 'asked_before' ? 'asked' : 'open';
}
