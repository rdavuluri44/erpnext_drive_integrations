/* Test-site marker (owner, 19 Nov 2026): test hostnames start with test. or test- (enforced by the renderer). */
(function(){try{if(window.top!==window||!/^test[.-]/.test(location.hostname)||document.getElementById('cloud-test-marker'))return;}catch(e){return;}var add=function(){if(document.getElementById('cloud-test-marker'))return;var s=document.createElement('style');s.textContent='#cloud-test-marker{position:fixed;top:0;left:0;right:0;height:3px;background:repeating-linear-gradient(135deg,#e8590c 0 12px,#f59f00 12px 24px);z-index:2147483647;pointer-events:none}#cloud-test-marker span{position:absolute;top:3px;left:50%;transform:translateX(-50%);background:#e8590c;color:#fff;font:600 10px/14px system-ui,sans-serif;letter-spacing:.08em;padding:0 8px;border-radius:0 0 4px 4px;opacity:.92}';var d=document.createElement('div');d.id='cloud-test-marker';d.setAttribute('aria-hidden','true');d.innerHTML='<span>TEST SITE</span>';document.head.appendChild(s);document.body.appendChild(d);};if(document.body)add();else document.addEventListener('DOMContentLoaded',add);})();
(()=>{'use strict';const FINISH='https://erp.example.com/api/method/erpnext_drive_integrations.portal.sso.finish_logout',OUT='https://erp.example.com/login?logged_out=1';const epoch=()=>document.cookie.split(';').find(v=>v.trim().startsWith('cloud_logout_epoch='))?.trim()||'';let busy=false;const initial=epoch();async function leave(initiated){if(busy)return;busy=true;document.documentElement.style.visibility='hidden';await fetch('/accounts/logout/',{credentials:'same-origin',redirect:'manual',cache:'no-store'}).catch(()=>{});if(initiated){document.cookie='cloud_logout_epoch='+crypto.randomUUID()+'; Domain=example.com; Path=/; Secure; SameSite=Lax; Max-Age=604800';if(window.self!==window.top){window.parent.postMessage({source:'cloud-session',type:'logout'},'https://erp.example.com');return;}}location.replace(initiated?FINISH:OUT);}document.addEventListener('click',e=>{const a=e.target.closest('a[href]');if(a){const u=new URL(a.href);if(u.origin===location.origin&&u.pathname==='/accounts/logout/'){e.preventDefault();e.stopImmediatePropagation();if(window.self!==window.top)void leave(true);else location.assign('https://erp.example.com/');}}},true);document.addEventListener('submit',e=>{if(new URL(e.target.action,location.href).pathname==='/accounts/logout/'){e.preventDefault();e.stopImmediatePropagation();if(window.self!==window.top)void leave(true);else location.assign('https://erp.example.com/');}},true);/* P53: sign-out lives on the Desk. Inside the Desk the row is hidden; opened on its own it becomes the way back. */const DESK='https://erp.example.com',FRAMED=window.self!==window.top,HOME='Back to home',OWN='a[href$="accounts/logout/"],form[action$="accounts/logout/"]';if(FRAMED){const s=document.createElement('style');s.id='cloud-desk-ui';s.textContent=OWN+'{display:none!important}';document.head.append(s);addEventListener('message',e=>{if(e.origin!==DESK||e.source!==window.parent||e.data?.source!=='cloud-desk')return;if(e.data.type==='unsaved?')window.parent.postMessage({source:'cloud-session',type:'unsaved',value:!!document.querySelector('pngx-document-detail form.ng-dirty')},DESK);else if(e.data.type==='signout')void leave(true);});}else{let queued=false;const relabel=()=>{queued=false;for(const el of document.querySelectorAll(OWN)){const leaf=el.matches('form')?el.querySelector('button'):el,text=leaf&&[...leaf.childNodes].reverse().find(n=>n.nodeType===3&&n.textContent.trim());if(text&&text.textContent.trim()!==HOME)text.textContent=' '+HOME;}};new MutationObserver(()=>{if(!queued){queued=true;setTimeout(relabel,150);}}).observe(document.documentElement,{childList:true,subtree:true});}const check=()=>{if(epoch()!==initial)void leave(false);};setInterval(check,500);addEventListener('pageshow',check);addEventListener('focus',check);
/* P198 (25 December 2026, replaces Ctrl+Tab as the application switcher of P277): the Desk's keys, also with the focus in
   this page: they and the release of Ctrl go to the Desk once it said that it has them; in a plain browser nothing is
   taken. "open": a link to a page here, opened in the running Desk (it asked first whether anything is unsaved). */
if(FRAMED){/* DESK-KEYS-BEGIN */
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
let keysOn=false;const toDesk=key=>{try{window.top.postMessage({source:'cloud-desk-keys',type:'key',key},DESK);}catch(_){}};addEventListener('message',e=>{if(e.origin!==DESK||e.source!==window.parent||e.data?.source!=='cloud-desk')return;if(e.data.type==='keys')keysOn=e.data.on===true;else if(e.data.type==='open'&&typeof e.data.path==='string'&&/^\/(?!\/)[^\s\\]*$/.test(e.data.path)&&new URL(e.data.path,location.href).pathname!=='/accounts/logout/')location.assign(e.data.path);});
deskField(window,()=>keysOn);addEventListener('keydown',e=>{const k=keysOn?deskKey(e):'';if(!k)return;e.preventDefault();e.stopImmediatePropagation();if(k!=='none')toDesk(k);},true);addEventListener('keyup',e=>{if(keysOn&&e.key==='Control')toDesk('ctrl-up');},true);}})();
/* P111 and P114: the DMS inside the Desk. The Desk's top bar takes the place of the green band and its logo
   (Paperless-ngx stays named, with its version, in the Desk's About); the band's search and bell are replaced by
   the Desk's, its Upload button is not replaced (the dashboard has one, and files can be dropped on any page).
   Nothing here runs when the DMS is not inside the Desk. */
(()=>{'use strict';if(window.self===window.top||window.__cloudDmsDesk)return;window.__cloudDmsDesk=true;
const DESK='https://erp.example.com';
const css=document.createElement('style');css.id='cloud-dms-desk';css.textContent=`
pngx-app-frame>nav.navbar{display:none!important}
pngx-app-frame #sidebarMenu{padding-top:0!important}
pngx-app-frame main{padding-top:14px!important}
#sidebarMenu a[href*="docs.paperless-ngx.com"],#sidebarMenu li:has(>a[href*="docs.paperless-ngx.com"]){display:none!important}
#uf-dms-menu{display:none;position:fixed;left:8px;top:8px;z-index:1040;width:36px;height:36px;padding:0;border:0;border-radius:8px;background:transparent;color:var(--bs-emphasis-color,#212529);cursor:pointer}
#uf-dms-menu:hover{background:rgba(128,128,128,.12)}
#uf-dms-menu svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round}
/* P153 (owner, 1 December 2026): at phone width the menu button sits at the top left, as Mail's does; the page starts below it.
   Owner, 2 December 2026 ("limit hamburger menu's length and width only to the menu items"): the menu opens as a panel
   under the button, only as big as its items, instead of covering the screen. */
@media(max-width:767.98px){#uf-dms-menu{display:grid;place-items:center}pngx-app-frame main{padding-top:52px!important}
pngx-app-frame #sidebarMenu.show,pngx-app-frame #sidebarMenu.collapsing{position:fixed!important;top:50px!important;left:8px!important;right:auto!important;bottom:auto!important;width:max-content!important;min-width:220px!important;max-width:calc(100vw - 16px)!important;max-height:calc(100dvh - 58px)!important;overflow-y:auto!important;z-index:1035!important;padding:0!important;border:1px solid var(--bs-border-color,#dee2e6);border-radius:12px;box-shadow:0 8px 28px rgba(0,0,0,.18)}
pngx-app-frame #sidebarMenu.show{height:auto!important}
pngx-app-frame #sidebarMenu .sidebar-sticky{height:auto!important;min-height:0!important;padding-top:.5rem!important}}
`;document.head.append(css);
const go=path=>{history.pushState({},'',path);dispatchEvent(new PopStateEvent('popstate',{state:{}}));};
const reply=(type,extra)=>window.parent.postMessage(Object.assign({source:'cloud-session',type},extra),DESK);
async function search(text,round){const items=[];try{const r=await fetch('/api/documents/?page_size=8&query='+encodeURIComponent(text),{credentials:'same-origin',headers:{Accept:'application/json; version=9'}});if(r.ok){for(const d of(await r.json()).results||[])items.push({title:String(d.title||'Document '+d.id),detail:String(d.created_date||d.created||'').slice(0,10),path:'/documents/'+encodeURIComponent(d.id)+'/details'});}}catch(_){}reply('search-results',{round,items});}
/* P53: the Desk's search box runs the DMS's own search here: its documents list, filtered by the words. */
const signedIn=()=>!location.pathname.startsWith('/accounts/')&&!!document.querySelector('pngx-app-frame');
function find(text,round){if(!signedIn()){reply('found',{round,ok:false,reason:'signed-out'});return;}const words=String(text).trim().slice(0,200);if(!words){reply('found',{round,ok:false,reason:'empty'});return;}go('/documents?query='+encodeURIComponent(words));reply('found',{round,ok:true});}
/* P53: the Desk holds a search until the app says it is ready, and asks again once it is signed in. */
let told='';const ready=()=>{const now=signedIn();if(String(now)===told)return;told=String(now);reply('ready',{signedIn:now});};ready();const readyTimer=setInterval(()=>{ready();if(told==='true')clearInterval(readyTimer);},1000);setTimeout(()=>clearInterval(readyTimer),120000);
addEventListener('message',e=>{if(e.origin!==DESK||e.source!==window.parent||e.data?.source!=='cloud-desk')return;const d=e.data;if(d.type==='find'&&typeof d.text==='string')find(d.text,d.round);else if(d.type==='search'&&typeof d.text==='string')void search(d.text,d.round);else if(d.type==='notifications?')reply('notifications',{items:[]});else if(d.type==='open'&&typeof d.path==='string'&&/^\/(?!\/)[^\s\\]*$/.test(d.path))go(d.path);else if(d.type==='look'){if([0.9,1,1.15].includes(d.font))document.documentElement.style.zoom=String(d.font);wanted=d.dark===true?'dark':'light';hold();}});
/* The DMS writes its own mode into the page when its settings arrive; the Desk's choice is put back. */
let wanted='';const hold=()=>{if(wanted&&document.documentElement.getAttribute('data-bs-theme')!==wanted)document.documentElement.setAttribute('data-bs-theme',wanted);};new MutationObserver(hold).observe(document.documentElement,{attributes:true,attributeFilter:['data-bs-theme']});
/* On a phone the band held the button that opens the left menu; a small button of ours, at the top left (P153), presses it. */
const add=()=>{if(document.getElementById('uf-dms-menu')||!document.body)return;const b=document.createElement('button');b.id='uf-dms-menu';b.type='button';b.title='Menu';b.setAttribute('aria-label','Menu');b.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>';b.addEventListener('click',()=>document.querySelector('pngx-app-frame .navbar-toggler')?.click());document.body.append(b);};
/* The panel closes when the page outside it is tapped, or a page is picked in it (owner, 2 December 2026). */
const menuOpen=()=>matchMedia('(max-width:767.98px)').matches&&!!document.querySelector('pngx-app-frame #sidebarMenu.show');
const shut=()=>{if(menuOpen())document.querySelector('pngx-app-frame .navbar-toggler')?.click();};
document.addEventListener('click',e=>{if(!menuOpen()||e.target.closest?.('#uf-dms-menu,.navbar-toggler'))return;const side=document.getElementById('sidebarMenu');
 if(!side.contains(e.target)){shut();return;}if(e.target.closest('a[href]:not(.uf-plain-link)')&&!e.target.closest('.attributes-row'))setTimeout(shut,300);},true);
if(document.body)add();else document.addEventListener('DOMContentLoaded',add);
})();
/* Owner, 28 November 2026 (P114): the DMS's left pane inside the Desk. No fold button and a narrower pane;
   Dashboard and Documents stay as they are; "Manage" and "Administration" are drop-downs like the business
   system's menu (their entries open beneath them), and "Attributes" is a drop-down of its own, as Paperless
   already draws it. The Paperless-ngx version line is not shown (owner, 2 December 2026); the Desk's About
   lists Paperless-ngx with its version. */
(()=>{'use strict';if(window.self===window.top||window.__cloudDmsMenu)return;window.__cloudDmsMenu=true;
const css=document.createElement('style');css.id='cloud-dms-menu';css.textContent=`
@media(min-width:768px){
pngx-app-frame #sidebarMenu{width:204px!important}
pngx-app-frame main.col-sidebar-expanded{flex:0 0 calc(100% - 204px)!important;max-width:calc(100% - 204px)!important;width:calc(100% - 204px)!important}
}
#sidebarMenu .sidebar-slim-toggler{display:none!important}
#sidebarMenu h6.uf-group{display:flex;align-items:center;justify-content:space-between;margin:0;padding:.45rem 1rem!important;cursor:pointer;text-transform:none;letter-spacing:0;font-size:.875rem;font-weight:500;color:inherit!important;border-radius:.375rem;user-select:none}
#sidebarMenu h6.uf-group:hover{background:rgba(128,128,128,.12)}
#sidebarMenu h6.uf-group:focus-visible{outline:2px solid #4485da;outline-offset:-2px}
#sidebarMenu h6.uf-group::after{content:"";width:7px;height:7px;border-right:1.5px solid currentColor;border-bottom:1.5px solid currentColor;transform:rotate(-45deg);transition:transform .15s;margin-right:4px;opacity:.7}
#sidebarMenu h6.uf-group[aria-expanded=true]::after{transform:rotate(45deg)}
/* Owner, 2 December 2026: "remove those up/down arrows on menu headers in full browser mode." Paperless draws a
   native caret/sort glyph on the heading; it is redundant with our own expand chevron (the ::after above). Hide any
   icon element inside our group headers; our chevron is a CSS pseudo-element and the label is a text node, so both stay. */
#sidebarMenu h6.uf-group i,#sidebarMenu h6.uf-group svg,#sidebarMenu h6.uf-group [class^="bi-"],#sidebarMenu h6.uf-group [class*=" bi-"],#sidebarMenu h6.uf-group i-bs,#sidebarMenu h6.uf-group .material-icons{display:none!important}
#sidebarMenu ul.uf-group-items>li{padding-left:.6rem}
#sidebarMenu ul.uf-group-items.uf-closed>li:not(.uf-keep){display:none!important}
#sidebarMenu ul.uf-group-items>li.uf-keep{padding-left:0}
/* Owner, 2 December 2026: "Attributes" is a header of its own after Manage. Paperless puts it inside Manage's list,
   first, so Manage's entries opened under it; it is drawn last in that list, after them. */
#sidebarMenu ul.uf-group-items{display:flex!important;flex-direction:column}
#sidebarMenu ul.uf-group-items>li.uf-keep{order:99}
#sidebarMenu .nav-group.mt-auto{margin-top:.75rem!important}
#sidebarMenu .uf-plain-link{pointer-events:none!important;cursor:default!important;text-decoration:none!important;color:inherit!important}
#sidebarMenu .uf-plain-hide{display:none!important}
/* Owner, 29 November 2026: Manage, Attributes and Administration are one group of three drop-downs with the same
   indent, spacing and arrow; no icons in Attributes. Owner, 2 December 2026: no version line in the pane. */
#sidebarMenu .nav-group:has(>h6.uf-group){margin-top:0!important;margin-bottom:0!important}
#sidebarMenu .nav-group:has(>h6.uf-group):not(.nav-group:has(>h6.uf-group)~.nav-group){margin-top:.75rem!important}
#sidebarMenu ul.uf-group-items{margin-bottom:0!important}
#sidebarMenu .nav-group:not(:has(li)):not(:has(h6)){display:none!important}
#sidebarMenu .attributes-row{display:flex;align-items:center;justify-content:space-between;margin:0;padding:.45rem 1rem;border-radius:.375rem;cursor:pointer;user-select:none;color:var(--uf-dms-head,inherit)}
#sidebarMenu .attributes-row:hover{background:rgba(128,128,128,.12)}
#sidebarMenu .attributes-row>a{padding:0!important;font-size:.875rem;font-weight:500;color:inherit!important;pointer-events:none}
#sidebarMenu .attributes-row>a .nav-link-label{margin-left:0!important}
#sidebarMenu .attributes-row pngx-bs-icon,#sidebarMenu .attributes-submenu pngx-bs-icon{display:none!important}
#sidebarMenu .attributes-expand-btn{display:none!important}
#sidebarMenu .attributes-row::after{content:"";flex:none;width:7px;height:7px;border-right:1.5px solid currentColor;border-bottom:1.5px solid currentColor;transform:rotate(-45deg);transition:transform .15s;margin-right:4px;opacity:.7}
#sidebarMenu .attributes-row.uf-open::after{transform:rotate(45deg)}
#sidebarMenu .attributes-submenu{margin-left:.6rem!important}
#sidebarMenu li.uf-version{display:none!important}
#sidebarMenu .sidebar-sticky{display:flex!important;flex-direction:column;min-height:100%}
`;document.head.append(css);
const KEY='cloud-dms-menu-open';let open={};try{open=JSON.parse(localStorage.getItem(KEY)||'{}')||{};}catch(_){}
const arrange=()=>{const side=document.getElementById('sidebarMenu');if(!side)return;
/* a pane folded earlier is opened once; its fold button is hidden */
const fold=side.querySelector('.sidebar-slim-toggler');if(fold&&side.classList.contains('slim')&&!fold.dataset.ufOpened){fold.dataset.ufOpened='1';fold.click();}
for(const heading of side.querySelectorAll('h6.sidebar-heading')){const list=heading.nextElementSibling;if(!list||list.tagName!=='UL')continue;const name=heading.textContent.trim().toLowerCase();
if(!heading.classList.contains('uf-group')){heading.classList.add('uf-group');heading.setAttribute('role','button');heading.tabIndex=0;const toggle=()=>{const opening=!open[name];if(opening){/* accordion (owner, 2 December 2026): one group open at a time */for(const k in open)open[k]=false;const r=side.querySelector('.attributes-row'),sub=r&&r.parentElement&&r.parentElement.querySelector('.attributes-submenu');if(sub&&sub.classList.contains('show'))r.querySelector('.attributes-expand-btn')?.click();}open[name]=opening;try{localStorage.setItem(KEY,JSON.stringify(open));}catch(_){}arrange();};heading.addEventListener('click',toggle);heading.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();toggle();}});}
list.classList.add('uf-group-items');
/* "Attributes" keeps its own row and its own drop-down whatever "Manage" does */
for(const li of list.children){li.classList.toggle('uf-keep',!!li.querySelector('.attributes-row'));li.classList.toggle('uf-version',/paperless-ngx v/i.test(li.textContent)&&!li.querySelector('.attributes-row'));}
/* a group holding the page that is open stays open */
const current=!!list.querySelector('li:not(.uf-keep) a.active');const shown=open[name]===true||(open[name]===undefined&&current);
list.classList.toggle('uf-closed',!shown);heading.setAttribute('aria-expanded',String(shown));}
/* Attributes: the whole row opens and closes its list, like the two headings; the arrow shows which. */
const row=side.querySelector('.attributes-row');if(row){const head=side.querySelector('h6.uf-group');if(head)side.style.setProperty('--uf-dms-head',getComputedStyle(head).color);const sub=row.parentElement?.querySelector('.attributes-submenu'),isOpen=!!sub&&sub.classList.contains('show');row.classList.toggle('uf-open',isOpen);row.setAttribute('aria-expanded',String(isOpen));
if(!row.dataset.ufToggle){row.dataset.ufToggle='1';row.setAttribute('role','button');row.tabIndex=0;const flip=e=>{if(e.target.closest&&e.target.closest('.attributes-expand-btn'))return;e.preventDefault();e.stopPropagation();const sub=row.parentElement&&row.parentElement.querySelector('.attributes-submenu'),willOpen=!(sub&&sub.classList.contains('show'));if(willOpen){/* accordion: opening Attributes closes Manage/Administration */for(const k in open)open[k]=false;try{localStorage.setItem(KEY,JSON.stringify(open));}catch(_){}}row.querySelector('.attributes-expand-btn')?.click();setTimeout(arrange,250);};row.addEventListener('click',flip,true);row.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' ')flip(e);});}}
};
let queued=false;new MutationObserver(()=>{if(!queued){queued=true;requestAnimationFrame(()=>{queued=false;arrange();});}}).observe(document.documentElement,{childList:true,subtree:true,attributes:true,attributeFilter:['class']});arrange();
})();
