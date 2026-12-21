// gateway/wifi_update.h — حالت آپدیت وای‌فای: هات‌اسپات موقت + پنل وب + OTA
//
// جریان کار:
//   فرمان {"action":"wifi_ap","state":"on",...} → AP با WPA2 (ssid/password) و
//   WebServer روی پورت ۸۰ بالا می‌آید (آدرس 192.168.4.1). پنل نسخهٔ فعلی و
//   وضعیت را نشان می‌دهد و فرم آپلود .bin دارد؛ Update.h تصویر را در اسلات
//   دیگر می‌نویسد و دستگاه ری‌استارت می‌شود. اگر تا پایان مهلت فرمان off نآمد،
//   AP خودش بسته می‌شود.
//
// محافظ بوت (otaGuard): بعد از آپلود موفق و ری‌استارت، فریمور جدید «آزمایشی»
// حساب می‌شود؛ اگر در همان بوت اول به MQTT وصل و وضعیت را منتشر کرد تأیید
// می‌شود، وگرنه در بوت بعدی بوت‌لودر به اسلات قبلی برمی‌گردد (بدون Kconfig).
#pragma once

#include <Arduino.h>
#include <WebServer.h>
#include <WiFi.h>
#include <functional>

namespace roztash {

class WifiUpdateManager {
 public:
  using EventFn = std::function<void(const char* type, const char* detail)>;
  using StatusFn = std::function<String()>;

  void begin(const char* gw_id, const char* fw_version, EventFn on_event,
             StatusFn status_json);
  bool start(const char* ssid, const char* password, uint16_t duration_s);
  void stop(const char* reason);
  void loop();
  bool active() const { return active_; }
  uint32_t secondsLeft() const;
  const char* ssid() const { return ssid_; }

 private:
  void _registerRoutes();
  void _sendPanel();
  void _sendStatus();
  void _handleUpload();
  void _handleUpdateDone();
  bool _authorized();
  void _emit(const char* type, const char* detail);

  WebServer server_{80};
  const char* gw_id_ = "";
  const char* fw_version_ = "";
  EventFn on_event_;
  StatusFn status_json_;
  char ssid_[33] = {0};
  char password_[65] = {0};
  bool active_ = false;
  uint32_t started_ms_ = 0;
  uint32_t deadline_ms_ = 0;
  bool update_ok_ = false;
  String update_error_;
  uint32_t reboot_at_ms_ = 0;
  bool reboot_pending_ = false;
};

// ── محافظ بوت OTA ────────────────────────────────────────────────────────────
// onBoot() را اولین خط setup() صدا بزنید؛ confirm() را وقتی MQTT وصل شد و
// وضعیت منتشر شد؛ noteTrialBeforeReboot() را پیش از ESP.restart() بعد از آپلود.
void otaOnBoot();
void otaConfirm();
void otaNoteTrialBeforeReboot();

}  // namespace roztash
