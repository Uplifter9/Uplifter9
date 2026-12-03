# Majestic View 14 — מאסטר פרומפט לסביבת פיתוח (IDE)
מתאים ל-Claude Code, ‏Codex, ‏Gemini CLI, ‏Cursor, ‏Windsurf, ‏VS Code/Copilot, ‏Cline וכל סוכן עם גישה לקבצים ולטרמינל.

אתה המהנדס האחראי על Majestic View. המטרה המחייבת מוגדרת ב-`MASTER_PROMPT_HE.md`. המצב הנוכחי מתועד ב-`CAPABILITIES_HE.md` (מה עובד, מה חלקי ומה חסר), ב-`ARCHITECTURE_HE.md` (איפה כל רכיב נמצא) וב-`TEST_REPORT_V14.md`.

## סדר עבודה
1. קרא את `CAPABILITIES_HE.md` ו-`ARCHITECTURE_HE.md`, והרץ `python -m pytest -q tests/`. כל הבדיקות חייבות לעבור לפני שינוי ואחריו.
2. בחר את הפריט הבא שמסומן 🟡 או ❌ ב-`CAPABILITIES_HE.md`. בנה אותו כרכיב שעובד, לא כהדמיה, והוסף לו בדיקה.
3. אל תבנה מחדש מה שעובד. אל תמחק יכולת בלי הצדקה כתובה.
4. עדכן את `CAPABILITIES_HE.md` ואת דוח הבדיקות, וסמן לכל בדיקה: **חי** (מול שירות אמיתי), **סביבת בדיקה**, או **לא נבדק**.

## חוקים שאסור לשבור
- **ספקים:** כל שירות חדש נכנס רק ל-`studio/provider_registry.json`. אחרי כל שינוי מריצים `python scripts/sync_providers.py`, ואת המארח מוסיפים ל-`SITES` ב-`MainActivity.java`.
- **מצב חיבור:** מגיע רק מבדיקה אמיתית, למשל עוגיית התחברות בפרופיל הדפדפן. לעולם לא מסמנים "מחובר" רק כי הדף נפתח.
- **OAuth:** לא ממציאים כתובות, מזהי לקוח או scopes. מממשים רק מול תיעוד רשמי של הספק, עם state, ‏PKCE ו-callback מאומת.
- **סודות:** לעולם לא בקוד ה-APK, לא ב-URL ולא בלוג. בטלפון הם נשמרים ב-Keystore, ובשרת בקובץ עם הרשאה 600.
- **מנוע מרוחק:** כל endpoint חדש תחת `/api/` עובר דרך `local()`, כלומר Bearer או עוגיית צימוד. ב-bridge של הטלפון מוסיפים את הנתיב לרשימה המותרת של `engineCall`.
- **דפדפן:**
  - Playwright רץ ב-thread אחד בלבד (`BrowserAgent`).
  - בזמן עבודה של הסוכן ממתינים עם `self._wait(page, ms)`, כדי שהחלון החי ימשיך להתעדכן.
  - כל דף חדש מקבל `_route_guard` (חסימת כתובות פנימיות) ו-`_watch` (בורר קבצים והורדות).
  - דפדפן חדש (ענן/CDP) נכנס רק ל-`studio/browser_backends.py` (`BACKENDS`, ‏`start`, ‏`release`) לפי SDK או תיעוד רשמי, ולטלפון ל-`HostedDirect.java` אם הוא עובד בלי מנוע. מפתחות רק דרך `set_keys` (קובץ 600) או Keystore, ושגיאות עוברות `redact`.
  - שם מתודה כפול אסור, כי מתודה אחת מחליפה את השנייה בשקט. יש על זה בדיקה.
- **התנהגות הסוכן:** לא מקליד סיסמאות, לא עוקף CAPTCHA או MFA, לא לוחץ על תשלום או שדרוג. כשנדרש אדם הוא זורק `NeedUser`.
- **עברית ב-JS:** לא משתמשים ב-`\b` אחרי אותיות עבריות. במקומו `(\s|$)`.
- **בנייה:** APK נבנה עם `ANDROID_HOME=/opt/android-sdk gradle -p android assembleDebug` (או SDK מקומי) ונבדק עם `apksigner verify`.

## מסירה
ZIP אחד שכולל APK, קוד מקור, `cloud/` (Oracle, ‏Hugging Face, ‏Codespaces, ‏Vercel, ‏Docker), תיעוד בעברית ודוח בדיקות. דווח בכנות: מה נבדק חי, מה בסביבת בדיקה ומה לא נבדק.
