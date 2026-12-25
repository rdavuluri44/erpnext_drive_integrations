#include "core/core.h"

#include <algorithm>
#include <charconv>
#include <cctype>
#include <set>

namespace wc {
namespace {

char Lower(char c) { return c >= 'A' && c <= 'Z' ? char(c + 32) : c; }
std::string Lower(std::string_view s) { std::string out(s); for (char& c : out) c = Lower(c); return out; }
bool Digits(std::string_view s) { return !s.empty() && std::all_of(s.begin(), s.end(), [](char c) { return c >= '0' && c <= '9'; }); }
int PortOf(std::string_view s) {
  if (!Digits(s) || s.size() > 5) return 0;
  int n = 0;
  for (char c : s) n = n * 10 + (c - '0');
  return n <= 65535 ? n : 0;
}
bool IsHostName(std::string_view s) {
  return !s.empty() && s.size() <= 253 && s.front() != '.' && s.front() != '-' &&
         std::all_of(s.begin(), s.end(), [](char c) { return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-' || c == '.'; });
}
bool IsLoopback(std::string_view host) { return host == "localhost" || host == "127.0.0.1"; }

// 100.64.0.0/10, the private network's own addresses.
bool IsPrivateNetwork(std::string_view s) {
  int part[4], n = 0;
  while (n < 4) {
    size_t dot = s.find('.');
    auto piece = s.substr(0, dot);
    if (!Digits(piece) || piece.size() > 3 || (piece.size() > 1 && piece[0] == '0')) return false;
    part[n] = 0;
    for (char c : piece) part[n] = part[n] * 10 + (c - '0');
    if (part[n++] > 255) return false;
    if (dot == s.npos) { s = {}; break; }
    s = s.substr(dot + 1);
  }
  return n == 4 && s.empty() && part[0] == 100 && part[1] >= 64 && part[1] <= 127;
}

// Cut on a sign, never inside one.
std::string Cut(std::string s, size_t most) {
  if (s.size() <= most) return s;
  while (most > 0 && ((unsigned char)s[most] & 0xC0) == 0x80) most--;
  s.resize(most);
  return s;
}

bool Texts(const Json& list, size_t most, size_t length, std::vector<std::string>& out) {
  if (list.kind != Json::kArray || list.array.size() > most) return false;
  for (auto& v : list.array) {
    if (v.kind != Json::kString || v.string.size() > length * 4) return false;
    if (!v.string.empty()) out.push_back(Cut(v.string, length));
  }
  return true;
}

// How long a web page finds a text: characters outside the usual range count twice.
size_t PageLength(std::string_view s) {
  size_t n = 0;
  for (unsigned char c : s) n += (c & 0xC0) == 0x80 ? 0 : c >= 0xF0 ? 2 : 1;
  return n;
}

bool Lines(const Json& list, std::vector<Line>& out) {
  if (list.kind != Json::kArray || list.array.size() > 50) return false;
  for (auto& v : list.array) {
    auto title = v.Text("title"), detail = v.Text("detail");
    if (!title || PageLength(*title) > 200 || (v.Find("detail") && !detail) || (detail && PageLength(*detail) > 200)) return false;
    out.push_back({*title, detail.value_or("")});
  }
  return true;
}

void Wipe(std::string& s) {
  volatile char* p = s.data();
  for (size_t i = 0; i < s.size(); i++) p[i] = 0;
  s.clear();
}

}  // namespace

// ---- addresses ------------------------------------------------------------------------------------------------------

std::string Address::Origin() const {
  bool usual = (scheme == "https" && port == 443) || (scheme == "http" && port == 80);
  return scheme + "://" + host + (usual ? "" : ":" + std::to_string(port));
}

std::optional<Address> ParseAddress(std::string_view s) {
  Address a;
  for (std::string_view scheme : {"https", "http"})
    if (s.size() > scheme.size() + 3 && Lower(s.substr(0, scheme.size() + 3)) == std::string(scheme) + "://") a.scheme = scheme;
  if (a.scheme.empty() || s.size() > 65536) return std::nullopt;
  s.remove_prefix(a.scheme.size() + 3);
  size_t end = s.find_first_of("/?#\\");
  auto authority = s.substr(0, end);
  auto rest = end == s.npos ? std::string_view() : s.substr(end);
  if (!rest.empty() && rest[0] == '\\') return std::nullopt;
  size_t colon = authority.find(':');
  a.host = Lower(authority.substr(0, colon));
  if (!IsHostName(a.host)) return std::nullopt;
  a.port = colon == authority.npos ? (a.scheme == "https" ? 443 : 80) : PortOf(authority.substr(colon + 1));
  if (!a.port) return std::nullopt;
  a.path = std::string(rest.substr(0, rest.find_first_of("?#")));
  if (a.path.empty()) a.path = "/";
  return a;
}

bool IsAppAddress(std::string_view s) {
  auto a = ParseAddress(s);
  return a && (a->scheme == "https" || IsLoopback(a->host));
}

// ---- settings -------------------------------------------------------------------------------------------------------

std::string Config::DeskOrigin() const { auto a = ParseAddress(desk); return a ? a->Origin() : ""; }

std::vector<std::string> Config::HostNames() const {
  std::vector<std::string> names;
  for (auto& h : hosts) {
    auto host = Lower(std::string_view(h).substr(0, h.find(':')));
    if (std::find(names.begin(), names.end(), host) == names.end()) names.push_back(host);
  }
  return names;
}

std::optional<Config> ParseConfig(std::string_view text, std::string& problem) {
  if (text.starts_with("\xEF\xBB\xBF")) text.remove_prefix(3);
  auto json = Json::Read(text);
  auto no = [&](const char* why) { problem = why; return std::nullopt; };
  if (!json || json->kind != Json::kObject) return no("not valid JSON");
  Config c;
  auto take = [&](const char* name, std::string& out) {
    auto v = json->Find(name);
    if (!v) return true;
    if (v->kind != Json::kString) return false;
    out = v->string;
    return true;
  };
  auto list = [&](const char* name, std::vector<std::string>& out) { auto v = json->Find(name); return !v || Texts(*v, 100, 500, out); };
  if (!take("desk", c.desk) || !take("control_url", c.control_url) || !take("approval_url", c.approval_url) ||
      !take("sign_in_site", c.sign_in_site) || !take("chat_site", c.chat_site) || !take("call_server", c.call_server) || !take("product", c.product) || !take("name", c.name) || !list("sites", c.sites) || !list("hosts", c.hosts) ||
      !list("support_admins", c.support_admins))
    return no("a setting is not of the right kind");
  if (!IsAppAddress(c.desk)) return no("desk is not an https address");
  auto site = [](std::string& s) {
    auto a = ParseAddress(s);
    if (!a || !IsAppAddress(s) || a->path != "/" || s.find_first_of("?#") != s.npos) return false;
    s = a->Origin();
    return true;
  };
  for (auto& s : c.sites) if (!site(s)) return no("sites holds something that is not https://name");
  if (c.chat_site.empty() != c.call_server.empty()) return no("chat_site and call_server: one without the other");
  if (!c.chat_site.empty()) {
    if (!site(c.chat_site)) return no("chat_site is not https://name");
    if (std::find(c.sites.begin(), c.sites.end(), c.chat_site) == c.sites.end()) return no("chat_site is not one of sites");
    // Camera and microphone are for Chat alone, and the site's name is all that tells it apart.
    if (c.chat_site == c.DeskOrigin()) return no("chat_site is the Desk's own");
    size_t colon = c.call_server.find(':');
    if (colon == c.call_server.npos || !PortOf(std::string_view(c.call_server).substr(colon + 1)) || !IsPrivateNetwork(std::string_view(c.call_server).substr(0, colon)))
      return no("call_server is not 100.x.y.z:port");
    if (!c.HasNode()) return no("call_server without control_url");
  }
  c.sites.push_back(c.DeskOrigin());
  if (!c.sign_in_site.empty()) {
    if (!site(c.sign_in_site)) return no("sign_in_site is not https://name");
    if (c.sign_in_site == c.chat_site) return no("chat_site is the sign-in site");
    auto a = ParseAddress(c.sign_in_site);
    auto entry = a->host + ":" + std::to_string(a->port) + "=";
    if (std::none_of(c.hosts.begin(), c.hosts.end(), [&](auto& h) { return Lower(h).starts_with(entry); })) return no("hosts does not hold sign_in_site");
    c.sites.push_back(c.sign_in_site);
  }
  auto number = [&](const char* name, int least, int most, int& out) {
    auto v = json->Find(name);
    auto n = v ? v->Whole(least, most) : out;
    if (n) out = *n;
    return n.has_value();
  };
  if (!number("offline_hours", 0, 12, c.offline_hours)) return no("offline_hours is not 0 to 12");
  if (!number("support_consent_seconds", 10, 120, c.support_consent_seconds)) return no("support_consent_seconds is not 10 to 120");
  if (!number("support_session_minutes", 5, 480, c.support_session_minutes)) return no("support_session_minutes is not 5 to 480");
  if (!c.HasNode()) {
    if (!c.hosts.empty()) return no("hosts without control_url");
    return c;
  }
  if (!IsAppAddress(c.control_url)) return no("control_url is not https");
  // The node takes the Desk's place on the network from these two, and refuses to start without them.
  auto approval = ParseAddress(c.approval_url);
  if (!approval || !IsAppAddress(c.approval_url) || approval->Origin() != c.DeskOrigin() || approval->path == "/") return no("approval_url is not an address of the Desk");
  if (c.hosts.empty()) return no("control_url without hosts");
  for (auto& h : c.hosts) {
    size_t equal = h.find('='), a = h.find(':'), b = h.rfind(':');
    if (equal == h.npos || a == h.npos || a > equal || b < equal || !IsHostName(Lower(h.substr(0, a))) || !PortOf(h.substr(a + 1, equal - a - 1)) ||
        !PortOf(h.substr(b + 1)) || !IsPrivateNetwork(std::string_view(h).substr(equal + 1, b - equal - 1)))
      return no("hosts holds an entry that is not name:port=100.x.y.z:port");
  }
  auto names = c.HostNames();
  if (std::find(names.begin(), names.end(), ParseAddress(c.desk)->host) == names.end()) return no("hosts does not hold the Desk's name");
  return c;
}

// ---- where the window may go ----------------------------------------------------------------------------------------

Go Decide(const Config& config, const Move& move) {
  std::string_view s = move.address;
  if (s == "about:blank" || s == "about:blank#blocked" || (move.frame && s == "about:srcdoc")) return Go::kLoad;
  // The engine's own PDF reader, inside a page, and the picture in its print window. No web page can load the others.
  if (move.frame && (s.starts_with("chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai/") || s.starts_with("chrome-untrusted://print/") ||
                     s.starts_with("chrome://print/"))) return Go::kLoad;
  bool blob = s.starts_with("blob:");
  auto a = ParseAddress(blob ? s.substr(5) : s);
  if (!a) return Go::kBlock;
  if (std::find(config.sites.begin(), config.sites.end(), a->Origin()) != config.sites.end()) return Go::kLoad;
  if (blob || !move.click || move.redirect || IsLoopback(a->host) || a->host == "wc.invalid") return Go::kBlock;
  return Go::kOutside;
}

std::string Kind(const Config& config, std::string_view s) {
  auto a = ParseAddress(s.starts_with("blob:") ? s.substr(5) : s);
  if (!a) return "outside";
  auto origin = a->Origin();
  if (origin == config.DeskOrigin()) return "desk";
  if (origin == config.sign_in_site) return "sign-in site";
  if (origin == "https://wc.invalid") return "own page";
  auto at = std::find(config.sites.begin(), config.sites.end(), origin);
  return at == config.sites.end() ? "outside" : "own site " + std::to_string(at - config.sites.begin() + 1);
}

bool MayDownload(const Config& config, std::string_view s) {
  if (s.starts_with("data:")) return true;     // it is in the page already; nothing is fetched
  auto a = ParseAddress(s.starts_with("blob:") ? s.substr(5) : s);
  return a && std::find(config.sites.begin(), config.sites.end(), a->Origin()) != config.sites.end();
}

namespace {
// The Desk's rule for "#open:" and "?open=": a page of the business system, without a space or a backslash.
bool IsDeskPath(std::string_view p) {
  if (p.size() > 4000 || std::any_of(p.begin(), p.end(), [](unsigned char c) { return c <= ' ' || c == '\\' || c == 0x7F; })) return false;
  return p.starts_with("/desk/") || p == "/insights" || p.starts_with("/insights/") || p.starts_with("/insights?");
}

std::string Decoded(std::string_view s, bool plus) {
  auto digit = [](char c) { return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1; };
  std::string out;
  for (size_t i = 0; i < s.size(); i++) {
    if (s[i] == '%' && i + 2 < s.size() && digit(s[i + 1]) >= 0 && digit(s[i + 2]) >= 0) { out += char(digit(s[i + 1]) * 16 + digit(s[i + 2])); i += 2; }
    else out += plus && s[i] == '+' ? ' ' : s[i];
  }
  return out;
}
}  // namespace

std::optional<Link> LinkOf(const Config& config, std::string_view s) {
  auto a = ParseAddress(s);
  if (!a || std::find(config.sites.begin(), config.sites.end(), a->Origin()) == config.sites.end()) return std::nullopt;
  std::string rest(s.substr(std::min(s.size(), s.find_first_of("/?#", a->scheme.size() + 3))));
  if (!rest.starts_with('/')) rest.insert(0, 1, '/');
  if (rest.size() > 4000 || std::any_of(rest.begin(), rest.end(), [](unsigned char c) { return c <= ' ' || c == '\\' || c == 0x7F; })) return std::nullopt;
  if (a->Origin() != config.DeskOrigin()) {
    if (a->Origin() == config.sign_in_site || rest.starts_with("//")) return std::nullopt;
    return Link{a->Origin(), rest};
  }
  // The business system's old addresses, which it only sends on.
  if (rest.starts_with("/app/")) rest.replace(0, 5, "/desk/");
  if (IsDeskPath(rest)) return Link{"", rest};
  auto bare = [](std::string p) { while (p.size() > 1 && p.back() == '/') p.pop_back(); return p; };
  if (bare(a->path) != bare(ParseAddress(config.desk)->path)) return std::nullopt;
  size_t hash = rest.find('#'), query = rest.find('?');
  auto after = hash == rest.npos ? std::string() : rest.substr(hash + 1);
  if (after.starts_with("open:") && IsDeskPath(std::string_view(after).substr(5))) return Link{"", after.substr(5)};
  if (query < hash) {
    std::string_view asked = std::string_view(rest).substr(query + 1, hash == rest.npos ? rest.npos : hash - query - 1);
    while (!asked.empty()) {
      auto one = asked.substr(0, asked.find('&'));
      asked.remove_prefix(std::min(asked.size(), one.size() + 1));
      if (auto to = Decoded(one.starts_with("open=") ? one.substr(5) : "", true); IsDeskPath(to)) return Link{"", to};
    }
  }
  return Link{};
}

bool LeavesDesk(const Config& config, std::string_view address) {
  auto a = ParseAddress(address);
  if (!a) return false;
  if (a->Origin() != config.DeskOrigin()) return a->Origin() == config.sign_in_site;
  return a->path == "/login" || a->path.starts_with("/login/") || a->path == "/logout" || a->path.starts_with("/api/") || address.find("cmd=web_logout") != address.npos;
}

bool TakenLink(const Config& config, const std::string& address, std::optional<std::string> from) {
  if (address.starts_with("about:") || address.starts_with("blob:") || Decide(config, {address, from.has_value(), true, false}) != Go::kLoad || LeavesDesk(config, address)) return false;
  if (!from) return true;
  auto here = ParseAddress(*from), to = ParseAddress(address);
  if (!here || !to || here->Origin() == to->Origin() || LeavesDesk(config, *from)) return false;
  auto link = LinkOf(config, address);
  return link && !link->path.empty();
}

bool IsFile(std::string_view type, std::string_view disposition) {
  if (Lower(disposition.substr(0, 10)) == "attachment") return true;
  auto t = Lower(type.substr(0, type.find(';')));
  return !t.empty() && t != "text/html" && t != "application/xhtml+xml";
}

// ---- keys -----------------------------------------------------------------------------------------------------------

namespace {
constexpr int kTab = 0x09, kEscape = 0x1B, kSpace = 0x20, kPageUp = 0x21, kPageDown = 0x22, kHomeKey = 0x24, kDelete = 0x2E, kF1 = 0x70, kF4 = 0x73,
              kF5 = 0x74, kF6 = 0x75, kF10 = 0x79, kF11 = 0x7A, kF12 = 0x7B, kRefresh = 0xA6;
constexpr int kAboveTab = 0x29;      // the scan code of the key above Tab, whatever is printed on it
bool In(int key, std::string_view keys) { return key < 128 && keys.find(char(key)) != keys.npos; }
}  // namespace

std::string_view DeskWord(const Key& k) {
  if (k.ctrl == k.alt) return "";
  if (k.ctrl) return k.scan == kAboveTab ? (k.shift ? "app-previous" : "app-next") : k.code == kTab ? (k.shift ? "tab-previous" : "tab-next") : "";
  return k.shift ? "" : k.code == kSpace ? "commands" : k.code == kHomeKey ? "home" : "";
}

KeyAction Route(const Key& k) {
  // Nowhere: the window never closes by a key, and no page loads again.
  if ((k.code == kF4 && k.alt) || (k.code == kF5 && !k.alt) || k.code == kRefresh) return KeyAction::kNothing;
  // Ctrl+Alt is AltGr on many keyboards: it types characters.
  if (k.ctrl && k.alt) return KeyAction::kDefault;
  if (!DeskWord(k).empty()) return KeyAction::kDesk;
  if (k.ctrl) {
    if (k.code == 'R' || (k.code == 'N' && !k.shift)) return KeyAction::kNothing;
    // The page's (the editor's sheets); the engine would look for tabs of its own.
    if (k.code == kPageUp || k.code == kPageDown) return KeyAction::kPageOnly;
    if (k.code == kF4 || (k.code == kDelete && k.shift) || In(k.code, "123456789")) return KeyAction::kPageOnly;
    // The browser's new window, tab, close, history, downloads, bookmark, address box, source, open and save. A page may
    // want any of them: Ctrl+S saves in the Desk.
    if (In(k.code, "NTWHJDLKEUOS")) return KeyAction::kPageOnly;
    if (k.shift && In(k.code, "ABCIM")) return KeyAction::kPageOnly;
    return KeyAction::kDefault;
  }
  if (k.alt) {
    if (k.code == kSpace) return KeyAction::kNothing;      // with Shift: Windows' menu of the window
    // Alt+PageUp / Alt+PageDown are the editor's (sheets): untouched.
    return In(k.code, "DEF") ? KeyAction::kPageOnly : KeyAction::kDefault;
  }
  if (k.code == kF1 || k.code == kF6 || k.code == kF10 || k.code == kF11 || k.code == kF12 || (k.shift && k.code == kEscape)) return KeyAction::kPageOnly;
  return KeyAction::kDefault;
}

uint32_t KeyHold::Start(std::string_view word, uint64_t now) {
  text_.clear();
  box_ = word == "commands";
  asked_ = false;
  if (!box_ && !word.starts_with("app-")) return number_ = 0;
  at_ = now;
  return number_ = ++last_;
}

bool KeyHold::Passes(int code) {
  return (code >= 0x10 && code <= 0x12) || (code >= 0xA0 && code <= 0xA5) || code == 0x14 || code == 0x90 || code == 0x91 || code == 0x5B || code == 0x5C;
}

void KeyHold::Type(wchar_t c) {
  if (box_ && c >= 0x20 && c != 0x7F && !(c >= 0x80 && c < 0xA0) && text_.size() < 200) text_ += c;
}

KeyHold::Next KeyHold::Said(std::string_view number, std::string_view state, bool desk_focused, uint64_t now) {
  if (!Holds(now) || number != std::to_string(number_)) return kDone;      // an answer to a key before this one, or too late
  bool there = box_ ? state == "box" && desk_focused : state == "desk" && desk_focused;
  // The switcher was quick, or there is nothing to switch to: one more turn, so that the engine knows about the new frame.
  if (!box_ && state == "page") there = std::exchange(asked_, true);
  if (state != "free" && !there) return kAsk;
  if (state != "free" && !text_.empty()) return kType;
  number_ = 0;
  text_.clear();
  return kDone;
}

bool FileRequests::Asked(const std::string& address) {
  if (closed_) return false;
  if (!address.starts_with("data:")) asked_.insert(address);      // that one is in the page already, and may be very long
  return true;
}

bool FileRequests::Came(const std::string& first, const std::string& last) {
  Failed(first, last);
  return !(before_.erase(first) + before_.erase(last)) && !closed_;
}

void FileRequests::Failed(const std::string& first, const std::string& last) {
  asked_.erase(first);
  asked_.erase(last);
}

void FileRequests::SignedOut(bool page_stays) {
  before_.merge(asked_);
  asked_.clear();
  closed_ = page_stays;
}

KeyNames NamesOf(const Key& k) {
  if (k.code >= 'A' && k.code <= 'Z') return {std::string(1, char(k.shift ? k.code : k.code + 32)), std::string("Key") + char(k.code)};
  if (k.code >= '0' && k.code <= '9') return {std::string(1, char(k.code)), std::string("Digit") + char(k.code)};
  if (k.code >= kF1 && k.code <= kF12) { auto f = "F" + std::to_string(k.code - kF1 + 1); return {f, f}; }
  switch (k.code) {
    case kTab: return {"Tab", "Tab"};
    case kEscape: return {"Escape", "Escape"};
    case kDelete: return {"Delete", "Delete"};
    case kPageUp: return {"PageUp", "PageUp"};
    case kPageDown: return {"PageDown", "PageDown"};
  }
  return {"Unidentified", ""};
}

// ---- the proxy to the node -----------------------------------------------------------------------------------------

bool ProxyRule::Covers(std::string_view host) const {
  if (host.ends_with('.')) host.remove_suffix(1);
  return std::find(hosts_.begin(), hosts_.end(), Lower(host)) != hosts_.end();
}

std::string ProxyRule::Script() const {
  Json list = Json::Object();
  for (auto& h : hosts_) list.Set(h, 1);
  return "function FindProxyForURL(url, host) { var h = " + list.Write() + "; host = host.toLowerCase().replace(/\\.$/, '');" +
         " return h.hasOwnProperty(host) ? 'PROXY 127.0.0.1:" + std::to_string(open() ? port_ : kDeadPort) + "' : 'DIRECT'; }";
}

std::string ProxyRule::ScriptAddress() const { return "data:application/x-ns-proxy-autoconfig;base64," + Base64(Script()); }

std::optional<std::string> ProxyRule::Answer(bool is_proxy, std::string_view host, int port, std::string_view realm, std::string_view scheme) {
  if (!open() || !is_proxy || host != "127.0.0.1" || port != port_ || realm != "wc" || Lower(scheme) != "basic" || ++answers_ > 200) return std::nullopt;
  return password_;
}

std::string Base64(std::string_view in) {
  static constexpr char kSigns[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  std::string out;
  for (size_t i = 0; i < in.size(); i += 3) {
    unsigned n = (unsigned char)in[i] << 16;
    if (i + 1 < in.size()) n |= (unsigned char)in[i + 1] << 8;
    if (i + 2 < in.size()) n |= (unsigned char)in[i + 2];
    out += kSigns[n >> 18];
    out += kSigns[n >> 12 & 63];
    out += i + 1 < in.size() ? kSigns[n >> 6 & 63] : '=';
    out += i + 2 < in.size() ? kSigns[n & 63] : '=';
  }
  return out;
}

// ---- calls ----------------------------------------------------------------------------------------------------------

bool IsChat(const Config& config, std::string_view address) {
  auto a = ParseAddress(address);
  return a && !config.chat_site.empty() && a->Origin() == config.chat_site;
}

Capture MayCapture(const Config& config, std::string_view origin, unsigned asked) {
  constexpr unsigned kDevices = 1 | 2, kScreen = 8, kSound = 4;
  if (!asked || !IsChat(config, origin)) return Capture::kNo;
  if (!(asked & ~kDevices)) return Capture::kGive;
  // The PC's sound only together with a picture that was picked; never mixed with the camera or the microphone.
  return (asked & kScreen) && !(asked & ~(kScreen | kSound)) ? Capture::kPick : Capture::kNo;
}

// ---- the node's lines ----------------------------------------------------------------------------------------------

std::string NodeHello(const Config& config, const NodeStart& start) {
  Json j = Json::Object();
  j.Set("t", "config").Set("v", 1).Set("proxy_password", start.proxy_password).Set("helper_token", start.helper_token);
  j.Set("control_url", config.control_url).Set("state_dir", start.state_dir).Set("hosts", Json::Strings(config.hosts));
  j.Set("device_name", start.device_name).Set("downloads_dir", start.downloads_dir).Set("approval_url", config.approval_url);
  j.Set("support_admins", Json::Strings(config.support_admins)).Set("support_consent_seconds", config.support_consent_seconds);
  j.Set("support_session_minutes", config.support_session_minutes);
  if (!config.call_server.empty()) j.Set("call_server", config.call_server).Set("call_password", start.call_password);
  return j.Write();
}

NodeSays ParseNodeLine(std::string_view line) {
  NodeSays s;
  if (line.size() > 64 * 1024) return s;
  auto j = Json::Read(line);
  if (!j || j->kind != Json::kObject) return s;
  auto t = j->Text("t").value_or("");
  auto text = [&](const char* name, size_t most) { return Cut(j->Text(name).value_or(""), most); };
  if (t == "state") {
    s.state = text("state", 40);
    s.code = text("code", 80);
    if (s.state == "starting" || s.state == "needs_approval" || s.state == "connected" || s.state == "lost" || s.state == "failed") s.what = NodeSays::kState;
  } else if (t == "ports") {
    auto a = j->Find("proxy"), b = j->Find("helper"), c = j->Find("calls");
    s.proxy = a ? a->Whole(1024, 65535).value_or(0) : 0;
    s.helper = b ? b->Whole(1024, 65535).value_or(0) : 0;
    s.calls = c ? c->Whole(1024, 65535).value_or(0) : 0;
    if (s.proxy) s.what = NodeSays::kPorts;
  } else if (t == "support_ask" || t == "support_started" || t == "support_ended") {
    s.id = text("id", 200);
    s.name = text("name", 200);
    if (!s.id.empty()) s.what = t == "support_ask" ? NodeSays::kSupportAsk : t == "support_started" ? NodeSays::kSupportStarted : NodeSays::kSupportEnded;
  }
  return s;
}

int RestartPause(int failures) {
  static constexpr int kPauses[] = {1, 2, 5, 15, 30, 60};
  return kPauses[std::clamp(failures, 0, 5)];
}

// ---- what the Desk and our pages may say ---------------------------------------------------------------------------

const wchar_t* NoticeText(std::string_view kind) {
  if (kind == "approval") return L"An approval is waiting for you.";
  if (kind == "mail") return L"You have new mail.";
  if (kind == "chat") return L"You have a new chat message.";
  if (kind == "task") return L"A task is overdue.";
  if (kind == "file") return L"Someone wants to send you a file.";
  if (kind == "signin") return L"Sign in again to keep getting notifications.";
  return nullptr;
}

Call ParseDeskCall(std::string_view name, std::string_view args) {
  Call bad, c;
  if (args.size() > kCallMost) return bad;
  auto j = Json::Read(args);
  if (!j || j->kind != Json::kArray) return bad;
  auto& a = j->array;
  if (name == "hello" && a.empty()) { c.what = Call::kHello; return c; }
  if (name == "signedOut" && a.empty()) { c.what = Call::kSignedOut; return c; }
  if (name == "lock" && a.empty()) { c.what = Call::kLock; return c; }
  if (name == "held" && a.size() == 2 && a[0].kind == Json::kString && a[1].kind == Json::kString && !a[0].string.empty() && a[0].string.size() <= 10 &&
      std::all_of(a[0].string.begin(), a[0].string.end(), [](char d) { return d >= '0' && d <= '9'; }) &&
      (a[1].string == "box" || a[1].string == "desk" || a[1].string == "page" || a[1].string == "free")) {
    c.what = Call::kHeld;
    c.id = a[0].string;
    c.text = a[1].string;
    return c;
  }
  if (name == "restartForUpdate" && a.empty()) { c.what = Call::kRestart; return c; }
  if (name == "notify" && a.size() == 2 && a[0].kind == Json::kString && NoticeText(a[0].string)) {
    auto n = a[1].Whole(0, 1000000);
    if (!n) return bad;
    c.what = Call::kNotify;
    c.text = a[0].string;
    c.count = *n;
    return c;
  }
  if (name == "unsaved" && a.size() == 1 && Texts(a[0], 50, 80, c.names)) { c.what = Call::kUnsaved; return c; }
  if (name == "keepOffline" && a.size() == 2 && Lines(a[0], c.inbox) && Lines(a[1], c.tasks)) { c.what = Call::kKeepOffline; return c; }
  return bad;
}

namespace {
struct PageActs { std::string_view page, acts; };
constexpr PageActs kPages[] = {
    {"start", ""}, {"approval", ""}, {"signin-failed", " sign_in "}, {"no-bluetooth", " bluetooth_settings "}, {"offline", ""},
    {"too-old", " update_now retry "}, {"not-set-up", " close "}, {"paused", " close "}, {"support-ask", " allow decline "}, {"support-bar", " end_support "},
    {"unsaved", " keep_working close_anyway "}, {"download", " open_file show_file "}};
}  // namespace

bool IsPage(std::string_view name) {
  return std::any_of(std::begin(kPages), std::end(kPages), [&](auto& p) { return p.page == name; });
}

bool SupportQuestion::Counts(bool allow, std::string_view shown_id, uint64_t now) const {
  if (id_.empty() || shown_id != id_) return false;
  return !allow || (shown_ && now - *shown_ >= kWait);
}

bool AtSignIn(const Config& config, std::string_view address) {
  auto a = ParseAddress(address);
  if (!a || config.sign_in_site.empty() || a->Origin() != config.sign_in_site) return false;
  return config.sign_in_site != config.DeskOrigin() || a->path == "/login" || a->path.starts_with("/login/");
}

bool OutsideRule::Take(uint64_t now) {
  // After 6 seconds what the engine calls the person's own must be a newer click or key, seen here or not: a screen
  // reader follows a link without either. A double click is one.
  if (last_ && (now - *last_ <= 700 || (!fresh_ && now - *last_ < 6000))) return false;
  fresh_ = false;
  last_ = now;
  return true;
}

bool SignInFailed(const Config& config, std::string_view address, int status) {
  auto a = ParseAddress(address);
  if (!a) return false;
  bool refused = status >= 400 && status < 500;
  if (a->Origin() != config.DeskOrigin()) return refused && AtSignIn(config, address);
  if (a->path == "/login" || a->path.starts_with("/login/")) return refused;
  // Where the sign-in service sends the person back to; it says so in the address when it was refused or cancelled.
  if (!a->path.starts_with("/api/method/") || a->path.find(".oauth2_logins.") == a->path.npos) return false;
  auto end = address.substr(0, address.find('#'));
  return refused || end.find("?error=") != end.npos || end.find("&error=") != end.npos;
}

Call ParsePageCall(std::string_view page, std::string_view name, std::string_view args) {
  Call bad, c;
  if (args.size() > 2000) return bad;
  auto j = Json::Read(args);
  if (!j || j->kind != Json::kArray) return bad;
  if (name == "hello" && j->array.empty()) { c.what = Call::kHello; return c; }
  bool question = page == "support-ask";
  if (name != "act" || j->array.size() != (question ? 2 : 1) || j->array[0].kind != Json::kString || j->array[0].string.empty() ||
      j->array[0].string.find(' ') != std::string::npos)
    return bad;
  if (question) {
    if (j->array[1].kind != Json::kString || j->array[1].string.empty()) return bad;
    c.id = j->array[1].string;
  }
  for (auto& p : kPages)
    if (p.page == page && p.acts.find(" " + j->array[0].string + " ") != p.acts.npos) {
      c.what = Call::kAct;
      c.text = j->array[0].string;
      return c;
    }
  return bad;
}

std::string PageFileType(std::string_view file) {
  size_t dot = file.rfind('.');
  if (dot == file.npos || dot == 0 || file.size() > 60) return "";
  auto stem = file.substr(0, dot), end = file.substr(dot);
  if (!std::all_of(stem.begin(), stem.end(), [](char c) { return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-'; })) return "";
  return end == ".html" ? "text/html" : end == ".css" ? "text/css" : end == ".js" ? "text/javascript" : end == ".svg" ? "image/svg+xml" : "";
}

bool Notices::Tell(const std::string& kind, int count, bool away) {
  for (auto& [k, n] : seen_)
    if (k == kind) {
      bool grew = count > n;
      n = count;
      return grew && away;
    }
  seen_.emplace_back(kind, count);
  return count > 0 && away;
}

// ---- the last copy ---------------------------------------------------------------------------------------------------

void OfflineCopy::Keep(std::vector<Line> inbox, std::vector<Line> tasks, uint64_t now) {
  Clear();
  inbox_ = std::move(inbox);
  tasks_ = std::move(tasks);
  at_ = now;
}

void OfflineCopy::Clear() {
  for (auto* list : {&inbox_, &tasks_}) {
    for (auto& l : *list) { Wipe(l.title); Wipe(l.detail); }
    list->clear();
  }
}

void OfflineCopy::Check(uint64_t now, int hours) {
  if (now < at_ || now - at_ >= uint64_t(hours) * 3600 * 1000) Clear();
}

Json OfflineCopy::Items() const {
  auto list = [](const std::vector<Line>& lines) {
    Json out = Json::Array();
    for (auto& l : lines) { Json o = Json::Object(); o.Set("title", l.title).Set("detail", l.detail); out.array.push_back(std::move(o)); }
    return out;
  };
  Json out = Json::Object();
  out.Set("inbox", list(inbox_)).Set("tasks", list(tasks_));
  return out;
}

// ---- files and versions ----------------------------------------------------------------------------------------------

std::wstring DownloadTarget(const std::wstring& folder, std::wstring_view suggested, const std::function<bool(const std::wstring&)>& taken) {
  size_t slash = suggested.find_last_of(L"/\\");
  std::wstring name(slash == suggested.npos ? suggested : suggested.substr(slash + 1));
  for (auto& c : name)
    if (c < 32 || std::wstring_view(L"<>:\"|?*").find(c) != std::wstring_view::npos || (c >= 0x202A && c <= 0x202E) || (c >= 0x2066 && c <= 0x2069)) c = L'_';
  while (!name.empty() && (name.back() == L'.' || name.back() == L' ')) name.pop_back();
  while (!name.empty() && name.front() == L' ') name.erase(0, 1);
  if (name.find_first_not_of(L"_.") == name.npos) name = L"download";
  std::wstring first = name.substr(0, name.find(L'.'));
  while (!first.empty() && first.back() == L' ') first.pop_back();
  for (auto& c : first) if (c >= L'a' && c <= L'z') c -= 32;
  bool numbered = first.size() == 4 && (first.starts_with(L"COM") || first.starts_with(L"LPT")) &&
                  ((first[3] >= L'0' && first[3] <= L'9') || first[3] == 0xB9 || first[3] == 0xB2 || first[3] == 0xB3);
  if (numbered || first == L"CON" || first == L"PRN" || first == L"AUX" || first == L"NUL" || first == L"CONIN$" || first == L"CONOUT$") name.insert(0, 1, L'_');
  size_t dot = name.rfind(L'.');
  std::wstring stem = name, end;
  if (dot != name.npos && dot > 0 && name.size() - dot <= 20) { stem = name.substr(0, dot); end = name.substr(dot); }
  if (stem.size() > 120) stem.resize(120);
  while (end.empty() && (stem.back() == L'.' || stem.back() == L' ')) stem.pop_back();     // the cut may have left one
  for (int i = 0;; i++) {
    auto path = folder + L"\\" + stem + (i ? L" (" + std::to_wstring(i) + L")" : L"") + end;
    if (!taken(path)) return path;
  }
}

static std::wstring Small(std::wstring_view s) {
  std::wstring out(s);
  for (auto& c : out) if (c >= L'A' && c <= L'Z') c += 32;
  return out;
}

static std::wstring WindowsName(std::wstring_view path) {
  auto name = path.substr(path.find_last_of(L"/\\") + 1);      // npos + 1 is 0
  name = name.substr(0, name.find(L':'));
  while (!name.empty() && (name.back() == L'.' || name.back() == L' ')) name.remove_suffix(1);
  return Small(name);
}

std::wstring FileType(std::wstring_view path) {
  auto name = WindowsName(path);
  auto dot = name.rfind(L'.');
  return dot == name.npos ? L"" : name.substr(dot + 1);
}

// The types LocalSend takes, without doc, xls, ppt, odt, ods and odp: those can hold macros.
bool MayOpen(std::wstring_view path) {
  static const std::set<std::wstring> types{L"pdf", L"txt", L"csv", L"rtf", L"md", L"docx", L"xlsx", L"pptx",
                                            L"jpg", L"jpeg", L"png", L"gif", L"webp", L"heic", L"heif", L"bmp", L"tif", L"tiff"};
  return types.contains(FileType(path));
}

// Shortcuts, libraries, saved searches, themes and a folder's own settings: each names an icon, a picture or a place, and
// that may be on somebody's server. Microsoft has closed one after the other since 2024, and some fixes were passed again
// (sources in the README), so no fix is relied on here.
bool ReachesOut(std::wstring_view path) {
  static const std::set<std::wstring> types{L"lnk", L"url", L"scf", L"pif", L"website", L"library-ms", L"search-ms", L"searchconnector-ms",
                                            L"theme", L"themepack", L"deskthemepack",
                                            L"download"};     // the engine's own new name for a lnk, url, scf or local file
  auto type = FileType(path);
  return types.contains(type) || type.starts_with(L'{') || WindowsName(path) == L"desktop.ini";     // {...}: a place in Windows by its number
}

bool WeakensUs(std::wstring_view variable) {
  auto name = Small(variable);
  static const std::set<std::wstring> names{
      L"sslkeylogfile",                                // the keys of every connection into a file; the node's library reads it too
      L"chrome_log_file", L"chrome_headless",          // the engine's log elsewhere; its behaviour for automatic tests
      L"google_api_key", L"google_default_client_id", L"google_default_client_secret",
      L"breakpad_dump_location", L"icu_data", L"godebug"};
  if (names.contains(name)) return true;
  // Crash reports to an address; drivers, layers and dumps for the graphics libraries: "layers" are DLLs that they load.
  for (auto start : {L"cef_crash_reporter_", L"vk_", L"angle_", L"dawn_"}) if (name.starts_with(start)) return true;
  return false;
}

int CompareVersions(std::string_view a, std::string_view b) {
  auto next = [](std::string_view& s) {
    long long n = 0;
    size_t i = 0;
    while (i < s.size() && s[i] >= '0' && s[i] <= '9' && i < 9) n = n * 10 + (s[i++] - '0');
    s.remove_prefix(std::min(s.size(), i + 1));
    return n;
  };
  if (a.starts_with('v')) a.remove_prefix(1);
  if (b.starts_with('v')) b.remove_prefix(1);
  while (!a.empty() || !b.empty()) {
    auto x = next(a), y = next(b);
    if (x != y) return x < y ? -1 : 1;
  }
  return 0;
}

bool IsTooOld(std::string_view json, std::string_view version, std::string_view today) {
  auto j = Json::Read(json);
  if (!j) return false;
  auto least = j->Text("version"), after = j->Text("after");
  if (!least || least->empty() || !after || after->size() != 10 || (*after)[4] != '-' || (*after)[7] != '-') return false;
  return CompareVersions(version, *least) < 0 && today > *after;
}

std::optional<std::string> ReadyVersion(std::string_view json, std::string_view version) {
  auto j = Json::Read(json);
  auto v = j ? j->Text("version") : std::nullopt;
  if (!v || v->empty() || v->size() > 24 || !std::all_of(v->begin(), v->end(), [](char c) { return c == '.' || (c >= '0' && c <= '9'); })) return std::nullopt;
  return CompareVersions(*v, version) > 0 ? v : std::nullopt;
}

bool PauseWait::Waits(bool pause, bool open, uint64_t now, uint64_t seconds) {
  if (!pause) { since_.reset(); return false; }
  if (!open) return false;
  if (!since_) since_ = now;
  return !Over(now, seconds);
}

std::optional<PauseTry> PauseTry::Read(std::string_view json) {
  auto j = Json::Read(json);
  auto good = j ? j->Text("good") : std::nullopt, until = j ? j->Text("until") : std::nullopt;
  if (!good || !until) return std::nullopt;
  return PauseTry{*good, *until};
}

std::string PauseTry::Write() const { return Json::Object().Set("good", good).Set("until", until).Write(); }

bool PauseTry::StartsAway(int64_t now) const {
  int64_t end = 0;
  auto r = std::from_chars(until.data(), until.data() + until.size(), end);
  // Not further ahead than we ever write it: the PC's clock may have been set back.
  return !until.empty() && r.ec == std::errc() && r.ptr == until.data() + until.size() && now < end && end - now <= kStartsAwaySeconds;
}

std::string LastGood(std::string_view json) {
  auto j = Json::Read(json);
  auto good = j ? j->Text("last_good") : std::nullopt;
  return good && good->size() <= 40 ? *good : "";
}

}  // namespace wc
