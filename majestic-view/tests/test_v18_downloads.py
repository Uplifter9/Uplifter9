"""v18: downloads from (almost) any site — engine yt-dlp with opt-in session cookies, clear reasons; phone built-in downloader."""
import subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
from studio import web_video  # noqa: E402


def make_clip(path, audio_only=False):
    args = ['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'sine=f=440:d=1']
    if not audio_only: args += ['-f', 'lavfi', '-i', 'color=c=blue:s=320x240:d=1', '-shortest']
    subprocess.run(args + [str(path)], check=True)


class EngineDownloads(unittest.TestCase):
    def test_identify_any_site_and_social_variants(self):
        self.assertEqual(web_video.identify('https://www.instagram.com/reel/ABC123/?igsh=x')['provider'], 'instagram')
        self.assertEqual(web_video.identify('https://fb.watch/abc/')['provider'], 'facebook')
        self.assertEqual(web_video.identify('https://soundcloud.com/a/b')['provider'], 'soundcloud')
        with mock.patch('studio.research.socket.getaddrinfo', return_value=[(2, 1, 6, '', ('93.184.216.34', 443))]):
            self.assertEqual(web_video.identify('https://news.example.org/story/video-1')['provider'], 'web')
        with mock.patch('studio.research.socket.getaddrinfo', return_value=[(2, 1, 6, '', ('10.1.2.3', 443))]), self.assertRaises(ValueError):
            web_video.identify('https://intranet.example.org/v/1')

    def _run(self, url, err='', ok=True, audio=False, cookies=None, audio_only=False):
        seen = {}
        real = subprocess.run
        def fake(cmd, *a, **k):
            if cmd[0] == 'ffmpeg' or 'ffprobe' in str(cmd[0]): return real(cmd, *a, **k)
            seen['cmd'] = list(cmd)
            if '--cookies' in cmd: seen['cookie_text'] = Path(cmd[cmd.index('--cookies') + 1]).read_text(); seen['cookie_path'] = cmd[cmd.index('--cookies') + 1]
            if ok:
                out = Path(cmd[cmd.index('-o') + 1].replace('%(ext)s', 'm4a' if audio_only else 'mp4')); make_clip(out, audio_only)
            return subprocess.CompletedProcess(cmd, 0 if ok else 1, '', err)
        dest = Path(tempfile.mkdtemp()) / 'out.mp4'
        with mock.patch('studio.web_video._cli', return_value=['yt-dlp']), mock.patch('studio.web_video.subprocess.run', side_effect=fake):
            r = web_video.download(url, dest, True, audio=audio, cookies=cookies)
        return r, seen, dest

    def test_download_with_session_cookies_only_that_site_and_deleted(self):
        ck = [{'domain': '.instagram.com', 'path': '/', 'secure': True, 'expires': 0, 'name': 'sessionid', 'value': 'abc'}]
        r, seen, dest = self._run('https://www.instagram.com/reel/ABC123/', cookies=ck)
        self.assertIn('sessionid\tabc', seen['cookie_text']); self.assertFalse(Path(seen['cookie_path']).exists(), 'cookie file deleted')
        self.assertNotIn('--no-cookies', seen['cmd']); self.assertIn('--no-playlist', seen['cmd']); self.assertIn('--no-geo-bypass', seen['cmd'])
        self.assertEqual(r['kind'], 'video'); self.assertTrue(dest.stat().st_size > 0)

    def test_without_session_no_cookies_and_audio(self):
        r, seen, dest = self._run('https://www.tiktok.com/@a/video/1', audio=True, audio_only=True)
        self.assertIn('--no-cookies', seen['cmd']); self.assertEqual(r['kind'], 'audio')

    def test_clear_reasons(self):
        for err, word in (('ERROR: [Instagram] x: Requested content is not available, rate-limit reached or login required. Use --cookies', 'מחוברים'),
                          ('ERROR: Unsupported URL: https://a', 'לא נמצא'), ('ERROR: HTTP Error 403: Forbidden', 'עדכנו'), ('ERROR: This video is DRM protected', 'DRM')):
            with self.subTest(word=word), self.assertRaises(RuntimeError) as c: self._run('https://www.instagram.com/reel/ABC/', err=err, ok=False)
            self.assertIn(word, str(c.exception))

    def test_rights_required(self):
        with self.assertRaises(PermissionError): web_video.download('https://www.instagram.com/reel/ABC/', '/tmp/x.mp4')



from test_v17 import PhoneV17, sync_playwright  # noqa: E402


@unittest.skipUnless(sync_playwright, 'playwright missing')
class PhoneDownloads(PhoneV17):
    test_manual_json_with_hebrew_quotes = test_render_survives_bad_scene_captions_bottom_narration_and_attachment = None
    test_search_and_links_and_warning_fades = test_custom_mcp_and_openrouter_cards = None

    def test_any_site_on_the_phone_with_login_retry(self):
        stub = r"""
          Object.assign(MajesticNative, {
            hasDownloader: () => true, inApp: u => __calls.push(['inapp', u]),
            dlLink: (id, url, audio, sess) => { __calls.push(['dl', url, audio, sess]);
              setTimeout(() => __mv(id, sess ? JSON.stringify({ ok: true, value: JSON.stringify({ name: 'dl-abc.mp4', kind: 'video', mime: 'video/mp4' }) })
                                             : JSON.stringify({ ok: false, error: 'LOGIN|האתר מציג את זה רק למשתמשים מחוברים.' })), 10); } });
        """
        with sync_playwright() as p:
            b, pg, errs = self.open(p)
            try:
                pg.evaluate(stub)
                pg.fill('#msg', 'https://www.instagram.com/reel/ABC123/'); pg.click('.send'); pg.wait_for_timeout(700)
                calls = pg.evaluate('__calls')
                self.assertIn(['dl', 'https://www.instagram.com/reel/ABC123/', False, False], calls)
                self.assertIn(['dl', 'https://www.instagram.com/reel/ABC123/', False, True], calls)   # dialogs accepted -> retried with the session
                self.assertEqual(pg.evaluate('MV17.items.length'), 1)
                pg.fill('#msg', 'https://www.some-news-site.com/clip/77 רק הסאונד'); pg.click('.send'); pg.wait_for_timeout(500)
                self.assertTrue(any(c[0] == 'dl' and 'some-news-site' in c[1] and c[2] is True for c in pg.evaluate('__calls')))
                self.assertFalse(errs, errs)
            finally: b.close()


if __name__ == '__main__':
    unittest.main()
