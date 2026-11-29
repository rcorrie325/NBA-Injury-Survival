# One image, two commands: the API + web app (default) and the refresh job.
#   docker build -t nba-injury-survival .
#   docker run nba-injury-survival                                   # app on :8000
#   docker run nba-injury-survival python -m nba_injury.refresh --loop

# ---- front end ---------------------------------------------------------------
FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
ARG VITE_HOME_URL=https://ravicorrie.com/projects/nba-injuries
ENV VITE_HOME_URL=${VITE_HOME_URL}
RUN npm run build

# ---- python deps ---------------------------------------------------------------
FROM python:3.12-slim AS py
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
WORKDIR /src
COPY pyproject.toml README.md ./
COPY nba_injury ./nba_injury
RUN /opt/venv/bin/pip install ".[api]"

# ---- runtime -------------------------------------------------------------------
FROM python:3.12-slim
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONWARNINGS=ignore \
    MPLCONFIGDIR=/tmp/matplotlib \
    NBA_DATA_DIR=/data \
    NBA_WEB_DIST=/app/web/dist
RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --home /app --shell /usr/sbin/nologin app \
 && mkdir -p /data /app && chown app:app /data
COPY --from=py /opt/venv /opt/venv
COPY --from=web /web/dist /app/web/dist
WORKDIR /app
USER app
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request,sys; r=urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4); sys.exit(0 if r.status==200 else 1)"
CMD ["uvicorn", "nba_injury.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*", "--no-server-header"]
