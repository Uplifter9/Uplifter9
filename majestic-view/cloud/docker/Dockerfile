# Majestic View engine + live browser for any Linux server (Oracle Cloud Free, Hetzner, Render, Fly, a home server).
# Build from the project root:  docker build -f cloud/docker/Dockerfile -t majestic-view .
# Run (behind HTTPS — Tailscale, Caddy or the platform's TLS):
#   docker run -d --name mv -p 127.0.0.1:8790:8790 -v mv-data:/data \
#     -e MV_TRUSTED_PROXY_HOST=engine.example.com -e MV_REMOTE_TOKEN="$(openssl rand -base64 33)" majestic-view
# The volume keeps renders and the browser profile (your signed-in accounts) across restarts and updates.
FROM python:3.12-slim
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/opt/pw \
    MV_HOST=0.0.0.0 MV_PORT=8790 MV_WORKSPACE=/data/workspace MV_BROWSER_PROFILE=/data/browser-profile
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends ffmpeg xvfb fonts-noto-core fonts-noto-color-emoji espeak-ng curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt playwright edge-tts yt-dlp && python -m playwright install --with-deps chromium
COPY . .
RUN rm -rf android dist workspace cloud && useradd -m -u 10001 mv && mkdir -p /data && chown -R mv /data /app
USER mv
VOLUME /data
EXPOSE 8790
HEALTHCHECK --interval=60s --timeout=5s CMD curl -fs -H 'Host: 127.0.0.1' http://127.0.0.1:8790/api/engine/health >/dev/null || exit 1
CMD ["python", "app/server.py"]
