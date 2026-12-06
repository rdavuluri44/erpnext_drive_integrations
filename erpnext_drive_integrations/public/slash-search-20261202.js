/* P31 (owner, 2 December 2026: "lets live with default search as it was already / pl make it possible to invoke it
   with '/' if its not already"). The custom "Command" field was removed; this only lets "/" reach the Desk's own
   search. It never changes what the search does.
   In this layout the Desk search is a command palette ("Search or type a command") that a button opens and that
   focuses its own field; some Frappe builds also show an always-visible navbar search input. So "/" focuses an
   already-visible search field when there is one, otherwise clicks the button that opens the palette.
   It stays out of the way: it does nothing while the person is typing in a field, with a modifier held, or if a
   dialog/menu is open, and it does nothing if the framework (a newer Frappe) already handles "/" itself. */
(()=>{'use strict';if(window.__ufSlashSearch)return;window.__ufSlashSearch=true;
 const SELECTORS=['#navbar-search','.navbar .search-bar input','.search-bar input[data-element="search"]','input.search-bar','.navbar-search input'];
 const TRIGGERS=['.body-sidebar .navbar-modal-search-mobile','.navbar-modal-search-mobile','.uf-search-row'];
 const vis=el=>!!el&&el.offsetParent!==null;
 function visibleSearchInput(){
  for(const sel of SELECTORS){const el=document.querySelector(sel);if(vis(el))return el;}
  // the command palette, when it is already open, is an input whose placeholder starts with "Search"
  const open=[...document.querySelectorAll('input[placeholder]')].find(i=>vis(i)&&/^search/i.test(i.placeholder||''));
  return open||null;}
 function openSearch(){for(const sel of TRIGGERS){const b=document.querySelector(sel);if(b){b.click();return true;}}return false;}
 function typingContext(el){if(!el)return false;const tag=(el.tagName||'').toLowerCase();return el.isContentEditable||tag==='input'||tag==='textarea'||tag==='select';}
 function openOverlay(){/* a dialog or an open menu: leave "/" to it (the command palette is handled above) */
  return !!document.querySelector('.modal.show, .modal.in, .dropdown.open, .dropdown-menu.show, .awesomplete > ul:not([hidden])');}
 document.addEventListener('keydown',e=>{
  if(e.key!=='/'||e.ctrlKey||e.metaKey||e.altKey||e.isComposing||e.defaultPrevented)return;
  if(typingContext(e.target)||openOverlay())return;
  const input=visibleSearchInput();
  if(input){e.preventDefault();input.focus();if(typeof input.select==='function')input.select();return;}
  if(openSearch())e.preventDefault();
 },true);
})();
