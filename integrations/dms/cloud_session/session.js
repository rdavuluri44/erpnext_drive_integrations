/* Test-site marker (owner, 19 Nov 2026): test hostnames start with test. or test- (enforced by the renderer). */
(function(){try{if(window.top!==window||!/^test[.-]/.test(location.hostname)||document.getElementById('cloud-test-marker'))return;}catch(e){return;}var add=function(){if(document.getElementById('cloud-test-marker'))return;var s=document.createElement('style');s.textContent='#cloud-test-marker{position:fixed;top:0;left:0;right:0;height:3px;background:repeating-linear-gradient(135deg,#e8590c 0 12px,#f59f00 12px 24px);z-index:2147483647;pointer-events:none}#cloud-test-marker span{position:absolute;top:3px;left:50%;transform:translateX(-50%);background:#e8590c;color:#fff;font:600 10px/14px system-ui,sans-serif;letter-spacing:.08em;padding:0 8px;border-radius:0 0 4px 4px;opacity:.92}';var d=document.createElement('div');d.id='cloud-test-marker';d.setAttribute('aria-hidden','true');d.innerHTML='<span>TEST SITE</span>';document.head.appendChild(s);document.body.appendChild(d);};if(document.body)add();else document.addEventListener('DOMContentLoaded',add);})();
(()=>{'use strict';const FINISH='https://erp.example.com/api/method/erpnext_drive_integrations.portal.sso.finish_logout',OUT='https://erp.example.com/login?logged_out=1';const epoch=()=>document.cookie.split(';').find(v=>v.trim().startsWith('cloud_logout_epoch='))?.trim()||'';let busy=false;const initial=epoch();async function leave(initiated){if(busy)return;busy=true;document.documentElement.style.visibility='hidden';await fetch('/accounts/logout/',{credentials:'same-origin',redirect:'manual',cache:'no-store'}).catch(()=>{});if(initiated){document.cookie='cloud_logout_epoch='+crypto.randomUUID()+'; Domain=example.com; Path=/; Secure; SameSite=Lax; Max-Age=604800';if(window.self!==window.top){window.parent.postMessage({source:'cloud-session',type:'logout'},'https://erp.example.com');return;}}location.replace(initiated?FINISH:OUT);}document.addEventListener('click',e=>{const a=e.target.closest('a[href]');if(a){const u=new URL(a.href);if(u.origin===location.origin&&u.pathname==='/accounts/logout/'){e.preventDefault();e.stopImmediatePropagation();if(window.self!==window.top)void leave(true);else location.assign('https://erp.example.com/');}}},true);document.addEventListener('submit',e=>{if(new URL(e.target.action,location.href).pathname==='/accounts/logout/'){e.preventDefault();e.stopImmediatePropagation();if(window.self!==window.top)void leave(true);else location.assign('https://erp.example.com/');}},true);/* P53: sign-out lives on the Desk. Inside the Desk the row is hidden; opened on its own it becomes the way back. */const DESK='https://erp.example.com',FRAMED=window.self!==window.top,HOME='Back to home',OWN='a[href$="accounts/logout/"],form[action$="accounts/logout/"]';if(FRAMED){const s=document.createElement('style');s.id='cloud-desk-ui';s.textContent=OWN+'{display:none!important}';document.head.append(s);addEventListener('message',e=>{if(e.origin!==DESK||e.source!==window.parent||e.data?.source!=='cloud-desk')return;if(e.data.type==='unsaved?')window.parent.postMessage({source:'cloud-session',type:'unsaved',value:!!document.querySelector('pngx-document-detail form.ng-dirty')},DESK);else if(e.data.type==='signout')void leave(true);});}else{let queued=false;const relabel=()=>{queued=false;for(const el of document.querySelectorAll(OWN)){const leaf=el.matches('form')?el.querySelector('button'):el,text=leaf&&[...leaf.childNodes].reverse().find(n=>n.nodeType===3&&n.textContent.trim());if(text&&text.textContent.trim()!==HOME)text.textContent=' '+HOME;}};new MutationObserver(()=>{if(!queued){queued=true;setTimeout(relabel,150);}}).observe(document.documentElement,{childList:true,subtree:true});}const check=()=>{if(epoch()!==initial)void leave(false);};setInterval(check,500);addEventListener('pageshow',check);addEventListener('focus',check);})();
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
#uf-dms-menu{display:none;position:fixed;left:8px;bottom:8px;z-index:1040;width:40px;height:40px;padding:0;border:1px solid #c9d3cb;border-radius:20px;background:#fff;color:#17541f;box-shadow:0 2px 8px #0003;cursor:pointer}
#uf-dms-menu svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round}
@media(max-width:767.98px){#uf-dms-menu{display:grid;place-items:center}}
`;document.head.append(css);
const go=path=>{history.pushState({},'',path);dispatchEvent(new PopStateEvent('popstate',{state:{}}));};
const reply=(type,extra)=>window.parent.postMessage(Object.assign({source:'cloud-session',type},extra),DESK);
async function search(text,round){const items=[];try{const r=await fetch('/api/documents/?page_size=8&query='+encodeURIComponent(text),{credentials:'same-origin',headers:{Accept:'application/json; version=9'}});if(r.ok){for(const d of(await r.json()).results||[])items.push({title:String(d.title||'Document '+d.id),detail:String(d.created_date||d.created||'').slice(0,10),path:'/documents/'+encodeURIComponent(d.id)+'/details'});}}catch(_){}reply('search-results',{round,items});}
addEventListener('message',e=>{if(e.origin!==DESK||e.source!==window.parent||e.data?.source!=='cloud-desk')return;const d=e.data;if(d.type==='search'&&typeof d.text==='string')void search(d.text,d.round);else if(d.type==='notifications?')reply('notifications',{items:[]});else if(d.type==='open'&&typeof d.path==='string'&&/^\/(?!\/)[^\s\\]*$/.test(d.path))go(d.path);else if(d.type==='look'){if([0.9,1,1.15].includes(d.font))document.documentElement.style.zoom=String(d.font);wanted=d.dark===true?'dark':'light';hold();}});
/* The DMS writes its own mode into the page when its settings arrive; the Desk's choice is put back. */
let wanted='';const hold=()=>{if(wanted&&document.documentElement.getAttribute('data-bs-theme')!==wanted)document.documentElement.setAttribute('data-bs-theme',wanted);};new MutationObserver(hold).observe(document.documentElement,{attributes:true,attributeFilter:['data-bs-theme']});
/* On a phone the band held the button that opens the left menu; a small button of ours presses it. */
const add=()=>{if(document.getElementById('uf-dms-menu')||!document.body)return;const b=document.createElement('button');b.id='uf-dms-menu';b.type='button';b.title='Menu';b.setAttribute('aria-label','Menu');b.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>';b.addEventListener('click',()=>document.querySelector('pngx-app-frame .navbar-toggler')?.click());document.body.append(b);};
if(document.body)add();else document.addEventListener('DOMContentLoaded',add);
})();
/* Owner, 28 November 2026 (P114): the DMS's left pane inside the Desk. No fold button and a narrower pane;
   Dashboard and Documents stay as they are; "Manage" and "Administration" are drop-downs like the business
   system's menu (their entries open beneath them), and "Attributes" is a drop-down of its own, as Paperless
   already draws it; the last line names Paperless-ngx and its version without a link. */
(()=>{'use strict';if(window.self===window.top||window.__cloudDmsMenu)return;window.__cloudDmsMenu=true;
const css=document.createElement('style');css.id='cloud-dms-menu';css.textContent=`
@media(min-width:768px){
pngx-app-frame #sidebarMenu{width:204px!important}
pngx-app-frame main.col-sidebar-expanded{flex:0 0 calc(100% - 204px)!important;max-width:calc(100% - 204px)!important;width:calc(100% - 204px)!important}
}
#sidebarMenu .sidebar-slim-toggler{display:none!important}
#sidebarMenu h6.uf-group{display:flex;align-items:center;justify-content:space-between;margin:0;padding:.45rem 1rem!important;cursor:pointer;text-transform:none;letter-spacing:0;font-size:.875rem;font-weight:500;color:inherit!important;border-radius:.375rem;user-select:none}
#sidebarMenu h6.uf-group:hover{background:rgba(0,0,0,.05)}
#sidebarMenu h6.uf-group:focus-visible{outline:2px solid #4485da;outline-offset:-2px}
#sidebarMenu h6.uf-group::after{content:"";width:7px;height:7px;border-right:1.5px solid currentColor;border-bottom:1.5px solid currentColor;transform:rotate(-45deg);transition:transform .15s;margin-right:4px;opacity:.7}
#sidebarMenu h6.uf-group[aria-expanded=true]::after{transform:rotate(45deg)}
#sidebarMenu ul.uf-group-items>li{padding-left:.6rem}
#sidebarMenu ul.uf-group-items.uf-closed>li:not(.uf-keep){display:none!important}
#sidebarMenu ul.uf-group-items>li.uf-keep{padding-left:0}
#sidebarMenu .nav-group.mt-auto{margin-top:.75rem!important}
#sidebarMenu .uf-plain-link{pointer-events:none!important;cursor:default!important;text-decoration:none!important;color:inherit!important}
#sidebarMenu .uf-plain-hide{display:none!important}
`;document.head.append(css);
const KEY='cloud-dms-menu-open';let open={};try{open=JSON.parse(localStorage.getItem(KEY)||'{}')||{};}catch(_){}
const arrange=()=>{const side=document.getElementById('sidebarMenu');if(!side)return;
/* a pane folded earlier is opened once; its fold button is hidden */
const fold=side.querySelector('.sidebar-slim-toggler');if(fold&&side.classList.contains('slim')&&!fold.dataset.ufOpened){fold.dataset.ufOpened='1';fold.click();}
for(const heading of side.querySelectorAll('h6.sidebar-heading')){const list=heading.nextElementSibling;if(!list||list.tagName!=='UL')continue;const name=heading.textContent.trim().toLowerCase();
if(!heading.classList.contains('uf-group')){heading.classList.add('uf-group');heading.setAttribute('role','button');heading.tabIndex=0;const toggle=()=>{open[name]=!open[name];try{localStorage.setItem(KEY,JSON.stringify(open));}catch(_){}arrange();};heading.addEventListener('click',toggle);heading.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();toggle();}});}
list.classList.add('uf-group-items');
/* "Attributes" keeps its own row and its own drop-down whatever "Manage" does */
for(const li of list.children)li.classList.toggle('uf-keep',!!li.querySelector('.attributes-row')||/paperless-ngx v/i.test(li.textContent));
/* a group holding the page that is open stays open */
const current=!!list.querySelector('li:not(.uf-keep) a.active');const shown=open[name]===true||(open[name]===undefined&&current);
list.classList.toggle('uf-closed',!shown);heading.setAttribute('aria-expanded',String(shown));}
/* the last line: name and version stay, the links go */
const last=side.querySelector('.sidebar-sticky')?.lastElementChild;const foot=last&&[...last.querySelectorAll('*')].reverse().find(e=>/paperless-ngx v/i.test(e.textContent)&&e.querySelectorAll('ul,li,h6').length===0);
if(foot){if(foot.matches('a'))foot.classList.add('uf-plain-link');for(const a of foot.querySelectorAll('a,button'))a.classList.add(/paperless-ngx v/i.test(a.textContent)?'uf-plain-link':'uf-plain-hide');}};
let queued=false;new MutationObserver(()=>{if(!queued){queued=true;requestAnimationFrame(()=>{queued=false;arrange();});}}).observe(document.documentElement,{childList:true,subtree:true,attributes:true,attributeFilter:['class']});arrange();
})();
