/* P31 (owner, 2 December 2026: "lets live with default search as it was already / pl make it possible to invoke it
   with '/' if its not already"). The custom "Command" field was removed; this only lets "/" focus the Desk's own
   search bar (the awesomebar), as in many web apps. It never changes what the search does.
   It stays out of the way: it does nothing while the person is typing in a field, with a modifier held, or if a
   dialog/menu is open, and it does nothing if the framework (a newer Frappe) already handles "/" itself. */
(()=>{'use strict';if(window.__ufSlashSearch)return;window.__ufSlashSearch=true;
 const SELECTORS=['#navbar-search','.navbar .search-bar input','.search-bar input[data-element="search"]','input.search-bar','.navbar-search input'];
 function searchInput(){for(const sel of SELECTORS){const el=document.querySelector(sel);if(el&&el.offsetParent!==null)return el;}return null;}
 function typingContext(el){if(!el)return false;const tag=(el.tagName||'').toLowerCase();return el.isContentEditable||tag==='input'||tag==='textarea'||tag==='select';}
 function openOverlay(){/* a dialog, a dropdown menu or the awesomebar's own list is open: leave "/" to it */
  return !!document.querySelector('.modal.show, .modal.in, .dropdown.open, .dropdown-menu.show, .awesomplete > ul:not([hidden])');}
 document.addEventListener('keydown',e=>{
  if(e.key!=='/'||e.ctrlKey||e.metaKey||e.altKey||e.isComposing||e.defaultPrevented)return;
  if(typingContext(e.target)||openOverlay())return;
  const input=searchInput();if(!input)return;
  e.preventDefault();input.focus();if(typeof input.select==='function')input.select();
 },true);
})();
