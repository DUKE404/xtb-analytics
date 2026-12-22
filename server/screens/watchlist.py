"""Pozycje / Lista (ceny teraz i zmiana dnia) oraz Pozycje / Wydarzenia (raporty, dywidendy, wiadomości).

Notowania, terminy i nagłówki pochodzą z Yahoo Finance (w trybie demo są zmyślone). Lista potrzebuje samych cen,
więc nie czeka na terminy i wiadomości każdej spółki. Kwoty i zmiana dnia pochodzą z `live_value` - tej samej
funkcji, z której korzysta karta na Przeglądzie i widżet, więc wszędzie widać te same liczby.
"""
from __future__ import annotations

import math
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from core import companies as C
from server import blocks as B
from server.widget import live_value

CLASS_PL = {"STOCK": "akcja", "ETF": "ETF", "CFD": "CFD"}
SORTS = [("weight", "Wielkość"), ("change", "Zmiana dnia"), ("since", "Od zakupu")]
WD = ["pn.", "wt.", "śr.", "czw.", "pt.", "sob.", "niedz."]


def _plural(n: int, one: str, few: str, many: str) -> str:
    return one if n == 1 else few if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else many


def _in_days(n: int) -> str:
    return "dziś" if n == 0 else "jutro" if n == 1 else f"za {n} dni"


def _big(x) -> str:
    if x is None or not isinstance(x, (int, float)) or not math.isfinite(x):
        return "–"
    for lim, unit in ((1e12, "bln"), (1e9, "mld"), (1e6, "mln")):
        if abs(x) >= lim:
            return f"{B.f_num(x / lim, 1)} {unit}"
    return B.f_num(x, 0)


def _today(ctx, pf) -> pd.Timestamp:
    return pf.as_of if ctx.is_demo else max(pd.Timestamp.today().normalize(), pf.as_of)


def _is_company(sym: str, row: dict) -> bool:
    """Spółka (ma raporty i wiadomości): akcja albo CFD na akcję. ETF-y i CFD na indeksy - nie."""
    return row["asset_class"] == "STOCK" or (row["asset_class"] == "CFD" and str(sym).endswith("_4"))


def _briefs(ctx, items, today) -> dict:
    """Karty spółek pobrane równolegle. Błąd jednej nie psuje pozostałych."""
    def one(item):
        sym, row = item
        if not _is_company(sym, row):
            return sym, None, None                    # ETF-y i CFD na indeksy: bez raportów i wiadomości
        parts = ("events", "news")                    # ceny przychodzą z _quotes (z handlem przed i po sesji)
        try:
            return sym, ctx.provider.brief(row, today, parts), None
        except Exception as exc:
            return sym, None, str(exc)
    workers = int(getattr(ctx.provider, "max_workers", 1) or 1)
    if workers > 1 and len(items) > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            res = list(pool.map(one, items))
    else:
        res = [one(i) for i in items]
    return {sym: (brief, err) for sym, brief, err in res}


SESSION_PL = {"pre": "przed sesją", "post": "po sesji", "regular": "sesja"}


def _when(q: dict) -> str:
    """Skąd jest cena: „przed sesją 14:35” (czas polski), „po sesji 22:10”, „sesja 16:05”, „zamknięcie 19.12”."""
    sess, t = q.get("session"), q.get("time")
    ts = None
    if t:
        try:
            ts = pd.Timestamp(t).tz_convert("Europe/Warsaw")
        except (TypeError, ValueError):
            ts = None
    if q.get("change", 0) is None:
        return "bez notowań, cena z raportu"
    if sess in SESSION_PL:
        if ts is None:
            return SESSION_PL[sess]
        today = pd.Timestamp.now(tz="Europe/Warsaw").normalize()
        return SESSION_PL[sess] + (f" {ts:%H:%M}" if ts.normalize() == today else f" {ts:%d.%m %H:%M}")
    day = ts.normalize().tz_localize(None) if ts is not None else (pd.Timestamp(q["date"]) if q.get("date") else None)
    if day is None:
        return "zamknięcie"
    today = pd.Timestamp.now(tz="Europe/Warsaw").normalize().tz_localize(None)
    return "dziś" if day >= today else f"zamknięcie {day:%d.%m}"


def _held(ctx):
    """(portfel z całą historią, kapitał, [(symbol, wiersz mapowania)]) - lista jest zawsze „na dziś”."""
    pf = ctx.pf_full or ctx.pf
    qty = pf.qty.iloc[-1]
    m = ctx.mapping.set_index("symbol")
    offset = set(C.offset_symbols(ctx.export_raw.open, qty)) if ctx.export_raw is not None else set()
    return pf, float(pf.equity.iloc[-1]), [(s, m.loc[s].to_dict() | {"symbol": s}) for s in qty.index
                                           if (abs(qty[s]) > 1e-12 or s in offset) and s in m.index]


EMPTY = "W portfelu nie ma otwartych pozycji."


def _closed(ctx, pf, open_symbols: set) -> list[dict]:
    """Instrumenty w całości sprzedane: ile dały łącznie i kiedy zamknięto ostatnią sztukę (od najnowszych)."""
    c = ctx.export_raw.closed if ctx.export_raw is not None else None
    if c is None or not len(c):
        return []
    last = c.groupby("symbol")["close_time"].max().sort_values(ascending=False)
    syms = [s for s in last.index if s not in open_symbols and s in pf.qty.columns]
    if not syms:
        return []
    pnl = pf.pnl.sum()
    rows = [{"name": str(pf.meta["name"].get(s, s)), "sub": f"zamknięta {last[s]:%d.%m.%Y}", "value": float(pnl.get(s, 0.0)), "signed": True,
             "share": None, "change": None, "to": B.position_link(s)} for s in syms]
    return [B.section(f"Zamknięte pozycje ({len(rows)})", [B.holdings(rows),
                      B.note("Łączny wynik od pierwszej do ostatniej transakcji, z walutą, dywidendami i kosztami.")], open_=False)]


def companies_list(ctx, p) -> dict:
    pf, equity, items = _held(ctx)
    closed = _closed(ctx, pf, {s for s, _ in items})
    if not items:
        return {"title": "Lista", "blocks": [B.statement(EMPTY, "Lista pokazuje instrumenty, które masz teraz na rachunku.")] + closed}
    live = live_value(ctx)
    now = {r["symbol"]: r for r in live["positions"]}
    missing = set(live["missing"])
    avg_open = C.avg_open_price(ctx.export_raw.open) if ctx.export_raw is not None else pd.Series(dtype=float)
    exposure = pf.current_exposure()

    rows = []
    for sym, row in items:
        name = str(row.get("name") or sym)
        hist = ctx.market.prices[sym] if sym in ctx.market.prices.columns else pd.Series(dtype=float)
        q = now.get(sym)
        e = float(exposure.get(sym, 0.0))
        cur = str(row.get("currency") or "")
        points = row["asset_class"] == "CFD" and not str(sym).endswith("_4")          # CFD na indeks: punkty, nie waluta
        base = {"sym": sym, "name": name, "cls": CLASS_PL.get(row["asset_class"], row["asset_class"])}
        if q is None:                                  # bez tickera i historii: wycena po cenie zakupu, bez zmiany dnia
            rows.append(base | {"price": "–", "chg": np.nan, "day": np.nan, "value": e, "weight": e / equity if equity > 0 else np.nan, "since": np.nan,
                                "off_high": np.nan, "when": "kupno i sprzedaż się znoszą" if abs(e) < 1e-9 else "bez notowań", "session": None})
            continue
        price = f"{B.f_num(q['price'], 2)}" + ("" if points else f" {cur}")
        rows.append(base | {
            "price": price, "chg": q["change"] if q["change"] is not None else np.nan, "day": q["day"] if q["day"] is not None else np.nan, "value": q["value"],
            "weight": q["value"] / live["value"] if live["value"] > 0 else np.nan,
            "since": C.since_purchase(q["price"] * q["scale"], avg_open.get(sym), 1.0 if e >= 0 else -1.0),
            "off_high": C.off_high(hist, q["price"]), "when": _when(q), "session": q["session"]})
    t = pd.DataFrame(rows)
    sort = p.str("sort", "weight", [s[0] for s in SORTS])
    t = (t.sort_values("chg", ascending=False) if sort == "change" else t.sort_values("since", ascending=False) if sort == "since"
         else t.reindex(t["weight"].abs().sort_values(ascending=False).index))

    quoted = t[t["session"].isin(["pre", "post"])] if t["session"].isin(["pre", "post"]).any() else t     # poza sesją tylko akcje z USA
    ch = quoted.set_index("name")["chg"].dropna()
    up = int((ch > 0).sum())
    sessions = set(t["session"].dropna())
    when = ("Przed sesją w USA" if "pre" in sessions else "Po sesji w USA" if "post" in sessions
            else "Dziś" if "regular" in sessions else "Na ostatniej sesji")
    lead = (f"{when} {_plural(up, 'rośnie', 'rosną', 'rośnie')} {up} z {len(ch)} {'notowanych ' if len(quoted) < len(t) else ''}pozycji. "
            f"Portfel zmienia się o {B.f_pln_signed(live['change'])} ({B.f_pct(live['change_pct'], 2, sign=True)}).")
    if not len(ch):
        lead = "Dla otwartych pozycji nie ma teraz notowań."
    sub = (f"Najmocniej w górę: {ch.idxmax()} {B.f_pct(ch.max(), 1, sign=True)}. "
           f"Najmocniej w dół: {ch.idxmin()} {B.f_pct(ch.min(), 1, sign=True)}.") if len(ch) > 1 else None

    blocks = [
        B.statement(lead, sub),
        B.controls([B.control("sort", "segmented", "Kolejność", sort, SORTS)]),
        B.holdings([{"name": r["name"], "sub": ("Nominał · " if r["cls"] == CLASS_PL["CFD"] else "") + (f"{r['price']} · " if r["price"] != "–" else "") + r["when"], "value": r["value"], "share": r["weight"],
                     "change": r["since"] if sort == "since" else r["chg"], "to": B.position_link(r["sym"])}
                    for r in t.to_dict("records")], "Twoje pozycje", {"label": "Dodaj pozycję spoza XTB", "to": "companies/manual"}),
        B.section("Pełna tabela", [
            B.table(t, [("name", "Pozycja", "text"), ("price", "Cena", "text"), ("chg", "Dzień", "pct", 2, True),
                        ("day", "Dzień (kwota)", "pln", 0, True), ("value", "Wartość", "pln", 0), ("weight", "Udział", "pct", 1),
                        ("since", "Od zakupu", "pct", 1, True), ("off_high", "Od szczytu 52 tyg.", "pct", 1),
                        ("when", "Notowanie", "text"), ("cls", "Rodzaj", "text")], "Pozycje",
                    "Dzień (kwota) uwzględnia zmianę ceny i kursu waluty. Od zakupu = cena wobec średniej ceny otwarcia, bez walut, "
                    "dywidend i prowizji. Dla CFD wartość to nominał pozycji.", limit=25)], open_=False),
    ] + closed
    if missing:
        names = sorted(missing)
        blocks.append(B.note("Bez bieżącego notowania (pokazuję ostatnią znaną cenę): " + ", ".join(names[:8])
                             + (" i inne" if len(names) > 8 else "") + "."))
    blocks.append(B.note(f"Źródło: {live['source']}, odświeżane co 5 minut; ceny mogą być opóźnione o kilkanaście minut. Akcje i ETF-y "
                         "z USA mają też ceny sprzed sesji (od 10:00) i po sesji (do 2:00 czasu polskiego). "
                         + (f"Skład pochodzi z raportu XTB z {(ctx.report_date or pf.as_of):%d.%m.%Y}" + (" i z pozycji dodanych ręcznie." if ctx.manual else ".")
                            if ctx.export_raw is not None and ctx.export_raw.as_of is not None else "Skład to pozycje dodane ręcznie.")))
    return {"title": "Lista", "blocks": blocks}


def events(ctx, p) -> dict:
    """Pozycje / Wydarzenia: najbliższe raporty, dywidendy i wiadomości o spółkach z portfela."""
    pf, equity, items = _held(ctx)
    if not items:
        return {"title": "Wydarzenia", "blocks": [B.statement(EMPTY, "Tu pojawią się terminy raportów i dywidend Twoich spółek.")]}
    companies = [(s, r) for s, r in items if _is_company(s, r)]
    if not companies:
        return {"title": "Wydarzenia", "blocks": [B.statement("W portfelu nie ma pojedynczych spółek.",
                                                              "ETF-y i CFD na indeksy nie publikują raportów.")]}
    today = _today(ctx, pf)
    briefs = ctx.memo(("briefs", str(today.date()), int(time.time() // 600)), lambda: _briefs(ctx, companies, today))
    exposure = pf.current_exposure()
    reports, divs, news, failed = [], [], [], []
    for sym, row in companies:
        brief, _err = briefs.get(sym, (None, None))
        name, cur = str(row.get("name") or sym), str(row.get("currency") or "")
        e = float(exposure.get(sym, 0.0))
        ev = (brief or {}).get("events")
        if not ev:
            failed.append(name)                       # brak odpowiedzi źródła to nie to samo co brak zapowiedzi
        if ev:
            ecur = ev.get("currency") or cur
            nxt = [pd.Timestamp(x) for x in ev.get("earnings", []) if pd.Timestamp(x) >= today]
            if nxt:
                d = nxt[0]
                days = int((d - today).days)
                fp = C.fiscal_period(d, ev.get("fy_end_month"))
                approx = bool(ev.get("estimated")) or len(ev.get("earnings", [])) > 1
                reports.append({"date": d, "name": name, "when": f"{WD[d.weekday()]} {d:%d.%m.%Y}", "days": days,
                                "what": fp["label"], "status": "szacunkowa" if approx else "potwierdzona",
                                "weight": abs(e) / equity,
                                "eps": f"{B.f_num(ev['eps_avg'], 2)} {ecur}" if ev.get("eps_avg") is not None else "–",
                                "rev": f"{_big(ev['rev_avg'])} {ecur}" if ev.get("rev_avg") is not None else "–"})
            if ev.get("ex_dividend") and pd.Timestamp(ev["ex_dividend"]) >= today:
                dd = pd.Timestamp(ev["ex_dividend"])
                divs.append({"date": dd, "name": name, "when": f"{dd:%d.%m.%Y}", "days": int((dd - today).days),
                             "rate": f"{B.f_num(ev['dividend_rate'], 2)} {ecur}" if ev.get("dividend_rate") else "–",
                             "pay": f"{pd.Timestamp(ev['dividend_date']):%d.%m.%Y}" if ev.get("dividend_date") else "–"})
        for n in (brief or {}).get("news") or []:
            news.append({**n, "tag": name, "sym": sym})
    reports.sort(key=lambda x: x["date"])
    divs.sort(key=lambda x: x["date"])

    if reports:
        f = reports[0]
        in30 = [x for x in reports if x["days"] <= 30]
        lead = f"Najbliższy raport: {f['name']}, {f['when']} ({_in_days(f['days'])})."
        sub = (f"W ciągu 30 dni wyniki {_plural(len(in30), 'publikuje', 'publikują', 'publikuje')} {len(in30)} "
               f"{_plural(len(in30), 'spółka', 'spółki', 'spółek')} z portfela, razem {B.f_pct(sum(x['weight'] for x in in30), 0)} kapitału."
               if in30 else "W ciągu 30 dni żadna spółka z portfela nie publikuje wyników.")
    elif len(failed) == len(companies):
        lead, sub = "Źródło nie podało teraz terminów raportów.", "To chwilowy brak odpowiedzi Yahoo Finance, a nie brak wydarzeń. Spróbuj później."
    else:
        lead, sub = "Spółki z portfela nie zapowiedziały jeszcze kolejnych raportów.", None
    blocks = [B.statement(lead, sub)]
    if reports:
        r = pd.DataFrame(reports)
        blocks.append(B.table(r, [("name", "Spółka", "text"), ("when", "Data", "text"), ("days", "Za ile dni", "int"),
                                  ("what", "Raport", "text"), ("status", "Data jest", "text"), ("weight", "Waga", "pct", 1),
                                  ("eps", "Konsensus EPS", "text"), ("rev", "Konsensus przychodów", "text")],
                              "Najbliższe raporty kwartalne i roczne",
                              "Kwartał ustalam z daty publikacji i końca roku obrotowego spółki; Q4 to zarazem wyniki roczne. "
                              "Konsensus to średnia prognoz analityków. Data „szacunkowa” nie została jeszcze ogłoszona przez spółkę.",
                              limit=15))
    if divs:
        blocks.append(B.table(pd.DataFrame(divs), [("name", "Spółka", "text"), ("when", "Dzień bez prawa do dywidendy", "text"),
                                                   ("days", "Za ile dni", "int"), ("rate", "Dywidenda roczna / akcję", "text"),
                                                   ("pay", "Wypłata", "text")], "Nadchodzące dywidendy",
                              "Żeby dostać dywidendę, akcje trzeba mieć przed tym dniem (ex-dividend). Tego dnia kurs zwykle "
                              "spada o kwotę dywidendy.", limit=10))

    # wiadomości: najnowsze, najwyżej 3 na spółkę, z filtrem
    names = sorted({n["sym"]: n["tag"] for n in news}.items(), key=lambda kv: kv[1])
    pick = p.str("news", "", [""] + [s for s, _ in names])
    news.sort(key=lambda n: n.get("time") or "", reverse=True)
    if pick:
        shown = [n for n in news if n["sym"] == pick][:8]
    else:
        seen, shown = {}, []
        for n in news:
            if seen.get(n["sym"], 0) < 3:
                seen[n["sym"]] = seen.get(n["sym"], 0) + 1
                shown.append(n)
        shown = shown[:15]
    if names:
        blocks.append(B.feed([{k: n.get(k) for k in ("title", "source", "time", "url", "tag")} for n in shown],
                             "Wiadomości o spółkach",
                             "Nagłówki z Yahoo Finance, zwykle po angielsku; odnośnik otwiera artykuł u wydawcy. "
                             "To przegląd prasy, nie rekomendacja."))
        blocks.append(B.controls([B.control("news", "select", "Pokaż wiadomości", pick,
                                            [("", "Wszystkie spółki")] + names)]))

    if failed and len(failed) < len(companies):
        blocks.append(B.note("Yahoo Finance nie podało teraz danych dla: " + ", ".join(failed[:8]) + (" i innych" if len(failed) > 8 else "")
                             + ". Terminy tych spółek mogą więc brakować.", "warn"))
    src = "dane przykładowe (zmyślone)" if ctx.is_demo else "Yahoo Finance"
    blocks.append(B.note(f"Źródło: {src}. Terminy raportów potrafią się zmieniać."))
    return {"title": "Wydarzenia", "blocks": blocks}
