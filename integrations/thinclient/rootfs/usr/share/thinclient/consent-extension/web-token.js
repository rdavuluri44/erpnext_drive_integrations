// P219: runs in the page's own world (the manifest's "world": "MAIN"), so the Desk's page can read the Web app's token
// as window.thinclientWebToken. content.js posts it to this page only when the page is the Desk (the background checks
// the origin); a page that posts the message to itself learns nothing. The event "thinclient-web-token" tells the Desk
// the token has arrived.
window.addEventListener('message', (e) => {
  if (e.source !== window || !e.data || e.data.type !== 'thinclient-web-token' || typeof e.data.token !== 'string') return;
  window.thinclientWebToken = e.data.token;
  window.dispatchEvent(new CustomEvent('thinclient-web-token'));
});
// 20 December 2026: the desk's number ("" on a PC with one desk) and the thin client's short number ("v1.13"), for the
// Desk page's user menu, as window.thinclientInfo = {tc_desk, tc_version}; the event "thinclient-info" says they arrived.
window.addEventListener('message', (e) => {
  const d = e.data;
  if (e.source !== window || !d || d.type !== 'thinclient-info') return;
  const desk = typeof d.tc_desk === 'string' && /^[1-9]?$/.test(d.tc_desk) ? d.tc_desk : '';
  const version = typeof d.tc_version === 'string' && /^(v1\.[1-9][0-9]{0,4}( test)?)?$/.test(d.tc_version) ? d.tc_version : '';
  // P198: what this image's PC side can do ("lock", "switch-off", "keys-1225", "support"); an empty list from an older image.
  const can = Array.isArray(d.can) ? d.can.filter((c) => typeof c === 'string' && /^[a-z0-9-]{1,32}$/.test(c)).slice(0, 16) : [];
  window.thinclientInfo = Object.freeze({tc_desk: desk, tc_version: version, can: Object.freeze(can)});
  window.dispatchEvent(new CustomEvent('thinclient-info'));
});
