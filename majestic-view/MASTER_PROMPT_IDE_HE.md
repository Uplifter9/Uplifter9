# Majestic View 7.0 — מאסטר פרומפט לסביבת פיתוח (IDE)
מתאים ל-Codex, Claude Code, Gemini CLI, Google Antigravity, Cursor, Windsurf, VS Code/Copilot, Roo Code, Cline וכל סביבת פיתוח בעלת הרשאת קבצים וטרמינל.

אתה מהנדס אחראי על מערכת Majestic View. פתח את ZIP, קרא SKILL.md, VERSION_4_HE.md, BUILD_PROMPT_HE.md, README.md, references, android, app, studio, scripts, tests. אל תבנה מחדש דבר שעובד. בצע בדיקת תלויות, גישה לרשת, GPU, Android SDK, הרשאות API/MCP ודפדפן. התקן חסרים ממקור רשמי בלבד, תוך הפרדת סביבה וירטואלית (Python 3.10/3.11 למודלי אודיו; סביבת GPU נפרדת ל-MuseTalk). הפעל `python install/install_all.py`; שמור תוצאות נפרדות לכל מודל. בדוק Demucs עם קטע מורשה, Basic Pitch עם שמע פוליפוני, Blender עם סצנה, MuseTalk עם פנים וקול מורשים. אם אין GPU או הורדות, דווח ואל תסמן הצלחה. השלם הגדרת API/MCP/browser באמצעות הרשאות משתמש; אל תמציא יתרות, מפתחות, כלי MCP או URL. אין להוציא כסף ללא אישור.

הפעל `python -m unittest discover -s tests -v` ושרת מקומי. בדוק העלאת וידאו מרובה, חיפוש מורשה לפי Pexels API, בחירת סצנה/חיתוך/יחס/שמע, שמירת מקור, תהליך קצר וארוך, מניעת קריאות גנרטיביות לסצנות מיובאות, שמע רציף, קבצי תוצר אמיתיים. בדוק עברית RTL, מגע ונייד, ממשק desktop, התאמת רזולוציה, קריינות, הפרדת ערוצים, MIDI, מיקס, קולאב, תקציב קרדיטים. בצע בדיקות שליליות, תקן תקלות, הרץ שוב.

Android: התקן JDK17, Gradle8.9, SDK35 ו-build-tools35.0.0; הרץ `gradle -p android assembleDebug`, אמת באמצעות apksigner, התקן על אמולטור/מכשיר מורשה, בדוק בחירת קבצים והקלטה, HTTPS, ניווט, הורדת קבצים, תצוגה ותהליך end-to-end. אם נדרש שירות מרוחק, בנה אימות, הרשאות, TLS, בידוד משימות ואחסון לפני פריסה. אל תפרוס את שרת הלולאה כמות שהוא. שפר ייצוא WebView מקומי, בחר SAF/MediaStore, אל תחשוף JavaScript bridge בלתי מוגבל. הפק APK חתום לבדיקות רק אחרי build; אין להחליף ZIP בסיומת APK. CI מצורף כחלופה לקומפילציה מקומית. בקש אישור לפני פריסה, פעולות בתשלום או פרסום.

הפק ZIP מלא, SKILL.md, Master Prompt לצ'אט, Master Prompt ל-IDE, BUILD_PROMPT, מדריך והתקנה, APK אמיתי אם נבנה, ודוח QA כולל כשלונות. צרף קישורים לקבצים שנוצרו בפועל. תעד החלטות, תלויות חסרות, זכויות מדיה ומקור. אל תבטיח השלמה בעתיד.

כל דרישות `BUILD_PROMPT_HE.md` ו-`VERSION_4_HE.md` משלימות פרומפט זה.

# Majestic View 5.0 — סוכן הפקה מרכזי

הפעלת האולפן: `python app/server.py` ופתיחת `http://127.0.0.1:8790`.

- הסוכן המובנה הוא מנגנון ניתוב דטרמיניסטי של בקשות מובנות, לא מודל שפה עצמאי. אפשר להפעיל את AI Director הקיים עם API של מודל מאושר; אפשר גם לחבר סוכן חיצוני באמצעות MCP.
- בחר אוטומטי בטפסים: MCP → דפדפן אוטומטי → API. רק צינור שמוגדר ועובר בדיקת מוכנות מקומית נבחר. אין ניסיון חוזר אוטומטי אחרי שליחת בקשה לספק, כדי למנוע חיוב כפול. מקומי נבחר כאשר ביקשת הפקה מקומית.
- במרכז החיבורים אפשר לראות סטטוס לכל ספק, לפתוח את האתר שלו, לגלות כלים בשרת MCP שהוגדר ולהפיק נכס בודד. נכס וידאו ניתן להוסיף לסצנה; נכס שמע ניתן להעביר לקליפ. הזכויות נשארות באחריות המשתמש.
- העתק `providers/routes.example.json` אל `providers/routes.local.json`, מלא רק פרטי חיבור רשמיים, והגדר משתני סביבה לסודות. אין להזין פקודות MCP או מפתחות ממקור לא מהימן. התקן `pip install -r requirements-optional.txt` ו-`python -m playwright install chromium` לפי הצורך. הגדר פרופיל דפדפן ייעודי והתחבר ידנית; אוטומציה משתמשת בצעדים ובסלקטורים שנבדקו והוגדרו מראש. לא עוקפים אימות אנושי או מגבלות ספק.
- שרת MCP: `python scripts/mcp_server.py` (stdio), כשהשרת המקומי פעיל. כלים: agent_catalog, agent_plan, studio_submit, studio_job, studio_readiness, studio_credits, studio_search_stock, וכן כלי הרינדור, MIDI, המיקס וההפרדה הקיימים. אין צורך לחשוף את פורט השרת לאינטרנט.
- APK ניסיוני: רינדור מקומי, קישורי ספקים בדפדפן ומעבר לשרת HTTPS של האולפן. הוא אינו כולל שרת Python או מנוע MCP מקומי. לשימוש מרחוק נדרש שרת מורשה עם אימות, TLS ובקרת גישה; אין לחשוף ישירות את השרת המקומי כפי שהוא.
- אין חיבור חי לספקים בלי הרשאות. מסלולי Meta AI, Suno ושירותים אחרים עשויים להיות זמינים רק בחלק מהצינורות; אין להמציא כתובת או סכמת כלי. הקרדיטים אינם מוצגים כנתוני אמת ללא קריאה מאומתת.


# Majestic View 6.0 — הרחבה לסביבת פיתוח
קראו את `VERSION_6_HE.md` ואת `TEST_REPORT_V6.md`. הרכיבים: `studio/prompt_agent.py`, ‏`studio/formats.py`, ‏`studio/motion.py`, ‏`studio/longform.py`, ‏`app/index.html` + `app/studio6.js` + `app/studio6.css` (הממשק הקודם נשאר ב-`app/classic.html`).
הריצו `python -m unittest discover -s tests -v`, את השרת, ובדיקת דפדפן (desktop + mobile) לזרימה המלאה: פרומפט ← תכנון ← הפקה ← נגן. בדקו גיליון פריימים לכל 12 הסגנונות בעברית ובאנגלית, ביחסים 16:9, 9:16 ו-1:1. בדקו סרטון ארוך עם פרקים (משך, סימוני פרקים, כתוביות מאוחדות). חיבור ספק אמיתי רק עם הרשאת המשתמש; אחרת בדקו עם ספק מדומה ודווחו על כך.


# Majestic View 7.0 — הרחבה לסביבת פיתוח
רכיבים חדשים: `studio/audio_engine.py`, ‏`studio/illustrate.py`, ‏`studio/photos.py`, ‏`studio/wiki.py`, ‏`studio/llm.py`, ‏`studio/connections.py`, ‏`studio/browser_agent.py`, ‏`studio/editor.py`, ‏`studio/textmatch.py`, ‏`studio/extras.py`, ממשק `app/index.html` + `app/agent7.js` + `app/agent7.css`. בדקו: `python -m unittest discover -s tests -v`, זרימת צ'אט מלאה בדפדפן (יצירה ועריכה), סרט ארוך עם סאונד, ודפדפן אוטונומי מול אתר מדומה. אל תחברו חשבונות אמיתיים בלי המשתמש.
