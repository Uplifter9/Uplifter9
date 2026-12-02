"""Official agent CLIs as the studio's brain, on the user's own subscription login.

Each CLI is enabled explicitly (MV_ENABLE_<NAME>=1) after the user logged in with that tool on this computer
(codex login / claude / agy / grok login / qwen /auth). The studio runs one headless call per task in an
empty temporary directory, with API-key variables removed from the environment (so the tool cannot silently
switch to paid API billing through them) and without granting extra tool permissions. It never reads or
copies the tools' credential files. Flags below are from each tool's published headless documentation.
"""
import json, os, re, shutil, subprocess, tempfile
from pathlib import Path

PRESETS = {
    'codex':  {'name': 'Codex CLI (ChatGPT)', 'bin': 'codex', 'env': 'MV_ENABLE_CODEX', 'login': 'codex login',
               'doc': 'https://developers.openai.com/codex/noninteractive'},
    'claude_code': {'name': 'Claude Code (מנוי Claude)', 'bin': 'claude', 'env': 'MV_ENABLE_CLAUDE_CODE', 'login': 'claude  (ואז /login)',
               'doc': 'https://code.claude.com/docs/en/headless'},
    'agy':    {'name': 'Antigravity CLI (Gemini)', 'bin': 'agy', 'env': 'MV_ENABLE_AGY', 'login': 'agy  (Google OAuth)',
               'doc': 'https://antigravity.google/docs/cli/headless/'},
    'grok':   {'name': 'Grok Build', 'bin': 'grok', 'env': 'MV_ENABLE_GROK', 'login': 'grok login',
               'doc': 'https://x.ai/build'},
    'qwen':   {'name': 'Qwen Code', 'bin': 'qwen', 'env': 'MV_ENABLE_QWEN', 'login': 'qwen  (ואז /auth)',
               'doc': 'https://qwenlm.github.io/qwen-code-docs/en/users/features/headless/'},
}
STRIP = re.compile(r'(API_KEY|_API_TOKEN|ACCESS_TOKEN|AUTH_TOKEN|_BASE_URL|^OPENAI_|^ANTHROPIC_|^GEMINI_|^GOOGLE_API|^XAI_|^DASHSCOPE|^OPENROUTER|^QWEN_)', re.I)

def status():
    return [{'id': k, 'name': v['name'], 'installed': bool(shutil.which(v['bin'])), 'enabled': os.getenv(v['env']) == '1', 'env': v['env'], 'login': v['login'], 'doc': v['doc']} for k, v in PRESETS.items()]

def available(name):
    p = PRESETS.get(name); return bool(p and os.getenv(p['env']) == '1' and shutil.which(p['bin']))

def _argv(name, prompt, out_file):
    b = shutil.which(PRESETS[name]['bin'])
    if name == 'codex': return [b, 'exec', '--sandbox', 'read-only', '--skip-git-repo-check', '--ephemeral', '-o', str(out_file), prompt]
    if name == 'claude_code': return [b, '-p', prompt, '--output-format', 'json']
    if name in ('agy', 'grok', 'qwen'): return [b, '-p', prompt, '--output-format', 'json']
    raise ValueError(name)

def _parse(name, stdout, out_file):
    if name == 'codex': return Path(out_file).read_text(encoding='utf-8') if Path(out_file).exists() else stdout
    try: data = json.loads(stdout)
    except ValueError: return stdout
    if name == 'qwen' and isinstance(data, list): data = data[-1] if data else {}
    if isinstance(data, dict):
        for k in ('result', 'response', 'text', 'output'):
            if isinstance(data.get(k), str): return data[k]
        if isinstance(data.get('structured_output'), (dict, list)): return json.dumps(data['structured_output'], ensure_ascii=False)
    return stdout

def run(name, prompt, timeout=900):
    if not available(name): raise RuntimeError(f"{PRESETS.get(name, {}).get('name', name)} לא מופעל או לא מותקן (הגדירו {PRESETS.get(name, {}).get('env')}=1 אחרי התחברות בכלי עצמו)")
    env = {k: v for k, v in os.environ.items() if not STRIP.search(k)}
    with tempfile.TemporaryDirectory(prefix='mv-agent-') as d:
        out = Path(d) / 'last_message.txt'
        p = subprocess.run(_argv(name, prompt, out), cwd=d, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
        if p.returncode != 0: raise RuntimeError(f"{PRESETS[name]['name']} נכשל: {(p.stderr or p.stdout)[-400:]}")
        return _parse(name, p.stdout, out)
