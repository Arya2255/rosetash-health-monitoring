# صفحهٔ «چند گیت‌وی» — قرارداد با پل

این صفحه (`src/views/multi_gateway.py`) فقط نمایش و ذخیره می‌کند. قاعدهٔ تخصیص، میانگین و جمع‌بندی در `src/multi_gateway.py` و پل (`backend/multi_gateway_rounds.py`) است.

## ۱. مسیرها

| روش | مسیر | کار |
|---|---|---|
| GET | `/api/multi-gateway/settings` | تنظیمات، نمونه‌های RSSI، آخرین دور |
| POST | `/api/multi-gateway/settings` | ذخیره تنظیمات (همان نقش تنظیمات پایش) |

مسیر با خط تیره است، نه زیرخط. `live.py` همین را صدا می‌زند.

## ۲. پاسخ GET (شکل واقعی پل)

```text
{ok, now_s,                      ساعت سرور (ثانیه)
 settings: {rssi_period_s, max_conn, move_alert_count, move_hysteresis_db},
 effective: {max_conn, build_cap},   سقف مؤثر پس از محدود شدن به سقف بیلد
 round_deadline_s,               مهلت هر دور (= فاصلهٔ پایش سلامت)
 round,                          شمارهٔ آخرین دور (عدد)
 open,                           آیا دور جاری باز است
 samples: [{gw, mac, rssi, t_s}],  نمونه‌های داخل پنجره (هم‌ساعت با now_s)
 last: {round, bands, unassigned, assignment, silent_gateways,
        missing_gateways, timed_out, move_alerts} | null }
```

- `last` فقط بعد از بسته شدن دور پر می‌شود؛ تا آن `null` است.
- `last.assignment` = `{gw: [mac, ...]}`؛ هر مچ‌بند فقط در گیت‌وی تخصیص‌یافته اندازه‌گیری می‌شود.
- `last.unassigned` = `{mac: reason}`؛ دلیل‌ها: `not_seen`، `no_free_gateway`.
- `last.bands` = `{mac: outcome}`؛ نتیجهٔ اندازه‌گیری یا دلیل شکست (`not_worn`، `connect_failed`، `measure_timeout`، `connection_lost`، `band_busy_scheduled`، `unknown`).

## ۳. پاسخ POST

بدنه باید هر چهار کلید را داشته باشد، به‌علاوهٔ `actor` (همان کاربری که امضا شده):

```json
{"rssi_period_s": 10, "max_conn": 10, "move_alert_count": 3,
 "move_hysteresis_db": 6.0, "actor": "owner@example.test"}
```

- `rssi_period_s` بین ۱ و ۶۰۰، `max_conn` بین ۱ و ۱۰، `move_alert_count` بین ۱ و ۹۹، `move_hysteresis_db` بین ۰ و ۳۰.
- پاسخ: `{ok: true}` یا `{ok: false, error}`؛ خطای `forbidden` با کد ۴۰۳.

## ۴. نگاشت صفحه

| بخش صفحه | منبع |
|---|---|
| تنظیمات | `settings` و `effective.max_conn` / `effective.build_cap` |
| نقشه | `samples` و جای گیت‌وی‌ها از `live_gateways()` (x و y بین ۰ تا ۱) |
| هشدار گاز | `alerts_active` با نوع `gas_detected` (از `live_status()`) |
| هشدار دیده‌نشده / روی دست نیست / اتصال ناموفق | `last.unassigned` و `last.bands` |
| هشدار جابه‌جایی | `last.move_alerts` و `settings.move_alert_count` |
| نتیجهٔ آخرین دور | `last` (هر مچ‌بند: گیت‌وی، دلیل، یا «تخصیص‌نشده») |

- مچ‌بندی که در دور «تخصیص‌نشده» است روی نقشه و در نتیجه با رنگ خاکستری و عبارت «تخصیص‌نشده» نشان داده می‌شود.
- دقت موقعیت از `position_estimate`: `ok` (دو گیت‌وی یا بیشتر)، `low` (یک گیت‌وی)، `none` (بدون موقعیت).

## ۵. تست‌ها

- `tests/test_multi_gateway_ui.py`: منطق نمایش روی پاسخ‌های نمونه با کلیدهای واقعی.
- `tests/test_multi_gateway_view.py`: ساخت صفحه با داده و بدون پل.
- `tests/test_multi_gateway_contract.py`: همان خروجی واقعی `backend/bridge.py` (دور بسته‌شده، POST) به صفحه داده می‌شود؛ مسیر GET و بدنهٔ POST هم بررسی می‌شود. HTTP واقعی و MQTT واقعی استفاده نمی‌شود.

## ۶. بررسی‌نشده

- نمایش واقعی صفحه روی دستگاه کاربر.
- جای نقطه‌ها روی تصویر کارخانه با داده زنده.
- رفتار دور روی گیت‌وی واقعی (فرم‌ور هنوز یک اندازه‌گیری در هر لحظه دارد؛ اتصال هم‌زمان هنوز نیست).
