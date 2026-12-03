package com.majesticview.studio;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.*;
import java.math.BigInteger;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.security.spec.RSAPublicKeySpec;
import java.util.*;

/**
 * Sign in with ChatGPT (ChatGPT plan usage for open-source / locally hosted apps), per
 * developers.openai.com/siwc/token-sharing-open-source — implemented natively for the phone.
 *
 * Flow: stable host id (urn:uuid) → system browser opens auth.openai.com/api/accounts/authorize with
 * client_id=dynamic_agent_client (first time) or the saved issued client_id → the browser returns to this
 * app's loopback listener http://127.0.0.1:PORT/auth/callback → code exchange (PKCE, no secret) → ID token
 * RS256 signature checked against OpenAI's JWKS (iss, aud = issued client_id, exp, nonce) → plan usage only
 * when chatgpt.tokens.use.direct is granted → tokens kept in the encrypted Store (never given to the WebView).
 * Inference: POST /v1/responses with store:false, stream:true; success only on response.completed; no retry.
 *
 * Pure Java (org.json is part of Android) so it can be unit-tested on a desktop JVM; endpoints overridable for tests.
 */
public class SiwcCore {
    public interface Store { String get(String k); void put(String k, String v); void remove(String k); }
    public interface Delta { void on(String text); }

    public static String AUTHORIZE = "https://auth.openai.com/api/accounts/authorize";
    public static String TOKEN = "https://auth.openai.com/api/accounts/oauth/token";
    public static String DISCOVERY = "https://auth.openai.com/.well-known/openid-configuration";
    public static String ISSUER = "https://auth.openai.com";
    public static String API = "https://api.openai.com/v1";
    public static final String RESOURCE = "https://api.openai.com/v1";
    public static final String SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct";
    public static final String PLAN_SCOPE = "chatgpt.tokens.use.direct";
    public static final String APP_NAME = "Majestic View";

    private final Store store;
    private final SecureRandom rnd = new SecureRandom();
    private ServerSocket server;
    private volatile String pendingState, pendingNonce, pendingVerifier, pendingRedirect, pendingClient, pendingPrevSub;
    public volatile String lastResult = "";

    public SiwcCore(Store store) { this.store = store; }

    // ---------------- helpers ----------------
    static String b64url(byte[] b) { return Base64.getUrlEncoder().withoutPadding().encodeToString(b); }
    String random(int n) { byte[] b = new byte[n]; rnd.nextBytes(b); return b64url(b); }
    static String enc(String s) { try { return URLEncoder.encode(s, "UTF-8"); } catch (UnsupportedEncodingException e) { throw new RuntimeException(e); } }

    public String hostId() {
        String h = store.get("host_id");
        if (h == null || !h.startsWith("urn:uuid:")) { h = "urn:uuid:" + UUID.randomUUID(); store.put("host_id", h); }
        return h;
    }

    public JSONObject account() {
        try { String s = store.get("account"); return s == null ? null : new JSONObject(s); } catch (Exception e) { return null; }
    }

    public JSONObject status() throws Exception {
        JSONObject a = account(); JSONObject o = new JSONObject();
        boolean signed = a != null && a.has("access_token");
        o.put("signed_in", signed);
        o.put("plan_enabled", a != null && a.optString("scope").contains(PLAN_SCOPE));
        o.put("email", a == null ? JSONObject.NULL : a.optString("email"));
        o.put("model", store.get("model") == null ? JSONObject.NULL : store.get("model"));
        o.put("pending", pendingState != null);
        o.put("last", lastResult);
        return o;  // never includes tokens
    }

    // ---------------- authorize ----------------
    /** Starts the loopback listener and returns the authorization URL to open in the system browser. */
    public synchronized String start() throws Exception {
        stopServer();
        server = new ServerSocket();
        server.setReuseAddress(true);
        try { server.bind(new InetSocketAddress(InetAddress.getByName("127.0.0.1"), 1455)); }
        catch (IOException busy) { server = new ServerSocket(0, 1, InetAddress.getByName("127.0.0.1")); }
        int port = server.getLocalPort();
        pendingRedirect = "http://127.0.0.1:" + port + "/auth/callback";
        pendingState = random(32); pendingNonce = random(32); pendingVerifier = random(48);
        String challenge = b64url(MessageDigest.getInstance("SHA-256").digest(pendingVerifier.getBytes(StandardCharsets.US_ASCII)));
        JSONObject prev = account();
        pendingClient = prev != null ? prev.optString("client_id", null) : null;
        pendingPrevSub = prev != null ? prev.optString("subject", null) : null;
        StringBuilder u = new StringBuilder(AUTHORIZE).append("?response_type=code")
            .append("&redirect_uri=").append(enc(pendingRedirect)).append("&scope=").append(enc(SCOPES)).append("&resource=").append(enc(RESOURCE))
            .append("&state=").append(enc(pendingState)).append("&nonce=").append(enc(pendingNonce))
            .append("&code_challenge_method=S256&code_challenge=").append(enc(challenge)).append("&ext_agent_host_id=").append(enc(hostId()));
        if (pendingClient != null) {
            u.append("&client_id=").append(enc(pendingClient));
            if (prev.has("id_token")) u.append("&id_token_hint=").append(enc(prev.getString("id_token")));
            if (!prev.optString("email").isEmpty()) u.append("&login_hint=").append(enc(prev.getString("email")));
        } else {
            u.append("&client_id=dynamic_agent_client&agent_name_hint=").append(enc(APP_NAME));
        }
        final ServerSocket s = server;
        Thread t = new Thread(() -> listen(s), "siwc-callback"); t.setDaemon(true); t.start();
        lastResult = "";
        return u.toString();
    }

    private void listen(ServerSocket s) {
        try {
            s.setSoTimeout(15 * 60 * 1000);
            while (!s.isClosed()) {
                try (Socket c = s.accept()) {
                    BufferedReader in = new BufferedReader(new InputStreamReader(c.getInputStream(), StandardCharsets.UTF_8));
                    String line = in.readLine(); if (line == null) continue;
                    String[] parts = line.split(" ");
                    String path = parts.length > 1 ? parts[1] : "/";
                    if (!path.startsWith("/auth/callback")) { reply(c, 404, "Not found"); continue; }
                    Map<String, String> q = new HashMap<>();
                    int i = path.indexOf('?');
                    if (i >= 0) for (String kv : path.substring(i + 1).split("&")) { int e = kv.indexOf('='); if (e > 0) q.put(URLDecoder.decode(kv.substring(0, e), "UTF-8"), URLDecoder.decode(kv.substring(e + 1), "UTF-8")); }
                    String msg; boolean ok;
                    try { msg = complete(q); ok = true; } catch (Exception ex) { msg = String.valueOf(ex.getMessage()); ok = false; }
                    lastResult = (ok ? "ok:" : "error:") + msg;
                    reply(c, 200, "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><body dir=rtl style='font-family:sans-serif;background:#0b0b1a;color:#fff;text-align:center;padding:40px'><h2>"
                        + (ok ? "✓ התחברתם ל-ChatGPT" : "ההתחברות לא הושלמה") + "</h2><p>" + esc(msg) + "</p><p>חזרו לאפליקציית Majestic View.</p></body>");
                    break;
                }
            }
        } catch (IOException ignored) {
        } finally { try { s.close(); } catch (IOException ignored) {} }
    }

    private static String esc(String s) { return s == null ? "" : s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"); }
    private static void reply(Socket c, int code, String html) throws IOException {
        byte[] b = html.getBytes(StandardCharsets.UTF_8);
        OutputStream o = c.getOutputStream();
        o.write(("HTTP/1.1 " + code + " OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: " + b.length + "\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
        o.write(b); o.flush();
    }

    public synchronized void stopServer() { if (server != null) { try { server.close(); } catch (IOException ignored) {} server = null; } }

    /** Handles the callback query: state, error, issued client id, code exchange, ID-token and scope validation, storage. */
    public synchronized String complete(Map<String, String> q) throws Exception {
        if (pendingState == null || !pendingState.equals(q.get("state"))) throw new Exception("state לא תואם");
        String nonce = pendingNonce, verifier = pendingVerifier, redirect = pendingRedirect, savedClient = pendingClient, prevSub = pendingPrevSub;
        pendingState = null;
        if (q.containsKey("error")) throw new Exception("access_denied".equals(q.get("error")) ? "ההרשאה נדחתה" : "שגיאת OAuth: " + q.get("error"));
        String client = savedClient != null ? savedClient : q.get("client_id");
        if (savedClient != null && q.get("client_id") != null && !savedClient.equals(q.get("client_id"))) throw new Exception("client_id שונה — נדחה");
        if (client == null || client.equals("dynamic_agent_client")) throw new Exception("הרישום לא הושלם");
        if (q.get("code") == null) throw new Exception("לא התקבל קוד");
        JSONObject tok = postForm(TOKEN, "grant_type=authorization_code&client_id=" + enc(client) + "&code=" + enc(q.get("code")) + "&code_verifier=" + enc(verifier)
            + "&redirect_uri=" + enc(redirect) + "&resource=" + enc(RESOURCE));
        JSONObject claims = verifyIdToken(tok.getString("id_token"), client, nonce);
        if (prevSub != null && !prevSub.equals(claims.getString("sub"))) throw new Exception("התחבר חשבון אחר — לא הוחלף");
        JSONObject a = new JSONObject();
        a.put("issuer", ISSUER); a.put("client_id", client); a.put("subject", claims.getString("sub")); a.put("email", claims.optString("email"));
        a.put("ext_agent_host_id", hostId()); a.put("id_token", tok.getString("id_token")); a.put("access_token", tok.getString("access_token"));
        a.put("refresh_token", tok.optString("refresh_token", "")); a.put("expires_in", tok.optLong("expires_in", 3600)); a.put("saved_at", System.currentTimeMillis() / 1000);
        a.put("scope", tok.optString("scope", q.getOrDefault("scope", "")));
        store.put("account", a.toString());
        stopServer();
        return a.getString("scope").contains(PLAN_SCOPE) ? "שימוש במנוי ChatGPT אושר" : "התחברתם, אבל שימוש במנוי לא אושר";
    }

    // ---------------- JWT ----------------
    JSONObject verifyIdToken(String jwt, String audience, String nonce) throws Exception {
        String[] p = jwt.split("\\.");
        if (p.length != 3) throw new Exception("ID token לא תקין");
        JSONObject header = new JSONObject(new String(Base64.getUrlDecoder().decode(p[0]), StandardCharsets.UTF_8));
        JSONObject claims = new JSONObject(new String(Base64.getUrlDecoder().decode(p[1]), StandardCharsets.UTF_8));
        if (!"RS256".equals(header.optString("alg"))) throw new Exception("אלגוריתם לא נתמך");
        String jwksUri = getJson(DISCOVERY, null).getString("jwks_uri");
        JSONArray keys = getJson(jwksUri, null).getJSONArray("keys");
        PublicKey key = null;
        for (int i = 0; i < keys.length(); i++) {
            JSONObject k = keys.getJSONObject(i);
            if (k.optString("kid").equals(header.optString("kid")) && "RSA".equals(k.optString("kty"))) {
                BigInteger n = new BigInteger(1, Base64.getUrlDecoder().decode(k.getString("n"))), e = new BigInteger(1, Base64.getUrlDecoder().decode(k.getString("e")));
                key = KeyFactory.getInstance("RSA").generatePublic(new RSAPublicKeySpec(n, e));
            }
        }
        if (key == null) throw new Exception("מפתח חתימה לא נמצא");
        Signature sig = Signature.getInstance("SHA256withRSA"); sig.initVerify(key);
        sig.update((p[0] + "." + p[1]).getBytes(StandardCharsets.US_ASCII));
        if (!sig.verify(Base64.getUrlDecoder().decode(p[2]))) throw new Exception("חתימת ID token שגויה");
        long now = System.currentTimeMillis() / 1000;
        if (!ISSUER.equals(claims.optString("iss"))) throw new Exception("issuer שגוי");
        Object aud = claims.opt("aud");
        boolean audOk = audience.equals(aud);
        if (aud instanceof JSONArray) for (int i = 0; i < ((JSONArray) aud).length(); i++) if (audience.equals(((JSONArray) aud).optString(i))) audOk = true;
        if (!audOk) throw new Exception("audience שגוי");
        if (claims.optLong("exp", 0) < now - 60) throw new Exception("ID token פג תוקף");
        if (!nonce.equals(claims.optString("nonce"))) throw new Exception("nonce שגוי");
        return claims;
    }

    // ---------------- tokens ----------------
    synchronized JSONObject token() throws Exception {
        JSONObject a = account();
        if (a == null || !a.has("access_token")) throw new Exception("לא מחוברים ל-ChatGPT");
        if (!a.optString("scope").contains(PLAN_SCOPE)) throw new Exception("שימוש במנוי לא אושר");
        if (System.currentTimeMillis() / 1000 > a.getLong("saved_at") + a.optLong("expires_in", 3600) - 120) a = refresh(a);
        return a;
    }

    synchronized JSONObject refresh(JSONObject a) throws Exception {
        JSONObject t = postForm(TOKEN, "grant_type=refresh_token&client_id=" + enc(a.getString("client_id")) + "&refresh_token=" + enc(a.getString("refresh_token")) + "&resource=" + enc(RESOURCE));
        a.put("access_token", t.getString("access_token"));
        if (t.has("refresh_token")) a.put("refresh_token", t.getString("refresh_token"));
        a.put("expires_in", t.optLong("expires_in", 3600)); a.put("saved_at", System.currentTimeMillis() / 1000);
        if (t.has("scope")) a.put("scope", t.getString("scope"));
        if (t.has("id_token")) a.put("id_token", t.getString("id_token"));
        store.put("account", a.toString()); return a;
    }

    public synchronized boolean signOut() {
        JSONObject a = account(); if (a == null) return false;
        boolean revoked = false;
        try {
            String ep = getJson(DISCOVERY, null).getString("revocation_endpoint");
            HttpURLConnection c = open(ep, "POST", null);
            c.setRequestProperty("Content-Type", "application/x-www-form-urlencoded");
            c.getOutputStream().write(("token=" + enc(a.optString("refresh_token")) + "&token_type_hint=refresh_token&client_id=" + enc(a.getString("client_id"))).getBytes(StandardCharsets.UTF_8));
            revoked = c.getResponseCode() == 200;
        } catch (Exception ignored) {}
        a.remove("access_token"); a.remove("refresh_token"); a.remove("id_token");   // keep client/account mapping + host id
        store.put("account", a.toString());
        return revoked;
    }

    // ---------------- models & inference ----------------
    public JSONArray models() throws Exception {
        JSONObject a = token(); JSONArray all = getJson(API + "/models", a.getString("access_token")).getJSONArray("models"), out = new JSONArray();
        for (int i = 0; i < all.length(); i++) {
            JSONObject m = all.getJSONObject(i);
            if ("list".equals(m.optString("visibility"))) out.put(new JSONObject().put("slug", m.getString("slug")).put("display_name", m.optString("display_name", m.getString("slug"))));
        }
        return out;
    }

    public void setModel(String slug) { store.put("model", slug); }

    public String respond(String instructions, String userText, Delta delta) throws Exception {
        JSONObject a = token(); String model = store.get("model");
        if (model == null) throw new Exception("בחרו מודל ChatGPT");
        JSONObject body = new JSONObject().put("model", model).put("instructions", instructions)
            .put("input", new JSONArray().put(new JSONObject().put("role", "user").put("content", userText))).put("store", false).put("stream", true);
        HttpURLConnection c = open(API + "/responses", "POST", a.getString("access_token"));
        c.setRequestProperty("Content-Type", "application/json"); c.setRequestProperty("Accept", "text/event-stream");
        c.setReadTimeout(10 * 60 * 1000);
        c.getOutputStream().write(body.toString().getBytes(StandardCharsets.UTF_8));
        int code = c.getResponseCode();
        if (code != 200) throw new Exception(errorText(c, code));
        StringBuilder text = new StringBuilder(); boolean done = false;
        try (BufferedReader r = new BufferedReader(new InputStreamReader(c.getInputStream(), StandardCharsets.UTF_8))) {
            String line;
            while ((line = r.readLine()) != null) {
                if (!line.startsWith("data:")) continue;
                String data = line.substring(5).trim(); if (data.equals("[DONE]")) break;
                JSONObject ev; try { ev = new JSONObject(data); } catch (Exception e) { continue; }
                String t = ev.optString("type");
                if (t.equals("response.output_text.delta")) { String d = ev.optString("delta"); text.append(d); if (delta != null) delta.on(d); }
                else if (t.equals("response.completed")) done = true;
                else if (t.equals("response.failed") || t.equals("response.incomplete") || t.equals("error")) {
                    JSONObject err = ev.has("response") ? ev.getJSONObject("response").optJSONObject("error") : ev.optJSONObject("error");
                    String ec = err != null ? err.optString("code", t) : t;
                    throw new Exception(heError(ec) + " [" + ec + "]");
                }
            }
        }
        if (!done) throw new Exception("הזרם הסתיים בלי response.completed");
        return text.toString();
    }

    static String heError(String code) {
        switch (code) {
            case "subscription_sharing_usage_limit_exceeded": return "הגעתם למגבלת השימוש של המנוי. בדקו ב-ChatGPT ← Settings ← Usage";
            case "subscription_sharing_user_not_eligible": return "שימוש במנוי לא זמין לחשבון הזה";
            case "subscription_sharing_usage_unavailable": case "subscription_sharing_user_unavailable": return "לא זמין כרגע, נסו שוב מאוחר יותר";
            case "subscription_sharing_invalid_user": return "לא ניתן לאמת את המנוי — התחברו מחדש";
            default: return "הבקשה נכשלה";
        }
    }

    // ---------------- HTTP ----------------
    static HttpURLConnection open(String url, String method, String bearer) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setRequestMethod(method); c.setConnectTimeout(20000); c.setReadTimeout(60000);
        if (bearer != null) c.setRequestProperty("Authorization", "Bearer " + bearer);
        if (method.equals("POST")) c.setDoOutput(true);
        return c;
    }
    static String read(InputStream in) throws IOException {
        if (in == null) return "";
        ByteArrayOutputStream b = new ByteArrayOutputStream(); byte[] buf = new byte[8192]; int n;
        while ((n = in.read(buf)) > 0) b.write(buf, 0, n);
        return b.toString("UTF-8");
    }
    static String errorText(HttpURLConnection c, int code) {
        try {
            JSONObject b = new JSONObject(read(c.getErrorStream()));
            JSONObject e = b.optJSONObject("error");
            if (e != null && e.has("code")) return heError(e.getString("code")) + " [" + e.getString("code") + "]";
            if (b.has("detail")) return code + ": " + b.getString("detail");
        } catch (Exception ignored) {}
        return "HTTP " + code;
    }
    static JSONObject getJson(String url, String bearer) throws Exception {
        HttpURLConnection c = open(url, "GET", bearer); int code = c.getResponseCode();
        if (code != 200) throw new Exception(errorText(c, code));
        return new JSONObject(read(c.getInputStream()));
    }
    static JSONObject postForm(String url, String form) throws Exception {
        HttpURLConnection c = open(url, "POST", null);
        c.setRequestProperty("Content-Type", "application/x-www-form-urlencoded");
        c.getOutputStream().write(form.getBytes(StandardCharsets.UTF_8));
        int code = c.getResponseCode();
        if (code != 200) { String b = read(c.getErrorStream()); throw new Exception(b.contains("invalid_grant") ? "הקוד פג — התחילו התחברות חדשה" : "שגיאת שרת ההרשאה " + code); }
        return new JSONObject(read(c.getInputStream()));
    }
}
