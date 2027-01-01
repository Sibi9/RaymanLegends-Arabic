# Rayman Legends — تعريب كامل (Arabic Localization)

تعريب عربي كامل للعبة **Rayman Legends** (نسخة PC) — القوائم والخيارات
والحوارات والتعليمات والإنجازات وترجمة مقدمة اللعبة السينمائية، مع خط عربي
مشكّل مدمج داخل اللعبة.

## المحتويات
- `files/` — الملفات الجاهزة للتثبيت:
  - `localisation.loc8` — النصوص العربية (1713 نصًا) في خانة اللغة الفنلندية (16)
  - `font02.tfn.ckd` + `font02_0.tga.ckd` — خط عربي مضاف (413 حرفًا: 284 أصلية + 129 عربية مشكّلة)، الأطلس موسّع إلى 2048×1024
  - `fonteffectpresets.isg.ckd` — إزالة ظل الترجمة المزعج
  - `cine_gameintro.srt` — ترجمة مقدمة اللعبة (تُنسخ إلى مجلد `video\`)
- `Install-Arabic.ps1` — مثبت آمن (نسخ احتياطي تلقائي + استرجاع بـ `-Uninstall`)
- `src/` — نصوص الترجمة (JSON) والدفعات
- `scripts/` — أدوات البناء والاستخراج كاملة (قابلة لإعادة الإنتاج)
- `RELEASE.json` — الهاشات والبيانات الوصفية

## التثبيت
يتطلب Python 3 (`py`) وصلاحية كتابة في مجلد اللعبة:
```powershell
powershell -ExecutionPolicy Bypass -File .\Install-Arabic.ps1 -GameDir "C:\Games\RaymanLegends"
```
ثم شغّل اللعبة. العربية تُفرض عبر خانة اللغة الفنلندية (16) — المثبّت
يضبط `cmdline.txt` (`language=16`) و`codex.ini` إن وُجد (`Language=finnish`).

الاسترجاع:
```powershell
powershell -ExecutionPolicy Bypass -File .\Install-Arabic.ps1 -GameDir "C:\Games\RaymanLegends" -Uninstall
```

## كيف بُني التعريب (تقنيًا)
1. فكّ صيغة `localisation.loc8` ‏(13 قسم لغة × 1719 نصًا، كل الأقسام محفوظة بايتًا-ببايت عدا القسم المستهدف).
2. ترجمة كل النصوص مع الحفاظ على الوسوم `[actor:…]/[icon:…]/[m:…]` والأسطر.
3. تشكيل عربي مسبق إلى Presentation Forms-B بالترتيب البصري (المحرك لا يشكّل ولا يدعم RTL).
4. فكّ صيغة خط TFN وتوسيع أطلس الحروف، إضافة 129 رسمة عربية، إعادة حزم IPK بأداة مكتوبة خصيصًا (`scripts/ipk_repack.py`).
5. ترجمة مقدمة الفيلم عبر SRT أصلي في المحرك (`loc=<id>` cues بتوقيتات الكلام).

## ملاحظات
- هذا التعريب يغيّر قسم اللغة الفنلندية فقط؛ بقية اللغات سليمة.
- لا يشمل دبلجة صوتية: أصوات الشخصيات تبقى كما هي (همهمات + سرد المقدمة بالإنجليزية مع ترجمة مرئية عربية أسفل الشاشة).
- لحاملين نسخ Steam الأصلية: ثبّت عبر الخيارات لغة Finnish من لانشر Steam إن لم تعمل الوسائط التلقائية.

## الاعتمادات
- أدوات باتش `.loc8`/`secure_fat` من مشروع wukko ‏(MIT) — `ubiart-loc8-converter` مرجعًا للبنية الأولية.
- دراسة صيغ UbiArt من BinarySerializer.UbiArt وRayCarrot/RaymanControlPanel (مراجع بحثية).
- التحليل العكسي للـ EXE عبر REA/Ghidra.

Fan-made localization for personal use. Rayman Legends © Ubisoft.
