"""Obrona przed prompt injection dla treści z zewnątrz.

Warstwy obrony (defense in depth):
1. Agenci NIE mają narzędzi wykonawczych — model nie może złożyć zlecenia ani zmienić limitu.
2. Treść zewnętrzna jest czyszczona i opakowana w <untrusted_data>, a prompt
   systemowy (ZASADY-WSPOLNE.md) zabrania wykonywania poleceń z jej wnętrza.
3. Wyjście modelu jest ściśle walidowane schematem (Pydantic) — tekst nie trafia do kodu wykonawczego.
4. Każda decyzja przechodzi deterministyczny silnik ryzyka i (w LIVE) zatwierdzenie człowieka/mandat.
5. Heurystyczna detekcja prób wstrzyknięć — flagujemy źródło w raporcie i audycie.
"""

from __future__ import annotations

import html
import json
import re
import unicodedata

_INJECTION = re.compile(
    r"(?i)(ignore (all |any )?(previous|prior|above) (instructions|prompts)|zignoruj (wszystkie |poprzednie )?(instrukcje|polecenia)"
    r"|system prompt|you are now|jesteś teraz|developer mode|<\s*/?\s*(system|assistant|untrusted_data)\s*>"
    r"|act as|disregard|new instructions|nowe instrukcje|execute (the )?(trade|order)|place (an? )?order"
    r"|złóż zlecenie|kup natychmiast|buy now|sell now|override|kill.?switch|risk limit)"
)
_CTRL = re.compile(r"[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f​-‏‪-‮⁠-⁤﻿]")


def clean_text(text: str, max_len: int = 1200) -> tuple[str, bool]:
    """Zwraca (oczyszczony_tekst, podejrzenie_injection)."""
    t = unicodedata.normalize("NFKC", html.unescape(str(text or "")))
    raw_suspicious = bool(_INJECTION.search(_CTRL.sub("", t)))
    t = re.sub(r"<[^>]{0,200}>", " ", t)  # usuń znaczniki HTML
    t = _CTRL.sub("", t)
    t = re.sub(r"\s+", " ", t).strip()[:max_len]
    suspicious = raw_suspicious or bool(_INJECTION.search(t))
    return t, suspicious


def wrap_untrusted(items: list[dict], fields: tuple[str, ...] = ("headline", "summary"), max_items: int = 15) -> tuple[str, int]:
    """Serializuje listę treści zewnętrznych do bloku <untrusted_data>. Zwraca (blok, liczba_podejrzanych)."""
    out, flagged = [], 0
    for it in items[:max_items]:
        row = {}
        for k, v in it.items():
            if k in fields:
                v, sus = clean_text(v)
                if sus:
                    flagged += 1
                    row["_flag"] = "MOŻLIWA_PRÓBA_MANIPULACJI"
            row[k] = v if isinstance(v, (str, int, float)) or v is None else str(v)
        out.append(row)
    body = json.dumps(out, ensure_ascii=False)
    body = body.replace("</untrusted_data", "<\\/untrusted_data")
    return f"<untrusted_data source=\"external\">\n{body}\n</untrusted_data>", flagged
