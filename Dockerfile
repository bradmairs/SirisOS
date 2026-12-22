FROM node:22-alpine AS web-build

WORKDIR /src/apps/web

COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY apps/web/ ./
RUN npm run build && node scripts/compress.mjs dist

FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MALLOC_ARENA_MAX=2

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ghostscript \
        libnginx-mod-http-brotli-static \
        nginx \
        ocrmypdf \
        supervisor \
        tesseract-ocr \
        tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

COPY apps/backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r /app/requirements.txt

COPY apps/backend/app /app/app
COPY docs/releases /app/app/releases
COPY --from=web-build /src/apps/web/dist /usr/share/nginx/html
COPY deploy/nginx.conf /etc/nginx/sites-available/default
COPY deploy/nginx-security.conf /etc/nginx/snippets/sirisos-security.conf
COPY deploy/supervisord.conf /etc/supervisor/conf.d/sirisos.conf

RUN mkdir -p /app/data/standards /app/logs /run/nginx

EXPOSE 6464

HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=12 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:6464/health', timeout=2).read()" || exit 1

CMD ["/usr/bin/supervisord", "-n", "-c", "/etc/supervisor/supervisord.conf"]
