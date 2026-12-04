"""בדיקת תלויות מקומית וזולה: בלי קריאות רשת ובלי חשיפת סודות."""
import importlib.util, os, shutil
from pathlib import Path

VERSION = '15.0'


def _module(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _chromium():
    found = os.getenv('STUDIO_CHROMIUM') or shutil.which('chromium') or shutil.which('google-chrome')
    if found:
        return found
    for base in (os.getenv('PLAYWRIGHT_BROWSERS_PATH'), '/opt/pw-browsers', str(Path.home() / '.cache/ms-playwright')):
        if base and Path(base).is_dir():
            for c in sorted(Path(base).glob('chromium*/chrome-linux*/chrome')) + sorted(Path(base).glob('chromium*/chrome-win/chrome.exe')):
                return str(c)
    return None


LABELS = {
    'ffmpeg': 'FFmpeg (רינדור)', 'ffprobe': 'FFprobe (בדיקת קבצים)', 'pillow': 'Pillow (ציור פריימים)',
    'edge_tts': 'Edge TTS (קריינות חינמית)', 'playwright': 'Playwright (דפדפן אוטונומי)', 'chromium': 'Chromium',
    'mcp': 'MCP SDK', 'yt_dlp': 'yt-dlp (ייבוא סרטון רשת, אופציונלי)', 'tailscale': 'Tailscale (צימוד פרטי לטלפון)',
    'demucs': 'Demucs (הפרדת ערוצים)', 'blender': 'Blender (סצנות תלת-ממד)',
}


def health(remote_paired=False):
    chromium = _chromium() if _module('playwright') else None
    checks = {
        'ffmpeg': bool(shutil.which('ffmpeg')), 'ffprobe': bool(shutil.which('ffprobe')), 'pillow': _module('PIL'),
        'edge_tts': _module('edge_tts'), 'playwright': _module('playwright'), 'chromium': bool(chromium and Path(chromium).is_file()),
        'mcp': _module('mcp'), 'yt_dlp': _module('yt_dlp') or bool(shutil.which('yt-dlp')), 'tailscale': bool(shutil.which('tailscale')),
        'demucs': _module('demucs'), 'blender': bool(shutil.which('blender')),
    }
    render_ready = checks['ffmpeg'] and checks['ffprobe'] and checks['pillow']
    return {
        'version': VERSION, 'engine': True, 'checks': checks, 'labels': LABELS,
        'render_ready': render_ready, 'browser_ready': checks['playwright'] and checks['chromium'],
        'narration_ready': checks['edge_tts'],
        'remote': {'enabled': bool(os.getenv('MV_TRUSTED_PROXY_HOST') and len(os.getenv('MV_REMOTE_TOKEN', '')) >= 32), 'paired_request': remote_paired},
        'missing_required': [LABELS[k] for k in ('ffmpeg', 'ffprobe', 'pillow') if not checks[k]],
    }
