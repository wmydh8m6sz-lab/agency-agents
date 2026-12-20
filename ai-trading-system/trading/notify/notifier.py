"""Powiadomienia: ntfy (push na iPhone przez aplikację ntfy), Telegram, log.

Treść powiadomień nigdy nie zawiera sekretów (przechodzi przez redact()).
Błąd wysyłki nie przerywa pracy systemu (ale jest logowany).
"""

from __future__ import annotations

import logging

import httpx

from ..audit.log import redact
from ..config import get_settings

log = logging.getLogger("ats.notify")
_sent: list[dict] = []  # bufor ostatnich powiadomień (podgląd w panelu/testach)


def notify(title: str, message: str, priority: str = "default") -> None:
    title, message = redact(title), redact(message)
    _sent.append({"title": title, "message": message, "priority": priority})
    del _sent[:-200]
    log.warning("POWIADOMIENIE [%s] %s: %s", priority, title, message)
    st = get_settings()
    ntfy_url = st.ntfy_url or st.secret("ATS_NTFY_URL")  # adres z kreatora panelu (czytany na bieżąco)
    if ntfy_url:
        # Publikacja JSON (pełne UTF-8 w tytule, np. polskie znaki): POST na serwer z polem "topic".
        base, _, topic = ntfy_url.rstrip("/").rpartition("/")
        try:
            httpx.post(base, timeout=5, json={"topic": topic, "title": title, "message": message,
                                              "priority": {"high": 5, "default": 3, "low": 2}.get(priority, 3)})
        except httpx.HTTPError as e:
            log.error("ntfy: %s", type(e).__name__)
    token = st.secret("TELEGRAM_BOT_TOKEN")
    if token and st.telegram_chat_id:
        try:
            httpx.post(f"https://api.telegram.org/bot{token}/sendMessage", timeout=5,
                       json={"chat_id": st.telegram_chat_id, "text": f"{title}\n{message}"})
        except httpx.HTTPError as e:
            log.error("telegram: %s", type(e).__name__)


def recent() -> list[dict]:
    return list(reversed(_sent))
