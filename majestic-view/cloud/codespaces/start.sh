#!/usr/bin/env bash
# GitHub Codespaces: start the engine on every codespace start. Prints the address and the pairing token.
set -euo pipefail
TOK_FILE="$HOME/.majestic-view/codespace-token"; mkdir -p "$(dirname "$TOK_FILE")"; chmod 700 "$(dirname "$TOK_FILE")"
[ -s "$TOK_FILE" ] || { python3 -c 'import secrets;print(secrets.token_urlsafe(33))' > "$TOK_FILE"; chmod 600 "$TOK_FILE"; }
HOST="${CODESPACE_NAME:-local}-8790.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
export MV_HOST=0.0.0.0 MV_PORT=8790 MV_TRUSTED_PROXY_HOST="$HOST" MV_REMOTE_TOKEN="$(cat "$TOK_FILE")"
pkill -f "app/server.py" 2>/dev/null || true
nohup python app/server.py > "$HOME/.majestic-view/engine.log" 2>&1 &
# the phone reaches the engine only through a public port; the pairing token still protects every request
gh codespace ports visibility 8790:public -c "${CODESPACE_NAME:-}" >/dev/null 2>&1 || echo "Ports tab -> 8790 -> Port Visibility -> Public"
echo "Majestic View: https://$HOST"
echo "Pairing token: $TOK_FILE  (cat it once and paste in the app)"
