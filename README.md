# حكاية تقدير · Talabat event check-in

الرايدر بيدخل رقمه التعريفي الأول. لو الرقم موجود في كشف الإيفنت، بتظهر شاشة الاسم والسيلفي. بعد كتابة الاسم وحفظ السيلفي، بيظهر كارت الدخول بالـQR. المشارك يقدر يحمله PNG، ويفضل ظاهر على نفس المتصفح بعد ما يقفل الصفحة ويفتحها تاني طالما بيانات الموقع محفوظة.

## تشغيل النسخة التجريبية

من مجلد المشروع على Windows، باستخدام Python 3.10 أو أحدث:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py --demo
```

- [صفحة التسجيل](http://localhost:8000/) تقبل رايدر `1001` / `أحمد علي`، وموظف `employee@example.com` / `سارة محمود`، ورايدر `1003` / `نور حسن` لنتيجة `RIDER PLUS`.
- إصدار تذكرة الرايدر يعتمد على الرقم المسجّل، مع كتابة الاسم والتقاط سيلفي من الكاميرا الأمامية وحفظه. الكارت بيعرض الاسم المسجّل في الكشف. للتشغيل المحلي اضبط `R2_ENDPOINT` و`R2_BUCKET` و`R2_ACCESS_KEY_ID` و`R2_SECRET_ACCESS_KEY` في `.env.local`. الديمو المحلي يقدر يحفظ صور الاختبار على القرص عند غياب إعدادات R2 بالكامل.
- اضبط `DATABASE_URL` في `.env.local` بعنوان Neon المجمّع. التذاكر وتسجيلات الدخول التجريبية بتتحفظ في `talabat_demo`، والإيفنت الفعلي في `talabat_event`. عند غياب المتغير، التطبيق يستخدم قاعدة SQLite المحلية.
- تذاكر VIP بتتولد من صفوف `kind=vip` و`role=VIP` في الكشف. شغّل `python app.py --roster instance/roster.csv --export-vip` بنفس إعدادات قاعدة البيانات اللي هيستخدمها السكانر. ملفات PNG وفهرس الأسماء في `instance/vip-tickets`.
- [لينك السكانر التجريبي](http://localhost:8000/scan#key=talabat-demo) بيفتح الكاميرا من زر التشغيل.
- شغّل الكاميرا من البوابة ووجّهها لكارت الدخول. الكود بيتقري داخل المتصفح.
- أول اسكان بيعرض وظيفة صاحب التذكرة على كامل الشاشة لمدة ٣ ثواني. الاسكان المتكرر بيعرض رسالة إن الدخول اتسجّل قبل كده.
- لو عايز تبدأ تجربة مستقلة بسجل دخول فاضي، شغّل `app.py --demo --db instance/demo-new.sqlite3` باسم ملف جديد.

## السكانر على Android وiPhone

شغّل `/scan` على Safari في iPhone أو Chrome في Android من رابط HTTPS واسمح بالكاميرا. السكانر يبدأ من وسط الفريم ويفحص كل الصورة كل رابع قراءة. قارئ الـQR الأساسي هو ZXing WebAssembly داخل Web Worker. المتصفحات اللي تدعم نقل `VideoFrame` بتجهّز صورة الاسكان جوّه الـWorker كمان. لو تحميل WebAssembly اتأخر أو فشل، jsQR يبدأ القراءة، وبعد جاهزية ZXing بتكمل القراءة عليه. الفيديو بيفضل داخل الجهاز، والسيرفر بيستقبل رمز التذكرة للتحقق.

## ترتيب الملفات

- `app.py` لخدمة Flask والتحقق من التذاكر، و`templates/` لشاشات التسجيل والبوابة.
- `public/static/scanner/` فيه واجهة السكانر، جدولة الفريمات، اختيار القارئ والـWorker.
- `public/static/campaign/` فيه الرسومات المستخدمة فعلًا. الفولدر الأصلي `Talabat_Event_Design` ونسخته المضغوطة بيفضلوا مراجع محلية.
- `tests/` فيه اختبار قراءة QR على Chromium وWebKit بفريمات محاكاة، بما فيها حالة تأخر تحميل محرك القراءة.

شغّل اختبار السكانر بعد تثبيت Playwright ومتصفحاته:

```powershell
.venv\Scripts\python.exe -m pip install playwright
.venv\Scripts\python.exe -m playwright install chromium webkit
.venv\Scripts\python.exe -m unittest discover -s tests -p test_scanner_browser.py
```

## GitHub وVercel

ارفع المشروع على مستودع GitHub، ومن Vercel اختار **Add New → Project → Import**. اختار جذر المشروع وخلّي إعدادات Flask المُكتشفة تلقائيًا. ملفات `public/` بتتقدم من CDN، وملفات التهيئة موجودة في المشروع. لو المجلد لسه مش Git repo، شغّل `git init -b main` قبل إضافة الملفات والـcommit.

قبل أول Deploy، ضيف المتغيرات دي في بيئة Vercel اللي هتجرب عليها:

| المتغير | القيمة |
| --- | --- |
| `TALABAT_VERCEL_DEMO` | `1` |
| `USHER_ACCESS_KEY` | كود عشوائي من ٦ إلى ١٨٠ حرف لفتح `/scan` في الديمو |

على رابط النشر افتح `/` للتسجيل وابعت لفريق الدخول لينك `/scan#key=YOUR_KEY` بعد استبدال `YOUR_KEY` بقيمة `USHER_ACCESS_KEY` بترميز URL. اللينك بيفعّل جلسة الاسكان تلقائيًا، وبعدها المتصفح بيشيل الكود من العنوان. النشر المتصل بـNeon بيستخدم الكشف الحقيقي عند وجوده في `talabat_event.roster`. لاستيراده شغّل `python import_roster.py instance/roster.csv`، ثم أعد النشر. الأمر يضيف أو يحدّث الصفوف الواردة في CSV، وسجل حضور التجربة منفصل عن سجل الإيفنت.

## تشغيل الإيفنت على سيرفر واحد محليًا

1. جهّز CSV بترميز UTF-8 بنفس أعمدة [الملف التجريبي](demo-roster.csv) وهي `id,name,role`. استخدم الرقم التعريفي كما هو، بما فيه الأصفار اللي على الشمال. اكتب أسماء الوظائف الحقيقية في عمود `role` وهتظهر مباشرة عند الاسكان.
2. احفظ الكشف على السيرفر في `instance/roster.csv` أو في مسار خاص. اضبط متغير البيئة `USHER_ACCESS_KEY` على كود عشوائي طوله ١٦ حرف أو أكتر وشاركه مع فريق الدخول فقط. لو عدّلت الكشف أعد تشغيل التطبيق.
3. شغّل التطبيق خلف عنوان HTTPS. رابط التسجيل اللي هيتبعت للموظفين هو `/`، ورابط الأشرز هو `/scan#key=YOUR_KEY` بنفس الطريقة. HTTPS مطلوب لكاميرا الموبايل ولجلسة فريق الدخول في وضع الإيفنت.

```powershell
.venv\Scripts\python.exe app.py --roster instance/roster.csv --db instance/event.sqlite3
```

التطبيق بيسمع على `127.0.0.1:8000` افتراضيًا. لو منصة الاستضافة بتطلب الربط بجميع الواجهات، أضف `--host 0.0.0.0` وخلي HTTPS على منصة الاستضافة. التطبيق بيقرأ `PORT` لو متاح. لو الـreverse proxy بيضبط عنوان الزائر في `X-Forwarded-For`، مرّر عنوان الـproxy نفسه في `--trusted-proxy` علشان حد المحاولات يتحسب لكل عنوان زائر.

مع Neon، شغّل الخدمة بنفس `DATABASE_URL` وكشف الإيفنت على كل نسخة. لو بتستخدم SQLite، شغّل نسخة واحدة على قرص دائم. لإيفنت جديد استخدم قاعدة بيانات جديدة وعنوانًا مختلفًا لو هيتم إعادة استخدام الأجهزة، لأن المتصفح بيحتفظ بالتذكرة حسب عنوان الموقع.

الواجهة مبنية على الشاشات والرسومات المرفقة في `Talabat_Event_Design`. ملفات الرسم المستخدمة وقت التشغيل موجودة في `public/static/campaign/`. التراخيص المرفقة [ZXing WASM](public/static/vendor/zxing-3.1.8/LICENSE.txt) و[ZXing-C++](public/static/vendor/zxing-3.1.8/ZXing-C++-LICENSE.txt) و[jsQR](public/static/vendor/jsQR-LICENSE.txt) و[Noto Sans Arabic](public/static/fonts/OFL.txt).
