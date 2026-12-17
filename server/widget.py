"""Tekst portfela dla widżetu na ekranie głównym telefonu (Android, Claude).

Widżet nie ma dostępu do konta ani do sejfu: dostaje od użytkownika krótki tekst ze składem (Udostępnij albo
wklej) i sam liczy wartość z bieżących notowań, które pobiera z publicznego /api/quotes (same symbole, bez ilości).

Format (jedna linia, do 500 znaków):
    XTBA1 PLN T=2026-12-17 K=1200 D=38255 FX=USD:3.64 AAPL*10*USD@250.1 CDR.WA*20@260.5

- K: stała część wartości w walucie bazowej (gotówka w walucie bazowej, część wyniku CFD, pozycje bez notowań),
- D: wpłaty netto,
- FX: kursy z dnia składu (waluta bazowa za 1 jednostkę),
- pozycja: ticker Yahoo * mnożnik [* waluta] @ cena z dnia składu. Wartość pozycji = mnożnik x cena x kurs.

Dla CFD mnożnik daje nominał - zmiana nominału to zmiana wyniku, a stała część trafia do K. Wartość widżetu
w dniu składu jest więc równa wartości portfela w aplikacji.
"""
from __future__ import annotations

import math

import pandas as pd

LIMIT = 500


def _short(v: float, sig: int = 6) -> str:
    """Liczba bez wykładnika, z `sig` cyframi znaczącymi: 1234.5678 -> '1234.57'."""
    if not math.isfinite(v) or v == 0:
        return "0"
    decimals = max(0, sig - int(math.floor(math.log10(abs(v)))) - 1)
    text = f"{v:.{decimals}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def widget_text(ctx) -> dict:
    """Tekst dla widżetu z bieżącego składu portfela (cała historia, bez okna analizy)."""
    pf = ctx.pf_full or ctx.pf
    base = pf.base
    last = -1
    equity = float(pf.equity.iloc[last])
    deposits = float(pf.flows.sum())
    exposure = pf.current_exposure()
    qty = pf.qty.iloc[last]
    rates: dict[str, float] = {}
    legs = []        # (|ekspozycja|, ekspozycja, token, waluta)
    for sym, e in exposure.items():
        if abs(float(qty.get(sym, 0.0))) < 1e-12:
            continue
        meta = pf.meta.loc[sym]
        ticker = next((x.strip() for x in str(meta.get("yf_ticker") or "").split("|") if x.strip()), "")
        price = float(pf.prices[sym].iloc[last]) if sym in pf.prices else float("nan")
        fx = float(pf.fx[sym].iloc[last]) if sym in pf.fx else float("nan")
        factor = float(meta.get("price_factor") or 1.0) or 1.0
        cur = str(meta.get("currency") or base).upper()
        if not ticker or not (price > 0) or not (fx > 0):
            continue                                   # bez notowań: zostaje w części stałej
        raw = price / factor                           # cena tak, jak podaje ją Yahoo
        mult = float(e) / (raw * fx)
        if cur == "GBX":                               # pensy: kurs funta, mnożnik /100
            cur, mult, fx = "GBP", mult * 0.01, fx * 100
        if cur != base:
            rates[cur] = fx
        token = f"{ticker}*{_short(mult)}" + (f"*{cur}" if cur != base else "") + f"@{_short(raw)}"
        legs.append((abs(float(e)), float(e), token, cur))
    # gotówka w innych walutach zmienia wartość razem z kursem: pozycja na kursie (np. USDPLN=X)
    cash = pf.cash_by_currency.iloc[last] if pf.cash_by_currency is not None else pd.Series(dtype=float)
    for cur, amount in cash.items():
        cur = str(cur).upper()
        if cur == base or abs(float(amount)) < 1 or cur not in rates:
            continue
        rate = rates[cur]
        token = f"{cur}{base}=X*{_short(float(amount) / rate)}@{_short(rate)}"
        legs.append((abs(float(amount)), float(amount), token, None))

    legs.sort(key=lambda x: -x[0])
    day = pd.Timestamp(ctx.report_date or pf.as_of).strftime("%Y-%m-%d")

    def build(n: int) -> str:
        kept = legs[:n]
        k = equity - sum(e for _, e, _, _ in kept)
        used = {c for *_, c in kept if c and c != base}
        fx_part = ",".join(f"{c}:{_short(rates[c])}" for c in sorted(used))
        head = [f"XTBA1 {base} T={day} K={round(k)} D={round(deposits)}"] + ([f"FX={fx_part}"] if fx_part else [])
        return " ".join(head + [t for _, _, t, _ in kept])

    n = len(legs)
    text = build(n)
    while len(text) > LIMIT and n > 0:                 # najmniejsze pozycje przechodzą do części stałej
        n -= 1
        text = build(n)
    return {"text": text, "positions": n, "frozen": len(legs) - n, "base": base, "value": round(equity, 2)}
