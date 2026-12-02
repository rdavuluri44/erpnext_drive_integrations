/* Native modules in a logo-side dropdown; selected native submenu stays in the column.
   The logo is a plain picture (owner, 2 December 2026: "all frappe apps icons on app pages are linked to
   .../place_holder / need to remove this link"); the Desk's own top bar is the way to the other applications.
   The sidebar deliberately has no extra item that duplicates the portal menu (owner decision;
   tests/test_app_menu_link.py). */
(()=>{'use strict';if(window.__ufModuleHeader)return;window.__ufModuleHeader=true;
const style=document.createElement('style');style.textContent=`
body.uf-module-header .uf-hide-home,body.uf-module-header #desk-dock,body.uf-module-header .sidebar-header{display:none!important}
.uf-app-heading{display:flex;align-items:center;gap:8px;padding:12px;min-height:66px;flex:none}
.uf-app-heading img{width:40px;height:40px;object-fit:contain;border-radius:9px;flex-shrink:0}
.uf-module-picker{display:flex;align-items:center;justify-content:space-between;gap:8px;min-width:0;flex:1;border:0;background:transparent;color:var(--text-color);padding:8px 4px;font:inherit;font-weight:500;text-align:left;border-radius:6px;cursor:pointer}
.uf-module-picker span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.uf-module-picker svg{flex-shrink:0;width:16px;height:16px}.uf-module-picker:hover{background:var(--control-bg)}
.uf-fixed-actions{padding:0 8px;flex:none}.uf-fixed-actions button{display:flex;align-items:center;justify-content:flex-start;gap:8px;width:100%;height:28px;margin:0 0 2px;padding:0 8px;border:0;border-radius:var(--radius,6px);background:transparent;color:var(--ink-gray-6);text-align:left;font-family:inherit;font-size:var(--text-sm);font-weight:var(--font-weight-regular,400);line-height:1.15;letter-spacing:.02em;cursor:pointer}.uf-fixed-actions button:hover{background:var(--control-bg)}.uf-fixed-actions button>span,.uf-fixed-actions a>span{flex:1;min-width:0}.uf-fixed-actions a{display:flex;align-items:center;gap:8px;width:100%;height:28px;margin:0 0 2px;padding:0 8px;border-radius:var(--radius,6px);color:var(--ink-gray-6);font-size:var(--text-sm);text-decoration:none}.uf-fixed-actions a:hover{background:var(--control-bg);text-decoration:none}.uf-app-home{display:flex;flex-shrink:0;border-radius:9px}.uf-fixed-actions svg{width:16px;height:16px;flex-shrink:0}body.uf-module-header .body-sidebar .dropdown-navbar-user{display:block!important}
body.uf-module-header .body-sidebar-top{overflow-x:hidden!important;min-width:0;border-top:1px solid var(--border-color);padding-top:8px!important}
body.uf-module-header:not(.uf-erp-utilities) .standard-items-band{display:none!important}
body.uf-module-header.uf-erp-utilities .standard-items-band>.navbar-modal-search-mobile,body.uf-module-header.uf-erp-utilities .standard-items-band>.sidebar-notification{display:block!important}
body.uf-module-header.uf-erp-utilities .standard-items-band{padding-top:0!important;margin-bottom:8px!important}
body.uf-module-header:not(.uf-erp-utilities) .uf-help{display:none!important}
body.uf-module-header.uf-user-moved .body-sidebar .dropdown-navbar-user,body.uf-module-header.uf-user-moved .body-sidebar .body-sidebar-bottom{display:none!important}
.uf-fixed-actions button[hidden]{display:none!important}
`;document.head.append(style);
let queued=false,entryHandled=false;
const icon=name=>frappe.utils.icon(name,'sm');
function update(){const sidebar=window.frappe?.app?.sidebar,side=document.querySelector('.body-sidebar'),all=window.frappe?.boot?.module_sidebars;if(!sidebar?.current_module||!side||!all||!sidebar.sidebar_header)return;
 const module=sidebar.current_module,app=sidebar.get_sidebar_app(),appName=app?.app_name||all[module]?.app,modules=Object.keys(all).filter(k=>all[k].app===appName);if(!modules.length)return;
 document.body.classList.add('uf-module-header');document.body.classList.toggle('uf-erp-utilities',appName==='erpnext');side.querySelectorAll('.uf-all-apps').forEach(item=>item.remove());
 let heading=side.querySelector('.uf-app-heading');if(!heading){heading=document.createElement('div');heading.className='uf-app-heading';side.prepend(heading);const home=document.createElement('span');home.className='uf-app-home';const image=document.createElement('img');image.alt='';home.append(image);const button=document.createElement('button');button.type='button';button.className='uf-module-picker';button.setAttribute('aria-label','Choose module');button.innerHTML='<span></span>'+icon('chevron-down');heading.append(home,button);
  /* P170 (owner, 2 December 2026): one proper 2-level dropdown (module, with its screens indented), not Frappe's
     cascading pop-up. The shared helper (two-level-menu) draws it; it loads before this file. */
  if(window.ufTwoLevelMenu)window.ufTwoLevelMenu(button,()=>moduleGroups(sidebar),{minWidth:260});
  else new frappe.ui.Dropdown({trigger:window.jQuery(button),options:()=>moduleGroups(sidebar).map(g=>({name:'module-'+g.key,label:g.label,onclick:g.onActivate}))});
 }
 let logo=app?.app_logo_url;if(Array.isArray(logo))logo=logo[0];const image=heading.querySelector('img');if(logo&&image.getAttribute('src')!==logo)image.src=logo;image.hidden=!logo;heading.title=app?.app_title||appName;
 const label=all[module]?.label||module,span=heading.querySelector('button span');if(span.textContent!==label)span.textContent=label;
 let actions=side.querySelector('.uf-fixed-actions');if(!actions){actions=document.createElement('div');actions.className='uf-fixed-actions';heading.after(actions);{const find=document.createElement('button');find.type='button';find.className='uf-search-row';find.innerHTML=icon('search')+'<span>Search</span>';find.onclick=()=>document.querySelector('.body-sidebar .navbar-modal-search-mobile')?.click();actions.append(find);}for(const[name,label,glyph]of USER_ROWS){const row=document.createElement('button');row.type='button';row.className='uf-user-row';row.dataset.name=name;row.innerHTML=icon(glyph)+'<span>'+label+'</span>';row.onclick=()=>userOptions(sidebar).find(x=>x.name===name)?.onclick?.();actions.append(row);}const edit=document.createElement('button');edit.type='button';edit.innerHTML=icon('pencil')+'<span>Edit Sidebar</span>';edit.onclick=()=>sidebar.sidebar_header.menu_items().flatMap(g=>g.options||[]).find(x=>x.name==='edit-sidebar')?.onclick?.();actions.append(edit);const help=document.createElement('button');help.type='button';help.className='uf-help';help.innerHTML=icon('info')+'<span>Help</span>'+icon('chevron-down');actions.append(help);new frappe.ui.Dropdown({trigger:window.jQuery(help),options:()=>sidebar.sidebar_header.get_help_siblings()});}
 {const own=document.querySelector('.body-sidebar .navbar-modal-search-mobile'),find=actions.querySelector('.uf-search-row');if(find)find.hidden=!own||!!own.offsetParent;}{const options=userOptions(sidebar),moved=new Set(USER_ROWS.map(r=>r[0]));for(const row of actions.querySelectorAll('.uf-user-row'))row.hidden=!options.some(o=>o.name===row.dataset.name);document.body.classList.toggle('uf-user-moved',options.length>0&&options.every(o=>moved.has(o.name)));}
 for(const anchor of side.querySelectorAll('.sidebar-items a.item-anchor')){if(anchor.querySelector('.sidebar-item-label')?.textContent.trim()==='Home')(anchor.closest('.sidebar-item-container')||anchor.closest('.standard-sidebar-item')||anchor).classList.add('uf-hide-home');}
 if(!entryHandled){entryHandled=true;const u=new URL(location.href);if(u.searchParams.has('uf_entry')){const entered=u.searchParams.get('uf_entry');u.searchParams.delete('uf_entry');history.replaceState(history.state,'',u.pathname+u.search+u.hash);/* Entering an app from the portal lands on the app's own start page, as the framework resolves it from the app's dock (Sidebar.app_landing_route), never on the first module by name: module_sidebars is in alphabetical order, so "the first" was another module, even another app's (Frappe HR opened Field Attendance's Blocked Face list). */const target=entered&&entered!=='1'?(frappe.boot.app_data||[]).find(a=>a.app_name===entered):null;const landing=target&&sidebar.app_landing_route?sidebar.app_landing_route(target):null;if(landing&&sidebar.is_desk_route&&sidebar.is_desk_route(landing)&&landing.split('?')[0]!==u.pathname){frappe.set_route(landing);refresh();}}}
}
/* P138 (owner, 1 December 2026, "search in all frappe apps ... above 'my settings'"): a Search row first; it opens the
   framework's own search (its row stays hidden inside the Desk), and shows only where that search exists and its
   own row is not already shown. The rows moved out of the user menu: the framework's name of the entry, the label,
   the icon. */
/* P170: the module switcher as one 2-level list. Level 1 is each module (workspace) of the current Frappe app;
   level 2 is that module's own screens (its sidebar Links, already permission-filtered by the framework), indented.
   One scrollable panel, no cascade. Non-Frappe apps (Drive, Mail, Documents, Chat) are separate and never reach here. */
function navItem(it){try{
  if(it.link_type==='DocType'&&it.link_to){const tree=(frappe.boot.treeviews||[]);const isTree=tree.includes?tree.includes(it.link_to):false;return [isTree?'Tree':'List',it.link_to];}
  if(it.link_type==='Report'&&it.link_to){const r=(frappe.boot.allowed_reports||{})[it.link_to];if(r&&r.report_type==='Report Builder'&&r.ref_doctype)return ['List',r.ref_doctype,'Report',it.link_to];return ['query-report',it.link_to];}
  if(it.link_type==='Page'&&it.link_to)return [it.link_to];
 }catch(_){}return null;}
function moduleGroups(sidebar){const all=frappe.boot?.module_sidebars||{};const current=sidebar.get_sidebar_app?.();const app=current?.app_name||all[sidebar.current_module]?.app;
 return Object.entries(all).filter(([k,v])=>v.app===app).map(([key,v])=>{const items=[];
  for(const it of v.items||[]){if(!it||it.type!=='Link'||!it.link_to||it.filters)continue;const route=navItem(it);const label=(it.label&&it.label!==it.link_to)?it.label:it.link_to;
   items.push({label,onActivate:()=>{try{sidebar.open_module(key);}catch(_){}if(route){try{frappe.set_route(route);}catch(_){}}refresh();}});}
  return {key,label:v.label||key,expanded:key===sidebar.current_module,onActivate:()=>{sidebar.open_module(key);refresh();},items};});}
const USER_ROWS=[['settings','My Settings','settings'],['workspace-selector','Manage Dock','monitor'],['reload','Reload','rotate-ccw']];
function userOptions(sidebar){try{return(sidebar.user_menu_options?.()||[]).flatMap(g=>g.options||[]).filter(o=>{try{return!o.condition||o.condition();}catch(_){return false;}});}catch(_){return[];}}
function refresh(){if(queued)return;queued=true;requestAnimationFrame(()=>{queued=false;update();});}
new MutationObserver(refresh).observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['data-title']});let wired=false;const startup=setInterval(()=>{refresh();if(!wired&&window.jQuery){wired=true;jQuery(document).on('page-change sidebar-expand',refresh);}},250);setTimeout(()=>clearInterval(startup),30000);addEventListener('focus',refresh);addEventListener('pageshow',refresh);addEventListener('online',refresh);document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')refresh();});refresh();})();
