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

# pip is only needed to install Arcadarr. It carries an old copy of part of
# setuptools (CVE-2025-47273), so it leaves the image afterwards, with the copy
# of pip Python keeps for ensurepip; nothing at run time uses either. The
# editable install keeps working without it (a .pth file points at the code).
RUN pip install --no-cache-dir -e "/app/backend[postgres]" && \
    python -m pip uninstall --yes pip && \
    rm -rf /usr/local/lib/python3*/ensurepip/_bundled && \
    ! python -c "import pip" 2>/dev/null

# Runs as root only long enough to hand /data to PUID:PGID, then drops to
# that user with setpriv (part of Debian's util-linux).
COPY docker/entrypoint.sh /usr/local/bin/arcadarr-entrypoint
# The sed strips Windows line endings, in case the repo was unpacked from a
# zip on Windows (git itself keeps this file LF via .gitattributes).
RUN sed -i 's/\r$//' /usr/local/bin/arcadarr-entrypoint && \
    chmod 0755 /usr/local/bin/arcadarr-entrypoint && mkdir -p /data /library

VOLUME ["/data"]
EXPOSE 6502

# Fails only when Arcadarr stops answering or its own database fails
# ("database" in the health answer), never for an offline library folder or
# another app. The bare path works whatever the URL base: Arcadarr serves it
# with and without the base.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import json,os,sys,urllib.request as u; r=u.urlopen('http://127.0.0.1:%s/api/system/health' % os.environ.get('ARCADARR_PORT', '6502'), timeout=4); sys.exit(0 if r.status == 200 and json.load(r).get('database') == 'ok' else 1)"]

# Reviewed: the image starts as root only to hand /data to PUID:PGID, then
# drops to them before Arcadarr or any command runs (docker/entrypoint.sh), the
# way the *arr images do. It stays root only if someone sets PUID=0 themselves.
# nosemgrep: dockerfile.security.missing-user-entrypoint.missing-user-entrypoint
ENTRYPOINT ["tini", "--", "arcadarr-entrypoint"]
# nosemgrep: dockerfile.security.missing-user.missing-user
CMD ["arcadarr"]
