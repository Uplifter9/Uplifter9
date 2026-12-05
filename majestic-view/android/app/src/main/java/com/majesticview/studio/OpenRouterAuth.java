package com.majesticview.studio;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HashMap;
import java.util.Map;

/**
 * "Sign in with OpenRouter": OpenRouter's documented OAuth PKCE flow (openrouter.ai/docs, OAuth PKCE).
 *   1. open https://openrouter.ai/auth?callback_url=<loopback>&code_challenge=<S256>&code_challenge_method=S256
 *   2. the user signs in on OpenRouter's own page (Google / GitHub / e-mail there) and approves
 *   3. OpenRouter redirects to the loopback address with ?code=…
 *   4. POST https://openrouter.ai/api/v1/auth/keys {code, code_verifier, code_challenge_method} -> {key}
 * The key is a normal OpenRouter key owned by the user (they can see and revoke it in their OpenRouter settings).
 * It is stored only in the Keystore-backed store as key_openrouter; the page never sees it.
 * Through it the brain can be Claude, Gemini, Grok, Perplexity (sonar), GPT, DeepSeek… billed to the user's OpenRouter credit.
 */
public class OpenRouterAuth {
    final SiwcCore.Store store; final McpDirect.Opener opener;
    volatile String state = "idle", error = "";

    public OpenRouterAuth(SiwcCore.Store store, McpDirect.Opener opener) { this.store = store; this.opener = opener; }

    public JSONObject status() throws Exception { return new JSONObject().put("signed_in", store.get("key_openrouter") != null).put("state", state).put("error", error).put("model", store.get("model_openrouter") == null ? "" : store.get("model_openrouter")); }

    public void begin() throws Exception {
        final String verifier = McpDirect.rnd(48), nonce = McpDirect.rnd(12);
        final String challenge = McpDirect.b64url(MessageDigest.getInstance("SHA-256").digest(verifier.getBytes(StandardCharsets.US_ASCII)));
        final ServerSocket ss = new ServerSocket(0, 4, InetAddress.getByName("127.0.0.1"));
        final String cb = "http://localhost:" + ss.getLocalPort() + "/openrouter/" + nonce;
        state = "waiting"; error = "";
        new Thread(() -> {
            try {
                ss.setSoTimeout(600000); String code = null;
                while (code == null) {
                    try (Socket s = ss.accept()) {
                        BufferedReader rd = new BufferedReader(new InputStreamReader(s.getInputStream(), StandardCharsets.UTF_8)); String first = rd.readLine();
                        String path = first == null ? "" : first.split(" ").length > 1 ? first.split(" ")[1] : "";
                        Map<String, String> q = McpDirect.query(path);
                        boolean good = path.startsWith("/openrouter/" + nonce) && q.get("code") != null;
                        String msg = good ? "✅ OpenRouter מחובר. חזרו לאפליקציה Majestic View." : "❌ בקשה לא מוכרת";
                        byte[] html = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><body style='font:18px sans-serif;background:#08081a;color:#fff;display:grid;place-items:center;height:90vh'><p dir=rtl>" + msg + "</p>").getBytes(StandardCharsets.UTF_8);
                        OutputStream o = s.getOutputStream(); o.write(("HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: " + html.length + "\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.US_ASCII)); o.write(html); o.flush();
                        if (good) code = q.get("code");
                    }
                }
                Map<String, String> h = new HashMap<>(); h.put("Content-Type", "application/json"); h.put("Accept", "application/json");
                McpDirect.Resp r = McpDirect.http("POST", "https://openrouter.ai/api/v1/auth/keys", h,
                    new JSONObject().put("code", code).put("code_verifier", verifier).put("code_challenge_method", "S256").toString());
                if (r.code >= 300) throw new Exception("OpenRouter לא אישר את הקוד (" + r.code + ")");
                String key = new JSONObject(r.body).getString("key");
                store.put("key_openrouter", key); state = "done";
            } catch (Exception e) { state = "error"; error = String.valueOf(e.getMessage()); }
            finally { try { ss.close(); } catch (Exception ignored) {} }
        }).start();
        opener.open("https://openrouter.ai/auth?callback_url=" + McpDirect.enc(cb) + "&code_challenge=" + McpDirect.enc(challenge) + "&code_challenge_method=S256");
    }
}
