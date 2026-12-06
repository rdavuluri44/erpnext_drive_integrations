/* P170 (owner, 2 December 2026): one proper dropdown with a 2-level list (a header and its items indented),
   to replace Frappe's cascading pop-up menus. Reusable across the Frappe apps' module switcher, Insights, and
   later Builder (P171). No sub-menus, no cascade: one scrollable panel.
   Accordion (owner, 2 December 2026: "when one dropdown is clicked, close earlier. it saves space & clutter"):
   groups collapse by default and only one is open at a time; opening a group collapses the previously open one.

   window.ufTwoLevelMenu(trigger, getGroups, opts) wires a trigger (a button) to such a panel.
   getGroups() -> [{label, onActivate?, expanded?, items:[{label, onActivate}]}], called on each open so the list
   is current. A group with items toggles open/closed on click; a group with no items but an onActivate navigates.
   opts.minWidth (px). Returns {close}. Keyboard: Up/Down move over visible rows, Enter activates, Escape closes. */
(()=>{'use strict';if(window.ufTwoLevelMenu)return;
 const style=document.createElement('style');style.id='uf-two-level-menu-style';style.textContent=`
.uf-menu{position:fixed;z-index:1045;margin:0;padding:6px;list-style:none;overflow-y:auto;max-height:min(66vh,560px);
 border-radius:var(--border-radius-md,8px);background:var(--fg-color,#fff);color:var(--text-color,#1f272e);
 box-shadow:0 0 0 1px var(--border-color,rgba(0,0,0,.1)),var(--shadow-lg,0 8px 24px rgba(0,0,0,.15));font-size:var(--text-sm,13px)}
.uf-menu[hidden]{display:none!important}
.uf-menu-row{display:flex;align-items:center;gap:6px;padding:6px 8px;border-radius:var(--border-radius,6px);cursor:pointer;white-space:nowrap}
.uf-menu-row:hover,.uf-menu-row[aria-selected="true"]{background:var(--control-bg,rgba(0,0,0,.05))}
.uf-menu-group{font-weight:600;color:var(--text-color,#1f272e)}
.uf-menu-caret{width:14px;height:14px;flex-shrink:0;transition:transform .12s ease;opacity:.6}
.uf-menu-group[aria-expanded="true"] .uf-menu-caret{transform:rotate(90deg)}
.uf-menu-group[data-leaf="true"] .uf-menu-caret{visibility:hidden}
.uf-menu-items[hidden]{display:none}
.uf-menu-item{padding-left:28px;color:var(--text-muted,#6b7580);font-weight:400}
.uf-menu-label{overflow:hidden;text-overflow:ellipsis}
`;document.head.append(style);
 const CARET='<svg class="uf-menu-caret" viewBox="0 0 16 16" aria-hidden="true"><path d="M6 4l4 4-4 4" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
 let openPanel=null;
 function closeOpen(){if(openPanel){openPanel.remove();openPanel=null;document.removeEventListener('keydown',onKey,true);document.removeEventListener('mousedown',onDown,true);window.removeEventListener('resize',closeOpen);window.removeEventListener('scroll',closeOpen,true);}}
 function visibleRows(panel){return Array.from(panel.querySelectorAll('.uf-menu-row')).filter(r=>r.offsetParent!==null);}
 function move(panel,delta){const list=visibleRows(panel);if(!list.length)return;let i=list.findIndex(r=>r.getAttribute('aria-selected')==='true');i=(i+delta+list.length)%list.length;list.forEach(r=>r.removeAttribute('aria-selected'));list[i].setAttribute('aria-selected','true');list[i].scrollIntoView({block:'nearest'});}
 function onKey(e){if(!openPanel)return;if(e.key==='Escape'){const t=openPanel.__trigger;closeOpen();t&&t.focus();e.preventDefault();}
  else if(e.key==='ArrowDown'){move(openPanel,1);e.preventDefault();}
  else if(e.key==='ArrowUp'){move(openPanel,-1);e.preventDefault();}
  else if(e.key==='Enter'){const sel=openPanel.querySelector('.uf-menu-row[aria-selected="true"]');if(sel){sel.click();e.preventDefault();}}}
 function onDown(e){if(openPanel&&!openPanel.contains(e.target)&&e.target!==openPanel.__trigger&&!openPanel.__trigger.contains(e.target))closeOpen();}
 function place(panel,trigger,minWidth){const r=trigger.getBoundingClientRect();panel.style.minWidth=Math.max(minWidth||220,r.width)+'px';panel.style.maxWidth=Math.min(360,window.innerWidth-16)+'px';
  panel.style.visibility='hidden';panel.hidden=false;const pw=panel.offsetWidth,ph=panel.offsetHeight;
  let left=r.left;if(left+pw>window.innerWidth-8)left=Math.max(8,window.innerWidth-8-pw);
  let top=r.bottom+4;if(top+ph>window.innerHeight-8)top=Math.max(8,r.top-4-ph);if(top<8)top=8;
  panel.style.left=left+'px';panel.style.top=top+'px';panel.style.visibility='';}
 function collapseAll(panel,except){panel.querySelectorAll('.uf-menu-group').forEach(h=>{if(h!==except){h.setAttribute('aria-expanded','false');const box=h.nextElementSibling;if(box&&box.classList.contains('uf-menu-items'))box.hidden=true;}});}
 function build(groups){const panel=document.createElement('div');panel.className='uf-menu';panel.setAttribute('role','menu');
  for(const g of groups||[]){const leaf=!(g.items&&g.items.length);
   const head=document.createElement('div');head.className='uf-menu-row uf-menu-group';head.setAttribute('role','menuitem');head.dataset.leaf=leaf?'true':'false';
   head.insertAdjacentHTML('afterbegin',CARET);const hl=document.createElement('span');hl.className='uf-menu-label';hl.textContent=g.label;head.append(hl);panel.append(head);
   const box=document.createElement('div');box.className='uf-menu-items';box.hidden=true;
   for(const it of g.items||[]){const row=document.createElement('div');row.className='uf-menu-row uf-menu-item';row.setAttribute('role','menuitem');
    const il=document.createElement('span');il.className='uf-menu-label';il.textContent=it.label;row.append(il);
    row.addEventListener('click',ev=>{ev.stopPropagation();const fn=it.onActivate;closeOpen();fn&&fn();});box.append(row);}
   panel.append(box);
   head.setAttribute('aria-expanded','false');
   head.addEventListener('click',ev=>{ev.stopPropagation();
    if(leaf){if(g.onActivate){const fn=g.onActivate;closeOpen();fn();}return;}
    const expanded=head.getAttribute('aria-expanded')==='true';
    if(expanded){head.setAttribute('aria-expanded','false');box.hidden=true;}
    else{collapseAll(panel,head);head.setAttribute('aria-expanded','true');box.hidden=false;}});
   if(g.expanded&&!leaf){head.setAttribute('aria-expanded','true');box.hidden=false;}}
  return panel;}
 window.ufTwoLevelMenu=function(trigger,getGroups,opts){opts=opts||{};
  trigger.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();
   if(openPanel&&openPanel.__trigger===trigger){closeOpen();return;}closeOpen();
   let groups=[];try{groups=getGroups()||[];}catch(_){groups=[];}
   const panel=build(groups);panel.__trigger=trigger;document.body.append(panel);openPanel=panel;
   /* only one group open at a time: if several arrived expanded, keep the first */
   let seen=false;panel.querySelectorAll('.uf-menu-group[aria-expanded="true"]').forEach(h=>{if(seen){h.setAttribute('aria-expanded','false');const b=h.nextElementSibling;if(b)b.hidden=true;}seen=true;});
   place(panel,trigger,opts.minWidth);
   document.addEventListener('keydown',onKey,true);document.addEventListener('mousedown',onDown,true);
   window.addEventListener('resize',closeOpen);window.addEventListener('scroll',closeOpen,true);});
  return{close:closeOpen};};
})();
