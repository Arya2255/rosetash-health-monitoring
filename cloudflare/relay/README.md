# رلهٔ ابری روزتاش (Cloudflare Worker + D1)

«صندوق پستی» بین رایانهٔ کارخانه (میزبان) و اپ موبایل. بدون سرور، بدون تونل،
داخل سقف مجانی کلادفلر.

## وضعیت استقرار (۲۰۲۶-۱۲-۲۰)

- Worker: `rozetash-relay` در حساب `Bbcd3146@gmail.com's Account`
- آدرس اصلی: `https://relay.rosetash-moe.ir` (روت `relay.rosetash-moe.ir/*` روی زون
  `rosetash-moe.ir`؛ رکورد AAAA/W→ proxy ساخته شده)
- آدرس پشتیبان: `https://rozetash-relay.bbcd3146.workers.dev`
- D1: `rozetash-relay` با شناسهٔ `f320aa84-88c5-475e-82d5-ef25329d3c44`؛ همهٔ جدول‌ها ساخته شدند
- `HOST_TOKEN` به‌صورت secret binding روی Worker است و مقدارش **خارج از مخزن** در
  `/opt/data/rosetash-host-token.txt` نگه داشته می‌شود (در مخزن عمومی نیست)
- تست زنده روی نسخهٔ مستقر: users sync، state push، درخواست OTP (صف میزبان)،
  verify و توکن، `/api/app/state`، صف دستور و برداشتن آن — همه موفق

## راه‌اندازی (یک بار)

```bash
npm i -g wrangler            # یا: npx wrangler
wrangler login

wrangler d1 create rozetash-relay
# شناسهٔ database_id را از خروجی بردارید و در wrangler.toml جای
# REPLACE_WITH_D1_DATABASE_ID بگذارید

wrangler d1 execute rozetash-relay --remote --file schema.sql
wrangler secret put HOST_TOKEN       # یک رشتهٔ تصادفی طولانی؛ همین را در برنامه میزبان بگذارید
# اختیاری: برای ارسال ایمیل کد ورود از داخل Worker
# wrangler secret put RESEND_API_KEY
# و در wrangler.toml:  MAIL_FROM = "no-reply@rosetash-moe.ir"

wrangler deploy
```

بعد از deploy آدرس شبیه `https://rozetash-relay.<account>.workers.dev` می‌گیرید.
برای دامنهٔ خودتان: `wrangler deploy --routes` یا در داشبورد Workers → Settings → Domains.

## نقطه‌ها

| متد و مسیر | احراز هویت | کار |
| --- | --- | --- |
| `GET /api/health` | — | سلامت رله |
| `POST /api/auth/otp` `{email}` | — | بررسی ایمیل مجاز، ساخت کد ۶ رقمی (۵ دقیقه، ۵ تلاش)؛ اگر `RESEND_API_KEY` نباشد، دستور `send_otp` در صف میزبان می‌گذارد تا با SMTP خودش ایمیل بزند |
| `POST /api/auth/verify` `{email, code}` | — | توکن نشست (۷ روز) + نقش |
| `POST /api/auth/logout` | نشست | باطل‌کردن توکن |
| `POST /api/host/users` `{users:[{email,role,name}]}` | `HOST_TOKEN` | همگام‌سازی فهرست ادمین‌ها (ایمیل‌های حذف‌شده غیرفعال می‌شوند) |
| `POST /api/host/state` `{snapshot, map, gateways}` | `HOST_TOKEN` | وضعیت جاری (هر بخش ≤ ۱٫۸ مگابایت) + ثبت قلب میزبان |
| `POST /api/host/alerts` `{alerts:[…]}` | `HOST_TOKEN` | افزودن هشدار (uid تکراری نادیده گرفته می‌شود) |
| `GET /api/host/commands` | `HOST_TOKEN` | برداشتن تا ۲۰ دستور «در انتظار» (status → taken) |
| `POST /api/host/commands/done` `{id, ok, result}` | `HOST_TOKEN` | نتیجهٔ اجرای دستور |
| `GET /api/app/state` | نشست | snapshot + map + gateways + `host_online` (قلب میزبان ≤ ۹۰ ثانیه) |
| `GET /api/app/alerts?since=` | نشست | هشدارها (حداکثر ۱۰۰) |
| `POST /api/app/alerts/ack` `{uid}` | نشست | تأیید هشدار (فقط یک بار) |
| `POST /api/app/commands` `{kind, payload}` | نشست | دستور برای میزبان: `alarm_on`, `alarm_off`, `measure_temp`, `ack_alert`, `reload` |
| `GET /api/app/commands` | نشست | ۲۰ دستور آخر + وضعیت/نتیجه |
| `POST /api/app/push-token` `{token, platform}` | نشست | ذخیرهٔ توکن FCM دستگاه |

## اجرای تست‌ها (بدون wrangler)

```bash
cd cloudflare/relay
node --test test/
```

تست‌ها Worker را مستقیم صدا می‌زنند و D1 را با `node:sqlite` شبیه‌سازی می‌کنند.

## سمت میزبان

`src/relay_client.py` (کلاینت + نخ پس‌زمینه) و `src/relay_state.py` (ساخت وضعیت
از دادهٔ پل). در `src/main.py` وقتی روشن باشد شروع می‌شود:

```
ROZTASH_RELAY=1                     # روشن/خاموش
ROZTASH_RELAY_URL=…                 # پیش‌فرض https://relay.rosetash-moe.ir
ROZTASH_RELAY_TOKEN=…               # HOST_TOKEN (یا فایل rosetash-relay-token در پوشهٔ داده)
ROZTASH_RELAY_PUSH_S=20             # فاصلهٔ ارسال وضعیت
ROZTASH_RELAY_POLL_S=10             # فاصلهٔ پرس‌وجوی دستورها
```

یا از کارت «اپ اندروید و رلهٔ ابری» در **تنظیمات** (فقط ادمین اصلی): آدرس،
توکن، سوئیچ اتصال، «تست اتصال» و «حذف توکن».
دستورهای پشتیبانی‌شده روی میزبان: `send_otp` (ایمیل با SMTP خود برنامه)،
`alarm_on`/`alarm_off` (رلهٔ آژیر گیت‌وی) و `ack_alert`.

## نکته‌ها

- `HOST_TOKEN` فقط سمت میزبان و در Worker است؛ در اپ اندروید نیست.
- کد OTP فقط به‌صورت هش SHA-256 در D1 ذخیره می‌شود.
- ارسال FCM هنوز در Worker پیاده نشده؛ جدول `push_tokens` آماده است و ارسال
  در فاز ۳ به یک Worker دیگر/همین Worker با سرویس‌اکانت Firebase اضافه می‌شود.
- در پلن رایگان: Workers ۱۰۰٬۰۰۰ درخواست در روز، D1 ۱۰۰٬۰۰۰ نوشتن و ۵ میلیون
  خواندن در روز. حجم این رله در حد چند هزار در روز است.
