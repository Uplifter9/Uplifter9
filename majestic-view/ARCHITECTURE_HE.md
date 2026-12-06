# Majestic View 18 — ארכיטקטורה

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
  - תתי־סוכנים שעובדים בדפדפן (מגרסה 16) מקבלים לשונית משלהם, עד `MV_BROWSER_TABS` (ברירת מחדל 4), בתוך אותו תהליכון Playwright. כל משימה היא generator שמחזיר זמן המתנה, ומתזמן ב-`browser_agent._loop` מריץ אותן לסירוגין, כך שההמתנות לרינדור חופפות. קריאות ל-LLM רצות מחוץ לתהליכון.
  - קריינות, כתוביות, מיקס וחיבור הסצנות נעשים ב-`longform.render_project`.
- כרטיס צפייה (`?t=`, ‏20 דקות) פותח רק את `final.mp4` ואת `thumbnail.jpg` לנגן בטלפון.

## גרסה 16
- `studio/mcp_presets.json`: שרתי ה-MCP הרשמיים לכל שירות, עם מקור וסוג התחברות. לשירות בלי שרת רשמי יש `url: null` וסיבה.
- `studio/mcp_hub.py`:
  - חיבור ב-OAuth של MCP (גילוי, רישום אוטומטי, PKCE, ‏`resource`). האסימונים ב-`providers/mcp_tokens` עם הרשאות 600.
  - `open_session` משותף ל-stdio, ‏SSE ו-Streamable HTTP.
  - בחירת כלי יצירה, מילוי ארגומנטים לפי הסכמה, ומעקב אחרי משימה (polling) עד שמגיע קישור למדיה.
- `studio/credits.py`: יתרות (live / manual / estimated), נורות, מחיר לשוט ו-`Budget` להפקה.
- `studio/autopilot.py`: בחירה אוטונומית לפי התאמה, נורה, מחיר, עומס ושם שצוין.
- `studio/jobctl.py`: השהיה, המשך ועצירה. `checkpoint()` לפני כל צעד בתשלום ובין פרקי רינדור. "המשך" משתמש מחדש בקטעים שכבר נוצרו.
- Endpoints חדשים:
  - `/api/credits`
  - `/api/jobs/<id>/control`
  - `/api/mcp/(presets|connect|disconnect|tool|callback)`
  - `/api/live/focus`
  - `live_stream?grid=1`
- **טלפון בלי מנוע:**
  - `McpDirect.java`: לקוח MCP (Streamable HTTP, JSON-RPC, ‏Mcp-Session-Id) עם OAuth דרך Custom Tab וכתובת חזרה loopback (RFC 8252). האסימונים ב-Keystore.
  - הקטעים נשמרים ב-cache ומוגשים לדף רק דרך `https://mv-clips.invalid/<שם>` (‏`shouldInterceptRequest`).
  - `agent.html` (מודול `MV16`): תוכנית לפי מצב, תת־סוכן לכל שירות ב-`Promise.all`, ציור הקטעים בתוך `drawScene` ופסקול Suno במקום המוזיקה המקומית.

## גרסה 17
- `studio/loosejson.py` ו-`looseJson` ב-`agent.html`: אותו אלגוריתם תיקון. מרכאה סוגרת מחרוזת רק אם התו הבא הוא `, } ] :`, סוף הטקסט או הערה.
- `studio/research.py`: חיפוש (Brave, אחריו Tavily, ואחריו Wikipedia), תמונות (Commons ו-Openverse), ו-`fetch_media`.
  - `fetch_media` מקבל רק https ציבורי, בלי כתובות IP, ובודק כל הפניה בנפרד.
  - יש מגבלת גודל של 100MB, והקובץ נבדק עם Pillow או ffprobe.
- Endpoints: `POST /api/research` ו-`POST /api/web-media/fetch`. `web-video/download` מקבל `audio` להורדת m4a.
- MCP משלכם:
  - במנוע: `mcp_hub.add_custom/remove_custom`. הרשימה נשמרת ב-`providers/mcp_custom.json` בלי סודות, והמפתח נשמר ב-`set_env_secret` בהרשאה 600.
  - `POST /api/mcp/custom` מקבל stdio או http מקומי רק מ-loopback.
  - בטלפון: `McpDirect.addCustom`, ברשימה `mcp_custom` ב-SecureStore. `serverFor(id)` מחליף את הרשימה הקבועה.
- OpenRouter:
  - במנוע: `studio/openrouter_auth.py`. callback ב-`/api/brain/openrouter/callback/<nonce>`, חד-פעמי וחסום ל-15 דקות.
  - בטלפון: `OpenRouterAuth.java` עם שרת loopback, שומר את המפתח כ-`key_openrouter`. `ApiLlm` משתמש בו כמו בכל ספק.
- רינדור בטלפון:
  - `visibilitychange` משהה את `MediaRecorder` ואת `AudioContext`.
  - `keepAwake` משתמש ב-`FLAG_KEEP_SCREEN_ON`.
  - יש `try/catch` לכל פריים ו-polyfill ל-`roundRect`.
  - `captions(...pos)` מקבל את מיקום הכתוביות.
- המודול `MV17` ב-`agent.html` מטפל בצירופים, בחיפוש ובקישורים. בטלפון הקבצים מוגשים מ-`https://mv-clips.invalid/` דרך `shouldInterceptRequest`.

## גרסה 18
- הורדות:
  - במנוע, `studio/web_video.py`: כל host ציבורי (לא רק רשימה), דרך `research._public`.
  - דגלי yt-dlp: `--impersonate chrome` (אם curl_cffi מותקן), `--retries`, `--no-geo-bypass`, ומגבלות גודל ואורך.
  - כשלים מתורגמים להודעות בעברית (`_reason`). קובץ ישיר נופל ל-`fetch_media`.
  - `POST /api/web-video/update` מעדכן את yt-dlp.
  - `use_session`: `BrowserAgent.cookies_for(url)` לוקח רק את העוגיות של אותו אתר לקובץ Netscape בהרשאה 600, שנמחק אחרי ההורדה.
  - בטלפון, `PhoneDownloader.java`: youtubedl-android 0.17.4 עם ffmpeg, ו-arm64/armv7 בלבד.
  - העוגיות בטלפון נלקחות מ-`CookieManager` של הדפדפן הפנימי, רק באישור, ונמחקות אחרי ההורדה.
  - Bridges: `dlLink`, `dlStatus`, `dlUpdate`.
- קול: `studio/chatterbox_tts.py` (‏`ChatterboxMultilingualTTS`, ‏`language_id="he"`).
  - הטקסט מפוצל למקטעים של עד 240 תווים, והשמע נשמר ב-cache לפי `cache_key`.
  - `voice.py` משתמש בו לספקים edge/chatterbox כשהוא מופעל.
  - Endpoints: `POST /api/voice/chatterbox` ו-`POST /api/voice/say`. הטלפון קורא ל-`say` כשהמנוע מחובר.
- MCP: `mcp_servers/majestic_gen.py`, שרת MCP (SDK ‏`MCPServer`) מעל ה-API הרשמי של Kling, Luma, xAI, MiniMax ו-Veo.
  - כלים: `generate_video` ו-`get_task_status`.
  - ב-stdio, `mcp_hub` מריץ אותו כשירות `own` עם `cwd=ROOT`, ומקבל `local_file` רק מתוך `MV_GEN_OUT`.
  - במצב HTTP נדרש Bearer ‏`MV_MCP_TOKEN`, והתוצרים מוגשים ב-`/files/<token>.mp4`.

## פריסה
- `cloud/oracle/install.sh`: Ubuntu, משתמש `mv`, ‏systemd, ‏Caddy עם כתובת ‎`<ip>.sslip.io`‎ ו-HTTPS אוטומטי, והמנוע על 127.0.0.1:8790.
- `cloud/vercel/`: Vercel Sandbox עם דיסק קבוע.
- `cloud/docker/Dockerfile`: לכל שרת.
- `cloud/huggingface/`: Space חינמי (Docker, פורט 7860, ‏`SPACE_HOST`), בלי SSH.
- `.devcontainer/majestic-view/` + `cloud/codespaces/`: GitHub Codespaces.
