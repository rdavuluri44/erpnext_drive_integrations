// P252 (owner, 14 December 2026): the page the proxy shows when the sign-in gateway answers its return address
// (/outpost.goauthentik.io/callback) with 400, because the sign-in waited longer than the gateway's cookie lives.
// It starts the sign-in again at the page the person asked for: the sign-in service's own session exists already, so
// the person lands there without a second passkey. The address asked for is read from the gateway's state (the
// payload of its signed token; only read here, never trusted: the gateway checks it) and used only when it is on this
// same site; otherwise the Desk (/app). At most MAX_TRIES automatic restarts a minute in this tab; then the page stops
// and shows "Sign in again". Nothing is logged. Written with AI assistance (Claude).
(function (root) {
  'use strict';
  var KEY = 'signin-restart-tries';
  var WINDOW_MS = 60000;
  var MAX_TRIES = 2;
  var FALLBACK = '/app';

  function decode(part) {
    var text = part.replace(/-/g, '+').replace(/_/g, '/');
    while (text.length % 4) text += '=';
    return root.atob(text);
  }

  // The page the gateway was asked for, from its state token, or '' when there is none or it cannot be read.
  function askedFor(href) {
    try {
      var state = new URL(href).searchParams.get('state') || '';
      var parts = state.split('.');
      if (parts.length !== 3) return '';
      var claims = JSON.parse(decode(parts[1]));
      return claims && typeof claims.redirect === 'string' ? claims.redirect : '';
    } catch (e) {
      return '';
    }
  }

  // Where the restart goes: the asked-for page on this same site (never the gateway's own addresses), else the Desk.
  function target(href) {
    var here;
    try { here = new URL(href); } catch (e) { return FALLBACK; }
    var wanted = askedFor(href);
    if (!wanted) return FALLBACK;
    try {
      var u = new URL(wanted, here.origin);
      if (u.origin !== here.origin) return FALLBACK;
      if (u.pathname.indexOf('/outpost.goauthentik.io/') === 0) return FALLBACK;
      if (u.searchParams.has('X-authentik-auth-callback') || u.searchParams.has('X-authentik-logout')) return FALLBACK;
      return u.pathname + u.search + u.hash;
    } catch (e) {
      return FALLBACK;
    }
  }

  // The loop guard: the earlier tries (times in ms), now; answers whether to restart and the tries to keep.
  function guard(tries, now) {
    var recent = (Array.isArray(tries) ? tries : []).filter(function (t) {
      return typeof t === 'number' && now - t >= 0 && now - t < WINDOW_MS;
    });
    if (recent.length >= MAX_TRIES) return {go: false, tries: recent};
    recent.push(now);
    return {go: true, tries: recent};
  }

  function run(doc, loc, storage, now) {
    var to = target(loc.href);
    var button = doc.getElementById('signin-restart-button');
    if (button) {
      button.setAttribute('href', to);
      button.addEventListener('click', function () {
        try { storage.removeItem(KEY); } catch (e) { /* the button still works */ }
      });
    }
    var decision = {go: false, tries: []};
    try {
      decision = guard(JSON.parse(storage.getItem(KEY) || '[]'), now);
      storage.setItem(KEY, JSON.stringify(decision.tries));
    } catch (e) {
      decision = {go: false, tries: []};   // no storage, no guard: never restart on our own
    }
    if (decision.go) {
      loc.replace(to);
      return to;
    }
    var wait = doc.getElementById('signin-restart-wait');
    var stop = doc.getElementById('signin-restart-stop');
    if (wait) wait.hidden = true;
    if (stop) stop.hidden = false;
    if (button) button.hidden = false;
    return '';
  }

  var api = {target: target, guard: guard, run: run, askedFor: askedFor, MAX_TRIES: MAX_TRIES, WINDOW_MS: WINDOW_MS};
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  } else if (root.document) {
    var storage;
    try { storage = root.sessionStorage; } catch (e) { storage = null; }
    run(root.document, root.location, storage || {getItem: function () { throw new Error('none'); }}, Date.now());
  }
})(typeof window !== 'undefined' ? window : globalThis);
