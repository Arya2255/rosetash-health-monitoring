# حالت آپدیت وای‌فای (AP موقت + پنل وب + OTA)

برای گیتوی‌هایی که روی سقف نصب شده‌اند و دسترسی USB سخت است: بعد از یک بار
فلش USB با این فریمور، هر به‌روزرسانی بعدی از روی وای‌فای خود گیتوی انجام
می‌شود.

## جریان کار

1. در اپ: **گیتوی‌ها ← آزمون مستقیم مچ‌بند با گیت‌وی** → گیتوی را انتخاب و
   دکمهٔ **«حالت آپدیت وای‌فای (OTA)»** را بزنید.
2. رمز ثابت را که کاربر در «تنظیمات ← حالت آپدیت وای‌فای گیتوی‌ها» ذخیره کرده
   برمی‌دارد و در `roztash/<gw>/cmd` می‌فرستد:
   ```json
   {"action":"wifi_ap","state":"on","ssid":"Rosetash-gw-1",
    "password":"Ab12Cd34","duration_s":600,"request_id":"wu-…"}
   ```
   اپ ssid و آدرس را نشان می‌دهد (`http://192.168.4.1`، نام کاربری `admin`،
   رمز همان رمزی که در تنظیمات ذخیره کرده‌اید). اگر رمزی تنظیم نشده باشد،
   کارت گیتوی‌ها درخواست را رد می‌کند. رمز در پل ذخیره نمی‌شود: فقط از بدنهٔ
   درخواست امضاشدهٔ برنامه به پل و از آنجا به فرمان MQTT می‌رود؛ روی ویندوز با
   DPAPI و در بقیهٔ سیستم‌ها با دسترسی ۰۶۰۰ ذخیره می‌شود، و در لاگ/تلمتری/مخزن
   نمی‌آید. برای توسعه می‌توانید `ROZTASH_WIFI_AP_PASSWORD` را هم بدهید.
3. گیتوی هات‌اسپات WPA2 باز می‌کند (کانال ۱، حداکثر ۲ کلاینت)؛ تا پایان
   `duration_s` (پیش‌فرض ۶۰۰ ثانیه، بازهٔ مجاز ۳۰..۳۶۰۰) یا فرمان `state:"off"`.
4. با موبایل/لپ‌تاپ به همان وای‌فای وصل شوید و `http://192.168.4.1` را باز کنید:
   پنل نسخهٔ فعلی فریمور، شناسهٔ گیتوی، IP اترنت، وضعیت MQTT، زمان روشن‌بودن و
   حافظهٔ آزاد را نشان می‌دهد و فرم آپلود `.bin` دارد (نوار پیشرفت با JS).
5. آپلود `.bin` → `Update` تصویر را در اسلات دیگر (app1/app0) می‌نویسد →
   دستگاه ری‌استارت می‌کند → AP بسته می‌شود و گیتوی روی اترنت برمی‌گردد.
   نسخهٔ جدید در `status` می‌آید و اپ نشانش می‌دهد.

رویدادها روی `roztash/<gw>/event` (type/detail): `wifi_ap`
(`on;ssid=…;ip=…;duration_s=…` یا `off;reason=cmd_off|duration|restart`)،
`ota_started`، `ota_ok`، `ota_failed`، `wifi_ap_error`.

## پیش‌نیاز و پارتیشن

- پارتشن فعلی (`PartitionScheme=min_spiffs`) از قبل `otadata` + `app0` + `app1`
  دارد؛ تغییر پارتیشن لازم نیست.
- **یک بار** باید با USB فلش شود (فریمور `0.7.1-wifi-update` یا بالاتر). بعد
  از آن OTA از پنل وب کار می‌کند. برای حفظ `config.json` و LittleFS می‌شود فقط
  `app.bin` را در آدرس `0x10000` نوشت.

## محافظ بوت و برگشت خودکار

- بعد از `Update.end(true)` نسخهٔ در حال اجرا به‌عنوان «قبلی» در NVS ثبت و
  `trial=1` ذخیره می‌شود.
- در بوت اول نسخهٔ جدید `trial=2` می‌شود؛ اگر در همان بوت به MQTT وصل شد و
  `status` منتشر شد، `otaConfirm()` آن را نهایی می‌کند.
- اگر نسخهٔ جدید قبل از تأیید ریست/کرش کند، در بوت بعدی `otaOnBoot()` بوت‌لودر
  را به اسلات قبلی برمی‌گرداند و دستگاه به نسخهٔ سالم برمی‌گردد.
  (این محافظ در فریمورهای قدیمی‌تر وجود ندارد؛ بعد از اولین OTA فعال است.)

## نکات ایمنی و هم‌زیستی

- رمز AP در `config.json` گیتوی نوشته نمی‌شود و در تلمتری هم ثبت نمی‌شود؛
  فقط در حافظهٔ دستگاه تا خاموش‌شدن AP می‌ماند.
- AP فقط موقت است؛ در حالت عادی وای‌فای خاموش است و اسکن BLE دست‌نخورده می‌ماند.
  در طول حالت آپدیت، شروع «دور سلامت» جدید متوقف می‌شود تا نوشتن فلش با
  کار GATT تداخل نکند.
- پنل با HTTP ساده است (بدون TLS)؛ فقط در شبکهٔ موقت خود گیتوی استفاده شود.
- آپلود فقط با احراز هویت Basic (کاربر `admin` + رمز AP) پذیرفته می‌شود.

## فایل‌ها

| فایل | نقش |
| --- | --- |
| `firmware/gateway/wifi_update_command.h` | تجزیهٔ سخت‌گیرانهٔ فرمان `wifi_ap` (تست میزبان دارد) |
| `firmware/gateway/wifi_update.h/.cpp` | هات‌اسپات، WebServer، پنل، آپلود OTA، محافظ بوت |
| `firmware/gateway/mqtt_link.h/.cpp` | دریافت فرمان `wifi_ap` از `cmd` و `takeWifiUpdate` |
| `firmware/gateway/gateway.ino` | اتصال به loop/status، `otaOnBoot/otaConfirm`، نسخه `0.7.0-wifi-update` |
| `backend/wifi_update.py` | منطق خالص پل (ssid، رمز، مدت، فرمان) |
| `backend/bridge.py` | `POST /api/gateways/wifi_ap` → `gateway_wifi_update()` |
| `src/live.py` / `src/data.py` | `gateway_wifi_update()` (امضاشده، مثل بقیهٔ نوشتن‌ها) |
| `src/components/gateway_diagnostics.py` | دکمهٔ «حالت آپدیت وای‌فای (OTA)» + نمایش ssid/رمز/آدرس |
| `tests/test_wifi_update.py` | تست منطق و endpoint پل |
| `firmware/test/wifi_update_host_test.cpp` | تست تجزیهٔ فرمان |

## تست

```bash
/usr/bin/python3 tests/test_wifi_update.py
c++ -std=c++17 -O2 -Wall -Wextra -Werror -Ifirmware/gateway \
  -I"$HOME/Arduino/libraries/ArduinoJson/src" \
  firmware/test/wifi_update_host_test.cpp -o /tmp/wifi-update-host-test && /tmp/wifi-update-host-test
```
