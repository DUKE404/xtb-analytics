"""Notowania „teraz”, także przed sesją (premarket) i po sesji (after-hours) w USA.

Dla każdego tickera Yahoo zwraca słownik:
    price    - ostatnia cena (w USA także z handlu przed i po sesji),
    ref      - zamknięcie, od którego liczymy zmianę dnia (poprzednia sesja; przed sesją: wczoraj),
    close    - ostatnie oficjalne zamknięcie sesji (po sesji: dzisiejsze; przed sesją: wczorajsze),
    session  - "pre" | "regular" | "post" dla akcji i ETF-ów z USA, None dla pozostałych (tylko sesja),
    time     - czas ostatniej ceny (ISO, UTC) albo None,
    date     - dzień ostatniej ceny (RRRR-MM-DD; dla giełd spoza USA - dzień ostatniej świecy dziennej).

Dwa zapytania do Yahoo na całą listę: dzienne świece (oficjalne zamknięcia) i 5-minutowe z handlem poza sesją
(`prepost`) - to drugie tylko dla tickerów z USA, bo inne giełdy nie mają tu notowań poza sesją. Wynik trafia do
pamięci na 5 minut, wspólnej dla aplikacji i widżetu. Gdy Yahoo nie odpowie, zostają ostatnie znane ceny.
"""
from __future__ import annotations

import threading
import time

import pandas as pd

QUOTE_TTL = 300.0
NY = "America/New_York"
PRE_START, REG_START, REG_END, POST_END = 4 * 60, 9 * 60 + 30, 16 * 60, 20 * 60     # minuty od północy w Nowym Jorku

_CACHE: dict[str, tuple[float, dict]] = {}
_LOCK = threading.Lock()


def is_us_listed(ticker: str) -> bool:
    """Akcja albo ETF z giełdy w USA: ticker Yahoo bez sufiksu giełdy (AAPL, BRK-B). Indeksy (^), kursy (=X)
    i kontrakty (=F) mają własny, prawie całodobowy handel - dla nich bez rozróżniania sesji."""
    return bool(ticker) and not any(ch in ticker for ch in ".^=")


def session_of(ts: pd.Timestamp) -> str | None:
    """Sesja, do której należy świeca zaczynająca się o `ts` (czas Nowego Jorku)."""
    m = ts.hour * 60 + ts.minute
    if REG_START <= m < REG_END:
        return "regular"
    if PRE_START <= m < REG_START:
        return "pre"
    if REG_END <= m < POST_END:
        return "post"
    return None


def _column(df: pd.DataFrame | None, field: str, ticker: str, single: bool) -> pd.Series:
    """Kolumna `field` dla `ticker` z wyniku yf.download (kolumny wielopoziomowe albo jeden ticker)."""
    if df is None or df.empty:
        return pd.Series(dtype=float)
    cols = df.columns
    if isinstance(cols, pd.MultiIndex):
        if field not in cols.get_level_values(0):
            return pd.Series(dtype=float)
        part = df[field]
        if isinstance(part, pd.Series):
            s = part if single else pd.Series(dtype=float)
        elif ticker in part.columns:
            s = part[ticker]
        else:
            return pd.Series(dtype=float)
    else:
        if field not in cols or not single:
            return pd.Series(dtype=float)
        s = df[field]
    s = pd.to_numeric(s, errors="coerce").dropna()
    return s[s > 0]


def _ny_index(s: pd.Series) -> pd.Series:
    idx = pd.DatetimeIndex(s.index)
    idx = idx.tz_localize(NY) if idx.tz is None else idx.tz_convert(NY)
    return pd.Series(s.values, index=idx)


def classify(daily: pd.Series, intraday: pd.Series | None = None, us: bool = False, now=None) -> dict | None:
    """Ostatnia cena i zamknięcie odniesienia z dziennych zamknięć i (dla USA) świec 5-minutowych z `prepost`.

    `daily`: zamknięcia sesji (indeks = daty), ostatnia może być dzisiejszą sesją w toku.
    `intraday`: ceny 5-minutowe (indeks = początek świecy, ze strefą albo w czasie Nowego Jorku).
    `now`: bieżący czas (do testów); świeca sesji starsza niż 30 minut oznacza, że sesja się skończyła."""
    daily = pd.to_numeric(daily, errors="coerce").dropna()
    daily = daily[daily > 0]
    if not len(daily):
        return None
    idx = pd.DatetimeIndex(daily.index)
    daily.index = (idx.tz_localize(None) if idx.tz is not None else idx).normalize()
    daily = daily[~daily.index.duplicated(keep="last")].sort_index()

    def before(day):
        part = daily[daily.index < day]
        return float(part.iloc[-1]) if len(part) else None

    last_day = daily.index[-1]
    base = {"price": float(daily.iloc[-1]), "ref": before(last_day) or float(daily.iloc[-1]),
            "close": float(daily.iloc[-1]), "session": None, "time": None, "date": f"{last_day:%Y-%m-%d}"}
    if not us or intraday is None or not len(intraday):
        return base
    bars = _ny_index(pd.to_numeric(intraday, errors="coerce").dropna())
    bars = bars[bars > 0].sort_index()
    if not len(bars):
        return base
    ts, last = bars.index[-1], float(bars.iloc[-1])
    sess = session_of(ts)
    day = pd.Timestamp(ts.date())
    when = ts.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")
    today_close = float(daily[day]) if day in daily.index else None
    prev = before(day)
    if sess == "pre":
        # przed sesją świecy dziennej na dziś zwykle jeszcze nie ma; odniesieniem jest ostatnie zamknięcie przed dziś
        ref = prev or base["close"]
        return {"price": last, "ref": ref, "close": ref, "session": "pre", "time": when, "date": f"{day:%Y-%m-%d}"}
    if sess == "post":
        regular = bars[(bars.index.normalize() == ts.normalize()) & (bars.index < ts.normalize() + pd.Timedelta(minutes=REG_END))]
        close = today_close or (float(regular.iloc[-1]) if len(regular) else base["close"])
        return {"price": last, "ref": prev or close, "close": close, "session": "post", "time": when,
                "date": f"{day:%Y-%m-%d}"}
    if sess == "regular":
        now = pd.Timestamp.now(tz=NY) if now is None else pd.Timestamp(now).tz_convert(NY)
        price = today_close or last
        if now - ts > pd.Timedelta(minutes=30):          # sesja się skończyła, a handlu po sesji nie było
            return {"price": price, "ref": prev or price, "close": price, "session": None, "time": when,
                    "date": f"{day:%Y-%m-%d}"}
        return {"price": price, "ref": prev or price, "close": prev or price, "session": "regular", "time": when,
                "date": f"{day:%Y-%m-%d}"}
    return base


def _download(tickers: list[str], **kw) -> pd.DataFrame | None:
    try:
        import yfinance as yf
        return yf.download(tickers, progress=False, auto_adjust=False, threads=True, group_by="column", **kw)
    except Exception:                           # brak sieci albo biblioteki
        return None


def fetch(tickers: list[str]) -> dict[str, dict]:
    """Notowania „teraz” dla tickerów Yahoo (pamięć 5 minut, przy błędzie ostatnie znane ceny)."""
    now = time.time()
    with _LOCK:
        fresh = {t: _CACHE[t][1] for t in tickers if t in _CACHE and now - _CACHE[t][0] < QUOTE_TTL}
    missing = [t for t in tickers if t not in fresh]
    got: dict[str, dict] = {}
    if missing:
        single = len(missing) == 1
        daily = _download(missing, period="5d", interval="1d")
        us = [t for t in missing if is_us_listed(t)]
        intra = _download(us, period="5d", interval="5m", prepost=True, ignore_tz=False) if us else None
        for t in missing:
            bars = _column(intra, "Close", t, len(us) == 1) if t in us else None
            q = classify(_column(daily, "Close", t, single), bars, us=t in us)
            if q:
                got[t] = q
        with _LOCK:
            for t, q in got.items():
                _CACHE[t] = (now, q)
            stale = {t: _CACHE[t][1] for t in missing if t not in got and t in _CACHE}
    else:
        stale = {}
    return {**stale, **fresh, **got}


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()
