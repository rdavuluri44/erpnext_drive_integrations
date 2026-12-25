// Unit tests of the app's rules, without CEF. Ends with 1 when any is wrong.
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <set>

#include "core/core.h"
#include "win/win.h"

using namespace wc;

namespace wc { Bluetooth ReadBluetooth() { return Bluetooth::kUnknown; } }

static int g_done = 0, g_wrong = 0;
#define CHECK(x) do { g_done++; if (!(x)) { g_wrong++; printf("WRONG line %d: %s\n", __LINE__, #x); } } while (0)

static KeyAction R(int key, std::string_view held) {
  return Route({key, held.find('c') != held.npos, held.find('a') != held.npos, held.find('s') != held.npos});
}

static void Keys() {
  constexpr int kTab = 9, kSpace = 0x20, kUp = 0x21, kDown = 0x22, kHome = 0x24, kF4 = 0x73, kF5 = 0x74;
  // The Desk's own keys, each with its word.
  auto word = [](int key, std::string_view held, int scan = 0) {
    Key k{key, held.find('c') != held.npos, held.find('a') != held.npos, held.find('s') != held.npos, scan};
    CHECK((Route(k) == KeyAction::kDesk) == !DeskWord(k).empty());
    return DeskWord(k);
  };
  CHECK(word(kTab, "c") == "tab-next" && word(kTab, "cs") == "tab-previous");
  CHECK(word(kSpace, "a") == "commands" && word(kHome, "a") == "home");
  // The key above Tab by its place, whatever is printed on it: English, German, French, Swedish, Japanese.
  for (int code : {0xC0, 0xDC, 0xDE, 0xBF, 0xF3}) {
    CHECK(word(code, "c", 0x29) == "app-next" && word(code, "cs", 0x29) == "app-previous");
    for (auto held : {"", "s", "a", "as", "ca", "cas"}) CHECK(word(code, held, 0x29).empty());
  }
  CHECK(word(0xC0, "c", 0x27).empty());      // that sign elsewhere, as on a German or British keyboard
  for (auto held : {"", "s", "a", "as", "ca", "cas"}) CHECK(word(kTab, held).empty());
  for (auto held : {"", "s", "c", "as", "ca"}) CHECK(word(kSpace, held).empty() && word(kHome, held).empty());
  // Nobody's.
  for (auto held : {"a", "as", "ca", "cas"}) CHECK(R(kF4, held) == KeyAction::kNothing);
  for (auto held : {"", "s", "c", "cs"}) CHECK(R(kF5, held) == KeyAction::kNothing);
  for (auto held : {"c", "cs"}) CHECK(R('R', held) == KeyAction::kNothing);
  CHECK(R('N', "c") == KeyAction::kNothing && R(0xA6, "") == KeyAction::kNothing && R(kSpace, "as") == KeyAction::kNothing);
  // The editor's own keys, plain typing and Windows' own keys stay as they are.
  CHECK(R(kDown, "a") == KeyAction::kDefault);
  CHECK(R(kUp, "a") == KeyAction::kDefault);
  for (int k : {kTab, kHome, kDown, kF4, kSpace, int('N'), int('R'), 0x5B}) CHECK(R(k, "") == KeyAction::kDefault);
  CHECK(R(kTab, "s") == KeyAction::kDefault);
  CHECK(R(kHome, "c") == KeyAction::kDefault);
  CHECK(R(kTab, "a") == KeyAction::kDefault);
  // The page's, never the browser's.
  for (int k : {kUp, kDown}) CHECK(R(k, "c") == KeyAction::kPageOnly && R(k, "cs") == KeyAction::kPageOnly);
  for (char k : std::string("TWSHJDLOU")) CHECK(R(k, "c") == KeyAction::kPageOnly);
  for (char k : std::string("NTWIJC")) CHECK(R(k, "cs") == KeyAction::kPageOnly);
  for (int k : {0x7B, 0x7A, 0x70}) CHECK(R(k, "") == KeyAction::kPageOnly);
  // Copy, paste, select all, print, find, bold, italic, undo.
  for (char k : std::string("CVXAPFBIZY")) CHECK(R(k, "c") == KeyAction::kDefault);
  CHECK(R('V', "cs") == KeyAction::kDefault);
  // AltGr types characters.
  for (int k : {int('E'), int('R'), int('N'), kTab, kSpace, kHome}) CHECK(R(k, "ca") == KeyAction::kDefault);
  // Every key passed on has a name.
  for (int k = 1; k < 255; k++)
    for (auto held : {"", "c", "a", "s", "cs", "as"})
      if (R(k, held) == KeyAction::kPageOnly) CHECK(NamesOf({k, false, false, false}).key != "Unidentified");
}

static void Links() {
  std::string why;
  auto c = *ParseConfig(R"({"desk":"https://erp.example.com/place","sites":["https://sso.example.com","https://files.example.com"],"control_url":"https://net.example.com",
    "approval_url":"https://erp.example.com/announce","hosts":["erp.example.com:443=100.64.0.1:443","sso.example.com:443=100.64.0.1:443"],"sign_in_site":"https://sso.example.com"})", why);
  auto of = [&](std::string_view s) { auto l = LinkOf(c, s); return !l ? std::string("no") : l->site + "|" + l->path; };
  const std::string erp = "https://erp.example.com";
  // The same rule as the Desk's "#open:".
  CHECK(of(erp + "/desk/user/x?a=1#b") == "|/desk/user/x?a=1#b");
  CHECK(of(erp + "/insights") == "|/insights" && of(erp + "/insights/x") == "|/insights/x" && of(erp + "/insights?a") == "|/insights?a");
  CHECK(of(erp + "/app/user/x") == "|/desk/user/x");
  for (auto s : {"/desk", "/insightsx", "/files/a.pdf", "/api/method/x", "/printview?a", "/login", "/", "/desk/a b", "/desk/a\\b", "/place2", "//desk/x"}) CHECK(of(erp + s) == "no");
  CHECK(of(erp + "/desk/" + std::string(5000, 'x')) == "no");
  // The Desk's page itself, with and without a place in it.
  CHECK(of(erp + "/place") == "|" && of(erp + "/place/") == "|" && of(erp + "/place#drive") == "|" && of(erp + "/place?x=1") == "|");
  CHECK(of(erp + "/place#open:/desk/x") == "|/desk/x" && of(erp + "/place?a=1&open=%2Fdesk%2Fx%3Fy#z") == "|/desk/x?y");
  CHECK(of(erp + "/place#open:https://other.example.com/desk/") == "|" && of(erp + "/place?open=%2Fdesk%2Fa%20b") == "|" && of(erp + "/place?reopen=/desk/x") == "|");
  // Another site of ours, whole; the sign-in and everything else never.
  CHECK(of("https://files.example.com/f/1?a#b") == "https://files.example.com|/f/1?a#b" && of("https://files.example.com") == "https://files.example.com|/" && of("https://files.example.com?a") == "https://files.example.com|/?a");
  for (auto s : {"https://sso.example.com/if/user", "https://other.example.com/desk/x", "https://erp.example.com.other.example/desk/x", "http://erp.example.com/desk/x", "javascript:alert(1)", "about:blank", "",
                 "https://files.example.com//other.example.com", "blob:https://erp.example.com/1"}) CHECK(of(s) == "no");
  for (auto s : {"/login", "/login/x", "/logout", "/api/method/x", "/?cmd=web_logout"}) CHECK(LeavesDesk(c, erp + s));
  for (auto s : {"/place", "/desk/x", "/loginx", "/files/a.pdf", "/printview"}) CHECK(!LeavesDesk(c, erp + s));
  CHECK(LeavesDesk(c, "https://sso.example.com/x") && !LeavesDesk(c, "https://files.example.com/login") && !LeavesDesk(c, "about:blank"));
  // A link over the Desk is taken, one that leads an app's frame to another of our sites too; not the steps of a sign-in.
  const std::string files = "https://files.example.com";
  for (auto s : {"/desk/x", "/place", "/me", "/files/a.pdf"}) CHECK(TakenLink(c, erp + s, std::nullopt));
  CHECK(TakenLink(c, files + "/f/1", std::nullopt) && TakenLink(c, erp + "/desk/x", files + "/f") && TakenLink(c, files + "/f/1", erp + "/desk/x"));
  for (auto s : {"/login", "/api/method/x"}) CHECK(!TakenLink(c, erp + s, std::nullopt) && !TakenLink(c, erp + s, files + "/f"));
  for (auto s : {"https://sso.example.com/x", "https://other.example.com/x", "about:blank", "blob:https://erp.example.com/1", "javascript:alert(1)", ""}) CHECK(!TakenLink(c, s, std::nullopt) && !TakenLink(c, s, files + "/f"));
  CHECK(!TakenLink(c, files + "/f/2", files + "/f/1") && !TakenLink(c, erp + "/desk/y", erp + "/desk/x") && !TakenLink(c, erp + "/me", files + "/f") && !TakenLink(c, erp + "/place", files + "/f"));
  CHECK(!TakenLink(c, erp + "/desk/x", "https://sso.example.com/x") && !TakenLink(c, erp + "/desk/x", "about:blank"));
  CHECK(IsFile("application/pdf", "") && IsFile("text/html; charset=utf-8", "Attachment; filename=x") && IsFile("text/csv", "inline"));
  CHECK(!IsFile("text/html", "") && !IsFile("Text/HTML; charset=utf-8", "inline; filename=x") && !IsFile("", "") && !IsFile("application/xhtml+xml", ""));
}

static void Held() {
  using H = KeyHold;
  H h;
  CHECK(!h.Holds(5) && !h.Start("tab-next", 5) && !h.Start("home", 5) && !h.Holds(6));
  auto n = std::to_string(h.Start("commands", 1000));
  CHECK(n == "1" && h.box() && h.Holds(1000) && h.Holds(2499) && !h.Holds(2500));
  for (wchar_t c : {L'a', L'\r', L'\t', L'\x1B', L'\b', L'\x03', L' ', L'\x7F', L'\u00E4', L'b'}) h.Type(c);
  CHECK(h.Said("7", "box", true, 1100) == H::kDone && h.Holds(1100));      // an answer to another key
  CHECK(h.Said(n, "page", false, 1100) == H::kAsk && h.Said(n, "desk", true, 1100) == H::kAsk);
  CHECK(h.Said(n, "box", false, 1100) == H::kAsk);      // the engine does not know yet
  CHECK(h.Said(n, "box", true, 1200) == H::kType && h.Take() == L"a \u00E4b" && h.Holds(1200));
  h.Type(L'c');      // while those were on their way
  CHECK(h.Said(n, "box", true, 1210) == H::kType && h.Take() == L"c");
  CHECK(h.Said(n, "box", true, 1220) == H::kDone && !h.Holds(1220));
  n = std::to_string(h.Start("commands", 5000));
  h.Type(L'x');
  CHECK(h.Said(n, "free", false, 5010) == H::kDone && !h.Holds(5010) && h.Take().empty());
  h.Start("commands", 6000);
  h.Type(L'x');
  CHECK(h.Said("3", "box", true, 7500) == H::kDone);      // too late
  n = std::to_string(h.Start("app-next", 8000));
  h.Type(L'x');
  CHECK(!h.box() && h.Holds(8000) && h.Take().empty());      // no box: letters go nowhere
  CHECK(h.Said(n, "desk", false, 8010) == H::kAsk && h.Said(n, "desk", true, 8020) == H::kDone && !h.Holds(8020));
  n = std::to_string(h.Start("app-previous", 9000));
  CHECK(h.Said(n, "page", false, 9010) == H::kAsk && h.Said(n, "page", false, 9020) == H::kDone);
  h.Start("app-next", 9100);
  CHECK(!h.Start("tab-next", 9110) && !h.Holds(9110));
  for (int code : {0x10, 0x11, 0x12, 0xA0, 0xA5, 0x14, 0x5B}) CHECK(H::Passes(code));
  for (int code : {13, 9, 27, 0x20, 0x41, 0x2E, 0x74, 0xE7}) CHECK(!H::Passes(code));
  CHECK(ParseDeskCall("held", "[\"12\",\"box\"]").what == Call::kHeld && ParseDeskCall("held", "[\"12\",\"box\"]").id == "12");
  for (auto a : {"[12,\"box\"]", "[\"\",\"box\"]", "[\"1\",\"x\"]", "[\"1a\",\"box\"]", "[\"12345678901\",\"box\"]", "[\"1\"]"}) CHECK(ParseDeskCall("held", a).what == Call::kBad);
}

static void Requests() {
  FileRequests f;
  std::string a = "https://desk.example.com/a.csv", b = "https://desk.example.com/b.csv", c = "https://desk.example.com/c.csv";
  CHECK(f.Asked(a) && f.Came(a, a) && f.Asked(a) && f.Asked(b) && f.Asked(c));
  f.Failed(c, c);
  f.SignedOut(false);
  CHECK(!f.closed() && !f.Came(a, b) && f.Came(a, a) && f.Came(b, b) && f.Came(c, c));      // sent on from one to the other: one download
  CHECK(f.Asked(a));
  f.SignedOut(true);
  f.SignedOut(true);      // it may be said twice
  CHECK(f.closed() && !f.Asked(b) && !f.Came(c, c));      // the old page is still there
  f.NewPage();
  CHECK(!f.Came(a, a) && f.Asked(a) && f.Came(a, a) && f.Asked("data:text/csv,x") && f.Came("data:text/csv,x", "data:text/csv,x"));
}

static void NoHooks() {
  int files = 0;
  for (auto& f : std::filesystem::recursive_directory_iterator(std::string(WC_APP_FOLDER) + "/src")) {
    if (!f.is_regular_file()) continue;
    std::ifstream in(f.path(), std::ios::binary);
    std::string text((std::istreambuf_iterator<char>(in)), {});
    files++;
    for (auto word : {"SetWindowsHook", "RegisterHotKey", "RegisterRawInputDevices", "GetAsyncKeyState", "remote_debugging_port", "no_sandbox"})
      CHECK(text.find(word) == std::string::npos);
  }
  CHECK(files > 8);
}

static void Addresses() {
  CHECK(ParseAddress("https://ERP.example.com:443/app?x=1#y")->Origin() == "https://erp.example.com");
  CHECK(ParseAddress("https://a.example:444")->Origin() == "https://a.example:444");
  CHECK(ParseAddress("https://a.example")->path == "/");
  for (auto s : {"", "a.example", "https://", "https://u:p@a.example/", "https://a.example:0/", "https://a.example:x/", "https://a.example:70000/", "file:///C:/x",
                 "javascript:alert(1)", "https://a b/", "https://a.example\\@b.example/", "https:/a.example/"})
    CHECK(!ParseAddress(s));
  CHECK(IsAppAddress("http://localhost:8080/"));
  CHECK(!IsAppAddress("http://a.example/"));
}

static std::string With(const char* more) { return std::string("{\"desk\":\"https://erp.example.com/app\"") + more + "}"; }

static void Settings() {
  std::string why;
  std::ifstream in(std::string(WC_APP_FOLDER) + "/config.example.json", std::ios::binary);
  auto example = ParseConfig(std::string((std::istreambuf_iterator<char>(in)), {}), why);
  CHECK(example && example->HasNode() && example->offline_hours == 12 && example->support_admins.size() == 1 && example->HostNames().size() == 3 && example->sign_in_site == "https://sso.example.com" && example->chat_site == "https://chat.example.com");
  auto c = ParseConfig(With(",\"update_url\":\"https://x.example\""), why);     // the updater's own settings are in the same file
  CHECK(c && !c->HasNode() && c->offline_hours == 12 && c->sites == std::vector<std::string>{"https://erp.example.com"});
  CHECK(ParseConfig("\xEF\xBB\xBF" + With(""), why));
  CHECK(ParseConfig(With(",\"trusted_phones\":{\"serial\":1,\"phones\":[{\"key_id\":\"a\",\"key\":\"b\"}]}"), why));      // the updater's list; no update key of ours any more
  for (auto s : {"", "not json", "[]", "{}", "{\"desk\":5}", "{\"desk\":\"http://private.example\"}", "{\"desk\":\"https://user:pw@erp.example.com\"}"}) {
    why.clear();
    CHECK(!ParseConfig(s, why));
    CHECK(!why.empty() && why.find("private") == why.npos);
  }
  for (auto s : {",\"sites\":[\"https://a.example/x\"]", ",\"sites\":[\"http://a.example\"]", ",\"sites\":[null]", ",\"sites\":\"https://a.example\"", ",\"offline_hours\":13",
                 ",\"offline_hours\":-1", ",\"offline_hours\":\"12\"", ",\"offline_hours\":1.5", ",\"support_consent_seconds\":9", ",\"support_session_minutes\":481", ",\"support_admins\":\"x\"", ",\"hosts\":[\"a.example:443=100.64.0.1:443\"]",
                 ",\"control_url\":\"https://net.example.com\"", ",\"control_url\":\"http://net.example.com\",\"hosts\":[\"a.example:443=100.64.0.1:443\"]",
                 ",\"desk\":\"https://b.example\""})
    CHECK(!ParseConfig(With(s), why));
  struct { const char* entry; bool good; } hosts[] = {
      {"ERP.example.com:443=100.64.0.1:443", true}, {"erp.example.com=100.64.0.1:443", false}, {"erp.example.com", false}, {"erp.example.com:443=192.0.2.1:443", false},
      {"erp.example.com:443=100.64.0.1", false}, {"erp.example.com:0=100.64.0.1:443", false}, {"erp.example.com:443=other.example.com:443", false},
      {"a b:443=100.64.0.1:443", false}, {"erp.example.com:443=100.128.0.1:443", false}, {"erp.example.com:443=100.64.0.01:443", false},
      {"erp.example.com:443=100.64.0.1.1:443", false}, {"other.example.com:443=100.64.0.1:443", false}};      // the last: not the Desk
  auto node = [&](const std::string& entry, const char* approval) {
    return ParseConfig(With((",\"control_url\":\"https://net.example.com\",\"approval_url\":\"" + std::string(approval) + "\",\"hosts\":[\"" + entry + "\"]").c_str()), why).has_value();
  };
  for (auto& h : hosts) CHECK(node(h.entry, "https://erp.example.com/announce") == h.good);
  for (auto approval : {"", "https://erp.example.com", "https://other.example.com/announce", "http://erp.example.com/announce"}) CHECK(!node(hosts[0].entry, approval));
  auto sign_in = [&](const char* site) {
    return ParseConfig(With((std::string(",\"control_url\":\"https://net.example.com\",\"approval_url\":\"https://erp.example.com/announce\",\"hosts\":[\"erp.example.com:443=100.64.0.1:443\","
                                         "\"SSO.example.com:443=100.64.0.1:443\"],\"sign_in_site\":\"") + site + "\"").c_str()), why);
  };
  auto s = sign_in("https://sso.example.com/");
  CHECK(s && s->sign_in_site == "https://sso.example.com" && Decide(*s, {"https://sso.example.com/x"}) == Go::kLoad);
  CHECK(sign_in("https://erp.example.com"));
  for (auto bad : {"https://other.example.com", "https://sso.example.com:444", "http://sso.example.com", "https://sso.example.com/x", "sso.example.com", "https://so.example.com"}) CHECK(!sign_in(bad));
  CHECK(!ParseConfig(With(",\"sign_in_site\":\"https://erp.example.com\""), why));      // without hosts
}

static const char kNode[] = ",\"control_url\":\"https://net.example.com\",\"approval_url\":\"https://erp.example.com/announce\",\"hosts\":[\"erp.example.com:443=100.64.0.1:443\",\"sso.example.com:443=100.64.0.1:443\"],"
                            "\"sign_in_site\":\"https://sso.example.com\",\"sites\":[\"https://chat.example.com\",\"https://sso.example.com\",\"https://erp.example.com\",\"https://mail.example.com\"]";

static void CallSettings() {
  std::string why;
  auto read = [&](const std::string& more, const char* node = kNode) { return ParseConfig(With((node + more).c_str()), why); };
  auto both = [](const char* site, const char* server) { return std::string(",\"chat_site\":\"") + site + "\",\"call_server\":\"" + server + "\""; };
  auto c = read(both("https://CHAT.example.com/", "100.64.0.9:3478"));
  CHECK(c && c->chat_site == "https://chat.example.com" && c->call_server == "100.64.0.9:3478");
  CHECK(read("") && read("")->chat_site.empty() && read(both("", "")));
  CHECK(!read(",\"chat_site\":\"https://chat.example.com\"") && !read(",\"call_server\":\"100.64.0.9:3478\"") && !read(both("https://chat.example.com", "")));
  CHECK(!read(",\"chat_site\":5,\"call_server\":\"100.64.0.9:3478\""));
  for (auto site : {"https://other.example.com", "chat.example.com", "http://chat.example.com", "https://chat.example.com/x", "https://chat.example.com:444", "https://erp.example.com", "https://sso.example.com"})
    CHECK(!read(both(site, "100.64.0.9:3478")));
  for (auto server : {"100.64.0.9", "192.0.2.1:3478", "100.64.0.9:0", "100.64.0.9:70000", "call.example.com:3478", "127.0.0.1:3478", "100.64.0.9:3478:1", ":3478"}) {
    CHECK(!read(both("https://chat.example.com", server)));
    CHECK(why.find("example") == why.npos && why.find("192.") == why.npos);
  }
  CHECK(!read(both("https://chat.example.com", "100.64.0.9:3478"), ",\"sites\":[\"https://chat.example.com\"]"));      // no node

  CHECK(IsChat(*c, "https://chat.example.com/x?y#z") && !IsChat(*c, "https://erp.example.com/") && !IsChat(*c, "about:blank") && !IsChat(*c, "https://chat.example.com:444/"));
  CHECK(!IsChat(*read(""), "https://chat.example.com/") && !IsChat(*read(""), ""));
  const char* chat = "https://chat.example.com/";
  for (unsigned asked = 0; asked < 32; asked++) {
    auto right = asked >= 1 && asked <= 3 ? Capture::kGive : asked == 8 || asked == 12 ? Capture::kPick : Capture::kNo;
    CHECK(MayCapture(*c, chat, asked) == right);
    for (auto origin : {"https://erp.example.com/", "https://mail.example.com/", "https://sso.example.com/", "https://other.example.com/", "https://xchat.example.com/", "http://chat.example.com/", "null", ""})
      CHECK(MayCapture(*c, origin, asked) == Capture::kNo);
    CHECK(MayCapture(*read(""), chat, asked) == Capture::kNo);
  }
}

static void Kinds() {
  std::string why;
  auto c = *ParseConfig(With(",\"sites\":[\"https://a.example.com\",\"https://b.example.com:444\"]"), why);
  struct { const char* address; const char* kind; } all[] = {
      {"https://erp.example.com/app/person?code=1#token=2", "desk"}, {"https://a.example.com/s/share-token", "own site 1"}, {"https://b.example.com:444/x", "own site 2"},
      {"blob:https://a.example.com/1", "own site 1"}, {"https://b.example.com/x", "outside"}, {"https://out.example/written-by-a-page", "outside"},
      {"data:text/html,private", "outside"}, {"", "outside"}, {"https://wc.invalid/start.html", "own page"}};
  for (auto& k : all) CHECK(Kind(c, k.address) == k.kind);
  c.sign_in_site = "https://a.example.com";
  CHECK(Kind(c, "https://a.example.com/flow") == "sign-in site");

  for (auto good : {"https://erp.example.com/f.pdf", "https://a.example.com/f", "blob:https://erp.example.com/1", "data:text/csv,a"}) CHECK(MayDownload(c, good));
  for (auto bad : {"https://out.example/f.pdf", "https://b.example.com/f", "http://erp.example.com/f", "blob:https://out.example/1", "blob:null/1", "file:///C:/f", "ftp://a.example.com/f", ""})
    CHECK(!MayDownload(c, bad));
}

static void Question() {
  SupportQuestion q;
  CHECK(!q.open() && !q.Counts(true, "", 5000) && !q.Counts(false, "", 5000));
  q.Ask("s1", "A");
  CHECK(q.open() && !q.Counts(true, "s1", 5000) && q.Counts(false, "s1", 5000));      // not in front yet
  q.Shown(5000);
  CHECK(!q.Counts(true, "s1", 5000) && !q.Counts(true, "s1", 5999) && q.Counts(true, "s1", 6000));
  CHECK(q.Counts(false, "s1", 5000));
  q.Shown(7000);       // it was behind something
  CHECK(!q.Counts(true, "s1", 7500) && q.Counts(true, "s1", 8000));
  q.Clear();
  q.Ask("s2", "B");     // a press on the page that still showed s1 is no answer to s2
  q.Shown(9000);
  CHECK(!q.Counts(true, "s1", 20000) && !q.Counts(false, "s1", 20000) && !q.Counts(true, "", 20000));
  CHECK(q.Counts(true, "s2", 20000));
}

static void Outside() {
  OutsideRule r;
  CHECK(r.Take(10000));
  CHECK(!r.Take(10001) && !r.Take(11000) && !r.Take(15999));      // a script goes on after the one click
  r.Act();
  CHECK(r.Take(16000));
  r.Act();
  CHECK(!r.Take(16500));       // a double click
  CHECK(r.Take(16800));
  CHECK(!r.Take(22000) && r.Take(22800));     // a link followed without a click or a key we saw
}

static void Sites() {
  std::string why;
  auto c = *ParseConfig(With(",\"sites\":[\"https://sso.example.com\"]"), why);
  auto go = [&](const char* a, bool frame, bool click, bool redirect) { return Decide(c, {a, frame, click, redirect}); };
  CHECK(go("chrome-untrusted://print/1/0/print.pdf", true, false, false) == Go::kLoad);
  CHECK(go("chrome://print/pdf/index.html", true, false, false) == Go::kLoad);
  CHECK(go("chrome://print/", false, true, false) == Go::kBlock);
  CHECK(go("chrome://settings/", true, true, false) == Go::kBlock);
  CHECK(go("chrome-untrusted://print/1/0/print.pdf", false, true, false) == Go::kBlock);
  CHECK(go("chrome-untrusted://other/", true, true, false) == Go::kBlock);
  CHECK(go("https://erp.example.com/x?y", false, false, false) == Go::kLoad);
  CHECK(go("https://sso.example.com/", true, false, true) == Go::kLoad);
  CHECK(go("blob:https://erp.example.com/1", false, false, false) == Go::kLoad);
  CHECK(go("about:blank", false, false, false) == Go::kLoad);
  CHECK(go("https://out.example/", false, true, false) == Go::kOutside);
  CHECK(go("http://out.example/", true, true, false) == Go::kOutside);
  CHECK(go("https://out.example/", false, false, false) == Go::kBlock);     // no click
  CHECK(go("https://out.example/", false, true, true) == Go::kBlock);       // the server sent it on
  for (auto s : {"http://erp.example.com/", "https://erp.example.com:444/", "https://erp.example.com.evil.example/", "https://erp.example.com@evil.example/"})
    CHECK(go(s, false, false, false) == Go::kBlock);
  for (auto s : {"file:///C:/x", "chrome://settings", "data:text/html,x", "javascript:1", "ms-settings:x", "http://127.0.0.1:9/", "https://wc.invalid/start.html",
                 "blob:https://out.example/1", "chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai/index.html", "devtools://devtools/x"})
    CHECK(go(s, false, true, false) == Go::kBlock);
}

static void Proxy() {
  ProxyRule rule({"erp.example.com"}, 50000, "pw"), closed({"erp.example.com"}, 0, "");
  CHECK(rule.Script().find("PROXY 127.0.0.1:50000'") != std::string::npos);
  CHECK(rule.Script().find("PROXY 127.0.0.1:50000;") == std::string::npos);     // no "or else directly"
  CHECK(rule.Script().find("pw") == std::string::npos);
  CHECK(closed.Script().find("PROXY 127.0.0.1:9'") != std::string::npos);
  CHECK(rule.Covers("ERP.example.com.") && !rule.Covers("example.com"));
  CHECK(rule.Answer(true, "127.0.0.1", 50000, "wc", "Basic") == "pw");
  CHECK(!rule.Answer(false, "127.0.0.1", 50000, "wc", "basic"));
  CHECK(!rule.Answer(true, "192.0.2.1", 50000, "wc", "basic"));
  CHECK(!rule.Answer(true, "127.0.0.1", 50001, "wc", "basic"));
  CHECK(!rule.Answer(true, "127.0.0.1", 50000, "other", "basic"));
  CHECK(!rule.Answer(true, "127.0.0.1", 50000, "wc", "digest"));
  CHECK(!closed.Answer(true, "127.0.0.1", 0, "wc", "basic"));
  for (int i = 0; i < 1000; i++) { CHECK(rule.Answer(true, "127.0.0.1", 50000, "wc", "basic")); rule.Accepted(); }
  bool stopped = false;
  for (int i = 0; i < 1000; i++) stopped |= !rule.Answer(true, "127.0.0.1", 50000, "wc", "basic");
  CHECK(stopped);
  CHECK(Base64("a") == "YQ==" && Base64("ab") == "YWI=" && Base64("abc") == "YWJj");
}

static void NodeLines() {
  Config c;
  c.control_url = "https://net.example.com";
  c.hosts = {"erp.example.com:443=100.64.0.1:443"};
  auto line = NodeHello(c, {"p", "h", "q", "C:\\s", "PC \"1\"\n", "C:\\d"});
  CHECK(line.find('\n') == line.npos);
  std::set<std::string> names;
  auto sent = Json::Read(line);
  for (auto& [n, v] : sent->object) names.insert(n);
  CHECK((names == std::set<std::string>{"t", "v", "proxy_password", "helper_token", "control_url", "state_dir", "hosts", "device_name", "downloads_dir", "approval_url",
                                         "support_admins", "support_consent_seconds", "support_session_minutes"}));
  c.call_server = "100.64.0.9:3478";
  auto calls = Json::Read(NodeHello(c, {"p", "h", "q", "C:\\s", "PC", "C:\\d"}));
  CHECK(calls->object.size() == sent->object.size() + 2 && calls->Text("call_server") == "100.64.0.9:3478" && calls->Text("call_password") == "q");
  CHECK(ParseNodeLine("{\"t\":\"ports\",\"proxy\":51234,\"helper\":51235,\"calls\":51236}").calls == 51236);
  for (auto odd : {"80", "\"51236\"", "70000", "null"}) {
    auto s = ParseNodeLine(std::string("{\"t\":\"ports\",\"proxy\":51234,\"helper\":51235,\"calls\":") + odd + "}");
    CHECK(s.what == NodeSays::kPorts && s.calls == 0);
  }
  auto p = ParseNodeLine("{\"t\":\"ports\",\"proxy\":51234,\"helper\":51235}");
  CHECK(p.what == NodeSays::kPorts && p.proxy == 51234 && p.helper == 51235 && p.calls == 0);
  for (auto s : {"{\"t\":\"ports\",\"proxy\":80}", "{\"t\":\"ports\",\"proxy\":\"51234\"}", "{\"t\":\"ports\",\"proxy\":70000}", "[1]", "nonsense", "", "{\"t\":\"new\"}",
                 "{\"t\":\"state\",\"state\":\"odd\"}", "{\"t\":\"support_ask\",\"name\":\"x\"}"})
    CHECK(ParseNodeLine(s).what == NodeSays::kOther);
  auto s = ParseNodeLine("{\"t\":\"state\",\"state\":\"needs_approval\",\"code\":\"AB12\"}");
  CHECK(s.what == NodeSays::kState && s.code == "AB12");
  CHECK(RestartPause(0) == 1 && RestartPause(3) == 15 && RestartPause(99) == 60);
}

static void Calls() {
  auto what = [](const char* n, const char* a) { return ParseDeskCall(n, a).what; };
  auto n = ParseDeskCall("notify", "[\"mail\",3]");
  CHECK(n.what == Call::kNotify && n.text == "mail" && n.count == 3);
  for (auto a : {"[\"mail\",-1]", "[\"mail\",\"3\"]", "[\"mail\",1.5]", "[\"mail\"]", "[\"other\",1]", "[1,1]", "{}", "x", "[\"mail\",1,1]"}) CHECK(what("notify", a) == Call::kBad);
  CHECK(ParseDeskCall("unsaved", "[[\"Mail\",\"\"]]").names == std::vector<std::string>{"Mail"});
  CHECK(what("unsaved", "[\"Mail\"]") == Call::kBad);
  CHECK(what("unsaved", "[[1]]") == Call::kBad);
  auto k = ParseDeskCall("keepOffline", "[[{\"title\":\"a\",\"detail\":\"b\"}],[{\"title\":\"c\"}]]");
  CHECK(k.what == Call::kKeepOffline && k.inbox.size() == 1 && k.tasks[0].title == "c");
  CHECK(what("keepOffline", "[[{\"detail\":\"b\"}],[]]") == Call::kBad);
  CHECK(what("keepOffline", "[[]]") == Call::kBad);
  auto lines = [](size_t n, const std::string& title) {
    Json list = Json::Array();
    for (size_t i = 0; i < n; i++) { Json line = Json::Object(); line.Set("title", title); list.array.push_back(line); }
    return ParseDeskCall("keepOffline", "[" + list.Write() + ",[]]").what;
  };
  std::string euros;
  for (int i = 0; i < 200; i++) euros += "\xE2\x82\xAC";
  CHECK(lines(50, euros) == Call::kKeepOffline);
  CHECK(lines(51, "a") == Call::kBad);
  CHECK(lines(1, euros + "a") == Call::kBad);
  CHECK(lines(0, "") == Call::kKeepOffline);
  CHECK(what("signedOut", "[]") == Call::kSignedOut);
  CHECK(what("run", "[]") == Call::kBad);
  CHECK(ParseDeskCall("unsaved", std::string(kCallMost + 1, ' ')).what == Call::kBad);

  CHECK(ParsePageCall("support-ask", "act", "[\"allow\",\"s1\"]").text == "allow" && ParsePageCall("support-ask", "act", "[\"decline\",\"s1\"]").id == "s1");
  for (auto s : {"[\"allow\"]", "[\"allow\",\"\"]", "[\"allow\",1]", "[\"allow\",\"s1\",\"s2\"]"}) CHECK(ParsePageCall("support-ask", "act", s).what == Call::kBad);     // which question?
  CHECK(ParsePageCall("support-bar", "act", "[\"end_support\",\"s1\"]").what == Call::kBad);
  CHECK(ParsePageCall("start", "act", "[\"allow\"]").what == Call::kBad);        // only what the page in front can say
  CHECK(ParsePageCall("unsaved", "act", "[\"keep_working close_anyway\"]").what == Call::kBad);
  CHECK(ParsePageCall("start", "hello", "[]").what == Call::kHello);
  CHECK(ParsePageCall("download", "act", "[\"open_file\"]").text == "open_file");
  CHECK(ParsePageCall("support-bar", "act", "[\"open_file\"]").what == Call::kBad);
  Config c;
  c.desk = "https://desk.example.com/app";
  const std::string back = "https://desk.example.com/api/method/frappe.integrations.oauth2_logins.custom/authentik";
  CHECK(SignInFailed(c, back + "?error=access_denied&state=x", 200));
  CHECK(SignInFailed(c, back + "?state=x&error=x", 200));
  CHECK(SignInFailed(c, back + "?code=x", 403));
  CHECK(!SignInFailed(c, back + "?code=x&my_error=1", 200));
  CHECK(!SignInFailed(c, "https://auth.example.com/flow", 403) && !AtSignIn(c, "https://auth.example.com/flow"));     // any other site
  c.sign_in_site = "https://auth.example.com";
  CHECK(SignInFailed(c, "https://auth.example.com/flow", 403) && AtSignIn(c, "https://auth.example.com/flow?x"));
  CHECK(!SignInFailed(c, "https://files.example.com/x", 403) && !AtSignIn(c, "https://files.example.com/x"));
  CHECK(!AtSignIn(c, "https://desk.example.com/login") && !AtSignIn(c, "https://auth.example.com:444/flow"));
  c.sign_in_site = "https://desk.example.com";
  CHECK(AtSignIn(c, "https://desk.example.com/login") && !AtSignIn(c, "https://desk.example.com/app"));
  c.sign_in_site = "https://auth.example.com";
  CHECK(!SignInFailed(c, "https://auth.example.com/flow?error=x", 200));       // its own page says what to do
  CHECK(SignInFailed(c, "https://desk.example.com/login", 417));
  CHECK(!SignInFailed(c, "https://desk.example.com/app", 403));
  CHECK(!SignInFailed(c, "https://desk.example.com/api/method/other", 404));
  CHECK(PageFileType("start.html") == "text/html");
  for (auto f : {"", ".html", "../config.json", "config.json", "a/b.html", "A.html", "a.html/", "a..html", "README.md"}) CHECK(PageFileType(f).empty());

  Notices t;
  CHECK(!t.Tell("mail", 2, false));
  CHECK(!t.Tell("mail", 2, true));
  CHECK(t.Tell("mail", 3, true));
  CHECK(!t.Tell("mail", 1, true));
  CHECK(t.Tell("task", 1, true));
  CHECK(!t.Tell("chat", 0, true));
  for (auto kind : {"approval", "mail", "chat", "task"}) CHECK(NoticeText(kind));
  CHECK(std::wstring(NoticeText("file")) == L"Someone wants to send you a file.");
  CHECK(std::wstring(NoticeText("signin")) == L"Sign in again to keep getting notifications.");
  CHECK(what("notify", "[\"file\",1]") == Call::kNotify && what("notify", "[\"signin\",1]") == Call::kNotify);
  CHECK(IsPage("paused") && ParsePageCall("paused", "act", "[\"close\"]").what == Call::kAct && ParsePageCall("paused", "act", "[\"update_now\"]").what == Call::kBad);
}

static void Offline() {
  constexpr uint64_t kHour = 3600 * 1000;
  OfflineCopy o;
  o.Keep({{"a", "b"}}, {}, 5);
  o.Check(5 + 12 * kHour - 1, 12);
  CHECK(!o.empty() && o.Items().Write() == "{\"inbox\":[{\"title\":\"a\",\"detail\":\"b\"}],\"tasks\":[]}");
  o.Check(5 + 12 * kHour, 12);
  CHECK(o.empty());
  o.Keep({{"a", ""}}, {}, 5);
  o.Check(5, 0);
  CHECK(o.empty());
}

static void Files() {
  auto none = [](const std::wstring&) { return false; };
  struct { const wchar_t *given, *want; } names[] = {
      {L"invoice.pdf", L"invoice.pdf"}, {L"..\\..\\evil.exe", L"evil.exe"}, {L"../../evil.exe", L"evil.exe"}, {L"C:\\Windows\\x.dll", L"x.dll"}, {L"a:b?.txt", L"a_b_.txt"},
      {L"NUL.txt", L"_NUL.txt"}, {L"com1", L"_com1"}, {L"name.txt. . ", L"name.txt"}, {L"..", L"download"}, {L"", L"download"}, {L"a\x202Egpj.exe", L"a_gpj.exe"}};
  for (auto& n : names) CHECK(DownloadTarget(L"C:\\d", n.given, none) == std::wstring(L"C:\\d\\") + n.want);
  std::set<std::wstring> taken{L"C:\\d\\a.pdf", L"C:\\d\\a (1).pdf"};
  CHECK(DownloadTarget(L"C:\\d", L"a.pdf", [&](auto& p) { return taken.contains(p); }) == L"C:\\d\\a (2).pdf");
  CHECK(DownloadTarget(L"C:\\d", std::wstring(500, L'x') + L".pdf", none).size() < 140);
  // A cut leaves no dot at the end: Windows would drop it, and the file would be of another type than its name says.
  CHECK(DownloadTarget(L"C:\\d", std::wstring(115, L'x') + L".lnk." + std::wstring(40, L'y'), none) == L"C:\\d\\" + std::wstring(115, L'x') + L".lnk");

  struct { const wchar_t *path, *type; } types[] = {
      {L"C:\\d.x\\a", L""}, {L"C:\\d\\a.PDF", L"pdf"}, {L"a.pdf.js", L"js"}, {L"a.js. . ", L"js"}, {L"a.exe:b.pdf", L"exe"}, {L"a.pdf::$DATA", L"pdf"}, {L".lnk", L"lnk"},
      {L"C:/d/a.tar.gz", L"gz"}, {L"a.pdf ", L"pdf"}, {L"", L""}};
  for (auto& t : types) CHECK(FileType(t.path) == t.type);
  for (auto t : {L"pdf", L"PDF", L"txt", L"csv", L"rtf", L"md", L"docx", L"xlsx", L"pptx", L"jpg", L"jpeg", L"png", L"gif", L"webp", L"heic", L"heif", L"bmp", L"tif", L"tiff"})
    CHECK(MayOpen(std::wstring(L"C:\\d\\a.") + t) && !ReachesOut(std::wstring(L"C:\\d\\a.") + t));
  for (auto t : {L"js", L"jse", L"vbs", L"wsf", L"hta", L"exe", L"com", L"scr", L"bat", L"cmd", L"ps1", L"msi", L"msix", L"appinstaller", L"py", L"pyw", L"pyz", L"jar", L"reg", L"chm", L"iso",
                 L"vhdx", L"zip", L"rar", L"7z", L"html", L"htm", L"mht", L"xhtml", L"svg", L"xml", L"doc", L"docm", L"dotm", L"xls", L"xlsm", L"xlsb", L"xlam", L"xll", L"ppt", L"pptm", L"ppsx",
                 L"odt", L"ods", L"odp", L"one", L"rdp", L"ics", L"eml", L"msg", L"lnk", L"url", L"pdf.exe", L"pdf.js.", L"exe ", L"pdfx", L""})
    CHECK(!MayOpen(std::wstring(L"C:\\d\\a.") + t));
  CHECK(!MayOpen(L"C:\\d.pdf\\a") && !MayOpen(L"pdf") && !MayOpen(L"C:\\d\\a.js:x.pdf"));
  for (auto t : {L"a.lnk", L"a.LNK", L"a.url", L"a.scf", L"a.pif", L"a.website", L"a.library-ms", L"a.Library-MS", L"a.search-ms", L"a.searchConnector-ms", L"a.theme", L"a.themepack",
                 L"a.deskthemepack", L"a.download", L"a.pdf.lnk", L"a.url. ", L"a.scf:x.pdf", L"desktop.ini", L"Desktop.INI", L"desktop.ini.", L"a.{645FF040-5081-101B-9F08-00AA002F954E}"})
    CHECK(ReachesOut(std::wstring(L"C:\\d\\") + t));
  for (auto t : {L"a.lnk.pdf", L"download", L"theme", L"a.ini", L"my desktop.ini", L"a.exe", L"a.zip", L"a", L"a {1}.pdf"}) CHECK(!ReachesOut(std::wstring(L"C:\\d\\") + t));

  for (auto v : {L"SSLKEYLOGFILE", L"SslKeyLogFile", L"CHROME_LOG_FILE", L"CHROME_HEADLESS", L"GOOGLE_API_KEY", L"CEF_CRASH_REPORTER_SERVER_URL", L"VK_ADD_LAYER_PATH", L"VK_INSTANCE_LAYERS",
                 L"ANGLE_DEFAULT_PLATFORM", L"GODEBUG"}) CHECK(WeakensUs(v));
  for (auto v : {L"PATH", L"TEMP", L"LOCALAPPDATA", L"HTTPS_PROXY", L"CHROME_CRASHPAD_PIPE_NAME", L"MY_SSLKEYLOGFILE", L"VK", L""}) CHECK(!WeakensUs(v));

  auto file = std::filesystem::temp_directory_path() / "wc-unit-mark.txt";
  std::ofstream(file) << "a,b";
  CHECK(MarkForeign(file.wstring()));
  CHECK(ReadWhole(file.wstring(), 100) == "a,b");
  CHECK(ReadWhole(file.wstring() + L":Zone.Identifier", 100)->find("ZoneId=3") != std::string::npos);
  CHECK(!ReadWhole(file.wstring(), 2));
  std::filesystem::remove(file);
  CHECK(RandomHex(32).size() == 64 && RandomHex(32) != RandomHex(32));
}

static void Versions() {
  CHECK(CompareVersions("0.10", "0.9") > 0);
  CHECK(CompareVersions("v1.0", "1.0.0") == 0);
  CHECK(CompareVersions("1.2.3", "1.3") < 0);
  const char* old = "{\"version\":\"0.3.0\",\"after\":\"2026-12-24\"}";
  CHECK(IsTooOld(old, "0.2.9", "2026-12-25"));
  CHECK(!IsTooOld(old, "0.2.9", "2026-12-24"));
  CHECK(!IsTooOld(old, "0.3.0", "2027-01-01"));
  CHECK(!IsTooOld("{\"version\":\"9\"}", "0.1", "2027-01-01"));
  CHECK(!IsTooOld("x", "0.1", "2027-01-01"));
  CHECK(ReadyVersion("{\"version\":\"0.3.0\"}", "0.2.0") == "0.3.0");
  CHECK(!ReadyVersion("{\"version\":\"0.2.0\"}", "0.2.0"));
  CHECK(!ReadyVersion("{\"version\":\"<b>9\"}", "0.2.0"));

  constexpr uint64_t kMinute = 60 * 1000;
  PauseWait wait;
  CHECK(!wait.Waits(false, true, 1000));               // no pause
  CHECK(!wait.Waits(true, false, 1000));               // nothing open: at once
  CHECK(wait.Waits(true, true, 5000));                 // from here 30 minutes
  CHECK(wait.Waits(true, true, 5000 + 15 * kMinute));  // asked again
  CHECK(!wait.Waits(true, false, 5000 + 16 * kMinute));
  CHECK(wait.Waits(true, true, 5000 + 17 * kMinute));  // the page claims work again: the same 30 minutes
  CHECK(wait.Waits(true, true, 4999 + 30 * kMinute));
  CHECK(!wait.Waits(true, true, 5000 + 30 * kMinute));
  CHECK(wait.Over(5000 + 30 * kMinute));
  CHECK(!wait.Waits(true, true, 5000 + 600 * kMinute));      // the PC slept in between
  CHECK(!wait.Waits(false, true, 5000 + 601 * kMinute));     // lifted
  CHECK(!wait.Over(5000 + 601 * kMinute));
  CHECK(wait.Waits(true, true, 5000 + 602 * kMinute));       // and set again: anew
  CHECK(!wait.Waits(true, true, 5000 + 632 * kMinute));
  CHECK(kPauseWaitSeconds == 1800);
  PauseWait left;
  CHECK(left.Left(9000) == 1800 && left.Waits(true, true, 5000) && left.Left(5000) == 1800 && left.Left(5000 + 15 * kMinute) == 900 && left.Left(5000 + 40 * kMinute) == 0);

  auto tried = PauseTry::Read(PauseTry{"2027-01-10T12:00:00Z", "1000300"}.Write());
  CHECK(tried && tried->good == "2027-01-10T12:00:00Z" && tried->until == "1000300");
  CHECK(tried->StartsAway(1000000));
  CHECK(!tried->StartsAway(1000300));      // too late
  CHECK(!tried->StartsAway(999999));       // the clock was set back
  CHECK(!(PauseTry{"", ""}.StartsAway(0)));
  CHECK(!(PauseTry{"", "12x"}.StartsAway(0)));
  CHECK(!PauseTry::Read("{\"good\":\"a\"}"));
  CHECK(!PauseTry::Read("x"));
  CHECK(LastGood("{\"last_good\":\"2027-01-10T12:00:00Z\",\"reason\":\"ok\"}") == "2027-01-10T12:00:00Z");
  CHECK(LastGood("{}").empty());
  CHECK(LastGood("x").empty());
}

static void JsonText() {
  for (auto s : {"{\"a\":1,\"a\":2}", "[1,]", "{a:1}", "[01]", "\"\\x\"", "[1] 2", "\"\n\"", "nul", "[1"}) CHECK(!Json::Read(s));
  CHECK(!Json::Read(std::string(40, '[') + std::string(40, ']')));
  CHECK(Json::Read("\"\\u20ac\\ud83d\\ude00\"")->string == "\xE2\x82\xAC\xF0\x9F\x98\x80");
  auto text = Json("</script>\"\\\n").Write();
  CHECK(Json::Read(text)->string == "</script>\"\\\n");
}

int main() {
  setvbuf(stdout, nullptr, _IONBF, 0);
  Keys(); Held(); Requests(); Links(); NoHooks(); Addresses(); Settings(); CallSettings(); Sites(); Outside(); Kinds(); Question(); Proxy(); NodeLines(); Calls(); Offline(); Files(); Versions(); JsonText();
  printf("%d checks, %d wrong\n", g_done, g_wrong);
  return g_wrong != 0;
}
