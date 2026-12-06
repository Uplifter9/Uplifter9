# דוח בדיקות — גרסה 18

**כל הבדיקות: 153 עברו, 0 נכשלו** (`python3 -m pytest -q tests`, כ-3 דקות).

| קובץ | מה נבדק |
|---|---|
| `tests/test_v18_downloads.py` | הורדה מכל אתר ציבורי, חסימת כתובות פנימיות, דרישת אישור זכויות, הודעות שגיאה בעברית, עוגיות של אותו אתר בלבד שנמחקות אחרי ההורדה, ו-bridges של הטלפון (`dlLink`, ניסיון חוזר עם התחברות). |
| `tests/test_v18_voice.py` | Chatterbox עם מודל מדומה: פיצול טקסט, הדבקת מקטעים, cache, הפעלה וכיבוי, הקול שלכם (רק באישור, 5 עד 40 שניות), נפילה לקול החינמי, וקובץ קריינות מועלה (תיקון הבאג). |
| `tests/test_v18_gen_mcp.py` | השרת `majestic_gen`: Kling (JWT), Luma, Grok, MiniMax, שגיאות ומפתחות חסרים. stdio מתוך המנוע. HTTP עם טוקן (בלי טוקן מקבלים 401). יצירה מלאה דרך `mcp_hub`, הגשת הקובץ, ו-`local_file` רק מתוך תיקיית הפלט. |
| `tests/test_v16_mcp_credits.py` | עודכן: Kling ו-Luma עוברים עכשיו לשרת שלנו, ול-Sora, Meta ו-Midjourney יש הסבר כנה. |

## APK
- `dist/Majestic-View-18.0.apk`: ‏`com.majesticview.agent`, versionCode 180, השם "Majestic View 18". החתימה נבדקה עם `apksigner verify`.
- הגודל כ-75MB, כי yt-dlp ו-ffmpeg כלולים לארכיטקטורות arm64 ו-armv7.

## לא נבדק כאן (בכנות)
- הורדה אמיתית מאתרים על מכשיר אמיתי.
- המודל האמיתי של Chatterbox (בערך 2GB ו-torch).
- ה-API האמיתי של Kling, Luma, xAI, MiniMax ו-Veo, וכתובת ה-MCP של Pika.
