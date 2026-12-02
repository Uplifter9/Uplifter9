# Majestic View 4.0.1 — דוח QA (Claude Code, 2026-12-02)

סביבה: קונטיינר ענן Linux, ללא GPU. Python 3.13 (מנוע) + Python 3.11 (מודלי אודיו, `.venv-audio`), FFmpeg, eSpeak NG, FluidSynth + FluidR3_GM, Chromium (Playwright), JDK 21, Gradle 8.14.3, Android SDK 35 / build-tools 35.0.0. לא בוצעה אף קריאה בתשלום ולא נעשה שימוש במפתחות ספקים.

## עבר — נבדק בפועל
| בדיקה | תוצאה |
|---|---|
| unittest (Py 3.13 ו-3.11) | 18/18 עברו (15 מקוריות + 3 רגרסיה חדשות `tests/test_v41_fixes.py`) |
| CLI render | `examples/demo.json` עם קריינות eSpeak NG ‏640×360, 24fps, 18.04 שנ' + שמע; `examples/hebrew.json` ‏360×640, 3.54 שנ' |
| שרת HTTP — מצב מוזיקה + 2 קליפים מיובאים | העלאת 2 MP4, סצנה 1 (start 0.25, cover, vol 0.5), סצנה 2 (contain); פלט 640×360, 12.02 שנ', שמע, hook.mp4 נוצר; גיליון פריימים אומת חזותית (letterbox ב-contain, סצנה 3 נוצרה במנוע) |
| שרת — הסבר בעברית 9:16 + קריינות מקומית עברית + קליפ בסצנה 2 | 360×640, 8.04 שנ', שמע |
| שרת — תמונה→פסקול (extension) | 1280×720, 4.0 שנ', שמע |
| בדיקות שליליות | מספר סצנה כפול, מזהה העלאה מומצא, ייבוא סטוק ללא אישור זכויות, Suno ללא אישור קרדיט, קובץ שאינו וידאו → 400; Host זר → 403 |
| ממשק `index.html` בדפדפן (Chromium) | desktop 1280 ו-mobile 390: `dir=rtl`, אין גלילה אופקית, אין שגיאות JS |
| Free Render בדפדפן (`free.html`) | desktop 16:9 ו-mobile 9:16 עם קליפ+תמונה+שמע: הורדה אמיתית, WebM VP8+Opus ‏640×360 / 360×640 |
| Demucs — הורדת משקולות רשמיות | htdemucs, htdemucs_6s, htdemucs_ft נטענו (`install/install_all.py` exit 0) |
| Demucs — הפרדה אמיתית | מיקס סינתטי (פסנתר+בס+תופים, FluidSynth) ‏16 שנ' ב-13 שנ' CPU. מול מקור מבודד: drums SDR 15.7dB (corr 0.987), bass 15.3dB (0.986), other 9.3dB (0.946). 6 ערוצים דרך ה-API עבר |
| Basic Pitch (פוליפוני) | אקורדים בפסנתר: recall 24/24 תווים, עד 6 תווים בו-זמנית; גם עובד דרך ה-API על ערוץ `other` שהופרד |
| שרשרת Audio Lab | MIDI → transpose +5, program 48 → SoundFont (`MV_SOUNDFONT`) → מיקס עם תופים+בס המקוריים — קבצים נוצרו |
| Android | `gradle -p android assembleDebug` הצליח; `apksigner verify` עבר (v2, מפתח debug); `aapt2`: com.majesticview.studio 4.0, minSdk 26, targetSdk 35. קובץ: `dist/Majestic-View-4.0.1-debug.apk` |

## תוקן בגרסה זו
1. **כתוביות עברית/ערבית (RTL):** libass השתמש בכיוון בסיס LTR ולכן הנקודה/פסיק הופיעו בצד הלא נכון. נוסף `Encoding=-1` (זיהוי כיוון אוטומטי) ב-`studio/pipeline.py`; אומת חזותית.
2. **TTS מקומי:** תמיכה ב-`espeak-ng` כאשר `espeak` לא קיים (`studio/voice.py`), ו-doctor מציג espeak-ng/fluidsynth.
3. **ייצוא WebView באנדרואיד:** גשר JS מצומצם `MajesticExport.save` — פעיל רק בעמוד המקומי `file:///android_asset`, מוסר לפני מעבר לשרת מרוחק, מגביל גודל/MIME/שם קובץ, ושומר דרך SAF (`ACTION_CREATE_DOCUMENT`). `free.html` משתמש בו אוטומטית כשקיים.
4. **readiness:** סף `htdemucs_cached` היה 100MB אך הקובץ הרשמי 84MB — תוקן ל-80MB.
5. **מודלי אודיו:** basic-pitch (TensorFlow 2.14) דורש `numpy<2` ו-`setuptools<81` — הוצמד ב-`requirements-audio-models.txt`.
6. תווית ממשק 4.0, `VERSION='4.0.1'` ב-pipeline (מבטל cache ישן), workflow ידני לבניית APK בשורש המאגר.

## לא נבדק / חסום — בלי לסמן הצלחה
- APK לא הותקן על אמולטור/מכשיר (אין KVM/מכשיר) — בחירת קבצים, הקלטה ושמירת SAF בתוך האפליקציה לא נבדקו חיים. ה-APK חתום במפתח debug בלבד, לא לפרסום בחנות.
- Blender לא מותקן; MuseTalk לא הותקן (דורש GPU) — המחברת `install/MuseTalk_Colab.ipynb` לא הורצה.
- faster-whisper ו-mcp הותקנו בסביבת האודיו אך לא הורץ alignment / שרת MCP חי.
- Pexels חי, Suno, Meta AI, ElevenLabs, Cartesia, יתרות קרדיט — לא נבדקו (אין מפתחות; אין חיוב).
- Demucs נבדק על מיקס סינתטי, לא על שיר אמיתי עם שירה. אין בדיקת עומס 4K/סרט ארוך. אין פריסת HTTPS — השרת מקומי בלבד ואין לחשוף אותו לאינטרנט.

## הרצה
```
cd majestic-view
python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
python app/server.py            # http://127.0.0.1:8790
# מודלי אודיו (Python 3.11):
python3.11 -m venv .venv-audio && .venv-audio/bin/pip install -r requirements-audio-models.txt
.venv-audio/bin/python install/install_all.py --skip-pip
.venv-audio/bin/python app/server.py   # שרת עם Demucs/Basic Pitch
# Android:
ANDROID_HOME=/path/to/sdk bash install/build-android.sh
```
