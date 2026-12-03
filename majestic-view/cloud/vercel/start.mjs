// Majestic View engine + live browser on Vercel Sandbox (Firecracker microVM, Ubuntu, passwordless sudo).
// The sandbox is persistent: when a session stops its disk is snapshotted and restored on the next start,
// so the browser profile — and every account you signed into from the phone (Google included) — stays.
//
//   cd cloud/vercel && npm install && npx vercel link && npx vercel env pull   (or set VERCEL_TOKEN/VERCEL_TEAM_ID/VERCEL_PROJECT_ID)
//   npm start          -> prints the HTTPS engine address + pairing token for the phone app
//   npm run stop       -> stops the session now (disk is kept)
// Session length: up to 45 min on Hobby, up to 24 h on Pro (MV_HOURS). Run `npm start` again to resume.
import { Sandbox } from '@vercel/sandbox';
import { randomBytes } from 'node:crypto';
import { readFileSync, readdirSync, statSync, existsSync, writeFileSync } from 'node:fs';
import { join, relative, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, '..', '..');
const NAME = process.env.MV_SANDBOX_NAME || 'majestic-view-engine';
const PORT = 8790, APP = '/home/ubuntu/majestic-view';
const HOURS = Number(process.env.MV_HOURS || 0);
const auth = process.env.VERCEL_TOKEN ? { token: process.env.VERCEL_TOKEN, teamId: process.env.VERCEL_TEAM_ID, projectId: process.env.VERCEL_PROJECT_ID } : {};
const log = (...a) => console.log('›', ...a);

// pairing token: created once on this computer, never put in a URL
const TOKEN_FILE = join(HERE, '.mv-token');
if (!existsSync(TOKEN_FILE)) writeFileSync(TOKEN_FILE, randomBytes(30).toString('base64url'), { mode: 0o600 });
const TOKEN = readFileSync(TOKEN_FILE, 'utf8').trim();

async function getSandbox() {
  try { return { sb: await Sandbox.get({ name: NAME, ...auth }), fresh: false }; }
  catch {
    log('creating sandbox', NAME);
    const sb = await Sandbox.create({ name: NAME, ports: [PORT], persistent: true, resources: { vcpus: 2 },
      timeout: (HOURS ? HOURS * 3600 : 45 * 60) * 1000, ...auth });
    return { sb, fresh: true };
  }
}

function engineFiles() {
  const skip = /^(android|dist|workspace|cloud|\.git|node_modules|__pycache__|docs)(\/|$)|\.(mp4|apk|zip|hprof)$/;
  const out = [];
  (function walk(d) {
    for (const n of readdirSync(d)) {
      const p = join(d, n), r = relative(ROOT, p).replaceAll('\\', '/');
      if (skip.test(r) || r.includes('__pycache__') || r.startsWith('providers/secrets')) continue;
      statSync(p).isDirectory() ? walk(p) : out.push({ path: `${APP}/${r}`, content: readFileSync(p) });
    }
  })(ROOT);
  return out;
}

async function run(sb, cmd, args, opts = {}) {
  const r = await sb.runCommand({ cmd, args, stdout: process.stdout, stderr: process.stderr, ...opts });
  if (r.exitCode !== 0) throw new Error(`${cmd} ${args.join(' ')} -> exit ${r.exitCode}`);
}

const { sb, fresh } = await getSandbox();
if (process.argv.includes('--stop')) { await sb.stop(); log('stopped (disk kept)'); process.exit(0); }
if (HOURS && !fresh) { try { await sb.extendTimeout(HOURS * 3600 * 1000); } catch (e) { log('extendTimeout:', e.message); } }

log('uploading engine files');
await sb.writeFiles(engineFiles());

const ready = await sb.runCommand({ cmd: 'test', args: ['-f', '/home/ubuntu/.mv-ready'] });
if (ready.exitCode !== 0) {
  log('first run: installing FFmpeg, Xvfb, fonts, Python packages and Chromium (a few minutes, once)');
  await run(sb, 'apt-get', ['update', '-qq'], { sudo: true });
  await run(sb, 'apt-get', ['install', '-y', '-qq', 'ffmpeg', 'xvfb', 'fonts-noto-core', 'fonts-noto-color-emoji', 'espeak-ng'], { sudo: true });
  await run(sb, 'python3', ['-m', 'venv', '/home/ubuntu/mv-venv']);
  await run(sb, '/home/ubuntu/mv-venv/bin/pip', ['install', '-q', '-r', `${APP}/requirements.txt`, 'playwright', 'edge-tts', 'yt-dlp']);
  await run(sb, '/home/ubuntu/mv-venv/bin/python', ['-m', 'playwright', 'install', '--with-deps', 'chromium'], { sudo: true, env: { PLAYWRIGHT_BROWSERS_PATH: '/home/ubuntu/pw-browsers' } });
  await run(sb, 'chown', ['-R', 'ubuntu:ubuntu', '/home/ubuntu/pw-browsers'], { sudo: true });
  await run(sb, 'touch', ['/home/ubuntu/.mv-ready']);
}

const url = sb.domain(PORT), host = new URL(url).host;
await sb.runCommand({ cmd: 'pkill', args: ['-f', 'app/server.py'] });
await sb.runCommand({
  cmd: '/home/ubuntu/mv-venv/bin/python', args: [`${APP}/app/server.py`], cwd: APP, detached: true,
  env: { MV_HOST: '0.0.0.0', MV_PORT: String(PORT), MV_TRUSTED_PROXY_HOST: host, MV_REMOTE_TOKEN: TOKEN,
         MV_WORKSPACE: '/home/ubuntu/mv-workspace', MV_BROWSER_PROFILE: '/home/ubuntu/mv-browser-profile', PLAYWRIGHT_BROWSERS_PATH: '/home/ubuntu/pw-browsers' },
});
for (let i = 0; i < 30; i++) {
  const r = await sb.runCommand({ cmd: 'curl', args: ['-s', '-o', '/dev/null', '-w', '%{http_code}', `http://127.0.0.1:${PORT}/api/engine/health`] });
  if ((await r.stdout()).trim() === '200') break;
  await new Promise(r => setTimeout(r, 1000));
}
console.log(`
✓ המנוע פועל ב-Vercel Sandbox
  כתובת:        ${url}
  אסימון צימוד: ${TOKEN}

בטלפון: Majestic View 12 ← "עוד" ← "חיבור מנוע" ← הדביקו כתובת ואסימון ← "בדיקת חיבור" ← "התחבר".
אחר כך: לשונית "🌐 דפדפן" ← בחרו שירות ← התחברו (גם Continue with Google). ההתחברות נשמרת בדיסק של ה-Sandbox.
`);
