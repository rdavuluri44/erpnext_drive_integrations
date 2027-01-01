// P107 "Report error" (the server side's contract, section 24): a page directly inside the Desk's page that the server
// answered with 500 or above. This runs in every frame but acts only in a frame whose parent is the top frame, and only
// once: it reads its own document's answer (PerformanceNavigationTiming.responseStatus) and, at 500 or above, tells
// the background {type: 'frame-status', status, frame}. The background checks that the frame is directly inside the Desk's
// page in the Desk's window and tells the Desk's page {source: 'thinclient', type: 'frame-failed', origin, code:
// 'SERVER_ERROR'}, the origin only. No address, no text of the page. A frame that got no answer at all is seen by the
// background itself (webNavigation). So the extension needs no permission to watch other sites' requests (P252: its
// webRequest watches the sign-in gateway's return address only). The message also carries the frame's own name (its
// window.name, which the Desk gave it: place-holder-...), read at the document's start before the page's own scripts
// run, so the Desk marks that frame only (contract section 24, 1 January 2027: ERPNext and an Admin tab share one
// address); a name of another form goes as ''. Written with AI assistance (Claude).
(() => {
  if (window.top === window || window.parent !== window.top) return;
  let frame = '';
  try { frame = typeof window.name === 'string' && /^place-holder-[A-Za-z0-9_-]{1,100}$/.test(window.name) ? window.name : ''; } catch (e) { frame = ''; }
  let told = false;
  const look = () => {
    if (told) return;
    let entry = null;
    try { entry = performance.getEntriesByType('navigation')[0] || null; } catch (e) { entry = null; }
    const status = entry && entry.responseStatus;
    if (typeof status !== 'number' || !(status > 0)) return;   // 0: not known yet (or not told); looked at again
    told = true;
    if (status >= 500 && status <= 599) {
      try { chrome.runtime.sendMessage({type: 'frame-status', status, frame}, () => void chrome.runtime.lastError); } catch (e) { /* gone */ }
    }
  };
  look();
  if (!told) document.addEventListener('DOMContentLoaded', look, {once: true});   // also after a 0 at the start
})();
