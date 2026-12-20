# تلمتری و جعبهٔ سیاه روزتاش (عیب‌یابی از راه دور)

هدف: وقتی برنامه روی رایانهٔ دیگری (کنار ESP32) اجرا می‌شود، تیم بدون بازجویی
تلفنی بفهمد **کاربر چه کرد**، **پشت صحنه چه شد** و **کجا خطا داد**.

## سه چیزی که ثبت می‌شود

| نوع | منبع | مقصد |
| --- | --- | --- |
| رفتار کاربر | `applog.ui_interaction` (هر کلیک/تغییر کنترل، خودکار با `instrument_ui`) + `screen_viewed` در `main.go` | PostHog (`ui_interaction`, `screen_viewed`) |
| پشت صحنه | `remote._cf` (`cloudflare_api` با status/code/علت)، `bridge.publish` (`bridge_mqtt_publish`)، `bridge._send` (`bridge_http_write`)، خطاهای `applog.error/exception` و `bridge.log` | PostHog + Sentry |
| خطا/استثنا | `applog.error`, `applog.exception`, `telemetry.capture_exception` | Sentry (اگر DSN باشد) + PostHog (`app_error` / `app_exception`) |

ESP32: فعلاً لاگ‌های فریمور فقط روی Serial (USB) است. برای فرستادن آن از روی
کابل لن باید حلقهٔ لاگ + دستور «لاگ بده» به فریمور اضافه شود (فلش مجدد لازم
دارد) — مرحلهٔ بعد.

## معماری ماژول

`src/telemetry.py` (فقط کتابخانهٔ استاندارد، بدون وابستگی pip):

- `install(component, version)` — در `src/main.py:run_app` (component=`app`) و
  `backend/bridge.py:main` (component=`bridge`)
- صف روی دیسک: `~/.config/roztash/telemetry_queue.jsonl` (JSONL، سقف ۴۰۰۰ رکورد)
- ارسال دسته‌ای در نخ پس‌زمینه هر ۲۰ ثانیه با backoff (۱۵→۱۸۰ ثانیه)؛
  بدون اینترنت صف جمع می‌شود و بعداً می‌رود
- PostHog: `POST {host}/batch/` با `api_key` + `batch[].properties.distinct_id`
- Sentry: `POST {host}/api/<project>/envelope/` با هدر `X-Sentry-Auth`
- هیچ‌جا استثنا بیرون نمی‌دهد؛ اگر تلمتری خطا داد برنامه ادامه می‌دهد

## تنظیمات

اولویت: محیط → `~/.config/roztash/telemetry.json` → پیش‌فرض داخل بیلد.

```json
{
  "enabled": true,
  "posthog_key": "phc_...",
  "posthog_host": "https://us.i.posthog.com",
  "sentry_dsn": "https://<key>@<host>/<project>"
}
```

متغیرهای محیطی (هر دو املای `ROZTASH_*` و `ROSETASH_*`):

```
ROZTASH_TELEMETRY=0            خاموش کامل
ROZTASH_POSTHOG_KEY=...        کلید عمومی پروژه (راز نیست ولی قابل جایگزینی)
ROZTASH_POSTHOG_HOST=...
ROZTASH_SENTRY_DSN=...
ROZTASH_MACHINE_LABEL=...      برچسب دستگاه، مثلاً «لپ‌تاپ-دوست»
ROZTASH_TELEMETRY_QUEUE=...    مسیر صف (برای تست)
```

کلید پیش‌فرض PostHog پروژهٔ «Default project» و DSN پیش‌فرض پروژهٔ Sentry با
نام `rosetash-health-monitoring` (سازمان `alireza-wg`) در `src/telemetry.py`
(`DEFAULT_POSTHOG_KEY` / `DEFAULT_SENTRY_DSN`) قرار دارند؛ چون مخزن عمومی است
این کلیدها در کد دیده می‌شوند و «کلید کلاینت» محسوب می‌شوند (فقط اجازهٔ نوشتن
رویداد/خطا در همین دو پروژه). اگر خواستید عوضشان کنید کافی است
`telemetry.json` روی دستگاه را ویرایش کنید.

تأیید عملی ۲۰۲۶-۱۲-۲۰: رویداد `telemetry_selftest` در PostHog و خطای
`RuntimeError: rosetash telemetry selftest exception` به صورت
`ROSETASH-HEALTH-MONITORING-1` در Sentry دیده شد.

## حریم خصوصی

- `ui_interaction` فقط نام نما، نوع رخداد (on_click/on_change…)، نام کنترل و
  برچسب `diag:...` را می‌فرستد؛ **مقدار فیلدها، نام کارکن و دادهٔ سلامت هرگز**
  فرستاده نمی‌شود (`applog.ui_interaction` از قبل همین قاعده را دارد).
- MAC مچ‌بند در تلمتری نمی‌آید؛ در پل فقط شکل موضوع MQTT (`roztash/<gw>/cmd`)
  و کد وضعیت HTTP ثبت می‌شود.
- شناسهٔ دستگاه یک UUID تصادفی در `~/.config/roztash/telemetry_device_id` است.

## ارسال دستی (برای اینترنت فیلتر/قطع)

- صفحهٔ «لاگ برنامه» → دکمهٔ **«ارسال گزارش تشخیصی»** (کنار «خروجی zip»).
  وضعیت تلمتری (صف، آخرین ارسال، خطا) زیر نوار تشخیصی نوشته می‌شود.
- خروجی zip همان صفحه هنوز کار می‌کند برای ارسال دستی فایل.

## تست

```bash
python3 tests/test_telemetry.py        # بدون شبکه: صف، دستهٔ PostHog، envelope سنتری
python3 tests/test_applog.py           # لاگ و ui_interaction
python3 tests/test_bridge.py           # پل (نیاز به پایتون بدون /opt/hermes در path)
```

## بررسی سریع روی اینترنت

```bash
ROZTASH_CONFIG_HOME=/tmp/t python3 - <<'PY'
import sys; sys.path.insert(0, "src")
import telemetry
telemetry.install("app", version="0.9.6")
telemetry.track("telemetry_selftest", {"note": "hello"})
print(telemetry.flush(), telemetry.status())
PY
```

سپس در PostHog رویداد `telemetry_selftest` باید دیده شود.
