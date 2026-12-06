# Majestic Gen MCP: שרת MCP לשירותים שאין להם MCP רשמי

## מה בדקתי לכל שירות
| שירות | MCP רשמי? | מה יש באפליקציה |
|---|---|---|
| Runway, fal, HeyGen, ElevenLabs ועוד | כן | השרת הרשמי (ב-`studio/mcp_presets.json`). |
| MiniMax (Hailuo) | כן: `minimax-mcp` דרך uvx | השרת הרשמי. אפשר גם את השרת שלנו (`--provider minimax`). |
| Pika | לפי פרסומים, שרת ב-`https://mcp.pika.me/api/mcp` עם התחברות OAuth | השרת שלהם. **הכתובת לא אומתה** מכאן, כי האתר חסום ברשת שלי. |
| **Kling** | לא | **השרת שלנו** מעל ה-API הרשמי של Kling. |
| **Luma Dream Machine** | לא | **השרת שלנו** מעל ה-API הרשמי של Luma. |
| **Grok Imagine (xAI)** | לא | **השרת שלנו** מעל ה-API הרשמי של xAI. |
| **Google Veo** | לא | **השרת שלנו** מעל Gemini API. |
| Sora | — | OpenAI סגרה את ה-API של Sora בספטמבר 2026. אפשר להשתמש בו רק דרך הדפדפן. |
| Midjourney, Udio, Meta | — | אין להם API ציבורי, אז אי אפשר לבנות להם MCP כנה. אפשר להשתמש בהם רק דרך הדפדפן. |

## הכלים (זהים לכל ספק)
- `generate_video(prompt, duration=5, aspect_ratio="16:9", image_url="")`: מחזיר `task_id`.
- `get_task_status(task_id)`: מחזיר `status` (running / succeeded / failed) ו-`video_url` בסיום.
- `provider_info()`: אומר איזה מפתח מוגדר. המפתח עצמו לא מוצג אף פעם.

המפתחות נקראים רק ממשתני סביבה. הם לא עוברים בארגומנטים ולא נרשמים ביומן.

| ספק | `--provider` | מפתח |
|---|---|---|
| Kling | `kling` | `KLING_API_KEY`, או `KLING_ACCESS_KEY` + `KLING_SECRET_KEY` |
| Luma | `luma` | `LUMA_API_KEY` |
| Grok Imagine | `grok` | `XAI_API_KEY` |
| MiniMax | `minimax` | `MINIMAX_API_KEY` |
| Veo | `veo` | `GEMINI_API_KEY` |

## 1. מתוך האפליקציה (הכי פשוט)
במחשב: חיבורים ← "MCP רשמי לכל שירות" ← הכרטיס של השירות ← **"🔑 חבר עם מפתח API"**. המנוע מריץ את השרת מקומית. המפתח נשמר בקובץ בהרשאה 600.

## 2. כפלאגין ב-Claude Code / Claude Desktop
מתוך תיקיית הפרויקט:
```bash
claude mcp add kling-gen -e KLING_API_KEY=<המפתח שלכם> -- python -m mcp_servers.majestic_gen --provider kling
```
או בקובץ `.mcp.json` (Claude Code), או בקובץ `claude_desktop_config.json` (Claude Desktop):
```json
{
  "mcpServers": {
    "kling-gen": {
      "command": "python",
      "args": ["-m", "mcp_servers.majestic_gen", "--provider", "kling"],
      "cwd": "/path/to/majestic-view",
      "env": { "KLING_API_KEY": "${KLING_API_KEY}" }
    }
  }
}
```
אל תכתבו את המפתח עצמו בקובץ שנכנס ל-git. השתמשו במשתנה סביבה כמו בדוגמה.

## 3. כשרת HTTP, ל"MCP משלכם" בטלפון
```bash
export MV_MCP_TOKEN=$(python -c "import secrets;print(secrets.token_urlsafe(32))")
export MV_PUBLIC_URL=https://<הכתובת הציבורית שלכם>   # https דרך Caddy או מנהרה
KLING_API_KEY=<המפתח שלכם> python -m mcp_servers.majestic_gen --provider kling --http --port 8811
```
אחר כך בטלפון: חיבורים ← "➕ MCP משלכם". בכתובת מזינים `https://<הכתובת>/mcp`, ובמפתח מזינים את `MV_MCP_TOKEN`.
- בלי `MV_MCP_TOKEN` (לפחות 24 תווים) השרת לא עולה.
- כל בקשה בלי הטוקן נדחית (401).
- ברירת המחדל היא האזנה ל-127.0.0.1 בלבד. לא פותחים פורט ציבורי בלי החלטה מודעת.

## מה לא נבדק מכאן
- השרת נבדק מול ספקים מדומים, במצב stdio ובמצב HTTP, כולל דחיית בקשה בלי טוקן.
- **הוא לא נבדק מול החשבונות האמיתיים**, כי אין לי מפתחות ואין לי גישה לאתרים שלהם.
- חלק משמות השדות (שם המודל של Kling, מחרוזת הסטטוס של MiniMax, הפרמטר של תמונה ב-xAI) לקוחים ממקורות משניים.
- שמות המודלים ניתנים לשינוי במשתני סביבה: `KLING_MODEL`, `LUMA_MODEL`, `XAI_VIDEO_MODEL`, `MINIMAX_VIDEO_MODEL`, `VEO_MODEL`.
