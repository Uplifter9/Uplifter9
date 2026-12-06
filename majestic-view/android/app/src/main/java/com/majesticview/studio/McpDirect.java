package com.majesticview.studio;

import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.URL;
import java.net.URLDecoder;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.HashMap;
import java.util.Iterator;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * MCP straight from the phone — no engine. Official remote MCP servers (Streamable HTTP) only.
 *
 * Sign-in follows the MCP authorization spec: protected-resource metadata -> authorization-server metadata ->
 * dynamic client registration -> authorization code with PKCE (S256), opened in a Chrome Custom Tab. The provider
 * sends the browser back to a one-shot loopback address on the phone (http://127.0.0.1:port/callback, RFC 8252),
 * the code is exchanged for tokens, and the tokens are kept encrypted in the Android Keystore store. The page never
 * receives a token; no password is ever seen by the app.
 */
public class McpDirect {
    public interface Opener { void open(String url); }
    final SiwcCore.Store store; final File cache; final Opener opener;
    final Map<String, JSONObject> pending = new HashMap<>();
    static final String PROTO = "2025-06-18";
    static final Pattern MEDIA = Pattern.compile("https://[^\\s\"'<>\\\\]+?\\.(mp4|mov|webm|m4v|mp3|wav|m4a|png|jpe?g|webp)(\\?[^\\s\"'<>\\\\]*)?", Pattern.CASE_INSENSITIVE);
    static final String[] ID_KEYS = {"task_id", "taskId", "generation_id", "generationId", "prediction_id", "request_id", "requestId", "job_id", "jobId", "video_id", "id"};

    /** Official remote (Streamable HTTP) MCP servers the phone may sign in to. Same list as studio/mcp_presets.json. */
    public static final Map<String, String> SERVERS = new HashMap<>();
    static {
        SERVERS.put("runway", "https://mcp.runwayml.com/mcp"); SERVERS.put("elevenlabs", "https://api.elevenlabs.io/v1/mcp");
        SERVERS.put("heygen", "https://mcp.heygen.com/mcp/v1/"); SERVERS.put("fal", "https://mcp.fal.ai/mcp-relay");
        SERVERS.put("ideogram", "https://mcp.ideogram.ai/mcp"); SERVERS.put("leonardo", "https://mcp.leonardo.ai/v2/mcp");
        SERVERS.put("higgsfield", "https://mcp.higgsfield.ai/mcp"); SERVERS.put("suno", "https://api.suno.com/mcp");
        SERVERS.put("cartesia", "https://mcp.cartesia.ai/mcp");
    }

    public McpDirect(SiwcCore.Store store, File cache, Opener opener) { this.store = store; this.cache = cache; this.opener = opener; }

    JSONObject state(String id) { try { String s = store.get("mcp_" + id); return s == null ? new JSONObject() : new JSONObject(s); } catch (Exception e) { return new JSONObject(); } }
    void save(String id, JSONObject st) { store.put("mcp_" + id, st.toString()); }

    /** Public status: no tokens. */
    public JSONObject status(JSONArray ids) throws Exception {
        JSONObject out = new JSONObject();
        for (int i = 0; i < ids.length(); i++) {
            String id = ids.getString(i); JSONObject st = state(id); JSONObject p = pending.get(id);
            out.put(id, new JSONObject().put("connected", st.has("access")).put("tools", st.optJSONArray("tools") == null ? 0 : st.getJSONArray("tools").length())
                .put("tool", st.optString("tool", "")).put("signing_in", p != null).put("error", st.optString("error", "")));
        }
        return out;
    }

    public void disconnect(String id) { store.remove("mcp_" + id); pending.remove(id); }

    // ---------- the user's own MCP servers ("custom MCP") ----------
    JSONObject customs() { try { String s = store.get("mcp_custom"); return s == null ? new JSONObject() : new JSONObject(s); } catch (Exception e) { return new JSONObject(); } }
    public String serverFor(String id) { if (id == null) return null; String s = SERVERS.get(id); if (s != null) return s; JSONObject c = customs().optJSONObject(id); return c == null ? null : c.optString("url", null); }
    public boolean known(String id) { return serverFor(id) != null; }
    public JSONArray customList() throws Exception {
        JSONArray out = new JSONArray(); JSONObject c = customs(); java.util.Iterator<String> it = c.keys();
        while (it.hasNext()) { String id = it.next(); JSONObject x = c.getJSONObject(id); out.put(new JSONObject().put("id", id).put("name", x.optString("name")).put("kind", x.optString("kind", "video")).put("url", x.optString("url"))); }
        return out;
    }
    /** Add a server by its https address. With a key: checked right away (tools/list) and kept in the Keystore-backed store, never in the page. */
    public JSONObject addCustom(String name, String url, String kind, String key) throws Exception {
        name = name == null ? "" : name.trim().replaceAll("\\s+", " "); if (name.isEmpty() || name.length() > 40) throw new Exception("תנו שם לשרת (עד 40 תווים)");
        if (url == null || url.length() > 500) throw new Exception("כתובת לא תקינה"); url = url.trim(); https(url);
        if (!kind.matches("video|image|music|voice")) kind = "video";
        String slug = name.toLowerCase(Locale.ROOT).replaceAll("[^a-z]+", "_").replaceAll("^_+|_+$", "");
        if (slug.length() < 2) { StringBuilder b = new StringBuilder(); SecureRandom r = new SecureRandom(); for (int i = 0; i < 6; i++) b.append((char) ('a' + r.nextInt(26))); slug = b.toString(); }
        String id = "custom_" + (slug.length() > 13 ? slug.substring(0, 13) : slug);
        if (SERVERS.containsKey(id)) throw new Exception("השם תפוס");
        JSONObject c = customs(); c.put(id, new JSONObject().put("name", name).put("url", url).put("kind", kind)); store.put("mcp_custom", c.toString());
        if (key != null && !key.trim().isEmpty()) {
            String k = key.trim(); if (!k.matches("[\\x21-\\x7e]{8,600}")) throw new Exception("מפתח לא תקין");
            JSONObject st = new JSONObject().put("url", url).put("access", k).put("auth", "key"); save(id, st);
            try { JSONArray tools = listTools(id); st.put("tools", names(tools)).put("tool", chooseTool(tools, kind)); save(id, st); }
            catch (Exception e) { store.remove("mcp_" + id); throw new Exception("השרת לא קיבל את המפתח: " + e.getMessage()); }
            return new JSONObject().put("id", id).put("state", "connected");
        }
        JSONObject r = begin(id); r.put("id", id); return r;
    }
    public void removeCustom(String id) { JSONObject c = customs(); c.remove(id); store.put("mcp_custom", c.toString()); disconnect(id); }

    // ---------- HTTP ----------
    static String enc(String s) { try { return URLEncoder.encode(s, "UTF-8"); } catch (Exception e) { return s; } }
    static String b64url(byte[] b) { return Base64.encodeToString(b, Base64.URL_SAFE | Base64.NO_PADDING | Base64.NO_WRAP); }
    static String rnd(int n) { byte[] b = new byte[n]; new SecureRandom().nextBytes(b); return b64url(b); }

    static URL https(String u) throws Exception {
        URL url = new URL(u); String h = url.getHost().toLowerCase(Locale.ROOT);
        if (!"https".equals(url.getProtocol()) || h.equals("localhost") || h.endsWith(".local") || h.endsWith(".internal") || h.matches("[0-9.]+|\\[.*\\]") || url.getUserInfo() != null) throw new Exception("כתובת לא מורשית");
        for (InetAddress a : InetAddress.getAllByName(h)) if (a.isLoopbackAddress() || a.isSiteLocalAddress() || a.isLinkLocalAddress() || a.isAnyLocalAddress()) throw new Exception("כתובת פנימית נחסמה");
        return url;
    }

    static class Resp { int code; String type = ""; String body = ""; Map<String, String> headers = new HashMap<>(); }

    static Resp http(String method, String url, Map<String, String> headers, String body) throws Exception {
        HttpURLConnection c = (HttpURLConnection) https(url).openConnection(); c.setInstanceFollowRedirects(false);
        c.setRequestMethod(method); c.setConnectTimeout(20000); c.setReadTimeout(120000);
        if (headers != null) for (Map.Entry<String, String> e : headers.entrySet()) c.setRequestProperty(e.getKey(), e.getValue());
        if (body != null) { c.setDoOutput(true); try (OutputStream o = c.getOutputStream()) { o.write(body.getBytes(StandardCharsets.UTF_8)); } }
        Resp r = new Resp(); r.code = c.getResponseCode(); r.type = c.getContentType() == null ? "" : c.getContentType();
        for (Map.Entry<String, java.util.List<String>> e : c.getHeaderFields().entrySet()) if (e.getKey() != null && !e.getValue().isEmpty()) r.headers.put(e.getKey().toLowerCase(Locale.ROOT), e.getValue().get(0));
        InputStream in = r.code >= 400 ? c.getErrorStream() : c.getInputStream();
        if (in != null) {
            if (r.type.contains("text/event-stream")) r.body = sse(in);
            else { ByteArrayOutputStream b = new ByteArrayOutputStream(); byte[] buf = new byte[16384]; int n; while ((n = in.read(buf)) > 0 && b.size() < 8_000_000) b.write(buf, 0, n); r.body = b.toString("UTF-8"); }
        }
        c.disconnect(); return r;
    }

    /** First JSON-RPC response inside an SSE stream (Streamable HTTP may answer a POST with a short stream). */
    static String sse(InputStream in) throws Exception {
        BufferedReader rd = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8)); StringBuilder data = new StringBuilder(); String line;
        while ((line = rd.readLine()) != null) {
            if (line.startsWith("data:")) data.append(line.substring(5).trim());
            else if (line.isEmpty() && data.length() > 0) {
                String d = data.toString(); data.setLength(0);
                try { JSONObject j = new JSONObject(d); if (j.has("result") || j.has("error")) return d; } catch (Exception ignored) {}
            }
        }
        return data.toString();
    }

    static JSONObject json(String s) throws Exception { return new JSONObject(s); }

    // ---------- OAuth (MCP authorization) ----------
    /** Starts sign-in for an official server; opens the provider's page. Finishes in the background. */
    public JSONObject begin(final String id) throws Exception {
        final String server = serverFor(id); if (server == null) throw new Exception("לשירות הזה אין שרת MCP רשמי שאפשר להתחבר אליו מהטלפון");
        https(server);
        // 1. protected resource metadata: from the 401 challenge, else the well-known path
        Resp probe = http("POST", server, rpcHeaders(null, null), init(1).toString());
        String prm = null; String wa = probe.headers.get("www-authenticate");
        if (wa != null) { Matcher m = Pattern.compile("resource_metadata=\"([^\"]+)\"").matcher(wa); if (m.find()) prm = m.group(1); }
        URL su = new URL(server);
        if (probe.code < 400) {   // an open server: no sign-in needed
            JSONObject st = state(id); st.put("url", server).put("access", "none"); save(id, st); return new JSONObject().put("state", "connected");
        }
        JSONObject meta = null;
        for (String u : new String[]{prm, su.getProtocol() + "://" + su.getAuthority() + "/.well-known/oauth-protected-resource" + su.getPath(), su.getProtocol() + "://" + su.getAuthority() + "/.well-known/oauth-protected-resource"}) {
            if (u == null) continue; try { Resp r = http("GET", u, null, null); if (r.code == 200) { meta = json(r.body); break; } } catch (Exception ignored) {}
        }
        String issuer = meta != null && meta.optJSONArray("authorization_servers") != null ? meta.getJSONArray("authorization_servers").getString(0) : su.getProtocol() + "://" + su.getAuthority();
        String scope = meta != null && meta.optJSONArray("scopes_supported") != null ? join(meta.getJSONArray("scopes_supported")) : null;
        // 2. authorization server metadata
        URL iu = new URL(issuer); JSONObject as = null; String ip = iu.getPath().equals("/") ? "" : iu.getPath();
        for (String u : new String[]{iu.getProtocol() + "://" + iu.getAuthority() + "/.well-known/oauth-authorization-server" + ip, iu.getProtocol() + "://" + iu.getAuthority() + "/.well-known/openid-configuration" + ip, issuer.replaceAll("/$", "") + "/.well-known/openid-configuration"}) {
            try { Resp r = http("GET", u, null, null); if (r.code == 200) { as = json(r.body); break; } } catch (Exception ignored) {}
        }
        if (as == null) throw new Exception("השרת לא פרסם פרטי התחברות (OAuth)");
        // 3. loopback redirect + dynamic client registration
        final ServerSocket ss = new ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"));
        final String redirect = "http://127.0.0.1:" + ss.getLocalPort() + "/callback";
        String reg = as.optString("registration_endpoint", "");
        if (reg.isEmpty()) { ss.close(); throw new Exception("השרת לא מאפשר רישום אפליקציה אוטומטי — חברו אותו דרך המנוע"); }
        JSONObject regBody = new JSONObject().put("client_name", "Majestic View").put("redirect_uris", new JSONArray().put(redirect))
            .put("grant_types", new JSONArray().put("authorization_code").put("refresh_token")).put("response_types", new JSONArray().put("code")).put("token_endpoint_auth_method", "none");
        Map<String, String> jh = new HashMap<>(); jh.put("Content-Type", "application/json"); jh.put("Accept", "application/json");
        Resp rr = http("POST", reg, jh, regBody.toString());
        if (rr.code >= 300) { ss.close(); throw new Exception("רישום האפליקציה בשירות נדחה (" + rr.code + ")"); }
        final String clientId = json(rr.body).getString("client_id");
        // 4. PKCE + authorization URL
        final String verifier = rnd(48), state = rnd(24);
        String challenge = b64url(MessageDigest.getInstance("SHA-256").digest(verifier.getBytes(StandardCharsets.US_ASCII)));
        String auth = as.getString("authorization_endpoint") + (as.getString("authorization_endpoint").contains("?") ? "&" : "?") + "response_type=code&client_id=" + enc(clientId)
            + "&redirect_uri=" + enc(redirect) + "&code_challenge=" + enc(challenge) + "&code_challenge_method=S256&state=" + enc(state) + "&resource=" + enc(server) + (scope != null ? "&scope=" + enc(scope) : "");
        https(as.getString("authorization_endpoint"));
        final String tokenEp = as.getString("token_endpoint");
        pending.put(id, new JSONObject().put("t", System.currentTimeMillis()));
        new Thread(() -> {
            try {
                ss.setSoTimeout(600000);
                String code = null;
                while (code == null) {
                    try (Socket s = ss.accept()) {
                        BufferedReader rd = new BufferedReader(new InputStreamReader(s.getInputStream(), StandardCharsets.UTF_8)); String first = rd.readLine();
                        Map<String, String> q = query(first == null ? "" : first.split(" ").length > 1 ? first.split(" ")[1] : "");
                        boolean good = state.equals(q.get("state")) && q.get("code") != null;
                        String msg = good ? "✅ החיבור התקבל. חזרו לאפליקציה Majestic View." : "❌ " + (q.get("error") != null ? q.get("error") : "בקשה לא מוכרת");
                        byte[] html = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><body style='font:18px sans-serif;background:#08081a;color:#fff;display:grid;place-items:center;height:90vh'><p dir=rtl>" + msg + "</p>").getBytes(StandardCharsets.UTF_8);
                        OutputStream o = s.getOutputStream(); o.write(("HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: " + html.length + "\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.US_ASCII)); o.write(html); o.flush();
                        if (good) code = q.get("code"); else if (q.get("error") != null) throw new Exception(q.get("error"));
                    }
                }
                Map<String, String> fh = new HashMap<>(); fh.put("Content-Type", "application/x-www-form-urlencoded"); fh.put("Accept", "application/json");
                Resp tr = http("POST", tokenEp, fh, "grant_type=authorization_code&code=" + enc(code) + "&redirect_uri=" + enc(redirect) + "&client_id=" + enc(clientId) + "&code_verifier=" + enc(verifier) + "&resource=" + enc(server));
                if (tr.code >= 300) throw new Exception("החלפת הקוד באסימון נכשלה (" + tr.code + ")");
                JSONObject tok = json(tr.body); JSONObject st = state(id);
                st.put("url", server).put("client_id", clientId).put("token_endpoint", tokenEp).put("access", tok.getString("access_token")).put("refresh", tok.optString("refresh_token", ""))
                  .put("expires", System.currentTimeMillis() + tok.optLong("expires_in", 3600) * 1000).remove("error");
                save(id, st);
                try { JSONArray tools = listTools(id); JSONObject s2 = state(id); s2.put("tools", names(tools)); s2.put("tool", chooseTool(tools, "video")); save(id, s2); } catch (Exception ignored) {}
            } catch (Exception e) {
                try { JSONObject st = state(id); st.put("error", String.valueOf(e.getMessage())); save(id, st); } catch (Exception ignored) {}
            } finally { pending.remove(id); try { ss.close(); } catch (Exception ignored) {} }
        }).start();
        opener.open(auth);
        return new JSONObject().put("state", "waiting_signin");
    }

    static Map<String, String> query(String path) {
        Map<String, String> m = new HashMap<>(); int i = path.indexOf('?'); if (i < 0) return m;
        for (String kv : path.substring(i + 1).split("&")) { int j = kv.indexOf('='); try { if (j > 0) m.put(URLDecoder.decode(kv.substring(0, j), "UTF-8"), URLDecoder.decode(kv.substring(j + 1), "UTF-8")); } catch (Exception ignored) {} }
        return m;
    }
    static String join(JSONArray a) throws Exception { StringBuilder b = new StringBuilder(); for (int i = 0; i < a.length(); i++) { if (i > 0) b.append(' '); b.append(a.getString(i)); } return b.toString(); }
    static JSONArray names(JSONArray tools) throws Exception { JSONArray n = new JSONArray(); for (int i = 0; i < tools.length(); i++) n.put(tools.getJSONObject(i).getString("name")); return n; }

    String token(String id) throws Exception {
        JSONObject st = state(id); if (!st.has("access")) throw new Exception("השירות לא מחובר");
        if ("none".equals(st.getString("access"))) return null;
        if (System.currentTimeMillis() > st.optLong("expires", 0) - 60000 && !st.optString("refresh", "").isEmpty()) {
            Map<String, String> fh = new HashMap<>(); fh.put("Content-Type", "application/x-www-form-urlencoded"); fh.put("Accept", "application/json");
            Resp tr = http("POST", st.getString("token_endpoint"), fh, "grant_type=refresh_token&refresh_token=" + enc(st.getString("refresh")) + "&client_id=" + enc(st.getString("client_id")) + "&resource=" + enc(st.getString("url")));
            if (tr.code < 300) { JSONObject t = json(tr.body); st.put("access", t.getString("access_token")).put("expires", System.currentTimeMillis() + t.optLong("expires_in", 3600) * 1000); if (t.has("refresh_token")) st.put("refresh", t.getString("refresh_token")); save(id, st); }
            else throw new Exception("פג תוקף ההתחברות — התחברו שוב לשירות");
        }
        return st.getString("access");
    }

    // ---------- MCP JSON-RPC over Streamable HTTP ----------
    static Map<String, String> rpcHeaders(String tok, String session) {
        Map<String, String> h = new HashMap<>(); h.put("Content-Type", "application/json"); h.put("Accept", "application/json, text/event-stream");
        if (tok != null) h.put("Authorization", "Bearer " + tok); if (session != null) { h.put("Mcp-Session-Id", session); h.put("MCP-Protocol-Version", PROTO); }
        return h;
    }
    static JSONObject init(int id) throws Exception {
        return new JSONObject().put("jsonrpc", "2.0").put("id", id).put("method", "initialize").put("params", new JSONObject().put("protocolVersion", PROTO)
            .put("capabilities", new JSONObject()).put("clientInfo", new JSONObject().put("name", "majestic-view-phone").put("version", "18")));
    }

    class Session {
        final String url, tok; String sid; int n = 2;
        Session(String id) throws Exception {
            url = state(id).getString("url"); tok = token(id);
            Resp r = http("POST", url, rpcHeaders(tok, null), init(1).toString());
            if (r.code == 401) throw new Exception("השירות ביקש להתחבר מחדש");
            if (r.code >= 300) throw new Exception("השרת החזיר " + r.code);
            sid = r.headers.get("mcp-session-id");
            http("POST", url, rpcHeaders(tok, sid), new JSONObject().put("jsonrpc", "2.0").put("method", "notifications/initialized").toString());
        }
        JSONObject call(String method, JSONObject params) throws Exception {
            Resp r = http("POST", url, rpcHeaders(tok, sid), new JSONObject().put("jsonrpc", "2.0").put("id", n++).put("method", method).put("params", params).toString());
            if (r.code >= 300) throw new Exception("השרת החזיר " + r.code);
            JSONObject j = json(r.body); if (j.has("error")) throw new Exception(j.getJSONObject("error").optString("message", "שגיאת MCP"));
            return j.getJSONObject("result");
        }
    }

    public JSONArray listTools(String id) throws Exception { return new Session(id).call("tools/list", new JSONObject()).getJSONArray("tools"); }

    public void setTool(String id, String tool) throws Exception { JSONObject st = state(id); st.put("tool", tool); save(id, st); }

    static String chooseTool(JSONArray tools, String kind) throws Exception {
        String[] words = kind.equals("music") ? new String[]{"music", "song", "track", "audio", "compose"} : kind.equals("image") ? new String[]{"image", "picture", "photo"} : new String[]{"video", "clip", "animate", "motion", "movie"};
        String best = null; int score = 0;
        for (int i = 0; i < tools.length(); i++) {
            JSONObject t = tools.getJSONObject(i); String nm = t.getString("name").toLowerCase(Locale.ROOT); String d = (nm + " " + t.optString("description", "")).toLowerCase(Locale.ROOT); int sc = 0;
            for (String w : words) { if (nm.contains(w)) sc += 3; if (d.contains(w)) sc += 1; }
            for (String w : new String[]{"generate", "create", "make", "text_to", "render"}) if (nm.contains(w)) { sc += 2; break; }
            for (String w : new String[]{"list", "status", "get_", "query", "search", "delete", "cancel", "account", "credit", "balance", "upload", "history", "download"}) if (nm.contains(w)) { sc -= 4; break; }
            if (sc > score) { score = sc; best = t.getString("name"); }
        }
        return best;
    }

    static JSONObject fill(JSONObject schema, String prompt, double seconds, String ratio) throws Exception {
        JSONObject a = new JSONObject(); JSONObject props = schema == null ? new JSONObject() : schema.optJSONObject("properties"); if (props == null) props = new JSONObject();
        Iterator<String> it = props.keys();
        while (it.hasNext()) {
            String k = it.next(); String kl = k.toLowerCase(Locale.ROOT); JSONObject v = props.optJSONObject(k); if (v == null) v = new JSONObject(); String type = v.optString("type", ""); JSONArray en = v.optJSONArray("enum");
            if (kl.equals("prompt") || kl.equals("text") || kl.equals("description") || kl.equals("input") || kl.endsWith("prompt")) a.put(k, prompt);
            else if (kl.contains("duration") || kl.equals("seconds") || kl.equals("length")) {
                if (en != null) { Object best = en.get(0); double bd = 1e9; for (int i = 0; i < en.length(); i++) { double x; try { x = Double.parseDouble(String.valueOf(en.get(i)).replaceAll("[^\\d.]", "")); } catch (Exception e) { continue; } if (Math.abs(x - seconds) < bd) { bd = Math.abs(x - seconds); best = en.get(i); } } a.put(k, best); }
                else if (type.equals("string")) a.put(k, String.valueOf(Math.round(seconds))); else if (type.equals("integer")) a.put(k, Math.round(seconds)); else a.put(k, seconds);
            } else if (kl.contains("aspect") || kl.equals("ratio")) {
                if (en == null) a.put(k, ratio); else { Object pick = en.get(0); for (int i = 0; i < en.length(); i++) if (String.valueOf(en.get(i)).replace('/', ':').equals(ratio)) pick = en.get(i); a.put(k, pick); }
            }
        }
        JSONArray req = schema == null ? null : schema.optJSONArray("required");
        if (req != null) for (int i = 0; i < req.length(); i++) { String k = req.getString(i); JSONObject v = props.optJSONObject(k); if (!a.has(k) && (v == null || !v.has("default"))) throw new Exception("הכלי דורש שדה שהסוכן לא יודע למלא: " + k); }
        return a;
    }

    static String mediaUrl(String s) { Matcher m = MEDIA.matcher(s.replace("\\/", "/")); if (m.find()) return m.group(); Matcher u = Pattern.compile("https://[^\\s\"'<>\\\\]+").matcher(s.replace("\\/", "/")); while (u.find()) if (u.group().matches("(?i).*(output|result|download|video|media|cdn|file).*")) return u.group(); return null; }
    static String jobId(String s) {
        for (String k : ID_KEYS) { Matcher m = Pattern.compile("\\\\?\"" + k + "\\\\?\"\\s*:\\s*\\\\?\"?([A-Za-z0-9_-]{4,})").matcher(s); if (m.find()) return m.group(1); }
        return null;
    }

    /** One generation through an MCP server; the clip is saved in the app cache. Returns {name, mime}. */
    public JSONObject generate(String id, String kind, String prompt, double seconds, String ratio) throws Exception {
        Session s = new Session(id); JSONArray tools = s.call("tools/list", new JSONObject()).getJSONArray("tools");
        String name = state(id).optString("tool", ""); JSONObject tool = null;
        for (int i = 0; i < tools.length(); i++) if (tools.getJSONObject(i).getString("name").equals(name)) tool = tools.getJSONObject(i);
        if (tool == null) { name = chooseTool(tools, kind); for (int i = 0; i < tools.length(); i++) if (tools.getJSONObject(i).getString("name").equals(name)) tool = tools.getJSONObject(i); }
        if (tool == null) throw new Exception("לא נמצא בשרת כלי יצירה מתאים");
        JSONObject res = s.call("tools/call", new JSONObject().put("name", name).put("arguments", fill(tool.optJSONObject("inputSchema"), prompt, seconds, ratio)));
        if (res.optBoolean("isError")) throw new Exception("השירות החזיר שגיאה: " + res.optJSONArray("content"));
        String body = res.toString(), url = mediaUrl(body);
        if (url == null) {
            String job = jobId(body); String poll = null; JSONObject pt = null;
            for (int i = 0; i < tools.length() && job != null; i++) { String n = tools.getJSONObject(i).getString("name").toLowerCase(Locale.ROOT); if (n.matches(".*(status|query|result|retrieve|check|get_generation|get_task|get_prediction|fetch).*")) { poll = tools.getJSONObject(i).getString("name"); pt = tools.getJSONObject(i); break; } }
            if (job == null || poll == null) throw new Exception("השירות לא החזיר קישור למדיה");
            String key = "id"; JSONObject props = pt.optJSONObject("inputSchema") == null ? null : pt.getJSONObject("inputSchema").optJSONObject("properties");
            if (props != null) { Iterator<String> it = props.keys(); while (it.hasNext()) { String k = it.next(); if (k.toLowerCase(Locale.ROOT).contains("id")) { key = k; break; } } }
            long end = System.currentTimeMillis() + 25 * 60_000L;
            while (url == null && System.currentTimeMillis() < end) {
                Thread.sleep(6000); String r2 = s.call("tools/call", new JSONObject().put("name", poll).put("arguments", new JSONObject().put(key, job))).toString();
                url = mediaUrl(r2); if (url == null && r2.toLowerCase(Locale.ROOT).matches(".*\\\\?\"(failed|error|canceled|cancelled)\\\\?\".*")) throw new Exception("היצירה נכשלה אצל השירות");
            }
            if (url == null) throw new Exception("לא התקבלה תוצאה בזמן");
        }
        return save(url, id);
    }

    /** Download a public https media file into the app cache (served to the page as https://mv-clips.invalid/<name>). */
    public JSONObject save(String url, String prefix) throws Exception {
        HttpURLConnection c = null; String type = ""; int hops = 0;
        while (true) {
            c = (HttpURLConnection) https(url).openConnection(); c.setInstanceFollowRedirects(false); c.setConnectTimeout(20000); c.setReadTimeout(300000);
            c.setRequestProperty("User-Agent", "MajesticView/17 (Android video app)");
            int code = c.getResponseCode();
            if (code >= 300 && code < 400 && c.getHeaderField("Location") != null && hops++ < 4) { url = new URL(new URL(url), c.getHeaderField("Location")).toString(); c.disconnect(); continue; }
            if (code >= 400) throw new Exception(code == 429 ? "האתר מגביל כרגע הורדות — נסו שוב בעוד דקה" : "האתר החזיר שגיאה " + code);
            type = c.getContentType() == null ? "" : c.getContentType().toLowerCase(Locale.ROOT); break;
        }
        Matcher ext = Pattern.compile("\\.(mp4|mov|webm|m4v|3gp|mkv|mp3|wav|m4a|aac|ogg|opus|flac|png|jpe?g|webp|gif)(\\?|$)", Pattern.CASE_INSENSITIVE).matcher(url);
        String e = ext.find() ? ext.group(1).toLowerCase(Locale.ROOT) : type.contains("mp4") ? "mp4" : type.contains("webm") ? "webm" : type.contains("mpeg") ? "mp3" : type.contains("png") ? "png" : type.contains("jpeg") ? "jpg" : type.contains("webp") ? "webp" : type.contains("gif") ? "gif" : type.contains("ogg") ? "ogg" : type.contains("wav") ? "wav" : "";
        if (e.isEmpty() || type.startsWith("text/")) throw new Exception("הקישור לא מוביל לקובץ תמונה / וידאו / שמע");
        if (e.equals("jpeg")) e = "jpg";
        String file = prefix + "-" + rnd(6).replaceAll("[^A-Za-z0-9]", "") + "." + e;
        File dir = new File(cache, "clips"); dir.mkdirs(); File out = new File(dir, file);
        long total = 0; try (InputStream in = c.getInputStream(); FileOutputStream o = new FileOutputStream(out)) { byte[] buf = new byte[65536]; int n; while ((n = in.read(buf)) > 0) { total += n; if (total > 400_000_000L) throw new Exception("קובץ גדול מדי"); o.write(buf, 0, n); } }
        catch (Exception x) { out.delete(); throw x; } finally { c.disconnect(); }
        String kind = e.matches("mp3|wav|m4a|aac|ogg|opus|flac") ? "audio" : e.matches("png|jpg|webp|gif") ? "image" : "video";
        return new JSONObject().put("name", file).put("kind", kind).put("mime", kind + "/" + (e.equals("mp3") ? "mpeg" : e.equals("jpg") ? "jpeg" : e.equals("mov") ? "quicktime" : e)).put("bytes", total);
    }
}
