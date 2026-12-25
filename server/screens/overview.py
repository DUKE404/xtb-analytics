"""Ekran Przegląd (wartość teraz, co sprawdzić, wynik w okresach, największe pozycje) i podgląd wczytanych danych."""
from __future__ import annotations

import numpy as np
import pandas as pd

from core import cfd
from core import companies as C
from core import performance as perf
from core import risk
from server import blocks as B


def _var95(ctx) -> float:
    r, exp, _ = ctx.risk_inputs_full()
    if not len(exp) or len(r) < 30:
        return float("nan")
    return risk.var_historical(risk.pnl_series(r, exp), 0.95)


WINDOWS = [("Tydzień", pd.DateOffset(days=7)), ("Miesiąc", pd.DateOffset(months=1)), ("Ten rok", None),
           ("12 miesięcy", pd.DateOffset(years=1))]


def period_table(pf, bench: pd.Series) -> pd.DataFrame:
    """Wynik (kwota bez wpłat) i stopa zwrotu portfela obok benchmarku w kilku oknach kończących się dziś.
    Okno dłuższe niż historia portfela jest pomijane - wiersz „Całość” i tak ją pokazuje."""
    last, first = pf.dates[-1], pf.dates[0]
    starts = [(n, last - o if o is not None else pd.Timestamp(year=last.year - 1, month=12, day=31)) for n, o in WINDOWS]
    rows = []
    for name, start in [x for x in starts if x[1] >= first] + [("Całość", None)]:
        keep = pf.dates > start if start is not None else np.ones(len(pf.dates), dtype=bool)
        if not keep.any():
            continue
        k = int(np.argmax(keep))
        before = float(pf.equity.iloc[k - 1]) if k > 0 else 0.0
        b = bench.reindex(pf.dates)[keep].dropna() if len(bench) else bench
        rows.append({"period": name, "pnl": float(pf.equity.iloc[-1]) - before - float(pf.flows[keep].sum()),
                     "ret": perf.total_return(pf.returns[keep]), "bench": perf.total_return(b) if len(b) else np.nan})
    return pd.DataFrame(rows)


def _attention(ctx, p, pf) -> list[dict]:
    """Co wymaga uwagi - same fakty z danych, najwyżej cztery, od najważniejszych. Bez rekomendacji."""
    out = []
    report = ctx.report_date
    if not ctx.is_demo and report is not None and ctx.export_raw.as_of is not None:
        age = int((pd.Timestamp.today().normalize() - report).days)
        if age > 14:
            out.append({"title": f"Eksport z XTB ma {age} dni", "to": "import/import", "tone": "warn",
                        "text": "Późniejszych transakcji, wpłat i dywidend tu nie ma. Wgraj nowy plik."})
    unmapped = [s for s in ctx.mapping.loc[(ctx.mapping["yf_ticker"] == "") & (ctx.mapping["stooq_ticker"] == ""), "symbol"]
                if s in pf.qty.columns and abs(pf.qty[s].iloc[-1]) > 1e-12]
    silent = [s for s in pf.current_exposure().index if s not in unmapped and s not in ctx.market.prices.columns]
    if unmapped:
        out.append({"title": "Pozycje bez notowań: " + ", ".join(unmapped[:3]), "to": "import/mapping", "tone": "warn",
                    "text": "Liczę je po cenie z raportu. Uzupełnij ticker, żeby wycena była prawdziwa."})
    if silent:
        out.append({"title": "Źródło nie podało notowań: " + ", ".join(silent[:3]), "to": "import/mapping", "tone": "warn",
                    "text": "Liczę je po cenie z raportu. Jeśli to się powtarza, sprawdź ticker."})
    if ctx.has_cfd and not ctx.exclude_cfd:
        dist = cfd.leverage_summary(pf, ctx.export_full().open)["distance_to_stop_out"]
        if dist == dist and dist < 0.15:
            out.append({"title": f"Do stop outu CFD brakuje ruchu o {B.f_pct(dist, 1)}", "to": "risk/risk-cfd", "tone": "warn",
                        "text": "Po takim ruchu przeciwko pozycjom broker zacznie je zamykać."})
    if not getattr(p, "recovery", True):
        out.append({"title": "Konto bez kodu odzyskiwania", "to": "import/settings", "tone": "warn",
                    "text": "Bez niego zapomniane hasło oznacza utratę danych. Utworzenie zajmuje chwilę."})
    dd = perf.drawdown_series(pf.returns)
    if len(dd) > 20:
        now = float(dd.iloc[-1])
        if now <= -0.10:
            peak = dd.index[(dd >= -1e-12).values.nonzero()[0][-1]] if (dd >= -1e-12).any() else dd.index[0]
            out.append({"title": f"Portfel jest {B.f_pct(-now, 1)} poniżej szczytu", "to": "perf/perf-summary", "tone": "info",
                        "text": f"Szczyt był {peak:%d.%m.%Y}. Statystyki pokazują, jak długo trwały wcześniejsze spadki."})
        elif now >= -1e-12:
            out.append({"title": "Portfel na najwyższym poziomie w historii", "to": "perf/perf-summary", "tone": "good",
                        "text": "Mierzone stopą zwrotu, więc wpłaty nie mają na to wpływu."})
    pay = ctx.dividends()
    recent = pay[pay["day"] > pf.as_of - pd.Timedelta(days=30)]
    if len(recent) and recent["net"].sum() > 0:
        out.append({"title": f"Dywidendy z ostatnich 30 dni: {B.f_pln(recent['net'].sum())} netto", "to": "perf/perf-dividends", "tone": "good",
                    "text": ", ".join(dict.fromkeys(str(pf.meta["name"].get(s, s)) for s in recent["symbol"][::-1] if s))[:80] or "Bez symbolu."})
    if pf.as_of.month <= 4 and pf.dates[0].year < pf.as_of.year:
        out.append({"title": f"Sezon na PIT-38 za {pf.as_of.year - 1}", "to": "tax/tax", "tone": "info",
                    "text": "Zestawienie sprzedaży i dywidend jest gotowe do sprawdzenia i eksportu."})
    return out[:4]


def overview(ctx, p) -> dict:
    """Ekran startowy: zawsze cały portfel „na dziś”, niezależnie od okresu analizy wybranego dla Wyników i Ryzyka."""
    pf = ctx.pf_full or ctx.pf
    equity = float(pf.equity.iloc[-1])
    bench = ctx.bench_full(p.bench)
    s = perf.summary(pf.returns, None, p.rf, pf.flows, equity)
    var95 = _var95(ctx)
    pnl = pf.total_pnl()
    lead = (f"Od {pf.dates[0]:%d.%m.%Y} portfel {'zarobił' if pnl >= 0 else 'stracił'} {B.f_pln(abs(pnl))} "
            f"przy {B.f_pln(pf.invested_capital())} wpłat netto.")
    eq = pd.DataFrame({"Portfel": pf.equity, "Wpłaty netto": pf.flows.cumsum()})
    gain = perf.gain_on_capital(pf.equity, pf.flows)
    earned = pd.DataFrame({"Zysk od wpłat": gain, "Stopa zwrotu (TWR)": perf.twr_index(pf.returns, 1.0).reindex(pf.dates) - 1.0})
    bname = ctx.bench_label(p.bench)
    per = period_table(pf, bench)
    blocks = [
        B.live("live", "Wartość portfela", None, equity, f"{pf.as_of:%Y-%m-%d}"),
        B.statement(lead),
    ]
    todo = _attention(ctx, p, pf)
    if todo:
        blocks.append(B.attention(todo, "Warto sprawdzić"))
    blocks += [
        B.chart(B.line(eq, "pln", 0, delta="abs", group="value"), "Wartość a wpłacony kapitał"),
        B.chart(B.line(earned, "pct", 1, colors={"Zysk od wpłat": 0, "Stopa zwrotu (TWR)": "neutral"}, zero=True, group="value"),
                "Ile naprawdę zarabiam",
                f"Zysk od wpłat: {B.f_pln(pnl)} podzielone przez wpłacony kapitał, czyli ile zarobiły Twoje pieniądze. "
                "TWR pomija wielkość i moment wpłat: pokazuje, jak radziły sobie same inwestycje. Oba od początku portfela."),
        B.table(per, [("period", "Okres", "text"), ("pnl", "Wynik", "pln", 0, True), ("ret", "Portfel", "pct", 1, True),
                      ("bench", "Indeks", "pct", 1, True)], "Wynik w okresach",
                f"Wynik bez wpłat i wypłat. Stopa zwrotu portfela (TWR) obok indeksu: {bname}. Indeks zmienisz w Ustawieniach. "
                "Liczone z zamknięć sesji."),
    ]
    exp = pf.current_exposure()
    if len(exp):
        top = exp.reindex(exp.abs().sort_values(ascending=False).index)
        cls = {"STOCK": "Akcja", "ETF": "ETF", "CFD": "CFD, nominał"}
        blocks.append(B.holdings([
            {"name": str(pf.meta["name"].get(s, s)), "sub": cls.get(pf.meta["asset_class"].get(s), ""), "value": float(e), "symbol": s,
             "unit": "kapitału" if pf.meta["asset_class"].get(s) == "CFD" else "portfela",
             "share": float(e) / equity if equity > 0 else None, "change": None, "to": B.position_link(s)}
            for s, e in top.head(5).items()], "Największe pozycje",
            {"label": f"Wszystkie pozycje ({len(top)})", "to": "companies/companies-list"}))
    else:
        offset = C.offset_symbols(ctx.export_raw.open, pf.qty.iloc[-1])
        blocks.append(B.note("Otwarte pozycje znoszą się nawzajem (kupno i sprzedaż tej samej wielkości): " + ", ".join(offset) + "."
                             if offset else "Portfel jest obecnie w całości w gotówce."))
    blocks.append(B.metrics([
        B.metric("Stopa zwrotu (TWR)", s["total_return"], "pct", sign=True),
        B.cagr(s["cagr"], pf.dates),
        B.metric("Max drawdown", s["max_drawdown"], "pct"),
        B.metric("Sharpe", s["sharpe"], "num"),
        B.metric("VaR 95% na 1 dzień", var95, "pln", tip="VaR",
                 note=(f"W 19 dni na 20 strata nie przekracza tej kwoty ({B.f_pct(var95 / equity, 1)} kapitału)")
                 if var95 == var95 and equity > 0 else None),
        B.metric("Gotówka", float(pf.cash.iloc[-1]), "pln", tip="Wolne środki na rachunkach, przeliczone na walutę wyświetlania.",
                 note=B.f_pct(float(pf.cash.iloc[-1]) / equity, 1) + " kapitału" if equity > 0 else None),
    ], "Zwrot i ryzyko"))
    return {"title": "Przegląd", "blocks": blocks}


def data(ctx, p) -> dict:
    """Podgląd tego, co wczytano z eksportu - do sprawdzenia, czy parser dobrze zrozumiał plik."""
    exp, pf = ctx.export, ctx.pf
    blocks = [
        B.metrics([
            B.metric("Gotówka wg operacji", float(pf.cash.iloc[-1]), "pln",
                     tip="Suma wszystkich operacji gotówkowych z raportu. Powinna zgadzać się z saldem w xStation."),
            B.metric("Wartość pozycji", float(pf.value.iloc[-1].sum()), "pln",
                     tip="Akcje i ETF-y po bieżących cenach plus niezrealizowany wynik na CFD."),
            B.metric("Wartość portfela", float(pf.equity.iloc[-1]), "pln",
                     note="Porównaj z polem Equity w xStation z dnia eksportu"),
        ], "Kontrola spójności"),
    ]
    if pf.warnings:
        blocks.append(B.bullets(pf.warnings, "Uwagi do danych"))
    by_kind = exp.cash.groupby("kind")["amount"].agg(["count", "sum"]).reset_index().sort_values("sum")
    blocks.append(B.table(by_kind, [("kind", "Rodzaj operacji", "text"), ("count", "Liczba", "int"), ("sum", "Suma", "pln", 2)],
                          title="Operacje gotówkowe wg rodzaju", limit=20))
    op = exp.open.assign(open_time=exp.open["open_time"].dt.strftime("%Y-%m-%d"))
    blocks.append(B.section("Otwarte pozycje", [B.table(op, [
        ("symbol", "Symbol", "text"), ("type", "Typ", "text"), ("volume", "Wolumen", "num", 4),
        ("open_time", "Otwarcie", "text"), ("open_price", "Cena otw.", "num", 2), ("gross_pl", "Wynik", "pln", 2)], limit=10)],
        open_=False))
    cl = exp.closed.sort_values("close_time", ascending=False).head(300)
    cl = cl.assign(open_time=cl["open_time"].dt.strftime("%Y-%m-%d"), close_time=cl["close_time"].dt.strftime("%Y-%m-%d"))
    blocks.append(B.section("Zamknięte pozycje (ostatnie 300)", [B.table(cl, [
        ("symbol", "Symbol", "text"), ("type", "Typ", "text"), ("volume", "Wolumen", "num", 4),
        ("open_time", "Otwarcie", "text"), ("close_time", "Zamknięcie", "text"), ("gross_pl", "Wynik", "pln", 2)], limit=10)],
        open_=False))
    ca = exp.cash.sort_values("time", ascending=False).head(300)
    ca = ca.assign(time=ca["time"].dt.strftime("%Y-%m-%d"))
    blocks.append(B.section("Operacje gotówkowe (ostatnie 300)", [B.table(ca, [
        ("type_raw", "Typ", "text"), ("time", "Data", "text"), ("symbol", "Symbol", "text"), ("amount", "Kwota", "pln", 2),
        ("comment", "Komentarz", "text")], limit=10)], open_=False))
    return {"title": "Wczytane dane", "blocks": blocks}
