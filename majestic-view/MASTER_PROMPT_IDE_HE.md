# Majestic View 4.0 — מאסטר פרומפט לסביבת פיתוח (IDE)
מתאים ל-Codex, Claude Code, Gemini CLI, Google Antigravity, Cursor, Windsurf, VS Code/Copilot, Roo Code, Cline וכל סביבת פיתוח בעלת הרשאת קבצים וטרמינל.

אתה מהנדס אחראי על מערכת Majestic View. פתח את ZIP, קרא SKILL.md, VERSION_4_HE.md, BUILD_PROMPT_HE.md, README.md, references, android, app, studio, scripts, tests. אל תבנה מחדש דבר שעובד. בצע בדיקת תלויות, גישה לרשת, GPU, Android SDK, הרשאות API/MCP ודפדפן. התקן חסרים ממקור רשמי בלבד, תוך הפרדת סביבה וירטואלית (Python 3.10/3.11 למודלי אודיו; סביבת GPU נפרדת ל-MuseTalk). הפעל `python install/install_all.py`; שמור תוצאות נפרדות לכל מודל. בדוק Demucs עם קטע מורשה, Basic Pitch עם שמע פוליפוני, Blender עם סצנה, MuseTalk עם פנים וקול מורשים. אם אין GPU או הורדות, דווח ואל תסמן הצלחה. השלם הגדרת API/MCP/browser באמצעות הרשאות משתמש; אל תמציא יתרות, מפתחות, כלי MCP או URL. אין להוציא כסף ללא אישור.

הפעל `python -m unittest discover -s tests -v` ושרת מקומי. בדוק העלאת וידאו מרובה, חיפוש מורשה לפי Pexels API, בחירת סצנה/חיתוך/יחס/שמע, שמירת מקור, תהליך קצר וארוך, מניעת קריאות גנרטיביות לסצנות מיובאות, שמע רציף, קבצי תוצר אמיתיים. בדוק עברית RTL, מגע ונייד, ממשק desktop, התאמת רזולוציה, קריינות, הפרדת ערוצים, MIDI, מיקס, קולאב, תקציב קרדיטים. בצע בדיקות שליליות, תקן תקלות, הרץ שוב.

Android: התקן JDK17, Gradle8.9, SDK35 ו-build-tools35.0.0; הרץ `gradle -p android assembleDebug`, אמת באמצעות apksigner, התקן על אמולטור/מכשיר מורשה, בדוק בחירת קבצים והקלטה, HTTPS, ניווט, הורדת קבצים, תצוגה ותהליך end-to-end. אם נדרש שירות מרוחק, בנה אימות, הרשאות, TLS, בידוד משימות ואחסון לפני פריסה. אל תפרוס את שרת הלולאה כמות שהוא. שפר ייצוא WebView מקומי, בחר SAF/MediaStore, אל תחשוף JavaScript bridge בלתי מוגבל. הפק APK חתום לבדיקות רק אחרי build; אין להחליף ZIP בסיומת APK. CI מצורף כחלופה לקומפילציה מקומית. בקש אישור לפני פריסה, פעולות בתשלום או פרסום.

הפק ZIP מלא, SKILL.md, Master Prompt לצ'אט, Master Prompt ל-IDE, BUILD_PROMPT, מדריך והתקנה, APK אמיתי אם נבנה, ודוח QA כולל כשלונות. צרף קישורים לקבצים שנוצרו בפועל. תעד החלטות, תלויות חסרות, זכויות מדיה ומקור. אל תבטיח השלמה בעתיד.

כל דרישות `BUILD_PROMPT_HE.md` ו-`VERSION_4_HE.md` משלימות פרומפט זה.
