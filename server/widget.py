"""Tekst portfela dla widżetu na ekranie głównym telefonu (Android, Claude).

Widżet nie ma dostępu do konta ani do sejfu: dostaje od użytkownika krótki tekst ze składem (Udostępnij albo
wklej) i sam liczy wartość z bieżących notowań, które pobiera z publicznego /api/quotes (same symbole, bez ilości).

Format (jedna linia, do 500 znaków):
    XTBA1 PLN T=2026-12-17 K=1200 D=38255 FX=USD:3.64 AAPL*10*USD@250.1 CDR.WA*20@260.5

- K: stała część wartości w walucie bazowej (gotówka w walucie bazowej, część wyniku CFD, pozycje bez notowań),
- D: wpłaty netto,
- FX: kursy z dnia składu (waluta bazowa za 1 jednostkę),
- pozycja: ticker Yahoo * mnożnik [* waluta] @ cena z dnia składu. Wartość pozycji = mnożnik x cena x kurs.

Dla CFD mnożnik daje nominał po kursie z dnia składu - zmiana nominału to zmiana wyniku, a stała część trafia do K.
Od kursu waluty zależy tylko wynik CFD (nie nominał): razem z gotówką w tej walucie jest osobną nogą na kursie.
Wartość widżetu w dniu składu jest więc równa wartości portfela w aplikacji.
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


def _source_price(ctx, sym: str, pf) -> float:
    """Ostatnia cena instrumentu do dnia wyceny w skali źródła notowań; bez notowań - cena, po której liczy silnik."""
    if sym in ctx.market.prices.columns:
        s = ctx.market.prices[sym].dropna().loc[:pf.as_of]
        if len(s) and s.iloc[-1] > 0:
            return float(s.iloc[-1])
    return float(pf.prices[sym].iloc[-1]) if sym in pf.prices else float("nan")


def _last_close(ctx, sym: str | None, raw: float, factor: float) -> dict:
    """Zapas, gdy nie ma bieżącego notowania: dwa ostatnie zamknięcia z historii (wartość = jak w aplikacji)."""
    pf = ctx.pf_full or ctx.pf
    out = {"price": raw, "ref": raw, "close": raw, "session": None, "time": None, "date": None}
    if sym and sym in ctx.market.prices.columns:
        s = ctx.market.prices[sym].dropna().loc[:pf.as_of]
        if len(s) >= 2:
            out |= {"ref": float(s.iloc[-2]) / factor, "date": f"{s.index[-1]:%Y-%m-%d}"}
    return out


def portfolio_legs(ctx) -> dict:
    """Skład portfela jako „nogi” wyceniane bieżącymi notowaniami (ta sama logika dla widżetu i „wartości teraz”).

    Noga: ticker Yahoo, mnożnik, waluta notowania (None = waluta bazowa albo noga kursu), cena z dnia składu.
    Wartość nogi = mnożnik x cena x kurs waluty. Reszta wartości portfela (gotówka w walucie bazowej, stała część
    wyniku CFD, pozycje bez notowań) jest w `const`, więc w dniu składu suma równa się wartości w aplikacji."""
    pf = ctx.pf_full or ctx.pf
    base = pf.base
    last = -1
    equity = float(pf.equity.iloc[last])
    exposure = pf.current_exposure()
    qty = pf.qty.iloc[last]
    rates: dict[str, float] = {}
    legs = []
    by_ccy: dict[str, float] = {}                      # gotówka i otwarty wynik CFD w obcych walutach (w walucie bazowej)
    results: dict[str, dict[str, float]] = {}

    def rate_of(c: str) -> float:
        if c not in rates:
            s = ctx.market.fx[c].dropna().loc[:pf.as_of] if c in ctx.market.fx.columns else pd.Series(dtype=float)
            if not len(s):
                return float("nan")
            rates[c] = float(s.iloc[-1])
        return rates[c]
    for sym, e in exposure.items():
        if abs(float(qty.get(sym, 0.0))) < 1e-12:
            continue
        meta = pf.meta.loc[sym]
        ticker = next((x.strip() for x in str(meta.get("yf_ticker") or "").split("|") if x.strip()), "")
        # cena w skali źródła, nie `pf.prices`: silnik dopasowuje tam notowania do cen transakcji (split, pensy), a bieżące
        # notowanie przychodzi nieprzeskalowane - mnożnik liczony z ceny dopasowanej zmieniałby wartość portfela
        price = _source_price(ctx, sym, pf)
        fx = float(pf.fx[sym].iloc[last]) if sym in pf.fx else float("nan")
        factor = float(meta.get("price_factor") or 1.0) or 1.0
        cur = str(meta.get("currency") or base).upper()
        if not ticker or not (price > 0) or not (fx > 0):
            continue                                   # bez notowań: zostaje w części stałej
        raw = price / factor                           # cena tak, jak podaje ją Yahoo
        mult = float(e) / (raw * fx)
        if cur == "GBX":                               # pensy: kurs funta, mnożnik /100
            cur, mult, fx = "GBP", mult * 0.01, fx * 100
        if str(meta.get("asset_class")) == "CFD":
            for (s, c), amount in pf.cfd_result.items():
                c = "GBP" if c.upper() == "GBX" else c.upper()
                if s == sym and c != base:
                    by_ccy[c] = by_ccy.get(c, 0.0) + amount
                    results.setdefault(sym, {})[c] = results.get(sym, {}).get(c, 0.0) + amount
            cur, mult = base, mult * fx                # nominał po stałym kursie
        elif cur != base:
            rates[cur] = fx
        legs.append({"symbol": sym, "ticker": ticker, "mult": mult, "cur": cur if cur != base else None,
                     "raw": raw, "exposure": float(e), "name": str(meta.get("name") or sym), "factor": factor})
    # gotówka i wynik CFD w innych walutach zmieniają wartość razem z kursem: noga na kursie (np. USDPLN=X)
    cash = pf.cash_by_currency.iloc[last] if pf.cash_by_currency is not None else pd.Series(dtype=float)
    for cur, amount in cash.items():
        if str(cur).upper() != base:
            by_ccy[str(cur).upper()] = by_ccy.get(str(cur).upper(), 0.0) + float(amount)
    for cur, amount in by_ccy.items():
        rate = rate_of(cur)
        if abs(amount) >= 1 and rate > 0:
            legs.append({"symbol": None, "ticker": f"{cur}{base}=X", "mult": amount / rate, "cur": None,
                         "raw": rate, "exposure": amount, "name": f"kurs {cur}", "factor": 1.0})
    legs.sort(key=lambda x: -abs(x["exposure"]))
    return {"base": base, "equity": equity, "deposits": float(pf.flows.sum()), "rates": rates, "legs": legs, "results": results,
            "day": pd.Timestamp(ctx.report_date or pf.as_of).strftime("%Y-%m-%d")}


def widget_text(ctx) -> dict:
    """Tekst dla widżetu z bieżącego składu portfela (cała historia, bez okna analizy)."""
    p = portfolio_legs(ctx)
    base, equity, rates, legs = p["base"], p["equity"], p["rates"], p["legs"]

    def token(leg):
        return f"{leg['ticker']}*{_short(leg['mult'])}" + (f"*{leg['cur']}" if leg["cur"] else "") + f"@{_short(leg['raw'])}"

    def build(n: int) -> str:
        kept = legs[:n]
        k = equity - sum(leg["exposure"] for leg in kept)
        used = {leg["cur"] for leg in kept if leg["cur"]}
        fx_part = ",".join(f"{c}:{_short(rates[c])}" for c in sorted(used))
        head = [f"XTBA1 {base} T={p['day']} K={round(k)} D={round(p['deposits'])}"] + ([f"FX={fx_part}"] if fx_part else [])
        return " ".join(head + [token(leg) for leg in kept])

    n = len(legs)
    text = build(n)
    while len(text) > LIMIT and n > 0:                 # najmniejsze pozycje przechodzą do części stałej
        n -= 1
        text = build(n)
    return {"text": text, "positions": n, "frozen": len(legs) - n, "base": base, "value": round(equity, 2)}


SESSION_ORDER = ("pre", "post", "regular")


def live_value(ctx) -> dict:
    """Wartość portfela „teraz” z bieżących notowań, w USA także przed sesją i po sesji.

    value     - wartość teraz,
    change    - zmiana od zamknięcia poprzedniej sesji (przed sesją: od wczorajszego zamknięcia),
    ext       - zmiana z samego handlu przed/po sesji (od ostatniego oficjalnego zamknięcia),
    session   - "pre" / "post" / "regular" / None: co dzieje się teraz z pozycjami z USA."""
    p = portfolio_legs(ctx)
    pf = ctx.pf_full or ctx.pf
    legs, base = p["legs"], p["base"]
    fx_tickers = sorted({f"{leg['cur']}{base}=X" for leg in legs if leg["cur"]})
    tickers = list(dict.fromkeys([leg["ticker"] for leg in legs] + fx_tickers))
    hint = {leg["ticker"]: leg["raw"] for leg in legs} | {f"{c}{base}=X": r for c, r in p["rates"].items()}
    getter = getattr(ctx.provider, "quotes_ext", None)
    try:
        q = getter(tickers, hint=hint) if getter else {}
    except Exception:
        q = {}

    def fx(cur, field):
        if not cur:
            return 1.0
        f = q.get(f"{cur}{base}=X")
        return float(f[field]) if f else p["rates"][cur]

    const = p["equity"] - sum(leg["exposure"] for leg in legs)
    now = ref = close = const
    ext = 0.0
    sessions: dict[str, float] = {}
    missing, rows, times = [], [], []
    for leg in legs:
        quote = q.get(leg["ticker"])
        if not quote:
            missing.append(leg["name"])
            quote = _last_close(ctx, leg["symbol"], leg["raw"], leg["factor"])
        v_now = leg["mult"] * quote["price"] * fx(leg["cur"], "price")
        v_ref = leg["mult"] * quote["ref"] * fx(leg["cur"], "ref")
        v_close = leg["mult"] * quote["close"] * fx(leg["cur"], "price")
        now, ref, close = now + v_now, ref + v_ref, close + v_close
        sess = quote.get("session")
        if sess in ("pre", "post"):
            ext += v_now - v_close
        if sess:
            sessions[sess] = sessions.get(sess, 0.0) + abs(leg["exposure"])
        if quote.get("time"):
            times.append(quote["time"])
        if leg["symbol"]:
            sym = leg["symbol"]
            known = bool(q.get(leg["ticker"])) or quote.get("date") is not None     # brak notowań i historii: zmiana nieznana, nie zero
            fx_day = sum(a / p["rates"][c] * (fx(c, "price") - fx(c, "ref"))
                         for c, a in p["results"].get(sym, {}).items() if c in p["rates"])
            eff = float(pf.prices[sym].iloc[-1]) / (leg["raw"] * leg["factor"]) if sym in pf.prices else 1.0
            rows.append({"symbol": leg["symbol"], "name": leg["name"], "ticker": leg["ticker"], "session": sess,
                         "price": quote["price"] * leg["factor"], "value": v_now,
                         "day": v_now - v_ref + fx_day if known else None, "scale": eff if math.isfinite(eff) and eff > 0 else 1.0,
                         "time": quote.get("time"), "date": quote.get("date"),
                         "change": quote["price"] / quote["ref"] - 1 if known and quote["ref"] else None,
                         "ext": quote["price"] / quote["close"] - 1 if sess in ("pre", "post") and quote["close"] else None})
    session = next((s for s in SESSION_ORDER if s in sessions), None)
    total = sum(abs(leg["exposure"]) for leg in legs) or 1.0
    return {"base": base, "value": round(now, 2), "ref": round(ref, 2), "change": round(now - ref, 2),
            "change_pct": (now / ref - 1) if ref else None, "ext": round(ext, 2),
            "ext_pct": (ext / close) if close and session in ("pre", "post") else None, "session": session,
            "session_share": (sessions.get(session, 0.0) / total) if session else 0.0,
            "time": max(times) if times else None, "missing": missing, "positions": rows,
            "value_at_report": round(p["equity"], 2), "day": p["day"],
            "source": "dane przykładowe (zmyślone)" if ctx.is_demo else "Yahoo Finance"}
