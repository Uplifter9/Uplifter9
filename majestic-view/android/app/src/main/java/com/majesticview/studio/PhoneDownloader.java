package com.majesticview.studio;

import android.content.Context;
import android.webkit.CookieManager;

import com.yausername.ffmpeg.FFmpeg;
import com.yausername.youtubedl_android.YoutubeDL;
import com.yausername.youtubedl_android.YoutubeDLRequest;
import com.yausername.youtubedl_android.YoutubeDLResponse;

import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.regex.Pattern;

/**
 * Downloads video / sound from a link right on the phone: yt-dlp (YouTube, TikTok, Instagram, Facebook, X, Vimeo, Reddit,
 * SoundCloud and ~1800 more sites, plus ordinary pages with a video), packaged for Android (youtubedl-android) with ffmpeg.
 * - Always after the user confirmed they have the right to use the content.
 * - Sites that show the video only to signed-in users: the user signs in themselves in the app's own browser; only when they
 *   agree, that one site's cookies are written to a private temp file for this one download and deleted right after.
 * - No DRM / paywall / geo circumvention, no playlists or whole channels, size and length limits.
 * Files land in cache/clips and are shown to the page as https://mv-clips.invalid/<name>.
 */
public class PhoneDownloader {
    final Context ctx; final File cache; volatile boolean ready; volatile String initError;
    static final Pattern LOGIN = Pattern.compile("(?i)(log ?in|sign ?in|cookies|authentication|private|registered users|confirm your age)");

    public PhoneDownloader(Context ctx) { this.ctx = ctx.getApplicationContext(); this.cache = ctx.getCacheDir(); }

    synchronized void init() throws Exception {
        if (ready) return;
        try { YoutubeDL.getInstance().init(ctx); FFmpeg.getInstance().init(ctx); ready = true; }
        catch (Throwable t) { initError = String.valueOf(t.getMessage()); throw new Exception("רכיב ההורדה לא נטען במכשיר הזה: " + initError); }
    }

    public JSONObject status() throws Exception {
        JSONObject o = new JSONObject().put("ready", ready).put("error", initError == null ? "" : initError);
        if (ready) o.put("version", YoutubeDL.getInstance().version(ctx));
        return o;
    }

    public String update() throws Exception {
        init(); return YoutubeDL.getInstance().updateYoutubeDL(ctx, YoutubeDL.UpdateChannel._STABLE).name();
    }

    static String host(String url) throws Exception { McpDirect.https(url); return new URL(url).getHost().toLowerCase(Locale.ROOT); }

    /** Netscape cookie file with only this site's cookies from the app's own browser (the user signed in there themselves). */
    File cookies(String host, File dir) throws Exception {
        String[] parts = host.split("\\."); String site = parts.length >= 2 ? parts[parts.length - 2] + "." + parts[parts.length - 1] : host;
        StringBuilder b = new StringBuilder("# Netscape HTTP Cookie File\n"); int n = 0;
        for (String u : new String[]{"https://" + host + "/", "https://www." + site + "/", "https://" + site + "/"}) {
            String all = CookieManager.getInstance().getCookie(u); if (all == null) continue;
            for (String kv : all.split(";\\s*")) {
                int i = kv.indexOf('='); if (i <= 0) continue; String k = kv.substring(0, i).trim(), v = kv.substring(i + 1).trim();
                if (k.isEmpty() || v.contains("\t") || v.contains("\n") || b.indexOf("\t" + k + "\t") >= 0) continue;
                b.append('.').append(site).append("\tTRUE\t/\tTRUE\t0\t").append(k).append('\t').append(v).append('\n'); n++;
            }
        }
        if (n == 0) throw new Exception("לא נמצאה התחברות לאתר " + site + " בדפדפן של האפליקציה. פתחו אותו שם, התחברו בעצמכם, ונסו שוב.");
        File f = new File(dir, "ck-" + System.nanoTime() + ".txt");
        try (FileOutputStream o = new FileOutputStream(f)) { o.write(b.toString().getBytes(StandardCharsets.UTF_8)); }
        f.setReadable(false, false); f.setReadable(true, true); return f;
    }

    public JSONObject download(String url, boolean audio, boolean useSession) throws Exception {
        String h = host(url); init();
        File dir = new File(cache, "clips"); dir.mkdirs();
        String rid = McpDirect.rnd(6).replaceAll("[^A-Za-z0-9]", ""); final String id = rid.isEmpty() ? "x" + System.nanoTime() % 100000 : rid;
        YoutubeDLRequest r = new YoutubeDLRequest(url);
        r.addOption("--no-playlist"); r.addOption("--no-geo-bypass"); r.addOption("--no-mtime"); r.addOption("--no-part");
        r.addOption("--max-filesize", "240M"); r.addOption("--match-filter", "!is_live & (!duration | duration <= 3600)");
        r.addOption("--retries", 3); r.addOption("--fragment-retries", 3); r.addOption("--socket-timeout", 20);
        r.addOption("-o", new File(dir, "dl-" + id + ".%(ext)s").getAbsolutePath());
        if (audio) { r.addOption("-f", "ba[ext=m4a]/ba/b"); r.addOption("-x"); r.addOption("--audio-format", "m4a"); }
        else { r.addOption("-f", "b[height<=1080][ext=mp4]/bv*[height<=1080][ext=mp4]+ba[ext=m4a]/bv*[height<=1080]+ba/b"); r.addOption("--merge-output-format", "mp4"); r.addOption("--remux-video", "mp4"); }
        File ck = useSession ? cookies(h, cache) : null;
        if (ck != null) r.addOption("--cookies", ck.getAbsolutePath()); else r.addOption("--no-cookies");
        YoutubeDLResponse res;
        try { res = YoutubeDL.getInstance().execute(r, "mv-" + id, null); }
        catch (Exception e) { throw new Exception(reason(String.valueOf(e.getMessage()))); }
        finally { if (ck != null) ck.delete(); }
        File[] got = dir.listFiles((d, n) -> n.startsWith("dl-" + id + ".") && !n.endsWith(".part") && !n.endsWith(".ytdl"));
        if (res.getExitCode() != 0 || got == null || got.length == 0) throw new Exception(reason(res.getErr()));
        File f = got[0]; String ext = f.getName().substring(f.getName().lastIndexOf('.') + 1).toLowerCase(Locale.ROOT);
        if (!ext.matches("[a-z0-9]{2,4}")) { f.delete(); throw new Exception("סוג קובץ לא צפוי"); }
        String kind = ext.matches("m4a|mp3|aac|ogg|opus|wav|flac") ? "audio" : "video";
        String mime = kind + "/" + (ext.equals("mp3") ? "mpeg" : ext.equals("m4a") ? "mp4" : ext);
        return new JSONObject().put("name", f.getName()).put("kind", kind).put("mime", mime).put("bytes", f.length()).put("host", h);
    }


    static String reason(String err) {
        String low = err == null ? "" : err.toLowerCase(Locale.ROOT);
        if (LOGIN.matcher(low).find()) return "LOGIN|האתר מציג את זה רק למשתמשים מחוברים. התחברו לאתר בעצמכם בדפדפן של האפליקציה, ואז נסו שוב עם \"השתמש בהתחברות שלי\".";
        if (low.matches("(?s).*(unsupported url|no video|unable to extract).*")) return "לא נמצא וידאו או שמע בעמוד הזה. נסו קישור ישיר לפוסט / לסרטון.";
        if (low.contains("drm")) return "התוכן מוגן ב-DRM — אין הורדה.";
        if (low.matches("(?s).*(geo|not available in your country).*")) return "התוכן חסום באזור הזה.";
        if (low.matches("(?s).*(429|too many requests).*")) return "האתר מגביל כרגע הורדות. נסו שוב בעוד כמה דקות.";
        if (low.matches("(?s).*(403|forbidden).*")) return "האתר חסם את ההורדה. לחצו \"עדכן רכיב הורדה\", ואם צריך התחברו בדפדפן של האפליקציה.";
        if (low.contains("larger than") || low.contains("max-filesize")) return "הקובץ גדול מ-240MB.";
        String last = ""; if (err != null) for (String l : err.split("\n")) if (l.contains("ERROR")) last = l;
        last = last.replaceAll("https?://\\S+", "").replace("ERROR:", "").trim();
        return "ההורדה נכשלה" + (last.isEmpty() ? ". לחצו \"עדכן רכיב הורדה\" ונסו שוב." : ": " + (last.length() > 160 ? last.substring(0, 160) : last));
    }
}
