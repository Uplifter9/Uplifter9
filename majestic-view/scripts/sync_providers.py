"""Copies studio/provider_registry.json into the phone page (agent.html works offline, so it carries its own copy).
Run after editing the registry: python scripts/sync_providers.py  (tests fail if the copies differ)."""
import json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
reg = json.loads((ROOT / 'studio/provider_registry.json').read_text(encoding='utf-8'))
rows = [[p['id'], p['name'], p['icon'], p['url'], p['cat'], 1 if p['google'] else 0] for p in reg['providers']]
line = 'const PROVIDERS = ' + json.dumps(rows, ensure_ascii=False) + ';   // generated from studio/provider_registry.json\n'
page = ROOT / 'android/app/src/main/assets/agent.html'
html = page.read_text(encoding='utf-8')
i = html.index('const PROVIDERS = '); j = html.index('\n', i) + 1   # only this one line
new = html[:i] + line + html[j:]
if '--check' in sys.argv: sys.exit(0 if new == html else 1)
page.write_text(new, encoding='utf-8'); print(len(rows), 'providers')
