// In a page's process: gives the Desk window.desktopClient and our own pages window.wcPage (CONTRACT.md 3 and 4). Nothing
// here is trusted: the browser process checks again who speaks and what is said.
#include "bridge.h"

#include <map>
#include <vector>

#include "core/core.h"
#include "include/cef_v8.h"

namespace wc {
namespace {

// Runs before any script of the page. (send, role, version) => deliver(name, json)
constexpr char kScript[] = R"js((function(send, role, version) {
'use strict';
const {freeze, defineProperty, create} = Object, {parse, stringify} = JSON, P = Promise, isArray = Array.isArray;
const listeners = create(null), last = create(null);
const say = (name, ...args) => { send(name, stringify(args)); };
const run = (fn, value) => { try { fn(value); } catch (_) {} };
const later = (fn, value) => { P.resolve().then(() => run(fn, value)); };
const names = role === 'desk' ? ['helper', 'open', 'visible', 'update', 'key', 'open-link'] : ['state'], waits = (name) => name === 'open' || name === 'open-link';
function fire(name, value) { const all = listeners[name] || []; for (const fn of [...all]) run(fn, value); return all.length; }
function on(name, fn) {
  if (!names.includes(name) || typeof fn !== 'function') return;
  (listeners[name] || (listeners[name] = [])).push(fn);
  if (name in last) { later(fn, last[name]); if (waits(name)) delete last[name]; }
}
let api, take;
if (role === 'desk') {
  let helper = null, locks = [];
  // Whether the Desk's own part has the keyboard after a key of the switcher or the command box (KeyHold in core.h).
  const field = () => { const a = document.activeElement; return !!a && a.tagName === 'INPUT' && !!a.closest('dialog:modal'); };
  const held = ({n, box, key, text}) => {
    // Not here (the engine's own print window), or a question or the box itself is open: nothing will open now.
    const free = !document.hasFocus() || (box && key && !!document.querySelector('dialog:modal'));
    if (key && document.hasFocus()) fire('key', key);
    if (free) return say('held', n, 'free');
    if (!box) { const a = document.activeElement; return say('held', n, a && a.tagName === 'IFRAME' ? 'page' : 'desk'); }
    const until = performance.now() + 1500;
    const look = () => {
      if (!field()) { if (performance.now() < until) setTimeout(look, 10); return; }
      if (text) document.execCommand('insertText', false, text);
      say('held', n, 'box');
    };
    look();
  };
  take = (name, value) => {
    if (name === 'helper') { helper = value ? freeze(value) : null; value = undefined; }
    if (name === 'update') last.update = value;
    if (name === 'hold') { held(value); return; }
    if (name === 'key' && !document.hasFocus()) return;      // the engine's own print window or picker has the keyboard
    if (name === 'locked') { const done = locks.shift(); if (done) done(freeze(value)); return; }
    if (!fire(name, value) && waits(name)) last[name] = value;
  };
  api = {
    version, on, can: freeze(['lock', 'keys-1225']),
    helper: () => helper,
    notify: (kind, count) => say('notify', kind, count),
    unsaved: (list) => say('unsaved', isArray(list) ? list : []),
    keepOffline: (inbox, tasks) => say('keepOffline', inbox || [], tasks || []),
    signedOut: () => say('signedOut'),
    restartForUpdate: () => say('restartForUpdate'),
    lock: () => new P((done) => { locks.push(done); say('lock'); }),
  };
} else {
  let state = null, waiting = [];
  take = (name, value) => { if (name !== 'state') return; state = value; for (const done of waiting) done(state); waiting = []; fire('state', state); };
  api = {on, state: () => state || new P((done) => waiting.push(done)), act: (name) => (state && state.id ? say('act', name, state.id) : say('act', name))};
}
defineProperty(window, role === 'desk' ? 'desktopClient' : 'wcPage', {value: freeze(api), enumerable: true, writable: false, configurable: false});
say('hello');
return (name, json) => take(name, parse(json));
}))js";

// In every frame: one window, so no video in a small window of its own. The engine has no switch for it.
constexpr char kNoVideoWindow[] = R"js((function() {
delete HTMLVideoElement.prototype.requestPictureInPicture;
Object.defineProperty(Document.prototype, 'pictureInPictureEnabled', {value: false, enumerable: true});
})())js";

// In every frame, before any script of the page: a click on a link that opens in the running Desk instead goes there as a new
// window's address would. The app would take the same link when it starts to load, but only after the engine has asked the
// person whether to leave the work that is not saved. taken(address, whether it would take the Desk's place)
constexpr char kLinkScript[] = R"js((function(taken) {
'use strict';
const {apply} = Reflect, open = window.open, top = window === window.top, app = !top && window.parent === window.top;
addEventListener('click', (e) => {
  if (e.defaultPrevented || !e.isTrusted || e.button || e.ctrlKey || e.shiftKey || e.altKey || e.metaKey) return;
  const a = e.composedPath().find((n) => n instanceof HTMLAnchorElement || n instanceof HTMLAreaElement);
  if (!a || !a.href || a.hasAttribute('download')) return;
  const base = document.querySelector('base[target]'), target = String(a.target || base && base.target || '_self').toLowerCase();
  const whole = target === '_top' || (target === '_parent' ? top || app : target === '_self' && top), to = String(a.href);
  if (!whole && !(app && target === '_self')) return;
  if (top && to.includes('#') && to.split('#')[0] === location.href.split('#')[0]) return;      // a place in this page
  if (!taken(to, whole)) return;
  e.preventDefault();
  apply(open, window, [to, '_blank']);
});
}))js";

// In every frame of the Desk's own origin, before any script of the page. There is one window, so the business system's
// "new window to print from" is a frame nobody sees, and the engine's print view shows what is in it. What the app opens
// elsewhere (a link in the Desk, a file) gives such a page something in the window's place, or it would ask for pop-ups.
constexpr char kWindowScript[] = R"js((function() {
'use strict';
const open = window.open, {apply} = Reflect, {create, freeze} = Object, PRINT = /^\/printview(?=[?#]|$)/;
let sheet = null;
const drop = () => { if (sheet) sheet.remove(); sheet = null; };
function paper(to) {
  drop();
  const frame = sheet = document.createElement('iframe');
  frame.setAttribute('aria-hidden', 'true');
  frame.tabIndex = -1;
  frame.style.cssText = 'position:fixed;left:-20000px;top:0;width:1100px;height:800px;border:0;visibility:hidden';
  (document.body || document.documentElement).append(frame);
  const w = frame.contentWindow;
  let printed = /[?&]trigger_print=1/.test(to);      // that page prints itself
  if (!to) { const print = w.print; w.print = () => { printed = true; apply(print, w, []); }; }
  frame.addEventListener('load', () => {
    let at = '';
    try { at = w.location.href; } catch (_) { return; }
    // The page sent its new window on. One that is written into has the address of the page that writes.
    if (!to && at !== 'about:blank' && at.split('#')[0] !== self.location.href.split('#')[0]) { drop(); window.open(at); return; }
    if (!w.document.body || !w.document.body.childNodes.length) return;
    setTimeout(() => { if (sheet === frame && !printed) w.print(); }, 500);      // its pictures and letters
  });
  if (to) frame.src = to;
  return w;
}
window.open = {open(url, name, ...more) {
  const to = url === undefined || url === null ? '' : String(url);
  const there = name && (/^_(self|parent|top)$/i.test(name) || [...document.querySelectorAll('iframe')].some((f) => f.name === name));
  if (!there) {
    if (to === '' || to === 'about:blank') return paper('');
    try { const u = new URL(to, document.baseURI); if (u.origin === self.origin && PRINT.test(u.pathname)) return paper(u.href); } catch (_) {}
  }
  const made = apply(open, window, [to, name, ...more]);
  return made || freeze({closed: false, close() {}, focus() {}, blur() {}, postMessage() {}, location: create(null), document: null});
}}.open;
}))js";

// In every frame of chat_site, before any script of the page: calls go over the private network only, so the way to the call
// server that the node on this PC opens takes the place of the page's own list. ask() => take(port, password). The list may come after the connection (LiveKit gives its
// own later), and our way may change when the node starts again: then what is open gets the new one.
constexpr char kCallScript[] = R"js((function(ask) {
'use strict';
const Real = window.RTCPeerConnection;
if (!Real) return null;
const {apply, construct, defineProperty, getOwnPropertyDescriptor} = Reflect, {create, freeze} = Object, Ref = WeakRef;
const proto = Real.prototype, set = proto.setConfiguration, get = proto.getConfiguration;
const state = getOwnPropertyDescriptor(proto, 'signalingState').get;
let ours = null, open = [];
const add = (c) => {
  if (c === undefined || c === null) c = {};
  if (typeof c !== 'object' && typeof c !== 'function') return c;      // the engine says what is wrong with it
  return create(c, {iceServers: {value: ours ? [ours] : [], enumerable: true}});
};
defineProperty(proto, 'setConfiguration', {value: function setConfiguration(configuration) { return apply(set, this, [add(configuration)]); },
  enumerable: true, writable: true, configurable: true});
const Ours = new Proxy(Real, {construct(target, args, as) {
  const made = construct(target, [add(args[0]), ...args.slice(1)], as);
  open = open.filter((r) => r.deref());
  open.push(new Ref(made));
  return made;
}});
defineProperty(proto, 'constructor', {value: Ours, enumerable: false, writable: true, configurable: true});
for (const name of ['RTCPeerConnection', 'webkitRTCPeerConnection'])
  if (window[name]) defineProperty(window, name, {value: Ours, enumerable: false, writable: true, configurable: true});
ask();
return (port, password) => {
  ours = port ? freeze({urls: 'turn:127.0.0.1:' + port + '?transport=tcp', username: 'wc', credential: password}) : null;
  if (!ours) return;
  for (const r of open) {
    const c = r.deref();
    try { if (c && apply(state, c, []) !== 'closed') apply(set, c, [add(apply(get, c, []))]); } catch (_) {}
  }
};
}))js";

class AskCalls : public CefV8Handler {
 public:
  explicit AskCalls(CefRefPtr<CefFrame> frame) : frame_(frame) {}
  bool Execute(const CefString&, CefRefPtr<CefV8Value>, const CefV8ValueList&, CefRefPtr<CefV8Value>&, CefString&) override {
    if (frame_->IsValid()) frame_->SendProcessMessage(PID_BROWSER, CefProcessMessage::Create("wc-calls"));
    return true;
  }

 private:
  CefRefPtr<CefFrame> frame_;
  IMPLEMENT_REFCOUNTING(AskCalls);
};

// Only which links to hand over; the browser process decides again what happens to them.
class Taken : public CefV8Handler {
 public:
  Taken(CefRefPtr<CefFrame> frame, const Config& config) : frame_(frame), config_(config) {}
  bool Execute(const CefString&, CefRefPtr<CefV8Value>, const CefV8ValueList& args, CefRefPtr<CefV8Value>& answer, CefString&) override {
    bool good = args.size() == 2 && args[0]->IsString() && args[1]->IsBool() && frame_->IsValid();
    answer = CefV8Value::CreateBool(good && TakenLink(config_, args[0]->GetStringValue().ToString(), args[1]->GetBoolValue() ? std::nullopt : std::optional(frame_->GetURL().ToString())));
    return true;
  }

 private:
  CefRefPtr<CefFrame> frame_;
  Config config_;
  IMPLEMENT_REFCOUNTING(Taken);
};

class Send : public CefV8Handler {
 public:
  explicit Send(CefRefPtr<CefFrame> frame) : frame_(frame) {}
  bool Execute(const CefString&, CefRefPtr<CefV8Value>, const CefV8ValueList& args, CefRefPtr<CefV8Value>&, CefString&) override {
    if (args.size() != 2 || !args[0]->IsString() || !args[1]->IsString() || !frame_->IsValid()) return true;
    auto name = args[0]->GetStringValue(), json = args[1]->GetStringValue();
    if (name.length() > 40 || json.length() > 512 * 1024) return true;
    auto m = CefProcessMessage::Create("wc");
    m->GetArgumentList()->SetString(0, name);
    m->GetArgumentList()->SetString(1, json);
    frame_->SendProcessMessage(PID_BROWSER, m);
    return true;
  }

 private:
  CefRefPtr<CefFrame> frame_;
  IMPLEMENT_REFCOUNTING(Send);
};

class PageSide : public CefApp, public CefRenderProcessHandler {
 public:
  CefRefPtr<CefRenderProcessHandler> GetRenderProcessHandler() override { return this; }

  void OnBrowserCreated(CefRefPtr<CefBrowser> browser, CefRefPtr<CefDictionaryValue> extra) override {
    // It may come again for the same number, after its page has opened: what is open stays.
    if (extra && extra->HasKey("chat")) chat_ = extra->GetString("chat");
    if (extra && extra->HasKey("desk")) {
      links_.desk = extra->GetString("desk").ToString();
      links_.sign_in_site = extra->GetString("sign_in").ToString();
      links_.sites.clear();
      auto sites = extra->GetList("sites");
      for (size_t i = 0; sites && i < sites->GetSize(); i++) links_.sites.push_back(sites->GetString(i).ToString());
    }
    if (!extra || !extra->HasKey("role")) return;
    auto& page = pages_[browser->GetIdentifier()];
    page.role = extra->GetString("role");
    page.origin = extra->GetString("origin");
    page.version = extra->GetString("version");
  }
  // Nothing at OnBrowserDestroyed: it comes for a page that is gone, under the number of the one that took its place.

  void OnContextCreated(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame, CefRefPtr<CefV8Context> context) override {
    if (!chat_.empty()) Calls(browser, frame, context);
    if (!links_.desk.empty()) Windows(frame, context);
    auto found = pages_.find(browser->GetIdentifier());
    if (found == pages_.end() || !frame->IsMain()) return;
    auto& page = found->second;
    CefRefPtr<CefV8Value> value;
    CefRefPtr<CefV8Exception> error;
    if (!context->Eval("self.origin", "", 0, value, error) || !value->IsString() || value->GetStringValue() != page.origin) return;
    if (!context->Eval(kScript, "", 0, value, error) || !value->IsFunction()) return;
    CefV8ValueList args{CefV8Value::CreateFunction("send", new Send(frame)), CefV8Value::CreateString(page.role), CefV8Value::CreateString(page.version)};
    if (auto deliver = value->ExecuteFunction(nullptr, args); deliver && deliver->IsFunction()) page.open.push_back({context, deliver});
  }
  void OnContextReleased(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame>, CefRefPtr<CefV8Context> context) override {
    std::erase_if(calls_, [&](auto& c) { return c.open.context->IsSame(context); });
    auto found = pages_.find(browser->GetIdentifier());
    if (found != pages_.end()) std::erase_if(found->second.open, [&](auto& o) { return o.context->IsSame(context); });
  }
  bool OnProcessMessageReceived(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame, CefProcessId from, CefRefPtr<CefProcessMessage> message) override {
    if (from == PID_BROWSER && message->GetName() == "wc-calls") {
      auto args = message->GetArgumentList();
      // Only to the pages of chat_site that are in this frame now, never to one that took its place.
      auto calls = calls_;
      for (auto& c : calls) {
        if (c.browser != browser->GetIdentifier() || c.frame != frame->GetIdentifier() || !c.open.context->Enter()) continue;
        c.open.deliver->ExecuteFunction(nullptr, {CefV8Value::CreateInt(args->GetInt(0)), CefV8Value::CreateString(args->GetString(1))});
        c.open.context->Exit();
      }
      return true;
    }
    if (from != PID_BROWSER || message->GetName() != "wc") return false;
    auto found = pages_.find(browser->GetIdentifier());
    if (found == pages_.end() || !frame->IsMain()) return true;
    auto open = found->second.open;
    auto args = message->GetArgumentList();
    for (auto& o : open) {
      if (!o.context->Enter()) continue;
      o.deliver->ExecuteFunction(nullptr, {CefV8Value::CreateString(args->GetString(0)), CefV8Value::CreateString(args->GetString(1))});
      o.context->Exit();
    }
    return true;
  }

 private:
  void Windows(CefRefPtr<CefFrame> frame, CefRefPtr<CefV8Context> context) {
    CefRefPtr<CefV8Value> value;
    CefRefPtr<CefV8Exception> error;
    context->Eval(kNoVideoWindow, "", 0, value, error);
    if (context->Eval(kLinkScript, "", 0, value, error) && value->IsFunction()) value->ExecuteFunction(nullptr, {CefV8Value::CreateFunction("taken", new Taken(frame, links_))});
    if (!context->Eval("self.origin", "", 0, value, error) || !value->IsString() || value->GetStringValue().ToString() != links_.DeskOrigin()) return;
    if (context->Eval(kWindowScript, "", 0, value, error) && value->IsFunction()) value->ExecuteFunction(nullptr, {});
  }
  void Calls(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame, CefRefPtr<CefV8Context> context) {
    CefRefPtr<CefV8Value> value;
    CefRefPtr<CefV8Exception> error;
    // The origin the page really has: a frame in a sandbox has none, whatever its address says.
    if (!context->Eval("self.origin", "", 0, value, error) || !value->IsString() || value->GetStringValue() != chat_) return;
    if (!context->Eval(kCallScript, "", 0, value, error) || !value->IsFunction()) return;
    auto take = value->ExecuteFunction(nullptr, {CefV8Value::CreateFunction("ask", new AskCalls(frame))});
    if (take && take->IsFunction()) calls_.push_back({browser->GetIdentifier(), frame->GetIdentifier(), {context, take}});
  }

  // More than one at a time: for a print, the engine makes a second copy of the page, and drops it again.
  struct Open { CefRefPtr<CefV8Context> context; CefRefPtr<CefV8Value> deliver; };
  struct Page { CefString role, origin, version; std::vector<Open> open; };
  struct Call { int browser; CefString frame; Open open; };
  std::map<int, Page> pages_;
  std::vector<Call> calls_;
  CefString chat_;
  Config links_;      // only the addresses that decide about links
  IMPLEMENT_REFCOUNTING(PageSide);
};

}  // namespace

CefRefPtr<CefApp> NewPageSide() { return new PageSide; }

}  // namespace wc
