'use client';
import { useEffect } from 'react';
import { useAuthStore } from '@/stores/auth-store';
import { useThemeStore } from '@/stores/theme-store';
import { DESK, logoutEpoch, markRemoteCleanup } from '@/lib/cloud-session';
export function CloudSessionGuard() {
  useEffect(() => {
    const initial = logoutEpoch(); let busy = false;
    const check = () => {
      if (busy || initial === logoutEpoch() || !useAuthStore.getState().isAuthenticated) return;
      busy = true; markRemoteCleanup();
      // Preserve drafts/offline data while revoking every authenticated account slot.
      void useAuthStore.getState().logoutAll({endProviderSession:false,keepLocalData:true});
    };
    const timer = window.setInterval(check, 500);
    window.addEventListener('focus', check); window.addEventListener('pageshow', check);
    return () => { clearInterval(timer); window.removeEventListener('focus', check); window.removeEventListener('pageshow', check); };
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
      } else if (e.data.type === 'signout') {
        if (useAuthStore.getState().isAuthenticated) void useAuthStore.getState().logoutAll();
        else window.parent.postMessage({ source: 'cloud-session', type: 'logout' }, DESK);
      } else if (e.data.type === 'look') {
        // P111: the font size and the mode (light, dark, automatic) chosen in the Desk's bar.
        if ([0.9, 1, 1.15].includes(e.data.font)) document.documentElement.style.setProperty('zoom', String(e.data.font));
        const mode = e.data.theme === 'dark' ? 'dark' : e.data.theme === 'light' ? 'light' : 'system';
        if (useThemeStore.getState().theme !== mode) useThemeStore.getState().setTheme(mode);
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
      } else if (e.data.type === 'find' && typeof e.data.text === 'string') {
        // P53 and P116 (owner, 29 November 2026): the Desk's search box with Mail chosen runs Mail's own search,
        // and Mail shows its own results in its list. Mail's own box is hidden; choosing a folder leaves the
        // search. The answer only says whether the search ran.
        const round = e.data.round, text = e.data.text.trim().slice(0, 500);
        const reply = (ok: boolean, reason?: string) =>
          window.parent.postMessage({ source: 'cloud-session', type: 'found', round, ok, ...(reason ? { reason } : {}) }, DESK);
        const waitFor = async (ok: () => boolean, ms: number) => {
          const until = Date.now() + ms;
          while (!ok() && Date.now() < until) await new Promise(resolve => window.setTimeout(resolve, 200));
          return ok();
        };
        void (async () => {
          if (!text) { reply(false, 'empty'); return; }
          // Right after the page loads the session is still being restored: wait for it a few seconds.
          if (!(await waitFor(() => !!useAuthStore.getState().client, 8000))) { reply(false, 'signed-out'); return; }
          if (!location.pathname.startsWith('/mail')) document.querySelector<HTMLElement>('[data-tour="nav-mail"]')?.click();
          if (!(await waitFor(() => location.pathname.startsWith('/mail') && !!document.querySelector('[data-search-input]'), 8000))) {
            reply(false, 'not-ready'); return;
          }
          try {
            const { useEmailStore } = await import('@/stores/email-store');
            const client = useAuthStore.getState().client;
            if (!client) { reply(false, 'signed-out'); return; }
            const store = useEmailStore.getState();
            // Every folder except Spam and Trash, whichever folder is open: the webmail's own default scope.
            store.clearSearchFilters(); store.setSearchMailboxId('');
            await store.searchEmails(client, text);
            reply(true);
          } catch { reply(false, 'failed'); }
        })();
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
    const ready = () => {
      if (framed) window.parent.postMessage({ source: 'cloud-session', type: 'ready', search: true, signedIn: !!useAuthStore.getState().client }, DESK);
    };
    let signedIn = !!useAuthStore.getState().client;
    const unsubscribe = useAuthStore.subscribe(state => {
      const now = !!state.client;
      if (now !== signedIn) { signedIn = now; if (now) ready(); }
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
    // P116 (owner, 29 November 2026): Mail's own search box, its filter button and the "/" shortcut are not used
    // inside the Desk; the Desk's search with Mail chosen runs this search ('find' above). At every width.
    const always = document.createElement('style'); always.id = 'cloud-mail-desk-search';
    always.textContent = '.uf-search-hide,[data-mobile-mail-search]{visibility:hidden!important;pointer-events:none!important}';
    document.head.appendChild(always);
    const slash = (ev: KeyboardEvent) => {
      if (ev.key !== '/' || ev.ctrlKey || ev.metaKey || ev.altKey || !location.pathname.startsWith('/mail')) return;
      const target = ev.target as HTMLElement | null;
      if (target && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName))) return;
      ev.preventDefault(); ev.stopImmediatePropagation();
    };
    window.addEventListener('keydown', slash, true);
    const wide = () => window.matchMedia('(min-width:1024px)').matches;
    const MARKS = ['uf-rail', 'uf-rail-inner', 'uf-rail-parent', 'uf-lane-settings', 'uf-lane-add', 'uf-lane-hide', 'uf-pane-row',
      'uf-collapse', 'uf-search-hide'];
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
      if (location.pathname.startsWith('/mail')) {
        document.querySelectorAll('[data-search-input]').forEach(input => mark(input.closest('form')?.parentElement, 'uf-search-hide'));
      }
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
      observer.disconnect(); sizes.disconnect(); window.removeEventListener('resize', arrange); window.removeEventListener('keydown', slash, true);
      css.remove(); always.remove();
    };
  }, []);
  return null;
}
