# דוח בדיקות — Majestic View 14

`python -m pytest -q tests/` ← **101 passed** (מתוכן 12 חדשות ב-`tests/test_v14_backends.py`).

| בדיקה | איך | סוג |
|---|---|---|
| Steel / Browserbase / Hyperbrowser / Anchor / CDP: יצירת סשן ← `connect_over_cdp` ← פריים JPEG ← החלפה ← שחרור | חיקוי מקומי של ה-REST של כל ספק (לפי ה-SDK הרשמי) + Chromium אמיתי עם ‎`--remote-debugging-port`‎ | סביבת בדיקה |
| כותרות מפתח נכונות (`steel-api-key`, ‏`X-BB-API-Key`, ‏`x-api-key`, ‏`anchor-api-key`), המפתח לא מופיע ב-URL | אותו חיקוי | סביבת בדיקה |
| פרופיל או Context קבוע נשמר ומשמש שוב (Steel ‏`profileId`, ‏Browserbase ‏`context.persist`, ‏Hyperbrowser ‏`persistChanges`) | אותו חיקוי | סביבת בדיקה |
| מפתח שגוי (401): שגיאה בעברית, בלי דליפת המפתח | חיקוי | סביבת בדיקה |
| ‎`/api/live/backends|backend|native`‎ דרך השרת האמיתי: בחירה עם מפתח, תצוגת ספק, מחיקה ← חזרה ל-local ושחרור; 403 בלי צימוד | שרת בתוך התהליך | סביבת בדיקה |
| קובץ הסודות בהרשאה 600, ‏listing בלי מפתחות | יחידה | סביבת בדיקה |
| קליינט WebSocket/CDP של הטלפון (Java ‏`HostedDirect.Cdp`): ‏`Target.getTargets` ← `attachToTarget` ← `Page.navigate` | JVM מול Chromium אמיתי (בעותק הבדיקה הוסר TLS כי Chromium המקומי מאזין ב-ws) | סביבת בדיקה |
| ממשק הטלפון: שורת דפדפנים, מצב 📱 (‏`inApp`), טופס מפתח ← `hostedKey` ← `hostedStart` ← iframe ← `hostedNav`; במצב מנוע: טופס ← `/api/live/backend`; בלי גלילה אופקית; 0 שגיאות JS | Playwright + גשר מדומה | סביבת בדיקה |
| ממשק המחשב: 7 דפדפנים מהמנוע, טופס מפתח | Playwright מול השרת | סביבת בדיקה |
| Hugging Face: הפקודה של ה-Dockerfile מורידה את הקוד מ-GitHub; המנוע עולה על 7860 עם `SPACE_HOST`: ‏403 בלי אסימון, 200 עם Bearer | הרצה מקומית של אותה פקודה | סביבת בדיקה |
| ה-Dockerfile שהאפליקציה מעתיקה זהה לקובץ | יחידה | סביבת בדיקה |
| הסוכן בטלפון (`PHONE_AGENT`): דף יצירה מדומה — הקליד את הפרומפט, לחץ "Create" ולא "Upgrade", הציג את הווידאו החדש; דף התחברות — עצר עם "צריך להתחבר" | Playwright + גשר מדומה | סביבת בדיקה |
| APK 14.1: ‏`apksigner verify`, ‏versionCode 140, ‏com.majesticview.agent | build | סביבת בדיקה |

**לא נבדק:** חשבונות אמיתיים אצל Steel, ‏Browserbase, ‏Hyperbrowser, ‏Anchor ו-Browserless; Space אמיתי ב-Hugging Face; Codespace אמיתי; מכשיר אנדרואיד (WebView פנימי, ‏Custom Tab, ‏iframe של תצוגת הספק).
