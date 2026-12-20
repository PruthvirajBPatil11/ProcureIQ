FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PROCURE_IQ_AUTH_MODE=required \
    PROCURE_IQ_ACCESS_FILE=/run/secrets/procureiq_access

WORKDIR /app

COPY requirements-runtime-linux.lock pyproject.toml README.md ./
COPY src ./src
COPY configs ./configs

RUN --mount=type=bind,source=.,target=/build-context \
    if [ -d /build-context/wheelhouse ]; then \
        pip install --no-index --find-links=/build-context/wheelhouse setuptools==80.9.0 wheel==0.45.1 && \
        pip install --no-index --find-links=/build-context/wheelhouse -r requirements-runtime-linux.lock && \
        pip install --no-index --find-links=/build-context/wheelhouse --no-deps --no-build-isolation .; \
    else \
        pip install --retries 10 --timeout 120 -r requirements-runtime-linux.lock && \
        pip install --no-deps .; \
    fi \
    && pip check \
    && useradd --create-home --uid 10001 app \
    && mkdir -p /app/dashboard-runs \
    && chown app:app /app/dashboard-runs

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"

CMD ["uvicorn", "procure_iq.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers", "--limit-concurrency", "16"]