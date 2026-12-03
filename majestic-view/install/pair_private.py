"""צימוד פרטי טלפון↔מחשב דרך Tailscale Serve (רשת פרטית בלבד, לעולם לא Funnel ציבורי).

שימוש:  python install/pair_private.py
דרישות: Tailscale מותקן ומחובר באותו חשבון במחשב ובטלפון, עם MagicDNS.
האסימון נשמר רק בתיקייה הפרטית ‎~/.majestic-view/pairing-token‎ (הרשאות 600) ולא בכתובת.
"""
import json, os, secrets, shutil, subprocess, sys, socket
from pathlib import Path

root = Path(__file__).resolve().parents[1]


def die(msg):
    raise SystemExit('✗ ' + msg)


if not shutil.which('tailscale'):
    die('התקינו Tailscale והתחברו באותו חשבון במחשב ובטלפון: https://tailscale.com/download')
st = json.loads(subprocess.check_output(['tailscale', 'status', '--json'], text=True))
host = st.get('Self', {}).get('DNSName', '').rstrip('.')
if st.get('BackendState') != 'Running' or not host.endswith('.ts.net'):
    die('Tailscale חייב לפעול עם MagicDNS מופעל (בלוח הניהול של Tailscale → DNS).')
port = int(os.getenv('MV_PORT', '8790'))
with socket.socket() as probe:
    try:
        probe.bind(('127.0.0.1', port))
    except OSError:
        die(f'הפורט {port} תפוס: עצרו קודם את מנוע הסטודיו הקודם.')
serve = subprocess.run(['tailscale', 'serve', 'status', '--json'], capture_output=True, text=True).stdout.strip()
if serve and serve not in ('{}', 'null'):
    die('כבר קיימת הגדרת Tailscale Serve/Funnel. מטעמי בטיחות לא נדרוס אותה: הגדירו ידנית MV_TRUSTED_PROXY_HOST ו-MV_REMOTE_TOKEN.')
private = Path.home() / '.majestic-view'; private.mkdir(mode=0o700, exist_ok=True)
key = private / 'pairing-token'
if key.is_symlink():
    die('קובץ האסימון חייב להיות קובץ רגיל')
if '--rotate' in sys.argv and key.exists():
    key.unlink()
if not key.exists():
    fd = os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(secrets.token_urlsafe(40))
if os.name != 'nt':
    key.chmod(0o600)
token = key.read_text().strip()
if len(token) < 32:
    die('קובץ אסימון לא תקין: הריצו שוב עם ‎--rotate‎')
env = {**os.environ, 'MV_TRUSTED_PROXY_HOST': host, 'MV_REMOTE_TOKEN': token, 'MV_PORT': str(port)}
subprocess.run(['tailscale', 'serve', '--bg', '--https=443', f'http://127.0.0.1:{port}'], check=True)
print(f'''
✓ הכתובת הפרטית:  https://{host}
✓ אסימון הצימוד: {token}

בטלפון: אפליקציית Majestic View 12 → "עוד" → "חיבור למחשב" → הדביקו את הכתובת והאסימון.
השאירו את החלון הזה פתוח. אל תשתפו את האסימון. להחלפת אסימון: ‎--rotate‎
''', flush=True)
try:
    subprocess.run([sys.executable, str(root / 'app/server.py')], env=env, cwd=root)
finally:
    subprocess.run(['tailscale', 'serve', '--https=443', 'off'], check=False)
