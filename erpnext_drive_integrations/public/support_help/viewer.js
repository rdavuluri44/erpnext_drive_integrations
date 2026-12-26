/* The helper's picture of a person's screen, inside the Desk (P198, P347; integrations/desktop-client/CONTRACT.md, section 17).
   A small wrapper around noVNC (novnc/, unchanged, MPL-2.0). View only: no key, click or clipboard goes out, and the relay
   and the device would drop them.

     const {open} = await import('/assets/erpnext_drive_integrations/support_help/viewer.js');
     const view = await open(url, ticket, element, {onCovered, onEnded});
     view.close();

   url and ticket: from `support_help.api.viewer`. element: an empty box with a size; the picture is fitted into it.
   onCovered('all' | 'part' | 'none'): what of the picture is grey now; the page puts its words on it.
   onEnded(reason): once, with a reason of the contract ('lost' when nobody gave one). Never after close().
   Written with AI assistance (Claude). */
import RFB from './novnc/core/rfb.js';

const COVERED = ['all', 'part', 'none'];

/* The connection as noVNC wants it: it gets the pictures; the relay's words (text messages) come to us. */
class Channel {
  constructor(socket) {
    this.socket = socket;
    this.binaryType = 'arraybuffer';
    this.protocol = '';
    this.onopen = this.onclose = this.onerror = null;
    this.waiting = [];
    this.take = null;
  }
  get readyState() { return this.socket.readyState; }
  get onmessage() { return this.take; }
  set onmessage(take) {
    this.take = take;
    while (this.take && this.waiting.length) this.take({data: this.waiting.shift()});
  }
  put(data) { if (this.take) this.take({data}); else this.waiting.push(data); }
  send(data) { if (this.socket.readyState === WebSocket.OPEN) this.socket.send(data); }
  close() { this.socket.close(1000); }
}

export async function open(url, ticket, element, {onCovered, onEnded} = {}) {
  const socket = new WebSocket(url);
  socket.binaryType = 'arraybuffer';
  const channel = new Channel(socket);
  let rfb = null, over = false;

  const end = (reason, tell) => {
    if (over) return;
    over = true;
    try { if (rfb) rfb.disconnect(); } catch (_) { /* it was not open yet */ }
    socket.close(1000);
    element.replaceChildren();
    if (tell && onEnded) onEnded(reason);
  };
  const lost = () => end('lost', true);

  const start = () => {
    rfb = new RFB(element, channel, {shared: true});
    rfb.viewOnly = true;
    rfb.focusOnClick = false;
    rfb.scaleViewport = true;   // the whole screen, fitted into the box
    rfb.resizeSession = false;
    rfb.background = 'transparent';
    for (const name of ['disconnect', 'securityfailure', 'credentialsrequired']) rfb.addEventListener(name, lost);
  };

  socket.onopen = () => socket.send(JSON.stringify({ticket}));
  socket.onclose = event => { if (channel.onclose) channel.onclose(event); lost(); };
  socket.onmessage = event => {
    if (over) return;
    if (typeof event.data !== 'string') { channel.put(event.data); return; }
    let word;
    try { word = JSON.parse(event.data) || {}; } catch (_) { lost(); return; }
    if (word.ok === true && !rfb) start();
    else if (COVERED.includes(word.covered)) { if (onCovered) onCovered(word.covered); }
    else if (typeof word.ended === 'string') end(/^[a-z_]{1,20}$/.test(word.ended) ? word.ended : 'lost', true);
  };
  return {close: () => end('', false)};
}
