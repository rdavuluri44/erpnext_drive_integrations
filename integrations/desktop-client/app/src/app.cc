#include "app.h"

#include <commctrl.h>
#include <shellapi.h>
#include <shlobj.h>

#include <algorithm>
#include <ctime>
#include <thread>
#include <utility>

#include "include/cef_app.h"
#include "resource.h"

namespace wc {
namespace {

App* g_app = nullptr;
constexpr wchar_t kMainClass[] = L"wc-window", kViewClass[] = L"wc-view";
constexpr UINT kTrayId = 1, kCloseId = 10, kOpenItem = 100, kQuitItem = 101;
constexpr int kStrip = 22, kStripButton = 46, kBarHeight = 44, kNoteSeconds = 20;
constexpr uint64_t kMinute = 60 * 1000;

uint64_t PauseWaitSeconds() {
#ifdef WC_FAKE_MEDIA
  // Only in the build machine's own copy (wc-fake-media.dll), which no package gets.
  wchar_t seconds[8] = L"";
  if (GetEnvironmentVariableW(L"WC_PAUSE_WAIT", seconds, 8)) return _wtoi(seconds);
#endif
  return kPauseWaitSeconds;
}

int Scaled(HWND w, int logical) { return MulDiv(logical, GetDpiForWindow(w), 96); }
RECT MonitorRect(HMONITOR m) {
  MONITORINFO i{sizeof i};
  GetMonitorInfoW(m, &i);
  return i.rcMonitor;
}

}  // namespace

App* App::Get() { return g_app; }

App::App(HINSTANCE instance, std::optional<Config> config, std::wstring root, std::string version, bool put_away)
    : instance_(instance), configured_(config.has_value()), config_(config.value_or(Config())), root_(std::move(root)), version_(std::move(version)) {
  g_app = this;
  MakeWindow(put_away);
}

// ---- the window ------------------------------------------------------------------------------------------------------

void App::MakeWindow(bool put_away) {
  taskbar_created_ = RegisterWindowMessageW(L"TaskbarCreated");
  icon_ = LoadIconW(instance_, MAKEINTRESOURCEW(IDI_WC));
  small_icon_ = static_cast<HICON>(LoadImageW(instance_, MAKEINTRESOURCEW(IDI_WC), IMAGE_ICON, GetSystemMetrics(SM_CXSMICON), GetSystemMetrics(SM_CYSMICON), 0));
  WNDCLASSEXW c{sizeof c};
  c.hInstance = instance_;
  c.hCursor = LoadCursorW(nullptr, IDC_ARROW);
  c.hIcon = icon_;
  c.hIconSm = small_icon_;
  c.hbrBackground = static_cast<HBRUSH>(GetStockObject(WHITE_BRUSH));
  c.lpfnWndProc = MainProc;
  c.lpszClassName = kMainClass;
  RegisterClassExW(&c);
  c.lpfnWndProc = ViewProc;
  c.lpszClassName = kViewClass;
  RegisterClassExW(&c);

  POINT at{};
  GetCursorPos(&at);
  RECT r = MonitorRect(MonitorFromPoint(at, MONITOR_DEFAULTTOPRIMARY));
  // The taskbar's click can minimise it although it has no border.
  window_ = CreateWindowExW(WS_EX_APPWINDOW, kMainClass, Wide(config_.name).c_str(), WS_POPUP | WS_CLIPCHILDREN | WS_MINIMIZEBOX | WS_SYSMENU, r.left, r.top,
                            r.right - r.left, r.bottom - r.top, nullptr, nullptr, instance_, nullptr);
  HMENU menu = GetSystemMenu(window_, FALSE);
  for (UINT id : {SC_MOVE, SC_SIZE, SC_MAXIMIZE}) DeleteMenu(menu, id, MF_BYCOMMAND);
  // Its text is what a screen reader says; we draw an x. Not BS_OWNERDRAW: Windows tells screen readers that is no button.
  close_ = CreateWindowExW(0, L"BUTTON", L"Close", WS_CHILD | WS_VISIBLE | BS_PUSHBUTTON, 0, 0, 10, 10, window_, reinterpret_cast<HMENU>(UINT_PTR(kCloseId)), instance_, nullptr);
  SetWindowSubclass(close_, OtherProc, 1, 0);
  Layout();
  ShowWindow(window_, put_away ? SW_SHOWMINNOACTIVE : SW_SHOWNORMAL);
  if (!put_away) SetForegroundWindow(window_);
  SetTimer(window_, 1, 1000, nullptr);
}

void App::FitMonitor(HMONITOR monitor) {
  if (IsIconic(window_)) return;
  RECT r = MonitorRect(monitor), now;
  GetWindowRect(window_, &now);
  if (!EqualRect(&r, &now)) SetWindowPos(window_, nullptr, r.left, r.top, r.right - r.left, r.bottom - r.top, SWP_NOZORDER | SWP_NOACTIVATE);
}

void App::Layout() {
  RECT r;
  GetClientRect(window_, &r);
  if (r.bottom <= 0 || IsIconic(window_)) return;
  int strip = Scaled(window_, kStrip), button = Scaled(window_, kStripButton), top = strip;
  SetWindowPos(close_, nullptr, r.right - button, 0, button, strip, SWP_NOZORDER | SWP_NOACTIVATE);
  if (bar_ && !bar_->page.empty()) {
    int height = Scaled(window_, kBarHeight);
    POINT at{0, top};
    ClientToScreen(window_, &at);
    SetWindowPos(bar_->host, nullptr, at.x, at.y, r.right, height, SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER);
    top += height;
  }
  int bottom = r.bottom;
  if (note_ && !note_->page.empty()) {
    bottom -= Scaled(window_, kBarHeight);
    SetWindowPos(note_->host, nullptr, 0, bottom, r.right, r.bottom - bottom, SWP_NOZORDER | SWP_NOACTIVATE);
  }
  for (auto& v : {desk_, page_}) if (v) SetWindowPos(v->host, nullptr, 0, top, r.right, bottom - top, SWP_NOZORDER | SWP_NOACTIVATE);
}

void App::DrawClose(HDC dc, const RECT& r, bool pressed, bool hot) {
  HBRUSH brush = CreateSolidBrush(pressed ? RGB(200, 200, 200) : hot ? RGB(215, 215, 215) : RGB(240, 240, 240));
  FillRect(dc, &r, brush);
  DeleteObject(brush);
  int size = (r.bottom - r.top) * 2 / 5, x = (r.right + r.left - size) / 2, y = (r.bottom + r.top - size) / 2;
  HPEN pen = CreatePen(PS_SOLID, std::max(1, size / 7), RGB(40, 40, 40));
  auto old = SelectObject(dc, pen);
  MoveToEx(dc, x, y, nullptr);
  LineTo(dc, x + size + 1, y + size + 1);
  MoveToEx(dc, x + size, y, nullptr);
  LineTo(dc, x - 1, y + size + 1);
  SelectObject(dc, old);
  DeleteObject(pen);
}

void App::Focus() {
  auto& v = page_ && !page_->page.empty() ? page_ : desk_;
  if (v && v->browser) v->browser->GetHost()->SetFocus(true);
}

LRESULT CALLBACK App::MainProc(HWND h, UINT m, WPARAM w, LPARAM l) {
  if (!g_app || !g_app->window_ || g_app->window_ != h) return DefWindowProcW(h, m, w, l);
  return g_app->OnMain(m, w, l);
}

LRESULT CALLBACK App::OtherProc(HWND h, UINT m, WPARAM w, LPARAM l, UINT_PTR, DWORD_PTR ours) {
  if (m == WM_NCDESTROY) RemoveWindowSubclass(h, OtherProc, 1);
  else if (g_app && g_app->TookKey(h, m, w, l, ours)) return 0;
  return DefSubclassProc(h, m, w, l);
}

bool App::TookKey(HWND window, UINT m, WPARAM w, LPARAM l, bool ours) {
  if (m == WM_SYSCOMMAND) return (w & 0xFFF0) == SC_KEYMENU;      // the window's menu
  if (m == WM_SYSCHAR) return w == VK_SPACE;
  if ((m == WM_KEYUP || m == WM_SYSKEYUP) && taken_.erase(w)) return true;
  bool holds = ours && hold_.Holds(GetTickCount64());
  if (holds && m >= WM_CHAR && m <= WM_DEADCHAR) { if (m == WM_CHAR) hold_.Type(wchar_t(w)); return true; }
  if (m != WM_KEYDOWN && m != WM_SYSKEYDOWN) return false;
  Key key{int(w), GetKeyState(VK_CONTROL) < 0, GetKeyState(VK_MENU) < 0, GetKeyState(VK_SHIFT) < 0, int(l >> 16 & 0xFF)};
  auto action = Route(key);
  if (action != KeyAction::kDesk && action != KeyAction::kNothing && (!holds || KeyHold::Passes(key.code))) { taken_.erase(w); return false; }
  taken_.insert(w);
  MSG sign;      // Windows has already put the key's character in line, or two for one key
  while (PeekMessageW(&sign, window, WM_CHAR, WM_DEADCHAR, PM_REMOVE)) if (holds && sign.message == WM_CHAR) hold_.Type(wchar_t(sign.wParam));
  PeekMessageW(&sign, window, WM_SYSCHAR, WM_SYSDEADCHAR, PM_REMOVE);
  // Held down it goes on through the apps or tabs; the command box and Home come once.
  if (auto word = DeskWord(key); action == KeyAction::kDesk && ours && (!(l & (1 << 30)) || (word != "commands" && word != "home"))) DeskKey(key);
  return true;
}

LRESULT App::OnMain(UINT m, WPARAM w, LPARAM l) {
  if (TookKey(window_, m, w, l, false)) return 0;
  if (m == taskbar_created_ && m) { tray_ = false; Tray(away_); return 0; }
  switch (m) {
    case WM_COMMAND:
      if (LOWORD(w) == kCloseId) PutAway();
      return 0;
    case WM_CLOSE: PutAway(); return 0;
    case WM_SIZE:
      if (w != SIZE_MINIMIZED) { FitMonitor(MonitorFromWindow(window_, MONITOR_DEFAULTTONEAREST)); Layout(); }
      AwayChanged(w == SIZE_MINIMIZED);
      return 0;
    case WM_MOVE: Layout(); return 0;      // the bar is a window of its own
    case WM_DISPLAYCHANGE:
    case WM_DPICHANGED: FitMonitor(MonitorFromWindow(window_, MONITOR_DEFAULTTONEAREST)); Layout(); return 0;
    case WM_ACTIVATE:
      // Another window of the engine's takes the keyboard: our keys do nothing there.
      if (HWND other = reinterpret_cast<HWND>(l); LOWORD(w) == WA_INACTIVE && other && GetWindowThreadProcessId(other, nullptr) == GetCurrentThreadId()) {
        wchar_t kind[20]{};
        GetClassNameW(other, kind, ARRAYSIZE(kind));
        if (std::wstring_view(kind).starts_with(L"Chrome_WidgetWin")) SetWindowSubclass(other, OtherProc, 1, 0);
      }
      break;
    case WM_SETFOCUS: Focus(); return 0;
    // Asked on our own thread only by the engine's picker for screens and windows, which leaves windows without a title
    // out. Ours has to be left out: the picker's second thread takes its picture through this thread, and at "Share" this
    // one waits for that one to end, so both could wait for ever. Everybody else asks from elsewhere and gets the title.
    case WM_GETTEXTLENGTH:
      if (!InSendMessage()) return 0;
      break;
    case WM_NOTIFY: {
      auto n = reinterpret_cast<NMCUSTOMDRAW*>(l);
      if (n->hdr.hwndFrom != close_ || n->hdr.code != NM_CUSTOMDRAW || n->dwDrawStage != CDDS_PREPAINT) break;
      DrawClose(n->hdc, n->rc, n->uItemState & CDIS_SELECTED, n->uItemState & CDIS_HOT);
      return CDRF_SKIPDEFAULT;
    }
    case WM_TIMER: Tick(); return 0;
    case kShowMessage: Bring(); return 0;
    case kTrayMessage:
      switch (LOWORD(l)) {
        case WM_LBUTTONUP: case NIN_KEYSELECT: Bring(); break;
        case NIN_BALLOONUSERCLICK: {
          auto kind = notice_kind_;
          Bring();
          if (!kind.empty()) OpenNotice(kind);
          break;
        }
        case WM_CONTEXTMENU: TrayMenu(); break;
      }
      return 0;
    case WM_QUERYENDSESSION: return TRUE;
    case WM_ENDSESSION:
      if (w) { Log("window: Windows ends the session"); End(); }
      return 0;
  }
  return DefWindowProcW(window_, m, w, l);
}

LRESULT CALLBACK App::ViewProc(HWND h, UINT m, WPARAM w, LPARAM l) {
  View* v = nullptr;
  if (g_app) for (auto& x : g_app->all_) if (x->host == h) v = x.get();
  if (v) switch (m) {
    case WM_SIZE:
      if (v->browser && w != SIZE_MINIMIZED) SetWindowPos(v->browser->GetHost()->GetWindowHandle(), nullptr, 0, 0, LOWORD(l), HIWORD(l), SWP_NOZORDER | SWP_NOACTIVATE);
      return 0;
    case WM_SETFOCUS:
      if (v->browser) v->browser->GetHost()->SetFocus(true);
      return 0;
    case WM_PARENTNOTIFY:   // Windows tells of every click in the engine's windows inside ours
      if (v->role == View::kDesk)
        for (int click : {WM_LBUTTONDOWN, WM_MBUTTONDOWN, WM_RBUTTONDOWN, WM_XBUTTONDOWN, WM_POINTERDOWN}) if (LOWORD(w) == click) g_app->Act();
      break;
    case WM_CLOSE:
      if (v->above) g_app->PutAway();
      return 0;
  }
  return DefWindowProcW(h, m, w, l);
}

void App::PutAway() { if (!ending_) ShowWindow(window_, SW_MINIMIZE); }

void App::Bring() {
  if (ending_) return;
  if (IsIconic(window_)) ShowWindow(window_, SW_RESTORE);
  FitMonitor(MonitorFromWindow(window_, MONITOR_DEFAULTTONEAREST));
  SetForegroundWindow(window_);
  Focus();
}

void App::AwayChanged(bool away) {
  if (away == away_) { if (!away) Tray(false); return; }
  away_ = away;
  Tray(away);
  if (!away) notice_kind_.clear();
  Log(away ? "window: put away" : "window: in front");
  TellDesk("visible", !away);
  if (node_) node_->Send(Json::Object().Set("t", "window").Set("hwnd", std::to_string(reinterpret_cast<uintptr_t>(window_))).Set("visible", !away));
  bar_said_ = false;       // the node starts anew at each of these
  if (away) return;
  ForgetAway();
  QuestionShown();
  OnWindowThread([] {
    if (!g_app || g_app->ending_) return;
    // Windows brings the bar back with us, also when the viewing ended meanwhile.
    if (g_app->bar_ && g_app->bar_->page.empty()) ShowWindow(g_app->bar_->host, SW_HIDE);
    g_app->Refresh();
    g_app->Focus();
  });
}

bool App::InFront() const {
  HWND front = GetForegroundWindow();
  return front && (front == window_ || (bar_ && front == bar_->host));
}

// The node sends no picture before it knows that the person sees the bar, and ends the view when the bar goes. While the
// window is put away there is nothing to say: the node shows nothing then, and wants to hear it again afterwards.
void App::SayBar() {
  if (on_id_.empty() || away_ || !node_) return;
  bool shown = bar_ && bar_->host && bar_->ready && bar_->page == "support-bar" && IsWindowVisible(bar_->host) && !IsIconic(window_);
  if (shown == bar_said_) return;
  bar_said_ = shown;
  node_->Send(Json::Object().Set("t", "support_bar").Set("id", on_id_).Set("shown", shown));
}

// Again and again while support is viewing: any window of ours may come up over the bar (one a page opened, the engine's
// own), and none may hide it. Windows of other programs stay where they are.
void App::KeepBarAbove() {
  if (!ending_) SayBar();
  if (ending_ || !bar_ || bar_->page.empty()) { bar_kept_ = false; return; }
  OnWindowThread([] { if (g_app) g_app->KeepBarAbove(); }, 200);
  if (away_ || !bar_->host) return;
  struct Look { HWND bar, first, before; bool above; } look{bar_->host, nullptr, nullptr, false};
  EnumWindows([](HWND h, LPARAM l) -> BOOL {
    auto& k = *reinterpret_cast<Look*>(l);
    if (h == k.bar) { k.above = true; return TRUE; }
    DWORD process = 0;
    GetWindowThreadProcessId(h, &process);
    if (process == GetCurrentProcessId() && IsWindowVisible(h) && !IsIconic(h)) { k.first = h; return FALSE; }
    k.before = h;
    return TRUE;
  }, reinterpret_cast<LPARAM>(&look));
  if (!look.first) return;
  auto topmost = [](HWND h) { return h && (GetWindowLongPtrW(h, GWL_EXSTYLE) & WS_EX_TOPMOST); };
  auto put = [&](HWND after) { SetWindowPos(look.bar, after, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER); };
  if (topmost(look.first)) {      // a video in its own small window, for one
    if (!look.above) put(HWND_TOPMOST);
    return;
  }
  if (topmost(look.bar)) put(HWND_NOTOPMOST);
  else if (look.above) return;
  put(look.before && !topmost(look.before) ? look.before : HWND_TOP);
}

// The question came up, changed or came out from behind something: both sides count its second from here.
void App::QuestionShown() {
  if (!question_.open() || !page_ || page_->page != "support-ask" || !page_->ready) return;
  question_.Shown(GetTickCount64());
  Tell(*page_, "state", page_->state);
}

// ---- the icon beside the clock, and notifications -------------------------------------------------------------------

void App::Tray(bool show) {
  if (show == tray_) return;
  NOTIFYICONDATAW n{sizeof n};
  n.hWnd = window_;
  n.uID = kTrayId;
  if (!show) { Shell_NotifyIconW(NIM_DELETE, &n); tray_ = false; return; }
  n.uFlags = NIF_ICON | NIF_MESSAGE | NIF_TIP | NIF_SHOWTIP;
  n.uCallbackMessage = kTrayMessage;
  n.hIcon = small_icon_;
  lstrcpynW(n.szTip, Wide(config_.name).c_str(), ARRAYSIZE(n.szTip));
  n.uVersion = NOTIFYICON_VERSION_4;
  tray_ = Shell_NotifyIconW(NIM_ADD, &n);     // the taskbar may not be there yet at sign-in: Tick tries again
  if (tray_) Shell_NotifyIconW(NIM_SETVERSION, &n);
}

void App::TrayMenu() {
  HMENU menu = CreatePopupMenu();
  AppendMenuW(menu, MF_STRING, kOpenItem, L"Open");
  AppendMenuW(menu, MF_STRING, kQuitItem, L"Quit");
  SetMenuDefaultItem(menu, kOpenItem, FALSE);
  POINT at;
  GetCursorPos(&at);
  // Windows closes the menu at a click elsewhere only when our window is the front one. It stays minimised.
  SetForegroundWindow(window_);
  int chosen = TrackPopupMenuEx(menu, TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON, at.x, at.y, window_, nullptr);
  PostMessageW(window_, WM_NULL, 0, 0);
  DestroyMenu(menu);
  if (chosen == kOpenItem) Bring();
  if (chosen == kQuitItem) Quit(true, false);
}

void App::TakeNotice() {
  NOTIFYICONDATAW n{sizeof n};
  n.hWnd = window_;
  n.uID = kTrayId;
  n.uFlags = NIF_INFO;      // without a text: Windows takes ours away
  Shell_NotifyIconW(NIM_MODIFY, &n);
  notice_kind_.clear();
}

void App::Notice(const std::string& kind) {
  auto text = NoticeText(kind);
  if (!text || !tray_) return;
  notice_kind_ = kind;
  NOTIFYICONDATAW n{sizeof n};
  n.hWnd = window_;
  n.uID = kTrayId;
  n.uFlags = NIF_INFO;
  n.dwInfoFlags = NIIF_NONE | NIIF_RESPECT_QUIET_TIME;
  lstrcpynW(n.szInfo, text, ARRAYSIZE(n.szInfo));
  Log(Shell_NotifyIconW(NIM_MODIFY, &n) ? "notice: " + kind : "notice: Windows did not take it");
}

// The window may have left the Desk meanwhile, for the page after a sign-in that ended: nobody hears us there, so the Desk
// is loaded again, which leads to the sign-in.
void App::OpenNotice(const std::string& kind) {
  if (Stopped() || !desk_ || !desk_->browser) return;
  auto a = ParseAddress(desk_->browser->GetMainFrame()->GetURL().ToString());
  if (a && a->Origin() == config_.DeskOrigin()) { TellDesk("open", kind); return; }
  Log("notice: the window had left the Desk");
  desk_loaded_ = desk_trying_ = false;
  retry_at_ = 0;
  Tick();      // loads it now, or as soon as there is a connection
  Refresh();
}

// ---- views -----------------------------------------------------------------------------------------------------------

std::shared_ptr<View> App::MakeView(View::Role role, bool above) {
  auto v = std::make_shared<View>();
  v->role = role;
  v->above = above;
  // Before the window exists, so that its first messages find it.
  all_.push_back(v);
  v->host = CreateWindowExW(above ? WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE : 0, kViewClass, L"", (above ? WS_POPUP : WS_CHILD) | WS_CLIPCHILDREN | WS_CLIPSIBLINGS,
                            0, 0, 10, 10, window_, nullptr, instance_, nullptr);
  return v;
}

void App::Browse(View& view, const std::string& address) {
  if (view.browser) { view.browser->GetMainFrame()->LoadURL(address); return; }
  if (view.asked) { view.next = address; return; }
  view.asked = true;
  std::shared_ptr<View> shared;
  for (auto& v : all_) if (v.get() == &view) shared = v;
  RECT r;
  GetClientRect(view.host, &r);
  CefWindowInfo info;
  info.SetAsChild(view.host, CefRect(0, 0, r.right, r.bottom));
  info.runtime_style = CEF_RUNTIME_STYLE_CHROME;
  info.ex_style = WS_EX_NOACTIVATE;     // it would take the keyboard, even while we are put away; Created gives it when it is due
  CefBrowserSettings settings;
  settings.chrome_status_bubble = STATE_DISABLED;
  auto extra = CefDictionaryValue::Create();
  extra->SetString("role", view.role == View::kDesk ? "desk" : "page");
  extra->SetString("origin", view.role == View::kDesk ? config_.DeskOrigin() : kPagesOrigin);
  extra->SetString("version", "v" + version_);
  if (view.role == View::kDesk) {
    extra->SetString("desk", config_.desk);
    extra->SetString("sign_in", config_.sign_in_site);
    auto sites = CefListValue::Create();
    for (size_t i = 0; i < config_.sites.size(); i++) sites->SetString(i, config_.sites[i]);
    extra->SetList("sites", sites);
    if (!config_.chat_site.empty()) extra->SetString("chat", config_.chat_site);
  }
  if (!CefBrowserHost::CreateBrowser(info, NewClient(shared), address, settings, extra, nullptr)) Log("engine: a page area was not made");
}

void App::Created(View& view) {
  RECT r;
  GetClientRect(view.host, &r);
  HWND engine = view.browser->GetHost()->GetWindowHandle();
  SetWindowPos(engine, nullptr, 0, 0, r.right, r.bottom, SWP_NOZORDER | SWP_NOACTIVATE);
  SetWindowSubclass(engine, OtherProc, 1, 1);
  if (ending_) { view.browser->GetHost()->CloseBrowser(true); return; }
  if (auto next = std::exchange(view.next, ""); !next.empty()) view.browser->GetMainFrame()->LoadURL(next);
  if (InFront()) Focus();
}

void App::Closed(View& view) {
  std::shared_ptr<View> keep;
  for (auto& v : all_) if (v.get() == &view) keep = v;
  if (!keep) return;
  keep->browser = nullptr;
  HWND host = std::exchange(keep->host, nullptr);
  std::erase(all_, keep);
  // Never now: the engine is still closing the tab and uses its own window, inside ours, once more.
  if (host) OnWindowThread([host] { if (IsWindow(host)) DestroyWindow(host); });
  bool was_desk = keep == desk_;
  if (was_desk) desk_ = nullptr;
  if (keep == page_) page_ = nullptr;
  if (keep == bar_) bar_ = nullptr;
  if (keep == note_) note_ = nullptr;
  if (ending_) {
    if (all_.empty()) OnWindowThread([] { OnWindowThread([] { CefQuitMessageLoop(); }); });   // after the windows, and what the engine put in line
    return;
  }
  if (was_desk) { desk_loaded_ = desk_trying_ = false; retry_at_ = GetTickCount64() + 1000; }
  Layout();
  Refresh();
}

bool App::MayTakeKeyboard(View& view, bool by_itself) {
  if (ending_ || away_) return false;
  return !by_itself || (InFront() && view.role != View::kBar);
}

void App::Title(View& view, const std::wstring& title) {
  if (view.role == View::kDesk) SetWindowTextW(window_, title.c_str());
}

bool App::DeskInFront() const {
  return desk_ && desk_->browser && !(page_ && !page_->page.empty());
}

bool App::DeskRuns() const {
  if (Stopped() || !desk_ || !desk_->browser || !desk_->ready || left_desk_) return false;
  auto a = ParseAddress(desk_->browser->GetMainFrame()->GetURL().ToString());
  return a && a->Origin() == config_.DeskOrigin();
}

// ---- what is in front -----------------------------------------------------------------------------------------------

void App::EngineReady() {
  if (!configured_) { Refresh(); return; }
  if (config_.HasNode()) { UseProxy(0, ""); StartNode(); }
  Refresh();
  Tick();
}

void App::LoadDesk() {
  desk_trying_ = true;
  desk_failed_ = sign_in_failed_ = false;
  retry_at_ = 0;
  if (!desk_) {
    desk_ = MakeView(View::kDesk);
    ShowWindow(desk_->host, SW_SHOWNA);
    Layout();
  }
  Browse(*desk_, config_.desk);
}

std::string App::PageNow(Json& s) {
  if (!configured_) return "not-set-up";
  if (paused_) { s.Set("product", config_.name); return "paused"; }
  if (too_old_) { s.Set("code", update_state_); return "too-old"; }
  if (asking_) {
    s.Set("items", Json::Strings(unsaved_));
    if (for_pause_) {
      tm at{};
      char clock[8]{};
      localtime_s(&at, &pause_at_);
      strftime(clock, sizeof clock, "%H:%M", &at);
      s.Set("until", std::string(clock)).Set("product", config_.name);
    }
    return "unsaved";
  }
  if (question_.open()) { s.Set("name", question_.name()).Set("id", question_.id()); return "support-ask"; }
  if (needs_approval_) { s.Set("code", approval_code_); return "approval"; }
  bool lost = desk_failed_ || (lost_at_ && GetTickCount64() - lost_at_ > 5000);
  if (lost && desk_ever_) {
    offline_.Check(GetTickCount64(), config_.offline_hours);
    s.Set("items", offline_.Items());
    return "offline";
  }
  if (!desk_loaded_) return "start";
  if (sign_in_failed_) return "signin-failed";
  if (sign_in_ && (bluetooth_ == Bluetooth::kOff || bluetooth_ == Bluetooth::kNone)) {
    s.Set("code", bluetooth_ == Bluetooth::kOff ? "off" : "none");
    return "no-bluetooth";
  }
  return "";
}

void App::Refresh() {
  if (ending_) return;
  Json state = Json::Object();
  auto page = PageNow(state);
  if (page.empty()) {
    HidePage(page_);
  } else {
    ShowPage(page_, View::kPage, page, state);
  }
  if (on_id_.empty()) {
    HidePage(bar_);
  } else {
    ShowPage(bar_, View::kBar, "support-bar", Json::Object().Set("name", on_name_), true);
    if (!std::exchange(bar_kept_, true)) KeepBarAbove();
  }
  if (!note_left_) {
    HidePage(note_);
  } else {
    ShowPage(note_, View::kBar, "download", Json::Object().Set("code", note_code_));
  }
}

// Hidden and emptied, never closed: when an area inside our window closes, the engine sends "close" to the whole window.
void App::HidePage(std::shared_ptr<View>& slot) {
  if (!slot || slot->page.empty()) return;
  bool front = InFront();
  ShowWindow(slot->host, SW_HIDE);
  slot->page.clear();
  slot->state.clear();     // the last copy does not stay in a page nobody sees
  slot->ready = false;
  Browse(*slot, "about:blank");
  Layout();
  if (front && slot->above) SetForegroundWindow(window_);
  if (front) Focus();
}

void App::ShowPage(std::shared_ptr<View>& slot, View::Role role, const std::string& page, const Json& more, bool above) {
  Json state = Json::Object();
  state.Set("page", page);
  for (auto& [name, value] : more.object) state.Set(name, value);
  auto text = state.Write();
  if (!slot) slot = MakeView(role, above);
  if (slot->page != page) {
    Log("page: " + page);
    slot->page = page;
    slot->state = text;
    slot->ready = false;
    Browse(*slot, std::string(kPagesOrigin) + "/" + page + ".html");
  } else if (slot->state != text) {
    slot->state = text;
    if (slot->ready && page != "support-ask") Tell(*slot, "state", text);
    if (page == "support-ask") QuestionShown();
  }
  // The bar would show itself although our window is put away; it comes when we do.
  if (!(above && away_) && !(GetWindowLongPtrW(slot->host, GWL_STYLE) & WS_VISIBLE)) {
    SetWindowPos(slot->host, HWND_TOP, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW);
    Layout();
    if (role == View::kPage && InFront()) Focus();
  }
}

void App::Moved(View& view, const std::string& address) {
  if (view.role != View::kDesk) return;
  auto a = ParseAddress(address);
  bool left = a && (a->Origin() != config_.DeskOrigin() || a->path == "/login" || a->path.starts_with("/login/"));
  bool sign_in = AtSignIn(config_, address), changed = left != left_desk_ || sign_in != sign_in_;
  if (sign_in != sign_in_) {
    bluetooth_ = Bluetooth::kUnknown;
    bluetooth_at_ = 0;
  }
  bool leaves = left && !left_desk_;
  left_desk_ = left;
  sign_in_ = sign_in;
  // A session that ended elsewhere leaves the Desk without a word, or with one that comes too late.
  if (leaves && desk_ever_) SignedOut(false); else if (changed) Refresh();
}

void App::Loaded(View& view, int status, const std::string& address) {
  if (view.role != View::kDesk || !ParseAddress(address)) return;     // about:blank while we are stopped
  // The way in to the server is down: as good as no connection.
  if (status == 407 || status == 502 || status == 503 || status == 504) { LoadFailed(view, -status, ""); return; }
  if (status < 100) return;     // the engine's own error page
  desk_trying_ = false;
  desk_loaded_ = desk_ever_ = true;
  desk_failed_ = false;
  retries_ = 0;
  { std::lock_guard hold(proxy_lock_); proxy_.Accepted(); }
  sign_in_failed_ = SignInFailed(config_, address, status);
  if (sign_in_failed_) Log("page: the sign-in failed, " + std::to_string(status));
  Refresh();
}

void App::LoadFailed(View& view, int code, const std::string& address) {
  Log("page: did not load, " + std::to_string(code) + (address.empty() ? "" : ", " + Kind(config_, address)));
  if (view.role != View::kDesk) return;
  desk_trying_ = desk_loaded_ = false;
  desk_failed_ = true;
  retry_at_ = GetTickCount64() + RestartPause(1 + std::min(retries_++, 3)) * 1000ull;    // 2, 5, 15, then 30 seconds
  Refresh();
}

void App::Ended(View& view) {
  if (view.role != View::kDesk || desk_loaded_) return;
  desk_trying_ = false;
  retry_at_ = GetTickCount64() + 30000;     // unless what came instead loads
}

// Not at the page's hello: a print says it too, from its copy of the page.
void App::Started(View& view) {
  if (view.role != View::kDesk) return;
  unsaved_.clear();
  chats_go_ = false;      // the page before is gone, and every frame in it
  files_.NewPage();
}

void App::PageProcessEnded(View& view) {
  Log("page: its process ended by itself");
  if (view.role == View::kDesk) LoadFailed(view, 0, "");
  else { view.page.clear(); OnWindowThread([] { if (g_app) g_app->Refresh(); }, 1000); }
}

// ---- what the pages say ----------------------------------------------------------------------------------------------

void App::Tell(View& view, const std::string& name, const std::string& json) {
  if (!view.browser) return;
  auto m = CefProcessMessage::Create("wc");
  m->GetArgumentList()->SetString(0, name);
  m->GetArgumentList()->SetString(1, json);
  view.browser->GetMainFrame()->SendProcessMessage(PID_RENDERER, m);
}

void App::TellDesk(const std::string& name, const Json& value) {
  if (!desk_ || !desk_->browser || !desk_->ready) return;
  auto a = ParseAddress(desk_->browser->GetMainFrame()->GetURL().ToString());
  if (a && a->Origin() == config_.DeskOrigin()) Tell(*desk_, name, value.Write());
}

void App::Said(View& view, const std::string& name, const std::string& args) {
  if (ending_) return;
  if (view.role == View::kPage || view.role == View::kBar) {
    auto call = ParsePageCall(view.page, name, args);
    if (call.what == Call::kHello) {
      view.ready = true;
      if (view.page == "support-ask") QuestionShown(); else Tell(view, "state", view.state.empty() ? "{}" : view.state);
      if (view.page == "support-bar") SayBar();
    }
    else if (call.what == Call::kAct) Act(call.text, call.id);
    else Log("bridge: a page's call was refused");
    return;
  }
  if (view.role != View::kDesk) return;
  auto call = ParseDeskCall(name, args);
  switch (call.what) {
    case Call::kHello:
      view.ready = true;
      TellDesk("helper", helper_port_ ? Json::Object().Set("base", "http://127.0.0.1:" + std::to_string(helper_port_)).Set("token", helper_token_) : Json());
      if (!ready_version_.empty()) TellDesk("update", Json::Object().Set("version", ready_version_));
      break;
    case Call::kNotify:
      if (notices_.Tell(call.text, call.count, away_)) Notice(call.text);
      break;
    case Call::kUnsaved: unsaved_ = call.names; if (asking_) Refresh(); break;
    case Call::kKeepOffline: offline_.Keep(std::move(call.inbox), std::move(call.tasks), GetTickCount64()); break;
    case Call::kSignedOut:
      // The one that asks to sign in again is for whoever comes. A session that ended by itself leaves them all: a click leads back.
      if (tray_ && notice_kind_ != "signin") TakeNotice();
      SignedOut(true);
      break;
    case Call::kHeld: {
      auto front = view.browser ? view.browser->GetFocusedFrame() : nullptr;
      auto next = hold_.Said(call.id, call.text, front && front->IsMain(), GetTickCount64());
      if (next == KeyHold::kType) AskHeld(Utf8(hold_.Take()));
      if (next == KeyHold::kAsk) OnWindowThread([id = call.id] { if (g_app && !g_app->ending_ && std::to_string(g_app->hold_.number()) == id) g_app->AskHeld(""); }, 10);
      break;
    }
    case Call::kLock: {
      bool ok = LockWorkStation();
      Log(ok ? "lock: Windows locks" : "lock: Windows said no");
      Tell(view, "locked", Json::Object().Set("ok", ok).Write());
      break;
    }
    case Call::kRestart: if (!ready_version_.empty()) Quit(true, true); break;
    default: Log("bridge: a call was refused");
  }
}

void App::SignedOut(bool page_stays) {
  offline_.Clear();
  notices_.Clear();
  unsaved_.clear();
  question_.Clear();
  // First of all: the node ends the calls and takes no old password any more, however long Chat's old page stays.
  if (auto next = node_ ? node_->SignedOut() : ""; calls_port_) calls_password_ = next;
  EndChats();
  ForgetDownloads(page_stays);
  Refresh();
}

// The next person sees nothing of the one before: what runs stops, and the engine deletes the part that is there. A finished
// file stays in Downloads, which is the Windows user's.
void App::ForgetDownloads(bool page_stays) {
  for (auto& a : new_windows_) files_.Asked(a);
  new_windows_.clear();
  files_.SignedOut(page_stays);
  for (auto& [id, one] : running_) {
    one.dropped = true;
    if (one.stop) one.stop->Cancel();
  }
  note_left_ = 0;
  note_code_.clear();
  note_file_.clear();
}

void App::Act(const std::string& action, const std::string& id) {
  if (action == "sign_in") { desk_loaded_ = false; LoadDesk(); Refresh(); }
  else if (action == "open_file" || action == "show_file") {
    // The page only says which button: the file is the one we saved. Another type than MayOpen's, or without Windows'
    // mark: it is shown, not opened.
    if (note_file_.empty()) return;
    if (action == "open_file" && note_marked_ && MayOpen(note_file_)) OpenFile(note_file_); else ShowInFolder(note_file_);
    note_left_ = 0;
    note_file_.clear();
    Refresh();
  }
  else if (action == "bluetooth_settings") OpenBluetoothSettings();
  else if (action == "update_now" || action == "retry") Update(false);
  else if (action == "close" && paused_) PutAway();      // it goes on looking whether the pause is over
  else if (action == "close") OnWindowThread([] { if (g_app) g_app->End(); });    // not from inside the page's own message
  else if (action == "allow" || action == "decline") {
    bool allow = action == "allow";
    if (!question_.Counts(allow, id, GetTickCount64())) { Log("support: an answer too early or to another question does not count"); return; }
    if (node_) node_->Send(Json::Object().Set("t", "support_answer").Set("id", id).Set("allow", allow));
    question_.Clear();
    Refresh();
  } else if (action == "end_support") {
    if (node_) node_->Send(Json::Object().Set("t", "support_end").Set("id", on_id_));
    on_id_.clear();
    Refresh();
  } else if (action == "keep_working") { asking_ = for_pause_ = false; Refresh(); }
  else if (action == "close_anyway") {
    asking_ = false;
    unsaved_.clear();
    if (std::exchange(for_pause_, false)) OnWindowThread([] { if (g_app) g_app->ReadUpdateFiles(); });
    else Quit(false, then_update_);
  }
}

void App::DeskKey(const Key& key) {
  auto word = DeskWord(key);
  // The page about Bluetooth lies over the sign-in: Home goes back to the start of it.
  if (word == "home" && page_ && page_->page == "no-bluetooth") { LoadDesk(); return; }
  if (!DeskInFront()) return;
  if (!DeskRuns()) { if (word == "home") LoadDesk(); return; }
  if (auto number = hold_.Start(word, GetTickCount64())) TellDesk("hold", Json::Object().Set("n", std::to_string(number)).Set("box", hold_.box()).Set("key", std::string(word)));
  else TellDesk("key", std::string(word));
}

// Asks who has the keyboard now, and gives the box what was typed for it. Its answer says when that is in.
void App::AskHeld(const std::string& text) {
  TellDesk("hold", Json::Object().Set("n", std::to_string(hold_.number())).Set("box", hold_.box()).Set("text", text));
}

// ---- where the pages may go ------------------------------------------------------------------------------------------

bool App::MayGo(const Move& move, const char* what) {
  auto go = Decide(config_, move);
  if (go == Go::kLoad) return true;
  if (go == Go::kBlock) { Log(std::string("site: blocked in a ") + what + ", " + Kind(config_, move.address)); return false; }
  if (!outside_.Take(GetTickCount64())) { Log(std::string("site: a click opens one, not a second in a ") + what + ", " + Kind(config_, move.address)); return false; }
  Log("site: opened outside");
  OpenOutside(move.address);
  return false;
}

void App::NewWindow(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame, const std::string& address, bool click) {
  if (address.empty() || address.starts_with("about:")) { Log("window: a page's own window was refused"); return; }
  if (Leaving() || !MayGo({address, false, click, false}, "new window")) return;
  if (!DeskRuns()) {      // at the sign-in: nothing is open that could be lost
    if (desk_ && desk_->browser) desk_->browser->GetMainFrame()->LoadURL(address);
    return;
  }
  if (auto link = LinkOf(config_, address)) {
    Json to = Json::Object();
    if (!link->site.empty()) to.Set("site", link->site);
    Log("site: a link for the Desk, " + Kind(config_, address));
    if (!link->path.empty()) TellDesk("open-link", to.Set("path", link->path));
    return;
  }
  // Nothing the Desk can show: a file, which goes to Downloads. OnBeforeDownload stops it when a page comes instead.
  new_windows_.insert(address);
  if (!address.starts_with("blob:")) browser->GetHost()->StartDownload(address);
  else if (frame && frame->IsValid())      // only a page of its own origin finds it
    frame->ExecuteJavaScript("{const a=document.createElement('a');a.href=" + Json(address).Write() + ";a.download='';a.click()}", "", 0);
}

// Not the steps of a sign-in, and not a frame inside an app, which may lead from one of our sites to another by itself.
bool App::LinkTaken(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame, const std::string& address, const std::string& source) {
  if (!DeskRuns() || Leaving()) return false;
  if (!frame->IsMain()) {
    auto parent = frame->GetParent();
    if (!parent || !parent->IsMain() || !TakenLink(config_, address, frame->GetURL().ToString())) return false;
  } else if (!TakenLink(config_, address, std::nullopt)) {
    return false;
  } else if (auto link = LinkOf(config_, address); link && link->path.empty()) {
    // The Desk itself: a link of an app's leads nowhere. When the Desk loads itself again the engine names the Desk itself,
    // or where it once came from: nowhere, or the sign-in.
    auto self = LinkOf(config_, source);
    if (source.empty() || Decide(config_, {source}) != Go::kLoad || LeavesDesk(config_, source) || (self && self->site.empty() && self->path.empty())) return false;
  }
  NewWindow(browser, frame, address, true);
  return true;
}

std::wstring App::DownloadPlace(uint32_t id, const std::wstring& suggested) {
  auto path = DownloadTarget(DownloadsFolder(), suggested, [&](const std::wstring& p) { return given_.contains(p) || Exists(p); });
  if (ReachesOut(path)) { Log("download: blocked, a type that reaches out"); DownloadBlocked(); return L""; }
  given_.insert(path);
  running_[id].path = path;
  return path;
}

void App::DownloadRuns(uint32_t id, CefRefPtr<CefDownloadItemCallback> stop) {
  auto one = running_.find(id);
  if (one == running_.end()) return;
  if (one->second.dropped) stop->Cancel();      // it had not said anything yet at the sign-out
  else one->second.stop = stop;
}

void App::DownloadEnded(uint32_t id, const std::wstring& path, bool complete) {
  auto one = running_.extract(id);
  auto file = path.empty() && one ? one.mapped().path : path;
  if (file.empty()) return;
  given_.erase(file);
  if (one && one.mapped().dropped) {
    if (complete) MarkForeign(file);      // it was in just before
    Log(complete ? "download: saved as the person signed out" : "download: stopped at the sign-out");
    return;
  }
  if (ending_) return;
  note_marked_ = complete && MarkForeign(file);
  note_code_ = complete ? "saved" : "failed";
  note_file_ = complete ? file : L"";
  note_left_ = kNoteSeconds;
  Log(!complete ? "download: did not finish" : note_marked_ ? "download: saved" : "download: saved, without Windows' mark");
  Refresh();
}

// Refused for where it comes from, or for its type. The log has said so, without the address.
void App::DownloadBlocked() {
  if (ending_ || files_.closed()) return;
  note_code_ = "blocked";
  note_file_.clear();
  note_left_ = kNoteSeconds;
  Refresh();
}

// ---- calls -----------------------------------------------------------------------------------------------------------

void App::GiveCalls(View& view, CefRefPtr<CefFrame> frame) {
  if (view.role != View::kDesk || !frame->IsValid() || !IsChat(config_, frame->GetURL().ToString())) return;
  view.chats.insert(frame->GetIdentifier().ToString());
  if (chats_go_) return;
  auto m = CefProcessMessage::Create("wc-calls");
  m->GetArgumentList()->SetInt(0, calls_port_);
  m->GetArgumentList()->SetString(1, calls_password_);
  frame->SendProcessMessage(PID_RENDERER, m);
}

// After every kind of sign-out nothing of Chat lives on: it would call again by itself, or use the camera, in the time of the
// next person. Only Chat's frame is emptied: the Desk still has things to do.
void App::EndChats() {
  chats_end_ = GetTickCount64() + 5000;
  if (config_.chat_site.empty() || !desk_ || !desk_->browser) return;
  chats_go_ = true;
#ifdef WC_FAKE_MEDIA
  // For the check that the node alone keeps the old page out: as if this PC were very slow.
  wchar_t hold[8] = L"";
  if (int seconds = GetEnvironmentVariableW(L"WC_HOLD_CHAT", hold, 8) ? _wtoi(hold) : 0; seconds > 0) {
    OnWindowThread([] { if (g_app && !g_app->ending_) g_app->EmptyChats(); }, seconds * 1000);
    return;
  }
#endif
  EmptyChats();
}

void App::EmptyChats() {
  if (!desk_ || !desk_->browser) return;
  bool elsewhere = false;
  for (auto& frame : ChatFrames()) {
    // One that had left its address: whether it is gone cannot be seen from its address.
    if (!IsChat(config_, frame->GetURL().ToString())) { elsewhere = true; Log("calls: a frame of Chat was not at its address"); }
    frame->LoadURL("about:blank");
  }
  OnWindowThread([elsewhere] { if (g_app) g_app->ChatsEnded(elsewhere, 0); }, 2000);
}

// The frames of the Desk that show Chat now, or did.
std::vector<CefRefPtr<CefFrame>> App::ChatFrames() {
  std::vector<CefRefPtr<CefFrame>> out;
  std::vector<CefString> ids;
  desk_->browser->GetFrameIdentifiers(ids);
  for (auto& id : ids) {
    auto frame = desk_->browser->GetFrameByIdentifier(id);
    if (frame && !frame->IsMain() && (desk_->chats.contains(id.ToString()) || IsChat(config_, frame->GetURL().ToString()))) out.push_back(frame);
  }
  return out;
}

void App::ChatsEnded(bool sure_not, int turn) {
  if (ending_ || !desk_ || !desk_->browser || left_desk_ || Stopped()) return;
  auto frames = ChatFrames();
  // sure_not: a frame that had left its address. Emptied it may have another number, so not finding it says nothing.
  bool there = sure_not || std::any_of(frames.begin(), frames.end(), [&](auto& f) { return f->GetURL().ToString() != "about:blank"; });
  if (!there) { chats_go_ = false; return; }
  // The Desk may be on its way to the server's own sign-out: that comes first, for a while.
  if (desk_->browser->IsLoading() && turn < 4) {
    chats_end_ = GetTickCount64() + 5000;      // a page that wants to stay does not
    OnWindowThread([sure_not, turn] { if (g_app) g_app->ChatsEnded(sure_not, turn + 1); }, 2000);
    return;
  }
  Log("calls: Chat did not go, so the Desk loads again");
  chats_end_ = GetTickCount64() + 5000;
  desk_loaded_ = false;
  LoadDesk();
  Refresh();
}

// ---- the node --------------------------------------------------------------------------------------------------------

void App::StartNode() {
  if (!node_) {
    Node::Events e;
    e.post = [](std::function<void()> act) { OnWindowThread(std::move(act)); };
    e.proxy = [this](int port, const std::string& password) { UseProxy(port, password); };
    e.helper = [this](int port, const std::string& token) {
      helper_port_ = port;
      helper_token_ = token;
      TellDesk("helper", port ? Json::Object().Set("base", "http://127.0.0.1:" + std::to_string(port)).Set("token", token) : Json());
    };
    e.calls = [this](int port, const std::string& password) {
      calls_port_ = config_.call_server.empty() ? 0 : port;
      calls_password_ = calls_port_ ? password : "";
      for (auto& v : all_) {
        if (!v->browser) continue;
        std::vector<CefString> frames;
        v->browser->GetFrameIdentifiers(frames);
        for (auto& id : frames) if (auto frame = v->browser->GetFrameByIdentifier(id)) GiveCalls(*v, frame);
      }
    };
    e.says = [this](const NodeSays& s) { NodeSaid(s); };
    e.ended = [this](int seconds) {
      node_connected_ = false;
      question_.Clear();
      on_id_.clear();
      if (!lost_at_) lost_at_ = GetTickCount64();
      Refresh();
      OnWindowThread([] { if (g_app && !g_app->ending_ && g_app->node_) g_app->StartNode(); }, seconds * 1000);
    };
    node_ = std::make_unique<Node>(config_, ProgramFolder() + L"\\wc-node.exe", root_ + L"\\data\\node", std::move(e));
  }
  node_->Start();
  node_->Send(Json::Object().Set("t", "window").Set("hwnd", std::to_string(reinterpret_cast<uintptr_t>(window_))).Set("visible", !away_));
}

void App::NodeSaid(const NodeSays& s) {
  if (s.what == NodeSays::kState) {
    bool plain = !s.code.empty() && s.code.size() <= 40 && std::all_of(s.code.begin(), s.code.end(), [](char c) { return (c >= 'a' && c <= 'z') || c == '_'; });
    Log("node: " + s.state + (s.state != "needs_approval" && plain ? " " + s.code : ""));
    needs_approval_ = s.state == "needs_approval";
    approval_code_ = needs_approval_ ? s.code : "";
    node_connected_ = s.state == "connected";
    if (node_connected_) { lost_at_ = 0; retry_at_ = 0; }
    else if (!lost_at_) lost_at_ = GetTickCount64();
    if (node_connected_ && !desk_loaded_ && !desk_trying_) { if (node_open_ && !Stopped()) LoadDesk(); }
  } else if (s.what == NodeSays::kSupportAsk) {
    if (!question_.open() && on_id_.empty()) { question_.Ask(s.id, s.name); if (away_) Bring(); }
  } else if (s.what == NodeSays::kSupportStarted) {
    if (question_.id() == s.id) question_.Clear();
    on_id_ = s.id;
    bar_said_ = false;
    on_name_ = s.name;
  } else if (s.what == NodeSays::kSupportEnded) {
    if (question_.id() == s.id) question_.Clear();
    if (on_id_ == s.id) on_id_.clear();
  }
  Refresh();
}

void App::UseProxy(int port, const std::string& password) {
  std::string script;
  {
    std::lock_guard hold(proxy_lock_);
    proxy_ = ProxyRule(config_.HostNames(), port, password);
    script = proxy_.ScriptAddress();
  }
  node_open_ = port > 0;
  SetProxyScript(script);
  if (node_open_ && node_connected_ && !desk_loaded_ && !desk_trying_ && !Stopped()) LoadDesk();
}

std::optional<std::string> App::ProxyAnswer(bool is_proxy, const std::string& host, int port, const std::string& realm, const std::string& scheme) {
  std::lock_guard hold(proxy_lock_);
  return proxy_.Answer(is_proxy, host, port, realm, scheme);
}

// ---- once a second ---------------------------------------------------------------------------------------------------

void App::Tick() {
  uint64_t now = GetTickCount64();
  if (ending_) {
    if (now > end_by_) { Log("window: the engine took too long to end"); CefQuitMessageLoop(); }
    return;
  }
  if (away_ && !tray_) Tray(true);
  if (note_left_ && !away_ && !--note_left_) { note_file_.clear(); Refresh(); }     // it waits for a person who is away
  if (!configured_) return;
  offline_.Check(now, config_.offline_hours);
  if (now >= files_at_ || (pause_waits_ && (unsaved_.empty() || pause_wait_.Over(now, PauseWaitSeconds())))) { files_at_ = now + 15 * kMinute; ReadUpdateFiles(); }
  if (!check_at_) check_at_ = now + 2 * kMinute;
  if (now >= check_at_) {
    check_at_ = now + 4 * 60 * kMinute;
    auto program = ProgramFolder() + L"\\update.exe";
    if (Exists(program)) RunQuietly(program, L"check", [](int code) { OnWindowThread([code] {
      Log("update: looked, " + std::to_string(code));
      if (g_app) g_app->ReadUpdateFiles();
    }); });
  }
  bool may = !config_.HasNode() || (node_connected_ && node_open_);
  if (may && !Stopped() && !desk_loaded_ && !desk_trying_ && now >= retry_at_) LoadDesk();
  if (sign_in_ && !bluetooth_asked_ && now >= bluetooth_at_) {
    bluetooth_asked_ = true;
    std::thread([] {
      auto found = ReadBluetooth();
      OnWindowThread([found] {
        if (!g_app) return;
        g_app->bluetooth_asked_ = false;
        g_app->bluetooth_at_ = GetTickCount64() + 2000;
        g_app->bluetooth_ = found;
        g_app->Refresh();
      });
    }).detach();
  }
  if (desk_failed_ || lost_at_) Refresh();      // the copy may have become too old, or the wait is over
}

// ---- updates, and the end --------------------------------------------------------------------------------------------

void App::ReadUpdateFiles() {
  auto old = ReadWhole(root_ + L"\\too-old.json", 4096), ready = ReadWhole(root_ + L"\\update-ready.json", 4096);
  bool pause = Exists(root_ + L"\\paused.json"), too_old = old && IsTooOld(*old, version_, Today());
  auto version = ready ? ReadyVersion(*ready, version_).value_or("") : "";
  if (version != ready_version_) {
    ready_version_ = version;
    if (!version.empty()) TellDesk("update", Json::Object().Set("version", version));
  }
  // A pause that comes in the middle of the work asks about what is not saved first, and again at every look at the files.
  // After 30 minutes it comes all the same, and what is not saved is lost (PauseWait).
  uint64_t now = GetTickCount64();
  pause_waits_ = pause_wait_.Waits(pause && !paused_, !unsaved_.empty() && !too_old_, now, PauseWaitSeconds());
  if (pause && !paused_ && !pause_waits_ && !unsaved_.empty()) Log("update: the pause waited long enough for unsaved work");
  if (!pause) pause_at_ = 0; else if (pause_waits_ && !pause_at_) pause_at_ = time(nullptr) + time_t(pause_wait_.Left(now, PauseWaitSeconds()));
  bool paused = pause && !pause_waits_;
  if (pause_waits_ && !asking_) {
    Log("update: the pause waits for unsaved work");
    asking_ = for_pause_ = true;
    Refresh();
    Bring();
  } else if (!pause && for_pause_) {
    asking_ = for_pause_ = false;
    Refresh();
  }
  if (too_old == too_old_ && paused == paused_) { ApplyWhilePaused(); return; }
  if (too_old != too_old_) Log(too_old ? "update: this version is too old" : "update: this version may go on");
  if (paused != paused_) Log(paused ? "update: paused" : "update: no longer paused");
  bool stopped = Stopped();
  too_old_ = too_old;
  paused_ = paused;
  if (Stopped() && !stopped) Stop();
  if (!Stopped()) retry_at_ = 0;      // Tick brings the Desk back
  Refresh();
  ApplyWhilePaused();
}

// Only a version with the fix ends a pause, and that needs a restart: nobody has work open on the page "paused".
void App::ApplyWhilePaused() {
  if (!paused_ || ready_version_.empty() || ending_) return;
  auto status = ReadWhole(root_ + L"\\update-status.json", 4096), kept = ReadWhole(PauseFile(root_), 4096);
  auto tried = kept ? PauseTry::Read(*kept) : std::nullopt;
  PauseTry now{status ? LastGood(*status) : "", away_ ? std::to_string(time(nullptr) + kStartsAwaySeconds) : ""};
  if (tried && tried->good == now.good) return;
  if (!WriteWhole(PauseFile(root_), now.Write())) { Log("update: the try could not be kept, so there is none"); return; }
  Log("update: installs while paused");
  auto over = std::make_shared<bool>(false);
  RunQuietly(ProgramFolder() + L"\\update.exe", L"apply", [over](int) { OnWindowThread([over] {
    *over = true;
    if (!g_app || g_app->ending_) return;
    Log("update: did not work");
    g_app->ForgetAway();
  }); });
  OnWindowThread([over] { if (g_app && !*over) g_app->End(); }, 2000);
}

// The next start is a person's own, or the window came to the front.
void App::ForgetAway() {
  auto kept = ReadWhole(PauseFile(root_), 4096);
  auto tried = kept ? PauseTry::Read(*kept) : std::nullopt;
  if (!tried || tried->until.empty()) return;
  tried->until.clear();
  WriteWhole(PauseFile(root_), tried->Write());
}

// Nothing of the sites runs on: not even the Desk under our page.
void App::Stop() {
  asking_ = for_pause_ = pause_waits_ = false;
  unsaved_.clear();
  desk_loaded_ = desk_trying_ = false;
  if (desk_) {
    desk_->ready = false;
    desk_->next.clear();
    if (desk_->browser) desk_->browser->GetMainFrame()->LoadURL("about:blank"); else if (desk_->asked) desk_->next = "about:blank";
  }
}

// Gets the update if need be, then lets the updater switch: it waits for this program to end and starts the new one.
void App::Update(bool ready) {
  if (update_state_ == "working" && !ready) return;
  update_state_ = "working";
  Refresh();
  auto program = ProgramFolder() + L"\\update.exe";
  auto failed = [] {
    if (!g_app) return;
    Log("update: did not work");
    g_app->update_state_ = "failed";
    g_app->Refresh();
  };
  if (!ready) {
    RunQuietly(program, L"check", [failed](int) { OnWindowThread([failed] {
      if (!g_app) return;
      g_app->ReadUpdateFiles();
      if (g_app->ready_version_.empty()) failed(); else g_app->Update(true);
    }); });
    return;
  }
  auto over = std::make_shared<bool>(false);
  RunQuietly(program, L"apply", [failed, over](int) { OnWindowThread([failed, over] { *over = true; failed(); }); });
  // It says no within a moment (nothing ready, a damaged file); otherwise it is waiting for us.
  OnWindowThread([over] { if (g_app && !*over) g_app->End(); }, 2000);
}

void App::Quit(bool ask, bool update) {
  if (ending_) return;
  ForgetAway();
  then_update_ = update;
  if (ask && !unsaved_.empty()) {
    asking_ = true;
    for_pause_ = false;
    Refresh();
    Bring();
    return;
  }
  if (update) Update(true); else End();
}

void App::End() {
  if (ending_) return;
  ending_ = true;
  end_by_ = GetTickCount64() + 8000;
  Log("window: ends");
  offline_.Clear();
  FlushSignIn();
  Tray(false);
  if (bar_) ShowWindow(bar_->host, SW_HIDE);
  ShowWindow(window_, SW_HIDE);
  node_ = nullptr;      // closes its stdin and waits for it
  auto views = all_;
  for (auto& v : views) if (v->browser) v->browser->GetHost()->CloseBrowser(true);
  if (std::none_of(views.begin(), views.end(), [](auto& v) { return bool(v->browser); })) CefQuitMessageLoop();
}

void App::Gone() {
  KillTimer(window_, 1);
  Tray(false);
  g_app = nullptr;
  desk_ = page_ = bar_ = note_ = nullptr;
  running_.clear();
  all_.clear();
  DestroyWindow(window_);
}

}  // namespace wc
