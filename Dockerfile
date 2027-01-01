# The local assistant: the setup step and the web service. See api/README.md.
FROM ghcr.io/astral-sh/uv:0.11.17 AS uv

FROM python:3.12.16-slim-trixie
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --group docker --no-cache
COPY api api
COPY assistant assistant
COPY pipeline pipeline
COPY data/manifest.json data/manifest.json

# New named volumes take the owner of these folders
RUN useradd --uid 10001 --create-home app \
    && mkdir /data /models \
    && chown app /data /models
USER app
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 HF_HOME=/models HF_HUB_DISABLE_TELEMETRY=1 \
    APP_DATA_DIR=/data APP_BIND=0.0.0.0
CMD ["python", "-m", "api"]
