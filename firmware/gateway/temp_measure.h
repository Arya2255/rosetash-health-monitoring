// gateway/temp_measure.h — فرمان دستی اندازه‌گیری دما و رطوبت (DHT11).
//
// فرمان روی roztash/<gw>/cmd می‌آید:
//   {"action":"measure_temp","request_id":"temp-<32 hex>","ttl_s":10}
// گیت‌وی سنسور را می‌خواند و نتیجه را روی roztash/<gw>/temp منتشر می‌کند:
//   {"gw":"...","request_id":"...","temperature":24.5,"humidity":48.0}
//
// فرمان‌های retained رد می‌شوند (مانند بقیهٔ فرمان‌ها) تا یک فرمان
// قدیمی از پایگاه پیام دوباره اجرا نشود.
#pragma once

#include <ArduinoJson.h>

#include <cstddef>
#include <cstdint>
#include <cstring>

namespace roztash {

struct TempMeasureCommand {
  char request_id[65]{};
  uint32_t received_ms = 0;
  uint32_t ttl_ms = 0;
  bool expired(uint32_t now) const { return uint32_t(now - received_ms) >= ttl_ms; }
};

// شناسهٔ درخواست: «temp-» + ۳۲ رقم هگز (هم‌شکل measure- ولی پیشوند جدا)
inline bool tempMeasureRequestId(const char* value, size_t size) {
  static constexpr char prefix[] = "temp-";
  if (!value || size <= sizeof(prefix) - 1 || size > 64 ||
      std::memcmp(value, prefix, sizeof(prefix) - 1) != 0) return false;
  for (size_t i = sizeof(prefix) - 1; i < size; ++i)
    if (!((value[i] >= '0' && value[i] <= '9') ||
          (value[i] >= 'a' && value[i] <= 'f'))) return false;
  return true;
}

// Strict, single-object parser. Accepted keys are exactly
// action, request_id and ttl_s.
inline bool parseTempMeasureCommand(const char* data, size_t size,
                                     TempMeasureCommand& out, const char*& error) {
  out = TempMeasureCommand{};
  error = "invalid_json";
  if (!data || !size || size > 1024) return false;
  auto ws = [](char c) { return c == ' ' || c == '\n' || c == '\r' || c == '\t'; };
  size_t first = 0;
  while (first < size && ws(data[first])) ++first;
  if (first == size || data[first] != '{') return false;
  size_t end = size;
  unsigned depth = 0;
  bool quoted = false, escaped = false, complete = false;
  for (size_t i = first; i < size; ++i) {
    const char c = data[i];
    if (quoted) {
      if (escaped) escaped = false;
      else if (c == '\\') escaped = true;
      else if (c == '"') quoted = false;
    } else if (c == '"') quoted = true;
    else if (c == '{' || c == '[') ++depth;
    else if (c == '}' || c == ']') {
      if (!depth) return false;
      if (--depth == 0) { end = i + 1; complete = true; break; }
    }
  }
  if (!complete) return false;
  for (size_t i = end; i < size; ++i) if (!ws(data[i])) return false;

  JsonDocument doc;
  if (deserializeJson(doc, data, size, DeserializationOption::NestingLimit(3)) ||
      !doc.is<JsonObject>()) return false;
  const JsonObjectConst obj = doc.as<JsonObjectConst>();
  if (obj.size() != 3) { error = "unexpected_fields"; return false; }
  for (JsonPairConst pair : obj) {
    const char* key = pair.key().c_str();
    if (std::strcmp(key, "action") && std::strcmp(key, "request_id") &&
        std::strcmp(key, "ttl_s")) {
      error = "unexpected_fields";
      return false;
    }
  }
  error = "invalid_action";
  if (!obj["action"].is<const char*>()) return false;
  const JsonString action = obj["action"].as<JsonString>();
  static constexpr char kAction[] = "measure_temp";
  if (action.size() != sizeof(kAction) - 1 ||
      std::memcmp(action.c_str(), kAction, sizeof(kAction) - 1)) return false;
  error = "invalid_request_id";
  if (!obj["request_id"].is<const char*>()) return false;
  const JsonString id = obj["request_id"].as<JsonString>();
  if (!tempMeasureRequestId(id.c_str(), id.size())) return false;
  std::memcpy(out.request_id, id.c_str(), id.size());
  out.request_id[id.size()] = '\0';
  error = "invalid_ttl";
  if (!obj["ttl_s"].is<uint32_t>()) return false;
  const uint32_t ttl = obj["ttl_s"].as<uint32_t>();
  if (ttl < 1 || ttl > 60) return false;
  out.ttl_ms = ttl * 1000UL;
  error = nullptr;
  return true;
}

inline bool isTempMeasureAction(const char* data, size_t size) {
  if (!data || !size || size > 1024) return false;
  JsonDocument doc;
  if (deserializeJson(doc, data, size, DeserializationOption::NestingLimit(3)) ||
      !doc.is<JsonObject>() || !doc["action"].is<const char*>()) return false;
  const JsonString action = doc["action"].as<JsonString>();
  static constexpr char kAction[] = "measure_temp";
  return action.size() == sizeof(kAction) - 1 &&
         std::memcmp(action.c_str(), kAction, sizeof(kAction) - 1) == 0;
}

// یک درخواست در جریان. فقط یکی هم‌زمان پذیرفته می‌شود.
class TempMeasureQueue {
 public:
  bool offer(const TempMeasureCommand& command, uint32_t now) {
    if (pending_ || active_) return false;
    queued_ = command;
    queued_.received_ms = now;
    pending_ = true;
    return true;
  }
  bool take(uint32_t now, TempMeasureCommand& out) {
    if (!pending_) return false;
    out = queued_;
    pending_ = false;
    queued_ = TempMeasureCommand{};
    if (out.expired(now)) return false;
    running_ = out;
    active_ = true;
    return true;
  }
  const TempMeasureCommand* activeCommand() const { return active_ ? &running_ : nullptr; }
  bool pending() const { return pending_; }
  bool active() const { return active_; }
  void finish() {
    if (!active_) return;
    running_ = TempMeasureCommand{};
    active_ = false;
  }
  void cancelPending() {
    pending_ = false;
    queued_ = TempMeasureCommand{};
  }

 private:
  TempMeasureCommand queued_{}, running_{};
  bool pending_ = false, active_ = false;
};

}  // namespace roztash
