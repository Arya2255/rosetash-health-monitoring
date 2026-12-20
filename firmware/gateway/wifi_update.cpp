// gateway/wifi_update.cpp — هات‌اسپات موقت، پنل وب و OTA روی ESP32-S3.
#include "wifi_update.h"

#include <Preferences.h>
#include <Update.h>
#include <esp_ota_ops.h>
#include <esp_partition.h>

namespace roztash {

namespace {
constexpr const char* kAuthUser = "admin";
constexpr size_t kMaxSsid = 32;
constexpr size_t kMaxPassword = 63;
constexpr size_t kMinPassword = 8;

const char kPanelHtml[] PROGMEM = R"HTML(<!DOCTYPE html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>روزتاش — به‌روزرسانی گیت‌وی</title>
<style>
:root{color-scheme:light}
body{margin:0;background:#f1f2f4;font-family:Tahoma,'Segoe UI',sans-serif;color:#1a1a1a}
.wrap{max-width:640px;margin:0 auto;padding:18px}
.card{background:#fff;border:1px solid #e5e7ea;border-radius:14px;padding:18px;margin-bottom:14px}
h1{font-size:18px;margin:0 0 6px}
.muted{color:#75797e;font-size:12.5px}
table{width:100%;border-collapse:collapse;font-size:13px}
td{padding:6px 4px;border-bottom:1px solid #eef0f2}
td:first-child{color:#75797e;width:42%}
.badge{display:inline-block;padding:2px 8px;border-radius:999px;font-size:11.5px}
.ok{background:#e6f4eb;color:#1e8e4e}.bad{background:#fce7e8;color:#b3261e}
button{background:#1a1a1a;color:#fff;border:0;border-radius:10px;padding:10px 16px;font-size:14px;cursor:pointer}
button:disabled{opacity:.5;cursor:default}
input[type=file]{width:100%;margin:10px 0;font-size:13px}
.bar{height:10px;background:#eef0f2;border-radius:999px;overflow:hidden;margin-top:10px;display:none}
.bar i{display:block;height:100%;width:0;background:#1e8e4e;transition:width .2s}
.msg{font-size:13px;margin-top:10px}
.warn{color:#b26900;font-size:12px;line-height:1.8}
</style></head><body><div class="wrap">
<div class="card">
<h1>پنل به‌روزرسانی گیت‌وی روزتاش</h1>
<div class="muted">این صفحه فقط در «حالت آپدیت وای‌فای» در دسترس است و با بستن آن، غیرفعال می‌شود.</div>
</div>
<div class="card">
<table id="status"><tr><td>در حال خواندن وضعیت…</td><td></td></tr></table>
</div>
<div class="card">
<h1 style="font-size:15px">به‌روزرسانی فریمور (OTA)</h1>
<input id="file" type="file" accept=".bin">
<button id="send" onclick="upload()">آپلود و به‌روزرسانی</button>
<div class="bar" id="bar"><i id="fill"></i></div>
<div class="msg" id="msg"></div>
<div class="warn">فایل باید همان app.bin ساخته‌شده برای همین برد (ESP32-S3، ۱۶ مگابایت) باشد. در حین آپلود برق قطع نشود؛ دستگاه بعد از موفقیت خودش ری‌استارت می‌کند و اگر فریمور جدید در بوت اول به شبکه وصل نشود، خودکار به نسخهٔ قبلی برمی‌گردد.</div>
</div>
</div>
<script>
const fa = n => (n ?? '—').toString().replace(/\d/g, d => '۰۱۲۳۴۵۶۷۸۹'[d]);
async function load(){
  try{
    const r = await fetch('api/status',{cache:'no-store'});
    const s = await r.json();
    const rows = [
      ['نسخهٔ فریمور', s.version],
      ['شناسهٔ گیت‌وی', s.gw],
      ['آدرس اترنت', s.eth_ip || '—'],
      ['اتصال MQTT', s.mqtt_online ? 'وصل' : 'قطع'],
      ['زمان روشن بودن', fa(s.uptime_s) + ' ثانیه'],
      ['حافظهٔ آزاد', fa(Math.round((s.heap_free||0)/1024)) + ' کیلوبایت'],
    ];
    document.getElementById('status').innerHTML = rows.map(([k,v]) =>
      `<tr><td>${k}</td><td>${v}</td></tr>`).join('');
  }catch(e){ document.getElementById('status').innerHTML = '<tr><td>خواندن وضعیت ناموفق بود</td><td></td></tr>'; }
}
function upload(){
  const f = document.getElementById('file').files[0];
  const msg = document.getElementById('msg');
  if(!f){ msg.textContent = 'اول فایل .bin را انتخاب کنید'; return; }
  const fd = new FormData(); fd.append('firmware', f, f.name);
  const x = new XMLHttpRequest();
  const bar = document.getElementById('bar'), fill = document.getElementById('fill');
  document.getElementById('send').disabled = true; bar.style.display='block';
  x.open('POST', 'update');
  x.upload.onprogress = e => { if(e.lengthComputable){ const p = Math.round(e.loaded*100/e.total); fill.style.width = p+'%'; msg.textContent = 'در حال آپلود… ' + fa(p) + '٪'; } };
  x.onload = () => {
    if(x.status === 200){ msg.textContent = 'آپلود موفق بود؛ دستگاه در حال ری‌استارت است…'; fill.style.width='100%'; setTimeout(()=>{ load(); }, 8000); }
    else { msg.textContent = 'خطا: ' + (x.responseText || x.status); document.getElementById('send').disabled = false; }
  };
  x.onerror = () => { msg.textContent = 'ارتباط قطع شد؛ دوباره وصل شوید و تلاش کنید'; document.getElementById('send').disabled = false; };
  x.send(fd);
}
load();
</script></body></html>)HTML";

}  // namespace

bool WifiUpdateManager::start(const char* ssid, const char* password, uint16_t duration_s) {
  if (!ssid || !password) return false;
  const size_t ssid_len = strlen(ssid);
  const size_t pass_len = strlen(password);
  if (ssid_len == 0 || ssid_len > kMaxSsid) return false;
  if (pass_len < kMinPassword || pass_len > kMaxPassword) return false;
  if (active_) stop("restart");

  strlcpy(ssid_, ssid, sizeof ssid_);
  strlcpy(password_, password, sizeof password_);

  WiFi.mode(WIFI_AP);
  delay(100);
  if (!WiFi.softAP(ssid_, password_, 1, 0, 2)) {
    WiFi.mode(WIFI_OFF);
    return false;
  }
  _registerRoutes();
  server_.begin();
  active_ = true;
  started_ms_ = millis();
  deadline_ms_ = started_ms_ + (uint32_t)duration_s * 1000UL;
  update_ok_ = false;
  update_error_ = "";
  reboot_pending_ = false;

  char detail[160];
  snprintf(detail, sizeof detail, "on;ssid=%s;ip=%s;duration_s=%u", ssid_,
           WiFi.softAPIP().toString().c_str(), (unsigned)duration_s);
  _emit("wifi_ap", detail);
  return true;
}

void WifiUpdateManager::stop(const char* reason) {
  if (!active_) return;
  server_.stop();
  WiFi.softAPdisconnect(true);
  WiFi.mode(WIFI_OFF);
  active_ = false;
  char detail[64];
  snprintf(detail, sizeof detail, "off;reason=%s", reason ? reason : "manual");
  _emit("wifi_ap", detail);
}

void WifiUpdateManager::loop() {
  if (!active_) return;
  server_.handleClient();
  const uint32_t now = millis();
  if (reboot_pending_) {
    if (int32_t(now - reboot_at_ms_) >= 0) {
      delay(120);
      ESP.restart();
    }
    return;
  }
  if (int32_t(now - deadline_ms_) >= 0) stop("duration");
}

uint32_t WifiUpdateManager::secondsLeft() const {
  if (!active_) return 0;
  const uint32_t now = millis();
  return deadline_ms_ > now ? (deadline_ms_ - now) / 1000UL : 0;
}

void WifiUpdateManager::begin(const char* gw_id, const char* fw_version, EventFn on_event,
                              StatusFn status_json) {
  gw_id_ = gw_id ? gw_id : "";
  fw_version_ = fw_version ? fw_version : "";
  on_event_ = std::move(on_event);
  status_json_ = std::move(status_json);
}

void WifiUpdateManager::_emit(const char* type, const char* detail) {
  if (on_event_) {
    on_event_(type, detail ? detail : "");
  }
  Serial.printf("[wifi] %s %s\n", type ? type : "-", detail ? detail : "");
}

bool WifiUpdateManager::_authorized() {
  if (server_.authenticate(kAuthUser, password_)) return true;
  server_.requestAuthentication(BASIC_AUTH);
  return false;
}

void WifiUpdateManager::_sendPanel() {
  if (!_authorized()) return;
  server_.send_P(200, "text/html; charset=utf-8", kPanelHtml);
}

void WifiUpdateManager::_sendStatus() {
  if (!_authorized()) return;
  String json = status_json_ ? status_json_() : String("{}");
  server_.send(200, "application/json; charset=utf-8", json);
}

void WifiUpdateManager::_handleUpload() {
  if (!server_.authenticate(kAuthUser, password_)) return;
  HTTPUpload& up = server_.upload();
  switch (up.status) {
    case UPLOAD_FILE_START: {
      update_ok_ = false;
      update_error_ = "";
      _emit("ota_started", up.filename.c_str());
      if (!Update.begin(UPDATE_SIZE_UNKNOWN)) {
        const char* es = Update.errorString();
        update_error_ = String("begin_failed:") + (es ? es : "unknown");
      }
      break;
    }
    case UPLOAD_FILE_WRITE: {
      if (update_error_.length()) break;
      if (Update.write(up.buf, up.currentSize) != up.currentSize) {
        const char* es = Update.errorString();
        update_error_ = String("write_failed:") + (es ? es : "unknown");
        Update.abort();
      }
      break;
    }
    case UPLOAD_FILE_END: {
      if (!update_error_.length()) {
        if (Update.end(true)) {
          update_ok_ = true;
        } else {
          const char* es = Update.errorString();
          update_error_ = String("end_failed:") + (es ? es : "unknown");
        }
      }
      if (update_ok_) {
        otaNoteTrialBeforeReboot();
        _emit("ota_ok", fw_version_);
      } else {
        if (!update_error_.length()) update_error_ = "update_failed";
        _emit("ota_failed", update_error_.c_str());
      }
      break;
    }
    case UPLOAD_FILE_ABORTED: {
      Update.abort();
      update_error_ = "aborted";
      _emit("ota_failed", "aborted");
      break;
    }
    default:
      break;
  }
}

void WifiUpdateManager::_handleUpdateDone() {
  if (!_authorized()) return;
  server_.sendHeader("Connection", "close");
  if (update_ok_ && !update_error_.length()) {
    reboot_pending_ = true;
    reboot_at_ms_ = millis() + 1500;
    server_.send(200, "application/json", "{\"ok\":true,\"rebooting\":true}");
    return;
  }
  String msg = update_error_.length() ? update_error_ : "no_file";
  msg.replace("\"", "'");
  server_.send(400, "application/json", String("{\"ok\":false,\"error\":\"") + msg + "\"}");
}

void WifiUpdateManager::_registerRoutes() {
  server_.on("/", HTTP_GET, [this]() { _sendPanel(); });
  server_.on("/api/status", HTTP_GET, [this]() { _sendStatus(); });
  server_.on("/update", HTTP_POST, [this]() { _handleUpdateDone(); },
             [this]() { _handleUpload(); });
  server_.on("/reboot", HTTP_POST, [this]() {
    if (!_authorized()) return;
    reboot_pending_ = true;
    reboot_at_ms_ = millis() + 600;
    server_.send(200, "text/plain", "rebooting");
  });
  server_.onNotFound([this]() {
    if (!_authorized()) return;
    server_.send(404, "text/plain", "not found");
  });
}

// ── محافظ بوت OTA ────────────────────────────────────────────────────────────
// فضای NVS "roztash_ota": trial (0=عادی، 1=منتظر اولین بوت نسخهٔ جدید،
// 2=اولین بوت انجام شد ولی تأیید نشد) و prev (آدرس اسلات قبلی).
namespace {
constexpr const char* kOtaPrefsNs = "roztash_ota";
constexpr uint32_t kNoPrev = 0;
}

void otaNoteTrialBeforeReboot() {
  Preferences prefs;
  if (!prefs.begin(kOtaPrefsNs, false)) return;
  const esp_partition_t* running = esp_ota_get_running_partition();
  if (running) prefs.putUInt("prev", (uint32_t)running->address);
  prefs.putUChar("trial", 1);
  prefs.end();
}

void otaOnBoot() {
  Preferences prefs;
  if (!prefs.begin(kOtaPrefsNs, false)) return;
  const uint8_t trial = prefs.getUChar("trial", 0);
  if (trial == 1) {
    // First boot of the freshly flashed slot: wait for confirmation.
    prefs.putUChar("trial", 2);
    prefs.end();
    Serial.println("[ota] new firmware trial boot; waiting for network confirmation");
    return;
  }
  if (trial >= 2) {
    const uint32_t prev = prefs.getUInt("prev", kNoPrev);
    prefs.putUChar("trial", 0);
    prefs.remove("prev");
    prefs.end();
    const esp_partition_t* target = nullptr;
    esp_partition_iterator_t it = esp_partition_find(
        ESP_PARTITION_TYPE_APP, ESP_PARTITION_SUBTYPE_ANY, nullptr);
    while (it) {
      const esp_partition_t* cur = esp_partition_get(it);
      if (cur && cur->address == prev) {
        target = cur;
        break;
      }
      it = esp_partition_next(it);
    }
    esp_partition_iterator_release(it);
    if (target) {
      Serial.printf("[ota] new firmware failed to confirm; rolling back to 0x%06lx\n",
                    (unsigned long)target->address);
      if (esp_ota_set_boot_partition(target) == ESP_OK) {
        delay(100);
        ESP.restart();
      }
    }
    return;
  }
  prefs.end();
}

void otaConfirm() {
  Preferences prefs;
  if (!prefs.begin(kOtaPrefsNs, false)) return;
  const uint8_t trial = prefs.getUChar("trial", 0);
  if (trial != 0) {
    prefs.putUChar("trial", 0);
    prefs.remove("prev");
    Serial.println("[ota] new firmware confirmed healthy");
  }
  prefs.end();
}

}  // namespace roztash
