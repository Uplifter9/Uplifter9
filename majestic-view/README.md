# Majestic View — Universal AI Video Studio 2.1

Portable agent skill, independent local rendering engine and browser UI. Read SKILL.md, BUILD_PROMPT_HE.md (Hebrew), references/music-lab.md and TEST_REPORT.md. This is a local single-user app, not hosted SaaS or Android APK. It preserves the original Universal Studio's code-first render/cache workflow and merges the documented Majestic View ״מאסטרקליפ״ workflow; exact old Majestic skill source was not available. No unlicensed original cardboard code is redistributed.

## Quick start
Python >=3.10, FFmpeg/ffprobe with libx264/libass, installed fonts; optional eSpeak for local TTS. For neural models use a compatible Python 3.10/3.11 environment.

```
python -m venv .venv
# activate .venv (Windows: .venv\Scripts\activate; macOS/Linux: source .venv/bin/activate)
python -m pip install -r requirements.txt
python scripts/studio.py doctor
python app/server.py
```
Open http://127.0.0.1:8790 on the same machine. App: music/explainer mode, responsive Hebrew layout, 5 quality levels, hybrid request planning, provider state, credit read-only polling, audio lab, output player, job history. Use local audio, uploaded song, or configured Suno route. The optional AI director needs actual chat API config and authorization. No mobile cloud connection exists by default. Do not expose the server to internet. No authentication or multi-tenancy.

```
python scripts/studio.py render examples/demo.json --out output/demo
python scripts/music.py --audio song.wav --out output/music --topic "Majestic View" --style cinema3d
python -m unittest discover -s tests -v
```
Optional: `pip install -r requirements-optional.txt` and `python -m playwright install chromium`; `pip install -r requirements-audio-models.txt` separately for Demucs/Basic Pitch; optional Blender and fluidsynth system dependencies. See references/music-lab.md for CLI and setup. Provider routes are disabled until configured. Use official endpoints and actual tool schema; do not paste secrets into JSON. External calls require explicit credit authorization. Voice API examples remain. The host can call authorized connectors and materialize assets locally without standalone browser/API configuration. The original cardboard kit can be used via `python scripts/studio.py puppet-build <original.zip> --out original-workspace`.

## Agent installation
Use SKILL.md as a portable skill in environments that support it. Claude Code, Gemini CLI, Antigravity, Codex: see references/hosts.md. ChatGPT/Gemini chat: upload ZIP and ask the agent to execute SKILL.md in its available runtime, or connect a deployed render service. A skill alone cannot grant code, browser or connector access. MCP server source supports local rendering and audio tools; SDK install needed. HTTP bridge and app are local prototypes. Browser adapter uses normal authorized UI; no bypass of protected services.

## Important limits
Local cinema3d is procedural rendering; Blender script not executed here. Demucs weights and Basic Pitch not installed/verified; local fast MIDI and mix tested. No live Suno/Meta/Cartesia/ElevenLabs calls or balances; no paid calls. Standalone MCP OAuth provisioning, cloud deployment, full DAW, semantic QA, accurate lyric alignment, advanced 3D character rigs and automatic publishing remain extensions. See TEST_REPORT.md.

# Version 3.0 — deployment and new labs

Existing 2.1 workflows are retained. Read `VERSION_3_HE.md`, `MASTER_PROMPT_HE.md`, and `TEST_REPORT_V3.md`. The runtime is a local single-user service, not a hosted multi-tenant SaaS. The free standalone `app/offline.html` uses Canvas + MediaRecorder; browser support varies. No generator is guaranteed free/unlimited. Native APK/EXE not supplied.


# הרחבת גרסה 4 — דרישות מחייבות
# Majestic View 4.0 — הרחבת ייבוא ו-Android

גרסה זו משמרת את גרסה 3 ומוסיפה ספריית וידאו, ייבוא קבצים, חיפוש מאגר מורשה, פרויקט Android ו-Free Render עם קליפים מקומיים. המנוע המלא נשאר Python/FFmpeg; אין מודלי GPU בתוך הטלפון.

## ייבוא ושימוש במדיה
- בטופס ההפקה בחר קובצי וידאו מרובים מהטלפון/המחשב. כל קובץ עד 100MB. בחר לכל קובץ מספר סצנה (1-based), נקודת התחלה בשניות, cover/contain ועוצמת שמע מקור. אשר זכויות שימוש. מספרי סצנות חייבים להיות ייחודיים וקיימים בפרויקט. הסצנות שלא הוחלפו נוצרות במנוע הרגיל. קליפ קצר מהסצנה מוחזק בפריים האחרון; קליפ ארוך נחתך. במצב מוזיקה, השיר הראשי נשמר והשמע המקורי של הסרטון מושתק.
- חפש Pexels דרך `PEXELS_API_KEY` בצד השרת; החיפוש מציג יוצר, אורך וקישור מקור. בחר הוסף לסצנה, המנוע ייבא MP4 מורשה לפי מזהה הסרטון. ניתן לחפש בדפדפן ולהעלות קובץ ידנית אם אין מפתח. אין הורדה מאתר מוגן או עקיפת DRM. חיפוש כללי, MCP ומקורות נוספים מותרים דרך כלים מורשים של הסוכן וייבוא הקובץ שהתקבל. שמור קרדיט, כתובת מקור ורישיון בהתאם לתנאי המקור. ראו https://www.pexels.com/api/documentation/ ו-https://www.pexels.com/license/.
- API: POST /api/upload-video גוף בינארי, תשובה `audio_id`; GET /api/stock/search?q=ocean; POST /api/stock/import גוף `{"id":123,"authorized":true}` כאשר 123 הוא מזהה לדוגמה בלבד. POST /api/jobs עם `clips:[{"id":"<upload_id>","scene":1,"start":0,"fit":"cover","volume":0}]`. אין להמציא מזהים. המנוע משלב את הקליפ לאחר הבימוי, ומשאיר את הסצנות שנבחרו מחוץ לקריאות גנרטיביות.
- Free Render בדפדפן: בחר סרטונים מקומיים (מוצגים ברצף בחלוקת זמן שווה, עם לולאה לפי הצורך), תמונה חלופית, כותרת ושמע. 3–60 שניות, 360p, WebM/MP4 לפי דפדפן. שמע מקור מהקליפים מושתק. נדרש MediaRecorder/Canvas. הרצה חזותית בנייד עדיין לא אומתה.

## התקנה
- Python 3.10/3.11 מומלץ למודלי אודיו; FFmpeg/ffprobe ו-Python למנוע. `python -m pip install -r requirements.txt`, `python install/install_all.py`, `python app/server.py`. חלון דפדפן `http://127.0.0.1:8790`. אל תחשוף את השרת המקומי לאינטרנט ללא אימות, הרשאות והגנות ייצור.
- `install/install_all.py` מנסה כל תלות לחוד ואת שלושת מודלי Demucs. הוא אינו מחליף התקנת Blender או סביבת MuseTalk GPU. השתמש במחברת `install/MuseTalk_Colab.ipynb` ובהנחיות הרשמיות של MuseTalk. בדוק בפועל משקולות, הפרדה וליפסינק, אל תסמן הצלחה לפי קיום package בלבד.
- Android: `android/` פרויקט Gradle, JDK17, Gradle8.9, SDK35. פתח ב-Android Studio ובנה debug APK, או `bash install/build-android.sh` בסביבה מתאימה. לחלופין העתק את החבילה למאגר GitHub פרטי שבשליטתך והרץ ידנית את workflow `Build Android APK`; הורד artifact אחרי שהבנייה והחתימה עברו. החבילה אינה מכילה APK בינארי שנבנה. ה-WebView מתחבר רק לכתובת HTTPS שהמשתמש בחר; הקלטה באישור; העלאה דרך בורר קבצים. רינדור דפדפן עצמאי כלול אך ייצוא blob ב-WebView לא הושלם — השתמש ב-Free Render בדפדפן רגיל. מנוע מלא דורש שרת מאובטח שהמשתמש מקים. APK אינו שווה לשרת GPU.
- ספקי Suno, Meta AI, ElevenLabs ו-Cartesia ממשיכים דרך מתאמי API/MCP/browser קיימים, לפי הרשאה והגדרת ספק. אין העברה אוטומטית של חשבונות צ'אט אל האפליקציה. אין יתרות מדומות.

# Version 4.0.1 — verified build (Claude Code)
See `TEST_REPORT_V4_1.md`. Fixes: RTL caption direction, eSpeak NG fallback, scoped Android WebView export via SAF, Demucs readiness threshold, NumPy<2 pin for Basic Pitch. Demucs (4/6 stems) and Basic Pitch were run for real on CPU; a debug-signed APK is in `dist/`. Not tested: device install, Blender, MuseTalk, live providers.
