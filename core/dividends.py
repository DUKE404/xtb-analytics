"""Dywidendy z operacji gotówkowych: wypłaty netto, podatek u źródła, roczna suma i szacunek na kolejne 12 miesięcy."""
from __future__ import annotations

import re

import pandas as pd

_PER_SHARE = re.compile(r"\b([A-Z]{3})\s+(\d+(?:[.,]\d+)?)\s*/\s*SHR", re.I)
EMPTY = ["day", "symbol", "gross", "tax", "net", "per_share", "ccy"]


def payments(cash: pd.DataFrame) -> pd.DataFrame:
    """Wypłaty: jeden wiersz na instrument i dzień. Podatek u źródła przychodzi osobną operacją, czasem dzień później -
    trafia do najbliższej wypłaty tego samego instrumentu z ostatnich 10 dni, a gdy jej nie ma, zostaje osobnym wierszem."""
    c = cash[cash["kind"].isin(["DIVIDEND", "WHT"])]
    if not len(c):
        return pd.DataFrame(columns=EMPTY)
    c = c.assign(day=pd.to_datetime(c["time"]).dt.normalize(), symbol=c["symbol"].fillna("").astype(str))
    rows: dict[tuple, dict] = {}
    for r in c[c["kind"] == "DIVIDEND"].itertuples(index=False):
        e = rows.setdefault((r.symbol, r.day), {"day": r.day, "symbol": r.symbol, "gross": 0.0, "tax": 0.0, "per_share": None, "ccy": ""})
        e["gross"] += float(r.amount)
        m = _PER_SHARE.search(str(r.comment))
        if m:
            e["per_share"], e["ccy"] = float(m.group(2).replace(",", ".")), m.group(1).upper()
    for r in c[c["kind"] == "WHT"].itertuples(index=False):
        near = [k for k in rows if k[0] == r.symbol and 0 <= (r.day - k[1]).days <= 10]
        key = max(near, key=lambda k: k[1]) if near else (r.symbol, r.day)
        rows.setdefault(key, {"day": r.day, "symbol": r.symbol, "gross": 0.0, "tax": 0.0, "per_share": None, "ccy": ""})
        rows[key]["tax"] += float(r.amount)
    out = pd.DataFrame(rows.values())
    out["net"] = out["gross"] + out["tax"]
    return out[EMPTY].sort_values("day").reset_index(drop=True)


def last_12m(pay: pd.DataFrame, as_of) -> pd.DataFrame:
    end = pd.Timestamp(as_of).normalize()
    return pay[(pay["day"] > end - pd.DateOffset(years=1)) & (pay["day"] <= end)]


def monthly(pay: pd.DataFrame, as_of, months: int = 12) -> pd.Series:
    """Suma netto w kolejnych miesiącach kalendarzowych (także zerowych), do miesiąca `as_of` włącznie."""
    idx = pd.period_range(end=pd.Period(pd.Timestamp(as_of), "M"), periods=months, freq="M")
    if not len(pay):
        return pd.Series(0.0, index=idx)
    return pay.groupby(pay["day"].dt.to_period("M"))["net"].sum().reindex(idx, fill_value=0.0)


def _entitled(r, hist: pd.Series, fx: pd.DataFrame | None) -> float:
    """Liczba sztuk, za które przyszła wypłata: z kwoty na akcję z komentarza XTB, a bez niej największy stan z 45 dni
    przed wypłatą (dzień prawa do dywidendy nie jest znany; większa liczba = ostrożniejszy szacunek)."""
    near = hist.loc[r.day - pd.Timedelta(days=45):r.day]
    most = float(near.max()) if len(near) else 0.0
    if r.per_share and fx is not None and r.ccy in fx.columns:
        rate = fx[r.ccy].dropna().loc[:r.day]
        if len(rate):
            q = r.gross / (r.per_share * float(rate.iloc[-1]))
            if 0 < q <= most * 1.1:
                return q
    return most


def forecast(pay: pd.DataFrame, qty_now: pd.Series, qty_hist: pd.DataFrame, as_of, fx: pd.DataFrame | None = None) -> pd.Series:
    """Szacunek netto na 12 miesięcy per instrument: wypłaty z ostatniego roku przeliczone na dzisiejszą liczbę sztuk.

    Zakłada tę samą dywidendę na akcję, ten sam podatek i kurs z dnia wypłaty. `fx`: kursy do waluty kwot w `pay`."""
    out: dict[str, float] = {}
    for r in last_12m(pay, as_of).itertuples(index=False):
        now = float(qty_now.get(r.symbol, 0.0))
        if now <= 0 or r.symbol not in qty_hist.columns or r.net <= 0:
            continue
        base = _entitled(r, qty_hist[r.symbol], fx)
        if base > 1e-9:
            out[r.symbol] = out.get(r.symbol, 0.0) + r.net * now / base
    return pd.Series(out, dtype=float).sort_values(ascending=False)
