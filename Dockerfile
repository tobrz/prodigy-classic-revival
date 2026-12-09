# syntax=docker/dockerfile:1.7
# ---- build stage: install pinned, hash-checked dependencies into a virtualenv ----------------
FROM python:3.13-slim-bookworm AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /src
RUN python -m venv /venv
COPY requirements.lock ./
RUN /venv/bin/pip install --require-hashes -r requirements.lock
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN /venv/bin/pip install --no-deps .

# ---- runtime stage: no compilers, no source tree, non-root ------------------------------------
FROM python:3.13-slim-bookworm
ARG VERSION=dev
LABEL org.opencontainers.image.title="Prodigy Classic Revival" \
      org.opencontainers.image.description="An independent Telnet/SSH homage to the early-1990s Prodigy online service, with live news, weather, sports and markets." \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.source="https://github.com/tobrz/prodigy-classic-revival" \
      org.opencontainers.image.version="${VERSION}"
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* \
 && groupadd --system --gid 10001 prodigy \
 && useradd --system --uid 10001 --gid prodigy --home-dir /data --no-create-home --shell /usr/sbin/nologin prodigy \
 && mkdir -p /data /logs /config /backups && chown prodigy:prodigy /data /logs /backups
COPY --from=build /venv /venv
ENV PATH=/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DATA_DIR=/data \
    TELNET_PORT=2323 \
    SSH_PORT=2222
USER prodigy
WORKDIR /data
EXPOSE 2323 2222
VOLUME ["/data", "/logs", "/backups"]
HEALTHCHECK --interval=30s --timeout=8s --start-period=30s --retries=3 CMD ["prodigy-revival", "healthcheck"]
STOPSIGNAL SIGTERM
ENTRYPOINT ["prodigy-revival"]
CMD ["serve"]
