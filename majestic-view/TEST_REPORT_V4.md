# Majestic View 4.0 — דוח בדיקות

## בוצע
- נבדקה חבילת v3 המקורית, הורחבה ללא מחיקת מנועים קודמים.
- 15/15 בדיקות unittest עברו (13 קיימות + 2 חדשות לייבוא/חיפוש מדומה). Pexels נבדק עם mock בלבד.
- בדיקת אינטגרציה HTTP מקומית: שני MP4 סינתטיים בצבעים שונים עם שמע, העלאה, בחירת סצנה 1/2, חיתוך 0.25 שניות בסצנה 1, fit שונה, volume 0.5, render, ffprobe. פלט 640×360, 24 FPS, 12.021333 שניות, stream שמע, QA משך/רזולוציה הצליחו. מקור נשמר ב-project.json. קובץ הדגמה מחוץ לחבילה: Majestic_View_Imported_Clips_Test_v4.mp4. זו בדיקה טכנית לא סרטון אמנותי.
- JavaScript של ממשק הייבוא, Free Render, service worker והטופס עבר בדיקת תחביר Node. לא בוצעה בדיקה חזותית בדפדפן/טלפון בגרסה זו.

## חסום
- Demucs 4.0.1, torch, torchaudio קיימים; ניסיון `get_model` לכל htdemucs, htdemucs_6s, htdemucs_ft נכשל ב-DNS; אין משקולות ואין בדיקת הפרדת שיר אמיתי.
- pip install basic-pitch/mcp/faster-whisper נכשל (אין מאגר נגיש בסביבה). Blender ו-MuseTalk לא מותקנים. קוד ההתקנה והמחברת מצורפים; אין הבטחת התקנה מלאה.
- אין Android SDK, Gradle או adb; Java 21 בלבד זמין. DNS ל-dl.google.com נכשל. פרויקט Android ו-CI נכתבו, לא קופמלו; אין APK. אין בדיקת התקנה במכשיר. ה-WebView המקומי מוגבל לייצוא בדפדפן רגיל במקרה של blob.
- Pexels live מחייב API key ורשת. Suno/Meta/ElevenLabs/Cartesia/קרדיטים חיים לא נבדקו. אין פריסת שרת HTTPS או SaaS. גישה לאולפן המלא מהטלפון דורשת מנוע מאובטח פעיל, לא רק קובץ APK.
