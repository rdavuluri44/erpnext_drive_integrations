// P219: runs in the page's own world (the manifest's "world": "MAIN"), so the Desk's page can read the Web app's token
// as window.thinclientWebToken. content.js posts it to this page only when the page is the Desk (the background checks
// the origin); a page that posts the message to itself learns nothing. The event "thinclient-web-token" tells the Desk
// the token has arrived.
window.addEventListener('message', (e) => {
  if (e.source !== window || !e.data || e.data.type !== 'thinclient-web-token' || typeof e.data.token !== 'string') return;
  window.thinclientWebToken = e.data.token;
  window.dispatchEvent(new CustomEvent('thinclient-web-token'));
});
