# Majestic View engine + live Chromium on a free Hugging Face Space (Docker SDK). No SSH, no server to manage.
# The Space holds only this Dockerfile and README.md; the code is fetched from GitHub at build time.
# Space settings -> Variables and secrets:
#   secret   MV_REMOTE_TOKEN   a long random token (32+ characters) — the app generates one for you
# The public address (<owner>-<space>.hf.space) is read from SPACE_HOST, which Hugging Face sets.
FROM python:3.12-slim
ARG MV_REPO=uplifter9/uplifter9
ARG MV_BRANCH=ccr-ddef892e-3nr2um
ARG MV_SUBDIR=majestic-view
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/opt/pw \
    MV_HOST=0.0.0.0 MV_PORT=7860 MV_WORKSPACE=/tmp/mv/workspace MV_BROWSER_PROFILE=/tmp/mv/browser-profile HOME=/home/user
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends ffmpeg xvfb fonts-noto-core fonts-noto-color-emoji espeak-ng curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN curl -fsSL "https://codeload.github.com/${MV_REPO}/tar.gz/refs/heads/${MV_BRANCH}" | tar -xz --strip-components=2 --wildcards "*/${MV_SUBDIR}/*" \
    && rm -rf android dist workspace
RUN pip install --no-cache-dir -r requirements.txt playwright edge-tts yt-dlp && python -m playwright install --with-deps chromium
RUN useradd -m -u 1000 user && mkdir -p /tmp/mv && chown -R user /app /tmp/mv
USER user
EXPOSE 7860
CMD ["sh", "-c", "export MV_TRUSTED_PROXY_HOST=\"${MV_TRUSTED_PROXY_HOST:-$SPACE_HOST}\"; exec python app/server.py"]
