// wc.dll: started by wc.exe, which is CEF's bootstrap.exe under our name (it holds the sandbox). wc.exe [--autostart]
#include <windows.h>

#include <shellapi.h>
#include <shlobj.h>

#include <ctime>

#include "app.h"
#include "bridge.h"
#include "include/cef_command_line.h"
#include "include/cef_sandbox_win.h"
#include "resource.h"

namespace {

class BrowserSide : public CefApp, public CefBrowserProcessHandler {
 public:
  CefRefPtr<CefBrowserProcessHandler> GetBrowserProcessHandler() override { return this; }

  void OnBeforeCommandLineProcessing(const CefString& process, CefRefPtr<CefCommandLine> line) override {
    if (!process.empty()) return;
    for (const char* s : {"no-first-run", "no-default-browser-check", "disable-background-networking", "disable-component-update", "disable-domain-reliability",
                          "disable-breakpad", "disable-crash-reporter", "no-pings", "hide-crash-restore-bubble",
                          // No experiments of Chromium's developers: a release behaves as it was tested.
                          "disable-field-trial-config",
                          // Password questions (the node's proxy) come to us, never as a box of Chrome's.
                          "disable-chrome-login-prompt",
                          // The Desk goes on reading its counts, and a call goes on, while the window is put away.
                          "disable-background-timer-throttling", "disable-renderer-backgrounding"})
      line->AppendSwitch(s);
    // Keys outside our window: media keys, and Keyboard Lock, which this Chromium gives without asking unless its question
    // is on; the answer is then set to no.
    // Glic is Chrome's assistant. We have no use for it, and in CEF 156.0.35 its window code ended the program when a page
    // area was made (ActorUiContentsContainerController::OnWebContentsAttached: the page is in no tab yet).
    line->AppendSwitchWithValue("disable-features", "HardwareMediaKeyHandling,Glic,GlicActor,GlicActorUi,BackForwardCache");
    line->AppendSwitchWithValue("enable-features", "KeyboardLockPrompt");
    // One window: no page puts a part of itself in a small window of its own (a video neither: kNoVideoWindow in bridge.cc).
    line->AppendSwitchWithValue("disable-blink-features", "DocumentPictureInPictureAPI");
    // The Desk and Chat each get a page process of their own. Without this, sites under one domain share one, and what
    // takes over Chat's page would be in the Desk's.
    auto& config = wc::App::Get()->config();
    std::string apart = config.DeskOrigin();
    if (!config.chat_site.empty()) apart += "," + config.chat_site;
#ifdef WC_FAKE_MEDIA
    if (GetEnvironmentVariableW(L"WC_TOGETHER", nullptr, 0)) apart.clear();      // to measure what it costs
#endif
    if (!apart.empty()) line->AppendSwitchWithValue("isolate-origins", apart);
#ifdef WC_FAKE_MEDIA
    // Only in the build machine's own copy (wc-fake-media.dll), which no package gets: a made-up camera and microphone.
    line->AppendSwitch("use-fake-device-for-media-stream");
#endif
  }
  void OnContextInitialized() override {
    wc::SetPreferences(wc::App::Get()->config());
    wc::RegisterPages(wc::ProgramFolder() + L"\\pages");
    wc::App::Get()->EngineReady();
  }
  // Another start with the same profile, for example from a second Windows session of the same person.
  bool OnAlreadyRunningAppRelaunch(CefRefPtr<CefCommandLine>, const CefString&) override { wc::App::Get()->Bring(); return true; }

 private:
  IMPLEMENT_REFCOUNTING(BrowserSide);
};

bool HasWord(const wchar_t* line, const wchar_t* word) {
  int n = 0;
  auto words = CommandLineToArgvW(line, &n);
  bool found = false;
  for (int i = 1; i < n; i++) if (!wcscmp(words[i], word)) found = true;
  LocalFree(words);
  return found;
}

std::wstring NameOf(const std::wstring& folder) {
  uint64_t h = 14695981039346656037u;
  for (wchar_t c : folder) h = (h ^ uint64_t(towlower(c))) * 1099511628211u;
  return L"Local\\wc-" + std::to_wstring(h);
}

int Run(HINSTANCE instance, const CefMainArgs& args, void* sandbox) {
  using namespace wc;
  SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);

  std::string problem = "missing";
  std::optional<Config> config;
  if (auto text = ReadWhole(ProgramFolder() + L"\\config.json", 1 << 20)) config = ParseConfig(*text, problem);

  // Installed, this folder is <root>\versions\<version>; anything else is a build that was unpacked by hand.
  std::wstring folder = ProgramFolder(), root = KnownFolder(FOLDERID_LocalAppData) + L"\\wc";
  std::string version = WC_VERSION;
  size_t last = folder.rfind(L'\\'), before = folder.rfind(L'\\', last - 1);
  if (last != folder.npos && before != folder.npos && !_wcsicmp(folder.substr(before + 1, last - before - 1).c_str(), L"versions")) {
    root = folder.substr(0, before);
    version = Utf8(folder.substr(last + 1));
  }
  const std::wstring data = root + L"\\data";
  MakeFolders(data);
  OpenLog(data);
  bool put_away = HasWord(GetCommandLineW(), L"--autostart");

  // One window per Windows user: a second start brings the first one to the front.
  HANDLE show = CreateEventW(nullptr, FALSE, FALSE, NameOf(root).c_str());
  if (GetLastError() == ERROR_ALREADY_EXISTS) {
    if (!put_away) { AllowSetForegroundWindow(ASFW_ANY); SetEvent(show); }
    return 0;
  }
  // After an update that the app started by itself (paused) the window is as it was before.
  if (auto kept = ReadWhole(PauseFile(root), 4096)) {
    auto tried = PauseTry::Read(*kept);
    if (tried && tried->StartsAway(time(nullptr))) put_away = true;
  }
  Log("start: " + version + (config ? "" : ", settings " + problem));
  if (config && !config->product.empty()) SetCurrentProcessExplicitAppUserModelID(Wide(config->product).c_str());

  CefSettings settings;
  settings.command_line_args_disabled = true;     // no remote debugging, no sandbox switch, nothing from outside
  settings.log_severity = LOGSEVERITY_DISABLE;
  CefString(&settings.log_file) = data + L"\\engine.log";
  CefString(&settings.root_cache_path) = data + L"\\profile";
  CefString(&settings.cache_path) = data + L"\\profile";
  CefString(&settings.locale) = "en-US";
  settings.chrome_app_icon_id = 1;
  const std::wstring title = config ? Wide(config->name) : L"";

  App app(instance, std::move(config), root, version, put_away);
  if (!CefInitialize(args, settings, new BrowserSide, sandbox)) {
    int code = CefGetExitCode();
    Log("engine: did not start, " + std::to_string(code));
    if (code == CEF_RESULT_CODE_NORMAL_EXIT_PROCESS_NOTIFIED) return 0;
    DestroyWindow(app.window());
    SayCannotStart(title);
    return 3;
  }
  HANDLE wait = nullptr;
  RegisterWaitForSingleObject(&wait, show, [](void* w, BOOLEAN) { PostMessageW(static_cast<HWND>(w), kShowMessage, 0, 0); }, app.window(), INFINITE, WT_EXECUTEDEFAULT);
  CefRunMessageLoop();
  UnregisterWaitEx(wait, INVALID_HANDLE_VALUE);
  app.Gone();
  CefShutdown();
  Log("end");
  return 0;
}

}  // namespace

CEF_BOOTSTRAP_EXPORT int RunWinMain(HINSTANCE, LPWSTR, int, void* sandbox, cef_version_info_t*) {
  wc::HardenProcess();
  // Our icon and our windows belong to this DLL, not to the starter.
  HINSTANCE self = nullptr;
  GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, reinterpret_cast<LPCWSTR>(&HasWord), &self);
  CefMainArgs args(GetModuleHandleW(nullptr));
  if (int code = CefExecuteProcess(args, wc::NewPageSide(), sandbox); code >= 0) return code;
  return Run(self, args, sandbox);
}
