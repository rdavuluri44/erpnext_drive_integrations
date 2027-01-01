// Our module inside the chat screen (Element Web), P73 with P111 and P53. Register entry CHAT-8.
//
// Element Web loads every folder under /modules as a module of its own plug-in interface (the image's
// 18-load-element-modules.sh adds it to config.json's "modules"). This one:
//   * draws one left pane: each space the person is in is a heading that opens a drop-down of its rooms, one-to-one
//     chats under "People", and any other room under "Other rooms"; Element's space strip, room list (with its
//     filter chips and "+"), home page buttons, settings and prompts are hidden. Element's own search stays (owner,
//     30 November 2026: "put back the apps's one search"): a "Search" button at the top of the pane opens Element's
//     search window, Ctrl+K does the same, and a room's own message search is shown;
//   * shows Element's window of an incoming call, and no other of its pop-ups (owner, 31 December 2026), without the caller's
//     technical address, "Expand" and the line of who is in the call; its camera switch starts off;
//   * tells the Desk of a call that waits for an answer, for its box while another application is in front ("call", "call-end"),
//     and carries out its Join and Decline ("call-join", "call-decline");
//   * gives the sign-in and sign-out page a plain page background instead of Element's photo (owner, 30 November
//     2026: "make this white background"; P129): white in light mode, the dark canvas in dark mode, and the footer
//     ("Powered by Matrix" only; the other links are emptied in config.json) in grey on it;
//   * answers the Desk (only when the Desk frames it): "ready", the Desk's mode and font size ("look"), "unsaved?"
//     and "signout";
//   * sends files to Drive and draws them from there (P181, files.js);
//   * tells the Desk its spaces and rooms and shows the one the Desk names (P369, "tabs"), in this one running page.
// It changes no file of Element's. It reads Element's own objects (window.mxMatrixClientPeg, mxSettingsStore,
// mxDispatcher), which Element publishes for debugging: an upgrade is checked against this file (CHAT-8).
import { chatFiles, FILE_STYLE, hideSource } from './files.js';

const DESK = 'https://erp.example.com';
const FRAMED = window.self !== window.top;
const OPEN_KEY = 'uf-chat-open-spaces';
// In the Desk Chat may be hidden, and its page could still take the keyboard with this: what is typed in another app would be lost, and the Desk cannot
// always see it. The Desk itself gives Chat the keyboard when it is opened.
if (FRAMED) window.focus = () => undefined;
const STYLE = `
.mx_SpacePanel,.mx_LeftPanel_roomListContainer>:not(#uf-chat-pane),.mx_ToastContainer:not(:has(.mx_IncomingCallToast)),
.mx_ToastContainer_stacked::before,.mx_IncomingCallToast_expandButton,.mx_IncomingCallToast_AvatarWithDetails>:last-child>:last-child,
.mx_HomePage_default_buttons,.mx_HomePage_default_wrapper>*,
.mx_UserSettingsDialog,.mx_SpaceCreateMenu_wrapper{display:none!important}
.mx_ToastContainer:has(.mx_IncomingCallToast){grid-template-columns:minmax(0,1fr);max-width:min(360px,calc(100vw - 24px))}
.mx_IncomingCallToast_AvatarWithDetails[data-uf-person]>:first-child{display:none!important}
.mx_IncomingCallToast_AvatarWithDetails>:last-child{min-width:0}
.mx_IncomingCallToast_AvatarWithDetails>:first-child{flex:none}
.mx_IncomingCallToast_AvatarWithDetails>:last-child>:first-child{display:block;max-width:100%;unicode-bidi:isolate}
.mx_ToastContainer:popover-open{position:fixed;inset:12px auto auto 62px;width:auto;height:auto;margin:0;padding:0;border:0;overflow:visible;background:none}
.mx_ToastContainer:popover-open:has(.mx_IncomingCallToast_buttons button:last-child:is(:disabled,[aria-disabled=true])) .mx_Toast_toast{padding-bottom:4px}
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
html.uf-chat-one-room .mx_MatrixChat>[data-group]>#left-panel,html.uf-chat-one-room .mx_MatrixChat>[data-group]>.mx_Separator,html.uf-chat-one-room .uf-chat-menu{display:none!important}
html.uf-chat-one-room .mx_MatrixChat>[data-group]>[data-panel]:not(#left-panel){flex:1 1 auto!important;min-width:0}
@media (max-width: 767.98px){
.mx_ToastContainer{left:12px!important}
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
#uf-chat-letter{position:fixed;top:12px;left:50%;transform:translateX(-50%);z-index:200;display:flex;align-items:center;gap:10px;max-width:calc(100vw - 24px);box-sizing:border-box;padding:10px 14px;border:1px solid var(--cpd-color-border-interactive-secondary);border-radius:12px;background:var(--cpd-color-bg-canvas-default);color:var(--cpd-color-text-primary);font:var(--cpd-font-body-md-regular);box-shadow:0 4px 16px rgba(0,0,0,.2)}
#uf-chat-letter button{flex:none;padding:6px 14px;border:0;border-radius:8px;background:var(--cpd-color-bg-action-primary-rest);color:var(--cpd-color-text-on-solid-primary);font:inherit;cursor:pointer}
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
/* DESK-LINKS-BEGIN */
/* A link to another website, clicked in this page: on a thin client the browser refuses it without telling the Desk the address, so the
   page tells the Desk which host it was. Only the host leaves, never the rest of the address. A click the page keeps for itself is not told, nor one
   that no person made; an address a program opens counts only right after the person's click or key. The same
   text in Mail, Chat, Drive and the editor (tests/test_desk_outside_links.py); answers a function for addresses opened by a program. */
function deskLinks(w,on,tell){const say=u=>{if(!on())return;try{const x=new URL(u,w.location.href);if(/^https?:$/.test(x.protocol)&&x.host!==w.location.host)tell(x.hostname);}catch(_){}};
 for(const t of['click','auxclick'])w.addEventListener(t,e=>{const a=e.isTrusted&&e.button<2?e.target.closest?.('a[href],area[href]'):null;if(a)setTimeout(()=>{if(!e.defaultPrevented)say(a.getAttribute('href')||'');},0);},true);return u=>{if(w.navigator.userActivation?.isActive)say(u);};}
/* DESK-LINKS-END */
// Told only once the Desk says that it wants to hear of them (a thin client: onMessage, "links").
let deskLinksOn = false;
if (FRAMED) deskLinks(window, () => deskLinksOn, (host) => tell({ type: 'outside-link', host }));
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
/* Files go to Drive (files.js). Element makes its object for attachments when it first needs it: it is taken over then. */
const files = chatFiles({ client, send: tell });
const noSource = hideSource();
{
    let messages = window.mxContentMessages;
    files.takeAttachments(messages);
    Object.defineProperty(window, 'mxContentMessages', { configurable: true, get: () => messages,
        set(value) { messages = value; files.takeAttachments(value); } });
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

// P369 (owner, 28 December 2026): the Desk's tabs under Chat, one for each project (a space) or picked room. This page stays the only one:
// a tab only names what it shows. `round` is the Desk's last word that was carried out.
const tab = { round: 0, kind: 'all', id: '' };
const PEOPLE_IN_PROJECTS = true;     // "People" and "Other rooms" also stand below the rooms in every project's tab
const lastRoom = new Map();     // the room last open in each project, while this page runs
let toldTabs = '', tabsAsked = false, tabsTimer = 0;
const count = (room) => (room.getMyMembership() === 'invite' ? 1 : unread(room).total);
const goTo = (room) => { location.hash = '#/room/' + encodeURIComponent(room.roomId); };

function tabsNow() {
    const cli = client();
    const ready = !!(cli && cli.getUserId() && cli.isInitialSyncComplete && cli.isInitialSyncComplete());
    const answer = { type: 'tabs', ready, round: tab.round, current: { project: '', room: '' }, projects: [], rooms: [] };
    if (ready) {
        const { spaces, people, other } = model(cli);
        const now = currentRoomId(cli) || '';
        for (const { room, items } of spaces) {
            answer.projects.push({ id: room.roomId, name: room.name || '', unread: items.reduce((sum, item) => sum + count(item), 0) });
            for (const item of items) {
                if (answer.rooms.some((one) => one.id === item.roomId)) continue;    // listed in two spaces: it is one room
                answer.rooms.push({ id: item.roomId, name: item.name || '', project: room.roomId, unread: count(item) });
            }
        }
        for (const room of [...people, ...other]) answer.rooms.push({ id: room.roomId, name: room.name || '', project: '', unread: count(room) });
        const inTab = tab.kind === 'project' && spaces.find(({ room }) => room.roomId === tab.id);
        const home = inTab && inTab.items.some((item) => item.roomId === now) ? inTab : spaces.find(({ items }) => items.some((item) => item.roomId === now));
        answer.current = { project: home ? home.room.roomId : inTab ? tab.id : '', room: now };
    }
    return answer;
}
function tellTabs(onlyNew) {
    clearTimeout(tabsTimer);
    tabsTimer = 0;
    const answer = tabsNow(), text = JSON.stringify(answer);
    if (onlyNew === true && text === toldTabs) return;
    toldTabs = text;
    tell(answer);
}
/** Whenever something in the list changes, at most once a second. */
function tabsChanged() {
    if (tabsAsked && !tabsTimer) tabsTimer = setTimeout(() => tellTabs(true), 1000);
}

function showTab(data) {
    const cli = client();
    if (!cli || !Number.isSafeInteger(data.round) || data.round <= tab.round || typeof data.id !== 'string') return;
    const { spaces, people, other } = model(cli);
    const now = currentRoomId(cli);
    tab.round = data.round;     // also told when there is nothing to show, so the Desk does not wait
    setTimeout(() => tellTabs(), 0);     // the address has changed by then
    if (data.kind === 'project') {
        const project = spaces.find(({ room }) => room.roomId === data.id);
        if (!project) return;
        if (!project.items.some((room) => room.roomId === now)) {
            const room = project.items.find((one) => one.roomId === lastRoom.get(data.id)) || project.items.find((one) => one.getMyMembership() === 'join');
            if (room) goTo(room);
            else location.hash = '#/home';
        }
    } else if (data.kind === 'room') {
        const room = [...spaces.flatMap(({ items }) => items), ...people, ...other].find((one) => one.roomId === data.id);
        if (!room) return;
        if (room.roomId !== now) goTo(room);
    } else if (data.kind !== 'all') {
        return;
    }
    Object.assign(tab, { kind: data.kind, id: data.kind === 'all' ? '' : data.id });
    schedule();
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
    const all = model(cli);
    const { people, other } = all;
    // The person went to a room of another project (Element's search): the pane goes along, as the Desk's mark does.
    if (tab.kind === 'project' && !all.spaces.some(({ room, items }) => room.roomId === tab.id && items.some((item) => item.roomId === current))) {
        const there = all.spaces.find(({ items }) => items.some((item) => item.roomId === current));
        if (there) tab.id = there.room.roomId;
    }
    // In a project's tab: that project alone, open. It was left meanwhile: everything, until the Desk names another tab.
    const only = tab.kind === 'project' && all.spaces.find(({ room }) => room.roomId === tab.id);
    const spaces = only ? [only] : all.spaces;
    if (only) open.add(tab.id);
    for (const { room, items } of all.spaces) if (items.some((item) => item.roomId === current)) lastRoom.set(room.roomId, current);
    document.documentElement.classList.toggle('uf-chat-one-room', tab.kind === 'room' && tab.id === current);
    tabsChanged();
    const sections = spaces.map(({ room, items }) => group(room.roomId, room.name, items, current, open,
        items.reduce((sum, item) => sum + unread(item).total + (item.getMyMembership() === 'invite' ? 1 : 0), 0)));
    const loose = !only || PEOPLE_IN_PROJECTS;
    if (loose && people.length) sections.push(group('people', 'People', people, current, open, people.reduce((s, r) => s + unread(r).total, 0)));
    if (loose && other.length) sections.push(group('other', 'Other rooms', other, current, open, other.reduce((s, r) => s + unread(r).total, 0)));
    if (!sections.length) sections.push(element('p', { class: 'uf-empty', text: 'You are not in any room yet.' }));
    pane.replaceChildren(searchButton(), ...sections);
    // A space has no page of its own here: opening one shows the home view and its drop-down instead.
    const shown = current && cli.getRoom(current);
    if (shown && shown.isSpaceRoom()) location.hash = '#/home';
}
const schedule = () => {
    tabsChanged();     // not only in render(): while the Desk hides this frame the browser draws nothing, and the icon's number must go on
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

// Owner, 31 December 2026: "yes, camera off until the person switches it on". Element starts "Join with video" on, and Join skips the page before
// the call: the camera would start at once. Element has no setting for it, so its own switch is pressed once, before the window is painted.
const cameraSeen = new WeakSet();
function cameraOff() {
    for (const box of document.querySelectorAll('.mx_IncomingCallToast_content input[type="checkbox"]')) {
        if (cameraSeen.has(box)) continue;
        cameraSeen.add(box);
        if (box.checked) box.click();
    }
}

// Owner, 31 December 2026: a call is seen in every app of the Desk. A call is told while it waits for this person's answer: from the moment Element
// opens its window for it (so what Element does not ring for is not told) until the window is gone: answered or declined here or on another device, over,
// or its time is up. Element opens no window for a call that began before this page was loaded: that one is looked for once, after the sign-in.
const CALL = 'org.matrix.msc4075.rtc.notification', DECLINE = 'org.matrix.msc4310.rtc.decline', CALL_PRIORITY = 100;
// While the page starts Element opens windows for a moment for calls that are over: nothing is told before that look. In a room only the newest call counts:
// a missed one is announced for as long as it would have rung, and declining that one instead of the call that rings would do nothing.
const waiting = new Map();     // by the id of the event that announced the call
const callsOver = new Set();
let callsSettled = false;
let callsHeard = null, callsTimer = 0;
const callToasts = () => (window.mxToastStore ? window.mxToastStore.getToasts() : [])
    .filter((toast) => toast.priority === CALL_PRIORITY && /^call_/.test(toast.key) && toast.props && toast.props.notificationEvent);
// A call that nobody clicked for leaves its ring waiting in Element, also when the call is over: it starts together with the next call's ring, and nothing ends it
// (LegacyCallHandler.play, 1.12.38). So a sound that goes round and round is heard only while the window on top rings, and only one at a time.
let ring = null;
const ringWanted = () => {
    const top = window.mxToastStore && window.mxToastStore.getToasts()[0];
    return !!top && callToasts().includes(top) && top.props.notificationEvent.getContent().notification_type === 'ring';
};
const quiet = (sound) => {
    if (ring === sound) ring = null;
    try { sound.stop(); } catch (_) { /* not started */ }
};
if (window.AudioBufferSourceNode) {
    const { start } = window.AudioBufferSourceNode.prototype;
    window.AudioBufferSourceNode.prototype.start = function (...when) {
        start.apply(this, when);
        if (!this.loop) return;
        if (ring && ring !== this) quiet(ring);
        ring = this;
        if (!ringWanted()) quiet(this);
    };
}
// A call that still rings at the first click is heard from then on: the page asks for the sound again while it rings.
let held = null;
if (window.AudioContext) {
    const { resume } = window.AudioContext.prototype;
    window.AudioContext.prototype.resume = function () {
        if (ringWanted()) held = this;
        return resume.call(this);
    };
}
/** A call that is shown in its room lies above everything of Element's page, the window of another call too: that window goes to the browser's top layer.
 *  Element's hint under the grey Join stays below that layer: the window ends right under its buttons then. */
function aboveTheCall() {
    const box = document.querySelector('.mx_ToastContainer');
    if (!box || !box.showPopover) return;
    const up = !!box.querySelector('.mx_IncomingCallToast') && !!document.querySelector('#mx_PersistedElement_container iframe');
    if (up === box.hasAttribute('popover')) return;
    if (up) {
        box.setAttribute('popover', 'manual');
        box.showPopover();
    } else box.removeAttribute('popover');
}
/** One line of plain words, without signs that turn or hide the text around them. */
const oneLine = (text) => Array.from(String(text || '').replace(/[\u200b\u200e\u200f\u202a-\u202e\u2060-\u206f\ufeff]/g, '').replace(/[\p{Cc}\s]+/gu, ' ').trim()).slice(0, 80).join('');
/** When its ringing ends: Element's own reckoning (getNotificationEventSendTs, MAX_RING_TIME_MS), at most ten minutes. */
function ringEnds(event) {
    const { sender_ts: said, lifetime } = event.getContent(), sent = event.getTs();
    const from = Number.isFinite(said) && Math.abs(said - sent) < 15000 ? said : sent;
    return from + Math.min(Number.isFinite(lifetime) ? lifetime : 90000, 600000);
}
const inCall = (cli, room) => cli.matrixRTC.getRoomSession(room).memberships.map((one) => one.userId || one.sender);
/** Is this person in a call on this very page? */
function inCallHere(cli) {
    if (!document.querySelector('#mx_PersistedElement_container iframe')) return false;
    const mine = (one) => (one.userId || one.sender) === cli.getUserId() && one.deviceId === cli.getDeviceId();
    return cli.getRooms().some((room) => cli.matrixRTC.getRoomSession(room).memberships.some(mine));
}
function callOver(cli, call) {
    if (Date.now() >= call.ends || !cli.getRoom(call.room.roomId)) return true;
    if (!call.key && inCallHere(cli)) return true;     // without a window of Element nothing makes its Join grey
    const people = inCall(cli, call.room);
    return !people.length || people.includes(cli.getUserId());
}
function endCall(id) {
    waiting.delete(id);
    callsOver.add(id);
    tell({ type: 'call-end', id });
}
/** Between two people a call has the name of the person who calls; a room has its own name. The same for the Desk's box and for Element's window. */
function callName(cli, event, room) {
    const content = (cli.getAccountData('m.direct') || { getContent: () => ({}) }).getContent();
    const direct = Object.values(content).flat().includes(room.roomId);
    if (!direct) return { direct, name: oneLine(room.name) };
    const sender = event.getSender(), member = room.getMember(sender);
    const name = oneLine(member && member.rawDisplayName);     // `name` adds the account when two people here have the same name
    return { direct, name: !name || name === sender ? chatName(sender) : name };
}
/** Element's window writes the chat's name there, beside the chat's picture. The text is changed in place, so Element's page goes on with the same element;
 *  the picture is Element's own drawing and is left out between two people. */
function nameTheCaller() {
    const box = document.querySelector('.mx_IncomingCallToast_AvatarWithDetails>:last-child>:first-child');
    if (!box || !box.firstChild) return;
    const cli = client(), top = window.mxToastStore && window.mxToastStore.getToasts()[0];
    if (!cli || !top || !callToasts().includes(top)) return;
    const event = top.props.notificationEvent, room = cli.getRoom(event.getRoomId());
    const { direct, name } = room ? callName(cli, event, room) : {};
    box.closest('.mx_IncomingCallToast_AvatarWithDetails').toggleAttribute('data-uf-person', direct === true);
    if (direct && box.firstChild.nodeValue !== name) box.firstChild.nodeValue = name;
}
function callWaits(cli, event, key) {
    const id = event.getId(), room = cli.getRoom(event.getRoomId());
    if (!id || !room || waiting.has(id) || callsOver.has(id)) return;
    const call = { id, key, room, ends: ringEnds(event), at: event.getTs() };
    if (callOver(cli, call)) return;
    for (const other of waiting.values()) {
        if (other.room.roomId !== room.roomId) continue;
        if (other.at > call.at) return;
        endCall(other.id);
    }
    const { direct, name } = callName(cli, event, room);
    waiting.set(id, call);
    tell({ type: 'call', id, room: room.roomId, name, direct, left: call.ends - Date.now(), window: !!key });
}
/** Element's list of pop-ups changed, or a second went by while a call waits. */
function lookAtCalls() {
    const cli = client();
    if (!cli || !cli.getUserId()) return;
    const toasts = callToasts();
    if (ring && !ringWanted()) quiet(ring);
    if (!ring && held && held.state === 'suspended' && ringWanted()) held.resume().catch(() => undefined);
    for (const [id, call] of waiting) {
        if ((!call.key || toasts.some((toast) => toast.key === call.key)) && !callOver(cli, call)) continue;
        endCall(id);
    }
    if (callsSettled) for (const toast of toasts) callWaits(cli, toast.props.notificationEvent, toast.key);
    nameTheCaller();     // also when the chat gets another name while it rings: Element writes that into the same text, and no element comes or goes
    const look = waiting.size || toasts.length;
    if (look && !callsTimer) callsTimer = setInterval(lookAtCalls, 1000);
    if (!look && callsTimer) { clearInterval(callsTimer); callsTimer = 0; }
}
function hearCalls() {
    if (!FRAMED || !window.mxToastStore || callsHeard === window.mxToastStore) return;
    callsHeard = window.mxToastStore;
    callsHeard.on('update', lookAtCalls);
    lookAtCalls();
}
/** Calls that rang already when this page was loaded. */
function earlierCalls(cli) {
    if (!FRAMED) return;
    callsSettled = true;
    lookAtCalls();
    const me = cli.getUserId();
    for (const room of cli.getRooms()) {
        const events = room.getLiveTimeline().getEvents().slice(-50);
        const event = events.filter((one) => one.getType() === CALL && one.getSender() !== me).pop();
        if (!event || Date.now() >= ringEnds(event) || !inCall(cli, room).includes(event.getSender())) continue;
        if (events.some((one) => one.getType() === DECLINE && one.getSender() === me && one.relationEventId === event.getId())) continue;
        const actions = cli.getPushActionsForEvent(event);
        if (actions && actions.notify) callWaits(cli, event, '');
    }
    lookAtCalls();
}
/** Join in the Desk's box: what Join in Element's window does, always with the camera off. The Desk may have named a tab in the same moment: its room
 *  is gone to first. */
function joinCall(id) {
    const call = waiting.get(id);
    if (!call || !window.mxDispatcher) return;
    // Element lets nobody into a second call: its own button is off then, and the person sees that window.
    const join = [...document.querySelectorAll('.mx_IncomingCallToast_buttons button')].pop();
    if (join && join.disabled) return;
    setTimeout(() => {
        window.mxDispatcher.dispatch({ action: 'view_room', room_id: call.room.roomId, view_call: true, skipLobby: true, voiceOnly: true, metricsTrigger: undefined });
        if (call.key && callToasts().some((toast) => toast.key === call.key)) window.mxToastStore.dismissToast(call.key);      // one that waited behind another
    }, 150);
}
function declineCall(id) {
    const call = waiting.get(id), cli = client();
    if (!call || !cli) return;
    const top = window.mxToastStore && window.mxToastStore.getToasts()[0];
    const decline = document.querySelector('.mx_IncomingCallToast_buttons button');
    if (call.key && top && top.key === call.key && decline) { decline.click(); return; }      // its window ends the ringing too
    cli.sendRtcDecline(call.room.roomId, id).catch(() => undefined);
    endCall(id);
    if (call.key) window.mxToastStore.dismissToast(call.key);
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

// Ctrl+Shift+U, "Attach a file": Element lists the key and sends its action `upload_file`, but no part of it listens (1.12.38). So the
// key does what the paperclip does: it opens the file field of the room's message box. Where the person may not write there is nothing
// to type in; then, without an open room, or behind a dialog, the key does nothing.
window.addEventListener('keydown', (event) => {
    if (event.code !== 'KeyU' || !event.shiftKey || event.altKey || event.ctrlKey === event.metaKey) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (event.repeat || document.querySelector('.mx_Dialog_wrapper')) return;
    if (!document.querySelector('.mx_RoomView .mx_MessageComposer [contenteditable="true"]')) return;
    document.querySelector('.mx_RoomView .mx_MessageComposer ~ input[type="file"]')?.click();
}, true);

// The Desk's mode and font size, as Element's own settings on this device.
let wantedLook = null;
function applyLook() {
    const store = window.mxSettingsStore;
    if (!wantedLook || !store) return;
    const { font, theme } = wantedLook;
    wantedLook = null;
    try {
        if ([0.9, 1, 1.15].includes(font)) store.setValue('fontSizeDelta', null, 'device', Math.round(16 * font) - 16);     // pixels more or less than the browser's own size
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
/** The Desk's colour theme on Element's own variables; what is red, amber or green (errors, warnings, presence) stays. */
function applyColour(name, dark) {
    const c = deskColours(name, dark);
    const values = {
        'text-primary': c.text, 'text-secondary': c.muted, 'text-action-primary': c.text, 'text-action-accent': c.link, 'text-link-external': c.link, 'text-badge-accent': c.link,
        'bg-canvas-default': c.surface, 'bg-canvas-default-level-1': c.surface, 'bg-canvas-disabled': c.canvas,
        'bg-subtle-primary': c.hover, 'bg-subtle-secondary': c.canvas, 'bg-subtle-secondary-level-0': c.canvas, 'bg-subtle-tertiary': c.canvas,
        'bg-action-primary-rest': c.button, 'bg-action-primary-hovered': c.buttonHover, 'bg-action-primary-pressed': c.buttonHover,
        'bg-action-secondary-rest': c.surface, 'bg-action-secondary-hovered': c.canvas, 'bg-action-secondary-pressed': c.hover,
        'bg-action-tertiary-rest': c.surface, 'bg-action-tertiary-hovered': c.canvas, 'bg-action-tertiary-selected': c.hover,
        'bg-accent-rest': c.button, 'bg-accent-hovered': c.buttonHover, 'bg-accent-pressed': c.buttonHover, 'bg-accent-selected': c.hover, 'bg-accent-subtle': c.canvas,
        'bg-badge-accent': c.hover, 'border-focused': c.link, 'border-interactive-primary': c.edge, 'border-interactive-secondary': c.edge,
        'border-accent-subtle': c.edge, 'border-accent-primary': c.link, 'icon-primary': c.text, 'icon-secondary': c.muted,
        'icon-accent-tertiary': c.link, 'icon-accent-primary': c.link, 'separator-primary': c.line, 'separator-secondary': c.line,
    };
    deskPaint(':root,body{' + Object.keys(values).map((key) => '--cpd-color-' + key + ':' + values[key] + '!important').join(';') + '}'
        + '#left-panel,.mx_LeftPanel,.mx_SpacePanel{background-color:' + c.side + '!important}');
}
// P17 (owner, 29 December 2026): a mail to a colleague comes here instead, with what was written ("Take me to Chat" in the webmail). The text
// stands unsent in the message field, after what is there already. The mail stays in the person's drafts.
let composer = null;            // Element's own way to put text into the message field
let letter = null;              // the text on its way, with the room and the message field that were open when it came
const BOX = '.mx_MessageComposer .mx_BasicMessageComposer_input';
function bar(text, buttons) {
    const old = document.getElementById('uf-chat-letter');
    if (old) old.remove();
    if (!text) return;
    const line = element('div', { id: 'uf-chat-letter', role: 'status', text });
    for (const [name, act] of buttons || [['OK', () => bar('')]]) {
        const button = element('button', { type: 'button', text: name });
        button.addEventListener('click', act);
        line.append(button);
    }
    document.body.append(line);
}
function notNow() { letter = null; bar('Chat is not there now. Your text is in Drafts.'); }
/** The open chat with this person, the last used first. */
function chatWith(cli, user) {
    const event = cli.getAccountData('m.direct');
    const ids = (event && event.getContent()[user]) || [];
    return ids.map((id) => cli.getRoom(id)).filter((room) => room && room.getMyMembership() === 'join'
        && ['join', 'invite'].includes((room.getMember(user) || {}).membership))
        .sort((a, b) => b.getLastActiveTimestamp() - a.getLastActiveTimestamp())[0];
}
async function noteDirect(cli, user, id) {
    const event = cli.getAccountData('m.direct');
    const all = { ...((event && event.getContent()) || {}) };
    all[user] = [id, ...(all[user] || []).filter((one) => one !== id)];
    await Promise.race([cli.setAccountData('m.direct', all), sleep(5000)]);
}
/** The chat this person has asked us into, not answered yet. */
const askedBy = (cli, user) => cli.getRooms().find((one) => one.getMyMembership() === 'invite' && one.getDMInviter() === user);
async function answer(cli, user, room) {
    await cli.joinRoom(room.roomId);
    await noteDirect(cli, user, room.roomId);
    return until(() => { const now = cli.getRoom(room.roomId); return now && now.getMyMembership() === 'join' ? now : null; }, 10000);
}
async function newChat(cli, user) {
    const made = await cli.createRoom({ preset: 'trusted_private_chat', visibility: 'private', is_direct: true, invite: [user] });
    await noteDirect(cli, user, made.room_id);
    return until(() => cli.getRoom(made.room_id), 10000);
}
/** Each room has a message field of its own, and the address is ahead of the page: the field that was open before is not this room's. */
async function writeIn(room) {
    const { text, files, box: old, room: here } = letter;
    letter = null;
    bar('');
    if (currentRoomId(client()) !== room.roomId) goTo(room);
    const box = await until(() => {
        const now = document.querySelector(BOX);
        return now && currentRoomId(client()) === room.roomId && (now !== old || here === room.roomId) ? now : null;
    }, 10000);
    if (!box || !composer) { notNow(); return; }
    await sleep(300);
    if (text) composer.insertPlaintextIntoComposer(((box.textContent || '').trim() ? '\n' : '') + text);
    if (files) bar('Your files are in Mail, under Drafts.');
}
async function takeLetter(data) {
    const cli = client();
    if (!cli || !cli.getUserId()) { notNow(); return; }
    const mine = { ...data, room: currentRoomId(cli), box: document.querySelector(BOX) };
    letter = mine;
    const user = data.name ? '@' + data.name + ':' + cli.getDomain() : '';
    if (user && user !== cli.getUserId()) {
        try {
            let room = chatWith(cli, user);
            if (!room) {
                const asked = askedBy(cli, user);
                room = await (asked ? answer(cli, user, asked) : newChat(cli, user));
            }
            if (letter !== mine) return;
            if (room) await writeIn(room);
            else notNow();
        } catch (_) { if (!letter || letter === mine) notNow(); }     // also when it broke while the text was put in
        return;
    }
    const here = mine.box && mine.room && cli.getRoom(mine.room);
    bar('Choose a chat. Your text comes with you.', [...(here ? [['This chat', () => writeIn(here)]] : []),
        ['Cancel', () => { letter = null; bar(''); }]]);
}
function letterPicked() {
    const cli = client(), room = letter && !letter.name && cli && cli.getRoom(currentRoomId(cli));
    if (room && !room.isSpaceRoom() && room.getMyMembership() === 'join') writeIn(room);
}
function onMessage(event) {
    if (!FRAMED || event.origin !== DESK || event.source !== window.parent || !event.data || event.data.source !== 'cloud-desk') return;
    const data = event.data;
    if (files.hear(data)) return;
    if (data.type === 'keys') {
        deskKeysOn = data.on === true;
    } else if (data.type === 'links') {
        deskLinksOn = data.on === true;
    } else if (data.type === 'open' && typeof data.path === 'string' && /^\/(#\/[^\s\\]*)?$/.test(data.path)) {
        // P198: a link to a room, opened in the running Desk; Element's own address after the #.
        if (data.path.length > 1) window.location.hash = data.path.slice(1);
    } else if (data.type === 'write' && typeof data.text === 'string') {
        takeLetter({ name: typeof data.name === 'string' ? data.name : '', text: data.text, files: data.files === true });
    } else if (data.type === 'tabs?') {
        tabsAsked = true;
        tellTabs();
    } else if (data.type === 'tab') {
        showTab(data);
    } else if (data.type === 'call-join' && typeof data.id === 'string') {
        joinCall(data.id);
    } else if (data.type === 'call-decline' && typeof data.id === 'string') {
        declineCall(data.id);
    } else if (data.type === 'look') {
        wantedLook = { font: data.font, theme: data.theme };
        applyLook();
        applyColour(data.colour, data.dark === true);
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

// Who is signed in here, without the server's part: the Desk compares it with its own person.
const chatName = (id) => String(id || '').replace(/^@/, '').split(':')[0];

function start() {
    const style = document.createElement('style');
    style.id = 'uf-chat-style';
    style.textContent = STYLE + FILE_STYLE;
    document.head.appendChild(style);
    window.addEventListener('message', onMessage);
    window.addEventListener('hashchange', schedule);
    window.addEventListener('hashchange', letterPicked);
    window.addEventListener('hashchange', () => { document.documentElement.classList.remove('uf-chat-open'); narrow(); });
    document.addEventListener('keydown', (event) => { if (event.key === 'Escape') document.documentElement.classList.remove('uf-chat-open'); });
    // a room picked in the panel closes it, also the room already open (its address does not change)
    document.addEventListener('click', (event) => { if (event.target.closest && event.target.closest('#uf-chat-pane .uf-room')) setTimeout(() => document.documentElement.classList.remove('uf-chat-open'), 0); });
    tell({ type: 'ready', signedIn: false });
    let watched = null;
    let ready = false;
    const observer = new MutationObserver(() => {
        closeUnwanted();
        cameraOff();
        aboveTheCall();
        nameTheCaller();
        hearCalls();
        noSource();
        narrow();
        if (!pane || !pane.isConnected) schedule();
        applyLook();
        const cli = client();
        if (cli && cli !== watched && cli.getUserId()) {
            watched = cli;
            files.takeVoice(cli, currentRoomId);
            cli.on('event', files.shortWords);
            for (const name of ['Room', 'Room.name', 'Room.myMembership', 'Room.timeline', 'Room.receipt',
                'Room.UnreadNotifications', 'RoomState.events', 'accountData', 'deleteRoom']) cli.on(name, schedule);
            cli.on('sync', (state) => {
                if (!ready && (state === 'PREPARED' || state === 'SYNCING')) {
                    ready = true;
                    tell({ type: 'ready', signedIn: true, account: chatName(cli.getUserId()) });
                    setTimeout(() => earlierCalls(cli), 1500);     // Element has worked out by then who is in which call
                }
                schedule();
            });
            if (cli.isInitialSyncComplete && cli.isInitialSyncComplete() && !ready) {
                ready = true;
                tell({ type: 'ready', signedIn: true, account: chatName(cli.getUserId()) });
                setTimeout(() => earlierCalls(cli), 1500);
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
        composer = api.composer;
    }

    async load() {
        if (this.api && this.api.customComponents) files.draw(this.api);
        start();
    }
}
