// A small strict JSON reader and writer. The app checks every value it is given, so it reads into plain values only.
#pragma once
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace wc {

struct Json {
  enum Kind { kNull, kBool, kNumber, kString, kArray, kObject } kind = kNull;
  bool boolean = false;
  double number = 0;
  std::string string;
  std::vector<Json> array;
  std::vector<std::pair<std::string, Json>> object;

  Json() = default;
  Json(bool v) : kind(kBool), boolean(v) {}
  Json(int v) : kind(kNumber), number(v) {}
  Json(double v) : kind(kNumber), number(v) {}
  Json(const char* v) : kind(kString), string(v) {}
  Json(std::string v) : kind(kString), string(std::move(v)) {}
  static Json Array() { Json j; j.kind = kArray; return j; }
  static Json Object() { Json j; j.kind = kObject; return j; }
  static Json Strings(const std::vector<std::string>& all) { Json j = Array(); for (auto& s : all) j.array.push_back(s); return j; }

  Json& Set(std::string name, Json value) { object.emplace_back(std::move(name), std::move(value)); return *this; }

  // Null when it is missing or this is not an object.
  const Json* Find(std::string_view name) const;
  // The text of a member, or nothing when it is missing or not a text.
  std::optional<std::string> Text(std::string_view name) const;
  // A whole number in the range, or nothing.
  std::optional<int> Whole(int least, int most) const;

  std::string Write() const;
  // Nothing when it is not valid JSON, is nested deeper than 16, or names a member twice.
  static std::optional<Json> Read(std::string_view text);
};

}  // namespace wc
