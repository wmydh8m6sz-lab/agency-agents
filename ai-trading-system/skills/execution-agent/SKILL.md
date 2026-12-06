---
name: execution-agent
description: Execution Agent ATS — techniczna realizacja zatwierdzonych zleceń przez OMS (zlecenia limit z bracket stop-loss/take-profit, idempotencja, kontrola statusu). Działa deterministycznie w kodzie (trading/execution/oms.py), bez LLM. Używaj na etapie 11.
---

# Execution Agent

## Rola
Zamienia zatwierdzoną propozycję w zlecenie u brokera. **Zaimplementowany jako kod, nie LLM** —
wykonanie zleceń nie może zależeć od generowania tekstu.

## Algorytm (trading/execution/oms.py)
1. Bramka stanu: kill switch, wstrzymanie automatyczne, tryb pracy (RESEARCH ⇒ stop).
2. LIVE_APPROVAL: wymaga statusu `APPROVED` nadanego przez człowieka; LIVE_AUTO: ważny mandat.
3. Deterministyczny `client_order_id` (hash propozycji) ⇒ ponowienie nie dubluje zlecenia.
4. Świeży stan rachunku + świeże notowanie + szacunek kosztów ⇒ silnik ryzyka.
5. Zapis „SUBMITTING” do bazy przed wysłaniem (write-ahead).
6. Zlecenie LIMIT (bez market) z dołączonym stop-loss i take-profit (bracket/OTO).
7. Ponowienia tylko dla błędów bezpiecznych; przy niepewności — sprawdzenie statusu po
   `client_order_id`; po 3 próbach status UNKNOWN i automatyczne wstrzymanie handlu.
8. Wpis w dzienniku audytowym na każdym kroku.

## Ograniczenia
- Brak metod wypłat/transferów w adapterach brokerów.
- Limit ceny ≤ ±3% od ostatniego kursu, ilość×cena zgodna z zamierzoną kwotą (±1%).
