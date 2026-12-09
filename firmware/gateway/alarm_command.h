// gateway/alarm_command.h — فرمان روشن/خاموش کردن آژیر (رله).
//
// فرمان روی roztash/<gw>/cmd می‌آید:
//   {"action":"alarm","state":"on"}   روشن: رلهٔ آژیر را وصل می‌کند
//   {"action":"alarm","state":"off"}  خاموش: رلهٔ آژیر را قطع می‌کند
// فرمان‌های retained رد می‌شوند تا یک آژیر قدیمی دوباره اجرا نشود.
#pragma once

#include <ArduinoJson.h>

#include <cstddef>
#include <cstring>

namespace roztash {

// true اگر پیام فرمان آژیر باشد (بدون بررسی کامل؛ تجزیهٔ دقیق با parseAlarmCommand).
inline bool isAlarmAction(const char* data, size_t size) {
  if (!data || !size || size > 256) return false;
  JsonDocument doc;
  if (deserializeJson(doc, data, size, DeserializationOption::NestingLimit(3)) ||
      !doc.is<JsonObject>() || !doc["action"].is<const char*>()) return false;
  const JsonString action = doc["action"].as<JsonString>();
  static constexpr char kAction[] = "alarm";
  return action.size() == sizeof(kAction) - 1 &&
         std::memcmp(action.c_str(), kAction, sizeof(kAction) - 1) == 0;
}

// تجزیهٔ دقیق: فقط کلیدهای action و state، و state فقط "on" یا "off".
inline bool parseAlarmCommand(const char* data, size_t size, bool& on,
                              const char*& error) {
  on = false;
  error = "invalid_json";
  if (!data || !size || size > 256) return false;
  // The object must end at the last non-space byte (ArduinoJson ignores trailing data).
  auto ws = [](char c) { return c == ' ' || c == '\n' || c == '\r' || c == '\t'; };
  size_t end = size;
  while (end > 0 && ws(data[end - 1])) --end;
  if (end == 0 || data[end - 1] != '}') return false;
  unsigned depth = 0;
  bool quoted = false, escaped = false;
  size_t close_at = 0;
  for (size_t i = 0; i < end; ++i) {
    const char c = data[i];
    if (quoted) {
      if (escaped) escaped = false;
      else if (c == '\\') escaped = true;
      else if (c == '"') quoted = false;
    } else if (c == '"') quoted = true;
    else if (c == '{' || c == '[') ++depth;
    else if (c == '}' || c == ']') {
      if (!depth) return false;
      if (--depth == 0) close_at = i + 1;
    }
  }
  if (depth != 0 || close_at != end) return false;
  JsonDocument doc;
  if (deserializeJson(doc, data, size, DeserializationOption::NestingLimit(3)) ||
      !doc.is<JsonObject>()) return false;
  const JsonObjectConst obj = doc.as<JsonObjectConst>();
  if (obj.size() != 2) { error = "unexpected_fields"; return false; }
  for (JsonPairConst pair : obj) {
    const char* key = pair.key().c_str();
    if (std::strcmp(key, "action") && std::strcmp(key, "state")) {
      error = "unexpected_fields";
      return false;
    }
  }
  error = "invalid_action";
  if (!isAlarmAction(data, size)) return false;
  error = "invalid_state";
  if (!obj["state"].is<const char*>()) return false;
  const JsonString state = obj["state"].as<JsonString>();
  if (state.size() == 2 && std::memcmp(state.c_str(), "on", 2) == 0) {
    on = true;
  } else if (state.size() == 3 && std::memcmp(state.c_str(), "off", 3) == 0) {
    on = false;
  } else {
    return false;
  }
  error = nullptr;
  return true;
}

}  // namespace roztash
