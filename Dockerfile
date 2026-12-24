FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PROCURE_IQ_ROOT=/app
WORKDIR /app
COPY requirements-runtime-linux.lock pyproject.toml README.md ./
COPY src ./src
COPY configs ./configs
COPY datasets ./datasets
# Optional copied Linux wheelhouse. If missing or incomplete, use TLS-verified PyPI.
RUN --mount=type=bind,source=.,target=/build-context \
    if [ -d /build-context/wheelhouse ] && \
      python -m pip install --no-index --find-links=/build-context/wheelhouse setuptools==80.9.0 wheel==0.45.1 -r requirements-runtime-linux.lock; then :; \
    else python -m pip install --no-cache-dir --retries 10 --timeout 120 setuptools==80.9.0 wheel==0.45.1 -r requirements-runtime-linux.lock; fi \
    && python -m pip install --no-deps --no-build-isolation . && python -m pip check \
    && useradd --create-home --uid 10001 app \
    && mkdir -p /state /events && chown app:app /state /events
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=4s --start-period=20s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=3)"
CMD ["uvicorn","procure_iq.api.main:create_app","--factory","--host","0.0.0.0","--port","8000","--no-proxy-headers","--no-access-log","--limit-concurrency","16"]
