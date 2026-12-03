#!/bin/bash
# Majestic View — one-shot engine installer for Oracle Cloud Always Free (Ubuntu 22.04/24.04, Ampere A1 arm64 or x86_64)
# and any other Ubuntu/Debian server. Installs: Python engine, Chromium (Playwright) on a virtual display, FFmpeg,
# Caddy with an automatic HTTPS certificate for <ip>.sslip.io, a systemd service, and opens ports 80/443 in the
# server's own firewall. Re-run it at any time to update; data (renders + signed-in browser profile) is kept.
#
# As Oracle "cloud-init script" (the Majestic View app builds this for you, with your own token):
#   #!/bin/bash
#   export MV_TOKEN='<the app's token>'
#   curl -fsSL https://raw.githubusercontent.com/uplifter9/uplifter9/ccr-ddef892e-3nr2um/majestic-view/cloud/oracle/install.sh | bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
MV_REPO="${MV_REPO:-uplifter9/uplifter9}"; MV_BRANCH="${MV_BRANCH:-ccr-ddef892e-3nr2um}"; MV_SUBDIR="${MV_SUBDIR:-majestic-view}"
APP=/opt/majestic-view; DATA=/var/lib/majestic-view; ENVF=/etc/majestic-view.env
log(){ echo "[majestic-view] $*" | tee -a /var/log/majestic-view-install.log; [ -w /dev/console ] && echo "[majestic-view] $*" > /dev/console 2>/dev/null || true; }
[ "$(id -u)" = 0 ] || { echo "run as root (sudo)"; exit 1; }

log "1/7 system packages"
apt-get update -qq
apt-get install -y -qq --no-install-recommends python3 python3-venv python3-pip ffmpeg xvfb fonts-noto-core fonts-noto-color-emoji \
  fonts-dejavu-core espeak-ng curl ca-certificates tar iptables >/dev/null
if ! command -v caddy >/dev/null; then apt-get install -y -qq caddy >/dev/null 2>&1 || {
  apt-get install -y -qq debian-keyring debian-archive-keyring apt-transport-https gnupg >/dev/null
  curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/gpg.key | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -qq && apt-get install -y -qq caddy >/dev/null; }; fi
# small servers: add swap so Chromium + FFmpeg do not get killed
if [ ! -f /swapfile ] && [ "$(awk '/MemTotal/{print $2}' /proc/meminfo)" -lt 7000000 ]; then
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile && echo '/swapfile none swap sw 0 0' >> /etc/fstab || true; fi

log "2/7 firewall (ports 80/443 on this server; Oracle's Security List must allow them too)"
for p in 443 80; do iptables -C INPUT -p tcp --dport $p -j ACCEPT 2>/dev/null || iptables -I INPUT 5 -p tcp --dport $p -j ACCEPT 2>/dev/null || iptables -I INPUT -p tcp --dport $p -j ACCEPT 2>/dev/null || log "iptables: could not open $p"; done
command -v netfilter-persistent >/dev/null && netfilter-persistent save >/dev/null 2>&1 || true

log "3/7 engine code ($MV_REPO@$MV_BRANCH)"
id mv >/dev/null 2>&1 || useradd -r -m -d $DATA -s /usr/sbin/nologin mv
mkdir -p $DATA/workspace $DATA/browser-profile $DATA/pw
tmp=$(mktemp -d); curl -fsSL "https://codeload.github.com/$MV_REPO/tar.gz/refs/heads/$MV_BRANCH" | tar -xz -C "$tmp"
src=$(find "$tmp" -maxdepth 2 -type d -name "$MV_SUBDIR" | head -1); [ -n "$src" ] || { log "code not found"; exit 1; }
rm -rf "$src/android" "$src/dist" "$src/workspace"; mkdir -p $APP; cp -a "$src/." $APP/; rm -rf "$tmp"

log "4/7 Python packages + Chromium (a few minutes)"
[ -x $APP/.venv/bin/python ] || python3 -m venv $APP/.venv
$APP/.venv/bin/pip install -q --upgrade pip
$APP/.venv/bin/pip install -q -r $APP/requirements.txt "${MV_PLAYWRIGHT_SPEC:-playwright}" edge-tts yt-dlp
PW="${MV_PW_BROWSERS:-$DATA/pw}"   # MV_PW_BROWSERS: reuse browsers already installed (tests)
[ -n "${MV_PW_BROWSERS:-}" ] || PLAYWRIGHT_BROWSERS_PATH=$PW $APP/.venv/bin/python -m playwright install --with-deps chromium >/dev/null
chown -R mv:mv $DATA

log "5/7 address + token"
IP="${MV_PUBLIC_IP:-$(curl -fsS4 --max-time 10 https://api.ipify.org || curl -fsS4 --max-time 10 https://ifconfig.me)}"
HOST="${MV_DOMAIN:-${IP//./-}.sslip.io}"
TOKEN="${MV_TOKEN:-}"
if [ -f $ENVF ] && [ -z "$TOKEN" ]; then TOKEN=$(sed -n 's/^MV_REMOTE_TOKEN=//p' $ENVF); fi
if [ ${#TOKEN} -lt 32 ]; then TOKEN=$(head -c 33 /dev/urandom | base64 | tr '+/' '-_'); fi
umask 077; cat > $ENVF <<ENV
MV_HOST=127.0.0.1
MV_PORT=8790
MV_TRUSTED_PROXY_HOST=$HOST
MV_REMOTE_TOKEN=$TOKEN
MV_WORKSPACE=$DATA/workspace
MV_BROWSER_PROFILE=$DATA/browser-profile
PLAYWRIGHT_BROWSERS_PATH=$PW
PYTHONUNBUFFERED=1
ENV
chmod 600 $ENVF; umask 022

log "6/7 services"
cat > /etc/systemd/system/majestic-view.service <<UNIT
[Unit]
Description=Majestic View engine + live browser
After=network-online.target
Wants=network-online.target
[Service]
User=mv
WorkingDirectory=$APP
EnvironmentFile=$ENVF
ExecStart=$APP/.venv/bin/python app/server.py
Restart=always
RestartSec=3
MemoryMax=85%
[Install]
WantedBy=multi-user.target
UNIT
cat > /etc/caddy/Caddyfile <<CADDY
$HOST {
	encode zstd gzip
	reverse_proxy 127.0.0.1:8790 {
		flush_interval -1
	}
}
CADDY
systemctl daemon-reload
systemctl enable --now majestic-view >/dev/null 2>&1; systemctl restart majestic-view
systemctl enable caddy >/dev/null 2>&1; systemctl restart caddy

log "7/7 checking"
for i in $(seq 1 60); do curl -fs -H 'Host: 127.0.0.1' http://127.0.0.1:8790/api/engine/health >/dev/null && break; sleep 2; done
ok=no; for i in $(seq 1 45); do curl -fs --max-time 5 -o /dev/null -w '%{http_code}' "https://$HOST/" | grep -qE '200|30[0-9]|401' && { ok=yes; break; }; sleep 4; done
log "=================================================================="
log " Majestic View engine:  https://$HOST"
[ -z "${MV_TOKEN:-}" ] && log " token: $TOKEN   (also in $ENVF)"
[ $ok = yes ] && log " HTTPS: OK" || log " HTTPS not reachable yet: allow TCP 80 and 443 in Oracle's Security List (see cloud/oracle/README_HE.md)"
log "=================================================================="
