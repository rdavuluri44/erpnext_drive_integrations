'use client';
import { useEffect } from 'react';
import { useAuthStore } from '@/stores/auth-store';
import { useAccountStore } from '@/stores/account-store';
import { useThemeStore } from '@/stores/theme-store';
import { DESK, accountForDesk, keepDrafts, logoutEpoch, markRemoteCleanup } from '@/lib/cloud-session';
import { applyDeskColour } from '@/lib/desk-colours';
import { uiHooks } from '@/lib/plugin-hooks';
import type { ExternalLinkContext } from '@/lib/plugin-types';
// The Desk's keys (P198), the same text in every page the Desk shows (tests/test_desk_keys.py).
/* DESK-KEYS-BEGIN */
function deskKey(e: KeyboardEvent): string {const c=e.ctrlKey,a=e.altKey,s=e.shiftKey,k=e.key||'',code=e.code||'',l=k.length===1&&k<'\u0080'?k.toLowerCase():code.replace(/^Key/,'').toLowerCase();if(e.metaKey)return'';
if(k==='F5'||k==='BrowserRefresh')return a?'':'none';
if(c&&!a){if(code==='Backquote'||k==='Tab')return deskPopAsked(e);if(l==='r'||(l==='n'&&!s))return'none';}
if(a&&!c&&!s){if(code==='Space')return deskBoxAsked(e);if(code==='Backquote'||k==='Home')return'home';if(k==='F4')return'none';}
return deskPopped(e)||deskTyped(e);}
/* After a popup's key the Desk has the keyboard a moment later. Until then, until it says that nothing opened ('keys-free') or for 1.5
   seconds, the arrows and Escape are words for it, and Enter and Tab do nothing: none of them is a key of this page, Ctrl held or not.
   And an Enter whose press this page did not have (pressed elsewhere and still held down) does nothing here. */
let deskPopAt=-1,deskFree=false,deskEnter=false;
function deskPopAsked(e: KeyboardEvent): string {if(e.view&&e.view!==e.view.top){deskPopAt=e.timeStamp;if(!deskFree){deskFree=true;const top=e.view.top;window.addEventListener('message',m=>{if(m.source===top&&m.data?.source==='cloud-desk'&&m.data.type==='keys-free')deskPopAt=-1;});}e.view.addEventListener('blur',()=>{deskPopAt=-1;},{once:true});}return(e.code==='Backquote'?'app-':'tab-')+(e.shiftKey?'previous':'next');}
function deskPopped(e: KeyboardEvent): string {if(!e.view||e.view===e.view.top)return'';const word=!e.altKey&&deskPopAt>=0&&e.timeStamp-deskPopAt<1500?['left','right','up','down','cancel','none','none'][['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Escape','Enter','Tab'].indexOf(e.key)]:'';if(word)return word;
 if(e.key!=='Enter')return'';if(!e.repeat&&!deskEnter){deskEnter=true;e.view.addEventListener('blur',()=>{deskEnter=false;},{once:true});}return deskEnter?'':'none';}
/* After Alt+Space the box opens a moment later, once the Desk has heard of it. What is typed until it has the keyboard goes to
   the box ('type:' and the letter), never into this page, and any other key does nothing here: an Enter would confirm something. */
let deskBoxAt=-1;
function deskBoxAsked(e: KeyboardEvent): string {if(e.view&&e.view!==e.view.top){deskBoxAt=e.timeStamp;e.view.addEventListener('blur',()=>{deskBoxAt=-1;},{once:true});}return'commands';}
function deskTyped(e: KeyboardEvent): string {if(deskBoxAt<0||e.timeStamp-deskBoxAt>1500||/^(Alt|AltGraph|Control|Shift|Meta)$/.test(e.key))return'';return Array.from(e.key).length===1&&e.ctrlKey===e.altKey?'type:'+e.key:'none';}
/* The field that had the keyboard when it went to the Desk (a box, a menu): the browser forgets it, so the page takes it up again
   when the keyboard comes back, unless the person clicked. A frame in this page counts as a field. */
function deskField(w: Window, on: () => boolean): void {let left: HTMLElement | null=null,at=0,here=false;
 w.addEventListener('blur',e=>{if(e.target!==w){left=e.target as HTMLElement;at=e.timeStamp;return;}here=false;if(e.timeStamp-at>50)left=null;setTimeout(()=>{const a=w.document.activeElement as HTMLElement;if(a&&a.tagName==='IFRAME')left=a;},0);},true);
 w.addEventListener('pointerdown',()=>{left=null;},true);
 w.addEventListener('focus',e=>{if(e.target!==w){left=null;return;}here=true;setTimeout(()=>{const a=w.document.activeElement as HTMLElement,frame=!!a&&a.tagName==='IFRAME',t=frame?a:left;if(!here||!on()||!t||!t.isConnected||(a&&a!==w.document.body&&!frame))return;if(frame)t.blur();t.focus({preventScroll:true});},0);},true);}
/* DESK-KEYS-END */
/* DESK-LINKS-BEGIN */
/* A link to another website, clicked in this page: on a thin client the browser refuses it without telling the Desk the address, so the
   page tells the Desk which host it was. Only the host leaves, never the rest of the address. A click the page keeps for itself is not told, nor one
   that no person made; an address a program opens counts only right after the person's click or key. The same
   text in Mail, Chat, Drive and the editor (tests/test_desk_outside_links.py); answers a function for addresses opened by a program. */
function deskLinks(w: Window, on: () => boolean, tell: (host: string) => void): (u: string) => void {const say=(u: string)=>{if(!on())return;try{const x=new URL(u,w.location.href);if(/^https?:$/.test(x.protocol)&&x.host!==w.location.host)tell(x.hostname);}catch(_){}};
 for(const t of['click','auxclick'] as const)w.addEventListener(t,e=>{const a=e.isTrusted&&e.button<2?(e.target as Element).closest?.('a[href],area[href]'):null;if(a)setTimeout(()=>{if(!e.defaultPrevented)say(a.getAttribute('href')||'');},0);},true);return (u: string)=>{if(w.navigator.userActivation?.isActive)say(u);};}
/* DESK-LINKS-END */
export function CloudSessionGuard() {
  useEffect(() => {
    const initial = logoutEpoch(); let busy = false;
    const check = () => {
      if (busy || initial === logoutEpoch() || !useAuthStore.getState().isAuthenticated) return;
      busy = true; markRemoteCleanup();
      // Preserve drafts/offline data while revoking every authenticated account slot.
      void keepDrafts().then(() => useAuthStore.getState().logoutAll({endProviderSession:false,keepLocalData:true}));
    };
    const timer = window.setInterval(check, 500);
    window.addEventListener('focus', check); window.addEventListener('pageshow', check);
    return () => { clearInterval(timer); window.removeEventListener('focus', check); window.removeEventListener('pageshow', check); };
  }, []);
  // P198 (25 December 2026, replaces Ctrl+Tab as the application switcher of P277): the Desk's keys, also
  // with the focus in this page. They and the release of Ctrl go to the Desk once it said that it has them (a thin
  // client, the Windows client); in a plain browser nothing is taken.
  useEffect(() => {
    if (window.self === window.top) return;
    let on = false;
    const toDesk = (key: string) => { try { window.top?.postMessage({ source: 'cloud-desk-keys', type: 'key', key }, DESK); } catch { /* no Desk */ } };
    const told = (e: MessageEvent) => { if (e.origin === DESK && e.source === window.parent && e.data?.source === 'cloud-desk' && e.data.type === 'keys') on = e.data.on === true; };
    deskField(window, () => on);
    const down = (e: KeyboardEvent) => { const key = on ? deskKey(e) : ''; if (!key) return; e.preventDefault(); e.stopImmediatePropagation(); if (key !== 'none') toDesk(key); };
    const up = (e: KeyboardEvent) => { if (on && e.key === 'Control') toDesk('ctrl-up'); };
    window.addEventListener('message', told); window.addEventListener('keydown', down, true); window.addEventListener('keyup', up, true);
    return () => { window.removeEventListener('message', told); window.removeEventListener('keydown', down, true); window.removeEventListener('keyup', up, true); };
  }, []);
  // P198: links to other websites, once the Desk says that it wants to hear of them (a thin client). A mail's own text stands in a
  // frame whose clicks this page does not hear; every link there goes through upstream's hook for outside links. After the file
  // requests' own handler (order 100): a link that became a request to the sender is not told.
  useEffect(() => {
    if (window.self === window.top) return;
    let on = false; let hook: { dispose: () => void } | null = null;
    const say = deskLinks(window, () => on, (host) => window.parent.postMessage({ source: 'cloud-session', type: 'outside-link', host }, DESK));
    const told = (e: MessageEvent) => {
      if (e.origin !== DESK || e.source !== window.parent || e.data?.source !== 'cloud-desk' || e.data.type !== 'links') return;
      on = e.data.on === true;
      if (on && !hook) hook = uiHooks.onBeforeExternalLink.register('cloud-outside-link', (ctx: ExternalLinkContext) => { say(ctx.href); }, 200);
    };
    window.addEventListener('message', told);
    return () => { on = false; hook?.dispose(); window.removeEventListener('message', told); };
  }, []);
  // P53: sign-out lives on the Desk. Inside the Desk every sign-out control of this app is hidden and the
  // Desk's two questions are answered; opened on its own, the control becomes the way back to the Desk.
  useEffect(() => {
    const framed = window.self !== window.top; let queued = false;
    const own = (el: Element) => /^(sign out( of .+)?|log ?out)$/i.test((el.textContent || '').trim());
    const sweep = () => {
      queued = false;
      for (const el of Array.from(document.querySelectorAll<HTMLElement>('button,[role="menuitem"],[role="option"]'))) {
        if (el.dataset.cloudDesk || !own(el)) continue;
        el.dataset.cloudDesk = '1';
        if (framed) { el.style.display = 'none'; continue; }
        const text = Array.from(el.querySelectorAll('*')).reverse().find(n => !n.children.length && !n.closest('svg') && (n.textContent || '').trim());
        (text || el).textContent = 'Back to home';
        el.addEventListener('click', e => { e.preventDefault(); e.stopImmediatePropagation(); window.location.assign(DESK + '/'); }, true);
      }
    };
    const observer = new MutationObserver(() => { if (!queued) { queued = true; window.setTimeout(sweep, 150); } });
    observer.observe(document.body, { childList: true, subtree: true }); sweep();
    const onMessage = (e: MessageEvent) => {
      if (!framed || e.origin !== DESK || e.source !== window.parent || e.data?.source !== 'cloud-desk') return;
      if (e.data.type === 'unsaved?') {
        window.parent.postMessage({ source: 'cloud-session', type: 'unsaved', value: !!document.querySelector('[data-testid="email-composer"]') }, DESK);
      } else if (e.data.type === 'keep') {
        // P198 (29 December 2026): the Desk leaves by itself (the sign-in is over): what is being written is saved as a draft now.
        void keepDrafts().then(() => window.parent.postMessage({ source: 'cloud-session', type: 'kept' }, DESK));
      } else if (e.data.type === 'signout') {
        if (useAuthStore.getState().isAuthenticated) void useAuthStore.getState().logoutAll();
        else window.parent.postMessage({ source: 'cloud-session', type: 'logout' }, DESK);
      } else if (e.data.type === 'look') {
        // P111: the font size and the mode (light, dark, automatic) chosen in the Desk's bar.
        if ([0.9, 1, 1.15].includes(e.data.font)) document.documentElement.style.setProperty('zoom', String(e.data.font));
        const mode = e.data.theme === 'dark' ? 'dark' : e.data.theme === 'light' ? 'light' : 'system';
        if (useThemeStore.getState().theme !== mode) useThemeStore.getState().setTheme(mode);
        applyDeskColour(e.data.colour, e.data.dark === true);
      } else if (e.data.type === 'search' && typeof e.data.text === 'string') {
        // P111: the Desk's search. Mail searches with the person's own session and answers titles and paths.
        const round = e.data.round;
        const answer = (items: Array<{ title: string; detail: string; path: string }>) =>
          window.parent.postMessage({ source: 'cloud-session', type: 'search-results', round, items }, DESK);
        const client = useAuthStore.getState().client;
        if (!client) { answer([]); return; }
        client.searchEmails(e.data.text, undefined, undefined, 8).then(result => {
          const found = (result as unknown as { emails?: Array<{ id?: string; subject?: string; from?: Array<{ name?: string; email?: string }> }> }).emails || [];
          answer(found.filter(m => !!m.id).map(m => ({ title: m.subject || '(no subject)', detail: m.from?.[0]?.name || m.from?.[0]?.email || '',
            path: '/mail/message/' + encodeURIComponent(String(m.id)) })));
        }).catch(() => answer([]));
      } else if (e.data.type === 'notifications?') {
        // P111: the Desk's bell shows how many unread messages the inbox holds.
        void import('@/stores/email-store').then(m => {
          const boxes = (m.useEmailStore.getState().mailboxes as unknown as Array<{ role?: string; unreadEmails?: number }>) || [];
          const unread = boxes.filter(b => b.role === 'inbox').reduce((n, b) => n + (b.unreadEmails || 0), 0);
          window.parent.postMessage({ source: 'cloud-session', type: 'notifications',
            items: unread ? [{ title: unread + ' unread in the inbox', detail: '', path: '/mail/folder/inbox' }] : [] }, DESK);
        }).catch(() => undefined);
      } else if (e.data.type === 'open' && typeof e.data.path === 'string' && /^\/(?!\/)[^\s\\]*$/.test(e.data.path)) {
        window.location.assign(e.data.path);
      }
    };
    window.addEventListener('message', onMessage);
    // P53: the Desk holds a search for Mail until Mail says it is ready, and again once it has signed in.
    const whose = () => {
      const { client, activeAccountId } = useAuthStore.getState(), { accounts } = useAccountStore.getState();
      return accountForDesk(client, accounts.find(a => a.id === activeAccountId), accounts.length);
    };
    const ready = () => {
      if (framed) window.parent.postMessage({ source: 'cloud-session', type: 'ready', signedIn: !!useAuthStore.getState().client, account: whose() }, DESK);
    };
    let signedIn = !!useAuthStore.getState().client, account = whose();
    const unsubscribe = useAuthStore.subscribe(state => {
      const now = !!state.client, who = whose();
      // also when the account changes, or is named after the sign-in: the Desk compares it with its own person
      if (now !== signedIn || who !== account) { signedIn = now; account = who; if (now) ready(); }
    });
    ready();
    return () => { observer.disconnect(); window.removeEventListener('message', onMessage); unsubscribe(); };
  }, []);
  // P116: inside the Desk, Mail has one left pane. The narrow first pane is not drawn as a pane: its five
  // entries (mail, calendar, contacts, settings, add) sit as one row beneath the account name; its notification,
  // keyboard-shortcut and account buttons are hidden (the Desk's bar has notifications and the person's menu;
  // the shortcuts themselves keep working). The folder pane cannot be folded. On pages without a folder pane
  // (calendar, contacts, settings) the row lies across the top. Wide screens only: on a phone the webmail
  // keeps its own layout.
  useEffect(() => {
    if (window.self === window.top) return;
    const css = document.createElement('style'); css.id = 'cloud-mail-desk';
    css.textContent = '@media(min-width:1024px){' +
      '.uf-rail{width:0!important;min-width:0!important;flex:none!important;overflow:visible!important;position:static!important;background:transparent!important}' +
      '.uf-rail-inner{position:absolute!important;z-index:51;left:0;top:var(--uf-lane-top,56px);width:var(--uf-lane-width,256px);height:44px!important;' +
      'display:flex!important;flex-direction:row!important;align-items:center!important;justify-content:space-around!important;padding:0 8px!important;overflow:visible!important;box-sizing:border-box}' +
      '.uf-rail-inner>nav,.uf-rail-inner>div{display:contents!important}' +
      '.uf-rail-inner .uf-lane-hide{display:none!important}' +
      '.uf-rail-inner .uf-lane-settings{order:4}.uf-rail-inner .uf-lane-add{display:none!important}' +
      '.uf-pane-row{margin-bottom:44px!important}' +
      '.uf-collapse{display:none!important}' +
      'body.uf-lane-top .uf-rail-inner{top:var(--uf-parent-top,0px);width:100%!important;justify-content:flex-start!important;gap:6px;border-bottom:1px solid rgba(128,128,128,.25)}' +
      'body.uf-lane-top .uf-rail-parent{padding-top:44px!important;box-sizing:border-box}' +
      '}';
    document.head.appendChild(css);
    // Mail's own search box, its filters and the "/" shortcut stay as the webmail draws them (owner, 30 November 2026:
    // "put back the apps's one search"; the Desk no longer has a search box).
    const wide = () => window.matchMedia('(min-width:1024px)').matches;
    const MARKS = ['uf-rail', 'uf-rail-inner', 'uf-rail-parent', 'uf-lane-settings', 'uf-lane-add', 'uf-lane-hide', 'uf-pane-row',
      'uf-collapse'];
    const setVar = (name: string, value: string) => {
      if (document.documentElement.style.getPropertyValue(name) !== value) document.documentElement.style.setProperty(name, value);
    };
    // Each run works out which elements carry which mark and then brings the page to that: below the wide layout
    // (the webmail's compact and phone layouts draw other elements in these places) no lane marks are kept, so
    // nothing marked while the window was narrow is left on the wrong element when it is wide again (owner,
    // 29 November 2026: narrowing and widening left Mail jumbled). A class is only written when it changes, so the
    // page settles instead of observing its own changes.
    const arrange = () => {
      const want = new Map<Element, Set<string>>();
      const mark = (el: Element | null | undefined, name: string) => {
        if (!el) return;
        let names = want.get(el);
        if (!names) { names = new Set(); want.set(el, names); }
        names.add(name);
      };
      const isWide = wide();
      let laneTop = false, row: HTMLElement | null = null, pane: HTMLElement | null = null, rail: HTMLElement | null = null;
      if (!isWide) {
        // A pane folded while the window was narrow is opened again the next time it is wide.
        document.querySelectorAll<HTMLElement>('[data-uf-opened]').forEach(b => { delete b.dataset.ufOpened; });
      } else {
        const mail = document.querySelector<HTMLElement>('[data-tour="nav-mail"]');
        const nav = mail?.closest('nav'), inner = nav?.parentElement;
        rail = inner?.parentElement || null;
        if (nav && inner && rail) {
          mark(rail, 'uf-rail'); mark(inner, 'uf-rail-inner'); mark(rail.parentElement, 'uf-rail-parent');
          const settings = inner.querySelector<HTMLElement>('[data-tour="nav-settings"]');
          mark(settings, 'uf-lane-settings');
          // The first group: mail, calendar and contacts are links; its remaining button adds an application,
          // which is not offered inside the Desk (owner, 29 November 2026).
          nav.querySelectorAll('button').forEach(b => mark(b, 'uf-lane-add'));
          // Everything else in the lower group: notifications, keyboard shortcuts, the account button.
          let lower: HTMLElement | null = settings && settings.parentElement !== nav ? settings.parentElement : null;
          while (lower && lower.parentElement !== inner) lower = lower.parentElement;
          lower?.querySelectorAll('a,button').forEach(el => { if (el !== settings) mark(el, 'uf-lane-hide'); });
          // Dividers and anything else in the two groups that is not an entry.
          [nav, lower].forEach(group => Array.from(group?.children || []).forEach(el => {
            if (!el.matches('a,button') && !el.querySelector('a,button')) mark(el, 'uf-lane-hide');
          }));
          const folders = document.querySelector<HTMLElement>('[data-tour="sidebar"]'), head = folders?.parentElement?.firstElementChild;
          pane = folders?.parentElement || null;
          row = head && head !== folders ? head.firstElementChild as HTMLElement | null : null;
          laneTop = !row;
          if (row && pane) {
            mark(row, 'uf-pane-row');
            // The fold buttons are the row's buttons without a text (the account name is the other one); one of
            // them is drawn on narrow screens only.
            const folds = Array.from(row.querySelectorAll<HTMLButtonElement>('button')).filter(b => !(b.textContent || '').trim());
            const fold = folds.find(b => b.getBoundingClientRect().width > 0) || folds[0];
            // A pane folded earlier is opened once each time the window is wide, then its fold button goes.
            if (fold && pane.getBoundingClientRect().width < 160 && !fold.dataset.ufOpened) { fold.dataset.ufOpened = '1'; fold.click(); }
            folds.forEach(b => mark(b, 'uf-collapse'));
          }
        }
      }
      MARKS.forEach(name => document.querySelectorAll('.' + name).forEach(el => { if (!want.get(el)?.has(name)) el.classList.remove(name); }));
      want.forEach((names, el) => names.forEach(name => { if (!el.classList.contains(name)) el.classList.add(name); }));
      if (document.body.classList.contains('uf-lane-top') !== laneTop) document.body.classList.toggle('uf-lane-top', laneTop);
      if (rail) setVar('--uf-parent-top', Math.round(rail.parentElement?.getBoundingClientRect().top || 0) + 'px');
      if (row && pane) {
        setVar('--uf-lane-top', Math.round(row.getBoundingClientRect().bottom) + 'px');
        setVar('--uf-lane-width', Math.round(pane.getBoundingClientRect().width) + 'px');
        // The pane opens after the fold button is clicked, without a change the observer sees: its size is watched,
        // so the row is measured again once it is open (seen on the test site: a row 48 px wide after widening).
        if (sized !== pane) { sizes.disconnect(); sizes.observe(pane); sized = pane; }
      }
      // The account menu opens from the account name, below the row of entries rather than over it (owner,
      // 29 November 2026). The webmail places it under the name; it moves down by the row's height.
      const switcher = row?.querySelector<HTMLElement>('[data-testid="account-switcher"]');
      const menuId = switcher?.getAttribute('aria-controls');
      const menu = menuId ? document.getElementById(menuId) : null;
      if (menu && menu.style.marginTop !== '44px') menu.style.marginTop = '44px';
    };
    let queued = false;
    const later = () => { if (!queued) { queued = true; window.requestAnimationFrame(() => { queued = false; arrange(); }); } };
    const observer = new MutationObserver(later);
    const sizes = new ResizeObserver(later);
    let sized: Element | null = null;
    // The webmail redraws its elements and drops our marks with it, so class changes are watched too.
    observer.observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] });
    window.addEventListener('resize', arrange); arrange();
    return () => {
      observer.disconnect(); sizes.disconnect(); window.removeEventListener('resize', arrange);
      css.remove();
    };
  }, []);
  return null;
}
