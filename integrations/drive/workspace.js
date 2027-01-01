/* Test-site marker (owner, 19 Nov 2026): test hostnames start with test. or test- (enforced by the renderer). */
(function(){try{if(window.top!==window||!/^test[.-]/.test(location.hostname)||document.getElementById('cloud-test-marker'))return;}catch(e){return;}var add=function(){if(document.getElementById('cloud-test-marker'))return;var s=document.createElement('style');s.textContent='#cloud-test-marker{position:fixed;top:0;left:0;right:0;height:3px;background:repeating-linear-gradient(135deg,#e8590c 0 12px,#f59f00 12px 24px);z-index:2147483647;pointer-events:none}#cloud-test-marker span{position:absolute;top:3px;left:50%;transform:translateX(-50%);background:#e8590c;color:#fff;font:600 10px/14px system-ui,sans-serif;letter-spacing:.08em;padding:0 8px;border-radius:0 0 4px 4px;opacity:.92}';var d=document.createElement('div');d.id='cloud-test-marker';d.setAttribute('aria-hidden','true');d.innerHTML='<span>TEST SITE</span>';document.head.appendChild(s);document.body.appendChild(d);};if(document.body)add();else document.addEventListener('DOMContentLoaded',add);})();
/* Scoped Drive presentation and same-browser logout; no credentials leave this origin/IdP. */
(()=>{'use strict';if(window.__cloudDriveUi)return;window.__cloudDriveUi=true;
const FINISH='https://erp.example.com/api/method/erpnext_drive_integrations.portal.sso.finish_logout',OUT='https://erp.example.com/login?logged_out=1';
const epoch=()=>document.cookie.split(';').find(v=>v.trim().startsWith('cloud_logout_epoch='))?.trim()||'';const initial=epoch();let busy=false;
async function clearAuth(){const key='oc_oAuth.user:https://sso.example.com/:office-web';let user;try{user=JSON.parse(localStorage.getItem(key)||sessionStorage.getItem(key)||'null');}catch(_){}if(user?.refresh_token){try{await Promise.race([fetch('https://sso.example.com/application/o/revoke/',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:new URLSearchParams({client_id:'office-web',token:user.refresh_token,token_type_hint:'refresh_token'})}),new Promise(resolve=>setTimeout(resolve,2000))]);}catch(_){}}localStorage.removeItem(key);sessionStorage.removeItem(key);}
async function logout(initiated){if(busy)return;busy=true;if(initiated)document.cookie='cloud_logout_epoch='+crypto.randomUUID()+'; Domain=example.com; Path=/; Secure; SameSite=Lax; Max-Age=604800';document.documentElement.style.visibility='hidden';await clearAuth();if(initiated&&window.self!==window.top)window.parent.postMessage({source:'cloud-session',type:'logout'},'https://erp.example.com');else{/* nobody clicked here: no box of the browser may hold it up */if(!initiated){addEventListener('beforeunload',e=>e.stopImmediatePropagation(),true);for(const f of document.querySelectorAll('iframe'))f.remove();}location.replace(initiated?FINISH:OUT);}}
/* P53: sign-out lives on the Desk. Inside the Desk the row is hidden; opened on its own it becomes the way back. */
const DESK='https://erp.example.com',FRAMED=window.self!==window.top,HOME='Back to home';if(FRAMED)document.documentElement.classList.add('uf-in-desk');
document.addEventListener('click',e=>{if(e.target.closest('#oc-topbar-account-logout')){e.preventDefault();e.stopImmediatePropagation();if(FRAMED)void logout(true);else location.assign(DESK+'/');}},true);
addEventListener('message',e=>{if(e.origin!==DESK||e.source!==window.parent||e.data?.source!=='cloud-desk')return;if(e.data.type==='unsaved?')window.parent.postMessage({source:'cloud-session',type:'unsaved',value:!!window.__ufUnsaved?.()},DESK);else if(e.data.type==='signout')void logout(true);});
const check=()=>{if(epoch()!==initial)void logout(false);};setInterval(check,500);addEventListener('focus',check);addEventListener('pageshow',check);
const css=document.createElement('style');css.id='cloud-drive-ui';css.textContent=`
html.uf-in-desk #oc-topbar-account-logout,html.uf-in-desk li:has(>#oc-topbar-account-logout){display:none!important}
#applications-menu,#oc-topbar .oc-logo-href,#oc-topbar a[aria-label="Navigate to personal files page"],#oc-topbar a[href*="owncloud.com/web-design-feedback"]{display:none!important}
body.uf-editor #oc-topbar{height:0!important;min-height:0!important;padding:0!important;visibility:hidden;overflow:visible;flex-basis:0!important}
body.uf-editor #oc-openfile-contextmenu-trigger,body.uf-editor #app-top-bar-close{visibility:visible!important;position:fixed!important;top:2px!important;z-index:1000!important;width:28px!important;height:27px!important;min-height:0!important;padding:3px!important;background:var(--uf-editor-bg,#086b9f)!important;color:var(--uf-editor-fg,#fff)!important;border-radius:4px!important}
body.uf-editor #oc-openfile-contextmenu-trigger{right:calc(var(--uf-sidebar-width,0px) + 34px)!important}body.uf-editor #app-top-bar-close{right:calc(var(--uf-sidebar-width,0px) + 3px)!important}
body.uf-editor #external-onlyoffice{margin:0!important;width:100%!important}
body.uf-onlyoffice{--uf-editor-bg:transparent;--uf-editor-fg:rgb(56,56,56)}body.uf-onlyoffice #web-content #web-content-main .app-container{border-radius:0!important}body.uf-onlyoffice iframe[name="app-iframe"],body.uf-onlyoffice #external-onlyoffice iframe{position:fixed!important;top:0!important;left:0!important;width:calc(100vw - var(--uf-sidebar-width,0px))!important;height:100vh!important;height:100dvh!important;max-width:none!important;max-height:none!important;margin:0!important;border:0!important;border-radius:0!important;z-index:1!important}body.uf-onlyoffice [data-tippy-root]:not(:has(#oc-files-context-menu)){display:none!important}body.uf-onlyoffice #oc-openfile-contextmenu-trigger svg,body.uf-onlyoffice #app-top-bar-close svg{fill:var(--uf-editor-fg)!important;color:var(--uf-editor-fg)!important}body.uf-onlyoffice #oc-openfile-contextmenu-trigger,body.uf-onlyoffice #app-top-bar-close{top:2px!important;width:28px!important;height:28px!important;border:0!important;box-shadow:none!important;display:inline-flex!important;align-items:center!important;justify-content:center!important}body.uf-onlyoffice #oc-openfile-contextmenu-trigger:hover,body.uf-onlyoffice #app-top-bar-close:hover{background:rgba(0,0,0,.08)!important}body.uf-onlyoffice #oc-openfile-contextmenu-trigger{right:auto!important;left:46px!important}body.uf-onlyoffice #oc-openfile-contextmenu-trigger svg{width:16px!important;height:16px!important}body.uf-onlyoffice [data-tippy-root]:has(#oc-files-context-menu) .tippy-box,body.uf-onlyoffice [data-tippy-root]:has(#oc-files-context-menu) .tippy-content,body.uf-onlyoffice .oc-drop:has(#oc-files-context-menu),body.uf-onlyoffice .oc-drop:has(#oc-files-context-menu) .oc-card,body.uf-onlyoffice .oc-drop:has(#oc-files-context-menu) .oc-card-body{background:transparent!important;border:0!important;box-shadow:none!important;padding:0!important;outline:0!important}body.uf-onlyoffice #oc-files-context-menu{background:#fff!important;border:1px solid rgba(0,0,0,.15)!important;border-radius:4px!important;box-shadow:0 2px 5px rgba(0,0,0,.15)!important;padding:4px 0!important;margin:0!important;min-width:180px!important}body.uf-onlyoffice #oc-files-context-menu,body.uf-onlyoffice #oc-files-context-menu *{font-family:"Segoe UI",Arial,Helvetica,"Helvetica Neue",sans-serif!important;font-size:13px!important;font-weight:400!important;color:rgb(56,56,56)!important}body.uf-onlyoffice #oc-files-context-menu ul{margin:0!important;padding:0!important;border:0!important}body.uf-onlyoffice #oc-files-context-menu ul+ul,body.uf-onlyoffice #oc-files-context-menu hr{border:0!important;border-top:1px solid #e0e0e0!important;margin:4px 0 0!important;padding:4px 0 0!important}body.uf-onlyoffice #oc-files-context-menu li a,body.uf-onlyoffice #oc-files-context-menu li button{min-height:0!important;padding:5px 20px 5px 12px!important;gap:8px!important;border:0!important;border-radius:0!important;line-height:18px!important;width:100%!important;justify-content:flex-start!important;background:transparent!important}body.uf-onlyoffice #oc-files-context-menu li a:hover,body.uf-onlyoffice #oc-files-context-menu li button:hover{background:#e0e0e0!important}body.uf-onlyoffice #oc-files-context-menu svg{width:16px!important;height:16px!important;fill:rgb(56,56,56)!important}
body.uf-onlyoffice.uf-editor-dark{--uf-editor-fg:#e6e6e6}body.uf-onlyoffice.uf-editor-dark #oc-openfile-contextmenu-trigger:hover,body.uf-onlyoffice.uf-editor-dark #app-top-bar-close:hover{background:rgba(255,255,255,.12)!important}body.uf-onlyoffice.uf-editor-dark #oc-files-context-menu{background:#333!important;border-color:#555!important}body.uf-onlyoffice.uf-editor-dark #oc-files-context-menu,body.uf-onlyoffice.uf-editor-dark #oc-files-context-menu *{color:#e6e6e6!important}body.uf-onlyoffice.uf-editor-dark #oc-files-context-menu ul+ul,body.uf-onlyoffice.uf-editor-dark #oc-files-context-menu hr{border-top-color:#555!important}body.uf-onlyoffice.uf-editor-dark #oc-files-context-menu li a:hover,body.uf-onlyoffice.uf-editor-dark #oc-files-context-menu li button:hover{background:#4a4a4a!important}body.uf-onlyoffice.uf-editor-dark #oc-files-context-menu svg{fill:#e6e6e6!important}
body.uf-onlyoffice #app-top-bar-close{display:none!important}
body.uf-onlyoffice.uf-header #oc-openfile-contextmenu-trigger{left:var(--uf-dots-left)!important;top:var(--uf-dots-top)!important}
body.uf-onlyoffice.uf-header #oc-openfile-contextmenu-trigger svg{display:none!important}body.uf-onlyoffice.uf-header #oc-openfile-contextmenu-trigger:after{content:"";display:block!important;flex:none!important;width:3px!important;height:3px!important;min-width:3px!important;border-radius:50%!important;background:var(--uf-dots-color,var(--uf-editor-fg));box-shadow:0 -5px 0 var(--uf-dots-color,var(--uf-editor-fg)),0 5px 0 var(--uf-dots-color,var(--uf-editor-fg))}body.uf-onlyoffice:not(.uf-header):not(.uf-header-late) #oc-openfile-contextmenu-trigger{visibility:hidden!important}
body.uf-editor .oc-topbar-left{height:0!important}
body.uf-text-editor:before{pointer-events:none;content:"";position:fixed;top:0;left:0;right:0;height:34px;background:var(--uf-editor-bg,#234574);z-index:900}
body.uf-text-editor #web-content-main{padding-top:34px!important}
body.uf-text-editor #app-top-bar-resource{visibility:visible!important;position:fixed!important;top:4px;left:12px;height:26px;max-width:calc(100% - 120px);z-index:1000;color:var(--uf-editor-fg,#fff)}
body.uf-text-editor #app-top-bar-resource .oc-resource-icon-wrapper,body.uf-text-editor #app-top-bar-resource .oc-resource-indicators{display:none!important}
body.uf-text-editor #app-top-bar-resource .oc-resource-details{padding-left:0!important}
body.uf-text-editor #app-save-action{visibility:visible!important;position:fixed!important;top:2px!important;right:65px!important;z-index:1000;width:28px;height:27px;min-height:0;padding:3px;background:var(--uf-editor-bg,#234574)!important;color:var(--uf-editor-fg,#fff)!important}
`;document.head.append(css);
const dismissContext=()=>{const trigger=document.getElementById('oc-openfile-contextmenu-trigger'),drop=document.getElementById('oc-files-context-menu');if(trigger?.getAttribute('aria-expanded')!=='true')return;const instance=drop?.closest('[data-tippy-root]')?._tippy||trigger._tippy;if(instance)instance.hide();else drop?.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));};
document.addEventListener('pointerdown',e=>{if(!e.target.closest('#oc-openfile-contextmenu-trigger,#oc-files-context-menu,.oc-drop'))dismissContext();},true);
/* P111: the office editor follows Drive's mode (Drive follows the Desk's). The editor asks once before it starts;
   Drive answers, and tells every open editor again when the mode changes while a file is open. */
const darkNow=()=>{let name=null;try{name=localStorage.getItem('oc_currentThemeName');}catch(_){}if(name==='Dark Theme')return true;if(name==='Light Theme')return false;return matchMedia('(prefers-color-scheme: dark)').matches;};
const OFFICE='https://office.example.com',editorLook=dark=>document.body?.classList.toggle('uf-editor-dark',dark);window.__cloudEditorMode=dark=>{editorLook(dark);for(const f of document.querySelectorAll('iframe')){try{f.contentWindow.postMessage({source:'cloud-drive',type:'mode',dark},OFFICE);}catch(_){}}};
addEventListener('message',e=>{if(e.origin!==OFFICE||![...document.querySelectorAll('iframe')].some(f=>f.contentWindow===e.source)||e.data?.source!=='cloud-editor-ui')return;if(e.data.type==='pointerdown')dismissContext();else if(e.data.type==='close')document.getElementById('app-top-bar-close')?.click();else if(e.data.type==='header'){const{left,top}=e.data;if(Number.isFinite(left)&&Number.isFinite(top)&&left>=0&&top>=0){document.body.style.setProperty('--uf-dots-left',left+'px');document.body.style.setProperty('--uf-dots-top',top+'px');if(typeof e.data.color==='string'&&/^rgba?\([\d., ]+\)$/.test(e.data.color))document.body.style.setProperty('--uf-dots-color',e.data.color);document.body.classList.add('uf-header');}}else if(e.data.type==='mode?'){const dark=darkNow();editorLook(dark);let region='';try{region=localStorage.getItem('cloud-desk-region')||'';}catch(_){}e.source.postMessage(Object.assign({source:'cloud-drive',type:'mode',dark},/^[a-z]{2}-[A-Z]{2}$/.test(region)?{region}:{}),OFFICE);}});
let openedRoute='',closeUntil=0,lateDots=0;const update=()=>{if(!FRAMED){const out=document.getElementById('oc-topbar-account-logout'),leaf=out&&[...out.querySelectorAll('*')].find(n=>!n.children.length&&!n.closest('svg')&&n.textContent.trim());if(leaf&&leaf.textContent!==HOME)leaf.textContent=HOME;}const text=location.pathname.startsWith('/text-editor/'),onlyoffice=location.pathname.startsWith('/external-onlyoffice/'),editing=text||onlyoffice;document.body?.classList.toggle('uf-editor',editing);document.body?.classList.toggle('uf-onlyoffice',onlyoffice);document.body?.classList.toggle('uf-text-editor',text);if(text&&document.getElementById('oc-topbar')){const color=getComputedStyle(document.getElementById('oc-topbar')).backgroundColor;document.body.style.setProperty('--uf-editor-bg',color);document.body.style.setProperty('--uf-editor-fg','#fff');}if(editing&&openedRoute!==location.pathname){openedRoute=location.pathname;closeUntil=Date.now()+1800;document.body?.classList.remove('uf-header','uf-header-late');clearTimeout(lateDots);lateDots=setTimeout(()=>document.body?.classList.add('uf-header-late'),20000);}if(!editing){openedRoute='';clearTimeout(lateDots);document.body?.classList.remove('uf-header','uf-header-late');}const side=document.getElementById('app-sidebar');if(editing&&side&&Date.now()<closeUntil)side.querySelector('button[aria-label="Close file sidebar"]')?.click();const width=document.getElementById('app-sidebar')?.getBoundingClientRect().width||0;document.body?.style.setProperty('--uf-sidebar-width',width+'px');};let scheduled=false;new MutationObserver(()=>{if(!scheduled){scheduled=true;requestAnimationFrame(()=>{scheduled=false;update();});}}).observe(document.documentElement,{childList:true,subtree:true});addEventListener('popstate',update);addEventListener('resize',update);update();
})();
/* P111 and P115: Drive inside the Desk. The Desk's top bar takes the place of Drive's blue band; Preferences
   moves to the left pane, the "open side bar" button beside the view buttons, a space's top level looks like a
   folder; search and notifications answer the Desk's bar. Nothing here runs when Drive is not inside the Desk. */
(()=>{'use strict';if(window.self===window.top||window.__cloudDriveDesk)return;window.__cloudDriveDesk=true;
const DESK='https://erp.example.com';
const css=document.createElement('style');css.id='cloud-drive-desk';css.textContent=`
html.uf-in-desk body:not(.uf-editor) #web-content-header{height:0!important;min-height:0!important;max-height:0!important;padding:0!important;margin:0!important;border:0!important;overflow:visible!important;visibility:hidden!important;flex:0 0 0!important}
html.uf-in-desk.uf-search-placed body:not(.uf-editor) #files-global-search{visibility:visible!important}
html.uf-in-desk .space-header{position:absolute!important;width:0!important;height:0!important;min-height:0!important;margin:0!important;padding:0!important;overflow:visible!important;visibility:hidden!important}
html.uf-in-desk .space-header #space-context-btn{position:fixed!important;visibility:hidden!important;pointer-events:none!important}
#uf-space-menu{display:inline-flex;align-items:center;justify-content:center;width:24px;height:24px;margin-left:4px;padding:0;border:0;border-radius:5px;background:transparent;color:var(--oc-color-text-default,#041e42);cursor:pointer;vertical-align:middle}
#uf-space-menu:hover{background:var(--oc-color-background-hover,#ecebee)}#uf-space-menu svg{width:18px;height:18px;fill:currentColor}
html.uf-in-desk #web-nav-sidebar>button:first-child{display:none!important}
#uf-account-nav{position:fixed;left:8px;top:8px;bottom:8px;width:230px;z-index:3;overflow:auto;border-radius:15px 0 0 15px;background:var(--oc-color-background-default,#fff)}
#uf-account-nav #web-nav-sidebar{position:static!important;width:100%!important;height:100%}
html.uf-account #web-content-main{padding-left:246px!important}
@media(max-width:639.98px){#uf-account-nav{display:none!important}html.uf-account #web-content-main{padding-left:0!important}}
#uf-toggle-sidebar{display:inline-flex;align-items:center;justify-content:center;width:36px;height:36px;margin-right:6px;padding:0;border:0;border-radius:5px;background:transparent;color:var(--oc-color-swatch-passive-default,#4c5f79);cursor:pointer}
#uf-toggle-sidebar:hover{background:var(--oc-color-background-hover,#ecebee)}#uf-toggle-sidebar svg{width:20px;height:20px;fill:currentColor}
`;document.head.append(css);document.documentElement.classList.add('uf-in-desk');
/* P138: a page change made here keeps the record Drive's router keeps for each page (where from, where to, which
   step). An empty record made its next own page change build the address "<Drive>undefined" (owner, 1 December 2026). */
const go=path=>{const was=history.state||{},from=was.current||location.pathname+location.search+location.hash,step=typeof was.position==='number'?was.position:history.length-1;history.replaceState(Object.assign({},was,{forward:path}),'');history.pushState({back:from,current:path,forward:null,position:step+1,replaced:false,scroll:null},'',path);dispatchEvent(new PopStateEvent('popstate',{state:history.state}));};
/* P138: an expired sign-in counts as none, and Drive is asked as a script (X-Requested-With), so a refused request
   never makes the browser ask for a password. */
const token=()=>{try{for(const store of[localStorage,sessionStorage]){const key=Object.keys(store).find(k=>k.startsWith('oc_oAuth.user:'));if(key){const user=JSON.parse(store.getItem(key)||'null'),t=user?.access_token;if(t&&!(user.expires_at&&user.expires_at*1000<Date.now()+5000))return t;}}}catch(_){}return'';};
const ASKED={'X-Requested-With':'XMLHttpRequest'};
const reply=(type,extra)=>window.parent.postMessage(Object.assign({source:'cloud-session',type},extra),DESK);
const OC='http://owncloud.org/ns';
async function search(text,round){const items=[];try{const t=token(),words=String(text).replace(/["\\*<>&]/g,' ').trim();if(t&&words){const body='<?xml version="1.0"?><oc:search-files xmlns:oc="'+OC+'" xmlns:d="DAV:"><oc:search><oc:pattern>name:"*'+words+'*"</oc:pattern><oc:limit>8</oc:limit></oc:search><d:prop><oc:fileid/><oc:name/><d:resourcetype/></d:prop></oc:search-files>';const r=await fetch('/remote.php/dav/spaces/',{method:'REPORT',headers:{...ASKED,Authorization:'Bearer '+t,'Content-Type':'application/xml'},body});if(r.ok){const xml=new DOMParser().parseFromString(await r.text(),'application/xml');for(const node of xml.getElementsByTagNameNS('DAV:','response')){const id=node.getElementsByTagNameNS(OC,'fileid')[0]?.textContent||'',href=node.getElementsByTagNameNS('DAV:','href')[0]?.textContent||'';let name=node.getElementsByTagNameNS(OC,'name')[0]?.textContent||'';if(!name){try{name=decodeURIComponent(href.replace(/\/$/,'').split('/').pop());}catch(_){name=href;}}if(id&&name)items.push({title:name,detail:node.getElementsByTagNameNS('DAV:','collection').length?'Folder':'File',path:'/f/'+encodeURIComponent(id)});}}}}catch(_){}reply('search-results',{round,items});}
async function notifications(){const items=[];try{const t=token();if(t){const r=await fetch('/ocs/v2.php/apps/notifications/api/v1/notifications?format=json',{headers:{...ASKED,Authorization:'Bearer '+t}});if(r.ok){const rows=(await r.json())?.ocs?.data||[];for(const n of rows)items.push({title:String(n.subject||n.message||'Notification').slice(0,200),detail:String(n.message||'').slice(0,200),path:''});}}}catch(_){}reply('notifications',{items});}
/* P53: the Desk's search box runs Drive's own search here: Drive's results page opens in this pane. */
function find(text,round){if(!token()){reply('found',{round,ok:false,reason:'signed-out'});return;}const words=String(text).trim().slice(0,200);if(!words){reply('found',{round,ok:false,reason:'empty'});return;}const target='/files/search/list?term='+encodeURIComponent(words)+'&provider=files.sdk';go(target);/* Drive still starting up can send the page back to its first view (seen on the test site, 29 November 2026): the search is made again until it stays. */for(const ms of[1200,3000,6000])setTimeout(()=>{if(!location.pathname.startsWith('/files/search/'))go(target);},ms);reply('found',{round,ok:true});}
/* P53: the Desk holds a search until the app says it is ready, and asks again once it is signed in. */
/* who is signed in here: the Desk compares it with its own person */
const account=()=>{try{for(const s of[localStorage,sessionStorage]){const k=Object.keys(s).find(x=>x.startsWith('oc_oAuth.user:'));if(k)return String(JSON.parse(s.getItem(k)||'null')?.profile?.preferred_username||'');}}catch(_){}return'';};
let told='';const ready=()=>{const signedIn=!!token();if(String(signedIn)===told)return;told=String(signedIn);reply('ready',{signedIn,account:signedIn?account():''});};ready();const readyTimer=setInterval(()=>{ready();if(told==='true')clearInterval(readyTimer);},1000);setTimeout(()=>clearInterval(readyTimer),120000);
/* P190: a file the Desk hands over (a download on a thin client) goes into the person's own Personal space, folder
   Downloads, with their own sign-in held by this page. A name already there is never overwritten. P308: a file received
   through LocalSend goes the same way into Downloads (owner, 20 December 2026: "we already have 'Downloads' lets use it
   rather than creating another folder"; asked as 'ls-save', answered 'ls-saved'), and its answer
   waits for Drive's virus scan (owner, 20 December 2026, "go, both into this build"): every upload is held "processing"
   until oCIS's antivirus step has run (P273); meanwhile Drive answers 425 Too Early for it, an infected file is deleted
   (404), a clean one is served (200). Asked every two seconds for 30 seconds; then 'pending'. P311: the answer also
   carries the file's id from the upload's OC-FileId header (when Drive gives one), for the Desk's link in the LocalSend
   transfer record. */
async function scanned(url,auth){for(let i=0;i<15;i++){await new Promise(r=>setTimeout(r,2000));let st=0;try{st=(await fetch(url,{method:'HEAD',headers:auth})).status;}catch(_){}
 if(st===200)return'clean';if(st===404)return'infected';}return'pending';}
async function saveDownload(d,answer='download-saved',scan=false){const id=String(d.id||'').slice(0,64);const done=(ok,extra)=>reply(answer,Object.assign({id,ok},extra));
let name=String(d.name||'').replace(/[\/ -]/g,'_').replace(/^\.+/,'').slice(0,180);if(!name||!(d.buffer instanceof ArrayBuffer))return done(false,{reason:'bad-request'});
try{const t=token();if(!t)return done(false,{reason:'signed-out'});const auth={...ASKED,Authorization:'Bearer '+t};
const me=await fetch('/graph/v1.0/me/drive',{headers:auth});if(!me.ok)return done(false,{reason:'no-space'});const space=(await me.json())?.id;if(!space)return done(false,{reason:'no-space'});
const base='/dav/spaces/'+encodeURIComponent(space)+'/Downloads';const made=await fetch(base,{method:'MKCOL',headers:auth});if(![201,405].includes(made.status))return done(false,{reason:'no-folder'});
const dot=name.lastIndexOf('.'),stem=dot>0?name.slice(0,dot):name,ext=dot>0?name.slice(dot):'';
for(let n=1;n<=20;n++){const tryName=n===1?name:stem+' ('+n+')'+ext,url=base+'/'+encodeURIComponent(tryName);/* oCIS ignores If-None-Match, so a taken name is looked for first */
const seen=(await fetch(url,{method:'HEAD',headers:auth})).status;if(seen===200||(scan&&seen===425))continue;const r=await fetch(url,{method:'PUT',headers:auth,body:d.buffer});
if(r.ok&&scan){const v=await scanned(url,auth),fid=String((r.headers&&r.headers.get&&r.headers.get('OC-FileId'))||'').slice(0,200);return v==='infected'?done(false,{reason:'infected',name:tryName}):done(true,Object.assign({name:tryName,scan:v},fid?{fileId:fid}:{}));}
if(r.ok)return done(true,{name:tryName});return done(false,{reason:'upload-'+r.status});}
return done(false,{reason:'names-taken'});}catch(_){return done(false,{reason:'error'});}}
/* P219: "Add a file from Drive" for the web browser of a thin client. The Desk asks this page for the person's
   spaces, a folder's contents and a file's bytes. Every call carries the person's own sign-in, so it reaches only what
   the person may open in Drive; a path never leaves its space, and a file larger than the Desk's limit is not read. */
const SPACE_ID=/^[A-Za-z0-9$!._~:@%+-]{1,200}$/;
const webPath=p=>{if(typeof p!=='string'||p.length>1000||/[\\\u0000-\u001f]/.test(p))return null;const parts=p.split('/').filter(Boolean);return parts.every(s=>s!=='.'&&s!=='..')?parts:null;};
const webDav=(space,parts)=>'/dav/spaces/'+encodeURIComponent(space)+(parts.length?'/'+parts.map(encodeURIComponent).join('/'):'');
const plainPath=u=>{try{return decodeURIComponent(new URL(u,location.href).pathname).replace(/\/+$/,'');}catch(_){return'';}};
async function webFiles(d){const id=String(d.id||'').slice(0,64);const done=(ok,extra)=>reply('web-files',Object.assign({id,ok},extra));
try{const t=token();if(!t)return done(false,{reason:'signed-out'});const auth={...ASKED,Authorization:'Bearer '+t};
if(!d.space){const r=await fetch('/graph/v1.0/me/drives',{headers:auth});if(!r.ok)return done(false,{reason:'no-space'});const rows=(await r.json())?.value;
const items=(Array.isArray(rows)?rows:[]).filter(s=>s&&SPACE_ID.test(String(s.id||''))&&(s.driveType==='personal'||s.driveType==='project')&&!s.root?.deleted).map(s=>({name:s.driveType==='personal'?'Personal':String(s.name||'Space').slice(0,120),folder:true,size:0,space:String(s.id),path:'',first:s.driveType==='personal'?0:1})).sort((a,b)=>(a.first-b.first)||a.name.localeCompare(b.name));
return done(true,{items:items.slice(0,200)});}
const parts=webPath(d.path||'');if(!SPACE_ID.test(String(d.space))||!parts)return done(false,{reason:'bad-request'});
const url=webDav(String(d.space),parts),body='<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:oc="'+OC+'"><d:prop><d:resourcetype/><d:getcontentlength/><oc:size/><oc:name/></d:prop></d:propfind>';
const r=await fetch(url,{method:'PROPFIND',headers:{...auth,Depth:'1','Content-Type':'application/xml'},body});if(r.status===404)return done(false,{reason:'not-found'});if(!r.ok)return done(false,{reason:'list-'+r.status});
const xml=new DOMParser().parseFromString(await r.text(),'application/xml'),self=plainPath(url),items=[];
for(const node of xml.getElementsByTagNameNS('DAV:','response')){const href=node.getElementsByTagNameNS('DAV:','href')[0]?.textContent||'';if(!href||plainPath(href)===self)continue;
let name=node.getElementsByTagNameNS(OC,'name')[0]?.textContent||'';if(!name)name=plainPath(href).split('/').pop()||'';if(!name||name.includes('/')||name==='.'||name==='..')continue;
const folder=node.getElementsByTagNameNS('DAV:','collection').length>0,size=Number(node.getElementsByTagNameNS('DAV:','getcontentlength')[0]?.textContent||node.getElementsByTagNameNS(OC,'size')[0]?.textContent||0)||0;
items.push({name:name.slice(0,200),folder,size,space:String(d.space),path:[...parts,name].join('/')});}
items.sort((a,b)=>(b.folder-a.folder)||a.name.localeCompare(b.name));return done(true,{items:items.slice(0,500)});}catch(_){return done(false,{reason:'error'});}}
async function webFile(d){const id=String(d.id||'').slice(0,64);const done=(ok,extra,moved)=>window.parent.postMessage(Object.assign({source:'cloud-session',type:'web-file',id,ok},extra),DESK,moved||[]);
const max=Math.min(Number(d.max)||0,104857600),parts=webPath(d.path||'');if(!(max>0)||!SPACE_ID.test(String(d.space||''))||!parts||!parts.length)return done(false,{reason:'bad-request'});
try{const t=token();if(!t)return done(false,{reason:'signed-out'});const r=await fetch(webDav(String(d.space),parts),{headers:{...ASKED,Authorization:'Bearer '+t}});if(r.status===404)return done(false,{reason:'not-found'});if(!r.ok)return done(false,{reason:'read-'+r.status});
if(Number(r.headers.get('Content-Length')||0)>max)return done(false,{reason:'too-large'});const buffer=await r.arrayBuffer();if(buffer.byteLength>max)return done(false,{reason:'too-large'});
return done(true,{name:parts[parts.length-1],size:buffer.byteLength,buffer},[buffer]);}catch(_){return done(false,{reason:'error'});}}
addEventListener('message',e=>{if(e.origin!==DESK||e.source!==window.parent||e.data?.source!=='cloud-desk')return;const d=e.data;if(d.type==='save-download')void saveDownload(d);else if(d.type==='ls-save')void saveDownload(d,'ls-saved',true);else if(d.type==='web-files')void webFiles(d);else if(d.type==='web-file')void webFile(d);else if(d.type==='find'&&typeof d.text==='string')find(d.text,d.round);else if(d.type==='search'&&typeof d.text==='string')void search(d.text,d.round);else if(d.type==='notifications?')void notifications();else if(d.type==='open'&&typeof d.path==='string'&&/^\/(?!\/)[^\s\\]*$/.test(d.path))go(d.path);else if(d.type==='look'){if([0.9,1,1.15].includes(d.font))document.documentElement.style.zoom=String(d.font);mode(d.theme);colour(d.colour,d.dark===true);keepRegion(d.region);}});
/* The site's locale region (owner, 22 December 2026), told by the Desk with the look: kept in this browser, so the office
   editor gets it when it asks for the mode, also when Drive is opened on its own later. */
function keepRegion(r){if(typeof r==='string'&&/^[a-z]{2}-[A-Z]{2}$/.test(r))try{localStorage.setItem('cloud-desk-region',r);}catch(_){}}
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
/* The Desk's colour theme on Drive's own variables. Drive writes its theme on the page itself, so ours says !important; the
   colours of warnings, errors and success and of the file icons stay Drive's own. */
function colour(name,dark){const c=deskColours(name,dark),put=(where,values)=>where+'{'+Object.keys(values).map(k=>'--'+k+':'+values[k]+'!important').join(';')+'}';
deskPaint(put(':root',{'oc-color-background-default':c.surface,'oc-color-background-secondary':c.surface,'oc-color-background-muted':c.canvas,'oc-color-background-highlight':c.hover,'oc-color-background-hover':c.hover,'oc-color-background-sidebar':c.side,'oc-role-surface':c.surface,
'oc-color-border':c.line,'oc-color-text-default':c.text,'oc-color-text-muted':c.muted,'oc-color-input-bg':c.surface,'oc-color-input-border':c.edge,'oc-color-input-text-default':c.text,'oc-color-input-text-muted':c.muted,
'oc-color-swatch-brand-default':c.bar,'oc-color-swatch-brand-hover':c.barHover,'oc-color-swatch-brand-contrast':c.barText,'oc-color-swatch-primary-default':c.link,'oc-color-swatch-primary-hover':c.link,'oc-color-swatch-primary-muted':c.link,'oc-color-swatch-primary-muted-hover':c.link,'oc-color-swatch-primary-gradient':c.link,'oc-color-swatch-primary-gradient-hover':c.link,'oc-color-swatch-primary-contrast':c.on,
'oc-color-swatch-passive-default':c.link,'oc-color-swatch-passive-hover':c.link,'oc-color-swatch-passive-hover-outline':c.link,'oc-color-swatch-passive-muted':c.muted,'oc-color-swatch-passive-contrast':c.on,'oc-color-icon-folder':c.link}));}
/* The Desk's mode (light, dark, automatic). Drive reads its theme when it starts, so the page is loaded again,
   once per change and never while a file is open in an editor. */
function mode(theme){if(!['light','dark','auto'].includes(theme))return;try{if(sessionStorage.getItem('cloud-desk-mode')===theme)return;if(document.body.classList.contains('uf-editor')){window.__cloudEditorMode?.(theme==='dark'||(theme==='auto'&&matchMedia('(prefers-color-scheme: dark)').matches));return;}sessionStorage.setItem('cloud-desk-mode',theme);const key='oc_currentThemeName',want=theme==='auto'?null:(theme==='dark'?'Dark Theme':'Light Theme'),have=localStorage.getItem(key);if(have===want)return;if(want===null)localStorage.removeItem(key);else localStorage.setItem(key,want);location.reload();}catch(_){}}
const GEAR='<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3.2" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M12 2.8v3M12 18.200v3M2.800 12h3M18.200 12h3M5.500 5.500l2.100 2.100M16.400 16.400l2.100 2.100M5.500 18.500l2.100-2.100M16.400 7.600l2.100-2.100" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>';
const DOTS='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a2 2 0 1 0 0 4 2 2 0 0 0 0-4Zm0 7a2 2 0 1 0 0 4 2 2 0 0 0 0-4Zm0 7a2 2 0 1 0 0 4 2 2 0 0 0 0-4Z"/></svg>';
let savedNav='';try{savedNav=sessionStorage.getItem('cloud-drive-nav')||'';}catch(_){}
const SIDE='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 4h18a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1Zm12 2H4v12h11V6Zm2 0v12h3V6h-3Z"/></svg>';
/* P267: the person's own choice of view on the spaces page (a real press, not one of ours), for this sign-in only. */
const VIEW='uf-drive-view',mark=()=>encodeURIComponent(document.cookie.split(';').find(v=>v.trim().startsWith('cloud_logout_epoch='))?.trim()||''),viewChosen=()=>{try{const v=(sessionStorage.getItem(VIEW)||'').split(' ');return v.length===2&&v[1]===mark()&&(v[0]==='table'||v[0]==='tiles')?v[0]:'';}catch(_){return '';}};
document.addEventListener('click',e=>{if(!e.isTrusted||!location.pathname.startsWith('/files/spaces/projects'))return;const b=e.target?.closest?.('.viewmode-switch-buttons button');const kind=b?.classList.contains('resource-tiles')?'tiles':b?.classList.contains('resource-table')?'table':'';if(kind)try{sessionStorage.setItem(VIEW,kind+' '+mark());}catch(_){}},true);
const arrange=()=>{
/* Preferences: one more row in the left pane, beneath Deleted files. */
const list=document.querySelector('#web-nav-sidebar nav ul');if(list&&!document.getElementById('uf-nav-preferences')){const last=[...list.children].find(li=>li.querySelector('a[href^="/files/trash"]'))||list.lastElementChild,link=last?.querySelector('a');if(link){const li=last.cloneNode(true),a=li.querySelector('a');li.id='uf-nav-preferences';a.setAttribute('href','/account');a.removeAttribute('data-nav-id');a.setAttribute('data-nav-name','account');a.classList.remove('active','router-link-active','router-link-exact-active','oc-button-primary','oc-button-primary-raw-inverse');a.classList.add('oc-button-passive','oc-button-passive-raw');a.removeAttribute('aria-current');const text=a.querySelector('.text'),icon=a.querySelector('.oc-icon');if(text)text.textContent='Preferences';if(icon)icon.innerHTML=GEAR;a.addEventListener('click',ev=>{if(ev.button!==0||ev.ctrlKey||ev.metaKey||ev.shiftKey)return;ev.preventDefault();go('/account');});last.after(li);}}
/* "Open side bar": a button of ours left of the view buttons presses Drive's own, which sits in the hidden band. */
const views=document.querySelector('.viewmode-switch-buttons');if(views&&!document.getElementById('uf-toggle-sidebar')&&document.getElementById('files-toggle-sidebar')){const b=document.createElement('button');b.id='uf-toggle-sidebar';b.type='button';b.title='Open or close the side bar';b.setAttribute('aria-label','Open or close the side bar');b.innerHTML=SIDE;b.addEventListener('click',()=>document.getElementById('files-toggle-sidebar')?.click());views.parentElement.insertBefore(b,views.parentElement.firstChild);}
/* A space's top level: the large tile is hidden. A three-dots button of ours sits in the path line beside the
   name (so it moves with it) and opens the space's own menu at that place. */
const menu=document.getElementById('space-context-btn'),crumb=document.querySelector('#files-breadcrumb li:last-child'),stand=document.getElementById('uf-space-menu');
if(menu&&crumb){if(!stand||stand.parentElement!==crumb){stand?.remove();const b=document.createElement('button');b.id='uf-space-menu';b.type='button';b.title='Show context menu';b.setAttribute('aria-label','Show context menu');b.innerHTML=DOTS;b.addEventListener('click',ev=>{ev.stopPropagation();const own=document.getElementById('space-context-btn');if(!own)return;const r=b.getBoundingClientRect();own.style.left=Math.round(r.left)+'px';own.style.top=Math.round(r.top)+'px';own.click();});crumb.append(b);}}else stand?.remove();
/* Spaces open in Drive's table view (P267, owner, 15 December 2026: "need the spaces to start in table view in
   default"): a thin client starts every session with a clean browser, where Drive would fall back to tiles. Table
   whenever the person has not chosen a view since signing in; a person who presses the tiles button keeps tiles
   until sign-out (the choice is kept with this sign-in's sign-out mark, so a sign-out forgets it). On a narrow screen
   (P111) always the table, and the person's choice comes back when the window is wide again. Drive hides its view
   buttons there; they are pressed for the person (a press of ours is not a choice). */
if(location.pathname.startsWith('/files/spaces/projects')){const narrow=innerWidth<640,buttons=[...document.querySelectorAll('.viewmode-switch-buttons button')];
const tiles=buttons.some(b=>b.classList.contains('resource-tiles')&&b.getAttribute('aria-pressed')==='true')||(!buttons.some(b=>b.hasAttribute('aria-pressed'))&&/view-mode=resource-tiles/.test(location.search));
const press=kind=>{const b=buttons.find(x=>x.classList.contains('resource-'+kind))||buttons.find(x=>new RegExp(kind==='table'?'table|default':'tile','i').test(x.getAttribute('aria-label')||x.title||''));if(b)b.click();};
const want=narrow?'table':(viewChosen()||'table');if(buttons.length&&(want==='tiles')!==tiles)press(want);}
/* The left pane has no fold button; a pane folded earlier is opened once. */
const pane=document.getElementById('web-nav-sidebar'),fold=pane?.querySelector(':scope>button');if(pane&&fold&&pane.classList.contains('oc-app-navigation-collapsed')&&!fold.dataset.ufOpened){fold.dataset.ufOpened='1';fold.click();}
/* Preferences: Drive draws that page without its left pane. A copy of the pane is shown beside it, so the
   person can go on to Personal, Shares, Spaces or Deleted files as from every other page. */
const account=location.pathname.startsWith('/account'),copy=document.getElementById('uf-account-nav');
if(pane&&!pane.closest('#uf-account-nav')&&document.getElementById('uf-nav-preferences')&&!pane.classList.contains('oc-app-navigation-collapsed')){const html=pane.outerHTML;if(html!==savedNav){savedNav=html;try{sessionStorage.setItem('cloud-drive-nav',html);}catch(_){}}}
if(account&&!pane&&savedNav&&!copy){const box=document.createElement('div');box.id='uf-account-nav';box.innerHTML=savedNav;box.querySelector('#web-nav-sidebar>button')?.remove();box.querySelectorAll('#files-global-search').forEach(n=>n.remove());for(const a of box.querySelectorAll('a')){a.classList.remove('active','router-link-active','router-link-exact-active','oc-button-primary','oc-button-primary-raw-inverse');a.classList.add('oc-button-passive','oc-button-passive-raw');a.removeAttribute('aria-current');}const mine=box.querySelector('#uf-nav-preferences a');if(mine){mine.classList.remove('oc-button-passive','oc-button-passive-raw');mine.classList.add('active','oc-button-primary','oc-button-primary-raw-inverse');mine.setAttribute('aria-current','page');}box.addEventListener('click',ev=>{const a=ev.target.closest('a[href]');if(!a||ev.button!==0||ev.ctrlKey||ev.metaKey||ev.shiftKey)return;ev.preventDefault();const to=a.getAttribute('href');if(/^\/(?!\/)/.test(to)&&!to.startsWith('/account'))go(to);});document.body.append(box);document.documentElement.classList.add('uf-account');
/* The moving highlight behind the open page was copied where it stood (under the page Drive had open). */
const light=box.querySelector('#nav-highlighter'),row=box.querySelector('#uf-nav-preferences'),first=row?.parentElement?.firstElementChild;if(light&&row&&first)light.style.transform='translateY('+(row.offsetTop-first.offsetTop)+'px)';}
else if(!account&&copy){copy.remove();document.documentElement.classList.remove('uf-account');}};
let queued=false;new MutationObserver(()=>{if(!queued){queued=true;requestAnimationFrame(()=>{queued=false;arrange();});}}).observe(document.documentElement,{childList:true,subtree:true});addEventListener('resize',arrange);arrange();
})();
/* Owner, 30 November 2026: Drive's own search sits in the left pane (the top stays empty inside the Desk), as wide
   as the pane; while it is in use it widens over the page to the right. It stays Drive's own search: its results,
   its filters. And the Preferences row keeps the look of an ordinary row unless Preferences is the open page.
   P138 (owner, 1 December 2026, "search ... disappears"): the search stays where Drive draws it and is only shown
   over an empty box at the top of the pane. Moved into the pane, it left with the pane on Preferences and Drive
   never drew it again. Where no pane is shown, neither is the search. The band that holds it is flattened and
   invisible rather than not drawn, so the search alone can be shown. */
(()=>{if(window.self===window.top)return;
const css=document.createElement('style');css.id='uf-pane-search-style';
css.textContent='#uf-pane-search{position:relative;padding:8px 10px 6px;box-sizing:border-box;height:46px}'+
'html.uf-in-desk #files-global-search{position:fixed!important;left:var(--uf-search-left,10px);top:var(--uf-search-top,8px);width:var(--uf-search-width,210px)!important;max-width:none!important;display:flex!important;margin:0!important;z-index:30}'+
'html.uf-in-desk:not(.uf-search-placed) #files-global-search{display:none!important}'+
'html.uf-in-desk #files-global-search-bar{width:100%!important;max-width:none!important;display:flex!important;margin:0!important}'+
'html.uf-in-desk #files-global-search .oc-search-input{width:100%!important}'+
'html.uf-in-desk #files-global-search:focus-within{width:min(560px,calc(100vw - var(--uf-search-left,10px) - 12px))!important;z-index:40;border-radius:6px;box-shadow:0 8px 24px rgba(0,0,0,.18);background:var(--oc-role-surface,#fff)}'+
'html.uf-in-desk #files-global-search .oc-grid-collapse{display:flex!important}'+
/* Drive's place filter ("All files") only while the search is in use: the pane is too narrow for it. */
'html.uf-in-desk #files-global-search:not(:focus-within) #files-global-search-filter{display:none!important}';
(document.head||document.documentElement).append(css);
const root=document.documentElement;let where='';
const place=()=>{const pane=document.getElementById('web-nav-sidebar');
if(pane&&!pane.closest('#uf-account-nav')&&!pane.querySelector(':scope>#uf-pane-search')){const box=document.createElement('div');box.id='uf-pane-search';const at=pane.querySelector('nav');pane.insertBefore(box,at&&at.parentElement===pane?at:pane.firstChild);}
const box=[...document.querySelectorAll('#uf-pane-search')].find(b=>b.getClientRects().length&&b.getBoundingClientRect().width>40);
const r=box?.getBoundingClientRect(),now=r?[Math.round(r.left+10),Math.round(r.top+8),Math.round(r.width-20)].join(','):'';
if(now!==where){where=now;if(r){root.style.setProperty('--uf-search-left',Math.round(r.left+10)+'px');root.style.setProperty('--uf-search-top',Math.round(r.top+8)+'px');root.style.setProperty('--uf-search-width',Math.round(r.width-20)+'px');}root.classList.toggle('uf-search-placed',!!r);}
const mine=document.querySelector('#web-nav-sidebar #uf-nav-preferences a');
if(mine&&!location.pathname.startsWith('/account')&&mine.classList.contains('oc-button-primary-raw-inverse')){mine.classList.remove('active','oc-button-primary','oc-button-primary-raw-inverse');mine.classList.add('oc-button-passive','oc-button-passive-raw');mine.removeAttribute('aria-current');}};
let waiting=false;const soon=()=>{if(!waiting){waiting=true;requestAnimationFrame(()=>{waiting=false;place();});}};
new MutationObserver(soon).observe(document.documentElement,{childList:true,subtree:true});addEventListener('resize',soon);addEventListener('scroll',soon,true);place();
})();
/* P153 (owner, 1 December 2026): Drive at phone width inside the Desk. oCIS draws no left pane there, only its own
   drop-down (Personal, Shares, Spaces, Deleted files), so Drive's search, which sits on that pane on a desktop, was
   nowhere. The drop-down's button shows a menu icon only, like the other applications' menu buttons (owner,
   2 December 2026: the name and arrow beside it only repeated the same menu), and the drop-down a Search entry
   first, drawn like the entries under it; it shows Drive's own search as a bar along the top (its results and
   filters are oCIS's). The details pane opens as a panel from the right, only as tall as its contents, with the
   files still beside it (owner, 2 December 2026: "side bar opening takes up entire screen"). */
(()=>{if(window.self===window.top||window.__ufDriveNarrow)return;window.__ufDriveNarrow=true;
const root=document.documentElement,PHONE='(max-width: 767.98px)',phone=matchMedia(PHONE);
const css=document.createElement('style');css.id='uf-drive-narrow';
css.textContent='#mobile-nav-button .uf-menu-icon{display:inline-flex}#mobile-nav-button .uf-menu-icon svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round}'+
'#mobile-nav-button{font-size:0!important;gap:0!important}#mobile-nav-button>.oc-icon{display:none!important}'+
'#uf-drive-search-item .oc-icon svg,#uf-drive-search-item .uf-search-icon svg{width:20px;height:20px;fill:none!important;stroke:currentColor;stroke-width:2;stroke-linecap:round}'+
'html.uf-in-desk.uf-drive-search-open #files-global-search{display:flex!important;visibility:visible!important;position:fixed!important;left:8px!important;top:8px!important;width:calc(100vw - 16px)!important;max-width:none!important;z-index:60!important;border-radius:6px;box-shadow:0 8px 24px rgba(0,0,0,.18);background:var(--oc-role-surface,#fff)}'+
'html.uf-in-desk.uf-drive-search-open #files-global-search *{visibility:visible!important}'+
'html.uf-in-desk.uf-drive-search-open #files-global-search-bar{display:flex!important}html.uf-in-desk.uf-drive-search-open #files-global-search-filter{display:flex!important}'+
'@media '+PHONE+'{html.uf-in-desk #app-sidebar.files-side-bar{position:fixed!important;top:var(--uf-drive-top,60px)!important;right:8px!important;left:auto!important;bottom:auto!important;width:min(320px,calc(100vw - 16px))!important;min-width:0!important;max-width:none!important;flex:none!important;height:var(--uf-drive-panel,60vh)!important;max-height:calc(100dvh - var(--uf-drive-top,60px) - 8px)!important;z-index:55!important;overflow:hidden!important;background:var(--oc-role-surface,#fff);border:1px solid var(--oc-role-outline-variant,#d9d9d9);border-radius:12px;box-shadow:0 8px 28px rgba(0,0,0,.18)}}';
(document.head||document.documentElement).append(css);
const MENU='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>';
const LENS='<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/></svg>';
const input=()=>document.querySelector('#files-global-search input');
let opened=0;const openSearch=()=>{opened=Date.now();root.classList.add('uf-drive-search-open');const button=document.getElementById('mobile-nav-button');if(document.getElementById('mobile-nav-drop')?.offsetParent)button?.click();setTimeout(()=>input()?.focus(),300);};
const closeSearch=()=>root.classList.remove('uf-drive-search-open');
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&root.classList.contains('uf-drive-search-open'))closeSearch();});
/* the drop-down hands focus back to its button as it closes; that is not the person leaving the search */
document.addEventListener('focusout',()=>setTimeout(()=>{if(Date.now()-opened<900)return;const box=document.getElementById('files-global-search');if(root.classList.contains('uf-drive-search-open')&&box&&!box.contains(document.activeElement)&&!document.querySelector('#files-global-search-options:hover, .oc-drop:hover'))closeSearch();},250));
addEventListener('popstate',closeSearch);
/* The details panel: under the bar it is opened from, as tall as the panel shown in it; a tap outside closes it. */
const details=()=>{const s=document.getElementById('app-sidebar');return s&&s.offsetParent&&phone.matches?s:null;};
const fitDetails=()=>{const s=details();if(!s)return;
 const toggle=['uf-toggle-sidebar','files-toggle-sidebar'].map(id=>document.getElementById(id)).find(b=>b&&b.getBoundingClientRect().height>0),bar=toggle?.getBoundingClientRect();
 const top=Math.max(8,Math.round((bar&&bar.height?bar.bottom:52)+8));if(root.style.getPropertyValue('--uf-drive-top')!==top+'px')root.style.setProperty('--uf-drive-top',top+'px');
 const panel=s.querySelector('.sidebar-panel.is-active-sub-panel')||s.querySelector('.sidebar-panel.is-active-root-panel')||s.querySelector('.sidebar-panel');
 if(!panel)return;let need=0;for(const part of panel.children)need+=Math.max(part.scrollHeight,part.getBoundingClientRect().height);
 const h=Math.max(160,Math.min(Math.ceil(need)+2,innerHeight-top-8));if(s.style.getPropertyValue('--uf-drive-panel')!==h+'px')s.style.setProperty('--uf-drive-panel',h+'px');};
document.addEventListener('click',e=>{const s=details();if(!s||s.contains(e.target)||e.target.closest?.('#files-toggle-sidebar,#uf-toggle-sidebar,.oc-drop,[role=dialog],.oc-modal'))return;
 const close=[...s.querySelectorAll('button')].find(b=>/close/i.test((b.getAttribute('aria-label')||'')+' '+(b.title||'')+' '+b.className));if(close){e.preventDefault();e.stopPropagation();close.click();}},true);
const arrange=()=>{const button=document.getElementById('mobile-nav-button');
 if(button&&!button.querySelector('.uf-menu-icon')){const i=document.createElement('span');i.className='uf-menu-icon';i.innerHTML=MENU;button.prepend(i);}
 if(button&&button.getAttribute('aria-label')!=='Menu')button.setAttribute('aria-label','Menu');
 const drop=document.getElementById('mobile-nav-drop'),items=drop?[...drop.querySelectorAll('li')]:[],first=items[0];
 if(first&&!drop.querySelector('#uf-drive-search-item')&&document.getElementById('files-global-search')){
  /* drawn from an entry that is not the current place, so it looks like the entries under it */
  const model=items.find(l=>!l.querySelector('.router-link-active,.active,[aria-current="page"]'))||first;
  const li=model.cloneNode(true);li.id='uf-drive-search-item';const link=li.querySelector('a,button');
  if(link){const b=document.createElement('button');b.type='button';b.className=link.className;b.classList.remove('active','router-link-active','router-link-exact-active');b.innerHTML=link.innerHTML;
   const glyph=b.querySelector('.oc-icon');if(glyph)glyph.innerHTML=LENS;else b.insertAdjacentHTML('afterbegin','<span class="uf-search-icon">'+LENS+'</span>');
   const label=[...b.querySelectorAll('span')].reverse().find(x=>!x.closest('.oc-icon,.uf-search-icon')&&x.textContent.trim());if(label)label.textContent='Search';else b.append('Search');
   b.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();openSearch();});link.replaceWith(b);}
  first.before(li);}
 fitDetails();};
let waiting=false;new MutationObserver(()=>{if(!waiting){waiting=true;requestAnimationFrame(()=>{waiting=false;arrange();});}}).observe(document.documentElement,{childList:true,subtree:true,attributes:true,attributeFilter:['class']});arrange();
addEventListener('resize',fitDetails);
})();
/* P277 (owner, 16 December 2026): tabs for the files open at once, Drive's half. Inside the Desk this page tells the
   Desk what it shows ("file": a file open in an editor, its changes still saving or not, or the place it is at).
   Once the Desk says it keeps file tabs ("file-tabs"), a file about to open in this page is first offered to the Desk
   ("open-file"): it answers "open-here" or "open-elsewhere" (the file is already open, or gets a page of its own, so
   the file open here stays alive). Drive's router (vue-router) is reached through ownCloud Web's Vue app; without it,
   files open here as before. The first page the router shows is never held back. The Desk's keys
   (P198, 25 December 2026: Ctrl + the key above Tab, Ctrl+Tab, Alt+Space, Alt+Home, and the reload keys, which do
   nothing) and the release of Ctrl go to the Desk once it said that it has them ("keys"; a thin client, the Windows
   client): {source:'cloud-desk-keys',type:'key',key} to window.top; the editor tells the Desk itself. Ctrl+PageUp /
   Ctrl+PageDown are not ours.
   The editor's start page also says when its changes are saving ({type:'saving',value}).
   File tabs are for thin clients only (owner, 18 December 2026: "tabbed editor i asked only in thinstation. looks like
   miscommunication. on OS browser dont need it"). On a PC the Desk says "new-tabs" instead: a file about to open in
   this page opens in a new browser tab (this page's own address for it), and this page stays where it was. It is
   opened here, in the router's check that runs on the person's click, so a pop-up blocker lets it through; only if
   the browser blocks it anyway does the file open in this page, as before P277. The keys are left alone. */
(()=>{if(window.self===window.top||window.__ufFileTabs)return;window.__ufFileTabs=true;
const DESK='https://erp.example.com',OFFICE='https://office.example.com',EDIT=/^\/(vault\/)?(external(-[a-z0-9-]+)?|text-editor)\/./;
let on=false,newTabs=false,saving=false,savingAt='',typingAt='',asked='',allow='',last='',at='',router=null;
const say=(type,extra)=>{try{window.parent.postMessage(Object.assign({source:'cloud-session',type},extra||{}),DESK);}catch(_){}};
const here=()=>location.pathname+location.search;
const textUnsaved=()=>/^\/(vault\/)?text-editor\//.test(location.pathname)&&!!document.querySelector('#app-save-action:not([disabled]):not(.disabled)');
/* The Desk's question before signing out: a change the editor has not saved yet, a cell still being typed in, or text not saved. */
window.__ufUnsaved=()=>EDIT.test(location.pathname)&&((saving&&savingAt===location.pathname)||typingAt===location.pathname||textUnsaved());
const report=force=>{const now=here(),open=EDIT.test(location.pathname);at=now;const busy=open&&((saving&&savingAt===location.pathname)||textUnsaved()),key=JSON.stringify([open,now,busy]);if(!force&&key===last)return;last=key;say('file',{open,path:open?now:'',at:now,saving:busy});};
const fileId=p=>{try{return new URL(p,location.href).searchParams.get('fileId')||'';}catch(_){return'';}};
const sameFile=to=>{if(!EDIT.test(location.pathname))return false;const a=fileId(to.fullPath),b=fileId(here());return a&&b?a===b:to.path===location.pathname;};
const open0=window.open;
/* A new browser tab for the file; the tab is cut off from this page (opener) once it is open. False when it is blocked. */
const newTab=target=>{let w=null;try{w=open0.call(window,new URL(target,location.href).href,'_blank');}catch(_){w=null;}if(!w)return false;try{w.opener=null;}catch(_){}return true;};
const hook=()=>{if(router)return true;const el=[document.getElementById('owncloud'),document.getElementById('web'),...(document.body?document.body.children:[])].find(x=>x&&x.__vue_app__);const r=el&&el.__vue_app__&&el.__vue_app__.config&&el.__vue_app__.config.globalProperties&&el.__vue_app__.config.globalProperties.$router;if(!r||typeof r.beforeEach!=='function')return false;router=r;
 r.beforeEach((to,from)=>{if(!(on||newTabs)||!to||!EDIT.test(to.path||'')||!from||!from.matched||!from.matched.length)return true;const target=to.fullPath;if(allow&&target===allow){allow='';return true;}if(sameFile(to))return true;
  if(newTabs)return !newTab(target);
  asked=target;say('open-file',{path:target});setTimeout(()=>{if(asked===target){asked='';allow=target;Promise.resolve(r.push(target)).catch(()=>{});}},2000);return false;});
 if(typeof r.afterEach==='function')r.afterEach(()=>setTimeout(()=>report(),0));return true;};
const tries=setInterval(()=>{if(hook())clearInterval(tries);},250);setTimeout(()=>clearInterval(tries),60000);
/* A message from the editor in one of this page's frames (the editor's start page, or a frame inside it). */
const fromEditor=w=>{const mine=[...document.querySelectorAll('iframe')].map(f=>f.contentWindow);for(let i=0;w&&i<6;i++){if(mine.includes(w))return true;let p=null;try{p=w.parent;}catch(_){return false;}if(!p||p===w)return false;w=p;}return false;};
addEventListener('message',e=>{const d=e.data;
 if(e.origin===DESK&&e.source===window.parent&&d?.source==='cloud-desk'){
  if(d.type==='file-tabs'){on=true;newTabs=false;hook();report(true);}
  else if(d.type==='keys'){keysOn=d.on===true;tellEditors();}
  else if(d.type==='links'){linksOn=d.on===true;tellEditors();}
  else if(d.type==='new-tabs'&&!on){newTabs=true;hook();}
  else if(d.type==='open-here'&&typeof d.path==='string'&&d.path===asked){asked='';allow=d.path;if(router)Promise.resolve(router.push(d.path)).catch(()=>{});}
  else if(d.type==='open-elsewhere'&&d.path===asked)asked='';
  else if(d.type==='leave-file'&&EDIT.test(location.pathname))history.back();
  else if(d.type==='save-now'&&textUnsaved())document.getElementById('app-save-action')?.click();
  return;}
 if(e.origin===OFFICE&&d?.source==='cloud-editor-ui'&&fromEditor(e.source)){
  if(d.type==='outside-link'){if(linksOn&&typeof d.host==='string'&&/^[a-z0-9.-]{1,253}$/i.test(d.host))say('outside-link',{host:d.host});}
  else if(d.type==='saving'){saving=d.value===true;savingAt=location.pathname;report();}
  /* a cell being typed in: no change yet for the editor, but lost at a sign-out; the tab still closes as before */
  else if(d.type==='typing')typingAt=d.value===true?location.pathname:'';}});
/* DESK-LINKS-BEGIN */
/* A link to another website, clicked in this page: on a thin client the browser refuses it without telling the Desk the address, so the
   page tells the Desk which host it was. Only the host leaves, never the rest of the address. A click the page keeps for itself is not told, nor one
   that no person made; an address a program opens counts only right after the person's click or key. The same
   text in Mail, Chat, Drive and the editor (tests/test_desk_outside_links.py); answers a function for addresses opened by a program. */
function deskLinks(w,on,tell){const say=u=>{if(!on())return;try{const x=new URL(u,w.location.href);if(/^https?:$/.test(x.protocol)&&x.host!==w.location.host)tell(x.hostname);}catch(_){}};
 for(const t of['click','auxclick'])w.addEventListener(t,e=>{const a=e.isTrusted&&e.button<2?e.target.closest?.('a[href],area[href]'):null;if(a)setTimeout(()=>{if(!e.defaultPrevented)say(a.getAttribute('href')||'');},0);},true);return u=>{if(w.navigator.userActivation?.isActive)say(u);};}
/* DESK-LINKS-END */
/* Clicked in Drive itself, or told by the editor in this page (above); the Desk asks for it on a thin client only. */
let linksOn=false;const outsideLink=deskLinks(window,()=>linksOn,host=>say('outside-link',{host}));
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
let keysOn=false;const toDesk=key=>{try{window.top.postMessage({source:'cloud-desk-keys',type:'key',key},DESK);}catch(_){}};
deskField(window,()=>keysOn);document.addEventListener('keydown',e=>{const k=keysOn?deskKey(e):'';if(!k)return;e.preventDefault();e.stopImmediatePropagation();if(k!=='none')toDesk(k);},true);
document.addEventListener('keyup',e=>{if(keysOn&&e.key==='Control')toDesk('ctrl-up');},true);
/* A file of this Drive asked for in a new window (Drive's Open dialog, P275's "Files changed recently", a link) opens as
   a file tab instead, once the Desk keeps file tabs; the dialog inside this page (another Drive page in a frame) hands
   it over through window.__ufOpenFile. Anything else, or without the Desk, opens as before. */
window.__ufOpenFile=p=>{if(!on||typeof p!=='string')return false;say('open-file',{path:p,link:true});return true;};
window.open=function(url){try{const u=new URL(String(url),location.href),p=u.pathname+u.search;
 if(u.origin===location.origin&&(EDIT.test(u.pathname)||/^\/f\/[^/?#]+$/.test(u.pathname))){if(window.__ufOpenFile(p))return null;
  let up=null;try{up=window.parent!==window?window.parent.__ufOpenFile:null;}catch(_){}if(typeof up==='function'&&up(p))return null;}}catch(_){}
 outsideLink(String(url));return open0.apply(window,arguments);};
/* The editor in this page takes the Desk's keys only once Drive says so (P198, 25 December 2026): each editor frame is
   told when the Desk told Drive, and again whenever it loads. */
const toldFrames=new WeakSet();const tellEditors=()=>{if(!keysOn)return;for(const f of document.querySelectorAll('iframe')){const tell=()=>{try{f.contentWindow?.postMessage({source:'cloud-desk-tabs',keys:true},OFFICE);if(linksOn)f.contentWindow?.postMessage({source:'cloud-desk-tabs',links:true},OFFICE);}catch(_){}};if(!toldFrames.has(f)){toldFrames.add(f);f.addEventListener?.('load',tell);}tell();}};
let queued=false;new MutationObserver(()=>{if(!queued){queued=true;requestAnimationFrame(()=>{queued=false;report();tellEditors();});}}).observe(document.documentElement,{childList:true,subtree:true,attributes:true,attributeFilter:['disabled','class']});addEventListener('popstate',()=>report());report();
})();
/* Sharing waits (owner, 31 December 2026): Drive's page sends a sharing when the file is ready. Until then it says
   "Checking the file… Keep this page open."; after 30 seconds it stops and says so. A file is ready when HEAD no longer answers 425. Register DRIVE-12. */
(()=>{'use strict';if(window.__ufShareWait)return;window.__ufShareWait=true;
const LIMIT=30000,EVERY=1000,ANSWER=10000,SLOW=1000,AGAIN=5000,CHECKING='Checking the file… Keep this page open.',LATER='Not shared yet. Try again in a minute.',THEIRS='Failed to add share',MESSAGE='.oc-notification-message-danger',TITLE='.oc-notification-message-title';
const send=window.fetch.bind(window),pause=ms=>new Promise(r=>setTimeout(r,ms)),waiting=new Map(),stopped=new Map();let shown=0,note=null,refused=0,watch=null,timer=0;
/* The file a call shares, or null: POST …/drives/<space>/items/<file>/invite on this address. */
function shares(input,init){if(String(init?.method||'GET').toUpperCase()!=='POST'||input instanceof Request)return null;
 try{const url=new URL(String(input),location.href),m=url.origin===location.origin&&/^\/graph\/v1beta1\/drives\/[^/]+\/items\/([^/]+)\/invite$/.exec(url.pathname);
  return m?'/dav/spaces/'+encodeURIComponent(decodeURIComponent(m[1])):null;}catch(_){return null;}}
function say(on){shown+=on?1:-1;if(shown>0&&!note){note=document.createElement('div');note.id='uf-share-wait';note.setAttribute('role','status');note.textContent=CHECKING;
  note.style.cssText='position:fixed;left:50%;bottom:24px;transform:translateX(-50%);z-index:10000;padding:10px 16px;border-radius:6px;background:var(--oc-color-background-default,#fff);color:var(--oc-color-text-default,#222);box-shadow:0 2px 10px rgba(0,0,0,.3)';document.body.append(note);}
 else if(shown<=0&&note){note.remove();note=null;}}
/* True once the file is ready, false after 30 seconds. Any other answer, or none within 10 seconds, lets the call go on; but once Drive has said
   that it checks the file, only an answer ends the wait. Our words stand from then on, or when the first answer takes longer than a second. */
async function free(file,headers){const until=Date.now()+LIMIT;let told=false,on=false;const show=()=>{if(!on){on=true;say(true);}},slow=setTimeout(show,SLOW);try{for(;;){let st=0;try{st=(await send(file,{method:'HEAD',headers,cache:'no-store',signal:AbortSignal.timeout(ANSWER)})).status;}catch(_){}
  if(st!==425&&(st||!told))return true;if(Date.now()>=until)return false;told=true;show();await pause(EVERY);}}finally{clearTimeout(slow);if(on)say(false);}}
/* Several people at once: one question for the file, one end for all. The page sends a few at a time; those that follow within 5 seconds of
   the end have the same end, without another 30 seconds. */
function ready(file,headers){if(Date.now()<(stopped.get(file)??-1))return Promise.resolve(false);
 let job=waiting.get(file);if(!job){job=free(file,headers).then(ok=>{if(ok)stopped.delete(file);else stopped.set(file,Date.now()+AGAIN);return ok;}).finally(()=>waiting.delete(file));waiting.set(file,job);}return job;}
/* Drive's page shows its own message for each sharing that was not sent; it gets our words. Only as many as were held back here, only that
   message, and none is hidden: whatever else the page has to say stays as it is. */
function reword(){refused++;clearTimeout(timer);timer=setTimeout(end,60000);if(watch)return;const seen=new Set(document.querySelectorAll(MESSAGE));
 watch=new MutationObserver(()=>{for(const box of document.querySelectorAll(MESSAGE)){if(seen.has(box))continue;seen.add(box);const title=box.querySelector(TITLE);
  if(refused>0&&title&&title.textContent.trim().startsWith(THEIRS)){title.textContent=LATER;refused--;}}if(refused<1)end();});
 watch.observe(document.documentElement,{childList:true,subtree:true});}
function end(){watch?.disconnect();watch=null;refused=0;clearTimeout(timer);}
window.fetch=async function(input,init){const file=shares(input,init);if(!file)return send(input,init);
 const sign=new Headers(init.headers||{}).get('Authorization'),headers={'X-Requested-With':'XMLHttpRequest',...(sign?{Authorization:sign}:{})};
 if(await ready(file,headers))return send(input,init);
 reword();
 return new Response(JSON.stringify({error:{code:'tooEarly',message:LATER}}),{status:425,headers:{'Content-Type':'application/json'}});};
})();
/* P61 (owner, 31 December 2026): "Version history" in the editor shows the file's versions in Drive, never in a new window
   (a browser blocked it). The editor has saved by then and says only "versions"; which file it is comes from this page's
   own address. Inside the Desk the Desk shows Drive's link to it in Drive's tab and the file stays open; without the
   Desk (Drive in a tab of its own, a file in its own window) this page goes there itself. While Drive still checks the
   file just written (the virus scan), it opens no versions for it, so this page waits for that, 30 seconds at most. */
(()=>{if(window.__ufVersions)return;window.__ufVersions=true;
const OFFICE='https://office.example.com',EDIT=/^\/(vault\/)?external(-[a-z0-9-]+)?\/./;
const ASKED={'X-Requested-With':'XMLHttpRequest'};let going=0,count=0;
const token=()=>{try{for(const s of[localStorage,sessionStorage]){const k=Object.keys(s).find(x=>x.startsWith('oc_oAuth.user:'));if(k)return JSON.parse(s.getItem(k)||'null')?.access_token||'';}}catch(_){}return'';};
/* Drive answers 425 for the properties of a file it still checks: asked for 30 seconds at most, 5 for one answer. Refused or not reached: the link is opened all the same. */
const checked=async(id,on)=>{const end=Date.now()+30000;while(on()&&Date.now()<end){try{const r=await fetch('/remote.php/dav/spaces/'+encodeURIComponent(id),{method:'PROPFIND',signal:AbortSignal.timeout(Math.min(end-Date.now(),5000)),headers:{...ASKED,Authorization:'Bearer '+token(),Depth:'0'}});if(r.status!==425&&!(r.status===207&&/HTTP\/1\.1 425/.test(await r.text())))return;}catch(e){if(e?.name!=='TimeoutError')return;}await new Promise(f=>setTimeout(f,500));}};
const mine=w=>{const all=[...document.querySelectorAll('iframe')].map(f=>f.contentWindow);for(let i=0;w&&i<6;i++){if(all.includes(w))return true;let p=null;try{p=w.parent;}catch(_){return false;}if(!p||p===w)return false;w=p;}return false;};
/* `typing` or `saving` while we wait: the person works on in the file and is not taken away from it; the next press works at once */
addEventListener('message',e=>{if(e.origin!==OFFICE||e.data?.source!=='cloud-editor-ui'||!mine(e.source)||!EDIT.test(location.pathname))return;
 if((e.data.type==='typing'||e.data.type==='saving')&&e.data.value===true)going=0;if(e.data.type!=='versions')return;
 const id=new URLSearchParams(location.search).get('fileId')||'';if(!/^[\x21-\x7e]{1,300}$/.test(id))return;
 const path='/f/'+encodeURIComponent(id)+'?details=versions',at=location.href;if(going)return;const turn=going=++count,on=()=>going===turn&&location.href===at;
 void checked(id,on).then(()=>{if(on()&&!window.__ufOpenFile?.(path))location.assign(path);if(going===turn)going=0;});});
})();
/* P268 (owner, 20 December 2026: "we agreed on keeping recent files on left pane of the drive. i cant find it
   anywhere", then "need this, add now"): Drive's left pane lists "Recent": the ten files the person can reach in Drive
   that changed last, newest first, each with its name and time. The same source as P275's list in the editor's Open
   dialog: Drive's own search (Drive keeps no record of opens, and its search has no "changed by"). Inside the Desk and
   on its own, wherever Drive draws its left pane (also the copy of the pane on Preferences); not in the file pickers
   (`embed=true`: the Open dialog has P275's list). Texts (the owner's table): heading "Recent"; none yet: "No recent
   files yet."; the search fails before any list was shown: "Recent files could not be loaded." A click opens the file
   as Drive's own link /f/<file id> in a new window, through window.open, which P277 hands to the Desk: on a thin
   client a new file tab, on a PC a new browser tab. Asked again on a new page or when the person comes back, at most
   once a minute. */
(()=>{'use strict';if(window.__ufDriveRecent)return;window.__ufDriveRecent=true;
if(new URLSearchParams(location.search).get('embed')==='true')return;
const ASKED={'X-Requested-With':'XMLHttpRequest'},MAX=10,AGAIN=60000,WINDOWS=['last 7 days','last 30 days','this year','last year'],OC='http://owncloud.org/ns';
const token=()=>{try{for(const s of[localStorage,sessionStorage]){const k=Object.keys(s).find(x=>x.startsWith('oc_oAuth.user:'));if(k){const u=JSON.parse(s.getItem(k)||'null');return u?.access_token&&!(u.expires_at&&u.expires_at*1000<Date.now()+5000)?u.access_token:'';}}}catch(_){}return '';};
/* null when Drive could not be asked at all (no sign-in after 10 s, or refused); a later window that fails keeps what the earlier ones found */
async function recent(){let t=token();for(let i=0;!t&&i<10;i++){await new Promise(ok=>setTimeout(ok,1000));t=token();}if(!t)return null;const found=new Map();let asked=0;
 for(const w of WINDOWS){const body='<?xml version="1.0"?><oc:search-files xmlns:oc="'+OC+'" xmlns:d="DAV:"><d:prop><oc:fileid/><oc:name/><d:getlastmodified/><d:resourcetype/></d:prop><oc:search><oc:pattern>mtime:"'+w+'"</oc:pattern><oc:limit>500</oc:limit></oc:search></oc:search-files>';
  const r=await fetch('/remote.php/dav/spaces/',{method:'REPORT',headers:{...ASKED,Authorization:'Bearer '+t,'Content-Type':'application/xml'},body});if(!r.ok)break;asked++;
  const xml=new DOMParser().parseFromString(await r.text(),'application/xml');
  for(const res of xml.getElementsByTagNameNS('DAV:','response')){const v=(ns,n)=>res.getElementsByTagNameNS(ns,n)[0]?.textContent||'';
   if(res.getElementsByTagNameNS('DAV:','collection').length)continue;const id=v(OC,'fileid'),name=v(OC,'name'),when=Date.parse(v('DAV:','getlastmodified'))||0;
   let where=name;try{where=decodeURIComponent(v('DAV:','href').replace(/^\/remote\.php\/dav\/spaces\/[^/]+\//,''));}catch(_){}
   if(id&&name)found.set(id,{id,name,when,where});}
  if(found.size>=MAX)break;}
 if(!asked)return null;
 return [...found.values()].sort((a,b)=>b.when-a.when).slice(0,MAX);}
/* Names only, no time beside them (owner, 22 December 2026: "the time is showing against recent file list. i didn't
   ask for this."); the time still orders the list. */
const css=document.createElement('style');css.id='uf-drive-recent-style';
css.textContent='.uf-drive-recent{margin:8px 0;padding:0 8px;min-height:0;overflow-y:auto;flex:0 1 auto}.uf-drive-recent h3{margin:4px 8px 6px;font-size:13px;font-weight:600;color:var(--oc-color-text-muted,#5f6368)}'+
 '.uf-drive-recent p{margin:0 8px;font-size:13px;color:var(--oc-color-text-muted,#5f6368)}.uf-drive-recent ul{list-style:none;margin:0;padding:0}'+
 '.uf-drive-recent button{display:flex;gap:8px;align-items:baseline;width:100%;text-align:left;border:0;background:none;padding:5px 8px;border-radius:5px;font:inherit;font-size:13px;color:var(--oc-color-text-default,inherit);cursor:pointer}'+
 '.uf-drive-recent .uf-name{flex:1 1 auto;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}'+
 '.uf-drive-recent button:hover,.uf-drive-recent button:focus-visible{background:var(--oc-color-background-hover,#e8eaed);outline:none}'+
 '.oc-app-navigation-collapsed .uf-drive-recent{display:none}';
const open=f=>{const w=window.open(location.origin+'/f/'+encodeURIComponent(f.id),'_blank');if(w)try{w.opener=null;}catch(_){}};
let list=null,failed=false,loading=false,fetched=0,seen='',round=0;const mine=new WeakMap();
const load=()=>{if(loading)return;loading=true;recent().then(files=>{if(files){list=files;failed=false;}else if(!list)failed=true;}).catch(()=>{if(!list)failed=true;}).finally(()=>{loading=false;fetched=Date.now();round++;place();});};
const draw=box=>{box.replaceChildren();const h=document.createElement('h3');h.textContent='Recent';box.append(h);
 if(failed){const p=document.createElement('p');p.textContent='Recent files could not be loaded.';box.append(p);return;}
 if(!list.length){const p=document.createElement('p');p.textContent='No recent files yet.';box.append(p);return;}
 const ul=document.createElement('ul');
 for(const f of list){const li=document.createElement('li'),b=document.createElement('button'),n=document.createElement('span');
  b.type='button';b.title=f.where;n.className='uf-name';n.textContent=f.name;b.append(n);
  b.addEventListener('click',()=>open(f));li.append(b);ul.append(li);}
 box.append(ul);};
const place=()=>{const navs=[...document.querySelectorAll('#web-nav-sidebar .oc-sidebar-nav')];if(!navs.length)return;
 /* a new page, or back to this window: ask again once a minute at most */
 const now=location.pathname+location.search+'|'+document.visibilityState;if(now!==seen){seen=now;if(document.visibilityState==='visible'&&(!fetched||Date.now()-fetched>AGAIN))load();}
 if(!list&&!failed)return;if(!css.isConnected)(document.head||document.documentElement).append(css);
 /* a copy of our list without its clicks (the Preferences copy of the pane is made from the pane's markup) is replaced */
 for(const old of document.querySelectorAll('.uf-drive-recent'))if(!mine.has(old))old.remove();
 for(const nav of navs){let box=nav.nextElementSibling;if(!box||!mine.has(box)){box=document.createElement('section');box.className='uf-drive-recent';mine.set(box,-1);nav.after(box);}
  if(mine.get(box)!==round){draw(box);mine.set(box,round);}}};
let busy=false;new MutationObserver(()=>{if(!busy){busy=true;requestAnimationFrame(()=>{busy=false;place();});}}).observe(document.documentElement,{childList:true,subtree:true});
document.addEventListener('visibilitychange',place);place();
})();
/* P275 (owner, 16 December 2026, "agreed, go"): the Open dialog over the editor (Drive's "Open" in the file menu, its
   modal `.open-with-app-modal` holding Drive's file list in embed mode) covers about 75% of the screen (87% of its
   width and height); Esc closes it as Cancel does (Cancel stays); its left pane lists "Files changed recently": the
   ten files the person can reach in Drive that changed last, newest first, of the kinds the editor opens, from
   Drive's own search (Drive keeps no record of opens). Hidden when there are none. A click opens the file as
   Drive's own link /f/<file id> does, in a new tab, as a pick in the dialog does; the dialog closes. */
(()=>{'use strict';if(window.__ufOpenDialog)return;window.__ufOpenDialog=true;
const ASKED={'X-Requested-With':'XMLHttpRequest'},MAX=10,WINDOWS=['last 7 days','last 30 days','this year','last year'],OC='http://owncloud.org/ns';
const q=new URLSearchParams(location.search),PICKER=q.get('embed')==='true'&&q.get('embed-target')==='file';
const cancelIn=doc=>doc?.querySelector('.files-embed-actions [data-testid="button-cancel"]');
const otherLayer=doc=>[...doc.querySelectorAll('.oc-modal,.tippy-box,.oc-drop')].some(n=>n.offsetParent!==null||getComputedStyle(n).position==='fixed'&&n.getBoundingClientRect().width>0);
if(!PICKER){
 /* the page that holds the dialog: its size, and Esc while the keyboard is outside Drive's list */
 const css=document.createElement('style');css.id='uf-open-dialog-style';
 css.textContent='.oc-modal.open-with-app-modal{width:87vw!important;max-width:87vw!important;height:87vh!important;max-height:87vh!important;display:flex!important;flex-direction:column}'+
  '.oc-modal.open-with-app-modal .oc-modal-body{flex:1 1 auto;min-height:0;max-height:none!important;height:auto!important;display:flex;flex-direction:column}'+
  '.oc-modal.open-with-app-modal .oc-modal-body-message{flex:1 1 auto;min-height:0;height:100%!important;margin:0}'+
  '.oc-modal.open-with-app-modal .oc-modal-body-message>div,.oc-modal.open-with-app-modal iframe{height:100%!important}';
 const add=()=>{if(!document.getElementById(css.id))document.head.appendChild(css);};if(document.head)add();else document.addEventListener('DOMContentLoaded',add);
 document.addEventListener('keydown',e=>{if(e.key!=='Escape'||e.defaultPrevented)return;const m=document.querySelector('.open-with-app-modal');if(!m)return;
  let c=null;try{c=cancelIn(m.querySelector('iframe')?.contentDocument);}catch(_){}if(c){e.preventDefault();e.stopPropagation();c.click();}},true);
 return;}
/* inside the dialog: Esc as Cancel, unless one of Drive's own menus or windows is open in the list (Esc closes that first) */
document.addEventListener('keydown',e=>{if(e.key!=='Escape'||e.defaultPrevented||otherLayer(document))return;const c=cancelIn(document);if(c){e.preventDefault();e.stopPropagation();c.click();}},true);
/* the kinds of file the editor opens: the dialog's own list (extensions and content types) */
const kinds=(q.get('embed-file-types')||'').split(',').map(s=>s.trim().toLowerCase()).filter(Boolean);
const opens=(name,type)=>!kinds.length||kinds.includes((name.split('.').pop()||'').toLowerCase())||kinds.includes((type||'').toLowerCase());
const token=()=>{try{for(const s of[localStorage,sessionStorage]){const k=Object.keys(s).find(x=>x.startsWith('oc_oAuth.user:'));if(k){const u=JSON.parse(s.getItem(k)||'null');return u?.access_token&&!(u.expires_at&&u.expires_at*1000<Date.now()+5000)?u.access_token:'';}}}catch(_){}return '';};
let openId='';try{openId=new URLSearchParams(window.parent.location.search).get('fileId')||'';}catch(_){}
async function changed(){const t=token();if(!t)return[];const found=new Map();
 for(const w of WINDOWS){const body='<?xml version="1.0"?><oc:search-files xmlns:oc="'+OC+'" xmlns:d="DAV:"><d:prop><oc:fileid/><oc:name/><d:getlastmodified/><d:getcontenttype/><d:resourcetype/></d:prop><oc:search><oc:pattern>mtime:"'+w+'"</oc:pattern><oc:limit>500</oc:limit></oc:search></oc:search-files>';
  const r=await fetch('/remote.php/dav/spaces/',{method:'REPORT',headers:{...ASKED,Authorization:'Bearer '+t,'Content-Type':'application/xml'},body});if(!r.ok)break;
  const xml=new DOMParser().parseFromString(await r.text(),'application/xml');
  for(const res of xml.getElementsByTagNameNS('DAV:','response')){const v=(ns,n)=>res.getElementsByTagNameNS(ns,n)[0]?.textContent||'';
   if(res.getElementsByTagNameNS('DAV:','collection').length)continue;const id=v(OC,'fileid'),name=v(OC,'name'),when=Date.parse(v('DAV:','getlastmodified'))||0;
   let where=name;try{where=decodeURIComponent(v('DAV:','href').replace(/^\/remote\.php\/dav\/spaces\/[^/]+\//,''));}catch(_){}
   if(id&&name&&id!==openId&&opens(name,v('DAV:','getcontenttype')))found.set(id,{id,name,when,where});}
  if(found.size>=MAX)break;}
 return [...found.values()].sort((a,b)=>b.when-a.when).slice(0,MAX);}
const css=document.createElement('style');
css.textContent='#uf-recent{margin:0 0 8px;padding:0 8px;min-height:0;overflow-y:auto;flex:0 1 auto}#uf-recent h3{margin:4px 8px 6px;font-size:13px;font-weight:600;color:var(--oc-color-text-muted,#5f6368)}'+
 '#uf-recent ul{list-style:none;margin:0;padding:0}#uf-recent button{display:block;width:100%;text-align:left;border:0;background:none;padding:5px 8px;border-radius:5px;font:inherit;font-size:13px;color:var(--oc-color-text-default,inherit);cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}'+
 '#uf-recent button:hover,#uf-recent button:focus-visible{background:var(--oc-color-background-hover,#e8eaed);outline:none}';
let list=null,asked=false;
const place=()=>{const pane=document.getElementById('web-nav-sidebar'),nav=pane?.querySelector('.oc-sidebar-nav');if(!nav)return;
 if(!asked){asked=true;changed().then(files=>{list=files;place();}).catch(()=>{list=[];});return;}
 if(!list||!list.length||document.getElementById('uf-recent'))return;
 if(!css.isConnected)document.head.appendChild(css);
 const box=document.createElement('section');box.id='uf-recent';const h=document.createElement('h3');h.textContent='Files changed recently';box.append(h);const ul=document.createElement('ul');
 for(const f of list){const li=document.createElement('li'),b=document.createElement('button');b.type='button';b.textContent=f.name;b.title=f.where;
  b.addEventListener('click',()=>{window.open(location.origin+'/f/'+encodeURIComponent(f.id),'_blank');cancelIn(document)?.click();});li.append(b);ul.append(li);}
 box.append(ul);nav.after(box);};
let busy=false;new MutationObserver(()=>{if(!busy){busy=true;requestAnimationFrame(()=>{busy=false;place();});}}).observe(document.documentElement,{childList:true,subtree:true});place();
})();
/* P308 (owner, 20 December 2026: "you're building context menu for sending a file. give a small lookup there for the
   sender to find recipient with name ... get this in the current build"): LocalSend on a thin client, Drive's half.
   Only after the Desk says LocalSend is on ({source:'cloud-desk',type:'localsend',on:true,types}; the Desk says it only
   on a thin client whose LocalSend service answers and may send) does Drive's right-click menu (and a row's own menu)
   on a file get "Send to…": any file the person can open in Drive, in any space and folder (owner, 20 December 2026: no
   send-folder limit), of a kind the thin client's setting allows (localsend.allowed_types: documents and images by
   default; the Desk passes the name endings, or "*" for any). A press closes the menu and tells the Desk ({source:'cloud-session',type:'ls-send',
   file:{id,name,size}}); the Desk shows the lookup and then asks this page for the file's bytes ('ls-file', answered
   'ls-file' with the bytes moved, never copied). Every Drive call carries the person's own sign-in. Saving a file
   received is P190's saveDownload ('ls-save', folder Downloads). */
(()=>{'use strict';if(window.self===window.top||window.__ufLocalSend)return;window.__ufLocalSend=true;
if(new URLSearchParams(location.search).get('embed')==='true')return;
const DESK='https://erp.example.com',ASKED={'X-Requested-With':'XMLHttpRequest'},OC='http://owncloud.org/ns',CAP=104857600,ITEM='uf-ls-send';
const token=()=>{try{for(const s of[localStorage,sessionStorage]){const k=Object.keys(s).find(x=>x.startsWith('oc_oAuth.user:'));if(k){const u=JSON.parse(s.getItem(k)||'null');return u?.access_token&&!(u.expires_at&&u.expires_at*1000<Date.now()+5000)?u.access_token:'';}}}catch(_){}return '';};
/* P308-DRIVE-PURE-BEGIN */
/* The allowed kinds: "*" (any), ".pdf" or "pdf" (the name's ending, any case) or a content type ("image/png", "image/*").
   The thin client decides a file's kind by its name's ending, so the name decides here too. */
function lsTypeOk(name,type,types){const ext=(/\.([A-Za-z0-9]{1,10})$/.exec(String(name||''))||[])[1]?.toLowerCase()||'',ct=String(type||'').toLowerCase().split(';')[0].trim();
 return(Array.isArray(types)?types:[]).some(t=>{t=String(t||'').toLowerCase().trim();if(!t)return false;if(t==='*')return true;if(t.includes('/'))return t.endsWith('/*')?ct.startsWith(t.slice(0,-1)):ct===t;return ext!==''&&ext===t.replace(/^\./,'');});}
/* P308-DRIVE-PURE-END */
let on=false,types=[],target=null;const known=new Map();
const auth=()=>{const t=token();return t?{...ASKED,Authorization:'Bearer '+t}:null;};
const props=xml=>new DOMParser().parseFromString(xml,'application/xml');
/* What the menu's file is: null unless it may be sent. Its space is the first part of its id (<space>!<item>); its path
   in that space comes from Drive's own lookup by id (meta-path-for-user). Asked once per file for 30 seconds. */
function look(id){if(known.has(id))return known.get(id);const job=(async()=>{const h=auth();if(!on||!h)return null;const sp=id.includes('!')?id.slice(0,id.indexOf('!')):'';if(!sp)return null;
 const m=await fetch('/remote.php/dav/meta/'+encodeURIComponent(id),{method:'PROPFIND',headers:{...h,Depth:'0','Content-Type':'application/xml'},body:'<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:oc="'+OC+'"><d:prop><oc:meta-path-for-user/></d:prop></d:propfind>'});
 if(!m.ok)return null;const path=props(await m.text()).getElementsByTagNameNS(OC,'meta-path-for-user')[0]?.textContent||'';
 const parts=path.split('/').filter(Boolean);if(!parts.length||parts.some(p=>p==='.'||p==='..'))return null;const url='/dav/spaces/'+encodeURIComponent(sp)+'/'+parts.map(encodeURIComponent).join('/');
 const r=await fetch(url,{method:'PROPFIND',headers:{...h,Depth:'0','Content-Type':'application/xml'},body:'<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:oc="'+OC+'"><d:prop><d:resourcetype/><d:getcontentlength/><d:getcontenttype/></d:prop></d:propfind>'});
 if(!r.ok)return null;const x=props(await r.text());if(x.getElementsByTagNameNS('DAV:','collection').length)return null;
 const name=parts[parts.length-1],type=x.getElementsByTagNameNS('DAV:','getcontenttype')[0]?.textContent||'';if(!lsTypeOk(name,type,types))return null;
 return{id,name,size:Number(x.getElementsByTagNameNS('DAV:','getcontentlength')[0]?.textContent||0)||0,url};})().catch(()=>null);
 known.set(id,job);setTimeout(()=>{if(known.get(id)===job)known.delete(id);},30000);return job;}
/* The file a menu is for: the row (list or tiles) right-clicked, or whose own menu button was pressed. */
const pickRow=e=>{const row=e.target?.closest?.('[data-item-id]');target=row?{id:String(row.getAttribute('data-item-id')||'')}:null;if(target&&target.id)void look(target.id);};
document.addEventListener('contextmenu',pickRow,true);document.addEventListener('click',e=>{if(e.target?.closest?.('[data-item-id]'))pickRow(e);},true);
const close=menu=>{const i=menu.closest('[data-tippy-root]')?._tippy;if(i)i.hide();else menu.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));};
/* "Send to…" in Drive's open menu, copied from the look of the menu's first item; a menu kept from an earlier file loses
   that file's item first. */
async function paint(){if(!on||!target)return;const was=target;for(const old of document.querySelectorAll('#oc-files-context-menu .'+ITEM))if(old.dataset.file!==was.id)old.remove();
 const menus=[...document.querySelectorAll('#oc-files-context-menu')].filter(m=>!m.querySelector('.'+ITEM));if(!menus.length)return;
 const f=await look(was.id);if(!f||was!==target)return;
 for(const menu of menus){if(menu.querySelector('.'+ITEM))continue;const list=menu.querySelector('ul');if(!list)continue;const model=list.querySelector('li'),btn=model?.querySelector('button');
  const li=document.createElement('li'),b=document.createElement('button');li.className=((model?.className||'')+' '+ITEM).trim();li.dataset.file=f.id;b.type='button';b.className=btn?.className||'';b.setAttribute('role','menuitem');
  const label=document.createElement('span');label.className='oc-files-context-action-label';label.textContent='Send to…';b.append(label);
  b.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();close(menu);window.parent.postMessage({source:'cloud-session',type:'ls-send',file:{id:f.id,name:f.name,size:f.size}},DESK);});
  li.append(b);list.append(li);}}
new MutationObserver(()=>{if(on&&target)void paint();}).observe(document.documentElement,{childList:true,subtree:true});
/* The Desk asks for the file's bytes, at most its limit. */
async function bytes(d){const id=String(d.id||'').slice(0,64),done=(ok,extra,moved)=>window.parent.postMessage(Object.assign({source:'cloud-session',type:'ls-file',id,ok},extra),DESK,moved||[]);
 const max=Math.min(Number(d.max)||0,CAP);if(!(max>0)||typeof d.file!=='string')return done(false,{reason:'bad-request'});
 try{const f=await look(d.file),h=auth();if(!h)return done(false,{reason:'signed-out'});if(!f)return done(false,{reason:'not-found'});if(f.size>max)return done(false,{reason:'too-large'});
  const r=await fetch(f.url,{headers:h});if(!r.ok)return done(false,{reason:'read-'+r.status});const buffer=await r.arrayBuffer();if(buffer.byteLength>max)return done(false,{reason:'too-large'});
  return done(true,{name:f.name,size:buffer.byteLength,buffer},[buffer]);}catch(_){return done(false,{reason:'error'});}}
const clean=(a,n,len)=>(Array.isArray(a)?a:[]).filter(x=>typeof x==='string'&&x.trim()&&x.length<=len).map(x=>x.trim()).slice(0,n);
addEventListener('message',e=>{if(e.origin!==DESK||e.source!==window.parent||e.data?.source!=='cloud-desk')return;const d=e.data;
 if(d.type==='localsend'){on=d.on===true;types=clean(d.types,100,100);known.clear();}
 else if(d.type==='ls-file'&&on)void bytes(d);});
})();
/* P17 (owner, 1 January 2027): Drive's page looks at the files a person picks or drops before the upload starts, here in the browser.
   A refused one is not sent, with the sentence for the person; the rest goes on. The table is the ERP's page File Rule, asked
   through the Desk with the person's own sign-in; without an answer it is the table as it ships. The same rule as
   file_links/file_rule.py and programs.py: tests/test_drive_file_rule.py puts the same files before both. */
(()=>{'use strict';if(window.__cloudFileRule)return;
const PROGRAM='program',MACRO='macro',ARCHIVE='locked_archive',OFFICE='locked_office',OTHER='locked_other',PDF='locked_pdf',SHIPPED=[PROGRAM,ARCHIVE,OFFICE,OTHER];
const TEXTS={[PROGRAM]:'Programs are not allowed.',[MACRO]:'Files with macros are not allowed.'},LOCKED='Locked files are not allowed. Unlock it and attach it again.',text=kind=>kind?TEXTS[kind]||LOCKED:'';
const KINDS=new Set('aab apk apks app appimage appinstaller application appref-ms appx appxbundle bash bat chm cmd com command cpl csh deb desktop diagcab dll drv elf exe flatpak flatpakref gadget hlp hta inf ipa jar jnlp js jse ksh lnk mjs msc msi msix msixbundle msp mst ocx php pif pkg pl ps1 ps1xml psd1 psm1 py pyc pyw pyz rb reg rpm run scf scpt scr sct settingcontent-ms sh snap so sys vbe vbs wll workflow ws wsc wsf wsh xapk xll zsh'.split(' '));
const MACROS='docm dotm xlsm xltm xlam xlsb pptm potm ppsm ppam sldm xla'.split(' ');
const WORDS=['com','pl','run'],HEAD=4096,ONE=16<<20,ALL=64<<20,OLD=200<<20,LIST=16<<20,DEPTH=3,MOST=20000;
const latin=b=>{let s='';for(let i=0;i<b.length;i+=8192)s+=String.fromCharCode.apply(null,b.subarray(i,i+8192));return s;};
const utf8=b=>new TextDecoder().decode(b),utf16=b=>new TextDecoder('utf-16le').decode(b);
const view=b=>new DataView(b.buffer,b.byteOffset,b.byteLength),u16=(b,i)=>view(b).getUint16(i,true),u32=(b,i)=>view(b).getUint32(i,true),u64=(b,i)=>Number(view(b).getBigUint64(i,true));
const part=async(f,from,size)=>new Uint8Array(await f.slice(from,from+size).arrayBuffer());
const has=(b,...starts)=>{const s=latin(b.subarray(0,20));return starts.some(x=>s.startsWith(x));};
/* [the ending, the letters before it], without the folder and what nobody sees and Windows leaves out */
function endOf(name){const s=name.slice(-300).split(/[\\/]/).pop().replace(/\s/g,' ').replace(/\p{C}/gu,'').replace(/^[ .<>:"|?*]+|[ .<>:"|?*]+$/g,''),at=s.lastIndexOf('.');
 return at<0?['',s]:[s.slice(at+1).trim().toLowerCase(),s.slice(0,at).trim()];}
const plain=n=>{try{return decodeURIComponent(n);}catch(_){return n;}};
const byName=name=>[name.slice(-300),plain(name.slice(-300))].map(n=>endOf(n)[0]).find(e=>KINDS.has(e))||'';
const byBytes=h=>has(h,'\x7fELF','\xca\xfe\xba\xbe','\xfe\xed\xfa\xce','\xfe\xed\xfa\xcf','\xce\xfa\xed\xfe','\xcf\xfa\xed\xfe','L\0\0\0\x01\x14\x02\0','dex\n','!<arch>\ndebian','\xed\xab\xee\xdb','xar!')||(has(h,'MZ')&&h.subarray(0,64).includes(0));
/* "order-firm.com" is no program when it is a PDF or a picture, or is written like an address and does not begin like something that runs */
function address(name,end,h){if(!WORDS.includes(end)||byBytes(h)||has(h,'#!'))return false;if(has(h,'\0\x05\x16\x07')&&name.split(/[\\/]/).pop().startsWith('._'))return true;
 const said=endOf(plain(name.slice(-300)))[1].toLowerCase();return has(h,'%PDF-','\x89PNG\r\n','\xff\xd8\xff','GIF8','II*\0','MM\0*')||(has(h,'RIFF')&&latin(h.subarray(8,12))==='WEBP')||[' ','www.','@'].some(x=>said.includes(x));}
const starter=b=>b.length>=1<<20||[...latin(b).replace(/\0/g,'').replace(/\r/g,'\n').replace(/^[\xef\xbb\xbf\xff\xfe]+/,'').matchAll(/^[ \t]*url[ \t]*=[ \t]*(\S*)/gim)].some(m=>!/^https?:\/\//i.test(m[1]));
/* An older Office file, the shell around a locked newer one, or a Windows installer */
function older(d,w){const size=1<<u16(d,30);if(size!==512&&size!==4096)return'';
 const sector=n=>{const b=d.subarray((n+1)*size,(n+2)*size);if(!b.length)throw 0;return b;},nums=b=>{const o=[];for(let i=0;i+4<=b.length;i+=4)o.push(u32(b,i));return o;};
 const join=l=>{const o=new Uint8Array(l.reduce((n,b)=>n+b.length,0));let at=0;for(const b of l){o.set(b,at);at+=b.length;}return o;};
 const fat=nums(d.subarray(76,512));let more=u32(d,68);while(more<0xfffffffa){const b=nums(sector(more));more=b.pop();for(const n of b)fat.push(n);if(fat.length>d.length/size+2*size)throw 0;}
 const table=new Uint32Array(fat.filter(n=>n<0xfffffffa).length*size/4);let fill=0;for(const n of fat)if(n<0xfffffffa){const b=nums(sector(n));table.set(b,fill);fill+=b.length;}
 const chain=(n,t)=>{const o=[];while(n<0xfffffffa){if(n>=t.length||o.length>t.length)throw 0;o.push(n);n=t[n];}return o;},whole=(n,t=table)=>join(chain(n,t).map(sector));
 const list=whole(u32(d,48)),found=new Map();let root=null;
 if(latin(list.subarray(80,96))==='\x84\x10\x0c\0\0\0\0\0\xc0\0\0\0\0\0\0F'&&w.has(PROGRAM))return PROGRAM;
 if(!w.has(OFFICE)&&!w.has(MACRO))return'';
 for(let at=0;at+128<=list.length;at+=128){const kind=list[at+66];if(![1,2,5].includes(kind))continue;const name=utf16(list.subarray(at,at+Math.max(0,Math.min(u16(list,at+64),64)-2))).toLowerCase(),e={kind,start:u32(list,at+116),size:u32(list,at+120)};if(kind===5)root=root||e;else if(!found.has(name)||kind===2)found.set(name,e);}
 if(w.has(OFFICE)&&found.has('encryptedpackage'))return OFFICE;
 const stream=name=>{const e=found.get(name);if(!e||e.kind!==2||!e.size)return new Uint8Array();if(e.size>=u32(d,56))return whole(e.start).subarray(0,e.size);
  const small=whole(root.start),t=nums(whole(u32(d,60)));return join(chain(e.start,t).map(n=>small.subarray(n*64,n*64+64))).subarray(0,e.size);};
 let macros=['macros','vba','_vba_project','_vba_project_cur'].some(x=>found.has(x));
 for(const name of['workbook','book']){const s=stream(name);for(let at=0;at+4<=s.length;){const kind=u16(s,at),n=u16(s,at+2);if(kind===0x2f&&w.has(OFFICE))return OFFICE;if(kind===0x85&&[1,6].includes(s[at+9]))macros=true;if(kind===10||!(kind||n))break;at+=4+n;}}
 if(w.has(OFFICE)){const s=stream('worddocument');if(s.length>=12&&has(s,'\xec\xa5','\xdc\xa5')&&s[11]&1)return OFFICE;if(latin(stream('current user').subarray(12,16))==='\xdf\xc4\xd1\xf3')return OFFICE;}
 return w.has(MACRO)&&(macros||/\x02\0\0\x04\x0c\0\0\0[^]{4}(?!\0{4})[^]{4}/.test(latin(stream('powerpoint document'))))?MACRO:'';}
/* LZMA and LZMA2, only for the list of a 7z that is packed itself, as 7-Zip writes it. LZMA2 is LZMA in pieces, some of them not packed. */
function unpack(src,first,length,pieces){const out=new Uint8Array(length),fresh=n=>new Uint16Array(n).fill(1024),lens=()=>({c:fresh(2),low:fresh(128),mid:fresh(128),high:fresh(256)});
 let lc,lp,pb,at=0,end=src.length,code,range,n=0,zero=0,state,rep,lit,match,isRep,g0,g1,g2,long,slots,spec,align,L,R;
 const ways=v=>{if(!(v<225)||v%9+(v/9|0)%5>4)throw 0;lc=v%9;lp=(v/9|0)%5;pb=v/45|0;};
 const clear=()=>{state=0;rep=[0,0,0,0];lit=fresh(0x300<<(lc+lp));match=fresh(192);isRep=fresh(12);g0=fresh(12);g1=fresh(12);g2=fresh(12);long=fresh(192);slots=fresh(256);spec=fresh(128);align=fresh(16);L=lens();R=lens();};
 const start=()=>{code=((src[at+1]<<24)|(src[at+2]<<16)|(src[at+3]<<8)|src[at+4])>>>0;range=0xffffffff;at+=5;};
 const more=()=>{if(range<0x1000000){if(at>=end+4)throw 0;range=(range<<8)>>>0;code=((code<<8)|(at<end?src[at]:0))>>>0;at++;}};
 const bit=(p,i)=>{const b=(range>>>11)*p[i];let r;if(code<b){range=b;p[i]+=(2048-p[i])>>5;r=0;}else{range-=b;code-=b;p[i]-=p[i]>>5;r=1;}more();return r;};
 const tree=(p,bits,from=0)=>{let m=1;for(let i=0;i<bits;i++)m=m<<1|bit(p,from+m);return m-(1<<bits);},back=(p,bits,from)=>{let m=1,v=0;for(let i=0;i<bits;i++){const b=bit(p,from+m);m=m<<1|b;v|=b<<i;}return v;};
 const len=(l,p)=>!bit(l.c,0)?tree(l.low,3,p<<3):!bit(l.c,1)?8+tree(l.mid,3,p<<3):16+tree(l.high,8);
 const run=stop=>{while(n<stop){const here=n-zero,p=here&((1<<pb)-1);if(!bit(match,state*16+p)){const before=here?out[n-1]:0,base=0x300*(((here&((1<<lp)-1))<<lc)+(before>>(8-lc)));let m=1;
   if(state>=7){let b=out[n-rep[0]-1];while(m<256){const k=b>>7&1;b<<=1;const r=bit(lit,base+((1+k)<<8)+m);m=m<<1|r;if(k!==r)break;}}while(m<256)m=m<<1|bit(lit,base+m);
   out[n++]=m;state=state<4?0:state<10?state-3:state-6;continue;}
  let size;if(bit(isRep,state)){if(!bit(g0,state)){if(!bit(long,state*16+p)){state=state<7?9:11;if(rep[0]>=here)throw 0;out[n]=out[n-rep[0]-1];n++;continue;}}
   else{let d;if(!bit(g1,state))d=rep[1];else{if(!bit(g2,state))d=rep[2];else{d=rep[3];rep[3]=rep[2];}rep[2]=rep[1];}rep[1]=rep[0];rep[0]=d;}size=len(R,p);state=state<7?8:11;}
  else{rep=[0,rep[0],rep[1],rep[2]];size=len(L,p);state=state<7?7:10;const slot=tree(slots,6,Math.min(size,3)<<6);let d=slot;
   if(slot>=4){const bits=(slot>>1)-1;d=(2|slot&1)<<bits;if(slot<14)d+=back(spec,bits,d-slot);else{let v=0;for(let i=0;i<bits-4;i++){range>>>=1;const b=code>=range?1:0;if(b)code-=range;v=v<<1|b;more();}d=(d+v*16+back(align,4,0))>>>0;}}
   if(d===0xffffffff)return;rep[0]=d;}
  if(rep[0]>=here)throw 0;for(size+=2;size-->0&&n<stop;n++)out[n]=out[n-rep[0]-1];}};
 if(!pieces){ways(first);clear();start();run(length);return out.subarray(0,n);}
 for(let next=0;n<length&&next<src.length&&src[next];){const kind=src[next],low=(src[next+1]<<8|src[next+2])+1;
  if(kind<128){if(kind>2)throw 0;if(kind===1)zero=n;const b=src.subarray(next+3,next+3+Math.min(low,length-n));out.set(b,n);n+=b.length;next+=3+low;continue;}
  const how=kind>>5&3,packed=(src[next+3]<<8|src[next+4])+1;at=next+5;if(how===3)zero=n;if(how>1)ways(src[at++]);if(how)clear();else if(!lit)throw 0;end=next=at+packed;start();run(Math.min(length,n+((kind&31)<<16)+low));}
 return out.subarray(0,n);}
function reader(b){let at=0;const r={take(n){if(n<0||at+n>b.length)throw 0;at+=n;return b.subarray(at-n,at);},number(){const first=r.take(1)[0];let v=0;for(let i=0;i<8;i++){if(!(first&(0x80>>i)))return v+(first&(0x7f>>i))*2**(8*i);v+=r.take(1)[0]*2**(8*i);}return v;},
 want(...m){const x=r.take(1)[0];if(!m.includes(x))throw 0;return x;},go(n){at=n;},get at(){return at;}};return r;}
async function seven(f,w){const h=await part(f,0,32);let size=u64(h,20),list;if(!(size>0&&size<=LIST))return'';list=await part(f,32+u64(h,12),size);
 for(let i=0;i<3;i++){if(latin(list).includes('\x24\x06\xf1\x07\x01'))return w.has(ARCHIVE)?ARCHIVE:'';if(list[0]!==0x17)break;
  const r=reader(list);r.want(0x17);r.want(6);const place=r.number(),streams=r.number();r.want(9);size=r.number();if(r.want(0,10)===10){r.want(1);r.take(4);r.want(0);}for(const m of[7,11,1,0,1])r.want(m);
  const flags=r.take(1)[0],coder=latin(r.take(flags&15)),set=flags&32?r.take(r.number()):[];r.want(12);const length=r.number();if(streams!==1||flags&0xd0||!(length>0&&length<=LIST)||size>LIST)return'';
  const data=await part(f,32+place,size);if(coder==='\0')list=data;else if(coder==='\x03\x01\x01'&&set.length===5&&set[0]<225)list=unpack(data,set[0],length);else if(coder==='\x21')list=unpack(data,0,length,true);else return'';}
 if(list[0]!==1||!w.has(PROGRAM))return'';
 for(let at=list.indexOf(17),seen=0,marks=0;at>=0&&seen<20&&marks++<200000;at=list.indexOf(17,at+1)){try{const r=reader(list);r.go(at+1);const n=r.number(),from=r.at;if(n>=5&&n%2&&list[from]===0&&from+n<=list.length&&!list[from+n-1]&&!list[from+n-2]){seen++;if(named(utf16(list.subarray(from+1,from+n)).split('\0').slice(0,5000)))return PROGRAM;}}catch(_){}}
 return'';}
const named=names=>names.some(n=>{const e=byName(n);return e&&!address(n,e,new Uint8Array());});
async function rar4(f,w){let bad='';for(let at=7,i=0;i<MOST;i++){const h=await part(f,at,7);if(h.length<7)break;const kind=h[2],flags=u16(h,3),size=u16(h,5);if(kind===0x7b||size<7)break;const r=await part(f,at+7,size-7);
  let more=flags&0x8000||kind===0x74||kind===0x7a?u32(r,0):0;if(kind===0x73&&flags&0x80)return w.has(ARCHIVE)?ARCHIVE:bad;
  if(kind===0x74){if(flags&4&&w.has(ARCHIVE))return ARCHIVE;const from=flags&0x100?33:25;if(flags&0x100)more+=u32(r,25)*2**32;if(named([utf8(r.subarray(from,from+u16(r,19))).split('\0')[0]])&&w.has(PROGRAM))bad=PROGRAM;}at+=size+more;}return bad;}
async function rar5(f,w){let bad='';const num=(b,at)=>{let v=0;for(let i=0;i<10;i++){const x=b[at+i];if(x===undefined)throw 0;v+=(x&127)*2**(7*i);if(x<128)return[v,at+i+1];}throw 0;};
 for(let at=8,i=0;i<MOST;i++){const[size,from]=num(await part(f,at,14),4);if(!(size>0&&size<=2<<20))break;const h=await part(f,at+from,size);if(h.length<size)break;
  let kind,flags,extra=0,more=0,p,x;[kind,p]=num(h,0);[flags,p]=num(h,p);if(flags&1)[extra,p]=num(h,p);if(flags&2)[more,p]=num(h,p);if(kind===4)return w.has(ARCHIVE)?ARCHIVE:bad;if(kind===5)break;
  if(kind===2){[x,p]=num(h,p);const how=x;[,p]=num(h,p);[,p]=num(h,p);p+=(how&2?4:0)+(how&4?4:0);[,p]=num(h,p);[,p]=num(h,p);[x,p]=num(h,p);if(w.has(PROGRAM)&&named([utf8(h.subarray(p,p+x))]))bad=PROGRAM;
   for(let e=Math.max(p,size-extra);e<size;){const[long,next]=num(h,e);if(num(h,next)[0]===1&&w.has(ARCHIVE))return ARCHIVE;if(!long)break;e=next+long;}}
  at+=from+size+more;}return bad;}
/* The files in a zip, from its list */
async function listed(f,room){const from=Math.max(0,f.size-65557),tail=await part(f,from,65557);let at=tail.length-22;while(at>=0&&!(tail[at]===80&&tail[at+1]===75&&tail[at+2]===5&&tail[at+3]===6))at--;if(at<0)return null;
 let count=u16(tail,at+10),size=u32(tail,at+12),start=u32(tail,at+16),end=from+at;
 if(count===0xffff||size===0xffffffff||start===0xffffffff){const near=await part(f,end-20,20);if(has(near,'PK\x06\x07')){const big=await part(f,end-76,56);if(has(big,'PK\x06\x06')){count=u64(big,32);size=u64(big,40);start=u64(big,48);end-=76;}}}
 if(count>Math.min(5000,room.names)||size>4<<20||size>end)return[];const list=await part(f,end-size,size),moved=end-size-start,out=[];
 for(let p=0;p+46<=list.length&&has(list.subarray(p),'PK\x01\x02');){const n=u16(list,p+28),raw=list.subarray(p+46,p+46+n),flags=u16(list,p+8),name=flags&0x800?utf8(raw):latin(raw);
  if(!name.endsWith('/'))out.push({name,locked:flags&1,how:u16(list,p+10),size:u32(list,p+20),at:u32(list,p+42)+moved});p+=46+n+u16(list,p+30)+u16(list,p+32);}
 room.names-=out.length;return out;}
async function begins(f,e,most){const h=await part(f,e.at,30);if(!has(h,'PK\x03\x04'))return new Uint8Array();const from=e.at+30+u16(h,26)+u16(h,28),packed=f.slice(from,from+e.size);if(e.how===0)return part(packed,0,most);if(e.how!==8)return new Uint8Array();
 const out=new Uint8Array(most),read=packed.stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader();let n=0;
 try{while(n<most){const{done,value}=await read.read();if(done)break;const b=value.subarray(0,most-n);out.set(b,n);n+=b.length;}}catch(_){}read.cancel().catch(()=>{});return out.slice(0,n);}
async function zipped(f,room,depth,w){if(depth>DEPTH)return'';const files=await listed(f,room);if(!files)return'';const document=files[0]?.name==='mimetype';
 if(w.has(PROGRAM))for(const e of files){const kind=byName(e.name);if(kind&&!(document&&(kind==='py'||kind==='js')&&e.name.startsWith('Scripts/'))&&(!WORDS.includes(kind)||e.locked||!address(e.name,kind,await begins(f,e,HEAD))))return PROGRAM;}
 if(w.has(ARCHIVE)&&files.some(e=>e.locked))return ARCHIVE;
 for(const e of files){const low=e.name.replace(/\\/g,'/').toLowerCase(),kind=low==='meta-inf/manifest.xml'?OFFICE:low==='[content_types].xml'?MACRO:'';if(w.has(MACRO)&&(low.split('/').pop().startsWith('vbaproject')||low.includes('/macrosheets/')||MACROS.some(x=>low.endsWith('.'+x))))return MACRO;
  if(e.locked||room.bytes<=0)continue;const list=!!kind;let b=await begins(f,e,list?1<<20:HEAD);if(list&&w.has(kind)&&latin(b).includes(kind===OFFICE?'encryption-data':'macroEnabled'))return kind;
  if(!list&&b.length===HEAD&&(contains(b)||endOf(e.name)[0]==='url'||(w.has(PDF)&&pdf(b))))b=await begins(f,e,Math.min(ONE,Math.max(HEAD,room.bytes)));room.bytes-=b.length;
  const found=await inside(new Blob([b]),e.name,room,depth+1,w);if(found)return found;}
 return'';}
const contains=h=>has(h,'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1','PK\x03\x04',"7z\xbc\xaf'\x1c",'Rar!\x1a\x07');
const pdf=h=>latin(h.subarray(0,1024)).includes('%PDF-');
async function inside(f,name,room,depth,w){try{const h=await part(f,0,HEAD),end=endOf(name)[0];if(w.has(PROGRAM)&&byBytes(h))return PROGRAM;if(w.has(PROGRAM)&&end==='url'&&starter(await part(f,0,1<<20)))return PROGRAM;
  if(w.has(OTHER)&&(/^[\xef\xbb\xbf \t\r\n]*(-----BEGIN PGP MESSAGE-----|age-encryption\.org\/v1|-----BEGIN AGE ENCRYPTED FILE-----|Salted__)/.test(latin(h))||['gpg','pgp','axx','aes'].includes(end)))return OTHER;
  if(has(h,'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'))return f.size<=OLD?older(await part(f,0,f.size),w):'';if(has(h,"7z\xbc\xaf'\x1c"))return await seven(f,w);if(has(h,'Rar!\x1a\x07\0'))return await rar4(f,w);if(has(h,'Rar!\x1a\x07\x01\0'))return await rar5(f,w);
  if(w.has(PDF)&&pdf(h))return f.size<=OLD&&/\/Encrypt\s{0,20}(?:\d{1,10}\s{1,20}\d{1,5}\s{1,20}R|<<)/.test(latin(await part(f,0,f.size)))?PDF:'';
  return await zipped(f,room,depth,w);}catch(_){return'';}}
/* What the table refuses in this file, or ''. A program counts first, as in file_rule.py. */
async function look(f,name,table){const w=new Set(table?.refused||SHIPPED),fresh=()=>({names:20000,bytes:ALL}),end=byName(name),own=endOf(name)[0];
 try{if(w.has(PROGRAM)){if((end&&!address(name,end,await part(f,0,HEAD)))||(own&&table?.more?.includes(own)))return PROGRAM;if(await inside(f,name,fresh(),1,new Set([PROGRAM])))return PROGRAM;}
  return w.has(MACRO)&&MACROS.includes(own)?MACRO:await inside(f,name,fresh(),1,w);}catch(_){return'';}}
/* The table now, asked for each choice of files; the Desk answers within three seconds or it is the one that ships. */
const DESK='https://erp.example.com';
const table=()=>window.self===window.top?Promise.resolve(null):new Promise(done=>{const id='file-rule-'+Math.random().toString(36).slice(2),end=x=>{removeEventListener('message',on);clearTimeout(timer);done(x);},words=x=>Array.isArray(x)&&x.every(y=>typeof y==='string'),
 on=e=>{if(e.origin===DESK&&e.source===window.parent&&e.data?.source==='cloud-desk'&&e.data.type==='file-rule'&&e.data.id===id)end(words(e.data.refused)&&words(e.data.more)?{refused:e.data.refused,more:e.data.more}:null);},timer=setTimeout(()=>end(null),3000);
 addEventListener('message',on);window.parent.postMessage({source:'cloud-session',type:'file-rule',id},DESK);});
window.__cloudFileRule={look,text};
const slow=(job,ms)=>Promise.race([job,new Promise(r=>setTimeout(()=>r(''),ms))]);
function watch(){const globals=document.getElementById('owncloud')?.__vue_app__?.config?.globalProperties,service=globals?.$uppyService,uppy=service?.uppy;if(!uppy?.addFiles)return false;
 const add=uppy.addFiles.bind(uppy);
 uppy.addFiles=async files=>{const list=Array.from(files),now=await table(),said=[];
  const one=x=>{const f=x instanceof Blob?x:x?.data;return f instanceof Blob?slow(look(f,String(x.name||f.name||''),now).then(text),20000):'';};
  for(let i=0;i<list.length;i+=4)said.push(...await Promise.all(list.slice(i,i+4).map(one)));const free=list.filter((_,i)=>!said[i]);
  for(const title of new Set(said.filter(Boolean))){const names=list.filter((_,i)=>said[i]===title).map(x=>String(x.name||x.data?.name||''));
   if(names.length){const say={title,desc:names.slice(0,5).join(', ')+(names.length>5?' …':'')},store=globals.$pinia?._s?.get('messages');if(store?.showErrorMessage)store.showErrorMessage(say);else alert(title+'\n'+say.desc);}}
  if(free.length)return add(free);service.clearInputs?.();};
 return true;}
if(!watch()){let tries=0;const t=setInterval(()=>{if(watch()||++tries>600)clearInterval(t);},100);}
})();
