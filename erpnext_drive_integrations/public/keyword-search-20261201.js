/* P31, first step (owner, 1 December 2026): "build a search field so users can search with keywords and get into
   that directly. these forms and fields are relevant to the modules and roles of the user logged in".
   A keyword field, named Command (owner, 2 December 2026), on every ERPNext, Frappe HR and India Compliance page:
   in the left pane above Reload on a desktop, along the bottom at phone width (it was in the page's head before). It lists the modules, forms (lists, settings and
   new forms), reports and pages of the application on screen that the person may open. Everything comes from
   Frappe's own permission-filtered data: frappe.boot.user.can_read / can_create / can_search / can_get_report,
   frappe.boot.allowed_reports, page_info, module_sidebars, module_app, plus one read-only question for each
   DocType's module (portal.keyword_search.doctype_modules, answered from Frappe's own list of what the person can
   read). Without that answer the field still offers the forms of the application's own sidebars.
   Arrow keys and Enter, or a click, open a choice through Frappe's router, or open an unsaved new form: nothing is
   saved, submitted or changed, and nothing typed is ever run. Short codes (PO and the like) are not part of this
   step. tests/test_keyword_search.py; register FRAPPE-5. */
(()=>{'use strict';if(window.__ufKeywordSearch)return;window.__ufKeywordSearch=true;
// The applications that get the field (owner, 1 December 2026: ERPNext and Frappe HR first), and what each one's
// search covers: India Compliance (GST) is filed as an app of its own, and its screens belong with ERPNext's
// (owner, 1 December 2026: "yes").
const APPS=['erpnext','hrms','india_compliance'];
const SCOPE={erpnext:['erpnext','india_compliance'],india_compliance:['erpnext','india_compliance'],hrms:['hrms']};
const LIMIT=30,PHONE=768;
const METHOD='/api/method/erpnext_drive_integrations.portal.keyword_search.doctype_modules';
const KIND_BONUS={Module:4,List:3,Tree:3,Settings:2,Report:1,Page:1,New:0};
const style=document.createElement('style');style.id='uf-keyword-search-style';style.textContent=`
.uf-ks{position:relative;display:flex;align-items:center;flex:0 1 280px;min-width:0;margin:0 8px}
.uf-ks[hidden]{display:none!important}
.uf-ks-field{display:flex;align-items:center;gap:6px;width:100%;height:28px;padding:0 8px;border-radius:var(--border-radius,6px);background:var(--control-bg);color:var(--text-muted)}
.uf-ks-field:focus-within{box-shadow:0 0 0 2px var(--focus-default,rgba(0,0,0,.15));background:var(--fg-color,#fff)}
.uf-ks-field svg{width:14px;height:14px;flex-shrink:0}
.uf-ks input{flex:1;min-width:0;width:100%;height:26px;padding:0;border:0;outline:0;background:transparent;color:var(--text-color);font:inherit;font-size:var(--text-sm,13px)}
.uf-ks input::-webkit-search-cancel-button{cursor:pointer}
.uf-ks-toggle{display:none;align-items:center;justify-content:center;width:32px;height:32px;padding:0;border:0;border-radius:var(--border-radius,6px);background:transparent;color:var(--text-color);cursor:pointer}
.uf-ks-toggle:hover{background:var(--control-bg)}.uf-ks-toggle svg{width:16px;height:16px}
@media (max-width:${PHONE-1}px){
 .uf-ks{position:static;flex:none;margin:0 4px}
 .uf-ks .uf-ks-toggle{display:flex}
 .uf-ks .uf-ks-field{display:none}
 .uf-ks.uf-ks-open .uf-ks-field{display:flex;position:absolute;left:8px;right:8px;top:50%;transform:translateY(-50%);width:auto;height:36px;z-index:5;background:var(--fg-color,#fff);box-shadow:0 0 0 1px var(--border-color),var(--shadow-sm,0 1px 2px rgba(0,0,0,.1))}
 .uf-ks.uf-ks-open .uf-ks-field input{height:34px;font-size:16px}
}
/* Owner, 2 December 2026: the field is named Command; on a desktop it sits in the left pane's fixed rows, just above
   Reload (as an icon in the folded rail, opening the field beside it); at phone width along the bottom, above the
   row of buttons, with its results opening upwards. */
.uf-ks.uf-ks-rail{flex:none;width:100%;margin:0 0 2px}
.uf-ks.uf-ks-rail .uf-ks-field{height:28px}
.uf-ks.uf-ks-rail .uf-ks-toggle{width:100%;height:28px;justify-content:center}
.body-sidebar-container.expanded .uf-ks.uf-ks-rail .uf-ks-toggle,.body-sidebar-container:not(.expanded) .uf-ks.uf-ks-rail:not(.uf-ks-open) .uf-ks-field{display:none!important}
.body-sidebar-container:not(.expanded) .uf-ks.uf-ks-rail .uf-ks-toggle{display:flex!important}
.body-sidebar-container:not(.expanded) .uf-ks.uf-ks-rail.uf-ks-open .uf-ks-field{display:flex!important;position:fixed;left:var(--uf-ks-left,60px);top:var(--uf-ks-top,120px);width:320px;height:32px;z-index:1041;background:var(--fg-color,#fff);box-shadow:0 0 0 1px var(--border-color),var(--shadow-lg,0 8px 24px rgba(0,0,0,.15))}
.uf-ks.uf-ks-dock{position:fixed;left:0;right:0;bottom:env(safe-area-inset-bottom);z-index:1019;flex:none;margin:0;padding:6px 8px;background:var(--bg-color,#fff);border-top:1px solid var(--border-color)}
body.uf-bottom-bar-on .uf-ks.uf-ks-dock{bottom:calc(60px + env(safe-area-inset-bottom))}
.uf-ks.uf-ks-dock .uf-ks-toggle{display:none!important}
.uf-ks.uf-ks-dock .uf-ks-field{display:flex!important;position:static!important;transform:none!important;width:100%!important;height:36px;box-shadow:none}
.uf-ks.uf-ks-dock input{height:34px;font-size:16px}
body.uf-ks-docked .main-section{padding-bottom:56px!important}
body.uf-ks-docked.uf-bottom-bar-on .main-section{padding-bottom:116px!important}
body.uf-module-header:not(.sidebar-collapsed) .uf-ks.uf-ks-dock{display:none!important}
.uf-ks-list{position:fixed;z-index:1040;margin:0;padding:4px;list-style:none;overflow-y:auto;max-height:min(60vh,420px);border-radius:var(--border-radius-md,8px);background:var(--fg-color,#fff);color:var(--text-color);box-shadow:0 0 0 1px var(--border-color),var(--shadow-lg,0 8px 24px rgba(0,0,0,.15))}
.uf-ks-list[hidden]{display:none!important}
.uf-ks-list li{display:flex;align-items:baseline;justify-content:space-between;gap:12px;padding:6px 8px;border-radius:var(--border-radius,6px);cursor:pointer;font-size:var(--text-sm,13px)}
.uf-ks-list li[aria-selected="true"]{background:var(--control-bg)}
.uf-ks-list .uf-ks-label{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.uf-ks-list .uf-ks-meta{flex-shrink:0;color:var(--text-muted);font-size:var(--text-xs,11px)}
.uf-ks-list mark{padding:0;background:transparent;color:inherit;font-weight:600}
.uf-ks-list .uf-ks-empty{cursor:default;color:var(--text-muted)}
`;document.head.append(style);
const T=(text,args)=>{try{return window.__?__(text,args):text;}catch(_){return text;}};
const icon=name=>{try{return frappe.utils.icon(name,'sm');}catch(_){return '';}};
const key=m=>String(m||'').trim().toLowerCase().replace(/[\s-]+/g,'_');
const kindWord=kind=>({Module:T('Module'),List:T('List'),Tree:T('Tree'),Settings:T('Settings'),Report:T('Report'),Page:T('Page'),New:T('New')})[kind]||kind;

// ---- what the person may open in this application ----
let doctypeModules=null,asking=null;const built=new Map();
function askModules(){
 if(doctypeModules||asking)return;
 asking=fetch(METHOD,{credentials:'same-origin',cache:'no-store',headers:{Accept:'application/json'}})
  .then(r=>r.ok?r.json():{}).then(body=>{const m=body&&body.message;doctypeModules=m&&typeof m==='object'&&!Array.isArray(m)?m:{};})
  .catch(()=>{doctypeModules={};})
  .then(()=>{built.clear();if(input.value.trim())show();});
}
function currentApp(){try{return frappe.app?.sidebar?.get_sidebar_app?.()?.app_name||null;}catch(_){return null;}}
function build(app){
 const id=app+'|'+(doctypeModules?1:0);if(built.has(id))return built.get(id);
 const b=frappe.boot||{},user=b.user||{},hostOf=a=>(b.app_rail_host||{})[a]||a;
 const read=new Set(user.can_read||[]),create=new Set(user.can_create||[]),listed=new Set(user.can_search||[]),
  reportable=new Set(user.can_get_report||[]),single=new Set(b.single_types||[]),tree=new Set(b.tree_view_doctypes||[]),
  reports=b.allowed_reports||{},pages=b.page_info||{};
 // The application's modules: its sidebars (and the modules behind them), and every module Frappe files under it.
 const scope=new Set(SCOPE[app]||[app]);
 const sidebars=Object.entries(b.module_sidebars||{}).filter(([,s])=>s&&scope.has(hostOf(s.app)));
 const modules=new Set(),moduleLabel={};
 for(const[shell,s]of sidebars)for(const m of[shell,s.module])if(m){modules.add(key(m));moduleLabel[key(m)]=s.label||shell;}
 for(const[m,a]of Object.entries(b.module_app||{}))if(scope.has(hostOf(a)))modules.add(key(m));
 const inApp=m=>modules.has(key(m)),labelOf=m=>m?(moduleLabel[key(m)]?T(moduleLabel[key(m)]):T(m)):'';
 const list=[],seen=new Map();
 const add=(id,d,alias)=>{const old=seen.get(id);if(old){if(alias)old.alias.push(alias);return;}d.id=id;d.alias=alias?[alias]:[];seen.set(id,d);list.push(d);};
 const addDoctype=(dt,module,alias)=>{
  if(!read.has(dt))return;
  if(single.has(dt)){add('Form:'+dt,{label:T(dt),name:dt,kind:'Settings',module,route:['Form',dt,dt]},alias);return;}
  if(listed.has(dt)){const t=tree.has(dt);add('List:'+dt,{label:T(dt),name:dt,kind:t?'Tree':'List',module,route:[t?'Tree':'List',dt]},alias);}
  if(create.has(dt))add('New:'+dt,{label:T('New {0}',[T(dt)]),name:'New '+dt,kind:'New',module,go:()=>frappe.new_doc(dt,true)},alias&&'New '+alias);
 };
 const addReport=(name,r,module,alias)=>{
  if(!r||(r.ref_doctype&&!reportable.has(r.ref_doctype)))return;
  add('Report:'+name,{label:T(r.title||name),name,kind:'Report',module:module||r.module,
   route:r.report_type==='Report Builder'?['List',r.ref_doctype,'Report',name]:['query-report',name]},alias);
 };
 const addPage=(name,p,module,alias)=>{if(!p||p.system_page)return;add('Page:'+name,{label:T(p.title||name),name,kind:'Page',module:module||p.module,route:[p.route||name]},alias);};
 for(const[shell,s]of sidebars)if((s.items||[]).some(i=>i&&i.type==='Link'))add('Module:'+shell,{label:T(s.label||shell),name:shell,kind:'Module',module:'',go:()=>frappe.app.sidebar.open_module(shell)});
 // Forms, reports and pages the application's own sidebars show (Frappe filtered them for this person).
 for(const[shell,s]of sidebars)for(const it of s.items||[]){
  if(!it||it.type!=='Link'||!it.link_to)continue;
  const alias=it.label&&it.label!==it.link_to?it.label:'';
  if(it.link_type==='DocType'&&!it.filters)addDoctype(it.link_to,s.module||shell,alias);
  else if(it.link_type==='Report')addReport(it.link_to,reports[it.link_to],s.module||shell,alias);
  else if(it.link_type==='Page')addPage(it.link_to,pages[it.link_to],s.module||shell,alias);
 }
 // Every other form, report and page of the application's modules that the person may open.
 for(const[dt,m]of Object.entries(doctypeModules||{}))if(typeof m==='string'&&inApp(m))addDoctype(dt,m);
 for(const[name,r]of Object.entries(reports))if(r&&inApp(r.module))addReport(name,r);
 for(const[name,p]of Object.entries(pages))if(p&&inApp(p.module))addPage(name,p);
 for(const d of list){d.moduleLabel=labelOf(d.module);d.low=d.label.toLowerCase();
  d.hay=[d.label,d.name,...d.alias,kindWord(d.kind),d.kind,d.moduleLabel].join(' ').toLowerCase();}
 built.set(id,list);return list;
}
const boundary=(text,i)=>i===0||/[^\p{L}\p{N}]/u.test(text[i-1]);
function rank(d,words){
 let score=0;
 for(const w of words){const i=d.low.indexOf(w);
  if(i===0)score+=30;else if(i>0)score+=boundary(d.low,i)?20:8;
  else{const j=d.hay.indexOf(w);if(j<0)return 0;score+=boundary(d.hay,j)?6:3;}}
 return score+(KIND_BONUS[d.kind]||0)-d.low.length/100;
}
function matches(query){
 const app=currentApp(),words=query.toLowerCase().split(/\s+/).filter(Boolean);
 if(!app||!words.length)return[];
 return build(app).map(d=>[rank(d,words),d]).filter(x=>x[0]>0).sort((a,b)=>b[0]-a[0]||a[1].label.localeCompare(b[1].label)).slice(0,LIMIT).map(x=>x[1]);
}

// ---- the field and its list ----
const wrap=document.createElement('div');wrap.className='uf-ks';wrap.hidden=true;
wrap.innerHTML='<button type="button" class="uf-ks-toggle"></button><label class="uf-ks-field"><input type="search" autocomplete="off" spellcheck="false" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="uf-ks-list"></label>';
const toggle=wrap.querySelector('.uf-ks-toggle'),field=wrap.querySelector('.uf-ks-field'),input=wrap.querySelector('input');
const box=document.createElement('ul');box.id='uf-ks-list';box.className='uf-ks-list';box.setAttribute('role','listbox');box.hidden=true;
let results=[],active=-1,dressed=false;
function dress(){if(dressed||!window.frappe?.utils?.icon)return;dressed=true;
 const words=T('Command');toggle.innerHTML=icon('search');toggle.title=words;toggle.setAttribute('aria-label',words);
 field.insertAdjacentHTML('afterbegin',icon('search'));input.placeholder=words+' (/)';input.title=T('Press / to go here');input.setAttribute('aria-label',words);}
function phone(){return window.innerWidth<PHONE;}
function place(){
 if(box.hidden)return;const r=field.getBoundingClientRect(),vw=document.documentElement.clientWidth,docked=wrap.classList.contains('uf-ks-dock');
 const width=phone()?vw-16:Math.min(Math.max(r.width,360),vw-16),left=phone()?8:Math.max(8,Math.min(r.left,vw-8-width));
 /* along the bottom the list opens upwards, over the page, never under the keyboard's edge */
 if(docked){const t=wrap.getBoundingClientRect().top;box.style.top='auto';box.style.bottom=Math.round(innerHeight-t+4)+'px';box.style.maxHeight=Math.max(120,Math.round(t-12))+'px';}
 else{box.style.bottom='';box.style.maxHeight='';box.style.top=Math.round(r.bottom+4)+'px';}
 box.style.left=Math.round(left)+'px';box.style.width=Math.round(width)+'px';
}
/* In the folded desktop rail the field opens beside its icon. */
function openField(){if(wrap.classList.contains('uf-ks-rail')){const t=toggle.getBoundingClientRect();if(t.width){document.body.style.setProperty('--uf-ks-left',Math.round(t.right+8)+'px');document.body.style.setProperty('--uf-ks-top',Math.round(t.top-2)+'px');}}
 wrap.classList.add('uf-ks-open');input.focus();}
function mark(label,words){
 const frag=document.createDocumentFragment(),low=label.toLowerCase(),hit=new Array(label.length).fill(false);
 for(const w of words){let i=low.indexOf(w);while(i>=0&&w){for(let k=i;k<i+w.length;k++)hit[k]=true;i=low.indexOf(w,i+w.length);}}
 let i=0;while(i<label.length){let j=i;while(j<label.length&&hit[j]===hit[i])j++;const part=label.slice(i,j);
  if(hit[i]){const m=document.createElement('mark');m.textContent=part;frag.append(m);}else frag.append(part);i=j;}
 return frag;
}
function select(i){active=i;box.querySelectorAll('li[role=option]').forEach((li,k)=>li.setAttribute('aria-selected',String(k===i)));
 const li=box.querySelector('#uf-ks-opt-'+i);if(li){input.setAttribute('aria-activedescendant',li.id);li.scrollIntoView({block:'nearest'});}else input.removeAttribute('aria-activedescendant');}
function show(){
 const query=input.value.trim();results=query?matches(query):[];box.replaceChildren();
 if(!query){hide();return;}
 const words=query.toLowerCase().split(/\s+/).filter(Boolean);
 results.forEach((d,i)=>{const li=document.createElement('li');li.id='uf-ks-opt-'+i;li.setAttribute('role','option');
  const label=document.createElement('span');label.className='uf-ks-label';label.append(mark(d.label,words));
  const meta=document.createElement('span');meta.className='uf-ks-meta';meta.textContent=[kindWord(d.kind),d.moduleLabel].filter(Boolean).join(' · ');
  li.append(label,meta);li.addEventListener('mousedown',e=>e.preventDefault());li.addEventListener('click',()=>open(d));box.append(li);});
 if(!results.length){const li=document.createElement('li');li.className='uf-ks-empty';li.textContent=doctypeModules?T('Nothing found'):T('Loading...');box.append(li);}
 box.hidden=false;input.setAttribute('aria-expanded','true');place();select(results.length?0:-1);
}
function hide(){box.hidden=true;input.setAttribute('aria-expanded','false');input.removeAttribute('aria-activedescendant');active=-1;}
function collapse(){wrap.classList.remove('uf-ks-open');}
function open(d){
 hide();input.value='';input.blur();collapse();
 try{if(d.go)d.go();else frappe.set_route(...d.route);}catch(e){console.warn('keyword search',e);}
}
input.addEventListener('focus',()=>{askModules();if(input.value.trim())show();});
input.addEventListener('input',()=>{askModules();show();});
input.addEventListener('keydown',e=>{
 if(e.isComposing)return;
 if(e.key==='ArrowDown'||e.key==='ArrowUp'){if(box.hidden){show();}else if(results.length){select((active+(e.key==='ArrowDown'?1:-1)+results.length)%results.length);}e.preventDefault();}
 else if(e.key==='Enter'){if(!box.hidden&&results[active]){e.preventDefault();open(results[active]);}}
 else if(e.key==='Escape'){e.preventDefault();e.stopPropagation();if(!box.hidden&&input.value){input.value='';hide();}else{hide();input.blur();collapse();}}
 else if(e.key==='Tab')hide();
});
input.addEventListener('blur',()=>setTimeout(()=>{if(document.activeElement!==input){hide();if(!input.value.trim())collapse();}},120));
toggle.addEventListener('click',openField);
/* "/" goes to the field (owner, 1 December 2026: a key for it, "yes"), as in many web apps; only when the person is
   not typing somewhere else, and Frappe's own Ctrl+K and Ctrl+G stay as they are. */
document.addEventListener('keydown',e=>{
 if(e.key!=='/'||e.ctrlKey||e.metaKey||e.altKey||e.isComposing||wrap.hidden||!wrap.isConnected)return;
 const t=e.target;if(t&&(t.isContentEditable||/^(input|textarea|select)$/i.test(t.tagName||'')))return;
 e.preventDefault();openField();
});
addEventListener('resize',place);addEventListener('scroll',place,true);

// ---- keep the field in the page on screen, for the two applications only ----
function pageHead(){const page=window.frappe?.container?.page;return(page&&page.querySelector&&page.querySelector('.page-head .page-head-content'))||[...document.querySelectorAll('.page-head .page-head-content')].find(el=>el.offsetParent)||null;}
let queued=false;
/* Where the field goes: along the bottom at phone width; on a desktop in the left pane's fixed rows, just above
   Reload (module-header-20261115.js draws them); in the page's head where an application has no such rows. */
function update(){
 queued=false;if(!window.frappe?.boot?.user)return;dress();
 const head=pageHead(),app=currentApp(),on=!!head&&APPS.includes(app),docked=on&&phone();
 const actions=!docked&&document.querySelector('.body-sidebar .uf-fixed-actions');
 if(on){
  if(docked){if(wrap.parentNode!==document.body)document.body.append(wrap);}
  else if(actions){const reload=actions.querySelector('.uf-user-row[data-name="reload"]');
   if(reload){if(wrap.nextElementSibling!==reload)reload.before(wrap);}else if(wrap.parentNode!==actions)actions.append(wrap);}
  else{const slot=head.querySelector('.standard-items-section');
   if(slot){if(wrap.parentNode!==slot||slot.firstElementChild!==wrap)slot.prepend(wrap);}else if(wrap.parentNode!==head)head.append(wrap);}
  if(!box.isConnected)document.body.append(box);}
 const rail=on&&!docked&&!!actions;
 if(wrap.classList.contains('uf-ks-dock')!==docked)wrap.classList.toggle('uf-ks-dock',docked);
 if(wrap.classList.contains('uf-ks-rail')!==rail)wrap.classList.toggle('uf-ks-rail',rail);
 if(document.body.classList.contains('uf-ks-docked')!==docked)document.body.classList.toggle('uf-ks-docked',docked);
 if(wrap.hidden===on){wrap.hidden=!on;if(!on){hide();collapse();}}
}
function refresh(){if(queued)return;queued=true;requestAnimationFrame(update);}
const start=()=>{new MutationObserver(refresh).observe(document.body,{childList:true,subtree:true});refresh();};
if(document.body)start();else document.addEventListener('DOMContentLoaded',start);
let wired=false;const boot=setInterval(()=>{refresh();if(!wired&&window.jQuery){wired=true;jQuery(document).on('page-change sidebar-expand',refresh);}},250);setTimeout(()=>clearInterval(boot),30000);
addEventListener('pageshow',refresh);
matchMedia('(max-width: '+(PHONE-0.02)+'px)').addEventListener('change',()=>{hide();collapse();refresh();});
})();
