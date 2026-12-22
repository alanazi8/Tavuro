<div dir="rtl">

&rlm;[English](README.md) | **العربية**

# &rlm;Tavuro

مشغّل IPTV لأنظمة Windows وmacOS وLinux: قوائم تشغيل M3U وحسابات Xtream Codes، ودليل برامج مع الإعادة، وتسجيل، وأفلام ومسلسلات تكملها من حيث توقفت. واجهته بالعربية والإنجليزية.

لا يأتي التطبيق بأي قنوات أو محتوى. أضف قائمة تشغيلك أو حسابك من مزوّد خدمة يحق لك استخدامه. اضغط **F1** داخل التطبيق لعرض الاختصارات.

بُني هذا التطبيق بمساعدة [Claude](https://claude.com)، مساعد الذكاء الاصطناعي من Anthropic.

## التثبيت

&rlm;**Windows 10 أو 11 (64 بت):** نزّل ملف التثبيت أو الملف المضغوط أو النسخة المحمولة من [صفحة الإصدارات](../../releases). التطبيق غير موقّع رقميًا، لذلك يحذّرك Windows في المرة الأولى: اختر **More info** (مزيد من المعلومات) ثم **Run anyway** (التشغيل على أي حال).

&rlm;**macOS 14 أو أحدث:** ثبّت [Homebrew](https://brew.sh)، ثم شغّل الأمر التالي داخل هذا المجلد كلما أردت فتح التطبيق:

</div>

```bash
bash run-macos.sh
```

<div dir="rtl">

&rlm;**Linux:** ثبّت Python 3.12 أو أحدث وlibmpv، ثم:

</div>

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

<div dir="rtl">

## اللغة

يبدأ التطبيق بلغة جهازك إن كانت العربية أو الإنجليزية. لتغييرها: **الإعدادات** › **المظهر** › **اللغة**، ثم أعد تشغيل التطبيق. تُعرض الشاشات مع العربية من اليمين إلى اليسار، ويمكنك من خيار **اتجاه الواجهة** تحتها إبقاؤها من اليسار إلى اليمين مع بقاء النص بالعربية.

كل النصوص العربية في الملف <code dir="ltr">tavuro/translations/ar.json</code>: النص الإنجليزي أولًا ثم ترجمته. عدّل النص العربي فقط، ثم أعد تشغيل التطبيق.

## البناء على Windows

تحتاج إلى Python 3.14 (64 بت)، وإلى [GitHub CLI](https://cli.github.com) مع تسجيل الدخول فيه (يسجّل المصدر الدقيق لكل نسخة من libmpv كما تطلب رخصة GPL).

</div>

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\tools\update_libmpv.ps1
.\build.ps1
.\tools\package.ps1
```

<div dir="rtl">

- &rlm;<code dir="ltr">update_libmpv.ps1</code> ينزّل libmpv. الخيار <code dir="ltr">-Check</code> يخبرك إن وُجد إصدار أحدث، والخيار <code dir="ltr">-Rollback</code> يتراجع عن التحديث.
- &rlm;<code dir="ltr">build.ps1</code> يبني التطبيق في <code dir="ltr">dist\Tavuro\Tavuro.exe</code>.
- &rlm;<code dir="ltr">package.ps1</code> ينشئ ملفات الإصدار (يحتاج إلى Inno Setup 6).

لتشغيل الاختبارات، مع وجود المجلد <code dir="ltr">vendor</code> في <code dir="ltr">PATH</code>:

</div>

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t tests
```

<div dir="rtl">

مكتبة libmpv هي التي تفك ترميز كل ما يرسله مزوّد الخدمة، لذلك حدّثها مرة في الشهر تقريبًا.

## بياناتك

لا يجمع التطبيق أي بيانات عن استخدامك. يسأل GitHub مرة في اليوم إن كان هناك إصدار جديد، ولا يرسل شيئًا عنك (يمكن إيقاف ذلك من الإعدادات › التحديثات). كل شيء يبقى على جهازك في أحد هذه المجلدات:

- &rlm;Windows: <code dir="ltr">%APPDATA%\Tavuro</code>
- &rlm;macOS: <code dir="ltr">~/Library/Application Support/Tavuro</code>
- &rlm;Linux: <code dir="ltr">~/.local/share/Tavuro</code>

بيانات الدخول إلى الحسابات مشفّرة (وعلى Linux من دون حلقة مفاتيح لتسجيل الدخول تُحفظ كما كُتبت).

**لا تشارك الملف <code dir="ltr">library.db</code> مع أحد:** تُحفظ فيه عناوين قنوات M3U كما كتبها مزوّد الخدمة، وكثيرًا ما تحتوي على بيانات دخولك.

الأفكار التي لم تُنفَّذ بعد في [TODO.md](TODO.md) (بالإنجليزية).

## الرخصة

&rlm;[GPL 3 أو أحدث](LICENSE)، والبرامج المضمّنة مذكورة في [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md). التقييمات للاستخدام الشخصي غير التجاري، والمعلومات مقدمة من IMDb ومستخدمة بإذن:

</div>

Information courtesy of IMDb (https://www.imdb.com). Used with permission.
