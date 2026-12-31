/* Test-site marker (owner, 19 Nov 2026): test hostnames start with test. or test- (enforced by the renderer). */
(function(){try{if(window.top!==window||!/^test[.-]/.test(location.hostname)||document.getElementById('cloud-test-marker'))return;}catch(e){return;}var add=function(){if(document.getElementById('cloud-test-marker'))return;var s=document.createElement('style');s.textContent='#cloud-test-marker{position:fixed;top:0;left:0;right:0;height:3px;background:repeating-linear-gradient(135deg,#e8590c 0 12px,#f59f00 12px 24px);z-index:2147483647;pointer-events:none}#cloud-test-marker span{position:absolute;top:3px;left:50%;transform:translateX(-50%);background:#e8590c;color:#fff;font:600 10px/14px system-ui,sans-serif;letter-spacing:.08em;padding:0 8px;border-radius:0 0 4px 4px;opacity:.92}';var d=document.createElement('div');d.id='cloud-test-marker';d.setAttribute('aria-hidden','true');d.innerHTML='<span>TEST SITE</span>';document.head.appendChild(s);document.body.appendChild(d);};if(document.body)add();else document.addEventListener('DOMContentLoaded',add);})();
/* Shared-browser logout guard. This script grants no access and stores no token. */
(() => {
  if (window.__cloudSessionGuard || location.hostname.startsWith('respond')) return;
  window.__cloudSessionGuard = true;
  // Pages a signed-out visitor must stay on: the sign-out page, and the app's return pages (P141, P148), which only
  // clear a sign-in code from the address bar and say "Open the app".
  if (['/signed-out', '/signed-in', '/mail-signed-in', '/chat-signed-in'].includes(location.pathname.replace(/\/$/, ''))) return;
  // Bare Desk fallback for browsers without Fetch Metadata headers.
  if (location.hostname === 'erp.example.com' && location.pathname.replace(/\/$/, '') === '/desk' && window.self === window.top) {
    location.replace('https://erp.example.com/'); return;
  }
  // A portal app page opened on its own (new tab, pasted link, or a
  // service-worker navigation the server cannot classify) reopens inside the
  // portal, which provides the left-edge app menu. Never inside a frame or an
  // installed app window.
  const portalApp = path => path.startsWith('/desk/') && path !== '/desk/cloud-apps' || /^\/insights(\/|$)/.test(path);
  if (location.hostname === 'erp.example.com' && window.self === window.top && portalApp(location.pathname)
      && !(window.matchMedia && matchMedia('(display-mode: standalone)').matches)) {
    location.replace('/?' + new URLSearchParams({ open: location.pathname + location.search })); return;
  }
  // P397: the page of a file somebody sent us, opened from a mail on a thin client, has a window of its own there without
  // a way back. The thin client hands the Desk's own address to the running Desk, which shows the page in its place.
  if (location.hostname === 'erp.example.com' && window.self === window.top && location.pathname === '/received-file'
      && /^\?id=[A-Za-z0-9_-]{20,140}$/.test(location.search) && document.cookie.split(';').some(v => v.trim() === 'cloud_thinclient=1')) {
    location.replace('/?file=1#open:' + location.pathname + location.search); return;   // after a #: the id reaches no server log; the query makes a Desk that does not answer load again
  }
  const finish = 'https://erp.example.com/api/method/erpnext_drive_integrations.portal.sso.finish_logout';
  const portal = () => {
    if ((location.hostname === 'suite.example.com' && ['/', '/suite', '/apps'].includes(location.pathname)) || (location.hostname === 'erp.example.com' && ['/suite','/apps'].includes(location.pathname))) {
      location.replace('https://erp.example.com/desk');
    }
  };
  portal();
  if (location.hostname !== 'erp.example.com') for (const method of ['pushState', 'replaceState']) {
    const original = history[method];
    history[method] = function (...args) { const result = original.apply(this, args); portal(); return result; };
  }
  addEventListener('popstate', portal);
  // Keep the native server logout, removing only the redundant confirmation.
  const installOneShotLogout = () => {
    const app = window.frappe?.app;
    if (!app || app.logout?.cloudOneShot) return;
    const logout = function () {
      return frappe.call({method: 'logout', callback: function (r) {
        if (r.exc) return;
        app.logged_out = true;
        if (window.self !== window.top) window.parent.postMessage({source:'cloud-session',type:'logout'}, 'https://erp.example.com');
        else location.replace(finish);
      }});
    };
    logout.cloudOneShot = true; app.logout = logout;
  };
  installOneShotLogout(); setInterval(installOneShotLogout, 500);
  // P53: sign-out lives on the Desk (the portal page). Inside the portal this removes the app's own
  // Logout row and answers the Desk's two questions. It grants nothing: the Desk ends the session.
  if (window.self !== window.top) {
    const DESK = 'https://erp.example.com';
    // P198 (25 December 2026, replaces Ctrl+Tab as the application switcher of P277): the Desk's keys, also with the
    // focus in this page: they and the release of Ctrl go to the Desk (www/place_holder.html), on a thin client and in
    // the Windows client, whose Desk carries the mark; in a plain browser nothing is taken.
    const deskHasKeys = () => { try { return window.top.__cloudDeskKeys === true; } catch (_) { return false; } };
    /* DESK-KEYS-BEGIN */
    function deskKey(e){const c=e.ctrlKey,a=e.altKey,s=e.shiftKey,k=e.key||'',code=e.code||'',l=k.length===1&&k<'\u0080'?k.toLowerCase():code.replace(/^Key/,'').toLowerCase();if(e.metaKey)return'';
    if(k==='F5'||k==='BrowserRefresh')return a?'':'none';
    if(c&&!a){if(code==='Backquote'||k==='Tab')return deskPopAsked(e);if(l==='r'||(l==='n'&&!s))return'none';}
    if(a&&!c&&!s){if(code==='Space')return deskBoxAsked(e);if(code==='Backquote'||k==='Home')return'home';if(k==='F4')return'none';}
    return deskPopped(e)||deskTyped(e);}
    /* After a popup's key the Desk has the keyboard a moment later. Until then, until it says that nothing opened ('keys-free') or for 1.5
       seconds, the arrows and Escape are words for it, and Enter and Tab do nothing: none of them is a key of this page, Ctrl held or not.
       And an Enter whose press this page did not have (pressed elsewhere and still held down) does nothing here. */
    let deskPopAt=-1,deskFree=false,deskEnter=false;
    function deskPopAsked(e){if(e.view&&e.view!==e.view.top){deskPopAt=e.timeStamp;if(!deskFree){deskFree=true;const top=e.view.top;window.addEventListener('message',m=>{if(m.source===top&&m.data?.source==='cloud-desk'&&m.data.type==='keys-free')deskPopAt=-1;});}e.view.addEventListener('blur',()=>{deskPopAt=-1;},{once:true});}return(e.code==='Backquote'?'app-':'tab-')+(e.shiftKey?'previous':'next');}
    function deskPopped(e){if(!e.view||e.view===e.view.top)return'';const word=!e.altKey&&deskPopAt>=0&&e.timeStamp-deskPopAt<1500?['left','right','up','down','cancel','none','none'][['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Escape','Enter','Tab'].indexOf(e.key)]:'';if(word)return word;
     if(e.key!=='Enter')return'';if(!e.repeat&&!deskEnter){deskEnter=true;e.view.addEventListener('blur',()=>{deskEnter=false;},{once:true});}return deskEnter?'':'none';}
    /* After Alt+Space the box opens a moment later, once the Desk has heard of it. What is typed until it has the keyboard goes to
       the box ('type:' and the letter), never into this page, and any other key does nothing here: an Enter would confirm something. */
    let deskBoxAt=-1;
    function deskBoxAsked(e){if(e.view&&e.view!==e.view.top){deskBoxAt=e.timeStamp;e.view.addEventListener('blur',()=>{deskBoxAt=-1;},{once:true});}return'commands';}
    function deskTyped(e){if(deskBoxAt<0||e.timeStamp-deskBoxAt>1500||/^(Alt|AltGraph|Control|Shift|Meta)$/.test(e.key))return'';return Array.from(e.key).length===1&&e.ctrlKey===e.altKey?'type:'+e.key:'none';}
    /* The field that had the keyboard when it went to the Desk (a box, a menu): the browser forgets it, so the page takes it up again
       when the keyboard comes back, unless the person clicked. A frame in this page counts as a field. */
    function deskField(w,on){let left=null,at=0,here=false;
     w.addEventListener('blur',e=>{if(e.target!==w){left=e.target;at=e.timeStamp;return;}here=false;if(e.timeStamp-at>50)left=null;setTimeout(()=>{const a=w.document.activeElement;if(a&&a.tagName==='IFRAME')left=a;},0);},true);
     w.addEventListener('pointerdown',()=>{left=null;},true);
     w.addEventListener('focus',e=>{if(e.target!==w){left=null;return;}here=true;setTimeout(()=>{const a=w.document.activeElement,frame=!!a&&a.tagName==='IFRAME',t=frame?a:left;if(!here||!on()||!t||!t.isConnected||(a&&a!==w.document.body&&!frame))return;if(frame)t.blur();t.focus({preventScroll:true});},0);},true);}
    /* DESK-KEYS-END */
    const toDesk = key => { try { window.top.postMessage({ source: 'cloud-desk-keys', type: 'key', key }, DESK); } catch (_) {} };
    deskField(window, deskHasKeys);
    addEventListener('keydown', e => { const k = deskHasKeys() ? deskKey(e) : ''; if (!k) return; e.preventDefault(); e.stopImmediatePropagation(); if (k !== 'none') toDesk(k); }, true);
    addEventListener('keyup', e => { if (e.key === 'Control' && deskHasKeys()) toDesk('ctrl-up'); }, true);
    const dropLogoutRow = () => {
      const proto = window.frappe?.ui?.Sidebar?.prototype;
      if (!proto?.user_menu_options || proto.user_menu_options.cloudDesk) return !!proto?.user_menu_options;
      const original = proto.user_menu_options;
      const wrapped = function () {
        return original.call(this)
          .map(group => ({ ...group, options: (group.options || []).filter(option => option.name !== 'logout') }))
          .filter(group => group.options.length);
      };
      wrapped.cloudDesk = true; proto.user_menu_options = wrapped; return true;
    };
    if (!dropLogoutRow()) { const timer = setInterval(() => { if (dropLogoutRow()) clearInterval(timer); }, 50); setTimeout(() => clearInterval(timer), 30000); }
    // A menu drawn before the row was removed, and Insights' own menu: hide the row by its label.
    let sweepQueued = false;
    const sweep = () => {
      sweepQueued = false;
      for (const el of document.querySelectorAll('.dropdown-item,[role="menuitem"],.menu-item')) {
        if (!el.dataset.cloudDesk && /^log ?out$/i.test(el.textContent.trim())) { el.dataset.cloudDesk = '1'; el.style.display = 'none'; }
      }
      // Owner, 28 and 29 November 2026: Insights' left pane has no Collapse button inside the Desk. The control
      // is a plain clickable block (Insights' SidebarLink), not a button. A pane folded earlier is opened once
      // through its "Expand", then that goes too.
      if (location.pathname.startsWith('/insights')) {
        for (const el of document.querySelectorAll('button,[role="button"],div.cursor-pointer,a.cursor-pointer')) {
          const text = el.textContent.trim();
          if (el.dataset.cloudDesk || !/^(collapse|expand)$/i.test(text)) continue;
          if (el.querySelector('div.cursor-pointer,button')) continue;
          el.dataset.cloudDesk = '1';
          if (/^expand$/i.test(text)) el.click();
          el.style.display = 'none';
        }
      }
    };
    const startSweep = () => new MutationObserver(() => { if (!sweepQueued) { sweepQueued = true; setTimeout(sweep, 150); } }).observe(document.body, { childList: true, subtree: true });
    if (document.body) startSweep(); else document.addEventListener('DOMContentLoaded', startSweep);
    /* DESK-COLOURS-BEGIN: written by tools/desk_colours.py from portal/colours.json; do not edit here */
const DESK_COLOURS={
unformat:{"light":{"bar":"#1f3a5f","barText":"#ffffff","barHover":"#3a5272","surface":"#ffffff","canvas":"#ebedf1","side":"#dbdfe5","hover":"#e2e5ea","line":"#d2d8df","text":"#1b2027","muted":"#37475d","link":"#1d5fa8","edge":"#777c83","button":"#1f3a5f","buttonHover":"#1b3354","on":"#ffffff","strong":"#1f3a5f"},"dark":{"bar":"#162a44","barText":"#ffffff","barHover":"#32445a","surface":"#1c232e","canvas":"#121821","side":"#18212e","hover":"#222d3d","line":"#273547","text":"#eef1f4","muted":"#b3bcc6","link":"#93bff2","edge":"#6f7985","button":"#77879e","buttonHover":"#8795aa","on":"#0f1216","strong":"#b0b9c7"}},
ocean:{"light":{"bar":"#0b6577","barText":"#ffffff","barHover":"#287787","surface":"#ffffff","canvas":"#e9f1f3","side":"#d8e6e9","hover":"#dfebed","line":"#cee0e4","text":"#1b2027","muted":"#2e5b68","link":"#0a6375","edge":"#788489","button":"#0b6577","buttonHover":"#0a5969","on":"#ffffff","strong":"#094f5d"},"dark":{"bar":"#084956","barText":"#ffffff","barHover":"#265f6a","surface":"#182a32","canvas":"#0f1e24","side":"#122c34","hover":"#1c3a45","line":"#20444f","text":"#eef1f4","muted":"#b3bcc6","link":"#7fd3e2","edge":"#6e868e","button":"#4c8e9b","buttonHover":"#619ca7","on":"#0f1216","strong":"#adcbd1"}},
forest:{"light":{"bar":"#1f5c43","barText":"#ffffff","barHover":"#3a705a","surface":"#ffffff","canvas":"#ebf0ee","side":"#dbe5e1","hover":"#e2eae7","line":"#d2ded9","text":"#1b2027","muted":"#375751","link":"#1c6b49","edge":"#7a8384","button":"#1f5c43","buttonHover":"#1b513b","on":"#ffffff","strong":"#1b513b"},"dark":{"bar":"#164230","barText":"#ffffff","barHover":"#325949","surface":"#1c292a","canvas":"#121d1d","side":"#182a27","hover":"#223835","line":"#27413d","text":"#eef1f4","muted":"#b3bcc6","link":"#8ad3ae","edge":"#6f807f","button":"#618d7b","buttonHover":"#749b8b","on":"#0f1216","strong":"#b3c8c0"}},
plum:{"light":{"bar":"#5b2a57","barText":"#ffffff","barHover":"#6f446b","surface":"#ffffff","canvas":"#f0ecf0","side":"#e5dde4","hover":"#eae3e9","line":"#ded4dd","text":"#1b2027","muted":"#52405a","link":"#7b3576","edge":"#807e86","button":"#5b2a57","buttonHover":"#50254d","on":"#ffffff","strong":"#5b2a57"},"dark":{"bar":"#421e3f","barText":"#ffffff","barHover":"#593956","surface":"#25212d","canvas":"#1b1620","side":"#271d2c","hover":"#34293b","line":"#3c2f44","text":"#eef1f4","muted":"#b3bcc6","link":"#e0a6da","edge":"#7c7583","button":"#9b7e99","buttonHover":"#a78da5","on":"#0f1216","strong":"#c5b4c4"}},
brick:{"light":{"bar":"#8a3324","barText":"#ffffff","barHover":"#984b3e","surface":"#ffffff","canvas":"#f4edeb","side":"#ecdedc","hover":"#f0e4e3","line":"#e8d6d3","text":"#1b2027","muted":"#674443","link":"#9a3a28","edge":"#827b7d","button":"#8a3324","buttonHover":"#792d20","on":"#ffffff","strong":"#7c2e20"},"dark":{"bar":"#63251a","barText":"#ffffff","barHover":"#763f35","surface":"#2d2225","canvas":"#211719","side":"#331f1f","hover":"#422b2c","line":"#4d3232","text":"#eef1f4","muted":"#b3bcc6","link":"#f2ab9b","edge":"#877778","button":"#b0766c","buttonHover":"#b9867e","on":"#0f1216","strong":"#d6b8b3"}},
graphite:{"light":{"bar":"#343a43","barText":"#ffffff","barHover":"#4c525a","surface":"#ffffff","canvas":"#ededee","side":"#dfdfe1","hover":"#e5e5e7","line":"#d6d8d9","text":"#1b2027","muted":"#404751","link":"#2f5fb3","edge":"#797c80","button":"#343a43","buttonHover":"#2e333b","on":"#ffffff","strong":"#343a43"},"dark":{"bar":"#252a30","barText":"#ffffff","barHover":"#3f4449","surface":"#1f232a","canvas":"#15181d","side":"#1d2127","hover":"#282d35","line":"#2f353d","text":"#eef1f4","muted":"#b3bcc6","link":"#a5c1f0","edge":"#74797f","button":"#81848a","buttonHover":"#909398","on":"#0f1216","strong":"#b8babd"}},
};
const DESK_DEFAULT='unformat';
function deskColours(name,dark){const t=typeof name==='string'&&Object.prototype.hasOwnProperty.call(DESK_COLOURS,name)?DESK_COLOURS[name]:DESK_COLOURS[DESK_DEFAULT];return dark===true?t.dark:t.light;}
/* One style sheet for the screen only, so a printout stays as it was. */
let deskSheet=null;
function deskPaint(css){try{if(!deskSheet){deskSheet=new CSSStyleSheet({media:'screen'});document.adoptedStyleSheets=[...document.adoptedStyleSheets,deskSheet];}deskSheet.replaceSync(css);}catch(_){}}
/* DESK-COLOURS-END */
    // The Desk's colour theme on the business system's own variables (Frappe, ERPNext, Insights) and, as --desk-*, for our
    // own pages. Red, amber and green are left as they are, and so is what is printed (deskPaint is for the screen).
    const colour = (name, dark) => {
      const c = deskColours(name, dark), all = values => Object.keys(values).map(k => '--' + k + ':' + values[k]).join(';');
      document.documentElement.setAttribute('data-colour', '');
      deskPaint(':root:root{' + Object.keys(c).map(k => '--desk-' + k.toLowerCase() + ':' + c[k]).join(';') + ';' + all({
        'surface-base': c.surface, 'surface-white': c.surface, 'surface-sidebar': c.side, 'surface-gray-1': c.canvas, 'surface-gray-2': c.canvas,
        'surface-gray-3': c.hover, 'surface-gray-4': c.hover, 'surface-gray-10': c.button, 'bg-color': c.canvas, 'fg-color': c.surface,
        'card-bg': c.surface, 'modal-bg': c.surface, 'popover-bg': c.surface, 'control-bg': c.side, 'control-bg-on-gray': c.hover, 'subtle-fg': c.canvas,
        'fg-hover-color': c.hover, 'highlight-color': c.canvas, 'navbar-bg': c.canvas, 'sidebar-select-color': c.surface,
        'text-color': c.text, 'heading-color': c.text, 'text-muted': c.muted, 'text-light': c.muted, 'ink-gray-5': c.muted, 'ink-gray-6': c.muted,
        'border-color': c.line, 'dark-border-color': c.line, 'table-border-color': c.line, 'outline-gray-1': c.line, 'outline-gray-2': c.line,
        'btn-default-bg': c.side, 'btn-default-hover-bg': c.hover, 'btn-primary': c.button, 'primary': c.button, 'primary-color': c.button,
        'brand-color': c.button, 'ink-blue-link': c.link, 'date-active-bg': c.button, 'date-active-text': c.on }) + '}' +
        '.btn.btn-primary,.btn.btn-primary:active{background-color:' + c.button + '!important;color:' + c.on + '!important}' +
        '.btn.btn-primary:hover{background-color:' + c.buttonHover + '!important}' +
        '.standard-sidebar-item.active-sidebar{box-shadow:inset 3px 0 0 ' + c.link + '}' +
        '.like-disabled-input a,.control-value a,.list-row .level-left a.ellipsis,.frappe-list a.filterable,.dt-cell__content a{color:' + c.link + '}' +
        '.print-format{--text-color:#171717;--text-muted:#525252;--border-color:#ededed}');
    };
    addEventListener('message', e => {
      if (e.origin !== DESK || e.source !== window.parent || e.data?.source !== 'cloud-desk') return;
      if (e.data.type === 'unsaved?') {
        let dirty = false;
        try { dirty = !!window.cur_frm?.is_dirty?.(); } catch (_) { dirty = true; }
        // One of our own pages (Admin's tabs) says itself whether something typed or chosen in it is not saved yet.
        if (!dirty && typeof window.cloudUnsaved === 'function') { try { dirty = window.cloudUnsaved() !== false; } catch (_) { dirty = true; } }
        window.parent.postMessage({ source: 'cloud-session', type: 'unsaved', value: dirty }, DESK);
      } else if (e.data.type === 'signout') window.parent.postMessage({ source: 'cloud-session', type: 'logout' }, DESK);
      else if (e.data.type === 'look') {
        // P111: font size and mode chosen in the Desk's bar.
        if ([0.9, 1, 1.15].includes(e.data.font)) document.documentElement.style.zoom = String(e.data.font);
        const mode = e.data.dark === true ? 'dark' : 'light';
        document.documentElement.setAttribute('data-theme', mode);
        document.documentElement.setAttribute('data-theme-mode', mode);
        colour(e.data.colour, mode === 'dark');
      }
    });
    // P111: search, notifications and help are in the Desk's bar; the business system's own rows for them
    // are hidden inside the Desk (its keyboard search still works).
    const bar = document.createElement('style');
    bar.id = 'cloud-desk-bar';
    bar.textContent = 'body .body-sidebar .standard-items-band,body .body-sidebar .uf-help,' +
      'body .body-sidebar .navbar-modal-search-mobile,body .body-sidebar .sidebar-notification{display:none!important}' +
      // Owner, 29 November 2026: Frappe 16's phone bar (Home, Search, Notifications, Profile) duplicates the Desk's
      // bar, so it is not drawn inside the Desk at any width, and the page keeps no room for it.
      'body.has-mobile-nav frappe-mobile-nav.desk-mobile-nav{display:none!important}body.has-mobile-nav{--desk-mobile-nav-height:0px!important}';
    (document.head || document.documentElement).append(bar);
    // Owner, 29 November 2026: tell the Desk when this page can answer (after sign-in), so the Desk sends its
    // search and the chosen mode only then. Once per page.
    let told = false, waited = 0;
    const tellReady = () => {
      if (told) return;
      const user = window.frappe?.session?.user;
      if ((user && user !== 'Guest') || (location.pathname.startsWith('/insights') && document.readyState !== 'loading') || ++waited > 100) {
        told = true; window.parent.postMessage({ source: 'cloud-session', type: 'ready' }, DESK); return;
      }
      setTimeout(tellReady, 200);
    };
    tellReady();
  }
  let busy = false, checking = false;
  // P198 (29 December 2026): the whole page leaves although nobody clicked: the sign-in is over, or was ended in another window. A
  // page inside it with unsaved work would raise the browser's own "Leave site?" box, which can stand where nobody sees it, and
  // everything waits for its answer. So this page asks nothing, and the pages inside it are taken out first, which asks nothing either.
  let leavingAlone = false;
  addEventListener('beforeunload', e => { if (leavingAlone) e.stopImmediatePropagation(); }, true);
  const endFrames = window.__cloudEndFrames = () => { leavingAlone = window.__cloudLeftAlone = true; for (const f of document.querySelectorAll('iframe')) f.remove(); };
  // Before that the Desk lets Mail save a message somebody is writing (__cloudKeep, at most 1.5 seconds). Should this page still be here
  // after 30 seconds (no network, a sign-out page that never came), it is loaded again: it is empty, so nothing is left to lose.
  // A sign-out that was begun is asked for again instead: a page loaded in its place could sign the person in again (P133).
  const leaveAlone = window.__cloudLeaveAlone = async (to, wipe) => {
    leavingAlone = window.__cloudLeftAlone = true;     // the copies of unsaved forms stay then (form-copy.js)
    document.documentElement.style.visibility = 'hidden';
    setInterval(() => { if (to === finish) location.replace(to); else location.reload(); }, 30000);
    try { await window.__cloudKeep?.(); } catch (_) { /* what could not be saved is lost */ }
    endFrames();
    if (wipe) { document.body?.replaceChildren(); sessionStorage.clear(); localStorage.clear(); }
    location.replace(to);
  };
  // Bounded requests: a stalled connection (for example after computer sleep)
  // must not leave checks waiting forever or piling up.
  const timedFetch = (url, options = {}, ms = 8000) => {
    const ctl = new AbortController(); const timer = setTimeout(() => ctl.abort(), ms);
    return fetch(url, {...options, signal: ctl.signal}).finally(() => clearTimeout(timer));
  };
  const epoch = () => document.cookie.split(';').find(v => v.trim().startsWith('cloud_logout_epoch='))?.trim() || '';
  const initialEpoch = epoch();
  const changed = () => epoch() !== initialEpoch;
  const pending = () => document.cookie.split(';').some(v => v.trim() === 'cloud_logout_pending=1');
  // P172: the top page of a thin client's Desk (its mark: localStorage 'thinclient' or the cookie cloud_thinclient).
  const thinDesk = () => {
    if (window.self !== window.top) return false;
    if (window.desktopClient) return true;   // P198: the Windows client's Desk too (below, once a minute)
    try { if (localStorage.getItem('thinclient') === '1') return true; } catch (_) { /* no storage */ }
    return document.cookie.split(';').some(v => v.trim() === 'cloud_thinclient=1');
  };
  // P198: the Windows client (window.desktopClient, in the top page only) is told on every way out, so it forgets the
  // Inbox it kept.
  const winDesk = () => window.self === window.top && !!window.desktopClient;
  const signedOut = () => { try { if (winDesk()) window.desktopClient.signedOut(); } catch (_) { /* an older one */ } };
  if (location.pathname === '/login') signedOut();
  let awayCheck = 0;
  // Coming back to a page asks the server at most once in 3 seconds: changing tabs quickly brought several questions a second. A
  // sign-out seen in the cookies is never put off, and the clock below asks every 5 seconds anyway.
  const ASK_AGAIN = 3000;
  let askedAt = -Infinity;
  const cameBack = () => { if (Math.abs(Date.now() - askedAt) >= ASK_AGAIN || pending() || changed()) check(); };
  const check = async () => {
    // P133: while this page is itself leaving for the sign-out (the Desk sets the flag before it navigates), the
    // new logout cookie must not send it to /signed-out: that would cancel the sign-in service's sign-out page
    // before it ends the session, and the next sign-in would go straight in without a passkey.
    if (busy || window.__cloudSigningOut || location.pathname.includes('finish_logout')) return;
    if (pending()) { busy = true; signedOut(); if (window.self !== window.top) { window.parent.postMessage({source:'cloud-session',type:'logout'},'https://erp.example.com'); setTimeout(() => { busy = false; }, 30000); } else await leaveAlone(finish); return; }
    if (changed()) { busy = true; signedOut(); await leaveAlone('/signed-out', true); return; }
    // A test data restore deliberately replaces ERP sessions. Keep its
    // progress-only home visible until it can renew through normal SSO.
    // Explicit logout signals above still take precedence; server permissions
    // continue to protect every authenticated request.
    if (document.getElementById('ph-test-refresh')?.dataset.refreshActive === 'true') return;
    // The server checks every authenticated request. This refreshes an open tab
    // promptly after logout in another application, and on browser back/restore.
    // P172: a thin client's Desk is checked while hidden too (the session lock covers it), so a session ended by a
    // sign-in on another computer ends the lock as well (the Desk leaving ends the thin client's Work session).
    if ((document.visibilityState !== 'visible' && !thinDesk()) || location.pathname === '/login' || checking) return;
    if (document.visibilityState !== 'visible' && winDesk()) { if (Date.now() - awayCheck < 60000) return; awayCheck = Date.now(); }
    checking = true; askedAt = Date.now();
    try {
      const r = await timedFetch('/api/method/erpnext_drive_integrations.portal.sso.session_status', { credentials: 'same-origin', cache: 'no-store' });
      const body = await r.json();
      if (r.status === 401 || r.status === 403 || body.message?.authenticated === false) {
        busy = true; signedOut();
        // P198: ended while the window is put away: the app says so (its own text), once, because this page leaves now.
        if (document.visibilityState !== 'visible' && winDesk()) { try { window.desktopClient.notify('signin', 1); } catch (_) { /* an older one */ } }
        // P172: the Desk leaves because its session ended without its own sign-out; it ends the Web window and the
        // thin client's Work session as it goes (www/place_holder.html, pagehide). /signed-out leads to the website,
        // or, for a computer signed out by a newer sign-in elsewhere, to the sign-in page with the agreed line.
        window.__cloudSessionEnded = true;
        await leaveAlone('/signed-out');
      }
    } catch (_) { /* Never treat a failed check as authentication. */ }
    finally { checking = false; }
  };
  // P198: that notification was clicked: a page whose sign-in has ended goes to the sign-in; the sign-in page stays.
  if (winDesk()) { try { window.desktopClient.on('open', kind => { if (kind === 'signin') check(); }); } catch (_) { /* an older one */ } }
  setInterval(() => { if (pending() || changed()) check(); }, 500);
  setInterval(check, 5000);
  addEventListener('pageshow', check);
  addEventListener('focus', cameBack);
  document.addEventListener('visibilitychange', cameBack);

  // P01 idle recovery. The SSO proxy session in front of ERP (8 hours) can
  // expire while Frappe's own session is still valid. session_status bypasses
  // the proxy, so it keeps reporting "signed in", while every background Desk
  // request is redirected to SSO and blocked by the browser: menus stop
  // responding until a reload. Detect that state through a proxy-protected
  // endpoint and renew it exactly as a reload would (normal SSO redirect, in a
  // hidden same-origin frame). If renewal needs interaction, ask the user to
  // reload instead of reloading for them, so unsaved work is not discarded.
  if (location.hostname !== 'erp.example.com') return;
  const probeUrl = '/api/method/frappe.auth.get_logged_user';
  let proxyBusy = false, lastProbe = 0, notice = null;
  const proxyExpired = async () => {
    const r = await timedFetch(probeUrl, { credentials: 'same-origin', cache: 'no-store', redirect: 'manual' });
    return r.type === 'opaqueredirect' || (r.status >= 300 && r.status < 400) || r.status === 401;
  };
  const renew = () => new Promise(resolve => {
    const frame = document.createElement('iframe');
    frame.hidden = true; frame.tabIndex = -1; frame.setAttribute('aria-hidden', 'true');
    let timer;
    const done = () => { clearTimeout(timer); frame.remove(); resolve(); };
    timer = setTimeout(done, 15000);
    frame.addEventListener('load', done, { once: true });
    frame.src = probeUrl + '?renew=' + Date.now();
    document.body.append(frame);
  });
  // The Desk shows the same bar when Mail, Chat, Drive or the DMS need a new sign-in (www/place_holder.html, askSignIn).
  let proxyOut = false, signInAgain = null;
  const hideNotice = () => { if (proxyOut || signInAgain) return; notice?.remove(); notice = null; };
  const showNotice = () => {
    if (notice) return;
    notice = document.createElement('div');
    notice.setAttribute('role', 'alert');
    notice.style.cssText = 'position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:2147483647;display:flex;gap:12px;align-items:center;max-width:calc(100vw - 32px);padding:10px 14px;border-radius:8px;background:#1f2937;color:#fff;font:14px/1.4 system-ui,sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.25)';
    const text = document.createElement('span');
    text.textContent = 'Your sign-in expired while this page was idle. Copy any unsaved text, then reload to continue.';
    const button = document.createElement('button');
    button.type = 'button'; button.textContent = 'Reload';
    button.style.cssText = 'flex:none;padding:4px 12px;border:0;border-radius:6px;background:#fff;color:#1f2937;font:inherit;font-weight:600;cursor:pointer';
    // The Desk asks its applications about unsaved work first (__cloudMayReload).
    button.onclick = async () => { if (window.__cloudMayReload && !(await window.__cloudMayReload())) return; if (signInAgain) signInAgain(); else location.reload(); };
    notice.append(text, button);
    document.body.append(notice);
  };
  window.__cloudSignedOut = (out, again) => { signInAgain = out ? again : null; if (out) showNotice(); else hideNotice(); };
  const reconnectRealtime = () => {
    try { const s = window.frappe?.realtime?.socket; if (s && !s.connected) s.connect(); } catch (_) {}
  };
  const recoverProxy = async (force) => {
    if (proxyBusy || busy || !document.body || document.visibilityState !== 'visible' || location.pathname === '/login') return;
    if (!force && Date.now() - lastProbe < 60000) return;
    proxyBusy = true; lastProbe = Date.now();
    try {
      // Valid session: still restore realtime, which gives up after three
      // failed retries (for example while the network was down during sleep).
      if (!(await proxyExpired())) { proxyOut = false; hideNotice(); reconnectRealtime(); return; }
      await renew();
      proxyOut = await proxyExpired();
      if (proxyOut) showNotice(); else { hideNotice(); reconnectRealtime(); }
    } catch (_) { /* Offline or timed out: leave the page alone; retry on the next resume. */ }
    finally { proxyBusy = false; }
  };
  // Resume signals probe immediately; ordinary interaction probes at most once
  // a minute. No timer probes, so an unattended tab does not hold the SSO
  // proxy session open.
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') recoverProxy(true); });
  addEventListener('pageshow', () => recoverProxy(true));
  addEventListener('online', () => recoverProxy(true));
  addEventListener('focus', () => recoverProxy(false));
  addEventListener('pointerdown', () => recoverProxy(false), { capture: true, passive: true });
  addEventListener('keydown', () => recoverProxy(false), { capture: true, passive: true });
})();
/* P153 (owner, 1 December 2026): Insights at phone width inside the Desk. Its left pane took a quarter of the
   screen and kept it once opened; like Mail, a menu button at the top left now opens the pane, which closes when a
   page is chosen, the page outside it is tapped or Escape is pressed. Owner, 2 December 2026: the pane opens as a
   panel under the button, only as big as its items, with the names beside the icons (Insights' own "Collapse" is
   left out there); and the "Insights" drop-down at the top of the pane (Documentation, Join Telegram Group, Switch to
   Desk, Dark mode, with the app's black icon) is gone at every width: "it serves no purpose". Above the phone line
   Insights keeps its pane as it draws it otherwise. Made against Insights 3.50 (its pane is the first child of the
   app's frame, the page's own bar is a <header>, the drop-down is a menu button in the pane's first block). */
(() => {
  if (window.self === window.top || !location.pathname.startsWith('/insights') || window.__ufInsightsNarrow) return;
  window.__ufInsightsNarrow = true;
  const PHONE = '(max-width: 767.98px)', root = document.documentElement;
  const css = document.createElement('style');
  css.id = 'uf-insights-narrow';
  css.textContent = '.uf-insights-pane .uf-insights-app-menu{display:none!important}' +
    '.uf-insights-menu{display:none;align-items:center;justify-content:center;width:32px;height:32px;margin:0 6px 0 -6px;padding:0;border:0;border-radius:8px;background:transparent;color:inherit;cursor:pointer;flex-shrink:0}' +
    '.uf-insights-menu:hover{background:rgba(128,128,128,.12)}.uf-insights-menu svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round}' +
    '#uf-insights-backdrop{display:none;position:fixed;inset:0;z-index:49;background:rgba(0,0,0,.18)}' +
    '@media ' + PHONE + '{.uf-insights-menu{display:inline-flex}' +
    '.uf-insights-pane{display:none!important;position:fixed!important;top:var(--uf-insights-top,52px);left:8px;bottom:auto;height:auto!important;max-height:calc(100dvh - var(--uf-insights-top,52px) - 8px);width:max-content!important;min-width:200px;max-width:calc(100vw - 16px)!important;z-index:50;overflow-y:auto;border:1px solid var(--outline-gray-2,#e2e2e2)!important;border-radius:12px;box-shadow:0 8px 28px rgba(0,0,0,.18)}' +
    'html.uf-insights-open .uf-insights-pane{display:block!important}html.uf-insights-open #uf-insights-backdrop{display:block}' +
    '.uf-insights-pane>div{height:auto!important;width:auto!important;padding:4px 0}' +
    '.uf-insights-pane span.flex-1{width:auto!important;margin-left:.5rem!important;opacity:1!important;overflow:visible!important;white-space:nowrap}' +
    '.uf-insights-pane .uf-insights-fold{display:none!important}}';
  (document.head || root).append(css);
  const MENU = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>';
  const close = () => root.classList.remove('uf-insights-open');
  let path = location.pathname;
  const arrange = () => {
    if (location.pathname !== path) { path = location.pathname; close(); }
    const frame = document.querySelector('#app > div'), pane = frame?.firstElementChild, main = pane?.nextElementSibling;
    if (!pane || !main || !pane.classList.contains('border-r')) return;
    if (!pane.classList.contains('uf-insights-pane')) {
      pane.classList.add('uf-insights-pane');
      pane.addEventListener('click', e => { if (e.target.closest('a[href]')) setTimeout(close, 50); });
    }
    // the app's own drop-down (its logo, name and arrow) and its "Collapse"/"Expand" row, found by what they are
    const menu = pane.querySelector('button[aria-haspopup="menu"]')?.parentElement;
    if (menu && !menu.classList.contains('uf-insights-app-menu')) menu.classList.add('uf-insights-app-menu');
    for (const label of pane.querySelectorAll('span.flex-1')) {
      const row = label.closest('.cursor-pointer');
      if (row && !row.closest('a') && /^(Collapse|Expand)$/.test(label.textContent.trim()) && !row.classList.contains('uf-insights-fold')) row.classList.add('uf-insights-fold');
    }
    // the backdrop lives in the app's frame, beside the pane, so both share one stacking order
    if (!frame.querySelector(':scope > #uf-insights-backdrop')) {
      document.getElementById('uf-insights-backdrop')?.remove();
      const back = document.createElement('div'); back.id = 'uf-insights-backdrop'; back.addEventListener('click', close); frame.append(back);
    }
    const header = main.querySelector(':scope > header');
    if (header && !header.querySelector(':scope > .uf-insights-menu')) {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'uf-insights-menu'; b.title = 'Menu'; b.setAttribute('aria-label', 'Menu');
      b.innerHTML = MENU;
      b.addEventListener('click', e => {
        e.stopPropagation();
        root.style.setProperty('--uf-insights-top', Math.round(header.getBoundingClientRect().bottom + 4) + 'px');
        root.classList.toggle('uf-insights-open');
      });
      header.prepend(b);
    }
  };
  document.addEventListener('keydown', e => { if (e.key === 'Escape') close(); });
  matchMedia(PHONE).addEventListener('change', close);
  let queued = false;
  const start = () => new MutationObserver(() => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; arrange(); }); } }).observe(document.body, { childList: true, subtree: true });
  if (document.body) { start(); arrange(); } else document.addEventListener('DOMContentLoaded', () => { start(); arrange(); });
})();
