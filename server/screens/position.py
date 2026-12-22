"""Karta jednej pozycji: ile jest warta, ile zarobiła i z czego, kiedy była kupowana i sprzedawana."""
from __future__ import annotations

import numpy as np
import pandas as pd

from core import attribution, risk
from core.companies import avg_open_price, offset_symbols, since_purchase
from core.position import trades
from server import blocks as B
from server.widget import live_value

SIDE = {"BUY": "Kupno", "SELL": "Sprzedaż"}


def _qty(x: float) -> str:
    return B.f_num(x, 4).rstrip("0").rstrip(",") if "," in B.f_num(x, 4) else B.f_num(x, 0)


def _risk_share(ctx, sym: str) -> float:
    """Udział pozycji w wahaniach całego portfela (NaN, gdy za mało notowań)."""
    try:
        r, exp, _ = ctx.risk_inputs_full()
        return float(risk.risk_contributions(exp, risk.covariance(r))["risk_share"].get(sym, np.nan))
    except Exception:                                   # za krótka historia: karta działa bez tej liczby
        return float("nan")


def position(ctx, p) -> dict:
    pf = ctx.pf_full or ctx.pf
    sym = p.str("symbol", "")
    if sym not in pf.qty.columns:
        return {"title": "Pozycja", "blocks": [
            B.statement("Nie ma takiej pozycji w portfelu.", "Mogła zniknąć po zmianie rachunków albo po włączeniu widoku bez CFD."),
            B.links([{"label": "Wszystkie pozycje", "to": "companies/companies-list"}])]}
    meta = pf.meta.loc[sym]
    name, cur, is_cfd = str(meta["name"]), str(meta["currency"]), meta["asset_class"] == "CFD"
    export = ctx.export_full()
    held = float(pf.qty[sym].iloc[-1])
    live = live_value(ctx)
    now = next((x for x in live["positions"] if x["symbol"] == sym), None)
    att = ctx.memo("attribution_full", lambda: attribution.decompose(pf, export.cash)).loc[sym]
    tr = trades(export.open, export.closed, sym)
    pay = ctx.dividends()
    pay = pay[pay["symbol"] == sym]
    pnl = float(att["pnl"])
    verb = "zarobiła" if pnl >= 0 else "straciła"
    unit = "lot" if is_cfd else "szt."

    if abs(held) > 1e-12 and now:
        share = now["value"] / live["value"] if live["value"] else np.nan
        lead = (f"Nominał pozycji to {B.f_pln(abs(now['value']))}, czyli {B.f_pct(abs(share), 0)} Twojego kapitału." if is_cfd
                else f"Pozycja {B.f_pln(abs(now['value']))} to {B.f_pct(abs(share), 1)} portfela.")
        sub = f"{'Pozycja krótka. ' if held < 0 else ''}Od pierwszej transakcji {verb} {B.f_pln(abs(pnl))}, licząc z walutą i dywidendami."
    elif abs(held) > 1e-12:
        lead, sub = f"Masz {_qty(abs(held))} {unit}, ale brakuje notowań tej pozycji.", "Uzupełnij ticker w Dane i ustawienia → Tickery."
    elif sym in offset_symbols(ctx.export_raw.open, pf.qty.iloc[-1]):
        lead = "Kupno i sprzedaż tej samej wielkości znoszą się nawzajem."
        sub = f"Obie strony są nadal otwarte. Do tej pory pozycja {verb} {B.f_pln(abs(pnl))}, licząc z walutą i kosztami."
    else:
        lead, sub = f"Pozycja zamknięta. {verb.capitalize()} {B.f_pln(abs(pnl))}, licząc z walutą i dywidendami.", None
    blocks = [B.statement(lead, sub)]

    avg = avg_open_price(ctx.export_raw.open).get(sym, np.nan)
    if abs(held) > 1e-12:
        px, scale = (now["price"], now["scale"]) if now else (np.nan, 1.0)
        ch = since_purchase(px * scale, avg, held)
        rescaled = abs(np.log(scale)) > 0.25            # split albo pensy: średnią podaję w skali dzisiejszych notowań
        avg = avg / scale if rescaled else avg
        items = [
            B.metric("Cena teraz", f"{B.f_num(px, 2)} {cur}" if px == px else None, "text",
                     "Ostatnie notowanie; dla akcji i ETF-ów z USA także sprzed sesji i po sesji.",
                     note=None if not now else f"{B.f_pct(now['change'], 2, sign=True)} od poprzedniego zamknięcia" if now["change"] is not None
                     else "bez notowań, cena z raportu"),
            B.metric("Średnia cena otwarcia" if is_cfd else "Średnia cena zakupu", f"{B.f_num(avg, 2)} {cur}" if avg == avg else None, "text",
                     "Średnia cena otwarcia posiadanych sztuk, ważona liczbą sztuk. Wynik od otwarcia liczę z samej ceny, bez waluty "
                     "i kosztów; na krótkiej pozycji spadek ceny to zysk."
                     + (" Notowania są w innej skali niż transakcje (np. po splicie), więc średnia jest przeliczona." if rescaled else ""),
                     note=f"{B.f_pct(ch, 1, sign=True)} od {'otwarcia' if is_cfd else 'zakupu'}" if ch == ch else None),
            B.metric("Liczba lotów" if is_cfd else "Liczba sztuk", _qty(abs(held)), "text", "Ile instrumentu masz teraz na wszystkich rachunkach."),
        ]
        rs = _risk_share(ctx, sym)
        if rs == rs:
            items.append(B.metric("Udział w ryzyku", rs, "pct", "Jaka część wahań całego portfela pochodzi z tej pozycji. Wyższy niż udział "
                                  "w wartości = pozycja waha się mocniej niż reszta albo razem z nią.", digits=1))
        blocks.append(B.metrics(items, "Teraz"))

    costs = export.cash[(export.cash["symbol"] == sym) & export.cash["kind"].isin(["SWAP", "COMMISSION"])]
    fees = float(costs["amount"].sum())
    parts = [B.metric("Wynik razem", pnl, "pln", "Suma poniższych składników od pierwszej transakcji: otwarte i zamknięte sztuki.", sign=True),
             B.metric("Zmiany ceny", float(att["price_effect"]), "pln", "Wynik z samych zmian ceny, przy kursie waluty z poprzedniego dnia.", sign=True)]
    if cur != pf.base:
        parts.append(B.metric(f"Kurs {cur}", float(att["fx_effect"]), "pln", f"Ile dodała albo zabrała zmiana kursu {cur} do {pf.base}.", sign=True))
    if len(pay):
        parts.append(B.metric("Dywidendy netto", float(att["income"]), "pln", "Wypłacone dywidendy po podatku u źródła.", sign=True))
    parts.append(B.metric("Koszty i ceny transakcji", float(att["other"]), "pln", "Swapy, prowizje i przewalutowanie oraz różnica między ceną, po której "
                          "była transakcja, a zamknięciem tego dnia. Przy CFD na indeksy to drugie bywa większe niż koszty.", sign=True,
                          note=f"w tym swapy i prowizje {B.f_pln_signed(fees)}" if abs(fees) >= 0.5 else None))
    blocks.append(B.metrics(parts, "Skąd wziął się wynik"))

    if sym in ctx.market.prices.columns and len(tr):
        s = ctx.market.prices[sym].dropna().loc[tr["time"].min() - pd.Timedelta(days=45):pf.as_of]
        if len(s) >= 5:
            df = s.to_frame(name)
            level = float(s.iloc[-1])
            if avg == avg and abs(held) > 1e-12 and 0.2 < avg / level < 5:      # inna skala notowań: linia średniej wprowadzałaby w błąd
                df["Średnia cena zakupu"] = avg
            spec = B.line(df, "num", 2, colors={name: 0, "Średnia cena zakupu": "neutral"})
            days = pd.DatetimeIndex(spec["x"])
            spec["marks"] = [{"i": int(min(days.searchsorted(t.time.normalize()), len(days) - 1)), "side": t.side.lower(),
                              "text": f"{SIDE[t.side]} {_qty(t.qty)} {unit} po {B.f_num(t.price, 2)}"} for t in tr.itertuples()]
            blocks.append(B.chart(spec, f"Cena i Twoje transakcje ({cur})", "Trójkąt w górę to kupno, w dół - sprzedaż."))

    if len(tr):
        t = tr.iloc[::-1].assign(date=lambda d: d["time"].dt.strftime("%d.%m.%Y"), what=lambda d: d["side"].map(SIDE),
                                 q=lambda d: d["qty"].map(_qty), px=lambda d: d["price"].map(lambda x: B.f_num(x, 2)))
        cols = [("date", "Data", "text"), ("what", "Typ", "text"), ("q", "Ile", "text"), ("px", "Cena", "text")]
        if t["result"].notna().any():
            cols.append(("result", "Wynik", "pln", 0, True))
        blocks.append(B.table(t, cols, f"Transakcje, ceny w {cur}", "Wynik zamknięcia pochodzi z raportu XTB." if len(cols) > 4 else None, limit=10))
    if len(pay):
        d = pay.iloc[::-1].assign(date=lambda x: x["day"].dt.strftime("%d.%m.%Y"))
        blocks.append(B.table(d, [("date", "Data", "text"), ("net", "Netto", "pln", 2), ("gross", "Brutto", "pln", 2), ("tax", "Podatek", "pln", 2)],
                              "Dywidendy", limit=6))
    go = [{"label": "Wszystkie pozycje", "to": "companies/companies-list"}]
    if meta["asset_class"] == "STOCK" and abs(held) > 1e-12:
        go.insert(0, {"label": "Wycena spółki", "to": "companies/companies", "params": {"symbol": sym}})
    blocks.append(B.links(go))
    return {"title": name, "blocks": blocks}
