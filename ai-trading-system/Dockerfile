# Obraz aplikacji (api / scheduler / watchdog). Bez sekretów — przekazywane jako Docker secrets.
FROM python:3.13-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1

RUN groupadd --system --gid 10001 ats && useradd --system --uid 10001 --gid ats --home /app ats
WORKDIR /app

ARG WITH_IBKR=false
COPY requirements.txt requirements-ibkr.txt ./
# Opcjonalny certyfikat CA proxy (np. firmowego) jako sekret budowania — nie trafia do obrazu:
#   docker build --secret id=pip_ca,src=/ścieżka/ca.crt .
RUN --mount=type=secret,id=pip_ca,required=false \
    if [ -s /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi; \
    pip install -r requirements.txt && if [ "$WITH_IBKR" = "true" ]; then pip install -r requirements-ibkr.txt; fi

COPY trading ./trading
COPY skills ./skills
COPY web ./web
COPY scripts ./scripts
COPY config ./config

# var/ (dane, cache, plik kill switcha, dziennik JSONL) — wolumen zapisywalny; reszta tylko do odczytu.
RUN mkdir -p /app/var && chown ats:ats /app/var
USER ats

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import httpx,sys; sys.exit(0 if httpx.get('http://127.0.0.1:8000/api/health').status_code==200 else 1)"
CMD ["uvicorn", "trading.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
