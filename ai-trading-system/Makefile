# ATS — polecenia pomocnicze
PY ?= .venv/bin/python
DEMO_ENV = ATS_ENV=test ATS_DEMO_DATA=true ATS_LLM_ENABLED=false ATS_COOKIE_SECURE=false

.PHONY: venv test lint backtest demo secrets up down logs kill check-alpaca

venv:
	python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt

test:
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check trading scripts tests

backtest:
	$(PY) -m trading.backtest.report

# Lokalny podgląd panelu na danych syntetycznych (bez kluczy API)
demo:
	$(DEMO_ENV) $(PY) scripts/demo_seed.py
	$(DEMO_ENV) $(PY) -m uvicorn trading.api.app:app --port 8000

# Tworzy ./secrets: hasło + 2FA właściciela, hasło bazy, puste pliki na klucze
secrets:
	$(PY) scripts/create_admin.py --dir secrets
	$(PY) scripts/init_secrets.py --dir secrets

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f --tail=100

# Awaryjne zatrzymanie z poziomu serwera (działa nawet przy niedziałającym panelu)
kill:
	docker compose exec api python -c "from trading.config import get_settings as g; g().kill_switch_file.write_text('manual')"

# Weryfikacja kluczy i rachunku Alpaca PAPER (tylko odczyt + zabezpieczenie: bez shortu i dźwigni)
check-alpaca:
	docker compose run --rm --no-deps api python scripts/check_alpaca.py --harden
