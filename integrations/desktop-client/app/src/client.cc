// What the engine asks us: where a page may go, which keys it may act on, files, questions for permission.
#include <algorithm>

#include "app.h"
#include "include/cef_client.h"
#include "include/cef_command_ids.h"
#include "include/cef_cookie.h"
#include "include/cef_scheme.h"
#include "include/cef_task.h"

namespace wc {
namespace {

class Done : public CefCompletionCallback {
  void OnComplete() override {}
  IMPLEMENT_REFCOUNTING(Done);
};

class Act : public CefTask {
 public:
  explicit Act(std::function<void()> act) : act_(std::move(act)) {}
  void Execute() override { act_(); }

 private:
  std::function<void()> act_;
  IMPLEMENT_REFCOUNTING(Act);
};

// The engine's own commands that may run, from a key or its menu. Every other one (reload, new window, tab, history, downloads,
// source, developer tools, save page and the like) does nothing.
bool MayRun(int id) {
  static constexpr int kAllowed[] = {
      IDC_BACK, IDC_FORWARD, IDC_STOP, IDC_PRINT, IDC_BASIC_PRINT, IDC_CUT, IDC_COPY, IDC_PASTE, IDC_FIND,
      IDC_FIND_NEXT, IDC_FIND_PREVIOUS, IDC_CLOSE_FIND_OR_STOP, IDC_ZOOM_PLUS, IDC_ZOOM_NORMAL, IDC_ZOOM_MINUS, IDC_CONTENT_CONTEXT_COPY,
      IDC_CONTENT_CONTEXT_CUT, IDC_CONTENT_CONTEXT_PASTE, IDC_CONTENT_CONTEXT_DELETE, IDC_CONTENT_CONTEXT_UNDO, IDC_CONTENT_CONTEXT_REDO,
      IDC_CONTENT_CONTEXT_SELECTALL, IDC_CONTENT_CONTEXT_PASTE_AND_MATCH_STYLE, IDC_CONTENT_CONTEXT_COPYLINKLOCATION, IDC_CONTENT_CONTEXT_COPYIMAGE,
      IDC_SPELLCHECK_ADD_TO_DICTIONARY};
  return std::find(std::begin(kAllowed), std::end(kAllowed), id) != std::end(kAllowed) || (id >= IDC_SPELLCHECK_SUGGESTION_0 && id < IDC_SPELLCHECK_SUGGESTION_0 + 5);
}

class Client : public CefClient, public CefLifeSpanHandler, public CefRequestHandler, public CefKeyboardHandler, public CefCommandHandler,
               public CefDownloadHandler, public CefPermissionHandler, public CefDisplayHandler, public CefLoadHandler, public CefContextMenuHandler,
               public CefFocusHandler, public CefJSDialogHandler {
 public:
  explicit Client(std::shared_ptr<View> view) : view_(std::move(view)) {}
  CefRefPtr<CefLifeSpanHandler> GetLifeSpanHandler() override { return this; }
  CefRefPtr<CefRequestHandler> GetRequestHandler() override { return this; }
  CefRefPtr<CefKeyboardHandler> GetKeyboardHandler() override { return this; }
  CefRefPtr<CefCommandHandler> GetCommandHandler() override { return this; }
  CefRefPtr<CefDownloadHandler> GetDownloadHandler() override { return this; }
  CefRefPtr<CefPermissionHandler> GetPermissionHandler() override { return this; }
  CefRefPtr<CefDisplayHandler> GetDisplayHandler() override { return this; }
  CefRefPtr<CefLoadHandler> GetLoadHandler() override { return this; }
  CefRefPtr<CefContextMenuHandler> GetContextMenuHandler() override { return this; }
  CefRefPtr<CefFocusHandler> GetFocusHandler() override { return this; }
  CefRefPtr<CefJSDialogHandler> GetJSDialogHandler() override { return this; }

  // ---- windows ----

  // Never one more: where the address goes is decided a step later, outside the engine's own.
  bool OnBeforePopup(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame, int, const CefString& url, const CefString&, cef_window_open_disposition_t, bool gesture,
                     const CefPopupFeatures&, CefWindowInfo&, CefRefPtr<CefClient>&, CefBrowserSettings&, CefRefPtr<CefDictionaryValue>&, bool*) override {
    NewWindow(browser, frame, url.ToString(), gesture);
    return true;
  }
  void OnAfterCreated(CefRefPtr<CefBrowser> browser) override { view_->browser = browser; App::Get()->Created(*view_); }
  void OnBeforeClose(CefRefPtr<CefBrowser>) override { App::Get()->Closed(*view_); }

  // A page that loads takes no keyboard: not from another program, and a strip not from the page being typed in.
  bool OnSetFocus(CefRefPtr<CefBrowser>, FocusSource source) override { return !App::Get()->MayTakeKeyboard(*view_, source == FOCUS_SOURCE_NAVIGATION); }

  // ---- where it may go ----

  bool OnBeforeBrowse(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame, CefRefPtr<CefRequest> request, bool gesture, bool redirect) override {
    std::string address = request->GetURL().ToString();
    if (view_->role != View::kDesk) return address != "about:blank" && !(frame->IsMain() && address.starts_with(std::string(kPagesOrigin) + "/"));
    int how = request->GetTransitionType();
    bool step = (how & TT_SOURCE_MASK) == TT_RELOAD || (how & TT_FORWARD_BACK_FLAG);      // the page again, or back to one
    if (gesture && !redirect && !step && request->GetMethod() == "GET" && App::Get()->LinkTaken(browser, frame, address, request->GetReferrerURL().ToString())) return true;
    return !App::Get()->MayGo({address, !frame->IsMain(), gesture, redirect}, frame->IsMain() ? "page" : "frame");
  }
  bool OnOpenURLFromTab(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame, const CefString& url, cef_window_open_disposition_t, bool gesture) override {
    NewWindow(browser, frame, url.ToString(), gesture);
    return true;
  }
  bool GetAuthCredentials(CefRefPtr<CefBrowser>, const CefString&, bool is_proxy, const CefString& host, int port, const CefString& realm,
                          const CefString& scheme, CefRefPtr<CefAuthCallback> callback) override {
    if (auto password = App::Get()->ProxyAnswer(is_proxy, host.ToString(), port, realm.ToString(), scheme.ToString())) callback->Continue(ProxyRule::kUser, *password);
    else { Log(is_proxy ? "proxy: a question that is not our node's was refused" : "page: a site's own password question was refused"); callback->Cancel(); }
    return true;
  }
  // No way round a wrong certificate, and none of the engine's own warning pages.
  bool OnCertificateError(CefRefPtr<CefBrowser>, cef_errorcode_t error, const CefString& url, CefRefPtr<CefSSLInfo>, CefRefPtr<CefCallback> callback) override {
    Log("page: certificate refused, " + std::to_string(int(error)) + ", " + Kind(App::Get()->config(), url.ToString()));
    callback->Cancel();
    return true;
  }
  bool OnSelectClientCertificate(CefRefPtr<CefBrowser>, bool, const CefString&, int, const X509CertificateList&, CefRefPtr<CefSelectClientCertificateCallback> callback) override {
    callback->Select(nullptr);
    return true;
  }
  bool OnRenderProcessUnresponsive(CefRefPtr<CefBrowser>, CefRefPtr<CefUnresponsiveProcessCallback> callback) override { Log("page: slow to answer"); callback->Wait(); return true; }
  void OnRenderProcessTerminated(CefRefPtr<CefBrowser>, TerminationStatus, int, const CefString&) override { App::Get()->PageProcessEnded(*view_); }

  // A stop for security, or a sign-out, does not wait for a page that wants to stay. Every other time the engine asks the person.
  bool OnBeforeUnloadDialog(CefRefPtr<CefBrowser>, const CefString&, bool, CefRefPtr<CefJSDialogCallback> callback) override {
    if (!App::Get()->Leaving()) return false;
    callback->Continue(true, "");
    return true;
  }

  void OnLoadStart(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame> frame, TransitionType) override {
    App::Get()->GiveCalls(*view_, frame);
    if (frame->IsMain()) App::Get()->Started(*view_);
  }
  void OnLoadEnd(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame> frame, int status) override { if (frame->IsMain()) App::Get()->Loaded(*view_, status, frame->GetURL().ToString()); }
  void OnLoadError(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame> frame, ErrorCode code, const CefString&, const CefString& url) override {
    if (frame->IsMain() && code == ERR_ABORTED) App::Get()->Ended(*view_);
    if (frame->IsMain() && code != ERR_ABORTED) App::Get()->LoadFailed(*view_, code, url.ToString());
  }
  void OnAddressChange(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame> frame, const CefString& url) override { if (frame->IsMain()) App::Get()->Moved(*view_, url.ToString()); }
  void OnTitleChange(CefRefPtr<CefBrowser>, const CefString& title) override { App::Get()->Title(*view_, title.ToWString()); }

  // ---- keys ----

  // The Desk's keys and those that do nothing never come this far (App::TookKey).
  bool OnPreKeyEvent(CefRefPtr<CefBrowser> browser, const CefKeyEvent& e, CefEventHandle message, bool*) override {
    bool held = message && (message->lParam & (1 << 30));
    if (e.type == KEYEVENT_RAWKEYDOWN && !held && view_->role == View::kDesk) App::Get()->Act();
    if (e.type == KEYEVENT_CHAR) return taken_ != 0;
    Key key{e.windows_key_code, bool(e.modifiers & EVENTFLAG_CONTROL_DOWN), bool(e.modifiers & EVENTFLAG_ALT_DOWN), bool(e.modifiers & EVENTFLAG_SHIFT_DOWN)};
    if (e.type == KEYEVENT_KEYUP) {
      if (key.code == taken_) taken_ = 0;
      return false;
    }
    taken_ = Route(key) == KeyAction::kPageOnly ? key.code : 0;
    if (!taken_) return false;
    // Given to the page through the engine's own developer interface, inside this program: the engine never acts on it.
    auto names = NamesOf(key);
    auto p = CefDictionaryValue::Create();
    p->SetString("type", "rawKeyDown");
    p->SetInt("modifiers", (key.alt ? 1 : 0) | (key.ctrl ? 2 : 0) | (key.shift ? 8 : 0));
    p->SetInt("windowsVirtualKeyCode", key.code);
    p->SetString("key", names.key);
    p->SetString("code", names.code);
    browser->GetHost()->ExecuteDevToolsMethod(0, "Input.dispatchKeyEvent", p);
    return true;
  }
  bool OnChromeCommand(CefRefPtr<CefBrowser>, int id, cef_window_open_disposition_t) override { return !MayRun(id); }
  // None of the engine's own signs over the page: a download has our strip.
  bool IsChromeToolbarButtonVisible(cef_chrome_toolbar_button_type_t) override { return false; }
  bool IsChromePageActionIconVisible(cef_chrome_page_action_icon_type_t) override { return false; }
  void OnBeforeContextMenu(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame>, CefRefPtr<CefContextMenuParams>, CefRefPtr<CefMenuModel> menu) override {
    bool line = true;     // no line at the end, at the start, or twice
    for (size_t i = menu->GetCount(); i-- > 0;) {
      bool is_line = menu->GetTypeAt(i) == MENUITEMTYPE_SEPARATOR;
      if (is_line ? line : !MayRun(menu->GetCommandIdAt(i))) menu->RemoveAt(i);
      else line = is_line;
    }
    if (menu->GetCount() && menu->GetTypeAt(0) == MENUITEMTYPE_SEPARATOR) menu->RemoveAt(0);
  }

  // ---- files ----

  bool CanDownload(CefRefPtr<CefBrowser>, const CefString& url, const CefString&) override { return MayKeep(url.ToString()) && App::Get()->files().Asked(url.ToString()); }
  bool OnBeforeDownload(CefRefPtr<CefBrowser>, CefRefPtr<CefDownloadItem> item, const CefString& name, CefRefPtr<CefBeforeDownloadCallback> callback) override {
    // Without an answer the engine gives the file up.
    if (!App::Get()->files().Came(item->GetOriginalUrl().ToString(), item->GetURL().ToString())) {
      Log("download: not begun, its person signed out");
      return true;
    }
    if (App::Get()->WasNewWindow(item->GetOriginalUrl().ToString()) && !IsFile(item->GetMimeType().ToString(), item->GetContentDisposition().ToString())) {
      Log("window: a page the Desk has no place for");
      return true;
    }
    // Again, for where a server sent it on to.
    if (!MayKeep(item->GetURL().ToString())) return true;
    // A path given here makes the engine take any type for harmless: which ones may come, and be opened, is up to us.
    if (auto path = App::Get()->DownloadPlace(item->GetId(), name.ToWString()); !path.empty()) callback->Continue(path, false);
    return true;
  }
  void OnDownloadUpdated(CefRefPtr<CefBrowser>, CefRefPtr<CefDownloadItem> item, CefRefPtr<CefDownloadItemCallback> callback) override {
    if (!App::Get()) return;
    if (item->IsInProgress()) { App::Get()->DownloadRuns(item->GetId(), callback); return; }
    if (!(item->IsComplete() || item->IsCanceled() || item->IsInterrupted()) || !ended_.insert(item->GetId()).second) return;
    App::Get()->files().Failed(item->GetOriginalUrl().ToString(), item->GetURL().ToString());
    App::Get()->DownloadEnded(item->GetId(), item->GetFullPath().ToWString(), item->IsComplete());
  }

  // ---- questions for permission: no, except what the plan needs, and nobody is asked ----

  bool OnRequestMediaAccessPermission(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame>, const CefString& origin, uint32_t asked, CefRefPtr<CefMediaAccessCallback> callback) override {
    static_assert(CEF_MEDIA_PERMISSION_DEVICE_AUDIO_CAPTURE == 1 && CEF_MEDIA_PERMISSION_DEVICE_VIDEO_CAPTURE == 2 &&
                  CEF_MEDIA_PERMISSION_DESKTOP_AUDIO_CAPTURE == 4 && CEF_MEDIA_PERMISSION_DESKTOP_VIDEO_CAPTURE == 8);
    auto may = MayCapture(App::Get()->config(), origin.ToString(), asked);
    // Never "yes" from us for a screen: that would share all of it without a pick. The engine goes on to its picker.
    if (may == Capture::kPick) return false;
    if (may == Capture::kGive) callback->Continue(asked);
    else { Log("permission: camera, microphone or screen refused, " + std::to_string(asked)); callback->Cancel(); }
    return true;
  }
  bool OnShowPermissionPrompt(CefRefPtr<CefBrowser>, uint64_t, const CefString& origin, uint32_t asked, CefRefPtr<CefPermissionPromptCallback> callback) override {
    auto from = ParseAddress(origin.ToString());
    auto& config = App::Get()->config();
    bool ours = from && std::find(config.sites.begin(), config.sites.end(), from->Origin()) != config.sites.end();
    bool desk = ours && from->Origin() == config.DeskOrigin();
    // Copy and paste, several files after one click, and the Desk's and Chat's ways to the node on this PC.
    uint32_t allowed = (ours ? CEF_PERMISSION_TYPE_CLIPBOARD | CEF_PERMISSION_TYPE_MULTIPLE_DOWNLOADS : 0) |
                       (desk || IsChat(config, origin.ToString()) ? CEF_PERMISSION_TYPE_LOOPBACK_NETWORK : 0);
    bool yes = asked && !(asked & ~allowed);
    if (!yes) Log("permission: refused, " + std::to_string(asked));
    callback->Continue(yes ? CEF_PERMISSION_RESULT_ACCEPT : CEF_PERMISSION_RESULT_DENY);
    return true;
  }

  // ---- what our bridge says: only from the top page of the right place ----

  bool OnProcessMessageReceived(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame> frame, CefProcessId from, CefRefPtr<CefProcessMessage> message) override {
    if (from == PID_RENDERER && message->GetName() == "wc-calls") {
      // Only a page with Chat's own origin asks, whatever its address says now (blob:, about:blank): a sign-out has to find it.
      view_->chats.insert(frame->GetIdentifier().ToString());
      App::Get()->GiveCalls(*view_, frame);
      return true;
    }
    if (from != PID_RENDERER || message->GetName() != "wc") return false;
    auto address = ParseAddress(frame->GetURL().ToString());
    std::string place = view_->role == View::kDesk ? App::Get()->config().DeskOrigin() : kPagesOrigin;
    auto args = message->GetArgumentList();
    if (!frame->IsValid() || !frame->IsMain() || place.empty() || !address || address->Origin() != place || args->GetSize() != 2 ||
        args->GetType(0) != VTYPE_STRING || args->GetType(1) != VTYPE_STRING) {
      Log("bridge: refused, not from its page");
      return true;
    }
    App::Get()->Said(*view_, args->GetString(0).ToString(), args->GetString(1).ToString());
    return true;
  }

 private:
  void NewWindow(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame, const std::string& address, bool click) {
    if (view_->role == View::kDesk) OnWindowThread([=] { if (App::Get()) App::Get()->NewWindow(browser, frame, address, click); });
  }

  static bool MayKeep(const std::string& address) {
    if (MayDownload(App::Get()->config(), address)) return true;
    Log("download: blocked, " + Kind(App::Get()->config(), address));
    OnWindowThread([] { if (App::Get()) App::Get()->DownloadBlocked(); });
    return false;
  }

  std::shared_ptr<View> view_;
  std::set<uint32_t> ended_;
  int taken_ = 0;        // the key we gave the page ourselves: its character is not the page's
  IMPLEMENT_REFCOUNTING(Client);
};

// ---- our own pages ---------------------------------------------------------------------------------------------------

class PageFile : public CefResourceHandler {
 public:
  PageFile(std::optional<std::string> data, std::string type) : data_(std::move(data)), type_(std::move(type)) {}
  bool Open(CefRefPtr<CefRequest>, bool& handle, CefRefPtr<CefCallback>) override { handle = true; return true; }
  void GetResponseHeaders(CefRefPtr<CefResponse> r, int64_t& length, CefString&) override {
    r->SetStatus(data_ ? 200 : 404);
    r->SetMimeType(data_ ? type_ : "text/plain");
    r->SetCharset("utf-8");
    r->SetHeaderByName("X-Content-Type-Options", "nosniff", true);
    r->SetHeaderByName("Cache-Control", "no-store", true);
    r->SetHeaderByName("Cross-Origin-Resource-Policy", "same-origin", true);
    length = data_ ? int64_t(data_->size()) : 0;
  }
  bool Read(void* out, int most, int& read, CefRefPtr<CefResourceReadCallback>) override {
    read = data_ ? int(std::min(size_t(most), data_->size() - at_)) : 0;
    if (read) memcpy(out, data_->data() + at_, read);
    at_ += read;
    return read > 0;
  }
  void Cancel() override {}

 private:
  std::optional<std::string> data_;
  std::string type_;
  size_t at_ = 0;
  IMPLEMENT_REFCOUNTING(PageFile);
};

class PageFiles : public CefSchemeHandlerFactory {
 public:
  explicit PageFiles(std::wstring folder) : folder_(std::move(folder)) {}
  CefRefPtr<CefResourceHandler> Create(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame>, const CefString&, CefRefPtr<CefRequest> request) override {
    auto address = ParseAddress(request->GetURL().ToString());
    std::string file = address ? address->path.substr(1) : "", type = PageFileType(file);
    return new PageFile(type.empty() || request->GetMethod() != "GET" ? std::nullopt : ReadWhole(folder_ + L"\\" + Wide(file), 4 << 20), type);
  }

 private:
  std::wstring folder_;
  IMPLEMENT_REFCOUNTING(PageFiles);
};

void Prefer(CefRefPtr<CefPreferenceManager> where, const char* name, CefRefPtr<CefValue> value) {
  CefString error;
  if (where->HasPreference(name) && !where->SetPreference(name, value, error)) Log(std::string("engine: setting refused, ") + name);
}
CefRefPtr<CefValue> Flag(bool v) { auto out = CefValue::Create(); out->SetBool(v); return out; }
CefRefPtr<CefValue> Number(int v) { auto out = CefValue::Create(); out->SetInt(v); return out; }

}  // namespace

CefRefPtr<CefClient> NewClient(std::shared_ptr<View> view) { return new Client(std::move(view)); }

void OnWindowThread(std::function<void()> act, int wait_ms) {
  CefRefPtr<CefTask> task = new Act(std::move(act));
  if (wait_ms) CefPostDelayedTask(TID_UI, task, wait_ms); else CefPostTask(TID_UI, task);
}

void SetPreferences(const Config& config) {
  auto context = CefRequestContext::GetGlobalContext();
  for (const char* off : {"credentials_enable_service", "autofill.profile_enabled", "autofill.credit_card_enabled", "translate.enabled", "search.suggest_enabled",
                          "alternate_error_pages.enabled", "spellcheck.use_spelling_service", "safebrowsing.enabled", "signin.allowed", "download.prompt_for_download", "download_bubble.partial_view_enabled"})
    Prefer(context, off, Flag(false));
  Prefer(context, "net.network_prediction_options", Number(2));     // nothing is fetched before it is asked for
  Prefer(CefPreferenceManager::GetGlobalPreferenceManager(), "devtools.remote_debugging.user-enabled", Flag(false));
  // Keyboard Lock would take Windows' own keys while a page is full screen: never.
  context->SetContentSetting("", "", CEF_CONTENT_SETTING_TYPE_KEYBOARD_LOCK, CEF_CONTENT_SETTING_VALUE_BLOCK);
  for (auto type : {CEF_CONTENT_SETTING_TYPE_GEOLOCATION, CEF_CONTENT_SETTING_TYPE_NOTIFICATIONS, CEF_CONTENT_SETTING_TYPE_MEDIASTREAM_MIC, CEF_CONTENT_SETTING_TYPE_MEDIASTREAM_CAMERA})
    context->SetContentSetting("", "", type, CEF_CONTENT_SETTING_VALUE_BLOCK);
  if (auto desk = config.DeskOrigin(); !desk.empty())
    context->SetContentSetting(desk, desk, CEF_CONTENT_SETTING_TYPE_LOOPBACK_NETWORK, CEF_CONTENT_SETTING_VALUE_ALLOW);
  // Nothing for Chat here: for a frame the engine looks these up under the page around it. OnRequestMediaAccessPermission
  // gives the camera and the microphone; it knows the frame that asks.
}

void SetProxyScript(const std::string& script_address) {
  auto context = CefRequestContext::GetGlobalContext();
  auto proxy = CefDictionaryValue::Create();
  proxy->SetString("mode", "pac_script");
  proxy->SetString("pac_url", script_address);
  proxy->SetBool("pac_mandatory", true);
  auto value = CefValue::Create();
  value->SetDictionary(proxy);
  Prefer(context, "proxy", value);
  // Never without a callback: CEF 158.0.7 crashed on a missing one.
  context->ClearHttpAuthCredentials(new Done);
  context->CloseAllConnections(new Done);
}

void RegisterPages(const std::wstring& folder) { CefRegisterSchemeHandlerFactory("https", "wc.invalid", new PageFiles(folder)); }

void FlushSignIn() { if (auto cookies = CefCookieManager::GetGlobalManager(new Done)) cookies->FlushStore(new Done); }

}  // namespace wc
