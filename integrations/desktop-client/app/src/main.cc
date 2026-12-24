// wc.dll: started by wc.exe, which is CEF's bootstrap.exe under our name. Minimal proof: one window, sandbox on.
#include <windows.h>

#include "include/cef_app.h"
#include "include/cef_browser.h"
#include "include/cef_client.h"
#include "include/cef_command_line.h"
#include "include/cef_sandbox_win.h"

namespace {

class Client : public CefClient, public CefLifeSpanHandler {
 public:
  CefRefPtr<CefLifeSpanHandler> GetLifeSpanHandler() override { return this; }
  void OnBeforeClose(CefRefPtr<CefBrowser>) override { CefQuitMessageLoop(); }

 private:
  IMPLEMENT_REFCOUNTING(Client);
};

CefRefPtr<CefBrowser> g_browser;

LRESULT CALLBACK Proc(HWND h, UINT m, WPARAM w, LPARAM l) {
  if (m == WM_CLOSE && g_browser) {
    auto browser = g_browser;
    g_browser = nullptr;
    browser->GetHost()->CloseBrowser(true);
    return 0;
  }
  return DefWindowProcW(h, m, w, l);
}

}  // namespace

CEF_BOOTSTRAP_EXPORT int RunWinMain(HINSTANCE instance, LPWSTR, int, void* sandbox, cef_version_info_t*) {
  CefMainArgs args(instance);
  if (int code = CefExecuteProcess(args, nullptr, sandbox); code >= 0) return code;

  auto line = CefCommandLine::CreateCommandLine();
  line->InitFromString(GetCommandLineW());

  CefSettings settings;
  CefString(&settings.root_cache_path) = line->GetSwitchValue("profile");
  settings.log_severity = LOGSEVERITY_DISABLE;
  if (!CefInitialize(args, settings, nullptr, sandbox)) return 3;

  WNDCLASSW c{};
  c.lpfnWndProc = Proc;
  c.hInstance = instance;
  c.lpszClassName = L"wc-window";
  RegisterClassW(&c);
  HWND window = CreateWindowExW(0, c.lpszClassName, L"", WS_POPUP | WS_VISIBLE | WS_CLIPCHILDREN, 0, 0, 1000, 700, nullptr,
                                nullptr, instance, nullptr);
  CefWindowInfo info;
  info.SetAsChild(window, CefRect(0, 24, 1000, 676));
  info.runtime_style = CEF_RUNTIME_STYLE_CHROME;
  g_browser = CefBrowserHost::CreateBrowserSync(info, new Client, line->GetSwitchValue("page"), CefBrowserSettings(),
                                                nullptr, nullptr);
  if (g_browser) CefRunMessageLoop();
  g_browser = nullptr;
  CefShutdown();
  return 0;
}
