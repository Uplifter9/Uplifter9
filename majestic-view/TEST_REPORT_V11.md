# Majestic View 11 — דוח בדיקות (2026-12-02)

## עבר — נבדק בפועל
| בדיקה | תוצאה |
|---|---|
| בדיקות יחידה | **63/63** ב-Python 3.13 וב-3.11 (6 חדשות בגרסה 11) |
| Sign in with ChatGPT מול שרת הרשאה מדומה | מפתח RSA אמיתי, ‏JWKS ו-ID token חתום. ה-redirect האמיתי מגיע למאזין ב-127.0.0.1, ואחריו החלפת קוד (עם code_verifier ואותו redirect_uri), אימות חתימה, issuer, audience ו-nonce, בדיקת הרשאת המנוי ושמירה ב-0600. אחר כך רשימת מודלים (רק visibility=list), הסקה בזרם עם store:false ו-stream:true ובלי שדות אסורים, רענון שמחליף את שני האסימונים, ושגיאת מגבלה שמוצגת בעברית בלי ניסיון חוזר. יציאה מבטלת את ה-refresh token ושומרת את מיפוי החשבון |
| התחברות חוזרת | נשלחים ה-client_id שהונפק, ‏id_token_hint ו-login_hint, בלי agent_name_hint |
| דחיות אבטחה | nonce שגוי, ‏audience שגוי, חתימה במפתח אחר ו-state לא מוכר: כולם נדחים ולא נשמר חיבור. כשאין הרשאת מנוי: מחובר, אבל ההסקה חסומה |
| כתובת ההרשאה מהשרת החי | ‏`https://auth.openai.com/api/accounts/authorize` עם כל הפרמטרים לפי התיעוד, ‏redirect `http://127.0.0.1:1455/auth/callback` ו-host id מסוג `urn:uuid` |
| סוכני CLI (בינאריים מדומים) | Codex, ‏Qwen ו-Claude Code: הארגומנטים לפי התיעוד, משתני API לא עוברים לכלי, ‏Codex רץ עם `--sandbox read-only`. כלי כבוי נדחה |
| העברה ידנית | הנחיה עם JSON Schema; הדבקת JSON עם \`\`\`json וטקסט מסביב; סגנון לא מוכר תוקן; הופק סרטון מלא בדפדפן (ממשק → ייבוא → וידאו) |
| ממשק | מסך חיבורים עם ChatGPT, ‏CLI והעברה ידנית; כפתור Continue with ChatGPT פותח חלון ומציג "ממתין לאישור". אין שגיאות JS |

## לא נבדק — בלי לסמן הצלחה
- **אף התחברות חיה ל-OpenAI**: הסביבה הזו לא מגיעה ל-auth.openai.com. לא נבדקו זכאות, מודלים אמיתיים או מכסות.
- כלי ה-CLI עצמם לא מותקנים כאן (מלבד Claude Code של הסביבה, שבכוונה לא הופעל). לא נבדק שהכלים פועלים על המנוי ולא על API.
- OAuth ב-Android (APK 11) לא מומש.
- גישה לתיעוד הרשמי: נקרא ישירות מ-developers.openai.com, ‏code.claude.com, ‏antigravity.google, ‏qwenlm.github.io וקוד המקור של Codex ו-Grok Build ב-GitHub.
