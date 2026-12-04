# Majestic View 14 — כל הדפדפנים, עם החלפה חיה

## חדש
- **שורת בחירת דפדפן** בלשונית הדפדפן, בטלפון ובמחשב: 🖥️ המנוע שלי · ⚙️ Steel · 🅱️ Browserbase · ⚡ Hyperbrowser · ⚓ Anchor · 🌀 Browserless · 🔌 CDP משלי · 📱 בטלפון. מחליפים בלחיצה, והכתובת הפתוחה עוברת לדפדפן החדש.
- **מנוע רב־דפדפני** (`studio/browser_backends.py`): יצירת סשן אצל כל ספק לפי ה-SDK הרשמי שלו, `connect_over_cdp`, פרופיל או Context קבוע לכל ספק, ושחרור הסשן בהחלפה. הסוכן, השידור החי, "קח שליטה", העלאות והורדות עובדים על כל דפדפן.
- **"👁 תצוגת הספק"**: החלון החי של הספק עצמו, לצד השידור שלנו.
- **בלי שרת בכלל:**
  - 📱 דפדפן בתוך האפליקציה (WebView נפרד, בלי גשר). "Google ↗" פותח Chrome Custom Tab.
  - עננים (Steel, ‏Browserbase, ‏Hyperbrowser, ‏Anchor) ישירות מהטלפון: מפתח ב-Keystore, תצוגה חיה אינטראקטיבית, ניווט ב-CDP. קליינט WebSocket מינימלי ב-Java (`HostedDirect.java`).
- **מנוע בלי SSH:**
  - Hugging Face Spaces (`cloud/huggingface`), עם אשף באפליקציה ("עוד ← 🤗").
  - GitHub Codespaces (`.devcontainer/majestic-view`, ‏`cloud/codespaces`).
- **Endpoints חדשים:** `POST /api/live/backends`, ‏`/api/live/backend`, ‏`/api/live/native`.

## מדריכים
`cloud/HOSTED_BROWSERS_HE.md` · `cloud/huggingface/README_HE.md` · `cloud/codespaces/README_HE.md` · `TEST_REPORT_V14.md`

## 14.1
- **הסוכן עובד גם בלי מנוע:** בדפדפן הטלפון (📱) ובדפדפן ענן שנפתח מהטלפון. כותבים "צור ב-Suno …", והסוכן מוצא את תיבת הפרומפט, מקליד, לוחץ על יצירה (לא על תשלום או שדרוג), ומחכה לתוצאה. כשצריך להתחבר או לעבור בדיקת אנוש, הוא עוצר ואומר.
- `cloud/SIGNUP_HE.md`: הרשמה לכל ענן והשגת מפתח, צעד אחר צעד.
