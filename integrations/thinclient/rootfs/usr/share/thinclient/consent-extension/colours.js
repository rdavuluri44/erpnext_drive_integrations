// The Desk's colour themes (P198; owner, 27 December 2026, and 28 December 2026: "i need the same look in both places"),
// for what this extension draws over the kiosk's pages: the Get help question and the update notice. The values between
// the markers are the Desk's own list, the same as in the Desk and the Windows client (web-extension/colours.css has
// them as CSS for the Web window). Only a name from that list counts; any other gives the default. Written with AI
// assistance (Claude).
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
// deskPaint is part of the shared block and is not used here: our drawings live in closed shadow roots of their own.
// The look in this page: the default until desk-look.js, in the Desk's own page only, says the person's.
const tcLook = (() => {
  let now = {colour: DESK_DEFAULT, dark: false};
  const told = [];
  const known = (name) => (typeof name === 'string' && Object.prototype.hasOwnProperty.call(DESK_COLOURS, name) ? name : DESK_DEFAULT);
  return {
    get: () => now,
    values: () => deskColours(now.colour, now.dark),
    set(colour, dark) {
      const next = {colour: known(colour), dark: dark === true};
      if (next.colour === now.colour && next.dark === now.dark) return false;
      now = next;
      for (const f of told) { try { f(now); } catch (e) { /* one drawing's fault stops no other */ } }
      return true;
    },
    on: (f) => { told.push(f); },
    known,
    has: (name) => typeof name === 'string' && Object.prototype.hasOwnProperty.call(DESK_COLOURS, name),
  };
})();
