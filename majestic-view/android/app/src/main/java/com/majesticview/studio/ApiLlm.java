package com.majesticview.studio;

import com.anthropic.client.AnthropicClient;
import com.anthropic.client.okhttp.AnthropicOkHttpClient;
import com.anthropic.models.messages.Message;
import com.anthropic.models.messages.MessageCreateParams;

import org.json.JSONArray;
import org.json.JSONObject;

import java.net.HttpURLConnection;
import java.nio.charset.StandardCharsets;

/**
 * API-key model connectors for the phone. Keys live only in SecureStore; the WebView never sees them.
 * claude  — official Anthropic Java SDK (default model claude-opus-5-5).
 * openai / gemini / grok / openrouter — each provider's documented OpenAI-compatible chat-completions endpoint.
 * API usage is billed by the provider separately from consumer subscriptions; Gemini keys include a free tier.
 */
public class ApiLlm {
    public static final String[][] PROVIDERS = {
        {"claude", "Claude (Anthropic)", "claude-opus-5-5", ""},
        {"openai", "ChatGPT API (OpenAI)", "gpt-4.1-mini", "https://api.openai.com/v1/chat/completions"},
        {"gemini", "Gemini (Google)", "gemini-2.5-flash", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"},
        {"grok", "Grok (xAI)", "grok-4", "https://api.x.ai/v1/chat/completions"},
        {"openrouter", "OpenRouter", "anthropic/claude-sonnet-4.5", "https://openrouter.ai/api/v1/chat/completions"},
    };

    static String[] find(String id) { for (String[] p : PROVIDERS) if (p[0].equals(id)) return p; return null; }

    public static String complete(SiwcCore.Store store, String provider, String system, String user) throws Exception {
        String[] p = find(provider); if (p == null) throw new Exception("ספק לא מוכר");
        String key = store.get("key_" + provider); if (key == null) throw new Exception("לא נשמר מפתח ל-" + p[1]);
        String model = store.get("model_" + provider); if (model == null || model.isEmpty()) model = p[2];
        if (provider.equals("claude")) {
            AnthropicClient client = AnthropicOkHttpClient.builder().apiKey(key).build();
            MessageCreateParams params = MessageCreateParams.builder().model(model).maxTokens(16000L).system(system).addUserMessage(user).build();
            Message msg = client.messages().create(params);
            StringBuilder sb = new StringBuilder();
            msg.content().forEach(b -> b.text().ifPresent(t -> sb.append(t.text())));
            return sb.toString();
        }
        JSONObject body = new JSONObject().put("model", model).put("messages", new JSONArray()
            .put(new JSONObject().put("role", "system").put("content", system + "\nReturn only valid JSON."))
            .put(new JSONObject().put("role", "user").put("content", user)));
        HttpURLConnection c = SiwcCore.open(p[3], "POST", key);
        c.setRequestProperty("Content-Type", "application/json"); c.setReadTimeout(5 * 60 * 1000);
        c.getOutputStream().write(body.toString().getBytes(StandardCharsets.UTF_8));
        int code = c.getResponseCode();
        if (code != 200) { String eb = SiwcCore.read(c.getErrorStream()).replaceAll("\\s+", " "); throw new Exception(p[1] + ": HTTP " + code + " " + (eb.length() > 160 ? eb.substring(0, 160) : eb)); }
        return new JSONObject(SiwcCore.read(c.getInputStream())).getJSONArray("choices").getJSONObject(0).getJSONObject("message").getString("content");
    }
}
