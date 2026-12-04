# Majestic View 14 — ארכיטקטורה

```
 טלפון (APK)                      מחשב / דפדפן                  
 android/…/assets/agent.html      app/index.html + agent7.js     
 MainActivity.java (bridge)              │                       
        │ Bearer (Keystore)               │ עוגיית צימוד / מקומי   
        └──────────────┬──────────────────┘                       
                 HTTPS │ (Caddy / Tailscale Serve)                
        ┌──────────────▼───────────────────────────────┐          
        │  מנוע: app/server.py  (Oracle / מחשב / Vercel) │          
        │  ├─ Auth: local() = loopback אמיתי | Bearer | cookie        
        │  ├─ Provider Registry: studio/provider_registry.{json,py}   
        │  ├─ Browser Engine: studio/browser_agent.py (Playwright)    
        │  │   └─ Backends: studio/browser_backends.py (local | Steel | Browserbase | Hyperbrowser | Anchor | Browserless | CDP)
        │  ├─ Agent / LLM: studio/agent.py, llm.py, siwc.py, prompt_agent.py
        │  ├─ Jobs: run_job / LIVE_TASKS (threads בתוך המנוע)        
        │  ├─ Renderer: studio/pipeline.py, longform.py, motion.py (FFmpeg)
        │  ├─ Audio: sound.py, audio_engine.py, voice.py             
        │  └─ Connections (API keys בצד השרת): studio/connections.py 
        └──────────────────────────────────────────────┘          
```

## רכיבי ה-Master Prompt ומיקומם
| רכיב | קובץ | הערה |
|---|---|---|
| Agent Orchestrator | `studio/agent.py`, `studio/prompt_agent.py`, ובטלפון `send()`/`intent()` ב-agent.html | הטלפון מזהה "פתח X" / "צור … ב-X" ושולח למנוע |
| Provider Registry | `studio/provider_registry.json` + `.py`; העתק לטלפון דרך `scripts/sync_providers.py` | `GET /api/providers` |
| Authentication Manager | `app/server.py` (`local`, `remote_authorized`, `pair`), `studio/private_pairing.py` | אסימון 32+ תווים, עוגייה HttpOnly |
| OAuth Manager | `studio/siwc.py` + `SiwcCore.java` | Sign in with ChatGPT (‏PKCE) |
| MCP / API Gateway | `studio/agent.py` (MCP stdio/http), `studio/media.py`, `studio/connections.py` | מפתחות רק ב-env של השרת |
| Browser Engine | `studio/browser_agent.py` | thread יחיד; `_route_guard`, `_watch`, `_serve_live`, `_wait` |
| Session Manager | פרופיל Chromium קבוע (`MV_BROWSER_PROFILE`); בענן: profile/context קבוע לכל ספק (`connections.local.json` ← `browser_backend.profiles`) | ההתחברויות נשמרות בין הפעלות |
| Browser Backends | `studio/browser_backends.py` (REST לפי ה-SDK הרשמי + `connect_over_cdp`); בטלפון בלי מנוע: `HostedDirect.java` (REST + CDP דרך WebSocket) ו-WebView פנימי | החלפה חיה: `BrowserAgent._switch` משחרר את הסשן הקודם |
| Job Queue | `run_job` (רינדור), `LIVE_TASKS` (משימות דפדפן) | רצות במנוע ושורדות סגירה של הטלפון; לא שורדות הפעלה מחדש של המנוע |
| Event Stream | `/api/live/stream` (MJPEG), `/api/live/state`, `/api/live/tasks`, `/api/jobs/<id>` | polling כל 2.5 שניות |
| Asset Manager | `workspace/` (`MV_WORKSPACE`): ‏`live-tasks/`, ‏`browser-downloads/`, ‏`browser-uploads/`, פרויקטים | |
| Video Renderer | `studio/pipeline.py`, `longform.py`, `motion.py`, ‏FFmpeg; בטלפון canvas + MediaRecorder | |
| Audio Engine | `studio/sound.py`, `audio_engine.py`, `voice.py` (edge-tts / ElevenLabs / Cartesia) | |
| Cost Manager | `studio/balances.py` | יתרות API בלבד |
| Diagnostics | `studio/engine_health.py` (`/api/engine/health`) | |

## Endpoints של הדפדפן החי (כולם דורשים צימוד)
| נתיב | פעולה |
|---|---|
| `POST /api/live/open` | פתיחת שירות (`provider`) או כתובת https ציבורית |
| `POST /api/live/input` | click / scroll / type / key / back / reload / nav |
| `POST /api/live/state` | url, כותרת, גודל, `agent`, `takeover`, `chooser`, `downloads` |
| `POST /api/live/ticket` | כרטיס צפייה ל-20 דקות (stream / frame / result) |
| `GET /api/live/stream?t=` | MJPEG |
| `POST /api/live/accounts` | מצב חיבור לכל ספק, לפי עוגיות |
| `POST /api/live/task` / `tasks` | משימת סוכן בדפדפן (Suno, ‏Kling …) ומצבה |
| `GET /api/live/result?id=&t=` | התוצר של משימה |
| `POST /api/live/control` | `{take:true}`: המשתמש לוקח שליטה, והסוכן עוצר |
| `POST /api/live/upload` | קובץ לבורר הקבצים שהאתר פתח (עד 50MB) |
| `POST /api/live/backends` | רשימת הדפדפנים, מי מוגדר ומי רץ (בלי מפתחות) |
| `POST /api/live/backend` | `{id, keys?, select?, remove?}`: שמירת מפתח במנוע, החלפת דפדפן, מחיקה |
| `POST /api/live/native` | כתובת התצוגה החיה של הספק (Steel / Browserbase / Hyperbrowser / Anchor / Browserless) |

## אורקסטרה (גרסה 15)
- `studio/orchestra.py`:
  - `providers_in`: השירותים שנזכרו בבקשה, לפי סדר ההופעה.
  - `assign`: חלוקה סבבית (round-robin) בין השירותים המוכנים. שירות לא מחובר מקבל אזהרה, והסצנות שלו עוברות לשירותים האחרים.
  - `steps_for`: לוח הצעדים הגלוי.
  - `Board`: לוח שמוגן בין תהליכונים (thread-safe).
  - `run`: תת־סוכן לכל שירות ותת־סוכן מוזיקה, ב-`ThreadPoolExecutor`.
- `app/server.py` → `produce()`: הלוח מתעדכן ב-`/api/jobs/<id>` בשדה `steps`, והממשק במחשב ובטלפון מציג שורה לכל תת־סוכן.
- **מקביליות:**
  - תתי־סוכנים שעובדים דרך API או MCP רצים באמת במקביל.
  - תתי־סוכנים שעובדים בדפדפן משתפים את תהליכון ה-Playwright היחיד, ולכן הם מתחלפים בתורות.
  - קריינות, כתוביות, מיקס וחיבור הסצנות נעשים ב-`longform.render_project`.
- כרטיס צפייה (`?t=`, ‏20 דקות) פותח רק את `final.mp4` ואת `thumbnail.jpg` לנגן בטלפון.

## פריסה
- `cloud/oracle/install.sh`: Ubuntu, משתמש `mv`, ‏systemd, ‏Caddy עם כתובת ‎`<ip>.sslip.io`‎ ו-HTTPS אוטומטי, והמנוע על 127.0.0.1:8790.
- `cloud/vercel/`: Vercel Sandbox עם דיסק קבוע.
- `cloud/docker/Dockerfile`: לכל שרת.
- `cloud/huggingface/`: Space חינמי (Docker, פורט 7860, ‏`SPACE_HOST`), בלי SSH.
- `.devcontainer/majestic-view/` + `cloud/codespaces/`: GitHub Codespaces.
