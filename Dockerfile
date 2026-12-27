# syntax=docker/dockerfile:1.6

# ---------- Stage 1: build the frontend ----------
FROM node:26-alpine AS frontend
WORKDIR /build/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
# Override the package.json outDir (which targets the backend tree
# under ../backend/arcadarr/static, useful for local dev) so the build
# lands at a predictable absolute path inside this stage.
RUN npx vite build --outDir /build/frontend-dist --emptyOutDir

# ---------- Stage 2: runtime ----------
# Only two stages, on purpose: Synology Container Manager's classic
# builder builds every stage, even ones nothing copies from, so an unused
# stage is only extra build time and extra ways to fail.
FROM python:3.15-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ARCADARR_DATA_DIR=/data \
    ARCADARR_LIBRARY_DIR=/library \
    PUID=1000 \
    PGID=1000 \
    UMASK=022

RUN apt-get update && apt-get install -y --no-install-recommends \
        tini \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/ /app/backend/
# backend/README.md ships in the package; the COPY above already
# brought it in. The repo-root README.md stays a GitHub artifact.
COPY --from=frontend /build/frontend-dist /app/backend/arcadarr/static
# The license and the bundled fonts' and libraries' notices travel with
# the image.
COPY LICENSE THIRD_PARTY.md /app/

RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -e /app/backend

# Runs as root only long enough to hand /data to PUID:PGID, then drops to
# that user with setpriv (part of Debian's util-linux).
COPY docker/entrypoint.sh /usr/local/bin/arcadarr-entrypoint
# The sed strips Windows line endings, in case the repo was unpacked from a
# zip on Windows (git itself keeps this file LF via .gitattributes).
RUN sed -i 's/\r$//' /usr/local/bin/arcadarr-entrypoint && \
    chmod 0755 /usr/local/bin/arcadarr-entrypoint && mkdir -p /data /library

VOLUME ["/data"]
EXPOSE 6502

ENTRYPOINT ["tini", "--", "arcadarr-entrypoint"]
CMD ["arcadarr"]
