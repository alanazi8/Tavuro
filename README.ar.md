<div dir="rtl">

[English](README.md) | **العربية**

# StreamPilot

مشغّل IPTV لأنظمة Windows وmacOS وLinux: قوائم تشغيل M3U وحسابات Xtream Codes، ودليل برامج مع الإعادة، وتسجيل، وأفلام ومسلسلات تكملها من حيث توقفت. واجهته بالعربية والإنجليزية.

لا يأتي التطبيق بأي قنوات أو محتوى. أضف قائمة تشغيلك أو حسابك من مزوّد خدمة يحق لك استخدامه. اضغط **F1** داخل التطبيق لعرض الاختصارات.

## التثبيت

**Windows 10 أو 11 (64 بت):** نزّل ملف التثبيت أو الملف المضغوط أو النسخة المحمولة من [صفحة الإصدارات](../../releases). التطبيق غير موقّع رقميًا، لذلك يحذّرك Windows في المرة الأولى: اختر **More info** (مزيد من المعلومات) ثم **Run anyway** (التشغيل على أي حال).

**macOS 14 أو أحدث:** ثبّت [Homebrew](https://brew.sh)، ثم شغّل الأمر التالي داخل هذا المجلد كلما أردت فتح التطبيق:

</div>

```bash
bash run-macos.sh
```

<div dir="rtl">

**Linux:** ثبّت Python 3.12 أو أحدث وlibmpv، ثم:

</div>

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

<div dir="rtl">

## اللغة

يبدأ التطبيق بلغة جهازك إن كانت العربية أو الإنجليزية. لتغييرها: **الإعدادات** › **المظهر** › **اللغة**، ثم أعد تشغيل التطبيق. تُعرض الشاشات مع العربية من اليمين إلى اليسار، ويمكنك من خيار **اتجاه الواجهة** تحتها إبقاؤها من اليسار إلى اليمين مع بقاء النص بالعربية.

كل النصوص العربية في الملف <bdi dir="ltr"><code>streampilot/translations/ar.json</code></bdi>: النص الإنجليزي أولًا ثم ترجمته. عدّل النص العربي فقط، ثم أعد تشغيل التطبيق.

## البناء على Windows

تحتاج إلى Python 3.14 (64 بت).

</div>

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\tools\update_libmpv.ps1
.\build.ps1
.\tools\package.ps1
```

<div dir="rtl">

- <bdi dir="ltr"><code>update_libmpv.ps1</code></bdi> ينزّل libmpv. الخيار <bdi dir="ltr"><code>-Check</code></bdi> يخبرك إن وُجد إصدار أحدث، والخيار <bdi dir="ltr"><code>-Rollback</code></bdi> يتراجع عن التحديث.
- <bdi dir="ltr"><code>build.ps1</code></bdi> يبني التطبيق في <bdi dir="ltr"><code>dist\StreamPilot\StreamPilot.exe</code></bdi>.
- <bdi dir="ltr"><code>package.ps1</code></bdi> ينشئ ملفات الإصدار (يحتاج إلى Inno Setup 6).

لتشغيل الاختبارات، مع وجود المجلد <bdi dir="ltr"><code>vendor</code></bdi> في <bdi dir="ltr"><code>PATH</code></bdi>:

</div>

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t tests
```

<div dir="rtl">

مكتبة libmpv هي التي تفك ترميز كل ما يرسله مزوّد الخدمة، لذلك حدّثها مرة في الشهر تقريبًا.

## بياناتك

لا يجمع التطبيق أي بيانات عن استخدامك. كل شيء يبقى على جهازك في أحد هذه المجلدات:

- Windows: <bdi dir="ltr"><code>%APPDATA%\StreamPilot</code></bdi>
- macOS: <bdi dir="ltr"><code>~/Library/Application Support/StreamPilot</code></bdi>
- Linux: <bdi dir="ltr"><code>~/.local/share/StreamPilot</code></bdi>

بيانات الدخول إلى الحسابات مشفّرة (وعلى Linux من دون حلقة مفاتيح لتسجيل الدخول تُحفظ كما كُتبت).

**لا تشارك الملف <bdi dir="ltr"><code>library.db</code></bdi> مع أحد:** تُحفظ فيه عناوين قنوات M3U كما كتبها مزوّد الخدمة، وكثيرًا ما تحتوي على بيانات دخولك.

الأفكار التي لم تُنفَّذ بعد في [TODO.md](TODO.md) (بالإنجليزية).

## الرخصة

[GPL 3 أو أحدث](LICENSE)، والبرامج المضمّنة مذكورة في [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md). التقييمات: المعلومات مقدمة من IMDb (<https://www.imdb.com>)، ومستخدمة بإذن، للاستخدام الشخصي غير التجاري.

</div>
