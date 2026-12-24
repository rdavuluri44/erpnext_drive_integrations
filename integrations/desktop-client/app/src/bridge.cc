// In a page's process: gives the Desk window.desktopClient and our own pages window.wcPage (CONTRACT.md 3 and 4). Nothing
// here is trusted: the browser process checks again who speaks and what is said.
#include "bridge.h"

#include <map>
#include <vector>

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
const names = role === 'desk' ? ['helper', 'open', 'visible', 'update'] : ['state'];
function fire(name, value) { const all = listeners[name] || []; for (const fn of [...all]) run(fn, value); return all.length; }
function on(name, fn) {
  if (!names.includes(name) || typeof fn !== 'function') return;
  (listeners[name] || (listeners[name] = [])).push(fn);
  if (name in last) { later(fn, last[name]); if (name === 'open') delete last[name]; }
}
let api, take;
if (role === 'desk') {
  let helper = null;
  take = (name, value) => {
    if (name === 'helper') { helper = value ? freeze(value) : null; value = undefined; }
    if (name === 'update') last.update = value;
    if (!fire(name, value) && name === 'open') last.open = value;
  };
  api = {
    version, on,
    helper: () => helper,
    notify: (kind, count) => say('notify', kind, count),
    unsaved: (list) => say('unsaved', isArray(list) ? list : []),
    keepOffline: (inbox, tasks) => say('keepOffline', inbox || [], tasks || []),
    signedOut: () => say('signedOut'),
    restartForUpdate: () => say('restartForUpdate'),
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
    if (!extra || !extra->HasKey("role")) return;
    auto& page = pages_[browser->GetIdentifier()];
    page.role = extra->GetString("role");
    page.origin = extra->GetString("origin");
    page.version = extra->GetString("version");
  }
  // Nothing at OnBrowserDestroyed: it comes for a page that is gone, under the number of the one that took its place.

  void OnContextCreated(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame, CefRefPtr<CefV8Context> context) override {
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
    auto found = pages_.find(browser->GetIdentifier());
    if (found != pages_.end()) std::erase_if(found->second.open, [&](auto& o) { return o.context->IsSame(context); });
  }
  bool OnProcessMessageReceived(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame, CefProcessId from, CefRefPtr<CefProcessMessage> message) override {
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
  // More than one at a time: for a print, the engine makes a second copy of the page, and drops it again.
  struct Open { CefRefPtr<CefV8Context> context; CefRefPtr<CefV8Value> deliver; };
  struct Page { CefString role, origin, version; std::vector<Open> open; };
  std::map<int, Page> pages_;
  IMPLEMENT_REFCOUNTING(PageSide);
};

}  // namespace

CefRefPtr<CefApp> NewPageSide() { return new PageSide; }

}  // namespace wc
