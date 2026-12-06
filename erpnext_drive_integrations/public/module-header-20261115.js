/* The Frappe app's sidebar header: the module name opens a flat dropdown of the app's modules (P170 rework, owner,
   2 December 2026: no app logo, no second level); the selected module's own menu stays in the column.
   The logo is a plain picture (owner, 2 December 2026: "all frappe apps icons on app pages are linked to
   .../place_holder / need to remove this link"); the Desk's own top bar is the way to the other applications.
   The sidebar deliberately has no extra item that duplicates the portal menu (owner decision;
   tests/test_app_menu_link.py). */
(()=>{'use strict';if(window.__ufModuleHeader)return;window.__ufModuleHeader=true;
const style=document.createElement('style');style.textContent=`
body.uf-module-header .uf-hide-home,body.uf-module-header #desk-dock,body.uf-module-header .sidebar-header{display:none!important}
.uf-app-heading{display:flex;align-items:center;gap:8px;padding:12px;min-height:66px;flex:none}
.uf-module-picker{display:flex;align-items:center;justify-content:space-between;gap:8px;min-width:0;flex:1;border:0;background:transparent;color:var(--text-color);padding:8px 4px;font:inherit;font-weight:500;text-align:left;border-radius:6px;cursor:pointer}
.uf-module-picker span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.uf-module-picker svg{flex-shrink:0;width:16px;height:16px}.uf-module-picker:hover{background:var(--control-bg)}
.uf-fixed-actions{padding:0 8px;flex:none}.uf-fixed-actions button{display:flex;align-items:center;justify-content:flex-start;gap:8px;width:100%;height:28px;margin:0 0 2px;padding:0 8px;border:0;border-radius:var(--radius,6px);background:transparent;color:var(--ink-gray-6);text-align:left;font-family:inherit;font-size:var(--text-sm);font-weight:var(--font-weight-regular,400);line-height:1.15;letter-spacing:.02em;cursor:pointer}.uf-fixed-actions button:hover{background:var(--control-bg)}.uf-fixed-actions button>span,.uf-fixed-actions a>span{flex:1;min-width:0}.uf-fixed-actions a{display:flex;align-items:center;gap:8px;width:100%;height:28px;margin:0 0 2px;padding:0 8px;border-radius:var(--radius,6px);color:var(--ink-gray-6);font-size:var(--text-sm);text-decoration:none}.uf-fixed-actions a:hover{background:var(--control-bg);text-decoration:none}.uf-fixed-actions svg{width:16px;height:16px;flex-shrink:0}body.uf-module-header .body-sidebar .dropdown-navbar-user{display:block!important}
body.uf-module-header .body-sidebar-top{overflow-x:hidden!important;min-width:0;border-top:1px solid var(--border-color);padding-top:8px!important}
body.uf-module-header:not(.uf-erp-utilities) .standard-items-band{display:none!important}
body.uf-module-header.uf-erp-utilities .standard-items-band>.navbar-modal-search-mobile,body.uf-module-header.uf-erp-utilities .standard-items-band>.sidebar-notification{display:block!important}
body.uf-module-header.uf-erp-utilities .standard-items-band{padding-top:0!important;margin-bottom:8px!important}
body.uf-module-header:not(.uf-erp-utilities) .uf-help{display:none!important}
body.uf-module-header.uf-user-moved .body-sidebar .dropdown-navbar-user,body.uf-module-header.uf-user-moved .body-sidebar .body-sidebar-bottom{display:none!important}
.uf-fixed-actions button[hidden]{display:none!important}
.uf-app-heading{position:relative;min-height:52px}
.uf-module-picker{font-weight:600}.uf-module-picker svg{transition:transform .15s}.uf-module-picker[aria-expanded=true] svg{transform:rotate(180deg)}
.uf-module-menu{position:absolute;top:calc(100% - 6px);left:10px;z-index:1040;min-width:220px;max-width:min(320px,calc(100vw - 24px));max-height:min(70vh,520px);overflow-y:auto;margin:0;padding:4px;list-style:none;border-radius:var(--border-radius-md,8px);background:var(--fg-color,#fff);color:var(--text-color);box-shadow:0 0 0 1px var(--border-color),var(--shadow-lg,0 8px 24px rgba(0,0,0,.15))}
.uf-module-menu[hidden]{display:none!important}
.uf-module-menu li{display:block;padding:7px 10px;border-radius:6px;cursor:pointer;font-size:var(--text-sm,13px);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.uf-module-menu li:hover,.uf-module-menu li:focus-visible{background:var(--control-bg);outline:none}.uf-module-menu li[aria-current=true]{font-weight:600}
/* P170 rework (owner, 2 December 2026, answer (a)): inside the Desk on a desktop the five controls are icons in the
   Desk's top bar, so their sidebar rows are hidden; at phone width they stay, for the P153 bottom bar. */
@media (min-width:768px){body.uf-in-desk.uf-module-header .uf-fixed-actions{display:none!important}}
`;document.head.append(style);
let queued=false,entryHandled=false,menuEl=null,lastTools='';
if(window.self!==window.top)document.body.classList.add('uf-in-desk');
/* The five Desk controls, in the top bar's order (Reload first). This frame tells the Desk's top bar which of them it
   has, and runs the one the top bar asks for (P170 rework). Same origin as the Desk; nothing sensitive is sent. */
const CONTROLS=[
 ['reload','Reload',s=>userOptions(s).find(x=>x.name==='reload')?.onclick?.()],
 ['search','Search',()=>document.querySelector('.body-sidebar .navbar-modal-search-mobile')?.click()],
 ['settings','My Settings',s=>userOptions(s).find(x=>x.name==='settings')?.onclick?.()],
 ['workspace-selector','Manage Dock',s=>userOptions(s).find(x=>x.name==='workspace-selector')?.onclick?.()],
 ['edit-sidebar','Edit Sidebar',s=>s?.sidebar_header?.menu_items?.().flatMap(g=>g.options||[]).find(x=>x.name==='edit-sidebar')?.onclick?.()]];
function sendTools(sidebar){if(window.self===window.top)return;const names=new Set(userOptions(sidebar).map(o=>o.name));
 const has={search:!!document.querySelector('.body-sidebar .navbar-modal-search-mobile'),'edit-sidebar':!!sidebar?.sidebar_header?.menu_items?.().flatMap(g=>g.options||[]).find(x=>x.name==='edit-sidebar')};
 const tools=CONTROLS.filter(([n])=>n in has?has[n]:names.has(n)).map(([name,label])=>({name,label}));const key=tools.map(t=>t.name).join();
 if(key===lastTools)return;lastTools=key;try{window.parent.postMessage({source:'cloud-session',type:'desk-tools',tools},location.origin);}catch(_){}}
addEventListener('message',e=>{if(e.source!==window.parent||e.origin!==location.origin||e.data?.source!=='cloud-desk'||e.data.type!=='run-control')return;
 const c=CONTROLS.find(([n])=>n===e.data.name);if(c){try{c[2](window.frappe?.app?.sidebar);}catch(_){}}});
function closeMenu(){if(!menuEl||menuEl.hidden)return;menuEl.hidden=true;menuEl.previousElementSibling?.setAttribute('aria-expanded','false');}
function openMenu(button,sidebar){if(!button||!sidebar)return;
 if(!menuEl){menuEl=document.createElement('ul');menuEl.className='uf-module-menu';menuEl.setAttribute('role','menu');menuEl.hidden=true;
  document.addEventListener('pointerdown',ev=>{if(!ev.target.closest('.uf-app-heading'))closeMenu();},true);
  document.addEventListener('keydown',ev=>{if(ev.key==='Escape')closeMenu();});}
 if(menuEl.previousElementSibling!==button)button.after(menuEl);
 /* P179: rebuild only when the list changed. Rebuilding on every refresh woke the observer again, every frame,
    so the entry under the pointer was replaced between press and release and no click ever landed. */
 const groups=moduleGroups(sidebar),listKey=sidebar.current_module+'|'+groups.map(g=>g.key+':'+g.label).join();
 if(menuEl.dataset.list!==listKey){menuEl.dataset.list=listKey;menuEl.replaceChildren();
 for(const g of groups){const li=document.createElement('li');li.textContent=g.label;li.setAttribute('role','menuitem');li.tabIndex=0;if(g.key===sidebar.current_module)li.setAttribute('aria-current','true');
  const go=()=>{closeMenu();g.onActivate();};li.addEventListener('click',go);li.addEventListener('keydown',ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();go();}});menuEl.append(li);}}
 menuEl.hidden=false;button.setAttribute('aria-expanded','true');}
/* P179 (owner, 4 December 2026: "left pane is not showing when it opens so i dont have a wayback"): inside the
   Desk on a desktop the left column stays on every page. The framework removes it for a page that asks for that,
   and for a page that never makes a standard page (India Compliance's account form); its other ways out are not
   there inside the Desk. Phones keep the framework's drawer. */
function keepPane(sidebar){if(window.self===window.top||sidebar.__ufPane||typeof sidebar.page_allows_sidebar!=='function')return;
 const own=sidebar.page_allows_sidebar;sidebar.__ufPane=true;
 sidebar.page_allows_sidebar=function(){const shown=window.frappe?.container?.page;
  if(shown&&this.current_module){
   if(!frappe.is_mobile()){if(shown.page)shown.page.hide_sidebar=false;return true;}
   if(!shown.page)return true; /* a phone: only a page that never made a standard page needs the drawer allowed */
  }
  return own.call(this);};
 sidebar.apply_page_visibility?.();}
/* P179 (owner, 4 December 2026: "make one item close when another one expands"): of the sections that fold, one
   is open at a time. A module opens with only the section of the page on screen. The folded rail is left alone. */
const folding=list=>(list||[]).filter(s=>s?.$drop_icon&&s.items?.length&&s.wrapper);
function sectionLists(items,found=[]){const own=folding(items);if(own.length)found.push(own);for(const s of own)sectionLists(s.items,found);return found;}
const holdsPage=s=>[...s.wrapper[0].querySelectorAll('a.item-anchor[href]')].some(a=>{try{return decodeURIComponent(new URL(a.href,location.href).pathname).replace(/\/$/,'')===decodeURIComponent(location.pathname).replace(/\/$/,'');}catch(_){return false;}});
function shut(section){if(section.collapsed&&section.$drop_icon.attr('data-state')==='closed')return;section.close();section.save_section_break_state?.();}
let seenSections=new WeakSet(),seenPage='';
function oneSection(sidebar){if(!sidebar.sidebar_expanded&&!frappe.is_mobile())return;
 for(const list of sectionLists(sidebar.items)){const fresh=!seenSections.has(list[0]),moved=seenPage!==location.pathname;if(!fresh&&!moved)continue;
  const here=list.find(holdsPage);if(fresh||here)for(const s of list)if(s!==here)shut(s);
  if(here&&here.collapsed)here.open();seenSections.add(list[0]);}
 seenPage=location.pathname;}
document.addEventListener('click',ev=>{const sidebar=window.frappe?.app?.sidebar;if(!sidebar)return;
 for(const list of sectionLists(sidebar.items)){const picked=list.find(s=>s.wrapper[0].querySelector(':scope > .standard-sidebar-item')?.contains(ev.target));
  if(picked&&!picked.collapsed){for(const s of list)if(s!==picked)shut(s);return;}}});
/* P179 (owner, 4 December 2026, "build 2 level menus in single with indentation. so the user can invoke a menu in
   single try"; phones only, his choice A): one list in the panel. The app's modules, the one on screen unfolded, each
   module's screens indented beneath it, its own headers (Reports, Setup) one step further. Unfolding a module changes
   no page; one module and one header are open at a time; a screen opens with one tap and the panel closes. Computers
   keep the left column and the flat list. */
const PHONE_QUERY='(max-width: 767.98px)';
const treeStyle=document.createElement('style');treeStyle.id='uf-phone-tree';treeStyle.textContent=`
.uf-tree,.uf-slim-head{display:none}
@media ${PHONE_QUERY}{
 body.uf-module-header .body-sidebar .uf-app-heading,body.uf-module-header .body-sidebar .body-sidebar-top{display:none!important}
 body.uf-module-header .body-sidebar .uf-tree{display:block;min-width:248px;padding:4px 6px 8px}
 .uf-tree [hidden]{display:none!important}
 .uf-tree button,.uf-tree a{display:flex;align-items:center;justify-content:space-between;gap:12px;width:100%;min-height:38px;margin:0;padding:8px 10px;border:0;border-radius:8px;background:transparent;color:var(--text-color);font:inherit;font-size:14px;line-height:1.3;text-align:left;text-decoration:none;white-space:nowrap}
 .uf-tree button[aria-expanded=true]{font-weight:600;background:var(--control-bg)}
 .uf-tree a[aria-current=page]{background:var(--control-bg);font-weight:600}
 .uf-tree .uf-branch{padding-left:16px}
 .uf-tree button::after{content:"";flex:none;width:6px;height:6px;border-right:1.6px solid currentColor;border-bottom:1.6px solid currentColor;transform:rotate(-45deg);opacity:.55}
 .uf-tree button[aria-expanded=true]::after{transform:rotate(45deg)}
 .uf-slim-head{display:flex;align-items:center;min-height:48px;padding:0 12px;border-bottom:1px solid var(--border-color);background:var(--bg-color,#fff)}
 .uf-slim-head button{display:flex;align-items:center;gap:6px;padding:8px 4px;border:0;background:transparent;color:var(--text-color);font:inherit;font-size:16px;font-weight:600}
 .page-head .es-breadcrumbs li:only-child,.page-head .es-breadcrumbs li:only-child>button.es-breadcrumbs__item{cursor:pointer}
}`;document.head.append(treeStyle);
/* Owner (4 December 2026, phones): the title's arrow showed a hand but did nothing, because it is drawn beside the
   framework's button, not inside it. A tap on the arrow now presses that button. It waits for the tap to finish,
   so the framework's "tapped outside" does not close what the press opens. */
document.addEventListener('click',ev=>{const item=ev.target;if(!matchMedia(PHONE_QUERY).matches||!item.matches?.('.page-head .es-breadcrumbs li:only-child'))return;
 const button=item.querySelector(':scope > button');if(button)setTimeout(()=>button.click(),0);});
const el=(tag,className,text)=>{const node=document.createElement(tag);if(className)node.className=className;if(text!==undefined)node.textContent=text;return node;};
const samePath=href=>{try{return decodeURIComponent(new URL(href,location.href).pathname).replace(/\/$/,'')===decodeURIComponent(location.pathname).replace(/\/$/,'');}catch(_){return false;}};
function fold(button,box,open){button.setAttribute('aria-expanded',String(open));box.hidden=!open;}
function branch(parent,label){const button=el('button','',label);button.type='button';const box=el('div','uf-branch');fold(button,box,false);
 button.addEventListener('click',ev=>{ev.preventDefault();ev.stopPropagation();const open=button.getAttribute('aria-expanded')!=='true';
  if(open)for(const other of parent.querySelectorAll(':scope > button[aria-expanded=true]'))fold(other,other.nextElementSibling,false);
  fold(button,box,open);if(open)button.scrollIntoView({block:'nearest'});});
 parent.append(button,box);return{button,box};}
function screens(box,module){let section=null;
 for(const item of frappe.boot.module_sidebars?.[module]?.items||[]){if(!item)continue;
  if(item.type==='Section Break'){section=branch(box,__(item.label));continue;}
  if(item.type!=='Link'||(item.label==='Home'&&!item.child))continue;
  let route='';try{route=frappe.ui.sidebar_item.get_route(item,false,module);}catch(_){}
  if(!route)continue;
  const link=el('a','',__(item.label||item.link_to));link.href=route;if(item.link_type==='URL')link.target='_blank';
  const inside=item.child&&section;(inside?section.box:box).append(link);
  if(samePath(link.href)){link.setAttribute('aria-current','page');if(inside)fold(section.button,section.box,true);}}
 for(const empty of box.querySelectorAll(':scope > .uf-branch:empty')){empty.previousElementSibling.remove();empty.remove();}}
function phoneTree(sidebar,side){let tree=side.querySelector(':scope > .uf-tree');
 if(!matchMedia(PHONE_QUERY).matches){tree?.remove();return;}
 const groups=moduleGroups(sidebar),key=sidebar.current_module+'|'+location.pathname+'|'+groups.map(g=>g.key).join();
 if(!tree){tree=el('nav','uf-tree');tree.setAttribute('aria-label','Menu');side.append(tree);}
 /* built once per page: rebuilding on every refresh would wake the observer again and swallow taps */
 if(tree.dataset.key===key)return;tree.dataset.key=key;tree.replaceChildren();
 for(const g of groups){const node=branch(tree,g.label);screens(node.box,g.key);if(g.key===sidebar.current_module)fold(node.button,node.box,true);}}
/* A phone page without the framework's header (India Compliance's account form) had no way to any menu. */
function slimHead(label){const main=document.querySelector('.main-section');if(!main)return;let head=main.querySelector(':scope > .uf-slim-head');
 const own=[...document.querySelectorAll('.page-head')].some(h=>h.offsetParent),shown=window.frappe?.container?.page;
 if(!matchMedia(PHONE_QUERY).matches||own||!shown||shown.page){head?.remove();return;}
 if(!head){head=el('div','uf-slim-head');const button=el('button','');button.type='button';button.addEventListener('click',()=>frappe.ui.mobile_nav?.open_navigation?.());head.append(button);main.prepend(head);}
 const text=label+' \u25BE';if(head.firstChild.textContent!==text)head.firstChild.textContent=text;}
/* P179 (owner, 4 December 2026, "go a"): entering an application opens the module used last in this browser; ERPNext
   opens Accounts the first time (or its first module the person has). */
const LAST='uf-last-module';
const lastModules=()=>{try{return JSON.parse(localStorage.getItem(LAST))||{};}catch(_){return{};}};
function remember(app,module){const all=lastModules();if(!app||all[app]===module)return;all[app]=module;try{localStorage.setItem(LAST,JSON.stringify(all));}catch(_){}}
function startModule(app){const own=Object.entries(frappe.boot.module_sidebars||{}).filter(([,v])=>v.app===app);const kept=lastModules()[app];
 if(own.some(([k])=>k===kept))return kept;if(app!=='erpnext')return null;
 return(own.find(([,v])=>v.label==='Accounts')||own[0])?.[0]||null;}
/* P179 (owner, 4 December 2026): "Accounts is the only oddball here ... lets change the home page name" and the same
   pattern for CRM and Setup. ERPNext's modules open a home page of the module's own name, except three: Accounts' home
   is a record called "Accounting", Setup's is called "Home", and CRM's menu lists no home first, so it opened on Lead.
   Why changed: the header must match what was picked in the menu. Only the opening address (CRM) and the words shown
   (Accounts, Setup) change; ERPNext's records, addresses and permissions stay. */
const HOME_NAMES={Accounting:'Accounts',Home:'Setup'};
function crmHome(sidebar){if(sidebar.__ufHomes||typeof sidebar.module_landing_route!=='function')return;const own=sidebar.module_landing_route;sidebar.__ufHomes=true;
 sidebar.module_landing_route=function(module){
  if(module==='CRM'&&frappe.boot.module_sidebars?.CRM?.workspaces?.includes('CRM')){try{const route=frappe.ui.sidebar_item.get_route({type:'Link',link_type:'Workspace',link_to:'CRM'},false,'CRM');if(route)return route;}catch(_){}}
  return own.call(this,module);};}
/* Only the text node is rewritten, so the framework's own button (on a phone it opens the menu) stays as it is. */
function homeNames(){const route=window.frappe?.get_route?.()||[];if(route[0]!=='Workspaces')return;const was=route[route.length-1],name=HOME_NAMES[was];if(!name)return;
 const shown=__(was),wanted=__(name);
 for(const head of document.querySelectorAll('.page-head')){if(!head.offsetParent)continue;const crumbs=head.querySelectorAll('.es-breadcrumbs__item');const last=crumbs[crumbs.length-1]||head.querySelector('.title-text');if(!last)continue;
  const walker=document.createTreeWalker(last,NodeFilter.SHOW_TEXT);let node;while((node=walker.nextNode()))if(node.nodeValue.trim()===shown)node.nodeValue=node.nodeValue.replace(shown,wanted);}
 if(document.title===shown)document.title=wanted;}
const icon=name=>frappe.utils.icon(name,'sm');
function update(){if(window.frappe?.app?.sidebar){keepPane(window.frappe.app.sidebar);crmHome(window.frappe.app.sidebar);}const sidebar=window.frappe?.app?.sidebar,side=document.querySelector('.body-sidebar'),all=window.frappe?.boot?.module_sidebars;if(!sidebar?.current_module||!side||!all||!sidebar.sidebar_header)return;
 const module=sidebar.current_module,app=sidebar.get_sidebar_app(),appName=app?.app_name||all[module]?.app,modules=Object.keys(all).filter(k=>all[k].app===appName);if(!modules.length)return;
 document.body.classList.add('uf-module-header');document.body.classList.toggle('uf-erp-utilities',appName==='erpnext');side.querySelectorAll('.uf-all-apps').forEach(item=>item.remove());
 let heading=side.querySelector('.uf-app-heading');if(!heading){heading=document.createElement('div');heading.className='uf-app-heading';side.prepend(heading);const button=document.createElement('button');button.type='button';button.className='uf-module-picker';button.setAttribute('aria-haspopup','menu');button.setAttribute('aria-expanded','false');button.setAttribute('aria-label','Choose module');button.innerHTML='<span></span>'+icon('chevron-down');
  /* P170 rework (owner, 2 December 2026): a plain anchored dropdown of the app's modules only, no app logo, no second
     level inside it; picking a module shows that module's own screens in the sidebar, as the framework already does. */
  button.addEventListener('click',()=>{if(menuEl&&!menuEl.hidden)closeMenu();else openMenu(button,window.frappe.app.sidebar);});heading.append(button);
 }
 heading.title=app?.app_title||appName;
 const label=all[module]?.label||module,span=heading.querySelector('button span');if(span.textContent!==label)span.textContent=label;
 let actions=side.querySelector('.uf-fixed-actions');if(!actions){actions=document.createElement('div');actions.className='uf-fixed-actions';heading.after(actions);{const find=document.createElement('button');find.type='button';find.className='uf-search-row';find.innerHTML=icon('search')+'<span>Search</span>';find.onclick=()=>document.querySelector('.body-sidebar .navbar-modal-search-mobile')?.click();actions.append(find);}for(const[name,label,glyph]of USER_ROWS){const row=document.createElement('button');row.type='button';row.className='uf-user-row';row.dataset.name=name;row.innerHTML=icon(glyph)+'<span>'+label+'</span>';row.onclick=()=>userOptions(sidebar).find(x=>x.name===name)?.onclick?.();actions.append(row);}const edit=document.createElement('button');edit.type='button';edit.innerHTML=icon('pencil')+'<span>Edit Sidebar</span>';edit.onclick=()=>sidebar.sidebar_header.menu_items().flatMap(g=>g.options||[]).find(x=>x.name==='edit-sidebar')?.onclick?.();actions.append(edit);const help=document.createElement('button');help.type='button';help.className='uf-help';help.innerHTML=icon('info')+'<span>Help</span>'+icon('chevron-down');actions.append(help);new frappe.ui.Dropdown({trigger:window.jQuery(help),options:()=>sidebar.sidebar_header.get_help_siblings()});}
 {const own=document.querySelector('.body-sidebar .navbar-modal-search-mobile'),find=actions.querySelector('.uf-search-row');if(find)find.hidden=!own||!!own.offsetParent;}{const options=userOptions(sidebar),moved=new Set(USER_ROWS.map(r=>r[0]));for(const row of actions.querySelectorAll('.uf-user-row'))row.hidden=!options.some(o=>o.name===row.dataset.name);document.body.classList.toggle('uf-user-moved',options.length>0&&options.every(o=>moved.has(o.name)));}
 if(menuEl&&!menuEl.hidden)openMenu(heading.querySelector('.uf-module-picker'),sidebar);sendTools(sidebar);oneSection(sidebar);phoneTree(sidebar,side);slimHead(label);
 for(const anchor of side.querySelectorAll('.sidebar-items a.item-anchor')){if(anchor.querySelector('.sidebar-item-label')?.textContent.trim()==='Home')(anchor.closest('.sidebar-item-container')||anchor.closest('.standard-sidebar-item')||anchor).classList.add('uf-hide-home');}
 if(entryHandled)remember(appName,module);
 homeNames();
 if(!entryHandled){entryHandled=true;const u=new URL(location.href);if(u.searchParams.has('uf_entry')){const entered=u.searchParams.get('uf_entry');u.searchParams.delete('uf_entry');history.replaceState(history.state,'',u.pathname+u.search+u.hash);/* Entering an app from the portal lands on the app's own start page, as the framework resolves it from the app's dock (Sidebar.app_landing_route), never on the first module by name: module_sidebars is in alphabetical order, so "the first" was another module, even another app's (Frappe HR opened Field Attendance's Blocked Face list). */const start=entered&&entered!=='1'?startModule(entered):null;if(start){sidebar.open_module(start);refresh();return;}const target=entered&&entered!=='1'?(frappe.boot.app_data||[]).find(a=>a.app_name===entered):null;const landing=target&&sidebar.app_landing_route?sidebar.app_landing_route(target):null;if(landing&&sidebar.is_desk_route&&sidebar.is_desk_route(landing)&&landing.split('?')[0]!==u.pathname){frappe.set_route(landing);refresh();}}}
}
/* P138 (owner, 1 December 2026, "search in all frappe apps ... above 'my settings'"): a Search row first; it opens the
   framework's own search (its row stays hidden inside the Desk), and shows only where that search exists and its
   own row is not already shown. The rows moved out of the user menu: the framework's name of the entry, the label,
   the icon. */
/* P170 rework: the dropdown lists the current Frappe app's modules (workspaces) only. Picking one opens it; the
   framework then shows that module's own screens in the sidebar. Non-Frappe apps never reach here. */
function moduleGroups(sidebar){const all=frappe.boot?.module_sidebars||{};const current=sidebar.get_sidebar_app?.();const app=current?.app_name||all[sidebar.current_module]?.app;
 return Object.entries(all).filter(([,v])=>v.app===app).map(([key,v])=>({key,label:v.label||key,onActivate:()=>{try{sidebar.open_module(key);}catch(_){}refresh();}}));}
const USER_ROWS=[['settings','My Settings','settings'],['workspace-selector','Manage Dock','monitor'],['reload','Reload','rotate-ccw']];
function userOptions(sidebar){try{return(sidebar.user_menu_options?.()||[]).flatMap(g=>g.options||[]).filter(o=>{try{return!o.condition||o.condition();}catch(_){return false;}});}catch(_){return[];}}
function refresh(){if(queued)return;queued=true;requestAnimationFrame(()=>{queued=false;update();});}
new MutationObserver(()=>homeNames()).observe(document.head,{subtree:true,childList:true,characterData:true});
new MutationObserver(refresh).observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['data-title']});let wired=false;const startup=setInterval(()=>{refresh();if(!wired&&window.jQuery){wired=true;jQuery(document).on('page-change sidebar-expand',refresh);}},250);setTimeout(()=>clearInterval(startup),30000);addEventListener('focus',refresh);addEventListener('pageshow',refresh);addEventListener('online',refresh);document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')refresh();});refresh();})();
