// gateway/wifi_update_command.h — فرمان «حالت آپدیت وای‌فای» روی roztash/<gw>/cmd.
//
//   {"action":"wifi_ap","state":"on","ssid":"Rosetash-gw-1","password":"Ab12Cd34","duration_s":600,"request_id":"..."}
//   {"action":"wifi_ap","state":"off"}
//
// در حالت on گیت‌وی یک هات‌اسپات WPA2 با همان ssid/password باز می‌کند و پنل
// وب 192.168.4.1 (نسخهٔ فعلی + آپلود OTA) را تا پایان duration_s روشن می‌گذارد.
// فرمان‌های retained رد می‌شوند (مثل بقیهٔ فرمان‌ها).
#pragma once

#include <ArduinoJson.h>

#include <cstddef>
#include <cstdint>
#include <cstring>

namespace roztash {

constexpr uint16_t kDefaultWifiApDurationS = 600;
constexpr uint16_t kMinWifiApDurationS = 30;
constexpr uint16_t kMaxWifiApDurationS = 3600;
constexpr size_t kWifiApSsidMax = 32;
constexpr size_t kWifiApPasswordMin = 8;
constexpr size_t kWifiApPasswordMax = 63;

struct WifiUpdateCommand {
  bool on = false;
  uint16_t duration_s = kDefaultWifiApDurationS;
  char ssid[kWifiApSsidMax + 1]{};
  char password[kWifiApPasswordMax + 1]{};
  char request_id[38]{};
};

inline bool isWifiUpdateAction(const char* data, size_t size) {
  if (!data || !size || size > 512) return false;
  JsonDocument doc;
  if (deserializeJson(doc, data, size, DeserializationOption::NestingLimit(3)) ||
      !doc.is<JsonObject>() || !doc["action"].is<const char*>()) return false;
  const JsonString action = doc["action"].as<JsonString>();
  static constexpr char kAction[] = "wifi_ap";
  return action.size() == sizeof(kAction) - 1 &&
         std::memcmp(action.c_str(), kAction, sizeof(kAction) - 1) == 0;
}

inline bool validSsidText(const char* value, size_t len) {
  if (!value || len == 0 || len > kWifiApSsidMax) return false;
  for (size_t i = 0; i < len; ++i) {
    const unsigned char c = static_cast<unsigned char>(value[i]);
    if (c < 0x20 || c > 0x7e) return false;
  }
  return true;
}

inline bool validWifiPassword(const char* value, size_t len) {
  if (!value || len < kWifiApPasswordMin || len > kWifiApPasswordMax) return false;
  for (size_t i = 0; i < len; ++i) {
    const unsigned char c = static_cast<unsigned char>(value[i]);
    if (c <= 0x20 || c > 0x7e) return false;  // printable ASCII, no spaces
  }
  return true;
}

inline bool validRequestId(const char* value, size_t len) {
  if (!value || len == 0 || len > 36) return false;
  for (size_t i = 0; i < len; ++i) {
    const char c = value[i];
    const bool ok = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                    (c >= '0' && c <= '9') || c == '-' || c == '_' || c == '.';
    if (!ok) return false;
  }
  return true;
}

// مثل alarm_command: کل شیء JSON باید تا آخرین بایت غیرفاصله ادامه داشته باشد.
inline bool parseWifiUpdateCommand(const char* data, size_t size,
                                   WifiUpdateCommand& out, const char*& error) {
  out = WifiUpdateCommand{};
  error = "invalid_json";
  if (!data || !size || size > 512) return false;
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
  error = "invalid_action";
  if (!isWifiUpdateAction(data, size)) return false;
  error = "unexpected_fields";
  for (JsonPairConst pair : obj) {
    const char* key = pair.key().c_str();
    const bool allowed = !std::strcmp(key, "action") || !std::strcmp(key, "state") ||
                         !std::strcmp(key, "duration_s") || !std::strcmp(key, "ssid") ||
                         !std::strcmp(key, "password") || !std::strcmp(key, "request_id");
    if (!allowed) return false;
  }
  error = "invalid_state";
  if (!obj["state"].is<const char*>()) return false;
  const JsonString state = obj["state"].as<JsonString>();
  if (state.size() == 3 && std::memcmp(state.c_str(), "off", 3) == 0) {
    if (obj.size() != 2) { error = "unexpected_fields"; return false; }
    out.on = false;
    error = nullptr;
    return true;
  }
  if (!(state.size() == 2 && std::memcmp(state.c_str(), "on", 2) == 0)) return false;

  out.on = true;
  error = "invalid_duration";
  if (obj["duration_s"].is<int>() || obj["duration_s"].is<unsigned int>()) {
    const long long raw = obj["duration_s"].as<long long>();
    if (raw < kMinWifiApDurationS || raw > kMaxWifiApDurationS) return false;
    out.duration_s = static_cast<uint16_t>(raw);
  } else if (!obj["duration_s"].isNull()) {
    return false;
  }

  error = "invalid_password";
  if (!obj["password"].is<const char*>()) return false;
  const JsonString password = obj["password"].as<JsonString>();
  if (!validWifiPassword(password.c_str(), password.size())) return false;
  std::memcpy(out.password, password.c_str(), password.size());
  out.password[password.size()] = '\0';

  if (!obj["ssid"].isNull()) {
    error = "invalid_ssid";
    if (!obj["ssid"].is<const char*>()) return false;
    const JsonString ssid = obj["ssid"].as<JsonString>();
    if (!validSsidText(ssid.c_str(), ssid.size())) return false;
    std::memcpy(out.ssid, ssid.c_str(), ssid.size());
    out.ssid[ssid.size()] = '\0';
  }
  if (!obj["request_id"].isNull()) {
    error = "invalid_request_id";
    if (!obj["request_id"].is<const char*>()) return false;
    const JsonString rid = obj["request_id"].as<JsonString>();
    if (!validRequestId(rid.c_str(), rid.size())) return false;
    std::memcpy(out.request_id, rid.c_str(), rid.size());
    out.request_id[rid.size()] = '\0';
  }
  error = nullptr;
  return true;
}

}  // namespace roztash
