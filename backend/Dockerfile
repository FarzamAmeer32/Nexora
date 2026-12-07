# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt .
# Optional corporate proxy CA (build secret "ca_bundle"); unused when not provided.
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export PIP_CERT=/run/secrets/ca_bundle; fi; \
    pip install -r requirements.txt

COPY . .
# Strip Windows CRLF line endings in case the repo was checked out on Windows.
RUN sed -i 's/\r$//' docker-entrypoint.sh \
    && useradd --create-home --uid 10001 nexora && chown -R nexora /app && chmod +x docker-entrypoint.sh
USER nexora

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=2).status == 200 else 1)"
ENTRYPOINT ["sh", "/app/docker-entrypoint.sh"]
