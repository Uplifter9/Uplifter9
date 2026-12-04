package com.majesticview.studio;

import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Socket;
import java.net.URI;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;

import javax.net.ssl.SSLParameters;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.SSLSocketFactory;

/**
 * Hosted cloud browsers straight from the phone, without an engine (Steel, Browserbase, Hyperbrowser, Anchor).
 * The phone creates a session with the user's own API key (kept in the Keystore-backed store, never shown to the
 * page), shows the provider's interactive live view, and navigates it with one Chrome DevTools Protocol command.
 * Request shapes follow each provider's official SDK typings. The websocket URL (which can carry a session token)
 * stays in this class; only the live-view URL goes to the page.
 */
final class HostedDirect {
    static final String[] IDS = {"steel", "browserbase", "hyperbrowser", "anchor"};
    final SecureStore store;
    volatile String bid, sessionId, ws, live; volatile long started;
    static final int MINUTES = 15;

    HostedDirect(SecureStore store) { this.store = store; }

    static boolean known(String id) { for (String s : IDS) if (s.equals(id)) return true; return false; }
    boolean hasKey(String id) { return store.get("bkey_" + id) != null; }
    void setKey(String id, String key, String project) {
        store.put("bkey_" + id, key);
        if ("browserbase".equals(id)) { if (project != null && !project.isEmpty()) store.put("bproj_browserbase", project); else store.remove("bproj_browserbase"); }
    }
    void removeKey(String id) { store.remove("bkey_" + id); store.remove("bprof_" + id); if ("browserbase".equals(id)) store.remove("bproj_browserbase"); }

    JSONObject status() throws Exception {
        JSONArray keys = new JSONArray(); for (String s : IDS) if (hasKey(s)) keys.put(s);
        return new JSONObject().put("keys", keys).put("running", ws != null).put("bid", bid == null ? "" : bid)
            .put("live", live == null ? "" : live).put("expires", ws == null ? 0 : started + MINUTES * 60_000L);
    }

    static JSONObject http(String method, String url, String header, String key, JSONObject body) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setInstanceFollowRedirects(false); c.setConnectTimeout(12000); c.setReadTimeout(40000); c.setRequestMethod(method);
        c.setRequestProperty(header, key); c.setRequestProperty("Accept", "application/json");
        if (body != null) { c.setDoOutput(true); c.setRequestProperty("Content-Type", "application/json"); c.getOutputStream().write(body.toString().getBytes(StandardCharsets.UTF_8)); }
        int code = c.getResponseCode();
        String txt = SiwcCore.read(code < 400 ? c.getInputStream() : c.getErrorStream());
        if (code == 401 || code == 403) throw new Exception("הספק דחה את המפתח (" + code + ")");
        if (code == 402) throw new Exception("נגמרה המכסה החינמית אצל הספק");
        if (code == 429) throw new Exception("יותר מדי סשנים במקביל — נסו שוב בעוד דקה");
        if (code >= 400) throw new Exception("הספק השיב HTTP " + code);
        return txt.trim().isEmpty() ? new JSONObject() : new JSONObject(txt);
    }
    static JSONObject view() throws Exception { return new JSONObject().put("width", 1280).put("height", 860); }

    synchronized JSONObject start(String id) throws Exception {
        if (!known(id)) throw new Exception("דפדפן לא מוכר"); String k = store.get("bkey_" + id);
        if (k == null) throw new Exception("חסר מפתח");
        stop();
        JSONObject s; String w, l, sid;
        switch (id) {
            case "steel": {
                JSONObject b = new JSONObject().put("dimensions", view()).put("timeout", MINUTES * 60_000).put("persistProfile", true)
                    .put("debugConfig", new JSONObject().put("interactive", true));
                if (store.get("bprof_steel") != null) b.put("profileId", store.get("bprof_steel"));
                s = http("POST", "https://api.steel.dev/v1/sessions", "steel-api-key", k, b);
                if (s.has("profileId")) store.put("bprof_steel", s.getString("profileId"));
                sid = s.optString("id"); w = s.optString("websocketUrl"); l = s.optString("debugUrl", s.optString("sessionViewerUrl"));
                if (!w.contains("apiKey=")) w += (w.contains("?") ? "&" : "?") + "apiKey=" + java.net.URLEncoder.encode(k, "UTF-8");
                break;
            }
            case "browserbase": {
                String proj = store.get("bproj_browserbase"), ctx = store.get("bprof_browserbase");
                if (ctx == null) {
                    try { ctx = http("POST", "https://api.browserbase.com/v1/contexts", "X-BB-API-Key", k, proj == null ? new JSONObject() : new JSONObject().put("projectId", proj)).optString("id", null); if (ctx != null) store.put("bprof_browserbase", ctx); }
                    catch (Exception ignored) { ctx = null; }
                }
                JSONObject bs = new JSONObject().put("viewport", view());
                if (ctx != null) bs.put("context", new JSONObject().put("id", ctx).put("persist", true));
                JSONObject b = new JSONObject().put("browserSettings", bs).put("timeout", MINUTES * 60);
                if (proj != null) b.put("projectId", proj);
                s = http("POST", "https://api.browserbase.com/v1/sessions", "X-BB-API-Key", k, b);
                sid = s.optString("id"); w = s.optString("connectUrl");
                JSONObject d = http("GET", "https://api.browserbase.com/v1/sessions/" + sid + "/debug", "X-BB-API-Key", k, null);
                l = d.optString("debuggerFullscreenUrl", d.optString("debuggerUrl"));
                break;
            }
            case "hyperbrowser": {
                String prof = store.get("bprof_hyperbrowser");
                if (prof == null) {
                    try { prof = http("POST", "https://api.hyperbrowser.ai/api/profile", "x-api-key", k, new JSONObject().put("name", "majestic-view")).optString("id", null); if (prof != null) store.put("bprof_hyperbrowser", prof); }
                    catch (Exception ignored) { prof = null; }
                }
                JSONObject b = new JSONObject().put("screen", view()).put("timeoutMinutes", MINUTES);
                if (prof != null) b.put("profile", new JSONObject().put("id", prof).put("persistChanges", true));
                s = http("POST", "https://api.hyperbrowser.ai/api/session", "x-api-key", k, b);
                sid = s.optString("id"); w = s.optString("wsEndpoint"); l = s.optString("liveUrl");
                break;
            }
            default: {   // anchor
                JSONObject b = new JSONObject().put("session", new JSONObject().put("timeout", new JSONObject().put("max_duration", MINUTES).put("idle_timeout", 5)))
                    .put("browser", new JSONObject().put("profile", new JSONObject().put("name", "majestic-view").put("persist", true)).put("viewport", view()));
                s = http("POST", "https://api.anchorbrowser.io/v1/sessions", "anchor-api-key", k, b).optJSONObject("data");
                if (s == null) throw new Exception("Anchor לא החזיר סשן");
                sid = s.optString("id"); w = s.optString("cdp_url"); l = s.optString("live_view_url");
            }
        }
        if (w == null || w.isEmpty() || l == null || l.isEmpty() || !l.startsWith("https://")) throw new Exception("הספק לא החזיר תצוגה חיה");
        bid = id; sessionId = sid; ws = w; live = l; started = System.currentTimeMillis();
        return status();
    }

    synchronized JSONObject stop() throws Exception {
        String id = bid, sid = sessionId, k = id == null ? null : store.get("bkey_" + id);
        bid = null; sessionId = null; ws = null; live = null;
        if (id != null && sid != null && k != null) {
            try {
                switch (id) {
                    case "steel": http("POST", "https://api.steel.dev/v1/sessions/" + sid + "/release", "steel-api-key", k, new JSONObject()); break;
                    case "browserbase": { JSONObject b = new JSONObject().put("status", "REQUEST_RELEASE"); String p = store.get("bproj_browserbase"); if (p != null) b.put("projectId", p);
                        http("POST", "https://api.browserbase.com/v1/sessions/" + sid, "X-BB-API-Key", k, b); break; }
                    case "hyperbrowser": http("PUT", "https://api.hyperbrowser.ai/api/session/" + sid + "/stop", "x-api-key", k, null); break;
                    default: http("DELETE", "https://api.anchorbrowser.io/v1/sessions/" + sid, "anchor-api-key", k, null);
                }
            } catch (Exception ignored) {}
        }
        return status();
    }

    /** Navigate the hosted browser's first tab: Target.getTargets -> attachToTarget(flatten) -> Page.navigate. */
    JSONObject navigate(String url) throws Exception {
        String w = ws; if (w == null) throw new Exception("אין סשן פעיל");
        try (Cdp c = new Cdp(w)) {
            JSONArray t = c.send(null, "Target.getTargets", new JSONObject()).getJSONArray("targetInfos");
            String target = null;
            for (int i = 0; i < t.length(); i++) if ("page".equals(t.getJSONObject(i).optString("type"))) { target = t.getJSONObject(i).getString("targetId"); break; }
            if (target == null) { c.send(null, "Target.createTarget", new JSONObject().put("url", url)); return status(); }
            String sid = c.send(null, "Target.attachToTarget", new JSONObject().put("targetId", target).put("flatten", true)).getString("sessionId");
            c.send(sid, "Page.bringToFront", new JSONObject());
            c.send(sid, "Page.navigate", new JSONObject().put("url", url));
        }
        return status();
    }

    /** Run a script in the hosted browser's first tab and return its value as JSON (the phone-side agent reads pages this way). */
    String evaluate(String expr) throws Exception {
        String w = ws; if (w == null) throw new Exception("אין סשן פעיל");
        try (Cdp c = new Cdp(w)) {
            JSONArray t = c.send(null, "Target.getTargets", new JSONObject()).getJSONArray("targetInfos");
            String target = null;
            for (int i = 0; i < t.length(); i++) if ("page".equals(t.getJSONObject(i).optString("type"))) { target = t.getJSONObject(i).getString("targetId"); break; }
            if (target == null) throw new Exception("אין לשונית פתוחה בדפדפן הענן");
            String sid = c.send(null, "Target.attachToTarget", new JSONObject().put("targetId", target).put("flatten", true)).getString("sessionId");
            JSONObject r = c.send(sid, "Runtime.evaluate", new JSONObject().put("expression", expr).put("returnByValue", true));
            if (r.has("exceptionDetails")) throw new Exception("שגיאה בהרצה בדף");
            Object v = r.getJSONObject("result").opt("value");
            return v == null ? "null" : v instanceof String ? JSONObject.quote((String) v) : v.toString();
        }
    }

    /** Minimal RFC 6455 client: masked text frames out, text frames in, TLS with hostname verification. */
    static final class Cdp implements AutoCloseable {
        final Socket s; final InputStream in; final OutputStream out; int seq = 0;
        Cdp(String wsUrl) throws Exception {
            URI u = new URI(wsUrl); boolean tls = "wss".equalsIgnoreCase(u.getScheme());
            if (!tls) throw new Exception("נדרש חיבור wss מאובטח");
            int port = u.getPort() > 0 ? u.getPort() : 443;
            SSLSocket ss = (SSLSocket) SSLSocketFactory.getDefault().createSocket(u.getHost(), port);
            SSLParameters p = ss.getSSLParameters(); p.setEndpointIdentificationAlgorithm("HTTPS"); ss.setSSLParameters(p);
            ss.setSoTimeout(25000); ss.startHandshake(); s = ss; in = s.getInputStream(); out = s.getOutputStream();
            byte[] nonce = new byte[16]; new SecureRandom().nextBytes(nonce);
            String path = (u.getRawPath() == null || u.getRawPath().isEmpty() ? "/" : u.getRawPath()) + (u.getRawQuery() != null ? "?" + u.getRawQuery() : "");
            String req = "GET " + path + " HTTP/1.1\r\nHost: " + u.getHost() + (u.getPort() > 0 ? ":" + port : "") + "\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                + "Sec-WebSocket-Key: " + Base64.encodeToString(nonce, Base64.NO_WRAP) + "\r\nSec-WebSocket-Version: 13\r\n\r\n";
            out.write(req.getBytes(StandardCharsets.US_ASCII)); out.flush();
            ByteArrayOutputStream h = new ByteArrayOutputStream(); int b, n = 0;
            while ((b = in.read()) != -1) { h.write(b); n = (b == '\r' || b == '\n') ? n + 1 : 0; if (n == 4 || h.size() > 16384) break; }
            String head = h.toString("ISO-8859-1");
            if (!head.startsWith("HTTP/1.1 101")) throw new Exception("הדפדפן המרוחק סירב לחיבור (" + head.split("\r\n")[0].replaceAll("[^ -~]", "") + ")");
        }
        JSONObject send(String session, String method, JSONObject params) throws Exception {
            int id = ++seq; JSONObject m = new JSONObject().put("id", id).put("method", method).put("params", params);
            if (session != null) m.put("sessionId", session);
            frame(1, m.toString().getBytes(StandardCharsets.UTF_8));
            for (;;) {
                JSONObject r = new JSONObject(readMessage());
                if (r.optInt("id", -1) != id) continue;
                if (r.has("error")) throw new Exception("CDP: " + r.getJSONObject("error").optString("message"));
                return r.optJSONObject("result") == null ? new JSONObject() : r.getJSONObject("result");
            }
        }
        void frame(int op, byte[] data) throws Exception {
            ByteArrayOutputStream f = new ByteArrayOutputStream(); f.write(0x80 | op);
            if (data.length < 126) f.write(0x80 | data.length);
            else if (data.length < 65536) { f.write(0x80 | 126); f.write(data.length >> 8); f.write(data.length & 255); }
            else { f.write(0x80 | 127); for (int i = 7; i >= 0; i--) f.write((int) (((long) data.length >> (8 * i)) & 255)); }
            byte[] mask = new byte[4]; new SecureRandom().nextBytes(mask); f.write(mask);
            for (int i = 0; i < data.length; i++) f.write(data[i] ^ mask[i & 3]);
            out.write(f.toByteArray()); out.flush();
        }
        int rd() throws Exception { int b = in.read(); if (b < 0) throw new Exception("החיבור לדפדפן המרוחק נסגר"); return b; }
        String readMessage() throws Exception {
            ByteArrayOutputStream msg = new ByteArrayOutputStream();
            for (;;) {
                int b0 = rd(), b1 = rd(), op = b0 & 15; long len = b1 & 127;
                if (len == 126) len = (rd() << 8) | rd();
                else if (len == 127) { len = 0; for (int i = 0; i < 8; i++) len = (len << 8) | rd(); }
                if (len > 32_000_000) throw new Exception("הודעה גדולה מדי");
                byte[] mask = (b1 & 128) != 0 ? new byte[]{(byte) rd(), (byte) rd(), (byte) rd(), (byte) rd()} : null;
                byte[] d = new byte[(int) len]; int off = 0;
                while (off < d.length) { int r = in.read(d, off, d.length - off); if (r < 0) throw new Exception("החיבור נסגר"); off += r; }
                if (mask != null) for (int i = 0; i < d.length; i++) d[i] ^= mask[i & 3];
                if (op == 8) throw new Exception("הדפדפן המרוחק סגר את החיבור");
                if (op == 9) { frame(10, d); continue; }
                if (op == 10) continue;
                msg.write(d);
                if ((b0 & 0x80) != 0) return msg.toString("UTF-8");
            }
        }
        @Override public void close() { try { frame(8, new byte[0]); } catch (Exception ignored) {} try { s.close(); } catch (Exception ignored) {} }
    }
}
