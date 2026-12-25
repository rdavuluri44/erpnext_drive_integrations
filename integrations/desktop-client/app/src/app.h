// The one window, what it shows, and everything that decides it. All on the window's thread, which is CEF's UI thread.
#pragma once
#include <windows.h>

#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <set>
#include <string>
#include <vector>

#include "core/core.h"
#include "include/cef_browser.h"
#include "include/cef_download_handler.h"
#include "win/node.h"
#include "win/win.h"

namespace wc {

inline constexpr UINT kTrayMessage = WM_APP + 1, kShowMessage = WM_APP + 2;

// One page area: the Desk, our own page over it, or a bar.
struct View {
  enum Role { kDesk, kPage, kBar } role = kDesk;
  HWND host = nullptr;
  CefRefPtr<CefBrowser> browser;
  std::string page;        // kPage and kBar: which of our pages
  std::string state;       // kPage and kBar: what wcPage.state() gives, as JSON
  bool ready = false;      // the page has asked for its state
  bool above = false;      // a window of its own that stays above all of ours: the bar while support is viewing
  bool asked = false;      // the engine is making it
  std::string next;        // where to go once it is made
  std::set<std::string> chats;      // the frames that ever showed Chat
};

// Where a try to install while paused is kept.
inline std::wstring PauseFile(const std::wstring& root) { return root + L"\\data\\pause.json"; }

class App {
 public:
  App(HINSTANCE instance, std::optional<Config> config, std::wstring root, std::string version, bool put_away);
  static App* Get();

  // From CEF, when the engine is up.
  void EngineReady();
  const Config& config() const { return config_; }
  const std::string& version() const { return version_; }
  HWND window() const { return window_; }

  // ---- from the views ----
  void Created(View& view);
  void Closed(View& view);
  void Title(View& view, const std::wstring& title);
  void Moved(View& view, const std::string& address);
  void Loaded(View& view, int status, const std::string& address);
  void LoadFailed(View& view, int code, const std::string& address);
  void Ended(View& view);     // a load that was given up: another page came, or it may not go there
  void PageProcessEnded(View& view);
  void Started(View& view);   // another page took the place of the one before
  void Said(View& view, const std::string& name, const std::string& args);
  // Where a view may go. Opens the person's own browser when that is the answer. True: the view may load it.
  bool MayGo(const Move& move, const char* what);
  void Act() { outside_.Act(); }     // a click or a key in a page
  // There is one window. A page's new one, or a link that would take the Desk's place, goes where it belongs: into the
  // running Desk, to the person's own browser, or to Downloads. `frame`: the page that asked.
  void NewWindow(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame, const std::string& address, bool click);
  // Whether a page's step by the person's click is a link of that kind; it is dealt with then.
  bool LinkTaken(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame, const std::string& address, const std::string& source);
  // A download that NewWindow began, by its address; asked once.
  bool WasNewWindow(const std::string& address) { return new_windows_.erase(address) > 0; }
  bool MayTakeKeyboard(View& view, bool by_itself);
  FileRequests& files() { return files_; }
  std::wstring DownloadPlace(uint32_t id, const std::wstring& suggested);
  void DownloadRuns(uint32_t id, CefRefPtr<CefDownloadItemCallback> stop);
  void DownloadEnded(uint32_t id, const std::wstring& file, bool complete);
  void DownloadBlocked();
  // On CEF's network thread too.
  std::optional<std::string> ProxyAnswer(bool is_proxy, const std::string& host, int port, const std::string& realm, const std::string& scheme);

  // The way to the call server, to a frame that shows a page of chat_site now; every other frame gets nothing.
  void GiveCalls(View& view, CefRefPtr<CefFrame> frame);
  // A page may not stay because it asks to: a stop for security, or Chat after a sign-out.
  bool Leaving() const { return ending_ || Stopped() || GetTickCount64() < chats_end_; }
  // This version may not show the Desk: paused, or too old.
  bool Stopped() const { return paused_ || too_old_; }

  void Bring();
  void PutAway();
  // After the last message: takes the window away.
  void Gone();

 private:
  static LRESULT CALLBACK MainProc(HWND, UINT, WPARAM, LPARAM);
  static LRESULT CALLBACK ViewProc(HWND, UINT, WPARAM, LPARAM);
  static LRESULT CALLBACK OtherProc(HWND, UINT, WPARAM, LPARAM, UINT_PTR, DWORD_PTR);
  // The keys that no page gets, before the engine sees them: its print window and its picker have no other place for that.
  // `ours`: one of our page areas, so the Desk may have its keys.
  bool TookKey(HWND window, UINT message, WPARAM w, LPARAM l, bool ours);
  LRESULT OnMain(UINT message, WPARAM w, LPARAM l);
  void MakeWindow(bool put_away);
  void FitMonitor(HMONITOR monitor);
  void Layout();
  void DrawClose(HDC dc, const RECT& r, bool pressed, bool hot);
  void Focus();
  void AwayChanged(bool away);
  void Tray(bool show);
  void TrayMenu();
  void Notice(const std::string& kind);
  void TakeNotice();
  void OpenNotice(const std::string& kind);

  std::shared_ptr<View> MakeView(View::Role role, bool above = false);
  void Browse(View& view, const std::string& address);
  void LoadDesk();
  // Works out which of our pages belongs in front now, if any, and puts it there.
  void Refresh();
  std::string PageNow(Json& state);
  void ShowPage(std::shared_ptr<View>& slot, View::Role role, const std::string& page, const Json& state, bool above = false);
  void HidePage(std::shared_ptr<View>& slot);
  void DeskKey(const Key& key);
  void AskHeld(const std::string& text);
  bool DeskInFront() const;
  bool DeskRuns() const;      // the person is signed in and at work in it
  bool InFront() const;
  void KeepBarAbove();
  void SayBar();
  void QuestionShown();
  void Act(const std::string& action, const std::string& id);
  void SignedOut(bool page_stays);
  void ForgetDownloads(bool page_stays);
  void EndChats();
  void EmptyChats();
  std::vector<CefRefPtr<CefFrame>> ChatFrames();
  void ChatsEnded(bool sure_not, int turn);
  void TellDesk(const std::string& name, const Json& value);
  void Tell(View& view, const std::string& name, const std::string& json);

  void StartNode();
  void NodeSaid(const NodeSays& says);
  void UseProxy(int port, const std::string& password);
  void Tick();
  void ReadUpdateFiles();
  void ApplyWhilePaused();
  void ForgetAway();
  void Stop();
  void Update(bool ready);
  void Quit(bool ask, bool update);
  void End();

  HINSTANCE instance_;
  bool configured_;
  Config config_;
  std::wstring root_;
  std::string version_;
  HWND window_ = nullptr, close_ = nullptr;
  UINT taskbar_created_ = 0;
  HICON icon_ = nullptr, small_icon_ = nullptr;
  bool away_ = false, tray_ = false;

  std::shared_ptr<View> desk_, page_, bar_, note_;
  std::vector<std::shared_ptr<View>> all_;
  std::set<std::string> new_windows_;

  std::unique_ptr<Node> node_;
  std::mutex proxy_lock_;
  ProxyRule proxy_;
  int helper_port_ = 0;
  std::string helper_token_;
  int calls_port_ = 0;
  std::string calls_password_;
  uint64_t chats_end_ = 0;
  bool chats_go_ = false;           // a sign-out empties Chat: until it is gone nobody gets the way to the call server
  bool node_connected_ = false, node_open_ = false;
  std::string approval_code_;
  bool needs_approval_ = false;
  uint64_t lost_at_ = 0;

  bool desk_loaded_ = false, desk_failed_ = false, desk_ever_ = false, desk_trying_ = false;
  uint64_t retry_at_ = 0;
  int retries_ = 0;
  bool left_desk_ = false, sign_in_ = false, sign_in_failed_ = false;
  Bluetooth bluetooth_ = Bluetooth::kUnknown;
  bool bluetooth_asked_ = false;
  uint64_t bluetooth_at_ = 0;

  Notices notices_;
  std::string notice_kind_;
  OfflineCopy offline_;
  std::vector<std::string> unsaved_;
  SupportQuestion question_;
  std::string on_id_, on_name_;
  bool bar_kept_ = false, bar_said_ = false;

  uint64_t files_at_ = 0, check_at_ = 0;
  OutsideRule outside_;
  std::string ready_version_, update_state_;   // update_state_: "", "working", "failed"
  bool too_old_ = false, paused_ = false;
  PauseWait pause_wait_;
  bool pause_waits_ = false, for_pause_ = false;      // for unsaved work; the question about it is because of the pause
  time_t pause_at_ = 0;                               // when it comes all the same
  bool asking_ = false, then_update_ = false, ending_ = false;
  uint64_t end_by_ = 0;
  std::set<WPARAM> taken_;      // the keys that are down and that no page heard of
  KeyHold hold_;
  std::set<std::wstring> given_;
  struct Running { std::wstring path; CefRefPtr<CefDownloadItemCallback> stop; bool dropped = false; };
  std::map<uint32_t, Running> running_;      // by the engine's number; dropped: the person it was for signed out
  FileRequests files_;
  // The strip about the last download: how long it still stays, what became of it, and the file while it can be opened.
  int note_left_ = 0;
  std::string note_code_;
  bool note_marked_ = false;
  std::wstring note_file_;
};

// Runs something on the window's thread; from any thread.
void OnWindowThread(std::function<void()> act, int wait_ms = 0);
CefRefPtr<CefClient> NewClient(std::shared_ptr<View> view);
// The engine's settings that are ours: called once the engine is up.
void SetPreferences(const Config& config);
void SetProxyScript(const std::string& script_address);
void RegisterPages(const std::wstring& folder);
void FlushSignIn();

}  // namespace wc
