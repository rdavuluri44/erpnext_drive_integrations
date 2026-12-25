// The app's rules without any CEF or window code, so the unit tests run them as they are. All text is UTF-8.
#pragma once
#include <cstdint>
#include <functional>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "core/json.h"

namespace wc {

// ---- addresses ------------------------------------------------------------------------------------------------------

// The parts of an address the engine has already put in its normal form. Nothing for one with a user name or odd signs.
struct Address {
  std::string scheme, host, path;  // path without query and fragment
  int port = 0;
  std::string Origin() const;      // "https://host" or "https://host:444"
};
std::optional<Address> ParseAddress(std::string_view address);
// https, or http on this PC itself (test pages).
bool IsAppAddress(std::string_view address);

inline constexpr char kPagesOrigin[] = "https://wc.invalid";

// ---- settings -------------------------------------------------------------------------------------------------------

struct Config {
  std::string desk;                 // the Desk's address
  std::vector<std::string> sites;   // origins that may load; the Desk's own is always one
  std::string sign_in_site;         // the origin where people sign in; always one of sites too
  std::string control_url, approval_url;
  std::string chat_site, call_server;   // calls: the origin that may have them, and "100.x.y.z:port"; both or neither
  std::vector<std::string> hosts;   // "name:port=100.x.y.z:port": these go through the node only
  std::string product, name;        // the updater's too: Windows' app id, and the program's name
  int offline_hours = 12;           // 0 to 12
  std::vector<std::string> support_admins;   // sign-in names, for the node
  int support_consent_seconds = 30;          // 10 to 120
  int support_session_minutes = 60;          // 5 to 480

  std::string DeskOrigin() const;
  bool HasNode() const { return !control_url.empty(); }
  std::vector<std::string> HostNames() const;
};
// Nothing and a problem without any value from the file.
std::optional<Config> ParseConfig(std::string_view json, std::string& problem);

// ---- where the window may go ----------------------------------------------------------------------------------------

enum class Go { kLoad, kBlock, kOutside };  // kOutside: the person's own browser
struct Move {
  std::string address;
  bool frame = false;      // inside a page
  bool click = false;      // the person's own click or key
  bool redirect = false;   // the server's next step, not the person's
};
Go Decide(const Config& config, const Move& move);
// For the log: "desk", "sign-in site", "own site 2" (its place in the setting `sites`), "own page" or "outside". Never a
// name or a path: paths carry names and tokens, and a page can write what it likes there.
std::string Kind(const Config& config, std::string_view address);
// Files only from our own sites, or made by a page of theirs.
bool MayDownload(const Config& config, std::string_view address);

// A link to one of our own sites opens in the running Desk (CONTRACT.md 10). `site` is empty for the Desk's own origin, else
// the origin of the other site; `path` is the rest of the address, and empty when it is the Desk's page itself.
struct Link { std::string site, path; };
// Nothing for an address that is not ours or that the Desk has no place for: a file, a print, the sign-in.
std::optional<Link> LinkOf(const Config& config, std::string_view address);
// The steps of signing in and out: only these take the place of the running Desk.
bool LeavesDesk(const Config& config, std::string_view address);
// A link that a person clicks and that opens in the running Desk instead. `from`: the address of the app's frame it would
// lead away, nothing when it would take the Desk's own place.
bool TakenLink(const Config& config, const std::string& address, std::optional<std::string> from);
// What came for a page's new window is kept as a file, or is a page and has no place.
bool IsFile(std::string_view type, std::string_view disposition);

// One click or key opens at most one address outside. The engine itself only says that there was a click or a key in the
// last 5 seconds, so a page's script could open one address after the other in that time.
class OutsideRule {
 public:
  void Act() { fresh_ = true; }     // the person clicked or pressed a key in a page
  bool Take(uint64_t now);          // milliseconds; false: this click or key has opened one already
 private:
  bool fresh_ = true;
  std::optional<uint64_t> last_;
};

// ---- keys -----------------------------------------------------------------------------------------------------------

enum class KeyAction {
  kDefault,   // the page gets it, then the engine may act on it (copy, print, find, zoom, reload)
  kPageOnly,  // the page gets it and the engine never does
  kDesk,      // the Desk gets the event `key` (DeskWord), whichever frame has the keyboard
  kNothing,   // nobody gets it
};
struct Key {
  int code = 0;  // Windows' key number
  bool ctrl = false, alt = false, shift = false;
  int scan = 0;  // the place on the keyboard
};
KeyAction Route(const Key& key);
// "app-next", "app-previous", "tab-next", "tab-previous", "commands" or "home"; empty: not one of the Desk's.
std::string_view DeskWord(const Key& key);
// What a web page expects for a key that is passed on: key and code.
struct KeyNames { std::string key, code; };
KeyNames NamesOf(const Key& key);

// After Alt+Space the Desk's box opens a moment later, and so does the strip of the app switcher: the app takes these keys,
// so the page behind knows nothing and cannot hold back what is typed next. Until the Desk's own part has the keyboard, no key
// reaches a page: letters are kept for the box, in order, and everything else does nothing, an Enter above all. The Desk's
// side of it answers (Said); after 1.5 seconds without that the keys go their ordinary way and what was kept is dropped.
class KeyHold {
 public:
  static constexpr uint64_t kLongest = 1500;      // milliseconds; the same as in the Desk's own pages
  // A key of the Desk's: "commands" and the two of the switcher start it, any other ends it. The number for the Desk, 0: no hold.
  uint32_t Start(std::string_view word, uint64_t now);
  bool Holds(uint64_t now) const { return number_ && now - at_ < kLongest; }
  static bool Passes(int code);      // Ctrl, Alt, Shift and the locks: whoever is waiting for one of them being let go hears it
  void Type(wchar_t c);
  // state: "box" (its text field has the keyboard), "desk" (another part of the Desk has it), "page" (a frame), "free"
  // (nothing will open). desk_focused: the engine too sends the keys to the Desk's own page now.
  enum Next { kDone, kAsk, kType };
  Next Said(std::string_view number, std::string_view state, bool desk_focused, uint64_t now);
  std::wstring Take() { return std::exchange(text_, {}); }
  bool box() const { return box_; }
  uint32_t number() const { return number_; }
 private:
  uint32_t number_ = 0, last_ = 0;
  uint64_t at_ = 0;
  bool box_ = false, asked_ = false;
  std::wstring text_;
};

// ---- whose download it is --------------------------------------------------------------------------------------------

// What a page asked for before a sign-out may be answered only after it, in the next person's time: that file does not come.
class FileRequests {
 public:
  bool Asked(const std::string& address);      // a page asks for a file; false: not now
  bool Came(const std::string& first, const std::string& last);      // its answer is there; false: it was the person's before
  void Failed(const std::string& first, const std::string& last);
  // page_stays: the Desk said so itself, and its page is there until the next one starts.
  void SignedOut(bool page_stays);
  void NewPage() { closed_ = false; }
  bool closed() const { return closed_; }

 private:
  std::set<std::string> asked_, before_;
  bool closed_ = false;
};

// ---- the proxy to the node -----------------------------------------------------------------------------------------

// A listed host never goes any other way: without the node it is sent to a dead port and fails.
class ProxyRule {
 public:
  static constexpr int kDeadPort = 9;
  static constexpr char kUser[] = "wc";
  ProxyRule() = default;
  ProxyRule(std::vector<std::string> hosts, int port, std::string password)
      : hosts_(std::move(hosts)), port_(port), password_(std::move(password)) {}
  bool open() const { return port_ > 0; }
  bool Covers(std::string_view host) const;
  std::string Script() const;
  std::string ScriptAddress() const;
  // The password, only for our own node's question; nothing for every other question. It stops after 200 answers in a
  // row that were not accepted.
  std::optional<std::string> Answer(bool is_proxy, std::string_view host, int port, std::string_view realm, std::string_view scheme);
  void Accepted() { answers_ = 0; }

 private:
  std::vector<std::string> hosts_;
  int port_ = 0, answers_ = 0;
  std::string password_;
};
std::string Base64(std::string_view bytes);

// ---- calls ----------------------------------------------------------------------------------------------------------

// Whether this address is a page of chat_site: only such a page gets the way to the call server.
bool IsChat(const Config& config, std::string_view address);
// What a frame may have that asks for the camera (2), the microphone (1), the screen (8) or the PC's sound (4), by the
// origin of the frame itself, not of the page around it.
enum class Capture {
  kNo,
  kGive,  // camera and microphone, without a question
  kPick,  // the engine's own picker decides; without a pick nothing is shared
};
Capture MayCapture(const Config& config, std::string_view origin, unsigned asked);

// ---- the node's lines ----------------------------------------------------------------------------------------------

struct NodeStart { std::string proxy_password, helper_token, call_password, state_dir, device_name, downloads_dir; };
std::string NodeHello(const Config& config, const NodeStart& start);
struct NodeSays {
  enum What { kOther, kState, kPorts, kSupportAsk, kSupportStarted, kSupportEnded } what = kOther;
  std::string state, code, id, name;
  int proxy = 0, helper = 0, calls = 0;
};
// kOther for an unknown or damaged line.
NodeSays ParseNodeLine(std::string_view line);
// Seconds before the node is started again: 1, 2, 5, 15, 30, then 60. A node that stayed connected for a minute starts it over.
int RestartPause(int failures);

// ---- what the Desk and our pages may say ---------------------------------------------------------------------------

struct Line { std::string title, detail; };
struct Call {
  enum What { kBad, kHello, kNotify, kUnsaved, kKeepOffline, kSignedOut, kRestart, kLock, kHeld, kAct } what = kBad;
  std::string text;                  // kNotify: the kind; kAct: the action; kHeld: who has the keyboard
  std::string id;                    // kAct on support's question: the question the page showed; kHeld: which key it was
  int count = 0;
  std::vector<std::string> names;
  std::vector<Line> inbox, tasks;
};
inline constexpr size_t kCallMost = 512 * 1024;
Call ParseDeskCall(std::string_view name, std::string_view args);
// Only what the page in front can say.
Call ParsePageCall(std::string_view page, std::string_view name, std::string_view args);
bool IsPage(std::string_view name);
// Support's question. It can come up under a mouse that is already clicking, so Allow counts only once the question has been
// in front for a second, and an answer only for the question that was shown.
class SupportQuestion {
 public:
  static constexpr uint64_t kWait = 1000;
  void Ask(const std::string& id, const std::string& name) { id_ = id; name_ = name; shown_.reset(); }
  void Shown(uint64_t now) { shown_ = now; }     // it came up, changed, or came out from behind something
  void Clear() { id_.clear(); shown_.reset(); }
  bool open() const { return !id_.empty(); }
  const std::string& id() const { return id_; }
  const std::string& name() const { return name_; }
  bool Counts(bool allow, std::string_view shown_id, uint64_t now) const;
 private:
  std::string id_, name_;
  std::optional<uint64_t> shown_;
};

// The page where the person signs in, by the setting: a passkey is asked for there and nowhere else.
bool AtSignIn(const Config& config, std::string_view address);
// A page that came up in the Desk's place says that the sign-in failed or was cancelled.
bool SignInFailed(const Config& config, std::string_view address, int status);
// The content type of a file our pages may load; empty: there is no such file.
std::string PageFileType(std::string_view file);

// The agreed text for a kind, or nothing.
const wchar_t* NoticeText(std::string_view kind);
class Notices {
 public:
  // True when the count grew and the window is put away.
  bool Tell(const std::string& kind, int count, bool away);
  void Clear() { seen_.clear(); }

 private:
  std::vector<std::pair<std::string, int>> seen_;
};

// ---- the last copy ---------------------------------------------------------------------------------------------------

// In memory only. The clock counts milliseconds since Windows started, sleep included.
class OfflineCopy {
 public:
  ~OfflineCopy() { Clear(); }
  void Keep(std::vector<Line> inbox, std::vector<Line> tasks, uint64_t now);
  void Clear();
  // Clears it when it is too old.
  void Check(uint64_t now, int hours);
  bool empty() const { return inbox_.empty() && tasks_.empty(); }
  Json Items() const;

 private:
  std::vector<Line> inbox_, tasks_;
  uint64_t at_ = 0;
};

// ---- files and versions ----------------------------------------------------------------------------------------------

// A full path in the folder that is not taken yet. The name comes from the server, so it is not trusted.
std::wstring DownloadTarget(const std::wstring& folder, std::wstring_view suggested, const std::function<bool(const std::wstring&)>& taken);
// What Windows takes for the type of a file: the last extension in small letters, without the dots, spaces and ":" streams
// that Windows itself drops from the end of a name.
std::wstring FileType(std::wstring_view path);
// Whether "Open" may start this file: a short list of documents and pictures, none that can hold macros or scripts.
bool MayOpen(std::wstring_view path);
// Whether Explorer may contact a server only because this file is in a folder on the screen, which gives that server the
// person's Windows sign-in as a hash. Such a file is never saved.
bool ReachesOut(std::wstring_view path);
// Whether a variable of this name, left in the person's environment, would weaken the engine or the node.
bool WeakensUs(std::wstring_view variable);
// -1, 0 or 1; "v" in front does not count.
int CompareVersions(std::string_view a, std::string_view b);
// too-old.json: {"version", "after"}. True when this version is older and that day is over.
bool IsTooOld(std::string_view json, std::string_view version, std::string_view today);
// update-ready.json: the version when it is newer than this one.
std::optional<std::string> ReadyVersion(std::string_view json, std::string_view version);

// How long a security pause waits for unsaved work: 30 minutes from the first look that asked for it while work was open.
// After that it comes anyway. Nothing starts the time anew but a pause that was lifted and set again. `now` counts sleep and
// does not follow the PC's clock. After a restart nothing is open, so the pause comes at once.
constexpr uint64_t kPauseWaitSeconds = 30 * 60;
class PauseWait {
 public:
  bool Waits(bool pause, bool open, uint64_t now, uint64_t seconds = kPauseWaitSeconds);      // milliseconds
  bool Over(uint64_t now, uint64_t seconds = kPauseWaitSeconds) const { return since_ && now - *since_ >= seconds * 1000; }
  // Whole seconds until it is over.
  uint64_t Left(uint64_t now, uint64_t seconds = kPauseWaitSeconds) const { return !since_ ? seconds : Over(now, seconds) ? 0 : seconds - (now - *since_) / 1000; }

 private:
  std::optional<uint64_t> since_;
};

// While paused the app installs a waiting update by itself: once for each good look of the updater, so an update that does
// not take, or a previous version that comes back, never makes it start again and again. data\pause.json keeps this over
// the restart: the last good look at that time (update-status.json) and whether the window was put away.
constexpr int64_t kStartsAwaySeconds = 5 * 60;
struct PauseTry {
  std::string good, until;      // until: seconds since 1970; the window starts put away before that, "" for in front
  static std::optional<PauseTry> Read(std::string_view json);
  std::string Write() const;
  bool StartsAway(int64_t now) const;
};
// update-status.json: when the updater last looked with success, "" when it never did.
std::string LastGood(std::string_view json);

}  // namespace wc
