"""Wyniki / Dywidendy: ile wpłynęło, od kogo i ile może wpłynąć w kolejnym roku przy dzisiejszym składzie."""
from __future__ import annotations

import pandas as pd

from core import dividends as D
from core.performance import MONTHS_PL
from server import blocks as B


def screen(ctx, p) -> dict:
    """Zawsze cała historia: dywidendy porównuje się rok do roku, a nie w oknie analizy."""
    pf = ctx.pf_full or ctx.pf
    pay = ctx.dividends()
    if not len(pay) or not pay["gross"].sum() > 0:
        return {"title": "Dywidendy", "blocks": [
            B.statement("W eksporcie nie ma jeszcze żadnej dywidendy.",
                        "Pojawią się tu po wgraniu eksportu z operacjami gotówkowymi. ETF-y akumulujące (Acc) nie wypłacają dywidend - "
                        "reinwestują je w cenie.")]}
    name = lambda s: str(pf.meta["name"].get(s, s)) if s else "Bez symbolu"  # noqa: E731
    year = D.last_12m(pay, pf.as_of)
    net12, equity = float(year["net"].sum()), float(pf.equity.iloc[-1])
    prev = D.last_12m(pay, pf.as_of - pd.DateOffset(years=1))
    long_enough = pf.dates[0] <= pf.as_of - pd.DateOffset(years=2)
    fc = D.forecast(pay, pf.qty.iloc[-1], pf.qty, pf.as_of, ctx.market.fx)
    exposure = pf.current_exposure()
    lead = f"Przez ostatnie 12 miesięcy dywidendy przyniosły {B.f_pln(net12)} po podatku u źródła."
    sub = (f"To {B.f_pct(net12 / equity, 1)} dzisiejszej wartości portfela, średnio {B.f_pln(net12 / 12)} miesięcznie."
           if equity > 0 and net12 > 0 else None)
    items = [B.metric("Razem od początku", float(pay["net"].sum()), "pln", "Suma dywidend po podatku u źródła od pierwszej operacji w eksporcie.")]
    if long_enough and prev["net"].sum() > 0:
        items.append(B.metric("Zmiana rok do roku", net12 / float(prev["net"].sum()) - 1, "pct",
                              "Ostatnie 12 miesięcy wobec poprzednich 12.", sign=True))
    items.append(B.metric("Podatek u źródła", -float(pay["tax"].sum()), "pln", "Podatek potrącony przed wypłatą. Zagraniczny można zwykle "
                          "częściowo odliczyć w PIT-38 - patrz Podatki.",
                          note=f"{B.f_pct(-pay['tax'].sum() / pay['gross'].sum(), 0)} kwoty brutto"))
    if len(fc):
        items.append(B.metric("Szacunek na 12 miesięcy", float(fc.sum()), "pln",
                              "Wypłaty z ostatniego roku przeliczone na dzisiejszą liczbę sztuk. Zakłada, że spółki utrzymają dywidendy, a kursy "
                              "walut się nie zmienią. To nie prognoza zysków ani obietnica wypłat."))
    # 12 miesięcy wstecz co do dnia zahacza o 13 miesięcy kalendarzowych; słupki sumują się do liczby z nagłówka
    m = D.monthly(year, pf.as_of, 13)
    m = m if m.iloc[0] else m.iloc[1:]
    bars = pd.DataFrame({"Netto": m.values}, index=[MONTHS_PL[x.month - 1] for x in m.index])
    by = year.groupby("symbol")["net"].sum().sort_values(ascending=False)
    blocks = [
        B.statement(lead, sub),
        B.chart(B.bars(bars, "pln", 0, colors={"Netto": 0}), "Wypłaty w ostatnich 12 miesiącach",
                f"Od {MONTHS_PL[m.index[0].month - 1]} {m.index[0].year} do {MONTHS_PL[m.index[-1].month - 1]} {m.index[-1].year}, po podatku u źródła."),
        B.metrics(items, "Podsumowanie"),
    ]
    if len(by):
        blocks.append(B.chart(B.hbar(by.rename(index=name), "pln", 0, color=0), "Kto płacił, ostatnie 12 miesięcy"))
    if len(fc):
        blocks.append(B.table(pd.DataFrame({"name": [name(s) for s in fc.index], "v": fc.values,
                                            "y": [v / float(exposure[s]) if exposure.get(s, 0.0) > 0 else None for s, v in fc.items()]}),
                              [("name", "Spółka", "text"), ("v", "Za rok netto", "pln", 0), ("y", "Stopa netto", "pct", 1)],
                              "Szacunek przy dzisiejszym składzie", "Stopa netto = szacowana roczna wypłata do dzisiejszej wartości pozycji (dla CFD: nominału).", limit=10))
    t = pay.iloc[::-1].assign(date=lambda d: d["day"].dt.strftime("%d.%m.%Y"), name=lambda d: d["symbol"].map(name))
    blocks.append(B.table(t, [("name", "Spółka", "text"), ("date", "Data", "text"), ("net", "Netto", "pln", 2), ("gross", "Brutto", "pln", 2),
                              ("tax", "Podatek", "pln", 2)], "Historia wypłat", limit=10))
    if ctx.manual:
        blocks.append(B.note("Dywidend z pozycji dodanych ręcznie aplikacja nie zna, więc nie ma ich w sumach."))
    blocks.append(B.links([{"label": "Rozliczenie dywidend w PIT-38", "to": "tax/tax"}, {"label": "Nadchodzące dywidendy", "to": "companies/companies-events"}]))
    return {"title": "Dywidendy", "blocks": blocks}
