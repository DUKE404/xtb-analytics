"""Notowania „teraz” z handlem przed i po sesji w USA (data/quotes.py) i wartość portfela teraz (server/widget.py)."""
import pandas as pd
import pytest

from data import quotes as Q

DAILY = pd.Series([248.0, 249.5, 250.0], index=pd.to_datetime(["2026-12-15", "2026-12-16", "2026-12-17"]))


def bars(*points):
    """Świece 5-minutowe: (czas w Nowym Jorku, cena)."""
    idx = pd.DatetimeIndex([pd.Timestamp(t) for t, _ in points]).tz_localize(Q.NY)
    return pd.Series([p for _, p in points], index=idx)


def test_is_us_listed():
    assert Q.is_us_listed("AAPL") and Q.is_us_listed("BRK-B")
    assert not any(Q.is_us_listed(t) for t in ("CDR.WA", "^GSPC", "USDPLN=X", "GC=F", ""))


def test_premarket_price_against_yesterdays_close():
    # 18.12 przed sesją: świecy dziennej na dziś jeszcze nie ma, ostatnie zamknięcie 250 (17.12)
    q = Q.classify(DAILY, bars(("2026-12-17 15:55", 250.1), ("2026-12-18 08:40", 253.0)), us=True)
    assert q["session"] == "pre" and q["price"] == 253.0 and q["ref"] == 250.0 and q["close"] == 250.0
    assert q["time"] == "2026-12-18T13:40:00Z" and q["date"] == "2026-12-18"   # 8:40 w NY zimą = 13:40 UTC


def test_premarket_when_daily_candle_for_today_already_exists():
    daily = pd.concat([DAILY, pd.Series([252.0], index=pd.to_datetime(["2026-12-18"]))])
    q = Q.classify(daily, bars(("2026-12-18 09:00", 253.0)), us=True)
    assert q["session"] == "pre" and q["ref"] == 250.0         # nadal od zamknięcia sprzed dzisiejszej sesji


def test_regular_session_uses_live_daily_price():
    daily = pd.concat([DAILY, pd.Series([251.2], index=pd.to_datetime(["2026-12-18"]))])
    now = pd.Timestamp("2026-12-18 11:02", tz=Q.NY)
    q = Q.classify(daily, bars(("2026-12-18 10:55", 251.1)), us=True, now=now)
    assert q["session"] == "regular" and q["price"] == 251.2 and q["ref"] == 250.0


def test_after_hours_against_todays_close_and_day_change_from_yesterday():
    daily = pd.concat([DAILY, pd.Series([252.0], index=pd.to_datetime(["2026-12-18"]))])
    q = Q.classify(daily, bars(("2026-12-18 15:55", 251.9), ("2026-12-18 17:30", 254.0)), us=True)
    assert q["session"] == "post" and q["price"] == 254.0 and q["close"] == 252.0 and q["ref"] == 250.0


def test_session_over_without_extended_trading_is_closed():
    daily = pd.concat([DAILY, pd.Series([252.0], index=pd.to_datetime(["2026-12-18"]))])
    q = Q.classify(daily, bars(("2026-12-18 15:55", 252.0)), us=True, now=pd.Timestamp("2026-12-19 10:00", tz=Q.NY))
    assert q["session"] is None and q["price"] == 252.0 and q["close"] == 252.0 and q["ref"] == 250.0


def test_non_us_and_missing_intraday_use_daily_closes():
    q = Q.classify(DAILY, None, us=False)
    assert q == {"price": 250.0, "ref": 249.5, "close": 250.0, "session": None, "time": None, "date": "2026-12-17"}
    assert Q.classify(pd.Series(dtype=float)) is None


def test_column_reads_multiindex_and_single_ticker_frames():
    idx = pd.to_datetime(["2026-12-16", "2026-12-17"])
    multi = pd.DataFrame([[249.5, 255.0], [250.0, None]], index=idx,
                         columns=pd.MultiIndex.from_product([["Close"], ["AAPL", "CDR.WA"]]))
    assert list(Q._column(multi, "Close", "AAPL", False)) == [249.5, 250.0]
    assert list(Q._column(multi, "Close", "CDR.WA", False)) == [255.0]
    assert Q._column(multi, "Close", "XXX", False).empty
    flat = pd.DataFrame({"Close": [1.0, 2.0]}, index=idx)
    assert list(Q._column(flat, "Close", "AAPL", True)) == [1.0, 2.0]


def test_fetch_downloads_intraday_only_for_us_and_caches(monkeypatch):
    Q.clear_cache()
    calls = []
    idx = pd.to_datetime(["2026-12-16", "2026-12-17"])
    daily = pd.DataFrame([[249.5, 255.0], [250.0, 258.0]], index=idx,
                         columns=pd.MultiIndex.from_product([["Close"], ["AAPL", "CDR.WA"]]))
    intra = pd.DataFrame({"Close": [253.0]}, index=pd.DatetimeIndex([pd.Timestamp("2026-12-18 08:30", tz=Q.NY)]))

    def fake(tickers, **kw):
        calls.append((tuple(tickers), kw.get("interval")))
        return intra if kw.get("interval") == "5m" else daily
    monkeypatch.setattr(Q, "_download", fake)
    out = Q.fetch(["AAPL", "CDR.WA"])
    assert calls == [(("AAPL", "CDR.WA"), "1d"), (("AAPL",), "5m")]
    assert out["AAPL"]["session"] == "pre" and out["AAPL"]["price"] == 253.0
    assert out["CDR.WA"] == {"price": 258.0, "ref": 255.0, "close": 258.0, "session": None, "time": None,
                             "date": "2026-12-17"}
    Q.fetch(["AAPL"])                                         # z pamięci, bez nowego zapytania
    assert len(calls) == 2
    monkeypatch.setattr(Q, "_download", lambda *a, **k: None)
    Q.clear_cache()
    assert Q.fetch(["AAPL"]) == {}                            # brak sieci i pamięci: pusto, bez wyjątku


# --------------------------------------------------------------------------- wartość portfela teraz

@pytest.fixture(scope="module")
def demo():
    from tests.helpers import authed_client
    from tests.test_server import synthetic_provider
    c = authed_client(synthetic_provider)
    sid = c.post("/api/session", data={"demo": "1"}).get_json()["sid"]
    return c, sid


def test_live_value_matches_app_when_prices_unchanged(demo):
    """Te same ceny co w dniu składu -> wartość teraz = wartość portfela w aplikacji (spójność z Przeglądem)."""
    from server.widget import live_value
    c, sid = demo
    store = c.application.extensions["sessions"]
    ctx = store._data[sid][0]                                 # kontekst sesji (właściciel nieistotny w teście)

    class Same:
        def quotes_ext(self, tickers, hint=None):
            return {t: {"price": p, "ref": p, "close": p, "session": None, "time": None} for t, p in (hint or {}).items()}
    real = ctx.provider
    ctx.provider = Same()
    try:
        out = live_value(ctx)
    finally:
        ctx.provider = real
    assert out["value"] == pytest.approx(out["value_at_report"], abs=0.5)
    assert out["change"] == pytest.approx(0, abs=0.5) and out["session"] is None and out["missing"] == []


def test_live_endpoint_in_demo_shows_premarket(demo):
    c, sid = demo
    r = c.get(f"/api/session/{sid}/live")
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    d = r.get_json()
    assert d["session"] == "pre" and 0 < d["session_share"] <= 1
    assert d["change"] == pytest.approx(d["ext"], abs=1)       # przed sesją zmiana dnia = sam premarket
    assert d["value"] == pytest.approx(d["value_at_report"] + d["ext"], abs=1)
    assert any(p["session"] == "pre" and p["ext"] is not None for p in d["positions"])
    assert c.get("/api/session/nieistniejaca/live").status_code in (401, 404, 410)


def test_overview_has_live_card_and_list_marks_premarket(demo):
    c, sid = demo
    ov = c.get(f"/api/session/{sid}/screen/overview").get_json()
    assert any(b["kind"] == "live" and b["path"] == "live" for b in ov["blocks"])
    lst = c.get(f"/api/session/{sid}/screen/companies-list").get_json()
    assert lst["blocks"][0]["text"].replace("\u00a0", " ").startswith("Przed sesją w USA")
    table = next(b for b in lst["blocks"] if b["kind"] == "section")["blocks"][0]
    assert "when" in [col["key"] for col in table["columns"]]
    assert any(str(r["when"]).startswith("przed sesją") for r in table["rows"])


def test_when_label_for_markets_outside_us():
    from server.screens.watchlist import _when
    today = pd.Timestamp.now(tz="Europe/Warsaw").strftime("%Y-%m-%d")
    assert _when({"session": None, "time": None, "date": today}) == "dziś"
    assert _when({"session": None, "time": None, "date": "2026-12-17"}) == "zamknięcie 17.12"
    assert _when({"session": "pre", "time": "2026-12-18T13:40:00Z"}) == "przed sesją 18.12 14:40"   # nie dziś: z datą
    now = pd.Timestamp.now(tz="UTC").floor("min")
    assert _when({"session": "post", "time": now.strftime("%Y-%m-%dT%H:%M:%SZ")}) == f"po sesji {now.tz_convert('Europe/Warsaw'):%H:%M}"
