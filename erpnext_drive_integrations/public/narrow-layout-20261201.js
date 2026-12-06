/* P153 (owner, 1 December 2026): the business apps (ERPNext, Frappe HR and every other Frappe app) at phone width
   look like Mail.
   - The page title is the menu (owner, 2 December 2026: "remove hamburger and make the original dropdown functional
     ... make sure the dropdown menu shows 1st level menu headers"). Tapping it opens, under the title, a panel only
     as big as its items: the module picker at the top, then the module's own menu as the left pane shows it on a
     desktop (its entries, and its headers, each opening its items). It replaces the framework's bottom panel, whose
     row of dock entries looked like random names. The menu button of the first version is gone: it opened a copy.
     The title's tap is run after the click has finished, so the sidebar's own "a click outside closes me" does not
     close the panel on the same click (that is why the title seemed to do nothing).
   - Search, My Settings, Manage Dock, Reload and Edit Sidebar (the rows module-header-20261115.js puts above the
     menu) sit in a bar along the bottom, as Mail's bar does. Each button presses the row it stands for, so it runs
     the framework's own action, and it is hidden whenever that row is.
   - The page follows the window: narrowing or widening it closes the panel and the bottom panel and lays the
     sidebar out for the new width, without a reload.
   The framework's own phone bar stays hidden inside the Desk (session.js, owner 29 November 2026). */
(()=>{'use strict';if(window.__ufNarrowLayout)return;window.__ufNarrowLayout=true;
const PHONE='(max-width: 767.98px)',phone=matchMedia(PHONE);
const style=document.createElement('style');style.id='uf-narrow-layout';style.textContent=`
.uf-bottom-bar{display:none;position:fixed;left:0;right:0;bottom:0;z-index:1019;height:60px;padding:0 4px env(safe-area-inset-bottom);background:var(--bg-color,#fff);border-top:1px solid var(--border-color);justify-content:space-around;align-items:stretch}
.uf-bottom-bar button{flex:1;min-width:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;padding:4px 2px;border:0;background:transparent;color:var(--ink-gray-6,#525252);font:inherit;font-size:11px;line-height:1.1;cursor:pointer}
.uf-bottom-bar button:hover{color:var(--text-color)}.uf-bottom-bar button[hidden]{display:none}
.uf-bottom-bar button span{max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.uf-bottom-bar svg{width:20px;height:20px}
@media ${PHONE}{
 body.uf-module-header .page-head .uf-menu-button{display:none!important}
 body.uf-module-header .body-sidebar-container .sidebar-edge,body.uf-module-header .body-sidebar-container .sidebar-collapse-arrow{display:none!important}
 body.uf-module-header .body-sidebar-container.expanded{position:relative;z-index:1040!important}
 body.uf-module-header .body-sidebar-container:not(.expanded) .body-sidebar,body.uf-module-header .body-sidebar-container:not(.expanded) .overlay{display:none!important}
 body.uf-module-header .body-sidebar-container.expanded .body-sidebar{position:fixed!important;top:var(--uf-panel-top,52px)!important;left:8px!important;bottom:auto!important;height:auto!important;max-height:calc(100dvh - var(--uf-panel-top,52px) - 72px)!important;width:max-content!important;min-width:240px!important;max-width:min(320px,calc(100vw - 16px))!important;z-index:1031!important;display:flex!important;flex-direction:column;overflow-y:auto;overflow-x:hidden;background:var(--bg-color,#fff);border:1px solid var(--border-color);border-radius:12px;box-shadow:0 8px 28px rgba(0,0,0,.18)}
 body.uf-module-header .body-sidebar-container.expanded .body-sidebar>*{flex:none!important}
 body.uf-module-header .body-sidebar-container.expanded .body-sidebar-top{height:auto!important;max-height:none!important;overflow:visible!important;border-top:0!important;padding-top:0!important;padding-bottom:6px!important;margin-bottom:0!important}
 body.uf-module-header .body-sidebar-container.expanded .overlay{position:fixed!important;top:0!important;left:0!important;width:100%!important;height:100%!important;z-index:1030!important;display:block!important;background:rgba(0,0,0,.18)}
 body.uf-module-header .body-sidebar .uf-app-heading{min-height:0;padding:8px 8px 4px}
 body.uf-module-header .body-sidebar .uf-app-heading .uf-app-home{display:none!important}
 body.uf-module-header .body-sidebar .uf-fixed-actions,body.uf-module-header .body-sidebar .standard-items-band,body.uf-module-header .body-sidebar .body-sidebar-bottom{display:none!important}
 body.uf-module-header.uf-bottom-bar-on .uf-bottom-bar{display:flex}
 body.uf-module-header:not(.sidebar-collapsed) .uf-bottom-bar{display:none!important}
 body.uf-module-header.uf-bottom-bar-on .main-section{padding-bottom:64px}
}
@media not ${PHONE}{
 body.uf-module-header .body-sidebar-container:not(.expanded) .uf-fixed-actions button>span,
 body.uf-module-header .body-sidebar-container:not(.expanded) .uf-fixed-actions button>svg:last-child:not(:first-child),
 body.uf-module-header .body-sidebar-container:not(.expanded) .uf-module-picker{display:none!important}
 body.uf-module-header .body-sidebar-container:not(.expanded) .uf-fixed-actions button{justify-content:center}
}`;document.head.append(style);
const icon=(name,size)=>window.frappe?.utils?.icon?frappe.utils.icon(name,size||'md'):'';
const sidebar=()=>window.frappe?.app?.sidebar;
/* The panel opens under the page head that is on screen. */
function placePanel(){const head=[...document.querySelectorAll('.page-head')].find(h=>h.offsetParent);
 const top=head?Math.round(head.getBoundingClientRect().bottom)+4:52;document.body.style.setProperty('--uf-panel-top',Math.max(top,8)+'px');}
function openPanel(){setTimeout(()=>{const s=sidebar();if(!s?.wrapper||!phone.matches)return;try{frappe.ui.mobile_nav?.close_sheet?.();}catch(_){}
 placePanel();s.wrapper.show();s.open();s.prevent_scroll?.();},0);}
function closePanel(){const s=sidebar();if(s?.wrapper&&s.sidebar_expanded&&phone.matches)s.close();}
/* The rows of module-header-20261115.js that the bar stands for, in this order. */
const BAR=[['search','Search','search',a=>a.querySelector('.uf-search-row')],
 ['settings','My Settings','settings',a=>a.querySelector('.uf-user-row[data-name="settings"]')],
 ['workspace-selector','Manage Dock','monitor',a=>a.querySelector('.uf-user-row[data-name="workspace-selector"]')],
 ['reload','Reload','rotate-ccw',a=>a.querySelector('.uf-user-row[data-name="reload"]')],
 ['edit-sidebar','Edit Sidebar','pencil',a=>[...a.querySelectorAll('button')].find(b=>b.textContent.trim()==='Edit Sidebar')]];
function bar(){
 const actions=document.querySelector('.body-sidebar .uf-fixed-actions');
 let el=document.querySelector('.uf-bottom-bar');
 if(!actions||!document.body.classList.contains('uf-module-header')){document.body.classList.remove('uf-bottom-bar-on');return;}
 if(!el){el=document.createElement('nav');el.className='uf-bottom-bar';el.setAttribute('aria-label','App actions');
  for(const[key,label,glyph]of BAR){const b=document.createElement('button');b.type='button';b.dataset.key=key;b.innerHTML=icon(glyph)+'<span>'+label+'</span>';
   b.onclick=()=>{const row=BAR.find(x=>x[0]===key)[3](document.querySelector('.body-sidebar .uf-fixed-actions')||document.createElement('div'));closePanel();row?.click();};el.append(b);}
  document.body.append(el);}
 let shown=0;for(const[key,,,find]of BAR){const b=el.querySelector(`[data-key="${key}"]`),row=find(actions);const off=!row||row.hidden;if(b.hidden!==off)b.hidden=off;if(!off)shown++;}
 document.body.classList.toggle('uf-bottom-bar-on',shown>0);
}
/* A menu button left in a page by the first version (an open tab) goes. */
function oldButtons(){document.querySelectorAll('.page-head .uf-menu-button').forEach(b=>b.remove());}
/* The page title opens the panel, not the framework's bottom panel (its title button calls open_navigation). */
function titleTap(){const nav=window.frappe?.ui?.mobile_nav;if(nav&&nav.open_navigation!==openPanel){nav.open_navigation=openPanel;}}
/* The window changed sides of the phone line: close what belongs to the other side and lay the sidebar out anew. */
function follow(){const s=sidebar();try{frappe.ui.mobile_nav?.close_sheet?.();}catch(_){}
 if(s?.wrapper){if(phone.matches){s.sidebar_expanded=false;s.apply_expanded_state();}else{s.load_expanded_state();s.apply_expanded_state();s.highlight_active_item?.();}}
 const main=document.querySelector('.main-section');if(main)main.style.overflow='';document.body.style.overflow='';refresh();}
let queued=false;function refresh(){if(queued)return;queued=true;requestAnimationFrame(()=>{queued=false;try{oldButtons();bar();titleTap();}catch(_){}});}
phone.addEventListener('change',follow);
document.addEventListener('keydown',e=>{if(e.key==='Escape')closePanel();});
/* A page picked in the panel closes it; a header (Reports, Setup ...) only opens its items. */
document.addEventListener('click',e=>{const a=e.target.closest?.('.body-sidebar a[href]');if(a&&phone.matches&&!a.closest('.uf-app-heading'))setTimeout(closePanel,60);});
new MutationObserver(refresh).observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['hidden','class']});
let wired=false;const startup=setInterval(()=>{refresh();if(!wired&&window.frappe?.router?.on){wired=true;frappe.router.on('change',closePanel);}},300);setTimeout(()=>clearInterval(startup),30000);refresh();
})();
