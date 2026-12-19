FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    PROCURE_IQ_AUTH_MODE=required PROCURE_IQ_ACCESS_FILE=/run/secrets/procureiq_access
WORKDIR /app
COPY requirements-runtime-linux.lock pyproject.toml README.md ./
COPY src ./src
COPY configs ./configs
RUN pip install --no-cache-dir -r requirements-runtime-linux.lock \
    && pip install --no-cache-dir --no-deps . && pip check \
    && useradd --create-home --uid 10001 app \
    && mkdir -p /app/dashboard-runs && chown app:app /app/dashboard-runs
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"
CMD ["uvicorn", "procure_iq.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers", "--limit-concurrency", "16"]
