#include "core/json.h"

#include <charconv>
#include <cmath>
#include <cstdio>

namespace wc {
namespace {

struct Reader {
  std::string_view s;
  size_t i = 0;

  void Space() { while (i < s.size() && (s[i] == ' ' || s[i] == '\t' || s[i] == '\n' || s[i] == '\r')) i++; }
  bool Take(char c) { if (i < s.size() && s[i] == c) { i++; return true; } return false; }
  bool Word(std::string_view w) { if (s.substr(i, w.size()) != w) return false; i += w.size(); return true; }

  bool Hex4(unsigned& out) {
    if (i + 4 > s.size()) return false;
    auto [end, error] = std::from_chars(s.data() + i, s.data() + i + 4, out, 16);
    if (error != std::errc() || end != s.data() + i + 4) return false;
    i += 4;
    return true;
  }

  static void Utf8(unsigned c, std::string& out) {
    if (c < 0x80) out += char(c);
    else if (c < 0x800) { out += char(0xC0 | c >> 6); out += char(0x80 | (c & 63)); }
    else if (c < 0x10000) { out += char(0xE0 | c >> 12); out += char(0x80 | (c >> 6 & 63)); out += char(0x80 | (c & 63)); }
    else { out += char(0xF0 | c >> 18); out += char(0x80 | (c >> 12 & 63)); out += char(0x80 | (c >> 6 & 63)); out += char(0x80 | (c & 63)); }
  }

  bool String(std::string& out) {
    if (!Take('"')) return false;
    while (i < s.size()) {
      unsigned char c = s[i++];
      if (c == '"') return true;
      if (c < 32) return false;
      if (c != '\\') { out += char(c); continue; }
      if (i >= s.size()) return false;
      switch (s[i++]) {
        case '"': out += '"'; break;
        case '\\': out += '\\'; break;
        case '/': out += '/'; break;
        case 'b': out += '\b'; break;
        case 'f': out += '\f'; break;
        case 'n': out += '\n'; break;
        case 'r': out += '\r'; break;
        case 't': out += '\t'; break;
        case 'u': {
          unsigned a, b;
          if (!Hex4(a)) return false;
          if (a >= 0xD800 && a < 0xDC00 && Word("\\u")) {
            if (!Hex4(b) || b < 0xDC00 || b > 0xDFFF) return false;
            a = 0x10000 + ((a - 0xD800) << 10) + (b - 0xDC00);
          } else if (a >= 0xD800 && a < 0xE000) {
            a = 0xFFFD;
          }
          Utf8(a, out);
          break;
        }
        default: return false;
      }
    }
    return false;
  }

  bool Number(double& out) {
    size_t start = i;
    auto digits = [&] { size_t from = i; while (i < s.size() && s[i] >= '0' && s[i] <= '9') i++; return i > from; };
    Take('-');
    if (!Take('0') && !digits()) return false;
    if (Take('.') && !digits()) return false;
    if (i < s.size() && (s[i] == 'e' || s[i] == 'E')) {
      i++;
      if (!Take('+')) Take('-');
      if (!digits()) return false;
    }
    auto [end, error] = std::from_chars(s.data() + start, s.data() + i, out);
    return error == std::errc() && end == s.data() + i;
  }

  bool Value(Json& out, int depth) {
    if (depth > 16) return false;
    Space();
    if (i >= s.size()) return false;
    switch (s[i]) {
      case '{':
        i++;
        out.kind = Json::kObject;
        Space();
        if (Take('}')) return true;
        do {
          std::string name;
          Json value;
          Space();
          if (!String(name)) return false;
          Space();
          if (!Take(':') || !Value(value, depth + 1) || out.Find(name)) return false;
          out.object.emplace_back(std::move(name), std::move(value));
          Space();
        } while (Take(','));
        return Take('}');
      case '[':
        i++;
        out.kind = Json::kArray;
        Space();
        if (Take(']')) return true;
        do {
          Json value;
          if (!Value(value, depth + 1)) return false;
          out.array.push_back(std::move(value));
          Space();
        } while (Take(','));
        return Take(']');
      case '"': out.kind = Json::kString; return String(out.string);
      case 't': out.kind = Json::kBool; out.boolean = true; return Word("true");
      case 'f': out.kind = Json::kBool; return Word("false");
      case 'n': return Word("null");
      default: out.kind = Json::kNumber; return Number(out.number);
    }
  }
};

// Also safe inside a script: no "<" and no line separators.
void Quote(const std::string& s, std::string& out) {
  out += '"';
  for (size_t i = 0; i < s.size(); i++) {
    unsigned char c = s[i];
    if (c == '"' || c == '\\') { out += '\\'; out += char(c); }
    else if (c < 32 || c == '<' || c == 127) { char b[8]; std::snprintf(b, sizeof b, "\\u%04x", c); out += b; }
    else if (c == 0xE2 && i + 2 < s.size() && (unsigned char)s[i + 1] == 0x80 && ((unsigned char)s[i + 2] | 1) == 0xA9) {
      out += (unsigned char)s[i + 2] == 0xA8 ? "\\u2028" : "\\u2029";
      i += 2;
    } else out += char(c);
  }
  out += '"';
}

void WriteTo(const Json& j, std::string& out) {
  switch (j.kind) {
    case Json::kNull: out += "null"; break;
    case Json::kBool: out += j.boolean ? "true" : "false"; break;
    case Json::kNumber: {
      char b[32];
      auto [end, error] = std::to_chars(b, b + sizeof b, j.number);
      out.append(b, end);
      break;
    }
    case Json::kString: Quote(j.string, out); break;
    case Json::kArray: {
      out += '[';
      bool first = true;
      for (auto& v : j.array) { if (!first) out += ','; first = false; WriteTo(v, out); }
      out += ']';
      break;
    }
    case Json::kObject: {
      out += '{';
      bool first = true;
      for (auto& [name, v] : j.object) { if (!first) out += ','; first = false; Quote(name, out); out += ':'; WriteTo(v, out); }
      out += '}';
      break;
    }
  }
}

}  // namespace

const Json* Json::Find(std::string_view name) const {
  for (auto& [n, v] : object) if (n == name) return &v;
  return nullptr;
}

std::optional<std::string> Json::Text(std::string_view name) const {
  auto v = Find(name);
  return v && v->kind == kString ? std::optional(v->string) : std::nullopt;
}

std::optional<int> Json::Whole(int least, int most) const {
  if (kind != kNumber || !(number >= least && number <= most) || number != std::floor(number)) return std::nullopt;
  return int(number);
}

std::string Json::Write() const {
  std::string out;
  WriteTo(*this, out);
  return out;
}

std::optional<Json> Json::Read(std::string_view text) {
  Reader r{text};
  Json out;
  if (!r.Value(out, 0)) return std::nullopt;
  r.Space();
  return r.i == text.size() ? std::optional(std::move(out)) : std::nullopt;
}

}  // namespace wc
