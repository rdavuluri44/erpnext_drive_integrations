// Our module inside the chat screen (Element Web), P73 with P111 and P53. Register entry CHAT-8.
//
// Element Web loads every folder under /modules as a module of its own plug-in interface (the image's
// 18-load-element-modules.sh adds it to config.json's "modules"). This one:
//   * draws one left pane: each space the person is in is a heading that opens a drop-down of its rooms, one-to-one
//     chats under "People", and any other room under "Other rooms"; Element's space strip, room list (with its
//     filter chips and "+"), home page buttons, settings and prompts are hidden. Element's own search stays (owner,
//     30 November 2026: "put back the apps's one search"): a "Search" button at the top of the pane opens Element's
//     search window, Ctrl+K does the same, and a room's own message search is shown;
//   * gives the sign-in and sign-out page a plain page background instead of Element's photo (owner, 30 November
//     2026: "make this white background"; P129): white in light mode, the dark canvas in dark mode, and the footer
//     ("Powered by Matrix" only; the other links are emptied in config.json) in grey on it;
//   * answers the Desk (only when the Desk frames it): "ready", the Desk's mode and font size ("look"), "unsaved?"
//     and "signout".
// It changes no file of Element's. It reads Element's own objects (window.mxMatrixClientPeg, mxSettingsStore,
// mxDispatcher), which Element publishes for debugging: an upgrade is checked against this file (CHAT-5).
const DESK = 'https://erp.example.com';
const FRAMED = window.self !== window.top;
const OPEN_KEY = 'uf-chat-open-spaces';
const STYLE = `
.mx_SpacePanel,.mx_LeftPanel_roomListContainer>:not(#uf-chat-pane),.mx_ToastContainer,
.mx_HomePage_default_buttons,.mx_HomePage_default_wrapper>*,
.mx_UserSettingsDialog,.mx_SpaceCreateMenu_wrapper{display:none!important}
.mx_AuthPage:has(.mx_CompleteSecurity_header){visibility:hidden!important}
#uf-chat-pane .uf-search{display:flex;align-items:center;gap:8px;width:100%;margin:0 0 10px;padding:7px 10px;border:1px solid var(--cpd-color-border-interactive-secondary);border-radius:8px;background:var(--cpd-color-bg-canvas-default);color:var(--cpd-color-text-secondary);font:var(--cpd-font-body-md-regular);cursor:pointer;text-align:left}
#uf-chat-pane .uf-search span{flex:1 1 auto}
#uf-chat-pane .uf-search kbd{font:inherit;font-size:12px;opacity:.8}
.mx_LeftPanel_roomListContainer{display:flex;flex-direction:column}
.mx_HomePage_default_wrapper::after{content:"Choose a room on the left.";color:var(--cpd-color-text-secondary);font:var(--cpd-font-body-lg-regular)}
.mx_AuthPage{background:var(--cpd-color-bg-canvas-default)!important}
.mx_AuthPage_modalBlur{display:none!important}
.mx_AuthFooter{background:none!important;opacity:1}
.mx_AuthFooter a:link,.mx_AuthFooter a:visited,.mx_AuthFooter a:hover{color:var(--cpd-color-text-secondary)!important}
#uf-chat-pane{flex:1 1 auto;overflow-y:auto;padding:12px 8px 16px;box-sizing:border-box;font:var(--cpd-font-body-md-regular);color:var(--cpd-color-text-primary)}
#uf-chat-pane .uf-head{display:flex;align-items:center;gap:8px;width:100%;padding:8px 10px;margin:2px 0 0;border:0;border-radius:8px;background:none;color:inherit;font:var(--cpd-font-body-md-semibold);text-align:left;cursor:pointer}
#uf-chat-pane .uf-head:hover,#uf-chat-pane .uf-room:hover{background:var(--cpd-color-bg-subtle-secondary)}
#uf-chat-pane .uf-head .uf-name{flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#uf-chat-pane .uf-chev{flex:none;width:16px;height:16px;transition:transform .15s;fill:none;stroke:currentColor;stroke-width:2}
#uf-chat-pane .uf-head[aria-expanded=true] .uf-chev{transform:rotate(90deg)}
#uf-chat-pane ul{list-style:none;margin:0 0 4px;padding:0 0 0 14px}
#uf-chat-pane ul[hidden]{display:none}
#uf-chat-pane .uf-room{display:flex;align-items:center;gap:8px;padding:6px 10px;border-radius:8px;color:inherit;text-decoration:none}
#uf-chat-pane .uf-room .uf-name{flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#uf-chat-pane .uf-room[aria-current=page]{background:var(--cpd-color-bg-action-secondary-pressed,var(--cpd-color-bg-subtle-primary));font:var(--cpd-font-body-md-semibold)}
#uf-chat-pane .uf-dot{flex:none;display:grid;place-items:center;width:22px;height:22px;border-radius:50%;background:var(--cpd-color-bg-subtle-primary);font:var(--cpd-font-body-xs-semibold);text-transform:uppercase}
#uf-chat-pane .uf-count{flex:none;min-width:18px;padding:0 6px;border-radius:9px;background:var(--cpd-color-bg-subtle-primary);font:var(--cpd-font-body-xs-semibold);line-height:18px;text-align:center}
#uf-chat-pane .uf-count.uf-loud{background:var(--cpd-color-bg-critical-primary);color:var(--cpd-color-text-on-solid-primary)}
#uf-chat-pane .uf-count.uf-invite{background:var(--cpd-color-bg-accent-rest);color:var(--cpd-color-text-on-solid-primary)}
#uf-chat-pane .uf-empty{padding:6px 10px;color:var(--cpd-color-text-secondary)}
.uf-chat-menu{display:none;align-items:center;justify-content:center;flex:none;width:36px;height:36px;margin:0 4px 0 -8px;padding:0;border:0;border-radius:8px;background:none;color:var(--cpd-color-icon-primary,currentColor);cursor:pointer}
.uf-chat-menu:hover{background:var(--cpd-color-bg-subtle-secondary)}.uf-chat-menu svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round}
#uf-chat-backdrop{display:none}
@media (max-width: 767.98px){
.uf-chat-menu{display:inline-flex}
.mx_MatrixChat>[data-group] .mx_Separator{display:none!important}
.mx_RoomHeader>div:has(>.mx_FacePile),.mx_RoomHeader>.mx_FacePile{display:none!important}
.mx_MatrixChat>[data-group]>[data-panel]:not(#left-panel){flex:1 1 auto!important;min-width:0}
.mx_MatrixChat>[data-group]>#left-panel{display:none!important}
html.uf-chat-home .mx_MatrixChat>[data-group]>#left-panel{display:flex!important;position:fixed!important;top:0;left:0;bottom:0;width:100vw!important;max-width:none!important;flex:none!important;z-index:60;background:var(--cpd-color-bg-canvas-default)}
html.uf-chat-open:not(.uf-chat-home) .mx_MatrixChat>[data-group]>#left-panel{display:flex!important;position:fixed!important;top:var(--uf-chat-top,60px);left:8px;bottom:auto;height:auto!important;max-height:calc(100dvh - var(--uf-chat-top,60px) - 8px);width:max-content!important;min-width:240px!important;max-width:min(340px,calc(100vw - 16px))!important;flex:none!important;z-index:60;overflow:hidden;background:var(--cpd-color-bg-canvas-default);border:1px solid var(--cpd-color-border-interactive-secondary);border-radius:12px;box-shadow:0 8px 28px rgba(0,0,0,.18)}
html.uf-chat-open:not(.uf-chat-home) #left-panel .mx_LeftPanel_panel,html.uf-chat-open:not(.uf-chat-home) #left-panel .mx_LeftPanel_outerWrapper,html.uf-chat-open:not(.uf-chat-home) #left-panel .mx_LeftPanel_wrapper,html.uf-chat-open:not(.uf-chat-home) #left-panel .mx_LeftPanel,html.uf-chat-open:not(.uf-chat-home) #left-panel .mx_LeftPanel_roomListContainer{height:auto!important;max-height:inherit;min-height:0!important}
html.uf-chat-open:not(.uf-chat-home) #left-panel #uf-chat-pane{max-height:calc(100dvh - var(--uf-chat-top,60px) - 10px)}
.mx_MatrixChat>[data-group]>#left-panel .mx_LeftPanel_panel,.mx_MatrixChat>[data-group]>#left-panel .mx_LeftPanel_outerWrapper,.mx_MatrixChat>[data-group]>#left-panel .mx_LeftPanel_wrapper,.mx_MatrixChat>[data-group]>#left-panel .mx_LeftPanel{width:100%!important;min-width:0!important;max-width:none!important}
html.uf-chat-open:not(.uf-chat-home) #uf-chat-backdrop{display:block;position:fixed;inset:0;z-index:59;background:rgba(0,0,0,.18)}
}
`;

const client = () => {
    try {
        const peg = window.mxMatrixClientPeg;
        return peg && (peg.get ? peg.get() : null);
    } catch (_) {
        return null;
    }
};
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
async function until(test, ms) {
    for (let waited = 0; waited <= ms; waited += 200) {
        const value = test();
        if (value) return value;
        await sleep(200);
    }
    return null;
}
const tell = (message) => {
    if (FRAMED) window.parent.postMessage({ source: 'cloud-session', ...message }, DESK);
};
// P198 (25 December 2026, replaces Ctrl+Tab as the application switcher of P277): the Desk's keys, also
// with the focus in this page. They and the release of Ctrl go to the Desk once it said that it has them (a thin client,
// the Windows client: onMessage, "keys"); in a plain browser nothing is taken.
let deskKeysOn = false;
/* DESK-KEYS-BEGIN */
function deskKey(e){const c=e.ctrlKey,a=e.altKey,s=e.shiftKey,k=e.key||'',code=e.code||'',l=k.length===1&&k<'\u0080'?k.toLowerCase():code.replace(/^Key/,'').toLowerCase();if(e.metaKey)return'';
if(k==='F5'||k==='BrowserRefresh')return a?'':'none';
if(c&&!a){if(code==='Backquote')return s?'app-previous':'app-next';if(k==='Tab')return s?'tab-previous':'tab-next';if(l==='r'||(l==='n'&&!s))return'none';}
if(a&&!c&&!s){if(code==='Space')return deskBoxAsked(e);if(k==='Home')return'home';if(k==='F4')return'none';}
return deskTyped(e);}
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
if (FRAMED) {
    const toDesk = (key) => { try { window.top.postMessage({ source: 'cloud-desk-keys', type: 'key', key }, DESK); } catch (_) { /* no Desk */ } };
    deskField(window, () => deskKeysOn);
    window.addEventListener('keydown', (event) => {
        const key = deskKeysOn ? deskKey(event) : '';
        if (!key) return;
        event.preventDefault(); event.stopImmediatePropagation(); if (key !== 'none') toDesk(key);
    }, true);
    window.addEventListener('keyup', (event) => { if (deskKeysOn && event.key === 'Control') toDesk('ctrl-up'); }, true);
}
const byName = (a, b) => (a.name || '').localeCompare(b.name || '', undefined, { sensitivity: 'base' });
const joinedOrInvited = (room) => ['join', 'invite'].includes(room.getMyMembership());

/** What the pane shows: spaces with their rooms (in the order the spaces list them), people, other rooms. */
function model(cli) {
    const rooms = cli.getRooms().filter(joinedOrInvited);
    const known = new Map(rooms.map((room) => [room.roomId, room]));
    const directEvent = cli.getAccountData && cli.getAccountData('m.direct');
    const direct = new Set(Object.values((directEvent && directEvent.getContent()) || {}).flat());
    const placed = new Set();
    const spaces = rooms.filter((room) => room.isSpaceRoom()).sort(byName).map((space) => {
        const children = space.currentState.getStateEvents('m.space.child')
            .filter((event) => Array.isArray(event.getContent().via) && event.getContent().via.length)
            .sort((a, b) => String(a.getContent().order || '').localeCompare(String(b.getContent().order || ''))
                || a.getTs() - b.getTs());
        const items = children.map((event) => known.get(event.getStateKey()))
            .filter((room) => room && !room.isSpaceRoom());
        items.forEach((room) => placed.add(room.roomId));
        return { room: space, items };
    });
    const loose = rooms.filter((room) => !room.isSpaceRoom() && !placed.has(room.roomId));
    return {
        spaces,
        people: loose.filter((room) => direct.has(room.roomId)).sort(byName),
        other: loose.filter((room) => !direct.has(room.roomId)).sort(byName),
    };
}

function currentRoomId(cli) {
    const match = /^#\/room\/([^/?]+)/.exec(location.hash);
    if (!match) return null;
    const target = decodeURIComponent(match[1]);
    if (target.startsWith('!')) return target;
    const room = cli.getRooms().find((r) => r.getCanonicalAlias() === target || r.getAltAliases().includes(target));
    return room ? room.roomId : null;
}

const unread = (room) => ({
    total: room.getUnreadNotificationCount('total') || 0,
    loud: (room.getUnreadNotificationCount('highlight') || 0) > 0,
});

function openSpaces() {
    try {
        return new Set(JSON.parse(localStorage.getItem(OPEN_KEY) || '[]'));
    } catch (_) {
        return new Set();
    }
}

function element(tag, attributes, children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attributes || {})) {
        if (key === 'text') node.textContent = value;
        else if (value !== undefined && value !== null && value !== false) node.setAttribute(key, value === true ? '' : value);
    }
    (children || []).forEach((child) => child && node.appendChild(child));
    return node;
}

const CHEVRON = '<svg class="uf-chev" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>';

function roomLink(room, current) {
    const invite = room.getMyMembership() === 'invite';
    const { total, loud } = unread(room);
    const link = element('a', {
        class: 'uf-room', href: '#/room/' + encodeURIComponent(room.roomId), 'data-room': room.roomId,
        'aria-current': room.roomId === current ? 'page' : null, title: room.name,
    }, [
        element('span', { class: 'uf-dot', 'aria-hidden': 'true', text: (room.name || '?').trim().charAt(0) }),
        element('span', { class: 'uf-name', text: room.name || '' }),
        invite ? element('span', { class: 'uf-count uf-invite', text: 'new' })
            : total ? element('span', { class: 'uf-count' + (loud ? ' uf-loud' : ''), text: String(total) }) : null,
    ]);
    return element('li', {}, [link]);
}

function group(key, name, items, current, open, total) {
    const expanded = open.has(key) || items.some((room) => room.roomId === current);
    const head = element('button', { class: 'uf-head', type: 'button', 'aria-expanded': String(expanded), 'data-space': key }, [
        element('span', { class: 'uf-name', text: name }),
        !expanded && total ? element('span', { class: 'uf-count', text: String(total) }) : null,
    ]);
    head.insertAdjacentHTML('afterbegin', CHEVRON);
    const list = element('ul', { hidden: !expanded }, items.length ? items.map((room) => roomLink(room, current))
        : [element('li', { class: 'uf-empty', text: 'No rooms yet' })]);
    return element('section', { class: 'uf-space' }, [head, list]);
}

/** Element's own search window (rooms, people and messages), as Ctrl+K opens it. */
function searchButton() {
    const button = element('button', { type: 'button', class: 'uf-search', 'aria-label': 'Search' },
        [element('span', { text: 'Search' }), element('kbd', { text: /Mac/.test(navigator.platform) ? '⌘ K' : 'Ctrl K' })]);
    button.addEventListener('click', (event) => {
        event.stopPropagation();
        document.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', code: 'KeyK', ctrlKey: !/Mac/.test(navigator.platform),
            metaKey: /Mac/.test(navigator.platform), bubbles: true }));
    });
    return button;
}

let pane = null;
let queued = false;
function render() {
    queued = false;
    const cli = client();
    const host = document.querySelector('.mx_LeftPanel_roomListContainer');
    if (!cli || !host || !cli.getUserId()) return;
    if (!pane || !pane.isConnected) {
        pane = element('nav', { id: 'uf-chat-pane', 'aria-label': 'Chat' });
        pane.addEventListener('click', onPaneClick);
    }
    if (pane.parentElement !== host) host.insertBefore(pane, host.firstChild);
    const current = currentRoomId(cli);
    const open = openSpaces();
    const { spaces, people, other } = model(cli);
    const sections = spaces.map(({ room, items }) => group(room.roomId, room.name, items, current, open,
        items.reduce((sum, item) => sum + unread(item).total + (item.getMyMembership() === 'invite' ? 1 : 0), 0)));
    if (people.length) sections.push(group('people', 'People', people, current, open, people.reduce((s, r) => s + unread(r).total, 0)));
    if (other.length) sections.push(group('other', 'Other rooms', other, current, open, other.reduce((s, r) => s + unread(r).total, 0)));
    if (!sections.length) sections.push(element('p', { class: 'uf-empty', text: 'You are not in any room yet.' }));
    pane.replaceChildren(searchButton(), ...sections);
    // A space has no page of its own here: opening one shows the home view and its drop-down instead.
    const shown = current && cli.getRoom(current);
    if (shown && shown.isSpaceRoom()) location.hash = '#/home';
}
const schedule = () => {
    if (!queued) {
        queued = true;
        requestAnimationFrame(render);
    }
};

function onPaneClick(event) {
    const head = event.target.closest('.uf-head');
    if (head) {
        const open = openSpaces();
        const key = head.dataset.space;
        if (head.getAttribute('aria-expanded') === 'true') open.delete(key);
        else open.add(key);
        localStorage.setItem(OPEN_KEY, JSON.stringify([...open]));
        schedule();
        return;
    }
    const link = event.target.closest('.uf-room');
    const cli = client();
    if (!link || !cli) return;
    const room = cli.getRoom(link.dataset.room);
    if (room && room.getMyMembership() === 'invite') {
        event.preventDefault();
        cli.joinRoom(room.roomId).then(() => { location.hash = '#/room/' + encodeURIComponent(room.roomId); }).catch(() => undefined);
    }
}

/** Element's own settings and "create" dialogs are not for people here: close them if opened. */
let skippingIdentity = false;
function closeUnwanted() {
    // P139 (owner, 1 December 2026, "chat error"): an account that has device-identity keys (made by an older device)
    // gets Element's "Confirm your digital identity" step after every new sign-in. No room is encrypted (CHAT-2), so
    // the step protects nothing: it is finished the way its own close button finishes it (force_verification is off).
    const finish = window.matrixChat && window.matrixChat.onCompleteSecurityE2eSetupFinished;
    if (!skippingIdentity && typeof finish === 'function' && document.querySelector('.mx_CompleteSecurity_header')) {
        skippingIdentity = true;
        Promise.resolve().then(() => finish.call(window.matrixChat)).catch(() => undefined)
            .finally(() => { skippingIdentity = false; });
    }
    for (const dialog of document.querySelectorAll('.mx_UserSettingsDialog,.mx_CreateRoomDialog,.mx_SpaceCreateMenu')) {
        const cancel = dialog.querySelector('.mx_Dialog_cancelButton');
        if (cancel) cancel.click();
        else dialog.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', bubbles: true }));
    }
}
window.addEventListener('keydown', (event) => {
    // Ctrl+, (settings) does nothing here; Ctrl+K opens Element's own search.
    if ((event.ctrlKey || event.metaKey) && event.key === ',') {
        event.preventDefault();
        event.stopImmediatePropagation();
    }
}, true);

// The Desk's mode and font size, as Element's own settings on this device.
let wantedLook = null;
function applyLook() {
    const store = window.mxSettingsStore;
    if (!wantedLook || !store) return;
    const { font, theme } = wantedLook;
    wantedLook = null;
    try {
        if ([0.9, 1, 1.15].includes(font)) store.setValue('baseFontSizeV2', null, 'device', Math.round(16 * font));
        if (theme === 'dark' || theme === 'light') {
            store.setValue('use_system_theme', null, 'device', false);
            store.setValue('theme', null, 'device', theme);
        } else {
            store.setValue('use_system_theme', null, 'device', true);
        }
    } catch (_) {
        // an older or newer Element without these settings keeps its own look
    }
}

function onMessage(event) {
    if (!FRAMED || event.origin !== DESK || event.source !== window.parent || !event.data || event.data.source !== 'cloud-desk') return;
    const data = event.data;
    if (data.type === 'keys') {
        deskKeysOn = data.on === true;
    } else if (data.type === 'open' && typeof data.path === 'string' && /^\/(#\/[^\s\\]*)?$/.test(data.path)) {
        // P198: a link to a room, opened in the running Desk; Element's own address after the #.
        if (data.path.length > 1) window.location.hash = data.path.slice(1);
    } else if (data.type === 'look') {
        wantedLook = { font: data.font, theme: data.theme };
        applyLook();
    } else if (data.type === 'notifications?') {
        // P180: unread messages and open invitations, for the Desk's Chat icon. Nothing is sent before sign-in.
        const cli = client();
        if (cli && cli.getUserId()) {
            const total = cli.getRooms().filter((room) => !room.isSpaceRoom()).reduce((sum, room) => sum +
                (room.getMyMembership() === 'invite' ? 1 : room.getMyMembership() === 'join' ? unread(room).total : 0), 0);
            tell({ type: 'notifications', unread: total,
                items: total ? [{ title: total + ' unread in chat', detail: '', path: '' }] : [] });
        }
    } else if (data.type === 'unsaved?') {
        const draft = [...document.querySelectorAll('.mx_BasicMessageComposer_input')].some((box) => (box.textContent || '').trim());
        tell({ type: 'unsaved', value: draft });
    } else if (data.type === 'signout') {
        // The Desk's one sign-out ends the chat session too (P53); there is no sign-out inside the chat screen.
        const cli = client();
        if (cli && cli.getUserId() && window.mxDispatcher) window.mxDispatcher.dispatch({ action: 'logout' });
        tell({ type: 'logout' });
    }
}

// P153 (owner, 1 December 2026): at phone width the chat looks like Mail. The narrow strip on the left ("Click or
// drag to expand") is gone and a conversation keeps the whole width (with the room list dragged open it was squeezed to
// a column one letter wide). A menu button at the start of the room's header opens the room list as a panel under the
// header, only as big as the list (owner, 2 December 2026: "limit hamburger menu's length and width only to the menu
// items"), which closes when a room is picked, the page outside it is tapped or Escape is pressed. On the chat's home page the
// room list fills the screen, as phone chat apps do. Element's panels: #left-panel, its .mx_Separator, the room's panel.
const MENU_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>';
function narrow() {
    const root = document.documentElement;
    const home = !/^#\/room\//.test(location.hash);
    root.classList.toggle('uf-chat-home', home);
    if (home) root.classList.remove('uf-chat-open');
    const header = document.querySelector('.mx_RoomHeader');
    if (header && !header.querySelector(':scope > .uf-chat-menu')) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'uf-chat-menu';
        button.title = 'Rooms';
        button.setAttribute('aria-label', 'Rooms');
        button.innerHTML = MENU_ICON;
        button.addEventListener('click', (event) => {
            event.stopPropagation();
            // the panel opens under the room's header, only as big as the list in it (owner, 2 December 2026)
            const head = button.closest('.mx_RoomHeader');
            if (head) root.style.setProperty('--uf-chat-top', Math.round(head.getBoundingClientRect().bottom + 4) + 'px');
            root.classList.toggle('uf-chat-open');
        });
        header.prepend(button);
    }
    const group = document.querySelector('.mx_MatrixChat > [data-group]');
    if (group && !group.querySelector(':scope > #uf-chat-backdrop')) {
        document.getElementById('uf-chat-backdrop')?.remove();
        const back = document.createElement('div');
        back.id = 'uf-chat-backdrop';
        back.addEventListener('click', () => root.classList.remove('uf-chat-open'));
        group.append(back);
    }
}

function start() {
    const style = document.createElement('style');
    style.id = 'uf-chat-style';
    style.textContent = STYLE;
    document.head.appendChild(style);
    window.addEventListener('message', onMessage);
    window.addEventListener('hashchange', schedule);
    window.addEventListener('hashchange', () => { document.documentElement.classList.remove('uf-chat-open'); narrow(); });
    document.addEventListener('keydown', (event) => { if (event.key === 'Escape') document.documentElement.classList.remove('uf-chat-open'); });
    // a room picked in the panel closes it, also the room already open (its address does not change)
    document.addEventListener('click', (event) => { if (event.target.closest && event.target.closest('#uf-chat-pane .uf-room')) setTimeout(() => document.documentElement.classList.remove('uf-chat-open'), 0); });
    tell({ type: 'ready', signedIn: false });
    let watched = null;
    let ready = false;
    const observer = new MutationObserver(() => {
        closeUnwanted();
        narrow();
        if (!pane || !pane.isConnected) schedule();
        applyLook();
        const cli = client();
        if (cli && cli !== watched && cli.getUserId()) {
            watched = cli;
            for (const name of ['Room', 'Room.name', 'Room.myMembership', 'Room.timeline', 'Room.receipt',
                'Room.UnreadNotifications', 'RoomState.events', 'accountData', 'deleteRoom']) cli.on(name, schedule);
            cli.on('sync', (state) => {
                if (!ready && (state === 'PREPARED' || state === 'SYNCING')) {
                    ready = true;
                    tell({ type: 'ready', signedIn: true });
                }
                schedule();
            });
            if (cli.isInitialSyncComplete && cli.isInitialSyncComplete() && !ready) {
                ready = true;
                tell({ type: 'ready', signedIn: true });
            }
            schedule();
        }
    });
    observer.observe(document.documentElement, { childList: true, subtree: true });
}

export default class CloudDesk {
    static moduleApiVersion = '^1.0.0 || ^2.0.0';

    constructor(api) {
        this.api = api;
    }

    async load() {
        start();
    }
}
