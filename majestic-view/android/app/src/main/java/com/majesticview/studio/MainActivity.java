package com.majesticview.studio;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.speech.RecognizerIntent;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.util.Base64;
import android.webkit.*;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.nio.charset.StandardCharsets;

import java.io.File;
import java.io.FileInputStream;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;

/**
 * Majestic View 12 for Android.
 * - Local agent screen (assets/agent.html): chat line, voice input, storyboard by the connected brain,
 *   on-device rendering with music + narration, save via the system file picker.
 * - Brains: ChatGPT plan (Sign in with ChatGPT, native OAuth), Claude / ChatGPT-API / Gemini / Grok / OpenRouter
 *   API keys (encrypted in the Android Keystore), or manual copy/paste with any chat app.
 * - "Studio on computer": opens the user's own HTTPS server; all native bridges are removed for remote pages.
 * The JavaScript bridge only works while a bundled file:///android_asset page is shown and never returns tokens/keys.
 */
public class MainActivity extends Activity {
    WebView web; ValueCallback<Uri[]> chooser; Uri approved; PermissionRequest pendingPerm;
    static final int PICK = 12, MIC = 13, SAVE = 14, VOICE = 15;
    static final int MAX_EXPORT_B64 = 140_000_000;
    volatile boolean localPage; byte[] pendingExport; String voiceCb;
    SecureStore store; SiwcCore siwc; HostedDirect hosted; McpDirect mcp; OpenRouterAuth openrouter; PhoneDownloader dl; WebView inApp; android.widget.LinearLayout inAppBox; android.widget.TextView inAppUrl; TextToSpeech tts; volatile boolean ttsReady;
    final Map<String, String> ttsCallbacks = new HashMap<>();
    static final java.util.List<String> SITES = Arrays.asList("signup.cloud.oracle.com", "cloud.oracle.com", "suno.com", "www.meta.ai", "labs.google", "klingai.com", "grok.com", "app.runwayml.com", "hailuoai.video",
        "www.midjourney.com", "sora.com", "elevenlabs.io", "play.cartesia.ai", "www.pexels.com", "chatgpt.com", "claude.ai", "gemini.google.com", "aistudio.google.com",
        "console.anthropic.com", "platform.openai.com", "console.x.ai", "openrouter.ai", "www.perplexity.ai", "chat.deepseek.com",
        "chat.qwen.ai", "chat.minimax.io", "accounts.google.com", "chatllm.abacus.ai", "www.easemate.ai", "copilot.microsoft.com", "github.com", "klingai.com", "app.klingai.com", "ideogram.ai", "playground.bfl.ai", "www.comfy.org", "app.kits.ai", "vercel.com", "supabase.com", "lovable.dev");

    void callback(String id, JSONObject result) {
        if (id == null) return;
        final String js = "window.__mv&&window.__mv(" + JSONObject.quote(id) + "," + JSONObject.quote(result.toString()) + ")";
        runOnUiThread(() -> { if (localPage) web.evaluateJavascript(js, null); });
    }
    static JSONObject ok(Object v) { try { return new JSONObject().put("ok", true).put("value", v); } catch (Exception e) { return new JSONObject(); } }
    static JSONObject err(Exception e) { try { return new JSONObject().put("ok", false).put("error", String.valueOf(e.getMessage())); } catch (Exception x) { return new JSONObject(); } }
    void async(String cb, Task t) { new Thread(() -> { try { callback(cb, ok(t.run())); } catch (Exception e) { callback(cb, err(e)); } }).start(); }
    interface Task { Object run() throws Exception; }

    /** Narrow bridge for the bundled pages only. */
    class Bridge {
        boolean allowed() { return localPage; }

        @JavascriptInterface public String status() {
            if (!allowed()) return "{}";
            try {
                JSONObject o = new JSONObject().put("siwc", siwc.status()).put("brain", store.get("brain") == null ? "auto" : store.get("brain")).put("tts", ttsReady);
                JSONArray apis = new JSONArray();
                for (String[] p : ApiLlm.PROVIDERS) apis.put(new JSONObject().put("id", p[0]).put("name", p[1]).put("has_key", store.get("key_" + p[0]) != null)
                    .put("model", store.get("model_" + p[0]) == null ? p[2] : store.get("model_" + p[0])));
                return o.put("apis", apis).toString();
            } catch (Exception e) { return "{}"; }
        }
        @JavascriptInterface public void siwcStart(String cb) {
            if (!allowed()) return;
            async(cb, () -> { String url = siwc.start(); runOnUiThread(() -> openInBrowser(Uri.parse(url))); return "opened"; });
        }
        @JavascriptInterface public void siwcModels(String cb) { if (allowed()) async(cb, () -> siwc.models().toString()); }
        @JavascriptInterface public void siwcSetModel(String slug) { if (allowed() && slug != null && slug.matches("[A-Za-z0-9._:-]{1,80}")) { siwc.setModel(slug); store.put("brain", "chatgpt"); } }
        @JavascriptInterface public void siwcSignOut(String cb) { if (allowed()) async(cb, () -> siwc.signOut()); }
        @JavascriptInterface public void setKey(String provider, String key) {
            if (!allowed() || ApiLlm.find(provider) == null || key == null) return;
            key = key.trim(); if (key.isEmpty() || key.length() > 500 || !key.matches("[\\x21-\\x7e]+")) return;
            store.put("key_" + provider, key);
        }
        @JavascriptInterface public void dlLink(String cb, String url, boolean audio, boolean useSession) { if (allowed() && url != null && url.length() < 2048) async(cb, () -> dl.download(url, audio, useSession).toString()); }
        @JavascriptInterface public void dlStatus(String cb) { if (allowed()) async(cb, () -> dl.status().toString()); }
        @JavascriptInterface public void dlUpdate(String cb) { if (allowed()) async(cb, () -> dl.update()); }
        @JavascriptInterface public boolean hasDownloader() { return true; }
        @JavascriptInterface public void openrouterSignIn(String cb) { if (allowed()) async(cb, () -> { openrouter.begin(); return "ok"; }); }
        @JavascriptInterface public String openrouterStatus() { try { return allowed() ? openrouter.status().toString() : "{}"; } catch (Exception e) { return "{}"; } }
        @JavascriptInterface public void removeKey(String provider) { if (allowed() && ApiLlm.find(provider) != null) store.remove("key_" + provider); }
        @JavascriptInterface public void setModel(String provider, String model) { if (allowed() && ApiLlm.find(provider) != null && model != null && model.matches("[A-Za-z0-9._:/@-]{0,120}")) store.put("model_" + provider, model); }
        @JavascriptInterface public void setBrain(String brain) { if (allowed() && brain != null && (brain.equals("auto") || brain.equals("none") || brain.equals("chatgpt") || ApiLlm.find(brain) != null)) store.put("brain", brain); }
        /** One model call with the active brain. The page never sees credentials. */
        @JavascriptInterface public void llm(String cb, String system, String user) {
            if (!allowed()) return;
            async(cb, () -> {
                String brain = store.get("brain"); if (brain == null) brain = "auto";
                if (brain.equals("auto")) {
                    JSONObject st = siwc.status();
                    if (st.getBoolean("signed_in") && st.getBoolean("plan_enabled") && !st.isNull("model")) brain = "chatgpt";
                    else for (String[] p : ApiLlm.PROVIDERS) if (store.get("key_" + p[0]) != null) { brain = p[0]; break; }
                }
                if (brain.equals("chatgpt")) return siwc.respond(system + "\nReturn only one valid JSON object, no markdown.", user, null);
                if (ApiLlm.find(brain) != null) return ApiLlm.complete(store, brain, system, user);
                throw new Exception("לא חובר מוח AI — חברו ChatGPT או מפתח API, או השתמשו בהעברה ידנית");
            });
        }
        /** Android text-to-speech → WAV (base64) so the page can mix narration into the video. */
        @JavascriptInterface public void tts(String cb, String text, String lang, float rate) {
            if (!allowed() || text == null) return;
            if (!ttsReady) { callback(cb, err(new Exception("מנוע הקראה לא זמין במכשיר"))); return; }
            try {
                Locale loc = pickVoice("en".equals(lang));
                if (loc == null) {   // no voice for this language on the device: offer the system's voice download once, then explain
                    if (!"asked".equals(store.get("tts_install"))) { store.put("tts_install", "asked"); runOnUiThread(() -> { try { startActivity(new Intent(TextToSpeech.Engine.ACTION_INSTALL_TTS_DATA)); } catch (Exception ignored) {} }); }
                    callback(cb, err(new Exception("אין במכשיר קול " + ("en".equals(lang) ? "באנגלית" : "בעברית") + " למנוע ההקראה. נפתח מסך הורדת הקולות של המכשיר — אחרי ההורדה הקריינות תעבוד.")));
                    return;
                }
                tts.setLanguage(loc); tts.setSpeechRate(rate > 0 ? rate : 1f);
                File f = new File(getCacheDir(), "tts_" + System.nanoTime() + ".wav"); String uid = f.getName();
                synchronized (ttsCallbacks) { ttsCallbacks.put(uid, cb + "\n" + f.getAbsolutePath()); }
                Bundle params = new Bundle();
                if (tts.synthesizeToFile(text.length() > 3900 ? text.substring(0, 3900) : text, params, f, uid) != TextToSpeech.SUCCESS) callback(cb, err(new Exception("ההקראה נכשלה")));
            } catch (Exception e) { callback(cb, err(e)); }
        }
        @JavascriptInterface public void keepAwake(boolean on) {
            if (!allowed()) return;
            runOnUiThread(() -> { if (on) getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON); else getWindow().clearFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON); });
        }
        @JavascriptInterface public void voice(String cb, String lang) {
            if (!allowed()) return; voiceCb = cb;
            runOnUiThread(() -> {
                Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
                i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
                i.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en".equals(lang) ? "en-US" : "he-IL");
                i.putExtra(RecognizerIntent.EXTRA_PROMPT, "תארו את הסרטון");
                try { startActivityForResult(i, VOICE); } catch (Exception e) { callback(cb, err(new Exception("זיהוי דיבור לא זמין במכשיר"))); }
            });
        }
        @JavascriptInterface public void copy(String text) {
            if (!allowed() || text == null) return;
            runOnUiThread(() -> { ((ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE)).setPrimaryClip(ClipData.newPlainText("Majestic View", text)); Toast.makeText(MainActivity.this, "הועתק", Toast.LENGTH_SHORT).show(); });
        }
        @JavascriptInterface public String paste() {
            if (!allowed()) return "";
            ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            ClipData d = cm.getPrimaryClip(); return d != null && d.getItemCount() > 0 && d.getItemAt(0).getText() != null ? d.getItemAt(0).getText().toString() : "";
        }
        @JavascriptInterface public void openSite(String url) {
            if (!allowed() || url == null) return; final Uri u = Uri.parse(url);
            String host = u.getHost() == null ? "" : u.getHost().toLowerCase(Locale.ROOT);
            if (!"https".equals(u.getScheme()) || !SITES.contains(host)) return;
            runOnUiThread(() -> { try { openInBrowser(u); } catch (Exception e) { Toast.makeText(MainActivity.this, "אין דפדפן זמין", Toast.LENGTH_LONG).show(); } });
        }
        @JavascriptInterface public void save(String b64, String mime, String name) {
            if (!allowed() || b64 == null || b64.isEmpty() || b64.length() > MAX_EXPORT_B64) { runOnUiThread(() -> Toast.makeText(MainActivity.this, "ייצוא נדחה", Toast.LENGTH_LONG).show()); return; }
            final byte[] data; try { data = Base64.decode(b64, Base64.DEFAULT); } catch (IllegalArgumentException e) { return; }
            final String type = (mime != null && mime.matches("video/(webm|mp4)(;.*)?")) ? mime.split(";")[0] : "video/webm";
            final String title = (name != null && name.matches("[A-Za-z0-9._-]{1,64}")) ? name : ("majestic-view." + (type.endsWith("mp4") ? "mp4" : "webm"));
            runOnUiThread(() -> { if (!localPage) return; pendingExport = data; Intent i = new Intent(Intent.ACTION_CREATE_DOCUMENT); i.addCategory(Intent.CATEGORY_OPENABLE); i.setType(type); i.putExtra(Intent.EXTRA_TITLE, title);
                try { startActivityForResult(i, SAVE); } catch (Exception e) { pendingExport = null; Toast.makeText(MainActivity.this, "אין בורר קבצים זמין", Toast.LENGTH_LONG).show(); } });
        }
        @JavascriptInterface public void connectServer(String url, String token) {
            if (!allowed() || url == null) return; final Uri u = safeServer(url);
            if (u == null) { runOnUiThread(() -> Toast.makeText(MainActivity.this, "נדרשת כתובת HTTPS מאובטחת", Toast.LENGTH_LONG).show()); return; }
            store.put("server", u.toString());
            if (token != null && !token.isEmpty()) store.put("server_token", token);
            final String tok = store.get("server_token");
            runOnUiThread(() -> {
                localPage = false; web.removeJavascriptInterface("MajesticNative"); web.removeJavascriptInterface("MajesticExport"); approved = u;
                if (tok != null && !tok.isEmpty()) {
                    // One-time form POST to /pair; the engine answers with a private HttpOnly session cookie. The token never appears in a URL.
                    try { web.postUrl(u.buildUpon().path("/pair").build().toString(), ("token=" + java.net.URLEncoder.encode(tok, "UTF-8")).getBytes(StandardCharsets.UTF_8)); }
                    catch (Exception e) { web.loadUrl(u.toString()); }
                } else web.loadUrl(u.toString());
            });
        }
        /** Oracle wizard: a fresh 256-bit token is made here, kept in the Keystore-backed store and returned once so the page can
         *  put it into the cloud-init script the user pastes into Oracle. It becomes the engine token only when the user adopts the server. */
        @JavascriptInterface public String newEngineToken() {
            if (!allowed()) return ""; byte[] b = new byte[33]; new java.security.SecureRandom().nextBytes(b);
            String t = android.util.Base64.encodeToString(b, android.util.Base64.URL_SAFE | android.util.Base64.NO_WRAP | android.util.Base64.NO_PADDING);
            store.put("pending_token", t); return t;
        }
        /** Use the server the Oracle script installed (https://<ip>.sslip.io) with the pending token, without leaving this screen. */
        @JavascriptInterface public boolean adoptServer(String url) {
            if (!allowed()) return false; Uri u = safeServer(url); String t = store.get("pending_token");
            if (u == null || t == null || t.isEmpty()) return false;
            store.put("server", u.toString()); store.put("server_token", t); return true;
        }
        @JavascriptInterface public boolean hasPendingToken() { return allowed() && store.get("pending_token") != null; }
        /** GET /api/engine/health with the pairing token as a Bearer header. Only the HTTPS origin the user typed is contacted. */
        @JavascriptInterface public void testServer(String cb, String url, String token) {
            if (!allowed()) return; final Uri u = safeServer(url);
            final String tok = token != null && !token.isEmpty() ? token : store.get("server_token");
            async(cb, () -> {
                if (u == null) throw new Exception("נדרשת כתובת HTTPS מאובטחת");
                java.net.HttpURLConnection c = (java.net.HttpURLConnection) new java.net.URL(u.buildUpon().path("/api/engine/health").build().toString()).openConnection();
                c.setInstanceFollowRedirects(false); c.setConnectTimeout(8000); c.setReadTimeout(15000);
                if (tok != null && !tok.isEmpty()) c.setRequestProperty("Authorization", "Bearer " + tok);
                int code = c.getResponseCode();
                if (code == 403) throw new Exception("המנוע דחה את החיבור: בדקו את אסימון הצימוד");
                if (code != 200) throw new Exception("המנוע השיב HTTP " + code);
                return SiwcCore.read(c.getInputStream());
            });
        }
        /** Calls the paired engine (live browser + health only). The token is added here and never reaches the page. */
        @JavascriptInterface public void engineCall(String cb, String method, String path, String body) {
            if (!allowed()) return;
            async(cb, () -> {
                if (path == null || !path.matches("/api/(live/(open|input|state|ticket|control|accounts|upload|task|tasks|backends|backend|native|focus)|engine/health|providers|agent/chat|jobs/[a-f0-9]{32}(/control)?|credits|mcp/(presets|connect|disconnect|tool)|web-video/(inspect|download)|web-media/fetch|research|voice/(say|chatterbox))")) throw new Exception("נתיב לא מורשה");
                Uri u = safeServer(store.get("server")); String tok = store.get("server_token");
                if (u == null || tok == null) throw new Exception("לא חובר מנוע — לשונית עוד ← חיבור מנוע");
                java.net.HttpURLConnection c = (java.net.HttpURLConnection) new java.net.URL(u.buildUpon().path(path).build().toString()).openConnection();
                c.setInstanceFollowRedirects(false); c.setConnectTimeout(10000); c.setReadTimeout(95000);
                c.setRequestProperty("Authorization", "Bearer " + tok);
                if ("POST".equals(method)) {
                    byte[] data = (body == null ? "{}" : body).getBytes(StandardCharsets.UTF_8);
                    if (data.length > (path.equals("/api/live/upload") ? 30_000_000 : 8192)) throw new Exception("בקשה גדולה מדי");
                    c.setRequestMethod("POST"); c.setDoOutput(true); c.setRequestProperty("Content-Type", "application/json"); c.getOutputStream().write(data);
                }
                int code = c.getResponseCode();
                String txt = SiwcCore.read(code < 400 ? c.getInputStream() : c.getErrorStream());
                if (code == 403) throw new Exception("המנוע דחה את החיבור: בדקו את אסימון הצימוד");
                if (code >= 400) { String m = txt; try { m = new JSONObject(txt).optString("error", txt); } catch (Exception ignored) {} throw new Exception(m.length() > 300 ? m.substring(0, 300) : m); }
                return txt;
            });
        }
        // ---- browsers without an engine: the phone's own WebView, Chrome Custom Tab, or a hosted cloud browser ----
        @JavascriptInterface public void inApp(String url) { if (!allowed()) return; final Uri u = publicHttps(url); if (u != null) runOnUiThread(() -> showInApp(u)); }
        @JavascriptInterface public void customTab(String url) { if (!allowed()) return; final Uri u = publicHttps(url); if (u != null) runOnUiThread(() -> openCustomTab(u)); }
        /** Phone-side agent: runs our own bundled recipe script in the in-app browser / the hosted browser (never page-supplied code). */
        @JavascriptInterface public void inAppEval(String cb, String code) {
            if (!allowed() || code == null || code.length() > 20000) return;
            runOnUiThread(() -> {
                if (inApp == null || inAppBox.getVisibility() != android.view.View.VISIBLE) { callback(cb, err(new Exception("הדפדפן בטלפון לא פתוח"))); return; }
                inApp.evaluateJavascript(code, v -> callback(cb, ok(v == null ? "null" : v)));
            });
        }
        @JavascriptInterface public void hostedEval(String cb, String code) { if (allowed() && code != null && code.length() <= 20000) async(cb, () -> hosted.evaluate(code)); }
        @JavascriptInterface public String hostedStatus() { if (!allowed()) return "{}"; try { return hosted.status().toString(); } catch (Exception e) { return "{}"; } }
        @JavascriptInterface public void hostedKey(String id, String key, String project) {
            if (!allowed() || !HostedDirect.known(id) || key == null) return; key = key.trim();
            if (key.isEmpty() || key.length() > 500 || !key.matches("[\\x21-\\x7e]+")) return;
            if (project != null && !project.trim().matches("[A-Za-z0-9-]{0,80}")) return;
            hosted.setKey(id, key, project == null ? null : project.trim());
        }
        // MCP straight from the phone (no engine). Tokens stay in the Keystore store; the page gets status only.
        @JavascriptInterface public void mcpCustomList(String cb) { if (allowed()) async(cb, () -> mcp.customList().toString()); }
        @JavascriptInterface public void mcpAddCustom(String cb, String name, String url, String kind, String key) { if (allowed()) async(cb, () -> mcp.addCustom(name, url, kind == null ? "video" : kind, key).toString()); }
        @JavascriptInterface public void mcpRemoveCustom(String id) { if (allowed() && id != null && id.matches("custom_[a-z_]{2,13}")) mcp.removeCustom(id); }
        @JavascriptInterface public void mcpStatus(String cb, String ids) { if (allowed()) async(cb, () -> mcp.status(new JSONArray(ids)).toString()); }
        @JavascriptInterface public void mcpConnect(String cb, String id) { if (allowed() && mcp.known(id)) async(cb, () -> mcp.begin(id).toString()); }
        @JavascriptInterface public void mcpDisconnect(String id) { if (allowed() && id != null && id.matches("[a-z_]{2,20}")) mcp.disconnect(id); }
        @JavascriptInterface public void mcpTools(String cb, String id) { if (allowed() && mcp.known(id)) async(cb, () -> McpDirect.names(mcp.listTools(id)).toString()); }
        @JavascriptInterface public void mcpSetTool(String id, String tool) { if (allowed() && mcp.known(id) && tool != null && tool.matches("[A-Za-z0-9_.:-]{1,80}")) { try { mcp.setTool(id, tool); } catch (Exception ignored) {} } }
        @JavascriptInterface public void mcpGenerate(String cb, String id, String kind, String prompt, double seconds, String ratio) {
            if (!allowed() || !mcp.known(id) || prompt == null || prompt.length() > 4000) return;
            final String k = "music".equals(kind) || "image".equals(kind) ? kind : "video", r = ratio != null && ratio.matches("\\d{1,2}:\\d{1,2}") ? ratio : "16:9";
            async(cb, () -> mcp.generate(id, k, prompt, Math.max(2, Math.min(20, seconds)), r).toString());
        }
        /** A direct media link (image / video / audio) or a finished file on the paired engine, saved into the app cache. */
        @JavascriptInterface public void fetchMedia(String cb, String url) { if (allowed() && url != null && url.length() < 2048) async(cb, () -> mcp.save(url, "web").toString()); }
        @JavascriptInterface public void mcpClearClips() { if (allowed()) { File d = new File(getCacheDir(), "clips"); File[] fs = d.listFiles(); if (fs != null) for (File f : fs) f.delete(); } }
        @JavascriptInterface public void hostedRemoveKey(String id) { if (allowed() && HostedDirect.known(id)) hosted.removeKey(id); }
        @JavascriptInterface public void hostedStart(String cb, String id) { if (allowed()) async(cb, () -> hosted.start(id).toString()); }
        @JavascriptInterface public void hostedStop(String cb) { if (allowed()) async(cb, () -> hosted.stop().toString()); }
        @JavascriptInterface public void hostedNav(String cb, String url) {
            if (!allowed()) return; final Uri u = publicHttps(url);
            async(cb, () -> { if (u == null) throw new Exception("רק כתובת https ציבורית"); return hosted.navigate(u.toString()).toString(); });
        }
        @JavascriptInterface public boolean hasServerToken() { return allowed() && store.get("server_token") != null; }
        @JavascriptInterface public String savedServer() { return allowed() && store.get("server") != null ? store.get("server") : ""; }
        @JavascriptInterface public void openFreeRender() { if (allowed()) runOnUiThread(() -> web.loadUrl("file:///android_asset/free.html")); }
        @JavascriptInterface public void openAgent() { if (allowed()) runOnUiThread(() -> web.loadUrl("file:///android_asset/agent.html")); }
    }

    /** Open a page in the phone's web browser itself, not in an installed app that claims the link
     *  (e.g. chatgpt.com would otherwise jump into the ChatGPT app). Prefers Chrome, then the default browser. */
    void openInBrowser(Uri u) {
        Intent i = new Intent(Intent.ACTION_VIEW, u).addCategory(Intent.CATEGORY_BROWSABLE);
        String pkg = browserPackage();
        if (pkg != null) i.setPackage(pkg);
        try { startActivity(i); }
        catch (Exception e) { i.setPackage(null); startActivity(i); }
    }
    String browserPackage() {
        PackageManager pm = getPackageManager();
        // An address no app claims resolves only to real browsers.
        Intent probe = new Intent(Intent.ACTION_VIEW, Uri.parse("https://browser-check.invalid/")).addCategory(Intent.CATEGORY_BROWSABLE);
        java.util.List<android.content.pm.ResolveInfo> all = pm.queryIntentActivities(probe, PackageManager.MATCH_ALL);
        java.util.List<String> pkgs = new ArrayList<>();
        for (android.content.pm.ResolveInfo r : all) if (r.activityInfo != null) pkgs.add(r.activityInfo.packageName);
        android.content.pm.ResolveInfo def = pm.resolveActivity(probe, PackageManager.MATCH_DEFAULT_ONLY);
        if (def != null && def.activityInfo != null && pkgs.contains(def.activityInfo.packageName)) return def.activityInfo.packageName;
        for (String pref : new String[]{"com.android.chrome", "com.chrome.beta", "org.mozilla.firefox", "com.microsoft.emmx", "com.brave.browser", "com.sec.android.app.sbrowser"})
            if (pkgs.contains(pref)) return pref;
        return pkgs.isEmpty() ? null : pkgs.get(0);
    }

    static Uri publicHttps(String url) {
        if (url == null) return null; Uri u = Uri.parse(url.trim()); String h = u.getHost();
        if (!"https".equalsIgnoreCase(u.getScheme()) || h == null || h.isEmpty() || u.getUserInfo() != null || url.length() > 2048) return null;
        h = h.toLowerCase(java.util.Locale.ROOT);
        if (h.equals("localhost") || h.endsWith(".local") || h.endsWith(".internal") || h.matches("[0-9.]+|\\[.*\\]")) return null;
        return u;
    }

    /** Chrome Custom Tab without the androidx library: the documented session extra on a VIEW intent. Google accepts sign-in here. */
    void openCustomTab(Uri u) {
        Intent i = new Intent(Intent.ACTION_VIEW, u).addCategory(Intent.CATEGORY_BROWSABLE);
        Bundle extras = new Bundle(); extras.putBinder("android.support.customtabs.extra.SESSION", null); i.putExtras(extras);
        i.putExtra("android.support.customtabs.extra.TOOLBAR_COLOR", Color.rgb(8, 8, 26));
        String pkg = browserPackage(); if (pkg != null) i.setPackage(pkg);
        try { startActivity(i); } catch (Exception e) { i.setPackage(null); startActivity(i); }
    }

    /** The phone's own in-app browser (no engine): a separate WebView with no bridge, kept inside the app. Links that
     *  would jump to another app (intent:, market:, app links) stay here: intent: uses its https fallback, others are ignored. */
    void showInApp(Uri u) {
        if (inAppBox == null) {
            inAppBox = new android.widget.LinearLayout(this); inAppBox.setOrientation(android.widget.LinearLayout.VERTICAL); inAppBox.setBackgroundColor(Color.rgb(8, 8, 26));
            android.widget.LinearLayout bar = new android.widget.LinearLayout(this); bar.setGravity(android.view.Gravity.CENTER_VERTICAL); bar.setPadding(8, 8, 8, 8);
            android.widget.Button close = new android.widget.Button(this); close.setText("✕ חזרה לאפליקציה"); close.setAllCaps(false);
            close.setOnClickListener(v -> hideInApp());
            inAppUrl = new android.widget.TextView(this); inAppUrl.setTextColor(Color.LTGRAY); inAppUrl.setSingleLine(true); inAppUrl.setTextSize(12); inAppUrl.setPadding(12, 0, 12, 0);
            android.widget.Button tab = new android.widget.Button(this); tab.setText("Google ↗"); tab.setAllCaps(false);
            tab.setOnClickListener(v -> { String cur = inApp.getUrl(); if (cur != null) openCustomTab(Uri.parse(cur)); });
            bar.addView(close); bar.addView(inAppUrl, new android.widget.LinearLayout.LayoutParams(0, -2, 1f)); bar.addView(tab);
            inApp = new WebView(this);
            WebSettings s = inApp.getSettings(); s.setJavaScriptEnabled(true); s.setDomStorageEnabled(true); s.setAllowFileAccess(false); s.setAllowContentAccess(false);
            s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW); s.setSupportMultipleWindows(false); s.setJavaScriptCanOpenWindowsAutomatically(false);
            CookieManager.getInstance().setAcceptThirdPartyCookies(inApp, true);
            inApp.setWebViewClient(new WebViewClient() {
                @Override public void onPageStarted(WebView v, String url, android.graphics.Bitmap f) { inAppUrl.setText(url); }
                @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                    Uri t = r.getUrl(); String sc = t.getScheme() == null ? "" : t.getScheme();
                    if (sc.equals("https") || sc.equals("http")) return false;   // stay in the in-app browser
                    if (sc.equals("intent")) {
                        try { Intent it = Intent.parseUri(t.toString(), Intent.URI_INTENT_SCHEME); String fb = it.getStringExtra("browser_fallback_url");
                              Uri f = publicHttps(fb); if (f != null) v.loadUrl(f.toString()); } catch (Exception ignored) {}
                    }
                    return true;   // never hand the link to another app
                }
            });
            inApp.setWebChromeClient(new WebChromeClient());
            inAppBox.addView(bar); inAppBox.addView(inApp, new android.widget.LinearLayout.LayoutParams(-1, 0, 1f));
            ((android.widget.FrameLayout) web.getParent()).addView(inAppBox, new android.widget.FrameLayout.LayoutParams(-1, -1));
        }
        inAppBox.setVisibility(android.view.View.VISIBLE); inApp.loadUrl(u.toString());
    }
    void hideInApp() { if (inAppBox != null) { inAppBox.setVisibility(android.view.View.GONE); inApp.onPause(); inApp.onResume(); } }

    static Uri safeServer(String url) {
        if (url == null) return null; Uri u = Uri.parse(url.trim());
        if (!"https".equalsIgnoreCase(u.getScheme()) || u.getHost() == null || u.getHost().isEmpty() || u.getUserInfo() != null) return null;
        return new Uri.Builder().scheme("https").encodedAuthority(u.getEncodedAuthority()).path("/").build();
    }

    boolean sameOrigin(Uri u) { return approved != null && "https".equalsIgnoreCase(u.getScheme()) && approved.getHost().equalsIgnoreCase(u.getHost()) && approved.getPort() == u.getPort(); }

    void loadLocal(String page) {
        approved = null; Bridge b = new Bridge();
        web.addJavascriptInterface(b, "MajesticNative"); web.addJavascriptInterface(b, "MajesticExport");
        web.loadUrl("file:///android_asset/" + page);
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        store = new SecureStore(this); siwc = new SiwcCore(store); hosted = new HostedDirect(store);
        mcp = new McpDirect(store, getCacheDir(), url -> { Uri u = publicHttps(url); if (u != null) runOnUiThread(() -> openCustomTab(u)); });
        dl = new PhoneDownloader(this);
        openrouter = new OpenRouterAuth(store, url -> { Uri u = publicHttps(url); if (u != null) runOnUiThread(() -> openCustomTab(u)); });
        tts = new TextToSpeech(this, s -> ttsReady = s == TextToSpeech.SUCCESS);
        tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
            @Override public void onStart(String id) {}
            @Override public void onDone(String id) { finishTts(id, null); }
            @Override public void onError(String id) { finishTts(id, "ההקראה נכשלה"); }
        });
        web = new WebView(this); web.setBackgroundColor(Color.rgb(8, 8, 26));
        android.widget.FrameLayout root = new android.widget.FrameLayout(this); root.addView(web); setContentView(root);
        WebSettings ws = web.getSettings();
        ws.setJavaScriptEnabled(true); ws.setDomStorageEnabled(true); ws.setAllowFileAccess(false); ws.setAllowContentAccess(true);
        ws.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW); ws.setMediaPlaybackRequiresUserGesture(false);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        web.setWebViewClient(new WebViewClient() {
            @Override public void onPageStarted(WebView v, String url, android.graphics.Bitmap f) { localPage = url != null && url.startsWith("file:///android_asset/"); }
            /** Clips made through MCP are served to the bundled page from the app cache at https://mv-clips.invalid/<name>. */
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                Uri u = r.getUrl();
                if (!localPage || !"mv-clips.invalid".equals(u.getHost()) || !"https".equals(u.getScheme())) return null;
                String name = u.getLastPathSegment(); Map<String, String> h = new HashMap<>(); h.put("Access-Control-Allow-Origin", "*"); h.put("Cache-Control", "no-store");
                File f = name != null && name.matches("[a-z_]{2,20}-[A-Za-z0-9]{1,12}\\.[a-z0-9]{2,4}") ? new File(new File(getCacheDir(), "clips"), name) : null;
                if (f == null || !f.isFile()) return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found", h, new java.io.ByteArrayInputStream(new byte[0]));
                String ext = name.substring(name.lastIndexOf('.') + 1); String mime = ext.matches("mp3") ? "audio/mpeg" : ext.matches("wav|m4a|aac|ogg|opus|flac") ? "audio/" + (ext.equals("m4a") ? "mp4" : ext) : ext.equals("gif") ? "image/gif" : ext.equals("3gp") ? "video/3gpp" : ext.equals("mkv") ? "video/x-matroska" : ext.matches("png|webp") ? "image/" + ext : ext.matches("jpe?g") ? "image/jpeg" : ext.equals("mov") ? "video/quicktime" : "video/" + ext;
                try { return new WebResourceResponse(mime, null, 200, "OK", h, new FileInputStream(f)); } catch (Exception e) { return null; }
            }
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                Uri u = r.getUrl(); if (sameOrigin(u)) return false;
                if (localPage && !r.isForMainFrame() && "https".equals(u.getScheme())) return false;   // hosted live view inside the browser tab
                if ("file".equals(u.getScheme()) && u.toString().startsWith("file:///android_asset/") && localPage) return false;
                if ("https".equals(u.getScheme())) { try { openInBrowser(u); } catch (Exception ignored) {} }
                return true;
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
                if (chooser != null) chooser.onReceiveValue(null); chooser = cb;
                // Our own picker intent: several mime types (image + video + audio) and multiple files, which createIntent() does not do.
                Intent pick = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
                java.util.List<String> types = new ArrayList<>();
                for (String t : p.getAcceptTypes()) for (String x : t.split(",")) { x = x.trim(); if (x.matches("[a-z]+/[a-z0-9.+*-]+")) types.add(x); else if (x.startsWith(".")) { String m = android.webkit.MimeTypeMap.getSingleton().getMimeTypeFromExtension(x.substring(1)); if (m != null) types.add(m); } }
                if (!types.isEmpty()) pick.putExtra(Intent.EXTRA_MIME_TYPES, types.toArray(new String[0]));
                if (p.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE) pick.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                try { startActivityForResult(Intent.createChooser(pick, "בחירת קבצים"), PICK); return true; } catch (Exception e) { chooser.onReceiveValue(null); chooser = null; return false; }
            }
            @Override public void onPermissionRequest(PermissionRequest request) {
                runOnUiThread(() -> {
                    if (!sameOrigin(request.getOrigin())) { request.deny(); return; }
                    boolean audio = false; for (String r : request.getResources()) if (PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(r)) audio = true;
                    if (!audio) { request.deny(); return; }
                    new AlertDialog.Builder(MainActivity.this).setMessage("לאפשר הקלטת מיקרופון באולפן המחובר?").setNegativeButton("לא", (d, w) -> request.deny())
                        .setPositiveButton("כן", (d, w) -> { if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) request.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE}); else { pendingPerm = request; requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, MIC); } })
                        .setOnCancelListener(d -> request.deny()).show();
                });
            }
        });
        web.setDownloadListener((url, ua, disposition, mime, length) -> {
            try { Uri u = Uri.parse(url); if (!sameOrigin(u)) { Toast.makeText(this, "ייצוא מקומי: השתמשו בכפתור השמירה", Toast.LENGTH_LONG).show(); return; } openInBrowser(u); }
            catch (Exception e) { Toast.makeText(this, "פתחו בדפדפן להורדה", Toast.LENGTH_LONG).show(); }
        });
        loadLocal("agent.html");
    }

    /** A usable voice: Hebrew is "he" or the legacy "iw" depending on the engine; also accepts network voices. */
    Locale pickVoice(boolean en) {
        Locale[] tries = en ? new Locale[]{Locale.US, Locale.UK, Locale.ENGLISH} : new Locale[]{new Locale("he", "IL"), new Locale("iw", "IL"), new Locale("he"), new Locale("iw"), Locale.forLanguageTag("he-IL")};
        for (Locale l : tries) { try { if (tts.isLanguageAvailable(l) >= TextToSpeech.LANG_AVAILABLE) return l; } catch (Exception ignored) {} }
        try { if (tts.getVoices() != null) for (android.speech.tts.Voice v : tts.getVoices()) { String lg = v.getLocale().getLanguage(); if (en ? lg.equals("en") : (lg.equals("he") || lg.equals("iw") || lg.equals("heb"))) { tts.setVoice(v); return v.getLocale(); } } } catch (Exception ignored) {}
        return null;
    }

    void finishTts(String uid, String error) {
        String v; synchronized (ttsCallbacks) { v = ttsCallbacks.remove(uid); }
        if (v == null) return; String[] parts = v.split("\n", 2); File f = new File(parts[1]);
        try {
            if (error != null) throw new Exception(error);
            byte[] data = new byte[(int) f.length()]; try (FileInputStream in = new FileInputStream(f)) { int off = 0, n; while (off < data.length && (n = in.read(data, off, data.length - off)) > 0) off += n; }
            callback(parts[0], ok(Base64.encodeToString(data, Base64.NO_WRAP)));
        } catch (Exception e) { callback(parts[0], err(e)); }
        finally { f.delete(); }
    }

    @Override public void onBackPressed() {
        if (inAppBox != null && inAppBox.getVisibility() == android.view.View.VISIBLE) { if (inApp.canGoBack()) inApp.goBack(); else hideInApp(); return; }
        if (approved != null) { loadLocal("agent.html"); return; }   // leave the remote studio back to the local agent
        if (web.canGoBack() && localPage) { web.goBack(); return; }
        super.onBackPressed();
    }

    @Override protected void onResume() { super.onResume(); if (localPage && web != null) web.evaluateJavascript("window.__mvResume&&window.__mvResume()", null); }

    @Override protected void onDestroy() { if (tts != null) tts.shutdown(); siwc.stopServer(); super.onDestroy(); }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == PICK && chooser != null) {
            Uri[] picked = null;
            if (result == RESULT_OK && data != null) {
                if (data.getClipData() != null) { ClipData cd = data.getClipData(); picked = new Uri[cd.getItemCount()]; for (int i = 0; i < cd.getItemCount(); i++) picked[i] = cd.getItemAt(i).getUri(); }
                else if (data.getData() != null) picked = new Uri[]{data.getData()};
            }
            chooser.onReceiveValue(picked); chooser = null;
        }
        if (request == VOICE) {
            String cb = voiceCb; voiceCb = null;
            ArrayList<String> r = data != null ? data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS) : null;
            callback(cb, r != null && !r.isEmpty() ? ok(r.get(0)) : err(new Exception("לא נקלט דיבור")));
        }
        if (request == SAVE) {
            final byte[] bytes = pendingExport; pendingExport = null;
            if (result != RESULT_OK || data == null || data.getData() == null || bytes == null) return;
            final Uri target = data.getData();
            new Thread(() -> { boolean ok = false; try (java.io.OutputStream out = getContentResolver().openOutputStream(target)) { if (out != null) { out.write(bytes); ok = true; } } catch (Exception ignored) {}
                final boolean saved = ok; runOnUiThread(() -> Toast.makeText(this, saved ? "הסרטון נשמר" : "השמירה נכשלה", Toast.LENGTH_LONG).show()); }).start();
        }
    }

    @Override public void onRequestPermissionsResult(int r, String[] p, int[] g) {
        super.onRequestPermissionsResult(r, p, g);
        if (r == MIC && pendingPerm != null) { if (g.length > 0 && g[0] == PackageManager.PERMISSION_GRANTED) pendingPerm.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE}); else pendingPerm.deny(); pendingPerm = null; }
    }
}
